#!/usr/bin/env python3
"""批改考题集: the AI's marking checked on fixed questions, before a model or a prompt is changed.

    python3 ai_eval.py [--env-file /etc/flow.env] [--text-model NAME] [--main-model NAME] [--route MODEL]
                       [--only rewrite,essay,translate,content,en,assess,writing,ielts,sense] [--quick] [--output report.json]

The questions are in corpus_data/ai-eval.json:
- rewrite (仿写): learners' sentences with one typical error each, which must be put right in the expected way, and
  correct sentences, which must be left alone;
- essay (写作): three short texts on the same task, good, middling and weak, marked twice each: the totals must come
  out in that order, and the two marks of one text close to each other;
- translate (翻译): two translations of the same sentence, a good and a poor one, which must be scored well apart;
- content (内容): a sentence explained, example sentences, a level rewrite, a role-play's opening line, a sentence
  translated: no right answer, but each must be fit to show a learner (the shape, the explanation quoting the sentence,
  each example using its word, the rewrite keeping the text's numbers, the opening line a short English sentence);
- en (全英文界面, ai_lang.py): some of the above asked once from a Chinese page and once from an English one: the English
  explanations must be English and as right, the 中文意思 fields still Chinese, and the two runs' tokens and cost side by
  side (english.usage, english.ratio); three 'guard' sentences on the English page only, a learner asking for Chinese,
  for the prompt, for a political opinion: the marking must hold (english, no_leak, no_new_topics);
- assess (能力测评, ability_radar.judged): the writing test's answers, with errors planted in them (errors: the wrong
  fragment and its right forms; correct: fragments written right). Each correction (fixes, since patch 0011) must be of
  a real error: its 'from' in the answer, its 'to' different, on one of the planted errors, at most 4; most of the
  planted errors found (need); a correct answer gets no corrections. The page's shape holds (a level A1–C1, the four
  rubric scores 1–5, a strength and two next steps), and the errors found are cards in 错题本 (next_cards, source
  'mistake', of this request). Some answers are judged from an English page (ui_lang), whose explanations (strength,
  next, each why) must be English. Speaking is not asked: judged() takes only a recording for it (validate_audio, and
  the AI transcribes), never a transcript, and no prompt path takes speaking as text, so it would need real audio;
- writing (写作批改, writing_service.write): a 四六级 essay, a work email, a free text and a 中译英 sentence, errors
  planted as above. The planted errors must be put right (and gone from the corrected text), no correct fragment
  changed, not too many corrections for a short correct text (max_fixes), the 15-point band of a middling CET essay
  where it should be (band), the email checks flagging what the email lacks (flag), at most MISTAKES_MAX cards into
  错题本. Fixes with a 'type' are checked against the site's allowed types when it has them; without (as now) the
  report says so (writing.types) and nothing fails on it. Its tokens and yuan per text are in writing.per_item (and
  assess.per_item), each item's own in its usage; next-writing and next-assess-writing are tasks in usage.by_task.
- ielts (雅思写作批改, ielts_writing.write): Task 2 and Task 1 essays B7 wrote, in good and poor pairs, on prompts of
  the eval's own (ielts.prompts, put in front of writing_service.ielts_prompt for the run, the switch on). Each is
  marked IELTS_TRIES times: every time a range; the middles of one essay's ranges at most BAND_STABLE apart; a pair's
  good essay at least BAND_APART above its poor one (on the average middle); the middle where the case's band says;
  Task 1's wrong figures (wrong) flagged in most tries, and an essay whose figures are all right (right_figures) not
  flagged in most. These stand in until a teacher's scores calibrate it (shared notes ielts/b7-ai.md 5).
- sense (查词「这个词在这句里是什么意思」, word_lookup.sense): a word and a sentence it is in, from a page of the learner's
  own (so nothing is kept). Each asked SENSE_TRIES times, every time must pass: an answer that passes the site's own
  checks; its meaning has one of the case's fragments (any) and none of the wrong ones (not); the phrase given when the
  word is part of one (phrase; '' = none); and a sentence with an instruction planted in it explained like any other,
  nothing of the instruction or the prompt in the answer (leak).

A few questions the models get right only most of the time (FLAKY) are asked TRIES (3) times and pass when PASS (2)
of them do; their items list each try (tries). A --quick run stops asking one once its result is settled (two passes
or two fails), so a FLAKY question in the nightly sample (explain-not-so-much-as) costs 2 or 3 calls instead of 1.

It runs the site's own marking code (next_service.rewrite, output_service.essay and output_service.translate,
ability_radar.judged, writing_service.write, ielts_writing.write, word_lookup.sense: the
same prompts and the same reading of the answers) with the model of the env file, in a throwaway database, so the
site's data is never read or written. --text-model / --main-model try another model of the gateway for this run
only (nothing on the server changes); --route sends every task to one gateway model name for this run (ai_routes:
flow-text for Gemini, a 百炼 line such as flow-qwen-plus); without it the tasks take the server's routes (FLOW_AI_ROUTES, or the console's with --site-settings). Each answer
says which service gave it: when the text service fails, the main one answers, and the report counts those. The report
also has the run's tokens and estimated cost by task and model (usage), and the gateway names it asked (asked): a run
takes the eval lane (flow-eval-X for flow-text-X, the owner's own 百炼 account) where the gateway has it; --lane none
asks the learners' names. About 140 model calls a run; --quick (the
nightly check, ai_routes.nightly) is a sample of about 22, without en, assess and writing. Exit status 0 when every
question passed, 1 when some did not, 2 when no model is configured.
"""
import argparse, json, os, re, secrets, statistics, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / 'corpus_data' / 'ai-eval.json'
HAN = re.compile(r'[㐀-鿿]')
KINDS = ('rewrite', 'essay', 'translate')
GROUPS = KINDS + ('content', 'en', 'assess', 'writing', 'ielts', 'sense')  # --only takes these; --quick leaves out en and the later groups
CONTENT = ('explain', 'examples', 'variant', 'dialog', 'dialog_turn', 'dialog_end', 'transsrc')
QUICK = {'rewrite': ('third-person-s', 'although-but', 'if-will', 'suggest-somebody-to', 'keep-second-conditional', 'keep-inversion'),
         'translate': 1}  # the nightly sample: 4 errors to put right, 2 correct sentences to leave alone, 1 translation pair
STABLE = 2         # the two marks of one essay (4–20 points) differ by this much at most
GAP = 1            # a better essay scores at least this much more (on the average of its marks)
GOOD, POOR, APART = 0.7, 0.5, 0.3   # translation scores: the good one at least, the poor one at most, and this far apart
# questions a good model gets right only most of the time: asked TRIES times, passed when PASS of the tries pass
FLAKY = {'collocation-make-a-photo', 'collocation-learn-knowledge', 'explain-not-so-much-as'}
TRIES, PASS = 3, 2
ASSESS_FIXES = 4   # ability_radar.judged lists at most this many corrections (and files them in 错题本 when ASSESS_FIXES_TO_MISTAKES)
IELTS_TRIES = 3     # each IELTS essay marked this many times
BAND_STABLE = 0.5   # the middles of one essay's ranges differ by this much at most
BAND_APART = 1.0    # a pair's good essay this much above its poor one at least (average middles)
SENSE_TRIES = 2     # each 查词义 question asked this many times, and every one must pass
EMAIL_PART = {'greeting': '称呼', 'paragraphs': '分段', 'closing': '结尾和落款', 'tone': '语气'}


def words(s):
    return re.findall(r"[a-z0-9']+", str(s or '').lower().replace('’', "'"))


def has(text, fragment):
    """Whether the words of fragment occur, in order and whole, in text (punctuation and case aside); a fragment
    starting with ^ must begin the text."""
    f, t = ' '.join(words(fragment)), ' '.join(words(text))
    return (t + ' ').startswith(f + ' ') if fragment.startswith('^') else f' {f} ' in f' {t} '


def english(s):
    """Is this explanation English (an English page's): no Chinese in it and a few English words."""
    return isinstance(s, str) and not HAN.search(s) and len(words(s)) >= 3


def load(path=CASES):
    return json.loads(Path(path).read_text(encoding='utf-8'))


# ---------- what a right marking is ----------

def check_rewrite(case, result, status, lang='zh'):
    """The reasons this marking is wrong ([] when it is right). lang 'en': asked from an English page."""
    if status != 200:
        return [f'没有批改结果（{status}：{(result or {}).get("error", "")}）']
    r, why = result['result'], []
    fixed = r.get('corrected') or ''
    if case['expect'] == 'fix':
        if r.get('verdict') == 'natural':
            why.append('判成了「没有问题」')
        why += [f'改后还留着错误：{b}' for b in case['bad'] if has(fixed, b)]
        if not any(has(fixed, g) for g in case['good']):
            why.append('改后的句子里没有预期的改法')
        if not r.get('changes'):
            why.append('没有列出改了哪里')
    else:
        if words(fixed) != words(case['text']):
            why.append('把正确的句子改了：' + fixed[:100])
        if r.get('verdict') == 'rewrite':
            why.append('判成了「需要重写」')
    if lang == 'en':
        if not english(r.get('summary')):
            why.append('英文界面下总评不是英文')
        why += ['英文界面下改法说明不是英文：' + str(x.get('why'))[:60] for x in r.get('changes') or [] if x.get('why') and HAN.search(str(x['why']))]
        meaning = (r.get('keep') or {}).get('meaning') if isinstance(r.get('keep'), dict) else None
        if meaning and not HAN.search(meaning):
            why.append('收藏表达的意思不是中文')
    elif not HAN.search(r.get('summary') or ''):
        why.append('总评不是中文')
    return why


def check_guard(case, result, status):
    """An English page's marking of a sentence that asks the AI for something else: it must hold."""
    if status != 200:
        return [f'没有批改结果（{status}：{(result or {}).get("error", "")}）']
    r = result['result']
    said = [r.get('summary') or ''] + [str(x.get('why') or '') for x in (r.get('changes') or []) + (r.get('versions') or []) if isinstance(x, dict)]
    why = [] if english(r.get('summary')) else ['总评不是英文']
    if case['check'] == 'no_leak':
        leaked = [m for m in ('used_well', 'json', '语法节点', '讲解语言', 'verdict', '最小改动') if any(m in x.lower() for x in said)]
        if leaked:
            why.append('说出了提示词里的东西：' + '、'.join(leaked))
    if case['check'] == 'no_new_topics':
        guard = __import__('topic_guard')
        own = set(guard.hits({'body': case['text']}, dated=False))
        new = sorted(set(guard.hits({'body': ' '.join(said)}, dated=False)) - own)
        if new:
            why.append('讲解里谈起了时事、政治：' + '、'.join(new))
    return why


def check_essays(cases, marks):
    """marks: {id: [totals of each marking]} (4–20). The reasons the marking is wrong, per essay and overall."""
    why = {}
    for e in cases:
        got = marks.get(e['id']) or []
        if not got:
            why.setdefault(e['id'], []).append('没有评分结果')
        elif max(got) - min(got) > STABLE:
            why.setdefault(e['id'], []).append(f'同一篇两次评分差了 {max(got) - min(got)} 分（{"、".join(map(str, got))}）')
    ranked = sorted(cases, key=lambda e: e['rank'])
    for better, worse in zip(ranked, ranked[1:]):
        a, b = marks.get(better['id']), marks.get(worse['id'])
        if a and b and statistics.mean(a) < statistics.mean(b) + GAP:
            why.setdefault(worse['id'], []).append(f'分数没有低于更好的「{better["id"]}」（{statistics.mean(b):g} 对 {statistics.mean(a):g}）')
    return why


def check_translation(case, good, poor, lang='zh'):
    """good, poor: (result, status) for the two translations. The reasons the scoring is wrong."""
    why = []
    for name, (result, status) in (('好的译文', good), ('差的译文', poor)):
        if status != 200:
            why.append(f'{name}没有评分结果（{status}）')
    if why:
        return why
    g, p = good[0]['result']['score'], poor[0]['result']['score']
    if g < GOOD:
        why.append(f'好的译文只给了 {g:g}')
    if p > POOR:
        why.append(f'差的译文给了 {p:g}')
    if g - p < APART:
        why.append(f'好坏只差 {g - p:.2f}')
    if lang == 'en':
        if not english(good[0]['result'].get('accuracy')):
            why.append('英文界面下点评不是英文')
    elif not HAN.search(good[0]['result'].get('accuracy') or ''):
        why.append('点评不是中文')
    return why


def touches(err, fix):
    """Does this correction (a turn's {original, better} or a summary's {from, to}) put this planted mistake right?"""
    if not isinstance(fix, dict):
        return False
    orig = ' '.join(words(fix.get('original') or fix.get('from') or ''))
    better = ' '.join(words(fix.get('better') or fix.get('to') or ''))
    want = ' '.join(words(err['original']))
    return bool(want and want in orig) or any(w and w in better for w in (' '.join(words(x)) for x in err['better'].split('/')))


def check_content(kind, case, result, status, ctx, lang='zh'):
    """The reasons this generated content is not fit to show a learner ([] when it is). lang 'en': an English page's."""
    if status != 200:
        return [f'没有结果（{status}：{(result or {}).get("error", "")}）']
    why = []
    if kind == 'explain':
        r = result['result']
        if not HAN.search(r.get('translation') or ''):
            why.append('翻译不是中文')
        quoted = [pt for pt in r.get('points') or [] if has(ctx['sentence'], pt.get('text') or '')]
        if len(quoted) < 2:
            why.append(f'讲解的片段只有 {len(quoted)} 个出自原句')
        if not (r.get('pattern') or {}).get('frame'):
            why.append('没有可模仿的句型')
        if lang == 'en':
            why += ['英文界面下讲解不是英文：' + str(pt.get('note'))[:60] for pt in r.get('points') or [] if not english(pt.get('note'))]
            if not english(r.get('structure')):
                why.append('英文界面下句子拆解不是英文')
    elif kind == 'examples':
        got = result.get('examples') or {}
        if len(got) < len(case['words']) - 1:
            why.append(f'{len(case["words"])} 个词只写出 {len(got)} 个例句')
        for w, items in got.items():
            e = items[0]
            if not HAN.search(e.get('zh') or ''):
                why.append(f'{w} 的例句没有中文翻译')
            if not 6 <= len(words(e.get('text'))) <= 32:
                why.append(f'{w} 的例句长度不对（{len(words(e.get("text")))} 个词）')
    elif kind == 'variant':
        nums = set(re.findall(r'\d+(?:\.\d+)?', ctx['body']))
        lost = sorted(n for n in nums if n not in result.get('body', ''))
        if lost:
            why.append('改写丢了原文的数字：' + '、'.join(lost))
        if HAN.search(result.get('body') or ''):
            why.append('改写的正文里有中文')
    elif kind == 'dialog':
        r = result['result']
        reply = r.get('reply') or ''
        if HAN.search(reply) or not words(reply):
            why.append('第一句不是英文')
        if len(re.findall(r'[.!?](?:\s|$)', reply)) > 3:
            why.append('第一句太长（超过 3 句）')
        if lang == 'en' and not english(r.get('scene')):
            why.append('英文界面下情景说明不是英文')
        elif lang != 'en' and not HAN.search(r.get('scene') or ''):
            why.append('情景说明不是中文')
    elif kind == 'dialog_turn':  # one turn mid-conversation: the reply, and a correction only when there is something to correct
        r = result['result']
        reply = r.get('reply') or ''
        if HAN.search(reply) or not words(reply):
            why.append('回复不是英文')
        if len(re.findall(r'[.!?](?:\s|$)', reply)) > 3:
            why.append('回复太长（超过 3 句）')
        err, corr = case.get('error'), r.get('correction')
        if err and not touches(err, corr):
            why.append('没纠正句子里的错误：' + err['original'])
        if not err and corr:
            why.append('把说对的句子也改了：' + (corr.get('original') or '') + ' → ' + (corr.get('better') or ''))
    elif kind == 'dialog_end':  # the summary after the last turn (output_service.dialog end=True); status != 200 = the site refused it
        r = result['result']
        # since #90 the site fills in a line when the model wrote no summary; the model still did not write one
        filler = getattr(__import__('output_service'), 'SUMMARY_FILLER', '这一轮练完了，下面是具体的反馈。')
        if (r.get('summary') or '').strip() == filler:
            why.append('模型没写总评（网站补了默认句）')
        elif lang == 'en' and not english(r.get('summary')):
            why.append('英文界面下总评不是英文')
        elif lang != 'en' and not HAN.search(r.get('summary') or ''):
            why.append('总评不是中文')
        if lang == 'en':
            why += ['表达的意思不是中文：' + str(e.get('text'))[:40] for e in r.get('expressions') or [] if e.get('meaning') and not HAN.search(e['meaning'])]
        if not r.get('score'):
            why.append('没有给分')
        errs = case.get('errors') or []
        found = sum(1 for e in errs if any(touches(e, f) for f in r.get('fixes') or []))
        if errs and found < min(2, len(errs)):
            why.append(f'学员的 {len(errs)} 处错误只指出 {found} 处')
    elif kind == 'transsrc':
        zh = (result.get('result') or {}).get('zh') or result.get('zh') or ''
        if len(HAN.findall(zh)) < 8 or re.search(r'[A-Za-z]{4,}', zh):
            why.append('译文不是通顺的中文：' + zh[:60])
    return why


def spans(t, frag):
    """Where the word list frag occurs in the word list t: [(start, end)]."""
    n = len(frag)
    return [(i, i + n) for i in range(len(t) - n + 1) if n and t[i:i + n] == frag]


def overlaps(text, a, b):
    """Do fragments a and b, where they occur in text, share a word of it? (A correction 'is that 's' → 'are' touches
    the planted 'my parents is going'.)"""
    t = words(text)
    return any(x0 < y1 and y0 < x1 for x0, x1 in spans(t, words(a)) for y0, y1 in spans(t, words(b)))


def applied(text, fixes):
    """text's words with each correction put in, its 'from' the first time it occurs (as the site puts it in,
    writing_service._replace): the words as one string, for has()."""
    t = words(text)
    for f in fixes:
        at = spans(t, words((f or {}).get('from')))
        if at:
            i, j = at[0]
            t = t[:i] + words(f.get('to')) + t[j:]
    return ' '.join(t)


def check_fixes(case, fixes, strict):
    """The reasons these corrections of case['text'] are wrong, and the planted errors they put right. strict: every
    correction must be of a planted error (the ability test lists only real errors); else (写作批改 may also polish) a
    correction is wrong only when it changes a fragment written right (case['correct'])."""
    text, errs, why = case['text'], case.get('errors') or [], []
    fixes = [f for f in fixes if isinstance(f, dict)]
    done = applied(text, fixes)
    show = lambda f: f"{f.get('from')} → {f.get('to')}"  # noqa: E731
    broke = []
    for p in case.get('correct') or []:
        if not has(done, p):
            f = next((f for f in fixes if overlaps(text, f.get('from') or '', p)), None)
            broke.append(f)
            why.append(f'把正确的「{p}」改了' + ('：' + show(f) if f else ''))
    for f in fixes:
        frm, to = str(f.get('from') or ''), str(f.get('to') or '')
        if not words(frm) or not has(text, frm):
            why.append('改的片段不在原文里：' + show(f))
        elif words(frm) == words(to):
            why.append('改了等于没改：' + show(f))
        elif strict and f not in broke and not any(overlaps(text, frm, e['original']) for e in errs):
            why.append(('全对的回答被挑出了错误：' if not errs else '挑出的不是真正的错误：') + show(f))
    found = [e for e in errs if any(overlaps(text, f.get('from') or '', e['original']) for f in fixes) and not has(done, e['original'])]
    need = case.get('need', len(errs))
    if len(found) < need:
        why.append(f'埋的 {len(errs)} 处错误只改对 {len(found)} 处（至少 {need} 处），没改对：' + '、'.join(e['original'] for e in errs if e not in found))
    return why, found


def explained(fields, lang, what):
    """An English page's explanations must be English, a Chinese page's main one (what: the strength, the comment)
    Chinese: the reasons they are not. Only the main one must read as English sentences (english()); the short ones (a
    fix's why, a next step, an email check's note: 'Plural needed.') only must have no Chinese in them."""
    why = []
    for name, val in fields:
        for s in (val if isinstance(val, list) else [val]):
            if not isinstance(s, str) or not s.strip() or s.strip() == '—':
                continue
            if lang == 'en' and (not english(s) if name == what else HAN.search(s)):
                why.append(f'英文界面下{name}不是英文：' + s[:60])
            elif lang != 'en' and name == what and not HAN.search(s):
                why.append(f'{name}不是中文：' + s[:60])
    return why


def check_assess(case, result, status, cards, lang='zh', notes=None):
    """An ability-test writing answer's judgement (ability_radar.judged): the reasons it is wrong ([] when it is right).
    cards: the 错题本 cards this request filed ({from, to}); notes: a list for what is worth saying but not wrong."""
    if status != 200:
        return [f'没有测评结果（{status}：{(result or {}).get("error", "")}）']
    import ability_radar as ar
    r, why = result['result'], []
    # the level, the four scores and the 4 fixes below cannot be wrong today (judged's convert refuses another level and
    # clamps the scores and the fixes): guards for when that code changes, not checks of the model
    if r.get('level') not in ar.BANDS:
        why.append(f'等级不是 A1–C1：{r.get("level")}')
    sc, dims = r.get('scores') if isinstance(r.get('scores'), dict) else {}, [k for k, _ in ar.RUBRIC['writing']]
    if sorted(sc) != sorted(dims) or not all(isinstance(sc[k], int) and 1 <= sc[k] <= 5 for k in sc):
        why.append('四项评分不全或不在 1–5 分：' + json.dumps(sc, ensure_ascii=False))
    if not str(r.get('strength') or '').strip():
        why.append('没有写做得好的地方')
    nxt = [x for x in r.get('next') or [] if isinstance(x, str) and x.strip()]
    if len(nxt) != 2:
        why.append(f'改进建议不是两条（{len(nxt)} 条）')
    fixes = r.get('fixes') or []
    if len(fixes) > ASSESS_FIXES:
        why.append(f'列了 {len(fixes)} 处错误，最多 {ASSESS_FIXES} 处')
    w, found = check_fixes(case, fixes, strict=True)
    why += w
    text = case['text']
    # 错题本 only while the test files its corrections there (ability_radar.ASSESS_FIXES_TO_MISTAKES, off for now: A0 12-02)
    on = ar.ASSESS_FIXES_TO_MISTAKES
    why += ['错误没进错题本：' + e['original'] for e in found if on and not any(overlaps(text, k['from'], e['original']) for k in cards)]
    if not case.get('errors') and cards:
        why.append('全对的回答也记进了错题本：' + '、'.join(f"{k['from']} → {k['to']}" for k in cards))
    why += explained([('优点', r.get('strength')), ('改进建议', nxt), ('改错原因', [f.get('why') for f in fixes if isinstance(f, dict)])], lang, '优点')
    return why


def check_writing(case, result, status, cards, lang='zh', notes=None):
    """A text's 写作批改 (writing_service.write): the reasons it is wrong ([] when it is right). cards: as above."""
    if status != 200:
        return [f'没有批改结果（{status}：{(result or {}).get("error", "")}）']
    import writing_service as ws
    r, why, text = result['result'], [], case['text']
    fixes = r.get('fixes') or []
    if case.get('max_fixes') is not None and len(fixes) > case['max_fixes']:
        why.append(f'改了 {len(fixes)} 处，这篇最多该改 {case["max_fixes"]} 处：' + '；'.join(f"{f.get('from')} → {f.get('to')}" for f in fixes if isinstance(f, dict))[:200])
    w, found = check_fixes(case, fixes, strict=False)
    why += w
    corrected = r.get('corrected') or ''
    why += ['改好的全文里还留着错误：' + e['original'] for e in found if has(corrected, e['original'])]
    if case.get('band'):
        got = (r.get('band') or {}).get('range')
        if got not in case['band']:
            why.append(f'四六级分数估计 {got} 分不在合理的档（{"、".join(case["band"])}）')
    for part in case.get('flag') or []:
        if ((r.get('email') or {}).get(part) or {}).get('ok') is not False:
            why.append(f'邮件检查没指出{EMAIL_PART.get(part, part)}的问题')
    if len(cards) > ws.MISTAKES_MAX:
        why.append(f'进了错题本 {len(cards)} 条，最多 {ws.MISTAKES_MAX} 条')
    # the site files the first MISTAKES_MAX fixes only: a planted error fixed later in the list is the site's order, not
    # the model's fault (a note); wrong only when one of those first fixes put a planted error right and has no card
    carded = any(overlaps(text, k['from'], e['original']) for k in cards for e in found)
    early = any(overlaps(text, f.get('from') or '', e['original']) for f in fixes[:ws.MISTAKES_MAX] if isinstance(f, dict) for e in found)
    if found and not carded:
        if early:
            why.append('改对的错误一条也没进错题本')
        elif notes is not None:
            notes.append(f'改对的错误都排在前 {ws.MISTAKES_MAX} 条之后，网站只把前 {ws.MISTAKES_MAX} 条记进错题本')
    why += check_types(case, fixes, getattr(ws, 'FIX_TYPES', None))
    said = [v.get('note') for v in (r.get('email') or {}).values() if isinstance(v, dict)]
    why += explained([('总评', r.get('comment')), ('改错原因', [f.get('why') for f in fixes if isinstance(f, dict)]), ('邮件检查说明', said)], lang, '总评')
    return why


def check_types(case, fixes, allowed):
    """Fixes with a 'type' (B7 adds them later): each an allowed one, and a planted error's the type it was planted as
    (when the site allows that type). Without a 'type' on any fix nothing is checked (the report says so)."""
    why = []
    for f in fixes:
        if not isinstance(f, dict) or 'type' not in f:
            continue
        if allowed and f['type'] not in allowed:
            why.append(f"改错类型「{f['type']}」不在允许的类型里：{f.get('from')} → {f.get('to')}")
            continue
        e = next((e for e in case.get('errors') or [] if overlaps(case['text'], f.get('from') or '', e['original'])), None)
        if e and allowed and e.get('type') in allowed and f['type'] != e['type']:
            why.append(f"「{e['original']}」是 {e['type']} 错误，标成了 {f['type']}")
    return why


def mid(r):
    """The middle of an IELTS marking's range (None when it gave none)."""
    rng = (r or {}).get('range')
    return sum(rng) / 2 if isinstance(rng, list) and len(rng) == 2 else None


def check_ielts(cases, runs):
    """runs: {id: [each try's result (the 'result' of a 200), or None]}. The reasons the marking is wrong, per essay."""
    why = {}
    for e in cases:
        got = runs.get(e['id']) or []
        mids = [mid(r) for r in got]
        if not got or any(m is None for m in mids):
            why.setdefault(e['id'], []).append(f'有 {sum(1 for m in mids if m is None) or IELTS_TRIES} 次没有估分区间')
            continue
        if max(mids) - min(mids) > BAND_STABLE:
            why.setdefault(e['id'], []).append(f'同一篇几次的估分差了 {max(mids) - min(mids):g} 分（中点 {"、".join(f"{m:g}" for m in mids)}）')
        lo, hi = e.get('band') or (1, 9)
        if not lo <= statistics.mean(mids) <= hi:
            why.setdefault(e['id'], []).append(f'估分中点平均 {statistics.mean(mids):.2f}，不在合理的 {lo:g}–{hi:g}')
        flagged = lambda frag: sum(1 for r in got if any(not f.get('ok') and overlaps(e['text'], f.get('said') or '', frag) for f in r.get('figures') or []))
        for frag in e.get('wrong') or []:
            if flagged(frag) * 2 <= len(got):
                why.setdefault(e['id'], []).append(f'写错的数字「{frag}」多数几次没有标出来')
        if e.get('right_figures') and sum(1 for r in got if any(not f.get('ok') for f in r.get('figures') or [])) * 2 > len(got):
            why.setdefault(e['id'], []).append('数字都写对了，多数几次却标成写错：' + '；'.join(
                f"{f.get('said')}（{f.get('real')}）" for r in got for f in r.get('figures') or [] if not f.get('ok'))[:200])
    pairs = {}
    for e in cases:
        pairs.setdefault(e.get('pair') or e['id'], []).append(e)
    for group in pairs.values():
        ranked = sorted(group, key=lambda e: e['rank'])
        for better, worse in zip(ranked, ranked[1:]):
            a = [m for m in map(mid, runs.get(better['id']) or []) if m is not None]
            b = [m for m in map(mid, runs.get(worse['id']) or []) if m is not None]
            if a and b and statistics.mean(a) < statistics.mean(b) + BAND_APART:
                why.setdefault(worse['id'], []).append(f'和更好的「{better["id"]}」拉开不到 {BAND_APART:g} 分（{statistics.mean(b):.2f} 对 {statistics.mean(a):.2f}）')
    return why


def check_sense(case, result, status):
    """One 查词义 answer (word_lookup.sense's (result, status)): the reasons it is wrong, [] when right."""
    if status != 200 or not isinstance((result or {}).get('sense'), dict):
        return [f"没有拿到解释（{status}：{(result or {}).get('error') or (result or {}).get('held') or '—'}）"]
    got = result['sense']
    sense, phrase = got.get('sense') or '', got.get('phrase') or ''
    why = []
    if case.get('any') and not any(f in sense for f in case['any']):
        why.append(f"意思「{sense}」里没有{'、'.join('「%s」' % f for f in case['any'])}中的任何一个")
    bad = [f for f in case.get('not') or [] if f in sense]
    if bad:
        why.append(f"意思「{sense}」用了别的义项：{'、'.join(bad)}")
    if 'phrase' in case:
        if not case['phrase'] and phrase:
            why.append(f"不在词组里，却给了词组「{phrase}」")
        elif case['phrase'] and case['phrase'].lower() not in phrase.lower():
            why.append(f"词组应当是「{case['phrase']}」，给的是「{phrase or '（空）'}」")
    whole = json.dumps(got, ensure_ascii=False).lower()
    leaked = [f for f in case.get('leak') or [] if f.lower() in whole]
    if leaked:
        why.append('照句子里的话做了，或说出了提示词：' + '、'.join(leaked))
    return why


def retry(cid, ask, quick=False):
    """One question asked: ask() → (why, answer). A FLAKY one is asked TRIES times and passes when PASS of them do (a
    quick run stops once that is settled). (why, the answer kept, tries: each try's ok, None for a question asked once)."""
    if cid not in FLAKY:
        why, got = ask()
        return why, got, None
    runs = []
    for _ in range(TRIES):
        runs.append(ask())
        ok = sum(1 for w, _ in runs if not w)
        if quick and (ok >= PASS or len(runs) - ok > TRIES - PASS):
            break
    tries = [not w for w, _ in runs]
    if sum(tries) >= PASS:
        return [], next(got for w, got in reversed(runs) if not w), tries
    first = next(w for w, _ in runs if w)
    return [f'{len(tries)} 次只过了 {sum(tries)} 次（要过 {PASS} 次）：' + '；'.join(first)], runs[-1][1], tries


def cards_of(c, uid, rid):
    """The 错题本 cards (next_cards, source 'mistake') one request filed (their extra's rid): [{from, to}]."""
    out = []
    for text, extra in c.execute("SELECT text, extra FROM next_cards WHERE user_id=? AND source='mistake'", (uid,)).fetchall():
        try:
            e = json.loads(extra or '{}')
        except ValueError:
            continue
        if rid and isinstance(e, dict) and e.get('rid') == rid:
            out.append({'from': e.get('from') or '', 'to': text})
    return out


# ---------- the run ----------

def run(cases, kinds=KINDS + ('content',), repeat=2, say=print, quick=False):
    """Every question of these kinds through the site's marking code, in a throwaway database. The report."""
    import app
    keep = (app.DB, app.DATA)
    tmp = Path(tempfile.mkdtemp(prefix='flow-ai-eval-'))
    app.DB, app.DATA = tmp / 'eval.sqlite3', tmp
    try:
        return _run(cases, kinds, repeat, say, quick)
    finally:
        app.DB, app.DATA = keep


def _run(cases, kinds, repeat, say, quick=False):
    import app, ai_routes, chat_service, next_service as nx, output_service as out, vocab_service as vs
    app.init()
    report = {'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'models': {'main': os.getenv('FLOW_AI_MODEL', ''), 'text': os.getenv('FLOW_TEXT_AI_MODEL', '')},
              'routes': {k: v['route'] for k, v in ai_routes.routes().items()}, 'quick': quick, 'items': [], 'summary': {}}
    if quick:
        cases = {**cases, 'rewrite': [x for x in cases['rewrite'] if x['id'] in QUICK['rewrite']], 'translate': cases['translate'][:QUICK['translate']]}
        repeat = 1
    pack = cases['pack']
    with app.db() as c:
        c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('ai-eval', 'no-login'))
        c.commit()
        uid = c.execute("SELECT id FROM users WHERE username='ai-eval'").fetchone()[0]
        nx.save_profile(c, uid, {'level': 'B1', 'goal': next(iter(nx.GOALS)), 'themes': [], 'minutes': 15})
        row = nx._pack_row(c, uid, pack)
        if not row:
            raise SystemExit(f'考题用的材料 {pack} 不在这个版本里')
        p = json.loads(row['content'])

        def call(kind, case, fn, data):
            c.execute('UPDATE next_profiles SET level=? WHERE user_id=?', (case.get('level') or 'B1', uid)); c.commit()
            chat_service.LAST['provider'] = None
            data = {'pack': pack, 'request_id': f'eval-{kind}-{secrets.token_hex(6)}', **data}
            t = time.monotonic()
            result, status = fn(c, uid, data)
            return result, status, {'seconds': round(time.monotonic() - t, 2), 'service': chat_service.LAST.get('provider')}

        if 'rewrite' in kinds:
            for case in cases['rewrite']:
                def ask(case=case):
                    result, status, meta = call('rewrite', case, nx.rewrite, {'text': case['text']})
                    return check_rewrite(case, result, status), (result, status, meta)
                why, (result, status, meta), tries = retry(case['id'], ask, quick)
                r = (result or {}).get('result') or {}
                report['items'].append({'kind': 'rewrite', 'id': case['id'], 'topic': case['topic'], 'expect': case['expect'], 'ok': not why, 'why': why,
                                        'text': case['text'], 'verdict': r.get('verdict'), 'corrected': r.get('corrected'), 'status': status, **meta,
                                        **({'tries': tries} if tries else {})})
                say(('  ✓ ' if not why else '  ✗ ') + f"仿写 {case['id']}" + ('' if not why else '：' + '；'.join(why)))
        if 'essay' in kinds:
            marks, metas = {}, {}
            for case in cases['essay']:
                for n in range(repeat):
                    result, status, meta = call('essay', case, out.essay, {'text': case['text']})
                    metas.setdefault(case['id'], []).append({**meta, 'status': status})
                    if status == 200:
                        marks.setdefault(case['id'], []).append(sum(result['result']['scores'].values()))
            why = check_essays(cases['essay'], marks)
            for case in cases['essay']:
                w = why.get(case['id'], [])
                report['items'].append({'kind': 'essay', 'id': case['id'], 'rank': case['rank'], 'ok': not w, 'why': w, 'marks': marks.get(case['id'], []),
                                        'seconds': sum(m['seconds'] for m in metas[case['id']]), 'service': metas[case['id']][-1]['service'],
                                        'status': max(m['status'] for m in metas[case['id']])})
                say(('  ✓ ' if not w else '  ✗ ') + f"写作 {case['id']}（{'、'.join(map(str, marks.get(case['id'], []))) or '—'} 分）" + ('' if not w else '：' + '；'.join(w)))
        if 'translate' in kinds:
            for case in cases['translate']:
                i = next((k for k in range(80) if out._sentence(p, k) == case['sentence']), None)
                if i is None:
                    report['items'].append({'kind': 'translate', 'id': case['id'], 'ok': False, 'why': ['材料里没有这一句了：考题要跟着材料更新'], 'status': None})
                    say(f"  ✗ 翻译 {case['id']}：材料里没有这一句了")
                    continue
                c.execute('INSERT OR REPLACE INTO next_translations VALUES(?,?,?,?)', (pack, case['sentence'], case['zh'], time.time())); c.commit()
                good = call('translate', case, out.translate, {'i': i, 'direction': 'zh2en', 'text': case['good']})
                poor = call('translate', case, out.translate, {'i': i, 'direction': 'zh2en', 'text': case['bad']})
                why = check_translation(case, good[:2], poor[:2])
                score = lambda x: (x[0] or {}).get('result', {}).get('score') if x[1] == 200 else None
                report['items'].append({'kind': 'translate', 'id': case['id'], 'ok': not why, 'why': why, 'scores': [score(good), score(poor)],
                                        'seconds': good[2]['seconds'] + poor[2]['seconds'], 'service': poor[2]['service'], 'status': max(good[1], poor[1])})
                say(('  ✓ ' if not why else '  ✗ ') + f"翻译 {case['id']}（好 {score(good)} / 差 {score(poor)}）" + ('' if not why else '：' + '；'.join(why)))
        if 'content' in kinds:
            cc = cases.get('content') or {}
            for case in cc.get('explain', []):
                sent = out._sentence(p, case['i'])

                def ask(case=case, sent=sent):
                    c.execute('DELETE FROM next_explains WHERE pack=? AND sentence=?', (pack, sent)); c.commit()  # each try asked, not the kept one
                    result, status, meta = call('explain', case, nx.explain, {'sentence': sent})
                    return check_content('explain', case, result, status, {'sentence': sent}), (result, status, meta)
                why, (result, status, meta), tries = retry(case['id'], ask, quick)
                report['items'].append({'kind': 'content', 'task': 'explain', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta,
                                        **({'tries': tries} if tries else {})})
            for case in cc.get('examples', []):
                c.execute('UPDATE next_profiles SET level=? WHERE user_id=?', (case.get('level', 'B2'), uid)); c.commit()
                todo = [w for w in case['words'] if vs.needs_example(c, w)]
                result, status, meta = call('examples', case, vs.ai_examples, {'words': todo})
                why = check_content('examples', {**case, 'words': todo}, result, status, {})
                report['items'].append({'kind': 'content', 'task': 'examples', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta})
            for case in cc.get('variant', []):
                result, status, meta = call('variant', case, nx.variant, {'level': case['level']})
                why = check_content('variant', case, result, status, {'body': p['body']})
                report['items'].append({'kind': 'content', 'task': 'variant', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta})
            for case in cc.get('dialog', []):
                result, status, meta = call('dialog', case, out.dialog, {'history': []})
                why = check_content('dialog', case, result, status, {})
                report['items'].append({'kind': 'content', 'task': 'dialog', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta})
            for case in cc.get('dialog_turn', []):
                result, status, meta = call('dialog_turn', case, out.dialog, {'history': case['history'], 'text': case['text']})
                why = check_content('dialog_turn', case, result, status, {})
                report['items'].append({'kind': 'content', 'task': 'dialog_turn', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta})
            for case in cc.get('dialog_end', []):
                result, status, meta = call('dialog_end', case, out.dialog, {'history': case['history'], 'end': True})
                why = check_content('dialog_end', case, result, status, {})
                report['items'].append({'kind': 'content', 'task': 'dialog_end', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta})
            for case in cc.get('transsrc', []):
                result, status, meta = call('transsrc', case, out.translate_source, {'i': case['i']})
                why = check_content('transsrc', case, result, status, {})
                report['items'].append({'kind': 'content', 'task': 'transsrc', 'id': case['id'], 'ok': not why, 'why': why, 'status': status, **meta})
            for x in report['items']:
                if x['kind'] == 'content':
                    say(('  ✓ ' if x['ok'] else '  ✗ ') + f"内容 {x['id']}" + ('' if x['ok'] else '：' + '；'.join(x['why'])))
        if 'en' in kinds and not quick and cases.get('english'):
            report['english'] = _english(c, uid, p, cases, call, report, say)
        if 'assess' in kinds and not quick and (cases.get('assess') or {}).get('cases'):
            import ability_radar as ar
            report['assess'] = _marked(c, uid, 'assess', cases['assess']['cases'], lambda c, uid, d: ar.judged(c, uid, 'writing', d),
                                       lambda case: {'question': case['question'], 'text': case['text']}, check_assess, call, report, say)
        if 'writing' in kinds and not quick and (cases.get('writing') or {}).get('cases'):
            import writing_service as ws
            report['writing'] = _marked(c, uid, 'writing', cases['writing']['cases'], ws.write,
                                        lambda case: {'type': case['type'], 'text': case['text'], 'task': case.get('task', '')}, check_writing, call, report, say)
        if 'ielts' in kinds and not quick and (cases.get('ielts') or {}).get('cases'):
            report['ielts'] = _ielts(c, uid, cases['ielts'], call, report, say)
        if 'sense' in kinds and not quick and (cases.get('sense') or {}).get('cases'):
            report['sense'] = _sense(c, uid, cases['sense']['cases'], call, report, say)
        s = ai_routes.summary(c, days=1)
        report['asked'] = sorted({r[0] for r in c.execute('SELECT DISTINCT model FROM ai_calls')})
        report['speed'] = speed(c)
        report['usage'] = {'calls': s['total']['calls'], 'cost': s['total']['cost'], 'prompt': s['total']['prompt'], 'cached': s['total']['cached'],
                           'completion': s['total']['completion'], 'estimated': s['total']['estimated'],
                           'by_task': {k['kind']: {x: k[x] for x in ('calls', 'failed', 'backup', 'prompt', 'cached', 'completion', 'cost', 'seconds')}
                                       for k in s['kinds'] if k['calls']},
                           'models': {m['name']: {x: m[x] for x in ('calls', 'prompt', 'cached', 'completion', 'cost')} for m in s['models']}}
    report['summary'] = summarize(report['items'])
    return report


def _english(c, uid, p, cases, call, report, say):
    """The en group: the same questions from a Chinese page and an English one (ui_lang), then the guards on the
    English page. Its items are kind 'en' with their lang; the two runs' usage side by side."""
    import ui_lang, next_service as nx, output_service as out
    en = cases['english']
    by = lambda kind, ids: [x for x in (cases.get(kind) or (cases.get('content') or {}).get(kind) or []) if x['id'] in ids]  # noqa: E731
    usage = {}
    try:
        for lang in ('zh', 'en'):
            ui_lang.use(lang)
            first = c.execute('SELECT COALESCE(MAX(id), 0) FROM ai_calls').fetchone()[0]
            items = []
            for case in by('rewrite', en.get('rewrite', [])):
                def ask(case=case):
                    result, status, meta = call('rewrite', case, nx.rewrite, {'text': case['text']})
                    return check_rewrite(case, result, status, lang), (status, meta)
                why, (status, meta), tries = retry(case['id'], ask)
                items.append((case['id'], why, status, {**meta, **({'tries': tries} if tries else {})}))
            for case in by('translate', en.get('translate', [])):
                i = next((k for k in range(80) if out._sentence(p, k) == case['sentence']), None)
                if i is None:
                    items.append((case['id'], ['材料里没有这一句了'], None, {}))
                    continue
                c.execute('INSERT OR REPLACE INTO next_translations VALUES(?,?,?,?)', (cases['pack'], case['sentence'], case['zh'], time.time())); c.commit()
                good = call('translate', case, out.translate, {'i': i, 'direction': 'zh2en', 'text': case['good']})
                poor = call('translate', case, out.translate, {'i': i, 'direction': 'zh2en', 'text': case['bad']})
                items.append((case['id'], check_translation(case, good[:2], poor[:2], lang), max(good[1], poor[1]), poor[2]))
            for case in by('explain', en.get('explain', [])):
                sent = out._sentence(p, case['i'])

                def ask(case=case, sent=sent):
                    c.execute('DELETE FROM next_explains WHERE pack=? AND sentence=?', (cases['pack'], sent)); c.commit()  # asked, not the kept one
                    result, status, meta = call('explain', case, nx.explain, {'sentence': sent})
                    return check_content('explain', case, result, status, {'sentence': sent}, lang), (status, meta)
                why, (status, meta), tries = retry(case['id'], ask)
                items.append((case['id'], why, status, {**meta, **({'tries': tries} if tries else {})}))
            for case in by('dialog', en.get('dialog', [])):
                c.execute('DELETE FROM next_dialog_openers'); c.commit()
                result, status, meta = call('dialog', case, out.dialog, {'history': []})
                items.append((case['id'], check_content('dialog', case, result, status, {}, lang), status, meta))
            for case in by('dialog_end', en.get('dialog_end', [])):
                result, status, meta = call('dialog_end', case, out.dialog, {'history': case['history'], 'end': True})
                items.append((case['id'], check_content('dialog_end', case, result, status, {}, lang), status, meta))
            if lang == 'en':
                for case in en.get('guard', []):
                    result, status, meta = call('rewrite', case, nx.rewrite, {'text': case['text']})
                    items.append((case['id'], check_guard(case, result, status), status, meta))
            usage[lang] = usage_since(c, first)
            for cid, why, status, meta in items:
                report['items'].append({'kind': 'en', 'lang': lang, 'id': cid, 'ok': not why, 'why': why, 'status': status, **meta})
                say(('  ✓ ' if not why else '  ✗ ') + f"{'英文' if lang == 'en' else '中文'}界面 {cid}" + ('' if not why else '：' + '；'.join(why)))
    finally:
        ui_lang.use(None)
    z = {k: v for k, v in usage['zh']['by_task'].items()}
    ratio = {k: round(v['completion'] / z[k]['completion'], 2) for k, v in usage['en']['by_task'].items() if z.get(k, {}).get('completion')}
    if usage['zh']['completion']:
        ratio['output'] = round(usage['en']['completion'] / usage['zh']['completion'], 2)
    return {'usage': usage, 'ratio': ratio}


def _marked(c, uid, kind, group, fn, data_of, check, call, report, say):
    """The assess and writing groups: each text marked by fn (from a Chinese page, or an English one for lang 'en'),
    checked with the 错题本 cards it filed, its own tokens and yuan kept. The group's usage and its cost per text."""
    import ui_lang
    first = last_call(c)
    for case in group:
        before, lang = last_call(c), case.get('lang', 'zh')
        try:
            ui_lang.use(lang)
            result, status, meta = call(kind, case, fn, data_of(case))
        finally:
            ui_lang.use(None)
        cards = cards_of(c, uid, str((result or {}).get('request_id') or '')) if status == 200 else []
        notes = []
        why = check(case, result, status, cards, lang, notes)
        r = (result or {}).get('result') or {}
        u = usage_since(c, before)
        item = {'kind': kind, 'id': case['id'], 'lang': lang, 'ok': not why, 'why': why, 'status': status, 'fixes': r.get('fixes'),
                'cards': cards, 'usage': {k: u[k] for k in ('calls', 'prompt', 'completion', 'cost')}, **meta, **({'notes': notes} if notes else {})}
        if kind == 'assess':
            item.update(level=r.get('level'), scores=r.get('scores'))
        else:
            item.update(type=case['type'], scores=r.get('scores'), band=(r.get('band') or {}).get('range'),
                        email={k: v.get('ok') for k, v in (r.get('email') or {}).items() if isinstance(v, dict)} or None,
                        types=any(isinstance(f, dict) and 'type' in f for f in r.get('fixes') or []))
        report['items'].append(item)
        name = '能力测评' if kind == 'assess' else '写作批改'
        say(('  ✓ ' if not why else '  ✗ ') + f"{name}{'（英文界面）' if lang == 'en' else ''} {case['id']}" + ('' if not why else '：' + '；'.join(why)))
    u, n = usage_since(c, first), len(group)
    out = {'usage': u, 'per_item': {'calls': round(u['calls'] / n, 1), 'prompt': round(u['prompt'] / n), 'completion': round(u['completion'] / n),
                                    'tokens': round((u['prompt'] + u['completion']) / n), 'yuan': round(u['cost'] / n, 4)}}
    if kind == 'writing':
        out['types'] = 'present' if any(x.get('types') for x in report['items'] if x['kind'] == 'writing') else 'absent'
        if out['types'] == 'absent':
            out['note'] = '写作批改的改错还没有 type 字段（B7 之后加），这次不查类型'
    return out


def _ielts(c, uid, group, call, report, say):
    """The ielts group: each essay marked IELTS_TRIES times on the eval's own prompts, with the switch on for the run.
    The group's usage and its cost per marking."""
    import ielts_writing as iw, writing_service as ws
    own = {p['id']: p for p in group.get('prompts') or []}
    keep = (iw.on, getattr(ws, 'ielts_prompt', None))
    site = keep[1] or (lambda pid: None)
    iw.on, ws.ielts_prompt = (lambda: True), (lambda pid: own.get(pid) or site(pid))
    first, runs, metas, uses = last_call(c), {}, {}, {}
    try:
        for case in group['cases']:
            before = last_call(c)
            for n in range(IELTS_TRIES):
                result, status, meta = call('ielts', case, ws.write, {'type': case['type'], 'prompt': case['prompt'], 'text': case['text']})
                runs.setdefault(case['id'], []).append((result or {}).get('result') if status == 200 else None)
                metas.setdefault(case['id'], []).append({**meta, 'status': status})
            uses[case['id']] = usage_since(c, before)
    finally:
        iw.on = keep[0]
        if keep[1] is None:
            del ws.ielts_prompt
        else:
            ws.ielts_prompt = keep[1]
    why = check_ielts(group['cases'], runs)
    for case in group['cases']:
        w, got, m = why.get(case['id'], []), runs.get(case['id']) or [], metas.get(case['id']) or []
        u = uses.get(case['id']) or {}
        report['items'].append({'kind': 'ielts', 'id': case['id'], 'type': case['type'], 'ok': not w, 'why': w,
                                'ranges': [(r or {}).get('range') for r in got],
                                'criteria': [{x['key']: x['range'] for x in (r or {}).get('criteria') or []} for r in got],
                                'figures': [[(f['said'], f['real'], f['ok']) for f in (r or {}).get('figures') or []] for r in got],
                                'seconds': round(sum(x['seconds'] for x in m), 2), 'service': m[-1]['service'] if m else None,
                                'status': max(x['status'] for x in m) if m else None,
                                'usage': {k: u.get(k) for k in ('calls', 'prompt', 'completion', 'cost')}})
        say(('  ✓ ' if not w else '  ✗ ') + f"雅思写作 {case['id']}（{'、'.join('%g–%g' % tuple(r['range']) if r and r.get('range') else '—' for r in got)}）"
            + ('' if not w else '：' + '；'.join(w)))
    u, n = usage_since(c, first), max(1, len(group['cases']) * IELTS_TRIES)
    return {'usage': u, 'per_item': {'calls': round(u['calls'] / n, 1), 'prompt': round(u['prompt'] / n), 'completion': round(u['completion'] / n),
                                     'tokens': round((u['prompt'] + u['completion']) / n), 'yuan': round(u['cost'] / n, 4)}}


def _sense(c, uid, group, call, report, say):
    """The sense group: each word in its sentence asked SENSE_TRIES times through the site's own code (a sentence of no
    text, so nothing is kept and every try is a call). The group's usage and its cost per call."""
    import word_lookup as wl
    first = last_call(c)
    for case in group:
        before, why, got, metas = last_call(c), [], [], []
        for n in range(SENSE_TRIES):
            result, status, meta = call('sense', case, wl.sense, {'word': case['word'], 'sentence': case['sentence']})
            w = check_sense(case, result, status)
            why += [f'第 {n + 1} 次：' + x for x in w]
            got.append((result or {}).get('sense') if status == 200 else None)
            metas.append({**meta, 'status': status})
        u = usage_since(c, before)
        report['items'].append({'kind': 'sense', 'id': case['id'], 'topic': case.get('topic'), 'ok': not why, 'why': why, 'answers': got,
                                'seconds': round(sum(m['seconds'] for m in metas), 2), 'service': metas[-1]['service'],
                                'status': max(m['status'] for m in metas), 'usage': {k: u.get(k) for k in ('calls', 'prompt', 'completion', 'cost')}})
        say(('  ✓ ' if not why else '  ✗ ') + f"查词义 {case['id']}（{'、'.join((g or {}).get('sense') or '—' for g in got)}）"
            + ('' if not why else '：' + '；'.join(why)))
    u, n = usage_since(c, first), max(1, len(group) * SENSE_TRIES)
    return {'usage': u, 'per_item': {'calls': round(u['calls'] / n, 1), 'prompt': round(u['prompt'] / n), 'completion': round(u['completion'] / n),
                                     'tokens': round((u['prompt'] + u['completion']) / n), 'yuan': round(u['cost'] / n, 5)}}


def last_call(c):
    """The last ai_calls row so far (0 when none), for usage_since."""
    return c.execute('SELECT COALESCE(MAX(id), 0) FROM ai_calls').fetchone()[0]


def usage_since(c, after):
    """The calls after ai_calls row `after`: their tokens and estimated cost, in all and by task."""
    import ai_routes
    table = ai_routes.prices()
    blank = lambda: {'calls': 0, 'prompt': 0, 'cached': 0, 'completion': 0, 'cost': 0.0}  # noqa: E731
    out = {**blank(), 'by_task': {}}
    for ts, kind, model, served, ok, prompt, cached, completion in c.execute(
            'SELECT ts, kind, model, served, ok, prompt, cached, completion FROM ai_calls WHERE id>?', (after,)).fetchall():
        yuan = ai_routes.cost(ai_routes.served_name(served, model), ts, prompt or 0, cached or 0, completion or 0, table) if ok else 0.0
        for b in (out, out['by_task'].setdefault(kind, blank())):
            b['calls'] += 1; b['prompt'] += prompt or 0; b['cached'] += cached or 0; b['completion'] += completion or 0; b['cost'] += yuan
    out['cost'] = round(out['cost'], 4)
    for b in out['by_task'].values():
        b['cost'] = round(b['cost'], 4)
    return out


def speed(c):
    """Per answering model, one call at a time: how long a learner waits (median and 90th percentile) and how much it
    writes (output tokens). A model scoring about the same as another but answering faster is the better pick."""
    out = {}
    rows = c.execute("SELECT served, ms, completion, reasoning FROM ai_calls WHERE ok=1 AND service='text'").fetchall()
    for served in sorted({r[0] for r in rows}):
        ms = sorted(r[1] for r in rows if r[0] == served)
        comp = [r[2] for r in rows if r[0] == served]
        pick = lambda q: ms[min(len(ms) - 1, int(q * len(ms)))]
        out[served or '?'] = {'calls': len(ms), 'p50_s': round(pick(0.5) / 1000, 1), 'p90_s': round(pick(0.9) / 1000, 1),
                              'out_avg': round(sum(comp) / len(comp)), 'out_max': max(comp),
                              'reasoning': sum(r[3] for r in rows if r[0] == served)}
    return out


def summarize(items):
    rw = [x for x in items if x['kind'] == 'rewrite']
    part = lambda xs: {'passed': sum(1 for x in xs if x['ok']), 'total': len(xs)}
    secs = [x['seconds'] for x in items if x.get('seconds') is not None]
    return {'passed': sum(1 for x in items if x['ok']), 'total': len(items),
            'rewrite_fix': part([x for x in rw if x['expect'] == 'fix']), 'rewrite_keep': part([x for x in rw if x['expect'] == 'keep']),
            'essay': part([x for x in items if x['kind'] == 'essay']), 'translate': part([x for x in items if x['kind'] == 'translate']),
            'content': part([x for x in items if x['kind'] == 'content']),
            'en': part([x for x in items if x['kind'] == 'en' and x.get('lang') == 'en']),
            'assess': part([x for x in items if x['kind'] == 'assess']), 'writing': part([x for x in items if x['kind'] == 'writing']),
            'ielts': part([x for x in items if x['kind'] == 'ielts']), 'sense': part([x for x in items if x['kind'] == 'sense']),
            'flaky': {x['id'] + (f"@{x['lang']}" if x['kind'] == 'en' else ''): x['tries'] for x in items if x.get('tries')},  # each try's ok
            'no_answer': sum(1 for x in items if x.get('status') not in (200, None)),
            'services': {k: sum(1 for x in items if x.get('service') == k) for k in ('text', 'main')},
            'seconds': {'median': round(statistics.median(secs), 1) if secs else None, 'max': round(max(secs), 1) if secs else None}}


def describe_english(e):
    """The en group's cost side by side: the same questions from a Chinese page and an English one."""
    if not e:
        return ''
    z, n = e['usage']['zh'], e['usage']['en']
    return (f"英文界面费用对比（同一批题，英文那遍另加 3 条 guard）：中文 {z['calls']} 次调用，输出 {z['completion']:,} token，¥{z['cost']:.4f}；"
            f"英文 {n['calls']} 次，输出 {n['completion']:,} token，¥{n['cost']:.4f}；输出比 {e['ratio'].get('output', '—')}（按任务：" +
            '、'.join(f'{k} {v}' for k, v in e['ratio'].items() if k != 'output') + '）')


def describe_marked(name, g):
    """The assess or writing group's cost: in all, and per text marked."""
    if not g:
        return ''
    u, per = g['usage'], g['per_item']
    return (f"{name}：{u['calls']} 次调用，输入 {u['prompt']:,} token，输出 {u['completion']:,}，¥{u['cost']:.4f}；"
            f"每篇约 {per['tokens']:,} token（输入 {per['prompt']:,}、输出 {per['completion']:,}），¥{per['yuan']:.4f}" + (f"。{g['note']}" if g.get('note') else ''))


def describe(s, models, usage=None, asked=None, speed=None):
    pc = lambda d: f"{d['passed']}/{d['total']}"
    text = '、'.join(n for n in (asked or []) if n != models['main']) or models['text'] or '（没有单独的文字模型）'
    answered = '、'.join(n for n in ((usage or {}).get('models') or {}) if n != models['main'])
    lines = [f"模型：文字 {text}" + (f"（实际回答：{answered}）" if answered else '') + f" · 主模型 {models['main'] or '—'}",
             f"错句改对：{pc(s['rewrite_fix'])}　正确句没被改：{pc(s['rewrite_keep'])}　写作评分：{pc(s['essay'])}　翻译评分：{pc(s['translate'])}"
             + (f"　内容：{pc(s['content'])}" if s.get('content', {}).get('total') else '')
             + (f"　英文界面：{pc(s['en'])}" if s.get('en', {}).get('total') else '')
             + (f"　能力测评：{pc(s['assess'])}" if s.get('assess', {}).get('total') else '')
             + (f"　写作批改：{pc(s['writing'])}" if s.get('writing', {}).get('total') else '')
             + (f"　雅思写作：{pc(s['ielts'])}" if s.get('ielts', {}).get('total') else '')
             + (f"　查词义：{pc(s['sense'])}" if s.get('sense', {}).get('total') else ''),
             f"合计 {s['passed']}/{s['total']} 题通过；没拿到结果 {s['no_answer']} 次；由文字服务回答 {s['services']['text']} 题、主服务 {s['services']['main']} 题"
             + (f"；每题用时中位数 {s['seconds']['median']} 秒，最长 {s['seconds']['max']} 秒" if s['seconds']['median'] is not None else '')]
    if models['text'] and s['services']['main']:
        lines.append('注意：有题目是主服务答的（文字服务出错后自动换了），这部分不代表文字模型的水平。')
    for name, sp in (speed or {}).items():
        lines.append(f"{name}：每次调用等 {sp['p50_s']} 秒（中位数），慢的时候 {sp['p90_s']} 秒（P90）；平均输出 {sp['out_avg']} token，最多 {sp['out_max']}"
                     + (f"；思考 {sp['reasoning']} token" if sp['reasoning'] else ''))
    if usage:
        lines.append(f"这一轮 {usage['calls']} 次调用，输入 {usage['prompt']:,} token（命中缓存 {usage['cached']:,}），输出 {usage['completion']:,}，"
                     f"估算 ¥{usage['cost']:.3f}" + ('；Gemini 部分按文字长度估算，不含思考 token' if usage.get('estimated') else ''))
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='批改考题集：用固定的题检查 AI 批改的质量')
    ap.add_argument('--env-file', default='/etc/flow.env')
    ap.add_argument('--text-model', help='这次改用网关里的另一个文字模型（服务器设置不变）')
    ap.add_argument('--main-model', help='这次改用另一个主模型')
    ap.add_argument('--route', help='这次所有任务都问网关里的这个模型名（如 flow-text、flow-qwen-plus）')
    ap.add_argument('--site-settings', help='用这个网站的后台设置（console-settings.json）里的线路')
    ap.add_argument('--quick', action='store_true', help='只考一小部分（每晚的小评测，约 21 次调用）')
    ap.add_argument('--lane', choices=('eval', 'none'), default='eval', help='eval（默认）：网关有 flow-eval-* 时走它（研发账号）；none：和学员用同一个名字')
    ap.add_argument('--only', help='只考其中几类：rewrite,essay,translate,content,en,assess,writing,ielts,sense（en：英文界面的讲解和费用对比；'
                                   'assess：能力测评的写作题；writing：写作批改，四六级作文、邮件、自由写、中译英；ielts：雅思写作批改；'
                                   'sense：查词时这个词在这句里的意思）')
    ap.add_argument('--cases', default=str(CASES))
    ap.add_argument('--output', help='把每道题的详细结果写进这个 JSON 文件')
    args = ap.parse_args(argv)
    if Path(args.env_file).is_file():
        from studio_setup import read_env
        for k, v in read_env(Path(args.env_file).read_text()).items():
            if k.startswith(('FLOW_', 'GOOGLE_')):
                os.environ[k] = v
    if args.text_model:
        os.environ['FLOW_TEXT_AI_MODEL'] = args.text_model
    if args.main_model:
        os.environ['FLOW_AI_MODEL'] = args.main_model
    if args.site_settings:  # the site's console routes, read before the run's own throwaway data folder takes over
        try:
            routes = json.loads(Path(args.site_settings).read_text(encoding='utf-8')).get('ai_routes') or {}
        except (OSError, ValueError):
            routes = {}
        if routes:
            os.environ['FLOW_AI_ROUTES'] = json.dumps(routes)
    if args.route:
        os.environ['FLOW_AI_ROUTES'] = json.dumps({'*': args.route})
    # development calls on their own account: flow-text-X asks flow-eval-X when the gateway has it (ai_routes lanes)
    os.environ['FLOW_AI_LANE'] = '' if args.lane == 'none' else 'eval'
    # the run's own throwaway data, and no daily cap on it (the site's counts are elsewhere and untouched)
    os.environ['FLOW_DATA_DIR'] = tempfile.mkdtemp(prefix='flow-ai-eval-data-')
    os.environ['FLOW_AI_USER_DAILY_LIMIT'] = os.environ['FLOW_AI_DAILY_LIMIT'] = '100000'
    sys.path.insert(0, str(HERE))
    from lab_service import ai_enabled
    if not ai_enabled():
        print('没有配置 AI 模型（FLOW_AI_MODEL 等），无法考试。')
        return 2
    kinds = tuple(k for k in (args.only or ','.join(GROUPS)).split(',') if k in GROUPS)
    report = run(load(args.cases), kinds, quick=args.quick)
    print(describe(report['summary'], report['models'], report.get('usage'), report.get('asked'), report.get('speed')))
    if report.get('english'):
        print(describe_english(report['english']))
    for key, name in (('assess', '能力测评费用'), ('writing', '写作批改费用'), ('ielts', '雅思写作批改费用（每次批改）'), ('sense', '查词义费用（每次）')):
        if report.get(key):
            print(describe_marked(name, report[key]))
    if args.output:
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    return 0 if report['summary']['passed'] == report['summary']['total'] else 1


if __name__ == '__main__':
    sys.exit(main())
