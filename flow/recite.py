"""背稿 (语流 F2; the owner, 2026-12-01: 「如何把一个稿件背下来…背不下来应该怎么诊断…让用户选择自己最合适的那一个，并且能够提升」).

A learner brings a text to say from memory (a speech, a report, a self-introduction, a 课文) and a day it is for. Each
paragraph climbs its own ladder of six levels (1 听熟, 2 跟读, 3 首字母, 4 关键词, 5 提纲, 6 脱稿); a recitation said
without the text is transcribed and lined up word by word against it, each sentence gets one of five heat levels, the
findings say why (a sentence left out, a paragraph that cannot be reached from the one before, words changed, halting),
and ONE next step is recommended with its reason. Plan: shared notes recite-coach/plan.md (D2, B3, B7, B9 answered).

This part is pure: no database, no requests, no AI. The page words every finding itself (codes and numbers here), so
the 全英文模式 table covers them. The pass marks are product thresholds to tune on the 内测版, not research figures, and
are never shown to the learner as scores (B9 + D2: the page says 「过了」 / 「还差一点」)."""
import re

import next_service as nx

# ---------- how strictly the text must be said (the page's 逐字 / 骨架 / 要点) ----------
WORD, BONE, POINT = 'word', 'bone', 'point'
STRICT = (WORD, BONE, POINT)
PURPOSES = {  # what the text is for → the strictness offered first (the learner can change it)
    'speech': WORD, 'lesson': WORD, 'report': BONE, 'pitch': BONE, 'interview': WORD, 'toast': WORD,
    'ielts': POINT, 'retell': POINT, 'other': BONE}
LEVELS = ('listen', 'shadow', 'initials', 'keywords', 'outline', 'full')  # level n is LEVELS[n - 1]
TOP = len(LEVELS)

# product thresholds (plan 2.3), tuned on the 内测版
SHADOW_PASS = 0.8      # 跟读: share of each sentence's words said
CUED_PASS = 0.9        # 首字母 / 关键词 / 提纲 said into the microphone
FULL_PASS = 0.95       # 脱稿, 逐字
SELF_PASSES = 2        # levels 3–5 passed by the learner's own 「说对了」 twice in a row
LEFT_OUT = 0.3         # a sentence with fewer of its words said than this was left out
LONG_PAUSE = 1.5       # seconds of silence inside a sentence that count as halting

# ---------- words ----------
TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)*|\d+(?:[.,]\d+)*%?")
FILLERS = {'um', 'umm', 'uh', 'uhm', 'er', 'erm', 'ah', 'eh', 'hmm', 'mm', 'mhm'}
SELF_FIX = ('sorry', 'i mean', 'let me', 'no wait', 'wait')
CONTRACTIONS = {"n't": ' not', "'m": ' am', "'re": ' are', "'ve": ' have', "'ll": ' will', "'d": ' would'}
IS_AFTER = {'it', 'that', 'there', 'here', 'he', 'she', 'what', 'who', 'where', 'how', 'this', 'everything', 'nothing'}
SPECIAL = {"can't": 'can not', "won't": 'will not', "shan't": 'shall not', "let's": 'let us', "ain't": 'is not'}
ONES = ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen '
        'seventeen eighteen nineteen').split()
TENS = {'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90}
STOP = set('''a an the and or but so if of to in on at by for with from as is am are was were be been being it its this that
these those i me my we our you your he him his she her they them their there here not no do does did have has had will
would can could should may might must just very really also then than too up out about into over after before when
what which who whom whose how why all any some one each every more most much many such own same other only well good
let us said say says'''.split())


def _expand(word):
    """「don't」 and 「do not」, 「it's」 and 「it is」 count as the same words (a transcript writes either)."""
    w = word.lower().replace('’', "'")
    if w in SPECIAL:
        return SPECIAL[w].split()
    for end, full in CONTRACTIONS.items():
        if w.endswith(end) and len(w) > len(end):
            return (w[:-len(end)] + full).split()
    if w.endswith("'s") and w[:-2] in IS_AFTER:
        return [w[:-2], 'is']
    return [w]


def _numbers(words):
    """Spelt numbers as digits: 「twenty five」 and 「25」 are the same (a transcript writes either)."""
    out, i = [], 0
    while i < len(words):
        w = words[i]
        if w in TENS:
            n = TENS[w]
            if i + 1 < len(words) and words[i + 1] in ONES[1:10]:
                n += ONES.index(words[i + 1])
                i += 1
            out.append(str(n))
        elif w in ONES:
            out.append(str(ONES.index(w)))
        elif w == 'percent' and out and out[-1].replace('.', '').isdigit():
            out[-1] += '%'
        else:
            out.append(w.replace(',', '') if w[:1].isdigit() else w)
        i += 1
    return out


def words(text):
    """The words of a text as they are compared: lower case, contractions opened, numbers as digits."""
    out = []
    for t in TOKEN.findall(text or ''):
        out += _expand(t)
    return _numbers(out)


# ---------- the text: paragraphs, sentences, sense groups ----------
BREAK = re.compile(r'(?<=[,;:—])\s+|\s+(?=—)|\s+-\s+')
GROUP_MAX = 8
JOIN_BEFORE = {'and', 'but', 'or', 'because', 'that', 'which', 'who', 'when', 'where', 'while', 'if', 'so', 'to', 'for',
               'with', 'in', 'on', 'at', 'of', 'from', 'than', 'as', 'before', 'after', 'until', 'since', 'although'}


def groups(sentence):
    """Sense groups (意群) of a sentence for 跟读 and the read-aloud pauses: split at its punctuation, then a piece longer
    than GROUP_MAX words at the joining word nearest its middle (「because」, 「to」, 「with」 …). The AI's split (R3), when
    there is one, is used instead; this is the fallback and the first draft."""
    out = []
    for piece in (p.strip() for p in BREAK.split(sentence.strip()) if p.strip()):
        todo = [piece]
        while todo:
            part = todo.pop(0)
            ws = part.split()
            if len(ws) <= GROUP_MAX:
                out.append(part)
                continue
            cuts = [i for i in range(2, len(ws) - 1) if ws[i].lower().strip('"\'(') in JOIN_BEFORE]
            cut = min(cuts, key=lambda i: abs(i - len(ws) / 2)) if cuts else len(ws) // 2
            todo[:0] = [' '.join(ws[:cut]), ' '.join(ws[cut:])]
    return out


def layout(body):
    """The text as the coach uses it: [{'sentences': [{'i', 'text', 'groups'}]}] per paragraph. The learner's own
    paragraphs come first; a long block with none is split by 自动分段 (#570), so a pasted speech in one block still has
    parts to learn one at a time. Sentence numbers are the text's own (next_service.sentences), so the 跟读 of a
    sentence (pack + i) is the same sentence."""
    sents = nx.sentences(body)
    starts = set(nx.paragraph_starts(body)) | set(nx.auto_paragraph_starts(body)) | {0}
    paras = []
    for i, s in enumerate(sents):
        if i in starts or not paras:
            paras.append({'sentences': []})
        paras[-1]['sentences'].append({'i': i, 'text': s, 'groups': groups(s)})
    return paras


def keywords(sentence, n=2):
    """Fallback 关键词 for a sentence (level 4) until the AI's (R3): its longest words that carry meaning, in text order;
    a number always counts (a report's figures are what must not be lost)."""
    ws = TOKEN.findall(sentence)
    pick = [w for w in ws if w[:1].isdigit()]
    rest = sorted((w for w in ws if w.lower() not in STOP and not w[:1].isdigit() and len(w) > 2), key=lambda w: -len(w))
    for w in rest:
        if len(pick) >= n:
            break
        if w.lower() not in (p.lower() for p in pick):
            pick.append(w)
    order = {w: k for k, w in enumerate(ws)}
    return sorted(pick[:max(n, len([w for w in ws if w[:1].isdigit()]))], key=lambda w: order.get(w, 0))


def initials(sentence):
    """Level 3: each word as its first letter, the punctuation kept (「I w t t y」)."""
    return re.sub(r"[A-Za-z]+(?:['’][A-Za-z]+)*", lambda m: m.group(0)[0], sentence)


# ---------- lining up what was said against the text ----------
def align(target, heard):
    """Word-level edit alignment of a transcript against the text: [(op, t, h)] with op 'ok' (said), 'sub' (another word
    said in its place), 'del' (left out) or 'ins' (said but not in the text); t and h are word indices or None. Unlike
    next_service.compare_words (which only marks each word of a sentence said or not), the changed words and the extra
    ones are kept: they tell 换了说法 and 卡顿 apart from 漏了."""
    # a changed word costs 3, a word left out or added 2: cheaper than both (so a real swap stays one change), dearer
    # than one, so the alignment keeps the words that do match (「a b c d」 / 「a x d e」 is a b→x, c left out, d, e added)
    n, m = len(target), len(heard)
    prev = [2 * j for j in range(m + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    for j in range(1, m + 1):
        back[0][j] = 'ins'
    for i in range(1, n + 1):
        cur = [2 * i] + [0] * m
        back[i][0] = 'del'
        for j in range(1, m + 1):
            same = target[i - 1] == heard[j - 1]
            best = (prev[j - 1] + (0 if same else 3), 'ok' if same else 'sub')
            if prev[j] + 2 < best[0]:
                best = (prev[j] + 2, 'del')
            if cur[j - 1] + 2 < best[0]:
                best = (cur[j - 1] + 2, 'ins')
            cur[j], back[i][j] = best
        prev = cur
    out, i, j = [], n, m
    while i or j:
        op = back[i][j]
        if op in ('ok', 'sub'):
            out.append((op, i - 1, j - 1)); i -= 1; j -= 1
        elif op == 'del':
            out.append(('del', i - 1, None)); i -= 1
        else:
            out.append(('ins', None, j - 1)); j -= 1
    return out[::-1]


def _halting(heard, ops):
    """Heard-word indices where the speaker halted: fillers (um, uh), a word said twice, a start said again (「I want
    to, I want to tell you」), a self-correction (「sorry」, 「I mean」). Only words the text does not have count: a text's
    own 「very, very」 is not halting."""
    extra = [h for op, _, h in ops if op == 'ins']
    marks, said = set(), set(extra)
    for h in extra:
        w = heard[h]
        if w in FILLERS:
            marks.add(h)
        elif (h + 1 < len(heard) and heard[h + 1] == w) or (h and heard[h - 1] == w):
            marks.add(h)
    # a restart: a run of extra words the same as the words right after it
    run = []
    for h in sorted(said) + [None]:
        if run and (h is None or h != run[-1] + 1):
            k = len(run)
            if heard[run[0]:run[0] + k] == heard[run[-1] + 1:run[-1] + 1 + k]:
                marks.update(run)
            run = []
        if h is not None:
            run.append(h)
    text = ' '.join(heard)
    for fix in SELF_FIX:
        for mt in re.finditer(r'\b' + fix + r'\b', text):
            at = text[:mt.start()].count(' ')
            if at in said:
                marks.update(range(at, at + len(fix.split())))
    return marks


HEAT_FULL, HEAT_SMALL, HEAT_CHANGED, HEAT_HALT, HEAT_LEFT = 4, 3, 2, 1, 0


def check(paras, transcript, strict=WORD, judged=None, pauses=None, duration=None, key=None):
    """One recitation lined up against the text (paras from layout(), or the part of it that was said).

    judged: {(target word index, heard word index): 'same' | 'misread' | 'other'} for the changed words, from the one
    AI look at them (R5); without it a changed word is just changed. pauses: [(start, end)] seconds of silence the page
    measured (Web Audio; the apps cannot yet) with duration, the recording's length. key: sentence numbers that must be
    said word for word in 骨架 (default: the first and the last sentence and any with a number).

    Returns {'sentences': [{'i', 'heat', 'n', 'said', 'changed': [[t, h]], 'left': [t], 'extra': [h], 'halts', 'moved'}],
    'words': [target words], 'heard': [heard words], 'ratio', 'halts', 'findings': [...], 'passed'}."""
    sents = [s for p in paras for s in p['sentences']]
    target, owner = [], []
    for k, s in enumerate(sents):
        ws = words(s['text'])
        target += ws
        owner += [k] * len(ws)
    heard = words(transcript)
    ops = align(target, heard)
    halting = _halting(heard, ops)
    judged = judged or {}
    if key is None:
        key = {sents[0]['i'], sents[-1]['i']} | {s['i'] for s in sents if re.search(r'\d', s['text'])} if sents else set()
    rows = [{'i': s['i'], 'n': 0, 'said': 0, 'changed': [], 'left': [], 'extra': [], 'halts': 0, 'moved': False,
             'misread': 0, 'same': 0} for s in sents]
    last = 0
    for op, t, h in ops:
        if t is not None:
            last = owner[t]
            r = rows[last]
            r['n'] += 1
            if op == 'ok':
                r['said'] += 1
            elif op == 'sub':
                r['changed'].append([t, h])
                kind = judged.get((t, h))
                if kind == 'misread':
                    r['misread'] += 1
                elif kind == 'same':
                    r['same'] += 1
            else:
                r['left'].append(t)
        else:  # an extra word belongs to the sentence being said
            r = rows[last] if rows else None
            if r is None:
                continue
            if h in halting:
                r['halts'] += 1
            else:
                r['extra'].append(h)
    # a sentence 「left out」 whose words were said somewhere else as extra words was said in the wrong place (顺序乱)
    extra_all = [heard[h] for r in rows for h in r['extra']]
    for k, r in enumerate(rows):
        if r['n'] and r['said'] < LEFT_OUT * r['n'] and len(target) and r['n'] >= 3:
            mine = [target[t] for t in range(len(target)) if owner[t] == k]
            bag = list(extra_all)
            hit = 0
            for w in mine:
                if w in bag:
                    bag.remove(w); hit += 1
            r['moved'] = hit >= 0.6 * len(mine)
    # pauses inside a sentence: the time spread evenly over the heard words (rough; the page says 大致)
    if pauses and duration and heard:
        place = {}
        for op, t, h in ops:
            if h is not None and t is not None:
                place[h] = owner[t]
        for a, b in pauses:
            if b - a < LONG_PAUSE:
                continue
            at = min(len(heard) - 1, int(len(heard) * a / duration))
            before = [place[x] for x in range(at, -1, -1) if x in place][:1]
            after = [place[x] for x in range(at + 1, len(heard)) if x in place][:1]
            if before and after and before[0] == after[0]:  # silence between two words of one sentence
                rows[before[0]]['halts'] += 1
    for k, r in enumerate(rows):
        r['heat'] = _heat(r, strict, sents[k]['i'] in key)
    said = sum(r['said'] for r in rows)
    out = {'sentences': [{x: r[x] for x in ('i', 'heat', 'n', 'said', 'changed', 'left', 'extra', 'halts', 'moved')}
                         for r in rows],
           'words': target, 'heard': heard, 'ratio': round(said / len(target), 3) if target else 0,
           'halts': sum(r['halts'] for r in rows)}
    out['findings'] = findings(paras, out, strict)
    out['passed'] = passed(out, strict, key)
    return out


def _heat(r, strict, is_key):
    if not r['n']:
        return HEAT_FULL
    if r['said'] < LEFT_OUT * r['n'] or (r['n'] < 3 and not r['said']):
        return HEAT_LEFT
    loose = strict == POINT or (strict == BONE and not is_key)
    wrong = len(r['left']) + len(r['changed']) - (r['same'] if loose else 0) + (0 if loose else len(r['extra']))
    if r['halts'] >= 2 or r['misread']:
        return HEAT_HALT
    if loose and r['said'] >= 0.6 * r['n'] and wrong <= 2:
        return HEAT_FULL if not (r['changed'] or r['left']) else HEAT_CHANGED if r['same'] else HEAT_SMALL
    if r['same'] and r['same'] >= len(r['changed']) and len(r['left']) <= 2:
        return HEAT_CHANGED
    if wrong == 0 and not r['halts']:
        return HEAT_FULL
    if wrong <= 2:
        return HEAT_SMALL
    return HEAT_CHANGED if r['said'] >= 0.6 * r['n'] else HEAT_HALT


def findings(paras, result, strict):
    """What went wrong, most important first, at most three, each with what it rests on: {'code', 'para', 'sentences',
    'n', 'said'} (the page writes 「第 7 句：原稿 18 个词，你说出了 3 个」 from them). Codes, in this order:
    left (a sentence or more left out: the structure was not remembered), moved (said in the wrong place), link (the
    first sentence of a paragraph failed while the rest of it came: the way in from the paragraph before), halt
    (halting: not yet fluent), changed (words changed; only for 逐字), misread (a word said as another that sounds
    like it), fine (nothing to fix)."""
    rows = {r['i']: r for r in result['sentences']}
    out = []
    for pi, p in enumerate(paras):
        ss = [rows[s['i']] for s in p['sentences'] if s['i'] in rows]
        if not ss:
            continue
        gone = [r for r in ss if r['heat'] == HEAT_LEFT and not r['moved']]
        # the way in: the paragraph's first sentence failed (left out or halting) while the rest of it came
        link = (pi and len(ss) >= 2 and ss[0]['heat'] <= HEAT_HALT and not ss[0]['moved']
                and sum(r['heat'] for r in ss[1:]) / (len(ss) - 1) >= HEAT_CHANGED + 0.5)
        if link:
            out.append({'code': 'link', 'para': pi, 'sentences': [ss[0]['i']], 'n': ss[0]['n'], 'said': ss[0]['said']})
            gone = [r for r in gone if r is not ss[0]]
        if gone:
            out.append({'code': 'left', 'para': pi, 'sentences': [r['i'] for r in gone], 'n': sum(r['n'] for r in gone),
                        'said': sum(r['said'] for r in gone), 'whole': len(gone) == len(ss)})
        moved = [r for r in ss if r['moved']]
        if moved:
            out.append({'code': 'moved', 'para': pi, 'sentences': [r['i'] for r in moved]})
        halt = [r for r in ss if r['halts'] and r['heat'] != HEAT_LEFT]
        if sum(r['halts'] for r in halt) >= 2:
            out.append({'code': 'halt', 'para': pi, 'sentences': [r['i'] for r in halt], 'n': sum(r['halts'] for r in halt)})
        if strict == WORD:
            ch = [r for r in ss if r['heat'] == HEAT_CHANGED]
            if ch:
                out.append({'code': 'changed', 'para': pi, 'sentences': [r['i'] for r in ch]})
    rank = {'left': 0, 'moved': 1, 'link': 2, 'halt': 3, 'changed': 4, 'misread': 5}
    out.sort(key=lambda f: (rank[f['code']], -len(f.get('sentences', [])), f['para']))
    # one finding per paragraph and kind; a whole paragraph left out says nothing more about that paragraph
    seen, kept = set(), []
    for f in out:
        k = (f['para'], 'whole') if f.get('whole') else (f['para'], f['code'])
        if k in seen or (f['para'], 'whole') in seen:
            continue
        seen.add(k)
        kept.append(f)
    return kept[:3] or [{'code': 'fine'}]


def passed(result, strict, key=()):
    """Was this recitation good enough to pass 脱稿 (level 6)? 逐字: nothing left out, nearly every word said and no
    sentence in other words; 骨架:
    the key sentences (first, last, any with a number) whole, the others said in substance; 要点: every sentence said in
    substance and nothing out of order."""
    rows = result['sentences']
    if not rows or any(r['heat'] == HEAT_LEFT or r['moved'] for r in rows):
        return False
    if strict == WORD:  # and no sentence said in other words: the meaning came, the wording did not
        return result['ratio'] >= FULL_PASS and all(r['heat'] != HEAT_CHANGED for r in rows)
    if strict == BONE:
        return all(r['heat'] >= HEAT_SMALL for r in rows if r['i'] in key) and all(r['heat'] >= HEAT_CHANGED for r in rows)
    return all(r['heat'] >= HEAT_CHANGED for r in rows)


def cued_passed(result):
    """Levels 3–5 said into the microphone: no sentence left out and CUED_PASS of the words said."""
    return all(r['heat'] != HEAT_LEFT for r in result['sentences']) and result['ratio'] >= CUED_PASS


def shadow_passed(sentence_ratios):
    """Level 2 (跟读): each sentence of the paragraph read along with SHADOW_PASS of its words said."""
    return bool(sentence_ratios) and all(r >= SHADOW_PASS for r in sentence_ratios)


# ---------- the ladder ----------
def step(level, streak, ok, back_to=None):
    """One try at a level → (level, streak). Two passes in a row move a paragraph up (a single lucky one does not); a
    failed 脱稿 goes back to the level the findings point to (not all the way down); a failed cued level stays."""
    if ok:
        return (min(TOP, level + 1), 0) if streak + 1 >= SELF_PASSES or level <= 2 else (level, streak + 1)
    if level == TOP and back_to:
        return max(1, min(level, back_to)), 0
    return level, 0


BACK_TO = {'left': 5, 'moved': 5, 'link': 5, 'changed': 3, 'halt': 6, 'misread': 2}


def back_level(finding_codes):
    """The level a failed 脱稿 goes back to: the lowest the findings point to (left out → 提纲, changed words → 首字母,
    a misread word → 跟读; halting stays at 脱稿 and is practised there)."""
    lv = [BACK_TO[c] for c in finding_codes if c in BACK_TO]
    return min(lv) if lv else TOP


def learnt(tries, day_of):
    """背过 (plan 2.6): the whole text passed without it once, and again on a later day (it is still there after a
    night). tries: [(timestamp, whole: bool, passed: bool)]; day_of(timestamp) → the learner's day (a date)."""
    days = sorted({day_of(t) for t, whole, ok in tries if whole and ok})
    return len(days) >= 2


# ---------- what to practise (one method, maybe a second, each with its reason) ----------
METHODS = ('listen', 'shadow', 'initials', 'keywords', 'outline', 'full', 'chain', 'repeat')


def recommend(paras_state, days_left=None, last=None, strict=WORD, first_time=False):
    """At most two methods (the owner: 不是把所有功能都做出来…让用户选择自己最合适的那一个), the first the one to do,
    each {'method', 'para', 'sentences', 'why'}; 'why' is a code the page words (「因为上次第 3 段整段漏了」).

    paras_state: [{'level': 1–6, 'due': bool}] per paragraph; last: the latest check()'s findings (or None).
    Rules from the top, as in plan 4: first time → listen; 0–2 days left → the whole text without it; left out or out
    of order → outline that paragraph; a paragraph start → chain; halting → repeat those sentences; changed words
    (逐字 only) → initials for them; misread → shadow; else the next paragraph due, one level up."""
    out = []

    def add(method, para=None, sentences=None, why=''):
        if len(out) < 2 and not any(o['method'] == method and o['para'] == para for o in out):
            out.append({'method': method, 'para': para, 'sentences': sentences or [], 'why': why})

    if first_time or not paras_state:
        add('listen', 0, why='first')
        add('shadow', 0, why='first')
        return out
    if days_left is not None and days_left <= 2:
        add('full', None, why='soon')
        weak = [k for k, p in enumerate(paras_state) if p['level'] < TOP]
        if weak:
            add('outline', weak[0], why='soon-weak')
        return out
    for f in last or []:
        code, para, ss = f.get('code'), f.get('para'), f.get('sentences')
        if code in ('left', 'moved'):
            add('outline', para, ss, why=code)
        elif code == 'link':
            add('chain', para, ss, why='link')
        elif code == 'halt':
            add('repeat', para, ss, why='halt')
        elif code == 'changed' and strict == WORD:
            add('initials', para, ss, why='changed')
        elif code == 'misread':
            add('shadow', para, ss, why='misread')
    if len(out) < 2:
        due = [k for k, p in enumerate(paras_state) if p.get('due') and p['level'] < TOP]
        todo = due or [k for k, p in enumerate(paras_state) if p['level'] < TOP]
        if todo:
            k = min(todo, key=lambda k: (paras_state[k]['level'], k))
            add(LEVELS[paras_state[k]['level'] - 1] if paras_state[k]['level'] < TOP else 'full', k, why='next')
        elif not out:
            add('full', None, why='keep')
    return out


# ---------- the days until the day (plan 2.4) ----------
def per_day(minutes):
    """How many paragraphs a day can move up one level, from the learner's minutes a day (about 5 minutes each)."""
    return max(1, int(minutes) // 5)


def outlook(levels, days_left, minutes):
    """Which paragraphs, at the present pace, will not reach 脱稿 by the day (plan 2.4: say so early, with two ways out:
    say those in 骨架, or take a cue card). Each paragraph moves up at most one level a day (spacing), and a day moves
    per_day(minutes) paragraphs; the last day is for one run through, not new work. [] when it can be done or there is
    no day."""
    if days_left is None:
        return []
    lv = list(levels)
    for _ in range(max(0, days_left - 1)):
        for k in sorted(range(len(lv)), key=lambda k: (lv[k], k))[:per_day(minutes)]:
            if lv[k] < TOP:
                lv[k] += 1
    return [k for k, v in enumerate(lv) if v < TOP]


def stage(days_left):
    """The emphasis for the days left (plan 2.4): 'open' (no day), 'far' (15+), 'mid' (7–14), 'near' (3–6), 'eve' (1–2),
    'day' (0, the day itself), 'past'."""
    if days_left is None:
        return 'open'
    if days_left < 0:
        return 'past'
    return 'day' if days_left == 0 else 'eve' if days_left <= 2 else 'near' if days_left <= 6 else 'mid' if days_left <= 14 else 'far'


def today(paras_state, days_left, minutes, last=None, strict=WORD, first_time=False):
    """Today's work: {'stage', 'tasks': [{'method', 'para', 'sentences', 'why', 'minutes'}], 'behind': [paragraphs]}.
    The recommended method comes first; reviews that are due fill the rest of the minutes."""
    st = stage(days_left)
    if st == 'past':
        return {'stage': st, 'tasks': [], 'behind': []}
    if st == 'day':
        return {'stage': st, 'tasks': [{'method': 'outline', 'para': None, 'sentences': [], 'why': 'day', 'minutes': 5}],
                'behind': []}
    rec = recommend(paras_state, days_left, last, strict, first_time)
    tasks = [dict(rec[0], minutes=min(minutes, 8))] if rec else []
    left = minutes - sum(t['minutes'] for t in tasks)
    if st == 'mid' and days_left % 2 == 0 and all(p['level'] >= 3 for p in paras_state) and left >= 4:
        tasks.append({'method': 'full', 'para': None, 'sentences': [], 'why': 'every-other-day', 'minutes': 4})
        left -= 4
    if st == 'near' and not any(t['method'] == 'full' for t in tasks) and left >= 4:
        tasks.append({'method': 'full', 'para': None, 'sentences': [], 'why': 'near', 'minutes': 4})
        left -= 4
    for k, p in enumerate(paras_state):
        if left < 3:
            break
        if p.get('due') and not any(t['para'] == k for t in tasks):
            m = LEVELS[p['level'] - 1] if p['level'] < TOP else 'full'
            tasks.append({'method': m, 'para': k, 'sentences': [], 'why': 'due', 'minutes': 3})
            left -= 3
    if st == 'eve':
        tasks.append({'method': 'listen', 'para': None, 'sentences': [], 'why': 'sleep', 'minutes': 5})
    return {'stage': st, 'tasks': tasks, 'behind': outlook([p['level'] for p in paras_state], days_left, minutes)}


def seconds_needed(paras):
    """A rough length in seconds of saying the text, from its words (about 130 a minute), for the 用时 / 目标 line."""
    n = sum(len(words(s['text'])) for p in paras for s in p['sentences'])
    return round(n / 130 * 60)
