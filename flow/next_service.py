"""Flow: one learning loop on top of the existing backend (see NEXT.md).

Material -> listen -> read (tap a word, save expressions) -> check -> use it (AI rewrite
comparison) -> review only what you saved. The knowledge graph (44 grammar points in 13 topics, materials,
saved expressions) drives what is recommended next, and AI feedback is mapped onto it.
Guests may read, listen and check answers; saving, AI and progress need an account.
"""
import datetime, hashlib, json, os, re, threading, time
from pathlib import Path

import ai_lang  # 全英文界面: an English page's AI explanations in English (ai_lang.py)

TZ = datetime.timezone(datetime.timedelta(hours=8))
STEPS = ('listen', 'read', 'check', 'output')
UP_LEVEL = {'A2': 'B1', 'B1': 'B2', 'B2': 'C1'}  # where 今日 goes once a level's featured texts are all learned
LEVELS = {
    'A2': {'label': '入门', 'pack': 'A2', 'hard_rank': 2000, 'sample': 'I usually take the bus to school. It is cheap and quick.',
           'desc': '能看懂简单句子，日常交流还比较吃力'},
    'B1': {'label': '中级', 'pack': 'B1', 'hard_rank': 3000, 'sample': 'If the weather is good this weekend, we are planning to go hiking with a few friends.',
           'desc': '能应付日常交流，读工作或学习材料要查不少词'},
    'B2': {'label': '中高级', 'pack': 'B2', 'hard_rank': 6000, 'sample': 'Although the proposal seemed reasonable at first, several colleagues raised concerns about its long-term costs.',
           'desc': '能读懂大部分文章，想说得更自然、写得更地道'},
    'C1': {'label': '高级', 'pack': 'B2', 'hard_rank': 9000, 'sample': 'The findings, while hardly conclusive, cast considerable doubt on the assumptions underpinning the policy.',
           'desc': '接近流利，想打磨措辞、语气和风格'},
}
# ---------- 路径 × 场景 第一期: the 内测版 switch (the user, 2026-12-01) ----------
# One large version on the 内测版 first, used and changed there; 语流 (production) later, with a switch of its own then.
# On where FLOW_CHANNEL=beta (the 内测版 already has it: nothing new on the server), off everywhere else. Every part of
# 第一期 asks phase1() on the server (off: its routes answer PHASE1_OFF, a 404) and phase1On() in the page (00-head.js,
# from session.paths); off, every page is as before. app.py sets it at the start of each request (phase1_use).
# The UI tests' local server sets PHASE1_TEST_COOKIE, and a browser holding that cookie with 1 gets it on, so both states
# are tested (tools/ui_test.py PHASE1_COOKIE). A real server never sets it.
PHASE1_TEST_COOKIE = None
PHASE1_OFF = ({'error': '接口不存在'}, 404)
_PHASE1 = threading.local()


def _beta():
    return os.getenv('FLOW_CHANNEL', '').strip().lower() == 'beta'


def phase1_use(cookie_value=''):
    """This request's switch (app.py, before each GET and POST)."""
    _PHASE1.on = bool(PHASE1_TEST_COOKIE and cookie_value == '1') or None  # None: the channel decides, asked each time


def phase1():
    """路径 × 场景 第一期 on for this request: the 内测版 (or a UI test that turned it on)."""
    on = getattr(_PHASE1, 'on', None)
    return _beta() if on is None else on


# 雅思备考 (2026-12-08, shared notes ielts/split.md): a switch of its own, read the same way: ielts() on the server
# (off: IELTS_OFF, a 404), ieltsOn() in the page (session.ielts), IELTS_TEST_COOKIE for the UI tests' local server
# (tools/ui_test.py IELTS_COOKIE). It covers the new IELTS work only; the IELTS speaking practice there already is not under it.
IELTS_TEST_COOKIE = None
IELTS_OFF = ({'error': '接口不存在'}, 404)
_IELTS = threading.local()


def ielts_use(cookie_value=''):
    """This request's 雅思备考 switch (app.py, before each GET and POST)."""
    _IELTS.on = bool(IELTS_TEST_COOKIE and cookie_value == '1') or None  # as phase1_use


def ielts():
    """雅思备考 on for this request: the 内测版 (or a UI test that turned it on)."""
    on = getattr(_IELTS, 'on', None)
    return _beta() if on is None else on


# 导入文件（B4，2026-12-15）：字幕文件，以后还有 PDF，都在浏览器里取出文字再走「粘贴文本」那条路，原文件不上传。
# 只在内测版打开：import_files() 给页面的 session.import_files 用。
def import_files():
    return _beta()


MAX_GOALS = 3  # 学英语为了什么: up to three, the first the main one
GOALS = {'daily': '日常交流', 'work': '工作沟通', 'exam': '考试', 'abroad': '留学和海外生活', 'media': '看懂影视、新闻', 'interest': '兴趣'}
THEMES = {'campus': '校园学习', 'travel': '旅行生活', 'life': '日常生活', 'work': '职场沟通', 'culture': '文化交流', 'science': '科学素养'}
# What each 学习目的 reads first (r28 第 5 段, audit 7.1): the SPEC v5.1 purposes tags that suit it (the same map as
# tools/corpus_validate.py), and the line on the card. 今日's first text (计划里的「今天这篇」) is picked from these.
GOAL_PURPOSES = {'daily': ('daily-life', 'story'), 'work': ('workplace',), 'exam': ('expository', 'argumentative'),
                 'abroad': ('campus-life', 'daily-life'), 'media': ('news-commentary', 'film-culture'), 'interest': ('story', 'daily-life')}
GOAL_REASON = {'daily': '日常交流用得上', 'work': '工作沟通用得上', 'exam': '考试阅读常见的文体', 'abroad': '留学和海外生活用得上',
               'media': '适合「看懂影视、新闻」', 'interest': '有故事，读着轻松'}
MINUTES = (5, 10, 15, 20, 30, 45, 60)
# Pre-generated Kokoro narration (see tools/gen_audio.py): audio/<voice>/<material>.m4a + .json timings.
# 主题色 (我的 → 外观): the accent the pages are drawn in; green is 配色 A, indigo the optional blue (99-accent.css)
ACCENTS = ('green', 'indigo')
# 今日的样子 (r39, the user's pick 2026-11-26: the learner chooses, the list by default): 列表 (the plan, its button,
# 还有时间的话 folded under it) or 卡片 (one screen, six cards side by side). Kept with the account, like 主题色.
TODAY_VIEWS = ('list', 'cards')
# 今日's blocks in the learner's order (one order for both looks; 调整顺序 on 今日 changes it): 今天的计划 first by default
TODAY_KEYS = ('plan', 'week', 'line', 'mine', 'news', 'extra')
# 界面语言 (全英文界面, 语流 E1): 'zh', the default, or 'en'; kept with the account like 主题色 (07-lang.js, ui_lang.py)
LANGS = ('zh', 'en')
# 使用习惯 (我的 → 使用习惯, the user and B9, 2026-11-26): the learner's own ways, kept with the account so another phone
# or computer has them too; the page keeps a copy on the device for drawing at once. 主题色 has its own column above and
# 今日的样子 its own (today_view); these are the rest: 「认识」 on the left or right, the new-word and review cards simple or
# detailed, tapping the review card's parts on or off, the reading text's size and line height.
# 中文辅助 (zh, PRODUCT-CHANGES 3, 2026-11-27): 「我是零基础，从头开始」 turns it on; 听 and 读 show each sentence's
# Chinese under it where one is kept (sentence_zh), and AI 讲解 and 情景对话 answer a Chinese question in Chinese first.
PREFS = {'know': ('left', 'right'), 'card_new': ('simple', 'detailed'), 'card_review': ('simple', 'detailed'), 'tap': ('on', 'off'),
         'size': ('m', 'l', 'xl'), 'lh': ('n', 'w'), 'look': ('std', 'big', 'tight'), 'paras': ('auto', 'original'), 'zh': ('on', 'off'),
         'pic': ('on', 'off'), 'def_lang': ('auto', 'zh', 'en', 'both')}  # paras: 自动分段 or 按原文显示; pic: 单词插图 (vocab_service.images_on)
VOICES = {'us-f': '美音 · 女声', 'us-m': '美音 · 男声', 'uk-f': '英音 · 女声', 'uk-m': '英音 · 男声'}
# Which ids can have narration files: the v5 corpus and, since the r27 content line, the older materials too (简版:
# graded-*, graph-* and the first theme-level texts), so WeChat on Android, which has no browser voice, can play them.
NARRATION_ID = re.compile(r'(?:v5|graded|graph|campus|travel|life|work|culture|science)-[a-z0-9]+(?:-[a-z0-9]+)*|tem4-dict-\d{2}(?:-slow)?|tem4-pron-[0-9a-f]{8}|say-[0-9a-f]{8}')  # say: 「这句话用英语怎么说」 sample lines (corpus_data/say_samples.json clips); tem4-dict: 听写三级's passages (skills_service); tem4-pron: 语音小课 clips (corpus_data/tem4.json pron_clips)
AUDIO_DIR = Path(os.getenv('FLOW_AUDIO_DIR') or Path(__file__).resolve().parent / 'audio')
_AUDIO = {'mtime': None, 'index': {}}
# 慢速朗读 (按场景学 第一期 播放条第二批, the 内测版 only): the same narrations read slower by the voice itself (Kokoro), in
# audio/s075/<voice>/<id>.m4a|json and audio/s060/…, listed in audio/index-slow.json {id: {s075: [voices], s060: [voices]}}
SLOW = ('s075', 's060')
_SLOW = {'mtime': None, 'index': {}}
WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

# Knowledge graph: 44 grammar points in 13 topics (the first 18 from content_v05, 26 more from grammar_more).
# Which points a level should be building now.
import grammar_more as GM
import ui_lang
import grammar_bank as GB
import evidence_rules as ER  # G1's evidence contract: the help an answer had (support), beside assisted
TOPICS = GM.TOPIC_ORDER
LEVEL_NODES = {
    'A2': ('tense-present', 'tense-past', 'tense-perfect', 'conditional-real', 'nonfinite-infinitive', 'clause-adverb', 'clause-relative') + GM.LEVEL_MORE['A2'],
    'B1': ('tense-perfect', 'clause-relative', 'clause-adverb', 'clause-noun', 'conditional-real', 'conditional-unless', 'conditional-modal',
           'nonfinite-infinitive', 'nonfinite-gerund', 'agreement-head', 'agreement-each') + GM.LEVEL_MORE['B1'],
    'B2': GM.LEVEL_BASE['B2'] + GM.LEVEL_MORE['B2'],
    'C1': GM.LEVEL_BASE['C1'] + GM.LEVEL_MORE['C1'],
}
_GRAMMAR_FOUND = {}  # pack id -> (body length, {point: [sentences]}) for the points grammar_more finds in the text
STATUS_LABEL = {'untouched': '还没接触', 'met': '读到过', 'used': '用出来过', 'watch': '需要留意', 'tried': '做对过', 'solid': '做题已验证'}
# The same point by the new rule (event_service.on; G1-rules §6.2; the English: E1, 2026-12-15). 需要巩固 is said beside
# the name, it does not take its place.
STATE_LABEL = {'untouched': ('还没试过', 'Not tried yet'), 'met': ('读到过', 'Seen in a text'), 'tried': ('做对过', 'Answered right'),
               'independent': ('独立答对', 'Right without help'), 'later_day': ('隔天换题也对', 'Right again a day later'),
               'other_form': ('换形式也对', 'Right in another form'), 'new_scene': ('新场景办成了', 'Used in a new situation')}
WATCH_LABEL = ('需要巩固', 'Needs work')
# 做题已验证 (the owner, 2026-12-01: one right answer to a four-option question was enough): two different questions
# answered right without help, and a right answer on a later day than the first (event_service: delayed / transfer).
# Right answers short of that are 做对过 (tried), not lit up as 已验证.
SOLID_DISTINCT = 2

# Help before an answer (G1 review, 2026-12-15: assisted used to be written as 0 here, so 独立完成 had no data behind it).
# The page says what help it showed: assisted, and which kinds (SUPPORT_KINDS). The server adds what only it knows:
# this question's answer came back with an answer in the last day (attempt_service.FAMILIAR_WINDOW). A page that says
# nothing (an older page, an answer queued before the update) is stored as unknown, assisted NULL: still a rule-checked
# answer, never independent (event_service.summarize and every independence count test assisted == 0).
# G1's contract batch 1 (evidence_rules.py) adds learning_events.support: the same help as a level 0–3, counting the
# surface's own help too (a point's page shows its lesson beside the question), on the 内测版 only. assisted keeps the
# meaning above until the owner decides (evidence_rules.ASSISTED_FROM_SUPPORT).
SUPPORT_KINDS = ('lookup', 'explain', 'zh', 'hint')
ANSWER_SEEN_WINDOW = 86400
# where a grammar answer came from (the page says it) → its surface for support; a round reschedules the point itself
ANSWER_FROM = {'review': 'review-retry', 'mix': 'mix', 'mix-pair': 'mix-pair', 'exam': 'exam'}


def _support(data):
    """(assisted, kinds) as the page said it: 1 / 0 / None (not said or malformed), and the known kinds it named."""
    a, kinds = data.get('assisted'), data.get('support')
    if type(kinds) is int and 0 <= kinds <= 3:  # a level (evidence_rules.client_level), from a later page
        return int(kinds >= 1), []
    kinds = sorted({k for k in kinds if k in SUPPORT_KINDS}) if isinstance(kinds, list) else []
    if kinds or a is True or a == 1 and type(a) is int:
        return 1, kinds
    return (0 if a is False or a == 0 and type(a) is int else None), []

_DICT = None


def schema(c):
    c.executescript('''
CREATE TABLE IF NOT EXISTS next_profiles(user_id INTEGER PRIMARY KEY REFERENCES users(id), level TEXT NOT NULL,
 goal TEXT NOT NULL DEFAULT 'daily', themes TEXT NOT NULL DEFAULT '[]', minutes INTEGER NOT NULL DEFAULT 10, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS next_progress(user_id INTEGER NOT NULL REFERENCES users(id), pack TEXT NOT NULL, step TEXT NOT NULL,
 created REAL NOT NULL, PRIMARY KEY(user_id, pack, step));
CREATE INDEX IF NOT EXISTS next_progress_time ON next_progress(user_id, created);
CREATE TABLE IF NOT EXISTS next_check_answers(
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, pack TEXT NOT NULL,
 version TEXT NOT NULL, round_id TEXT NOT NULL, idx INTEGER NOT NULL, choice INTEGER NOT NULL,
 PRIMARY KEY(user_id, pack, version, round_id, idx));
CREATE TABLE IF NOT EXISTS next_cards(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL,
 norm TEXT NOT NULL, meaning TEXT NOT NULL DEFAULT '', context TEXT NOT NULL DEFAULT '', pack TEXT, kind TEXT NOT NULL DEFAULT 'phrase',
 created REAL NOT NULL, due REAL NOT NULL, interval REAL NOT NULL DEFAULT 0, ease REAL NOT NULL DEFAULT 2.5,
 reps INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0, last REAL, UNIQUE(user_id, norm));
CREATE INDEX IF NOT EXISTS next_cards_due ON next_cards(user_id, due);
CREATE TABLE IF NOT EXISTS next_reviews(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, card INTEGER NOT NULL, rating TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS next_reviews_time ON next_reviews(user_id, created);
CREATE TABLE IF NOT EXISTS next_variants(pack TEXT NOT NULL, level TEXT NOT NULL, body TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '[]',
 created REAL NOT NULL, PRIMARY KEY(pack, level));
CREATE TABLE IF NOT EXISTS next_node_notes(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, node TEXT NOT NULL, pack TEXT NOT NULL,
 kind TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS next_node_notes_user ON next_node_notes(user_id, node);
CREATE TABLE IF NOT EXISTS next_explains(pack TEXT NOT NULL, sentence TEXT NOT NULL, level TEXT NOT NULL, result TEXT NOT NULL,
 created REAL NOT NULL, PRIMARY KEY(pack, sentence, level));''')
    if 'voice' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        c.execute("ALTER TABLE next_profiles ADD COLUMN voice TEXT NOT NULL DEFAULT 'us-f'")
    if 'weekly_goal' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        c.execute('ALTER TABLE next_profiles ADD COLUMN weekly_goal INTEGER NOT NULL DEFAULT 4')  # 每周目标: days a week
    if 'exam' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:  # 考试冲刺: the exam (exam_service.EXAMS) and its date
        c.execute('ALTER TABLE next_profiles ADD COLUMN exam TEXT')
        c.execute('ALTER TABLE next_profiles ADD COLUMN exam_date TEXT')
    if 'target' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        # 选方向和目标 (r27): the level the learner wants to reach, and where the current level came from:
        # 'guess' (one band below the target, until a test says more), 'placed' (语法起点小测), 'self' (chosen; older rows: NULL)
        c.execute('ALTER TABLE next_profiles ADD COLUMN target TEXT')
        c.execute('ALTER TABLE next_profiles ADD COLUMN level_source TEXT')
    if 'accent' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:  # 主题色, kept with the account
        c.execute("ALTER TABLE next_profiles ADD COLUMN accent TEXT NOT NULL DEFAULT 'green'")
    if 'today_view' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:  # 今日的样子, kept with the account
        c.execute("ALTER TABLE next_profiles ADD COLUMN today_view TEXT NOT NULL DEFAULT 'list'")
    if 'today_order' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:  # 今日's order, a JSON list of TODAY_KEYS
        c.execute('ALTER TABLE next_profiles ADD COLUMN today_order TEXT')
    if 'goals' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        # 学英语为了什么, more than one (the user, 2026-11-26): a JSON list, the first the main goal (always = goal, which every
        # reader of the profile keeps using); NULL for an account from before, read as [goal]
        c.execute('ALTER TABLE next_profiles ADD COLUMN goals TEXT')
    if 'lang' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:  # 界面语言, kept with the account
        c.execute("ALTER TABLE next_profiles ADD COLUMN lang TEXT NOT NULL DEFAULT 'zh'")
    if 'identity' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        # 你现在是…… (路径 × 场景 第一期): IDENTITIES or NULL (not said); for the two kinds of university student the
        # 年级段 chosen (grade, GRADES) and the day it was chosen (grade_set, Beijing date), so it moves up each
        # September; no year of entry is kept (D2, 2026-12-01). All optional.
        c.execute('ALTER TABLE next_profiles ADD COLUMN identity TEXT')
        c.execute('ALTER TABLE next_profiles ADD COLUMN grade INTEGER')
        c.execute('ALTER TABLE next_profiles ADD COLUMN grade_set TEXT')
    if 'exam_target' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        # 雅思备考 (ielts/split.md 1a): the target band, {"overall": 7.0, "skills": {...}} (exam_sprint.parse_target), for
        # IELTS only; nothing else is asked (no country, school or visa)
        c.execute('ALTER TABLE next_profiles ADD COLUMN exam_target TEXT')
    if 'prefs' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:  # 使用习惯 (PREFS), a JSON object
        c.execute("ALTER TABLE next_profiles ADD COLUMN prefs TEXT NOT NULL DEFAULT '{}'")
    if 'personalize' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        # 按我的学习记录推荐 (我的 → 设置; 个保法第二十四条, 算法推荐规定第十七条): 1 = on (the default), 0 = off
        c.execute('ALTER TABLE next_profiles ADD COLUMN personalize INTEGER NOT NULL DEFAULT 1')
    if 'minutes_set' not in {r[1] for r in c.execute('PRAGMA table_info(next_profiles)')}:
        # 每天大概多久 chosen by the learner (新手引导 or 我的 → 学习目标和水平), not the default 10 the steps used to send
        # (PRODUCT-CHANGES 2, 2026-11-27): 我的 says 还没设 until then. A row from before with another number chose it.
        c.execute('ALTER TABLE next_profiles ADD COLUMN minutes_set INTEGER NOT NULL DEFAULT 0')
        c.execute('UPDATE next_profiles SET minutes_set=1 WHERE minutes<>10')
        c.commit()  # with the column, at once: a stop before the next commit would leave it and never set these again
    __import__('ability_radar').path_schema(c)  # 路径: the stage a learner picked (next_profiles.path_stage)
    import vocab_service  # word books, daily plan and FSRS state live on top of next_cards
    vocab_service.schema(c)
    __import__('skills_service').schema(c)  # ability profile, mistake book, weekly report
    __import__('output_service').schema(c)  # translation sources
    GM.install(c)  # the 26 further grammar points: topics, subskills, verification questions, graph nodes (once)
    GB.install(c)  # ten questions on every point (once)
    GB.schema(c)  # spaced re-checks of grammar points
    __import__('graph_links').install(c)  # prerequisite fixes and confusable edges (once)
    __import__('easy_reading').schema(c)  # easy reading: words read, speed, how hard it felt
    __import__('word_links').schema(c)  # practice on words Chinese speakers mix up
    __import__('ability_radar').schema(c)  # goals, assessments and radar snapshots
    __import__('exam_service').schema(c)  # exam practice papers and results
    __import__('tour_service').schema(c)  # 新手引导: seen per account, counts without accounts
    __import__('exam_sprint').schema(c)  # question-type practice results
    __import__('progress_service').schema(c)  # 这周进步: weekly goals by week, the Sunday mail's switch and link
    __import__('content_v50').sync(c)  # additive edits of published materials (more questions, tags) reach the database


# ---------- helpers ----------

def _day(ts=None):
    return datetime.datetime.fromtimestamp(ts or time.time(), TZ).date().isoformat()


def _text(value, maximum, minimum=0):
    if not isinstance(value, str):
        raise ValueError('内容格式不正确')
    value = ' '.join(value.split()) if '\n' not in value else value.strip()
    if not minimum <= len(value) <= maximum:
        raise ValueError(f'内容长度应在 {minimum}–{maximum} 字之间')
    return value


def _ec_meaning(e):
    """ECDICT translation lines -> one line per part of speech, joined with 「；」 (the UI shows each on its own line)."""
    lines = []
    for ln in e[1]:
        if ln.startswith('['):  # domain glosses such as [计] or [医]
            continue
        ln = re.sub(r'^a\. ', 'adj. ', ln).replace('；', ', ').replace(';', ', ')
        lines.append(ln)
    return '；'.join(lines)


def ipa(p):
    """One phonetic style everywhere: ECDICT and older lists write ' , : for ˈ ˌ ː."""
    p = (p or '').replace('ә', 'ə').replace('є', 'ɛ').strip()
    return re.sub(r",(?=\S)", 'ˌ', p.replace("'", 'ˈ').replace(':', 'ː'))


def _ec_phonetic(e):
    p = ipa(e[0]).replace('^', 'ɡ')  # ECDICT writes the IPA ɡ as ^ in some entries (postgraduate, glandular, fungi)
    return f'[{p}]' if p else ''


def dictionary():
    """norm -> {word, phonetic, meaning, rank, example, ref, tags, collins}; first (most frequent) variant wins.

    Words and frequency ranks come from the reference list (ref=True). Meanings come from ECDICT where it has the
    word, since it lists every part of speech ("even" is also 甚至); exam tags (cet4, cet6, ky, ielts, toefl, gre)
    define the exam word books. Exam words missing from the reference list are added with ECDICT's frequency rank.
    """
    global _DICT
    if _DICT is None:
        _DICT = _load_dictionary() or build_dictionary()
    return _DICT


DICT_FIELDS = ('word', 'phonetic', 'meaning', 'rank', 'example', 'ref', 'tags', 'collins')
DICT_FILE = Path(__file__).resolve().parent / 'corpus_data' / 'dictionary-flow.json'
DICT_SOURCES = ('yl-reference.json', 'ecdict-flow.json', 'meaning-fixes.json', 'irregular-flow.json')
# Headwords ECDICT spells wrongly (reservior is tagged 四级; saut is sauté without its accent): built under the right one
HEADWORD_FIXES = {'reservior': 'reservoir', 'saut': 'saute'}
NOT_WORDS = ('1', '0')  # reference-list rows for true/false, not words: never in a word book (book_words needs letters)


_ENGLISH = {}
_ENGLISH_AI = frozenset()


def _load_dictionary():
    """The prebuilt dictionary (tools/build_dictionary.py): a few MB of rows instead of parsing ~38 MB of source JSON,
    whose freed memory the process rarely gives back."""
    try:
        global _ENGLISH, _ENGLISH_AI
        doc = json.loads(DICT_FILE.read_text(encoding='utf-8'))
        rows = doc['words']
        english = doc.get('english', {}).get('words', {})
        _ENGLISH_AI = frozenset(doc.get('english', {}).get('ai', ()))
        _ENGLISH = english if isinstance(english, dict) else {}
    except (OSError, ValueError, KeyError):
        return None
    return {k: {f: (bool(v) if f == 'ref' else v) for f, v in zip(DICT_FIELDS, row)} for k, row in rows.items()}


def build_dictionary():
    """The dictionary from its sources (the reference list, ECDICT, the reviewed senses, irregular forms)."""
    base = Path(__file__).resolve().parent / 'corpus_data'
    data = json.loads((base / 'yl-reference.json').read_text(encoding='utf-8'))
    try:
        ecdoc = json.loads((base / 'ecdict-flow.json').read_text(encoding='utf-8'))
    except OSError:
        ecdoc = {'words': {}}
    ec = ecdoc['words']
    lower = set(ecdoc.get('lower', ()))  # common words the reference list capitalises ("Supreme"): shown as "supreme"
    out = {}
    for t in data['terms']:
        v = t['variants'][0]
        e = ec.get(t['norm'])
        out[t['norm']] = {'word': t['norm'] if t['norm'] in lower else t['word'], 'phonetic': ipa(v.get('phonetic', '')) or (_ec_phonetic(e) if e else ''),
                          'meaning': (_ec_meaning(e) if e else '') or v.get('meaning', ''), 'rank': t.get('rank') or 99999,
                          'example': (v.get('examples') or '').split('\n')[0][3:].strip() if v.get('examples') else '',
                          'ref': True, 'tags': e[2] if e else [], 'collins': e[3] if e else 0}
    for k, e in ec.items():  # alphabetical, so a base form ("abash") is in before its inflections ("abashed")
        if k in out or not _ec_meaning(e) or any(c in out for c in lemma_candidates(k)[1:]):
            continue  # skip inflections of words we already have: "cities" should look up "city"
        out[k] = {'word': k, 'phonetic': _ec_phonetic(e), 'meaning': _ec_meaning(e), 'rank': e[6] or e[5] or 30000,
                  'example': '', 'ref': False, 'tags': e[2], 'collins': e[3]}
    for wrong, right in HEADWORD_FIXES.items():  # ECDICT misspellings: the entry and its exam tags go to the right spelling
        e = out.pop(wrong, None)
        if e is None:
            continue
        if right in out:
            out[right]['tags'] = list(dict.fromkeys(list(out[right]['tags']) + list(e['tags'])))
        else:
            out[right] = {**e, 'word': right}
    for k in NOT_WORDS:  # reference-list rows that are not words ("1" glossed 真实的, "0" glossed 伪造的)
        out.pop(k, None)
    try:  # senses reviewed by hand for common words whose dictionary order misleads (mean: 吝啬的 before 意思是)
        fx = json.loads((base / 'meaning-fixes.json').read_text(encoding='utf-8'))
        fixes, phonetics = fx['words'], fx.get('phonetics') or {}
    except (OSError, ValueError, KeyError):
        fixes, phonetics = {}, {}
    for k, m in fixes.items():
        if k in out:
            out[k]['meaning'] = m
    for k, p in phonetics.items():  # transcriptions reviewed by hand: missing in ECDICT (theatre, cosy) or broken there (pouring [por])
        if k in out:
            out[k]['phonetic'] = p
    return out


_IRREG = None


def irregular():
    """Irregular form -> base word (went -> go, mice -> mouse), from corpus_data/irregular-flow.json."""
    global _IRREG
    if _IRREG is None:
        try:
            _IRREG = json.loads((Path(__file__).resolve().parent / 'corpus_data' / 'irregular-flow.json').read_text(encoding='utf-8'))['forms']
        except (OSError, ValueError, KeyError):
            _IRREG = {}
    return _IRREG


def lemma_candidates(word):
    w = word.lower().strip("'")
    if w.endswith("'s"):
        w = w[:-2]
    out = [w]
    if w.endswith('ies') and len(w) > 4: out.append(w[:-3] + 'y')
    if w.endswith('es') and len(w) > 3: out.append(w[:-2])
    if w.endswith('s') and len(w) > 3: out.append(w[:-1])
    if w.endswith('ied') and len(w) > 4: out.append(w[:-3] + 'y')
    if w.endswith('ed') and len(w) > 3:
        out += [w[:-2], w[:-1]]
        if len(w) > 4 and w[-3] == w[-4]: out.append(w[:-3])
    if w.endswith('ing') and len(w) > 4:
        out += [w[:-3], w[:-3] + 'e']
        if len(w) > 5 and w[-4] == w[-5]: out.append(w[:-4])
    if w.endswith('er') and len(w) > 4:
        out += [w[:-2], w[:-1]]
        if w[-3] == w[-4]: out.append(w[:-3])
    if w.endswith('est') and len(w) > 5:
        out += [w[:-3], w[:-2]]
        if w[-4] == w[-5]: out.append(w[:-4])
    if w.endswith('ly') and len(w) > 4: out.append(w[:-2])
    if w in irregular(): out.append(irregular()[w])
    return list(dict.fromkeys(out))


def lookup(word):
    d = dictionary()
    cands = lemma_candidates(word)
    if cands[0] in d:  # the exact form has its own entry (news, planning)
        return {'query': word, 'lemma': cands[0], **d[cands[0]]}
    hits = [x for x in cands[1:] if x in d]
    if not hits:
        return None
    best = min(hits, key=lambda x: d[x]['rank'])  # hoping -> hope (not hop)
    return {'query': word, 'lemma': best, **d[best]}


# An irregular form with an entry of its own names its base word in its senses (felt: 「feel 的过去式和过去分词」)
FORM_OF = re.compile(r'([a-z][a-z-]*)\s*的(?:过去式|过去分词|现在分词|复数|比较级|最高级|第三人称单数)')


def easiest_rank(word):
    """Frequency rank of the most common of the word and its base forms ("blocking" is as easy as "block", "felt" as
    "feel": irregular forms that are words themselves are not in irregular-flow.json, their senses name the base)."""
    d = dictionary()
    cands = [c for c in lemma_candidates(word) if c in d]
    cands += [b for c in cands for b in FORM_OF.findall(d[c]['meaning']) if b in d]
    return min(d[c]['rank'] for c in cands) if cands else 99999


# 释义核对 (2026-12-09, the owner: the meanings' accuracy comes first): every dictionary meaning is checked again (B7's
# cross-check, meaning-recheck/); the words not checked yet are listed in corpus_data/meaning-unverified.txt and their
# dictionary meaning is not shown anywhere a learner sees it — 「释义核对中」 on cards and in 查词, no gloss in a text, never
# a quiz item or option. Empty or missing file: nothing held. Read again when the file changes.
HELD_FILE = Path(__file__).resolve().parent / 'corpus_data' / 'meaning-unverified.txt'
_HELD = {'stamp': None, 'words': frozenset()}


def meanings_held():
    try:
        st = HELD_FILE.stat()
    except OSError:
        return frozenset()
    stamp = (st.st_mtime_ns, st.st_size)
    if _HELD['stamp'] != stamp:
        try:
            lines = HELD_FILE.read_text(encoding='utf-8').splitlines()
        except (OSError, UnicodeDecodeError):
            lines = []
        _HELD['words'] = frozenset(x.strip().lower() for x in lines if x.strip() and not x.startswith('#'))
        _HELD['stamp'] = stamp
    return _HELD['words']


def meaning_held(word):
    """The dictionary meaning of this word is still being checked: not shown."""
    return bool(word) and str(word).strip().lower() in meanings_held()


def _english_meanings():
    """Loaded alongside the Chinese dictionary. Older builds still work without this index."""
    dictionary()
    return _ENGLISH


def add_english(out, lemma):
    """Only enrich the response. Held entries remain hidden even after the index is cached."""
    if lemma and not meaning_held(lemma):
        text = _english_meanings().get(lemma)
        if text:
            out['meaning_en'] = text
            if lemma in _ENGLISH_AI:
                out['meaning_en_ai'] = True


def _dict_like(word, meaning):
    """meaning starts like the dictionary's text for word (either one a start of the other, first 60 characters)."""
    if not meaning or not word:
        return False
    e = dictionary().get(str(word).strip().lower())
    if not e or not e['meaning']:
        return False
    a, b = meaning.strip()[:60], e['meaning'].strip()[:60]
    return a == b or a.startswith(b) or b.startswith(a)


def dict_copy(word, meaning):
    """meaning (a card's) is exactly the dictionary's text for word as a card keeps it (save_card: its first 300
    characters): not one the learner changed, nor AI's. 释义准确率: only then does the card offer 「这条不对」."""
    if not meaning or not word:
        return False
    e = dictionary().get(str(word).strip().lower())
    return bool(e and e['meaning']) and meaning.strip() == e['meaning'][:300].strip()


def held_copy(word, meaning):
    """meaning (a card's, saved from the dictionary) is the dictionary's own text for a word still being checked.
    A meaning the learner wrote, or AI's, is theirs and stays."""
    return meaning_held(word) and _dict_like(word, meaning)


def above_level(word, hard_rank):
    """The dictionary entry of a word that may be above a reader whose words go up to hard_rank, else None. Not: a word
    the dictionary lacks (a typo, a name), numbers (forty), interjections (hi, wow) and 中考 words (toilet, goodbye),
    which a frequency list of adult text ranks low but every learner meets first."""
    hit = lookup(word)
    if not hit or easiest_rank(word) <= hard_rank or 'zk' in hit['tags'] or hit['meaning'].startswith(('num.', 'interj.', 'int.')):
        return None
    if meaning_held(hit['lemma']):  # no gloss while its meaning is checked (nor in 读前先认识)
        return None
    return hit


# Never a sentence's end: a title before a name ("Hi Mr. Chen"), e.g., i.e., vs.; an end only before a capital:
# "at 9 a.m. Please …" ends there, "9 a.m. on Monday" and "pens, paper, etc. and ink" go on.
NO_END = re.compile(r'\b(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|Mt|e\.g|i\.e|vs|cf)\.$')
END_BEFORE_CAPITAL = re.compile(r'\b(?:etc|a\.m|p\.m|U\.S|U\.K|No|approx)\.$')


# A text's paragraphs (a blank line) and its list items (a line that starts with -, •, 1., a) …) begin new sentences, even
# where the line before has no full stop (a heading, 「Tips:」, an item without one); a list's 「1.」 never ends one.
BLOCK = re.compile(r'(\n[ \t]*\n\s*|\n(?=[ \t]*(?:[-•*·–]|\d{1,2}[.)]|[a-zA-Z]\))[ \t]))')
LIST_NUMBER = re.compile(r'(?:\d{1,2}|[a-zA-Z])\.')


def _sentence_parts(body):
    """[sentence, how it starts: 0 in the line before, 1 a new line, 2 a new paragraph]: an imported article keeps its
    line breaks and paragraphs (an email's 「Hi …,」 line on its own is inside its first sentence, as a \\n the page
    shows as a line break). Flow's own texts have neither (corpus SPEC: one paragraph), so their split is as it was."""
    out, blocks = [], BLOCK.split(body.strip())
    for b in range(0, len(blocks), 2):
        first, brk = len(out), 0 if b == 0 else 2 if blocks[b - 1].count('\n') > 1 else 1
        parts = re.split(r'((?:(?<=[.!?])|(?<=[.!?]["”’]))\s+)', blocks[b].strip())
        for k in range(0, len(parts), 2):
            s = parts[k]
            if len(out) > first and (NO_END.search(out[-1][0]) or (END_BEFORE_CAPITAL.search(out[-1][0]) and not s[:1].isupper())
                                     or (len(out) == first + 1 and LIST_NUMBER.fullmatch(out[-1][0]))):
                out[-1][0] += parts[k - 1] + s
            else:
                out.append([s, brk if k == 0 else int('\n' in parts[k - 1])])
    return [(s.strip(), nl) for s, nl in out if s.strip()]


def sentences(body):
    return [s for s, _ in _sentence_parts(body)]


def _sentence_spans(body, sents):
    """(start, end) of each sentence in body, in order."""
    at = 0
    for x in sents:
        i = body.index(x, at)
        at = i + len(x)
        yield i, at


def dictation_index(body, di):
    """A material's dictation_index counts the old split's sentences (lab_service.dictation_sentences: a break after
    every . ! ? and a space; corpus_validate checked it that way); the index of that sentence among these sentences: the
    one that holds it, or, where this split cuts it at a quotation's end, its longest piece. None when there is none."""
    if type(di) is not int or di < 0 or not body:
        return None
    old = __import__('lab_service').dictation_sentences(body)
    if di >= len(old):
        return None
    current = sentences(body)
    if current == old:
        return di
    x, y = list(_sentence_spans(body, old))[di]
    over = [min(b, y) - max(a, x) for a, b in _sentence_spans(body, current)]
    best = max(range(len(over)), key=lambda k: over[k], default=None)
    return best if best is not None and over[best] > 0 else None


def line_starts(body):
    """Indices of the sentences that begin a new line of the text (a new paragraph too)."""
    return [i for i, (_, nl) in enumerate(_sentence_parts(body)) if nl]


def paragraph_starts(body):
    """Indices of the sentences that begin a new paragraph (after a blank line)."""
    return [i for i, (_, nl) in enumerate(_sentence_parts(body)) if nl == 2]


# 自动分段 (the owner, 2026-12-01: 「没有格式的文本也建议按规则分段」, 「自动分，可以改回」): an imported text pasted
# as one block of sentences is shown in paragraphs the rules below find. Only where a paragraph begins is worked out
# (sentence indices): the text, its sentences and their numbers stay as they were, and 「按原文显示」 puts it back
# in one block (prefs 'paras'). Runs of AUTO_MIN sentences or more with no line break of their own are split.
AUTO_MIN, AUTO_MAX, AUTO_HARD, AUTO_WORDS = 6, 5, 8, 120
# a turn in the text (a new point, the next step, the conclusion, a shift in time): a paragraph may begin here
AUTO_TURN = re.compile(
    r"(?:However|In addition|Additionally|Moreover|Furthermore|What is more|What's more|On the other hand|On the one hand|"
    r"In contrast|By contrast|Meanwhile|Nevertheless|Nonetheless|That said|Even so|First(?:ly)?|First of all|Second(?:ly)?|"
    r"Third(?:ly)?|Next|Finally|Lastly|Last but not least|In conclusion|To conclude|To sum up|In summary|In short|"
    r"Overall|All in all|In the end|Today|Nowadays|These days|Years later|The next day|The following day|One day)\b")
# the end of a text: such a sentence may be a paragraph on its own
AUTO_LAST = re.compile(r'(?:Finally|Lastly|In conclusion|To conclude|To sum up|In summary|In short|Overall|All in all|In the end)\b')
# goes on with what the sentence before said: no paragraph begins here (an example, an explanation, a joined sentence)
AUTO_GOES_ON = re.compile(r'(?:For example|For instance|In other words|That is|This means|That means|And|But|Or|So|Also|Because|Instead)\b|[^A-Z“"‘\'(\d]')
AUTO_QUOTE = re.compile(r'[“"]')
# a quotation's own speaker (「"I think so," Mia said.」): another turn in a dialogue
AUTO_SAID = re.compile(r'[”"]\s*,?\s*(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|he|she|they|I|we)\s+(?:said|asked|replied|answered|added|shouted|'
                       r'whispered|cried|called|explained|told|laughed|smiled)\b|[”"]\s*,?\s*(?:said|asked|replied|answered|added|'
                       r'shouted|whispered|cried|called|explained)\s+[A-Z]')


def _quote_open(s, state):
    """(curly depth, straight quote open) after the sentence s."""
    depth, straight = state
    return depth + s.count('“') - s.count('”'), straight ^ (s.count('"') % 2 == 1)


def auto_paragraph_starts(body):
    """Indices of the sentences where 自动分段 begins a paragraph (empty for a text with few sentences or its own
    paragraphs throughout). In each run of sentences on one line, a new paragraph begins:
    - at a turn (AUTO_TURN: However, In addition, First, Finally …) once the paragraph has two sentences;
    - at a quotation that opens a sentence and names its speaker (「"I think so," Mia said.」: another turn) once the
      paragraph has a quotation already (a dialogue's last line may be one), and at any quotation after three sentences of narration (「Anna looked up.
      "Is that you?" she asked.」 stays together, and so does a speaker's next sentence or one after their action);
    - when the paragraph has AUTO_MAX sentences or AUTO_WORDS words (and three sentences at least), at the next sentence
      that does not go on from the one before (AUTO_GOES_ON: For example, This means, And …), and at AUTO_HARD anyway;
    never inside a quotation, and never so that the last paragraph is one sentence (unless that is a conclusion)."""
    parts, out, run = _sentence_parts(body), [], []

    def split(run):
        if len(run) < AUTO_MIN:
            return
        texts = [parts[i][0] for i in run]
        size, words, quoted = 1, len(WORD.findall(texts[0])), bool(AUTO_QUOTE.match(texts[0]))
        state = _quote_open(texts[0], (0, False))
        for j in range(1, len(texts)):
            s, w, left = texts[j], len(WORD.findall(texts[j])), len(texts) - j
            opens = bool(AUTO_QUOTE.match(s))
            new = False
            if not (state[0] > 0 or state[1]) and (left >= 2 or AUTO_LAST.match(s) or opens):
                if AUTO_TURN.match(s):
                    new = size >= 2 or quoted
                elif opens:
                    # its speaker named in it, or in the words after its closing mark (「"Hello?" / he called.」)
                    named = bool(AUTO_SAID.search(s)) or (left >= 2 and texts[j + 1][:1].islower())
                    new = (quoted and named) or (not quoted and size >= 3)
                if not new and left >= 2:
                    new = (size >= AUTO_MAX or (size >= 3 and words + w > AUTO_WORDS)) and not AUTO_GOES_ON.match(s) or size >= AUTO_HARD
            if new:
                out.append(run[j])
                size, words, quoted = 1, w, opens
            else:
                size, words, quoted = size + 1, words + w, quoted or opens
            state = _quote_open(s, state)

    for i, (_, nl) in enumerate(parts):
        if nl and run:
            split(run)
            run = []
        run.append(i)
    split(run)
    return out


def cefr(p):
    return p.get('cefr') or p['level']


def featured(p):
    return p['id'].startswith('v5-')


# Where a text comes from, for the line under its title (r20). A corpus file may say more per material: source (who
# made it), source_url (the original it was adapted from), references (what its facts were checked against, a list of
# {title, url}) and ai (how AI took part). The production corpus (v5) is written by the Flow editors with AI help under
# corpus_data/v5/SPEC.md; daily news is AI-rewritten web search; an imported article is the learner's own text.
V5_AI = 'AI 辅助编写'


def origin(p):
    def links(items, n):
        return [{'title': str(r.get('title') or r.get('url'))[:120], 'url': r['url']} for r in items or []
                if isinstance(r, dict) and str(r.get('url', '')).startswith('https://')][:n]
    if p.get('kind') == 'topic':  # 今日一读 (since 2026-11-25): an original text on a lasting topic, AI-written, no news
        name = __import__('daily_service').DAILY_NAME
        return {'kind': 'topic', 'label': f'{name}（Flow 原创）', 'ai': 'AI 生成', 'reviewed': None, 'url': '', 'references': []}
    if p.get('daily_day'):
        return {'kind': 'news', 'label': '今日热点（联网检索）', 'ai': 'AI 改写', 'reviewed': False, 'url': '',
                'references': links((p.get('provenance') or {}).get('sources'), 5)}
    if p.get('imported'):
        return {'kind': 'import', 'label': '我导入的文章', 'ai': 'AI 出题' if p.get('questions') else '', 'reviewed': None,
                'url': p['source_url'] if str(p.get('source_url', '')).startswith('https://') else '', 'references': []}
    return {'kind': 'original', 'label': p.get('source') or 'Flow 编辑部原创', 'ai': p.get('ai', V5_AI if featured(p) else ''),
            'reviewed': p.get('reviewed'), 'url': p['source_url'] if str(p.get('source_url', '')).startswith('https://') else '',
            # 经人工审核: only a text the user has read themselves (SPEC v5.1 reviewed_by_human, with the day), never by default
            'reviewed_by_human': p.get('reviewed_by_human') is True,
            'references': links(p.get('references'), 8),
            'quotes': [{k: qt[k] for k in ('text', 'author', 'work', 'year')} for qt in p.get('quotes') or []
                       if isinstance(qt, dict) and all(qt.get(k) for k in ('text', 'author', 'work', 'year'))][:3]}


def _pack_row(c, uid, pid):
    row = c.execute('SELECT * FROM lab_packs WHERE id=? AND (owner IS NULL OR owner=?)', (pid, uid or -1)).fetchone()
    if not row:
        return None
    if __import__('quality_service').info(c, row)['status'] == 'disabled':
        return None
    if row['origin'] == 'daily' and __import__('daily_service').retired(json.loads(row['content'])):
        return None  # 今日热点 news, paused 2026-11-25: kept in the database, not shown
    return row


_PACKS = {'key': None, 'at': 0.0, 'rows': []}


def _public_packs(c, level=None, with_hidden=False):
    """[(row, pack)] for every public material; parsed once and reused until a pack is added or 60 s pass.
    Callers treat the packs as read-only. A material an operator took off the lists (xmc.hk console, r26) is left out
    unless with_hidden; it still opens by its address (_pack_row), so history and links keep working."""
    from content_v30 import SUPERSEDED
    key = tuple(c.execute('SELECT COUNT(*), MAX(rowid) FROM lab_packs WHERE owner IS NULL').fetchone())
    if _PACKS['key'] != key or time.time() - _PACKS['at'] > 60:
        rows = []
        for row in c.execute("SELECT id, origin, created, content FROM lab_packs WHERE owner IS NULL"):
            p = json.loads(row['content'])
            if p['id'] not in SUPERSEDED:
                rows.append(({'id': row['id'], 'origin': row['origin'], 'created': row['created']}, p))
        _PACKS.update(key=key, at=time.time(), rows=rows)
    hidden = () if with_hidden else __import__('console_ops').hidden_packs(c)
    retired = (lambda p: False) if with_hidden else __import__('daily_service').retired  # 今日热点 news: paused, kept, not shown
    return [rp for rp in _PACKS['rows'] if (not level or cefr(rp[1]) == level) and rp[0]['id'] not in hidden and not retired(rp[1])]


_TOKENS = {}


def _tokens(p):
    """Lower-case words of a pack's text, cached: matching a learner's saved words against every material."""
    t = _TOKENS.get(p['id'])
    if t is None or t[0] is not p:
        t = _TOKENS[p['id']] = (p, set(WORD.findall(p['body'].lower())))
    return t[1]


def profile(c, uid):
    if not uid:
        return None
    r = c.execute('SELECT * FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
    if not r:
        return None
    return {'level': r['level'], 'goal': r['goal'], 'goals': _goals(r['goals'] if 'goals' in r.keys() else None, r['goal']),
            'themes': json.loads(r['themes']), 'minutes': r['minutes'], 'minutes_set': bool(r['minutes_set']) if 'minutes_set' in r.keys() else True,
            'voice': r['voice'] if r['voice'] in VOICES else 'us-f', 'weekly_goal': r['weekly_goal'] if 'weekly_goal' in r.keys() else 4,
            'exam': r['exam'] if 'exam' in r.keys() else None, 'exam_date': r['exam_date'] if 'exam_date' in r.keys() else None,
            'target': r['target'] if 'target' in r.keys() else None, 'level_source': (r['level_source'] if 'level_source' in r.keys() else None) or 'self',
            'accent': r['accent'] if 'accent' in r.keys() and r['accent'] in ACCENTS else 'green',
            'today_view': r['today_view'] if 'today_view' in r.keys() and r['today_view'] in TODAY_VIEWS else 'list',
            'today_order': _today_order(r['today_order'] if 'today_order' in r.keys() else None),
            'lang': r['lang'] if 'lang' in r.keys() and r['lang'] in LANGS else 'zh',
            'prefs': _prefs(r['prefs'] if 'prefs' in r.keys() else None),
            'personalize': bool(r['personalize']) if 'personalize' in r.keys() else True,
            **(_identity(r) if phase1() else {}),
            **({'exam_target': __import__('exam_sprint').target_of(r)} if ielts() else {})}


# ---------- 你现在是…… (路径 × 场景 第一期 1a; the user, 2026-12-01; D2's notes) ----------
# Who the learner is, to give them a path that fits: optional, 「不想说」 keeps nothing. For a university student the
# 年级段 chosen and the day it was chosen (D2: no year of entry): 大一–大四 move up one each 1 September, 研究生 stays;
# a year past 大四 it is no longer known (identity and grade read as not said, and the learner may choose again).
# Nothing finer is asked (no school, class or city; nothing more for 中学生), and none of it goes to teachers, the
# console, or anything but the paths.
IDENTITIES = {'tem': '英语专业大学生', 'college': '其他专业大学生', 'work': '已工作', 'school': '中学生'}
GRADES = {1: '大一', 2: '大二', 3: '大三', 4: '大四', 5: '研究生'}


def school_year(now=None):
    """The school year now (Beijing time): it begins in September."""
    d = datetime.datetime.fromtimestamp(now or time.time(), TZ).date()
    return d.year if d.month >= 9 else d.year - 1


def _identity(r, now=None):
    """{identity, grade} now: the 年级段 moved up one for each September since it was chosen (大一–大四)."""
    keys = r.keys()
    ident = r['identity'] if 'identity' in keys and r['identity'] in IDENTITIES else None
    grade = r['grade'] if 'grade' in keys and ident in ('tem', 'college') and r['grade'] in GRADES else None
    if grade and grade <= 4 and r['grade_set']:
        try:
            d = datetime.date.fromisoformat(r['grade_set'])
            grade += school_year(now) - (d.year if d.month >= 9 else d.year - 1)
        except ValueError:
            pass
        if grade > 4:  # past 大四: not known any more
            return {'identity': None, 'grade': None}
    return {'identity': ident, 'grade': grade}


def put_identity(c, uid, ident, grade, now=None):
    """Keep 你现在是…… (ident in IDENTITIES or None, grade 1–5 for the two kinds of university student, with today's
    date); no commit."""
    ident = ident if ident in IDENTITIES else None
    grade = grade if ident in ('tem', 'college') and type(grade) is int and grade in GRADES else None
    day = datetime.datetime.fromtimestamp(now or time.time(), TZ).date().isoformat() if grade else None
    was = c.execute('SELECT identity FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
    c.execute('UPDATE next_profiles SET identity=?, grade=?, grade_set=?, updated=? WHERE user_id=?', (ident, grade, day, time.time(), uid))
    if was and was[0] != ident:  # another identity is another route: the stage picked on the old one goes (ability_radar path)
        c.execute('UPDATE next_profiles SET path_stage=NULL WHERE user_id=?', (uid,))


def set_identity(c, uid, data, now=None):
    """POST /api/next/identity {identity: IDENTITIES or null (不想说), grade: 1–5}: on the 内测版 only (phase1). check_age:
    中学生 chosen with an age band of 18 or over, so the page asks to check it (D2)."""
    if not phase1():
        return PHASE1_OFF
    ident = data.get('identity')
    if ident is not None and ident not in IDENTITIES:
        return {'error': '没有这个选项'}, 400
    if not c.execute('SELECT 1 FROM next_profiles WHERE user_id=?', (uid,)).fetchone():
        return {'error': '请先设置学习目标和水平'}, 400
    put_identity(c, uid, ident, data.get('grade'), now)
    c.commit()
    out = _identity(c.execute('SELECT * FROM next_profiles WHERE user_id=?', (uid,)).fetchone(), now)
    age = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    out['check_age'] = out['identity'] == 'school' and bool(age) and 'age_band' in age.keys() and age['age_band'] == '18+'
    return out, 200


def _goals(raw, goal):
    """The learner's goals, the main one (goal) first; an account from before more than one could be chosen: [goal]."""
    try:
        kept = json.loads(raw) if raw else []
    except ValueError:
        kept = []
    rest = [g for g in kept if isinstance(g, str) and g in GOALS and g != goal] if isinstance(kept, list) else []
    return ([goal] if goal in GOALS else []) + list(dict.fromkeys(rest))[:MAX_GOALS - 1]


def _prefs(raw):
    """The 使用习惯 kept for this account: only known keys with known values (nothing set: an empty object)."""
    try:
        d = json.loads(raw or '{}')
    except ValueError:
        return {}
    return {k: v for k, v in d.items() if k in PREFS and v in PREFS[k]} if isinstance(d, dict) else {}


def zh_help(prof):
    """中文辅助 on for this learner (我的 → 使用习惯, or chosen with 「我是零基础，从头开始」)."""
    return ((prof or {}).get('prefs') or {}).get('zh') == 'on'


def follows_records(prof):
    """Whether what is recommended may follow the learner's records (按我的学习记录推荐): yes unless the learner switched
    it off in 我的 → 设置. Off: texts by the level the learner chose, featured first, the newest first; nothing picked
    from their records (个保法第二十四条: an option not aimed at the person). A guest has no records to follow anyway."""
    return not (prof and prof.get('personalize') is False)


def set_personalize(c, uid, data):
    """POST /api/next/personalize {on: bool}."""
    on = data.get('on')
    if type(on) is not bool:
        return {'error': '参数不正确'}, 400
    if not c.execute('UPDATE next_profiles SET personalize=?, updated=? WHERE user_id=?', (int(on), time.time(), uid)).rowcount:
        return {'error': '请先设置学习目标和水平'}, 400
    c.commit()
    return {'personalize': on}, 200


BANDS = ('A2', 'B1', 'B2', 'C1')
# 想达到什么水平: what each target means, and the one suggested for an exam or a goal (the page marks it 推荐)
# in plain words (PRODUCT-CHANGES 3, 2026-11-27: a learner new to English could not read the codes)
TARGETS = {'A2': '能看懂简单句子', 'B1': '能读日常短文', 'B2': '能读一般文章、开会交流', 'C1': '能读专业和长文章'}
TARGET_FOR = {'zk': 'A2', 'gk': 'B1', 'cet4': 'B1', 'cet6': 'B2', 'ky': 'B2', 'tem4': 'B2', 'tem8': 'C1', 'ielts': 'B2',
              'daily': 'B1', 'work': 'B2', 'abroad': 'B2', 'media': 'B2', 'interest': 'B1', 'exam': 'B1'}
GOAL_HINT = {'exam': '中考到考研、专四专八、雅思', 'daily': '出门、聊天、看懂身边的英文', 'work': '邮件、会议、写报告',
             'abroad': '上课、租房、办事', 'media': '不看字幕也能跟上', 'interest': '没有具体目标，想慢慢学'}


def below(target):
    """Untested, materials start one band below the target (A2 stays A2)."""
    return BANDS[max(0, BANDS.index(target) - 1)] if target in BANDS else 'B1'


def save_profile(c, uid, data):
    """The learner's settings. 选方向和目标 sends goal, target and (for 考试) exam and exam_date, with no level: the level
    is then one band below the target until a test says more (level_source 'guess'). Fields left out keep what was saved."""
    old = profile(c, uid) or {}
    target = data.get('target') if data.get('target') in BANDS else old.get('target')
    level, source = data.get('level'), data.get('level_source')
    if level in LEVELS:
        source = source if source in ('self', 'placed', 'guess') else 'self'
    elif data.get('target') in BANDS:
        level, source = below(target), 'guess'
    else:
        return {'error': '请选择水平'}, 400
    # 学英语为了什么: up to MAX_GOALS, the first the main one. Sent as goals (选方向和目标 since 2026-11-26) or, by an older
    # page, as goal alone: then the others chosen before stay behind it.
    picked = [g for g in data.get('goals') or [] if g in GOALS] if isinstance(data.get('goals'), list) else []
    picked = list(dict.fromkeys(picked))[:MAX_GOALS]
    goal = picked[0] if picked else data.get('goal') if data.get('goal') in GOALS else old.get('goal') or 'daily'
    goals = picked or [goal] + [g for g in old.get('goals') or [] if g != goal][:MAX_GOALS - 1]
    themes = [t for t in (data.get('themes') or []) if t in THEMES][:6] if 'themes' in data else old.get('themes') or []
    minutes = data.get('minutes') if data.get('minutes') in MINUTES else old.get('minutes') or 10
    # 每天大概多久 counts as chosen when it is sent, unless the page sends the profile back as it had it (minutes_set false:
    # 用 A2 开始学, 换到 B2 post {...profile}); left out, what was there stays (a new profile: not chosen, 10 meanwhile)
    minutes_set = (data.get('minutes') in MINUTES and data.get('minutes_set') is not False) or bool(old.get('minutes_set'))
    voice = data.get('voice') if data.get('voice') in VOICES else old.get('voice', 'us-f')
    sp = __import__('exam_sprint')
    if 'exam' in data and data.get('exam') and data.get('exam') not in sp.available():
        return {'error': '没有这个考试'}, 400
    now = time.time()
    c.execute('''INSERT INTO next_profiles(user_id, level, goal, goals, themes, minutes, created, updated, voice, target, level_source, minutes_set) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET level=excluded.level, goal=excluded.goal, goals=excluded.goals, themes=excluded.themes,
      minutes=excluded.minutes, updated=excluded.updated, voice=excluded.voice, target=excluded.target, level_source=excluded.level_source,
      minutes_set=excluded.minutes_set''',
              (uid, level, goal, json.dumps(goals), json.dumps(themes), minutes, now, now, voice, target, source, int(minutes_set)))
    # 每周目标 (r28 第 6 段): 选方向和目标 asks how many days a week (2–7); a new learner who leaves it gets 5 days when
    # preparing for an exam, 4 otherwise. A change keeps the weeks before at the goal they had (progress_service).
    wg = data.get('weekly_goal')
    wg = wg if type(wg) is int and 2 <= wg <= 7 else None if old else 5 if 'exam' in goals else 4
    if wg and wg != (old.get('weekly_goal') or 4):
        if old:
            __import__('progress_service').goal_changed(c, uid, old.get('weekly_goal') or 4, wg)
        c.execute('UPDATE next_profiles SET weekly_goal=? WHERE user_id=?', (wg, uid))
    # 你现在是…… in the same call (选方向和目标 and its steps; a guest's choices at sign-in), on the 内测版 only
    if phase1() and 'identity' in data:
        put_identity(c, uid, data.get('identity'), data.get('grade'))
    # the exam goal (考试冲刺) in the same call, when it changed (an exam whose date has passed does not block other settings)
    if 'exam' in data and ((data.get('exam') or None), (data.get('exam_date') or None)) != (old.get('exam'), old.get('exam_date')):
        out, code = sp.set_goal(c, uid, {'exam': data.get('exam') or '', 'date': data.get('exam_date') or '',
                                         **({'target': data['exam_target']} if 'exam_target' in data else {})})
        if code != 200:
            c.commit()
            return out, code
    elif ielts() and 'exam_target' in data and sp.target_changed(data['exam_target'], old.get('exam_target')):  # 雅思目标分 alone
        out, code = sp.set_target(c, uid, data['exam_target'])
        if code != 200:
            c.commit()
            return out, code
    c.commit()
    # 选方向和目标 with an exam and no word plan yet: one is made on the exam's book, 10 new words a day (the page says so;
    # 单词 → 背词计划 changes it). A guest's choices reach here at sign-in, so the plan comes then.
    import vocab_service as vs
    made, exam = None, (profile(c, uid) or {}).get('exam')
    if data.get('exam') and exam and exam in vs.book_words() and not vs.plan(c, uid):
        vs.save_plan(c, uid, {'book': exam, 'daily_new': 10, 'retention': 0.9})
        made = {'book': exam, 'title': vs.book_title(exam), 'daily_new': 10}
    return {'profile': profile(c, uid), 'plan_made': made}, 200


def set_voice(c, uid, data):
    voice = data.get('voice')
    if voice not in VOICES:
        return {'error': '声音不正确'}, 400
    if c.execute('UPDATE next_profiles SET voice=?, updated=? WHERE user_id=?', (voice, time.time(), uid)).rowcount:
        c.commit()
    return {'voice': voice}, 200


def _today_order(raw):
    """The learner's order of 今日's blocks: every key once; a key added later goes where the default has it."""
    try:
        got = [k for k in json.loads(raw) if k in TODAY_KEYS] if raw else []
    except (TypeError, ValueError):
        got = []
    got = list(dict.fromkeys(got))
    for k in TODAY_KEYS:
        if k not in got:
            got.insert(min(TODAY_KEYS.index(k), len(got)), k)
    return got


def set_today_view(c, uid, data):
    """POST /api/next/today-view {view: 'list' | 'cards', order: [TODAY_KEYS…]}: 今日的样子 (the switch on 今日, or 我的 →
    使用习惯) and its order (调整顺序 on 今日), either or both. The order must name every block once."""
    v, order = data.get('view'), data.get('order')
    if v is None and order is None:
        return {'error': '参数不正确'}, 400
    if v is not None and v not in TODAY_VIEWS:
        return {'error': '没有这种样子'}, 400
    if order is not None and (not isinstance(order, list) or sorted(order) != sorted(TODAY_KEYS)):
        return {'error': '顺序不正确'}, 400
    if not c.execute('SELECT 1 FROM next_profiles WHERE user_id=?', (uid,)).fetchone():
        return {'error': '请先设置学习目标和水平'}, 400
    if v is not None:
        c.execute('UPDATE next_profiles SET today_view=?, updated=? WHERE user_id=?', (v, time.time(), uid))
    if order is not None:
        c.execute('UPDATE next_profiles SET today_order=?, updated=? WHERE user_id=?', (json.dumps(order), time.time(), uid))
    c.commit()
    p = profile(c, uid)
    return {'today_view': p['today_view'], 'today_order': p['today_order']}, 200
def set_lang(c, uid, data):
    """界面语言: kept with the account, so another phone or computer opens in it too. Before there is a 学习目标 there is
    no profile to keep it in: kept is False and the page hands it over later (07-lang.js)."""
    lang = data.get('lang')
    if lang not in LANGS:
        return {'error': '没有这个语言'}, 400
    kept = c.execute('UPDATE next_profiles SET lang=?, updated=? WHERE user_id=?', (lang, time.time(), uid)).rowcount > 0
    if kept:
        c.commit()
    return {'lang': lang, 'kept': kept}, 200


def set_prefs(c, uid, data):
    """{key: value, …} for 使用习惯 (PREFS): each one checked, the rest of what is kept stays. More than one at a time
    when a phone first hands the account what it had chosen before (07-prefs.js)."""
    if not isinstance(data, dict) or not data or any(k not in PREFS or data[k] not in PREFS[k] for k in data):
        return {'error': '没有这个设置'}, 400
    # read, merge and write as one: two choices a moment apart (复习卡 详细, then 字号 大) are two requests, and on a busy
    # server both read the same old prefs, so the second write dropped the first (the nightly check, 2026-11-27)
    c.commit()  # (nothing of this request left open)
    c.execute('BEGIN IMMEDIATE')
    try:
        r = c.execute('SELECT prefs FROM next_profiles WHERE user_id=?', (uid,)).fetchone()
        if not r:
            c.rollback()
            return {'prefs': {}}, 200  # no 学习目标 yet: the device keeps them until there is a profile
        kept = {**_prefs(r['prefs']), **data}
        c.execute('UPDATE next_profiles SET prefs=?, updated=? WHERE user_id=?', (json.dumps(kept, sort_keys=True), time.time(), uid))
        c.commit()
    except Exception:
        c.rollback()
        raise
    return {'prefs': kept}, 200


def set_accent(c, uid, data):
    accent = data.get('accent')
    if accent not in ACCENTS:
        return {'error': '没有这个主题色'}, 400
    if c.execute('UPDATE next_profiles SET accent=?, updated=? WHERE user_id=?', (accent, time.time(), uid)).rowcount:
        c.commit()
    return {'accent': accent}, 200


def audio_index():
    """{material id: [voices]} and its version. With R2 in use (media.py), from the release's media manifest, so a
    material has narration as soon as it is uploaded; otherwise from audio/index.json, reloaded when it changes.
    audio/index-old.json lists the narration of the older materials (简版, r27 content line). It is a separate file
    because code before it serves only v5 ids: had their entries gone into index.json, an older release would have
    offered narration it then refused to serve."""
    import media
    listed = media.narration()
    if listed is not None:
        return {k: [v for v in vs if v in VOICES] for k, vs in listed.items()}, media.version()
    files = (AUDIO_DIR / 'index.json', AUDIO_DIR / 'index-old.json')
    mtimes = tuple(f.stat().st_mtime if f.exists() else 0 for f in files)
    if not any(mtimes):
        return {}, 0
    if _AUDIO['mtime'] != mtimes:
        index = {}
        for f in files:
            try:
                index.update({k: [v for v in vs if v in VOICES] for k, vs in json.loads(f.read_text()).items()
                              if NARRATION_ID.fullmatch(k)})
            except (OSError, ValueError, AttributeError):
                pass
        _AUDIO['index'] = index
        _AUDIO['mtime'] = mtimes
    return _AUDIO['index'], int(max(mtimes))


def slow_index():
    """{material id: {'s075': [voices], 's060': [voices]}}, from audio/index-slow.json (reloaded when it changes)."""
    f = AUDIO_DIR / 'index-slow.json'
    try:
        mtime = f.stat().st_mtime
    except OSError:
        return {}
    if _SLOW['mtime'] != mtime:
        index = {}
        try:
            for k, v in json.loads(f.read_text()).items():
                if NARRATION_ID.fullmatch(k) and isinstance(v, dict):
                    got = {s: [x for x in v.get(s, []) if x in VOICES] for s in SLOW}
                    index[k] = {s: vs for s, vs in got.items() if vs}
        except (OSError, ValueError, AttributeError):
            index = {}
        _SLOW['index'], _SLOW['mtime'] = index, mtime
    return _SLOW['index']


def audio_file(voice, pid, ext, slow=None):
    """Path of a narration file, or None. Names are validated so nothing outside AUDIO_DIR can be served. slow: 's075' or
    's060', the slower reading of it (the 内测版 only, and only files here: not from R2)."""
    if voice not in VOICES or ext not in ('m4a', 'mp4', 'json') or not NARRATION_ID.fullmatch(pid or ''):
        return None
    if slow:
        if slow not in SLOW or not phase1():
            return None
        f = AUDIO_DIR / slow / voice / (pid + '.' + ('m4a' if ext == 'mp4' else ext))
        return f if f.is_file() else None
    name = pid + '.' + ('m4a' if ext == 'mp4' else ext)  # .mp4 is the same file, for edge caching
    return __import__('media').path(f'{voice}/{name}', AUDIO_DIR / voice / name)  # fetched from R2 when missing here


def _done(c, uid):
    out = {}
    if uid:
        for r in c.execute('SELECT pack, step FROM next_progress WHERE user_id=?', (uid,)):
            out.setdefault(r['pack'], set()).add(r['step'])
    return out


def _titles(pack):
    """(title, title_en) as the page shows them: 全英文界面 (ui_lang) puts the English title first and leaves no second line."""
    en = pack.get('title_en', '')
    return (en, '') if ui_lang.lang() == 'en' and en else (pack['title'], en)


def _card(pack, done=None, extra=None):
    words = len(pack['body'].split())
    title, title_en = _titles(pack)
    first = sentences(pack['body'])[0]
    return {'id': pack['id'], 'title': title, 'title_en': title_en, 'level': cefr(pack), 'theme': pack['theme'],
            'theme_label': THEMES.get(pack['theme'], ''), 'genre': pack.get('genre', ''), 'words': words, 'minutes': max(3, round(words / 30) + 4),
            # the preview: the Chinese summary, or in English mode the text's first sentence
            'preview': ui_lang.L(pack.get('summary_zh') or first[:140], first[:160]), 'preview_en': first[:160],
            'daily': bool(pack.get('daily_day')), 'featured': featured(pack), 'grammar': pack.get('grammar', []),
            'brief': not featured(pack) and not pack.get('daily_day') and not pack.get('imported'),  # 简版: the older, shorter texts
            'ai': not pack.get('imported'),  # 「AI 生成」 on the card: everything Flow wrote is (featured, 简版, 热点); an imported article is the learner's
            'steps': sorted(done or [], key=STEPS.index), **(extra or {})}


# ---------- knowledge graph ----------

def _found(p):
    """{point: [sentences]} for the grammar_more points this material's text shows (worked out once per material)."""
    key = len(p.get('body', ''))
    hit = _GRAMMAR_FOUND.get(p['id'])
    if not hit or hit[0] != key:
        hit = _GRAMMAR_FOUND[p['id']] = (key, GM.examples(p.get('body', '')))
    return hit[1]


def pack_grammar(p):
    """The grammar points a material practises: its own tags, then the further points found in its text."""
    own = list(p.get('grammar', []))
    return own + [n for n in _found(p) if n not in own]


def nodes_meta(c):
    rows = c.execute('SELECT s.id, s.topic, s.title, s.prereq, s.lesson, s.example FROM subskills s ORDER BY s.rowid').fetchall()
    return {r['id']: dict(r) for r in rows}


def state_label(s):
    L = __import__('ui_lang').L
    return L(*STATE_LABEL[s['key']]) + (' · ' + L(*WATCH_LABEL) if s['watch'] else '')


def graph_states(c, uid):
    """Per grammar node: exposure (read), use (wrote), AI flags, evidence, and its status with the words for it (label)."""
    return proved_states(c, uid, __import__('event_service').on())[0]


def proved_states(c, uid, proved=True):
    """(graph_states, grammar_bank.point_states' summary). proved: each point has its state by the new rule too. Once the
    site goes by it (event_service.on) so does status, in the old words, which is what everything that counts or picks
    points reads: solid is 已掌握 (shown as 隔天换题也对 or above, and not 需要巩固), watch 需要巩固, tried any right answer
    short of that; there is no used (a piece written with the point in it does not show it was used)."""
    out, points, on = _old_states(c, uid), None, __import__('event_service').on()
    if proved:
        states, points = GB.point_states(c, uid, graph=out)
        for n, v in out.items():
            v['state'] = s = states[n]
            if on:
                v['status'] = 'watch' if s['watch'] else 'solid' if s['mastered'] else s['key'] if s['key'] in ('untouched', 'met') else 'tried'
    for v in out.values():
        v['label'] = state_label(v['state']) if on and proved else STATUS_LABEL[v['status']]
    return out, points


def _old_states(c, uid):
    meta = nodes_meta(c)
    out = {n: {'node': n, 'met': 0, 'used': 0, 'flags': 0, 'clean': 0, 'evidence': None, 'proof': None} for n in meta}
    if not uid:
        for v in out.values():
            v['status'] = 'untouched'
        return out
    packs = {}
    for r in c.execute("SELECT DISTINCT pack, step FROM next_progress WHERE user_id=? AND step IN ('read','output')", (uid,)):
        packs.setdefault(r['pack'], set()).add(r['step'])
    for r in c.execute('SELECT DISTINCT pack FROM next_easy_reads WHERE user_id=?', (uid,)):  # easy reading counts as reading
        packs.setdefault(r['pack'], set()).add('read')
    if packs:
        q = 'SELECT id, content FROM lab_packs WHERE id IN (%s)' % ','.join('?' * len(packs))
        for r in c.execute(q, list(packs)):
            for n in pack_grammar(json.loads(r['content'])):
                if n in out:
                    out[n]['met'] += 1
                    if 'output' in packs[r['id']]:
                        out[n]['used'] += 1
    for r in c.execute('SELECT node, kind, COUNT(*) n FROM next_node_notes WHERE user_id=? AND created>? GROUP BY node, kind', (uid, time.time() - 30 * 86400)):
        if r['node'] in out:
            out[r['node']]['flags' if r['kind'] == 'flag' else 'clean'] += r['n']
    ev = __import__('event_service')
    for n in out:
        rows = [dict(r) for r in c.execute('SELECT * FROM learning_events WHERE user_id=? AND node=? ORDER BY created,id', (uid, n))]
        if rows:
            sm = ev.summarize(n, rows)
            out[n]['evidence'] = sm['state']
            # how far it is from 已验证: different questions right, and right again on a later day
            out[n]['proof'] = {'right': sm['distinct'], 'need': SOLID_DISTINCT, 'later_day': bool(sm['delayed'] or sm['transfer'])}
    for v in out.values():
        pr = v['proof']
        right = bool(pr) and pr['right'] > 0
        stable = right and pr['right'] >= SOLID_DISTINCT and pr['later_day']
        if v['flags'] > v['clean'] or v['evidence'] == '需要巩固':
            v['status'] = 'watch'
        elif stable:
            v['status'] = 'solid'
        elif right:
            v['status'] = 'tried'
        elif v['used']:
            v['status'] = 'used'
        elif v['met'] or v['evidence']:
            v['status'] = 'met'
        else:
            v['status'] = 'untouched'
    return out


def graph(c, uid, level=None):
    prof = profile(c, uid)
    level = (prof or {}).get('level') or (level if level in LEVELS else 'B1')
    meta = nodes_meta(c)
    states, points = proved_states(c, uid, phase1())
    counts = {}
    for _, p in _public_packs(c):
        for n in pack_grammar(p):
            counts[n] = counts.get(n, 0) + 1
    focus = set(LEVEL_NODES.get(level, meta.keys()))
    due = set(GB.due(c, uid)) if uid else set()
    topics = []
    for tid, tname in TOPICS:
        nodes = [{'id': n, 'title': m['title'], 'prereq': m['prereq'], 'materials': counts.get(n, 0), 'focus': n in focus, 'level': node_level(n), 'due': n in due,
                  'status': states[n]['status'], 'label': states[n]['label'], 'met': states[n]['met'],
                  'used': states[n]['used'], 'flags': states[n]['flags']} for n, m in meta.items() if m['topic'] == tid]
        topics.append({'id': tid, 'title': tname, 'nodes': nodes})
    summary = {k: sum(1 for s in states.values() if s['status'] == k) for k in STATUS_LABEL}
    summary['due'] = len(due)
    GL = __import__('graph_links')
    order = path_order(meta)
    route = [{'band': b, 'nodes': [{'id': n, 'title': meta[n]['title'], 'status': states[n]['status'], 'due': n in due, 'focus': n in focus,
                                    'prereq': meta[n]['prereq']} for n in order if node_level(n) == b]} for b in ('A2', 'B1', 'B2', 'C1')]
    if points:
        for v in [v for t in topics for v in t['nodes']] + [v for b in route for v in b['nodes']]:
            v['state'] = states[v['id']]['state']
    links = {'prereq': [[m['prereq'], n] for n, m in meta.items() if m['prereq'] in meta],
             'confusable': [[a, b] for a, b, _ in GL.CONFUSABLE if a in meta and b in meta]}
    return {'level': level, 'topics': topics, 'summary': summary, 'labels': STATUS_LABEL, 'total': len(meta), 'route': route, 'links': links,
            **({'points': points} if points else {})}


_TOGETHER = {}


def together(c, nid, k=3):
    """The points that turn up in the same materials as this one most often (worked out once per corpus size)."""
    packs = _public_packs(c)
    if _TOGETHER.get('n') != len(packs):
        pairs = {}
        for _, p in packs:
            g = sorted(set(pack_grammar(p)))
            for i, a in enumerate(g):
                for b in g[i + 1:]:
                    pairs[(a, b)] = pairs.get((a, b), 0) + 1
        _TOGETHER.clear(); _TOGETHER.update(n=len(packs), pairs=pairs)
    hits = [(b if a == nid else a, n) for (a, b), n in _TOGETHER['pairs'].items() if nid in (a, b)]
    hits.sort(key=lambda x: -x[1])
    return hits[:k]


def path_order(meta):
    """The order to learn the points in: by level band, and within a band prerequisites first, then topic order."""
    topic_i = {t: i for i, (t, _) in enumerate(TOPICS)}
    out = []
    for band in ('A2', 'B1', 'B2', 'C1'):
        todo = [n for n in meta if node_level(n) == band]
        todo.sort(key=lambda n: (topic_i.get(meta[n]['topic'], 99), list(meta).index(n)))
        placed = set(out)
        group = []
        while todo:
            ready = next((n for n in todo if not meta[n]['prereq'] or meta[n]['prereq'] in placed or meta[n]['prereq'] not in todo), todo[0])
            group.append(ready); placed.add(ready); todo.remove(ready)
        out.extend(group)
    return out


def node_level(nid):
    """The level a point belongs to: the first level that builds it (A2 → C1)."""
    if nid in GM.BY_ID:
        return GM.BY_ID[nid]['level']
    return next((lv for lv in ('A2', 'B1', 'B2', 'C1') if nid in LEVEL_NODES.get(lv, ())), 'B2')


def practice(c, nid, limit=4, uid=None):
    """A round of verification questions on a point: drawn at random from its ten, options shuffled, no answers. uid: the
    内测版 leaves half of them new for the rounds that have no lesson above them."""
    return GB.draw(c, nid, limit, uid=uid, keep=True)


def node_answer(c, uid, data):
    """Check one practice answer on a point's page. Signed in, it is evidence for that point (one per question per
    day, so an answer remembered a day later counts as delayed recall), and a wrong answer goes to the mistake book."""
    qid, choice = data.get('question'), data.get('choice')
    q = c.execute("SELECT id, node, prompt, options, answer, explanation FROM questions WHERE id=? AND status='published' AND node IS NOT NULL",
                  (qid if type(qid) is int else -1,)).fetchone()
    if not q:
        return {'error': '题目不存在'}, 404
    options = json.loads(q['options'])
    if type(choice) is not int or not 0 <= choice < len(options):
        return {'error': '选项不正确'}, 400
    correct = choice == q['answer']
    out = {'correct': correct, 'answer': q['answer'], 'explanation': q['explanation'] or ''}
    if uid:
        now = time.time()
        day = int(now // 86400)
        assisted, kinds = _support(data)
        seen = c.execute('SELECT MAX(created) FROM learning_events WHERE user_id=? AND node=? AND source LIKE ?',
                         (uid, q['node'], f"next-node:{q['id']}:%")).fetchone()[0]
        if seen is not None and seen > now - ANSWER_SEEN_WINDOW:  # its answer was shown with that earlier reply
            assisted, kinds = 1, kinds + ['answer']
        surface = ANSWER_FROM.get(data.get('from'), 'node-page')
        details = {'choice': choice, 'from': surface if surface != 'review-retry' else 'review'}
        if kinds:
            details['support'] = kinds
        # the help it had goes by where the server gave the question out, not by what the page says (G1, 2026-12-15)
        ev, (item, family) = __import__('event_service'), GB.keys(q['id'])
        given = ev.surface_of(c, uid, item, surface) if phase1() else surface
        level = ER.support_level(given, ER.client_level(data))
        ev.record(c, uid, q['node'], f"next-node:{q['id']}:{day}", 'choice', str(q['id']), 'question:' + str(q['id']),
                  int(correct), ev.assisted(c, uid, family, assisted, level, now), 'rule', details, now,
                  **GB.answered(c, uid, q['id'], given, level, now))
        if not correct and surface == 'node-page':  # the rounds (review, mix, exam) already reschedule the point
            __import__('skills_service').add_mistake(c, uid, 'question', q['prompt'], f"gq:{q['id']}", '', '', 'grammar', node=q['node'],
                                                     extra={'options': options, 'answer': q['answer'], 'evidence': q['explanation'] or ''}, commit=False)
        review = GB.schedule(c, uid, q['node'], correct)
        c.commit()
        st = proved_states(c, uid, phase1())[0][q['node']]
        out.update(status=st['status'], label=st['label'], proof=st['proof'], review=review, **({'state': st['state']} if phase1() else {}))
    return out, 200


def node(c, uid, nid, level=None):
    meta = nodes_meta(c)
    if nid not in meta:
        return {'error': '知识点不存在'}, 404
    m = meta[nid]
    prof = profile(c, uid)
    level = (prof or {}).get('level') or (level if level in LEVELS else 'B1')
    states_all = proved_states(c, uid, phase1())[0]
    st = states_all[nid]
    done = _done(c, uid)
    examples, mats = [], []
    for _, p in _public_packs(c):
        if nid not in pack_grammar(p):
            continue
        for k in p.get('knowledge', []):
            if k.get('node') == nid and len(examples) < 40:
                examples.append({'quote': k['quote'], 'explanation': re.split(r'[；;]', k.get('explanation', ''))[0].strip(), 'pack': p['id'],
                                 'level': cefr(p), 'featured': featured(p)})
        if nid in GM.BY_ID and len(examples) < 40:  # sentences found in the text: what the form is, not a claim about this sentence's meaning
            for q in _found(p).get(nid, [])[:1]:
                examples.append({'quote': q, 'explanation': GM.BY_ID[nid]['note'], 'pack': p['id'], 'level': cefr(p), 'featured': featured(p)})
        mats.append(p)
    target = level if level != 'C1' else 'C1'
    mine = set((prof or {}).get('themes') or [])  # the learner's topics first (职场沟通 for a work learner)
    mats.sort(key=lambda p: (0 if cefr(p) == target else 1, 0 if p['theme'] in mine else 1, 0 if featured(p) else 1, 'check' in done.get(p['id'], set()), p['id']))
    examples.sort(key=lambda e: (0 if e['level'] == target else 1, 0 if e['featured'] else 1))
    notes = [dict(r) for r in c.execute('SELECT pack, kind, detail, created FROM next_node_notes WHERE user_id=? AND node=? ORDER BY created DESC LIMIT 6', (uid or -1, nid))]
    prereq = meta.get(m['prereq']) if m['prereq'] else None
    unlocks = [{'id': k, 'title': v['title'], 'status': states_all[k]['status']} for k, v in meta.items() if v['prereq'] == nid]
    GL = __import__('graph_links')
    l1 = GL.L1.get(nid)
    related = {'confusable': [{'id': o, 'title': meta[o]['title'], 'how': how, 'status': states_all[o]['status']} for o, how in GL.confusable(nid) if o in meta],
               'together': [{'id': o, 'title': meta[o]['title'], 'materials': k, 'status': states_all[o]['status']} for o, k in together(c, nid) if o in meta]}
    drill = practice(c, nid, uid=uid)
    __import__('event_service').issue(c, uid, 'node-page', [GB.keys(x['id']) for x in drill])
    return {'id': nid, 'title': m['title'], 'topic': dict(TOPICS).get(m['topic'], m['topic']), 'lesson': m['lesson'], 'example': m['example'],
            'level': node_level(nid), 'focus': nid in set(LEVEL_NODES.get(level, ())), 'page': __import__('content_subskills').page(nid),
            'practice': drill, 'review': GB.review_of(c, uid, nid), **({'state': st['state']} if phase1() else {}),
            'status': st['status'], 'label': st['label'], 'met': st['met'], 'used': st['used'], 'flags': st['flags'],
            'evidence': st['evidence'], 'proof': st['proof'], 'prereq': {'id': prereq['id'], 'title': prereq['title'], 'status': states_all[prereq['id']]['status']} if prereq else None,
            'unlocks': unlocks, 'related': related,
            'l1': {'why': l1[0], 'zh': l1[1], 'wrong': l1[2], 'right': l1[3]} if l1 else None,
            'examples': examples[:6], 'materials': [_card(p, done.get(p['id'])) for p in mats[:6]],
            'notes': [{'pack': n['pack'], 'kind': n['kind'], 'detail': n['detail'], 'created': n['created']} for n in notes]}, 200


# ---------- home & library ----------

def _card_norms(c, uid):
    """(shown text, norm, source) of the learner's saved and studied items; very common book words are left out, and
    so are the book words added today: they were chosen from today's texts, which must not change for having them."""
    if not uid:
        return []
    today = datetime.datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return [(r['text'], r['norm'], r['source']) for r in c.execute(
        "SELECT text, norm, source FROM next_cards WHERE user_id=? AND known=0 AND kind!='unit' AND (source='saved' OR COALESCE(rank, 99999)>3000)"
        " AND NOT (COALESCE(source,'')='book' AND created>=?)", (uid, today))]


def suits_goal(p, goal):
    """Is this text one the learner's 学习目的 reads first (GOAL_PURPOSES)? Only featured texts carry purposes tags."""
    return bool(set(p.get('purposes') or ()) & set(GOAL_PURPOSES.get(goal, ())))


def read_fits(words, minutes, exam=False):
    """Does a text of this many words fit 今天这篇 on a day of these minutes (r28 第 1 段, time_budget.py)? One minute over
    still fits, as the plan packs it. exam: the learner has 考试小练, which takes its minutes out of today's text."""
    import time_budget as tb
    b = tb.budget(minutes, exam=exam)
    return tb.read_minutes(words, b['read_mode']) <= b['read'] / b['texts'] + 1


def mine(c, uid, prof=None):
    """练我自己的材料 on 今日 (r29, the user's pick 2026-11-26): the learner's own article (我的文章) to go on with:
    the one studied most recently and not finished (no 用出来 yet), else the newest not studied yet; with 按我的学习记录推荐
    off, simply the newest. {count, item: {id, title, level, words, steps, started} or None}: None when there is none
    to go on with (none imported, or all finished), and 今日 asks for one."""
    rows = c.execute("SELECT content, created FROM lab_packs WHERE owner=? AND origin='import' ORDER BY created DESC", (uid,)).fetchall()
    packs = [json.loads(r['content']) for r in rows]
    if not packs:
        return {'count': 0, 'item': None}
    done = _done(c, uid)
    if follows_records(prof):
        touched = {r['pack']: r['t'] for r in c.execute(
            'SELECT pack, MAX(created) t FROM (SELECT pack, created FROM next_progress WHERE user_id=? '
            'UNION ALL SELECT pack, created FROM next_step_log WHERE user_id=?) GROUP BY pack', (uid, uid))}
        unfinished = [p for p in packs if 'output' not in done.get(p['id'], set())]
        started = sorted((p for p in unfinished if p['id'] in touched), key=lambda p: -touched[p['id']])
        pick = (started or unfinished or [None])[0]
    else:
        pick = packs[0] if 'output' not in done.get(packs[0]['id'], set()) else None
    if not pick:
        return {'count': len(packs), 'item': None}
    steps = sorted(done.get(pick['id'], set()), key=lambda s: STEPS.index(s) if s in STEPS else len(STEPS))
    body = re.sub(r'\s+', ' ', pick.get('body') or '').strip()
    return {'count': len(packs), 'item': {'id': pick['id'], 'title': pick['title'], 'level': pick.get('cefr') or pick.get('level'),
                                          'words': len(WORD.findall(body)), 'steps': steps, 'started': bool(steps),
                                          'opening': body[:240]}}  # 我的材料's card on 今日 (卡片): its first lines


def featured_left(c, uid, level, done=None):
    """How many of a level's featured texts the learner has not learned yet (every episode of a serial counts).
    今日 says so from seven down (r27 content line); other parts of 今日 can use it too (今日好句 avoids the last few)."""
    done = _done(c, uid) if done is None else done
    return sum(1 for r, p in _public_packs(c, level) if r['origin'] != 'daily' and featured(p) and 'check' not in done.get(p['id'], set()))


def home(c, uid, level=None, themes=None, goal=None, picks_only=False):
    """今日. A guest's level, themes and goal come from the query (kept on the device); goal only ranks today's texts and
    is never written anywhere. Signed in, the profile decides (app.py drops the query). picks_only: just the
    recommended texts' ids, today's first, and nothing that counts or adds words (vocab_service.introduce asks for them,
    and the rest of this function calls it)."""
    prof = profile(c, uid)
    level = (prof or {}).get('level') or (level if level in LEVELS else 'B1')
    themes = (prof or {}).get('themes') or [t for t in (themes or []) if t in THEMES]
    done = _done(c, uid)
    day = _day()
    # 按我的学习记录推荐 switched off (我的 → 设置; D2: off means the ranking reads no records at all, not that it hides
    # the reasons): the level the learner chose, featured first, the newest first. Only an account that switched it off.
    plain = bool(uid) and not follows_records(prof)
    # A serial is recommended one episode at a time: only its next unread episode, never one from the middle.
    serial_next = set() if plain else {s['next'] for s in series_list(c, uid)}
    pool = [(r, p) for r, p in _public_packs(c, level) if r['origin'] != 'daily' and (not p.get('series') or p['id'] in serial_next)]
    learned = lambda p: 'check' in done.get(p['id'], set())
    # What 今日 recommends, tier by tier, until there are three (r27 content line, audit 3.2; the user's choices):
    # this level's featured texts not learned yet; then the next level's (with a word that this level is done); then
    # 精读重学, this level's featured texts again, the longest ago first; only then the older texts (简版); and if even
    # that is empty, anything at this level. C1 has no next level, so it goes straight to 精读重学.
    feat = [rp for rp in pool if featured(rp[1])]
    tiers = [('', [rp for rp in feat if not learned(rp[1])])]
    up = UP_LEVEL.get(level)
    if up:
        tiers.append(('up', [rp for rp in _public_packs(c, up) if rp[0]['origin'] != 'daily' and featured(rp[1]) and not rp[1].get('series')
                             and not learned(rp[1])]))
    last = {}
    if uid and not plain:
        # The latest time each text was learned: the first time (next_progress) or again (next_step_log, since #51)
        last = {r['pack']: r['t'] for r in c.execute(
            "SELECT pack, MAX(created) t FROM (SELECT pack, created FROM next_progress WHERE user_id=? AND step='check' "
            "UNION ALL SELECT pack, created FROM next_step_log WHERE user_id=? AND step='check') GROUP BY pack", (uid, uid))}
    tiers.append(('redo', sorted((rp for rp in feat if learned(rp[1])), key=lambda rp: (last.get(rp[1]['id'], 0), rp[1]['id']))))
    tiers.append(('brief', [rp for rp in pool if not featured(rp[1]) and not learned(rp[1])]))
    tiers.append(('any', pool))
    left = featured_left(c, uid, level, done)
    states = graph_states(c, uid) if uid else {}
    focus = set(LEVEL_NODES.get(level, ())) or None
    meta_titles = {k: v['title'] for k, v in nodes_meta(c).items()}
    saved = [] if plain else _card_norms(c, uid)
    # Ties are broken per day and level, not per account, so signing in does not swap the article a guest was shown.
    seed = lambda p: hashlib.sha256(f"{day}|{level}|{p['id']}".encode()).hexdigest()
    # New grammar counts only once the learner has some (a new account ranks like the guest it was a minute ago).
    personal = bool(uid) and any(v.get('status') != 'untouched' for v in states.values())

    def score(p):
        s, reasons = 0.0, []
        if featured(p):
            s += 3
        if themes and p['theme'] in themes:
            s += 2
        for n in p.get('grammar', []):
            st = states.get(n, {}).get('status', 'untouched')
            if st == 'watch':
                s += 4; reasons.append(f'补一补「{meta_titles.get(n, n)}」')
            elif st in ('met', 'untouched') and (focus is None or n in focus) and personal:
                s += 1.2 if st == 'untouched' else 0.8
                if st == 'untouched' and len(reasons) < 1:
                    reasons.append(f'新知识点「{meta_titles.get(n, n)}」')
        words, body = _tokens(p), None
        hits = []
        for t, n, src in saved:
            if len(n) <= 2:
                continue
            if ' ' not in n and "'" not in n and '-' not in n:
                if n in words:
                    hits.append((t, src))
            else:
                body = body or p['body'].lower()
                if re.search(r'(?<![a-z])' + re.escape(n) + r'(?![a-z])', body):
                    hits.append((t, src))
        if hits:
            t, src = next((h for h in hits if h[1] == 'saved'), hits[0])
            s += min(3, 1.5 * len(hits)); reasons.insert(0, f'你收藏的「{t}」又出现了' if src == 'saved' else f'你在背的「{t}」在这篇里')
        return s, reasons[:2]

    # The first text (计划里的「今天这篇」) suits the learner's 学习目的 when this tier has one (r28 第 5 段); on a short
    # day (15 minutes or less) one that fits the time comes first among those. Two of the three suit the goal when the
    # tier has that many (PRODUCT-CHANGES 1: 工作沟通 at B2 was shown no workplace text); the third is ranked as before,
    # so the day stays varied; no tier is skipped for a goal, and 精读重学 keeps its order (the longest ago first).
    goal = (prof or {}).get('goal') if prof else goal
    goal = goal if goal in GOAL_PURPOSES else None
    minutes = (prof or {}).get('minutes') or 10
    short = bool(prof) and minutes <= 15  # a guest has no day's time: ranked as before
    exam_day = goal == 'exam' and bool(getattr(__import__('exam_service'), 'drill_step', None))  # 考试小练 (r28 第 4 段)
    picks, taken, suited = [], set(), 0
    # switched off: nothing from the records — no grammar to make up, no saved words, no texts left out for being learned
    if plain:
        rows = [rp for rp in _public_packs(c, level) if rp[0]['origin'] != 'daily' and not rp[1].get('series')]
        rows.sort(key=lambda rp: (0 if featured(rp[1]) else 1, -(rp[0]['created'] or 0), rp[1]['id']))
        picks = [_card(p, done.get(p['id']), {'reasons': []}) for _, p in rows[:3]]
        tiers = []
    for kind, rows in tiers:
        if len(picks) >= 3:
            break
        if kind == 'redo':  # the longest ago first, not by score: each text comes round again in turn
            ranked = [(p, []) for _, p in rows]
        else:
            ranked = sorted(((p,) + score(p) for _, p in rows), key=lambda x: (-x[1], seed(x[0])))
            ranked = [(p, reasons) for p, _, reasons in ranked]
            head = []
            if not picks and ranked and (goal or short):
                first = min(range(len(ranked)), key=lambda i: (not (goal and suits_goal(ranked[i][0], goal)),
                                                               short and not read_fits(len(ranked[i][0]['body'].split()), minutes, exam_day), i))
                head = [ranked.pop(first)]
            if goal:  # then the best ranked of this tier that suit the goal, until two of the day's texts do
                need = 2 - suited - sum(suits_goal(p, goal) for p, _ in head)
                lead = [x for x in ranked if suits_goal(x[0], goal) and x[0]['id'] not in taken][:max(0, need)]
                ids = {x[0]['id'] for x in lead}
                ranked = lead + [x for x in ranked if x[0]['id'] not in ids]
            ranked = head + ranked
        for p, reasons in ranked:
            if len(picks) >= 3:
                break
            if p['id'] in taken:
                continue
            taken.add(p['id'])
            suited += bool(goal and suits_goal(p, goal))
            if not picks and goal and kind != 'redo' and suits_goal(p, goal):
                reasons = [GOAL_REASON[goal]] + reasons[:1]
            extra = {'reasons': reasons}
            if kind == 'up':
                extra['reasons'] = [f'这一级的精选学完了，先试试 {up} 的'] + reasons[:1]
            elif kind == 'redo':
                # calendar days in Beijing time, not 24-hour periods: last night's text is 「昨天学过」 this morning
                days = (datetime.date.fromisoformat(_day()) - datetime.date.fromisoformat(_day(last.get(p['id'], time.time())))).days
                when = '今天学过' if days <= 0 else '昨天学过' if days == 1 else f'{days} 天前学过'
                extra = {'reasons': [f'精读重学：{when}' if p['id'] in last else '精读重学'], 'redo': True}
            picks.append(_card(p, done.get(p['id']), extra))
    if picks_only:
        return [p['id'] for p in picks]
    # 今日热点 at the learner's level (r28 第 5 段, audit 7.2): one is written a day and its level goes round A2 → C1
    # (daily_service.plan), so the newest at this level is at most 4 days old; one level below when that day's failed.
    news = None
    dailies = [p for r, p in sorted(_public_packs(c), key=lambda rp: -rp[0]['created'])
               if r['origin'] == 'daily' and r['created'] > time.time() - 4 * 86400]
    below = BANDS[BANDS.index(level) - 1] if level in BANDS and BANDS.index(level) else None
    hot = next((p for p in dailies if cefr(p) == level), None) or next((p for p in dailies if below and cefr(p) == below), None)
    if hot:
        extra = {'source': hot.get('source', ''), 'day': hot.get('daily_day')}
        if goal and suits_goal(hot, goal) and not plain:
            extra['reasons'] = ['和你的目标相关']
        news = _card(hot, done.get(hot['id']), extra)
    resume = None
    if uid:
        for row in c.execute('SELECT pack, MAX(created) t FROM next_progress WHERE user_id=? GROUP BY pack ORDER BY t DESC LIMIT 5', (uid,)).fetchall():
            if 'output' not in done.get(row['pack'], set()):
                pr = _pack_row(c, uid, row['pack'])
                if pr:
                    resume = _card(json.loads(pr['content']), done.get(row['pack']))
                    break
    g = None
    if uid:
        g = {k: sum(1 for s in states.values() if s['status'] == k) for k in STATUS_LABEL}
        g['total'] = len(states)
        watch = [n for n, s in states.items() if s['status'] == 'watch']
        g['watch'] = [{'id': n, 'title': meta_titles.get(n, n)} for n in watch[:3]]
        g['due'] = [{'id': n, 'title': meta_titles.get(n, n)} for n in GB.due(c, uid) if n not in watch][:3]
    # 今日好句 (r27, daily_line.py): a public-domain line or a sentence from a featured text, not today's own article
    line = __import__('daily_line').today(c, None if plain else uid, level, skip={p['id'] for p in picks[:1]})
    out = {'profile': prof, 'level': level, 'level_label': LEVELS[level]['label'], 'today': picks, 'news': news, 'resume': resume, 'line': line,
           'featured_left': left if uid else None, 'level_up': up,
           'stats': stats(c, uid) if uid else None, 'graph': g,
           'announce': __import__('console_ops').current_announcement(c),
           'trial_survey': bool(uid) and __import__('class_service').survey_due(c, uid),  # 公告 from the xmc.hk console, at the top of 今日
           'update': __import__('updates_service').latest(),  # 「语流更新了」 on 今日: the newest release's highlights (updates_service.py)
           'personalized': bool(uid) and not plain,  # 按我的学习记录推荐: whether today's picks followed the records (B8: 今日 shows nothing for it; 我的 → 设置 says it)
           'mine': mine(c, uid, prof) if uid else None,  # 练我自己的材料 (r29): 今日's third row
           'compare': __import__('experiments').state(c, uid) if uid else None}  # 参加效果对比 (我的 → 设置): None = no switch
    # Guests can listen before choosing a goal. Only offer an indexed recording of a public pick.
    if not uid and picks:
        voices, version = audio_index()
        for pick in picks:
            pid = pick['id']
            if pick['ai'] and not pick['daily'] and NARRATION_ID.fullmatch(pid) and voices.get(pid):
                out['guest_sample'] = {'id': pid, 'voice': voices[pid][0], 'version': version}
                break
    if uid and prof:
        import skills_service as sk
        out['sprint'] = __import__('exam_sprint').brief(c, uid)  # 考试冲刺: the exam and its days left, in the plan's header line
        # 选方向和目标: a level guessed from the target, with no test taken yet: 今日 suggests one (ability_radar)
        # (also 「我是零基础，从头开始」: A2 to start with, not measured; 我的 says 还没测, 今日 offers 测词汇量)
        # (第一期, loop.md P1 ②: on the 内测版 it stays while the level is a guess, whatever else was tested; 以后再说 hides it a week)
        out['level_guess'] = prof.get('level_source') == 'guess' and (phase1() or not c.execute('SELECT 1 FROM next_assess WHERE user_id=? LIMIT 1', (uid,)).fetchone())
        out['path'] = sk.daily_path(c, uid, out)
        if phase1():  # 今日 opens on 随身听 in the learner's own part of the day when they are out then (B1's 2c, B5's 1e)
            sd = __import__('vocab_service').scene_default(c, uid)
            if sd:
                out['scene_default'] = sd
        if phase1():  # 路径 (第一期 2d): the stage and how far along, for the line under 今日's button; home.path is the day's plan
            out['route'] = __import__('ability_radar').route_brief(c, uid, states)
            out['class_week'] = __import__('class_service').week_item(c, uid)  # 班级本周练: the teacher's pick, not part of the plan
            out['phrases'] = __import__('say_service').today(c, uid)  # 存的说法 with a question today, not part of the plan either
        out['suggest'] = sk.suggest_level(c, uid)
    return out


def stats(c, uid):
    now = time.time()
    week_start = now - 7 * 86400
    week = [_day(now - i * 86400) for i in range(6, -1, -1)]
    # the last 7 days, each studied or not by the one rule 今日's 这周, 我的, 我的进步 and 班级 all count by
    # (progress_service.study_days: anything learned; signing in or saving a word is not studying)
    days = {d.isoformat(): k for d, k in __import__('progress_service').study_day_kinds(c, uid, now - 8 * 86400).items()}
    # 内测版: a day with only 随身听 counts and says so (「听过」, the user 2026-12-15); the 正式版's days have no such key
    mark = (lambda d: {'heard': days.get(d) == 'heard'}) if phase1() else (lambda d: {})
    import vocab_service
    vocab_service.introduce(c, uid, now)  # today's new words from the learner's word book, so home shows the real task
    # words only (单词 and its badge); 其他复习 apart (练习's badge, review-split-plan.md). Today's share under the word
    # cap, as the review and the 单词 page count it: with the share done, no dot (the owner, 2026-11-26: the review said
    # nothing was due while 「复习单词」 and the 「单词」 tab still had their dot, counted from every word due today)
    vc = vocab_service.counts(c, uid, now, cap=vocab_service.word_cap(c, uid, now))
    oc = vocab_service.other_counts(c, uid, now)
    return {
        'due': vc['due'], 'new': vc['new'], 'minutes': vc['minutes'], 'vocab_plan': bool(vocab_service.plan(c, uid)),
        'other_due': oc['due'], 'other_minutes': oc['minutes'],
        # 底栏「能力」's dot (2026-11-26): the skills measured before and due again (ability_radar.retest_due)
        'radar_due': __import__('ability_radar').retest_due(c, uid, now),
        # every card, mistakes and patterns too: what 「导出我的数据」 writes (account_data.word_book)
        'cards': c.execute('SELECT COUNT(*) FROM next_cards WHERE user_id=? AND ' + vocab_service.ONE_A_LINE, (uid,)).fetchone()[0],
        # words and phrases only: the 单词 page's 「共 N 个」 (B9's audit 第 7 条: 我的 said all cards beside it)
        'word_cards': c.execute('SELECT COUNT(*) FROM next_cards WHERE user_id=? AND ' + vocab_service.WORDS, (uid,)).fetchone()[0],
        'materials_done': c.execute("SELECT COUNT(DISTINCT pack) FROM next_progress WHERE user_id=? AND step='check'", (uid,)).fetchone()[0],
        'reviews_week': c.execute('SELECT COUNT(*) FROM next_reviews WHERE user_id=? AND created>? AND ' + __import__('vocab_service').CARD_REVIEW,
                                  (uid, week_start)).fetchone()[0],
        'week': [{'day': d, 'active': d in days, **mark(d)} for d in week],
        'habit': habit(c, uid, ((profile(c, uid) or {}).get('weekly_goal')) or 4, now),
        'progress': __import__('progress_service').week(c, uid, now),  # 这周进步 at the top of 今日 (r27)
    }


def habit(c, uid, goal, now=None):
    """每周目标: this week's study days (Monday to Sunday, China time) against the learner's goal, the weeks that reached
    their goal in total (weeks: only counts up, a missed day or week takes none away), how many in a row (streak, kept
    for older pages) and last week's result for the Monday notice. A day counts when anything was learned
    (progress_service.study_days: a step of a material, a review, a relisten, easy reading, a practice, a question)."""
    PS = __import__('progress_service')
    now = now or time.time()
    D = datetime.timedelta
    today = datetime.datetime.fromtimestamp(now, TZ).date()
    monday = today - D(days=today.weekday())
    kinds = PS.study_day_kinds(c, uid)
    days = set(kinds)
    count = lambda mon: sum(1 for k in range(7) if mon + D(days=k) in days)
    # 内测版: 随身听 alone counts as a day, marked 「听过」 (progress_service.study_day_kinds)
    mark = (lambda d: {'heard': kinds.get(d) == 'heard'}) if phase1() else (lambda d: {})
    done, last = count(monday), count(monday - D(weeks=1))
    streak, w = 0, monday - D(weeks=1)
    while streak < 52 and count(w) >= goal:
        streak += 1; w -= D(weeks=1)
    # r28 第 6 段: the last two weeks both short of the goal they had, each with some study: suggest the goal the learner
    # actually keeps (at least 2 days), once, on Monday (the page). Weeks reached before stay reached.
    hist, lower = PS._history(c, uid), None
    w1, w2 = last, count(monday - D(weeks=2))
    g1, g2 = (PS._goal_for(hist, (monday - D(weeks=k)).isoformat(), goal) for k in (1, 2))
    if 0 < w1 < g1 and 0 < w2 < g2 and max(2, w1, w2) < goal:
        lower = {'goal': max(2, w1, w2), 'weeks': [w2, w1]}
    return {'goal': goal, 'done': done, 'met': done >= goal, 'streak': streak + (done >= goal), 'monday': monday.isoformat(),
            'weeks': PS.weeks_reached(c, uid, goal, days, monday),
            'days': [{'day': (monday + D(days=k)).isoformat(), 'active': monday + D(days=k) in days, 'today': monday + D(days=k) == today,
                      **mark(monday + D(days=k))} for k in range(7)],
            'last_week': {'done': last, 'met': last >= goal}, 'lower': lower}


def set_weekly_goal(c, uid, data):
    try:
        goal = int(data.get('goal'))
    except (TypeError, ValueError):
        goal = 0
    if not 1 <= goal <= 7:
        return {'error': '每周目标是 1 到 7 天'}, 400
    old = (profile(c, uid) or {}).get('weekly_goal')
    if not c.execute('UPDATE next_profiles SET weekly_goal=?, updated=? WHERE user_id=?', (goal, time.time(), uid)).rowcount:
        return {'error': '请先设置学习目标和水平'}, 400
    if old != goal:  # the weeks before keep the goal they had: a new goal never takes away a week already reached
        __import__('progress_service').goal_changed(c, uid, old, goal)
    c.commit()
    return {'habit': habit(c, uid, goal)}, 200


def library(c, uid, level=None, theme=None, page=1, per=12, featured_only=False):
    done = _done(c, uid)
    rows = _public_packs(c, level if level in LEVELS else None)
    rows = [rp for rp in rows if (not theme or rp[1]['theme'] == theme) and (not featured_only or featured(rp[1]))]
    order = {'A2': 0, 'B1': 1, 'B2': 2, 'C1': 3}
    rows.sort(key=lambda rp: (0 if rp[0]['origin'] == 'daily' else 1, -(rp[0]['created'] if rp[0]['origin'] == 'daily' else 0),
                              0 if featured(rp[1]) else 1, order.get(cefr(rp[1]), 9), rp[1]['id']))
    page = max(1, page)
    return {'total': len(rows), 'page': page, 'per': per, 'themes': THEMES,
            'featured_total': sum(1 for _, p in _public_packs(c) if featured(p)),
            'items': [_card(p, done.get(p['id'])) for _, p in rows[(page - 1) * per: page * per]],
            'series': series_list(c, uid) if page == 1 else []}


def excerpt(c, pid, evidence, around=1):
    """The sentence a question's answer rests on, with one sentence either side: enough of the text to answer it again."""
    row = c.execute('SELECT content FROM lab_packs WHERE id=?', (pid or '',)).fetchone()
    if not row:
        return None
    p = json.loads(row['content'])
    sents = sentences(p.get('body', ''))
    ev = (evidence or '').strip()
    hit = next((i for i, s in enumerate(sents) if ev and ev[:60] in s), None)
    if hit is None:
        words = set(re.findall(r"[a-z']+", ev.lower()))
        scores = [len(words & set(re.findall(r"[a-z']+", s.lower()))) for s in sents]
        hit = max(range(len(sents)), key=scores.__getitem__) if sents and max(scores) >= 3 else None
    if hit is None:
        return None
    lo, hi = max(0, hit - around), min(len(sents), hit + around + 1)
    title = _titles(p)[0] if p.get('title') else ''  # 全英文界面: the English title where the text has one
    return {'text': ' '.join(sents[lo:hi]), 'evidence': ev, 'pack': pid, 'title': title, 'start': lo > 0, 'end': hi < len(sents)}


# ---------- serial stories ----------

def _series_packs(c, sid=None):
    """series id -> its episodes in order (materials whose pack carries a "series" block)."""
    out = {}
    for _, p in _public_packs(c):
        s = p.get('series')
        if isinstance(s, dict) and s.get('id') and (sid is None or s['id'] == sid):
            out.setdefault(s['id'], []).append(p)
    for eps in out.values():
        eps.sort(key=lambda p: p['series'].get('part', 0))
    return out


def _read(steps):
    return 'check' in steps or 'output' in steps


def series_list(c, uid):
    done = _done(c, uid)
    out = []
    for sid, eps in _series_packs(c).items():
        s = eps[0]['series']
        nxt = next((p for p in eps if not _read(done.get(p['id'], set()))), None)
        title, title_en = _titles(s)
        out.append({'id': sid, 'title': title, 'title_en': title_en, 'blurb': s.get('blurb', ''), 'level': cefr(eps[0]), 'of': len(eps),
                    'done': sum(1 for p in eps if _read(done.get(p['id'], set()))), 'next': nxt['id'] if nxt else None,
                    'next_part': nxt['series'].get('part') if nxt else None})
    return out


def series(c, uid, sid):
    eps = _series_packs(c, sid).get(sid)
    if not eps:
        return {'error': '连载不存在'}, 404
    done = _done(c, uid)
    s = eps[0]['series']
    cards = [_card(p, done.get(p['id']), {'part': p['series'].get('part'), 'read': _read(done.get(p['id'], set()))}) for p in eps]
    nxt = next((x for x in cards if not x['read']), None)
    title, title_en = _titles(s)
    return {'id': sid, 'title': title, 'title_en': title_en, 'blurb': s.get('blurb', ''), 'level': cefr(eps[0]), 'of': len(eps),
            'episodes': cards, 'next': nxt['id'] if nxt else None, 'done': sum(1 for x in cards if x['read'])}, 200


def _series_nav(c, p):
    s = p.get('series')
    if not isinstance(s, dict) or not s.get('id'):
        return None
    ids = [x['id'] for x in _series_packs(c, s['id']).get(s['id'], [])]
    i = ids.index(p['id']) if p['id'] in ids else -1
    return {'id': s['id'], 'title': s['title'], 'part': s.get('part'), 'of': len(ids),
            'prev': ids[i - 1] if i > 0 else None, 'next': ids[i + 1] if 0 <= i < len(ids) - 1 else None}


# ---------- material ----------

def _task(pack, level):
    if isinstance(pack.get('task'), dict) and pack['task'].get('prompt'):
        k = next((k for k in pack.get('knowledge', []) if k.get('quote') and pack['task'].get('model', '') in k['quote']), None)
        return {'prompt': pack['task']['prompt'], 'model': pack['task'].get('model', ''), 'hint': (k or {}).get('explanation', '')}
    k = dict((pack.get('knowledge') or [{}])[0])
    # Old explanations end with internal caveats ("阅读不等于已掌握…"); learners only need the first clause.
    k['explanation'] = re.split(r'[；;]', k.get('explanation', ''))[0].strip()
    vocab = [v['term'] for v in pack.get('vocabulary', [])][:3]
    if k.get('quote'):
        model = k['quote']
        if level == 'A2':
            return {'prompt': '仿照下面这句的结构，写一句关于你自己的话。', 'model': model, 'hint': k.get('explanation', '')}
        return {'prompt': '仿照下面这句的结构，写一两句和你自己的经历有关的话。', 'model': model, 'hint': k.get('explanation', '')}
    if vocab:
        return {'prompt': f"用上 {'、'.join(vocab)}，写一两句和你自己有关的话。", 'model': '', 'hint': ''}
    return {'prompt': '挑一个这篇里你喜欢的表达，用它写一两句和你自己有关的话。', 'model': '', 'hint': ''}


def _check_version(questions):
    """The version a round of 理解 answers is kept under: what grading rests on (each prompt, its answer's number and
    text, how many options), so rewording a wrong option (content_v50.distractors_only, rev) neither ends a round nor
    loses the answers given in it (5.11, 2026-12-15). A changed prompt or answer, or another question, still does."""
    key = [[q.get('prompt'), q.get('answer'), (q.get('options') or [None])[q['answer']] if type(q.get('answer')) is int
            and 0 <= q['answer'] < len(q.get('options') or []) else None, len(q.get('options') or [])]
           for q in questions if isinstance(q, dict)]
    return 'v2-' + hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()


def _legacy_check_version(questions):
    """The version before 2026-12-15 (every field of every question): a round begun on it is still taken while its
    questions are as they were, so the change of formula ends nobody's round."""
    return hashlib.sha256(json.dumps(questions, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _shadow_version(body, level=None):
    # Sentence indices only make sense within one revision, even at the same CEFR level.
    return (level or 'original') + '-' + hashlib.sha256(body.encode()).hexdigest()


def _shadow_versions(body, level=None):
    """Every version number that names this text: the current one, and for a text with paragraph breaks the one it had
    before they were added (12-15: the breaks are blank lines where the text had spaces, the words and so the sentences
    the same), so records and open pages carrying the old number keep their text. A reworded text is a new version."""
    now = _shadow_version(body, level)
    old = _shadow_version(body.replace('\n\n', ' '), level)
    return (now,) if old == now else (now, old)


def material(c, uid, pid, level=None, offline=False):
    """offline: also the answers and their evidence, for a copy kept on the phone (the page grades there without a
    connection and sends the answers later, so the mistake book and progress are recorded as usual)."""
    row = _pack_row(c, uid, pid)
    if not row:
        return {'error': '材料不存在'}, 404
    p = json.loads(row['content'])
    prof = profile(c, uid)
    level = (prof or {}).get('level') or (level if level in LEVELS else 'B1')
    hard_rank = LEVELS[level]['hard_rank']
    body = p['body']
    variant = None
    if level != cefr(p):
        v = c.execute('SELECT body, notes FROM next_variants WHERE pack=? AND level=?', (pid, level)).fetchone()
        if v:
            variant = _reading_variant(level, v['body'], json.loads(v['notes']))
    text = variant['body'] if variant else body
    vocab = {v['term'].lower(): v for v in p.get('vocabulary', [])}
    hard = {}
    for w in WORD.findall(text + ' ' + (body if variant else '')):
        key = w.lower()
        if key in hard or key in vocab:
            continue
        hit = above_level(w, hard_rank)
        if hit:
            hard[key] = {'meaning': hit['meaning'][:80], 'rank': hit['rank']}
    qtypes = __import__('content_v50').QUESTION_TYPES
    qs = [{'prompt': q['prompt'], 'options': q['options'], **({'type': qtypes[q['type']]} if q.get('type') in qtypes else {})}
          for q in p.get('questions', [])]
    listen_qs = listen_questions(p)
    done = _done(c, uid).get(pid, set())
    states = graph_states(c, uid)
    meta = nodes_meta(c)
    notes = []
    for k in p.get('knowledge', []):
        n = k.get('node')
        notes.append({'node': n, 'title': meta.get(n, {}).get('title', n), 'quote': k.get('quote', ''),
                      'explanation': re.split(r'[；;]', k.get('explanation', ''))[0].strip() if not featured(p) else k.get('explanation', ''),
                      'status': states.get(n, {}).get('status', 'untouched'), 'label': states[n]['label'] if n in states else STATUS_LABEL['untouched']})
    # two more points found in this text, the learner's level first: the form, shown in one of its sentences
    focus = set(LEVEL_NODES.get((profile(c, uid) or {}).get('level') or level or 'B1', ()))
    found = sorted((n for n in _found(p) if n in meta and n not in {x['node'] for x in notes}), key=lambda n: (n not in focus, GM.BY_ID[n]['level']))
    for n in found[:2]:
        notes.append({'node': n, 'title': meta[n]['title'], 'quote': _found(p)[n][0], 'explanation': GM.BY_ID[n]['note'], 'status': states[n]['status'], 'label': states[n]['label']})
    title, title_en = _titles(p)
    # its questions are given here (G1 batch 2); a copy for the phone counts only as sent (event_service.expose)
    __import__('event_service').issue(c, uid, 'offline' if offline else 'check', __import__('practice_service').items(p))
    return {'id': p['id'], 'title': title, 'sentence_zh': sentence_zh(c, p['id'], level, sentences(text) + (sentences(body) if variant else [])), 'title_en': title_en, 'summary_zh': p.get('summary_zh', ''),
            'level': cefr(p), 'theme': p['theme'], 'theme_label': THEMES.get(p['theme'], ''), 'genre': p.get('genre', ''),
            'source': p.get('source', ''), 'daily_day': p.get('daily_day'), 'featured': featured(p),
            'shadow_version': _shadow_version(body), 'shadow_alias': list(_shadow_versions(body)[1:]),
            'sentences': variant['sentences'] if variant else sentences(text), 'original_level': cefr(p), 'original': sentences(body) if variant else None,
            'breaks': line_starts(body), 'paras': paragraph_starts(body),  # of the original text (the AI's rewrite is one paragraph)
            'auto_paras': auto_paragraph_starts(body) if p.get('imported') else [],  # 自动分段: an imported block of text only
            'variant': variant, 'vocabulary': list(vocab.values()), 'expressions': p.get('expressions', []), 'hard': hard, 'questions': qs,
            'check_version': _check_version(p.get('questions', [])),
            'check_version_was': _legacy_check_version(p.get('questions', [])),  # a round saved before v2- (12-15) goes on
            'notes': notes, 'task': _task(p, level), 'steps': sorted(done, key=STEPS.index), 'dictation_index': dictation_index(body, p.get('dictation_index')),  # among sentences(body)
            'provenance': [{'title': s['title'], 'url': s['url']} for s in (p.get('provenance') or {}).get('sources', [])][:5],
            'origin': origin(p),
            'mine': __import__('vocab_service').mine_in_text(c, uid, text),
            'preread': __import__('vocab_service').preread(c, uid, hard),
            'speaking_task': p.get('speaking', ''), 'writing_task': p.get('writing', ''), 'imported': bool(p.get('imported')),
            'listen_qs': listen_qs,  # 先盲听: the questions answered by listening, before the text is shown
            'user_level': level, 'can_variant': level != cefr(p) and not variant,
            'audio': {'voices': audio_index()[0].get(p['id'], []), 'version': audio_index()[1],
                      **({'slow': slow_index().get(p['id'], {})} if phase1() else {})}, 'series': _series_nav(c, p),
            **({'answers': [{'answer': q['answer'], 'evidence': q.get('evidence', '')} for q in p.get('questions', [])]} if offline else {})}, 200


# 先盲听 (product-audit input.md 4a, the owner's OK 2026-12-01): from B1 up, 听 first plays the text hidden, and one or two of
# its questions (the gist, then a detail) are answered by listening before the text is shown. They are graded here, as
# listening (next_skill_events: the radar's estimate and 建议换水平); nothing goes to the mistake book (读 asks them again).
LISTEN_FIRST = ('B1', 'B2', 'C1')


def listen_questions(p):
    """Indices of the (at most two) questions 先盲听 asks: the main-idea one, then a detail; else the first two."""
    qs = p.get('questions') or []
    pick = [next((i for i, q in enumerate(qs) if q.get('type') == t), None) for t in ('main', 'detail')]
    pick = [i for i in pick if i is not None] or list(range(min(2, len(qs))))
    return pick[:2]


def _evidence(c, uid, node, source, kind, item, family, format, channel, **more):
    """A listening or speaking answer as learning evidence (event_service.attempt), 内测版 only, as 隐私和数据 says."""
    if uid and phase1():
        __import__('event_service').attempt(c, uid, 'u:' + node, source, kind, item, family, format, channel, **more)


def _material(p):
    return __import__('practice_service').family(p)


def listen_check(c, uid, data):
    row = _pack_row(c, uid, str(data.get('pack', '')))
    if not row:
        return {'error': '材料不存在'}, 404
    p = json.loads(row['content'])
    i, choice = data.get('index'), data.get('choice')
    qs = p.get('questions') or []
    if type(i) is not int or i not in listen_questions(p) or type(choice) is not int or not 0 <= choice < len(qs[i]['options']):
        return {'error': '题目或选项不正确'}, 400
    q = qs[i]
    correct = choice == q['answer']
    skills = __import__('skills_service')
    key = skills.operation(data, 'gist', p['id'], i, choice)
    if key is False:
        return {'error': '记录格式不正确'}, 400
    if uid and not skills.log(c, uid, 'listening', 'gist', 1.0 if correct else 0.0, cefr(p), p['id'], commit=False, op=key[0], fp=key[1], evaluator='rule'):
        return {'error': '这个操作号已经用过'}, 409
    if uid:
        # a repeat of one operation is one answer: the same source, so attempt() keeps the first
        ps = __import__('practice_service')
        _evidence(c, uid, 'listen:' + p['id'], 'listen:' + (key[0] or repr(time.time())), 'gist', f"lq:{p['id']}:{i}",
                  ps.asked(p, i), 'choice', 'tap', correct=correct, evaluator='rule', answer_shown=True,
                  support=ER.support_level('listen', ER.client_level(data)), details=ps.wording(c, uid, p, i, time.time()) if phase1() else None)
        c.commit()
    return {'correct': correct, 'answer': q['answer'], 'evidence': q.get('evidence', '')}, 200


def sentence_zh(c, pid, level, ss):
    """{sentence: Chinese} for the sentences of this text that have a Chinese translation kept already: the one written
    with a sentence's AI 讲解 (next_explains, kept for everyone), this level's first. Nothing is asked of the AI here; a
    sentence with none has no line under it (中文辅助)."""
    want, out = set(ss), {}
    rows = c.execute('SELECT sentence, level, result FROM next_explains WHERE pack=?', (pid,)).fetchall()
    for r in sorted(rows, key=lambda r: r['level'].split('@')[0].split('+')[0] != level):
        if r['sentence'] in want and r['sentence'] not in out:
            try:
                zh = json.loads(r['result']).get('translation')
            except (ValueError, AttributeError):
                zh = None
            if isinstance(zh, str) and zh.strip():
                out[r['sentence']] = zh.strip()
    return out


def _answered_at(data):
    """(when, late): when an answer was given. The page says when it was tapped (at) and when it was sent (sent), both by
    the device's clock, which may be wrong: only the time between them is used (G1-events §4). One from before sent goes
    by at itself. Taken within the same window as a review's (vocab_service._apply_rating); beyond it, or ahead of the
    clock, it counts as given now, late."""
    from relisten_service import AHEAD, LATE_DAYS
    now, at, sent = time.time(), data.get('at'), data.get('sent')
    time_of = lambda x: type(x) in (int, float) and 0 < x < 1e11
    if not time_of(at):
        return now, False
    at += now - sent if time_of(sent) else 0
    return (float(min(at, now)), False) if now - LATE_DAYS * 86400 <= at <= now + AHEAD else (now, True)


def check(c, uid, data):
    row = _pack_row(c, uid, str(data.get('pack', '')))
    if not row:
        return {'error': '材料不存在'}, 404
    p = json.loads(row['content'])
    i, choice = data.get('index'), data.get('choice')
    qs = p.get('questions', [])
    # Older offline queues have no round id. Treat them as one round per question set.
    round_id = data.get('round_id', '')
    if not isinstance(round_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{0,80}', round_id):
        return {'error': '练习编号不正确'}, 400
    # Named rounds have always been issued with a version. Inferring today's version
    # on a retry would give an old answer a second receipt after the questions change.
    version = _check_version(qs)
    if round_id and data.get('check_version') == _legacy_check_version(qs):
        version = data['check_version']  # a round begun before the version became v2- goes on under its own key
    if data.get('check_version', None if round_id else version) != version:
        return {'error': ui_lang.L('材料题目已更新，请刷新后重练。', 'Reading questions changed. Refresh the text and try again.'),
                'code': 'check_version_expired'}, 409
    if type(i) is not int or not 0 <= i < len(qs) or type(choice) is not int or not 0 <= choice < len(qs[i]['options']):
        return {'error': '题目或选项不正确'}, 400
    q = qs[i]
    correct = choice == q['answer']
    result = {'correct': correct, 'answer': q['answer'], 'evidence': q.get('evidence', '')}
    if not uid:
        return result, 200
    import skills_service as sk
    key = (uid, p['id'], version, round_id)
    # The unique insert serializes concurrent submissions. Receipt, score, mistake and progress commit together.
    with c:
        inserted = c.execute('INSERT INTO next_check_answers VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                             (*key, i, choice)).rowcount
        where = 'user_id=? AND pack=? AND version=? AND round_id=?'
        if not inserted:
            prior = c.execute('SELECT choice FROM next_check_answers WHERE ' + where + ' AND idx=?', (*key, i)).fetchone()[0]
            if prior != choice and round_id:
                return {'error': ui_lang.L('本轮已答过这道题，按最先同步成功的答案计分。', 'Already answered. The first answer synced this round counts.'),
                        'code': 'check_already_answered', 'first_correct': prior == q['answer']}, 409
            return result, 200  # old clients may still ask for feedback on a different choice
        assisted, kinds = _support(data)
        level = ER.support_level('check', ER.client_level(data))
        details = {'choice': choice, 'rev': q.get('rev', 1), **({'support': kinds} if kinds else {})}  # rev: which wording was answered
        ps, ev = __import__('practice_service'), __import__('event_service')
        when, late = _answered_at(data) if phase1() else (None, False)  # None: now, as ever
        assisted = ev.assisted(c, uid, ps.asked(p, i), assisted, level, when)  # before answered() puts this reply's answer on record
        more = ps.answered(c, uid, p, i, 'check', level, when)
        if more:  # the 内测版: the wording they were given
            details.update(ps.wording(c, uid, p, i, when), **({'late': 1} if late else {}))
        ev.record(c, uid, 'skill:reading', f"next:{p['id']}:q{i}", 'next-check', p['id'], p['id'], int(correct), assisted, 'rule', details, when, **more)
        # A pre-upgrade retry may already have first-answer evidence but no receipt.
        # A named new round counts again, without converting it to fresh independent evidence.
        score = bool(round_id) or c.execute('SELECT changes()').fetchone()[0]
        if score:
            sk.log(c, uid, 'reading', 'question', 1.0 if correct else 0.0, cefr(p), p['id'], commit=False, at=when)  # one answer, one study day
        if score and not correct:
            sk.add_mistake(c, uid, 'question', q['prompt'], f"q:{p['id']}:{i}", q.get('evidence', ''), '', 'reading', pack=p['id'],
                           extra={'options': q['options'], 'answer': q['answer'], 'evidence': q.get('evidence', ''), 'rev': q.get('rev', 1)}, commit=False)
        if c.execute('SELECT COUNT(*) FROM next_check_answers WHERE ' + where, key).fetchone()[0] == len(qs):
            mark(c, uid, p['id'], 'check', commit=False, at=when)
    return result, 200


def mark(c, uid, pid, step, commit=True, *, at=None):
    if step not in STEPS:
        raise ValueError('步骤不正确')
    when = time.time() if at is None else at
    c.execute('INSERT OR IGNORE INTO next_progress VALUES(?,?,?,?)', (uid, pid, step, when))
    __import__('progress_service').log_step(c, uid, pid, step, now=when)
    if at is not None:
        # An earlier offline day can arrive last. Keep the first receipt within each day.
        day = datetime.datetime.fromtimestamp(when, TZ).date()
        tomorrow = datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time(), TZ)
        c.execute('UPDATE next_progress SET created=? WHERE user_id=? AND pack=? AND step=? AND created>=?',
                  (when, uid, pid, step, tomorrow.timestamp()))
    if commit:
        c.commit()


# ---------- expression bank & review ----------

def _norm(text):
    return ' '.join(re.sub(r"[^\w\s'-]", ' ', text.lower()).split())


def save_card(c, uid, data):
    text = _text(data.get('text', ''), 160, 1)
    if not WORD.search(text):
        return {'error': '请收藏英文单词、短语或句子'}, 400
    meaning = _text(data.get('meaning', '') or '', 300)
    context = _text(data.get('context', '') or '', 600)
    pack = data.get('pack') if isinstance(data.get('pack'), str) and len(data.get('pack')) <= 80 else None
    words = len(WORD.findall(text))
    kind = 'word' if words == 1 else 'sentence' if words >= 7 else 'phrase'
    if not meaning and kind == 'word':
        hit = lookup(text)
        meaning = hit['meaning'][:300] if hit else ''
    norm = _norm(text)
    now = time.time()
    # A word saved today is first reviewed tomorrow (the owner, 2026-11-26, via 语流 B1): it was just looked up, a day
    # apart sticks better, and today's word step, once done, stays done however many words are saved after it.
    # A save of a word already there keeps that card's schedule.
    today = datetime.datetime.fromtimestamp(now, TZ).date()
    tomorrow = datetime.datetime.combine(today + datetime.timedelta(days=1), datetime.time(), TZ).timestamp()
    # One statement for a new card and for one already there (its meaning and sentence taken from this save when it
    # brings them), so two saves of one word at once (a double tap, two pages) both answer, with one card: two
    # separate steps let both see no card and the second insert hit UNIQUE(user_id, norm), a 500 (语流 02, 2026-11-25).
    c.execute('INSERT INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due) VALUES(?,?,?,?,?,?,?,?,?) '
              "ON CONFLICT(user_id, norm) DO UPDATE SET meaning=CASE WHEN excluded.meaning!='' THEN excluded.meaning ELSE meaning END, "
              "context=CASE WHEN excluded.context!='' THEN excluded.context ELSE context END, "
              "pack=CASE WHEN excluded.context!='' THEN excluded.pack ELSE pack END",  # the text a new sentence came from
              (uid, text, norm, meaning, context, pack, kind, now, tomorrow))
    # the meaning written by AI (查词's 「让 AI 解释」): kept on the card, so an export can say so; a meaning saved later
    # from elsewhere (the dictionary, the text's own gloss) takes the mark away
    if meaning:
        flag = "json_set(COALESCE(NULLIF(extra, ''), '{}'), '$.ai_meaning', 1)" if data.get('ai') is True else \
            "json_remove(COALESCE(NULLIF(extra, ''), '{}'), '$.ai_meaning')"
        c.execute(f"UPDATE next_cards SET extra={flag} WHERE user_id=? AND norm=? AND COALESCE(source, '')!='mistake'", (uid, norm))
    c.commit()
    row = c.execute('SELECT id, created FROM next_cards WHERE user_id=? AND norm=?', (uid, norm)).fetchone()
    return {'card': card(c, uid, row['id']), 'existing': row['created'] != now}, 200  # this save made it, or it was there


def card(c, uid, cid):
    import vocab_service
    r = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (cid, uid)).fetchone()
    return vocab_service.card_out(r, c=c) if r else None


def cards(c, uid, q='', page=1, per=30, f=''):
    rows = c.execute("SELECT * FROM next_cards WHERE user_id=? AND kind!='unit' ORDER BY created DESC", (uid,)).fetchall()  # units: say_service.kept
    if f == 'mistake':  # 错题本 (练习 → 复习)
        rows = [r for r in rows if r['source'] == 'mistake']
    elif not f:  # the word page's list: what was saved and learned; mistakes have 错题本 (review-split-plan.md)
        rows = [r for r in rows if r['source'] != 'mistake']
    elif f in ('word', 'phrase'):
        rows = [r for r in rows if r['source'] != 'mistake' and (r['kind'] == 'word') == (f == 'word')]
    elif f in ('new', 'learning', 'known'):  # 单词 on a tablet: 待学 / 在学 / 记得 (held 3 weeks, or marked 熟知: card_out's mastered)
        import vocab_service as vs
        held = lambda r: bool(r['known'] or (r['stability'] or 0) >= vs.MASTERED)
        rows = [r for r in rows if r['source'] != 'mistake' and (held(r) if f == 'known' else not held(r) and (r['state'] == 'new') == (f == 'new'))]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r['text'].lower() or ql in r['meaning'].lower() or ql in r['context'].lower()]
    page = max(1, page)
    import vocab_service
    now = time.time()
    items, cache = [], {}
    for r in rows[(page - 1) * per: page * per]:
        out = vocab_service.card_out(r, now, c=c)
        src = vocab_service.card_from(c, r, cache) if f == 'mistake' else None  # 错题本: where each mistake came from (练习记录)
        items.append({**out, 'from': src} if src else out)
    return {'total': len(rows), 'page': page, 'per': per, 'items': items}


def card_index(c, uid, have=''):
    """The learner's own words and expressions in one go, for the iPhone's system search (语流 C1, iOS 专属 7, off by default):
    the app keeps the index on the phone only. Not the mistakes, saved sentences or sentence patterns (练习 → 复习 has those).
    zh is the meaning's first part. v changes whenever the list does: an app that sends the v it holds gets {v, same: true}
    and keeps its index."""
    rows = c.execute("SELECT * FROM next_cards WHERE user_id=? AND kind IN ('word','phrase') AND COALESCE(source,'')!='mistake'"
                     " AND meaning NOT LIKE '句型｜例：%' ORDER BY created DESC LIMIT 5000", (uid,)).fetchall()
    import vocab_service as vs
    def zh(r):
        m = r['meaning'] or ''
        if r['kind'] == 'word' and held_copy(r['norm'], m):
            return ''
        # the system's search list cannot carry the AI mark: a meaning AI wrote is left out there (the dictionary's
        # first sense in its place for a word)
        if vs.meaning_ai(r, m, c):
            hit = dictionary().get(r['norm']) if r['kind'] == 'word' else None
            m = hit['meaning'] if hit and hit['meaning'] else ''
        z = re.split(r'[；;\n]', m, maxsplit=1)[0].strip()
        return z if len(z) <= 40 else z[:39] + '…'
    words = [{'id': r['id'], 'text': r['text'], 'zh': zh(r)} for r in rows]
    v = hashlib.sha1(json.dumps(words, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    return {'v': v, 'same': True} if have and have == v else {'v': v, 'words': words}


def delete_card(c, uid, data):
    unit = c.execute("SELECT norm FROM next_cards WHERE id=? AND user_id=? AND kind='unit'", (int(data['id']), uid)).fetchone()
    if unit:  # a kept line: all its cards and what was recorded on it
        return __import__('say_service').remove(c, uid, {'unit': unit['norm'].split(':', 2)[2]})
    n = c.execute('DELETE FROM next_cards WHERE id=? AND user_id=?', (int(data['id']), uid)).rowcount
    if n:
        c.execute('UPDATE next_reviews SET card=-card WHERE card=? AND user_id=?', (int(data['id']), uid))
        __import__('vocab_service').drop_meets(c, uid, [int(data['id'])])
    c.commit()
    return ({'ok': True}, 200) if n else ({'error': '记录不存在'}, 404)


# ---------- AI ----------

def _level_voice(level):
    return {'A2': '讲解全部用简单的中文，例句用最常见的词。',
            'B1': '讲解用中文，必要时给出英文关键词。',
            'B2': '讲解以中文为主，可以夹带英文术语，关注语气和搭配。',
            'C1': '讲解可以中英结合，关注措辞的细微差别、语域和风格。'}[level]


def _node_list(c):
    return '；'.join(f"{k}={v['title']}" for k, v in nodes_meta(c).items())


def kept_own_sentence(answer, corrected):
    """Whether corrected is the learner's own sentence put right (at least half of its words kept, and not a much
    longer text), not another sentence written in its place, such as one on the lesson's topic in the lesson's pattern."""
    from collections import Counter
    a, b = [w.lower() for w in WORD.findall(answer or '')], [w.lower() for w in WORD.findall(corrected or '')]
    if not a or not b:
        return False
    return sum((Counter(a) & Counter(b)).values()) * 2 >= len(a) and len(b) <= 2 * len(a) + 4


def rewrite(c, uid, data):
    """仿写: the learner's own sentence marked. corrected is that sentence put right with the smallest change, never
    another sentence; better ways to say the same thing go in versions, in the learner's own words and topic; using
    the lesson's pattern is suggested in the summary, not done for them. An answer whose corrected is another sentence
    is asked for once more; if it is still not the learner's sentence, it is not shown (ai_eval.py checks this)."""
    from lab_service import run_job, mtext as clean_text, parse  # model output: cut, not refused, when long
    from chat_service import request_model
    row = _pack_row(c, uid, str(data.get('pack', '')))
    if not row:
        return {'error': '材料不存在'}, 404
    p = json.loads(row['content'])
    level = (profile(c, uid) or {}).get('level') or 'B1'
    answer = _text(data.get('text', ''), 600, 2)
    if len(WORD.findall(answer)) < 2:
        return {'error': '请用英文写至少一个短句'}, 400
    task = _task(p, level)
    valid_nodes = set(nodes_meta(c))
    targets = [n for n in p.get('grammar', []) if n in valid_nodes]
    spec = {'pack': p['id'], 'text': answer, 'level': level}
    learning = {r['norm']: r for r in c.execute("SELECT * FROM next_cards WHERE user_id=? AND kind='word' AND known=0", (uid,))}
    studied = []  # words being learned that the learner chose to use: judging them is a real test of the word
    for w in WORD.findall(answer):
        hit = lookup(w)
        if hit and hit['lemma'] in learning and hit['lemma'] not in studied:
            studied.append(hit['lemma'])
    studied = studied[:6]
    # The fixed part first (rules, the node list, the answer's shape), the learner's level after it: the same opening
    # for every learner, which a model's prompt cache can serve cheaply (百炼's implicit cache needs 1024 tokens or more).
    system = ('你是一位耐心、专业的英语写作教练。'
              '先肯定写得好的地方，再改错，最后给出更好的说法。不要编造学习者没写的内容。'
              '最重要的一条：corrected 只能是学习者自己这句话的最小改动，只改语法、用词、拼写和标点上的错误，保留原来的意思、结构和话题；'
              '绝不能换成另一句话，也不要为了套用本课的句型或话题去改写。没有错误时 verdict 写 natural，corrected 原样返回，changes 为空数组。'
              'versions 是同一个意思的更好说法：用学习者自己的意思和话题来写，不要换成课文的话题；本课的目标表达能自然用上时，可以在其中一个版本里用。'
              '学习者没有用上本课的目标表达时，在 summary 里用' + ai_lang.word() + '提一句可以怎么用，不要替他改写原句。只输出 JSON。'
              '\n全部语法节点（id=名称）：' + _node_list(c) +
              '\n\n输出 JSON，结构：{"verdict":"natural|minor|rewrite","summary":"一句话总评（' + ai_lang.word() + '，先说优点）",'
              '"corrected":"学习者原句的最小改动：只改错误，保留原意和话题，不写新句子（若已正确则原样返回）",'
              '"changes":[{"from":"原文片段","to":"改后片段","why":"' + ai_lang.pick('为什么（简短）', '为什么（简短，英文）') + '","node":"相关语法节点 id，没有就写 null"}],'
              '"versions":[{"label":"更自然","text":"同一个意思的更自然说法","why":"' + ai_lang.pick('和原句的差别', '和原句的差别（英文）') + '"},{"label":"更正式","text":"...","why":"..."},{"label":"更简洁","text":"...","why":"..."}],'
              '"used_well":["学习者用对了的语法节点 id"],'
              '"keep":{"text":"最值得收藏的一个英文表达（短语）","meaning":"中文意思"}}。changes 最多 5 条，没有错误就给空数组。'
              '\n\n学习者的水平是 ' + level + '（' + LEVELS[level]['label'] + '）。' + ai_lang.voice(level, _level_voice(level)) + ai_lang.tail())
    user = ('学习任务（供参考，用来看学习者有没有用上目标表达；不要据此改写学习者的句子）：' + task['prompt'] + ('\n参考句：' + task['model'] if task['model'] else '') +
            '\n材料主题：' + p['title'] + '\n本篇练习的语法节点：' + (', '.join(targets) or '无') +
            '\n学习者写的英文：\n' + answer +
            ('\n\n学习者正在背这些单词，并在上面的句子里用到了：' + '、'.join(studied) + '。请在 JSON 里再加一个字段 '
             '"word_use":[{"word":"单词原形","ok":true,"note":"一句' + ai_lang.word() + '：用法对在哪里，或错在哪里、应该怎么用"}]，逐个判断词义和搭配是否用对。' if studied else ''))

    def convert(raw):
        if not isinstance(raw, dict):
            raise ValueError('bad')
        out = {'verdict': raw.get('verdict') if raw.get('verdict') in ('natural', 'minor', 'rewrite') else 'minor',
               'summary': clean_text(raw.get('summary'), 1, 300, 'summary_empty'), 'corrected': clean_text(raw.get('corrected'), 1, 900, 'corrected_empty'),
               'changes': [], 'versions': [], 'keep': None, 'used_well': []}
        if not kept_own_sentence(answer, out['corrected']):
            raise ValueError('corrected is another sentence')  # asked for once more already (invoke): not shown
        for ch in (raw.get('changes') or [])[:5]:
            if isinstance(ch, dict) and ch.get('to'):
                n = ch.get('node') if ch.get('node') in valid_nodes else None
                out['changes'].append({'from': clean_text(ch.get('from') or '—', 1, 200), 'to': clean_text(ch['to'], 1, 200),
                                       'why': clean_text(ch.get('why') or '—', 1, 300), 'node': n})
        for v in (raw.get('versions') or [])[:3]:
            if isinstance(v, dict) and v.get('text'):
                out['versions'].append({'label': clean_text(v.get('label') or '参考', 1, 20), 'text': clean_text(v['text'], 1, 900), 'why': clean_text(v.get('why') or '', 0, 300)})
        if not out['versions']:
            raise ValueError('no versions')
        if WORD.findall(out['corrected'].lower()) == WORD.findall(answer.lower()) and out['verdict'] != 'natural':
            out['verdict'] = 'minor' if out['changes'] else 'natural'  # nothing was changed: it was right
        out['used_well'] = [n for n in (raw.get('used_well') or []) if n in valid_nodes][:3]
        k = raw.get('keep')
        if isinstance(k, dict) and isinstance(k.get('text'), str) and WORD.search(k['text']) and len(k['text']) <= 160:
            out['keep'] = {'text': k['text'].strip(), 'meaning': str(k.get('meaning') or '')[:200]}
        out['word_use'] = []
        for u in (raw.get('word_use') or []) if studied else []:
            if isinstance(u, dict) and u.get('word') in studied and isinstance(u.get('ok'), bool):
                out['word_use'].append({'word': u['word'], 'ok': u['ok'], 'note': clean_text(u.get('note') or '', 0, 300)})
        return out

    msgs = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]

    def invoke():
        # An answer whose corrected is another sentence (one on the lesson's topic, in its pattern) is asked for once more.
        reply, reason = request_model(msgs)
        try:
            raw = parse(reply)
        except ValueError:
            return reply, reason  # not JSON: reported as before
        fixed = raw.get('corrected') if isinstance(raw, dict) else None
        if not isinstance(fixed, str) or kept_own_sentence(answer, fixed):
            return reply, reason
        return request_model(msgs + [{'role': 'assistant', 'content': reply}, {'role': 'user', 'content':
            '这次的 corrected 不是学习者原句的最小改动，而是另一句话：「' + fixed[:200] + '」。请重新输出完整的 JSON：corrected 只改学习者原句里的错误，'
            '保留原意和话题（没有错误就原样返回，verdict 写 natural）；更好的说法只放进 versions，也用学习者自己的意思。'}])

    def save_records(r, rid):
        now = time.time()
        for ch in r['changes']:
            if ch['node']:
                c.execute('INSERT INTO next_node_notes(user_id,node,pack,kind,detail,created) VALUES(?,?,?,?,?,?)',
                          (uid, ch['node'], p['id'], 'flag', rid + '|' + ch['from'] + ' → ' + ch['to'], now))
        flagged = {ch['node'] for ch in r['changes'] if ch['node']}
        for n in r['used_well']:
            if n not in flagged:
                c.execute('INSERT INTO next_node_notes(user_id,node,pack,kind,detail,created) VALUES(?,?,?,?,?,?)',
                          (uid, n, p['id'], 'clean', rid + '|', now))
        __import__('vocab_service').record_use(c, uid, r.get('word_use') or [], now, commit=False)
        import skills_service as sk
        sk.log(c, uid, 'writing', 'rewrite', {'natural': 1.0, 'minor': 0.7, 'rewrite': 0.35}[r['verdict']], level, p['id'], commit=False)
        __import__('progress_service').note_evidence(c, uid, answer, r['changes'], 'rewrite', rid, data.get('assisted'), now, source=p.get('body', ''))
        __import__('history_service').keep_answer(c, uid, rid, answer)  # 练习记录 「你写的」: the learner's sentence
        sk.mistakes_from_changes(c, uid, r['changes'], answer, 'writing', p['id'], request_id=rid, kind='rewrite', assisted=data.get('assisted'), commit=False)
        mark(c, uid, p['id'], 'output', commit=False)

    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-rewrite', p['id'], 'writing', spec, invoke, convert,
                             mark_replay=True, on_complete=save_records)
    if status == 200:
        r = result['result']
        meta = nodes_meta(c)
        for ch in r['changes']:
            ch['node_title'] = meta.get(ch['node'], {}).get('title') if ch['node'] else None
        r['used_well'] = [n if isinstance(n, dict) else {'id': n, 'title': meta.get(n, {}).get('title', n)} for n in r['used_well']]
    return result, status


def _words(text):
    return [w.lower() for w in WORD.findall(text)]


def compare_words(target, heard):
    """Word-level alignment of what was heard against the sentence: [{'w': word, 'ok': bool}] for each target word."""
    t, h = _words(target), _words(heard)
    n, m = len(t), len(h)
    lcs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            lcs[i][j] = lcs[i + 1][j + 1] + 1 if t[i] == h[j] else max(lcs[i + 1][j], lcs[i][j + 1])
    out, i, j = [], 0, 0
    while i < n:
        if j < m and t[i] == h[j]:
            out.append({'w': t[i], 'ok': True}); i += 1; j += 1
        elif j < m and lcs[i][j + 1] >= lcs[i + 1][j]:
            j += 1
        else:
            out.append({'w': t[i], 'ok': False}); i += 1
    return out


PRON_WEIGHTS = {'accuracy': 0.5, 'fluency': 0.25, 'complete': 0.25}


def pron_score(r):
    """跟读 score of one sentence, 0–100: accuracy and fluency are the AI's estimate from the recording; completeness is
    counted here (the words of the sentence found in what it heard). With a local score kept (r['local'], the 内测版:
    pron_score.py) the accuracy is the local model's, steadier than the AI's estimate. None when there is no accuracy
    or the AI heard none of the sentence (then there is nothing to score)."""
    local = r.get('local') if isinstance(r.get('local'), dict) and isinstance(r['local'].get('total'), int) else None
    accuracy = local['total'] if local else r.get('accuracy')
    if accuracy is None or not r.get('words') or not r.get('matched'):
        return None
    complete = round(100 * r['matched'] / len(r['words']))
    parts = {'accuracy': accuracy, 'fluency': r.get('fluency_score') if r.get('fluency_score') is not None else 72, 'complete': complete}
    return {**parts, 'total': round(sum(PRON_WEIGHTS[k] * v for k, v in parts.items()))}


LOCAL_GRACE = 1.0  # seconds the AI's result still waits for a long sentence's local score


def local_pron(raw_audio, text):
    """发音打分，本地模型 (pron_score.py; FLOW_PRON_LOCAL=1, the 内测版 first), started alongside the AI and read with the
    returned get(): the local score, or None (off, too slow, failing: the AI's estimate alone, as before). None when off."""
    import pron_score as ps
    if not ps.enabled():
        return None
    box = {}
    t = threading.Thread(target=lambda: box.update(r=ps.score(raw_audio, text)), daemon=True)
    t0 = time.time()
    t.start()

    def get(full=False):
        # full (the early 'local' event): as long as the client may take, a long sentence up to LONG_CAP (#804).
        # Otherwise (the AI's result): until the usual FLOW_PRON_TIMEOUT from the start and then GRACE more (or GRACE
        # once the AI has answered, if that is later): a 10 s sentence's local score comes 0.3–0.7 s after a quick AI (A1 12-10, b294),
        # and the result keeps the steadier local accuracy for 1 s at most, never 7–9 s (#806).
        t.join((ps.LONG_CAP + 1.0) if full else max(0.0, t0 + ps._timeout() - time.time()) + LOCAL_GRACE)  # added, not max(): #809 never waited past 4 s (A1, b297)
        return box.get('r')
    return get


def _local_early(get, sentence):
    """口语提速: a page that reads the answer as events gets the local score the moment it is made ('local': the accuracy and
    the sounds read wrong), before the AI's answer; nothing is sent when there is no local score or no event stream."""
    import ai_stream
    send = getattr(ai_stream.LOCAL, 'callback', None) if ai_stream.named() else None
    if not (get and send):
        return

    def run():
        try:
            loc = local_summary(get(full=True))
            if loc:
                send({'event': 'local', 'data': {'total': loc['total'], 'bad': loc['bad'], 'sentence': sentence}})
        except Exception:  # the AI's answer carries the score as before
            pass
    threading.Thread(target=run, daemon=True).start()


def local_summary(local):
    """What a result keeps of a local score (so 练习记录 shows the same later): the total and the sounds read wrong
    ({w, ph, heard}: the sentence's word, the phone, what it sounded like). None when there is no score."""
    if not isinstance(local, dict) or not isinstance(local.get('total'), int):
        return None
    import pron_score as ps
    english = {x for v in ps.IPA.values() for x in v}  # the model's vocabulary has other languages' tokens (i5, tɕh, <unk>)
    bad = [{'w': str(w.get('w', '')).lower(), 'ph': p.get('ph', ''), 'heard': p.get('heard') if p.get('heard') in english else ''}
           for w in local.get('words') or [] for p in w.get('phones') or [] if not p.get('ok')]
    return {'total': max(0, min(100, local['total'])), 'bad': bad[:8]}


SHOWN_AS = {'ɹ': 'r', 'ɛ': 'e'}  # how the site writes these sounds (发音入门: /r/, /e/)
NO_LOCAL_NOTE = ('AH', 'ER')  # stress is dropped before scoring: /ʌ/ or /ə/, /ɜː/ or /ɚ/ cannot be told apart, so not named


def local_sounds(loc, words, titles):
    """要练的音 from a local score, for these words only (the owner's rule, 2026-12-01: a word the transcript shows went
    wrong), at most 3, each linked to its 发音入门 set when there is one. The note names the sound that was off or
    missing; it does not say what it sounded like (the word may not have been said at all)."""
    import pron_score as ps, sounds as snd
    out, seen = [], set()
    for b in loc['bad']:
        if b['w'] not in words or b['ph'] in seen or b['ph'] in NO_LOCAL_NOTE:
            continue
        ipa = (ps.IPA.get(b['ph']) or [''])[0]
        if not ipa:
            continue
        seen.add(b['ph'])
        ipa = SHOWN_AS.get(ipa, ipa)
        sid = next((x['id'] for x in snd.SETS if ipa in x.get('sounds', ())), '')
        note = f'/{ipa}/ in “{b["w"]}” was off or missing' if ai_lang.en() else f'{b["w"]} 里的 /{ipa}/ 没读准，或者没读出来'
        out.append({'sound': f'/{ipa}/', 'word': b['w'], 'note': note, 'set': sid if sid in titles else '', 'set_title': titles.get(sid, ''), 'local': True})
        if len(out) == 3:
            break
    return out


def shadow(c, uid, data):
    """Shadowing: the learner reads one sentence aloud; AI transcribes it and points out what to fix."""
    from lab_service import run_job, mtext as clean_text, mheard, audio_enabled, Shape, mnum  # model output: lenient
    from chat_service import request_model
    from audio_validation import validate_audio
    if not audio_enabled():
        return {'error': 'AI 听录音暂未开启，可以先用「对比回放」自己听'}, 503
    quote = __import__('daily_line').sentence_of(data)  # 今日好句 (r27): a public-domain line, by its id
    version = data.get('shadow_version')
    variant = data.get('variant_level')
    if quote:
        sentence, pid, i, lvl = quote, None, str(data.get('quote')), None
    else:
        row = _pack_row(c, uid, str(data.get('pack', '')))
        if not row:
            return {'error': '材料不存在'}, 404
        p = json.loads(row['content'])
        pid, lvl, body = p['id'], cefr(p), p['body']
        stale = {'error': '跟读版本已变化，请先回放录音，再刷新材料。', 'code': 'shadow_version'}
        if 'variant_level' in data:
            if not isinstance(variant, str) or variant not in LEVELS or variant == lvl or variant != (profile(c, uid) or {}).get('level'):
                return stale, 409
            saved = c.execute('SELECT body FROM next_variants WHERE pack=? AND level=?', (pid, variant)).fetchone()
            if not saved:
                return stale, 409
            body, lvl = saved['body'], variant
        elif 'shadow_version' not in data:
            # Legacy clients cannot tell us which text is displayed when a rewrite exists.
            level = (profile(c, uid) or {}).get('level') or 'B1'
            if level != lvl and c.execute('SELECT 1 FROM next_variants WHERE pack=? AND level=?', (pid, level)).fetchone():
                return stale, 409
        if ('shadow_version' in data or variant) and version not in _shadow_versions(body, variant):
            return stale, 409
        sents = sentences(body)
        i = data.get('i')
        if type(i) is not int or not 0 <= i < len(sents):
            return {'error': '句子不存在'}, 400
        sentence = re.sub(r'^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+', '', sents[i])
    audio = data.get('audio')
    raw_audio = validate_audio(audio)
    started = {}  # the local score (the 内测版): started with the AI's call, after run_job's checks (quota, replays), once

    def invoke():
        if 'get' not in started:
            started['get'] = local_pron(raw_audio, sentence)
            _local_early(started['get'], sentence)
        return request_model([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}], audio=audio)
    level = (profile(c, uid) or {}).get('level') or 'B1'
    import sounds as snd
    sets = '；'.join(f"{x['id']}（{x['title']}）" for x in snd.SETS)
    system = ('你是英语口语老师，正在听一位中国学习者（' + level + '）跟读一句英文。先忠实转写你实际听到的英文，听不清的部分写 [听不清]，'
              '不要按原句补全。然后只根据录音本身估计发音：accuracy 是发音准确度（0–100：90 以上几乎每个音都准；75–89 个别音不准、不影响听懂；'
              '60–74 有几处明显错音、要仔细听；40–59 很多词读错或含糊；40 以下大部分听不清），fluency_score 是流利度（0–100：语速自然、'
              '停顿在意群之间为高；一词一顿、反复重来为低）。口音本身不扣分，只看别人能不能听清。漏读的词不算进准确度（完整度另算）。'
              '再找出最需要练的音（最多 3 个，只在有把握时写）和其他要注意的地方（漏读、重音、连读、停顿）。只输出 JSON。' + ai_lang.tail())
    user = ('原句：' + sentence + '\n\n发音入门里能练的音（set 填其中一个 id，都不合适就填空字符串）：' + sets +
            '\n\n输出 JSON：{"transcript":"你听到的英文","accuracy":0-100,"fluency_score":0-100,"fluency":"smooth|ok|choppy",'
            '"sounds":[{"sound":"音标，如 /v/","word":"原句中读错这个音的词","note":"' + ai_lang.word() + '：读成了什么、怎么改","set":"发音入门的 id 或空字符串"}],'
            '"issues":[{"word":"原句中的词或短语","note":"' + ai_lang.word() + '：问题和改法"}],"tip":"一句最重要的' + ai_lang.word() + '建议"}。'
            'sounds 最多 3 条，issues 最多 3 条，读得好就给空数组。拼写、连字符、大小写和标点的差别听不出来，不算问题'
            '（noise cancelling 和 noise-cancelling 是一样的）；只写听起来不对的地方。')  # Omni flagged a hyphen on a right reading (2026-11-25)

    def score_of(v):  # 85, "85", "85分", "85%", "8.5/10"
        try:
            return int(round(mnum(v, 0, 100)))
        except Shape:
            return None

    def convert(raw):
        if not isinstance(raw, dict):
            raise ValueError('bad')
        flu = raw.get('fluency') if raw.get('fluency') in ('smooth', 'ok', 'choppy') else 'ok'
        out = {'transcript': mheard(raw.get('transcript'), 600), 'tip': clean_text(raw.get('tip') or '', 0, 300),
               'fluency': flu, 'accuracy': score_of(raw.get('accuracy')), 'fluency_score': score_of(raw.get('fluency_score')), 'issues': [], 'sounds': []}
        if out['fluency_score'] is None and out['accuracy'] is not None:
            out['fluency_score'] = {'smooth': 88, 'ok': 72, 'choppy': 50}[flu]
        said = set(_words(sentence))
        titles = {x['id']: x['title'] for x in snd.SETS}
        # 要练的音 only for a word the transcript shows missed or misread (the owner, 2026-12-01): the model lists sounds
        # on right readings too (on 16 of 16 native ones), and a learner who read it right was told to practise
        missed_words = {w['w'] for w in compare_words(sentence, out['transcript']) if not w['ok']}
        for it in (raw.get('sounds') or [])[:3]:
            if isinstance(it, dict) and it.get('sound') and it.get('note') and _words(str(it.get('word') or ''))[:1] and set(_words(str(it['word']))) <= said and set(_words(str(it['word']))) & missed_words:
                sid = it.get('set') if it.get('set') in titles else ''
                out['sounds'].append({'sound': clean_text(it['sound'], 1, 16), 'word': clean_text(it['word'], 1, 40), 'note': clean_text(it['note'], 1, 200),
                                      'set': sid, 'set_title': titles.get(sid, '')})
        for it in (raw.get('issues') or [])[:3]:
            if isinstance(it, dict) and it.get('word') and it.get('note'):
                out['issues'].append({'word': clean_text(it['word'], 1, 80), 'note': clean_text(it['note'], 1, 300)})
        loc = local_summary(started['get']()) if started.get('get') else None
        if loc:  # kept with the result: the accuracy (pron_score) and, for the words that went wrong, which sound
            out['local'] = loc
            mine = local_sounds(loc, missed_words, titles)
            if mine:
                out['sounds'] = mine
        if pid and version:
            out['shadow_version'] = version
            if variant:
                out['variant_level'] = variant
        out['sentence'], out['i'] = sentence, i  # kept with the result: 练习记录 shows which sentence (material text, not the learner's)
        return out

    spec = {'pack': pid or 'daily-line', 'i': i, 'audio_sha256': hashlib.sha256(raw_audio).hexdigest()}
    if pid and version:
        spec['shadow_version'] = version

    def decorate(r):
        r['words'] = compare_words(sentence, r['transcript'])
        r['matched'] = sum(1 for w in r['words'] if w['ok'])
        r['sentence'] = sentence
        r['score'] = pron_score(r)

    def save_records(r, rid):
        decorate(r)
        import skills_service as sk
        sk.log(c, uid, 'speaking', 'shadow', r['matched'] / max(1, len(r['words'])), lvl, pid, commit=False)
        # the sentence is on the screen while it is read: the text was seen (level 2), a page that says more is believed
        key = f'{pid}:{i}' if pid else f'quote:{i}'
        _evidence(c, uid, 'speak:' + (pid or 'quote'), 'ai:' + rid, 'shadow', 'sp:shadow:' + key,
                  f'sf:{_material(p) if pid else "quote"}:{i}', 'speak', 'speech', support=max(2, ER.client_level(data) or 0))
        if r['score']:
            sk.log(c, uid, 'pronunciation', 'shadow-pron', r['score']['total'] / 100, lvl, pid, commit=False)
        # 错题本 only for what the transcript shows went wrong (the word missed or misread there). On right readings the model
        # still lists sounds and issues (语流 12's check, 2026-11-25: Qwen-Omni on 16 of 16 native readings, Gemini on 5):
        # shown under 要练的音, never filed. A phrase files its missed word, not the whole phrase.
        missed = {w['w'] for w in r['words'] if not w['ok']}
        cards = []
        for it in [{'word': x['word'], 'note': x['sound'] + '：' + x['note']} for x in r.get('sounds') or []] + r['issues']:
            hit = [w for w in _words(it['word']) if w in missed]
            if hit:
                cards.append({'word': it['word'] if len(_words(it['word'])) == 1 else hit[0], 'note': it['note']})
        for it in cards[:2]:
            sk.add_mistake(c, uid, 'sound', it['word'], 'sound:' + _norm(it['word']), it['note'], sentence, 'pronunciation', pack=pid, commit=False)

    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-shadow', pid or 'daily-line', 'speaking', spec,
                             invoke, convert, mark_replay=True, on_complete=save_records)
    if status == 200 and result.get('replayed'):
        decorate(result['result'])
    return result, status


def explain(c, uid, data):
    """AI explanation of one sentence, grounded in the material's knowledge nodes. Cached site-wide per level and language
    (an English page's under 'B1@en', ai_lang.key)."""
    from lab_service import run_job, text as clean_text
    from chat_service import request_model
    row = _pack_row(c, uid, str(data.get('pack', '')))
    if not row:
        return {'error': '材料不存在'}, 404
    refused = __import__('privacy_service').own_text_refused(c, uid, row)  # the learner's own article: as their words
    if refused:
        return refused
    p = json.loads(row['content'])
    prof = profile(c, uid) or {}
    level, zh = prof.get('level') or 'B1', zh_help(prof)
    sentence = _text(data.get('sentence', ''), 600, 2)
    variant = c.execute('SELECT body FROM next_variants WHERE pack=? AND level=?', (p['id'], level)).fetchone()
    if sentence not in p['body'] and not (variant and sentence in variant['body']):
        return {'error': '只能讲解材料里的句子'}, 400
    meta = nodes_meta(c)
    zh = zh and not ai_lang.en()  # (an English page keeps its English explanations)
    key = ai_lang.key(level) + ('+zh' if zh else '')  # 中文辅助's own, kept for those learners
    cached = c.execute('SELECT result FROM next_explains WHERE pack=? AND sentence=? AND level=?', (p['id'], sentence, key)).fetchone()
    if cached:
        return {'result': json.loads(cached['result']), 'cached': True}, 200
    hints = [f"{k['node']}（{meta.get(k['node'], {}).get('title', '')}）：{k['quote']}" for k in p.get('knowledge', []) if k.get('quote') and k['quote'] in sentence]
    system = ('你是英语老师。讲解要短、准、能模仿。只输出 JSON。'
              '\n可用语法节点（id=名称）：' + _node_list(c) +
              '\n\n输出 JSON：{"translation":"自然的中文翻译","structure":"' + ai_lang.pick('一句话拆解句子主干和修饰成分', '一句英文拆解句子主干和修饰成分') + '",'
              '"points":[{"text":"句中原样片段","note":"' + ai_lang.pick('讲解（为什么这样用、语气、搭配）', '英文讲解（为什么这样用、语气、搭配）') + '","node":"相关语法节点 id 或 null"}],'
              '"pattern":{"frame":"可替换的句型框架，如 not A so much as B","example":"用这个框架造的一个新句子"}}。points 2–4 条。'
              '\n\n学习者水平 ' + level + '（' + LEVELS[level]['label'] + '）。' + ai_lang.voice(level, _level_voice(level)) + ai_lang.tail() + ai_lang.zh_help(zh))
    user = ('材料：' + p['title'] + '\n要讲解的句子：' + sentence + ('\n这句关联的语法节点：' + '；'.join(hints) if hints else ''))

    def convert(raw):
        if not isinstance(raw, dict):
            raise ValueError('bad')
        out = {'translation': clean_text(raw.get('translation'), 1, 400), 'structure': clean_text(raw.get('structure') or '', 0, 400), 'points': [], 'pattern': None}
        for pt in (raw.get('points') or [])[:4]:
            if isinstance(pt, dict) and pt.get('text') and pt.get('note'):
                n = pt.get('node') if pt.get('node') in meta else None
                out['points'].append({'text': clean_text(pt['text'], 1, 200), 'note': clean_text(pt['note'], 1, 400), 'node': n,
                                      'node_title': meta[n]['title'] if n else None})
        if not out['points']:
            raise ValueError('no points')
        pt = raw.get('pattern')
        if isinstance(pt, dict) and pt.get('frame'):
            out['pattern'] = {'frame': clean_text(pt['frame'], 1, 160), 'example': clean_text(pt.get('example') or '', 0, 300)}
        return out

    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-explain', p['id'], 'reading', {'pack': p['id'], 'sentence': sentence, 'level': level, **({'zh': True} if zh else {})},
                             lambda: request_model([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]), convert)
    if status != 200:
        return result, status
    c.execute('INSERT OR IGNORE INTO next_explains VALUES(?,?,?,?,?)', (p['id'], sentence, key, json.dumps(result['result'], ensure_ascii=False), time.time()))
    c.commit()
    return {'result': result['result'], 'cached': False, 'remaining': result.get('remaining')}, 200


def _reading_variant(level, body, notes):
    # Rewrite sentence numbers are independent of the source, including in cached versions.
    return {'level': level, 'body': body, 'notes': notes, 'shadow_version': _shadow_version(body, level),
            'shadow_alias': list(_shadow_versions(body, level)[1:]),
            'sentences': sentences(body),
            'breaks': line_starts(body), 'paras': paragraph_starts(body),
            'auto_paras': auto_paragraph_starts(body)}


def variant(c, uid, data):
    from lab_service import run_job
    from chat_service import request_model
    row = _pack_row(c, uid, str(data.get('pack', '')))
    level = data.get('level')
    if not row or level not in LEVELS:
        return {'error': '材料或难度不正确'}, 400
    refused = __import__('privacy_service').own_text_refused(c, uid, row)  # the learner's own article: as their words
    if refused:
        return refused
    p = json.loads(row['content'])
    cached = c.execute('SELECT body, notes FROM next_variants WHERE pack=? AND level=?', (p['id'], level)).fetchone()
    if cached:
        return {**_reading_variant(level, cached['body'], json.loads(cached['notes'])), 'cached': True}, 200
    n = len(p['body'].split())
    lo, hi = {'A2': (max(40, n * 0.6), n * 1.0), 'B1': (n * 0.8, n * 1.2), 'B2': (n * 0.9, n * 1.4), 'C1': (n * 1.0, n * 1.6)}[level]
    lo, hi = int(max(35, lo)), int(min(420, max(hi, lo + 30)))
    system = '你是英语分级读物编辑。只改写语言难度，不增加、不删除事实、人物、数字和观点。只输出 JSON。'
    user = (f'把下面的英文材料改写成 CEFR {level} 难度（{LEVELS[level]["label"]}），{lo}–{hi} 个英文单词，保持段落为一段。'
            + {'A2': '使用最常见的词和短句，避免从句堆叠。', 'B1': '句子长短结合，常见搭配为主。',
               'B2': '可以使用从句、被动和更精确的词。', 'C1': '使用地道、精确、有层次的表达和多样句式，像高质量媒体文章。'}[level]
            + '\n原文：\n' + p['body'] + '\n\n输出 JSON：{"body":"改写后的英文正文","notes":[{"text":"新出现的一个值得学的表达","meaning":"中文意思"}]}，notes 最多 4 条。')

    def convert(raw):
        body = raw.get('body') if isinstance(raw, dict) else None
        if not isinstance(body, str):
            raise ValueError('no body')
        body = ' '.join(body.split())
        words = len(body.split())
        if not (lo * 0.7 <= words <= hi * 1.3) or len(sentences(body)) < 2:
            raise ValueError('length')
        notes = [{'text': str(x.get('text'))[:120], 'meaning': str(x.get('meaning') or '')[:120]}
                 for x in (raw.get('notes') or [])[:4] if isinstance(x, dict) and x.get('text')]
        return {'body': body, 'notes': notes}

    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-variant', p['id'], 'reading', {'pack': p['id'], 'level': level},
                             lambda: request_model([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]), convert)
    if status != 200:
        return result, status
    v = result['result']
    c.execute('INSERT OR IGNORE INTO next_variants VALUES(?,?,?,?,?)', (p['id'], level, v['body'], json.dumps(v['notes'], ensure_ascii=False), time.time()))
    c.commit()
    return {**_reading_variant(level, v['body'], v['notes']), 'cached': False, 'remaining': result.get('remaining')}, 200


# ---------- routing ----------

def meta():
    return {'levels': [{'id': k, 'label': v['label'], 'plain': TARGETS.get(k, ''), 'desc': v['desc'], 'sample': v['sample']} for k, v in LEVELS.items()],
            'goals': [{'id': k, 'label': v} for k, v in GOALS.items()], 'themes': [{'id': k, 'label': v} for k, v in THEMES.items()],
            'minutes': list(MINUTES), 'voices': [{'id': k, 'label': v} for k, v in VOICES.items()],
            'goal_hints': GOAL_HINT, 'targets': [{'id': k, 'label': v} for k, v in TARGETS.items()], 'target_for': TARGET_FOR,
            'exams': [{'id': k, 'short': __import__('exam_sprint').short(k), 'book_title': __import__('vocab_service').book_title(k)}
                      for k in __import__('exam_sprint').available()]}


def get(c, uid, path, q):
    one = lambda k, d='': (q.get(k) or [d])[0]
    if path.startswith('/api/next/recite'):  # 背稿 (recite.py; the 内测版 only)
        return __import__('recite').get(c, uid, path, q)
    if path == '/api/next/tour':  # 新手引导 this account has not seen yet (a guest: none)
        return __import__('tour_service').due(c, uid), 200
    if path == '/api/next/tips':  # 使用提示 this account has put away (tour_service.TIPS)
        return __import__('tour_service').tips(c, uid), 200
    if path == '/api/next/remind':  # 提醒统一 (第一期 1e, the 内测版 only): settings and what a reminder says now
        return __import__('vocab_service').remind(c, uid) if uid else ({'error': '请先登录'}, 401)
    if path.startswith('/api/next/vocab') or path == '/api/next/review':
        if not uid and path != '/api/next/vocab/test':
            return {'error': '请先登录'}, 401
        return __import__('vocab_service').get(c, uid, path, q)
    if path == '/api/next/sounds':
        return __import__('sounds').listing(), 200
    if path.startswith('/api/next/dictation'):  # 听写三级 (skills_service; the 内测版 only)
        return __import__('skills_service').dictation_get(c, uid, path, q)
    if path == '/api/next/listen/today':  # 每天一段为你写的听力 (listen_texts; the 内测版 only)
        return __import__('listen_texts').today_api(c, uid)
    if path == '/api/next/listen-session':  # 随身听: one lesson as one audio file with its chapters (listen_mix; 内测版 only)
        return __import__('listen_mix').session(c, uid, q)
    if path == '/api/next/history' or path.startswith('/api/next/history/'):  # 练习记录: the learner's own (history_service)
        if not uid:
            return {'error': '请先登录'}, 401
        hs = __import__('history_service')
        if path == '/api/next/history/types':  # 改错的类型（冠词、时态…）: names in the page's language
            return hs.types()
        if path == '/api/next/history/redo':  # 改完再写、再说: what can be done again, and the tries so far
            return hs.redo_get(c, uid, q)
        return hs.listing(c, uid, q) if path == '/api/next/history' else hs.one(c, uid, path[len('/api/next/history/'):])
    if path in ('/api/next/ability', '/api/next/report', '/api/next/import'):
        if not uid:
            return {'error': '请先登录'}, 401
        return (__import__('skills_service') if path != '/api/next/import' else __import__('import_service')).get(c, uid, path, q)
    if path in ('/api/next/class', '/api/next/class/teach'):
        # 班级试用 (class_service.py): the class this learner is in; for its teacher, numbers for the whole class only
        if not uid:
            return {'error': '请先登录'}, 401
        cs = __import__('class_service')
        return cs.mine(c, uid) if path == '/api/next/class' else cs.teach(c, uid, one('id'))
    if path == '/api/next/recall':  # 快速回想 (第一期 2e, listen_words.py): yesterday's words, a three-way choice of meaning
        if not phase1():
            return PHASE1_OFF
        if not uid:
            return {'error': '请先登录'}, 401
        return __import__('listen_words').recall(c, uid)
    if path == '/api/next/class/picks':  # 班级本周练 (第一期): what a teacher can pick
        if not phase1():
            return PHASE1_OFF
        if not uid:
            return {'error': '请先登录'}, 401
        return __import__('class_service').picks(c, uid, one('id'), one('q'))
    if path == '/api/next/guide':
        g = __import__('user_guide').api()
        if one('chapter'):  # one chapter (a tick's 《用户协议》《隐私和数据》, 81-privacy.js): a few KB, not the whole guide
            cid = one('chapter')  # a chapter's id, or a section's (## … {#id}): then its chapter, and where in it
            ch = next((x for x in g['chapters'] if x['id'] == cid), None) or next((x for x in g['chapters'] if f'id="g-{cid}"' in x['html']), None)
            if not ch:
                return {'error': '没有这一章'}, 404
            return {'updated': g['updated'], 'chapter': {'id': ch['id'], 'title': ch['title'], 'html': ch['html'], 'anchor': cid if cid != ch['id'] else None}}, 200
        return g, 200
    if path == '/api/next/updates':
        return __import__('updates_service').listing(), 200  # 更新记录 (#/updates)
    if path == '/api/next/meta':
        return meta(), 200
    if path == '/api/next/home':
        return home(c, uid, one('level'), one('themes').split(',') if one('themes') else None, one('goal') or None), 200
    if path == '/api/next/library':
        return library(c, uid, one('level') or None, one('theme') or None, int(one('page', '1') or 1), featured_only=one('featured') == '1'), 200
    if path == '/api/next/material':
        return material(c, uid, one('id'), one('level'), one('offline') == '1')
    if path == '/api/next/graph':
        return graph(c, uid, one('level')), 200
    if path == '/api/next/node':
        return node(c, uid, one('id'), one('level'))
    if path == '/api/next/placement':
        out = GB.placement_items(c)
        __import__('event_service').issue(c, uid, 'placement', [GB.keys(x['id']) for x in out['items']])
        return out, 200
    if path == '/api/next/series':
        return series(c, uid, one('id'))
    if path == '/api/next/easy':
        return __import__('easy_reading').listing(c, uid, one('level') or None)
    if path == '/api/next/words/confuse':
        WL = __import__('word_links')
        prog = WL.progress(c, uid)
        return {'groups': [{**g, **prog.get(g['id'], {'right': 0, 'tries': 0})} for g in WL.listing()]}, 200
    if path == '/api/next/words/confuse/round':
        WL = __import__('word_links')
        groups = [g for g in (one('groups') or '').split(',') if g in WL.GROUPS][:6]
        if not groups:
            return {'error': '没有这一组'}, 404
        return {'items': WL.round_of(groups, per=3 if len(groups) == 1 else 2), 'groups': [{'id': g, 'words': WL.GROUPS[g][1], 'how': WL.GROUPS[g][2]} for g in groups]}, 200
    if path == '/api/next/speak':
        return __import__('scenarios').listing(c, uid, (profile(c, uid) or {}).get('level') or one('level') or None), 200
    if path == '/api/next/ielts':
        return __import__('ielts_speaking').listing(c, uid), 200
    if path == '/api/next/ielts/writing':
        # 雅思写作练习的题目 (雅思备考: the 内测版 only). Read without an account, as the speaking questions above are: 雅思备考
        # offers 写作 to a guest too, who reads the question and writes, and is asked to sign in when handing it in
        return __import__('writing_service').ielts_list(c, uid) if ielts() else IELTS_OFF
    if path == '/api/next/mix':
        n = one('n')
        return GB.mix(c, uid, pair=one('pair') or None, topic=one('topic') or None, level=one('level') or None, exam=one('exam') or None,
                      most=int(n) if n.isdigit() else None, node=one('node') or None, only=one('set') or None)
    if path == '/api/next/exam':
        return __import__('exam_service').overview(c, uid)
    if path == '/api/next/exam/type':
        return __import__('exam_sprint').get(c, uid, path, q)
    if path == '/api/next/lookup':
        w = one('w')[:40]
        if not WORD.fullmatch(w or ''):
            return {'error': '只能查英文单词'}, 400
        hit = lookup(w)
        if hit:  # words Chinese speakers mix up with this one, and its recorded pronunciation (a copy: the cached entry stays as it is)
            hit = {**hit, 'confusable': __import__('word_links').group_of(hit['lemma']) or __import__('word_links').group_of(w),
                   'audio': __import__('vocab_service').word_audio(hit['lemma'])}
            if meaning_held(hit['lemma']):
                hit.update(meaning='', meaning_held=True)
            else:
                add_english(hit, hit['lemma'])
        if hit and uid and not hit.get('meaning_held'):  # signed in: who can report it (not /about's sound demo)
            __import__('word_lookup').count(c, 'shown-dict')
        return ({'entry': hit} if hit else {'entry': None, 'query': w}), 200
    if not uid:
        return ({'error': '请先登录'}, 401) if path.startswith('/api/next/') else None
    if path in ('/api/next/phrases', '/api/next/phrases/round'):  # 「这句话用英语怎么说」 (say_service; the 内测版 only)
        return __import__('say_service').get(c, uid, path)
    if path == '/api/next/cards/index':
        return card_index(c, uid, one('v')[:40]), 200
    if path == '/api/next/cards':
        return cards(c, uid, one('q')[:80], int(one('page', '1') or 1), f=one('f')), 200
    if path == '/api/next/stats':
        return stats(c, uid), 200
    if path in ('/api/next/week', '/api/next/text-summary', '/api/next/weekly-mail'):
        return __import__('progress_service').get(c, uid, path, q)
    if path == '/api/next/growth':
        return __import__('growth_report').month(c, uid, one('month') or None)
    if path == '/api/next/radar':
        ar = __import__('ability_radar')  # v=2: the page that knows the new shape; an older page gets what it knows
        return (ar.skills if phase1() and one('v') == '2' else ar.radar)(c, uid), 200
    if path == '/api/next/path':  # 路径 (路径 × 场景 第一期: the 内测版 only)
        return (__import__('ability_radar').path(c, uid), 200) if phase1() else PHASE1_OFF
    if path == '/api/next/assess/test':
        return __import__('ability_radar').comprehension_test(c, uid, one('kind'))
    if path == '/api/next/assess/task':
        return __import__('ability_radar').task(c, uid, one('kind'))
    if path in ('/api/next/exam/goal', '/api/next/ielts/home'):
        return __import__('exam_sprint').get(c, uid, path, q)
    return None


def tap(c, data):
    """One tap on a counted entry point (flow_admin.TAP_LABEL): per day and key only, nothing about who."""
    key = str(data.get('k', ''))[:40]
    if key not in __import__('flow_admin').TAP_LABEL:
        return {'error': '未知的入口'}, 400
    day = datetime.datetime.now(TZ).date().isoformat()
    c.execute('INSERT INTO ui_taps(day, key, n) VALUES(?,?,1) ON CONFLICT(day, key) DO UPDATE SET n=n+1 WHERE n<20000', (day, key))
    c.commit()
    return {'ok': True}, 200


def post_public(c, uid, path, data):
    """Routes open to guests (no state change for guests)."""
    if path == '/api/next/tts':  # the server voice: guests get stored sentences, learners may make new ones (tts_service)
        return __import__('tts_service').post(c, uid, data)
    if path == '/api/next/tts/have':  # which sentences of an article are made already (伴读: 「正在准备朗读 12/30 句」)
        return __import__('tts_service').have(c, uid, data)
    if path == '/api/next/tap':
        return tap(c, data)
    if path == '/api/next/check':
        return check(c, uid, data)
    if path == '/api/next/listen-check':  # 先盲听
        return listen_check(c, uid, data)
    if path == '/api/next/vocab/test':
        return __import__('vocab_service').score_test(c, uid, data)
    if path in ('/api/next/lookup/find', '/api/next/lookup/suggest'):  # 查词 (word_lookup.py): the dictionary, guests too
        return __import__('word_lookup').post(c, uid, path, data)
    if path == '/api/next/phrases/line':  # 「这句话用英语怎么说」: the line for the meaning chosen, guests too
        return __import__('say_service').post(c, uid, path, data)
    if path == '/api/next/node/answer':
        return node_answer(c, uid, data)
    if path == '/api/next/placement':
        return GB.placement_score(c, uid, data)
    if path == '/api/next/easy/done':
        return __import__('easy_reading').done(c, uid, data)
    if path == '/api/next/words/confuse/answer':
        return __import__('word_links').answer(c, uid, data)
    if path == '/api/next/tour':  # 新手引导 ended (finished or skipped, and where)
        return __import__('tour_service').record(c, uid, data)
    if path == '/api/next/tips':  # 使用提示: one put away ({tip}), or all back ({reset: true})
        return __import__('tour_service').tip(c, uid, data)
    if path == '/api/next/exam/paper':
        return __import__('exam_service').paper(c, uid, data.get('exam'))
    if path == '/api/next/exam/submit':
        return __import__('exam_service').submit(c, uid, data)
    if path == '/api/next/exam/type':
        return __import__('exam_sprint').post_public(c, uid, path, data)
    if path == '/api/next/weekly-mail/off':  # the link in the Sunday mail: no sign-in, its token stands for the account
        return __import__('progress_service').post_public(c, path, data)
    return None


AI_PATHS = ('/api/next/assess/speaking', '/api/next/assess/writing', '/api/next/rewrite', '/api/next/variant', '/api/next/explain', '/api/next/shadow', '/api/next/vocab/examples', '/api/next/import/enrich',
            '/api/next/retell', '/api/next/dialog', '/api/next/essay', '/api/next/translate/source', '/api/next/translate', '/api/next/say',
            '/api/next/ielts', '/api/next/two/ask', '/api/next/two/check', '/api/next/zh', '/api/next/recite/prep', '/api/next/recite/check', '/api/next/history/resay', '/api/next/writing', '/api/next/lookup/ai', '/api/next/lookup/sense')


def _two_lines():
    """B7's two_lines (the question and the marking of 听两句、答一句), None until it is on main."""
    try:
        import two_lines
        return two_lines
    except ImportError:
        return None


TWO_OFF = ({'error': '这一项马上就开，先学今天这篇吧'}, 503)


def two_ask(c, uid, data):
    """听两句、答一句 (r29, 5 分钟的表达日): the question on two sentences of today's text (two_lines.ask)."""
    tl = _two_lines()
    return tl.ask(c, uid, data) if tl else TWO_OFF


def two_check(c, uid, data):
    """The one sentence back, said or typed, marked by two_lines.check. A marked answer is that day's 用出来: one skill
    event, kind 'two', speaking when recorded, writing when typed; met 1.0, not yet 0.4. A recording with nothing heard
    (heard_nothing) is no answer: no event, the page asks again. The words heard are never kept."""
    tl = _two_lines()
    if not tl:
        return TWO_OFF
    _, _, err = __import__('output_service')._audio_or_text(data, 3, 300)  # the recording checked here, as on every route
    if err:
        return err

    def save_records(r, rid):
        if r.get('heard_nothing'):
            return
        pid = str(data.get('pack', ''))
        row = _pack_row(c, uid, pid)
        p = json.loads(row['content']) if row else None
        __import__('skills_service').log(c, uid, 'speaking' if data.get('audio') else 'writing', 'two', 1.0 if r.get('met') == 'met' else 0.4,
                                         cefr(p) if p else None, pid, commit=False)
        family = 'tf:two:' + (_material(p) if p else '-')
        _evidence(c, uid, 'two:' + (pid if p else '-'), 'ai:' + rid, 'two', 'sp:two:' + (pid if p else '-'), family,
                  'speak' if data.get('audio') else 'write', 'speech' if data.get('audio') else 'type', support=ER.client_level(data))
        if uid and phase1() and r.get('met') in ('met', 'not_yet'):
            __import__('event_service').outcome(c, uid, 'two:' + (pid if p else '-'), family, 'ai:' + rid, r['met'] == 'met', 'ai')

    return tl.check(c, uid, data, on_complete=save_records)


def post(c, uid, path, data):
    if path in ('/api/next/lookup/ai', '/api/next/lookup/flag', '/api/next/lookup/sense', '/api/next/lookup/sense/flag',
                '/api/next/lookup/meaning-flag', '/api/next/lookup/meaning-unflag'):  # 查词: AI for a word the dictionary lacks, 「这条不对」
        return __import__('word_lookup').post(c, uid, path, data)
    if path.startswith('/api/next/recite/'):  # 背稿 (recite.py; the 内测版 only)
        return __import__('recite').post(c, uid, path, data)
    if path in ('/api/next/phrases/keep', '/api/next/phrases/remove', '/api/next/phrases/hint', '/api/next/phrases/answer',
                '/api/next/phrases/self'):  # 「这句话用英语怎么说」 (say_service; the 内测版 only). No AI.
        return __import__('say_service').post(c, uid, path, data)
    if path == '/api/next/two/ask':
        return two_ask(c, uid, data)
    if path == '/api/next/two/check':
        return two_check(c, uid, data)
    if path in ('/api/next/class/create', '/api/next/class/rename'):
        ts = __import__('teacher_service')  # 老师账号: its own classes (teacher_service.py)
        return (ts.create_class if path.endswith('/create') else ts.rename_class)(c, uid, data)
    if path == '/api/next/class/show':  # 让老师看到我练没练 (第一期): the learner's own switch, and the name the teacher sees
        return __import__('class_service').set_show(c, uid, data) if phase1() else PHASE1_OFF
    if path == '/api/next/class/week':  # 班级本周练 (第一期): the teacher picks this week's, or takes it away
        return __import__('class_service').set_week(c, uid, data) if phase1() else PHASE1_OFF
    if path in ('/api/next/class/find', '/api/next/class/join', '/api/next/class/leave'):
        cs = __import__('class_service')  # 班级试用: join of one's own accord with an invite code, leave at any time
        return cs.leave(c, uid) if path.endswith('/leave') else (cs.find if path.endswith('/find') else cs.join)(c, uid, data)
    if path == '/api/next/history/redo':  # 改完再写、再说: a try, written or said again (history_service)
        return __import__('history_service').redo(c, uid, data)
    if path == '/api/next/history/resay':  # 改完再说: the try heard by AI (a recording: app.AUDIO_PATHS)
        return __import__('history_service').resay(c, uid, data)
    if path == '/api/next/history/keep':  # 练习记录: a correction that did not become a card is added to 错题本
        return __import__('history_service').keep(c, uid, data)
    if path in ('/api/next/history/delete', '/api/next/history/delete-all'):  # 练习记录: one, or all of them (history_service)
        hs = __import__('history_service')
        return (hs.delete if path.endswith('/delete') else hs.delete_all)(c, uid, data)
    if path == '/api/next/profile':
        return save_profile(c, uid, data)
    if path == '/api/next/habit':
        return set_weekly_goal(c, uid, data)
    if path == '/api/next/personalize':
        return set_personalize(c, uid, data)
    if path == '/api/next/experiments':
        return __import__('experiments').set_switch(c, uid, data)
    if path == '/api/next/exam/goal':
        return __import__('exam_sprint').set_goal(c, uid, data)
    if path == '/api/next/weekly-mail':
        return __import__('progress_service').post(c, uid, path, data)
    if path == '/api/next/listen/today/flag':  # 为你写的听力: 「这段有问题」 (listen_texts; the 内测版 only)
        return __import__('listen_texts').flag(c, uid, data)
    if path in ('/api/next/listen/heard', '/api/next/listen/heard/clear'):  # 听过: what 随身听 played (relisten_service)
        if not phase1():
            return PHASE1_OFF
        rl = __import__('relisten_service')
        return (rl.heard_clear if path.endswith('/clear') else rl.heard_record)(c, uid, data)
    if path == '/api/next/listen/words-check':  # 个人听力稿听完那一问 (单词一根线 做法 1; 内测版)
        if not phase1():
            return PHASE1_OFF
        return __import__('vocab_service').words_check(c, uid, data)
    if path == '/api/next/recall':  # 快速回想: one answer (or a skip)
        if not phase1():
            return PHASE1_OFF
        return __import__('listen_words').recall_answer(c, uid, data)
    if path == '/api/next/relisten':
        return __import__('relisten_service').record(c, uid, data)
    if path == '/api/next/radar/goals':
        return __import__('ability_radar').set_goals(c, uid, data)
    if path == '/api/next/assess/next':  # 测评自适应 (第一期, the 内测版 only): the next text from the answers so far
        return __import__('ability_radar').comprehension_next(c, uid, data)
    if path == '/api/next/assess/comprehension':
        return __import__('ability_radar').comprehension_score(c, uid, data)
    if path in ('/api/next/assess/speaking', '/api/next/assess/writing'):
        return __import__('ability_radar').judged(c, uid, path.rsplit('/', 1)[1], data)
    if path == '/api/next/voice':
        return set_voice(c, uid, data)
    if path == '/api/next/accent':
        return set_accent(c, uid, data)
    if path == '/api/next/today-view':
        return set_today_view(c, uid, data)
    if path == '/api/next/lang':  # 界面语言 (LANGS)
        return set_lang(c, uid, data)
    if path == '/api/next/prefs':  # 使用习惯 (PREFS)
        return set_prefs(c, uid, data)
    if path == '/api/next/identity':  # 你现在是…… (路径 × 场景 第一期: the 内测版 only)
        return set_identity(c, uid, data)
    if path == '/api/next/path':  # 路径: the learner's own pick of a stage
        return __import__('ability_radar').set_path(c, uid, data) if phase1() else PHASE1_OFF
    if path == '/api/next/progress':
        row = _pack_row(c, uid, str(data.get('pack', '')))
        if not row:
            return {'error': '材料不存在'}, 404
        if data.get('step') == 'check' and json.loads(row['content']).get('questions'):
            # A queued progress notification may arrive before the answers. Only check() can complete a quiz.
            return {'ok': True}, 200
        at = None
        if data.get('step') == 'listen' and 'at' in data:
            # Same offline window as listening reports, but never credit a bad timestamp to today.
            from relisten_service import AHEAD, LATE_DAYS
            now, at = time.time(), data['at']
            if type(at) not in (int, float) or not 0 < at <= now + AHEAD:
                return {'error': '听力完成时间无效'}, 400
            if at > now:
                if datetime.datetime.fromtimestamp(at, TZ).date() != datetime.datetime.fromtimestamp(now, TZ).date():
                    return {'error': '听力完成时间无效'}, 400
                at = now  # tolerate a fast device clock without awarding tomorrow's step
            if at < now - LATE_DAYS * 86400:
                return {'error': '听力完成记录已过期'}, 410
        mark(c, uid, data['pack'], data.get('step'), at=at)
        return {'ok': True}, 200
    if path == '/api/next/cards':
        return save_card(c, uid, data)
    if path == '/api/next/cards/delete':
        return delete_card(c, uid, data)
    if path.startswith('/api/next/vocab/') or path in ('/api/next/review', '/api/next/review/undo', '/api/next/remind'):
        import vocab_service
        if path == '/api/next/vocab/met':
            hit = vocab_service.met_in_reading(c, uid, str(data.get('word', ''))[:40])
            return {'card': hit}, 200
        return vocab_service.post(c, uid, path, data)
    if path == '/api/next/rewrite':
        return rewrite(c, uid, data)
    if path == '/api/next/variant':
        return variant(c, uid, data)
    if path == '/api/next/explain':
        return explain(c, uid, data)
    if path == '/api/next/zh':  # 「看中文」 under an English page's AI explanation (ai_lang.py)
        return __import__('ai_lang').to_zh(c, uid, data)
    if path == '/api/next/shadow':
        return shadow(c, uid, data)
    if path == '/api/next/ielts':
        return __import__('ielts_speaking').post(c, uid, data)
    if path == '/api/next/writing':  # 写作批改: an essay or email of the learner's own (writing_service)
        return __import__('writing_service').write(c, uid, data)
    if path == '/api/next/skill' or path == '/api/next/dictation/check':
        return __import__('skills_service').post(c, uid, path, data)
    if path.startswith('/api/next/import'):
        return __import__('import_service').post(c, uid, path, data)
    return __import__('output_service').post(c, uid, path, data)
