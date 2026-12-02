"""Four-choice question sets that give the answer away without reading (PRODUCT-CHANGES 9, 2026-11-27).

Two tells a learner can use without reading the text: the right answers of a set sit mostly in one place (learner1's
four questions, three of them B), and the right option is plainly longer than every other one (learner2's 阅读第 3 题).
flags() finds both; balance() moves the right options so that a set has no position tell, by reordering options only
(the words stay as they are). A length tell needs new words, so it is only reported. Used where questions are made
(lab_service, daily_service, import_service: always balanced, at random) and by tools/question_check.py on the built-in
corpus (reported, and fixed in the v5 files with --fix).

A question is {'options': [4 texts], 'answer': index, ...}; a per-option list such as 'why' (one Chinese line per option,
why it is right or not) moves with its option.
"""
import random
import re
from collections import Counter

LETTERS = 'ABCD'
LONGER = 1.5      # the right option at least this many times as long as the longest other one
LONGER_BY = 10    # and at least this many characters longer: "a cat" against "dog" is no tell
PER_OPTION = ('why',)
# options that belong where they are: "all of the above", "both A and B", 以上都对 …
PINNED = re.compile(r'\b(?:all|none|both|neither) of the (?:above|options|these)\b|\b(?:both|neither) [A-D] (?:and|nor) [A-D]\b|^[A-D] and [A-D]$|以上', re.I)


def pinned(option):
    return bool(PINNED.search(str(option or '')))


def most(n):
    """The most right answers one position may hold in a set of n: two in a set of up to five (three of four in one
    place is a tell), half in a set of six or more."""
    return 2 if n <= 5 else n // 2


def _usable(q):
    return isinstance(q, dict) and isinstance(q.get('options'), list) and len(q['options']) >= 2 \
        and type(q.get('answer')) is int and 0 <= q['answer'] < len(q['options'])


def length_tell(q):
    """True when the right option is clearly longer than every other option."""
    if not _usable(q):
        return False
    opts = [str(o).strip() for o in q['options']]
    right, others = len(opts[q['answer']]), max(len(o) for i, o in enumerate(opts) if i != q['answer'])
    return right >= LONGER * others and right - others >= LONGER_BY


def position_tell(qs):
    """(letter, count) when one position holds too many of a set's right answers, else None. Sets under three
    questions are not judged."""
    ans = [q['answer'] for q in qs if _usable(q)]
    if len(ans) < 3:
        return None
    pos, n = Counter(ans).most_common(1)[0]
    return (LETTERS[pos] if pos < len(LETTERS) else str(pos), n) if n > most(len(ans)) else None


def flags(qs):
    """What gives a set's answers away, as plain Chinese lines (empty when nothing does)."""
    qs = qs if isinstance(qs, list) else []
    out = []
    pt = position_tell(qs)
    if pt:
        out.append(f'答案位置太集中：{len(qs)} 道题里 {pt[1]} 道选 {pt[0]}')
    out += [f'第 {i + 1} 题正确项明显比其他选项长' for i, q in enumerate(qs) if length_tell(q)]
    return out


def move(q, to):
    """q with its right option moved to position to (a swap with what is there; per-option lists follow). A pinned
    option is never moved: a question whose right option or target is pinned stays as it is."""
    a = q['answer']
    if to == a or pinned(q['options'][a]) or pinned(q['options'][to]):
        return q
    out = dict(q)
    for k in ('options',) + PER_OPTION:
        if isinstance(q.get(k), list) and len(q[k]) == len(q['options']):
            xs = list(q[k]); xs[a], xs[to] = xs[to], xs[a]; out[k] = xs
    out['answer'] = to
    return out


def balance(qs, rnd=None, keep=False):
    """The set with its right options spread over the positions. keep=False (questions just made): every right option
    goes to a position picked at random among the least used so far, so models' liking for A and B goes too.
    keep=True (stored questions): a question keeps its place while that place is not yet full, so as few as possible
    move. Questions that cannot be read as four-choice ones are left as they are."""
    rnd = rnd or random.Random()
    used, out = Counter(), []
    cap = most(sum(_usable(q) for q in qs))
    for q in qs:
        if not _usable(q):
            out.append(q); continue
        free = [i for i in range(len(q['options'])) if not pinned(q['options'][i])]
        a = q['answer']
        if a not in free or (keep and used[a] < cap):
            to = a
        else:
            low = min(used[i] for i in free)
            to = rnd.choice([i for i in free if used[i] == low])
        q = move(q, to)
        used[q['answer']] += 1
        out.append(q)
    return out


def clean_why(q, clean):
    """A question's 'why' (one Chinese line per option) kept only when it is one non-empty line for each option;
    clean(text) shortens and tidies a line. Returns the question."""
    w = q.get('why')
    if isinstance(w, list) and len(w) == len(q.get('options') or []) and all(isinstance(x, str) and x.strip() for x in w):
        q['why'] = [clean(x) for x in w]
    else:
        q.pop('why', None)
    return q
