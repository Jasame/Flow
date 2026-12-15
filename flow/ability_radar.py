"""Ability radar (能力雷达): where the learner stands in six skills, against goals they set, and how that changes.

- Scale: one ability index 0-100 for every skill, CEFR bands of 20 (A1 0-20, A2 20-40, B1 40-60, B2 60-80, C1 80-100).
- Goal: a level per skill; "reached" is 15 points into that band (steadily at that level), which is 100 on the radar.
- Evidence: short assessments (vocabulary size, grammar starting check, reading, listening, a spoken answer, a short
  text) weigh most while recent; practice (the existing per-skill estimate) fills in between them and alone gives a
  low-confidence value. With neither, the skill says "not enough evidence" instead of a made-up number.
- History: a snapshot after each assessment and at most weekly otherwise, so the radar can show what moved.
This is an estimate to steer practice, not a certificate; it is never converted to an exam score.
"""
import datetime, json, random, time

import next_service as nx
from ui_lang import L

DIMS = (('listening', '听力'), ('reading', '阅读'), ('vocab', '词汇'), ('grammar', '语法'), ('speaking', '口语'), ('writing', '写作'))
LABEL = dict(DIMS)
BANDS = ('A1', 'A2', 'B1', 'B2', 'C1')
START = {'A1': 0, 'A2': 20, 'B1': 40, 'B2': 60, 'C1': 80}
GOALS = ('A2', 'B1', 'B2', 'C1')
INTO_BAND = 15          # points into the goal band that count as having reached it
FRESH, KEEP = 45, 120   # days an assessment counts fully / at all
RETEST = 28             # days after which a skill is due to be measured again
DAY = 86400


def schema(c):
    c.executescript('''CREATE TABLE IF NOT EXISTS next_goals(user_id INTEGER PRIMARY KEY REFERENCES users(id), goals TEXT NOT NULL, updated REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS next_assess(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), skill TEXT NOT NULL,
      idx REAL NOT NULL, level TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS next_assess_user ON next_assess(user_id, skill, created);
    CREATE TABLE IF NOT EXISTS next_radar(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), scores TEXT NOT NULL,
      source TEXT NOT NULL, created REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS next_radar_user ON next_radar(user_id, created);
    CREATE TABLE IF NOT EXISTS next_focus_day(user_id INTEGER NOT NULL REFERENCES users(id), day TEXT NOT NULL, skill TEXT NOT NULL,
      PRIMARY KEY(user_id, day));''')


def level_of(idx):
    return next((b for b in reversed(BANDS) if idx >= START[b]), 'A1') if idx is not None else None


def goal_index(level):
    return START[level] + INTO_BAND


def clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, x))


# ---------------------------------------------------------------- goals

def goals(c, uid):
    r = c.execute('SELECT goals FROM next_goals WHERE user_id=?', (uid,)).fetchone() if uid else None
    if r:
        g = json.loads(r[0])
        return {k: g.get(k) for k, _ in DIMS}, True
    prof = nx.profile(c, uid) or {}
    lv = prof.get('level') or 'B1'
    nxt = GOALS[min(len(GOALS) - 1, GOALS.index(lv) + 1)] if lv in GOALS else 'B2'
    if nx.phase1() and prof.get('target') in GOALS:  # 第一期: the level the learner said they want, chosen at the start
        nxt = prof['target']
    # a default, until the learner chooses; the route stage's own levels over it (第一期), so the radar's goal and the
    # stage's 「到 B2」 milestone name the same level
    return {**{k: nxt for k, _ in DIMS}, **(stage_goals(c, uid) or {})}, False


def set_goals(c, uid, data):
    g = data.get('goals')
    if not isinstance(g, dict) or set(g) - set(LABEL) or not all(v in GOALS for v in g.values()) or not g:
        return {'error': '目标等级不正确'}, 400
    cur, _ = goals(c, uid)
    cur.update(g)
    c.execute('INSERT INTO next_goals(user_id,goals,updated) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET goals=excluded.goals, updated=excluded.updated',
              (uid, json.dumps(cur), time.time()))
    c.commit()
    return radar(c, uid), 200


# ---------------------------------------------------------------- evidence

VOCAB_POINTS = ((0, 0), (1000, 20), (2000, 40), (4000, 60), (7000, 80), (10000, 100))


def vocab_index(size):
    """Vocabulary size to the index, on the same lines as the word-book levels (2000 B1, 4000 B2, 7000 C1)."""
    return round(_vocab_at(size), 1) if size else None


def _vocab_at(size):
    for (x0, y0), (x1, y1) in zip(VOCAB_POINTS, VOCAB_POINTS[1:]):
        if size <= x1:
            return y0 + (y1 - y0) * (max(size, 0) - x0) / (x1 - x0)
    return 100.0


def ladder_index(accuracy):
    """Accuracy per level, easiest first -> index: each level adds up to 20 points; a level below half right stops the climb."""
    levels = [lv for lv in BANDS if lv in accuracy]
    if not levels:
        return None
    idx = START[levels[0]]
    for lv in levels:
        idx += 20 * accuracy[lv]
        if accuracy[lv] < 0.5:  # this level is not managed yet: the learner stays below it, however well the easier ones went
            idx = min(idx, START[lv] - 2)
            break
    return round(clamp(idx), 1)


def _practice(c, uid, now):
    """Index and evidence count per skill from practice alone (the existing CEFR estimate, refined by the average score)."""
    ab = {s['id']: s for s in __import__('skills_service').ability(c, uid, now)['skills']}
    out = {}
    for k in ('listening', 'reading', 'speaking', 'writing'):
        s = ab.get(k) or {}
        if s.get('level'):
            out[k] = (round(START[s['level']] + 20 * (0.3 + 0.6 * (s.get('avg') or 0.5)), 1), s.get('count') or 0)
    v = ab.get('vocab') or {}
    if v.get('size'):
        out['vocab'] = (vocab_index(v['size']), 5)
    states = nx.proved_states(c, uid, False)[0]  # an estimate by the old rule: switching over moves no number (G1-rules §6.5)
    checked = [n for n, s in states.items() if s['evidence']]
    if len(checked) >= 4:
        acc = {}
        for band in GOALS:
            nodes = [n for n in states if nx.node_level(n) == band]
            if nodes:
                acc[band] = sum(1 for n in nodes if states[n]['status'] == 'solid') / len(nodes)
        idx = START['A2'] + sum(20 * acc[b] for b in GOALS if b in acc)
        out['grammar'] = (round(clamp(idx), 1), len(checked))
    return out


def _assessed(c, uid, now):
    out = {}
    for r in c.execute('SELECT skill, idx, created, detail FROM next_assess WHERE user_id=? AND created>=? ORDER BY created', (uid, now - KEEP * DAY)):
        out[r['skill']] = (r['idx'], r['created'], json.loads(r['detail']))
    return out


def current(c, uid, now=None):
    """skill -> {index, confidence, source, assessed} combining assessment and practice."""
    now = now or time.time()
    prac, test = _practice(c, uid, now), _assessed(c, uid, now)
    out = {}
    for k, _ in DIMS:
        p, t = prac.get(k), test.get(k)
        if t:
            age = (now - t[1]) / DAY
            w = 0.75 if age <= FRESH else 0.5
            idx = t[0] if not p else w * t[0] + (1 - w) * p[0]
            conf = 'high' if age <= FRESH else 'medium'
            out[k] = {'index': round(idx, 1), 'confidence': conf, 'source': 'assessment', 'assessed': t[1]}
        elif p:
            out[k] = {'index': p[0], 'confidence': 'medium' if p[1] >= 8 else 'low', 'source': 'practice', 'assessed': None}
        else:
            out[k] = {'index': None, 'confidence': None, 'source': None, 'assessed': None}
    return out


def _score(idx, goal):
    return None if idx is None else int(round(clamp(idx / goal_index(goal) * 100)))


def _snapshot(c, uid, scores, source, now):
    c.execute('INSERT INTO next_radar(user_id,scores,source,created) VALUES(?,?,?,?)', (uid, json.dumps(scores), source, now))


def record(c, uid, skill, idx, detail=None, now=None, commit=True):
    """One assessment result; the radar is snapshotted right after it."""
    if not uid or skill not in LABEL or idx is None:
        return None
    now = now or time.time()
    idx = round(clamp(idx), 1)
    c.execute('INSERT INTO next_assess(user_id,skill,idx,level,detail,created) VALUES(?,?,?,?,?,?)',
              (uid, skill, idx, level_of(idx), json.dumps(detail or {}, ensure_ascii=False), now))
    g, _ = goals(c, uid)
    _snapshot(c, uid, {k: v['index'] for k, v in current(c, uid, now).items()}, 'assessment:' + skill, now)
    if commit:
        c.commit()
    return {'skill': skill, 'index': idx, 'level': level_of(idx), 'score': _score(idx, g[skill]), 'goal': g[skill]}


# ---------------------------------------------------------------- the radar

TIPS = {'listening': ('逐句听写和精听', '#/library'), 'reading': ('轻松读，读得多一点', '#/easy'), 'vocab': ('提高每天新词数', '#/vocab/plan'),
        'grammar': ('语法混合复习', '#/mix'), 'speaking': ('口语路线的情景对话', '#/speak'), 'writing': ('写一段短文，让 AI 批改', '#/write')}


# loop.md P3 ② (第一期, the 内测版): a change is told as 涨了 / 跌了 only past CHANGE_MIN points and with two tests of the
# skill or more; under that it is 和上次差不多 (a guessed answer moves a 4–6 question check by 13 points). 口语、写作 are one
# AI estimate each, and say so.
CHANGE_MIN = 10
AI_JUDGED = ('speaking', 'writing')


def change(c, uid, skill, now_s, before_s):
    """'up', 'down' or 'same' between two radar scores; None when there is nothing to compare."""
    if now_s is None or before_s is None:
        return None
    tests = c.execute('SELECT COUNT(*) FROM next_assess WHERE user_id=? AND skill=?', (uid, skill)).fetchone()[0]
    if abs(now_s - before_s) >= CHANGE_MIN and tests >= 2:
        return 'up' if now_s > before_s else 'down'
    return 'same'


def radar(c, uid, now=None):
    now = now or time.time()
    g, chosen = goals(c, uid)
    cur = current(c, uid, now)
    # at most one automatic snapshot a week, so the change view has points between assessments
    last = c.execute('SELECT created FROM next_radar WHERE user_id=? ORDER BY created DESC LIMIT 1', (uid,)).fetchone()
    if any(v['index'] is not None for v in cur.values()) and (not last or last[0] < now - 7 * DAY):
        _snapshot(c, uid, {k: v['index'] for k, v in cur.items()}, 'auto', now)
        c.commit()
    snaps = [{'created': r['created'], 'source': r['source'], 'scores': json.loads(r['scores'])}
             for r in c.execute('SELECT * FROM next_radar WHERE user_id=? ORDER BY created DESC LIMIT 12', (uid,))][::-1]
    before = next((s for s in reversed(snaps) if s['created'] < now - DAY), None)  # the latest one at least a day old
    dims = []
    for k, label in DIMS:
        v = cur[k]
        prev = (before or {}).get('scores', {}).get(k) if before else None
        dims.append({'id': k, 'label': label, 'index': v['index'], 'level': level_of(v['index']), 'goal': g[k], 'score': _score(v['index'], g[k]),
                     'prev_score': _score(prev, g[k]) if prev is not None else None, 'confidence': v['confidence'], 'source': v['source'],
                     'assessed': v['assessed'], 'due': not v['assessed'] or test_again(v['assessed'], now),
                     'tip': TIPS[k][0], 'href': TIPS[k][1]})
        if nx.phase1():
            dims[-1]['change'] = change(c, uid, k, dims[-1]['score'], dims[-1]['prev_score'])
            dims[-1]['ai'] = k in AI_JUDGED and bool(v['assessed'])
    gap = furthest(c, uid, now)
    history = [{'created': s['created'], 'source': s['source'], 'scores': {k: _score(v, g[k]) if v is not None else None for k, v in s['scores'].items()}} for s in snaps]
    return {'dims': dims, 'goals': g, 'goals_chosen': chosen, 'gap': gap, 'gap_say': gap_say(c, uid, now, cur), 'history': history, 'before': before['created'] if before else None,
            'due': [d['id'] for d in dims if d['due']], 'goal_levels': list(GOALS),
            'note': '雷达图上 100 分 = 稳定达到你设定的目标等级。分数是根据测评和平时练习做出的估计，用来安排学习，不是考试成绩。'}


def _on():
    return __import__('event_service').on()


def test_again(at, now):
    """Is a test of then due to be taken again, everywhere alike: the radar, its dot in the tab bar, today's plan. By the new
    rule as a range says it (skill_range; G1-rules §6.3 3: 该再测了), in whole days."""
    return (now - at) // DAY > FRESH if _on() else at < now - RETEST * DAY


def retest_due(c, uid, now=None):
    """底栏「能力」's dot (B9, 2026-11-26): the skills measured before and due again (test_again). One never
    measured is not counted (the radar page says 去测 by it), nor anything before the radar's goals are set."""
    now = now or time.time()
    if not c.execute('SELECT 1 FROM next_goals WHERE user_id=?', (uid,)).fetchone():
        return 0
    return sum(1 for _, at, _ in _assessed(c, uid, now).values() if test_again(at, now))


def due_today(c, uid, now=None):
    """A re-test step for today's plan: only for learners who have set goals, when a skill is unmeasured or a month old."""
    now = now or time.time()
    if not c.execute('SELECT 1 FROM next_goals WHERE user_id=?', (uid,)).fetchone():
        return None
    test = _assessed(c, uid, now)
    stale = [k for k, _ in DIMS if k not in test or test_again(test[k][1], now)]
    return stale or None


def furthest(c, uid, now=None, among=None):
    """最弱一项: the skill furthest from its goal (the earlier of two equals, in DIMS' order), among those with anything to
    go on; None when there is nothing yet. The radar page's gap, today's plan and, where gap_say lets it be said, the report.
    By the new rule: among the skills a test gave a range, as the radar ranks them (focus_of); with none, or all of them
    at their goals, practice still has to choose something, so the estimate from before (never shown) does."""
    g, _ = goals(c, uid)
    if _on():
        pick = focus_of({k: d for k, d in ranges(c, uid, now).items() if d['range'] and (among is None or k in among)}, g)
        if pick and pick['why'] != 'due':
            return pick['dim']
    cur = current(c, uid, now)
    known = [(k, _score(cur[k]['index'], g[k])) for k, _ in DIMS if (among is None or k in among) and cur[k]['index'] is not None]
    return min(known, key=lambda x: x[1])[0] if known else None


def gap_say(c, uid, now=None, cur=None):
    """What the pages may say of the gap (G1-rules §6.6): {'say', 'skill', 'all'}, or None for nothing.
    'name': the skill is furthest from its goal ('all': of all six, not only of those with a score). 'do': what to
    practise and no more, as another skill shows the same score. 'test': a test first. Grammar's score from practice is how
    many points were verified, not a level, so it never makes grammar the furthest. One skill with a score, or the lowest
    at its goal: None. By the new rule only a test says a skill is behind (§6.5 4)."""
    g, cur = goals(c, uid)[0], cur or current(c, uid, now)
    scores = {k: _score(v['index'], g[k]) for k, v in cur.items() if v['index'] is not None}
    if not scores:
        return None
    if _on():
        dims = ranges(c, uid, now)
        known = {k: d for k, d in dims.items() if d['range']}
        pick = focus_of(known, g)
        if pick and pick['why'] != 'due':
            return {'say': 'name', 'skill': pick['dim'], 'all': len(known) == len(DIMS)}
        first = focus_of(dims, g)
        return {'say': 'test', 'skill': first['dim'], 'all': False} if first and first['why'] != 'due' else None
    low = min(scores, key=scores.get)
    points = 'grammar' in scores and cur['grammar']['source'] != 'assessment'
    if low == 'grammar' and points:
        return {'say': 'test', 'skill': low, 'all': False}
    if len(scores) - points < 2 or scores[low] >= 100:
        return None
    tied = list(scores.values()).count(scores[low]) > 1
    return {'say': 'do' if tied else 'name', 'skill': low, 'all': len(scores) == len(DIMS)}


FOCUS_DAYS = 30  # next_focus_day keeps this many days


def focus_prune(c, now=None):
    """Once a day (ai_routes.tick): rows older than FOCUS_DAYS go, for every learner. Returns how many."""
    n = c.execute('DELETE FROM next_focus_day WHERE day<?', (nx._day((now or time.time()) - FOCUS_DAYS * DAY),)).rowcount
    c.commit()
    return n


def behind(c, uid, skill, now=None):
    """Has a test put this skill below its goal? Only then may the plan call it a weak spot (G1-rules §6.5 4)."""
    return goal_status(ranges(c, uid, now)[skill], goals(c, uid)[0][skill]) in ('not_yet', 'maybe')


def todays_focus(c, uid, now=None):
    """最弱一项 as today's plan has it: chosen the first time the day's plan is made and kept until tomorrow, so the
    exercise in the plan does not change under the learner once practice moves the numbers. None: nothing to go on yet."""
    now = now or time.time()
    day = nx._day(now)
    r = c.execute('SELECT skill FROM next_focus_day WHERE user_id=? AND day=?', (uid, day)).fetchone()
    if r:
        return r[0]
    skill = furthest(c, uid, now)
    if skill:
        c.execute('INSERT OR IGNORE INTO next_focus_day VALUES(?,?,?)', (uid, day, skill))
        c.commit()
    return skill


def weakest(c, uid, now=None):
    """The four-skill dimension furthest from its goal (the default goals too), for the plan's output step: the plan, the
    radar page and the report rank the same way."""
    return furthest(c, uid, now, ('listening', 'reading', 'speaking', 'writing'))


# ---------------------------------------------------------------- 能力页新版: level ranges (G1-rules.md §6.3)
# A skill is told as a range of levels and how much it rests on, never as a number out of 100. The range is the tests'
# estimate ± 1.96 standard errors; practice is not in it (what one practises is chosen and helped, not a measurement).

MIN_HALF = 5        # a range is at least this much each way: all right or all wrong is not certainty
OLD_HALF = 10       # each way, for a test kept without its counts
GOAL_RIGHT = .75    # 已到: this much right at the goal itself (what 15 points into a level was on the first radar)
FAKE_MAX = 0.2      # more made-up words 「认识」 than this and a vocabulary test does not count (the results page's line too)
TEST_ORDER = ('vocab', 'grammar', 'reading', 'listening', 'speaking', 'writing')  # what to test first: marked by rule, then the short ones


def _bounds(idx, half):
    lo, hi = clamp(idx - half), clamp(idx + half)
    return {'lo': lo, 'hi': hi, 'range': [level_of(lo), level_of(max(lo, hi - 0.01))]}


def _wide(r):
    return BANDS.index(r['range'][1]) - BANDS.index(r['range'][0]) >= 2  # three levels or more say nothing


def _levels_range(tests):
    """阅读、听力、语法: (bounds, {level: [right, of]}) of these tests' counts together."""
    per = {}
    for x in tests:
        for b, r in x['detail']['levels'].items():
            s = per.setdefault(b, [0, 0])
            s[0] += r['right']; s[1] += r['of']
    var = sum(p * (1 - p) / n for p, n in (((r + .5) / (n + 1), n) for r, n in per.values()))
    return _bounds(ladder_index({b: r / n for b, (r, n) in per.items()}), max(MIN_HALF, 1.96 * 20 * var ** .5)), per


def _vocab_counts(x):
    """A vocabulary test that counts: too many made-up words 「认识」 and the real ones say nothing either."""
    said, asked = x['detail']['fake']
    return bool(asked) and said / asked <= FAKE_MAX


def _vocab_range(tests):
    """词汇: (bounds, {list: [known, asked]}) of these tests together, the lists as long as in the latest."""
    per, sizes = {}, tests[-1]['detail']['sizes']
    for x in tests:
        for k, (y, n) in x['detail']['per'].items():
            s = per.setdefault(k, [0, 0])
            s[0] += y; s[1] += n
    fa = sum(x['detail']['fake'][0] for x in tests) / sum(x['detail']['fake'][1] for x in tests)
    size = var = 0
    for k, (y, n) in per.items():
        if n:
            p = y / n
            size += max(0, (p - fa) / (1 - fa)) * sizes[k]
            var += sizes[k] ** 2 * p * (1 - p) / n / (1 - fa) ** 2
    half, mid = 1.96 * var ** .5, _vocab_at(size)
    return _bounds(mid, max(MIN_HALF, mid - _vocab_at(size - half), _vocab_at(size + half) - mid)), per


def _words(idx):
    """_vocab_at the other way, to the nearest hundred."""
    (x0, y0), (x1, y1) = next(p for p in zip(VOCAB_POINTS, VOCAB_POINTS[1:]) if idx <= p[1][1])
    return int(round(x0 + (x1 - x0) * (idx - y0) / (y1 - y0), -2))


def skill_range(skill, tests, now, practice=None):
    """One skill as 能力 shows it. tests: its next_assess rows, oldest first, detail read. practice: {level, count}, what
    they have been practising, told only where there is no test to go by. lo and hi are for change() and stay on the server."""
    out = {'state': 'untested', 'why': None, 'range': None, 'basis': None, 'n': None, 'unit': None, 'tests': None, 'assessed': None,
           'age': None, 'due': False, 'by_band': None, 'size': None, 'practice': practice}
    if not tests:
        return out
    last = tests[-1]
    days = lambda x: int((now - x['created']) // DAY)
    out.update(assessed=last['created'], age=days(last))
    if days(last) > KEEP:
        return {**out, 'state': 'expired'}
    recent = [x for x in tests if days(x) <= KEEP]
    out.update(state='ok', practice=None, basis='test', tests=1, due=days(last) > FRESH)
    near = [x for x in recent if last['created'] - x['created'] <= FRESH * DAY]
    words = skill == 'vocab'
    kind = 'per' if words else 'levels'
    if skill in AI_JUDGED:
        got = sorted((x['detail'].get('level') or x['level'] for x in recent), key=BANDS.index)
        b = {'range': [got[0], got[-1]]}
        out.update(basis='ai', n=len(got), unit='time')
    elif last['detail'].get(kind):
        work, counts = (_vocab_range, _vocab_counts) if words else (_levels_range, lambda x: True)
        out['unit'] = 'word' if words else 'item'
        if not counts(last):
            return {**out, 'state': 'wide', 'why': 'fake', 'n': sum(n for _, n in last['detail']['per'].values()), 'due': False}
        b, per = work([last])
        near = [x for x in near if x['detail'].get(kind) and counts(x)]
        if _wide(b) and len(near) > 1:  # one test is too little: with the ones shortly before it
            b, per = work(near)
            out['tests'] = len(near)
        out['n'] = sum(n for _, n in per.values())
        if not words:
            out['by_band'] = [{'band': k, 'right': per[k][0], 'n': per[k][1]} for k in BANDS if k in per]
    else:  # from before the counts were kept
        b = _bounds(last['idx'], OLD_HALF)
        out['basis'] = 'old'
    if _wide(b):
        return {**out, 'state': 'wide', 'due': False}
    if out['unit'] == 'word':
        out['size'] = {'lo': _words(b['lo']), 'hi': None if b['hi'] >= 100 else _words(b['hi'])}
    return {**out, **b}


def _goal_shown(dim, goal):
    """A range says which level they are in, not that they can answer it: all of B1 and half of B2 right is B2 already. 已到
    also takes GOAL_RIGHT at the goal or at one level above it; a test that starts above the goal, half at its lowest level.
    What was kept before the counts cannot show it; 词汇 goes by its size alone."""
    if dim['basis'] == 'ai':
        return dim['n'] > 1  # one judgement alone does not settle it
    if not dim.get('by_band'):
        return dim['basis'] == 'test'
    up = [(r['band'], r['right'] / r['n']) for r in dim['by_band'] if BANDS.index(r['band']) >= BANDS.index(goal)]
    return any(p >= GOAL_RIGHT for _, p in up) or bool(up) and up[0][0] != goal and up[0][1] >= .5


def goal_status(dim, goal):
    """已到 (the whole range is at the goal or over, and _goal_shown), 可能已到 (it reaches into it), 还没到; None without a range."""
    if not dim['range']:
        return None
    lo, hi = (BANDS.index(b) for b in dim['range'])
    if lo >= BANDS.index(goal):
        return 'reached' if _goal_shown(dim, goal) else 'maybe'
    return 'maybe' if hi >= BANDS.index(goal) else 'not_yet'


def range_change(prev, cur):
    """'up' or 'down' only when the two tests' ranges do not meet, else 'same'; None when either has none, and for the
    skills the AI judges (one judgement a level apart can be the judge, not the learner)."""
    if not prev or not prev['range'] or not cur['range'] or 'ai' in (prev['basis'], cur['basis']):
        return None
    return 'up' if cur['lo'] > prev['hi'] else 'down' if cur['hi'] < prev['lo'] else 'same'


def focus_of(dims, goal):
    """The skill to work on and why: no range yet (in TEST_ORDER) → not at its goal, the furthest first → maybe there →
    there but due again. None when all is well. dims: {skill: skill_range()}."""
    ranked = []
    for i, k in enumerate(k for k, _ in DIMS if k in dims):
        d, st = dims[k], goal_status(dims[k], goal[k])
        if st is None:
            ranked.append((0, TEST_ORDER.index(k), k, d['state']))
        elif st == 'not_yet':
            ranked.append((1, (BANDS.index(d['range'][1]) - BANDS.index(goal[k])) * 10 + i, k, st))
        elif st == 'maybe' or d['due']:
            ranked.append((2 if st == 'maybe' else 3, i, k, st if st == 'maybe' else 'due'))
    return {'dim': min(ranked)[2], 'why': min(ranked)[3]} if ranked else None


def next_steps(dims, goal, firm=0, recheck=0):
    """下一步, three at most and one test at most: a skill to test → grammar points to firm up (or, with none, old ones to
    check again) → a skill to practise → the rest of the old ones → a skill to test again. [(kind, skill, count)]"""
    known = {k: d for k, d in dims.items() if d['range']}
    first, work = focus_of(dims, goal), focus_of(known, goal)
    test = bool(first) and first['dim'] not in known
    out = [('test', first['dim'], None)] if test else []
    if firm or recheck:
        out.append(('firm', 'grammar', firm) if firm else ('recheck', 'grammar', recheck))
    if work and work['why'] != 'due':
        out.append(('practice', work['dim'], None))
    if firm and recheck:
        out.append(('recheck', 'grammar', recheck))
    due = next((k for k in TEST_ORDER if k in known and known[k]['due']), None)
    if due and not test:
        out.append(('retest', due, None))
    return out[:3]


TEST_HREF = {'listening': '#/radar/test/listening', 'reading': '#/radar/test/reading', 'vocab': '#/vocab/test', 'grammar': '#/placement',
             'speaking': '#/radar/test/speaking', 'writing': '#/radar/test/writing'}


def _tests(c, uid):
    tests = {k: [] for k, _ in DIMS}
    for r in c.execute('SELECT skill, idx, level, detail, created FROM next_assess WHERE user_id=? ORDER BY created, id', (uid,)):
        tests[r['skill']].append({**dict(r), 'detail': json.loads(r['detail'])})
    return tests


def ranges(c, uid, now=None, tests=None, lately=None):
    """{skill: skill_range()} from the learner's tests."""
    now, tests, lately = now or time.time(), tests or _tests(c, uid), lately or {}
    return {k: skill_range(k, tests[k], now, lately.get(k)) for k, _ in DIMS}


def skills(c, uid, now=None):
    """GET /api/next/radar?v=2 on the 内测版 (G1-rules §6.4): the six skills as ranges, the grammar points' summary and what
    to do next. No number out of 100 leaves the server, and reasons go as codes: the page has the words."""
    import grammar_bank as GB
    now = now or time.time()
    g, chosen = goals(c, uid)
    tests = _tests(c, uid)
    lately = {s['id']: {'level': s['level'], 'count': s['count']} for s in __import__('skills_service').ability(c, uid, now)['skills']
              if s['id'] in ('listening', 'reading', 'speaking', 'writing') and s['level'] and s['count']}
    dims = ranges(c, uid, now, tests, lately)
    out = []
    for k, label in DIMS:
        one = lambda x: skill_range(k, [x], x['created'])  # each test on its own, as it stood that day
        before = one(tests[k][-2]) if len(tests[k]) > 1 and dims[k]['range'] else None
        moved = range_change(before, one(tests[k][-1])) if before else None
        out.append({'id': k, 'label': label, 'goal': g[k], **{x: v for x, v in dims[k].items() if x not in ('lo', 'hi')},
                    'goal_status': goal_status(dims[k], g[k]), 'change': moved, 'prev_range': before['range'] if moved else None, 'test': TEST_HREF[k]})
    points = GB.point_states(c, uid, now)[1]
    switch = __import__('event_service').switched_at(c)  # the old radar is what they knew before it
    href = lambda kind, k: TEST_HREF[k] if kind in ('test', 'retest') else '#/mix/' + kind if kind in ('firm', 'recheck') else TIPS[k][1]
    return {'v': 2, 'bands': list(BANDS), 'goal_levels': list(GOALS), 'goals_chosen': chosen, 'dims': out, 'focus': focus_of(dims, g), 'grammar': points,
            'next': [{'kind': kind, 'dim': k, 'count': n, 'href': href(kind, k)} for kind, k, n in next_steps(dims, g, points['watch'], points['recheck'])],
            'had_scores': bool(c.execute('SELECT 1 FROM next_radar WHERE user_id=? AND created<? LIMIT 1', (uid, switch or now + 1)).fetchone())}


# ---------------------------------------------------------------- reading and listening checks

def _passage(c, uid, kind, level, rnd, nq, avoid=()):
    """One text of this level for a reading or listening check, nq questions (its recording if there is one)."""
    seen = {json.loads(r[0]).get('pack') for r in c.execute("SELECT detail FROM next_assess WHERE user_id=? AND skill=?", (uid, kind))} if uid else set()
    voices, version = nx.audio_index()
    base = [p for _, p in nx._public_packs(c) if nx.cefr(p) == level and str(p['id']).startswith('v5-') and not p.get('series')
            and len(p.get('questions') or []) >= nq and p['id'] not in avoid]
    pool = [p for p in base if kind == 'reading' or voices.get(p['id'])] or base
    fresh = [p for p in pool if p['id'] not in seen] or pool
    if not fresh:
        return None
    p = rnd.choice(fresh)
    __import__('event_service').issue(c, uid, 'assess', __import__('practice_service').items(p, nq))
    return {'pack': p['id'], 'level': level, 'title': p.get('title_en') or p['title'], 'body': p['body'],
            'audio': {'voices': voices.get(p['id'], []), 'version': version},
            'questions': [{'i': k, 'prompt': q['prompt'], 'options': q['options']} for k, q in enumerate(p['questions'][:nq])]}


def _start_level(c, uid, kind):
    cur = current(c, uid)[kind]['index']
    lv = level_of(cur) if cur is not None else ((nx.profile(c, uid) or {}).get('level') or 'B1')
    return lv if lv in GOALS else 'A2'


# 测评能改难度、也要测得准 (loop.md P3 ①; 路径 × 场景 第一期, the 内测版 only): four questions a text, and adaptive:
# the first text at the learner's level, then one level up after 3 or 4 right, one down otherwise; a third text only
# when the second went on the same way (3–4 right going up, 0–1 right going down). 8–12 questions, about 8 minutes.
ADAPT_Q, ADAPT_MAX = 4, 3


def comprehension_test(c, uid, kind, seed=None):
    """Two or three short texts around the learner's level (one below, at, one above), two questions each.
    Listening sends the text too, for the browser voice when no recording exists; the page does not show it.
    On the 内测版 (nx.phase1): the first text only, four questions, and the next comes from comprehension_next."""
    if kind not in ('reading', 'listening'):
        return {'error': '没有这项测评'}, 400
    lv = _start_level(c, uid, kind)
    rnd = random.Random(seed)
    if nx.phase1():
        first = _passage(c, uid, kind, lv, rnd, ADAPT_Q)
        return {'kind': kind, 'adaptive': True, 'max': ADAPT_MAX, 'passages': [first] if first else [], 'minutes': 8}, 200
    i = GOALS.index(lv)
    levels = sorted({GOALS[max(0, i - 1)], lv, GOALS[min(len(GOALS) - 1, i + 1)]}, key=GOALS.index)
    out = [x for x in (_passage(c, uid, kind, level, rnd, 2) for level in levels) if x]
    return {'kind': kind, 'passages': out, 'minutes': 6 if kind == 'reading' else 8}, 200


def adapt_next(done):
    """done: [(level, right, of)] in the order taken -> the next level, or None when the check is over."""
    if not done or len(done) >= ADAPT_MAX:
        return None
    lv, right, of = done[-1]
    up = right * 4 >= 3 * of  # 3 or 4 of 4
    if len(done) >= 2:
        went_up = GOALS.index(lv) > GOALS.index(done[-2][0])
        again = (went_up and up) or (not went_up and right * 4 <= of)  # going on the same way: 3–4 right up, 0–1 right down
        if not again:
            return None
        up = went_up
    i = GOALS.index(lv) + (1 if up else -1)
    nxt = GOALS[i] if 0 <= i < len(GOALS) else None
    return nxt if nxt and nxt not in {d[0] for d in done} else None


def comprehension_next(c, uid, data, seed=None):
    """The next text of an adaptive check, from the answers so far ({kind, answers}); {done: true} when it is over."""
    if not nx.phase1():
        return nx.PHASE1_OFF
    kind, answers = data.get('kind'), data.get('answers')
    if kind not in ('reading', 'listening') or not isinstance(answers, list) or not 1 <= len(answers) <= ADAPT_Q * ADAPT_MAX:
        return {'error': '答案格式不正确'}, 400
    done, packs = [], []
    for a in answers:
        if not isinstance(a, dict) or type(a.get('i')) is not int:
            return {'error': '答案格式不正确'}, 400
        row = nx._pack_row(c, uid, str(a.get('pack', '')))
        if not row:
            return {'error': '材料不存在'}, 404
        p = json.loads(row['content'])
        qs = p.get('questions') or []
        if not 0 <= a['i'] < len(qs):
            return {'error': '题目不存在'}, 400
        if row['id'] not in packs:
            if nx.cefr(p) not in GOALS:
                return {'error': '材料不存在'}, 400
            packs.append(row['id']); done.append([nx.cefr(p), 0, 0])
        k = packs.index(row['id'])
        done[k][1] += int(a.get('choice') == qs[a['i']]['answer']); done[k][2] += 1
    lv = adapt_next([tuple(d) for d in done])
    nxt = _passage(c, uid, kind, lv, random.Random(seed), ADAPT_Q, avoid=packs) if lv else None
    return ({'done': False, 'passage': nxt} if nxt else {'done': True}), 200


def comprehension_score(c, uid, data):
    kind = data.get('kind')
    answers = data.get('answers')
    if kind not in ('reading', 'listening') or not isinstance(answers, list) or not 1 <= len(answers) <= 12:
        return {'error': '答案格式不正确'}, 400
    per, packs = {}, {}
    for a in answers:
        if not isinstance(a, dict) or type(a.get('i')) is not int or not (a.get('choice') is None or type(a.get('choice')) is int):
            return {'error': '答案格式不正确'}, 400
        row = nx._pack_row(c, uid, str(a.get('pack', '')))
        if not row:
            return {'error': '材料不存在'}, 404
        p = packs.setdefault(row['id'], json.loads(row['content']))
        qs = p.get('questions') or []
        if not 0 <= a['i'] < len(qs):
            return {'error': '题目不存在'}, 400
        lv = nx.cefr(p)
        r = per.setdefault(lv, [0, 0])
        r[0] += int(a['choice'] == qs[a['i']]['answer']); r[1] += 1
    acc = {lv: r[0] / r[1] for lv, r in per.items()}
    idx = ladder_index(acc)
    out = {'index': idx, 'level': level_of(idx), 'levels': {lv: {'right': r[0], 'of': r[1]} for lv, r in per.items()},
           'results': [{'pack': a['pack'], 'i': a['i'], 'answer': packs[a['pack']]['questions'][a['i']]['answer']} for a in answers]}
    if uid:
        for a in answers:
            __import__('practice_service').shown(c, uid, packs[a['pack']], a['i'], 'assess', a.get('choice') is not None, time.time())
        out['recorded'] = record(c, uid, kind, idx, {'levels': out['levels'], 'pack': answers[0]['pack']})
        if nx.phase1():
            out['use_level'] = use_level(c, uid, out['level'], len(answers))
    return out, 200


def use_level(c, uid, level, asked):
    """loop.md P1 ①: an adaptive check (8 questions or more) a band or more from the level the learner reads at offers
    「用 B2 学（现在 B1）」; None otherwise. The level is one the materials have."""
    now = (nx.profile(c, uid) or {}).get('level')
    if asked < 2 * ADAPT_Q or not now or level not in GOALS or now not in BANDS:
        return None
    return {'level': level, 'now': now} if abs(BANDS.index(level) - BANDS.index(now)) >= 1 else None


# ---------------------------------------------------------------- speaking and writing, judged by the AI

TASKS = {
    'speaking': {
        'A2': [('介绍一下你的家乡：在哪里、有什么好吃的、你最喜欢那里的什么。', 'Tell me about your hometown.'),
               ('说说你平常的一个周末：做什么、和谁、为什么喜欢。', 'What do you usually do at the weekend?')],
        'B1': [('讲一次让你印象深刻的旅行：去了哪里、发生了什么、学到了什么。', 'Tell me about a trip you remember well.'),
               ('你觉得网上学习和在教室上课，哪种更适合你？说说理由。', 'Do you prefer learning online or in a classroom? Why?')],
        'B2': [('有人说年轻人应该先工作几年再读研究生。你同意吗？给出理由和例子。', 'Should young people work for a few years before doing a master\'s degree?'),
               ('描述一个你改变过看法的问题：以前怎么想、为什么改变。', 'Describe something you changed your mind about.')],
        'C1': [('城市应该限制私家车进入市中心吗？权衡利弊，给出你的立场。', 'Should cities ban private cars from their centres?'),
               ('谈谈人工智能会怎样改变语言学习，有哪些机会和风险。', 'How will AI change the way people learn languages?')],
    },
    'writing': {
        'A2': [('给朋友写一条消息，邀请他周末来你家吃饭，说清时间、地点和要带什么。', 'Write a message inviting a friend to dinner.')],
        'B1': [('给你的老师写一封邮件，说明你下周的课不能参加，解释原因，并问怎么补上。', 'Write an email to your teacher about missing a class.'),
               ('写一段话：你最想学会的一项技能是什么，为什么，打算怎么学。', 'What skill would you most like to learn, and how?')],
        'B2': [('写一段短文：远程办公对员工利大于弊吗？给出你的观点和两条理由。', 'Does working from home do employees more good than harm?')],
        'C1': [('写一段评论：大学应不应该取消期末考试？考虑不同立场，给出有条件的结论。', 'Should universities abolish final exams?')],
    },
}
# 全英文界面: the task a learner reads on an English page, by the English question (which is what the AI is given, in either
# language). The Chinese task above stays as it was.
TASK_EN = {
    'Tell me about your hometown.': 'Talk about your hometown: where it is, what good food it has, and what you like most about it.',
    'What do you usually do at the weekend?': 'Talk about a usual weekend: what you do, who with, and why you like it.',
    'Tell me about a trip you remember well.': 'Talk about a trip you remember well: where you went, what happened and what you learned.',
    'Do you prefer learning online or in a classroom? Why?': 'Which suits you better, online study or classes in a room? Give your reasons.',
    'Should young people work for a few years before doing a master\'s degree?':
        'Some say young people should work for a few years before a master\'s degree. Do you agree? Give reasons and examples.',
    'Describe something you changed your mind about.': 'Describe something you changed your mind about: what you thought before, and why that changed.',
    'Should cities ban private cars from their centres?': 'Should cities keep private cars out of their centers? Weigh both sides and give your position.',
    'How will AI change the way people learn languages?': 'Talk about how AI will change language learning: what opportunities and risks it brings.',
    'Write a message inviting a friend to dinner.': 'Write a message inviting a friend to dinner at your home this weekend. Say when, where and what to bring.',
    'Write an email to your teacher about missing a class.':
        "Write an email to your teacher: you can't come to next week's class. Explain why and ask how to catch up.",
    'What skill would you most like to learn, and how?': 'Write a paragraph: which skill do you most want to learn, why, and how will you learn it?',
    'Does working from home do employees more good than harm?':
        'Write a short text: does working from home do employees more good than harm? Give your view and two reasons.',
    'Should universities abolish final exams?': 'Write a comment: should universities drop final exams? Consider different views and give a conclusion with conditions.',
}


RUBRIC = {'speaking': (('fluency', '流利度'), ('accuracy', '准确度'), ('range', '词汇句式'), ('pronunciation', '发音清晰度')),
          'writing': (('content', '内容切题'), ('organization', '结构衔接'), ('accuracy', '语言准确'), ('range', '词汇句式'))}


def task(c, uid, kind, seed=None):
    if kind not in TASKS:
        return {'error': '没有这项测评'}, 400
    cur = current(c, uid)[kind]['index']
    lv = level_of(cur) if cur is not None else ((nx.profile(c, uid) or {}).get('level') or 'B1')
    lv = lv if lv in TASKS[kind] else 'A2'
    zh, en = random.Random(seed).choice(TASKS[kind][lv])
    return {'kind': kind, 'level': lv, 'task': L(zh, TASK_EN[en]), 'question': en,
            'limit': L('60 秒以内，至少说 30 秒', 'Up to 60 seconds; speak for at least 30') if kind == 'speaking' else L('80–180 个英文词', '80–180 English words'),
            'minutes': 3 if kind == 'speaking' else 10}, 200


# a correction whose reason says the original was fine (B7's eval 12-02: 「此句无误……原句可接受」, a right phrase made
# 「更地道」) is not an error: not shown, not put into 错题本. A reason that also names an error (「不对」「应该」, "wrong",
# "should") is one, so kept; 「正确的说法是…」, "not acceptable" and "X is correct here" are not taken for 'fine'.
_RE = __import__('re')
NOT_WRONG = _RE.compile(r'无误|没有?错|(?<!不)可以?接受|也可以|也对|更常见|更地道|(?<!not )acceptable|no errors?\b|not wrong|nothing wrong'
                        r'|(?:already|also|grammatically|perfectly) correct|correct as (?:is|written)', _RE.I)
IS_WRONG = _RE.compile(r'不对|不能|不可(?!以)|不符|应该|应为|应改|要用|写错|拼错|用错|错用|(?<!not )(?<!nothing )wrong|incorrect|should|must|mistake', _RE.I)


NOT_ERROR_KINDS = {'better', 'suggestion', 'suggest', 'style', 'improvement', 'optional', '建议', '更好', '改进', '可选'}


def suggestion(fix):
    """A correction the model itself marked as not an error: kind "better" (as asked), or a word meaning the same."""
    k = fix.get('kind') if isinstance(fix, dict) else None
    return isinstance(k, str) and k.strip().lower() in NOT_ERROR_KINDS


def _really_wrong(fix):
    return not NOT_WRONG.search(fix['why']) or bool(IS_WRONG.search(fix['why']))


# what the test's AI corrects goes to 错题本 (0011): off for now (A0 12-02, B7's eval: the model also rewrites right phrases
# in other words, with reasons no filter can tell apart). The result page still lists the corrections. On again once the
# prompt marks each one an error or a suggestion and only errors are kept.
ASSESS_FIXES_TO_MISTAKES = False


def judged(c, uid, kind, data):
    """A spoken answer or a short text, judged against CEFR descriptors by the AI: level, position within it, four rubric scores."""
    out = __import__('output_service')
    if kind not in TASKS:
        return {'error': '没有这项测评'}, 400
    question = data.get('question') if isinstance(data.get('question'), str) else ''
    if not any(question == q for lv in TASKS[kind].values() for _, q in lv):
        return {'error': '题目不正确'}, 400
    audio, text = None, ''
    if kind == 'speaking':
        from lab_service import audio_enabled
        from audio_validation import validate_audio
        if not audio_enabled():
            return {'error': 'AI 听录音暂未开启，口语测评暂时做不了'}, 503
        validate_audio(data.get('audio'))
        audio = data.get('audio')
    else:
        text = data.get('text') if isinstance(data.get('text'), str) else ''
        if not 40 <= len(nx.WORD.findall(text)) <= 260:
            return {'error': '写 40–260 个英文词'}, 400
    dims = RUBRIC[kind]
    valid = set(nx.nodes_meta(c))
    system = ('你是英语' + ('口语' if kind == 'speaking' else '写作') + '评估老师，按 CEFR 能力描述评估一位中国学习者这一次表现出的水平。'
              '只评估这段' + ('录音' if kind == 'speaking' else '文字') + '本身，不要因为话题难易加减分；口音不算错，只看别人能不能听懂。'
              '给出等级（A1/A2/B1/B2/C1）和在这个等级里的位置（0 到 1，0.5 是典型水平），四个维度各 1–5 分。'
              '列出' + ('录音' if kind == 'speaking' else '文字') + '里确实' + ('说错' if kind == 'speaking' else '写错') + '的地方（语法、用词' +
              ('' if kind == 'speaking' else '、拼写') + '），错误最多 4 条，没有就给空数组。每条标 kind：确实错了标 "error"；'
              '原文没错、只是可以说得更地道、更正式或更顺的不要列；万一列了，标 "better"。写对的地方不要当错误列。'
              '最后写一个做得好的地方和两条最重要的改进建议，都用' + __import__('ai_lang').word() + '、具体到能马上练。只输出 JSON。' + __import__('ai_lang').tail())
    user = (f'题目：{question}\n' + ('学习者的回答是一段录音，请先忠实转写。' if audio else '学习者写的：\n' + text) +
            '\n\n输出 JSON：{' + ('"transcript":"转写",' if audio else '') + '"level":"A1|A2|B1|B2|C1","position":0到1的数字,'
            '"scores":{' + ','.join(f'"{k}":1-5' for k, _ in dims) + '},"fixes":[' + out.fix()[:-1] + ',"kind":"error 或 better"}],"strength":"' + __import__('ai_lang').word() + '：做得好的地方","next":["' + __import__('ai_lang').word() + '改进建议1","' + __import__('ai_lang').word() + '改进建议2"]}')

    def convert(raw):
        if not isinstance(raw, dict) or raw.get('level') not in BANDS or not isinstance(raw.get('scores'), dict):
            raise ValueError('bad')
        pos = raw.get('position')
        pos = max(0.0, min(1.0, float(pos))) if isinstance(pos, (int, float)) and not isinstance(pos, bool) else 0.5
        said = out._clean(raw.get('transcript') or '', 0, 2000) if audio else ''
        # a score as the model wrote it: 4, "3.5", "4分" (lab_service.mnum), to a whole 1–5; unreadable or missing is 1
        mnum = __import__('lab_service').mnum
        score = lambda v: max(1, min(5, int(mnum(v, 1.0, 5.0, default=1.0) + 0.5)))
        # the corrections whose 'from' is in what was written (or said), within one sentence, as 写作批改 keeps them
        # (writing_service._fixes): one made up is not shown and not put into 错题本; one fix written as an object is read too
        fixes = raw.get('fixes')
        fixes = [fixes] if isinstance(fixes, dict) else fixes
        # only what the model marks as an error is shown and put into 错题本; a "better" (right as written, could
        # read better: B7's eval 12-02, "on foot" → "five minutes' walk", "can't" → "won't be able to") is left out.
        # A fix with no kind (a reply from before the prompt asked for it) counts as an error, as it always did.
        fixes = [f for f in fixes if not suggestion(f)] if isinstance(fixes, list) else fixes
        return {'level': raw['level'], 'position': pos, 'transcript': said,
                'scores': {k: score(raw['scores'].get(k)) for k, _ in dims},
                'fixes': [f for f in __import__('writing_service')._fixes(fixes, text or said, valid) if _really_wrong(f)][:4],
                'strength': out._clean(raw.get('strength') or '', 0, 300),
                'next': [out._clean(x, 1, 300) for x in (raw.get('next') or [])[:2] if isinstance(x, str) and x.strip()]}

    import hashlib
    spec = {'question': question, 'text': text, 'audio_sha256': hashlib.sha256(json.dumps(audio, sort_keys=True).encode()).hexdigest() if audio else ''}

    def save_records(r, rid):
        idx = START[r['level']] + 20 * r['position']
        r['index'] = round(idx, 1)
        # rid: this feedback in lab_jobs, for 练习记录 (history_service.one)
        r['recorded'] = record(c, uid, kind, idx, {'question': question, 'scores': r['scores'], 'level': r['level'], 'rid': rid}, commit=False)
        # what the AI found wrong goes to 错题本, as an essay's or a role-play's corrections do (the page promises it)
        if ASSESS_FIXES_TO_MISTAKES:
            __import__('skills_service').mistakes_from_changes(c, uid, r.get('fixes'), text or r['transcript'], kind, limit=4, request_id=rid, kind='assess', commit=False)

    return out._ai(c, uid, data, 'next-assess-' + kind, 'assess', kind, spec, system, user, convert, audio, on_complete=save_records)


# ---------------------------------------------------------------- 路径 (路径 × 场景 第一期 2d; the user, 2026-12-01)
# A path says where a learner is on a longer road: who they are (next_service identity, grade) → a route of four stages →
# the stage they are in → that stage's milestones. Nothing here is stored as done: every milestone is counted from what
# the learner really did (word-book cards, grammar points, dictation, this radar), so changing the route keeps all of it
# and deleting a record changes the count (页面说的和真实状态对得上). Only the learner's own pick of a stage is kept
# (next_profiles.path_stage). The 内测版 only (next_service.phase1). Wording is D2's: a practice route by 语流, never an
# official course; a level is 语流's estimate. The first route is for English majors; the others come with 第二期.
PATHS = {'tem': {
    'title': ('给英语专业同学的练习路线', 'A practice route for English majors'),
    'stages': (
        {'key': 'base', 'title': ('打基础', 'Foundations'), 'sub': ('语法、核心词', 'Grammar, core words'),
         'radar': {'vocab': 'B1', 'grammar': 'B1', 'reading': 'B1'},
         'milestones': (('grammar', 'A2'), ('grammar', 'B1'), ('book', 'core'), ('recite', 3), ('radar', None))},
        {'key': 'tem4', 'title': ('备考专四', 'Preparing for TEM-4'), 'sub': ('听写、专四常考词、语法到 B2', 'Dictation, TEM-4 words, grammar to B2'),
         'radar': {'listening': 'B2', 'grammar': 'B2', 'vocab': 'B2'},
         'milestones': (('grammar', 'B1'), ('book', 'tem4'), ('grammar', 'B2'), ('dictation', 20), ('recite', 5), ('radar', None))},
        {'key': 'express', 'title': ('练表达', 'Expression'), 'sub': ('翻译、写作、泛读', 'Translation, writing, wide reading'), 'radar': {}, 'milestones': ()},
        {'key': 'tem8', 'title': ('备考专八 / 考研 / 求职', 'TEM-8, postgraduate exams, job hunting'), 'sub': ('', ''), 'radar': {}, 'milestones': ()}),
    'by_grade': {1: 'base', 2: 'tem4', 3: 'express', 4: 'tem8', 5: 'tem8'}, 'by_exam': {'tem4': 'tem4', 'tem8': 'tem8'}}}
BOOK_NAME = {'tem4': ('专四常考词（语流自编）', 'TEM-4 words (compiled by Flow)'),
             'ielts': ('雅思词汇（非官方词表）', 'IELTS words (not an official list)')}  # the others by the name the word page gives them
# 准备雅思 (雅思备考 第一期 1h; ielts/split.md): the route of a learner whose exam is IELTS, where 雅思备考 is on
# (next_service.ielts). It comes before the route of who they are: the exam is what they are working towards now. Three
# stages; the one they are in goes by the exam date (the last four weeks: 模拟冲刺), then by their level (B2 and up:
# 分项突破), unless they picked one. Its keys are its own, so a stage picked on another route is never read as one of these.
IELTS_PATH = {
    'title': ('准备雅思的练习路线', 'A practice route for IELTS'),
    'stages': (
        {'key': 'ielts-base', 'title': ('打基础', 'Foundations'), 'sub': ('核心词、语法到 B2', 'Core words, grammar to B2'),
         'radar': {'vocab': 'B2', 'grammar': 'B2', 'reading': 'B2'},
         'milestones': (('grammar', 'B1'), ('grammar', 'B2'), ('book', 'ielts'), ('radar', None))},
        {'key': 'ielts-skills', 'title': ('分项突破', 'Skill by skill'), 'sub': ('口语、写作、阅读各练够', 'Enough speaking, writing and reading'), 'radar': {},
         'milestones': (('ielts', ('speaking', 6)), ('ielts', ('writing', 4)), ('ielts', ('reading', 6)))},
        {'key': 'ielts-sprint', 'title': ('模拟冲刺', 'Timed practice'), 'sub': ('按每周的计划练满', "Every piece of each week's plan"), 'radar': {},
         'milestones': (('ielts-week', None),)}),
    'by_grade': {}, 'by_exam': {}}
IELTS_DAYS, IELTS_SPRINT = 60, 28  # practice counted over the last 60 days; the last four weeks before the date are 模拟冲刺
IELTS_STEP = {'speaking': (('雅思口语练 %d 次', 'IELTS speaking, %d times'), '#/speak/ielts'), 'writing': (('雅思写作写 %d 篇', 'IELTS writing, %d essays'), '#/write/ielts'),
              'reading': (('雅思阅读做 %d 组', 'IELTS reading, %d sets'), '#/exam/ielts')}


def _route(prof):
    """(key, route) for this learner, or (None, None): 准备雅思 for one whose exam is IELTS (where 雅思备考 is on), else the
    route of who they said they are."""
    if prof.get('exam') == 'ielts' and nx.ielts():
        return 'ielts', IELTS_PATH
    return (prof.get('identity'), PATHS[prof['identity']]) if prof.get('identity') in PATHS else (None, None)


def _auto_stage(prof, route, now=None):
    """(why, stage key): the stage a learner is in when they picked none."""
    keys = [s['key'] for s in route['stages']]
    if route is IELTS_PATH:
        try:
            day = datetime.date.fromisoformat(prof.get('exam_date') or '')
            today = datetime.datetime.fromtimestamp(now or time.time(), nx.TZ).date()
            if 0 <= (day - today).days <= IELTS_SPRINT:
                return 'date', 'ielts-sprint'
        except ValueError:
            pass
        return ('level', 'ielts-skills') if prof.get('level') in ('B2', 'C1', 'C2') else ('default', keys[0])
    return ('grade', route['by_grade'].get(prof.get('grade'))) if route['by_grade'].get(prof.get('grade')) else \
        ('exam', route['by_exam'].get(prof.get('exam'))) if route['by_exam'].get(prof.get('exam')) else ('default', keys[0])


def path_schema(c):
    if 'path_stage' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        c.execute('ALTER TABLE next_profiles ADD COLUMN path_stage TEXT')  # the stage the learner picked themself, or NULL


def _L(pair):
    return __import__('ui_lang').L(*pair)


def _milestone(c, uid, kind, arg, stage, memo, now):
    """One milestone as it stands now: {key, title, n, total, done, open}; None when there is nothing to count it from."""
    if kind == 'grammar':
        if 'graph' not in memo:
            memo['graph'] = nx.graph_states(c, uid)
        nodes = [n for n in memo['graph'] if nx.node_level(n) == arg]
        n = sum(1 for k in nodes if memo['graph'][k]['status'] == 'solid')
        return {'key': 'grammar-' + arg.lower(), 'title': _L(('语法 %s 的点都%s' % (arg, '掌握' if _on() else '通过'), 'Every %s grammar point %s' % (arg, 'learned' if _on() else 'passed'))),
                'n': n, 'total': len(nodes), 'open': '#/graph'} if nodes else None
    if kind == 'book':
        vs = __import__('vocab_service')
        if 'plan' not in memo:
            memo['plan'] = vs.plan(c, uid) or {}
            memo['cards'] = c.execute('SELECT state, known, norm FROM next_cards WHERE user_id=? AND ' + vs.WORDS, (uid,)).fetchall()
        # as the word page says it (vocab_service.book_progress, B2): 已学 over the book less the words a plan leaves out.
        # The learner's skipped bands are applied to this book whichever book the plan is on now, or a book finished
        # under its plan would read unfinished again once the plan moves on (the review, 2026-12-01).
        b = vs.book_progress(c, uid, arg, p={'book': arg, 'skip_rank': memo['plan'].get('skip_rank') or 0}, rows=memo['cards'])
        return {'key': 'book-' + arg, 'title': _L(BOOK_NAME.get(arg, (vs.book_title(arg), vs.book_title(arg)))), 'n': b['started'],
                'total': max(1, b['size'] - b['skipped']), 'open': '#/vocab'} if b else None
    if kind == 'dictation':
        # 段落听写 (F1 #638, skills_service.dictation_passages): the different passages written mostly right in the last 60
        # days. Only the passages, not the sentence-by-sentence dictation of 学一篇 (B1). Shown only when this server has
        # passages to practise (their recordings installed), and never asking for more than there are.
        d = __import__('skills_service').dictation_passages(c, uid)
        total = min(arg, d.get('ready') or 0)
        return {'key': 'dictation', 'title': _L(('听写 %d 段，正确率过八成' % total, '%d passages dictated, over 80%% right' % total)),
                'n': min(d['n'], total), 'total': total, 'open': '#/dictation/passage'} if total else None
    if kind == 'recite':
        # 背稿 (F2 #673, recite.recite_progress): the texts learnt by heart (背过; a text only listened to or half learnt
        # is not one). Shown only where 背稿 is on; the row opens the text being learnt, or the page to pick one.
        rc = __import__('recite')
        if not rc.on():
            return None
        p = rc.recite_progress(c, uid)
        return {'key': 'recite', 'title': _L(('背过 %d 篇' % arg, '%d text%s learnt by heart' % (arg, '' if arg == 1 else 's'))),
                'n': min(p['done'], arg), 'total': arg, 'open': (p['current'] or {}).get('open') or '#/recite'}
    if kind == 'ielts':
        # 雅思 practice of one skill over the last 60 days, counted as the week's plan counts it (exam_sprint._ielts_done);
        # a skill with nothing to practise here yet (writing before its page) is not asked for
        sp, (skill, want) = __import__('exam_sprint'), arg
        if skill == 'writing' and not sp.WRITING_OPEN:
            return None
        (title, href), n = IELTS_STEP[skill], sp._ielts_done(c, uid, skill, now - IELTS_DAYS * 86400)
        return {'key': 'ielts-' + skill, 'title': _L((title[0] % want + '（最近 %d 天）' % IELTS_DAYS, title[1] % want + ' (last %d days)' % IELTS_DAYS)),
                'n': min(n, want), 'total': want, 'open': href}
    if kind == 'ielts-week':
        w = __import__('exam_sprint').week_plan(c, uid, now)  # this week's plan (Monday to Sunday), as 雅思备考 shows it
        return {'key': 'ielts-week', 'title': _L(('这周的雅思练习都做完', "All of this week's IELTS practice done")), 'n': w['done'], 'total': w['total'], 'open': '#/ielts'} if w and w['total'] else None
    if kind == 'radar' and stage['radar']:
        if 'cur' not in memo:
            memo['cur'] = ranges(c, uid, now) if _on() else current(c, uid, now)
        want = stage['radar']
        n = sum(1 for k, lv in want.items() if goal_status(memo['cur'][k], lv) == 'reached') if _on() else \
            sum(1 for k, lv in want.items() if memo['cur'][k]['index'] is not None and memo['cur'][k]['index'] >= goal_index(lv))
        names = '、'.join(LABEL[k] for k in want)
        en = ', '.join(k.capitalize() for k in want)
        lv = sorted(set(want.values()))[-1]
        return {'key': 'radar', 'title': _L(('%s到 %s（语流估算）' % (names, lv), '%s at %s (Flow\'s estimate)' % (en, lv))), 'n': n, 'total': len(want), 'open': '#/radar/test'}
    return None


def path(c, uid, now=None, graph=None):
    """GET /api/next/path: the learner's route, the stage they are in and its milestones; {'path': None} without one
    (no identity said, or a route that is not written yet)."""
    now = now or time.time()
    prof = nx.profile(c, uid) or {}
    name, route = _route(prof)
    if not route:
        return {'path': None}
    keys = [s['key'] for s in route['stages']]
    r = c.execute('SELECT path_stage FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
    picked = r['path_stage'] if r and r['path_stage'] in keys else None
    auto = _auto_stage(prof, route, now)
    stage_key = picked or auto[1]
    at = keys.index(stage_key)
    memo, counted = ({'graph': graph} if graph else {}), {}  # home has the grammar states already: counted once a request

    def milestones(s):
        if s['key'] not in counted:
            out = []
            for kind, arg in s['milestones']:
                m = _milestone(c, uid, kind, arg, s, memo, now)
                if m:
                    out.append({**m, 'done': m['n'] >= m['total']})
            counted[s['key']] = out
        return counted[s['key']]
    # the stage shown in full: the one the learner is in, or (its practice not written yet) the latest one before it that has some
    shown = next((i for i in range(at, -1, -1) if route['stages'][i]['milestones']), None)
    stages = []
    for i, s in enumerate(route['stages']):
        ms = milestones(s) if s['milestones'] and i <= at else []
        state = 'now' if i == at else 'later' if i > at else 'done' if ms and all(m['done'] for m in ms) else 'open'
        stages.append({'key': s['key'], 'title': _L(s['title']), 'sub': _L(s['sub']), 'state': state, 'ready': bool(s['milestones'])})
    ms = milestones(route['stages'][shown]) if shown is not None else []
    return {'path': name, 'title': _L(route['title']), 'stage': stage_key, 'stage_source': 'picked' if picked else auto[0], 'auto': auto[0],
            'stages': stages, 'shown': route['stages'][shown]['key'] if shown is not None else None,
            'shown_title': _L(route['stages'][shown]['title']) if shown is not None else '',
            'milestones': ms, 'done': sum(1 for m in ms if m['done']), 'total': len(ms),
            'note': _L(('路线和里程碑是语流按你的情况给的练习建议，不是学校的课程，也不代表考试成绩。', 'The route and its milestones are Flow\'s practice suggestions for you, not a school course, and not an exam result.'))}


def route_brief(c, uid, graph=None):
    """For 今日 (home.route): the stage shown and how far along it is; None without a route."""
    p = path(c, uid, graph=graph)
    return {'title': p['shown_title'], 'stage': p['shown'], 'done': p['done'], 'total': p['total']} if p.get('path') and p['total'] else None


def stage_goals(c, uid):
    """The levels the learner's stage suggests for some skills ({skill: level}), or None. goals() uses them while the
    learner has set none: their own > this > the target chosen at the start > one level up."""
    prof = nx.profile(c, uid) or {}
    route = _route(prof)[1] if nx.phase1() else None
    if not route:
        return None
    keys = [s['key'] for s in route['stages']]
    r = c.execute('SELECT path_stage FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
    key = (r['path_stage'] if r and r['path_stage'] in keys else None) or _auto_stage(prof, route)[1]
    return dict(route['stages'][keys.index(key)]['radar']) or None


def set_path(c, uid, data):
    """POST /api/next/path {stage: a stage of the learner's route, or null (back to the one for their year)}."""
    route = _route(nx.profile(c, uid) or {})[1]
    stage = data.get('stage') if isinstance(data, dict) else 0
    if not route or not isinstance(data, dict) or 'stage' not in data or (stage is not None and stage not in [s['key'] for s in route['stages']]):
        return {'error': _L(('没有这一段', 'No such stage'))}, 400
    c.execute('UPDATE next_profiles SET path_stage=?, updated=? WHERE user_id=?', (stage, time.time(), uid))
    c.commit()
    return path(c, uid), 200

