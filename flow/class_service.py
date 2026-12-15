"""班级试用 (2026-11-24): a class a learner joins of their own accord with an invite code, and leaves whenever they like.

- 运营后台 (flow_admin.py, 管理员 only, every change in the operator log): a class is made with a name and a teacher (one
  语流 account) and gets a 6-character invite code. The console lists every class with its members, how many of them
  studied in the last 7 days, its 试用人数 and 试用人次; an operator renames it, changes its teacher or code, stops or
  restarts it.
- 学员 (我的 → 班级): find a class by its code, read what the teacher sees and what not, join; leave at any time. One class
  at a time. Leaving keeps only when they joined and left (for 试用人数 and 人次 below); 注销账号 deletes that too (the table has
  user_id, account_data.erase), and 导出我的数据 has it (account_data.records).
- 老师 (我的 → 我的班级): the teacher's own account sees, per class, numbers for the whole class only: how many of its
  members studied in the last 7 days and in each of the 4 weeks up to now, and the 5 grammar points most of them got
  wrong in the last 7 days. No names, no ids, nothing about one learner. A class with fewer than 5 members shows none
  of it. A member who leaves is out of every number from that moment; the teacher and 员工 accounts are never counted.

学过一步 (studied a step): a row in any of progress_service.DAY_TABLES — the tables 「我的进步」 counts study days from:
a step of a material, a word reviewed, 复听, 轻松读, a practice score, a question answered; on the 内测版 随身听 too (the
owner 2026-12-15: a day with only listening counts) — made while a member: after joining, before leaving.
做错一个语法点: a rule-checked answer on it that was wrong (learning_events.correct = 0), or a change the AI feedback on
writing made because of it (next_node_notes kind 'flag').
试用人数 and 试用人次 (for 春萌结项, the console only): RULE_PEOPLE and RULE_DAYS below. 人次 counts study days with
progress_service.study_days, so a day is the same day as in 「我的进步」.
"""
import datetime, re, secrets, time

from ui_lang import L

MIN = 5                         # a class shows its teacher nothing until it has this many members
CODE_CHARS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'  # no I, L, O, 0 or 1: read aloud or copied by hand without mistakes
CODE_LEN = 6
TRIES, WINDOW = 10, 900         # wrong invite codes: 10 in 15 minutes pause looking up codes for 15 minutes
DAY, WEEK = 86400, 7 * 86400
TZ = datetime.timezone(datetime.timedelta(hours=8))
STEP = '学材料的任一步、复习单词、复听、轻松读、做题或其他练习，和「我的进步」算学习天数的口径一样'
RULE_PEOPLE = ('试用人数：加入班级以后、退出之前，在语流里至少学过一步（' + STEP + '）的不同学员。员工账号、这个班的老师和暂停的账号（没同意数据存放在香港）不算；'
               '同一个人在一个班里只算一个，全部班级合计时也只算一个。退出班级的人，在班里时学过就仍然算。')
RULE_DAYS = ('试用人次：这些学员在班里期间学习的天数加起来，同一学员同一天算 1 次（按北京时间算天，和「我的进步」里的学习天数一致）。'
             '全部班级合计时，同一学员同一天也只算 1 次。')
STUDY_RULE = '在学：这 7 天（按北京时间，含今天）里在语流里学过至少一步（' + STEP + '）。'
STUDY_RULE_EN = ('“Studied” means at least one step in Flow in these 7 days (Beijing time, today included): any step of a text, a word review, '
                 'listening again, Easy reading, a question or other practice, counted the same way as study days in My progress.')
# The teacher's page (and every class number a teacher or member sees) stops at yesterday (D2, 2026-12-01): a number that
# moves the moment someone says 「我学完了」 tells who it was. The console keeps STUDY_RULE (today included).
TEACH_RULE = '在学：昨天往前的 7 天（按北京时间，不含今天）里在语流里学过至少一步（' + STEP + '）。数字只算到昨天。'
TEACH_RULE_EN = ('“Studied” means at least one step in Flow in the 7 days up to yesterday (Beijing time, today not included): any step of a text, '
                 'a word review, listening again, Easy reading, a question or other practice, counted the same way as study days in My progress.')


def count(n, total):
    """A whole-class number as its teacher (or a member) may see it (D2, 2026-12-01): never under MIN, never the number who
    did not (so a number only while at least MIN did not either), 「全班」 when everyone did.
    {'key': 'all'|'n'|'most'|'few'}, with 'n' for 'n'."""
    if total >= MIN and n >= total:
        return {'key': 'all'}
    if n < MIN:
        return {'key': 'few'}
    if total - n < MIN:
        return {'key': 'most'}
    return {'key': 'n', 'n': n}


def schema(c):
    c.executescript('''CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
      teacher INTEGER REFERENCES users(id), active INTEGER NOT NULL DEFAULT 1, by TEXT NOT NULL DEFAULT '', created REAL NOT NULL,
      updated REAL);
    CREATE TABLE IF NOT EXISTS class_members(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
      class_id INTEGER NOT NULL REFERENCES classes(id), joined_at REAL NOT NULL, left_at REAL);
    CREATE UNIQUE INDEX IF NOT EXISTS class_members_now ON class_members(user_id) WHERE left_at IS NULL;
    CREATE INDEX IF NOT EXISTS class_members_class ON class_members(class_id, left_at);
    CREATE TABLE IF NOT EXISTS class_week(class_id INTEGER NOT NULL REFERENCES classes(id), week TEXT NOT NULL, kind TEXT NOT NULL,
      ref TEXT NOT NULL, by INTEGER REFERENCES users(id), set_at REAL NOT NULL, PRIMARY KEY(class_id, week));''')
    # 让老师看到我练没练 (第一期, the 内测版): the name the teacher sees, and when the learner agreed / turned it off; under
    # 14, when a guardian also agreed. Kept with the membership (导出 carries it, 注销 deletes it).
    cols = {r[1] for r in c.execute('PRAGMA table_info(class_members)')}
    for col, kind in (('alias', 'TEXT'), ('show_ok', 'REAL'), ('show_off', 'REAL'), ('show_guardian', 'REAL')):
        if col not in cols:
            c.execute(f'ALTER TABLE class_members ADD COLUMN {col} {kind}')


def _day(t):
    return datetime.datetime.fromtimestamp(t, TZ).strftime('%Y-%m-%d') if t else ''


def _md(t):
    return datetime.datetime.fromtimestamp(t, TZ).strftime('%m-%d')


def _end(now):
    """Weeks are 7 Beijing calendar days ending today: the next midnight is where the last one ends."""
    d = datetime.datetime.fromtimestamp(now, TZ).date() + datetime.timedelta(days=1)
    return datetime.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()


def _norm(code):
    return re.sub(r'[\s-]', '', str(code or '')).upper()[:16]


def new_code(c):
    while True:
        code = ''.join(secrets.choice(CODE_CHARS) for _ in range(CODE_LEN))
        if not c.execute('SELECT 1 FROM classes WHERE code=?', (code,)).fetchone():
            return code


def target(k):
    """How a class is named in the operator log (its number stays when the name changes)."""
    return f"班级 {k['name']} #c{k['id']}"


def _class(c, cid):
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return None
    return c.execute('SELECT * FROM classes WHERE id=?', (cid,)).fetchone()


def _username(c, uid):
    r = c.execute('SELECT username FROM users WHERE id=?', (uid,)).fetchone() if uid else None
    return r['username'] if r else ''


# ---------------------------------------------------------------- who studied, as a member

def _tables(c):
    import next_service as nx, progress_service as ps  # the same tables as 「我的进步」's study days, 随身听 too on the 内测版
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return [t for t in ps.DAY_TABLES + ((ps.HEARD_TABLE,) if nx.phase1() else ()) if t in have]


def _base(t, cid, current):
    """FROM … WHERE for the study rows of table t made by members inside their membership (the teacher and 员工 left out)."""
    sql = (f'FROM class_members m JOIN users u ON u.id=m.user_id JOIN classes k ON k.id=m.class_id JOIN "{t}" s ON s.user_id=m.user_id '
           'WHERE COALESCE(u.admin,0)=0 AND u.storage_no IS NULL AND m.user_id IS NOT k.teacher AND s.created>=m.joined_at AND (m.left_at IS NULL OR s.created<m.left_at)')
    sql += __import__('progress_service').not_own(t, 's.')  # not study of their own
    args = []
    if t == 'next_heard':  # a 快速回想 question passed over is nothing (progress_service.study_day_kinds)
        sql += " AND (s.kind!='recall' OR s.count>=0)"
    if cid is not None:
        sql += ' AND m.class_id=?'
        args.append(cid)
    if current:
        sql += ' AND m.left_at IS NULL'
    return sql, args


def _weeks(c, cid, now, weeks, current):
    """[set of members who studied in each week], the last 7 days (today and the 6 before) last."""
    out = [set() for _ in range(weeks)]
    end = _end(now)
    since = end - weeks * WEEK
    for t in _tables(c):
        sql, args = _base(t, cid, current)
        for r in c.execute(f'SELECT DISTINCT m.user_id, CAST((? - s.created) / {WEEK} AS INTEGER) w {sql} AND s.created>=? AND s.created<?', [end, *args, since, end]):
            if 0 <= r['w'] < weeks:
                out[weeks - 1 - r['w']].add(r['user_id'])
    return out


def _trial(c, cid=None):
    """{(user_id, class_id): the Beijing dates they studied on as members of that class (progress_service.study_days, from
    joining to leaving)} — only learners who studied, so the keys are 试用人数 and the dates add up to 试用人次."""
    import progress_service as ps
    sql = ('SELECT m.user_id, m.class_id, m.joined_at, m.left_at FROM class_members m JOIN users u ON u.id=m.user_id '
           'JOIN classes k ON k.id=m.class_id WHERE COALESCE(u.admin,0)=0 AND u.storage_no IS NULL AND m.user_id IS NOT k.teacher')
    out = {}
    for r in c.execute(sql + (' AND m.class_id=?' if cid is not None else ''), (cid,) if cid is not None else ()).fetchall():
        days = ps.study_days(c, r['user_id'], r['joined_at'], r['left_at'])
        if days:
            out.setdefault((r['user_id'], r['class_id']), set()).update(days)
    return out


def _totals(trial):
    """(试用人数, 试用人次) over all classes: a learner once, and a learner's day once."""
    per = {}
    for (u, _), days in trial.items():
        per.setdefault(u, set()).update(days)
    return len(per), sum(len(d) for d in per.values())


def _members(c, k):
    """The class's members now: [(user_id, joined_at)], the teacher and 员工 left out."""
    return [(r['user_id'], r['joined_at']) for r in c.execute(
        'SELECT m.user_id, m.joined_at FROM class_members m JOIN users u ON u.id=m.user_id '
        'WHERE m.class_id=? AND m.left_at IS NULL AND COALESCE(u.admin,0)=0 AND u.storage_no IS NULL AND m.user_id IS NOT ?', (k['id'], k['teacher']))]


def settled(c, cid, now=None):
    """Members now who joined a day or more ago and studied in the class on at least one day (试用人数's rule): what a
    class's invite cap grows with (auth_service.class_signups), so accounts just made from the invite do not raise it."""
    now = now or time.time()
    k = _class(c, cid)
    if not k:
        return 0
    trial = _trial(c, k['id'])
    return sum(1 for uid, joined in _members(c, k) if joined <= now - DAY and (uid, k['id']) in trial)


def _points(c, members, now, n=5, until=None):
    """The grammar points most members got wrong in the last 7 days (after they joined): [{node, title, learners}], most first."""
    joined = dict(members)
    if not joined:
        return []
    since, who = _end(now) - WEEK, {}
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    ids = list(joined)
    marks = ','.join('?' * len(ids))
    rows = []
    if 'learning_events' in have:
        rows += c.execute(f"SELECT user_id, node, created FROM learning_events WHERE correct=0 AND node NOT LIKE 'skill:%' AND created>? AND created<? AND user_id IN ({marks})", [since, until or now + 1, *ids]).fetchall()
    if 'next_node_notes' in have:
        rows += c.execute(f"SELECT user_id, node, created FROM next_node_notes WHERE kind='flag' AND created>? AND created<? AND user_id IN ({marks})", [since, until or now + 1, *ids]).fetchall()
    for r in rows:
        if r['created'] >= joined[r['user_id']]:
            who.setdefault(r['node'], set()).add(r['user_id'])
    titles = {r['id']: r['title'] for r in c.execute('SELECT id, title FROM subskills')} if 'subskills' in have else {}
    ranked = sorted(((nd, len(us)) for nd, us in who.items() if nd in titles), key=lambda x: (-x[1], titles[x[0]]))
    # how many got it wrong, worded like the other numbers: under MIN only 「不到 5」 (the user, 2026-12-01)
    return [{'node': nd, 'title': titles[nd], 'learners': {'key': 'few'} if k < MIN else {'key': 'n', 'n': k}} for nd, k in ranked[:n]]


def _week_labels(now, weeks):
    end = _end(now)
    return [f'{_md(end - (weeks - i) * WEEK)}–{_md(end - (weeks - 1 - i) * WEEK - DAY)}' for i in range(weeks)]


# ---------------------------------------------------------------- 学员: 我的 → 班级

def mine(c, uid):
    """GET /api/next/class: the class this learner is in (or None), and the classes they teach."""
    r = c.execute('SELECT k.*, m.joined_at FROM class_members m JOIN classes k ON k.id=m.class_id WHERE m.user_id=? AND m.left_at IS NULL', (uid,)).fetchone()
    member = {'name': r['name'], 'teacher': _username(c, r['teacher']), 'joined': _day(r['joined_at']), 'active': bool(r['active'])} if r else None
    # ready: whether the class has MIN members (never how many fewer: with 2 or 3 the teacher could tell who joined)
    teaching = [{'id': k['id'], 'name': k['name'], 'active': bool(k['active']), 'code': k['code'], 'ready': len(_members(c, k)) >= MIN} for k in
                c.execute('SELECT * FROM classes WHERE teacher=? ORDER BY active DESC, created DESC', (uid,))]
    if member and __import__('next_service').phase1():
        member.update(member_week(c, uid) or {})  # 班级本周练 (第一期): this week, numbers up to yesterday
        member['show'] = show_state(c, uid)  # 让老师看到我练没练 (第一期)
    return {'member': member, 'teaching': teaching, 'min': MIN}, 200


def _locked(c, uid, now):
    r = c.execute('SELECT * FROM login_failures WHERE key=?', ('class:%d' % uid,)).fetchone()
    return r if r and r['until'] > now else None


def _wrong(c, uid, now):
    key = 'class:%d' % uid
    r = c.execute('SELECT * FROM login_failures WHERE key=?', (key,)).fetchone()
    if r and r['first'] > now - WINDOW:
        n = r['count'] + 1
        c.execute('UPDATE login_failures SET count=?, until=? WHERE key=?', (n, now + WINDOW if n >= TRIES else 0, key))
    else:
        c.execute('INSERT OR REPLACE INTO login_failures(key, count, first, until) VALUES(?, 1, ?, 0)', (key, now))
    c.commit()


def _by_code(c, uid, code):
    """(class row, None) or (None, (error, status)); a wrong code counts toward the pause."""
    now = time.time()
    lock = _locked(c, uid, now)
    if lock:
        return None, ({'error': '邀请码输错太多次了，请 %d 分钟后再试' % max(1, round((lock['until'] - now) / 60)), 'field': 'code'}, 429)
    code = _norm(code)
    if not re.fullmatch(r'[A-Z0-9]{4,16}', code):
        return None, ({'error': '请输入老师给你的 6 位邀请码', 'field': 'code'}, 400)
    k = c.execute('SELECT * FROM classes WHERE code=?', (code,)).fetchone()
    if not k:
        _wrong(c, uid, now)
        return None, ({'error': '没有找到这个邀请码，请核对后再输入', 'field': 'code'}, 404)
    if not k['active']:
        return None, ({'error': '这个班级已经停用，不能再加入', 'field': 'code'}, 409)
    return k, None


def find(c, uid, data):
    """POST /api/next/class/find {code}: the class's name and teacher, before joining."""
    k, err = _by_code(c, uid, data.get('code'))
    if err:
        return err
    return {'name': k['name'], 'teacher': _username(c, k['teacher']) or L('还没有指定', 'not set yet'), 'teaching': k['teacher'] == uid}, 200


def join(c, uid, data):
    """POST /api/next/class/join {code}: join of the learner's own accord; one class at a time."""
    k, err = _by_code(c, uid, data.get('code'))
    if err:
        return err
    if k['teacher'] == uid:
        return {'error': '你是这个班的老师，不用加入；在首页「我的班级」里看全班汇总', 'field': 'code'}, 409
    if __import__('teacher_service').is_teacher(c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()):
        return {'error': '老师账号不能加入班级。想以学生身份体验，请另外注册一个学生账号', 'field': 'code'}, 409
    import privacy_service as pv  # the 年龄段 first (asked in the same sheet), and under 14 a guardian's agreement
    if data.get('age'):
        got = pv.set_age(c, uid, data)
        if got[1] != 200:
            return got
    u = c.execute('SELECT age_band, guardian_ok FROM users WHERE id=?', (uid,)).fetchone()
    if not pv.info(u)['age']:
        return {'error': '加入班级前，先选一下你的年龄段', 'field': 'age', 'code': 'age'}, 409
    if pv.needs_guardian(u):
        return {'error': pv.NEED_GUARDIAN + '勾选后才能加入班级。', 'field': 'guardian', 'code': 'guardian'}, 409
    now_in = c.execute('SELECT k.id, k.name FROM class_members m JOIN classes k ON k.id=m.class_id WHERE m.user_id=? AND m.left_at IS NULL', (uid,)).fetchone()
    if now_in:
        if now_in['id'] == k['id']:
            return mine(c, uid)
        return {'error': L(f'你已经在「{now_in["name"]}」里了。一次只能在一个班级，先退出再加入新的',
                           f'You are already in “{now_in["name"]}”. You can be in one class at a time: leave it before joining another'), 'field': 'code'}, 409
    if __import__('next_service').phase1() and data.get('show') in (True, False):
        bad = _alias_error(data.get('alias'))
        if bad:
            return bad
    c.execute('INSERT INTO class_members(user_id, class_id, joined_at) VALUES(?,?,?)', (uid, k['id'], time.time()))
    c.commit()
    if __import__('next_service').phase1() and data.get('show') in (True, False):  # asked in the join sheet: 〔同意〕 or 〔先不〕
        set_show(c, uid, {'on': data['show'], 'alias': data.get('alias'), 'guardian': data.get('show_guardian')})
    return mine(c, uid)


def leave(c, uid):
    """POST /api/next/class/leave: out of the class at once; only when they joined and left is kept."""
    n = c.execute('UPDATE class_members SET left_at=? WHERE user_id=? AND left_at IS NULL', (time.time(), uid)).rowcount
    c.commit()
    if not n:
        return {'error': '你现在没有加入班级'}, 409
    return mine(c, uid)


# ---------------------------------------------------------------- 老师: 我的 → 我的班级

def teach(c, uid, cid, now=None):
    """GET /api/next/class/teach?id=: the class summary for its teacher. Only numbers for the whole class: no names, no
    ids, nothing about one learner; under MIN members, none of them."""
    k = _class(c, cid)
    if not k or k['teacher'] != uid:
        return {'error': '没有找到这个班级'}, 404
    now = now or time.time()
    out = {'id': k['id'], 'name': k['name'], 'code': k['code'], 'active': bool(k['active']), 'min': MIN, 'rule': L(TEACH_RULE, TEACH_RULE_EN)}
    members = _members(c, k)
    shown = set()
    if __import__('next_service').phase1() and k['active']:
        # 让老师看到我练没练: the ones who agreed by name, two ticks each; the rest only as how many (D2, 2026-12-08)
        shown = visible_ids(c, k, members)
        out['roster'] = roster(c, k, members, shown, now)
        # how many have it off: never a number under MIN members (with 2 or 3 the teacher could tell who joined)
        out['hidden'] = len(members) - len(shown) if len(members) >= MIN else None
        out['roster_weeks'] = {'this': bool(_pick(c, k, now)), 'last': bool(_pick(c, k, now - WEEK))}  # a 本周练 column only when one was picked
        out['week'] = _week(c, k, now, _end(now) - DAY, exclude=shown)  # 班级本周练: its number over the others only
    if not k['active'] or len(members) < MIN:
        out['ready'] = False
        return out, 200
    # up to yesterday (TEACH_RULE): the 7-day windows end where today begins
    yday = now - DAY
    weeks = _weeks(c, k['id'], yday, 4, True)
    # the numbers as count() words them: never how many did not study (the teacher knows the class's size). With some
    # shown by name, the numbers are over the rest only, and none at all under MIN of them: else the class's number
    # less the names would tell one of the rest
    rest = len(members) - len(shown)
    out.update(ready=True, members=len(members),
               active_7d=count(len(weeks[-1] - shown), rest) if rest >= MIN else None,
               weeks=[{'label': l, 'studied': count(len(w - shown), rest) if rest >= MIN else None} for l, w in zip(_week_labels(yday, 4), weeks)],
               points=_points(c, members, yday, until=_end(yday)))
    return out, 200


# ---------------------------------------------------------------- 班级本周练 (路径 × 场景 第一期: the 内测版 only)
# The teacher picks one 精选 or one grammar point for the week (Monday to Sunday, Beijing). The class's members get a row
# in 今日 (week_item, B1) and, like the teacher, numbers for the whole class only. What a member did is read from the
# records the site already keeps (next_progress, learning_events); nothing new is stored about a learner. class_week
# keeps the teacher's pick: the class, the week, what, who picked it (by, the teacher's account) and when.
# A number is shown only as count() allows (D2, 2026-12-01): never under MIN, never the number who did not (so no
# total next to it), 「全班」 when everyone did. Members and the teacher alike see them up to yesterday (D2, 2026-12-01: a
# number that moves the moment someone says 「我练完了」 tells who it was).
WEEK_KINDS = ('pack', 'node')
NODE_DONE = 5      # a grammar point is practised with this many answers on it this week (right or wrong)


def _monday(now):
    d = datetime.datetime.fromtimestamp(now, TZ).date()
    m = d - datetime.timedelta(days=d.weekday())
    return m.isoformat(), datetime.datetime(m.year, m.month, m.day, tzinfo=TZ).timestamp()


def _title(c, kind, ref):
    nx = __import__('next_service')
    if kind == 'pack':  # a text an operator took off the lists is not picked, and one taken off after leaves the week
        for _, p in nx._public_packs(c):
            if p['id'] == ref:
                return nx._titles(p)[0]
        return None
    r = c.execute('SELECT title FROM subskills WHERE id=?', (ref,)).fetchone() if ref else None
    return r['title'] if r else None


def _pick(c, k, now):
    return c.execute('SELECT * FROM class_week WHERE class_id=? AND week=?', (k['id'], _monday(now)[0])).fetchone()


def _practised(c, uids, kind, ref, since, until):
    """Which of uids practised it: a 精选 with its 理解 step done (at any time before until: read once is read), a grammar
    point with NODE_DONE answers on it from since to until."""
    if not uids:
        return set()
    marks = ','.join('?' * len(uids))
    if kind == 'pack':
        q = f"SELECT DISTINCT user_id FROM next_progress WHERE pack=? AND step='check' AND created<? AND user_id IN ({marks})"
        return {r[0] for r in c.execute(q, [ref, until, *uids])}
    q = (f'SELECT user_id FROM learning_events WHERE node=? AND created>=? AND created<? AND user_id IN ({marks}) '
         'GROUP BY user_id HAVING COUNT(*)>=?')
    return {r[0] for r in c.execute(q, [ref, since, until, *uids, NODE_DONE])}


def _studied(c, k, since, until):
    """How many members studied a step from since to until (after joining)."""
    who = set()
    for t in _tables(c):
        sql, args = _base(t, k['id'], True)
        who |= {r[0] for r in c.execute(f'SELECT DISTINCT m.user_id {sql} AND s.created>=? AND s.created<?', [*args, since, until])}
    return len(who)


def _week(c, k, now, until, uid=None, exclude=()):
    """This week's pick for a class, with the whole class's number up to until (None before there can be one: Monday,
    or picked today)."""
    row = _pick(c, k, now)
    title = _title(c, row['kind'], row['ref']) if row else None
    if not title:
        return None
    since = max(row['set_at'], _monday(now)[1])
    members = [u for u, _ in _members(c, k) if u not in exclude]
    out = {'kind': row['kind'], 'id': row['ref'], 'title': title, 'set': _day(row['set_at'])}
    if len(members) >= MIN:
        out['practised'] = count(len(_practised(c, members, row['kind'], row['ref'], since, until)), len(members)) if until > since else None
    if uid:
        out['done'] = bool(_practised(c, [uid], row['kind'], row['ref'], since, now + 1))
    return out


def _member_class(c, uid):
    return c.execute('SELECT k.* FROM class_members m JOIN classes k ON k.id=m.class_id WHERE m.user_id=? AND m.left_at IS NULL AND k.active=1', (uid,)).fetchone()


def week_item(c, uid, now=None):
    """今日's 班级本周练 row (B1, /api/next/home): {kind, id, title, done}, or None (not in a class, nothing picked, 正式版)."""
    if not uid or not __import__('next_service').phase1():
        return None
    k = _member_class(c, uid)
    w = _week(c, k, now or time.time(), 0, uid) if k and k['teacher'] != uid else None
    return {x: w[x] for x in ('kind', 'id', 'title', 'done')} if w else None


def member_week(c, uid, now=None):
    """我的 → 班级: this week for a member: the pick (with their own 已练), and how many studied this week, up to yesterday."""
    k = _member_class(c, uid)
    if not k:
        return None
    now = now or time.time()
    today, monday = _end(now) - DAY, _monday(now)[1]
    members = _members(c, k)
    out = {'week': _week(c, k, now, today, uid), 'ready': len(members) >= MIN}
    # 让老师看到我练没练 (D2, 2026-12-08): the class's numbers here, less the teacher's list, would tell about the ones who
    # have it off. So they show only when that tells nothing: none have it off, or MIN or more do (the teacher's page shows
    # those as a number of its own). With 1 to MIN-1 off, the class line is held back, without saying why.
    shown = visible_ids(c, k, members)
    off = len(members) - len(shown)
    # nobody on the teacher's list: nothing to take away, the numbers are the teacher's own (masked the same way)
    if out['ready'] and off and shown and not _rest_plain(c, k, members, shown, now, today, monday):
        out['paused'] = True
        if out['week']:
            out['week'].pop('practised', None)
        return out
    if out['ready']:
        out['studied'] = count(_studied(c, k, monday, today), len(members)) if today > monday else None
    return out


def _rest_plain(c, k, members, shown, now, today, monday):
    """Whether the class's numbers on a member's page tell nothing about the ones with it off, once the teacher's list
    is taken away from them: that group's own numbers (this week's studying, 本周练) would be shown as they are on the
    teacher's page — MIN or more of them, each number a plain one or 「全班」, never 「不到 5」 or 「大部分」 (which the
    teacher's page uses to hide a small number, and the class's number less the list would give it exactly)."""
    rest = [u for u, _ in members if u not in shown]
    if len(rest) < MIN:
        return False
    if today > monday:
        n = len(_studied_set(c, k, monday, today) - shown)
        if count(n, len(rest))['key'] not in ('n', 'all'):
            return False
    row = _pick(c, k, now)
    if row and _title(c, row['kind'], row['ref']):
        since = max(row['set_at'], monday)
        if today > since:
            n = len(_practised(c, rest, row['kind'], row['ref'], since, today))
            if count(n, len(rest))['key'] not in ('n', 'all'):
                return False
    return True


def picks(c, uid, cid, q=''):
    """GET /api/next/class/picks?id=&q=: what a teacher can pick: 精选 (title has q) and grammar points (title has q)."""
    k = _class(c, cid)
    if not k or k['teacher'] != uid:
        return {'error': '没有找到这个班级'}, 404
    nx, q = __import__('next_service'), (q or '').strip().lower()[:40]
    order = {'A2': 0, 'B1': 1, 'B2': 2, 'C1': 3}
    packs = []
    for _, p in nx._public_packs(c):
        if nx.featured(p):
            t, t_en = nx._titles(p)
            if not q or q in (t or '').lower() or q in (t_en or '').lower():
                packs.append({'id': p['id'], 'title': t, 'title_en': t_en, 'level': nx.cefr(p)})
    packs.sort(key=lambda x: (order.get(x['level'], 9), x['title']))
    nodes = [{'id': r['id'], 'title': r['title']} for r in c.execute('SELECT id, title FROM subskills ORDER BY rowid')
             if not q or q in (r['title'] or '').lower()]
    return {'packs': packs[:60], 'nodes': nodes[:60]}, 200


def set_week(c, uid, data, now=None):
    """POST /api/next/class/week {id, kind, ref} picks this week's; {id, clear: true} takes it away."""
    k = _class(c, data.get('id'))
    if not k or k['teacher'] != uid:
        return {'error': '没有找到这个班级'}, 404
    if not k['active']:
        return {'error': '这个班级已经停用'}, 400
    now = now or time.time()
    wk = _monday(now)[0]
    if data.get('clear'):
        c.execute('DELETE FROM class_week WHERE class_id=? AND week=?', (k['id'], wk))
        c.commit()
        return {'ok': True, 'week': None}, 200
    kind, ref = data.get('kind'), str(data.get('ref') or '')[:80]
    if kind not in WEEK_KINDS or not _title(c, kind, ref) or (kind == 'pack' and not __import__('next_service').featured({'id': ref})):
        return {'error': '请从列表里挑一篇精选或一个语法点'}, 400
    c.execute('INSERT INTO class_week(class_id, week, kind, ref, by, set_at) VALUES(?,?,?,?,?,?) ON CONFLICT(class_id, week) '
              'DO UPDATE SET kind=excluded.kind, ref=excluded.ref, by=excluded.by, set_at=excluded.set_at', (k['id'], wk, kind, ref, uid, now))
    c.commit()
    return {'ok': True, 'week': _week(c, k, now, _end(now) - DAY)}, 200


# ---------------------------------------------------------------- 让老师看到我练没练 (第一期: the 内测版 only)
# The user, 2026-12-08: asked once when joining (〔同意〕〔先不〕, neither chosen beforehand), joining either way; turned on
# or off any time in 我的 → 班级. The teacher sees, for those who agreed, the name they chose and two ticks a week (this
# week and last): studied a step, practised 本周练. Not what, not scores, not how long. Under 14, a guardian also agrees
# (show_guardian) before anything is shown. The ticks are read from the records already kept; stored are only the name
# and when they agreed or turned it off. A member who leaves is out at once (left_at).
ALIAS_MAX = 20


def _alias_error(alias):
    if alias is None:
        return None
    a = str(alias).strip()
    if len(a) > ALIAS_MAX or any(ord(ch) < 32 for ch in a):
        return {'error': f'称呼最多 {ALIAS_MAX} 个字', 'field': 'alias'}, 400
    return None


def _membership(c, uid):
    return c.execute('SELECT m.*, k.active, u.username, u.age_band, u.guardian_ok FROM class_members m JOIN classes k ON k.id=m.class_id JOIN users u ON u.id=m.user_id '
                     'WHERE m.user_id=? AND m.left_at IS NULL', (uid,)).fetchone()


def _shown(r):
    """A membership row (with age_band) that the teacher may see: agreed, a 年龄段 on record (no band: shown to nobody
    until it is chosen), and under 14 a guardian too."""
    if not r['show_ok'] or not r['age_band']:
        return False
    if r['age_band'] != 'u14':
        return True
    # under 14: the guardian's tick for this, given since the account's present guardian agreement (a band changed away
    # and back clears that agreement, privacy_service.set_age; an older tick does not carry over)
    g = r['guardian_ok'] if 'guardian_ok' in r.keys() else None
    return bool(r['show_guardian'] and g and r['show_guardian'] >= g)


def show_state(c, uid):
    """我的 → 班级: the learner's own setting. asked: answered once (agreed or 先不), so the question is not shown again."""
    r = _membership(c, uid)
    if not r:
        return None
    return {'on': bool(r['show_ok']), 'shown': _shown(r), 'asked': bool(r['show_ok'] or r['show_off']),
            'alias': r['alias'] or r['username'], 'under14': r['age_band'] == 'u14', 'guardian': bool(r['show_guardian']),
            'no_age': not r['age_band'], 'active': bool(r['active'])}


def set_show(c, uid, data, now=None):
    """POST /api/next/class/show {on?, alias?, guardian?}: turn it on or off, the name the teacher sees, and under 14 the
    guardian's agreement to it. Off clears the guardian's too (asked again when turned on)."""
    r = _membership(c, uid)
    if not r:
        return {'error': '你现在没有加入班级'}, 409
    bad = _alias_error(data.get('alias'))
    if bad:
        return bad
    now = now or time.time()
    if data.get('alias') is not None:
        a = str(data['alias']).strip()
        c.execute('UPDATE class_members SET alias=? WHERE id=?', (a if a and a != r['username'] else None, r['id']))
    if data.get('on') is True:
        c.execute('UPDATE class_members SET show_ok=COALESCE(show_ok, ?) WHERE id=?', (now, r['id']))
        if r['age_band'] == 'u14' and data.get('guardian') is True:
            c.execute('UPDATE class_members SET show_guardian=COALESCE(show_guardian, ?) WHERE id=?', (now, r['id']))
        elif data.get('guardian') is False:  # the guardian unticked it: not shown from now on
            c.execute('UPDATE class_members SET show_guardian=NULL WHERE id=?', (r['id'],))
    elif data.get('on') is False:
        c.execute('UPDATE class_members SET show_ok=NULL, show_guardian=NULL, show_off=? WHERE id=?', (now, r['id']))
    c.commit()
    return {'ok': True, 'show': show_state(c, uid)}, 200


def visible_ids(c, k, members):
    """The members the teacher sees by name: agreed (and under 14, a guardian too), still in the class."""
    ids = {u for u, _ in members}
    rows = c.execute('SELECT m.user_id, m.show_ok, m.show_guardian, u.age_band, u.guardian_ok FROM class_members m JOIN users u ON u.id=m.user_id '
                     'WHERE m.class_id=? AND m.left_at IS NULL AND m.show_ok IS NOT NULL', (k['id'],))
    return {r['user_id'] for r in rows if r['user_id'] in ids and _shown(r)}


def _studied_set(c, k, since, until):
    who = set()
    for t in _tables(c):
        sql, args = _base(t, k['id'], True)
        who |= {r[0] for r in c.execute(f'SELECT DISTINCT m.user_id {sql} AND s.created>=? AND s.created<?', [*args, since, until])}
    return who


def roster(c, k, members, shown, now):
    """The teacher's list: for each member shown, the name and, this week (to yesterday) and last week, whether they
    studied a step and practised 本周练 (None: no 本周练 that week, or nothing to count yet)."""
    if not shown:
        return []
    today, mon = _end(now) - DAY, _monday(now)[1]
    last = mon - WEEK

    def practised(at, since, until):
        row = _pick(c, k, at)
        if not row or not _title(c, row['kind'], row['ref']):
            return None
        start = max(row['set_at'], since)
        return _practised(c, list(shown), row['kind'], row['ref'], start, until) if until > start else None

    this_st = _studied_set(c, k, mon, today) if today > mon else None
    last_st = _studied_set(c, k, last, mon)
    this_pr, last_pr = practised(now, mon, today), practised(now - WEEK, last, mon)
    names = {r[0]: r[1] for r in c.execute('SELECT m.user_id, COALESCE(m.alias, u.username) FROM class_members m JOIN users u ON u.id=m.user_id '
                                           'WHERE m.class_id=? AND m.left_at IS NULL', (k['id'],))}
    rows = [{'name': names.get(u, ''),
             'this': {'studied': None if this_st is None else u in this_st, 'practised': None if this_pr is None else u in this_pr},
             'last': {'studied': u in last_st, 'practised': None if last_pr is None else u in last_pr}} for u in shown]
    return sorted(rows, key=lambda r: r['name'])


# ---------------------------------------------------------------- 运营后台 (flow_admin.py: 管理员 only)

def console_list(c, now=None):
    """GET /classes: every class with its members now, how many studied in the last 7 days, its 试用人数 and 试用人次."""
    now = now or time.time()
    trial = _trial(c)
    items = []
    for k in c.execute('SELECT * FROM classes ORDER BY active DESC, created DESC').fetchall():
        members = _members(c, k)
        items.append({'id': k['id'], 'name': k['name'], 'code': k['code'], 'active': bool(k['active']),
                      'teacher': {'id': k['teacher'], 'username': _username(c, k['teacher'])} if k['teacher'] else None,
                      'members': len(members), 'ready': len(members) >= MIN,
                      'active_7d': len(_weeks(c, k['id'], now, 1, True)[0]),
                      'trial_people': sum(1 for (_, cid) in trial if cid == k['id']),
                      'trial_days': sum(len(d) for (_, cid), d in trial.items() if cid == k['id']),
                      # accounts its invite made in 24 hours and the cap (auth_service.class_signups): a code passed round shows here
                      **dict(zip(('invited_24h', 'invite_cap'), __import__('auth_service').class_signups(c, k['id'], now))),
                      'created': _day(k['created']), 'by': k['by']})
    people, days = _totals(trial)
    return {'items': items, 'trial_people': people, 'trial_days': days, 'members': sum(x['members'] for x in items),
            'rule_people': RULE_PEOPLE, 'rule_days': RULE_DAYS, 'study_rule': STUDY_RULE, 'min': MIN}


def console_detail(c, cid, now=None):
    """GET /class?id=: one class for an operator: who teaches it, its code, and 8 weeks of 在学, new 试用人数 and 试用人次."""
    k = _class(c, cid)
    if not k:
        return None
    now = now or time.time()
    weeks = _weeks(c, k['id'], now, 8, False)
    trial = [d for (_, cl), d in _trial(c, k['id']).items() if cl == k['id']]
    today = datetime.datetime.fromtimestamp(now, TZ).date()
    slot = lambda d: 7 - (today - d).days // 7  # the same 8 weeks as _weeks: 7 = today and the 6 days before
    new, visits = [0] * 8, [0] * 8
    for days in trial:
        if 0 <= slot(min(days)) <= 7:
            new[slot(min(days))] += 1
        for d in days:
            if 0 <= slot(d) <= 7:
                visits[slot(d)] += 1
    joined = c.execute('SELECT COUNT(DISTINCT user_id) FROM class_members WHERE class_id=?', (k['id'],)).fetchone()[0]
    left = c.execute('SELECT COUNT(DISTINCT user_id) FROM class_members WHERE class_id=? AND left_at IS NOT NULL AND user_id NOT IN '
                     '(SELECT user_id FROM class_members WHERE class_id=? AND left_at IS NULL)', (k['id'], k['id'])).fetchone()[0]
    tag = f'% #c{k["id"]}'
    log = [dict(r) for r in c.execute('SELECT created, email, action, detail FROM flow_admin_log WHERE target LIKE ? OR target LIKE ? ORDER BY id DESC LIMIT 30',
                                      (tag, tag + ' ·%'))] if c.execute("SELECT 1 FROM sqlite_master WHERE name='flow_admin_log'").fetchone() else []
    return {'id': k['id'], 'name': k['name'], 'code': k['code'], 'active': bool(k['active']),
            'teacher': {'id': k['teacher'], 'username': _username(c, k['teacher'])} if k['teacher'] else None,
            'created': _day(k['created']), 'by': k['by'], 'members': len(_members(c, k)), 'joined': joined or 0, 'left': left or 0,
            'trial_people': len(trial), 'trial_days': sum(len(d) for d in trial), 'min': MIN,
            'rule_people': RULE_PEOPLE, 'rule_days': RULE_DAYS, 'study_rule': STUDY_RULE,
            'weeks': [{'label': l, 'studied': len(w), 'new_people': n, 'days': v} for l, w, n, v in zip(_week_labels(now, 8), weeks, new, visits)], 'log': log}


def _teacher(c, name):
    name = str(name or '').strip()
    if not name:
        return None, ({'error': '请填老师的语流账号（用户名）', 'field': 'teacher'}, 400)
    r = c.execute('SELECT id, username, COALESCE(disabled,0) disabled FROM users WHERE username=? COLLATE NOCASE', (name[:60],)).fetchone()
    if not r:
        return None, ({'error': L(f'没有叫「{name[:30]}」的语流账号。请老师先在语流注册，再把用户名填在这里',
                                 f'No Flow account is called “{name[:30]}”. The teacher signs up for Flow first; then enter the username here'),
                       'field': 'teacher'}, 404)
    if r['disabled']:
        return None, ({'error': '这个账号已停用，不能当老师', 'field': 'teacher'}, 409)
    return r, None


def _name(v):
    v = re.sub(r'\s+', ' ', str(v or '')).strip()
    if not 2 <= len(v) <= 30:
        return None, ({'error': '班级名写 2–30 个字', 'field': 'name'}, 400)
    return v, None


def create(c, data, by):
    """POST /class/create {name, teacher}: (body, status, log target)."""
    name, err = _name(data.get('name'))
    if err:
        return (*err, '')
    t, err = _teacher(c, data.get('teacher'))
    if err:
        return (*err, '')
    now = time.time()
    cid = c.execute('INSERT INTO classes(name, code, teacher, by, created, updated) VALUES(?,?,?,?,?,?)',
                    (name, new_code(c), t['id'], by, now, now)).lastrowid
    c.commit()
    k = _class(c, cid)
    return {'ok': True, 'id': cid, 'code': k['code']}, 200, f"{target(k)} · 老师 {t['username']} #{t['id']}"


def change(c, data):
    """POST /class/rename {id, name} · /class/teacher {id, teacher} · /class/code {id} · /class/active {id, active}:
    the path's last part says which. (body, status, log target, detail)."""
    k = _class(c, data.get('id'))
    if not k:
        return {'error': '没有找到这个班级'}, 404, '', ''
    what, now = data.get('_what'), time.time()
    if what == 'rename':
        name, err = _name(data.get('name'))
        if err:
            return (*err, '', '')
        c.execute('UPDATE classes SET name=?, updated=? WHERE id=?', (name, now, k['id']))
        detail = f"{k['name']} → {name}"
    elif what == 'teacher':
        t, err = _teacher(c, data.get('teacher'))
        if err:
            return (*err, '', '')
        c.execute('UPDATE classes SET teacher=?, updated=? WHERE id=?', (t['id'], now, k['id']))
        c.commit()
        return {'ok': True}, 200, f"{target(k)} · 老师 {t['username']} #{t['id']}", f"原来的老师：{_username(c, k['teacher']) or '没有'}"
    elif what == 'code':
        c.execute('UPDATE classes SET code=?, updated=? WHERE id=?', (new_code(c), now, k['id']))
        detail = '旧邀请码作废'
    elif what == 'active':
        on = bool(data.get('active'))
        c.execute('UPDATE classes SET active=?, updated=? WHERE id=?', (int(on), now, k['id']))
        detail = '重新启用' if on else '停用（不能再加入，老师看不到汇总；已在班里的人不受影响，可以随时退出）'
    else:
        return {'error': '接口不存在'}, 404, '', ''
    c.commit()
    return {'ok': True, 'code': _class(c, k['id'])['code']}, 200, target(_class(c, k['id'])), detail


SURVEY_AFTER = 21 * DAY  # the trial survey is offered on 今日 three weeks after joining (survey_service.TRIAL)


def survey_due(c, uid, now=None):
    """Whether 今日 offers the anonymous trial survey: in a class now, joined at least three weeks ago. Whether it was
    answered or closed is kept on the phone only, so nothing links an account to an answer."""
    r = c.execute('SELECT m.joined_at FROM class_members m JOIN classes k ON k.id=m.class_id WHERE m.user_id=? AND m.left_at IS NULL AND k.active=1',
                  (uid,)).fetchone()
    return bool(r) and (now or time.time()) - r['joined_at'] >= SURVEY_AFTER


def membership(c, uid):
    """For the console's learner drawer: the class they are in now, and the classes they teach."""
    r = c.execute('SELECT k.id, k.name, m.joined_at FROM class_members m JOIN classes k ON k.id=m.class_id WHERE m.user_id=? AND m.left_at IS NULL', (uid,)).fetchone()
    return {'member': {'id': r['id'], 'name': r['name'], 'joined': _day(r['joined_at'])} if r else None,
            'teaching': [{'id': k['id'], 'name': k['name']} for k in c.execute('SELECT id, name FROM classes WHERE teacher=?', (uid,))]}


def classes_csv(c, now=None):
    """试用人数 and 试用人次 for 春萌结项: one row a class and a total, with both rules on top."""
    import csv, io
    out = console_list(c, now)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([RULE_PEOPLE])
    w.writerow([RULE_DAYS])
    w.writerow(['班级', '老师', '创建日期', '现在人数', '近 7 天在学', '试用人数', '试用人次', '状态'])
    for x in out['items']:
        w.writerow([x['name'], (x['teacher'] or {}).get('username', ''), x['created'], x['members'], x['active_7d'], x['trial_people'], x['trial_days'],
                    '使用中' if x['active'] else '已停用'])
    w.writerow(['合计（同一人、同一人同一天只算一次）', '', '', out['members'], '', out['trial_people'], out['trial_days'], ''])
    return ('﻿' + buf.getvalue()).encode('utf-8')


def export_rows(c, uid):
    """For 导出我的数据: the classes the account was in (with when it joined and left) and the ones it teaches."""
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'class_members' not in have:
        return {}
    out = {}
    rows = c.execute('SELECT k.name, m.joined_at, m.left_at FROM class_members m JOIN classes k ON k.id=m.class_id WHERE m.user_id=? ORDER BY m.joined_at', (uid,)).fetchall()
    if rows:
        out['班级'] = [{'班级': r['name'], '加入': _day(r['joined_at']), '退出': _day(r['left_at']) or '还在班里'} for r in rows]
    teach_rows = c.execute('SELECT name FROM classes WHERE teacher=?', (uid,)).fetchall()
    if teach_rows:
        out['我当老师的班级'] = [r['name'] for r in teach_rows]
    return out
