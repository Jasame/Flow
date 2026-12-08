"""雅思写作批改 (雅思备考 1c, 2026-12-08; shared notes ielts/split.md 二 4): a Task 1 or Task 2 essay written to one of
Flow's own IELTS-style prompts (writing_service.ielts_prompt), marked by the AI. The 内测版 only (next_service.ielts).

POST /api/next/writing {type: ielts1|ielts2, prompt, text, seconds?, prev?, request_id} — writing_service.write
hands these two types here; with the switch off they are refused as any type the page does not offer is.
- One AI job (kind next-writing, the shared daily quota) asked to list the errors first, then (Task 1) the figures
  the learner wrote and whether there is an overview, and only then the four criteria, each a band (1–9 in half bands)
  with what is good and why it is not a band higher. The criteria are described in Flow's own words (DESCRIPTORS).
- The overall estimate is worked out here, never written by the model: the mean of the four, shown as a range on the
  cautious side (ielts_speaking.band_range). Each criterion is a range too. Task 1 without an overview gets at most 5
  for the task (as the public band descriptors have it); its figures are checked here against the chart's own data.
- range is None, with a reason, when there is too little to go on (under half the words asked for, or the essay is
  not about the prompt); the corrections still come back.
- prev: the request id of a first draft of the same type; prev_range is its estimate (from its record, nothing else
  kept), prev_fixed how many of its corrections no longer appear in this draft.
- The answer is writing_service's (fixes, sentences, corrected, text, task, comment) plus range, criteria, words,
  seconds, figures, notice, reason. Fixes go into 错题本 and the job is a record in 练习记录 (pack write-ielts1/2) the
  way the other 写作批改 types are. Every band is an estimate for practice, never an official score."""
import difflib
import json
import math
import re
import statistics

import ai_lang
import ielts_speaking as ie
import next_service as nx
import output_service as out
import skills_service as sk
import ui_lang
import writing_service as ws
from lab_service import Shape, mbool

TYPES = {'ielts1': 1, 'ielts2': 2}
KIND = ws.KIND
SECONDS_MAX = 3 * 3600
MAX_FIGURES = 8
CRITERIA = ('task', 'coherence', 'lexical', 'grammar')
TITLES = {'task1': ('任务完成', 'Task Achievement'), 'task2': ('任务回应', 'Task Response'),
          'coherence': ('连贯与衔接', 'Coherence and Cohesion'), 'lexical': ('词汇', 'Lexical Resource'),
          'grammar': ('语法', 'Grammatical Range and Accuracy')}
WORD = re.compile(r"[A-Za-z0-9]+(?:['’.,-][A-Za-z0-9]+)*")  # as IELTS counts: numbers are words (60%, 1,200, 2020)
OVERVIEW_CAP = 5.0
DRAFT_ALIKE = 0.5  # a second draft shares at least this much of its words, in order, with the first (difflib ratio)  # Task 1 with no clear overview: the task criterion at most 5

# What each band looks like, in Flow's own words (a summary of the public descriptors, not their text).
DESCRIPTORS = {
    'task1': ('任务完成（Task 1）',
              '8–9：要求全部覆盖，关键特征突出、清楚，数据准确；'
              '7：有清楚的概述（总体趋势或主要差异），关键特征都写到了，个别地方可以更充分；'
              '6：有概述但不够清楚，关键特征都有，但有的细节不相关、不准确或只是机械罗列；'
              '5：没有清楚的概述，机械罗列细节，关键特征不全，数据可能有误；'
              '4：只写了部分要求，关键特征缺失或写错。'),
    'task2': ('任务回应（Task 2）',
              '8–9：题目每一部分都充分回应，立场清楚贯穿全文，论点展开充分、支撑具体；'
              '7：回应了题目每一部分，立场清楚，主要论点有展开，偶尔概括过度或支撑不足；'
              '6：回应了题目各部分，但有的部分不充分，立场有但结论可能不清或重复，论点展开不足；'
              '5：只部分回应题目，立场时有时无，论点少、展开不够，可能有无关内容；'
              '4：回应很少或偏题，立场不清，论点难以辨认或重复。'),
    'coherence': ('连贯与衔接',
                  '8–9：信息和观点排列自然，衔接顺、看不出刻意，分段得当；'
                  '7：逻辑清楚、整体有推进，衔接词恰当但偶尔过多或不足，每段中心清楚；'
                  '6：整体连贯，但句间、段内的衔接有时机械、用错或过多，分段不总合理；'
                  '5：有一定组织但推进不清，衔接词少、不准或重复，分段不当；'
                  '4：信息不连贯，衔接简单且常出错，分段混乱。'),
    'lexical': ('词汇',
                '8–9：词汇丰富灵活，能准确表达细微意思，用词搭配错误很少；'
                '7：词汇有一定广度，用了一些不常见的词和搭配，偶有选词、搭配或拼写错误；'
                '6：词汇够用，尝试较少见的词但不总准确，有拼写或构词错误，但不影响理解；'
                '5：词汇有限，勉强够完成任务，拼写构词错误明显，可能让读者费解；'
                '4：只用基本词汇且重复，错误多到影响理解。'),
    'grammar': ('语法',
                '8–9：句式多样，大多数句子没有错误，只有很少的小错；'
                '7：复杂句用得较多，很多句子没有错误，语法和标点控制得好，偶有小错；'
                '6：简单句和复杂句混用，复杂句不够灵活，有错误但很少影响理解；'
                '5：句式有限，复杂句不如简单句准确，错误频繁，可能让读者费解；'
                '4：句式很少，以简单句为主，错误多，标点常错。'),
}


def count(text):
    return len(WORD.findall(text))


def on():
    """雅思备考's switch (next_service.ielts, PR #682); off where the site has none."""
    f = getattr(nx, 'ielts', None)
    return bool(f and f())


def title(key, task):
    zh, en = TITLES['task%d' % task if key == 'task' else key]
    return ui_lang.L(zh, en)


def _read(data):
    """(typ, item, text, seconds, prev) as the learner sent them, or an error answer."""
    typ = data.get('type')
    if typ not in TYPES or not on():
        return None, None, None, None, None, ({'error': '请选择写作类型'}, 400)
    pid = data.get('prompt')
    find = getattr(ws, 'ielts_prompt', None)  # B9's reader of the prompts file (corpus_data/ielts_writing.json)
    item = find(pid) if find and isinstance(pid, str) and pid else None
    if not item or item.get('task') != TYPES[typ]:
        return None, None, None, None, None, ({'error': '找不到这道题'}, 400)
    text = data.get('text')
    if not isinstance(text, str):
        return None, None, None, None, None, ({'error': '写作内容不完整'}, 400)
    text = ws.keep_lines(text)
    words = count(text)
    if len(text) > ws.MAX_CHARS or words > ws.MAX_WORDS:
        return None, None, None, None, None, ({'error': f'最多 {ws.MAX_WORDS} 个英文词（{ws.MAX_CHARS} 个字符）'}, 400)
    if words < ws.MIN_WORDS:
        return None, None, None, None, None, ({'error': f'请用英文写至少 {ws.MIN_WORDS} 个词'}, 400)
    s = data.get('seconds')
    seconds = int(s) if isinstance(s, (int, float)) and not isinstance(s, bool) and 0 <= s <= SECONDS_MAX else None
    prev = data.get('prev')
    prev = prev if isinstance(prev, str) and 0 < len(prev) <= 80 and prev != str(data.get('request_id', '')) else None
    return typ, item, text, seconds, prev, None


def _chart_lines(chart):
    """A Task 1 chart as the model reads it: its type, title and unit, then one line of data per series."""
    if not isinstance(chart, dict):
        return ''
    xs = chart.get('x') if isinstance(chart.get('x'), list) else []
    lines = ['图的类型：%s；标题：%s；单位：%s' % (chart.get('type') or '', chart.get('title') or '', chart.get('unit') or '')]
    if xs:
        lines.append('横轴（x）：' + ' | '.join(str(x) for x in xs))
    for s in chart.get('series') or []:
        if isinstance(s, dict) and isinstance(s.get('values'), list):
            lines.append('%s：%s' % (s.get('name') or '', ' | '.join('%s=%s' % (x, v) for x, v in zip(xs, s['values']))))
    return '\n'.join(lines)


def prompt(c, task, item, text, words, level):
    """(system, user) for one marking: the errors first, then (Task 1) the figures and the overview, then the bands."""
    w = ai_lang.word()
    key = 'task%d' % task
    system = ('你是有经验的雅思写作老师，参照雅思公开的写作评分标准，给一位中国学习者写的雅思学术类 Task %d 作文估分并批改。'
              '这只是练习用的估计，不是官方成绩。按下面的顺序做：\n' % task)
    system += ('1. 先逐句找错：fixes 列出确实写错或明显不地道的地方（最多 ' + str(ws.MAX_FIXES) + ' 条，没有就给空数组），'
               '保留学习者的意思和写法，原文没错的不要列。from 必须从学习者的原文里逐字照抄，只抄要改的那一小段；to 是改后的这一段。\n')
    if task == 1:
        system += ('2. 再核对数字：figures 列出学习者写到的具体数据（最多 ' + str(MAX_FIGURES) + ' 条）：said 从原文逐字照抄写这个数据的那一小段，'
                   'series 和 x 是它说的是数据表里哪一组、哪一项（照数据表里的名字逐字写；组名为空的写空字符串），'
                   'value 是学习者写的那个数，按数据表的单位、只写数字（比如 45，不写 45% 或 forty-five）。'
                   '只列说某一格数值的地方；写变化量、差值、倍数、比例（rose by 10%、doubled、a third）的不要列，只写了趋势的也不要列；'
                   '数据表里找不到对应组和项的不要列。学习者写的数和数据表不一样的一定要列，程序会核对。'
                   'overview：这篇有没有清楚的概述，点出总体趋势或最主要的差异（true 或 false）。\n')
    else:
        system += '2. off_topic：这篇是不是基本没有回应题目（true 或 false；只是回应不充分的写 false）。\n'
    system += ('3. 最后按四项各打一个分（1–9，半分一档）。每一档大概是这样的（语流自己的归纳）：\n'
               + '\n'.join('- %s（%s）：%s' % (DESCRIPTORS[k][0], k if k != key else 'task', DESCRIPTORS[k][1])
                           for k in (key, 'coherence', 'lexical', 'grammar')) +
               '\n分数要对得上前面列出的问题：错误多的那一项不能给高分；在两档之间拿不准时给低的那一档；'
               '中等水平的作文最容易被估高，严格按上面的描述对照。不要写总分，总分由程序算。'
               '每一项写 good（一句' + w + '，这一项做得好的地方，具体到原文）和 why（一句' + w +
               '，为什么不是更高一档：差在哪里，怎样能到高一档）。\n'
               'corrected 是改好的全文：只改 fixes 里的地方，原文的分段和换行原样保留（用 \\n 表示换行）。只输出 JSON。'
               '\n可用语法节点：' + nx._node_list(c) +
               '\n\n输出 JSON：{"fixes":[' + out.fix() + '],' +
               ('"figures":[{"said":"原文片段","series":"数据表里的组名","x":"数据表里的项","value":数字}],"overview":true,' if task == 1
                else '"off_topic":false,') +
               '"bands":{' + ','.join('"%s":分数' % k for k in CRITERIA) + '},'
               '"notes":{' + ','.join('"%s":{"good":"%s一句","why":"%s一句"}' % (k, w, w) for k in CRITERIA) + '},'
               '"comment":"两三句' + w + '总评，先说优点","corrected":"改好的全文（英文）"}'
               '\n\n' + ai_lang.note(level, out.LEVEL_NOTE.get(level, '')) + '（这一句只决定讲解怎么写；估分只看作文本身。）' + ai_lang.tail())
    user = 'Task %d 题目（至少 %d 词，限时 %d 分钟）：\n%s' % (task, item.get('min_words') or 0, item.get('minutes') or 0, item.get('prompt') or '')
    if task == 1 and item.get('chart'):
        user += '\n\n数据表：\n' + _chart_lines(item['chart'])
    user += '\n\n学习者的作文（%d 词）：\n%s' % (words, text)
    return system, user


ROUGHLY = re.compile(r"\b(about|around|approximately|roughly|nearly|almost|just (?:over|under|below|above)|over|under|more than|less than|fewer than|close to|some)\b", re.I)
NUMBER = re.compile(r'-?\d[\d,]*(?:\.\d+)?')


def _num(v):
    """A figure as the model wrote it: 45, 45.5, "45", "45%", "1,200" -> a number; a fraction, a word or no number -> None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    if not isinstance(v, str) or '/' in v:
        return None
    m = NUMBER.search(v)
    try:
        return float(m.group().replace(',', '')) if m else None
    except ValueError:
        return None


def figures(raw, text, chart):
    """The figures the model found in the essay, each checked against the chart: {said, series, x, real, ok}. Only
    those the learner wrote (said in the text) and the chart has (series and x by name, case and spaces aside)."""
    if not isinstance(chart, dict) or not isinstance(raw, list):
        return []
    norm = lambda s: ' '.join(str(s).lower().split())
    xs_shown = chart.get('x') if isinstance(chart.get('x'), list) else []
    xs = [norm(x) for x in xs_shown]
    named = {norm(s.get('name') or ''): s for s in chart.get('series') or [] if isinstance(s, dict) and isinstance(s.get('values'), list)}
    series = {k: s['values'] for k, s in named.items()}
    have = [ws._squash(x) for x in nx.sentences(text)]
    top = max([abs(v) for vs in series.values() for v in vs if isinstance(v, (int, float))] or [0])
    outl = []
    for f in raw[:MAX_FIGURES * 2]:
        if not isinstance(f, dict) or not isinstance(f.get('said'), str):
            continue
        said = ' '.join(f['said'].split())[:160]
        name = norm(f.get('series') or '')
        if name not in series and len(series) == 1:
            name = next(iter(series))  # one series (a pie chart's): the model need not name it
        vals, value = series.get(name), _num(f.get('value'))
        i = xs.index(norm(f.get('x') or '')) if norm(f.get('x') or '') in xs else None
        if not said or not any(ws._squash(said) in x for x in have) or vals is None or i is None or i >= len(vals) or value is None:
            continue
        real = vals[i]
        if not isinstance(real, (int, float)):
            continue
        # a learner may round: within 5% of the value, or 2% of the chart's largest value, is right; twice that when
        # the learner says it is rough ("about 30%", "just over 40", "nearly half")
        loose = 2 if ROUGHLY.search(said) else 1
        ok = abs(value - real) <= loose * max(0.05 * abs(real), 0.02 * top)
        outl.append({'said': said, 'series': named[name].get('name') or '', 'x': xs_shown[i], 'value': value, 'real': real, 'ok': ok})
        if len(outl) == MAX_FIGURES:
            break
    return outl


def _prev(c, uid, rid, pack, text):
    """(prev_range, prev_fixed) of a first draft: its record's estimate and how many of its corrections are gone."""
    if not rid:
        return None, None
    row = c.execute("SELECT result FROM lab_jobs WHERE user_id=? AND request_id=? AND kind=? AND pack=? AND status='complete'",
                    (uid, rid, KIND, pack)).fetchone()
    try:
        r = json.loads(row['result']) if row else None
    except ValueError:
        r = None
    if not isinstance(r, dict):
        return None, None
    rng = r.get('range') if isinstance(r.get('range'), list) else None
    old = r.get('text') if isinstance(r.get('text'), str) else ''
    if not old or difflib.SequenceMatcher(None, WORD.findall(old.lower()), WORD.findall(text.lower()), autojunk=False).ratio() < DRAFT_ALIKE:
        return rng, None  # another essay altogether (or the first draft's text is gone): nothing to count as fixed
    have = ws._squash(text)
    fixed = sum(1 for f in r.get('fixes') or [] if isinstance(f, dict) and isinstance(f.get('from'), str) and ws._squash(f['from']) not in have)
    return rng, fixed


def write(c, uid, data):
    typ, item, text, seconds, prev, err = _read(data)
    if err:
        return err
    task = TYPES[typ]
    level = (nx.profile(c, uid) or {}).get('level') or 'B1'
    meta = nx.nodes_meta(c)
    words = count(text)
    need = int(item.get('min_words') or (150 if task == 1 else 250))
    minutes = int(item.get('minutes') or (20 if task == 1 else 40))
    system, user = prompt(c, task, item, text, words, level)
    prev_range, prev_fixed = _prev(c, uid, prev, 'write-' + typ, text)

    def convert(raw):
        if not isinstance(raw, dict) or not isinstance(raw.get('bands'), dict):
            raise Shape('bands_missing')
        bands = {k: ie.band(raw['bands'].get(k)) for k in CRITERIA}
        if any(b is None for b in bands.values()):
            raise Shape('bands_missing')
        fixes = ws._fixes(raw.get('fixes'), text, meta)
        for f in fixes:
            if f['node']:
                f['node_title'] = meta[f['node']]['title']
        corrected = ws.keep_lines(out._clean(raw.get('corrected') or '', 0, ws.MAX_CHARS + 2000))
        if not corrected or ('\n' in text and '\n' not in corrected):
            corrected = ws._applied(text, fixes)
        notice, reason = [], None
        figs = []
        if task == 1:
            figs = figures(raw.get('figures'), text, item.get('chart'))
            if not mbool(raw.get('overview'), 'overview_missing') and bands['task'] > OVERVIEW_CAP:  # missing: asked again
                bands['task'] = OVERVIEW_CAP
                notice.append(ui_lang.L('没有写出清楚的概述（总体趋势或主要差异），「任务完成」这一项估计不会超过 5 分。',
                                        'There is no clear overview (the main trend or difference), so Task Achievement is unlikely to go above 5.'))
        if words < need:
            notice.append(ui_lang.L('这篇 %d 词，少于题目要求的 %d 词；字数不够会影响「%s」这一项。' % (words, need, TITLES['task%d' % task][0]),
                                    'This is %d words, under the %d asked for; that counts against %s.' % (words, need, TITLES['task%d' % task][1])))
        if seconds is not None and seconds > minutes * 60:
            notice.append(ui_lang.L('这次用了 %d 分钟，超过了这一题建议的 %d 分钟。' % (math.ceil(seconds / 60), minutes),
                                    'This took %d minutes, over the %d suggested for this task.' % (math.ceil(seconds / 60), minutes)))
        if words < need / 2:
            reason = ui_lang.L('字数太少，这次不估分（这一题至少要写 %d 词）。' % need, 'Too short to estimate a band (this task asks for at least %d words).' % need)
        elif task == 2 and raw.get('off_topic') is not None and mbool(raw.get('off_topic'), 'off_topic'):
            reason = ui_lang.L('这篇和题目关系不大，这次不估分。', 'This does not answer the question, so no band is estimated.')
        notes = raw.get('notes') if isinstance(raw.get('notes'), dict) else {}
        crit = []
        for k in CRITERIA:
            n = notes.get(k) if isinstance(notes.get(k), dict) else {}
            crit.append({'key': k, 'title': title(k, task), 'range': None if reason else ie.band_range(bands[k]),
                         'good': out._clean(n.get('good') or '', 0, 300), 'why': out._clean(n.get('why') or '', 0, 300)})
        mean = statistics.mean(bands.values())
        r = {'type': typ, 'prompt': item.get('id'), 'task': item.get('prompt') or '', 'text': text,
             'comment': out._clean(raw.get('comment'), 1, 500, 'comment_empty'), 'fixes': fixes,
             'sentences': ws.sentences(text, fixes), 'corrected': corrected,
             'range': None if reason else ie.band_range(mean), 'criteria': crit, 'words': words, 'seconds': seconds,
             'figures': figs, 'notice': ' '.join(notice), 'reason': reason,
             'level': None if reason else ie.cefr(ie.band_range(mean)[0])}
        if prev:
            r['prev'], r['prev_range'], r['prev_fixed'] = prev, prev_range, prev_fixed
        return r

    spec = {'type': typ, 'prompt': item.get('id'), 'text': text, 'prev': prev}
    result, status = out._ai(c, uid, data, KIND, 'write-' + typ, 'writing', spec, system, user, convert)
    if status == 200 and result['result'].get('range'):
        # the mean of the four bands / 9, as 雅思口语 logs its band (each criterion's range tops out at its band)
        result['result']['score'] = round(statistics.mean(x['range'][1] for x in result['result']['criteria']) / 9, 2)
    if status == 200 and not result.get('replayed'):
        r = result['result']
        rid = str(result.get('request_id') or data.get('request_id', ''))
        if r.get('range'):
            # unrounded (ielts_speaking.recent_range takes it back to a band, × 9)
            sk.log(c, uid, 'writing', ie.WRITING_KIND, statistics.mean(x['range'][1] for x in r['criteria']) / 9, r['level'] or level, item.get('id'), commit=False)
        __import__('progress_service').note_evidence(c, uid, text, r['fixes'], 'write', rid, data.get('assisted'))
        sk.mistakes_from_changes(c, uid, r['fixes'], text, 'writing', None, limit=ws.MISTAKES_MAX, request_id=rid,
                                 kind='write', assisted=data.get('assisted'))
    return result, status
