"""考试冲刺 (r27): the exam a learner is preparing for and its date, a countdown word plan, the score trend of
考试练习, and practice on single question types (exam_types.py: original items, never past papers).

The exam and its date live in next_profiles (columns exam, exam_date; next_service.schema). The countdown takes the
words not yet studied in that exam's word book and the days left, keeps the last week for review, and says how many
new words a day finish the book in time and whether the learner's plan does. More than EASY_MAX new words a day are
not remembered (a month later the reviews come to four or five times that), so past it the plan says so and suggests
the most common words first (every word book is ordered most common first). In the last SPRINT_DAYS days 今日's plan
adds the weekly practice set and a round on that exam's grammar points (skills_service.daily_path).
"""
import datetime, json, math, random, re, time

import next_service as nx
import exam_service as ES
from ui_lang import L, lang

SPRINT_DAYS = 28
REVIEW_DAYS = 7
EASY_MAX = 40
TREND_N = 12
TYPES_NOTE = '题型专练的题目是原创题，由 AI 辅助编写，按这个考试的题型和难度出，不是真题，也不取自任何真题或教辅。'


def schema(c):
    c.executescript('''CREATE TABLE IF NOT EXISTS next_exam_type_results(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
      exam TEXT NOT NULL, type TEXT NOT NULL, set_id TEXT NOT NULL, right INTEGER NOT NULL, total INTEGER NOT NULL, created REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS next_exam_type_results_user ON next_exam_type_results(user_id, exam, type, created);''')


def short(exam):
    import vocab_service as vs
    return {b: t for t, b in vs.EXAM_GOALS}.get(exam) or ES.EXAMS[exam]['title']


# 全英文界面: the English names of the question types (here, not in the page's tables: 改错 means something else there),
# and the exam names 今日's 考试小练 line is written with ("CET-4 drill": a row there is one line on a small phone, so
# the question type goes in the line under it)
SHORT_EN = {'zk': 'Zhongkao', 'gk': 'Gaokao', 'cet4': 'CET-4', 'cet6': 'CET-6', 'ky': 'Kaoyan', 'tem4': 'TEM-4', 'tem8': 'TEM-8', 'ielts': 'IELTS'}
TITLE_EN = {'完形填空': 'Cloze', '补全对话': 'Dialogue gaps', '七选五': 'Missing sentences', '选词填空': 'Word bank', '段落匹配': 'Paragraph matching',
            '新题型（七选五）': 'Missing sentences', '语法与词汇': 'Grammar and words', '语言知识': 'Language knowledge', '改错': 'Error correction',
            '段落标题匹配': 'Matching headings', '阅读一篇': 'One reading',
            '选择题': 'Multiple choice', '信息配对': 'Matching information', '摘要填空': 'Summary completion', '句子、表格和笔记填空': 'Sentence, table and note completion'}


UNNAMED = ('第一组', '第二组')  # sets with no title of their own: "Set 1 of 2" on the English page says it


def _title(zh):
    return L(zh, TITLE_EN.get(zh, zh))


def available():
    """The exams a learner can choose: the ones whose word book is there (中考、高考、专四、专八 are data books)."""
    import vocab_service as vs
    books = vs.book_words()
    return [k for k, e in ES.EXAMS.items() if e['book'] in books]


def _today(now=None):
    return datetime.datetime.fromtimestamp(now or time.time(), nx.TZ).date()


def goal(c, uid):
    if not uid:
        return None
    r = c.execute('SELECT * FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
    if not r or r['exam'] not in ES.EXAMS:
        return None
    return {'exam': r['exam'], 'date': r['exam_date'] or None, 'title': ES.EXAMS[r['exam']]['title'], 'short': short(r['exam']),
            **({'target': target_of(r)} if r['exam'] == 'ielts' and nx.ielts() else {})}


# ---------- 雅思目标分 (雅思备考 1a, the 内测版 only: nx.ielts; shared notes ielts/split.md) ----------
# The overall band the learner aims at, 5.5–8 in half bands, and each of the four skills if they like (else the
# overall). Kept with the exam goal (next_profiles.exam_target); only for IELTS; cleared with another exam.
IELTS_BANDS = tuple(x / 2 for x in range(11, 17))
IELTS_SKILLS = ('speaking', 'writing', 'listening', 'reading')


def parse_target(t):
    """(target, None) or (None, error); None / {} / '' clears it."""
    if not t:
        return None, None
    def num(v):
        try:
            return float(v) if not isinstance(v, bool) and isinstance(v, (int, float)) else None
        except OverflowError:
            return None
    if not isinstance(t, dict) or num(t.get('overall')) not in IELTS_BANDS:
        return None, '目标分要在 5.5 到 8 之间，半分一档'
    sk = t.get('skills') or {}
    if not isinstance(sk, dict) or any(k not in IELTS_SKILLS or (v is not None and num(v) not in IELTS_BANDS) for k, v in sk.items()):
        return None, '目标分要在 5.5 到 8 之间，半分一档'
    overall = num(t['overall'])
    return {'overall': overall, 'skills': {k: num(sk[k]) if sk.get(k) is not None else overall for k in IELTS_SKILLS}}, None


def target_changed(sent, kept):
    """Whether a profile save changes the target: the same overall band without skills (the pages send only the overall)
    keeps the four skills as they were; the same target sent back writes nothing."""
    t = parse_target(sent)[0] if sent else None
    if not sent:
        return bool(kept)
    if t is None:
        return True  # not a target: set_target says why
    if kept and t['overall'] == kept['overall'] and not (isinstance(sent, dict) and sent.get('skills')):
        return False
    return t != kept


def target_of(r):
    """The stored target of a next_profiles row, or None."""
    raw = r['exam_target'] if 'exam_target' in r.keys() else None
    try:
        return parse_target(json.loads(raw))[0] if raw else None
    except (TypeError, ValueError):
        return None


def set_target(c, uid, t):
    """The target alone (我的考试, 开局): only with IELTS as the exam."""
    if not nx.ielts():
        return nx.IELTS_OFF
    t, err = parse_target(t)
    if err:
        return {'error': err}, 400
    g = goal(c, uid)
    if t and (not g or g['exam'] != 'ielts'):
        return {'error': '目标分只给雅思用'}, 400
    if not c.execute('UPDATE next_profiles SET exam_target=? WHERE user_id=?', (json.dumps(t) if t else None, uid)).rowcount:
        return {'error': '请先回答几个问题，设好学习目标和水平'}, 400
    c.commit()
    return {'goal': goal(c, uid), 'countdown': countdown(c, uid)}, 200


def set_goal(c, uid, data, now=None):
    exam = data.get('exam') or ''
    if exam and exam not in available():
        return {'error': '没有这个考试'}, 400
    date = data.get('date') or ''
    if exam and date:
        try:
            d = datetime.date.fromisoformat(str(date)[:10])
        except ValueError:
            return {'error': '考试日期的格式不对'}, 400
        today = _today(now)
        if not today <= d <= today + datetime.timedelta(days=3 * 366):
            return {'error': '考试日期要在今天以后、三年以内'}, 400
        date = d.isoformat()
    else:
        date = ''
    target, keep = None, True
    if nx.ielts() and 'target' in data:
        target, err = parse_target(data.get('target'))
        if err:
            return {'error': err}, 400
        target = target if exam == 'ielts' else None  # another exam with an old target (a guest's saved choices): dropped, not refused
        keep = False
    if not c.execute('UPDATE next_profiles SET exam=?, exam_date=?, updated=? WHERE user_id=?', (exam or None, date or None, time.time(), uid)).rowcount:
        return {'error': '请先回答几个问题，设好学习目标和水平'}, 400
    if exam != 'ielts' or not keep:  # another exam: no IELTS target left behind
        c.execute('UPDATE next_profiles SET exam_target=? WHERE user_id=?', (json.dumps(target) if target else None, uid))
    c.commit()
    return {'goal': goal(c, uid), 'countdown': countdown(c, uid, now)}, 200


def countdown(c, uid, now=None, g=None):
    """Words left in the exam's book against the days left: {status, days, left, need, daily, suggest, …}.
    status: done (every word studied), no_date, past, today, no_plan / other_book (the plan is on another book),
    on_time, behind."""
    import vocab_service as vs
    g = g or goal(c, uid)
    if not g:
        return None
    now = now or time.time()
    book = ES.EXAMS[g['exam']]['book']
    words = vs.book_words().get(book, [])
    p = vs.plan(c, uid)
    studied = {r[0] for r in c.execute("SELECT norm FROM next_cards WHERE user_id=? AND (state!='new' OR known=1)", (uid,))}
    started = sum(1 for _, w in words if w in studied)
    skipped = vs._skipped(book, (p.get('skip_rank') or 0) if p else 0)
    left = max(0, len(words) - started - skipped)
    on_book = bool(p and p['book'] == book)
    daily = p['daily_new'] if on_book else 0
    # what was really learned: words of this book first studied in the last seven days
    inbook = {w for _, w in words}
    recent = sum(1 for (w,) in c.execute("SELECT norm FROM next_cards WHERE user_id=? AND source='book' AND state!='new' AND created>=?",
                                         (uid, now - 7 * 86400)) if w in inbook)
    out = {**g, 'book': book, 'book_title': vs.book_title(book), 'size': len(words), 'started': started, 'skipped': skipped, 'left': left,
           'daily': daily, 'week_avg': round(recent / 7, 1), 'plan_book': p['book'] if p else None,
           'plan_book_title': vs.book_title(p['book']) if p else None, 'retention': p['retention'] if p else 0.9,
           'plan_days': int((now - p['updated']) // 86400) if p else 0,  # a plan changed this week: its pace cannot be judged yet
           'days': None, 'sprint': False, 'need': None, 'suggest': None, 'reach': None, 'too_many': False}
    today = _today(now)
    if g['date']:
        out['days'] = (datetime.date.fromisoformat(g['date']) - today).days
        out['sprint'] = 0 <= out['days'] <= SPRINT_DAYS
    days = out['days']
    if days is not None and days < 0:
        out['status'] = 'past'
    elif days == 0:
        out['status'] = 'today'
    elif not left:
        out['status'] = 'done'
    elif days is None:
        out['status'] = 'no_date'
        if daily:
            out['finish'] = (today + datetime.timedelta(days=math.ceil(left / daily))).isoformat()
    else:
        study = max(1, days - min(REVIEW_DAYS, days // 3))  # the last week (a third of a short run-up) is for review only
        need = math.ceil(left / study)
        out.update(study_days=study, review_days=days - study, need=need,
                   last_new=(today + datetime.timedelta(days=study)).isoformat(), reach=min(left, daily * study))
        out['status'] = 'no_plan' if not p else 'other_book' if not on_book else 'on_time' if daily >= need else 'behind'
        if out['status'] != 'on_time':
            out['too_many'] = need > EASY_MAX
            out['suggest'] = EASY_MAX if need > EASY_MAX else min(EASY_MAX, max(5, math.ceil(need / 5) * 5))
            out['suggest_reach'] = min(left, out['suggest'] * study)
    return out


def brief(c, uid, now=None):
    """One line for 今日's plan header: the exam, the days left and whether the word plan keeps up."""
    cd = countdown(c, uid, now)
    if not cd:
        return None
    return {k: cd[k] for k in ('exam', 'short', 'days', 'status', 'sprint')}


# ---------- 成绩走势 ----------

def trend(c, uid, exam, limit=TREND_N):
    """The latest practice sets of an exam, oldest first: total and each part (词汇/语法/阅读) as percentages."""
    if not uid:
        return []
    rows = c.execute('SELECT score, total, parts, created FROM next_exam_results WHERE user_id=? AND exam=? ORDER BY created DESC LIMIT ?',
                     (uid, exam, limit)).fetchall()
    out = []
    for r in rows[::-1]:
        parts = {p['key']: round(100 * p['right'] / p['of']) for p in json.loads(r['parts']) if p.get('of')}
        out.append({'pct': round(100 * r['score'] / r['total']) if r['total'] else 0, 'parts': parts,
                    'day': nx._day(r['created'])})
    return out


# ---------- 题型专练 ----------

IELTS_NEW_TYPES = ('choice', 'match', 'summary', 'gap')  # 雅思备考 1i: on the 内测版 only (nx.ielts)


def _types(exam):
    import exam_types
    ts = exam_types.TYPES.get(exam, [])
    if exam == 'ielts' and not nx.ielts():
        ts = [t for t in ts if t['id'] not in IELTS_NEW_TYPES]
    return ts


def _type(exam, tid):
    return next((t for t in _types(exam) if t['id'] == tid), None)


def type_list(c, uid, exam):
    last = {}
    if uid:
        for r in c.execute('SELECT type, right, total, set_id FROM next_exam_type_results WHERE user_id=? AND exam=? ORDER BY created', (uid, exam)):
            last.setdefault(r['type'], {'done': set()})
            last[r['type']].update(right=r['right'], total=r['total'])
            last[r['type']]['done'].add(r['set_id'])
    out = []
    for t in _types(exam):
        l = last.get(t['id'])
        out.append({'id': t['id'], 'title': _title(t['title']), 'how': t['how'], 'sets': len(t['sets']), 'items': sum(len(s['items']) for s in t['sets']),
                    'last': {'right': l['right'], 'of': l['total']} if l else None, 'done': len(l['done']) if l else 0})
    return out


def _public_set(t, s):
    """A set as the learner sees it: no answers, no explanations."""
    k = t['kind']
    title = s.get('title', '')
    out = {'id': s['id'], 'title': '' if title in UNNAMED and lang() == 'en' else title, 'kind': k}
    if k in ('cloze', 'bank') or (k == 'choice' and s.get('text')):  # 雅思选择题 have a passage
        out['text'] = s['text']
    if k in ('tfng',):
        out['text'] = s['text']
    if k == 'bank' and s.get('source'):  # 雅思摘要填空
        out['source'] = s['source']
    if k == 'gap':  # 雅思填空: typed, from the passage
        out.update(source=s['source'], limit=s['limit'], form=s['form'], **({'table': s['table']} if s.get('table') else {'text': s['text']}))
    if k in ('match', 'headings'):
        out['paras'] = s['paras']
    if k == 'proof':
        out['lines'] = s['lines']
    if k in ('bank', 'headings'):
        out['bank'] = s['bank']
    if k in ('cloze', 'choice'):
        out['items'] = [{'prompt': it.get('prompt', ''), 'options': it['options']} for it in s['items']]
    elif k == 'tfng':
        out['items'] = [{'prompt': it['prompt'], 'options': ['TRUE', 'FALSE', 'NOT GIVEN']} for it in s['items']]
    elif k == 'match':
        out['items'] = [{'prompt': it['prompt']} for it in s['items']]
    elif k == 'proof':
        out['items'] = [{'line': it['line']} for it in s['items']]
    else:
        out['items'] = [{} for _ in s['items']]
    return out


def type_set(c, uid, exam, tid, want=None):
    """The next set of a type: the one done least often (a set asked for by id when given)."""
    if _reading_tid(tid):
        return reading_set(c, uid, exam, tid, want)
    t = _type(exam, tid)
    if not t or exam not in available():
        return {'error': '没有这个题型'}, 404
    sets = t['sets']
    if want:
        s = next((x for x in sets if x['id'] == want), None)
        if not s:
            return {'error': '没有这一组'}, 404
    else:
        done = {}
        if uid:
            for (sid,) in c.execute('SELECT set_id FROM next_exam_type_results WHERE user_id=? AND exam=? AND type=?', (uid, exam, tid)):
                done[sid] = done.get(sid, 0) + 1
        s = min(sets, key=lambda x: (done.get(x['id'], 0), sets.index(x)))
    return {'exam': exam, 'exam_title': ES.EXAMS[exam]['title'], 'type': tid, 'title': _title(t['title']), 'how': t['how'], 'note': TYPES_NOTE,
            'set': _public_set(t, s), 'index': sets.index(s) + 1, 'of': len(sets)}, 200


def _norm(w):
    return ''.join(ch for ch in str(w).lower() if ch.isalpha() or ch in "'-")


def _gap(text, n):
    """The sentence of a gap-fill text that holds gap n (as ____, the other gaps as …); a gap that is a whole sentence
    (七选五, 补全对话) with the sentence either side."""
    parts = [x.strip() for x in re.split(r'(?<=[.!?"”])\s+|\n+', text) if x.strip()]
    k = next((j for j, x in enumerate(parts) if '{%d}' % n in x), None)
    if k is None:
        return ''
    alone = not re.search(r'[A-Za-z]{2}', re.sub(r'\{\d+\}', '', parts[k]))
    out = ' '.join(parts[max(0, k - 1):k + 2] if alone else parts[k:k + 1])
    return re.sub(r'\{(\d+)\}', lambda m: '____' if m.group(1) == str(n) else '…', out)


def _four(n, answer, seed):
    """Four of n options for a review card, the right one among them: (option indexes, the right one's place)."""
    if n <= 4:
        return list(range(n)), answer
    rnd = random.Random(seed)
    idx = [answer] + rnd.sample([j for j in range(n) if j != answer], 3)
    rnd.shuffle(idx)
    return idx, idx.index(answer)


def _mistake(c, uid, exam, t, s, i, it):
    """A wrong answer in 题型专练 as a question card for 错题本 (as a missed comprehension question is, nx.check): the
    item with its sentence of the text, four options, and the explanation or the sentence it rests on."""
    k, seed, passage = t['kind'], f'{exam}:{s["id"]}:{i}:review', None
    if k == 'proof':
        line = s['lines'][it['line']]
        words = list(dict.fromkeys(w for w in re.findall(r"[A-Za-z'-]+", line) if _norm(w) != _norm(it['wrong'])))
        rnd = random.Random(seed)
        opts = [it['wrong']] + rnd.sample(words, min(3, len(words)))
        rnd.shuffle(opts)
        prompt, ans = line, opts.index(it['wrong'])
        ev = it['why'] + (f"（改成 {it['fix']}）" if it['fix'] else '（删去这个词）')
    else:
        if k in ('cloze', 'bank'):
            prompt = _gap(s['text'], i + 1)
        elif k == 'headings':
            prompt = ' '.join(nx.sentences(s['paras'][i])[:2])  # the paragraph's start says what it is about
        else:
            prompt = it.get('prompt', '')
        opts = (s['bank'] if k in ('bank', 'headings') else [f"{'ABCDEFGHIJ'[j]}. " + ' '.join(p.split()[:10]) + ' …' for j, p in enumerate(s['paras'])]
                if k == 'match' else ['TRUE', 'FALSE', 'NOT GIVEN'] if k == 'tfng' else it['options'])
        idx, ans = _four(len(opts), it['answer'], seed)
        opts, ev = [opts[j] for j in idx], (k != 'match' and it.get('evidence')) or it['why']  # 段落匹配's why names the paragraph
        if k == 'tfng' and it.get('evidence'):
            sents = nx.sentences(s['text'])
            hit = next((j for j, x in enumerate(sents) if it['evidence'][:60] in x), None)
            if hit is not None:
                lo, hi = max(0, hit - 1), min(len(sents), hit + 2)
                passage = {'text': ' '.join(sents[lo:hi]), 'evidence': it['evidence'], 'title': s.get('title', ''), 'start': lo > 0, 'end': hi < len(sents)}
    if not prompt:
        return
    __import__('skills_service').add_mistake(c, uid, 'question', prompt, f"xq:{exam}:{s['id']}:{i}", ev, '', 'reading',
                                             extra={'options': opts, 'answer': ans, 'evidence': ev, 'exam': exam, 'type': t['id'],
                                                    **({'passage': passage} if passage else {})}, commit=False)


# 考试练习也算阅读 (product-audit loop.md P9①, the owner's OK 2026-12-01): a reading question answered in 考试整套, 阅读一篇 or a
# reading type of 题型专练 (判断、段落匹配、小标题) is one next_skill_events row (skill reading, at the exam's reading level),
# as 读's 理解题 are: the radar's everyday estimate and 建议换水平 see the reading done here. A blank answer is not one.
READING_KINDS = ('tfng', 'match', 'headings', 'gap')  # (雅思's choice and summary are read like the others: see type_submit)


def reading_evidence(c, uid, exam, results, pack=None):
    """results: [(answered, correct), …] of one exam's reading questions."""
    sk, level = __import__('skills_service'), ES.EXAMS[exam]['reading']
    for answered, ok in results:
        if answered:
            sk.log(c, uid, 'reading', 'exam', 1.0 if ok else 0.0, level, pack, commit=False)


def type_submit(c, uid, data):
    exam, tid, sid = data.get('exam'), data.get('type'), data.get('set')
    if isinstance(exam, str) and _reading_tid(tid):
        return reading_submit(c, uid, data)
    t = _type(exam, tid) if isinstance(exam, str) and isinstance(tid, str) else None
    s = next((x for x in t['sets'] if x['id'] == sid), None) if t else None
    if not s:
        return {'error': '没有这一组'}, 404
    answers = data.get('answers') if isinstance(data.get('answers'), list) else []
    get = lambda i: answers[i] if i < len(answers) else None
    k, items = t['kind'], []
    for i, it in enumerate(s['items']):
        a = get(i)
        if k == 'gap':  # typed: one of the accepted answers, case and spaces aside, within the word limit
            typed = ' '.join(a.split())[:80] if isinstance(a, str) and a.strip() else None
            ok = bool(typed) and len(typed.split()) <= s['limit'] and typed.lower() in {x.lower() for x in it['answers']}
            items.append({'correct': ok, 'choice': typed, 'answer': it['answer'], 'why': it['why']})
            continue
        if k == 'proof':
            ok = isinstance(a, str) and _norm(a) == _norm(it['wrong'])
            items.append({'correct': ok, 'choice': a if isinstance(a, str) else None, 'wrong': it['wrong'], 'fix': it['fix'], 'why': it['why']})
            continue
        n = len(s['bank']) if k in ('bank', 'headings') else len(s['paras']) if k == 'match' else 3 if k == 'tfng' else len(it['options'])
        pick = a if type(a) is int and 0 <= a < n else None
        items.append({'correct': pick == it['answer'], 'choice': pick, 'answer': it['answer'], 'why': it['why'], 'evidence': it.get('evidence', '')})
    right = sum(x['correct'] for x in items)
    if uid:
        c.execute('INSERT INTO next_exam_type_results(user_id,exam,type,set_id,right,total,created) VALUES(?,?,?,?,?,?,?)',
                  (uid, exam, tid, sid, right, len(items), time.time()))
        for i, (x, it) in enumerate(zip(items, s['items'])):
            if not x['correct'] and x['choice'] is not None and k != 'gap':  # a blank is no evidence either way (exam_service.submit); a typed gap has no options to review with
                _mistake(c, uid, exam, t, s, i, it)
        if k in READING_KINDS or (exam == 'ielts' and k in ('choice', 'bank')):  # 雅思's choice and summary are reading too
            reading_evidence(c, uid, exam, [(x['choice'] is not None, x['correct']) for x in items])
        c.commit()
    nxt = t['sets'][(t['sets'].index(s) + 1) % len(t['sets'])]['id']
    return {'right': right, 'of': len(items), 'items': items, 'saved': bool(uid), 'next': nxt}, 200


# ---------- 考试小练 (r28 第 4 段): a few minutes of the exam every day, sized to the minutes 今日's plan gives it ----------
# Today's piece is one passage at the exam's reading level (阅读一篇, 2 or 4 questions) or one set of its two question
# types, whichever fits the minutes: the weakest part of the last full set first when that was reading, else the three
# in turn, day by day. Time: the text once at 130 words a minute, then each item (21–36 s by kind).
WPM = 130
ITEM_SECS = {'cloze': 21, 'bank': 24, 'choice': 24, 'tfng': 30, 'match': 30, 'headings': 36, 'proof': 36, 'reading': 30, 'gap': 36}
READING = 'reading'  # 阅读一篇; 'reading-2' asks only the first two questions (a short budget)


def _reading_tid(tid):
    return isinstance(tid, str) and tid in (READING, READING + '-2')


def est_minutes(kind, words, items):
    return max(2, math.ceil(words / WPM + items * ITEM_SECS[kind] / 60))


def _set_words(s):
    text = (s.get('source') or '') + ' ' + (s.get('text') or ' '.join(s.get('paras') or []) or ' '.join(s.get('lines') or []) or ' '.join(it.get('prompt', '') for it in s['items']))  # 雅思: the passage read too
    return len(re.sub(r'\{\d+\}', ' ', text).split())


def _next_set(c, uid, exam, t):
    done = {}
    if uid:
        for (sid,) in c.execute('SELECT set_id FROM next_exam_type_results WHERE user_id=? AND exam=? AND type=?', (uid, exam, t['id'])):
            done[sid] = done.get(sid, 0) + 1
    return min(t['sets'], key=lambda x: (done.get(x['id'], 0), t['sets'].index(x)))


def _reading_packs(c, exam):
    level = ES.EXAMS[exam]['reading']
    return sorted((p for _, p in nx._public_packs(c) if nx.cefr(p) == level and str(p['id']).startswith('v5-') and len(p.get('questions') or []) >= 2
                   and not p.get('series')), key=lambda p: p['id'])


def _reading_pack(c, uid, exam, now=None):
    """Today's passage: one the learner has not answered here nor checked in 学一篇, the same all day."""
    packs = _reading_packs(c, exam)
    seen = set()
    if uid:
        seen = {r[0] for r in c.execute("SELECT set_id FROM next_exam_type_results WHERE user_id=? AND exam=? AND type=?", (uid, exam, READING))}
        seen |= {pid for pid, steps in nx._done(c, uid).items() if 'check' in steps}
    pool = [p for p in packs if p['id'] not in seen] or packs
    return random.Random(f'{uid}|{nx._day(now)}|{exam}|{READING}').choice(pool) if pool else None


def reading_set(c, uid, exam, tid, want=None):
    """阅读一篇 as a set of the 题型专练 page: an original passage at the exam's level, its questions without answers."""
    if exam not in available():
        return {'error': '没有这个题型'}, 404
    p = next((x for x in _reading_packs(c, exam) if x['id'] == want), None) if want else _reading_pack(c, uid, exam)
    if not p:
        return {'error': '没有这一组'}, 404
    qs = p['questions'][:2 if tid.endswith('-2') else 4]
    level = ES.EXAMS[exam]['reading']
    __import__('event_service').issue(c, uid, 'exam', __import__('practice_service').items(p, len(qs)))
    return {'exam': exam, 'exam_title': ES.EXAMS[exam]['title'], 'type': tid, 'title': '阅读一篇',
            'how': L(f'读一篇 {level} 难度的原创短文，回答 {len(qs)} 道题。每题的依据都在文章里。',
                     f'Read a short original {level} text and answer {len(qs)} questions. Every answer is in the text.'), 'note': TYPES_NOTE,
            'set': {'id': p['id'], 'title': p.get('title_en') or p['title'], 'kind': READING, 'text': p['body'],
                    'items': [{'prompt': q['prompt'], 'options': q['options']} for q in qs]},
            'index': 1, 'of': 1}, 200


def reading_submit(c, uid, data):
    exam, tid, sid = data.get('exam'), data.get('type'), data.get('set')
    p = next((x for x in _reading_packs(c, exam) if x['id'] == sid), None) if exam in available() and isinstance(sid, str) else None
    if not p:
        return {'error': '没有这一组'}, 404
    qs = p['questions'][:2 if tid.endswith('-2') else 4]
    answers = data.get('answers') if isinstance(data.get('answers'), list) else []
    items = []
    for i, q in enumerate(qs):
        a = answers[i] if i < len(answers) else None
        pick = a if type(a) is int and 0 <= a < len(q['options']) else None
        items.append({'correct': pick == q['answer'], 'choice': pick, 'answer': q['answer'], 'why': q.get('evidence') or '', 'evidence': q.get('evidence') or ''})
    right = sum(x['correct'] for x in items)
    if uid:
        c.execute('INSERT INTO next_exam_type_results(user_id,exam,type,set_id,right,total,created) VALUES(?,?,?,?,?,?,?)',
                  (uid, exam, READING, p['id'], right, len(items), time.time()))
        sk = __import__('skills_service')
        for i, (x, q) in enumerate(zip(items, qs)):
            __import__('practice_service').shown(c, uid, p, i, 'exam', x['choice'] is not None, time.time())
            if not x['correct'] and x['choice'] is not None:  # the same card as a miss in 学一篇's questions (nx.check)
                sk.add_mistake(c, uid, 'question', q['prompt'], f"q:{p['id']}:{i}", q.get('evidence', ''), '', 'reading', pack=p['id'],
                               extra={'options': q['options'], 'answer': q['answer'], 'evidence': q.get('evidence', ''), 'exam': exam}, commit=False)
        reading_evidence(c, uid, exam, [(x['choice'] is not None, x['correct']) for x in items], p['id'])
        c.commit()
    nxt = _reading_pack(c, uid, exam)
    return {'right': right, 'of': len(items), 'items': items, 'saved': bool(uid), 'next': nxt['id'] if nxt and nxt['id'] != p['id'] else None}, 200


def _day_start(now=None):
    return datetime.datetime.combine(_today(now), datetime.time(), nx.TZ).timestamp()


def drill_pick(c, uid, exam, minutes, now=None):
    """What today's 考试小练 is: {'tid', 'title', 'items', 'minutes'} — the piece that fits `minutes` (a minute over is
    fine), the weakest part first, else in turn by day. 阅读一篇 is always there: two questions when four do not fit."""
    out = []
    p = _reading_pack(c, uid, exam, now)
    if p:
        words, nq = len(p['body'].split()), min(4, len(p['questions']))
        q = nq if est_minutes(READING, words, nq) <= minutes + 1 else 2
        out.append({'tid': READING if q > 2 else READING + '-2', 'title': '阅读一篇', 'items': q, 'minutes': est_minutes(READING, words, q)})
    for t in _types(exam):
        st = _next_set(c, uid, exam, t)
        m = est_minutes(t['kind'], _set_words(st), len(st['items']))
        if m <= minutes + 1:
            out.append({'tid': t['id'], 'title': t['title'], 'items': len(st['items']), 'minutes': m})
    if not out:
        return None
    tr = trend(c, uid, exam, 1)
    parts = tr[-1]['parts'] if tr else {}
    if parts.get('reading') is not None and parts['reading'] < min(v for k, v in parts.items() if k != 'reading') and out[0]['tid'].startswith(READING):
        return out[0]  # the last full set's reading was its weakest part
    return out[_today(now).toordinal() % len(out)]


# ---------- 雅思每周计划和首页的数 (雅思备考 1a; ielts/split.md 二 3) ----------
# A week (Monday to Sunday, Beijing) of IELTS practice: speaking, writing and reading, a few times each, more for a skill
# the AI estimate puts a band or more under its target. Listening comes in the second phase (no content yet), and a
# skill without content is never offered (WRITING_OPEN: the writing page and its marking, B9 and B7).
WEEK = {'speaking': 3, 'writing': 2, 'reading': 3}
WEEK_MORE = {'speaking': 4, 'writing': 3, 'reading': 4}
WRITING_OPEN = True  # on since the IELTS writing page (49-write-ielts.js) and its marking (ielts_writing.py); each marked essay saves a next_skill_events row of kind ielts_speaking.WRITING_KIND (one not estimated does not count)
OPEN = {'speaking': '#/speak/ielts', 'writing': '#/write/ielts', 'reading': '#/exam/ielts'}
CONVERT_AT = 20  # listening and reading: answers before a band range is given (the second phase); a rate until then


def _week_start(now=None):
    d = _today(now)
    return datetime.datetime.combine(d - datetime.timedelta(days=d.weekday()), datetime.time(), nx.TZ).timestamp()


def _ielts_done(c, uid, key, since):
    if key == 'reading':
        return c.execute("SELECT COUNT(*) FROM next_exam_type_results WHERE user_id=? AND exam='ielts' AND created>=?", (uid, since)).fetchone()[0]
    kind = 'ielts' if key == 'speaking' else getattr(__import__('ielts_speaking'), 'WRITING_KIND', 'ielts-writing')  # B7's constant
    return c.execute('SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND kind=? AND created>=?', (uid, kind, since)).fetchone()[0]


def _ranges(c, uid):
    rr = getattr(__import__('ielts_speaking'), 'recent_range', None)  # B3's (1b); until then no range is shown
    return {k: (rr(c, uid, k) if rr else None) for k in ('speaking', 'writing')}


def week_plan(c, uid, now=None, g=None, ranges=None):
    """{'done', 'total', 'items': [{'key', 'n', 'done', 'open'}]} for this week, or None (no IELTS, switch off)."""
    g = g or goal(c, uid)
    if not nx.ielts() or not g or g['exam'] != 'ielts':
        return None
    target = (g.get('target') or {}).get('skills') or {}
    ranges = ranges if ranges is not None else _ranges(c, uid)
    since, items = _week_start(now), []
    for key, n in WEEK.items():
        if key == 'writing' and not WRITING_OPEN:
            continue
        r = ranges.get(key)
        if target.get(key) and r and target[key] - r[1] >= 1:  # a band or more under the target: once more a week
            n = WEEK_MORE[key]
        items.append({'key': key, 'n': n, 'done': min(n, _ielts_done(c, uid, key, since)), 'open': OPEN[key]})
    return {'done': sum(i['done'] for i in items), 'total': sum(i['n'] for i in items), 'items': items}


def _today_item(c, uid, week, minutes, now=None, skip=()):
    """Today's IELTS piece from the week: the skill furthest behind its count (in turn by day on a tie), or None."""
    left = [i for i in (week or {}).get('items', []) if i['done'] < i['n'] and i['key'] not in skip]
    turn = _today(now).toordinal()
    for i in sorted(left, key=lambda i: (i['done'] / i['n'], (turn + list(WEEK).index(i['key'])) % len(WEEK))):
        got = _ielts_piece(c, uid, i['key'], minutes, now)
        if got:  # a skill with nothing to give today (no reading set): the next one
            return got
    return None


def _ielts_piece(c, uid, key, minutes, now=None):
    i = {'key': key}
    if i['key'] == 'writing':
        t2 = (minutes or 0) >= 30  # Task 2 takes 40 minutes; a shorter day gets Task 1
        return {'key': 'writing', 'title': L('写一篇 Task 2' if t2 else '写一篇 Task 1', 'Write a Task 2' if t2 else 'Write a Task 1'),
                'minutes': 40 if t2 else 20, 'open': OPEN['writing'] + ('/2' if t2 else '/1')}
    if i['key'] == 'speaking':
        return {'key': 'speaking', 'title': L('练一个 Part 1 话题', 'One Part 1 topic'), 'minutes': 8, 'open': OPEN['speaking']}
    pick = drill_pick(c, uid, 'ielts', max(8, minutes or 10), now)
    if not pick:
        return None
    return {'key': 'reading', 'title': L(f"阅读：{pick['title']}", _title(pick['title'])), 'minutes': pick['minutes'], 'open': f"#/exam/ielts/{pick['tid']}"}


def ielts_home(c, uid, now=None):
    """GET /api/next/ielts/home: the target, the date, each skill's estimate, the week and today's piece."""
    if not nx.ielts():
        return nx.IELTS_OFF
    if not uid:
        return {'error': '请先登录'}, 401
    g = goal(c, uid)
    g = g if g and g['exam'] == 'ielts' else None
    ranges = _ranges(c, uid)
    skills = [{'key': 'speaking', 'range': ranges['speaking'], 'kind': 'ai', **({} if ranges['speaking'] else {'need': L('还没练过', 'Not practised yet')})}]
    if WRITING_OPEN:
        skills.append({'key': 'writing', 'range': ranges['writing'], 'kind': 'ai', **({} if ranges['writing'] else {'need': L('还没写过', 'Not written yet')})})
    right, total = c.execute("SELECT COALESCE(SUM(right),0), COALESCE(SUM(total),0) FROM next_exam_type_results WHERE user_id=? AND exam='ielts'", (uid,)).fetchone()
    skills.append({'key': 'reading', 'range': None, 'kind': 'practice', 'rate': round(right / total, 2) if total else None, 'need': max(0, CONVERT_AT - total)})
    week = week_plan(c, uid, now, g, ranges) if g else None
    minutes = ((nx.profile(c, uid) or {}).get('minutes') or 10)
    days = (datetime.date.fromisoformat(g['date']) - _today(now)).days if g and g['date'] else None
    return {'exam': bool(g), 'target': g.get('target') if g else None, 'date': g['date'] if g else None, 'days': days,
            'skills': skills, 'week': week, 'today': _today_item(c, uid, week, minutes, now)}, 200


def drill_step(c, uid, minutes, now=None):
    if not uid or not minutes or minutes <= 0:
        return None
    g = goal(c, uid)
    exam = g and g.get('exam')
    if not exam or exam not in available():
        return None
    short_ = L(short(exam), SHORT_EN.get(exam) or short(exam))
    # done today: any 题型专练 set or passage of this exam, or a full set
    last = c.execute('SELECT type, right, total FROM next_exam_type_results WHERE user_id=? AND exam=? AND created>=? ORDER BY created DESC LIMIT 1',
                     (uid, exam, _day_start(now))).fetchone()
    full = c.execute('SELECT score, total FROM next_exam_results WHERE user_id=? AND exam=? AND created>=? ORDER BY created DESC LIMIT 1',
                     (uid, exam, _day_start(now))).fetchone()
    if last or full:
        r = last or full
        title = '阅读一篇' if last and last['type'] == READING else (_type(exam, last['type']) or {}).get('title', '一套练习') if last else '一套练习'
        got = r['right' if last else 'score']
        return {'key': 'exam-drill', 'title': L(f'考试小练：{short_}{title}', f'{short_} drill'),
                'sub': L(f"今天做过了：{r['total']} 题对 {got} 题", f"Done today: {got} of {r['total']} correct"),
                'href': f'#/exam/{exam}', 'done': True, 'minutes': 0}
    if exam == 'ielts' and nx.ielts():  # 雅思备考: today's piece of the week (speaking is the plan's 用出来 step already)
        it = _today_item(c, uid, week_plan(c, uid, now, g), minutes, now, skip=('speaking',))
        if it and it['key'] == 'writing':
            return {'key': 'exam-drill', 'title': L(f"考试小练：{short_}{it['title']}", f'{short_} drill'),
                    'sub': L('按你的每周计划，原创题', 'From your weekly plan: an original task'),  # the AI label is the writing page's (aiScoreNote)
                    'href': it['open'], 'done': False, 'minutes': it['minutes']}
    pick = drill_pick(c, uid, exam, minutes, now)
    if not pick:
        return None
    level, n = ES.EXAMS[exam]['reading'], pick['items']
    what = L(f'{level} 难度的原创短文，{n} 题', f'Reading: {level} text, {n} questions') if pick['tid'].startswith(READING) \
        else L(f'一组 {n} 题，原创，不是真题', f"{_title(pick['title'])}: {n} original questions")
    # the minutes are said by 今日's plan row from 'minutes' (10-welcome-today.js planRowHTML), as for every step: not
    # here too (B8, 2026-11-25: 「约 4 分钟 · 约 4 分钟」)
    return {'key': 'exam-drill', 'title': L(f"考试小练：{short_}{pick['title']}", f'{short_} drill'), 'sub': what,
            'href': f"#/exam/{exam}/{pick['tid']}", 'done': False, 'minutes': pick['minutes']}


# ---------- 考点语法: the exam's grammar points in one mixed round ----------

def grammar_nodes(c, uid, exam, now=None):
    """The exam's grammar points to practise: flagged first, then those due, then the ones not yet verified;
    points already verified only when nothing else is left."""
    e = ES.EXAMS.get(exam)
    if not e:
        return []
    meta = nx.nodes_meta(c)
    nodes = [n for n in meta if nx.node_level(n) in e['levels']]
    states = nx.graph_states(c, uid) if uid else {}
    due = set(nx.GB.due(c, uid, now)) if uid else set()
    st = lambda n: states.get(n, {}).get('status', 'untouched')
    order = {'watch': 0, 'met': 2, 'used': 2, 'untouched': 3, 'tried': 4, 'solid': 5}
    rnd = random.Random(f'{uid}|{nx._day(now)}|{exam}')  # the same round all day, a different one tomorrow
    keyed = [((1 if n in due and st(n) != 'watch' else order.get(st(n), 3)), rnd.random(), n) for n in nodes]
    return [n for _, _, n in sorted(keyed)]


def grammar_today(c, uid, now=None):
    """Answers given today in 考点语法 rounds (node_answer with from='exam')."""
    start = datetime.datetime.combine(_today(now), datetime.time(), nx.TZ).timestamp()
    return c.execute("SELECT COUNT(*) FROM learning_events WHERE user_id=? AND source LIKE 'next-node:%' AND created>=? AND details LIKE '%\"from\": \"exam\"%'",
                     (uid, start)).fetchone()[0]


# ---------- routes ----------

def get(c, uid, path, q):
    one = lambda k: (q.get(k) or [''])[0]
    if path == '/api/next/exam/type':
        return type_set(c, uid, one('exam'), one('type'), one('set') or None)
    if path == '/api/next/ielts/home':  # 雅思备考 (the 内测版 only)
        return ielts_home(c, uid)
    if path == '/api/next/exam/goal':
        if not uid:
            return {'error': '请先登录'}, 401
        return {'today': _today().isoformat(), 'goal': goal(c, uid), 'countdown': countdown(c, uid), 'exams': [{'id': k, 'title': ES.EXAMS[k]['title'], 'short': short(k)} for k in available()]}, 200
    return None


def post_public(c, uid, path, data):
    if path == '/api/next/exam/type':
        return type_submit(c, uid, data)
    return None


def post(c, uid, path, data):
    if path == '/api/next/exam/goal':
        return set_goal(c, uid, data)
    return None
