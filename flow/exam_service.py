"""Exam practice: a timed mixed set at the difficulty of 中考, 高考, CET-4, CET-6, 考研, 专四, 专八 or IELTS, built only from
Flow's own content (an exam shows only when its word book is there: 中考、高考、专四、专八 are data books).

四级 and 六级 (PRODUCT-CHANGES 第 6 条, 2026-11-27: learner2's 六级整套 had only grammar) follow the paper's own order
instead: 写作 → 听力 → 阅读（选词填空、长篇匹配、仔细阅读）→ 翻译, each part from what Flow has (FULL below). 写作 and 翻译
are marked by writing_service (写作批改, POST /api/next/writing, types cet and zh2en) after the set is handed in; the
page sends exam_paper with them, and written() puts the marking into the set's result. A part that cannot be given
(写作 and 翻译 for a guest, 听力 with no passage) is left out, and the set's intro names it.

Three parts: words from that exam's list (ECDICT tags), grammar points of that exam's levels (the 44-point bank), and
one original reading passage at the exam's level with its questions. It is practice at the right difficulty, not a past
paper, and the score is not converted to an exam score. Grammar answers are evidence like any other check (a miss goes
to the mistake book and the point to fix); missed words can be added to the word cards in one tap.
"""
import json, random, secrets, time

import next_service as nx
import grammar_bank as GB
from ui_lang import L

EXAMS = {  # id -> title, word book (ECDICT tag or data book), grammar levels, reading level, suggested minutes, blurb
    'zk': {'title': '中考英语', 'book': 'zk', 'levels': ('A2',), 'reading': 'A2', 'minutes': 12,
           'blurb': '中考大纲词汇、基础语法、一篇 A2 阅读'},
    'gk': {'title': '高考英语', 'book': 'gk', 'levels': ('A2', 'B1'), 'reading': 'B1', 'minutes': 15,
           'blurb': '高考大纲词汇、基础到中级语法、一篇 B1 阅读'},
    'cet4': {'title': '大学英语四级', 'book': 'cet4', 'levels': ('A2', 'B1'), 'reading': 'B1', 'minutes': 15,
             'blurb': '按真题顺序：写作、听力、阅读（选词填空、长篇匹配、仔细阅读）、翻译'},
    'cet6': {'title': '大学英语六级', 'book': 'cet6', 'levels': ('B1', 'B2'), 'reading': 'B2', 'minutes': 18,
             'blurb': '按真题顺序：写作、听力、阅读（选词填空、长篇匹配、仔细阅读）、翻译'},
    'ky': {'title': '考研英语', 'book': 'ky', 'levels': ('B2', 'C1'), 'reading': 'C1', 'minutes': 20,
           'blurb': '考研大纲词汇、中高级到高级语法、一篇 C1 阅读'},
    'tem4': {'title': '英语专业四级', 'book': 'tem4', 'levels': ('B1', 'B2'), 'reading': 'B2', 'minutes': 18,
             'blurb': '专四词汇（按考纲词汇量编，不是官方词表）、中级到中高级语法、一篇 B2 阅读'},
    'tem8': {'title': '英语专业八级', 'book': 'tem8', 'levels': ('B2', 'C1'), 'reading': 'C1', 'minutes': 20,
             'blurb': '专八词汇（按考纲词汇量编，不是官方词表）、中高级到高级语法、一篇 C1 阅读'},
    'ielts': {'title': '雅思', 'book': 'ielts', 'levels': ('B1', 'B2', 'C1'), 'reading': 'B2', 'minutes': 18,
              'blurb': '雅思常考词汇、中级到高级语法、一篇 B2 阅读'},
}
VOCAB_N, GRAMMAR_N = 10, 8
# Reading: the first two questions of each passage. Materials now carry up to four questions (r27 content line); the
# first two are the original ones and never move. How many passages follows the learner's minutes a day (r28 第 4 段):
# one for 15 minutes or less, two from 20, three in the last four weeks before the exam; two for a guest.
READING_Q = 2
BASE_MINUTES = 7  # 词汇 10 题 and 语法 8 题; the rest of an exam's suggested minutes is two passages' worth
SKIP_COMMON = 300  # the most frequent words of every list ("about", "use"): knowing them says nothing about the exam
PAPER_TTL = 2 * 86400
NOTE = '按考试难度出的练习题：原创题，由 AI 辅助编写，不是真题；分数只用来看自己的变化，不能换算成考试分数。'

# 四级、六级: the paper's parts in its order, each (key, title, English title, the part of the paper it stands for).
# 听力 is original passages read aloud (语流's materials: a conversation or interview, then a talk), four questions each;
# 选词填空 and 长篇匹配 one set of 题型专练 (exam_types); 仔细阅读 the passages of the other sets; 写作 and 翻译 one task
# each from exam_written (Flow 自编), in turn.
FULL = {'cet4': {'lacks': ('短篇新闻', 'news reports')}, 'cet6': {'lacks': ('讲座', 'lectures')}}
SECTIONS = (('writing', '写作', 'Writing', '写作'), ('listening', '听力', 'Listening', '听力'),
            ('banked', '阅读 · 选词填空', 'Reading · Banked cloze', '阅读'), ('match', '阅读 · 长篇匹配', 'Reading · Matching', '阅读'),
            ('reading', '阅读 · 仔细阅读', 'Reading · Careful reading', '阅读'), ('translation', '翻译', 'Translation', '翻译'))
READING_SUB = {'banked': ('选词填空', 'banked cloze'), 'match': ('长篇匹配', 'matching'), 'reading': ('仔细阅读', 'careful reading')}
GROUP_EN = {'写作': 'writing', '听力': 'listening', '阅读': 'reading', '翻译': 'translation'}
LISTEN_N, LISTEN_Q, LISTEN_MIN = 2, 4, 6  # passages, questions each, minutes each (heard twice, then answered)
WRITE_MIN, TRANSLATE_MIN = 30, 20  # the paper's 30 minutes for the essay; a shorter paragraph than the paper's
TALKS = ('dialogue', 'interview')  # the first passage: a conversation, as the paper's 长对话


def schema(c):
    c.executescript('''CREATE TABLE IF NOT EXISTS next_exam_papers(id TEXT PRIMARY KEY, user_id INTEGER, exam TEXT NOT NULL,
      content TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS next_exam_results(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), exam TEXT NOT NULL,
      paper TEXT NOT NULL UNIQUE, score INTEGER NOT NULL, total INTEGER NOT NULL, parts TEXT NOT NULL, seconds INTEGER NOT NULL, created REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS next_exam_results_user ON next_exam_results(user_id, exam, created);''')


def passages(daily_minutes, sprint=False):
    """Reading passages in a full set: one for 15 minutes a day or less, two from 20, three in the sprint weeks."""
    return 3 if sprint else 1 if (daily_minutes or 0) <= 15 else 2


def _share(exam):
    """Minutes of one 仔细阅读 passage: its share of the exam's suggested minutes past 词汇 and 语法."""
    return (EXAMS[exam]['minutes'] - BASE_MINUTES) / 2


def _type_minutes(exam, tid):
    """Minutes of a 题型专练 set in the full 四六级 set (the longest of its sets, so the time is the same for each)."""
    import exam_sprint as sp
    t = sp._type(exam, tid)
    return max(sp.est_minutes(t['kind'], sp._set_words(x), len(x['items'])) for x in t['sets']) if t else 0


def part_minutes(exam, n, written=True):
    """{part: minutes} of a 四六级 set with n 仔细阅读 passages; 写作 and 翻译 only when they can be marked (signed in)."""
    out = {'writing': WRITE_MIN, 'listening': LISTEN_N * LISTEN_MIN, 'banked': _type_minutes(exam, 'banked'),
           'match': _type_minutes(exam, 'match'), 'reading': int(n * _share(exam) + 0.5), 'translation': TRANSLATE_MIN}
    return out if written else {k: v for k, v in out.items() if k not in ('writing', 'translation')}


def _minutes(exam, n, written=True):
    if exam in FULL:
        return sum(part_minutes(exam, n, written).values())
    return int(BASE_MINUTES + n * _share(exam) + 0.5)


def set_minutes(exam, daily_minutes, sprint=False):
    """Minutes of a full set for a learner with these minutes a day (今日's 本周任务 shows it): 词汇 and 语法 plus
    each passage's share of the exam's suggested minutes. 中考 at 15 minutes a day: 10; at 20: 12; sprint: 15.
    四级、六级: every part of the paper, the 仔细阅读 passages as many as for the other exams."""
    return _minutes(exam, passages(daily_minutes, sprint))


def _sized(c, uid, exam, prof=None, cd=None):
    """(passages, minutes) of a full set of this exam for this learner; two passages (the set before r28) for a guest
    or a learner who has not set minutes a day yet."""
    prof = prof if prof is not None else (nx.profile(c, uid) if uid else None)
    if not prof:
        return 2, _minutes(exam, 2, bool(uid))
    if cd is None:
        import exam_sprint as sp
        g = sp.goal(c, uid)
        cd = sp.countdown(c, uid, g=g) if g else {}
    sprint = bool(cd and cd.get('exam') == exam and cd.get('sprint'))
    return passages(prof.get('minutes'), sprint), set_minutes(exam, prof.get('minutes'), sprint)


def drill_step(c, uid, minutes, now=None):
    """考试小练, one step of 今日's plan (语流 08's time budget gives it `minutes`): {'key': 'exam-drill', 'title', 'sub',
    'href', 'done', 'minutes'}, or None. Made in exam_sprint (the question types live there)."""
    import exam_sprint as sp
    return sp.drill_step(c, uid, minutes, now)


def history(c, uid, exam, limit=8):
    if not uid:
        return []
    rows = c.execute('SELECT score, total, parts, seconds, created FROM next_exam_results WHERE user_id=? AND exam=? ORDER BY created DESC LIMIT ?',
                     (uid, exam, limit)).fetchall()
    return [{'score': r['score'], 'total': r['total'], 'pct': round(100 * r['score'] / r['total']) if r['total'] else 0,
             'parts': json.loads(r['parts']), 'seconds': r['seconds'], 'created': r['created'],
             'day': nx._day(r['created'])} for r in rows][::-1]  # the day in China, as 成绩走势 on 考试练习 says it


def overview(c, uid):
    import vocab_service as vs
    books = vs.book_words()
    plan = vs.plan(c, uid) if uid else None
    import exam_sprint as sp  # 考试冲刺: the learner's exam on top, with its countdown, score trend and question types
    g = sp.goal(c, uid)
    cd = sp.countdown(c, uid, g=g) if g else None
    prof = nx.profile(c, uid) if uid else None
    size = {k: _sized(c, uid, k, prof or {}, cd or {}) for k in EXAMS}  # (passages, minutes) of each exam's set
    return {'note': NOTE, 'types_note': sp.TYPES_NOTE, 'plan': {k: plan[k] for k in ('book', 'daily_new', 'retention')} if plan else None,
            'goal': g, 'countdown': cd, 'signed_in': bool(uid),
            'exams': [{'id': k, 'title': e['title'], 'short': sp.short(k), 'blurb': e['blurb'], 'minutes': size[k][1],
                       'words': len(books.get(e['book'], [])), 'parts': outline(c, uid, k, size[k][0]),
                       'book': e['book'], 'book_title': vs.book_title(e['book']), 'history': history(c, uid, k), 'trend': sp.trend(c, uid, k),
                       'types': sp.type_list(c, uid, k)} for k, e in EXAMS.items() if e['book'] in books]}, 200


def _vocab(rnd, book, n):
    import vocab_service as vs
    d = nx.dictionary()
    words = [w for _, w in vs.book_words().get(book, [])][SKIP_COMMON:]
    if len(words) < n * 4:
        return []
    picked, seen = [], set()
    for w in rnd.sample(words, min(len(words), n * 6)):
        m = vs.brief_meaning(d[w]['meaning'], 2)
        if not m or m in seen:
            continue
        picked.append((w, m)); seen.add(m)
        if len(picked) == n:
            break
    pos = lambda m: m.split('. ')[0] if '. ' in m else ''
    items = []
    for w, m in picked:
        # Wrong options of the same part of speech, so "the only adjective" never gives the answer away.
        wrong, other = [], []
        for x in rnd.sample(words, 120):
            mx = vs.brief_meaning(d[x]['meaning'], 2)
            if x == w or not mx or mx == m or mx in wrong or mx in other:
                continue
            (wrong if pos(mx) == pos(m) else other).append(mx)
            if len(wrong) == 3:
                break
        wrong = (wrong + other)[:3]
        options = wrong + [m]
        rnd.shuffle(options)
        items.append({'word': d[w]['word'], 'phonetic': d[w].get('phonetic') or '', 'options': options, 'answer': options.index(m)})
    return items


def _grammar(c, rnd, levels, n):
    nodes = [x for x in nx.nodes_meta(c) if nx.node_level(x) in levels]
    rnd.shuffle(nodes)
    out = []
    for node in nodes[:n]:
        out.extend(GB.draw(c, node, 1, rnd.random()))
    return out


def _reading(c, uid, rnd, level, n=2, avoid=()):
    """Two passages at the exam's level from different themes, preferring ones the learner has not checked yet."""
    done = nx._done(c, uid)
    packs = [p for _, p in nx._public_packs(c) if nx.cefr(p) == level and str(p['id']).startswith('v5-') and p.get('questions') and not p.get('series')
             and p['id'] not in avoid]
    fresh = [p for p in packs if 'check' not in done.get(p['id'], set())]
    pool = fresh if len({p['theme'] for p in fresh}) >= n else packs
    rnd.shuffle(pool)
    out, themes = [], set()
    for p in pool:
        if p['theme'] not in themes:
            out.append(p); themes.add(p['theme'])
        if len(out) == n:
            break
    return out


def _listening(c, uid, rnd, level):
    """听力: LISTEN_N passages at the exam's level, a conversation or interview first (the paper's 长对话), then a talk;
    with a recording where there is one (as 能力测评's listening, ability_radar), else the server's voice reads it."""
    voices = nx.audio_index()[0]
    packs = [p for _, p in nx._public_packs(c) if nx.cefr(p) == level and str(p['id']).startswith('v5-') and not p.get('series')
             and len(p.get('questions') or []) >= 2]
    seen = set(nx._done(c, uid)) if uid else set()  # studied in 学一篇: heard there already
    out = []
    for talk in (True, False):
        pool = [p for p in packs if (p.get('genre') in TALKS) == talk and p not in out]
        for keep in (lambda p: voices.get(p['id']) and p['id'] not in seen, lambda p: voices.get(p['id']), lambda p: p['id'] not in seen, lambda p: True):
            if [p for p in pool if keep(p)]:
                pool = [p for p in pool if keep(p)]
                break
        if pool:
            out.append(rnd.choice(pool))
    return out[:LISTEN_N]


def _written(c, uid, exam, kind):
    """This learner's next 写作 task or 翻译 paragraph (exam_written, in turn: the one after the last set's)."""
    import exam_written as W
    tasks = (W.WRITING if kind == 'writing' else W.TRANSLATION).get(exam) or []
    if not tasks:
        return None
    k = c.execute('SELECT COUNT(*) FROM next_exam_results WHERE user_id=? AND exam=?', (uid, exam)).fetchone()[0] if uid else random.randrange(len(tasks))
    return tasks[k % len(tasks)]


def outline(c, uid, exam, n):
    """The parts a 四六级 set has for this learner ([{key, title, minutes}], in the paper's order), or None for the
    other exams (their set is 词汇、语法、阅读)."""
    if exam not in FULL:
        return None
    mins = part_minutes(exam, n, bool(uid))
    return [{'key': k, 'title': L(zh, en), 'minutes': mins[k]} for k, zh, en, _ in SECTIONS if k in mins]


def intro(exam, have, why):
    """What a 四六级 set covers, said plainly (「这套练：写作、阅读、翻译。」), each part it leaves out named with its
    reason (why: {part: (中文, English)}), and how it differs from the paper."""
    groups, sub = [], {}
    for k, _, _, g in SECTIONS:
        if k in have:
            groups += [g] if g not in groups else []
            if k in READING_SUB:
                sub.setdefault(g, []).append(k)

    def name(g, en):
        if g not in sub:
            return GROUP_EN[g] if en else g
        parts = [READING_SUB[k][1 if en else 0] for k in sub[g]]
        return f"reading ({', '.join(parts)})" if en else f"阅读（{'、'.join(parts)}）"
    zh = ['这套练：' + '、'.join(name(g, False) for g in groups) + '。']
    en = ['This set covers ' + ', '.join(name(g, True) for g in groups) + '.']
    gone = {}  # the parts left out, by their reason
    for k, _, _, g in SECTIONS:
        if k not in have and k in why:
            gone.setdefault(why[k], []).append(READING_SUB.get(k) or (g, GROUP_EN[g]))
    for (wzh, wen), names in gone.items():
        zh.append('没有' + '、'.join(dict.fromkeys(x[0] for x in names)) + '：' + wzh + '。')
        en.append('No ' + ' or '.join(dict.fromkeys(x[1] for x in names)) + ': ' + wen + '.')
    if 'listening' in have:
        lzh, len_ = FULL[exam]['lacks']
        zh.append(f'听力是语流的原创对话和短文，每段 {LISTEN_Q} 题，没有{lzh}。')
        en.append(f'Listening is original conversations and talks, {LISTEN_Q} questions each, with no {len_}.')
    zh.append('各部分的题比真题少，翻译的段落也比真题短。可以只做一部分，没做的部分不算分。')
    en.append('Each part is shorter than in the exam. You can do only some parts; parts left blank are not scored.')
    return L(''.join(zh), ' '.join(en))


def _full_paper(c, uid, exam, e, rnd, n):
    """The parts of a 四六级 set (shown and kept), in the paper's order, and the intro that names what it covers."""
    import exam_sprint as sp
    mins = part_minutes(exam, n)
    shown, kept, why = [], {}, {}
    if uid:
        w = _written(c, uid, exam, 'writing')
        import exam_written as W
        lo, hi = W.WORDS[exam]
        shown.append({'key': 'writing', 'title': L('写作', 'Writing'), 'minutes': mins['writing'],
                      'hint': L(f'按题目写一篇英语短文，至少 {lo} 词，不超过 {hi} 词。交卷后 AI 批改，给分数档和逐句改错。',
                                   f'Write an essay on the task in at least {lo} and no more than {hi} words. After you hand in, the AI marks it.'),
                      'task': {'id': w['id'], 'title': w['title'], 'prompt': w['prompt'], 'zh': w['zh'], 'words': [lo, hi]}, 'source': W.SOURCE})
        kept['writing'] = w['id']
    else:
        why['writing'] = why['translation'] = ('要登录后由 AI 批改', 'the AI marks them once you sign in')
    listen = _listening(c, uid, rnd, e['reading'])
    if listen:
        voices, version = nx.audio_index()
        shown.append({'key': 'listening', 'title': L('听力', 'Listening'), 'minutes': mins['listening'],
                      'hint': L('听录音，回答问题。每段最多听两遍，听的时候看不到原文；题目可以先看。',
                                   'Listen and answer. Each recording plays at most twice, without the text; you can read the questions first.'),
                      'passages': [{'pack': p['id'], 'body': p['body'], 'audio': {'voices': voices.get(p['id'], []), 'version': version},
                                    'items': [{'prompt': q['prompt'], 'options': q['options']} for q in p['questions'][:LISTEN_Q]]} for p in listen]})
        kept['listening'] = [{'pack': p['id'], 'answer': q['answer'], 'evidence': q.get('evidence', '')} for p in listen for q in p['questions'][:LISTEN_Q]]
    else:
        why['listening'] = ('现在没有合适的听力材料', 'no listening passage is ready')
    for tid in ('banked', 'match'):
        t = sp._type(exam, tid)
        if not t:
            why[tid] = ('这个考试还没有这种题', 'none written for this exam yet')
            continue
        st = sp._next_set(c, uid, exam, t)
        title = dict((k, (zh, en)) for k, zh, en, _ in SECTIONS)[tid]
        shown.append({'key': tid, 'title': L(*title), 'minutes': mins[tid], 'hint': t['how'], 'type': tid, 'set': sp._public_set(t, st)})
        kept[tid] = st['id']
    reading = _reading(c, uid, rnd, e['reading'], n, avoid={p['id'] for p in listen})
    if reading:
        shown.append({'key': 'reading', 'title': L('阅读 · 仔细阅读', 'Reading · Careful reading'), 'minutes': mins['reading'],
                      'hint': L('读短文，回答问题', 'Read and answer'),
                      'passages': [{'pack': p['id'], 'title': p.get('title_en') or p['title'], 'body': p['body'],
                                    'items': [{'prompt': q['prompt'], 'options': q['options']} for q in p['questions'][:READING_Q]]} for p in reading]})
        kept['reading'] = [{'pack': p['id'], 'answer': q['answer'], 'evidence': q.get('evidence', '')} for p in reading for q in p['questions'][:READING_Q]]
    if uid:
        t = _written(c, uid, exam, 'translation')
        import exam_written as W
        shown.append({'key': 'translation', 'title': L('翻译', 'Translation'), 'minutes': mins['translation'],
                      'hint': L('把这段中文译成英文。交卷后 AI 批改，逐句改错，给一版改好的译文。',
                                   'Put this Chinese paragraph into English. After you hand in, the AI corrects it sentence by sentence.'),
                      'task': {'id': t['id'], 'title': t['title'], 'zh': t['zh']}, 'source': W.SOURCE})
        kept['translation'] = t['id']
    have = [x['key'] for x in shown]
    return shown, kept, intro(exam, have, why), sum(x['minutes'] for x in shown)


def paper(c, uid, exam):
    """A new practice set. The answers stay on the server with the paper; it can be handed in once."""
    import vocab_service as vs
    e = EXAMS.get(exam)
    if not e or e['book'] not in vs.book_words():  # 中考、高考、专四、专八 need their data books
        return {'error': '没有这个考试'}, 400
    now = time.time()
    c.execute('DELETE FROM next_exam_papers WHERE created<?', (now - PAPER_TTL,))
    # Unfinished papers are kept only a few at a time: five per learner, three hundred for all guests together.
    if uid:
        c.execute('DELETE FROM next_exam_papers WHERE user_id=? AND id NOT IN (SELECT id FROM next_exam_papers WHERE user_id=? ORDER BY created DESC LIMIT 4)', (uid, uid))
    else:
        c.execute('DELETE FROM next_exam_papers WHERE user_id IS NULL AND id NOT IN (SELECT id FROM next_exam_papers WHERE user_id IS NULL ORDER BY created DESC LIMIT 299)')
    rnd = random.Random()
    n, minutes = _sized(c, uid, exam)
    pid = secrets.token_urlsafe(12)
    if exam in FULL:  # 四级、六级: the paper's parts in its order
        parts, kept, words, minutes = _full_paper(c, uid, exam, e, rnd, n)
        content = {**kept, 'full': [x['key'] for x in parts], 'minutes': minutes}
        c.execute('INSERT INTO next_exam_papers(id,user_id,exam,content,created) VALUES(?,?,?,?,?)', (pid, uid, exam, json.dumps(content, ensure_ascii=False), now))
        c.commit()
        return {'paper': pid, 'exam': exam, 'title': e['title'], 'minutes': minutes, 'note': NOTE, 'intro': words, 'full': True, 'parts': parts}, 200
    vocab, grammar, reading = _vocab(rnd, e['book'], VOCAB_N), _grammar(c, rnd, e['levels'], GRAMMAR_N), _reading(c, uid, rnd, e['reading'], n)
    content = {'vocab': vocab, 'grammar': [{'id': q['id']} for q in grammar],
               'reading': [{'pack': p['id'], 'answer': q['answer'], 'evidence': q.get('evidence', '')} for p in reading for q in p['questions'][:READING_Q]],
               'minutes': minutes}
    c.execute('INSERT INTO next_exam_papers(id,user_id,exam,content,created) VALUES(?,?,?,?,?)', (pid, uid, exam, json.dumps(content, ensure_ascii=False), now))
    c.commit()
    parts = [{'key': 'vocab', 'title': '词汇', 'hint': '选出单词的中文意思', 'items': [{k: v[k] for k in ('word', 'phonetic', 'options')} for v in vocab]},
             {'key': 'grammar', 'title': '语法', 'hint': '选出最合适的一项', 'items': grammar}]
    if reading:
        parts.append({'key': 'reading', 'title': '阅读', 'hint': '读短文，回答问题',
                      'passages': [{'pack': p['id'], 'title': p.get('title_en') or p['title'], 'body': p['body'],
                                    'items': [{'prompt': q['prompt'], 'options': q['options']} for q in p['questions'][:READING_Q]]} for p in reading]})
    return {'paper': pid, 'exam': exam, 'title': e['title'], 'minutes': minutes, 'note': NOTE, 'parts': parts}, 200


def _choice(x, n):
    return x if type(x) is int and 0 <= x < n else None


def _passages(c, uid, keyed, picks, skill, exam=None):
    """Questions on passages (仔细阅读, 听力) marked, and for a learner each one missed (not left blank) as the card of
    that question in 学一篇 (nx.check), its passage with it; no commit."""
    out = [{'correct': _choice(x, 4) == r['answer'], 'answer': r['answer'], 'evidence': r['evidence'], 'pack': r['pack']} for r, x in zip(keyed, picks)]
    if uid:
        sk, seen = __import__('skills_service'), {}
        for r, pick in zip(out, picks):
            k = seen[r['pack']] = seen.get(r['pack'], -1) + 1  # the passage's questions in order
            row = nx._pack_row(c, uid, r['pack']) if not r['correct'] and _choice(pick, 4) is not None else None
            qs = json.loads(row['content']).get('questions') or [] if row else []
            if k < len(qs):
                q = qs[k]
                sk.add_mistake(c, uid, 'question', q['prompt'], f"q:{r['pack']}:{k}", q.get('evidence', ''), '', skill, pack=r['pack'],
                               extra={'options': q['options'], 'answer': q['answer'], 'evidence': q.get('evidence', ''), **({'exam': exam} if exam else {})}, commit=False)
    return out


def _result(c, uid, exam, pid, parts, seconds, minutes):
    score, total = sum(p['right'] for p in parts), sum(p['of'] for p in parts)
    c.execute('DELETE FROM next_exam_papers WHERE id=?', (pid,))
    if uid:
        c.execute('INSERT INTO next_exam_results(user_id,exam,paper,score,total,parts,seconds,created) VALUES(?,?,?,?,?,?,?,?)',
                  (uid, exam, pid, score, total, json.dumps(parts, ensure_ascii=False), seconds, time.time()))
    c.commit()
    return {'exam': exam, 'title': EXAMS[exam]['title'], 'score': score, 'total': total, 'pct': round(100 * score / total) if total else 0,
            'seconds': seconds, 'minutes': minutes or EXAMS[exam]['minutes'], 'parts': parts, 'saved': bool(uid), 'paper': pid}


def _submit_full(c, uid, exam, pid, content, answers, seconds):
    """A 四六级 set handed in: 听力、选词填空、长篇匹配、仔细阅读 marked here (写作 and 翻译 come after, from
    writing_service, into written())."""
    import exam_sprint as sp
    titles = {k: L(zh, en) for k, zh, en, _ in SECTIONS}
    picks = lambda key, n: [(answers.get(key) or [])[i] if isinstance(answers.get(key), list) and i < len(answers[key]) else None for i in range(n)]
    out, parts = {}, []
    for key in content['full']:
        if key in ('listening', 'reading'):
            keyed = content.get(key) or []
            out[key] = _passages(c, uid, keyed, picks(key, len(keyed)), key, exam)
            if uid and key == 'reading':  # 仔细阅读 counts as reading (exam_sprint.reading_evidence)
                sp.reading_evidence(c, uid, exam, [(_choice(x, 4) is not None, r['correct']) for r, x in zip(out[key], picks(key, len(keyed)))])
        elif key in ('banked', 'match'):
            t = sp._type(exam, key)
            st = next((x for x in t['sets'] if x['id'] == content[key]), None) if t else None
            if not st:
                continue
            items = sp.score_set(t, st, picks(key, len(st['items'])))
            if uid:
                sp.record_set(c, uid, exam, t, st, items)  # 题型专练 counts it: its next set is another one
                if t['kind'] in sp.READING_KINDS:  # 长篇匹配 counts as reading too
                    sp.reading_evidence(c, uid, exam, [(x['choice'] is not None, x['correct']) for x in items])
            out[key] = items
        else:
            continue  # 写作、翻译: marked by the AI after this
        parts.append({'key': key, 'title': titles[key], 'right': sum(x['correct'] for x in out[key]), 'of': len(out[key])})
    r = _result(c, uid, exam, pid, parts, seconds, content.get('minutes'))
    r.update(out, full=True, written=[k for k in content['full'] if k in ('writing', 'translation')], history=history(c, uid, exam))
    return r, 200


WRITTEN = {'cet': 'writing', 'zh2en': 'translation'}  # writing_service's type -> the part of a 四六级 set


def written(c, uid, paper, typ, r):
    """A 四六级 set's 写作 or 翻译, marked by writing_service, put into the set's result (its parts, as the other parts
    are): 写作 by its four rubric scores (out of 20) and its 15-point band, 翻译 by how many corrections it had (the
    marking of a translation has no score). True when the set was found."""
    key = WRITTEN.get(typ)
    row = c.execute('SELECT id, exam, parts FROM next_exam_results WHERE user_id=? AND paper=?', (uid, paper)).fetchone() if key and uid and isinstance(paper, str) else None
    if not row or row['exam'] not in FULL:
        return False
    title = {k: L(zh, en) for k, zh, en, _ in SECTIONS}[key]
    part = {'key': key, 'title': title, 'fixes': len(r.get('fixes') or [])}
    if key == 'writing' and r.get('scores'):
        part.update(right=sum(r['scores'].values()), of=20, band=(r.get('band') or {}).get('range'))
    order = [k for k, *_ in SECTIONS]
    parts = sorted([p for p in json.loads(row['parts']) if p.get('key') != key] + [part], key=lambda p: order.index(p['key']) if p.get('key') in order else 99)
    c.execute('UPDATE next_exam_results SET parts=? WHERE id=?', (json.dumps(parts, ensure_ascii=False), row['id']))
    c.commit()
    return True


def submit(c, uid, data):
    pid = data.get('paper')
    row = c.execute('SELECT * FROM next_exam_papers WHERE id=?', (pid if isinstance(pid, str) else '',)).fetchone()
    if not row or row['user_id'] != uid:
        return {'error': '这份练习已经交过或已过期，重新开始一份吧'}, 404
    exam, content = row['exam'], json.loads(row['content'])
    answers = data.get('answers') if isinstance(data.get('answers'), dict) else {}
    seconds = data.get('seconds') if type(data.get('seconds')) is int and 0 <= data.get('seconds') <= 6 * 3600 else 0
    if content.get('full'):
        return _submit_full(c, uid, exam, pid, content, answers, seconds)
    def get(key, i):
        xs = answers.get(key)
        return xs[i] if isinstance(xs, list) and i < len(xs) else None
    import vocab_service as vs
    # a missed word carries its own recording (as in the word books), so 没认出的词 plays it, not a voice
    vocab = []
    for i, v in enumerate(content['vocab']):
        ok = _choice(get('vocab', i), 4) == v['answer']
        vocab.append({'word': v['word'], 'correct': ok, 'answer': v['options'][v['answer']], **({} if ok else {'audio': vs.word_audio(v['word'].lower())})})
    grammar = []
    for i, g in enumerate(content['grammar']):
        q = c.execute('SELECT id, node, prompt, options, answer, explanation FROM questions WHERE id=?', (g['id'],)).fetchone()
        if not q:
            continue
        opts = json.loads(q['options'])
        pick = _choice(get('grammar', i), len(opts))
        grammar.append({'id': q['id'], 'node': q['node'], 'prompt': q['prompt'], 'options': opts, 'correct': pick == q['answer'], 'choice': pick,
                        'answer': q['answer'], 'explanation': q['explanation'] or ''})
    keyed = content.get('reading') or []
    reading = _passages(c, uid, keyed, [get('reading', i) for i in range(len(keyed))], 'reading', exam)
    parts = [{'key': k, 'title': t, 'right': sum(x['correct'] for x in xs), 'of': len(xs)}
             for k, t, xs in (('vocab', '词汇', vocab), ('grammar', '语法', grammar), ('reading', '阅读', reading)) if xs]
    if uid:  # kept with the result (_result commits)
        now = time.time()
        ev, sk = __import__('event_service'), __import__('skills_service')
        day = int(now // 86400)
        for g in grammar:
            if g['choice'] is None:
                continue  # left blank under time pressure: no evidence either way
            ev.record(c, uid, g['node'], f"next-exam:{g['id']}:{day}", 'choice', str(g['id']), 'exam:' + exam, int(g['correct']), 0, 'rule', {'choice': g['choice'], 'from': 'exam'})
            GB.schedule(c, uid, g['node'], g['correct'], now)
            if not g['correct']:
                sk.add_mistake(c, uid, 'question', g['prompt'], f"gq:{g['id']}", '', '', 'grammar', node=g['node'],
                               extra={'options': g['options'], 'answer': g['answer'], 'evidence': g['explanation']}, commit=False)
        # the reading counts as reading (radar, 建议换水平; its missed questions are cards in _passages), and a missed
        # word comes back: its meaning picked again
        picked = [_choice(get('reading', i), 4) for i in range(len(keyed))]
        __import__('exam_sprint').reading_evidence(c, uid, exam, [(pick is not None, r['correct']) for r, pick in zip(reading, picked)])
        for i, v in enumerate(content['vocab']):
            pick = _choice(get('vocab', i), 4)
            if pick is not None and pick != v['answer']:
                sk.add_mistake(c, uid, 'question', v['word'], f"xq:{exam}:word:{v['word'].lower()}", v['options'][v['answer']], '', 'vocabulary',
                               extra={'options': v['options'], 'answer': v['answer'], 'evidence': '', 'exam': exam}, commit=False)
    out = _result(c, uid, exam, pid, parts, seconds, content.get('minutes'))
    titles = {k: v['title'] for k, v in nx.nodes_meta(c).items()}
    out.update(vocab=vocab, grammar=[{'id': g['id'], 'correct': g['correct'], 'answer': g['answer'], 'explanation': g['explanation'],
                                      'node': g['node'], 'node_title': titles.get(g['node'], '')} for g in grammar],
               reading=reading, history=history(c, uid, exam))
    return out, 200
