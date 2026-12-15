"""复听: a text learned a few days ago, heard again without the words, then rated by how much was understood.

A text comes back 3 days after it was studied (its first step of 读, 理解 or 用出来). A listen where most or almost
all was understood is the last one: the text is known. A listen where half or less was understood brings it back after
3 days, until it is understood. Texts studied more than 60 days ago (counting the last listen) are left alone.

One text a day, in 今日 (skills_service.daily_path): the one that became due most recently, so a text is heard again
while it is still remembered. When more than 7 wait, only those studied or heard in the last 2 weeks are offered; the
others come back if the queue gets shorter, until the 60 days are up.
Until r27 a text came back three times (3, 7 and 21 days) and the longest-waiting one came first. With one listen a day
and about one new text a day, that queue only grew: by week 5–9 learners had 21–62 texts waiting and the one offered
was 16–40 days old. Simulated with the same answers (很少/一半 25%, 大部分 50%, 几乎都懂 25%), one text studied and one
heard a day for 9 weeks: the old rule leaves 42 waiting, offers texts studied 26 days before, and re-hears 70% of them;
this rule leaves 4 waiting, offers texts studied 3 days before, and re-hears 88%.

The listen page (#/m/<id>/listen/again) starts with the text hidden, asks how much was understood, then shows the
text for the sentences that were missed.
A listen counts as a study day for 每周目标 (next_service.habit) and in the weekly report (skills_service.report).

听过 (路径 × 场景, 第一期 1d), further down: what 随身听 played to a learner, one row for one word or one text in one
lesson on one day (how many times, how many seconds). It is kept apart from learning: nothing there makes a study day
(progress_service.DAY_TABLES), moves a review or ticks a step of today's plan; a text counts once the learner says how
much of it was understood (above), 单词 count at the desk. The page sends a lesson's running totals, as often as it
likes and later from the offline queue: the larger figure stands, so a report sent twice adds nothing. Kept HEARD_DAYS
(heard_prune), cleared by the learner at any time (heard_clear), in 导出我的数据 and gone with the account (account_data covers every table with user_id).
"""
import datetime
import hashlib
import json
import re
import time

from ai_quota import JOB_KEEP_DAYS

STEPS = (3,)        # days to the next listen after 0 good listens; one good listen and the text is known
AGAIN = 3           # days to the next listen after one where half or less was understood
LOOKBACK = 60       # days: texts studied longer ago are not brought back
LABELS = ('很少', '一半左右', '大部分', '几乎都懂')  # understood: 0..3; 2 and 3 are good listens
SAME_VISIT = 600    # seconds: a second rating of the same text this soon replaces the first
QUEUE_MAX = 7       # more texts than this waiting: only the recent ones are offered
RECENT = 14         # days: "recent" = studied or last heard this long ago at most


def schema(c):
    c.execute('CREATE TABLE IF NOT EXISTS next_relisten(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), '
              'pack TEXT NOT NULL, understood INTEGER NOT NULL, created REAL NOT NULL)')
    c.execute('CREATE INDEX IF NOT EXISTS next_relisten_user ON next_relisten(user_id, pack, created)')
    c.execute('CREATE TABLE IF NOT EXISTS next_heard(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), '
              'day TEXT NOT NULL, lesson TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL, word TEXT, '
              'count INTEGER NOT NULL, seconds INTEGER NOT NULL, created REAL NOT NULL)')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS next_heard_once ON next_heard(user_id, day, lesson, kind, ref)')
    c.execute('CREATE INDEX IF NOT EXISTS next_heard_when ON next_heard(created)')


def next_time(first, listens):
    """When this text should be heard again (None: known, no more), from when it was first studied and its listens
    [(understood, created)] in order; and how many good listens it has had."""
    good, last, missed = 0, first, False
    for understood, created in listens:
        last, missed = created, understood < 2
        if not missed:
            good += 1
    if good >= len(STEPS):
        return None, good
    return last + (AGAIN if missed else STEPS[good]) * 86400, good


def _studied(c, uid):
    """{pack: when it was first studied}: the texts read, checked or used, with any step."""
    return {r[0]: r[1] for r in c.execute("SELECT pack, MIN(created) FROM next_progress WHERE user_id=? AND step IN ('read','check','output') GROUP BY pack", (uid,))}


def _listens(c, uid, pack=None):
    out = {}
    q = 'SELECT pack, understood, created FROM next_relisten WHERE user_id=?' + (' AND pack=?' if pack else '') + ' ORDER BY created, id'
    for p, u, t in c.execute(q, (uid, pack) if pack else (uid,)):
        out.setdefault(p, []).append((u, t))
    return out


def due(c, uid, now=None, exclude=()):
    """The texts waiting to be heard again, the one due most recently first: [{'pack', 'first', 'last', 'due', 'times', 'good'}].
    With more than QUEUE_MAX waiting, only those studied or heard in the last RECENT days."""
    import next_service as nx
    now = now or time.time()
    listens = _listens(c, uid)
    out = []
    for pack, first in _studied(c, uid).items():
        ls = listens.get(pack, [])
        last = max([first] + [t for _, t in ls])
        if pack in exclude or last < now - LOOKBACK * 86400:
            continue
        when, good = next_time(first, ls)
        if when is not None and when <= now and nx._pack_row(c, uid, pack):
            out.append({'pack': pack, 'first': first, 'last': last, 'due': when, 'times': len(ls), 'good': good})
    if len(out) > QUEUE_MAX:
        out = [x for x in out if x['last'] >= now - RECENT * 86400]
    return sorted(out, key=lambda x: (-x['due'], -x['first']))


def today(c, uid, start):
    """This day's listens, latest last: [{'pack', 'understood', 'created'}]."""
    return [dict(r) for r in c.execute('SELECT pack, understood, created FROM next_relisten WHERE user_id=? AND created>=? ORDER BY created, id', (uid, start))]


def record(c, uid, data, now=None):
    """POST /api/next/relisten {pack, understood 0–3, operation_id?}: one listen, and when the text comes back."""
    import next_service as nx
    now = now or time.time()
    pack, understood = str(data.get('pack', ''))[:120], data.get('understood')
    if type(understood) is not int or not 0 <= understood <= 3:
        return {'error': '听懂了多少？选一项就好'}, 400
    op = data.get('operation_id')
    if 'operation_id' in data:
        from vocab_service import _valid_review_id
        if not _valid_review_id(op):
            return {'error': '保存标识不正确'}, 400
        # A slash cannot occur in a card operation ID. Keep neither the client ID nor the pack in the receipt.
        key = 'relisten/' + hashlib.sha256(f'{uid}:{op}'.encode()).hexdigest()
        fingerprint = hashlib.sha256(json.dumps([uid, op, pack, understood]).encode()).hexdigest()
    if not nx._pack_row(c, uid, pack):
        return {'error': '材料不存在'}, 404
    with c:
        if not c.in_transaction:
            c.execute('BEGIN IMMEDIATE')
        replay = c.execute('SELECT fingerprint FROM next_review_operations WHERE user_id=? AND operation_id=?',
                           (uid, key)).fetchone() if op else None
        if replay and replay[0] != fingerprint:
            return {'error': '保存标识已用于其他内容'}, 409
        if not replay:
            again = c.execute('SELECT id FROM next_relisten WHERE user_id=? AND pack=? AND created>? ORDER BY created DESC LIMIT 1',
                              (uid, pack, now - SAME_VISIT)).fetchone()
            if again:  # a new choice on the same visit replaces the previous one
                c.execute('UPDATE next_relisten SET understood=? WHERE id=?', (understood, again[0]))
            else:
                c.execute('INSERT INTO next_relisten(user_id, pack, understood, created) VALUES(?,?,?,?)', (uid, pack, understood, now))
            if op:
                c.execute('INSERT INTO next_review_operations(user_id,operation_id,fingerprint) VALUES(?,?,?)',
                          (uid, key, fingerprint))
    first = _studied(c, uid).get(pack, now)
    listens = _listens(c, uid, pack).get(pack, [])
    when, good = next_time(first, listens)
    if replay and listens:  # a later correction may already have superseded this answer
        understood = listens[-1][0]
    return {'ok': True, 'label': LABELS[understood], 'known': when is None, 'good': good,
            'next_days': None if when is None else max(1, round((when - now) / 86400))}, 200


def week(c, uid, since):
    """For the weekly report: how many listens since then, and how much was understood on average (0–3)."""
    rows = [r[0] for r in c.execute('SELECT understood FROM next_relisten WHERE user_id=? AND created>?', (uid, since))]
    avg = sum(rows) / len(rows) if rows else None
    return {'count': len(rows), 'avg': None if avg is None else round(avg, 2), 'label': None if avg is None else LABELS[min(3, round(avg))]}


# ---------- 听过 ----------

HEARD_DAYS = JOB_KEEP_DAYS  # as long as 练习记录
LATE_DAYS = 7       # a report from the offline queue may be this old; older or in the future: counted as now. The one
                    # window for 补交: word reviews (vocab_service._apply_rating) and the listening step (next_service) use it too
AHEAD = 300         # seconds a phone's clock may run ahead
ITEMS_MAX = 100     # words and texts in one report (20 分钟 holds 24 words and a few texts)
PLAYED_MAX = 500    # stretches in one report (a page merges them as it goes; skipping about makes a few dozen)
COUNT_MAX = 100
SECONDS_MAX = 3600
LESSON = re.compile(r'[A-Za-z0-9_-]{8,64}\Z')
CN = datetime.timezone(datetime.timedelta(hours=8))


def _cn_day(t):
    return datetime.datetime.fromtimestamp(t, CN).date().isoformat()


def _midnight(now):
    return datetime.datetime.fromtimestamp(now, CN).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _whole(v, top):
    return min(v, top) if type(v) is int and v >= 0 else None


def heard_record(c, uid, data, now=None):
    """POST /api/next/listen/heard {lesson, at?, played: [[start, end], ...]}: the stretches of the lesson's file played
    since it began, which listen_mix.heard turns into the items below (404: no such lesson of this learner's, kept
    listen_mix.LESSON_DAYS). Or {lesson, at?, items: [{kind: 'words', card, count, seconds} | {kind: 'listen', pack,
    count, seconds} | {kind: 'own', count, seconds}]}. at is when it was played (epoch seconds), for a report sent
    late. A card or a text that is gone by now (deleted, or not this learner's) is left out; the rest are kept. 'own':
    an article the learner imported; only how long, never which one, so nothing of it stays once it is deleted."""
    import next_service as nx
    now = now or time.time()
    lesson, items, at = data.get('lesson'), data.get('items'), data.get('at')
    played = data.get('played')
    if not isinstance(lesson, str) or not LESSON.match(lesson):
        return {'error': '记录格式不正确'}, 400
    if 'played' in data:
        if not isinstance(played, list) or not 0 < len(played) <= PLAYED_MAX:
            return {'error': '记录格式不正确'}, 400
        items = __import__('listen_mix').heard(c, uid, lesson, played)
        if items is None:
            return {'error': '没有这节课'}, 404
    elif not isinstance(items, list) or not items:
        return {'error': '记录格式不正确'}, 400
    if len(items) > ITEMS_MAX:
        return {'error': '记录格式不正确'}, 400
    when = at if type(at) in (int, float) and now - LATE_DAYS * 86400 <= at <= now + AHEAD else now
    when = min(when, now)
    day, rows, theirs = _cn_day(when), [], [0, 0]
    for it in items:
        if not isinstance(it, dict):
            return {'error': '记录格式不正确'}, 400
        kind, count, seconds = it.get('kind'), _whole(it.get('count'), COUNT_MAX), _whole(it.get('seconds'), SECONDS_MAX)
        if kind not in ('words', 'listen', 'own') or count is None or seconds is None:
            return {'error': '记录格式不正确'}, 400
        if not count and not seconds:
            continue
        if kind == 'own':
            theirs = [min(theirs[0] + count, COUNT_MAX), min(theirs[1] + seconds, SECONDS_MAX)]
        elif kind == 'words':
            card = it.get('card')
            if type(card) is not int or not 0 < card < 2 ** 62:
                return {'error': '记录格式不正确'}, 400
            own = c.execute('SELECT text FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone()
            if own:
                rows.append((kind, str(card), own[0], count, seconds))
        else:
            pack = it.get('pack')
            if not isinstance(pack, str) or not 0 < len(pack) <= 120:
                return {'error': '记录格式不正确'}, 400
            if nx._pack_row(c, uid, pack):
                rows.append((kind, pack, None, count, seconds))
    if any(theirs):
        rows.append(('own', 'own', None, *theirs))
    for kind, ref, word, count, seconds in rows:
        c.execute('INSERT INTO next_heard(user_id, day, lesson, kind, ref, word, count, seconds, created) VALUES(?,?,?,?,?,?,?,?,?) '
                  'ON CONFLICT(user_id, day, lesson, kind, ref) DO UPDATE SET count=MAX(count, excluded.count), '
                  'seconds=MAX(seconds, excluded.seconds), created=MAX(created, excluded.created)',
                  (uid, day, lesson, kind, ref, word, count, seconds, when))
    c.commit()
    return {'ok': True, 'kept': len(rows), 'today': heard_today(c, uid, now)}, 200


def heard_today(c, uid, now=None):
    """Today's listening (China time): {'seconds', 'cards': [card ids], 'packs': [text ids]}, each in the order first
    heard."""
    start = _midnight(now or time.time())
    out = {'seconds': 0, 'cards': [], 'packs': []}
    for kind, ref, seconds in c.execute('SELECT kind, ref, seconds FROM next_heard WHERE user_id=? AND day=? ORDER BY id', (uid, _cn_day(start))):
        out['seconds'] += seconds
        if kind not in ('words', 'listen'):  # 'own': their own article, the time counts and nothing names it; 'recall': an answer, not listening
            continue
        key, value = ('cards', int(ref)) if kind == 'words' else ('packs', ref)
        if value not in out[key]:
            out[key].append(value)
    return out


def heard_cards(c, uid, since):
    """{card id: when it was last heard} since then, for the lesson's rotation (a word heard lately and not reviewed
    since goes behind the others)."""
    return {int(r[0]): r[1] for r in c.execute("SELECT ref, MAX(created) FROM next_heard WHERE user_id=? AND kind='words' AND created>=? GROUP BY ref", (uid, since))}


RECALLED = "node LIKE 'u:heard:%'"  # 回想小测's answers as evidence, each word right or not (listen_words.recall_answer)


def heard_any(c, uid):
    """Whether heard_clear would delete anything: what 练习记录 goes by to offer 清空随身听记录."""
    return any(c.execute(f'SELECT 1 FROM {t} LIMIT 1', (uid,)).fetchone() for t in (
        'next_heard WHERE user_id=?', 'next_listen_texts WHERE user_id=?', f'learning_events WHERE user_id=? AND {RECALLED}'))


def heard_clear(c, uid, data=None):
    """POST /api/next/listen/heard/clear: 清空随身听记录, all of this learner's (and the scripts written for them,
    listen_texts.clear). Returns how many 听过 rows went."""
    __import__('progress_service').keep_weeks(c, uid)  # 已达成 N 周 does not go down with them
    n = c.execute('DELETE FROM next_heard WHERE user_id=?', (uid,)).rowcount
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='next_meets'").fetchone():  # 单词一根线: the texts' notes
        c.execute('DELETE FROM next_meets WHERE user_id=? AND lesson IS NOT NULL', (uid,))
    __import__('listen_texts').clear(c, uid)  # 为你写的听力: the scripts, their lessons and audio go too
    c.execute(f'DELETE FROM learning_events WHERE user_id=? AND {RECALLED}', (uid,))  # next_heard's rows of 回想小测 have gone above
    c.commit()
    return {'ok': True, 'removed': n}, 200


def heard_prune(c, now=None):
    """Once a day (ai_routes.tick): rows older than HEARD_DAYS go, and 回想小测's answers kept as evidence with them
    (item_ledger stays: a word asked then is no new question). Returns how many 听过 rows went."""
    cutoff = (now or time.time()) - HEARD_DAYS * 86400
    __import__('progress_service').keep_weeks_before(c, 'next_heard', cutoff, now)  # 已达成 N 周 does not go down with them
    n = c.execute('DELETE FROM next_heard WHERE created<?', (cutoff,)).rowcount
    c.execute(f'DELETE FROM learning_events WHERE created<? AND {RECALLED}', (cutoff,))
    c.commit()
    return n
