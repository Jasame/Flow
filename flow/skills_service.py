"""Flow's learner model: one ability profile, one mistake book, a daily path and a weekly report.

Every practice the learner does leaves a skill event (0..1 score, the material's level): comprehension
questions, dictation, shadowing, AI-checked writing, retelling, dialogue, essays, translation and
pronunciation. From these the profile estimates a CEFR level per skill and the home page adapts:
which level to read at, which output task to do today, and which grammar to meet next.

Mistakes (a wrong answer, a corrected phrase in writing, a sound the AI flagged) become cards in the
same FSRS queue as words (next_cards, source='mistake'), so errors come back on the forgetting curve too.
"""
import datetime
import difflib
import hashlib
import json
import re
import time
from pathlib import Path

import next_service as nx

SKILLS = {'vocab': '词汇', 'grammar': '语法', 'listening': '听力', 'reading': '阅读', 'speaking': '口语', 'writing': '写作',
          'translation': '翻译', 'pronunciation': '发音'}
EVENT_SKILLS = ('listening', 'reading', 'speaking', 'writing', 'translation', 'pronunciation')
LEVELS = ('A2', 'B1', 'B2', 'C1')
PASS = 0.75  # average score at a level that counts as "can do this level"
MISTAKE_KINDS = ('fix', 'question', 'sound')


def schema(c):
    c.executescript('''
CREATE TABLE IF NOT EXISTS next_skill_events(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), skill TEXT NOT NULL,
 kind TEXT NOT NULL, score REAL NOT NULL, level TEXT, pack TEXT, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS next_skill_events_user ON next_skill_events(user_id, skill, created);
CREATE TABLE IF NOT EXISTS next_weekly(user_id INTEGER PRIMARY KEY REFERENCES users(id), last_sent TEXT);
-- 每次 AI 改错 (r29 周报的「反复出现」): one row per output and grammar point, so repeats count by output and by day
-- (a fix card keeps one row per mistake and its first date only). Not learning evidence: kept out of learning_events.
CREATE TABLE IF NOT EXISTS next_corrections(user_id INTEGER NOT NULL REFERENCES users(id), node TEXT NOT NULL, source TEXT NOT NULL,
 kind TEXT NOT NULL DEFAULT '', skill TEXT NOT NULL DEFAULT '', pack TEXT, assisted INTEGER, created REAL NOT NULL, PRIMARY KEY(user_id, node, source));
CREATE INDEX IF NOT EXISTS next_corrections_time ON next_corrections(user_id, created);''')
    cols = {r[1] for r in c.execute('PRAGMA table_info(next_cards)')}
    for name, decl in (('skill', 'TEXT'), ('node', 'TEXT'), ('extra', 'TEXT')):
        if name not in cols:
            c.execute(f'ALTER TABLE next_cards ADD COLUMN {name} {decl}')
    # op: the page's number for one answer, so the same request sent twice is one row (fp: what it said). evaluator, in
    # the event contract's words: 'rule' the server marked it, 'self' the page reported the score; NULL not recorded
    cols = {r[1] for r in c.execute('PRAGMA table_info(next_skill_events)')}
    for name in ('op', 'fp', 'evaluator'):
        if name not in cols:
            c.execute(f'ALTER TABLE next_skill_events ADD COLUMN {name} TEXT')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS next_skill_events_op ON next_skill_events(user_id, op)')
    c.commit()


def operation(data, *said):
    """(op, fp) of a request: (None, None) from a page that sends no operation_id, False for one that is no number."""
    op = data.get('operation_id')
    if op is None:
        return None, None
    if not isinstance(op, str) or not 0 < len(op) <= 80:
        return False
    return op, hashlib.sha256(json.dumps(said, ensure_ascii=False).encode()).hexdigest()[:24]


def _day_start(now=None):
    d = datetime.datetime.fromtimestamp(now or time.time(), nx.TZ)
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


# ---------- recording ----------

def log(c, uid, skill, kind, score, level=None, pack=None, commit=True, op=None, fp=None, evaluator=None, at=None):
    """One score. False: `op` was used for something else (nothing is written); a repeat of the same op is True."""
    if not uid or skill not in EVENT_SKILLS:
        return True
    score = max(0.0, min(1.0, float(score)))
    n = c.execute('INSERT OR IGNORE INTO next_skill_events(user_id,skill,kind,score,level,pack,created,op,fp,evaluator) '
                  'VALUES(?,?,?,?,?,?,?,?,?,?)', (uid, skill, kind, score, level if level in LEVELS else None, pack, at or time.time(), op, fp, evaluator)).rowcount
    if commit:
        c.commit()
    return bool(n) or c.execute('SELECT fp FROM next_skill_events WHERE user_id=? AND op=?', (uid, op)).fetchone()[0] == fp


def add_mistake(c, uid, kind, text, norm, meaning='', context='', skill=None, node=None, pack=None, extra=None, commit=True):
    """A mistake becomes a card on the forgetting curve. The same mistake again just brings it back to today."""
    if not uid or kind not in MISTAKE_KINDS or not text:
        return None
    now = time.time()
    norm = norm[:300]
    # One statement, so two requests at once (a double tap) cannot both find nothing and both insert: the second one
    # meets UNIQUE(user_id, norm) and brings the card back to today instead (b38 self-check, 500 under 60 at once).
    c.execute('INSERT INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,source,skill,node,extra) '
              'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id, norm) DO UPDATE SET due=MIN(due, excluded.due), known=0',
              (uid, text[:300], norm, (meaning or '')[:300], (context or '')[:600], pack, kind, now, now, 'new', 'mistake',
               skill, node, json.dumps(extra or {}, ensure_ascii=False)))
    cid = c.execute('SELECT id FROM next_cards WHERE user_id=? AND norm=?', (uid, norm)).fetchone()['id']  # lastrowid is not the row after an update
    if commit:
        c.commit()
    return cid


def mistakes_from_changes(c, uid, changes, sentence, skill, pack=None, limit=3, request_id='', kind='', assisted=None, commit=True):
    """Corrections from AI feedback ({from, to, why, node}) become fix cards. Each one on a grammar point is also noted
    once per output (request_id; one made up when there is none) in next_corrections, for 反复出现 (progress_service.
    recurring): a card keeps one row per mistake, so it cannot tell whether the same point came back in other outputs."""
    source = 'fix:' + (str(request_id or '') or __import__('uuid').uuid4().hex)
    for ch in (changes or [])[:limit]:
        frm, to = (ch.get('from') or '').strip(), (ch.get('to') or '').strip()
        if not to or frm in ('', '—') or frm.lower() == to.lower() or len(frm) > 160:
            continue
        # keep the sentence the mistake was in, never the whole essay, retelling or transcript (错题本 is not under the
        # 180-day deletion, so a whole text copied here would outlive it, D2 2026-12-01): none when no sentence has it,
        # and from a long one (over 300 characters: a transcript without full stops, which may be the whole answer) only
        # the 160 characters around the mistake
        ctx = next((x for x in nx.sentences(sentence or '') if frm.lower() in x.lower()), '')
        if len(ctx) > 300:
            at = max(0, ctx.lower().index(frm.lower()) - (160 - len(frm)) // 2)
            ctx = ctx[at:at + 160]
        # rid: the practice it came from (lab_jobs.request_id), for 练习记录 (「来自 … ›」 on the card, and deleting a
        # record with its mistakes; practice-history/api.md 第 4 节). A mistake made again keeps its first one.
        extra = {'from': frm, **({'kind': kind} if kind else {}), **({'rid': str(request_id)} if request_id else {})}
        add_mistake(c, uid, 'fix', to, 'fix:' + nx._norm(frm + ' > ' + to), ch.get('why') or '', ctx, skill,
                    ch.get('node'), pack, extra, commit=False)
        if ch.get('node') and uid:
            c.execute('INSERT OR IGNORE INTO next_corrections(user_id,node,source,kind,skill,pack,assisted,created) VALUES(?,?,?,?,?,?,?,?)',
                      (uid, ch['node'], source, kind or '', skill or '', pack, None if assisted is None else int(bool(assisted)), time.time()))
    if commit:
        c.commit()


# ---------- the profile ----------

def _events(c, uid, since):
    return c.execute('SELECT skill, kind, score, level, created FROM next_skill_events WHERE user_id=? AND created>?', (uid, since)).fetchall()


def _estimate(evts, home='B1'):
    """Highest level with at least two attempts averaging PASS. Without a pass: the easiest level tried when the
    learner is getting about half of it (still working at that level), one below only when clearly struggling.
    Fewer than three attempts in all is not enough to say anything."""
    if len(evts) < 3:
        return None
    by = {}
    for e in evts:
        by.setdefault(e['level'] or home, []).append(e['score'])
    best = None
    for lv in LEVELS:
        s = by.get(lv)
        if s and len(s) >= 2 and sum(s) / len(s) >= PASS:
            best = lv
    if best:
        return best
    tried = [lv for lv in LEVELS if by.get(lv)]
    lowest = LEVELS.index(tried[0])
    s = by[tried[0]]
    return LEVELS[lowest] if sum(s) / len(s) >= 0.5 else LEVELS[max(0, lowest - 1)]


def _vocab_level(size):
    if not size:
        return None
    return 'A2' if size < 2000 else 'B1' if size < 4000 else 'B2' if size < 7000 else 'C1'


def ability(c, uid, now=None):
    """Per-skill CEFR estimate with the evidence behind it and an 8-week trend of average scores."""
    now = now or time.time()
    evts = _events(c, uid, now - 56 * 86400)
    recent = [e for e in evts if e['created'] > now - 45 * 86400]
    home = (nx.profile(c, uid) or {}).get('level') or 'B1'
    out = {}
    for sk in EVENT_SKILLS:
        es = [e for e in recent if e['skill'] == sk]
        weeks = []
        for w in range(7, -1, -1):
            lo, hi = now - (w + 1) * 7 * 86400, now - w * 7 * 86400
            s = [e['score'] for e in evts if e['skill'] == sk and lo < e['created'] <= hi]
            weeks.append(round(sum(s) / len(s), 2) if s else None)
        out[sk] = {'label': SKILLS[sk], 'level': _estimate(es, home), 'count': len(es),
                   'avg': round(sum(e['score'] for e in es) / len(es), 2) if es else None, 'weeks': weeks}
    plan = c.execute('SELECT estimate FROM next_vocab_plans WHERE user_id=?', (uid,)).fetchone()
    mastered = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND kind='word' AND (known=1 OR stability>=21)", (uid,)).fetchone()[0]
    size = (plan['estimate'] if plan and plan['estimate'] else 0) or 0
    out['vocab'] = {'label': SKILLS['vocab'], 'level': _vocab_level(size), 'count': mastered, 'size': size, 'avg': None, 'weeks': []}
    states = nx.graph_states(c, uid)
    touched = [s for s in states.values() if s['status'] != 'untouched']
    good = sum(1 for s in states.values() if s['status'] in ('solid', 'tried', 'used'))
    # by the new rule one miss is 读到过, no more: it counts as not right here all the same
    watch = sum(1 for s in states.values() if s['status'] == 'watch' or s['status'] == 'met' and s['evidence'] and __import__('event_service').on())
    # Judged on the points the learner has actually written with: how many came out right rather than flagged.
    shown = good + watch
    ratio = good / max(1, shown)
    out['grammar'] = {'label': SKILLS['grammar'], 'count': good, 'avg': None, 'weeks': [], 'watch': watch,
                      'level': None if shown < 4 else 'A2' if ratio < 0.35 else 'B1' if ratio < 0.6 else 'B2' if ratio < 0.85 else 'C1'}
    known = [sk for sk in ('listening', 'reading', 'speaking', 'writing') if out[sk]['level']]
    weakest = min(known, key=lambda sk: (LEVELS.index(out[sk]['level']), out[sk]['avg'] or 0)) if known else None
    order = ['vocab', 'grammar', 'listening', 'reading', 'speaking', 'writing', 'translation', 'pronunciation']
    return {'skills': [{'id': k, **out[k]} for k in order], 'weakest': weakest}


def suggest_level(c, uid, now=None):
    """Adaptive difficulty: after enough comprehension and dictation at the learner's level, suggest moving up or down.
    None with 按我的学习记录推荐 switched off (next_service.follows_records)."""
    prof = nx.profile(c, uid)
    if not prof or not nx.follows_records(prof):
        return None
    now = now or time.time()
    cur = 'C1' if prof['level'] == 'C1' else prof['level']
    es = [e for e in _events(c, uid, now - 21 * 86400) if e['skill'] in ('reading', 'listening') and e['level'] == cur]
    if len(es) < 6:
        return None
    avg = sum(e['score'] for e in es) / len(es)
    i = LEVELS.index(cur)
    if avg >= 0.85 and i < len(LEVELS) - 1:
        return {'direction': 'up', 'to': LEVELS[i + 1], 'reason': f'最近 {len(es)} 次 {cur} 的理解题和听写平均 {round(avg * 100)}%，可以试试更难一点的材料。'}
    if avg < 0.5 and i > 0:
        return {'direction': 'down', 'to': LEVELS[i - 1], 'reason': f'最近 {len(es)} 次 {cur} 的理解题和听写平均只有 {round(avg * 100)}%，先降一级打牢基础会更顺。'}
    return None


# ---------- the daily path ----------

OUTPUTS = {  # what to practise when this skill is the weak spot; href is completed by the front end with today's material
    'speaking': ('retell', '复述今天这篇', '用自己的话讲一遍，AI 看你讲到了哪些要点'),
    'writing': ('essay', '写一段短文', '按评分维度批改，错误进错题本'),
    'translation': ('translate', '翻译练习', '汉译英，对照原文找差距'),
    'listening': ('dictate', '逐句听写', '听错的词直接进复习'),
    'reading': ('retell', '复述今天这篇', '先读懂，再讲出来'),
}


# Minutes of each output task, and the one that fits two minutes (r28: 15 and 20 minutes a day give output two).
OUT_MIN = {'model': 2, 'sounds': 3, 'dictate': 3, 'retell': 4, 'translate': 5, 'essay': 8}
MODEL = ('model', '仿写一句', '照今天这篇里的一句话，换成你自己的内容，AI 帮你改')
EXTRA = 4  # 「还有时间的话」 shows at most this many
RECITE_MIN = 5  # 背稿's step in the plan is never shorter than about one paragraph's work (recite.per_day)
# 回归模式 (r28 第 2 段): after this many days or more without study, the day back is short.
BACK_DAYS = 3
BACK_WORDS = 40  # the words most due first, one round (vocab_service.BATCH); the rest over the next days
BACK_KEEP = ('review', 'relisten', 'read', 'recite')  # 背稿: the day on stage comes whether or not the learner was away


def _easier(c, uid, level, now):
    """A featured text one level below, not learned yet, the same one all day; None at A2 or when there is none."""
    import hashlib
    order = list(nx.LEVELS)
    if level not in order or not order.index(level):
        return None
    down, done = order[order.index(level) - 1], nx._done(c, uid)
    rows = [p for r, p in nx._public_packs(c, down) if r['origin'] != 'daily' and nx.featured(p) and not p.get('series')
            and 'check' not in done.get(p['id'], set())]
    if not rows:
        return None
    day, goal = nx._day(now), (nx.profile(c, uid) or {}).get('goal')
    suits = getattr(nx, 'suits_goal', None)
    p = min(rows, key=lambda p: (not (suits and suits(p, goal)), hashlib.sha256(f"{day}|{p['id']}".encode()).hexdigest()))
    return {**nx._card(p, done.get(p['id'])), 'easier': down}
# What finishes a text (学完): its comprehension questions (check). On the 正式版 an output step still counts as before.
FINISHED_STEPS = lambda: {'check'} if nx.phase1() else {'check', 'output'}
READ_SUB = {'glance': '只听一遍，或只读一段', 'listen-read': '听一遍，再读一遍', 'core': '听、读、做理解题'}


def _two_ready():
    """听两句、答一句 needs B7's two_lines (the question and the marking): without it 5 分钟 stays a words day."""
    import importlib.util
    try:
        return importlib.util.find_spec('two_lines') is not None
    except (ValueError, ImportError):
        return 'two_lines' in __import__('sys').modules and __import__('sys').modules['two_lines'] is not None


def _use_day(c, uid, prof, now, start):
    """5 分钟的日子 (r29, B2's rule, the user's pick): words and 听两句、答一句 take turns by study day. A use day when the
    last study day before today had a words review; a words day when it had none, or when the last review is two
    calendar days old or more (so the 3-day catch-up never starts), or there is none yet. Records switched off
    (按我的学习记录推荐): every other calendar day instead, nothing read from the records."""
    import progress_service as ps
    today = ps._local(now).date()
    if not nx.follows_records(prof):
        return today.toordinal() % 2 == 1
    last = c.execute('SELECT MAX(created) FROM next_reviews WHERE user_id=? AND created<? AND ' + __import__('vocab_service').CARD_REVIEW,
                     (uid, start)).fetchone()[0]
    if not last or (today - ps._local(last).date()).days >= 2:
        return False
    days = ps.study_days(c, uid, now - 30 * 86400, start)
    return bool(days) and max(days) == ps._local(last).date()


def _weak_step(c, uid, skill, pick, today_kinds, kind_n, start):
    """The weak spot's exercise, two or three minutes: (the step, its minutes)."""
    pid = pick['id']
    if skill == 'listening':
        n = kind_n.get('dictation', 0)
        return {'key': 'dictate', 'title': '听写三句', 'sub': f'练耳朵，也练拼写 · 今天 {min(3, n)}/3', 'href': f'#/m/{pid}/listen', 'done': n >= 3}, 3
    if skill == 'reading':
        n = __import__('easy_reading').read_today(c, uid, start)
        return {'key': 'easy', 'title': '轻松读一篇', 'href': '#/easy', 'done': bool(n),
                'sub': f'今天读了 {n} 篇' if n else '比你的水平低一点，只读不做题'}, 3
    if skill == 'speaking' and _two_ready():
        return {'key': 'two', 'title': '听两句、答一句', 'sub': '听完用一句话回答', 'href': f'#/two/{pid}', 'done': 'two' in today_kinds}, 3
    if skill == 'grammar':
        n = c.execute("SELECT COUNT(*) FROM learning_events WHERE user_id=? AND source LIKE 'next-node:%' AND created>=?", (uid, start)).fetchone()[0]
        return {'key': 'grammar', 'title': '语法复习', 'sub': f'今天做了 {n} 题' if n else '4 道题混着做',
                'href': '#/mix' if nx.GB.mix_nodes(c, uid) else '#/mix/more', 'done': n >= 4}, 2
    if skill == 'vocab':
        n = c.execute('SELECT COUNT(*) FROM next_word_practice WHERE user_id=? AND created>=?', (uid, start)).fetchone()[0]
        return {'key': 'confuse', 'title': '辨析容易混的词', 'sub': '选一组做几道题', 'href': '#/words/confuse', 'done': n >= 4}, 2
    # writing, and speaking where 听两句 is not there: one sentence modelled on today's text
    key, title, sub = MODEL
    return {'key': key, 'title': title, 'sub': sub, 'href': f'#/m/{pid}/output', 'done': 'rewrite' in today_kinds}, OUT_MIN[key]


LISTEN_LENGTHS = (10, 20)  # a 随身听 lesson, in minutes (listen_mix)
FIRST_WEEK_DAYS = 7  # 今天这一件: only the main line while the account is younger than this many days


def _again_today(c, uid, now, start):
    """Words answered today that are due again within the day in their learning steps (minutes apart): 再练一遍, not new work."""
    import vocab_service as vs
    return c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND known=0 AND state IN ('learning','relearning') AND " + vs.WORDS
                     + ' AND due<=? AND last>=?', (uid, now, start)).fetchone()[0]


def _line(c, uid, now, steps, pick, done_steps, today_kinds, prof, counts):
    """今天这一件 (blueprint/b1-today-one.md; the 内测版 only): the day as four steps in a fixed order, 复习到期的词 → 读一篇
    → 听「今天这篇」 → 开口说两句, each read from what the plan already knows (nothing here is a new record):
    {steps: [{key, title, href, minutes, state: todo | heard | done | skipped}], next, done, minutes_left, stage}.
    ① is the plan's 单词 step (the day's share after a break, or 选一本词书); ② is done when the text's questions are,
    ③ when its 听 step is (the same text as ②), ④ when 听两句、答一句 has been done today. A step with nothing to do
    (no text, 听两句 not there) is 'skipped': it never holds the line up. stage: first-week | regular, which the page
    uses to show only the main line to a new learner."""
    import relisten_service as rl
    import time_budget as tb
    words = next((x for x in steps if x['key'] == 'review'), None)
    heard = rl.heard_today(c, uid, now)['packs']
    pid = pick['id'] if pick else None
    out = []
    made = c.execute('SELECT created FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
    young = bool(made and made['created'] and now - made['created'] < FIRST_WEEK_DAYS * 86400)
    if words:
        due, new = counts.get('due') or 0, counts.get('new') or 0
        sub = f'{due} 个到期的词' if due else f'{new} 个新词' if new else '今天的都完成了'
        out.append({'key': 'review', 'title': ('认 8 个新词' if not due and new and young else '认新词' if not due and new else '复习到期的词') if words['href'] == '#/review' else words['title'], 'sub': sub if words['href'] == '#/review' else '', 'href': words['href'],
                    'minutes': words['minutes'], 'state': 'done' if words['done'] else 'todo'})
    if pid:
        out.append({'key': 'read', 'title': '读一篇', 'sub': pick['title'], 'href': f'#/m/{pid}', 'minutes': tb.read_minutes(pick.get('words'), 'core'),
                    'state': 'done' if 'check' in done_steps else 'todo'})
        out.append({'key': 'listen', 'title': '听「今天这篇」', 'sub': '同一篇，用耳朵再过一遍', 'href': f'#/m/{pid}/listen', 'minutes': tb.read_minutes(pick.get('words'), 'glance'),
                    'state': 'done' if 'listen' in done_steps else 'heard' if pid in heard else 'todo'})
        if _two_ready():
            out.append({'key': 'speak', 'title': '开口说两句', 'sub': '听两句，用一句话回答', 'href': f'#/two/{pid}', 'minutes': 3, 'state': 'done' if 'two' in today_kinds else 'todo'})
    open_ = [x for x in out if x['state'] != 'done' and x['state'] != 'skipped']
    # again: today's words that came back in their learning steps (daily_path), offered once the day is done as 再练一遍
    return {'steps': out, 'next': open_[0]['key'] if open_ else None, 'done': bool(out) and not open_, 'again': counts.get('again') or 0,
            'minutes_left': sum(x['minutes'] for x in open_), 'stage': 'first-week' if young else 'regular'}


def _listen(c, uid, now, minutes, must, rest, pick, recite):
    """按场景学 (第一期 2c): what of today's plan can be done by ear. Each step gets 'listen': None, or {heard}: the
    words to review, the text heard again, today's text and 背稿 can be listened to. Hearing never ticks a step ('heard'
    is its own mark); 复听 is done the usual way, by saying how much was understood. Returns the plan's 'listen':
    {lengths, default, desk_left: 必做 not done that listening cannot reach}."""
    heard = __import__('relisten_service').heard_today(c, uid, now)
    for s in must + rest:
        got = None
        if s['key'] == 'review' and s['href'] == '#/review':
            got = bool(heard['cards'])
        elif s['key'] == 'relisten':
            got = s['href'].split('/')[2] in heard['packs']
        elif s['key'] == 'read' and pick:
            got = pick['id'] in heard['packs']
        elif s['key'] == 'recite':
            got = bool(recite) and recite['state'] != 'todo'
        s['listen'] = None if got is None else {'heard': got}
    return {'lengths': list(LISTEN_LENGTHS), 'default': LISTEN_LENGTHS[0] if minutes <= 15 else LISTEN_LENGTHS[1],
            'desk_left': sum(1 for s in must if s['listen'] is None and not s['done'])}


def daily_path(c, uid, home, now=None):
    """Today's plan packed into the learner's minutes (time_budget, r28 第 1 段). Every step says about how long it takes
    ('minutes') and which part of the day's budget it uses ('part'). 必做 ('group': 'must') holds the words, today's text
    and whatever fits its part; the rest is 「还有时间的话」 ('extra', not counted in done / total); the week's exam set
    is 本周任务 ('week'). 'studied' is today's minutes from the learner's own records; 'over' once they pass the
    minutes chosen by a fifth with 必做 not done."""
    import inspect
    import progress_service as ps
    import time_budget as tb
    import vocab_service as vs
    now = now or time.time()
    start = _day_start(now)
    prof = nx.profile(c, uid) or {}
    minutes = prof.get('minutes') or 10
    # 考试冲刺 (exam_sprint): in the last four weeks before the learner's exam, the weekly set of that exam and a round
    # on its grammar points join the plan, whatever the goal.
    sprint = home.get('sprint') if 'sprint' in home else __import__('exam_sprint').brief(c, uid, now)
    sprinting = bool(sprint and sprint['sprint'])
    exams = __import__('exam_service')
    drill = getattr(exams, 'drill_step', None)  # 考试小练 (r28 第 4 段); until it exists exam learners keep the usual day
    five = tb.tier(minutes) == 5
    use_day = five and _two_ready() and _use_day(c, uid, prof, now, start)
    # 弱项位 (第一期): the weakest skill's exercise in 必做 from 10 minutes a day. Not with 按我的学习记录推荐 off, and
    # chosen only where it can be placed (a day back keeps its own short list).
    focus = __import__('ability_radar').todays_focus(c, uid, now) if nx.phase1() and minutes >= 10 and nx.follows_records(prof) else None
    b = tb.budget(minutes, exam=bool(drill) and (prof.get('goal') == 'exam' or sprinting), use_day=use_day)
    # The words step is capped (r28 第 3 段): vocab_service sizes the day's share once it takes the cap. At 5 minutes the
    # words day holds two days' share (B2: the use day between), the use day the usual one, for those who want it.
    cap = tb.TABLE[5]['words'] * (1 if use_day else 2) if five else b['words']
    n = vs.counts(c, uid, now, cap=cap) if 'cap' in inspect.signature(vs.counts).parameters else vs.counts(c, uid, now)
    # 再练一遍 (A0 2026-12-09, a learner on 语流: 「学完再点学习的时候会重复上次的」): a word answered today comes back
    # minutes later in its learning steps (fsrs LEARNING_STEPS / RELEARNING_STEPS; vocab_service.DUE_TODAY counts it),
    # which reopened the words step, and the day, after it was done: 继续 led to the same words again. Those words are
    # the day's 'again' (再练一遍今天的词, the learner's choice) and never what holds the step open; the words page and
    # its queue are unchanged.
    again = _again_today(c, uid, now, start)
    if again and n['due']:
        fresh = max(0, vs._reviews_due(c, uid, now) - again)
        if fresh < n['due']:
            n = {**n, 'due': fresh}
            n['minutes'] = vs.minutes_for(n['due'], n['new'], vs.answer_seconds(c, uid, now)) if n['due'] + n['new'] else 0
    n = {**n, 'again': again}
    pick = (home.get('today') or [None])[0]
    # The material studied today stays "today's" even after it is finished (the recommendations move on).
    # Today's steps, a text studied again included (progress_service.steps_since: next_progress keeps the first time only).
    today_steps = ps.steps_since(c, uid, start)

    def material(pid):
        pr = nx._pack_row(c, uid, pid)
        if not pr:
            return None
        d = json.loads(pr['content'])
        return {'id': pid, 'title': d['title'], 'words': len((d.get('body') or '').split())}
    # A text finished today before one only begun: by the same steps that tick it below, or the tick could go away again.
    finished = FINISHED_STEPS()
    row = max(today_steps, key=lambda r: (r['step'] in finished, r['created']), default=None)
    if row:
        pick = material(row['pack']) or pick
    done_steps = {r['step'] for r in today_steps if pick and r['pack'] == pick['id']}
    kind_n = {r['kind']: r['n'] for r in c.execute('SELECT kind, COUNT(*) n FROM next_skill_events WHERE user_id=? AND created>=? GROUP BY kind', (uid, start))}
    today_kinds = set(kind_n)
    # 回归模式 (r28 第 2 段): BACK_DAYS or more days without study before today make today the day back, all day long:
    # the words most due first (one round of BACK_WORDS), a text half read before or one a level easier, and nothing
    # else; the next day is an ordinary one again.
    back = None
    # 回归模式 reshapes the day from the study record: with 按我的学习记录推荐 switched off there is none (D2: the plan's
    # shape follows the records → under the switch; by the minutes the learner chose → not)
    before = ps.study_days(c, uid, now - 400 * 86400, start) if nx.follows_records(prof) else None
    if before:
        missed = (ps._local(now).date() - max(before)).days - 1
        if missed >= getattr(vs, 'BACK_DAYS', BACK_DAYS):
            back = {'days': missed, 'left': 0}
            if not row:
                half = home.get('resume') if home.get('resume') and 'check' not in (home['resume'].get('steps') or []) else None
                pick = half or _easier(c, uid, prof.get('level') or 'B1', now) or pick
                done_steps = set()
    # 背稿 (第一期): a text with a day to say it by is a step of the plan until that day, in the learner's minutes for it
    recite = __import__('recite').recite_today(c, uid) if nx.phase1() else None
    if (focus or recite) and not back and pick:
        b = tb.budget(minutes, exam=bool(drill) and (prof.get('goal') == 'exam' or sprinting), use_day=use_day, weak=True)
    steps = []

    def add(step, mins, parts, rank, must=None):
        """rank: the order in which 必做 is filled part by part, and 「还有时间的话」 is listed; must: always 必做."""
        steps.append({**step, 'minutes': max(0, int(mins)), '_parts': parts, '_rank': rank, '_must': must})
    todo = n['due'] + n['new']
    if not todo and not vs.plan(c, uid):
        # No word book yet: 「单词」 would only tick itself, and a newcomer (one preparing for an exam above all) would not
        # know a book is waiting to be chosen. Ask for one; 背词计划 opens with the exam's book (or the level's) chosen.
        exam = prof.get('exam') if prof.get('exam') in vs.book_words() else None
        book = exam or vs.LEVEL_BOOK.get(prof.get('level') or 'B1', 'mid')
        add({'key': 'review', 'title': '选一本词书', 'href': '#/vocab/plan', 'done': False,
             'sub': f"按你的考试先选好了《{vs.book_title(book)}》，确认一下就能每天背" if exam else f"先给你挑了《{vs.book_title(book)}》，每天背几个新词"},
            1, ('words',), 0, must=True)
    elif back and n['due'] and 'catch_up' not in n:  # before vocab_service sizes the day's share (r28 第 3 段)
        # the day back: one round of the words most due (the ones answered today count towards it); the rest come over
        # the next days
        answered = c.execute('SELECT COUNT(DISTINCT card) FROM next_reviews WHERE user_id=? AND created>=? AND ' + __import__('vocab_service').CARD_REVIEW,
                             (uid, start)).fetchone()[0]
        first = min(n['due'] + answered, BACK_WORDS)
        left = max(0, first - answered)
        back['left'] = max(0, n['due'] - left)
        add({'key': 'review', 'title': f'单词：先复习最该复习的 {first} 个' if n['due'] + answered > first else f'单词：复习 {first} 个',
             'sub': '今天复习完这一轮就好' if left else '这一轮复习完了', 'href': '#/review', 'done': not left},
            vs.minutes_for(left, 0, vs.answer_seconds(c, uid, now)) if left else 0, ('words',), 0, must=True)
    else:
        title = '单词：' + ' · '.join(x for x in (f"复习 {n['due']}" if n['due'] else '', f"新词 {n['new']}" if n['new'] else '') if x) if todo else '单词'
        cu = n.get('catch_up')  # 补积压 (r28 第 3 段): after days away, the backlog over the next days, no new words meanwhile
        if back and 'catch_up' in n:
            back.update(left=cu['left'] if cu else n.get('later') or 0, catch_days=cu['days'] if cu else None)
        later = [f"还有 {n['later']} 个复习留到之后几天" if n.get('later') else '',
                 ('新词明天继续' if n.get('later') else '今天先复习，新词明天继续') if n.get('new_paused') else '']
        sub = ((f"补积压：还剩 {cu['left']} 个，大约 {cu['days']} 天补完" if cu else ' · '.join(x for x in later if x)
                or ('复习到期的词，再学新词' if n['new'] and n['due'] else '')) if todo else '今天的都完成了')
        if back and cu and todo:
            title = f"单词：先复习最容易忘的 {n['due']} 个"  # the first day's share of the backlog
        add({'key': 'review', 'title': title, 'sub': sub, 'href': '#/review', 'done': not todo, 'again': n['again']}, n['minutes'] if todo else 0, ('words',), 0,
            must=None if use_day and not back else True)  # a use day: words under 还有时间的话
    if minutes >= 10:
        # 复听 (relisten_service): a text from a few days ago heard again without the words, before today's new one
        import relisten_service as rl
        heard, waiting = rl.today(c, uid, start), None
        if not heard:
            waiting = next(iter(rl.due(c, uid, now, exclude={pick['id']} if pick else set())), None)
        it = {'pack': heard[-1]['pack']} if heard else waiting
        m3 = it and material(it['pack'])
        if m3:
            ago = max(1, round((now - waiting['first']) / 86400)) if waiting else 0
            add({'key': 'relisten', 'title': '复听：' + m3['title'], 'href': f"#/m/{it['pack']}/listen/again", 'done': bool(heard),
                 'sub': f"今天复听过了：听懂了{rl.LABELS[heard[-1]['understood']]}" if heard else f'{ago} 天前学过 · 先不看原文听一遍'},
                3, ('relisten',), 2)
    if pick:
        # Today's text, in the day's mode: at 5 minutes one listen or one paragraph; with 考试小练 at 10, heard and read.
        mode = b['read_mode']
        # A text is 学完 once its comprehension questions are done (the user, 2026-12-15, on the 内测版; output alone no longer
        # counts). The short modes are the day's lighter step, not 学完, and keep their rule.
        did = done_steps if mode == 'glance' else done_steps & {'read', 'check', 'output'} if mode == 'listen-read' else done_steps & FINISHED_STEPS()
        easier = back and pick.get('easier')
        add({'key': 'read', 'title': '今天这篇', 'sub': pick['title'] + (f" · 低一级（{easier}），先找回状态" if easier else ''), 'href': f"#/m/{pick['id']}",
             'done': bool(did), 'mode': mode, 'mode_label': READ_SUB[mode]},
            tb.read_minutes(pick.get('words'), mode), ('read',), 1, must=True)
    if minutes >= 45 and pick:
        # A longer day gets a second material: the next recommendation, or the one already started today.
        other = next((m for m in (home.get('today') or []) if m and m['id'] != pick['id']), None)
        row2 = next((r for r in reversed(today_steps) if r['pack'] != pick['id']), None)
        if row2 and material(row2['pack']):
            other = material(row2['pack'])
        if other:
            st2 = {r['step'] for r in today_steps if r['pack'] == other['id']}
            add({'key': 'read2', 'title': '再读一篇', 'sub': other['title'], 'href': f"#/m/{other['id']}", 'done': bool(st2 & FINISHED_STEPS())},
                tb.read_minutes(other.get('words'), 'core'), ('read', 'other'), 8)
    if use_day and pick and not back:
        # 听两句、答一句 (r29): two neighbouring sentences of today's text, a question on them, one sentence back. The
        # page picks the pair from the text as shown (a level's version may differ from the original).
        add({'key': 'two', 'title': '听两句、答一句', 'sub': '听完用一句话回答', 'href': f"#/two/{pick['id']}", 'done': 'two' in today_kinds},
            3, ('output',), 3)
    # The output step works on the skill furthest from its goal on the radar (the goals set, or the default ones).
    # 按我的学习记录推荐 switched off: the skill goes round by the day instead (speaking, writing, listening, reading)
    weakest = __import__('ability_radar').weakest(c, uid, now) if nx.follows_records(prof) else \
        ('speaking', 'writing', 'listening', 'reading')[datetime.date.fromisoformat(nx._day(now)).toordinal() % 4]
    level = prof.get('level') or 'B1'
    if level == 'A2' and minutes <= 10 and 'say' not in today_kinds:
        key, title, sub = 'sounds', '发音入门', '容易混的音，听辨 + 跟读'
        href = '#/sounds'
    else:
        goal = prof.get('goal')
        skill = 'translation' if goal == 'exam' and level != 'A2' and weakest in (None, 'writing') else (weakest or 'speaking')
        key, title, sub = OUTPUTS.get(skill, OUTPUTS['speaking'])
        if minutes <= 5 and key == 'essay':
            key, title, sub = OUTPUTS['speaking']
        href = f"#/m/{pick['id']}/output/{key}" if pick and key != 'dictate' else (f"#/m/{pick['id']}/listen" if pick else '#/library')
    kinds = {'retell': {'retell'}, 'essay': {'essay'}, 'translate': {'translate'}, 'dictate': {'dictation'}, 'sounds': {'say', 'discriminate'}, 'model': {'rewrite'}}
    out_step = {'key': key, 'title': title, 'sub': sub, 'href': href, 'done': bool(kinds.get(key, set()) & today_kinds)}
    if b['output'] + 1 < OUT_MIN[key] and pick and b['output'] >= OUT_MIN['model']:
        # Too little time for the weak skill's task: one sentence modelled on today's text is 必做, the task waits below.
        mk, mt, ms = MODEL
        add({'key': mk, 'title': mt, 'sub': ms, 'href': f"#/m/{pick['id']}/output", 'done': bool(kinds[mk] & today_kinds)}, OUT_MIN[mk], ('output',), 3)
        add(out_step, OUT_MIN[key], ('output', 'other'), 4)
    else:
        add(out_step, OUT_MIN[key], ('output',), 3)
    # Grammar: one mixed review a day of the points flagged in writing or practice and those whose re-check has come
    # (several points interleaved, one or two questions each). The step is done once a round's worth is answered today;
    # whatever was missed comes back tomorrow on a different question, so the day always ends.
    practised = c.execute("SELECT COUNT(*) FROM learning_events WHERE user_id=? AND source LIKE 'next-node:%' AND created>=?", (uid, start)).fetchone()[0]
    nodes = nx.GB.mix_nodes(c, uid, now)
    if nodes or practised:
        titles = nx.nodes_meta(c)
        size = min(8, max(4, min(len(nodes), 6))) if nodes else 4
        if practised >= min(4, size):
            left = len(nodes)
            add({'key': 'grammar', 'title': '语法复习', 'href': '#/mix',
                 'sub': f'今天做了 {practised} 题' + (f' · 还有 {left} 个点明天接着练' if left else ' · 都练到了'), 'done': True}, max(1, practised // 2), ('grammar',), 7)
        else:
            names = '、'.join(titles.get(n, {}).get('title', n) for n in nodes[:2]) + (f' 等 {len(nodes)} 个点' if len(nodes) > 2 else '')
            add({'key': 'grammar', 'title': '语法混合复习：' + names, 'href': '#/mix', 'sub': f'{size} 道题混着做', 'done': False},
                max(2, size // 2), ('grammar',), 7)
    if drill and b['exam']:
        st = drill(c, uid, b['exam'], now)
        if st:
            # 10 minutes with the weak spot: no room for even the shortest drill, so it waits under 还有时间的话, done or not
            add(st, st.get('minutes') or b['exam'], ('other',) if b['weak'] and b['tier'] == 10 else ('exam',), 5)
    week = []
    if (prof.get('goal') == 'exam' and minutes >= 10) or sprinting:
        # 本周任务: the week's timed set, any day of the week (Monday on), outside the daily budget. A newcomer's first
        # week calls it a first look that can be skipped.
        ex = sprint['exam'] if sprint else ''
        monday = ps._bounds(now)[2]
        last = c.execute('SELECT MAX(created) t FROM next_exam_results WHERE user_id=?' + (' AND exam=?' if ex else ''), (uid, ex) if ex else (uid,)).fetchone()['t']
        made = c.execute('SELECT created FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
        first = not last and not sprinting and bool(made and made['created'] and made['created'] > now - 7 * 86400)
        set_minutes = getattr(exams, 'set_minutes', None)
        mins = set_minutes(ex, minutes, sprinting) if set_minutes and ex else exams.EXAMS[ex]['minutes'] if ex in exams.EXAMS else 15
        title, href = ('考试练习：' + sprint['short'], '#/exam/' + ex) if ex else ('考试练习', '#/exam')
        done = bool(last and last >= monday)
        week.append({'key': 'exam', 'title': title, 'href': href, 'done': done, 'minutes': mins, 'part': 'week', 'group': 'week', 'first': first,
                     'sub': '这周的一套做完了' if done else (f"考前 {sprint['days']} 天 · " if sprinting else '摸底，可以跳过 · ' if first else '')
                     + '词汇、语法、阅读限时一套，这周哪天做都行'})
    if sprinting:
        import exam_sprint as sp
        answered = sp.grammar_today(c, uid, now)
        pts = sp.grammar_nodes(c, uid, sprint['exam'], now)[:6]
        if pts:
            titles = nx.nodes_meta(c)
            names = '、'.join(titles.get(n, {}).get('title', n) for n in pts[:2]) + (f' 等 {len(pts)} 个点' if len(pts) > 2 else '')
            add({'key': 'exam-grammar', 'title': f"考点语法：{names}", 'href': '#/mix/exam/' + sprint['exam'], 'done': answered >= 4,
                 'sub': f'今天做了 {answered} 题' if answered >= 4 else f"{sprint['short']}常考的语法点混着练，8 道题"}, 4, ('grammar', 'exam'), 6)
    stale = __import__('ability_radar').due_today(c, uid, now)
    last_test = c.execute('SELECT MAX(created) FROM next_assess WHERE user_id=?', (uid,)).fetchone()[0]
    if stale and not (last_test and start - 2 * 86400 <= last_test < start):  # a test every few days, not every day
        tested = c.execute('SELECT COUNT(*) FROM next_assess WHERE user_id=? AND created>=?', (uid, start)).fetchone()[0]
        names = '、'.join(dict(__import__('ability_radar').DIMS)[k] for k in stale[:3])
        add({'key': 'assess', 'title': '能力测评', 'href': '#/radar/test', 'done': bool(tested),
             'sub': '今天测过了，雷达图已更新' if tested else f'{names}{"等" if len(stale) > 3 else ""}该测一测了，选一项就行'}, 5, ('other',), 11)
    if minutes >= 30:
        # Easy reading: a lot of easy text builds fluency; one short text a day on longer days.
        n_easy = __import__('easy_reading').read_today(c, uid, start)
        add({'key': 'easy', 'title': '轻松读一篇', 'href': '#/easy', 'done': bool(n_easy),
             'sub': f'今天读了 {n_easy} 篇' if n_easy else '比你的水平低一点，只读不做题'}, 3, ('other',), 10)
    ielts = __import__('ielts_speaking')
    to_ielts = ielts.for_ielts(c, uid, prof)
    if key != 'retell' and (minutes >= 30 or ((prof.get('goal') in ('abroad', 'daily', 'work') or to_ielts) and minutes >= 20)):
        # The speaking route: one role-play scene, unless today's output step is already spoken. Heading for IELTS
        # (abroad, or the IELTS exam): the next 雅思口语 Part 1 topic instead, round after round.
        spoke = c.execute("SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND skill='speaking' AND created>=?", (uid, start)).fetchone()[0]
        if to_ielts:
            t = ielts.next_part1(c, uid)
            add({'key': 'speak', 'title': '口语：' + ('雅思 Part 1 · ' + t['title'] if not spoke else '雅思口语'), 'done': bool(spoke),
                 'href': f"#/speak/ielts/p1-{t['id']}",
                 'sub': '今天说过了' if spoke else '考官问 4 个问题，说完看四项估计分' + ('（再练一轮）' if t['round'] else '')}, 5, ('other',), 9)
        sp = None if to_ielts else __import__('scenarios').listing(c, uid, level)
        if sp and (sp['next'] or spoke):
            nxt = next((x for x in sp['items'] if x['id'] == sp['next']), None)
            # a scene done before comes back as round 2, 3…: one more requirement, or the roles swapped (scenarios.mode_of)
            again = nxt and nxt['rounds'] > 0
            sub = ('今天说过了' if spoke else f"这次多一条：{nxt['challenge']}" if again and nxt['mode'] == 'challenge'
                   else f"换角色：你演{nxt['ai']}，AI 演{nxt['me']}" if again else '和 AI 演一个情景，说四五句')
            add({'key': 'speak', 'title': '口语：' + (nxt['title'] + (f" · 第 {nxt['round']} 轮" if again else '') if nxt and not spoke else '情景对话'),
                 'done': bool(spoke), 'href': '#/speak/' + nxt['id'] if nxt else '#/speak', 'sub': sub}, 5, ('other',), 9)
    if minutes >= 15 and key != 'dictate' and pick:
        add({'key': 'dictate', 'title': '听写三句', 'sub': f"练耳朵，也练拼写 · 今天 {min(3, kind_n.get('dictation', 0))}/3", 'href': f"#/m/{pick['id']}/listen",
             'done': kind_n.get('dictation', 0) >= 3}, 3, ('other',), 12)
    if recite:
        # from 10 minutes it is 必做 and takes the slot the weak spot would have (said out loud, it is the day's output);
        # at 5 it waits under 还有时间的话. Only said at the desk counts: listened today shows as 听过, not done.
        # no longer than what words and today's text leave of the day's minutes, with room for one paragraph at least
        # (背稿 orders its own work by usefulness, so a shorter go does the first things)
        left = recite['days_left']
        spare = minutes - sum(x['minutes'] for x in steps if x['key'] in ('review', 'read'))
        mins = min(recite['minutes'], max(RECITE_MIN, spare))
        add({'key': 'recite', 'title': '背稿：' + recite['title'], 'sub': f'还有 {left} 天上台' if left else '今天上台', 'href': recite['open'],
             'done': recite['state'] == 'done', 'heard': recite['state'] == 'heard'}, mins,
            ('output',) if minutes >= 10 else ('other',), 2.4, must=True if minutes >= 10 else None)
    if b['weak'] and not recite:
        step, mins = _weak_step(c, uid, focus, pick, today_kinds, kind_n, start)
        had = next((x for x in steps if x['key'] == step['key']), None)
        if had:  # already on the list (the output step, 语法复习 …): that one is the weak spot
            step, mins = {k: v for k, v in had.items() if not k.startswith('_') and k != 'minutes'}, had['minutes'] or mins
            steps.remove(had)
        # by the new rule only a test says a skill is behind; chosen by practice alone, it is just more practice
        said = '弱项：' if not __import__('event_service').on() or __import__('ability_radar').behind(c, uid, focus, now) else '加练：'
        add({**step, 'title': said + step['title'], 'weak': focus}, mins, ('output',), 2.5, must=True)
    if back:  # the day back: words, 复听 when it fits, a text; output, grammar and the rest from tomorrow
        steps = [s for s in steps if s['key'] in BACK_KEEP]
    # Packing: part by part in rank order, a step is 必做 if its part has its minutes left (a minute over is fine).
    room = {p: b[p] for p in tb.PARTS}
    for s in sorted(steps, key=lambda s: s['_rank']):
        part = s['_parts'][0] if s['_must'] else next((p for p in s['_parts'] if b[p] > 0 and s['minutes'] <= room[p] + 1), None)  # a part with no minutes today takes nothing
        s['group'], s['part'] = ('must', part) if part else ('extra', s['_parts'][0])
        if part:
            room[part] -= s['minutes']
    must = [s for s in steps if s['group'] == 'must']
    extra = [] if back else sorted((s for s in steps if s['group'] == 'extra'), key=lambda s: s['_rank'])[:EXTRA]
    for s in must + extra:
        for k in ('_parts', '_rank', '_must'):
            s.pop(k)
    # 其他复习 (review-split-plan.md; the owner chose 方案 1): mistakes, saved sentences and patterns due, the first line of
    # 「还有时间的话」, never 必做 — the words are 必做, these wait for time to spare. Not on a day back (the words first).
    oc = vs.other_counts(c, uid, now)
    if oc['due'] and not back:
        extra = [{'key': 'review-other', 'title': f"错题和句型复习 · {oc['due']} 道", 'sub': '做错过的题和收藏的句型，到期再来一次',  # 今日 adds 「· 约 N 分钟」 from minutes
                  'href': '#/review/other', 'done': False, 'minutes': oc['minutes'], 'group': 'extra', 'part': 'other'}] + extra[:EXTRA - 1]
    done = sum(1 for s in must if s['done'])
    # 额外做了 (PRODUCT-CHANGES 10): a scene of the speaking route finished today while the plan had no speaking step
    # (5 or 10 minutes a day: words and today's text only) is said under the plan, one line, not counted in done / total.
    # It counts as a study day and in the weekly report already (a finished scene is a next_skill_events row).
    also = []
    if not any(s['key'] == 'speak' for s in must + extra):
        SC = __import__('scenarios')
        for (pk,) in c.execute("SELECT pack FROM next_skill_events WHERE user_id=? AND kind='dialog' AND pack LIKE 'scene-%' AND created>=? "
                               'GROUP BY pack ORDER BY MIN(created)', (uid, start)):
            if pk[6:] in SC.SCENES:
                also.append({'title': SC.SCENES[pk[6:]][1], 'title_en': SC.SCENES[pk[6:]][2], 'href': '#/speak/' + pk[6:]})
    studied = ps.active_minutes(c, uid, start, now + 1)
    note = '今天练表达，单词留到下次。5 分钟的日子，单词和表达轮着来。' if use_day and not back else ''
    listen = _listen(c, uid, now, minutes, must, extra + week, pick, recite) if nx.phase1() else None
    # Five-minute and return days use 今日's 必做 list. Omit the fixed line so its follow-up
    # bar cannot prompt for more steps after that shorter plan is complete.
    line = None
    if nx.phase1() and not five and not back:
        line = _line(c, uid, now, steps, pick, done_steps, today_kinds, prof, n)
    return {**({'listen': listen} if listen else {}), **({'line': line} if line else {}),
            'minutes': minutes, 'budget': b, 'note': note, 'steps': must + extra + week, 'done': done, 'total': len(must),
            'must_minutes': sum(s['minutes'] for s in must), 'left_minutes': sum(s['minutes'] for s in must if not s['done']),
            'studied': studied, 'over': studied >= tb.over_at(minutes) and done < len(must), 'back': back, 'also': also}


# ---------- weekly report ----------

def report(c, uid, now=None):
    now = now or time.time()
    # The last 7 calendar days, today included (the page shows 「from – to」 and says 这 7 天): from midnight 6 days ago,
    # so every count covers exactly those dates (7×24 hours back reached into an 8th date: 学习天数 8 for a 7-day range).
    # The 7 days before them are the comparison.
    week = (datetime.datetime.fromtimestamp(now, nx.TZ).replace(hour=0, minute=0, second=0, microsecond=0) - datetime.timedelta(days=6)).timestamp()
    prev = week - 7 * 86400
    q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    import progress_service as ps
    # Same activity sources as 每周目标 and 我的进步, over the seven dates printed on this report.
    end = week + 7 * 86400
    days = ps.study_days(c, uid, week, end)
    evts = _events(c, uid, prev)
    def avg(sk, lo, hi):
        s = [e['score'] for e in evts if e['skill'] == sk and lo < e['created'] <= hi]
        return round(sum(s) / len(s), 2) if s else None
    skills = [{'id': sk, 'label': SKILLS[sk], 'now': avg(sk, week, now), 'before': avg(sk, prev, week),
               'count': sum(1 for e in evts if e['skill'] == sk and e['created'] > week)} for sk in EVENT_SKILLS]
    reviews = q("SELECT COUNT(*) FROM next_reviews WHERE user_id=? AND created>=? AND created<? AND rating IN ('again','hard','good','easy') AND "
                + __import__('vocab_service').NOT_UNIT, uid, week, end)
    learned = ps.new_words(c, uid, week, now + 1)  # first answered this week, not just put into the queue
    mastered = q("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND kind='word' AND stability>=21 AND last>=? AND last<?", uid, week, end)
    fixed = q("SELECT COUNT(DISTINCT r.card) FROM next_reviews r JOIN next_cards k ON k.id=r.card WHERE r.user_id=? AND r.created>=? AND r.created<? AND k.source='mistake' AND r.rating IN ('good','easy')", uid, week, end)
    new_mistakes = q("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND source='mistake' AND created>?", uid, week)
    materials = len(ps._finished(c, uid, week, now + 1))  # a text studied again this week counts too
    outputs = q("SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND created>? AND kind IN ('rewrite','retell','dialog','essay','translate','write','ielts-writing')", uid, week)  # ielts-writing: ielts_writing
    minutes = round(reviews * 0.15 + materials * 9 + outputs * 4 + q('SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND created>?', uid, week) * 0.5)
    meta = nx.nodes_meta(c)
    watch = [{'id': n, 'title': meta.get(n, {}).get('title', n)} for n, s in nx.graph_states(c, uid).items() if s['status'] == 'watch'][:3]
    ab = ability(c, uid, now)
    # 接下来的重点 and the six figures both go by today's radar scores, so the report never calls its own highest the lowest
    ar = __import__('ability_radar')
    cur = ar.current(c, uid, now)
    gap = ar.gap_say(c, uid, now, cur)
    focus, on = None, __import__('event_service').on()
    backlog = __import__('vocab_service').counts(c, uid, now)['due']
    if backlog > 100:  # a pile of words due comes first: it only grows while other things are practised
        focus = f'先把单词积压清掉：现在有 {backlog} 个单词到了复习时间。接下来几天，每天先复习一轮，再学新的内容。'
    elif nx.follows_records(nx.profile(c, uid)) and (gap or on):  # 按我的学习记录推荐 off: no advice picked from the records
        what = {'speaking': '每天复述一篇或和 AI 对话一轮', 'writing': '写一段短文让 AI 批改', 'listening': '每天听写三句', 'reading': '先读懂再做理解题',
                'vocab': '每天先把到期的单词复习完', 'grammar': '每天做一轮语法混合复习'}
        if on:  # as the radar ranks them (ability_radar.focus_of); all well: nothing to say
            first = ar.focus_of(ar.ranges(c, uid, now), ar.goals(c, uid)[0])
            name = SKILLS[first['dim']] if first else None
            if first and first['why'] in ('not_yet', 'maybe'):
                focus = f"{name}离目标最远，接下来几天{what[first['dim']]}。"
            elif first:
                focus = f"{name}该再测了，先到「能力」里测一次。" if first['why'] == 'due' else f"{name}还没有可用的测评，先到「能力」里测一次，之后的安排才有依据。"
        else:
            name, do = SKILLS[gap['skill']], what[gap['skill']]
            focus = f'{name}要先测一测，才知道离目标多远（约 5 分钟）。' if gap['say'] == 'test' else f'接下来几天，{do}。' if gap['say'] == 'do' else \
                f"{'' if gap['all'] else '有分数的几项里，'}{name}离目标最远，接下来几天{do}。"
    elif not days:
        focus = '这 7 天还没学：每天 10 分钟，先从今天这篇开始。'
    return {'from': nx._day(week), 'to': nx._day(now), 'days': len(days), 'minutes': minutes, 'materials': materials, 'outputs': outputs,
            'reviews': reviews, 'learned': learned, 'mastered': mastered, 'mistakes_new': new_mistakes, 'mistakes_fixed': fixed,
            'skills': skills, 'watch': watch, 'focus': focus, 'ability': ab['skills'], 'relisten': __import__('relisten_service').week(c, uid, week),
            'progress': ps.week_progress(c, uid, now),  # 这周的一次进步 and 还要接着练 (r29 第 3 项)
            **_week_more(c, uid, now, week, prev, cur)}


def _week_more(c, uid, now, week, prev, cur=None):
    """The rest of the week: easy reading (texts, words, speed), speaking scenes, and how the ability radar moved."""
    import ability_radar as ar, scenarios
    cur = cur or ar.current(c, uid, now)
    n, words, wpm = c.execute('SELECT COUNT(*), COALESCE(SUM(words),0), AVG(wpm) FROM next_easy_reads WHERE user_id=? AND created>=? AND created<?', (uid, week, week + 7 * 86400)).fetchone()
    wpm0 = c.execute('SELECT AVG(wpm) FROM next_easy_reads WHERE user_id=? AND created>=? AND created<?', (uid, prev, week)).fetchone()[0]
    scene = lambda since: {r[0][6:] for r in c.execute("SELECT DISTINCT pack FROM next_skill_events WHERE user_id=? AND kind='dialog' AND pack LIKE 'scene-%' AND created>?", (uid, since))} & set(scenarios.SCENES)
    g, chosen = ar.goals(c, uid)
    snaps = [(r[0], json.loads(r[1]), r[2]) for r in c.execute('SELECT created, scores, source FROM next_radar WHERE user_id=? ORDER BY created', (uid,))]
    last = lambda k, until: next((s[1][k] for s in reversed(snaps) if s[0] <= until and s[1].get(k) is not None), None)
    moves = []
    for k, label in ar.DIMS:  # each skill's score today (cur, as on the radar page), against its latest one from before this week
        now_s = ar._score(cur[k]['index'], g[k])
        if now_s is not None:
            moves.append({'id': k, 'label': label, 'now': now_s, 'before': ar._score(last(k, week), g[k])})
            if __import__('next_service').phase1():  # 第一期 (loop.md P3 ②): 涨 / 跌 only past the threshold
                moves[-1]['change'] = ar.change(c, uid, k, now_s, moves[-1]['before'])
    return {'easy': {'texts': n, 'words': words, 'wpm': round(wpm) if wpm else None, 'wpm_before': round(wpm0) if wpm0 else None},
            'speaking': {'scenes_week': len(scene(week)), 'scenes_done': len(scene(0)), 'scenes_total': len(scenarios.SCENES)},
            'radar': {'moves': moves, 'tests_week': sum(1 for s in snaps if s[0] > week and s[2] != 'auto'), 'goals_chosen': chosen}}


def send_weekly(c, now=None, send=None):
    """The Sunday mail (r27: progress_service.send_weekly): every learner with a bound email, with a link to stop it."""
    return __import__('progress_service').send_weekly(c, now, send)


# ---------- routes ----------

def post_skill(c, uid, data):
    """Practice the page marks (dictation, sound discrimination). A dictated sentence of a text is marked again here when
    the page sends what was written ('rule'); anything else is the page's own report ('self')."""
    kind = data.get('kind')
    allowed = {'dictation': 'listening', 'discriminate': 'pronunciation'}
    if kind not in allowed or not isinstance(data.get('score'), (int, float)):
        return {'error': '记录格式不正确'}, 400
    pack = data.get('pack') if isinstance(data.get('pack'), str) and len(data['pack']) <= 80 else None
    typed = data['typed'][:2000] if isinstance(data.get('typed'), str) else None
    target = data['target'][:2000] if isinstance(data.get('target'), str) else None
    key = operation(data, kind, pack, data['score'], target, typed)
    if key is False:
        return {'error': '记录格式不正确'}, 400
    level, score, evaluator = None, data['score'], 'self'
    if pack:
        row = nx._pack_row(c, uid, pack)
        if row:
            p = json.loads(row['content'])
            level = nx.cefr(p)
            if kind == 'dictation' and typed is not None and _a_sentence_of(p, target):
                score, evaluator = dictation_marks(target, typed)['score'], 'rule'
    if not log(c, uid, allowed[kind], kind, score, level, pack, op=key[0], fp=key[1], evaluator=evaluator):
        return {'error': '这个操作号已经用过'}, 409
    return {'ok': True}, 200


def _a_sentence_of(p, target):
    """Whether `target` is one whole sentence of the text (a speaker's name aside): only such a line is marked here."""
    words = lambda s: [w.lower() for w in DICT_TOKEN.findall(re.sub(r'^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+', '', s or '').replace('’', "'"))]
    want = words(target)
    if not want:
        return False
    return any(want == words(s) for body in (p.get('body'), p.get('original')) if isinstance(body, str) for s in nx.sentences(body))


def get(c, uid, path, q):
    if path == '/api/next/ability':
        return {**ability(c, uid), 'suggest': suggest_level(c, uid)}, 200
    if path == '/api/next/report':
        return report(c, uid), 200
    return None


def post(c, uid, path, data):
    if path == '/api/next/skill':
        return post_skill(c, uid, data)
    if path == '/api/next/dictation/check':  # 听写三级 (the 内测版 only)
        return dictation_check(c, uid, data) if nx.phase1() else nx.PHASE1_OFF
    return None


# ---------- 听写三级 (scenes/dictation-page.md, B9; A0 12-01): 单词、句子、段落, the 内测版 only ----------
# One way to mark what was written, for all three (and the same alignment as 学一篇's 听写, 21-study-listen.js wordDiff):
# the words of the text against the words written, each wrong one with a reason a rule can tell: missed, an extra word,
# spelling (heard, spelt wrong), heard as another word (a homophone said so), or a weak / linked word (and, of, the …
# said lightly, or run on from the word before). The score is the text's words written right over its words.

DICT_FILE = Path(__file__).resolve().parent / 'corpus_data' / 'tem4.json'
DICT_TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
# Exact surface forms only. Keep in sync with SPELLING_PAIRS in 60-review.js.
# Word-book deduplication also merges sense-dependent words (e.g. tyre/tire).
_DICT_SPELLING = {
    'centre': 'center', 'centres': 'centers', 'centred': 'centered',
    'centring': 'centering', 'colour': 'color', 'colours': 'colors',
    'coloured': 'colored', 'colouring': 'coloring', 'colourful': 'colorful',
    'colourless': 'colorless', 'organise': 'organize', 'organises': 'organizes',
    'organised': 'organized', 'organising': 'organizing', 'organisation': 'organization',
    'organisations': 'organizations', 'travelling': 'traveling', 'travelled': 'traveled',
    'traveller': 'traveler', 'travellers': 'travelers', 'favourite': 'favorite',
    'favourites': 'favorites', 'behaviour': 'behavior', 'behaviours': 'behaviors',
    'neighbour': 'neighbor', 'neighbours': 'neighbors', 'neighbourhood': 'neighborhood',
    'neighbourhoods': 'neighborhoods', 'labour': 'labor', 'honour': 'honor',
    'humour': 'humor', 'flavour': 'flavor', 'flavours': 'flavors',
    'recognise': 'recognize', 'recognises': 'recognizes', 'recognised': 'recognized',
    'recognising': 'recognizing', 'analyse': 'analyze', 'analysed': 'analyzed',
    'analysing': 'analyzing', 'jewellery': 'jewelry', 'pyjamas': 'pajamas',
    'cosy': 'cozy', 'catalogue': 'catalog', 'catalogues': 'catalogs', 'realise': 'realize', 'realises': 'realizes',
    'realised': 'realized', 'realising': 'realizing', 'realisation': 'realization',
}
DICT_WEAK = set('a an the and but or of to for from at in on as than that them him her his us your you can could would '
                'should will shall have has had was were is are am be been do does some there'.split())
DICT_SAME = [set(g.split()) for g in (
    "there their they're", 'to too two', 'here hear', 'right write', 'know no', 'new knew', 'its it\'s', "your you're",
    'weather whether', 'whole hole', 'buy by bye', 'see sea', 'week weak', 'meet meat', 'piece peace', 'son sun', 'one won',
    'for four', 'eight ate', 'which witch', 'wear where', 'hour our', 'break brake', 'flower flour', 'road rode',
    'sale sail', 'mail male', 'pair pear', 'plain plane', 'red read', 'tail tale', 'wait weight', 'way weigh', 'cell sell')]
DICT_PASSAGES_TOTAL = 20  # 「听写 20 段，正确率过八成」 (B9's milestone)
_DICT = {'mtime': None, 'items': []}


def dictation_texts():
    """The 段落 of 备考专四 (B4, corpus_data/tem4.json 'dictation'); [] when the file is not on this server."""
    try:
        m = DICT_FILE.stat().st_mtime
    except OSError:
        return []
    if _DICT['mtime'] != m:
        _DICT['items'], _DICT['mtime'] = json.loads(DICT_FILE.read_text(encoding='utf-8')).get('dictation', []), m
    return _DICT['items']


def _near(a, b):
    """Spelt wrong rather than heard wrong: most letters the same."""
    return len(a) >= 3 and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.7


def _same(a, b):
    return any(a in s and b in s for s in DICT_SAME)


def _pairs(es, gs):
    """Which written word goes with which word of the text inside a run where they differ (「in an hour」 written
    「in our」: hour–our, an missed), in order: the pairing with the most letters in common (a homophone counts as
    a whole match), each side used once."""
    sim = lambda a, b: 1.0 if _same(a, b) else difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    n, m = len(es), len(gs)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best[i][j] = max(best[i + 1][j], best[i][j + 1], sim(es[i], gs[j]) + best[i + 1][j + 1])
    out, i, j = [], 0, 0
    while i < n and j < m:
        if best[i][j] == sim(es[i], gs[j]) + best[i + 1][j + 1] and (sim(es[i], gs[j]) >= 0.4 or n == m):
            out.append((i, j)); i += 1; j += 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def dictation_marks(target, typed):
    """{'words': [{w, ok} | {w, ok: False, why, wrote?} | {extra}], 'right', 'of', 'score'} in the text's order."""
    exp = DICT_TOKEN.findall((target or '').replace('’', "'"))  # a curly apostrophe (don’t) is the straight one typed
    got = DICT_TOKEN.findall((typed or '').replace('’', "'"))
    lo_e, lo_g = [w.lower() for w in exp], [w.lower() for w in got]
    out = []

    def missed(i):
        w = lo_e[i]
        prev = lo_e[i - 1] if i else ''
        if w in DICT_WEAK:
            return {'w': exp[i], 'ok': False, 'why': 'weak'}
        if prev and prev[-1] not in 'aeiouy' and w[0] in 'aeiou':  # run on from the word before (look at it, an apple)
            return {'w': exp[i], 'ok': False, 'why': 'link', 'prev': exp[i - 1]}
        return {'w': exp[i], 'ok': False, 'why': 'missing'}

    # Align on spelling keys only. Keep actual words for feedback and error classification.
    keys_e = [_DICT_SPELLING.get(w, w) for w in lo_e]
    keys_g = [_DICT_SPELLING.get(w, w) for w in lo_g]
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, keys_e, keys_g, autojunk=False).get_opcodes():
        if op == 'equal':
            out += [{'w': exp[i], 'ok': True} for i in range(a1, a2)]
        elif op == 'delete':
            out += [missed(i) for i in range(a1, a2)]
        elif op == 'insert':
            out += [{'extra': got[j]} for j in range(b1, b2)]
        else:
            pairs = dict((a1 + i, b1 + j) for i, j in _pairs(lo_e[a1:a2], lo_g[b1:b2]))
            used, j0 = set(pairs.values()), b1
            for i in range(a1, a2):
                if i not in pairs:
                    out.append(missed(i))
                    continue
                j = pairs[i]
                out += [{'extra': got[x]} for x in range(j0, j) if x not in used]
                j0 = j + 1
                e, g = lo_e[i], lo_g[j]
                # close and no word: spelt wrong (borow); a real word written is a word heard (loom for room, our for hour)
                why = ('same' if _same(e, g) else 'spelling' if _near(e, g) and not nx.lookup(g)
                       else 'weak' if e in DICT_WEAK else 'heard')
                out.append({'w': exp[i], 'ok': False, 'why': why, 'wrote': got[j]})
            out += [{'extra': got[x]} for x in range(j0, b2) if x not in used]
    right = sum(1 for x in out if x.get('ok'))
    return {'words': out, 'right': right, 'of': len(exp), 'score': round(right / len(exp), 3) if exp else 0.0}


def _dictation_voices(pid):
    """The voices this passage is recorded in on this server (all three files of a voice present)."""
    return [v for v in nx.VOICES if all(nx.audio_file(v, pid + s, x) for s, x in (('', 'json'), ('', 'm4a'), ('-slow', 'm4a')))]


def _dictation_best(c, uid, since=0):
    """{passage id: best score} of the learner's passage dictations since then."""
    return {r['pack']: r['best'] for r in c.execute(
        "SELECT pack, MAX(score) best FROM next_skill_events WHERE user_id=? AND kind='dictation' AND pack LIKE 'tem4-dict-%' AND created>=? GROUP BY pack",
        (uid, since))}


def dictation_passages(c, uid, days=60, min_score=0.8):
    """For 「听写 20 段，正确率过八成」 (B9's path page): the different passages written at min_score or better in the last
    days (a passage done again counts once, its best try); ready: how many can be practised on this server now (their
    recordings installed), so the milestone shows only when there is something behind it."""
    best = _dictation_best(c, uid, time.time() - days * 86400) if uid else {}
    ready = sum(1 for t in dictation_texts() if _dictation_voices(t['id']))
    return {'n': sum(1 for s in best.values() if s >= min_score - 1e-9), 'total': DICT_PASSAGES_TOTAL, 'ready': ready}


def _dictation_words(c, uid, n=10):
    """单词: today's words (due, then new in the plan) and those forgotten in the last 14 days, with a recording; the word
    itself stays on the server until it is checked (the page has its card id and its sound only)."""
    vs = __import__('vocab_service')
    now, out, seen = time.time(), [], set()
    rows = c.execute("SELECT r.card FROM next_reviews r JOIN next_cards k ON k.id=r.card WHERE r.user_id=? AND r.rating='again' AND r.created>? "
                     "AND k.kind='word' ORDER BY r.created DESC", (uid, now - 14 * 86400)).fetchall()
    ids = [r[0] for r in rows]
    ids += [r[0] for r in c.execute("SELECT id FROM next_cards WHERE user_id=? AND kind='word' AND due<=? AND COALESCE(known,0)=0 ORDER BY due LIMIT 40",
                                    (uid, now + 86400))]
    for cid in ids:
        if cid in seen:
            continue
        seen.add(cid)
        r = c.execute("SELECT id, norm FROM next_cards WHERE id=? AND user_id=?", (cid, uid)).fetchone()
        audio = vs.word_audio(r['norm']) if r and r['norm'] and ' ' not in r['norm'] else {}
        if audio:
            out.append({'id': r['id'], 'audio': audio})
        if len(out) == n:
            break
    return out


def _dictation_sentences(c, uid, level, n=5):
    """句子: the dictation sentence (dictation_index) of featured texts with a recording, the learner's level first (else
    the nearest one recorded), texts they studied first; each as its text and sentence number, played from the
    text's narration (NAR)."""
    lab = __import__('lab_service')
    studied = {r[0] for r in c.execute("SELECT DISTINCT pack FROM next_progress WHERE user_id=?", (uid,))}
    voices, version = nx.audio_index()
    picks = []
    for _, p in nx._public_packs(c):
        if not voices.get(p['id']) or nx.cefr(p) not in LEVELS or type(p.get('dictation_index')) is not int:
            continue
        try:
            line = lab.dictation_line(p)
        except (IndexError, KeyError):
            continue
        ss = nx.sentences(p['body'])
        if line not in ss:
            continue
        picks.append((abs(LEVELS.index(nx.cefr(p)) - LEVELS.index(level if level in LEVELS else 'B1')), p['id'] not in studied, p['id'], ss.index(line), p))
    picks.sort(key=lambda x: x[:3])
    done = {r[0] for r in c.execute("SELECT DISTINCT pack FROM next_skill_events WHERE user_id=? AND kind='dictation'", (uid,))}
    near = [x for x in picks if x[0] == picks[0][0]] if picks else []  # the nearest level there is
    fresh = [x for x in near if x[2] not in done] or near
    return [{'pack': pid, 'i': i, 'title': p.get('title_en') or p['title'], 'voices': voices[pid], 'version': version}
            for _, _, pid, i, p in fresh[:n]]


def dictation_overview(c, uid):
    level = (nx.profile(c, uid) or {}).get('level') or 'B1'
    texts = dictation_texts()
    best = _dictation_best(c, uid)
    # 上次 and 做过 count 学一篇's 听写 too (the same sentences, /api/next/skill kind dictation): written once is written
    last = c.execute("SELECT score FROM next_skill_events WHERE user_id=? AND kind='dictation' AND pack NOT LIKE 'tem4-dict-%' ORDER BY id DESC LIMIT 1",
                     (uid,)).fetchone()
    passages = [t for t in texts if _dictation_voices(t['id'])]
    return {'word': {'n': len(_dictation_words(c, uid))},
            'sentence': {'n': len(_dictation_sentences(c, uid, 'C1' if level == 'C1' else level)), 'last': last[0] if last else None},
            'passage': {'n': len(passages), 'done': len([t for t in passages if t['id'] in best]), 'of': len(passages),
                        'milestone': dictation_passages(c, uid)}}


def dictation_passage(c, uid, pid=''):
    """One passage to write (the one asked for, else the first not done yet): no text before it is checked."""
    texts = [t for t in dictation_texts() if _dictation_voices(t['id'])]
    if not texts:
        return {'error': '还没有段落'}, 404
    best = _dictation_best(c, uid)
    t = next((x for x in texts if x['id'] == pid), None) if pid else next((x for x in texts if x['id'] not in best), texts[0])
    if not t:
        return {'error': '没有这一段'}, 404
    k = texts.index(t)
    return {'id': t['id'], 'title': t['title'], 'title_en': t.get('title_en', ''), 'level': t.get('level', ''), 'words': len(DICT_TOKEN.findall(t['text'].replace('’', "'"))),
            'chunks': len(t.get('chunks') or []), 'voices': _dictation_voices(t['id']), 'version': nx.audio_index()[1], 'index': k + 1, 'of': len(texts),
            'best': best.get(t['id']), 'next': texts[(k + 1) % len(texts)]['id']}, 200


def dictation_check(c, uid, data):
    """Mark what was written: 单词 (a word card), 句子 (a text's sentence), 段落 (a passage). 句子 and 段落 are listening
    evidence (next_skill_events dictation: the radar, 建议换水平); 单词 is spelling, not counted there."""
    level, typed = data.get('level'), data.get('typed') if isinstance(data.get('typed'), str) else ''
    typed = typed[:2000]
    if level == 'word':
        cid = data.get('id') if type(data.get('id')) is int and 0 < data.get('id') < 2 ** 62 else -1
        r = c.execute("SELECT norm FROM next_cards WHERE id=? AND user_id=? AND kind='word'", (cid, uid)).fetchone()
        if not r:
            return {'error': '没有这个词'}, 404
        out = dictation_marks(r['norm'], typed)
        extra = sum(1 for x in out['words'] if 'extra' in x)
        if extra:  # one word asked: guesses written beside it do not make it right
            out['score'] = round(out['right'] / (out['of'] + extra), 3)
        return {**out, 'text': r['norm']}, 200
    if level == 'sentence':
        row = nx._pack_row(c, uid, str(data.get('pack', '')))
        i = data.get('i')
        if not row or type(i) is not int or not 0 <= i < 10000:
            return {'error': '没有这一句'}, 404
        p = json.loads(row['content'])
        ss = nx.sentences(p['body'])
        if not 0 <= i < len(ss):
            return {'error': '没有这一句'}, 404
        text = re.sub(r'^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+', '', ss[i])  # a speaker's name is shown, not read
        out = dictation_marks(text, typed)
        log(c, uid, 'listening', 'dictation', out['score'], nx.cefr(p), p['id'])
        return {**out, 'text': text}, 200
    if level == 'passage':
        t = next((x for x in dictation_texts() if x['id'] == data.get('id')), None)
        if not t:
            return {'error': '没有这一段'}, 404
        out = dictation_marks(t['text'], typed)
        log(c, uid, 'listening', 'dictation', out['score'], t.get('level') if t.get('level') in LEVELS else None, t['id'])
        return {**out, 'text': t['text'], 'chunks': t.get('chunks') or [], 'best': max(out['score'], _dictation_best(c, uid).get(t['id']) or 0)}, 200
    return {'error': '听写的级别不对'}, 400


def dictation_get(c, uid, path, q):
    if not nx.phase1():
        return nx.PHASE1_OFF
    if not uid:
        return {'error': '请先登录'}, 401
    if path == '/api/next/dictation':
        return dictation_overview(c, uid), 200
    if path == '/api/next/dictation/word':
        return {'items': _dictation_words(c, uid)}, 200
    if path == '/api/next/dictation/sentence':
        level = (nx.profile(c, uid) or {}).get('level') or 'B1'
        return {'items': _dictation_sentences(c, uid, level)}, 200
    if path == '/api/next/dictation/passage':
        return dictation_passage(c, uid, (q.get('id') or [''])[0])
    return None
