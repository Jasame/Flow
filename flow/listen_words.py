"""随身听 (按场景学, phase 1): which words a lesson plays and in what order (b2-words.md in the design notes).

plan(c, uid, minutes) only reads: it adds no card and changes no schedule, plan or log. Today's new words are the ones
already created (opening 今日 creates them); the review queue's own functions are not used because they write.

A lesson is a list of segments in playing order. Every word is met three times: in full in its group of four, again in
that group's quick round (same order, so the first word waited longest), and in the last round of all the words.
20 minutes are two such rounds of different words."""
import datetime
import hashlib
import random
import re
import sqlite3
import time

import fsrs
import next_service as nx
import vocab_service as vs

LENGTHS = (10, 20)
ROUND = 12          # words of one 10-minute round
GROUP = 4
RECENT_WRONG_DAYS = 3
HEARD_DAYS = 2
PAUSE, PAUSE_NEW = 3, 2     # seconds to recall before the Chinese; a new word cannot be recalled yet
ZH_LENGTH = 15              # characters of Chinese said for a word, cut between two senses only
ZH_MOST = 30                # a longer single "sense" is an explanation, not a meaning to recall
EXAMPLE_CHARS = 110         # about 8 seconds of narration

BRACKETS = re.compile(r'（[^（）]*）|\([^()]*\)|【[^【】]*】|\[[^\[\]]*\]|<[^<>]*>|〈[^〈〉]*〉|〔[^〔〕]*〕')
POS = re.compile(r'(?<![A-Za-z])(?:[a-z]{1,6}\.\s*(?:&\s*)?)+')
HAN = re.compile(r'[㐀-鿿]')


def spoken_zh(meaning):
    """The Chinese a voice says for a card: the first part of the meaning that still has Chinese once the notes in
    brackets and the part of speech are gone, its first two senses ("" when there is no meaning a voice can say)."""
    meaning = re.split(r'[｜|]', meaning or '')[0]  # a text's expression is saved as 意思｜用法说明
    meaning = meaning.replace('<<', '').replace('>>', '').replace('...', '…')  # 书名号 written as << >>
    for part in re.split(r'[；;\n]', meaning):
        for _ in range(3):  # nested brackets, from the inside out
            part = BRACKETS.sub('', part)
        part = POS.sub('', part)
        part = re.sub(r'(?<=[\u3400-\u9fff])/(?=[\u3400-\u9fff])', '或', part)  # 驾驶/操纵气球的人 is one sense
        senses = []
        for s in re.split(r'[,，、]', part):
            s = re.sub(r'[（）()【】\[\]<>〈〉〔〕/*·]', '', s).strip(' .。:：…-~～"“”\'')
            # a rewrite is saved as 「更正式：为什么」: an explanation, as is anything very long
            if HAN.search(s) and s not in senses and '：' not in s and len(s) <= ZH_MOST:
                senses.append(s)
        if senses:
            two = '，'.join(senses[:2])
            return two if len(two) <= ZH_LENGTH else senses[0]
    return ''


def example_for(c, norm, level):
    """One sentence: a narrated one from Flow's materials (nearest the level among the short ones, else the shortest),
    else the dictionary's or a stored AI one, which has no recording; None when there is none. Nothing is generated."""
    found = vs.examples(norm, level, 1000)
    narrated = [e for e in found if e['audio']]
    if narrated:
        e = next((x for x in narrated if len(x['text']) <= EXAMPLE_CHARS), None) or min(narrated, key=lambda x: len(x['text']))
        return {k: e[k] for k in ('text', 'pack', 'i', 'audio')}
    other = found or vs.extra_examples(c, norm)
    return {'text': other[0]['text']} if other else None


def _buckets(c, uid, now):
    """The word cards in the order they are wanted: three sources that share a round, then what fills it up."""
    start = vs._day_start(now)
    cards = c.execute('SELECT * FROM next_cards WHERE user_id=? AND known=0 AND ' + vs.WORDS + ' ORDER BY id', (uid,)).fetchall()
    wrong = {r['card']: r['at'] for r in c.execute(
        "SELECT card, MAX(created) AS at FROM next_reviews WHERE user_id=? AND rating='again' AND created>=? GROUP BY card",
        (uid, start - (RECENT_WRONG_DAYS - 1) * fsrs.DAY))}
    today = {r['card'] for r in c.execute(
        "SELECT DISTINCT card FROM next_reviews WHERE user_id=? AND created>=? AND rating IN ('again','hard','good','easy')", (uid, start))}
    due = lambda r: r['due'] < start + fsrs.DAY if r['state'] == 'review' else r['due'] <= now  # vocab_service.DUE_TODAY
    # judged at the end of the day, not this second: asked again later today, the same cards come in the same order
    weakest = lambda r: vs.recall_now(r, start + fsrs.DAY) or 0
    new = sorted((r for r in cards if r['state'] == 'new' and due(r)), key=lambda r: (r['source'] == 'book', r['rank'] or 0, r['created']))
    reviews = sorted((r for r in cards if r['state'] == 'review' and due(r)), key=weakest)
    steps = sorted((r for r in cards if r['state'] in ('learning', 'relearning') and due(r)), key=lambda r: r['due'])
    first = [sorted((r for r in cards if r['id'] in wrong), key=lambda r: -wrong[r['id']]), new, reviews + steps]
    fill = [new,
            sorted((r for r in cards if r['id'] in today), key=weakest),
            sorted((r for r in cards if r['state'] != 'new'), key=weakest)]
    return first, fill


def _lately_heard(c, uid, now):
    """{card id: when last heard} for the last two days, from the 「听过」 record (relisten_service.heard_cards);
    {} until it is there."""
    record = getattr(__import__('relisten_service'), 'heard_cards', None)
    return record(c, uid, now - HEARD_DAYS * fsrs.DAY) if record else {}


def choose(c, uid, n, now, heard=None):
    """(the chosen cards with their spoken Chinese in three lists by source, the cards passed over for having none). Up to a third of the places
    each for recent misses and today's new words, the rest for due reviews; what is missing is filled from the others.
    heard: {card id: when last heard}. A word heard and not reviewed since waits behind the rest of its source, so a
    learner who only listens is not played the same lesson every day (its schedule stays as it is)."""
    first, fill = _buckets(c, uid, now)
    heard = heard or {}
    waiting = lambda r: r['id'] in heard and (r['last'] or 0) < heard[r['id']]
    later = lambda rows: sorted(rows, key=waiting)  # stable: the order within each half stays
    taken, silent, seen = [[], [], []], [], set()

    def take(rows, bucket, most):
        for r in later(rows):
            if sum(map(len, taken)) >= n or len(taken[bucket]) >= most:
                return
            if r['id'] in seen:
                continue
            seen.add(r['id'])
            zh = spoken_zh(vs.card_out(r, now, c=c)['meaning'])
            if zh:
                taken[bucket].append((r, zh))
            else:
                silent.append(r)

    third = n // 3
    take(first[0], 0, third)
    take(first[1], 1, third)
    take(first[2], 2, n)
    # due reviews ran out: more of today's new words, then the words done today, then the weakest learned ones
    for rows in fill:
        take(rows, 2, n)
    return taken, silent


def _mix(buckets):
    """One from each source in turn, so the groups of four mix them."""
    return [b[k] for k in range(max(map(len, buckets), default=0)) for b in buckets if k < len(b)]


def _parts(buckets):
    """The rounds: one, or two when there are more words than a round holds. The words are dealt to the two in turn
    source by source, so each round has its share of every source."""
    if sum(map(len, buckets)) <= ROUND:
        return [_mix(buckets)]
    flat = [(b, x) for b, rows in enumerate(buckets) for x in rows]
    return [_mix([[x for b, x in flat[k::2] if b == want] for want in range(len(buckets))]) for k in (0, 1)]


def _seconds(item, quick):
    zh = 0.4 + 0.25 * len(item['zh'])
    if quick:
        return 0.8 + item['pause'] + zh + 0.5
    ex = item['example']
    return 3 * 0.8 + 0.6 + item['pause'] + zh + 1.0 + (len(ex['text']) / 14 if ex else 0)


def _segment(kind, title, items):
    return {'kind': kind, 'title': title, 'items': items, 'seconds': round(sum(_seconds(x, kind == 'review') for x in items))}


def _round(items, label, rng):
    """One round of up to ROUND words: groups of about four, each followed by its quick pass, then all of them again."""
    count = -(-len(items) // GROUP)
    size, extra = divmod(len(items), count)
    groups, at = [], 0
    for g in range(count):
        n = size + (g < extra)
        groups.append(items[at:at + n]); at += n
    quick = lambda x: {'card': x['card'], 'text': x['text'], 'norm': x['norm'], 'zh': x['zh'], 'zh_ai': x.get('zh_ai', False), 'pause': PAUSE}
    out = []
    for g, group in enumerate(groups, 1):
        out.append(_segment('words', f'{label}单词 第 {g} 组', group))
        out.append(_segment('review', f'{label}快过 第 {g} 组', [quick(x) for x in group]))
    if len(groups) > 1:  # group by group (the longest ago first), shuffled inside a group
        last = []
        for group in groups:
            mixed = [quick(x) for x in group]
            rng.shuffle(mixed)
            last += mixed
        out.append(_segment('review', f'{label}总过', last))
    return out


def plan(c, uid, minutes=10, now=None, heard=None):
    """The word part of one lesson. {lesson, minutes, words, seconds, segments, left_out}; no cards: no segments."""
    if minutes not in LENGTHS:
        raise ValueError('minutes must be 10 or 20')
    now = now or datetime.datetime.now(nx.TZ).timestamp()
    rounds = minutes // 10
    chosen, silent = choose(c, uid, ROUND * rounds, now, _lately_heard(c, uid, now) if heard is None else heard)
    level = vs._level(c, uid)
    def item(pair):
        r, zh = pair
        new = r['state'] == 'new'
        return {'card': r['id'], 'text': r['text'], 'norm': r['norm'], 'zh': zh, 'zh_ai': bool(vs.meaning_ai(r, vs.card_out(r, now)['meaning'], c)),
                'new': new, 'pause': PAUSE_NEW if new else PAUSE,
                'example': example_for(c, r['norm'], level) if r['kind'] == 'word' else None}

    parts = [[item(x) for x in part] for part in _parts(chosen)]
    items = [x for part in parts for x in part]
    day = datetime.datetime.fromtimestamp(now, nx.TZ).date().isoformat()
    lesson = f"{day}-{minutes}-" + hashlib.sha1(','.join(str(x['card']) for x in items).encode()).hexdigest()[:8]
    segments = []
    for k, part in enumerate(parts):
        if part:
            label = f'第 {k + 1} 轮 · ' if len(parts) > 1 else ''
            segments += _round(part, label, random.Random(f'{uid}:{lesson}:{k}'))
    return {'lesson': lesson, 'minutes': minutes, 'words': len(items), 'seconds': sum(s['seconds'] for s in segments),
            'segments': segments, 'left_out': [{'card': r['id'], 'text': r['text'], 'why': 'no_zh'} for r in silent]}


# ---------- 快速回想 (第一期 2e): did hearing it stick? ----------
# The day after a lesson, 2–3 of the words heard (and 1 of the same lesson's words not heard, for comparison) are asked
# as a three-way choice of meaning, once; seven days later once more. Each answer is one row of 「听过」 (next_heard,
# kind 'recall'): lesson 'recall:<days>:<heard|control>' (days: 1 or 7), ref the card, count 1 right / 0 wrong / -1
# skipped. The schedule of the words is not touched. A word reviewed at the desk since it was heard is not asked: its
# answer would say nothing about listening.
RECALL = 'recall'
RECALL_HEARD, RECALL_CONTROL = 3, 1  # at the first day; at the seventh, up to RECALL_LATER of either
RECALL_LATER = 2
RECALL_WINDOW = 2   # a lesson heard the day before yesterday still gets its question once
LATER_FROM, LATER_TO = 6, 8   # days after the first question: the second
POOL_RANK = 400     # wrong meanings come from words this near in frequency


def _day_of(t):
    return datetime.datetime.fromtimestamp(t, nx.TZ).date()


def _meaning(c, r, now):
    """The right option: the card's meaning, the dictionary's in place of one AI wrote (an AI mark on one option of three
    would give the answer away); none, so no question, where the dictionary lacks the word."""
    out = vs.card_out(r, now, c=c)
    if out.get('meaning_held'):
        return ''
    if out['meaning_ai']:
        entry = nx.dictionary().get(r['norm'])
        return spoken_zh(entry['meaning']) if entry and entry['meaning'] else ''
    return spoken_zh(out['meaning'])


def _pos(meaning):
    m = re.match(r'\s*([a-z]{1,6})\.', meaning or '')
    return m.group(1) if m else ''


_POOL = {}


def _pool():
    """(rank, word, part of speech, said meaning) of the dictionary's words that have one, in frequency order."""
    held = nx.meanings_held()
    if not _POOL or _POOL.get('held') is not held:
        rows = []
        for w, e in nx.dictionary().items():
            if w.isalpha() and e.get('rank') and ' ' not in w and w not in held:
                zh = spoken_zh(e['meaning'])
                if zh and len(zh) <= 8:
                    rows.append((e['rank'], w, _pos(e['meaning']), zh))
        _POOL['rows'], _POOL['held'] = sorted(rows), held
    return _POOL['rows']


def options_for(uid, norm, gap, right):
    """(three meanings in a fixed order, index of the right one): two wrong ones from words near it in frequency, of
    the same part of speech where there are enough, sharing no character with it. The same for the same learner, word
    and day-gap, so asking and checking agree without storing the question."""
    import bisect
    import random
    rng = random.Random(f'{uid}:{norm}:{gap}')
    entry = nx.dictionary().get(norm) or {}
    rank, pos = entry.get('rank') or 3000, _pos(entry.get('meaning'))
    rows = _pool()
    lo = bisect.bisect_left(rows, (rank - POOL_RANK,))
    hi = bisect.bisect_right(rows, (rank + POOL_RANK, '￿'))
    near = [r for r in rows[lo:hi] if r[1] != norm and r[3] != right and not (set(r[3]) & set(right))]
    same = [r for r in near if pos and r[2] == pos]
    pick = []
    for group in (same, near):
        pool = [r for r in group if r[3] not in pick]
        rng.shuffle(pool)
        for r in pool:
            if r[3] not in pick:
                pick.append(r[3])
            if len(pick) == 2:
                break
        if len(pick) == 2:
            break
    if len(pick) < 2:
        return None
    opts = pick + [right]
    rng.shuffle(opts)
    return opts, opts.index(right)


def _recall_rows(c, uid):
    return c.execute("SELECT day, lesson, ref, count, created FROM next_heard WHERE user_id=? AND kind=? ORDER BY id", (uid, RECALL)).fetchall()


def eligible(c, uid, now=None):
    """The words to ask today: [{card, gap, group}] ('heard' or 'control'), in a fixed order. Nothing but what the
    「听过」 record and the lesson say; no card is added, no schedule changed."""
    now = now or time.time()
    today = _day_of(now)
    rows = _recall_rows(c, uid)
    asked = {(int(r['ref']), r['lesson'].split(':')[1]) for r in rows}
    # what today's questions already used up: the day's share is the same however many are answered
    used = {}
    for r in rows:
        if r['day'] == today.isoformat():
            _, gap, group = r['lesson'].split(':')
            used[(gap, group)] = used.get((gap, group), 0) + 1
    out = []
    # the second question: seven days after the first, whatever the first answer was
    first = {}
    for r in rows:
        _, gap, group = r['lesson'].split(':')
        if gap == '1' and r['count'] >= 0:
            first.setdefault(int(r['ref']), (r['day'], group))
    for card, (day, group) in first.items():
        age = (today - datetime.date.fromisoformat(day)).days
        if LATER_FROM <= age <= LATER_TO and (card, '7') not in asked:
            out.append({'card': card, 'gap': 7, 'group': group})
    out = out[:max(0, RECALL_LATER - used.get(('7', 'heard'), 0) - used.get(('7', 'control'), 0))]
    # the first question: the words of a lesson heard yesterday
    days = {(today - datetime.timedelta(days=k)).isoformat() for k in range(1, RECALL_WINDOW + 1)}
    heard = [r for r in c.execute("SELECT day, lesson, ref, created FROM next_heard WHERE user_id=? AND kind='words' AND day IN (%s) "
                                  'ORDER BY created, id' % ','.join('?' * len(days)), (uid, *sorted(days)))]
    lessons, heard_cards = {}, {int(r['ref']): r for r in heard}
    for r in heard:
        lessons.setdefault(r['lesson'], int(r['ref']))

    def reviewed_since(card, when):
        return bool(c.execute("SELECT 1 FROM next_reviews WHERE user_id=? AND card=? AND created>=? AND " + vs.CARD_REVIEW + " LIMIT 1",
                              (uid, card, when - 3600)).fetchone())
    mine = [card for card, r in heard_cards.items() if (card, '1') not in asked and not reviewed_since(card, r['created'])]
    for card in mine[:max(0, RECALL_HEARD - used.get(('1', 'heard'), 0))]:
        out.append({'card': card, 'gap': 1, 'group': 'heard'})
    if mine:
        every = set()
        for lid in lessons:
            lesson = __import__('listen_mix').lesson(uid, lid) or {}
            for ch in lesson.get('chapters', []):
                every |= {it['card'] for it in ch.get('items', []) if it.get('card')}
        ever = {int(r[0]) for r in c.execute("SELECT ref FROM next_heard WHERE user_id=? AND kind='words' AND created>=?", (uid, now - 14 * 86400))}
        mine_words = {r[0] for r in c.execute("SELECT id FROM next_cards WHERE user_id=? AND known=0 AND kind='word'", (uid,))}
        left = sorted((every & mine_words) - ever)
        left = [x for x in left if (x, '1') not in asked and not reviewed_since(x, now - 3 * 86400)]
        for card in left[:max(0, RECALL_CONTROL - used.get(('1', 'control'), 0))]:
            out.append({'card': card, 'gap': 1, 'group': 'control'})
    return out


ISSUE_WAIT_MS = 300


def recall(c, uid, now=None):
    """GET /api/next/recall: {items: [{key, text, options}]}, up to a handful, the words heard and the ones not mixed
    (the page does not say which). Empty when there is nothing to ask. Changes nothing the learner sees (内测版 notes that the
    questions were given)."""
    now = now or time.time()
    items = []
    for q in eligible(c, uid, now):
        r = c.execute("SELECT * FROM next_cards WHERE id=? AND user_id=? AND known=0 AND kind='word'", (q['card'], uid)).fetchone()
        right = _meaning(c, r, now) if r else ''
        got = options_for(uid, r['norm'], q['gap'], right) if right else None
        if got:
            items.append({'key': f"{q['card']}:{q['gap']}", 'text': r['text'], 'options': got[0]})
    if items and __import__('next_service').phase1():
        # Given today: one line per question per day, however often the page asks. This is a GET: a busy database must
        # not cost the learner the questions, nor the 15 s the app's connections wait for their turn, so after
        # ISSUE_WAIT_MS the record is left out and the questions go out as they are.
        wait = c.execute('PRAGMA busy_timeout').fetchone()[0]
        c.execute(f'PRAGMA busy_timeout={ISSUE_WAIT_MS}')
        try:
            for it in items:
                __import__('event_service').issued(c, uid, 'lr:' + it['key'], 'lf:' + it['key'].split(':')[0], 'recall',
                                                   f"recall:{_day_of(now).isoformat()}:{it['key']}")
            c.commit()
        except sqlite3.OperationalError:
            c.rollback()
        finally:
            c.execute(f'PRAGMA busy_timeout={wait}')
    import random
    random.Random(f'{uid}:{_day_of(now)}').shuffle(items)
    return {'items': items}, 200


def recall_answer(c, uid, data, now=None):
    """POST /api/next/recall {key, choice}: choice the index of the option, or null to skip. Records one row and says
    whether it was right: {ok, correct, answer}. A question that is not one of today's: 404; asked twice: the first stays."""
    now = now or time.time()
    key, choice = data.get('key'), data.get('choice')
    m = re.fullmatch(r'(\d{1,18}):(1|7)', key) if isinstance(key, str) else None
    if not m or not (choice is None or (type(choice) is int and 0 <= choice <= 2)):
        return {'error': '记录格式不正确'}, 400
    card, gap = int(m.group(1)), int(m.group(2))
    q = next((x for x in eligible(c, uid, now) if x['card'] == card and x['gap'] == gap), None)
    r = c.execute("SELECT * FROM next_cards WHERE id=? AND user_id=? AND kind='word'", (card, uid)).fetchone()
    if not q or not r:
        return {'error': '没有这道题'}, 404
    right = _meaning(c, r, now)
    got = options_for(uid, r['norm'], gap, right) if right else None
    if not got:
        return {'error': '没有这道题'}, 404
    opts, at = got
    result = -1 if choice is None else int(choice == at)
    if not c.execute('INSERT OR IGNORE INTO next_heard(user_id, day, lesson, kind, ref, word, count, seconds, created) VALUES(?,?,?,?,?,?,?,?,?)',
                     (uid, _day_of(now).isoformat(), f"{RECALL}:{gap}:{q['group']}", RECALL, str(card), r['text'], result, 0, now)).rowcount:
        return {'error': '这道题已经答过了'}, 409  # two taps at once: the first stays, and is what was shown
    # nothing can be opened on this question (0); its answer comes back with this reply, so it is seen from now on
    __import__('next_service')._evidence(c, uid, f'heard:{card}', f'recall:{card}:{gap}', 'recall', f'lr:{card}:{gap}',
                                         f'lf:{card}', 'choice', 'tap', correct=None if choice is None else result == 1,
                                         evaluator='rule', support=0, answer_shown=True)
    c.commit()
    return {'ok': True, 'correct': result == 1, 'answer': opts[at]}, 200


NEED_PROBES = 30   # fewer answers than this say nothing yet (「我的进步」 shows 「还在攒数据」)


def recall_stats(c, uid, now=None):
    """For 「我的进步」 (第一期 2f), the key `listen` of GET /api/next/growth: None until there is a record, else
    {heard: {days, minutes}, probes, need, enough, forms: [{key, label, n, right}], control: {n, right}}. The words heard
    and the control words, asked the day after only (the seventh-day answers are kept, not counted here); skipped
    questions are not counted. Last 180 days, which is how long the record stays."""
    now = now or time.time()
    since = now - 180 * 86400
    heard = c.execute("SELECT COUNT(DISTINCT day), COALESCE(SUM(seconds), 0) FROM next_heard WHERE user_id=? AND kind IN ('words','listen','own') AND created>=?", (uid, since)).fetchone()
    rows = c.execute("SELECT lesson, count FROM next_heard WHERE user_id=? AND kind=? AND count>=0 AND created>=?", (uid, RECALL, since)).fetchall()
    if not heard[0] and not rows:
        return None
    asked = {'heard': [0, 0], 'control': [0, 0]}
    for r in rows:
        _, gap, group = r['lesson'].split(':')
        if gap == '1' and group in asked:
            asked[group][0] += 1
            asked[group][1] += r['count']
    return {'heard': {'days': heard[0], 'minutes': int(round(heard[1] / 60))}, 'probes': len(rows), 'need': NEED_PROBES,
            'enough': len(rows) >= NEED_PROBES,
            'forms': [{'key': 'recall', 'label': '单词回想', 'n': asked['heard'][0], 'right': asked['heard'][1]}],
            'control': {'n': asked['control'][0], 'right': asked['control'][1]}}
