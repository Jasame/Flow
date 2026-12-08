"""写作批改 (练习 → 说和写, PRODUCT-CHANGES 第 4 条, 2026-11-27): a learner's own essay or email, pasted with its line
breaks, marked by the AI. Not tied to a material, unlike 用出来 (output_service), whose correction format it reuses.

POST /api/next/writing {type, text, task?, request_id}
- type: cet (四六级作文), email (工作邮件), free (自由写), or zh2en (中译英: task is one Chinese sentence, text the
  learner's English for it; a 六级 translation question can be pasted as the task). ielts1 and ielts2 (雅思写作练习,
  the 内测版 only) are marked by ielts_writing, which has its own fields and answer.
- One AI job (lab_service.run_job, kind next-writing, the shared daily quota via ai_quota) in the page's language
  (ai_lang: an English page gets its explanations in English).
- The answer: comment, fixes ({from, to, why, node}: output_service's format, only fragments the learner really
  wrote), sentences (each corrected sentence as written and as corrected, with its fixes), corrected (the whole text
  corrected, the learner's line breaks kept), and per type: scores and level (cet, email, free: the writing test's four
  rubric scores), band (cet: the 15-point 四六级 band the scores fall in, an estimate, never an official score), email
  (greeting, paragraphs, closing, tone: each ok and a note).
- The fixes go into 错题本 the way an essay's and a writing test's do (skills_service.mistakes_from_changes), and the
  job is a record in 练习记录 (history_service: kind 'write', pack 'write-<type>')."""
import json
import re
from pathlib import Path

import ai_lang
import next_service as nx
import output_service as out
import skills_service as sk
from lab_service import Shape, mbool, mnum

KIND = 'next-writing'
TYPES = {'cet': '四六级作文', 'email': '工作邮件', 'free': '自由写', 'zh2en': '中译英',
         'ielts1': '雅思写作练习 Task 1', 'ielts2': '雅思写作练习 Task 2'}  # the last two: ielts_writing (雅思备考, the 内测版 only)
TYPES_EN = {'cet': 'CET essay', 'email': 'Work email', 'free': 'Free writing', 'zh2en': 'Chinese to English',
            'ielts1': 'IELTS Writing practice, Task 1', 'ielts2': 'IELTS Writing practice, Task 2'}
MIN_WORDS, MAX_WORDS, MAX_CHARS = 10, 600, 4000  # an essay or an email: at least a few sentences, at most a long essay
ZH_MAX, EN_MAX, TASK_MAX = 300, 800, 600  # 中译英: one sentence (or a 六级 paragraph's worth); the task line of the others
MAX_FIXES = 12  # shown on the page
MISTAKES_MAX = 3  # of them, into 错题本 a time (B7's plan 12-01: a few that matter, not a dozen to review)
RUBRIC = __import__('ability_radar').RUBRIC['writing']  # the writing test's four scores (content, organization, accuracy, range)
CET_BANDS = ((1, 3), (4, 6), (7, 9), (10, 12), (13, 15))  # 四六级作文's five bands of a 15-point score
IELTS = ('ielts1', 'ielts2')
EMAIL_PARTS = ('greeting', 'paragraphs', 'closing', 'tone')
HAN = re.compile('[㐀-鿿]')


def keep_lines(s):
    """What the learner pasted, its line breaks kept: \\r\\n as \\n, spaces at line ends gone, at most one blank line."""
    s = s.replace('\r\n', '\n').replace('\r', '\n')
    s = '\n'.join(line.rstrip() for line in s.split('\n'))
    return re.sub(r'\n{3,}', '\n\n', s).strip()


def band(scores):
    """The 四六级 band four 1–5 scores fall in: their total (4–20) on 15 points, as {'range': '7–9', 'of': 15}."""
    points = round(sum(scores.values()) * 15 / 20)
    lo, hi = next(b for b in CET_BANDS if b[0] <= points <= b[1])
    return {'range': f'{lo}–{hi}', 'of': 15}


def _squash(s):
    return ' '.join(s.split()).lower()


def _same(a, b):
    """a correction that changes nothing: the same words once case, spaces and the punctuation at either end are put aside"""
    trim = lambda s: _squash(s).strip(' .,;:!?\'"“”‘’。，；：！？')
    return trim(a) == trim(b)


def _fixes(raw, text, valid):
    """The model's corrections in output_service's format, only those whose 'from' the learner wrote (spaces and case
    aside) within one sentence: a correction of something not in the text, or across two sentences (逐句改错 shows each
    under its sentence, so it would be shown nowhere), is not shown, and not put into 错题本. 'from' at most 160
    characters, as a mistake card takes (skills_service.mistakes_from_changes), so the page's count is the cards'."""
    have, outl = [_squash(x) for x in nx.sentences(text)], []
    for ch in (raw if isinstance(raw, list) else [])[:MAX_FIXES * 2]:
        if not isinstance(ch, dict) or not isinstance(ch.get('to'), str) or not ch['to'].strip() or not isinstance(ch.get('from'), str):
            continue
        frm, to = ' '.join(ch['from'].split()), ' '.join(ch['to'].split())[:200]
        if not frm or len(frm) > 160 or _same(frm, to) or not any(_squash(frm) in x for x in have):
            continue
        outl.append({'from': frm, 'to': to, 'why': out._clean(ch.get('why') or '—', 1, 300),
                     'node': ch.get('node') if ch.get('node') in valid else None})
        if len(outl) == MAX_FIXES:
            break
    return outl


def _replace(s, frm, to):
    """s with frm (first time, case and spaces as written or not) put as to."""
    if frm in s:
        return s.replace(frm, to, 1)
    m = re.search(r'\s+'.join(re.escape(w) for w in frm.split()), s, re.I)
    return s[:m.start()] + to + s[m.end():] if m else s


def sentences(text, fixes):
    """Each sentence with a correction, as written and as corrected (用出来's 你写的 / 改对之后), and its fixes' indices."""
    outl, used = [], set()
    for s in nx.sentences(text):
        idx = [k for k, f in enumerate(fixes) if k not in used and _squash(f['from']) in _squash(s)]
        if not idx:
            continue
        better = s
        for k in idx:
            better = _replace(better, fixes[k]['from'], fixes[k]['to'])
        used.update(idx)
        outl.append({'original': s, 'better': better, 'fixes': idx})
    return outl


def _applied(text, fixes):
    for f in fixes:
        text = _replace(text, f['from'], f['to'])
    return text


def _read(data):
    """(type, text, task) as the learner sent them, or an error answer."""
    typ = data.get('type')
    if typ not in TYPES or typ in IELTS:
        return None, None, None, ({'error': '请选择写作类型'}, 400)
    text, task = data.get('text'), data.get('task') if data.get('task') is not None else ''
    if not isinstance(text, str) or not isinstance(task, str):
        return None, None, None, ({'error': '写作内容不完整'}, 400)
    text, task = keep_lines(text), keep_lines(task)
    if typ == 'zh2en':
        if not 2 <= len(task) <= ZH_MAX or not HAN.search(task):
            return None, None, None, ({'error': f'先写下要翻译的中文（{ZH_MAX} 字以内）'}, 400)
        if len(text) > EN_MAX:
            return None, None, None, ({'error': f'译文最多 {EN_MAX} 个字符'}, 400)
        if len(nx.WORD.findall(text)) < 2:
            return None, None, None, ({'error': '请用英文写至少 2 个词'}, 400)
        return typ, text, task, None
    if len(task) > TASK_MAX:
        return None, None, None, ({'error': f'题目或要求最多 {TASK_MAX} 个字'}, 400)
    words = len(nx.WORD.findall(text))
    if len(text) > MAX_CHARS or words > MAX_WORDS:
        return None, None, None, ({'error': f'最多 {MAX_WORDS} 个英文词（{MAX_CHARS} 个字符）'}, 400)
    if words < MIN_WORDS:
        return None, None, None, ({'error': f'请用英文写至少 {MIN_WORDS} 个词'}, 400)
    return typ, text, task, None


def prompt(c, typ, text, task, level):
    """(system, user) for one marking. The format strings ask for the explanations in the page's language (ai_lang)."""
    w = ai_lang.word()
    scored = typ != 'zh2en'
    if typ == 'zh2en':
        system = ('你是翻译老师，批改一位中国学习者把一句中文译成英文的译文：意思是否准确完整、表达是否自然。'
                  '学习者的译文意思对、表达自然的，不同于你的说法也算对，不要硬改。')
    else:
        system = ('你是英语写作老师，批改一位中国学习者写的' + TYPES[typ] + '。逐句看：只改确实写错或明显不地道的地方，'
                  '保留学习者的意思和写法，不要编造学习者没写的内容。')
        if typ == 'cet':
            system += '这是一篇大学英语四六级作文：评语联系四六级作文的要求（切题、结构清楚、语言准确），但不要给出任何官方分数。'
        elif typ == 'email':
            system += ('这是一封工作邮件：另外检查四项：称呼（greeting）、分段（paragraphs）、结尾和落款（closing）、'
                       '语气是否得体、礼貌、清楚（tone），每项写 ok（true 或 false）和一句' + w + '说明。')
        system += '四个维度各打 1–5 分：' + '、'.join(f'{zh}（{k}）' for k, zh in RUBRIC) + '。'
    system += ('fixes 列出要改的地方（最多 ' + str(MAX_FIXES) + ' 条，没有就给空数组）：from 必须从学习者的原文里逐字照抄，'
               '只抄要改的那一小段；to 是改后的这一段。corrected 是改好的全文：只改 fixes 里的地方，'
               '原文的分段和换行原样保留（用 \\n 表示换行）。只输出 JSON。'
               '\n可用语法节点：' + nx._node_list(c) +
               '\n\n输出 JSON：{"comment":"两三句' + w + '总评，先说优点",' +
               ('"scores":{' + ','.join(f'"{k}":1-5' for k, _ in RUBRIC) + '},"level":"A2|B1|B2|C1（这篇体现的水平）",' if scored else '') +
               ('"email":{' + ','.join(f'"{k}":{{"ok":true,"note":"{w}一句"}}' for k in EMAIL_PARTS) + '},' if typ == 'email' else '') +
               '"fixes":[' + out.fix() + '],"corrected":"改好的全文（英文）"}'
               '\n\n' + ai_lang.note(level, out.LEVEL_NOTE.get(level, '')) + ai_lang.tail())
    if typ == 'zh2en':
        user = '中文原句：' + task + '\n\n学习者的英文译文：\n' + text
    else:
        user = (('题目或要求：' + task + '\n\n') if task else '') + '学习者写的' + TYPES[typ] + '：\n' + text
    return system, user


def write(c, uid, data):
    if data.get('type') in IELTS:  # 雅思写作批改: its own marking (ielts_writing; refused there with the switch off)
        return __import__('ielts_writing').write(c, uid, data)
    typ, text, task, err = _read(data)
    if err:
        return err
    level = (nx.profile(c, uid) or {}).get('level') or 'B1'
    meta = nx.nodes_meta(c)
    system, user = prompt(c, typ, text, task, level)
    scored = typ != 'zh2en'

    def convert(raw):
        if not isinstance(raw, dict):
            raise Shape('json_shape')
        fixes = _fixes(raw.get('fixes'), text, meta)
        for f in fixes:
            if f['node']:
                f['node_title'] = meta[f['node']]['title']  # 用出来's chip (24-study-output.js renderResult)
        corrected = keep_lines(out._clean(raw.get('corrected') or '', 0, MAX_CHARS + 2000))
        if not corrected or ('\n' in text and '\n' not in corrected):
            corrected = _applied(text, fixes)  # missing, or its lines run together: the learner's text with the fixes
        r = {'type': typ, 'comment': out._clean(raw.get('comment'), 1, 500, 'comment_empty'), 'fixes': fixes,
             'sentences': sentences(text, fixes), 'corrected': corrected, 'text': text, 'task': task}
        if scored:
            s = raw.get('scores')
            if not isinstance(s, dict):
                raise Shape('scores_missing')
            r['scores'] = {k: int(round(mnum(s.get(k), 1, 5, default=1))) for k, _ in RUBRIC}
            r['level'] = raw.get('level') if raw.get('level') in sk.LEVELS else None
        if typ == 'cet':
            r['band'] = band(r['scores'])
        if typ == 'email':
            e = raw.get('email')
            if not isinstance(e, dict):
                raise Shape('email_missing')
            r['email'] = {k: {'ok': mbool((e.get(k) or {}).get('ok') if isinstance(e.get(k), dict) else None, 'email_' + k),
                              'note': out._clean((e.get(k) or {}).get('note') if isinstance(e.get(k), dict) else '', 0, 300)} for k in EMAIL_PARTS}
        return r

    skill = 'translation' if typ == 'zh2en' else 'writing'
    result, status = out._ai(c, uid, data, KIND, 'write-' + typ, skill, {'type': typ, 'task': task, 'text': text}, system, user, convert)
    if status == 200 and scored:
        result['result']['score'] = out.essay_score(result['result'])  # out of 1, as an essay's (added after it is kept)
    if status == 200 and not result.get('replayed'):
        r = result['result']
        rid = str(result.get('request_id') or data.get('request_id', ''))
        if scored:
            sk.log(c, uid, 'writing', 'write', r['score'], r['level'] or level, None, commit=False)
        __import__('progress_service').note_evidence(c, uid, text, r['fixes'], 'write', rid, data.get('assisted'))
        # what the AI corrected goes to 错题本, as an essay's and a writing test's do (the page says so)
        sk.mistakes_from_changes(c, uid, r['fixes'], text, skill, None, limit=MISTAKES_MAX, request_id=rid,
                                 kind='translate' if typ == 'zh2en' else 'write', assisted=data.get('assisted'))
    return result, status


# ---------- 雅思写作练习的题目 (2026-12-08, shared notes ielts/split.md 二 4; the 内测版 only: nx.ielts) ----------
# The questions are 语流's own (B4, corpus_data/ielts_writing.json), read here for the page's list (GET
# /api/next/ielts/writing) and for the marking (ielts_prompt: a Task 1's figures are checked against its chart data,
# which is also what the page draws, so the model is never shown a picture). A file not on this server yet, or an
# entry that is not whole, is simply not there: the page shows what can really be practised.
IELTS_FILE = Path(__file__).resolve().parent / 'corpus_data' / 'ielts_writing.json'
IELTS_TASKS = {1: ('ielts1', 150, 20), 2: ('ielts2', 250, 40)}  # task → (type, its least words, its minutes)
IELTS_CHARTS = ('line', 'bar', 'pie', 'table')  # the charts the page can draw from data
IELTS_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
IELTS_LABELS, IELTS_SERIES, IELTS_VALUE_MAX = 12, 6, 999999  # what the page's drawing holds: labels along x, colours, digits on the axis
_IELTS = {'mtime': None, 'items': []}


def _ielts_chart(ch):
    """A Task 1's chart as the page draws it and the marking reads it, or None when it is not whole: labels along x,
    and series of as many numbers. Each label and each series name is there once (the marking finds a figure by them);
    the numbers are zero or more, with something to draw; a pie is one series of parts, as many as there are colours."""
    if not isinstance(ch, dict) or ch.get('type') not in IELTS_CHARTS:
        return None
    kind, xs, rows = ch['type'], ch.get('x'), ch.get('series')
    text = lambda v, n: v.strip()[:n] if isinstance(v, str) else ''
    same = lambda names: len({' '.join(v.lower().split()) for v in names}) != len(names)  # as the marking compares names
    if not isinstance(xs, list) or not isinstance(rows, list) or any(isinstance(v, bool) or not isinstance(v, (str, int)) for v in xs):
        return None
    x = [text(v, 40) if isinstance(v, str) else str(v) for v in xs]
    if not 2 <= len(x) <= (IELTS_SERIES if kind == 'pie' else IELTS_LABELS) or not all(x) or same(x):
        return None
    series = []
    for sr in rows:
        vals, name = (sr.get('values'), text(sr.get('name'), 40)) if isinstance(sr, dict) else (None, '')
        if not isinstance(vals, list) or len(vals) != len(x) or not name and kind != 'pie':
            return None
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= IELTS_VALUE_MAX for v in vals):  # (NaN is not >= 0)
            return None
        series.append({'name': name, 'values': vals})
    if not 1 <= len(series) <= (1 if kind == 'pie' else IELTS_SERIES) or same([sr['name'] for sr in series]):
        return None
    if kind == 'pie' and not all(v > 0 for v in series[0]['values']) or not any(v > 0 for sr in series for v in sr['values']):
        return None  # nothing to draw
    return {'type': kind, 'title': text(ch.get('title'), 120), 'unit': text(ch.get('unit'), 20), 'x': x, 'series': series}


def _ielts_item(raw):
    task = raw.get('task') if isinstance(raw, dict) else None
    if isinstance(task, bool) or not isinstance(task, int) or task not in IELTS_TASKS:
        return None
    pid, q = raw.get('id'), raw.get('prompt')
    if not isinstance(pid, str) or not IELTS_ID.fullmatch(pid) or len(pid) > 40 or not isinstance(q, str) or not 20 <= len(q.strip()) <= TASK_MAX:
        return None
    typ, words, minutes = IELTS_TASKS[task]
    item = {'id': pid, 'task': task, 'type': typ, 'topic': raw['topic'].strip()[:20] if isinstance(raw.get('topic'), str) else '',
            'prompt': keep_lines(q), 'min_words': words, 'minutes': minutes}
    if task == 1:
        item['chart'] = _ielts_chart(raw.get('chart'))
        if not item['chart']:
            return None  # a Task 1 with nothing to describe
    return item


def ielts_prompts():
    """The questions that can be practised on this server, in the file's order; [] when the file is not here."""
    try:
        m = IELTS_FILE.stat().st_mtime
    except OSError:
        return []
    if _IELTS['mtime'] != m:
        try:
            raw = json.loads(IELTS_FILE.read_text(encoding='utf-8'))
        except (OSError, ValueError):  # gone since the look at it, or not JSON (not UTF-8 is a ValueError too)
            raw = []
        items, seen = [], set()
        for it in map(_ielts_item, raw if isinstance(raw, list) else []):
            if it and it['id'] not in seen:
                seen.add(it['id']); items.append(it)
        _IELTS['items'], _IELTS['mtime'] = items, m
    return _IELTS['items']


def ielts_prompt(pid):
    """One question by its id (with a Task 1's chart data), or None."""
    return next((it for it in ielts_prompts() if it['id'] == pid), None) if isinstance(pid, str) else None


def ielts_list(c, uid):
    """GET /api/next/ielts/writing: the questions, and ready: whether a text can be handed in for marking here (the
    marking of the two IELTS types is on this server). The page shows the practice only when both are there."""
    return {'ready': all(t in TYPES for t, _, _ in IELTS_TASKS.values()), 'tasks': ielts_prompts()}, 200
