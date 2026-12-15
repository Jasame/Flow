"""Append-only learning evidence. Rule checks, self ratings and AI opinions stay distinct."""
import json,sqlite3,time
DAY=86400
# G1's evidence contract (handoff-1215/G1-events.md §1, batch 1): what an answer was like, beside whether it was right.
# support 0–3 (evidence_rules.support_level), first (the learner's first answer to the item), family (rewrites of one
# question are one family), format, channel (tap|type|speech), ms (time to answer) and seen_answer (its answer shown
# before). NULL is unknown, never 0. Written on the 内测版 only (next_service.phase1()).
# item_exposures: an item given, help opened, an answer shown (180 days); item_ledger: each family's firsts, kept.
ATTEMPT_COLUMNS=(('support','INTEGER'),('first','INTEGER'),('family','TEXT'),('format','TEXT'),('channel','TEXT'),('ms','INTEGER'),('seen_answer','INTEGER'))

def schema(c):
 c.executescript('''CREATE TABLE IF NOT EXISTS learning_events(
 id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),node TEXT NOT NULL,source TEXT NOT NULL,
 kind TEXT NOT NULL,item TEXT NOT NULL,context TEXT NOT NULL DEFAULT '',correct INTEGER,assisted INTEGER,
 evaluator TEXT NOT NULL,details TEXT NOT NULL DEFAULT '{}',created REAL NOT NULL,
 UNIQUE(user_id,node,source));
 CREATE INDEX IF NOT EXISTS learning_event_node ON learning_events(user_id,node,id);
 CREATE INDEX IF NOT EXISTS learning_event_time ON learning_events(user_id,created);
 CREATE TABLE IF NOT EXISTS item_exposures(
 id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),item TEXT NOT NULL,family TEXT NOT NULL,
 event TEXT NOT NULL,level INTEGER,surface TEXT NOT NULL,version TEXT,op TEXT NOT NULL,created REAL NOT NULL,
 UNIQUE(user_id,op,item,event));
 CREATE INDEX IF NOT EXISTS item_exposures_user ON item_exposures(user_id,family,created);
 CREATE INDEX IF NOT EXISTS item_exposures_when ON item_exposures(created);
 CREATE TABLE IF NOT EXISTS item_ledger(
 user_id INTEGER NOT NULL REFERENCES users(id),family TEXT NOT NULL,
 first_issued REAL,first_revealed REAL,first_attempt REAL,max_support INTEGER,
 PRIMARY KEY(user_id,family));
 CREATE TABLE IF NOT EXISTS task_outcomes(
 id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),task TEXT NOT NULL,family TEXT NOT NULL,unit TEXT,
 attempt TEXT NOT NULL,goal_met INTEGER,target_used INTEGER,pragmatic_ok INTEGER,evaluator TEXT NOT NULL,
 rater TEXT NOT NULL DEFAULT '',created REAL NOT NULL,
 UNIQUE(user_id,attempt,evaluator,rater));
 CREATE TABLE IF NOT EXISTS next_switches(name TEXT PRIMARY KEY,at REAL NOT NULL);''')
 have={r[1] for r in c.execute('PRAGMA table_info(learning_events)')}
 for name,decl in ATTEMPT_COLUMNS:
  if name not in have:c.execute('ALTER TABLE learning_events ADD COLUMN '+name+' '+decl)
 # the first start of this site with assisted following support: from then on an answer counts by the new rule
 if on():
  c.execute("INSERT OR IGNORE INTO next_switches(name,at) VALUES('evidence',?)",(time.time(),))

def on():
 """Whether this site goes by the new rule (evidence_rules.ASSISTED_FROM_SUPPORT): the 内测版 only."""
 return __import__('evidence_rules').ASSISTED_FROM_SUPPORT and __import__('next_service').phase1()

def switched_at(c):
 """When this site went over to the new rule, None before that. What the old one said (旧标准下已验证, the old radar) is
 worked out from the records before it only: whoever began later never saw it (G1-rules §6.2)."""
 r=c.execute("SELECT at FROM next_switches WHERE name='evidence'").fetchone()
 return r[0] if r else None

def exposures_prune(c,now=None):
 """Once a day (ai_routes.tick): item_exposures rows older than ai_quota.JOB_KEEP_DAYS go (隐私和数据: 180 天).
 item_ledger stays with the account: it alone says whether an item is new to the learner."""
 keep=__import__('ai_quota').JOB_KEEP_DAYS
 n=c.execute('DELETE FROM item_exposures WHERE created<?',((now or time.time())-keep*DAY,)).rowcount
 c.commit()
 return n

def _note(c,uid,family,column,at,level=None):
 """One family's line in item_ledger: the earliest time of column (first_issued|first_revealed|first_attempt) and the
 most help it ever had. An answer sent late from a phone can move a first back, never forward."""
 c.execute(f'INSERT INTO item_ledger(user_id,family,{column},max_support) VALUES(?,?,?,?) ON CONFLICT(user_id,family) DO UPDATE SET '
 f'{column}=MIN(COALESCE({column},excluded.{column}),excluded.{column}),'
 'max_support=CASE WHEN excluded.max_support IS NULL THEN max_support ELSE MAX(COALESCE(max_support,0),excluded.max_support) END',(uid,family,at,level))

def expose(c,uid,event,surface,items,now=None,version=None,level=None):
 """items [(item, family)] or [(item, family, version)] given (issued), helped (support, with its level) or shown with
 the answer (revealed) on a surface: one row per item, version, surface, event and China-time day, and the family's
 first. An answer shown again the same day moves that row to the later time: "within 24 hours" goes by the last one
 (G1-events §3.4). 内测版 only, as 隐私和数据 says."""
 if not uid or not items or not __import__('next_service').phase1():return
 now=now or time.time();op=f'{surface}:{int((now+8*3600)//DAY)}'
 for item,family,*own in items:
  ver=own[0] if own else version  # in the op too: reworded the same day, the question was given in both wordings
  c.execute('INSERT INTO item_exposures(user_id,item,family,event,level,surface,version,op,created) VALUES(?,?,?,?,?,?,?,?,?) '
  "ON CONFLICT(user_id,op,item,event) DO UPDATE SET created=excluded.created WHERE event='revealed' AND excluded.created>created",
  (uid,item,family,event,level,surface,ver,op+(':'+ver if ver else ''),now))
  # offline: a copy kept on the phone, often put there by the app itself (99-boot.js) before anyone has read a line of
  # it. It was sent, not seen: no first in the ledger, and its answers count as shown once they are used (G1 12-15)
  if event!='support' and surface!='offline':_note(c,uid,family,'first_'+event,now)

ISSUE_WAIT=300
def issue(c,uid,surface,items,version=None):
 """expose(issued) for a GET: saved at once. A busy database must not cost the learner the page, nor the 15 seconds the
 app's connections wait for their turn: after ISSUE_WAIT ms it is left out."""
 if not uid or not items or not __import__('next_service').phase1():return
 wait=c.execute('PRAGMA busy_timeout').fetchone()[0];c.execute(f'PRAGMA busy_timeout={ISSUE_WAIT}')
 try:
  expose(c,uid,'issued',surface,items,version=version);c.commit()
 except sqlite3.OperationalError:c.rollback()
 finally:c.execute(f'PRAGMA busy_timeout={wait}')

def surface_of(c,uid,item,claimed):
 """Where an item was given, from the server's own records: the page's word counts only for a surface the item was
 given on within 24 hours (else the last one it was given on), so a page cannot lower the help an answer had. Nothing
 recorded (an older page, the 正式版): the page's word."""
 rows=c.execute("SELECT surface,created FROM item_exposures WHERE user_id=? AND item=? AND event='issued' ORDER BY created DESC,id DESC",(uid,item)).fetchall()
 near=[r[0] for r in rows if r[1]>time.time()-DAY] or [r[0] for r in rows[:1]]
 return claimed if not near or claimed in near else near[0]

def shown_lately(c,uid,family,now):
 """The family's answer was shown within the 24 hours before now, on any page."""
 return bool(c.execute("SELECT 1 FROM item_exposures WHERE user_id=? AND family=? AND event='revealed' AND created>=? AND created<? LIMIT 1",
 (uid,family,now-DAY,now)).fetchone())

def assisted(c,uid,family,old,support,now):
 """learning_events.assisted for an answer at now, wherever it is given (evidence_rules.assisted). old: what the page
 said. Ask before the answer itself goes on record: the reply shows it. 正式版: old, whatever the switch says; its rows
 keep no support (ASS-06, 09). Word cards do not come here: they go by support alone."""
 if not uid or not __import__('next_service').phase1():return old
 return __import__('evidence_rules').assisted(old,support,shown_lately(c,uid,family,now))

def answered_before(c,uid,family,now):
 """An answer to the family from before now in learning_events itself. 删除全部记录 empties item_ledger and leaves those
 rows, so a question answered once stays an old one (G1-events §2, NEW-11); a page opened since may have given it again."""
 return bool(c.execute('SELECT 1 FROM learning_events WHERE user_id=? AND family=? AND created<? LIMIT 1',(uid,family,now)).fetchone())

def firsts(c,uid,family,level,now,before=False):
 """(first, seen_answer) for an answer to a family at now, then the answer goes into item_ledger. before: an answer to
 it is in the records from before the ledger (its answer was shown then). An answer that arrives after a later one
 (kept on a phone offline) takes the first from it. 内测版 only: (None, None) elsewhere."""
 if not uid or not __import__('next_service').phase1():return None,None
 r=c.execute('SELECT first_attempt,first_revealed FROM item_ledger WHERE user_id=? AND family=?',(uid,family)).fetchone()
 tried=bool(r and r['first_attempt'] is not None and r['first_attempt']<now)
 before=not tried and (before or answered_before(c,uid,family,now))
 tried=tried or before
 seen=before or bool(r and r['first_revealed'] is not None and r['first_revealed']<now)
 _note(c,uid,family,'first_attempt',now,level)
 if not tried:
  c.execute('UPDATE learning_events SET first=0,seen_answer=CASE WHEN seen_answer IS NULL THEN NULL ELSE 1 END WHERE user_id=? AND family=? AND created>? AND first=1',
  (uid,family,now))
 return int(not tried),int(seen)

def record(c,uid,node,source,kind,item,context='',correct=None,assisted=None,evaluator='rule',details=None,created=None,
 support=None,first=None,family=None,format=None,channel=None,ms=None,seen_answer=None):
 n=lambda x:None if x is None else int(x)
 c.execute('INSERT OR IGNORE INTO learning_events(user_id,node,source,kind,item,context,correct,assisted,evaluator,details,created,'
 'support,first,family,format,channel,ms,seen_answer) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
 (uid,node,source,kind,item,context,n(correct),n(assisted),evaluator,json.dumps(details or {},ensure_ascii=False),time.time() if created is None else created,
 n(support),n(first),family,format,channel,n(ms),n(seen_answer)))

# Listening and speaking attempts (G1 batch 4) hang on nodes of their own, 'u:…'. Every reader that builds something a
# learner sees from learning_events leaves them out, so writing them changes no page: keep it that way.
def attempt(c,uid,node,source,kind,item,family,format,channel,support=None,correct=None,evaluator='ai',context='',
 answer_shown=False,created=None,details=None):
 """One answer: the row in learning_events and the family's line in item_ledger, in the caller's transaction. first:
 no earlier answer to this family; seen_answer (only for questions with an answer, answer_shown: the reply shows it, so
 it is on record as shown, G1-events §3.4): the answer had been given away before. Scores are not kept here: correct is
 None for anything a model or the learner judged."""
 now=time.time() if created is None else created
 if c.execute('SELECT 1 FROM learning_events WHERE user_id=? AND node=? AND source=?',(uid,node,source)).fetchone():return
 helped=1 if (support or 0)>=1 or shown_lately(c,uid,family,now) else None if support is None else 0  # as assisted() has it, switch or not
 first,seen=firsts(c,uid,family,support,now)
 if not answer_shown:seen=None
 record(c,uid,node,source,kind,item,context,correct,helped,evaluator,details,created=now,
  support=support,first=first,family=family,format=format,channel=channel,seen_answer=seen)
 if answer_shown:expose(c,uid,'revealed','listen' if kind=='gist' else kind,[(item,family)],now)

def issued(c,uid,item,family,surface,op):
 """A question given to the learner (item_exposures), once per op; the family's first time in item_ledger."""
 now=time.time()
 if not c.execute('INSERT OR IGNORE INTO item_exposures(user_id,item,family,event,surface,op,created) VALUES(?,?,?,?,?,?,?)',
  (uid,item,family,'issued',surface,op,now)).rowcount:return
 _note(c,uid,family,'first_issued',now)

def outcome(c,uid,task,family,attempt,goal_met,evaluator,unit=None,target_used=None,pragmatic_ok=None):
 """Did the task do its job (task_outcomes)? One row per attempt and judge; a later judgement replaces the earlier.
 target_used, pragmatic_ok: the line practised was said, and it fitted the scene (say_service); None is not known."""
 n=lambda x:None if x is None else int(bool(x))
 c.execute('INSERT INTO task_outcomes(user_id,task,family,unit,attempt,goal_met,target_used,pragmatic_ok,evaluator,created) VALUES(?,?,?,?,?,?,?,?,?,?) '
  'ON CONFLICT(user_id,attempt,evaluator,rater) DO UPDATE SET goal_met=excluded.goal_met,target_used=excluded.target_used,'
  'pragmatic_ok=excluded.pragmatic_ok,created=excluded.created',
  (uid,task,family,unit,attempt,n(goal_met),n(target_used),n(pragmatic_ok),evaluator,time.time()))

def grammar(c,uid,attempt,assisted=None,details=None):
 """Unknown hint state stays 'legacy'; a server-recorded attempt session supplies a known state."""
 r=c.execute('SELECT a.*,s.node FROM attempts a JOIN question_skill_attempts s ON s.attempt_id=a.id WHERE a.id=? AND a.user_id=?',(attempt,uid)).fetchone()
 if r:record(c,uid,r['node'],'grammar:'+str(r['id']),'choice',str(r['question_id']),'question:'+str(r['question_id']),bool(r['correct']),assisted,'rule' if assisted is not None else 'legacy',details=details,created=r['created'])

def checks(rows):
 """Structured, objectively graded checks. Legacy rows count as checks with unknown support."""
 return [r for r in rows if r['correct'] is not None and r['evaluator'] in ('rule','legacy')]

def studio(c,uid,work_id):
 r=c.execute('SELECT w.*,p.content FROM lab_work w JOIN lab_packs p ON p.id=w.pack WHERE w.id=? AND w.user_id=?',(work_id,uid)).fetchone()
 if not r:return
 p=json.loads(r['content']);d=json.loads(r['details']);source='studio:'+str(work_id);kind=d.get('kind')
 context=__import__('practice_service').family(p)
 # Comprehension checks apply to the material, never certify all associated grammar.
 # Dictation is word recall and spelling, kept on its own node so it never stands in for listening comprehension.
 if kind=='comprehension':
  results=d.get('results',[]);node='skill:'+r['skill']
  record(c,uid,node,source,'comprehension',r['pack'],context,all(x['correct'] for x in results),d.get('assisted'),'rule',{'work':work_id,'kind':kind,'total':len(results),'correct':sum(bool(x['correct']) for x in results),'support':d.get('support')},r['created'])
 elif kind=='dictation':
  record(c,uid,'skill:dictation',source,'dictation',r['pack'],context,d.get('accuracy')==100,d.get('assisted'),'rule',{'work':work_id,'kind':kind,'accuracy':d.get('accuracy'),'missing':len(d.get('diff',{}).get('missing',[])),'replaced':len(d.get('diff',{}).get('replaced',[])),'extra':len(d.get('diff',{}).get('extra',[])),'note':'听写只说明逐词回忆与拼写，不代表听力理解'},r['created'])
 else:
  record(c,uid,'skill:'+r['skill'],source,'expression' if kind=='work' else 'practice',r['pack'],context,None,d.get('assisted'),'practice',{'work':work_id,'kind':kind},r['created'])
 from content_v07 import metadata
 for n in metadata(p)['grammar']:record(c,uid,n,source,'exposure',r['pack'],r['pack'],evaluator='practice',details={'skill':r['skill'],'work':work_id},created=r['created'])

def reclassify_dictation(c):
 """Map earlier dictation rows (stored as listening comprehension) to the dictation node.
 Only rows whose own details say kind=dictation are moved; the original placement is kept in details."""
 moved=0
 for r in c.execute("SELECT id,details FROM learning_events WHERE node='skill:listening' AND kind='comprehension' AND details LIKE '%dictation%'").fetchall():
  d=json.loads(r['details'])
  if d.get('kind')!='dictation':continue
  d['reclassified']={'from_node':'skill:listening','from_kind':'comprehension','policy':'flow-evidence-3.0'}
  if c.execute('UPDATE OR IGNORE learning_events SET node=?,kind=?,details=? WHERE id=?',('skill:dictation','dictation',json.dumps(d,ensure_ascii=False),r['id'])).rowcount:moved+=1
 return moved


def state(c,uid,node):
 rows=[dict(r) for r in c.execute('SELECT * FROM learning_events WHERE user_id=? AND node=? ORDER BY created,id',(uid,node))]
 return summarize(node,rows)

def skipped(r):
 """A starting-check question the learner chose to skip. The row stays (append-only) but it is not practice."""
 try:return r['kind']=='placement' and r['correct'] is None
 except (KeyError,IndexError):return False

def summarize(node,rows):
 rows=[r for r in rows if not skipped(r)]
 verified=checks(rows)
 independent=[r for r in verified if r['assisted']==0 and r['correct']==1]
 distinct={r['item'] for r in independent};delayed=[];transfer=[];anchors=[];seen_sources=set()
 for r in independent:
  if r['source'] in seen_sources:continue
  seen_sources.add(r['source'])
  compatible=[p for p in anchors if not node.startswith('sense:') or p['kind']==r['kind']]
  if compatible and compatible[0]['created']<=r['created']-DAY:delayed.append(r)
  if any(p['context']!=r['context'] and p['created']<=r['created']-DAY for p in compatible):transfer.append(r)
  if not compatible or len(compatible)==1 and compatible[0]['context']!=r['context']:anchors.append(r)
 status='待建立' if not rows else '待验证'
 if independent:status='独立完成' if len(distinct)>=2 else '独立完成一次'
 if delayed:status='延迟记得'
 if transfer:status='迁移已有证据'
 if verified and not verified[-1]['correct']:status='需要巩固'
 elif verified and verified[-1]['assisted']==1 and not delayed:status='提示后完成'
 return {'node':node,'state':status,'events':len(rows),'verified':len(verified),'independent':len(independent),'distinct':len(distinct),'delayed':len(delayed),'transfer':len(transfer),'self_ratings':sum(r['evaluator']=='self' for r in rows),'ai_observations':sum(r['evaluator']=='ai' for r in rows),'exposures':sum(r['kind']=='exposure' for r in rows),'last':rows[-1]['created'] if rows else None,'evidence':[{'id':r['id'],'kind':r['kind'],'item':r['item'],'context':r['context'],'correct':r['correct'],'assisted':r['assisted'],'evaluator':r['evaluator'],'created':r['created'],'details':json.loads(r['details'])} for r in rows[-8:][::-1]],'note':'状态是规则汇总，不是能力概率。延迟验证至少间隔24小时；迁移证据限定于新题或新语境中的结构化练习。自评与AI意见不等同于客观通过。'}

def report(c,uid):
 now=time.time();rows=[dict(r) for r in c.execute("SELECT node,correct,assisted,evaluator,created FROM learning_events WHERE user_id=? AND node NOT LIKE 'u:%' ORDER BY id",(uid,))]
 nodes={r['node'] for r in rows};states=[state(c,uid,n) for n in nodes];days=[]
 # A readable name for each node (3.6.2); the id stays the fallback.
 for st in states:
  t=c.execute('SELECT title FROM kg_nodes WHERE id=?',(st['node'],)).fetchone()
  st['title']=t[0] if t else st['node']
 for i in range(6,-1,-1):
  from datetime import datetime,timedelta,timezone
  day=(datetime.now(timezone(timedelta(hours=8))).date()-timedelta(days=i)).isoformat()
  matches=[r for r in rows if datetime.fromtimestamp(r['created'],timezone(timedelta(hours=8))).date().isoformat()==day]
  objective=[r for r in matches if r['correct'] is not None and r['assisted']==0 and r['evaluator']=='rule']
  days.append({'day':day,'events':len(matches),'independent_checks':len(objective),'correct':sum(r['correct'] for r in objective)})
 return {'events':len(rows),'nodes':len(nodes),'independent':sum(s['independent'] for s in states),'delayed':sum(s['delayed'] for s in states),'transfer':sum(s['transfer'] for s in states),'needs_review':sum(s['state']=='需要巩固' for s in states),'days':days,'states':states,'note':'记录反映已观察到的表现；不承诺学习效果，也不把重复练习、AI反馈和独立验证混为一谈。'}
