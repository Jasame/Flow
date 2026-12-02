import unittest,tempfile,sys,time,json,os,base64,sqlite3,io
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app,lab_service as lab,chat_service as chat,studio_setup
from audio_validation import validate_audio
from content_v06 import material,PACKS
FEEDBACK={'strength':'You made your request clear.','priorities':[{'issue':'Use a polite request','evidence':'give me','suggestion':'Try could you ...'}],'revision':'Could you tell me when breakfast starts?','next_question':'What else would you like to ask?'}
class LabTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=patch.object(app,'DB',Path(self.tmp.name)/'lab.db');self.p.start();app.init();self.c=app.db()
  for name in ['learner','other']:self.c.execute('INSERT INTO users(username,password) VALUES(?,?)',(name,'hash'))
  self.c.commit();self.env=patch.dict(os.environ,{'FLOW_AI_PROVIDER':'openai','FLOW_AI_KEY':'fake-test-key','FLOW_AI_MODEL':'test-model','FLOW_AI_DAILY_LIMIT':'100','FLOW_AI_AUDIO':'1'});self.env.start()
 def tearDown(self):self.c.close();self.env.stop();self.p.stop();self.tmp.cleanup()
 def post(self,path,data,uid=1):return lab.post(self.c,uid,'/api/lab/'+path,data)
 def get(self,path='',query=None,uid=1):return lab.get(self.c,uid,'/api/lab'+path,query or {})
 def feedback(self,**extra):return {'pack':'travel-a2','skill':'speaking','answer':'give me a room','request_id':'lab-feedback-001',**extra}
 def test_original_materials_and_answer_hiding(self):
  d,status=self.get();self.assertEqual(status,200);self.assertEqual(len(d['packs']),154+len(__import__('content_v50').v5_materials()))
  for row in PACKS:
   p=material(row);lab.validate_pack(p)
   for q in p['questions']:self.assertIn(q['evidence'],p['body'])
   d,status=self.get('/pack',{'id':[p['id']]});self.assertEqual(status,200)
   self.assertNotIn('answer',d['pack']['questions'][0]);self.assertTrue(d['pack']['sentences'])
  self.assertEqual(self.post('profile',{'level':'B2','theme':'travel','focus':'writing'})[1],200)
  self.assertEqual(self.get()[0]['profile']['level'],'B2')
 def test_comprehension_dictation_and_request_replay(self):
  p=lab.pack_for(self.c,1,'travel-a2');data={'pack':p['id'],'skill':'reading','choices':[q['answer'] for q in p['questions']],'save_id':'lab-reading-001'}
  a,status=self.post('comprehension',data);self.assertEqual(status,200);self.assertTrue(all(q['correct'] for q in a['details']['results']))
  b,status=self.post('comprehension',data);self.assertEqual(a,b)
  self.assertEqual(self.post('comprehension',{**data,'choices':[0,0]})[1],409)
  target=lab.dictation_line(p)
  d,status=self.post('dictation',{'pack':p['id'],'skill':'listening','answer':target.upper(),'save_id':'lab-listening-001'});self.assertEqual(status,200);self.assertEqual(d['details']['accuracy'],100)
  self.assertIn('不代表听力',d['details']['note'])
  self.assertEqual(self.get('/history',uid=2)[0]['items'],[])
 def test_dictation_takes_the_other_spelling(self):
  # 英式、美式拼法都算对 (spelling.py): center for the line's centre is written right, and said under variants
  p=lab.pack_for(self.c,1,'travel-a2')
  with patch.object(lab,'dictation_line',return_value='The colour of the city centre changed.'):
   d,status=self.post('dictation',{'pack':p['id'],'skill':'listening','answer':'the color of the city center changed','save_id':'lab-listening-var'})
   self.assertEqual(status,200);self.assertEqual(d['details']['accuracy'],100)
   self.assertEqual(d['details']['variants'],[{'position':2,'expected':'colour','written':'color'},{'position':6,'expected':'centre','written':'center'}])
   self.assertEqual(d['details']['diff'],{'missing':[],'replaced':[],'extra':[]})
   d,status=self.post('dictation',{'pack':p['id'],'skill':'listening','answer':'the colour of the city centr changed','save_id':'lab-listening-var2'})
   self.assertEqual(d['details']['diff']['replaced'],[{'position':6,'expected':'centre','written':'centr'}])
 def test_draft_feedback_idempotence_and_versions(self):
  d=self.feedback();self.post('draft',{'pack':d['pack'],'skill':d['skill'],'answer':d['answer']})
  self.assertEqual(self.get('/pack',{'id':[d['pack']]})[0]['drafts'][0]['answer'],d['answer'])
  self.assertEqual(self.get('/pack',{'id':[d['pack']]},uid=2)[0]['drafts'],[])
  with patch.object(lab,'request_model',return_value=(json.dumps(FEEDBACK),'stop')) as model:
   out,status=self.post('feedback',d);self.assertEqual(status,200)
   self.assertEqual(self.post('feedback',d)[0],out);self.assertEqual(model.call_count,1)
  saved,status=self.post('save',{'pack':d['pack'],'skill':d['skill'],'answer':d['answer'],'feedback_request':d['request_id'],'save_id':'lab-save-original'});self.assertEqual(status,200)
  with self.assertRaises(ValueError):self.post('save',{'pack':d['pack'],'skill':d['skill'],'answer':'changed','feedback_request':d['request_id'],'save_id':'lab-save-bad-001'})
  revised,status=self.post('save',{'pack':d['pack'],'skill':d['skill'],'answer':'Could you give me a room?','parent':saved['id'],'save_id':'lab-save-revision'});self.assertEqual(status,200)
  self.assertEqual(self.get('/history')[0]['report']['revisions'],1)
  with self.assertRaises(ValueError):self.post('save',{'pack':d['pack'],'skill':d['skill'],'answer':'other','parent':saved['id'],'save_id':'lab-save-cross-01'},uid=2)
 def test_private_generation_and_history_redaction(self):
  raw=material(PACKS[0]);data={'level':'A2','theme':'campus','request_id':'lab-generated-001'}
  with patch.object(lab,'request_model',return_value=(json.dumps(raw),'stop')) as model:
   out,status=self.post('generate',data);self.assertEqual(status,200);self.assertNotIn('answer',out['result']['questions'][0]);pid=out['result']['id']
   self.assertEqual(self.post('generate',data)[0]['result']['id'],pid);self.assertEqual(model.call_count,1)
  self.assertNotIn(pid,[p['id'] for p in self.get(uid=2)[0]['packs']])
  with self.assertRaises(ValueError):self.get('/pack',{'id':[pid]},uid=2)
  self.assertNotIn('answer',self.get('/history')[0]['jobs'][0]['result']['questions'][0])
 def test_shared_quota_pending_failure_and_retry(self):
  d=self.feedback();day=time.strftime('%Y-%m-%d',time.gmtime());self.c.execute('INSERT INTO ai_usage VALUES(?,?,100)',(1,day));self.c.commit()
  with patch.object(lab,'request_model') as model:self.assertEqual(self.post('feedback',d)[1],429);model.assert_not_called()
  self.c.execute('UPDATE ai_usage SET count=0');self.c.commit()
  with patch.object(lab,'request_model',return_value=('not-json','stop')):self.assertEqual(self.post('feedback',d)[1],502)
  self.assertEqual(self.get('/history')[0]['jobs'][0]['status'],'failed')
  with patch.object(lab,'request_model',return_value=(json.dumps(FEEDBACK),'stop')):self.assertEqual(self.post('feedback',d)[1],200)
  self.assertIsNone(chat.remaining(self.c,1))
  self.c.execute("UPDATE lab_jobs SET status='pending',updated=?",(time.time(),));self.c.commit()
  with patch.object(chat,'request_model') as model:
   self.assertEqual(chat.chat(self.c,1,{'topic':'tense','message':'hello','request_id':'chat-during-lab-01'})[1],409);model.assert_not_called()
  with patch.dict(os.environ,{'FLOW_AI_KEY':''}):self.assertEqual(self.post('feedback',self.feedback(request_id='lab-offline-0001'))[1],503)
 def test_audio_in_memory_and_binding(self):
  audio={'mime_type':'audio/webm','data':base64.b64encode(b'\x1aE\xdf\xa3'+b'x'*40).decode()};result={**FEEDBACK,'transcript':'Could you tell me when breakfast starts?'}
  with patch.object(lab,'request_model',return_value=(json.dumps(result),'stop')) as model:
   out,status=self.post('audio',self.feedback(audio=audio));self.assertEqual(status,200);self.assertEqual(model.call_args.kwargs['audio'],audio)
  row=dict(self.c.execute('SELECT * FROM lab_jobs').fetchone());self.assertNotIn(audio['data'],json.dumps(row))
  self.assertEqual(self.post('save',{'pack':'travel-a2','skill':'speaking','answer':result['transcript'],'feedback_request':'lab-feedback-001','save_id':'lab-audio-save-001'})[1],200)
  for bad in [{'mime_type':'audio/wav','data':audio['data']},{'mime_type':'audio/webm','data':'!'*24},{'mime_type':'audio/webm','data':'x'*2000004}]:
   with self.assertRaises(ValueError):validate_audio(bad)
  with patch.dict(os.environ,{'FLOW_AI_AUDIO':'0'}):self.assertEqual(self.post('audio',self.feedback(audio=audio,request_id='audio-offline-01'))[1],503)
 def test_word_review_ownership_and_early_repetition(self):
  item={'term':'reliable','meaning':'可靠的','example':'A reliable plan helps.'};self.assertEqual(self.post('word',item)[1],200)
  self.post('word',item);words=self.get('/words')[0]['items'];self.assertEqual(len(words),1);word=words[0]
  self.assertEqual(self.post('word/review',{'id':word['id'],'rating':'remembered'},uid=2)[1],404)
  self.post('word/review',{'id':word['id'],'rating':'remembered'});self.assertEqual(self.get('/words')[0]['items'][0]['stage'],0)
  self.c.execute('UPDATE wordbook SET due=0');self.c.commit();self.post('word/review',{'id':word['id'],'rating':'remembered'});self.assertEqual(self.get('/words')[0]['items'][0]['stage'],1)
  self.post('word/review',{'id':word['id'],'rating':'again'});self.assertEqual(self.get('/words')[0]['items'][0]['stage'],0)
 def test_proxy_configuration_scope(self):
  source='server { server_name flowlang.cn www.flowlang.cn; location / { proxy_pass http://127.0.0.1:8090; } }'
  modified=studio_setup.update_vhost(source);self.assertIn(str(studio_setup.EXTENSION),modified);self.assertEqual(studio_setup.update_vhost(modified),modified)
  self.assertIn('proxy_request_buffering off;',studio_setup.ROUTE);self.assertIn('client_body_buffer_size 3m;',studio_setup.ROUTE)
  with self.assertRaises(ValueError):studio_setup.update_vhost(source.replace('flowlang.cn','other.example'))
class SplitTests(unittest.TestCase):
 """lab_service, daily_service and practice_service split a text as next_service.sentences does (no break after Mr.,
 0018); every built-in material is run through the old split and the new one. The narration was recorded on
 next_service's split (tools/gen_audio.py), which is now everyone's; the one thing kept on the old split is a pack's
 dictation_index, so where a material's split changed its dictation line is still the line it was."""
 OLD=staticmethod(lambda b:[s.strip() for s in __import__('re').split(r'(?<=[.!?])\s+',b) if s.strip()])
 def test_every_built_in_material_through_the_old_and_the_new_split(self):
  import next_service as nx,practice_service as ps
  from content_v50 import all_materials
  changed,moved={},[]
  for p in all_materials():
   old,new=self.OLD(p['body']),lab.sentences(p['body'])
   self.assertEqual(new,nx.sentences(p['body']),p['id'])  # the pages' and the narration's split
   self.assertEqual(' '.join(new).split(),' '.join(old).split(),p['id'])  # cut in other places, nothing lost or added
   if old!=new:
    changed[p['id']]=(len(old),len(new))
    di=p.get('dictation_index')
    if isinstance(di,int) and (di>=len(new) or new[di]!=old[di]):moved.append(p['id'])
   if isinstance(p.get('dictation_index'),int):
    lab.validate_pack(json.loads(json.dumps({k:p[k] for k in ('title','body','level','theme','speaking','writing','questions','vocabulary','dictation_index')})))
    self.assertEqual(lab.dictation_line(p),old[p['dictation_index']],p['id'])  # kept: the stored index still means the old line
   self.assertEqual(ps.metadata(p)['sentences'],len(new),p['id'])
  # which ones change (a quotation's closing mark, Mr. and the like): seen here when the corpus changes
  self.assertTrue(changed,'no built-in material changes its split: the old splitter can go')
  self.assertTrue(all(n!=o for o,n in changed.values()))
  self.assertTrue(set(moved)<=set(changed))
 def test_the_next_sites_dictation_index_is_the_same_sentence_in_its_split(self):
  # the translate tab picks its first sentence by dictation_index among the page's sentences (next_service's split);
  # the index counts the old split's, so next_service.material maps it: the sentence that holds the old one, or where
  # the new split cuts it at a quotation's end, its longest piece
  import next_service as nx
  from content_v50 import all_materials
  moved=0
  for p in all_materials():
   di=p.get('dictation_index')
   if not isinstance(di,int):continue
   old,new=self.OLD(p['body'])[di],nx.sentences(p['body'])
   k=nx.dictation_index(p['body'],di);self.assertIsNotNone(k,p['id'])
   if old in new[k]:continue  # holds it (the same sentence, or one the old split broke after Mr.)
   pieces=[x for x in new if x in old]
   self.assertIn(new[k],pieces,p['id']);self.assertEqual(len(new[k]),max(map(len,pieces)),p['id'])
   moved+=1
  self.assertTrue(moved)  # some are cut by the new split (quotations' ends)
  self.assertEqual(nx.dictation_index('He said, "Stop." Then he left the room. Bye.',1),2)
  self.assertEqual(nx.dictation_index('Hi Mr. Chen. See you.',2),1)
  self.assertIsNone(nx.dictation_index('One. Two.',5));self.assertIsNone(nx.dictation_index('One. Two.',None))
  with tempfile.TemporaryDirectory() as d,patch.object(app,'DB',Path(d)/'split.db'):
   app.init();c=app.db()
   p=next(x for x in all_materials() if x['id']=='v5-campus-b1-a-new-term-1')
   m,code=nx.material(c,None,p['id']);c.close();self.assertEqual(code,200)
   self.assertIn(self.OLD(p['body'])[p['dictation_index']].split(' Priya')[0],m['sentences'][m['dictation_index']])
  # the page uses it only where the original is shown: on the rewrite at the learner's level, the first good sentence
  js=(Path(app.ROOT)/'public'/'src'/'next'/'24-study-output.js').read_text(encoding='utf-8')
  self.assertIn("const at = !m.original || st.showOriginal ? m.dictation_index : -1;",js)
  self.assertIn("good.findIndex(([, i]) => i === at)",js)
 def test_mr_no_longer_breaks_a_sentence_in_the_other_splitters(self):
  import daily_service as ds
  body='Hi Mr. Chen, thanks for the notes. See you on Monday.'
  self.assertEqual(lab.sentences(body),['Hi Mr. Chen, thanks for the notes.','See you on Monday.'])
  self.assertEqual(ds.fit_quote('Hi Mr.  Chen, thanks for the notes',body),'Hi Mr. Chen, thanks for the notes.')  # a doubled space: the text's own sentence (the old split had none)
  self.assertEqual(__import__('practice_service').metadata({'id':'x','level':'B1','body':body})['sentences'],2)
if __name__=='__main__':unittest.main()
