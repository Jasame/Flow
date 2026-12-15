"""The new rules for learning evidence (G1, 2026-12-15: the handoff's G1-rules.md and G1-events.md; the cases of its
g1_rules_ref.py are the acceptance tests, in tests/test_evidence.py, and follow the constants here).

Batch 1 (B1): how much help an answer had, 0–3 (support_level). It is kept in learning_events.support, on the 内测版
only (next_service.phase1()), as 隐私和数据 says.

The owner decided G1.md §7 item 1 on 2026-12-15, for the 内测版: ASSISTED_FROM_SUPPORT is True, assisted follows support (1
from level 1 up, G1-events.md §1.1), and a grammar point's status goes by the ladder below (next_service.proved_states).
The 正式版 keeps the old way: only help the learner opened counts, not the lesson the question sits under.
"""

HOUR = 3600
DAY = 24 * HOUR

# The seven parameters (A0 2026-12-15: the defaults). New-item and ladder rules use them from batches 2 and 6; a change
# here changes the cases too.
SAME_SITTING = 6 * HOUR      # one sitting: answered within 6 hours of being given
DELAY = 12 * HOUR            # a later day: another China-time study day, and at least 12 hours on
NEW_SCENE_DELAY = 7 * DAY    # a new situation: at least 7 days on
STALE = 90 * DAY             # not tested for 90 days: stale
ALPHA = 0.05                 # beyond chance
RECENT = 5                   # the window: the latest 5
LISTEN_WINDOW = 14 * DAY     # listening diagnosis

# 0 none · 1 a cue (narrows it down, no answer) · 2 the text, a translation or the rule · 3 the answer or a model
SURFACE_DEFAULT = {
    'node-page': 1,     # the lesson, contrasts, common mistakes and 「做题前先问自己」 on the question's page (40-graph.js)
    'check': 0,         # reading the text is the task itself
    'listen': 0,
    'spell': 0,
    'task': 0,
    'mix': 0,           # 混合练习, 今天的语法复习, 考点语法: only the question and its options before answering (43-mix.js)
    'mix-pair': 1,      # 辨析练习: 「怎么区分」 above the questions, the two points named in the title
    'review-retry': 1,  # a mistake back as another question: the point named above it (60-review.js)
    'exam': 0,          # the exam paper: no lesson, lookup or Chinese help (42-exam.js)
    'placement': 0,     # 语法起点小测: the question and its options only
    # 单词卡 (B2, batch 3; 60-review.js question()): nothing to open on a card's front, so a silent page is the default.
    'card-recognize': 0,      # the word and its sounds; the picture is only on the back
    'card-recall': 0,         # a phrase: its meaning and the sentence with a gap (the task itself)
    'card-recall-letter': 1,  # a word: 「首字母 x · n 个字母」 under the gap, a cue
    'card-spell': 0,          # its sound, its meaning and the sentence with a gap: 「拼写题只有释义」 (G1-rules §2)
    'legacy': None,
}

# The kinds of help a page reports (20-study.js HELP; hint is for a hint button later) and their levels: a word looked
# up is a cue; 中文导读, 中文辅助 and AI 讲解 are a translation or an explanation.
HELP_LEVEL = {'hint': 1, 'lookup': 1, 'zh': 2, 'explain': 2}

# Surfaces where help can be opened before answering (G1 2026-12-15, SUP-04 and 15–18): a page that reports nothing
# there (an older page) may have used it, so the level is unknown; only a page that says 0 gives 0. Where nothing can be
# opened (a point's page, the rounds, the exam), a silent page still gets the surface's default.
OPTIONAL_HELP = {'check', 'listen', 'spell', 'task'}

# The owner, 2026-12-15 (G1.md §7 items 1 and 2): assisted follows support, a point's state goes by the ladder below, the
# radar by ranges: all three at once, on the 内测版 only (event_service.on). False puts all three back as they were.
ASSISTED_FROM_SUPPORT = True


def support_level(surface, client=None, server_events=()):
    """The help an answer had: the most of the surface's default, what the server itself recorded, and what the page
    reported (a page can only raise it). Where the surface's default is not known, a page's 0 is not taken: None
    (unknown); its 1 or more is. Where help is optional and the page said nothing, the same."""
    default = SURFACE_DEFAULT.get(surface)
    seen = [x for x in server_events if x is not None]
    if default is None or (client is None and surface in OPTIONAL_HELP):
        known = [x for x in seen + ([client] if client else []) if x and x >= 1]
        return max(known) if known else None
    return max([default] + seen + ([client] if client is not None else []))


def client_level(data):
    """What the page reported, 0–3, or None (nothing, or nothing that makes sense). support is a level (0–3) or a list
    of kinds of help; with assisted alone, False is 0 and True is 1."""
    a, s = data.get('assisted'), data.get('support')
    if type(s) is int and 0 <= s <= 3:
        return s
    if isinstance(s, list):
        levels = [HELP_LEVEL[k] for k in s if k in HELP_LEVEL]
        if levels:
            return max(levels)
    if a is True or type(a) is int and a == 1:
        return 1
    if a is False or type(a) is int and a == 0:
        return 0
    return None


def assisted(old, support, seen_24h=False):
    """The value for learning_events.assisted: from support since the owner decided (2026-12-15; G1-events §1.1,
    ASS-01 to 09). old is what the page said, "its answer was seen within 24 hours" in it; seen_24h is that, worked out
    by the server: the family's latest reveal (not seen_answer, which has no time limit). support None: not known (the
    正式版, an older page), so the old value stays."""
    if not ASSISTED_FROM_SUPPORT or support is None:
        return old
    return int(support >= 1 or old == 1 or bool(seen_24h))


# ---------------------------------------------------------------- the ladder (G1-rules.md §3)
# What a grammar point's answers prove, as levels: 0 nothing yet, 1 met, 2 right at least once, 3 right on its own (more
# than guessing gives), 4 right again on a later day with another question. Grammar questions are all multiple choice, so
# 5 (another form) and 6 (a new situation) have names only: their rules come with the first unit that can reach them.

STATE = ('untouched', 'met', 'tried', 'independent', 'later_day', 'other_form', 'new_scene')
MASTERED_FROM = 4   # 已掌握 counts from here
TOP = 4             # as far as multiple choice goes


def later_day(a, b):
    """b is a later day than a: another study day in China, and at least 12 hours on."""
    day = lambda t: int((t + 8 * HOUR) // DAY)
    return day(b) > day(a) and b - a >= DELAY


def independent(r):
    """Does this answer count, right or wrong, as one given on one's own: marked by rule, no help, and a new question
    (never answered before, its answer never shown) that cannot be picked by its length alone (flawed). first and
    seen_answer are None before the contract began and on the 正式版: not known, so it does not count (LAD-20)."""
    return (r['evaluator'] == 'rule' and r['correct'] is not None and r['support'] == 0 and r['first'] == 1
            and r['seen_answer'] == 0 and not r.get('flawed'))


def beyond_chance(rows):
    """Are the latest 5 of these answers more than guessing gives: the chance of at least so many right, each guessed
    with 1 in its number of options, is 0.05 or less?"""
    last = sorted(rows, key=lambda r: r['created'])[-RECENT:]
    right = sum(1 for r in last if r['correct'])
    if not right:
        return False
    dist = [1.0]  # dist[k]: the chance of k right so far
    for r in last:
        p = 1 / (r.get('options') or 4)
        dist = [(dist[k] if k < len(dist) else 0) * (1 - p) + (dist[k - 1] * p if k else 0) for k in range(len(dist) + 1)]
    return sum(dist[right:]) <= ALPHA


def ladder(rows, now, met=False, reveals=(), contrast=False):
    """A point's level. rows: its answers, as learning_events has them, with options (how many), late, flawed and
    contrast where they are so; reveals: the times its answers were shown; met: given out, read or heard.
    level is the highest ever proved; shown is that less the latest misses, and is what the page says.
    contrast: some of its questions have the form it is confused with as the answer. Then level 4 takes a right answer
    of each kind, or choosing the same form every time would get there (CON-01 to 04)."""
    rows = sorted(rows, key=lambda r: r['created'])
    ruled = [r for r in rows if r['evaluator'] == 'rule' and r['correct'] is not None]
    own = [r for r in rows if independent(r)]
    right = [r for r in own if r['correct']]
    level = 2 if any(r['correct'] for r in rows) else 1 if rows or reveals or met else 0
    if any(beyond_chance(own[:i + 1]) for i in range(len(own))):  # at any time: a later miss only moves shown
        level = 3
        touched = [r['created'] for r in rows] + list(reveals)

        def next_day(r):
            before = [t for t in touched if t < r['created']]
            return bool(before) and not r.get('late') and later_day(max(before), r['created'])  # late: when it was sent, not when it was answered
        if (not contrast or {bool(r.get('contrast')) for r in right} == {True, False}) and any(next_day(r) for r in right):
            level = 4
    shown, unaided = level, [r for r in ruled if r['support'] == 0]  # old questions too: how it goes now
    if level >= 3 and unaided and not unaided[-1]['correct']:
        shown = 2 if len(unaided) > 1 and not unaided[-2]['correct'] else level - 1
    last = [int(bool(r['correct'])) for r in ruled[-3:]]
    return {'level': level, 'shown': shown, 'own': own, 'last': last, 'needs_work': last.count(0) >= 2,
            'stale': bool(right) and now - right[-1]['created'] > STALE}


def state(lad, flags=0, clean=0, old_solid=False, left=None):
    """What the page is told about a point (G1-rules §6.2, §6.4): codes only, the page has the words in both languages.
    flags / clean: how often the learner marked it 不会 / 会了. old_solid: 做题已验证 by the old rule, from the answers
    before the switch. left: questions never answered whose answer was never shown (None: not known)."""
    level, shown = lad['level'], lad['shown']
    watch = lad['needs_work'] or level >= 3 and shown == 2 or flags > clean
    old = bool(old_solid) and level < MASTERED_FROM
    return {'key': STATE[shown], 'level': level, 'highest': STATE[level] if shown < level else None,
            'notes': ['old_solid'] * old + ['stale'] * lad['stale'], 'watch': watch,
            'mastered': shown >= MASTERED_FROM and not watch, 'recheck': old and left != 0}  # no new question left: nothing to check it with


def proof(lad, left, ready=True, options=4):
    """What is still missing for the next level (G1-rules §6.4), or None at the top. ready: an answer now would be a later day."""
    level, last = lad['level'], lad['last']
    if level >= 3 and (lad['shown'] < level or lad['needs_work']):  # so many right in a row, old questions too, and it is back
        return {'to': STATE[level], 'kind': 'recover', 'need': next(k for k in range(1, 4) if (last + [1] * k)[-3:].count(0) < 2)}
    if level >= TOP:
        return None
    if level == 3:
        return {'to': STATE[4], 'kind': 'new_next_day', 'need': 1, 'ready': bool(ready)} if left else {'to': STATE[4], 'kind': 'no_new', 'need': 1}
    own = lad['own']
    after = max([r['created'] for r in own], default=0)
    need = next(k for k in range(1, RECENT + 1)
                if beyond_chance(own + [{'created': after + i + 1, 'correct': 1, 'options': options} for i in range(k)]))
    return {'to': STATE[3], 'kind': 'beat_chance' if left >= need else 'no_new', 'need': need}
