"""The new rules for learning evidence (G1, 2026-12-15: the handoff's G1-rules.md and G1-events.md; the cases of its
g1_rules_ref.py are the acceptance tests, in tests/test_evidence.py, and follow the constants here).

Batch 1 (B1): how much help an answer had, 0–3 (support_level). It is kept in learning_events.support, on the 内测版
only (next_service.phase1()), as 隐私和数据 says.

Old and new are worked out side by side, and what a learner sees does not change: the page's states (做对过, 已验证 ...)
still read learning_events.assisted the old way, where only help the learner opened counts, not the lesson the
question sits under. Once the owner decides G1.md §7 item 1, ASSISTED_FROM_SUPPORT goes True and assisted follows
support (1 from level 1 up), as G1-events.md §1.1 has it.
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

# False until the owner decides: assisted keeps the old meaning and the page's states do not move.
ASSISTED_FROM_SUPPORT = False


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


def assisted(old, support):
    """The value for learning_events.assisted: the old one until the owner decides, then from support."""
    if not ASSISTED_FROM_SUPPORT:
        return old
    return None if support is None else int(support >= 1)
