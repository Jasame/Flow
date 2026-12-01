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
            zh = spoken_zh(vs.card_out(r, now)['meaning'])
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
    quick = lambda x: {'card': x['card'], 'text': x['text'], 'norm': x['norm'], 'zh': x['zh'], 'pause': PAUSE}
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
        return {'card': r['id'], 'text': r['text'], 'norm': r['norm'], 'zh': zh, 'new': new, 'pause': PAUSE_NEW if new else PAUSE,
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
