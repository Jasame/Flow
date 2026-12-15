"""「这句话用英语怎么说」: finding a sentence among the edited samples (corpus_data/say_samples.json, B4) and judging a
typed answer against them (B2, P04-1; the rules are G1's and B2's, 2026-12-15). Nothing here asks a model, reads the
database or keeps a word of what the learner typed: only the class of an answer leaves this file.

judge() gives one class:
- exact: the line itself; equivalent: one of the sense's other good lines (also_ok). Both are right.
- other_way: the scene is dealt with by a line the editor listed for it (succeeds_without_target), without the line.
- wrong: a literal translation the editor lists (avoid, kind wrong). The only class that is scored as a miss. It is looked
  for before the next two: 「No rush, please reply me before Friday」 is not good English with another meaning.
- sense_mismatch: a good line of another sense of the same intent. Usually said for that one, but in the scene asked it may
  do as well (「there's no hurry」 to someone busy): not scored, the learner says how it went.
- differs: correct English that means something else (avoid, kind differs). Not scored.
- none: not in the lists. Never scored: the learner says how it went.

A line counts wherever it stands as a whole clause or run of clauses, so 「Sorry, I didn't catch that. Could you say it
again?」 is the line I didn't catch that; inside a longer clause it does not.
"""
import json
import re
import unicodedata
from pathlib import Path

import recite
from skills_service import _DICT_SPELLING

FILE = Path(__file__).resolve().parent / 'corpus_data' / 'say_samples.json'
MAX_TEXT = 300
RIGHT = ('exact', 'equivalent')

_DATA = {'mtime': None, 'intents': {}, 'clips': {}}


def data():
    m = FILE.stat().st_mtime if FILE.exists() else None
    if m != _DATA['mtime']:
        d = json.loads(FILE.read_text(encoding='utf-8')) if m else {'intents': [], 'clips': {'ids': {}, 'voices': []}}
        _DATA.update(mtime=m, intents={i['id']: i for i in d['intents']}, clips=d['clips'])
    return _DATA


def intents():
    return data()['intents']


def sense(unit):
    """(intent, sense) of a unit id 「say:<intent>/<sense>」, or (None, None)."""
    m = re.fullmatch(r'say:([a-z0-9-]+)/([a-z0-9-]+)', unit or '')
    it = intents().get(m.group(1)) if m else None
    s = next((s for s in it['senses'] if s['id'] == m.group(2)), None) if it else None
    return (it, s) if s else (None, None)


def unit_id(it, s):
    return f"say:{it['id']}/{s['id']}"


def scene(s, pid):
    return next((p for p in s['practice'] if p['id'] == pid), None)


# ---------- the Chinese sentence typed into 查词 ----------

HAN = re.compile(r'[一-鿿]')
# words that do not change which sentence it is
SOFT = re.compile(r'[这那][件个]?|(?<=事)情|一下|[了吧啊呢呀哦的就我你您请]')
NEAR = 0.62  # share of two-character pieces in common, from which a sentence is taken for a sample
SENTENCE = 5  # Chinese characters from which what was typed is a sentence rather than a word


def _zh(text):
    return ''.join(HAN.findall(SOFT.sub('', text or '')))


def _pairs(t):
    return {t[i:i + 2] for i in range(len(t) - 1)} or {t}


def find(q):
    """The sample whose Chinese sentence this is (its wording may differ a little), or None."""
    a = _zh(q)
    if len(a) < 2:
        return None
    best, score = None, 0
    for it in intents().values():
        b = _zh(it['zh'])
        if a == b:
            return it
        x, y = _pairs(a), _pairs(b)
        n = 2 * len(x & y) / (len(x) + len(y))
        if n > score:
            best, score = it, n
    return best if score >= NEAR else None


def is_sentence(q):
    return len(HAN.findall(q or '')) >= SENTENCE


# ---------- an English answer ----------

# a phone keyboard or a hurried typist leaves the apostrophe out; 「were」 and 「well」 are words of their own. The sample
# lines are read the same way, so 「its」 may stand for 「it's」 here
BARE = {'didnt': "didn't", 'dont': "don't", 'doesnt': "doesn't", 'cant': "can't", 'wont': "won't", 'isnt': "isn't",
        'wasnt': "wasn't", 'couldnt': "couldn't", 'wouldnt': "wouldn't", 'havent': "haven't", 'im': "i'm", 'ive': "i've",
        'id': "i'd", 'youre': "you're", 'youve': "you've", 'youd': "you'd", 'theyd': "they'd", 'theres': "there's",
        'thats': "that's", 'thatd': "that'd", 'its': "it's", 'itd': "it'd", 'lets': "let's"}
QUOTES = str.maketrans(dict.fromkeys('‘’‛`´ʼ＇｀', "'"))
UNSEEN = re.compile('[\u00ad\u200b-\u200f\u2060\ufe0f\ufeff]')  # soft hyphens and zero-width characters, inside words too
# a word, a number, a hyphen inside a word; any other mark (a comma, 。, …, a new line, an emoji, a Chinese character) ends
# a clause
PIECE = re.compile(r"([A-Za-zÀ-ɏ]+(?:'[A-Za-z]+)*|\d+(?:[.,]\d+)*%?)|((?<=[A-Za-z])-(?=[A-Za-z])|[^\S\r\n]+)|.", re.S)
JOIN = {'and', 'but', 'so', 'because', 'then', 'or'}  # a new clause may start here without a comma
OPENER = {'sorry', 'oh'}  # may stand in front of any line, or be left out
PLEASE = 'please'  # may stand anywhere in an answer, with or without a comma
# words that add nothing beside a line; yes, no and ok are not among them: they may be the very answer asked for
FILLER = OPENER | JOIN | {PLEASE, 'well', 'hey', 'hi', 'hello', 'thanks', 'thank', 'you', 'much', 'um', 'hmm'}


def plain(text):
    """What was typed with the marks of a Chinese keyboard as an English one's: full-width letters and punctuation, the
    left quote some keyboards give for an apostrophe."""
    return unicodedata.normalize('NFKC', UNSEEN.sub('', (text or '').translate(QUOTES)))


def _clauses(text):
    """(words, where a clause can start or end): lower case, contractions opened, numbers as digits, US spelling."""
    words, cuts, run = [], {0}, []

    def flush(cut=True):
        if run:
            words.extend(_DICT_SPELLING.get(w, w) for w in recite.words(' '.join(run)))
            run.clear()
        if cut:
            cuts.add(len(words))

    for m in PIECE.finditer(plain(text)):
        if m.group(2):
            continue
        if not m.group(1):
            flush()
            continue
        low = m.group(1).lower()
        if low in JOIN or low == PLEASE:
            flush()
        run.append(BARE.get(low, m.group(1)))
        if low in OPENER or low in JOIN or low == PLEASE:
            flush()
    flush()
    return words, cuts


def line_words(line):
    """A sample line as it is compared: its words, without a 「Sorry」 or 「Oh」 in front."""
    w = _clauses(line)[0]
    while w and w[0] in OPENER:
        w = w[1:]
    return w


def first_sentence(line):
    """The part of a line that has to be there: of 「No rush. Just get back to me when you can.」 its first sentence."""
    return re.split(r'(?<=[.!?])\s+', line.strip())[0]


def _found(words, cuts, line):
    """Where a line stands in an answer as a whole clause or run of clauses: [(start, end)]. A 「please」 the line does not
    have may come anywhere in it."""
    want, out = line_words(line), []
    for i in sorted(cuts) if want else ():
        j = i
        for w in want:
            while j < len(words) and words[j] == PLEASE != w:
                j += 1
            if j == len(words) or words[j] != w:
                break
            j += 1
        else:
            if j in cuts:
                out.append((i, j))
    return out


def has(text, line):
    """Whether an answer has this line as a whole clause, or run of clauses."""
    return bool(_found(*_clauses(text), line))


def more(text, lines):
    """Whether an answer says anything beside these lines (all their sentences), an opener and thanks."""
    words, cuts = _clauses(text)
    left = set(range(len(words)))
    for line in lines:
        for part in re.split(r'(?<=[.!?])\s+', line.strip()):
            for i, j in _found(words, cuts, part):
                left -= set(range(i, j))
    return any(words[i] not in FILLER for i in left)


def judge(it, s, text, p=None):
    """(class, what is to be said about it or None). p: the practice scene it answers. The second is the avoid entry hit
    ({text, kind, why}; also with a class that did the job, when a listed mistranslation stands beside what did it) or,
    for sense_mismatch, the other sense ({means: its label})."""
    def hit(lines):
        return any(has(text, first_sentence(x)) for x in lines)

    avoid = {k: next((a for a in s['avoid'] if a['kind'] == k and hit([a['text']])), None) for k in ('wrong', 'differs')}
    if has(text, first_sentence(s['say'])):
        return 'exact', avoid['wrong']
    if hit(s['also_ok']):
        return 'equivalent', avoid['wrong']
    if p and hit(s.get('succeeds_without_target') or ()):
        return 'other_way', avoid['wrong']
    if avoid['wrong']:
        return 'wrong', avoid['wrong']
    for o in it['senses']:
        if o is not s and hit([o['say'], *o['also_ok']]):
            return 'sense_mismatch', {'means': o['label']}
    return ('differs', avoid['differs']) if avoid['differs'] else ('none', None)


# ---------- hints ----------

def hint(line, level):
    """1: the first word; 2: every word's first letter; 3: the line."""
    if level >= 3:
        return line
    if level == 1:
        return re.match(r"[A-Za-z'’]+", line).group(0) + ' …'
    return re.sub(r"[A-Za-z]+(?:['’][A-Za-z]+)*", lambda m: m.group(0)[0] + '_' * min(len(m.group(0)) - 1, 8), line)
