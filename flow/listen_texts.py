"""每天一段为你写的听力 (单词一根线, 做法 1; the shared notes word-thread/b7-design.md §1, §4.3, §4.5): a short English
story written at night for one learner around the words they review that day, read aloud on this server, and played
in 随身听 like any lesson.

- Words: today's due review cards (B2's vocab_service.due_for_encounter once it is there; until then due_words below,
  read-only): only the card id, the word and the card's own meaning. Fewer than MIN_WORDS: no script that day.
- Writing: DeepSeek on the batch lane (kind 'listen-text', ai_routes: costs, the day's budget and the night's batch
  ceiling), thinking off. Sent: the level, the day's topic and the due words with their meanings; never the account,
  its name or anything the learner wrote or said. The draft is checked here, with no model: coverage (unknown running
  words at most 2%), every due word 2–4 times in different sentences, length, sentence length, no Chinese or markdown,
  and topic_guard (no news, politics or dated reports). A draft that fails goes back with its problems, at most
  REWRITES times; then the day has no script (status 'failed', one log line).
- Topic: from a fixed pool. Under 18 (or age not known): school and daily-life topics only. 按我的学习记录推荐 off: the
  general pool in turn, not the learner's themes. Never a topic used in the last 7 days.
- Voice: Kokoro (kokoro-onnx in its own venv, FLOW_KOKORO_DIR) at night, one thread, nice 19; a script not voiced
  at night is voiced on its first play, by CosyVoice (tts_service, the learner's own folder and caps), Kokoro if that
  fails. One sentence at a time, AAC copied into one MP4 like listen_mix, with the spoken notice first and the AIGC
  tag in the file.
- Kept: the row 180 days (keep_days: ai_quota.JOB_KEEP_DAYS, like 听过), the audio AUDIO_DAYS (cleanup); both go with 清空随身听记录
  (relisten_service.heard_clear → clear) and with the account (account_data: user_id; listen_mix.forget: the folder).
- 内测版 only: FLOW_LISTEN_TEXTS (on/off) overrides; unset, on where FLOW_CHANNEL=beta. Nothing runs outside the
  内测版 even when it is set on (phase1, as the routes).
- On first play at most VOICING scripts are voiced at once, and only one Kokoro process runs on the server at a time
  (a file lock): a play that finds it busy is answered 503 'voice' and the page asks again later.
- cleanup runs once a day from the site's loop (ai_routes.tick); the nightly run is started by the server's schedule,
  as the Flow service's own user (never root: the files it writes are served by the site). That user cannot read
  /etc/flow*.env, so the unit passes it with systemd EnvironmentFile= and the script skips an unreadable --env-file:

    python3 listen_texts.py --env-file /dev/null nightly --limit 250   # EnvironmentFile=/etc/flow-beta.env
    python3 listen_texts.py --env-file /dev/null cleanup               # by hand; the site does it daily
"""
import contextlib, datetime, hashlib, json, os, random, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

KIND = 'listen-text'
MIN_WORDS, MAX_WORDS = 3, 8          # due words a script is written around
REWRITES = 2                         # drafts sent back with their problems before the day is given up
LENGTH = (260, 400)                  # English words: about 2 minutes as read
AVG = {'A2': 11, 'B1': 14, 'B2': 17, 'C1': 20}       # mean words a sentence, at most
LONGEST = {'A2': 20, 'B1': 24, 'B2': 28, 'C1': 32}   # one sentence, at most
BAND = {'A2': 2000, 'B1': 3000, 'B2': 5000, 'C1': 8000}  # frequency rank a learner of this level is taken to know
TAGS = {'A2': {'zk'}, 'B1': {'zk', 'gk'}, 'B2': {'zk', 'gk', 'cet4'}, 'C1': {'zk', 'gk', 'cet4', 'cet6', 'ielts'}}
UNKNOWN_MAX = 0.02
USES = (2, 4)                        # times each due word is used
SPEED = {'A2': 0.85, 'B1': 0.85}     # Kokoro reads about 200 words a minute at 1.0
AUDIO_DAYS = 7                       # the audio; the text stays as long as 听过 (keep_days)
ACTIVE_DAYS = 7                      # written for learners who opened 随身听 this recently
TOPIC_DAYS = 7                       # a topic is not used again this soon
ID = re.compile(r'pt-(\d+)-(\d{8})')
TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
GAP_PARAGRAPH = 0.8
MEANING_MAX = 60                     # characters of a card's meaning sent to the writer
VOICING = 2                          # scripts voiced at once on first play (as listen_mix._WORKERS)
KOKORO_VOICES = {'us-f': ('af_heart', 'en-us'), 'us-m': ('am_michael', 'en-us'), 'uk-f': ('bf_emma', 'en-gb'), 'uk-m': ('bm_george', 'en-gb')}  # tools/gen_audio.py
NIGHT_ENGINES = ('kokoro',)          # at night CosyVoice is not paid for a script nobody may play
PLAY_ENGINES = ('cosyvoice', 'kokoro')  # on the first play (b7-design §4.3: Kokoro by day would hold up 发音打分)


def keep_days():
    """Days a script is kept: as long as 听过 and 练习记录."""
    return __import__('ai_quota').JOB_KEEP_DAYS


def enabled():
    """FLOW_LISTEN_TEXTS on/off; unset: the 内测版 only."""
    v = os.getenv('FLOW_LISTEN_TEXTS', '').strip().lower()
    if v in ('1', 'on', 'true', 'yes'):
        return True
    if v in ('0', 'off', 'false', 'no'):
        return False
    return __import__('next_service')._beta()


def _on():
    import next_service as nx
    return enabled() and nx.phase1()


def schema(c):
    # The same CREATE as vocab_service (B2) uses for next_meets' foreign key, so whichever module runs first makes the same
    # table; columns added later go in with ALTER below.
    c.execute('CREATE TABLE IF NOT EXISTS next_listen_texts(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), '
              "day TEXT NOT NULL, level TEXT, topic TEXT, title TEXT, text TEXT, words TEXT NOT NULL DEFAULT '[]', model TEXT, "
              "tries INTEGER, checks TEXT, voice TEXT, audio TEXT, status TEXT NOT NULL DEFAULT 'written', created REAL NOT NULL)")
    have = {r[1] for r in c.execute('PRAGMA table_info(next_listen_texts)')}
    for col, kind in (('flagged', 'REAL'), ('flag_note', 'TEXT')):  # 「这段不合适」
        if col not in have:
            c.execute(f'ALTER TABLE next_listen_texts ADD COLUMN {col} {kind}')
    c.execute('CREATE INDEX IF NOT EXISTS next_listen_texts_user ON next_listen_texts(user_id, day)')
    c.execute('CREATE INDEX IF NOT EXISTS next_listen_texts_when ON next_listen_texts(created)')


def row_id(uid, day):
    return f'pt-{int(uid)}-{day.replace("-", "")}'


def _tz():
    return __import__('next_service').TZ


def target_day(now=None):
    """The day a script written now is for (Beijing): written from 12:00 on, it is for the next day."""
    return datetime.datetime.fromtimestamp((now or time.time()) + 12 * 3600, _tz()).date().isoformat()


def today(now=None):
    return datetime.datetime.fromtimestamp(now or time.time(), _tz()).date().isoformat()


def _day_end(day):
    d = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
    return datetime.datetime(d.year, d.month, d.day, tzinfo=_tz()).timestamp()


# ---------- words ----------

def due_words(c, uid, day, n=MAX_WORDS):
    """Due review cards that day: [{card, text, meaning, kind: 'word'}], from B2's vocab_service.due_for_encounter
    (c, uid, n, now) once it is there, else picked here the same way (read only). Single words with a meaning only."""
    vs = __import__('vocab_service')
    when = _day_end(day) - 1
    pick = getattr(vs, 'due_for_encounter', None) or pick_here
    got = [x for x in pick(c, uid, n=n, now=when) or [] if isinstance(x, dict)]
    out = [{'card': x['card'], 'text': str(x.get('text') or '').lower().strip(), 'meaning': str(x.get('meaning') or ''), 'kind': 'word'}
           for x in got if type(x.get('card')) is int and x.get('kind', 'word') == 'word']
    return [x for x in out if re.fullmatch(r'[a-z]+', x['text']) and x['meaning']][:n]


def pick_here(c, uid, n=MAX_WORDS, now=None):
    """Until B2's due_for_encounter is there: word cards in review due by then, the longest due first (read only)."""
    return [{'card': r['id'], 'text': r['norm'], 'meaning': r['meaning'], 'kind': 'word'} for r in c.execute(
        "SELECT id, norm, meaning FROM next_cards WHERE user_id=? AND known=0 AND state='review' AND kind='word' "
        "AND COALESCE(source,'')<>'mistake' AND meaning<>'' AND due<? ORDER BY due, id LIMIT ?", (uid, now or time.time(), n * 3))]


def known_words(c, uid):
    """The learner's own cards they know or are reviewing (norms)."""
    return {r[0] for r in c.execute("SELECT norm FROM next_cards WHERE user_id=? AND (known=1 OR state='review')", (uid,))}


_DICT = {}
# forms irregular-flow.json leaves out because they have an entry of their own (felt, said), and irregular plurals
_MORE = """arise arose arisen|awake awoke awoken|be was were been|bear bore born|beat beat beaten|become became|begin began begun|bend bent|
bite bit bitten|bleed bled|blow blew blown|break broke broken|bring brought|build built|burn burnt|buy bought|catch caught|choose chose chosen|
come came|deal dealt|dig dug|do did done|draw drew drawn|dream dreamt|drink drank drunk|drive drove driven|eat ate eaten|fall fell fallen|
feed fed|feel felt|fight fought|find found|flee fled|fly flew flown|forget forgot forgotten|forgive forgave forgiven|freeze froze frozen|
get got gotten|give gave given|go went gone|grow grew grown|hang hung|have has had|hear heard|hide hid hidden|hold held|keep kept|
kneel knelt|know knew known|lay laid|lead led|leap leapt|learn learnt|leave left|lend lent|lie lay lain|light lit|lose lost|make made|
mean meant|meet met|pay paid|ride rode ridden|ring rang rung|rise rose risen|run ran|say said|see saw seen|seek sought|sell sold|send sent|
shake shook shaken|shine shone|shoot shot|show showed shown|shrink shrank shrunk|sing sang sung|sink sank sunk|sit sat|sleep slept|
slide slid|speak spoke spoken|spend spent|spin spun|spread spread|stand stood|steal stole stolen|stick stuck|strike struck|swear swore sworn|
sweep swept|swim swam swum|swing swung|take took taken|teach taught|tear tore torn|tell told|think thought|throw threw thrown|
understand understood|wake woke woken|wear wore worn|win won|write wrote written|foot feet|tooth teeth|child children|man men|woman women|
mouse mice|person people|knife knives|life lives|leaf leaves|wife wives|half halves|shelf shelves|goose geese"""
GRAMMAR = set("""a an the and or but if so as at by for from in into of off on onto out over to up with without about after before than then
that this these those there here who whom whose which what when where why how i me my mine you your yours he him his she her hers it its we
us our ours they them their theirs not no yes all any some each every both either neither one ones""".split())
SHORT = {"i'm", "you're", "it's", "don't", "can't", "won't", "isn't", "that's", "let's", "there's", "i've", "you'll", "didn't", "doesn't",
         "we're", "they're", "i'll", "what's", "he's", "she's", "wasn't", "aren't", "couldn't", "i'd", "you've", "we'll", "he'd", "she'd"}


def _ecdict():
    if 'words' not in _DICT:
        try:
            _DICT['words'] = json.loads((Path(__file__).resolve().parent / 'corpus_data' / 'ecdict-flow.json').read_text(encoding='utf-8'))['words']
        except (OSError, ValueError, KeyError):
            _DICT['words'] = {}
        more = {}
        for line in _MORE.split('|'):
            base, *forms = line.split()
            for f in forms:
                if f != base:
                    more.setdefault(f, base)
        _DICT['more'] = more
    return _DICT['words'], _DICT['more']


def lemmas(word):
    """The base forms a token may be (next_service.lemma_candidates and the forms above)."""
    import next_service as nx
    _, more = _ecdict()
    out = nx.lemma_candidates(word)
    for x in list(out):
        if x in more:
            out.append(more[x])
    return list(dict.fromkeys(out))


def _rank(lemma):
    v = _ecdict()[0].get(lemma)
    r = [x for x in (v[5], v[6]) if x] if v else []
    return min(r) if r else None


def _lemma_of(token):
    best = None
    for cand in lemmas(token):
        r = _rank(cand)
        if r and (best is None or r < best[1]):
            best = (cand, r)
    return best or (token.lower(), None)


def sentences(text):
    return __import__('next_service').sentences(text or '')


def check(text, level, due, known=(), topic_words=()):
    """The draft's problems (Chinese, sent back to the writer as they are) and its figures."""
    words, _ = _ecdict()
    level = level if level in AVG else 'B1'
    known = set(known) | set(topic_words)
    dues = {d['text']: d for d in due}
    probs, unknown, hits = [], {}, {w: [] for w in dues}
    sents = sentences(text)
    total = 0
    for i, s in enumerate(sents):
        for j, t in enumerate(TOKEN.findall(s)):
            total += 1
            low = t.lower()
            hit = next((w for w in dues if low == w or w in lemmas(low)), None)
            if hit:
                hits[hit].append(i)
                continue
            if low in SHORT or low in GRAMMAR or (t[0].isupper() and j > 0):  # a name inside a sentence (Mia, Monday)
                continue
            lem, r = _lemma_of(low)
            tags = set((words.get(lem) or [0, 0, None])[2] or [])
            if lem in known or (r and r <= BAND[level]) or tags & TAGS[level]:
                continue
            if t[0].isupper() and j == 0 and lem not in words:  # a name opening a sentence
                continue
            unknown[lem] = unknown.get(lem, 0) + 1
    n_unknown = sum(unknown.values())
    share = n_unknown / max(total, 1)
    if share > UNKNOWN_MAX:
        worst = sorted(unknown, key=lambda w: (-unknown[w], w))[:12]
        probs.append(f'生词太多（{n_unknown}/{total}，{share:.1%}）。换成更常见的说法或删掉：' + ', '.join(worst))
    for w, where in hits.items():
        if len(where) < USES[0]:
            probs.append(f'目标词 {w}（{dues[w]["meaning"]}）只出现了 {len(where)} 次，要在不同句子里用 2–3 次')
        elif len(where) > USES[1]:
            probs.append(f'目标词 {w} 出现了 {len(where)} 次，太多，减到 2–4 次')
        elif len(set(where)) < USES[0]:  # 12-10: twice in one sentence is fine once it is also in another (A1's first beta run failed on dive)
            probs.append(f'目标词 {w} 都挤在同一句里，要分到至少 {USES[0]} 个不同句子')
    if total < LENGTH[0]:
        probs.append(f'长度 {total} 词，还差至少 {LENGTH[0] - total} 词：在中间加一段具体情节（谁、做了什么、看到听到什么），不要靠重复目标词凑字数')
    elif total > LENGTH[1]:
        probs.append(f'长度 {total} 词，多了 {total - LENGTH[1]} 词，删掉不重要的细节')
    lens = [len(TOKEN.findall(s)) for s in sents]
    avg = sum(lens) / max(len(lens), 1)
    if avg > AVG[level]:
        probs.append(f'句子平均 {avg:.1f} 词，太长，平均不超过 {AVG[level]} 词')
    long = [i + 1 for i, n in enumerate(lens) if n > LONGEST[level]]
    if long:
        probs.append(f'第 {", ".join(map(str, long))} 句超过 {LONGEST[level]} 词，拆开')
    if re.search(r'[㐀-鿿*#_`]', text or ''):
        probs.append('正文里不能有中文或 markdown 符号')
    stats = {'words': total, 'unknown': n_unknown, 'coverage': round(1 - share, 4), 'unknown_words': unknown,
             'due': {w: v for w, v in hits.items()}, 'avg_sentence': round(avg, 1), 'longest': max(lens or [0]), 'sentences': len(sents)}
    return probs, stats


def guard(title, text):
    """topic_guard's hits: a draft with any is written again as a whole."""
    found = __import__('topic_guard').hits({'title': title or '', 'body': text or ''})
    return ['内容碰到了新闻、时政或具体年份、百分比、金额（' + '；'.join(found[:3]) + '），整篇换一个写法重写'] if found else []


# ---------- topics ----------
# (what the writer is told, English words the learner is taken to know with it)
TOPICS = {
    'campus': [('在图书馆和同学一起准备一次小组展示', ('library', 'presentation')), ('第一次参加学校社团的活动', ('club',)),
               ('考试前一周怎么安排复习', ('exam',)), ('运动会上帮同学加油', ('race', 'team')), ('和室友商量怎么布置宿舍', ('roommate', 'dorm')),
               ('食堂里尝了一道没吃过的菜', ('canteen',)), ('帮新同学熟悉校园', ('campus',)), ('一次有意思的科学实验课', ('experiment',))],
    'life': [('周末第一次照着菜谱做一道菜', ('kitchen', 'cook')), ('下雨天在公交车上遇到的小事', ('bus', 'umbrella')),
             ('帮邻居找一只走丢的猫', ('neighbour', 'neighbor', 'cat')), ('在超市找一样东西找了很久', ('supermarket',)),
             ('第一次养一盆植物', ('plant',)), ('和家人一起打扫房间', ('clean',)), ('在公园里学骑自行车', ('park', 'bike')),
             ('给朋友准备一份生日礼物', ('birthday', 'gift'))],
    'travel': [('坐火车去一座没去过的小城', ('train', 'station')), ('在机场等一班晚点的飞机', ('airport', 'flight')),
               ('旅行时迷路以后问路', ('map',)), ('在海边过的一个下午', ('beach',)), ('爬山看日出', ('mountain', 'sunrise'))],
    'work': [('第一天去新公司上班', ('office',)), ('准备一次重要的会议', ('meeting',)), ('和同事一起解决一个小问题', ('colleague',)),
             ('给客户写一封邮件之前', ('email', 'client')), ('在咖啡店里和同事聊工作计划', ('coffee',))],
    'culture': [('朋友请你去家里过节', ('festival',)), ('参观一座小博物馆', ('museum',)), ('学做一道别的地方的家常菜', ('dish',)),
                ('第一次听一场音乐会', ('concert', 'music'))],
    'science': [('晚上用望远镜看月亮', ('telescope', 'moon')), ('一次关于天气的小观察', ('weather', 'cloud')),
                ('在河边观察小鸟', ('bird', 'river')), ('做一个简单的小机器人', ('robot',))],
}
SAFE = ('campus', 'life')            # under 18: school and daily life only
ORDER = ('campus', 'life', 'travel', 'work', 'culture', 'science')


def minor(user, prof):
    """Under 18, or not known: the age band asked at sign-up (u14, 14-17, 18+), or 中学生 chosen as identity."""
    band = user['age_band'] if user is not None and 'age_band' in user.keys() else None
    return band != '18+' or (prof or {}).get('identity') == 'school'


def pick_topic(c, uid, user, prof, day):
    """(theme, topic, topic words) for that day."""
    import next_service as nx
    themes = SAFE if minor(user, prof) else ORDER
    since = (datetime.date.fromisoformat(day) - datetime.timedelta(days=TOPIC_DAYS)).isoformat()
    used = {r[0] for r in c.execute('SELECT topic FROM next_listen_texts WHERE user_id=? AND day>=? AND day<>?', (uid, since, day))}
    pool = [(t, zh, en) for t in themes for zh, en in TOPICS[t]]
    if nx.follows_records(prof):
        mine = [t for t in ((prof or {}).get('themes') or []) if t in themes]
        liked = [x for x in pool if x[0] in mine]
        pool = liked if len([x for x in liked if x[1] not in used]) else pool
        fresh = [x for x in pool if x[1] not in used] or pool
        return random.Random(f'{uid}-{day}').choice(fresh)
    # 按我的学习记录推荐 off: the general pool in turn, the same for everyone that day
    start = datetime.date.fromisoformat(day).toordinal() % len(pool)
    turn = pool[start:] + pool[:start]
    return next((x for x in turn if x[1] not in used), turn[0])


# ---------- writing ----------

SYSTEM = """你是给中国英语学习者写「每日听力」的编辑。写一段英文口播稿，学员只听不看。
要求：
1. 长度 {lo}–{hi} 个英文词（约 2 分钟）。写 4–5 段，每段 60–80 个词，每段讲一件具体的事。
2. 难度 CEFR {level}：句子平均不超过 {avg} 个词，最长不超过 {longest} 个词。只用这个水平的常用词；拿不准学员认不认识的词，换成更常见的说法。不用俚语、生僻习语和缩略语。
3. 目标词：下面每个词都按给出的意思，在不同的句子里各用 2–3 次（最多 4 次），可以变词形（复数、过去式等）。第一次出现时，上下文要能让人猜出意思。不要写解释单词的句子（例如 "A recipe is ..."），不要加中文，不要点明这是生词。
4. 内容：围绕给出的话题，讲一个具体的小故事或小场景，有开头、经过、结尾。像播客主持人对一个听众说话。全文只用一种人称：要么讲 you 自己的经历，要么讲一个有名字的人物；不要中途换成 we / our。
5. 听力友好：多用具体的人、东西和动作；少用指代很远的代词；关键信息可以自然地再说一遍；数字少而简单。
6. 不写政治、新闻、宗教、暴力、医疗建议、真实名人、真实品牌，不写具体年份、百分比和金额；人物用常见英文名。
只输出 JSON：{{"title":"英文标题，不超过 6 个词","text":"正文，4–5 段，段与段之间空一行，纯文本"}}"""


def system_prompt(level):
    return SYSTEM.format(lo=LENGTH[0], hi=LENGTH[1], level=level, avg=AVG[level], longest=LONGEST[level])


def user_prompt(level, topic, due):
    words = '\n'.join(f'- {d["text"]}：{d["meaning"][:MEANING_MAX]}' for d in due)
    return f'学员：英语水平 CEFR {level}\n今天的话题：{topic}\n目标词：\n{words}'


def ask(msgs):
    """One call on the batch lane (as card_again.ask), thinking off: (parsed JSON, model name)."""
    import ai_routes, chat_service
    from lab_service import parse
    with ai_routes.task(KIND):
        name = ai_routes.route()
        ai_routes.CTX.route = name
        chat_service.INFO.__dict__.clear()
        started = time.monotonic()
        extra = {**ai_routes.extra_body(name), 'enable_thinking': False, 'temperature': 0.8}
        try:
            reply = chat_service._request_text_service(msgs, name, extra)[0]
        except Exception as exc:
            ai_routes.record('text', name, started, msgs, None, dict(chat_service.INFO.__dict__), exc)
            raise
        ai_routes.record('text', name, started, msgs, reply, dict(chat_service.INFO.__dict__))
    return parse(reply), name


def _log(msg):
    print('listen_texts: ' + msg, file=sys.stderr, flush=True)


def write(c, uid, day, now=None):
    """Write that day's script for one learner and keep it. Returns its status ('written' / 'failed'), or None when
    there is no script that day (too few due words, or one is there already)."""
    import next_service as nx
    now = now or time.time()
    rid = row_id(uid, day)
    if c.execute('SELECT 1 FROM next_listen_texts WHERE id=?', (rid,)).fetchone():
        return None
    due = due_words(c, uid, day)
    if len(due) < MIN_WORDS:
        return None
    user = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    prof = nx.profile(c, uid) or {}
    level = prof.get('level') if prof.get('level') in AVG else 'B1'
    _, topic, topic_words = pick_topic(c, uid, user, prof, day)
    known = known_words(c, uid) - {d['text'] for d in due}
    base = user_prompt(level, topic, due)
    msgs = [{'role': 'system', 'content': system_prompt(level)}, {'role': 'user', 'content': base}]
    best, model, tries = None, '', 0
    for _ in range(1 + REWRITES):
        tries += 1
        try:
            got, model = ask(msgs)
        except Exception as exc:  # noqa: BLE001 - the gateway, a reply that is not JSON: this draft counts as tried
            _log(f'{rid} draft {tries}: {type(exc).__name__}')
            continue
        if not isinstance(got, dict) or not isinstance(got.get('text'), str) or not got['text'].strip():
            continue
        title, text = str(got.get('title') or '').strip()[:80], got['text'].strip()
        probs, stats = check(text, level, due, known, topic_words)
        probs += guard(title, text)
        if best is None or len(probs) < len(best[3]):
            best = (title, text, stats, probs)
        if not probs:
            break
        msgs[1] = {'role': 'user', 'content': base + '\n\n上一稿如下，有这些问题要改，其他地方尽量不动：\n- ' + '\n- '.join(probs)
                   + '\n\n上一稿：\n' + json.dumps({'title': title, 'text': text}, ensure_ascii=False)}
    status = 'written' if best and not best[3] else 'failed'
    title, text, stats, probs = best or ('', '', {}, ['没有拿到稿子'])
    hits = stats.get('due', {})
    words = [{'card': d['card'], 'text': d['text'], 'meaning': d['meaning'], 'count': len(hits.get(d['text'], [])),
              'lines': sorted(set(hits.get(d['text'], [])))} for d in due]  # B2 reads card and count
    checks = {k: v for k, v in stats.items() if k != 'due'}
    checks['problems'] = probs
    c.execute('INSERT OR IGNORE INTO next_listen_texts(id, user_id, day, level, topic, title, text, words, model, tries, checks, voice, '
              'audio, status, created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
              (rid, uid, day, level, topic, title, text, json.dumps(words, ensure_ascii=False), model, tries,
               json.dumps(checks, ensure_ascii=False), prof.get('voice') or 'us-f', None, status, now))
    c.commit()
    if status == 'failed':
        _log(f'{rid} failed after {tries} drafts: ' + ' | '.join(p.split('（')[0][:30] for p in probs[:4]))
    return status


# ---------- voice ----------

class Missing(Exception):
    """Audio that cannot be had now (no engine, a cap, a failure)."""


def kokoro_dir():
    return Path(os.getenv('FLOW_KOKORO_DIR', '').strip() or '/www/wwwroot/flow-kokoro')


def kokoro_files():
    k = kokoro_dir()
    files = (k / 'venv' / 'bin' / 'python', k / 'models' / 'kokoro-v1.0.int8.onnx', k / 'models' / 'voices-v1.0.bin')
    return files if all(f.is_file() for f in files) else None


# run by the Kokoro venv's python: {sentences, voice, lang, speed, model, voices, dir, threads} on stdin; a WAV a sentence
KOKORO_SCRIPT = r'''
import json, os, sys
try:
    os.nice(19)
except OSError:
    pass
import onnxruntime as ort, soundfile as sf
from kokoro_onnx import Kokoro
a = json.load(sys.stdin)
so = ort.SessionOptions(); so.intra_op_num_threads = a['threads']; so.inter_op_num_threads = 1
try:
    k = Kokoro.from_session(ort.InferenceSession(a['model'], so, providers=['CPUExecutionProvider']), a['voices'])
except AttributeError:
    k = Kokoro(a['model'], a['voices'])
out = []
for i, s in enumerate(a['sentences']):
    audio, sr = k.create(s, voice=a['voice'], speed=a['speed'], lang=a['lang'])
    f = '%s/%03d.wav' % (a['dir'], i)
    sf.write(f, audio, sr)
    out.append(f)
print(json.dumps(out))
'''


def _aac(path):
    """A WAV file → raw AAC-LC 24 kHz mono frames (ffmpeg, as listen_mix.transcode)."""
    lm = __import__('listen_mix')
    exe = lm.ffmpeg()
    if not exe:
        raise Missing('ffmpeg')
    r = subprocess.run([exe, '-hide_banner', '-loglevel', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(lm.RATE),
                        '-c:a', 'aac', '-profile:a', 'aac_low', '-b:a', '32k', '-f', 'adts', 'pipe:1'], capture_output=True, timeout=120)
    if r.returncode or not r.stdout:
        raise Missing('transcode')
    try:
        return lm.adts_frames(r.stdout)
    except lm.Missing:
        raise Missing('transcode')


def _nice():
    try:
        os.nice(19)
    except OSError:
        pass


_KOKORO = threading.Lock()


@contextlib.contextmanager
def kokoro_turn(wait=False):
    """One Kokoro process on the server at a time (~385 MB each): this process's lock and a file lock the nightly run
    shares. wait=False: Missing('kokoro:busy') at once when another run has it (a play is not queued behind it)."""
    if not _KOKORO.acquire(blocking=wait):
        raise Missing('kokoro:busy')
    fh = None
    try:
        try:
            import fcntl
            f = Path(__import__('console_ops').data_dir()) / 'kokoro.lock'
            f.parent.mkdir(parents=True, exist_ok=True)
            fh = open(f, 'a')
            fcntl.flock(fh, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise Missing('kokoro:busy')
        except (ImportError, OSError):
            pass  # no file lock here: this process's lock still holds
        yield
    finally:
        if fh:
            fh.close()
        _KOKORO.release()


def speak_kokoro(sents, voice, level, threads=1, wait=False):
    """Each sentence's AAC frames, made by Kokoro in its own venv (a child process; it lowers itself to nice 19)."""
    files = kokoro_files()
    if not files:
        raise Missing('kokoro')
    name, lang = KOKORO_VOICES.get(voice, KOKORO_VOICES['us-f'])
    with kokoro_turn(wait), tempfile.TemporaryDirectory(prefix='flow-kokoro-') as tmp:
        job = {'sentences': sents, 'voice': name, 'lang': lang, 'speed': SPEED.get(level, 1.0), 'model': str(files[1]),
               'voices': str(files[2]), 'dir': tmp, 'threads': threads}
        env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(kokoro_dir()), 'LANG': 'C.UTF-8',
               'OMP_NUM_THREADS': str(threads)}  # nothing of the site's own environment (keys) goes to the child
        try:
            r = subprocess.run([str(files[0]), '-c', KOKORO_SCRIPT], input=json.dumps(job).encode(), capture_output=True,
                               timeout=60 + 20 * len(sents), env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Missing('kokoro:' + type(exc).__name__)
        if r.returncode:
            raise Missing('kokoro:exit')
        try:
            wavs = json.loads(r.stdout.decode().strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise Missing('kokoro:output')
        if len(wavs) != len(sents):
            raise Missing('kokoro:output')
        return [_aac(w) for w in wavs]


def _cosy_one(uid, text, voice):
    """One sentence by CosyVoice in the learner's own folder and caps (tts_service.ensure own=True); an MP3 made by
    this call is removed once it is AAC here (one that was there already, an article's sentence, stays)."""
    import tts_service, listen_mix as lm
    c = tts_service.CONNECT() if tts_service.CONNECT else None
    if c is None:
        raise Missing('connection')
    try:
        text = tts_service.norm(text)
        mp3 = tts_service.own_dir(uid) / voice / tts_service.name_of(text, voice)
        had = mp3.is_file()
        tts_service.ensure(c, uid, text, voice, own=True)
        frames = lm.adts_frames(lm.transcode(mp3.read_bytes()))
        if not had:
            try:
                mp3.unlink()
            except OSError:
                pass
        return frames
    except Missing:
        raise
    except Exception as exc:  # noqa: BLE001 (caps, gateway, folder, ffmpeg)
        raise Missing('cosyvoice:' + type(exc).__name__)
    finally:
        c.close()


def speak_cosyvoice(uid, sents, voice, workers=4):
    import tts_service
    from concurrent.futures import ThreadPoolExecutor
    voice = voice if voice in tts_service.VOICES else 'us-f'
    unique = list(dict.fromkeys(tts_service.norm(s) for s in sents))  # a sentence said twice is voiced once
    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = dict(zip(unique, pool.map(lambda s: _cosy_one(uid, s, voice), unique)))
    return [got[tts_service.norm(s)] for s in sents]


def audio_dir(uid):
    return __import__('listen_mix').folder(uid) / 'pt'


def _lesson_file(uid, rid):
    return __import__('listen_mix').folder(uid) / f'lesson-{rid}.json'


def make_audio(c, row, engines, who=None, wait=False):
    """Voice a script: one MP4 in the learner's folder (the spoken notice, then each sentence) and its chapters, in
    listen_mix.build's shape. Keeps the lesson for 「听过」 and marks the row voiced. Raises Missing."""
    import listen_mix as lm, aigc_label
    uid, rid, level = row['user_id'], row['id'], row['level'] or 'B1'
    voice = row['voice'] if row['voice'] in KOKORO_VOICES else 'us-f'
    sents = sentences(row['text'])
    if not sents:
        raise Missing('text')
    pieces, used, why = None, None, []
    for engine in engines:
        try:
            pieces = speak_kokoro(sents, voice, level, wait=wait) if engine == 'kokoro' else speak_cosyvoice(uid, sents, voice)
            used = engine
            break
        except Missing as e:
            why.append(str(e))
    if pieces is None:
        raise Missing(','.join(why) or 'voice')
    try:
        note = lm.tts_frames(lm.AI_NOTE, lm.ZH_VOICE)
    except lm.Missing:
        try:
            lm.make_tts(c, -1 if who is None else who, lm.AI_NOTE, lm.ZH_VOICE)
            note = lm.tts_frames(lm.AI_NOTE, lm.ZH_VOICE)
        except lm.Missing:
            raise Missing('notice')  # never a lesson without its spoken notice
    frames = note + lm.silence(0.8)
    chapters = [{'kind': 'intro', 'title': '开始', 'start': 0.0, 'end': round(lm.seconds(len(frames)), 3), 'items': []}]
    frames += lm.silence(lm.GAP_CHAPTER)
    start, items, timings = len(frames), [], []
    paras = set(__import__('next_service').paragraph_starts(row['text']))
    cards = {}  # sentence → the due cards in it: 「听过」 counts each one heard (listen_mix.heard, 60% of the sentence)
    for w in json.loads(row['words'] or '[]'):
        for i in w.get('lines') or []:
            cards.setdefault(i, []).append(w['card'])
    for i, (s, f) in enumerate(zip(sents, pieces)):
        if i:
            frames += lm.silence(GAP_PARAGRAPH if i in paras else lm.GAP_SENTENCE)
        a = len(frames)
        frames += f
        timings.append([round(lm.seconds(a), 3), round(lm.seconds(len(frames)), 3)])
        items.append({'start': timings[-1][0], 'end': timings[-1][1], 'line': i, 'text': s, **({'cards': cards[i]} if cards.get(i) else {})})
    chapters.append({'kind': 'personal', 'title': row['title'] or '', 'start': round(lm.seconds(start), 3),
                     'end': round(lm.seconds(len(frames)), 3), 'items': items})
    key = hashlib.sha256(json.dumps([rid, voice, used, row['text']]).encode()).hexdigest()[:32]
    name = key + '.m4a'
    f = audio_dir(uid) / name
    lm._write(f, lm.mp4(frames, aigc_label.value('flow-listen-' + key[:16])))
    duration = round(lm.seconds(len(frames)), 3)
    out = {'lesson': rid, 'audio': '/audio/listen/' + name, 'duration': duration, 'size': f.stat().st_size,
           'minutes': max(1, round(duration / 60)), 'words': len(json.loads(row['words'] or '[]')), 'chapters': chapters,
           'left_out': [], 'ai': True, 'expires': int(f.stat().st_mtime) + AUDIO_DAYS * 86400}
    lm._write(_lesson_file(uid, rid), json.dumps(out, ensure_ascii=False).encode())
    n = c.execute("UPDATE next_listen_texts SET status='voiced', audio=? WHERE id=?",
                  (json.dumps({'engine': used, 'file': name, 'duration': duration, 'timings': timings}), rid)).rowcount
    c.commit()
    if not n:  # cleared (清空随身听记录, the account) while it was being voiced: what was just written goes too
        for x in (f, _lesson_file(uid, rid)):
            try:
                x.unlink()
            except OSError:
                pass
        raise Missing('gone')
    return out


# ---------- the learner's routes ----------

_MAKING, _GUARD = {}, threading.Lock()   # id → {'done', 'failed', 'at'}
_WORKERS = threading.BoundedSemaphore(VOICING)
RETRY = 600                          # seconds a failed voicing is answered 503 before it is tried again


def _own(c, uid, rid):
    if not uid or not ID.fullmatch(str(rid or '')) or ID.fullmatch(rid).group(1) != str(int(uid)):
        return None
    return c.execute("SELECT * FROM next_listen_texts WHERE id=? AND user_id=? AND status IN ('written', 'voiced')", (rid, uid)).fetchone()


def _ready(uid, row):
    """The finished lesson when its file is still here, else None."""
    lm = __import__('listen_mix')
    try:
        out = json.loads(_lesson_file(uid, row['id']).read_text())
    except (OSError, ValueError):
        return None
    return out if lm.audio_file(uid, str(out.get('audio', '')).rsplit('/', 1)[-1]) else None


def _make(uid, rid):
    state = _MAKING[rid]
    try:
        with _WORKERS:
            c = __import__('tts_service').CONNECT()
            try:
                row = c.execute('SELECT * FROM next_listen_texts WHERE id=?', (rid,)).fetchone()
                if not row:
                    raise Missing('gone')
                make_audio(c, row, PLAY_ENGINES, who=uid)
            finally:
                c.close()
    except Exception as exc:  # noqa: BLE001 - the page asks again; after RETRY it is tried again
        state['failed'] = True
        _log(f'{rid} not voiced: {exc}')
    finally:
        state['done'] = True


def session(c, uid, rid, wait=False):
    """GET /api/next/listen-session?lesson=pt-<uid>-<YYYYMMDD>: the learner's own script as a 随身听 lesson (the shape
    listen_mix.session gives). Not voiced yet: voiced now in a thread, 202 until it is."""
    if not _on():
        return __import__('next_service').PHASE1_OFF
    row = _own(c, uid, rid)
    if not row:
        return {'error': '没有这节课'}, 404
    out = _ready(uid, row)
    if out:
        return out, 200
    with _GUARD:
        for k in [k for k, v in _MAKING.items() if v['done'] and (not v['failed'] or time.time() - v['at'] > RETRY)]:
            _MAKING.pop(k, None)  # finished, or failed long enough ago: forgotten (tried again on the next play)
        state = _MAKING.get(rid)
        started = state is None
        if started:
            state = _MAKING[rid] = {'done': False, 'failed': False, 'at': time.time()}
            t = threading.Thread(target=_make, args=(uid, rid), daemon=True)
            t.start()
    if started and wait:
        t.join()
    if state['done'] and not state['failed']:
        _MAKING.pop(rid, None)
        out = _ready(uid, row)
        if out:
            return out, 200
    elif state['done']:
        return {'error': '随身听的声音暂时准备不好，过一会儿再试', 'code': 'voice'}, 503
    return {'lesson': rid, 'status': 'preparing', 'ready': 0, 'total': 1, 'again': f'/api/next/listen-session?lesson={rid}'}, 202


def today_api(c, uid, now=None):
    """GET /api/next/listen/today: {ready: false}, or {ready, id, title, minutes, words: [{card, word}], sentences, expires}."""
    if not _on():
        return __import__('next_service').PHASE1_OFF
    if not uid:
        return {'error': '请先登录'}, 401
    row = _own(c, uid, row_id(uid, today(now)))
    if not row:
        return {'ready': False}, 200
    try:
        duration = json.loads(row['audio'] or '{}').get('duration')
    except ValueError:
        duration = None
    n = len(TOKEN.findall(row['text'] or ''))
    minutes = max(1, round(duration / 60 if duration else n / 150))
    words = [{'card': w['card'], 'word': w['text']} for w in json.loads(row['words'] or '[]')][:MAX_WORDS]
    return {'ready': True, 'id': row['id'], 'title': row['title'], 'minutes': minutes, 'words': words,
            'sentences': len(sentences(row['text'])), 'expires': int(row['created'] + AUDIO_DAYS * 86400)}, 200


def flag(c, uid, data):
    """POST /api/next/listen/today/flag {id, reason?}: 「这段有问题」 on the learner's own script."""
    if not _on():
        return __import__('next_service').PHASE1_OFF
    if not uid:
        return {'error': '请先登录'}, 401
    reason = data.get('reason')
    if reason is not None and not isinstance(reason, str):
        return {'error': '记录格式不正确'}, 400
    if not _own(c, uid, data.get('id')):
        return {'error': '没有这节课'}, 404
    c.execute('UPDATE next_listen_texts SET flagged=?, flag_note=? WHERE id=? AND user_id=?',
              (time.time(), (reason or '').strip()[:300] or None, data['id'], uid))
    c.commit()
    return {'ok': True}, 200


# ---------- deleting ----------

def _meets(c, where, args):
    """B2's next_meets rows that point at these scripts (its lesson column; ON DELETE CASCADE only works on a
    connection with PRAGMA foreign_keys=ON, so they are deleted here too)."""
    if 'lesson' in {r[1] for r in c.execute('PRAGMA table_info(next_meets)')}:
        c.execute('DELETE FROM next_meets WHERE lesson IN (SELECT id FROM next_listen_texts WHERE ' + where + ')', args)


def clear(c, uid):
    """清空随身听记录 (relisten_service.heard_clear) and the account's deletion: this learner's scripts, their lessons and
    audio. No commit. Returns how many scripts went."""
    _meets(c, 'user_id=?', (uid,))
    ids = [r[0] for r in c.execute('SELECT id FROM next_listen_texts WHERE user_id=?', (uid,))]
    c.execute('DELETE FROM next_listen_texts WHERE user_id=?', (uid,))
    if audio_dir(uid).exists():
        try:
            shutil.rmtree(audio_dir(uid))
        except OSError as e:
            _log(f'{uid}: audio not removed ({type(e).__name__}: {e})')
    for f in __import__('listen_mix').folder(uid).glob('lesson-pt-*.json'):
        try:
            f.unlink()
        except OSError as e:
            _log(f'{f.name} not removed ({type(e).__name__})')
    for rid in ids:
        _MAKING.pop(rid, None)
    return len(ids)


def cleanup(c, now=None):
    """Audio after AUDIO_DAYS (made again on a play), scripts after keep_days(). Returns {'audio', 'rows'}."""
    now = now or time.time()
    gone = 0
    base = Path(__import__('console_ops').data_dir()) / 'listen'
    for f in base.glob('*/pt/*.m4a'):
        try:
            if f.stat().st_mtime < now - AUDIO_DAYS * 86400:
                f.unlink()
                gone += 1
        except OSError:
            pass
    cut = now - keep_days() * 86400
    _meets(c, 'created<?', (cut,))
    n = c.execute('DELETE FROM next_listen_texts WHERE created<?', (cut,)).rowcount
    c.commit()
    return {'audio': gone, 'rows': n}


# ---------- nightly ----------

def recent_listeners(c, now=None):
    """Accounts that opened 随身听 in the last ACTIVE_DAYS (a lesson pinned or made, or something heard) and whose
    learning may be processed (privacy_service, as card_again)."""
    import privacy_service as pv
    now = now or time.time()
    since = now - ACTIVE_DAYS * 86400
    ids = {r[0] for r in c.execute('SELECT DISTINCT user_id FROM next_heard WHERE created>=?', (since,))}
    for d in (Path(__import__('console_ops').data_dir()) / 'listen').glob('*'):
        # the nightly run's own lessons (lesson-pt-*) are not the learner opening 随身听
        if d.name.isdigit() and any(f.stat().st_mtime >= since for f in d.glob('*.json') if not f.name.startswith('lesson-pt-')):
            ids.add(int(d.name))
    out = []
    for uid in sorted(ids):
        u = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
        if u and pv.consented(u) and not pv.needs_guardian(u):
            out.append(uid)
    return out


def nightly(c, limit=250, now=None, engines=NIGHT_ENGINES):
    """Write the coming day's scripts for recent listeners (at most `limit`), then voice those written (at most
    `limit`). Stops writing at the day's AI budget or the night's batch ceiling."""
    import ai_routes
    from vertex_auth import ai_enabled
    now = now or time.time()
    day = target_day(now)
    out = {'day': day, 'candidates': 0, 'written': 0, 'failed': 0, 'no_words': 0, 'voiced': 0, 'not_voiced': 0, 'stopped': ''}
    if not _on():  # the 内测版 only, whatever FLOW_LISTEN_TEXTS says
        out['stopped'] = 'off'
        return out
    users = recent_listeners(c, now)
    out['candidates'] = len(users)
    for uid in users:
        if out['written'] + out['failed'] >= limit:
            break
        if c.execute('SELECT 1 FROM next_listen_texts WHERE id=?', (row_id(uid, day),)).fetchone():
            continue
        if not ai_enabled() or ai_routes.batch_stop(c):
            out['stopped'] = 'budget'
            break
        status = write(c, uid, day, now)
        out[status or 'no_words'] += 1
    for row in c.execute("SELECT * FROM next_listen_texts WHERE day=? AND status='written' ORDER BY created, id LIMIT ?", (day, limit)).fetchall():
        try:
            make_audio(c, row, engines, wait=True)  # at night: waits for a play's Kokoro run to finish
            out['voiced'] += 1
        except Missing as e:
            out['not_voiced'] += 1
            _log(f'{row["id"]} not voiced tonight: {e}')
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='每天一段为你写的听力：夜里写稿、朗读；清理旧音频和旧稿')
    ap.add_argument('--env-file', default='/etc/flow.env')
    sub = ap.add_subparsers(dest='cmd', required=True)
    n = sub.add_parser('nightly', help='给最近 7 天打开过随身听的学员写明天的稿子，再朗读')
    n.add_argument('--limit', type=int, default=250)
    sub.add_parser('cleanup', help=f'删 {AUDIO_DAYS} 天前的音频和 180 天前的稿子')
    a = ap.parse_args(argv)
    if Path(a.env_file).is_file() and os.access(a.env_file, os.R_OK):  # the service user cannot read /etc/flow*.env: systemd EnvironmentFile
        from studio_setup import read_env
        for k, v in read_env(Path(a.env_file).read_text()).items():
            os.environ.setdefault(k, v)
    import app
    c = app.db()
    try:
        schema(c)
        c.commit()
        if a.cmd == 'nightly':
            _nice()
            result = nightly(c, max(0, a.limit))
        else:
            result = cleanup(c)
    finally:
        c.close()
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
