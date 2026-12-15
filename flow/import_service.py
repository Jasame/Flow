"""我的文章: learners paste any English text (a paper, a news story, a chapter) and study it with Flow's tools.

An imported article becomes a private material (lab_packs.owner = the learner), so the whole study page works
on it: tap a word, AI sentence explanations, pre-reading words, read-along with the browser voice, saving
words, dictation, shadowing and output practice. An optional AI pass adds a Chinese summary, two questions,
useful expressions and key vocabulary, all checked against the text.
"""
import hashlib
import json
import re
import time

import next_service as nx

MAX_ARTICLES = 60


def _level(body):
    """Rough CEFR from word frequency: share of words outside the most common bands."""
    ranks = [nx.easiest_rank(w) for w in nx.WORD.findall(body)]
    ranks = [r for r in ranks if r < 99999] or [3000]
    hard = sum(r > 3000 for r in ranks) / len(ranks)
    rare = sum(r > 8000 for r in ranks) / len(ranks)
    words = len(ranks)
    avg_len = words / max(1, len(nx.sentences(body)))
    if rare > 0.06 or (hard > 0.18 and avg_len > 22):
        return 'C1'
    if hard > 0.12 or avg_len > 20:
        return 'B2'
    if hard > 0.06 or avg_len > 13:
        return 'B1'
    return 'A2'


THEME_WORDS = {  # a few telling words per topic, to file an imported article where the learner would look for it
    'work': 'meeting colleague colleagues manager client clients project deadline office team career job jobs salary company boss email interview business customer market'.split(),
    'campus': 'student students university college campus professor lecture exam exams course semester classmates homework library degree'.split(),
    'travel': 'travel trip flight hotel airport passport tourist train station journey luggage visa destination ticket'.split(),
    'science': 'scientists research study studies experiment data researchers energy climate species brain cells planet technology evidence'.split(),
    'culture': 'culture festival tradition traditional art music museum history film language customs heritage'.split(),
}


def guess_theme(body):
    words = re.findall(r'[a-z]+', body.lower())
    score = {t: sum(words.count(w) for w in ws) for t, ws in THEME_WORDS.items()}
    best = max(score, key=score.get)
    return best if score[best] >= 2 else 'life'


# 自然分段 (the owner, 2026-11-28: 「自然分段，包括粘贴过来的内容，要识别格式并分段」): what was pasted becomes paragraphs
# (a blank line between them) and lines (a list's items, a dialogue's turns, an email's greeting and sign-off), and the
# lines a web page or a PDF wrapped are joined again. next_service splits it into sentences and the page shows both.
ITEM = re.compile(r'(?:[-•*·–]|\d{1,2}[.)]|[a-zA-Z]\))\s+\S')          # - item, • item, 1. item, 2) item, a) item
TURN = re.compile(r"[A-Z][A-Za-z'.]*(?: [A-Z][A-Za-z'.]*)?:\s")            # Anna: …, Mr Lee: …
END = re.compile(r'[.!?…]["”’)\]]*$')                                     # a sentence ends the line
SPACE = re.compile(r'[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+')  # tabs and the spaces a web page or PDF has


def layout(text):
    """Pasted text as paragraphs and lines: Windows and old Mac line ends, tabs, no-break spaces and invisible characters
    made plain; each run of lines between blank lines read as one block (_block)."""
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\u2028', '\n').replace('\u2029', '\n\n')
    text = re.sub('[\u200b\u200c\u200d\u2060\ufeff\u00ad]', '', text)
    blocks, cur = [], []
    for raw in text.split('\n'):
        line = SPACE.sub(' ', raw).strip()
        if line:
            cur.append((line, len(raw) - len(raw.lstrip(' \t\u00a0\u3000'))))
        elif cur:
            blocks.append(cur)
            cur = []
    blocks = [b for b in blocks + [cur] if b]
    return '\n\n'.join(_block(b, len(blocks) > 1) for b in blocks)


def _heading(line):
    """A title or heading on its own line: short, no punctuation at its end, its words capitalised (Why Sleep Matters,
    HOW TO SLEEP BETTER, 2.1 Methods)."""
    words = line.split()
    if END.search(line) or line.endswith((',', ';', ':')) or len(line) > 70 or not 1 <= len(words) <= 10:
        return False
    big = [w for w in words if len(w) > 3]
    return (line.isupper() or not big or sum(w[:1].isupper() for w in big) * 2 > len(big)
            or bool(re.match(r'(?:\d+(?:\.\d+)*|Chapter|Part|Section|Unit)\b', line)))


def _block(lines, spaced=False):
    """One block of lines as paragraphs (\\n\\n), lines (\\n) and wrapped lines joined (a space). A block is wrapped (a PDF,
    a web page copied with its line width) when most of its lines run to about the same length and stop mid-sentence.
    spaced: the text puts blank lines between its paragraphs, so a single line break inside one is only a line break."""
    texts, indents = [t for t, _ in lines], [i for _, i in lines]
    longest = max(len(t) for t in texts)
    full = lambda t: len(t) >= max(35, 0.7 * longest)  # as long as the lines around it: where a wrap falls
    short = lambda t: len(t.split()) <= 5
    inner = texts[:-1]
    wrapped = len(inner) >= 2 and longest <= 150 and sum(full(t) and not END.search(t) and not t.endswith((',', ';', ':')) for t in inner) * 2 >= len(inner)
    out = texts[0]
    for k in range(1, len(texts)):
        prev, nxt = texts[k - 1], texts[k]
        if ITEM.match(nxt) or TURN.match(nxt):  # a list's item, a dialogue's turn: a line of its own
            sep = '\n'
        elif nxt[:1].islower() or nxt[:1] in ',;)':  # the sentence goes on: a wrapped line
            sep = ' '
            hy = re.search(r'([A-Za-z]+)-$', prev)
            if hy and re.match(r'[a-z]', nxt):  # infor- / mation: one word again; well- / known keeps its hyphen
                word = hy.group(1) + re.match(r'[a-z]+', nxt).group(0)
                out, sep = (out[:-1], '') if nx.easiest_rank(word.lower()) < 99999 else (out, '')
        elif wrapped and full(prev) and not END.search(prev):  # wrapped before a capital (a name, I)
            sep = ' '
        elif short(nxt) and nxt.endswith(','):  # 「Best wishes,」 after the text
            sep = '\n\n' if END.search(prev) else '\n'
        elif prev.endswith(',') and short(prev):  # 「Hi Daniel,」 above the text, 「Best wishes,」 above the name
            sep = '\n' if short(nxt) and not END.search(nxt) else '\n\n'
        elif prev.endswith((',', ':', ';')):
            sep = '\n'
        elif _heading(prev):
            sep = '\n\n'
        elif wrapped and indents[k] >= 2 and indents[k] > min(indents):  # an indented first line: a new paragraph
            sep = '\n\n'
        elif not END.search(prev):
            sep = ' ' if full(prev) else '\n'
        else:  # a sentence ends the line: in wrapped text the paragraph goes on, else each line is a paragraph
            sep = ' ' if wrapped and full(prev) else '\n' if spaced else '\n\n'
        out += sep + nxt
    return out


ORIGINS = {'paste', 'subtitle', 'pdf'}  # where an imported text came from; the file itself never reaches the server


def _origin(raw):
    """{kind, name} of where the text came from (the page sends it with a file it read in the browser), or None.
    name is the file's own name only: no folders, at most 120 characters."""
    if not isinstance(raw, dict) or raw.get('kind') not in ORIGINS:
        return None
    name = raw.get('name') if isinstance(raw.get('name'), str) else ''
    name = ' '.join(re.split(r'[\\/]', name)[-1].split())[:120]
    return {'kind': raw['kind'], 'name': name}


def save(c, uid, data, recite=False):
    """recite: a text to say from memory (背稿, recite.py): a toast or an opening of a few sentences is one too, so
    PASTE_MIN characters and one sentence are enough."""
    title = data.get('title') if isinstance(data.get('title'), str) else ''
    body = layout(data.get('text') if isinstance(data.get('text'), str) else '')
    low = __import__('recite').PASTE_MIN if recite else 200
    if not low <= len(body) <= 8000:
        return {'error': f'稿子需要 {low}–8000 个字符' if recite else '文章需要 200–8000 个字符'}, 400
    letters = len(re.findall(r'[A-Za-z]', body))
    if letters < 0.6 * len(re.sub(r'\s', '', body)):
        return {'error': '这看起来不是英文文章'}, 400
    if len(nx.sentences(body)) < (1 if recite else 3):
        return {'error': '至少需要 1 个句子' if recite else '至少需要 3 个句子'}, 400
    title = ' '.join(title.split())[:80] or ' '.join(body.split()[:8]) + '…'
    pid = 'imp-' + hashlib.sha256(f'{uid}|{body}'.encode()).hexdigest()[:16]
    if c.execute('SELECT 1 FROM lab_packs WHERE id=?', (pid,)).fetchone():  # the same text again: the one already saved
        if not recite and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='next_recite'").fetchone():
            # imported on purpose now: deleting the 背稿 record made from it no longer deletes the article
            c.execute('UPDATE next_recite SET own_pack=0 WHERE user_id=? AND pack=?', (uid, pid))
            c.commit()
        return {'id': pid, 'existing': True}, 200
    if c.execute("SELECT COUNT(*) FROM lab_packs WHERE owner=? AND origin='import'", (uid,)).fetchone()[0] >= MAX_ARTICLES:
        return {'error': f'最多保存 {MAX_ARTICLES} 篇，先删掉几篇旧的'}, 400
    level = _level(body)
    p = {'id': pid, 'title': title, 'title_en': '', 'summary_zh': '', 'level': 'B2' if level == 'C1' else level, 'cefr': level,
         'theme': data.get('theme') if data.get('theme') in nx.THEMES else guess_theme(body), 'genre': 'article', 'body': body, 'source': '我导入的文章', 'vocabulary': [], 'expressions': [], 'questions': [],
         'knowledge': [], 'grammar': [], 'imported': True}
    origin = _origin(data.get('origin'))
    if origin:
        p['from'] = origin
    c.execute('INSERT INTO lab_packs VALUES(?,?,?,?,?)', (pid, uid, 'import', json.dumps(p, ensure_ascii=False), time.time()))
    c.commit()
    __import__('tts_service').start_pack(uid, pid)  # its 伴读 voice, made in the background (for this learner only)
    return {'id': pid, 'level': level, 'existing': False}, 200


def articles(c, uid):
    out = []
    for r in c.execute("SELECT content, created FROM lab_packs WHERE owner=? AND origin='import' ORDER BY created DESC", (uid,)):
        p = json.loads(r['content'])
        out.append({'id': p['id'], 'title': p['title'], 'level': p.get('cefr') or p['level'], 'words': len(nx.WORD.findall(p['body'])),
                    'enriched': bool(p.get('questions')), 'created': r['created'], 'preview': p['body'][:120], 'from': p.get('from')})
    return {'items': out, 'max': MAX_ARTICLES}


def delete(c, uid, data):
    row = c.execute("SELECT content FROM lab_packs WHERE id=? AND owner=? AND origin='import'", (str(data.get('id', '')), uid)).fetchone()
    n = c.execute("DELETE FROM lab_packs WHERE id=? AND owner=? AND origin='import'", (str(data.get('id', '')), uid)).rowcount
    if n and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='next_recite'").fetchone():
        # 背稿 made from this article: its outline, paragraphs' places and tries go with the text (recite.py)
        rids = c.execute('SELECT id FROM next_recite WHERE user_id=? AND pack=?', (uid, str(data.get('id', '')))).fetchall()
        if rids:
            __import__('progress_service').keep_weeks(c, uid)  # as recite.delete
        for rid, in rids:
            for t in ('next_recite_tries', 'next_recite_paras'):
                c.execute(f'DELETE FROM {t} WHERE recite=?', (rid,))
            c.execute('DELETE FROM next_recite WHERE id=?', (rid,))
        __import__('recite').forget_jobs(c, uid, str(data.get('id', '')))
    c.commit()
    if row:  # its sentences' voice files go with it
        __import__('tts_service').forget_pack(uid, json.loads(row[0]).get('body') or '')
        __import__('listen_mix').forget_pack(uid, str(data.get('id', '')), json.loads(row[0]).get('body') or '')  # 随身听 lessons that played it
    return ({'ok': True}, 200) if n else ({'error': '文章不存在'}, 404)


def enrich(c, uid, data):
    """One AI pass: Chinese summary, two questions, expressions and key words, each checked against the text."""
    from lab_service import run_job, text as clean
    from chat_service import request_model
    row = c.execute("SELECT * FROM lab_packs WHERE id=? AND owner=? AND origin='import'", (str(data.get('id', '')), uid)).fetchone()
    if not row:
        return {'error': '文章不存在'}, 404
    p = json.loads(row['content'])
    body = p['body']
    system = '你是英语阅读老师，为中国学习者准备一篇英文文章的学习材料。所有引用都必须是原文里一字不差的片段。只输出 JSON。'
    user = ('文章：\n' + body + '\n\n输出 JSON：{"summary_zh":"两三句中文导读","level":"A2|B1|B2|C1",'
            '"questions":[{"prompt":"英文理解题","options":["四个选项"],"answer":正确选项序号0-3,"evidence":"原文中的依据（原样片段）"}],'
            '"expressions":[{"text":"原文里的地道搭配（原样）","meaning":"中文","note":"用法说明"}],'
            '"vocabulary":[{"term":"原文里的重点词（原样）","meaning":"中文","example":"一个新例句"}]}。questions 恰好 2 道；expressions 3–5 个；vocabulary 3–5 个。')

    def convert(raw):
        if not isinstance(raw, dict):
            raise ValueError('bad')
        qs = []
        for q in (raw.get('questions') or [])[:2]:
            opts = q.get('options') if isinstance(q, dict) else None
            if (isinstance(opts, list) and len(opts) == 4 and all(isinstance(o, str) and o for o in opts) and isinstance(q.get('answer'), int)
                    and 0 <= q['answer'] < 4 and isinstance(q.get('evidence'), str) and q['evidence'] in body):
                qs.append({'prompt': clean(q.get('prompt'), 3, 300), 'options': [clean(o, 1, 200) for o in opts], 'answer': q['answer'], 'evidence': q['evidence']})
        ex = [{'text': e['text'], 'meaning': clean(e.get('meaning') or '', 0, 120), 'note': clean(e.get('note') or '', 0, 200)}
              for e in (raw.get('expressions') or [])[:5] if isinstance(e, dict) and isinstance(e.get('text'), str) and e['text'] and e['text'] in body]
        vo = [{'term': v['term'], 'meaning': clean(v.get('meaning') or '', 0, 120), 'example': clean(v.get('example') or '', 0, 240)}
              for v in (raw.get('vocabulary') or [])[:5] if isinstance(v, dict) and isinstance(v.get('term'), str) and v['term'] and v['term'] in body]
        if not qs and not ex:
            raise ValueError('nothing usable')
        return {'summary_zh': clean(raw.get('summary_zh') or '', 0, 400), 'level': raw.get('level') if raw.get('level') in ('A2', 'B1', 'B2', 'C1') else None,
                'questions': qs, 'expressions': ex, 'vocabulary': vo}

    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-enrich', p['id'], 'reading', {'id': p['id']},
                             lambda: request_model([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]), convert)
    if status == 200:
        r = result['result']
        p.update({'summary_zh': r['summary_zh'], 'questions': r['questions'], 'expressions': r['expressions'], 'vocabulary': r['vocabulary']})
        if r['level']:
            p['cefr'], p['level'] = r['level'], 'B2' if r['level'] == 'C1' else r['level']
        c.execute('UPDATE lab_packs SET content=? WHERE id=? AND owner=?', (json.dumps(p, ensure_ascii=False), p['id'], uid))
        c.commit()
    return result, status


def get(c, uid, path, q):
    if path == '/api/next/import':
        return articles(c, uid), 200
    return None


def post(c, uid, path, data):
    if path == '/api/next/import':
        return save(c, uid, data)
    if path == '/api/next/import/delete':
        return delete(c, uid, data)
    if path == '/api/next/import/enrich':
        return enrich(c, uid, data)
    return None
