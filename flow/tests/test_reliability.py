import unittest,tempfile,sys,json,time,threading,os,base64,io
import subprocess,sqlite3
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app,ai_jobs,ai_stream,ai_help_service as help_service,lab_service as lab,coach_service as coach,learning_insights as insights,chat_service
from test_ai_stream import Reply

class ServiceLockTests(unittest.TestCase):
 def test_second_server_cannot_recover_live_job_and_restart_releases_lock(self):
  # Real startup and loopback bind, without background jobs or external services.
  script="""
import runpy,threading,http.server,sys,os
from pathlib import Path
threading.Thread.start=lambda self:None
def wait_for_exit(server):
 Path(os.environ['FLOW_DATA_DIR'],'port').write_text(str(server.server_port))
 sys.stdin.read()
http.server.ThreadingHTTPServer.serve_forever=wait_for_exit
runpy.run_path('app.py',run_name='__main__')
"""
  with tempfile.TemporaryDirectory() as tmp:
   env=dict(os.environ,FLOW_DATA_DIR=tmp,FLOW_HOST='127.0.0.1',FLOW_PORT='0',FLOW_ADMIN_PORT='0',PYTHONIOENCODING='utf-8')
   cmd=[sys.executable,'-B','-c',script]
   def launch(*args):
    return subprocess.run(cmd+list(args),cwd=app.ROOT,env=env,input='',capture_output=True,encoding='utf-8',timeout=20)
   log=Path(tmp)/'startup.log'
   with log.open('wb') as output,subprocess.Popen(cmd,cwd=app.ROOT,env=env,stdin=subprocess.PIPE,stdout=output,stderr=output) as first:
    try:
     deadline=time.monotonic()+20
     port=Path(tmp)/'port'
     while not port.exists() or not port.stat().st_size:
      if first.poll() is not None or time.monotonic()>deadline:self.fail(log.read_text(encoding='utf-8'))
      time.sleep(.05)
     database=Path(tmp)/'flow.sqlite3'
     c=sqlite3.connect(database)
     try:
      c.execute("INSERT INTO users(username,password) VALUES('probe','hash')")
      c.execute("INSERT INTO lab_jobs(user_id,request_id,status,updated,lease,charged_day) VALUES(1,'live-request-01','pending',?,'live','2026-01-01')",(time.time(),))
      c.execute("INSERT INTO ai_usage(user_id,day,count) VALUES(1,'2026-01-01',1)")
      c.commit()
      env['FLOW_DATA_DIR']=os.path.join(tmp,'alias','..')
      bound=int(port.read_text())
      for candidate in (bound,bound+1 if bound<65535 else bound-1):
       env['FLOW_PORT']=str(candidate)
       second=launch()
       self.assertNotEqual(second.returncode,0)
       self.assertIn('无法获取 Flow 服务锁',second.stderr)
      env['FLOW_PORT']='0'
      self.assertIn('没有找到这个账号',launch('--reset-link','missing').stderr)
      self.assertEqual(c.execute('SELECT count FROM ai_usage WHERE user_id=1').fetchone(),(1,))
      self.assertEqual(c.execute('SELECT status,lease,charged_day FROM lab_jobs').fetchone(),('pending','live','2026-01-01'))
     finally:c.close()
    finally:
     first.communicate(timeout=20)
   self.assertEqual(first.returncode,0)
   restart=launch()
   self.assertEqual(restart.returncode,0,restart.stderr)
   c=sqlite3.connect(database)
   try:
    self.assertEqual(c.execute('SELECT count FROM ai_usage WHERE user_id=1').fetchone(),(0,))
    status,lease,day=c.execute('SELECT status,lease,charged_day FROM lab_jobs').fetchone()
    self.assertEqual((status,day),('failed',None));self.assertNotEqual(lease,'live')
   finally:c.close()

class ReliabilityTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=patch.object(app,'DB',Path(self.tmp.name)/'test.db');self.p.start();app.init();self.c=app.db()
  self.c.executemany('INSERT INTO users(username,password) VALUES(?,?)',[('one','hash'),('two','hash')]);self.c.commit()
 def tearDown(self):self.c.close();self.p.stop();self.tmp.cleanup()
 def profile(self):
  self.c.execute('INSERT INTO coach_profiles VALUES(?,?,?,?,?,?,?)',(1,'工作邮件','旅行',10,json.dumps({'band':'A2','scores':{},'label':'建议起步'}),time.time(),time.time()));self.c.commit()
 def test_fifo_queue_has_no_cross_user_blocking(self):
  first=ai_jobs.enter(8001);other=ai_jobs.enter(8002);order=[]
  def worker(label):
   ticket=ai_jobs.enter(8001);order.append(label);ai_jobs.leave(ticket)
  a=threading.Thread(target=worker,args=('a',));b=threading.Thread(target=worker,args=('b',));a.start()
  until=time.monotonic()+2
  while len(ai_jobs.QUEUES[8001])<2 and time.monotonic()<until:time.sleep(.005)
  b.start()
  while len(ai_jobs.QUEUES[8001])<3 and time.monotonic()<until:time.sleep(.005)
  ai_jobs.leave(first);ai_jobs.leave(other);a.join(2);b.join(2)
  self.assertEqual(order,['a','b']);self.assertNotIn(8001,ai_jobs.QUEUES)
 def test_queue_timeout_cleans_its_ticket(self):
  handle=ai_jobs.enter(8003)
  try:
   with self.assertRaises(TimeoutError):ai_jobs.enter(8003,timeout=.02)
   self.assertEqual(len(ai_jobs.QUEUES[8003]),1)
  finally:ai_jobs.leave(handle)
 def test_lease_fences_stale_result(self):
  def invoke():
   self.c.execute("UPDATE lab_jobs SET lease='replacement' WHERE request_id='lease-fence-0001'");self.c.commit();return '{"reply":"old"}','stop'
  with patch.object(lab,'ai_enabled',return_value=True):out,status=lab.run_job(self.c,1,'lease-fence-0001','test','','',{},invoke,lambda x:x)
  self.assertEqual(status,409);self.assertEqual(self.c.execute("SELECT result FROM lab_jobs WHERE request_id='lease-fence-0001'").fetchone()[0],'')
 def test_lease_renews_only_matching_attempt(self):
  self.c.execute("INSERT INTO lab_jobs(user_id,request_id,status,updated,lease) VALUES(1,'lease-renew-0001','pending',0,'mine')");self.c.commit()
  with ai_jobs.renewing(self.c,'lab_jobs',1,'lease-renew-0001','mine',interval=.01):
   until=time.monotonic()+1
   while self.c.execute("SELECT updated FROM lab_jobs WHERE request_id='lease-renew-0001'").fetchone()[0]==0 and time.monotonic()<until:time.sleep(.01)
  self.assertGreater(self.c.execute("SELECT updated FROM lab_jobs WHERE request_id='lease-renew-0001'").fetchone()[0],0)
 def test_failed_hint_does_not_mark_support_and_context_is_specific(self):
  self.profile();pack=lab.pack_for(self.c,1,'campus-a2');selected=pack['body'].split('.')[0]
  data={'kind':'material','target':'campus-a2','skill':'writing','question':'这个短句怎么表达？','selected':selected,'answer':'I like a book.','request_id':'hint-failure-0001'}
  with patch.object(lab,'ai_enabled',return_value=True),patch.object(help_service,'request_model',side_effect=TimeoutError()) as model:
   out,status=help_service.help(self.c,1,data)
  self.assertEqual(status,504);self.assertIsNone(self.c.execute('SELECT * FROM studio_support').fetchone())
  sent=json.loads(model.call_args.args[0][1]['content']);self.assertEqual(sent['answer'],'I like a book.');self.assertEqual(sent['learner']['goal'],'工作邮件');self.assertEqual(sent['selected'],selected)
  with self.assertRaises(ValueError):help_service.help(self.c,1,dict(data,selected='not in this material'))
 def test_delivered_partial_hint_marks_support_even_if_json_later_invalid(self):
  def invoke(messages):ai_stream.emit({'type':'preview','text':'试着先想主语。'});return 'bad json','stop'
  with patch.object(lab,'ai_enabled',return_value=True),patch.object(help_service,'request_model',side_effect=invoke),ai_stream.observe(lambda e:None):
   out,status=help_service.help(self.c,1,{'kind':'material','target':'campus-a2','skill':'reading','request_id':'hint-partial-0001'})
  self.assertEqual(status,502);self.assertEqual(self.c.execute('SELECT assisted FROM studio_support').fetchone()[0],1)
 def test_progressive_priorities_hide_answers_and_memories(self):
  raw='{"strength":"Good","priorities":[{"issue":"Verb","evidence":"I goes","suggestion":"Use go'
  visible=ai_stream.preview(raw);self.assertIn('Verb',visible);self.assertIn('Use go',visible)
  self.assertNotIn('SECRET',ai_stream.preview('{"memory_updates":[{"suggestion":"SECRET"}],"questions":[{"answer":"SECRET"}]}'))
 def test_pinned_old_memory_survives_newer_memories_and_context_pruning(self):
  self.profile()
  for i in range(16):self.c.execute('INSERT INTO coach_memories(user_id,kind,text,evidence,pinned,created) VALUES(1,?,?,?,?,?)',('preference','旧偏好-'+str(i),'用户原文',int(i==0),time.time()))
  self.c.commit();memories=coach.select_memories(self.c,1,'继续学习');self.assertEqual(memories[0]['text'],'旧偏好-0')
  context=coach.prompt_context(self.c,1,'请继续');self.assertIn('旧偏好-0',context[0]['content']);self.assertLess(sum(len(m['content']) for m in context),8000)
  old=memories[0]['id']
  with self.assertRaises(ValueError):coach.post(self.c,2,'/api/coach/memory/pin',{'id':old,'pinned':False})
 def test_five_word_chat_does_not_complete_writing_mission(self):
  self.profile();self.c.execute("INSERT INTO coach_missions(id,user_id,chapter,skill,title,instruction,pack,minutes,created) VALUES('writing-m',1,1,'writing','写工作邮件','Write a polite work request.','campus-a2',5,?)",(time.time(),));self.c.commit()
  raw={'reply':'请写出自己的请求。','turn_summary':'讨论任务','memory_updates':[],'observations':[],'missions':[]}
  with patch.object(lab,'ai_enabled',return_value=True),patch('chat_service.request_model',return_value=(json.dumps(raw),'stop')):
   out,status=coach.chat(self.c,1,{'message':'one two three four five six','request_id':'writing-chat-0001','mission':'writing-m'})
  self.assertEqual(status,200);self.assertEqual(self.c.execute("SELECT status FROM coach_missions WHERE id='writing-m'").fetchone()[0],'active')
 def test_calibration_requires_distinct_learners_and_is_not_ai_grading(self):
  from event_service import record
  for i in range(1,22):
   if i>2:self.c.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(i,'u'+str(i),'hash'))
   record(self.c,i,'skill:reading','calibration-'+str(i),'comprehension','campus-a2','campus-a2',i%2,False,'rule')
  self.c.commit();stats=insights.material(self.c,1,'campus-a2');self.assertTrue(stats['calibrated']);self.assertEqual(stats['learners'],21);self.assertNotIn('user_id',stats)
  self.assertEqual(insights.expression(self.c,2)['writing']['works'],0)
 def test_vertex_audio_uses_native_inline_data_and_adc_token(self):
  audio={'mime_type':'audio/webm','data':base64.b64encode(b'\x1aE\xdf\xa3'+b'x'*40).decode()}
  payload={'candidates':[{'content':{'parts':[{'text':'Hello'}]},'finishReason':'STOP'}]}
  with patch.dict(os.environ,{'FLOW_AI_PROVIDER':'vertex','FLOW_AI_MODEL':'google/test-model','GOOGLE_CLOUD_PROJECT':'test-project'}),patch.object(chat_service,'vertex_connection',return_value=('https://not-used.invalid','private-token')),patch('vertex_native.urllib.request.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())) as request:
   out=chat_service.request_model([{'role':'user','content':'Transcribe'}],audio=audio)
  self.assertEqual(out,('Hello','stop'));req=request.call_args.args[0];self.assertIn('/publishers/google/models/test-model:generateContent',req.full_url);self.assertEqual(json.loads(req.data)['contents'][0]['parts'][1]['inlineData']['data'],audio['data'])
 def test_config_error_is_actionable_not_output_format_failure(self):
  from vertex_auth import AIConfigurationError
  with patch.object(lab,'ai_enabled',return_value=True):out,status=lab.run_job(self.c,1,'configuration-error-01','test','','',{},lambda:(_ for _ in ()).throw(AIConfigurationError()),lambda x:x)
  # 2026-11-25: the learner reads a plain sentence (the cause, a missing service, goes to the log for whoever runs the site)
  self.assertEqual(status,503);self.assertIn('用不了',out['error']);self.assertNotIn('管理员',out['error']);self.assertNotIn('输出不完整',out['error'])
 def test_task_review_rejects_invented_quote_and_disputes_are_owner_scoped(self):
  raw={'strength':'Clear','priorities':[],'revision':'I like books.','next_question':'Why?','links':[],'task_check':{'on_task':True,'evidence':'invented quotation','reason':'判断'}}
  data={'pack':'campus-a2','skill':'writing','answer':'I like books.','request_id':'quoted-review-0001'}
  with patch.object(lab,'ai_enabled',return_value=True),patch.object(lab,'request_model',return_value=(json.dumps(raw),'stop')):
   out,status=lab.feedback(self.c,1,data)
  self.assertEqual(status,502)
  raw['task_check']['evidence']='I like books.'
  with patch.object(lab,'ai_enabled',return_value=True),patch.object(lab,'request_model',return_value=(json.dumps(raw),'stop')):
   out,status=lab.feedback(self.c,1,data)
  self.assertEqual(status,200)
  # 对 AI 批改提异议 is closed (no page or app calls it; D2 2026-11-27): nothing new is kept
  self.assertEqual(lab.post(self.c,1,'/api/lab/feedback/dispute',{'request_id':data['request_id'],'correction':'我不是这个意思'})[1],410)
  self.assertIsNone(self.c.execute('SELECT 1 FROM feedback_disputes').fetchone())
  self.assertIsNone(self.c.execute("SELECT 1 FROM teaching_corrections WHERE kind='feedback'").fetchone())
 def test_cancelled_queued_request_never_gets_a_model_turn(self):
  with self.assertRaises(ConnectionAbortedError):ai_jobs.enter(8004,cancelled=lambda:True)
  self.assertNotIn(8004,ai_jobs.QUEUES)
 def test_vertex_audio_stream_stops_on_finish_and_never_emits_thoughts(self):
  audio={'mime_type':'audio/webm','data':base64.b64encode(b'\x1aE\xdf\xa3'+b'x'*40).decode()}
  class Stream(Reply):
   def __iter__(self):
    yield ('data: '+json.dumps({'candidates':[{'content':{'parts':[{'text':'SECRET','thought':True},{'text':'{"reply":"Hello"}'}]},'finishReason':'STOP'}]})+'\n').encode();yield b'\n'
    raise AssertionError('Must stop at terminal candidate, not wait for EOF')
  events=[]
  with patch.dict(os.environ,{'FLOW_AI_PROVIDER':'vertex','FLOW_AI_MODEL':'google/test-model','GOOGLE_CLOUD_PROJECT':'test-project','FLOW_AI_AUDIO':'1'}),patch.object(chat_service,'vertex_connection',return_value=('https://not-used.invalid','private-token')),patch('vertex_native.urllib.request.urlopen',return_value=Stream(b'')),ai_stream.observe(events.append):
   out=chat_service.request_model([{'role':'user','content':'Transcribe'}],audio=audio);self.assertTrue(lab.audio_enabled())
  self.assertEqual(out,('{"reply":"Hello"}','stop'));self.assertNotIn('SECRET',str(events))
 def test_restart_then_retry_fences_late_failure_and_refunds_once(self):
  import ai_quota
  import chat_service
  for _ in range(2):
   self.assertIsNone(chat_service.reserve(self.c,1,'test'))
  self.c.commit()
  rid='recover-once-001'
  saved=[]
  def run(c,invoke):
   return lab.run_job(c,1,rid,'test','','',{},invoke,dict,mark_replay=True,on_complete=lambda r,k:saved.append(k))
  def late():
   with app.db() as second:
    self.assertEqual(run(second,lambda:None)[1],409)
    ai_jobs.recover_interrupted(second)
    ai_jobs.recover_interrupted(second)
    self.assertEqual(ai_quota.used(second,1),2)
    self.assertEqual(run(second,lambda:('{"reply":"new"}','stop'))[1],200)
   raise TimeoutError()
  with patch.object(lab,'ai_enabled',return_value=True):
   run(self.c,late)
   self.assertTrue(run(self.c,lambda:None)[0]['replayed'])
  self.assertEqual(saved,[rid])
  self.assertEqual(ai_quota.used(self.c,1),3)
  self.assertEqual(self.c.execute("SELECT count FROM ai_usage_kind WHERE user_id=1 AND kind='test'").fetchone()[0],3)

 def test_expired_lease_can_be_replaced_at_the_personal_limit(self):
  import ai_quota
  def run(invoke):
   return lab.run_job(self.c,1,'expire-retry-0001','test','','',{},invoke,dict)
  def old():
   self.c.execute("UPDATE lab_jobs SET updated=0 WHERE user_id=1")
   self.c.commit()
   self.assertEqual(run(lambda:('{"reply":"new"}','stop'))[1],200)
   return '{"reply":"old"}','stop'
  with patch.object(lab,'ai_enabled',return_value=True),patch.object(ai_quota,'usual_limit',return_value=1):
   self.assertEqual(run(old)[1],409)
   self.assertEqual(run(lambda:None)[0]['result']['reply'],'new')
   self.assertEqual(ai_quota.used(self.c,1),1)

 def test_restart_clears_orphan_pending_and_fences_previous_attempt(self):
  self.c.execute("INSERT INTO lab_jobs(user_id,request_id,status,lease) VALUES(1,'restart-request-01','pending','old')")
  self.c.commit();ai_jobs.recover_interrupted(self.c)
  row=self.c.execute("SELECT status,lease,error FROM lab_jobs WHERE request_id='restart-request-01'").fetchone()
  self.assertEqual(row['status'],'failed');self.assertNotEqual(row['lease'],'old');self.assertIn('重试同一次',row['error'])

if __name__=='__main__':unittest.main()
