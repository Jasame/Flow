"""Flow output practice: retell, role-play dialogue, essays, translation and pronunciation checks.

All of it is built around one material, so speaking and writing reuse what was just read and heard.
Each call is one AI job (shared daily quota). Results feed the learner model: a skill event for the
ability profile, and corrections into the mistake book.
"""
import json
import os
import re
import time

import ai_lang  # 全英文界面: an English page's feedback in English (ai_lang.py)
import next_service as nx
import skills_service as sk
from lab_service import Shape, mbool, mheard, mnum  # lenient readers of what a model wrote (DeepSeek words JSON unlike Gemini)

# The end of a role-play without a summary from the model gets this line instead (#90); ai_eval reads it to report
# 「模型没写总评」 (语流 12), so the text lives in one place.
SUMMARY_FILLER = '这一轮练完了，下面是具体的反馈。'

LEVEL_NOTE = {'A2': '学习者是入门水平，反馈用简单中文，示范用最常见的词和短句。', 'B1': '学习者是中级水平，反馈用中文，示范句清楚自然。',
              'B2': '学习者是中高级水平，关注搭配、语气和衔接。', 'C1': '学习者是高级水平，关注措辞精确、语域和行文层次。'}
def fix():
    """One correction as a format string asks for it (why: 中文, or 英文 on an English page)."""
    return '{"from":"学习者原文片段","to":"改后片段","why":"简短' + ai_lang.word() + '原因","node":"相关语法节点 id 或 null"}'


def _material(c, uid, data):
    row = nx._pack_row(c, uid, str(data.get('pack', '')))
    if not row:
        return None, None
    p = json.loads(row['content'])
    level = (nx.profile(c, uid) or {}).get('level') or nx.cefr(p)
    return p, level


def _ai(c, uid, data, kind, pack, skill, spec, system, user, convert, audio=None, wrap=None, on_complete=None):
    """wrap: a function around each model call (情景对话's stream, _Turn.invoke)."""
    from lab_service import run_job
    from chat_service import request_model
    if audio is not None and not spec.get('audio_sha256'):
        raise ValueError('missing recording fingerprint')
    msgs = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
    invoke = (lambda: request_model(msgs, audio=audio)) if audio else (lambda: request_model(msgs))
    return run_job(c, uid, str(data.get('request_id', '')), kind, pack, skill, spec, wrap(invoke) if wrap else invoke, convert, mark_replay=True, on_complete=on_complete)


def _clean(v, lo=0, hi=600, code='text_empty', default=None):
    """A field a model wrote (only those): cut when long, Shape(code) when missing or short (run_job asks again)."""
    from lab_service import mtext
    return mtext(v, lo, hi, code, default)


def _fixes(raw, valid):
    out = []
    raw = [raw] if isinstance(raw, dict) else raw if isinstance(raw, list) else []  # one fix written as an object, not a list
    for ch in raw[:6]:
        if isinstance(ch, dict) and isinstance(ch.get('to'), str) and ch['to'].strip():
            out.append({'from': _clean(ch.get('from') or '—', 1, 200), 'to': _clean(ch['to'], 1, 200), 'why': _clean(ch.get('why') or '—', 1, 300),
                        'node': ch.get('node') if ch.get('node') in valid else None})
    return out


def retell_score(r):
    """A retelling's score, added to the result after it is kept (lab_jobs has it without): the points covered, less
    a little for each correction. 练习记录 (history_service) works it out again the same way."""
    return round(sum(x['covered'] for x in r['points']) / len(r['points']) * (1 - 0.06 * min(4, len(r['fixes']))), 2)


def essay_score(r):
    """An essay's score: the four 1–5 scores out of 20 (added after the result is kept, like retell_score)."""
    return round(sum(r['scores'].values()) / 20, 2)


def _recording_spec(spec, audio):
    # Older audio-only flags cannot prove a match. Keep those records readable in history,
    # but let run_job reject their reuse just like any other fingerprint mismatch.
    if audio is not None and 'audio_sha256' not in spec:
        import hashlib
        from audio_validation import validate_audio
        spec = {**spec, 'audio_sha256': hashlib.sha256(validate_audio(audio)).hexdigest()}
    return spec


def _audio_or_text(data, min_words=3, max_chars=2500):
    """(text, audio, error): learners may type or speak."""
    from lab_service import audio_enabled
    from audio_validation import validate_audio
    audio = data.get('audio')
    if audio is not None:
        if not audio_enabled():
            return None, None, ({'error': 'AI 听录音暂未开启，可以先打字'}, 503)
        validate_audio(audio)
        return '', audio, None
    text = data.get('text')
    if not isinstance(text, str) or len(nx.WORD.findall(text)) < min_words or len(text) > max_chars:
        return None, None, ({'error': f'请用英文写至少 {min_words} 个词'}, 400)
    return text.strip(), None, None


# ---------- retell ----------

def retell(c, uid, data):
    p, level = _material(c, uid, data)
    if not p:
        return {'error': '材料不存在'}, 404
    text, audio, err = _audio_or_text(data, 8)
    if err:
        return err
    valid = set(nx.nodes_meta(c))
    exprs = [e['text'] for e in p.get('expressions', [])][:6]
    # fixed part first (rules, node list, answer shape), then the level: the same opening for everyone (prompt cache)
    system = ('你是英语老师，学习者刚读完一篇材料，正在用自己的话复述。'
              '先从原文里提炼 4–6 个要点，再判断复述讲到了哪些、漏了哪些；表扬用上的原文表达；改出最影响理解的语言错误（最多 4 条）；'
              '最后给一段同等水平、80–120 词的示范复述。不要编造原文没有的内容。只输出 JSON。'
              '\n可用语法节点：' + nx._node_list(c) +
              '\n\n输出 JSON：{' + ('"transcript":"转写",' if audio else '') +
              '"points":[{"point":"' + ai_lang.word() + '要点","covered":true}],"used":["学习者用上的原文表达"],"fixes":[' + fix() + '],'
              '"comment":"一两句' + ai_lang.word() + '总评，先说优点","model":"示范复述（英文）"}'
              '\n\n' + ai_lang.note(level, LEVEL_NOTE.get(level, '')) + ai_lang.tail())
    user = ('原文：\n' + p['body'] + '\n\n原文里的地道表达：' + ('、'.join(exprs) or '无') +
            ('\n\n学习者的复述（录音，请先忠实转写，听不清写 [听不清]）。' if audio else '\n\n学习者的复述：\n' + text))

    def convert(raw):
        if not isinstance(raw, dict) or not isinstance(raw.get('points'), list):
            raise Shape('points_missing')
        pts = [{'point': _clean(x.get('point'), 1, 200), 'covered': bool(x.get('covered'))} for x in raw['points'][:8] if isinstance(x, dict) and x.get('point')]
        if not pts:
            raise Shape('points_missing')
        return {'transcript': mheard(raw.get('transcript'), 2500) if audio else text, 'points': pts,
                'used': [_clean(u, 1, 120) for u in (raw.get('used') or [])[:6] if isinstance(u, str) and u.strip()],
                'fixes': _fixes(raw.get('fixes'), valid), 'comment': _clean(raw.get('comment') or '', 0, 400), 'model': _clean(raw.get('model') or '', 0, 1500)}

    spec = {'pack': p['id'], 'text': text, 'audio': bool(audio)}

    def save_records(r, rid):
        sk.log(c, uid, 'speaking' if audio else 'writing', 'retell', retell_score(r), nx.cefr(p), p['id'], commit=False)
        nx._evidence(c, uid, 'speak:' + p['id'], 'ai:' + rid, 'retell', 'sp:retell:' + p['id'], 'sf:' + nx._material(p) + ':retell',
                     'speak' if audio else 'write', 'speech' if audio else 'type', support=nx.ER.client_level(data))
        if not audio:  # 周报的「这周」: written sentences only (spoken words are never kept)
            __import__('progress_service').note_evidence(c, uid, text, r['fixes'], 'retell', rid, data.get('assisted'), source=p.get('body', ''))
            __import__('history_service').keep_answer(c, uid, rid, text)  # 练习记录 「你写的」: typed only (a recording has its transcript)
        sk.mistakes_from_changes(c, uid, r['fixes'], r['transcript'], 'speaking' if audio else 'writing', p['id'],
                                 request_id=rid, kind='retell', assisted=data.get('assisted'), commit=False)

    result, status = _ai(c, uid, data, 'next-retell', p['id'], 'speaking' if audio else 'writing', _recording_spec(spec, audio), system, user, convert, audio, on_complete=save_records)
    if status == 200:
        r = result['result']
        r['score'] = retell_score(r)
    return result, status


# ---------- role-play dialogue ----------

# A round is the AI's opening and 8 of the learner's lines, each with the AI's answer: a turn is taken while the history
# has at most 16 entries, so the 8th line is the last. 「结束并看反馈」 is taken whatever the round's length (the owner,
# 2026-11-26: after 8 lines 「对话太长了」 came up and 结束并看反馈 was refused by the same limit, so the round never ended).
DIALOG_LINES = 8
DIALOG_MAX, DIALOG_END_MAX = 2 * DIALOG_LINES, 40


# Only single-turn attribution needs numbers: "2 apple" must not match "1 apple".
# Keep signs and grouped decimals together. A final dot of "..." is not a decimal point.
_TURN_TOKEN = re.compile(nx.WORD.pattern + r"|[+−-]?(?:(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?|(?<!\.)\.\d+)")


def _words(s, pattern=nx.WORD):
    tokens = pattern.findall(str(s or '').replace('\u2019', "'"))
    if pattern is _TURN_TOKEN:
        # A transcript may omit grouping commas or use a typographic minus.
        return [w.lower().replace(',', '').replace('−', '-') for w in tokens]
    return [w.lower() for w in tokens]


def quotes(part, whole, *, pattern=nx.WORD):
    """Whether a fragment a model quoted is in what the learner said: its words in that order (pieces cut at … may
    leave words out between them), case and punctuation aside. An empty fragment is in nothing."""
    ws, i = _words(whole, pattern), 0
    pieces = [x for x in (_words(y, pattern) for y in re.split(r'…|\.\.\.', str(part or ''))) if x]
    for pc in pieces:
        i = next((k + len(pc) for k in range(i, len(ws) - len(pc) + 1) if ws[k:k + len(pc)] == pc), None)
        if i is None:
            return False
    return bool(pieces)


TURN_FIXES = 2  # corrections shown under one line of a role-play
# what models call a turn correction's parts besides the asked original/better/why (a summary's from/to, and others)
TURN_KEYS = {'original': ('original', 'from', 'wrong', 'error', 'mistake'),
             'better': ('better', 'to', 'corrected', 'correct', 'correction', 'fixed', 'fix', 'suggestion', 'improved'),
             'why': ('why', 'reason', 'explanation', 'note')}


def turn_fixes(raw):
    """Every correction of a turn, in the model's order: it may write correction as one {original, better, why}, as a
    list of them, with from/to (or another word for them), or put them in corrections (0040: two mistakes in one line
    used to drop the whole correction). One without a better part, or the same as one before it, is left out."""
    got = raw.get('correction')
    items = (got if isinstance(got, list) else [got]) + (raw.get('corrections') if isinstance(raw.get('corrections'), list) else [])
    out = []
    for x in items:
        if not isinstance(x, dict):
            continue
        pick = {k: next((x[n] for n in names if isinstance(x.get(n), str) and x[n].strip()), '') for k, names in TURN_KEYS.items()}
        if not pick['better'] or any(_words(pick['original']) == _words(f['original']) and _words(pick['better']) == _words(f['better']) for f in out):
            continue
        out.append({'original': _clean(pick['original'], 0, 300), 'better': _clean(pick['better'], 1, 300), 'why': _clean(pick['why'], 0, 300)})
    return out


def _setup_line(scene, role):
    """A scene line that is the setup written for the AI, not for the learner: 「学习者的角色是…」「AI 扮演…」, or the
    learner told they are the AI's own part (「你是 Mia 的朋友 Jo」 with the AI playing Jo)."""
    if re.search(r'学习者|AI\s*扮演|\bthe learner\b|\bAI plays\b', scene, re.I):
        return True
    return bool(role) and bool(re.search(r'(?:你|you)\s*(?:是|来?扮演|演|are|play)[^，。；,.;]*?' + re.escape(role), scene, re.I))


def _round_mode(c, uid, data, sid):
    """The mode of the round this request belongs to. 结束 saves the round, which moves the learner's next round on
    (first -> challenge), so the same request sent again (a lost reply) must not read the mode afresh: it would be a
    different request (409, and the page's new number cost another call and booked another round, 2026-12-15, Q1).
    A finished 结束 under this number has its round's mode in its stored result; that mode is used."""
    rid = data.get('request_id')
    if data.get('end') and isinstance(rid, str):
        row = c.execute("SELECT result FROM lab_jobs WHERE user_id=? AND request_id=? AND kind='next-dialog' AND status='complete'",
                        (uid, rid)).fetchone()
        try:
            got = json.loads(row['result']).get('mode') if row and row['result'] else None
        except ValueError:
            got = None
        if got in ('first', 'challenge', 'swap'):
            return got
    return __import__('scenarios').mode_for(c, uid, sid)


def dialog(c, uid, data):
    """Role-play around the material's speaking task, or a scene of the speaking route (data['scenario']).
    The client keeps the history; each call is one AI turn."""
    SC = __import__('scenarios')
    sid = data.get('scenario') if isinstance(data.get('scenario'), str) else None
    sc = SC.pack(sid, _round_mode(c, uid, data, sid)) if sid in SC.SCENES else None
    prof = nx.profile(c, uid) or {}
    if sc:
        p, level = sc, prof.get('level') or sc['cefr']
    else:
        p, level = _material(c, uid, data)
    if not p:
        return {'error': '材料不存在'}, 404
    # the voice the AI's lines are said in: a scene's role has its own (scenarios.voice_for), a material's partner the learner's
    voice = SC.voice_for(sc['sid'], sc['mode'], prof.get('voice')) if sc else (prof.get('voice') or 'us-f')
    # a swapped round's opening is the other part's (the first round's had the AI play the learner's part, 2026-11-27);
    # @2: kept before the opening was written to the learner (「你是 Mia 的朋友 Jo（AI 扮演：Jo）」), not used
    opener_key = p['id'] + (('@persona2' + ('@swap' if sc['mode'] == 'swap' else '')) if sc else '@2')
    rnd = {'mode': sc['mode'], 'challenge': sc['challenge']} if sc else {}
    hist = data.get('history') or []
    end = bool(data.get('end'))
    if not isinstance(hist, list) or len(hist) > (DIALOG_END_MAX if end else DIALOG_MAX):
        return {'error': '对话太长了，先结束这一轮吧'}, 400
    if not hist:
        # The opening (scene, role, first line) is the same for everyone on this text at this level: asked once, kept.
        # Scenes' openings are kept under a new key since the roles got their personas (像真人, 2026-11-25).
        row = c.execute('SELECT result FROM next_dialog_openers WHERE pack=? AND level=?', (opener_key, ai_lang.key(level))).fetchone()
        if row:
            from chat_service import remaining
            r = json.loads(row['result'])
            _say_soon(uid, r.get('reply'), voice)
            return {'result': {**r, **rnd, **({'voice': voice} if sc else {})}, 'request_id': str(data.get('request_id', '')),
                    'remaining': remaining(c, uid), 'cached': True}, 200
    turns, said, fixed, fixed_lines = [], [], [], []
    for h in hist:
        if not isinstance(h, dict) or h.get('role') not in ('ai', 'me') or not isinstance(h.get('text'), str) or len(h['text']) > 500:
            return {'error': '对话记录格式不正确'}, 400
        turns.append(f"{'AI' if h['role'] == 'ai' else '学习者'}：{h['text']}")
        if h['role'] == 'me':
            said.append(h['text'])
            f = h.get('fix')  # the parts of this line corrected in its turn (the page keeps them): one, or a list of two
            got = [x[:300] for x in (f if isinstance(f, list) else [f])[:TURN_FIXES] if isinstance(x, str) and x.strip()]
            fixed += got
            if got:
                fixed_lines.append(h['text'])
    text, audio = '', None
    if hist and not end:
        text, audio, err = _audio_or_text(data, 1, 500)
        if err:
            return err
    valid = set(nx.nodes_meta(c))
    task = p.get('speaking') or f"围绕「{p['title']}」这个话题聊一聊"
    # 像真人 (owner: 「不像真人」): short spoken turns that react before they ask, one question at a time, in character
    # 口语提速 (2026-12-09): a short first sentence is said first (the voice starts on it while the rest is written)
    system = ('你在和一位中国英语学习者做情景对话练习。你扮演情景里的另一方，像真人一样说话：每次只说 1–2 句，'
              'reply 不超过 20 个英文词，第一句不超过 10 个词（先简短接一句），最后用一个追问结束（如果情景任务已经完成，就自然地收尾，不再提新问题）；用口语（缩写，以及 Sure / Oh, got it / Hmm, let me check 这样自然的回应）；'
              '先接住对方刚说的内容，再往下问；一次只问一个问题。用学习者水平能听懂的英语。不要像老师：reply 里不夸对方的英语、'
              '不纠错（纠错只放在 correction 里）。不要替学习者回答。只输出 JSON。'
              + (f'你的角色和说话方式（英文）：{p["persona"]}。' if sc and p.get('persona') else '') + ai_lang.note(level, LEVEL_NOTE.get(level, '')))
    if sc:  # 按回答调难度: the next line follows the learner's last answer (scenarios.pace has the same rule)
        system += (f'按学习者刚才这句调整你下一句的难度：如果这句很短（不到 {SC.PACE_SHORT} 个词），或者不到 {SC.PACE_MID} 个词而且有明显错误，'
                   '你的下一句要更短、用更常见的词，并在 say 里给一句学习者可以直接套用的英文；如果这句有 '
                   f'{SC.PACE_LONG} 个词以上而且基本没错，你的下一句可以更地道，并追问一个需要展开说的问题；其他情况保持原来的难度。')
    system += ai_lang.tail()  # last, after the level and the pace (an English page's: the explanations in English)
    # 中文辅助: once the learner has said something (the opening is kept for everyone and asks nothing of them)
    zh = bool(hist) and nx.zh_help(prof) and not ai_lang.en()
    system += ai_lang.zh_help(zh)
    # a material's task is written to the learner (「角色扮演：你是登机口工作人员…」): its 你 is the learner, not the AI
    scene = (f"情景：{p['title']}（{p['title_en']}）\n{p['body']}\n口语任务：{task}" if sc else
             f"材料：{p['title']}\n材料内容：{p['body'][:1500]}\n口语任务（写给学习者的，里面的「你」指学习者，不是你）：{task}")
    if not hist:
        user = (scene + '\n\n开始对话：先用一句' + ai_lang.word() + '给学习者说明情景：用「你」称呼学习者，说清学习者在情景里是谁、要做什么；'
                '你自己扮演谁只写在 role 里，scene 里不要出现「AI」「学习者」「扮演」这样的说明。再用英文说第一句。'
                '输出 JSON：{"scene":"写给学习者的' + ai_lang.word() + '情景说明","role":"你扮演的角色（' + ai_lang.word() + '），只写角色名","reply":"你的第一句英文"}')
    elif end:
        user = (scene + '\n\n对话记录：\n' + '\n'.join(turns) + '\n\n对话结束。请总结学习者这轮的表现。' +
                (f'这一轮学习者有一条额外要求：「{sc["challenge"]}」，summary 里要说一句做到了没有。' if sc and sc.get('challenge') else '') + '输出 JSON：'
                '{"summary":"两三句' + ai_lang.word() + '总评，先说优点","good":["学习者说得好、没有错误的英文句子（fixes 里改过的句子不要放进来）"],"fixes":[' + fix() + '],'
                '"expressions":[{"text":"值得学的英文表达","meaning":"中文"}],"score":0.0到1.0之间的数字' +
                (',"challenge_met":true或false' if sc and sc.get('challenge') else '') + '}')
    else:
        user = (scene + '\n\n对话记录：\n' + '\n'.join(turns) +
                ('\n学习者刚才说了一句话（录音，先忠实转写）。' if audio else '\n学习者刚说：' + text) +
                '\n\n接着对话。输出 JSON：{' + ('"heard":"转写",' if audio else '') +
                '"reply":"你的下一句英文","correction":{"original":"学习者刚说的这句里有问题的部分（照抄原话）","better":"更自然的说法","why":"' + ai_lang.word() + '原因"} 或 null'
                '（只看学习者刚说的这一句，前面几句已经纠正过，不要再改；这句没有问题就写 null；这句有两处明显错误时写成两项的数组，重要的在前）,'
                '"hint":"给学习者的一句' + ai_lang.word() + '提示：下一句可以怎么接"' + (',"say":"需要放慢时：学习者下一句可以直接套用的一句英文；否则空字符串"' if sc else '') + '}'
                '\n各个键按上面的顺序写：' + ('先 heard，再 reply' if audio else '先 reply') + '，然后才是 correction、hint' + ('、say' if sc else '') + '。')

    def convert(raw):
        if not isinstance(raw, dict):
            raise Shape('json_shape')
        if not hist:
            # a scene's role is the scene's (the model's own word for it had the roles swapped); a line written for the AI
            # is not shown: a scene's page has the roles above the chat, a material's its task
            role = (SC.ROLES_EN.get(sc['ai'], sc['ai']) if ai_lang.en() else sc['ai']) if sc else _clean(raw.get('role') or '', 0, 120)
            line = _clean(raw.get('scene'), 1, 300, 'scene_empty')
            if _setup_line(line, role):
                line = f"你是{sc['me']}。" if sc and not ai_lang.en() else ''
            return {'scene': line, 'role': role, 'reply': _clean(raw.get('reply'), 1, 400, 'reply_empty'), **rnd}
        if end:
            met = raw.get('challenge_met')
            fixes = _fixes(raw.get('fixes'), valid)
            # 说得好的句子 is never one corrected, in its turn or in this summary (the same sentence came up in both lists)
            # a one-word fix (in → on, a → an) is not looked for in the others: it would take out every sentence with that word
            wrong = [w for w in fixed + [f['from'] for f in fixes] if len(_words(w)) >= 2]
            good = [_clean(g, 1, 300) for g in (raw.get('good') or []) if isinstance(g, str) and g.strip()]
            bad = lambda g: any(quotes(w, g) for w in wrong) or any(_words(g) == _words(t) or quotes(g, t) for t in fixed_lines)
            return {'summary': _clean(raw.get('summary'), 1, 500, default=SUMMARY_FILLER), 'good': [g for g in good if not bad(g)][:3],
                    'fixes': fixes,
                    'expressions': [{'text': _clean(e.get('text'), 1, 120), 'meaning': _clean(e.get('meaning') or '', 0, 120)}
                                    for e in (raw.get('expressions') or [])[:4] if isinstance(e, dict) and e.get('text')],
                    'score': mnum(raw.get('score'), 0.0, 1.0, 'score_nan'), **rnd,
                    **({'challenge_met': met} if sc and sc['challenge'] and isinstance(met, bool) else {})}
        heard = mheard(raw.get('heard'), 500) if audio else text
        # a line said earlier corrected again, instead of the one just said, is left out (the round's turns are its own)
        corrs = [f for f in turn_fixes(raw) if quotes(f['original'], heard, pattern=_TURN_TOKEN)
                 or not any(quotes(f['original'], t, pattern=_TURN_TOKEN) for t in said)][:TURN_FIXES]
        # correction: the first, as before (a page from before two a turn shows it); corrections: all of them
        out = {'heard': heard, 'reply': _clean(raw.get('reply'), 1, 400, 'reply_empty'), 'correction': corrs[0] if corrs else None,
               'corrections': corrs, 'hint': _clean(raw.get('hint') or '', 0, 200)}
        if sc:
            out['pace'] = SC.pace(heard, bool(corrs))
            say = raw.get('say')
            out['say'] = _clean(say, 1, 200) if out['pace'] == 'easier' and isinstance(say, str) and nx.WORD.search(say) else ''
        return out

    spec = {'pack': p['id'], 'turns': len(hist), 'text': text, 'end': end, 'audio': bool(audio), 'last': hist[-1]['text'] if hist else '',
            **({'mode': sc['mode']} if sc else {}), **({'zh': True} if zh else {})}
    turn = None
    if (sc or hist) and not end and __import__('ai_stream').named():  # a material's dialogue streams too, from its first answer on (the opening stays whole)
        # 口语提速: the page reads the turn as it is written (ai_stream.DialogTransport): what was heard, each sentence of
        # the reply, and each sentence's voice, made the moment the sentence is whole; the result last, as without it.
        def fill(heard, reply):
            """The answer once a sentence was said but no later try gave a whole one: the reply said, the rest as empty."""
            if not hist:
                return {'scene': f"你是{sc['me']}。" if not ai_lang.en() else '', 'role': SC.ROLES_EN.get(sc['ai'], sc['ai']) if ai_lang.en() else sc['ai'],
                        'reply': reply, **rnd}
            h = heard if audio else text
            return {'heard': h, 'reply': reply, 'correction': None, 'corrections': [], 'hint': '', **({'pace': SC.pace(h, False), 'say': ''} if sc else {})}
        turn = _Turn(uid, voice, bool(audio), fill)
        convert = turn.convert(convert)

    def save_dialog(r, rid):
        sk.log(c, uid, 'speaking', 'dialog', r['score'], nx.cefr(p), p['id'], commit=False)
        nx._evidence(c, uid, 'speak:' + p['id'], 'ai:' + rid, 'dialog', 'sp:dialog:' + p['id'], 'sf:' + nx._material(p) + ':dialog',
                     'speak' if audio else 'write', 'speech' if audio else 'type', support=nx.ER.client_level(data))
        sk.mistakes_from_changes(c, uid, r['fixes'], '', 'speaking', p['id'], request_id=rid, kind='dialog', commit=False)

    options = {'wrap': turn.invoke} if turn else {}
    if end:
        options['on_complete'] = save_dialog
    result, status = _ai(c, uid, data, 'next-dialog', p['id'], 'speaking', _recording_spec(spec, audio), system, user, convert, audio, **options)
    if turn:
        turn.wait()  # the sentences' voices before the result, which is the last event
    if status == 200 and not hist and not (turn and turn.filled):
        c.execute('INSERT OR IGNORE INTO next_dialog_openers VALUES(?,?,?,?)', (opener_key, ai_lang.key(level), json.dumps(result['result'], ensure_ascii=False), time.time()))
        c.commit()
    if status == 200 and not end:
        reply = result['result'].get('reply')
        if result.get('replayed'):
            # A whole reply has a different cache key from its streamed sentences. Never bill a replay for it.
            if reply:
                clips = _Turn.cached_audio(reply, voice)
                if turn:
                    for i, clip in enumerate(clips):
                        turn.emit('sentence', {'i': i, 'text': clip['text']})
                        turn.emit('audio', {'i': i, 'url': clip['url']})
                else:
                    result = {**result, 'replay_audio': clips}
        elif not (turn and turn.sent):
            _say_soon(uid, reply, voice)
        if sc:
            result = {**result, 'result': {**result['result'], 'voice': voice}}
    return result, status


# ---------- 口语提速: a turn streamed to the page (2026-12-09) ----------

_ABBR = re.compile(r'(?:\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|Prof|vs|etc|approx)|\b[A-Za-z]\.[A-Za-z]|\b[A-Z])$')


def sentences(text, whole=False):
    """The reply's sentences that are complete so far: cut after . ? ! (and a closing quote) followed by a space, not after
    Mr. / e.g. / a.m. / an initial or an ellipsis; numbers (3.5) have no space after the point. whole: the reply is
    written to its end, so what is left is the last sentence."""
    out, start = [], 0
    for m in re.finditer(r'[.?!]+["\'\u2019\u201d)\]]*(?=\s)', text):
        mark = m.group().rstrip('"\'\u2019\u201d)]')
        if mark == '.' and _ABBR.search(text[start:m.start()]) or set(mark) == {'.'} and len(mark) > 1:
            continue
        piece = text[start:m.end()].strip()
        if re.search(r'[A-Za-z]', piece):
            out.append(piece); start = m.end()
    rest = text[start:].strip()
    if whole and re.search(r'[A-Za-z0-9]', rest):
        out.append(rest)
    return out


def field(raw, key):
    """(value so far, whether it is closed) of a top-level string the model is writing, e.g. "reply"; (None, False) before."""
    m = re.search(r'"' + key + r'"\s*:\s*"', raw)
    if not m:
        return None, False
    i = start = m.end()
    cut = None  # where the text written so far ends whole (before a half-written escape)
    while i < len(raw):
        if raw[i] == '\\':
            step = 6 if raw[i + 1:i + 2] == 'u' else 2
            if i + step > len(raw):
                cut = i
                break
            if step == 6 and re.fullmatch(r'[dD][89abAB][0-9a-fA-F]{2}', raw[i + 2:i + 6]) and i + 12 > len(raw):
                cut = i  # the first half of a pair (an emoji): wait for the second
                break
            i += step
            continue
        if raw[i] == '"':
            return _decode(raw[start:i]), True
        i += 1
    return _decode(raw[start:cut if cut is not None else len(raw)]), False


def _decode(seg):
    """A JSON string's inside as text; a pair of \\u escapes (an emoji) is one character, a lone half is dropped."""
    try:
        text = json.loads('"' + seg + '"')
    except ValueError:
        text = re.sub(r'\\(?:u[0-9a-fA-F]{0,4}|.)?', '', seg)
    return text.encode('utf-16', 'surrogatepass').decode('utf-16', 'ignore')


class _Turn:
    """One 情景对话 turn streamed to the page. raw() sees the model's answer as it grows (ai_stream.watch): the heard
    sentence goes out once whole, each reply sentence once whole, with its voice started at once (tts_service.start,
    the same file and address /api/next/tts gives; an audio event when made). Once a sentence was sent, the reply is
    that one: a later try (run_job's shape retry, request_model's other service) only fills heard / correction / hint,
    and when none does, fill() gives them empty, as an answer without them has."""
    WAIT = 4  # seconds the result waits for the sentences' voices still being made (the page asks /api/next/tts past that)

    def __init__(self, uid, voice, audio, fill):
        import ai_stream
        self.send = getattr(ai_stream.LOCAL, 'callback', None)  # the transport's write, kept for the voice threads
        self.uid, self.voice, self.audio, self.fill = uid, voice, audio, fill
        self.sent, self.threads, self.prev, self.heard = [], [], '', ''
        self.locked = self.heard_sent = self.filled = self.broke = False
        self.tries = 0

    def emit(self, name, data):
        if self.send:
            self.send({'event': name, 'data': data})

    def reply(self):
        return ' '.join(self.sent)

    def raw(self, raw):
        if not isinstance(raw, str):
            return
        if not raw.startswith(self.prev):  # another try began (the service changed, or asked again)
            self.locked = self.locked or bool(self.sent)
        self.prev = raw
        heard, closed = field(raw, 'heard')
        if self.audio and closed and heard.strip():
            self.heard = ' '.join(heard.split())[:500]
            if not self.heard_sent:
                self.heard_sent = True; self.emit('heard', {'text': self.heard})
        if self.locked:
            return
        reply, closed = field(raw, 'reply')
        if reply is None:
            return
        for i, s in enumerate(sentences(reply, closed)):
            if i >= len(self.sent):
                self.sent.append(s)
                self.emit('sentence', {'i': i, 'text': s})
                self.say(i, s)
        if closed and self.sent:
            self.locked = True  # the reply is written: nothing more to say

    @staticmethod
    def cached_audio(reply, voice):
        """Return a complete set of cached clips, never start synthesis on replay."""
        ts = __import__('tts_service')
        if not ts.enabled() or voice not in ts.VOICES:
            return []
        pieces = sentences(reply, whole=True)
        names = [ts.name_of(text, voice) for text in pieces]
        try:
            if not all(ts.file(voice, name) for name in names):
                return []
        except OSError:
            return []
        return [{'text': text, 'url': ts.url(voice, name)} for text, name in zip(pieces, names)]

    def say(self, i, text):
        ts = __import__('tts_service')
        try:
            if not ts.enabled() or self.voice not in ts.VOICES:
                return
            name = ts.name_of(text, self.voice)
            if ts.file(self.voice, name):
                self.emit('audio', {'i': i, 'url': ts.url(self.voice, name)}); return
            t = ts.start(self.uid, text, self.voice, done=lambda u, i=i: self.emit('audio', {'i': i, 'url': u}))
            if t:
                self.threads.append(t)
        except Exception:  # the page asks /api/next/tts itself
            pass

    def _whole(self):
        return json.dumps({'heard': self.heard, 'reply': self.reply()}, ensure_ascii=False), 'stop'

    def invoke(self, inner):
        def call():
            import ai_stream
            from lab_service import parse
            self.tries += 1
            try:
                with ai_stream.watch(self.raw):
                    reply, reason = inner()
            except Exception:
                if not self.sent:
                    raise
                self.locked = self.broke = True
                return self._whole()  # the service broke after the reply began: the reply said stands, the rest filled
            self.raw(reply)  # an answer that was not streamed: its sentences now
            self.locked = self.locked or bool(self.sent)
            self.prev = ''
            if self.sent and self.tries >= 3:
                try:
                    parse(reply)
                    if reason not in ('length', 'max_tokens', 'content_filter'):
                        return reply, reason
                except ValueError:
                    pass
                return self._whole()
            return reply, reason
        return call

    def convert(self, convert):
        from lab_service import Shape
        def call(raw):
            if self.broke:  # no new try for what the service did not write: the reply said, the rest as empty
                self.filled = True
                return self.fill(self.heard, self.reply())
            if self.sent and isinstance(raw, dict):
                raw = {**raw, 'reply': self.reply()}
            try:
                return convert(raw)
            except ValueError as exc:
                if self.sent and (self.tries >= 3 or not isinstance(exc, Shape)):
                    self.filled = True
                    return self.fill(self.heard, self.reply())
                raise
        return call

    def wait(self):
        __import__('ai_stream').release()  # the model is done: the learner's next AI request need not queue behind the voices
        end = time.monotonic() + self.WAIT
        for t in self.threads:
            t.join(max(0, end - time.monotonic()))


def _say_soon(uid, text, voice):
    """声音接力: the server voice starts making the AI's line now, while the reply travels to the page, so the page's own
    request for it (/api/next/tts) finds it made or joins the making (tts_service locks per sentence). Saves a round trip."""
    if uid and text:
        __import__('tts_service').start(uid, text, voice)


# ---------- essay ----------

def essay(c, uid, data):
    p, level = _material(c, uid, data)
    if not p:
        return {'error': '材料不存在'}, 404
    text = data.get('text')
    if not isinstance(text, str) or not 40 <= len(nx.WORD.findall(text)) <= 450:
        return {'error': '短文需要 40–450 个英文词'}, 400
    text = text.strip()
    valid = set(nx.nodes_meta(c))
    goal = (nx.profile(c, uid) or {}).get('goal')
    task = p.get('writing') or f"围绕「{p['title']}」写一段你自己的看法或经历"
    system = ('你是英语写作老师，按 CEFR 能力描述批改一篇短文。'
              '四个维度各打 1–5 分：内容切题（content）、结构衔接（organization）、语言准确（accuracy）、词汇句式丰富（range）。'
              '指出最重要的修改（最多 6 条），把两句改得更好，再写一段同主题的示范段落（不超过 120 词）。不要编造学习者没写的内容。只输出 JSON。'
              '\n可用语法节点：' + nx._node_list(c) +
              '\n\n输出 JSON：{"scores":{"content":1-5,"organization":1-5,"accuracy":1-5,"range":1-5},"level":"A2|B1|B2|C1（这篇体现的水平）",'
              '"comment":"两三句' + ai_lang.word() + '总评，先说优点","paragraphs":[{"para":1,"note":"这一段的' + ai_lang.word() + '点评"}],"fixes":[' + fix() + '],'
              '"better":[{"from":"原句","to":"更好的写法","why":"' + ai_lang.word() + '"}],"model":"示范段落（英文）"}'
              '\n\n' + ai_lang.note(level, LEVEL_NOTE.get(level, '')) +
              ('学习者在备考，评语可以联系考试写作的评分要求，但不要给出任何官方分数。' if goal == 'exam' else '') + ai_lang.tail())
    user = '写作任务：' + task + '\n\n学习者的短文：\n' + text

    def convert(raw):
        s = raw.get('scores') if isinstance(raw, dict) else None
        if not isinstance(s, dict):
            raise Shape('scores_missing')
        scores = {k: int(round(mnum(s.get(k), 1, 5, default=1))) for k in ('content', 'organization', 'accuracy', 'range')}
        return {'scores': scores, 'level': raw.get('level') if raw.get('level') in sk.LEVELS else None, 'comment': _clean(raw.get('comment'), 1, 500, 'comment_empty'),
                'paragraphs': [{'para': int(mnum(x.get('para'), 1, 99, default=i + 1)), 'note': _clean(x.get('note'), 1, 300)} for i, x in enumerate((raw.get('paragraphs') or [])[:6])
                               if isinstance(x, dict) and x.get('note')],
                'fixes': _fixes(raw.get('fixes'), valid), 'better': _fixes(raw.get('better'), valid)[:2], 'model': _clean(raw.get('model') or '', 0, 1200)}

    def save_records(r, rid):
        sk.log(c, uid, 'writing', 'essay', essay_score(r), r['level'] or nx.cefr(p), p['id'], commit=False)
        __import__('progress_service').note_evidence(c, uid, text, r['fixes'], 'essay', rid, data.get('assisted'), source=p.get('body', ''))
        __import__('history_service').keep_answer(c, uid, rid, text)  # 练习记录 「你写的」
        sk.mistakes_from_changes(c, uid, r['fixes'], text[:600], 'writing', p['id'], limit=4, request_id=rid, kind='essay', assisted=data.get('assisted'), commit=False)

    result, status = _ai(c, uid, data, 'next-essay', p['id'], 'writing', {'pack': p['id'], 'text': text}, system, user, convert, on_complete=save_records)
    if status == 200:
        r = result['result']
        r['score'] = essay_score(r)
    return result, status


# ---------- translation ----------

def _translation_material(c, uid, data):
    """Read the same version that supplied the sentence index, never a client-supplied sentence."""
    p, level = _material(c, uid, data)
    if not p or 'variant_level' not in data:
        return p, level
    if data['variant_level'] != level or level == nx.cefr(p):
        return None, None
    row = c.execute('SELECT body FROM next_variants WHERE pack=? AND level=?', (p['id'], level)).fetchone()
    if not row:
        return None, None
    return {**p, 'body': row['body'], 'cefr': level}, level


def _sentence(p, i):
    sents = nx.sentences(p['body'])
    if type(i) is not int or not 0 <= i < len(sents):
        return None
    return re.sub(r'^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+', '', sents[i])


def translate_source(c, uid, data):
    """The Chinese of one sentence, for Chinese → English practice. One AI call per sentence, cached for everyone."""
    p, level = _translation_material(c, uid, data)
    if not p:
        return {'error': '材料不存在'}, 404
    refused = __import__('privacy_service').own_text_refused(c, uid, nx._pack_row(c, uid, p['id']))  # their own article
    if refused:
        return refused
    en = _sentence(p, data.get('i'))
    if not en or len(nx.WORD.findall(en)) < 5:
        return {'error': '这一句太短，换一句吧'}, 400
    row = c.execute('SELECT zh FROM next_translations WHERE pack=? AND sentence=?', (p['id'], en)).fetchone()
    if row:
        return {'zh': row['zh'], 'cached': True}, 200
    system = '你是专业翻译。把英文句子译成自然、地道、忠实的中文，不加解释。只输出 JSON。'
    user = '英文：' + en + '\n\n输出 JSON：{"zh":"中文译文"}'
    result, status = _ai(c, uid, data, 'next-transsrc', p['id'], 'translation', {'pack': p['id'], 'sentence': en}, system, user,
                         lambda raw: {'zh': _clean((raw or {}).get('zh'), 1, 600)})
    if status == 200:
        c.execute('INSERT OR IGNORE INTO next_translations VALUES(?,?,?,?)', (p['id'], en, result['result']['zh'], time.time()))
        c.commit()
        return {'zh': result['result']['zh'], 'cached': False, 'remaining': result.get('remaining')}, 200
    return result, status


def translate(c, uid, data):
    p, level = _translation_material(c, uid, data)
    if not p:
        return {'error': '材料不存在'}, 404
    en = _sentence(p, data.get('i'))
    direction = data.get('direction')
    text = data.get('text')
    if not en or direction not in ('zh2en', 'en2zh') or not isinstance(text, str) or not 2 <= len(text.strip()) <= 800:
        return {'error': '翻译内容不完整'}, 400
    text = text.strip()
    valid = set(nx.nodes_meta(c))
    if direction == 'zh2en':
        zh = (c.execute('SELECT zh FROM next_translations WHERE pack=? AND sentence=?', (p['id'], en)).fetchone() or {'zh': ''})['zh']
        if not zh:
            return {'error': '先取中文原句'}, 400
        task = f'中文原句：{zh}\n参考英文（原文）：{en}\n学习者的英文译文：{text}'
    else:
        task = f'英文原句：{en}\n学习者的中文译文：{text}'
    system = ('你是翻译老师。评价学习者的译文：意思是否准确完整、表达是否自然。参考译文只是一种说法，'
              '意思对、表达自然的不同译法也算对。只输出 JSON。'
              '\n可用语法节点：' + nx._node_list(c) +
              '\n\n输出 JSON：{"score":0.0到1.0,"accuracy":"' + ai_lang.word() + '：意思准确吗，漏译或误译了什么",'
              '"fluency":"' + ai_lang.word() + '：表达是否自然","fixes":[' + fix() + '],"reference":"一个自然的译法（和学习者的译文同一种语言）"}'
              '\n\n' + ai_lang.note(level, LEVEL_NOTE.get(level, '')) + ai_lang.tail())
    user = task + ('\n\nreference 写一个自然的英文译法。' if direction == 'zh2en' else '\n\nreference 写一个自然的中文译法。')

    def convert(raw):
        if not isinstance(raw, dict):
            raise Shape('json_shape')
        return {'score': mnum(raw.get('score'), 0.0, 1.0, 'score_nan'), 'accuracy': _clean(raw.get('accuracy') or '', 0, 400),
                'fluency': _clean(raw.get('fluency') or '', 0, 400), 'fixes': _fixes(raw.get('fixes'), valid) if direction == 'zh2en' else [],
                'reference': _clean(raw.get('reference') or '', 0, 800), 'original': en}

    def save_records(r, rid):
        sk.log(c, uid, 'translation', 'translate', r['score'], nx.cefr(p), p['id'], commit=False)
        __import__('progress_service').note_evidence(c, uid, text, r['fixes'], 'translate', rid, data.get('assisted'), source=p.get('body', ''))
        __import__('history_service').keep_answer(c, uid, rid, text)  # 练习记录 「你写的」: the learner's translation
        sk.mistakes_from_changes(c, uid, r['fixes'], text, 'translation', p['id'], limit=2, request_id=rid, kind='translate', assisted=data.get('assisted'), commit=False)

    result, status = _ai(c, uid, data, 'next-translate', p['id'], 'translation', {'pack': p['id'], 'sentence': en, 'direction': direction, 'text': text},
                         system, user, convert, on_complete=save_records)
    return result, status


# ---------- pronunciation ----------

# Who may judge one word well enough to file a mistake: Gemini (the main service) for now; a dedicated pronunciation
# scorer joins when 语流 12 connects one. A verdict from another model (Qwen-Omni, since the owner moved 跟读 and 发音 off
# Gemini on 2026-11-25: 「延迟太高了」) is a reference only: counted as practice, never a mistake, said to be maybe wrong.
SAY_TRUSTED = ('main', 'asr')


def say_counts():
    """FLOW_SAY_COUNTS=on: Qwen-Omni's written-down word (service 'word') counts like a trusted verdict, two misses in a row
    make the card. Off by default (2026-11-25, the owner: 「先只作参考」): shown, never a mistake, while a week of anonymous
    verdicts (say_judgements) is spot-checked with the team's own recordings."""
    return os.getenv('FLOW_SAY_COUNTS', '').strip().lower() in ('on', '1', 'yes', 'true')


def say_trusted():
    return SAY_TRUSTED + (('word',) if say_counts() else ())


def say_judge():
    """How 发音 hears one word, before say_verdict decides: 'omni' = Qwen-Omni writes down the word it hears, told nothing
    (chat_service.hear_word; the default once the main model is off, 2026-11-25 the owner: 「不用 qwen3-asr，先用 Omni」);
    'asr' = FLOW_SAY_JUDGE=asr, 百炼's speech recognition told the word and its pair word (qwen3-asr: no filing, not for
    learners); '' = the old prompt, its verdict on Omni a reference only (FLOW_SAY_JUDGE=model, or the main model on)."""
    import chat_service
    v = os.getenv('FLOW_SAY_JUDGE', '').strip().lower()
    if v == 'asr':
        return 'asr' if chat_service.asr_model() else ''
    if v == 'model':
        return ''
    if v == 'omni' or not chat_service.main_on():
        return 'omni' if chat_service.word_model() else ''
    return ''


def say_by_asr():
    return say_judge() == 'asr'


FULL_VOWELS = set('aeiouyæɑɒɔɛɪʊʌɜɚɝ')  # every vowel but the weak ə


def sounds_of(word):
    """How the dictionary says exactly this word (no base form: "rights" is not looked up as "right"), ready to compare:
    stress marks, notes like "(for v.)", optional sounds like "(ə)" and spaces dropped, ɛ written e. Length marks stay:
    the dictionary writes a few short vowels the old way ([bin] for bin, [nil] for nil), and without the marks bean and
    bin, kneel and nil would sound alike. Weak forms ([ðə] for there) and fragments ([en-]) are left out when the word
    also has a full form."""
    ph = (nx.dictionary().get(word) or {}).get('phonetic') or ''
    ph = re.sub(r'\([^)]*\)|\b(?:strong|weak) form\b', '', ph)
    forms = set()
    for v in re.split(r'[;；,，/]', ph):
        v = re.sub(r"[ˈˌ'\s\[\]]", '', v.replace('ɛ', 'e').replace('ɡ', 'g'))
        if v and '-' not in v:
            forms.add(v)
    return {v for v in forms if set(v) & FULL_VOWELS} or forms


def same_sound(a, b):
    """Two different words the dictionary says alike (their / there, right / write, too / two)."""
    return a != b and bool(sounds_of(a) & sounds_of(b))


def say_verdict(target, partner, heard):
    """What the recogniser wrote down -> the answer say() reads. The target counts only as a whole word (hat is not
    in "that"). Wrong when it heard the pair word and not the target, or, for a word without a pair, another real word
    (it heard as "sit"); nothing heard is a reference. A third word next to a pair (语流 B3, 2026-11-25) is right only
    when it sounds nearer the target (thing for think); nearer the pair word, or unclear, it is wrong but a reference.
    One word alone is often written as another that sounds the same (their as there, 语流 09): a word the dictionary
    says like the target is right, one it says like the pair word is the pair word."""
    import difflib, sounds
    t, p = target.lower().strip(), (partner or '').lower().strip()
    words = re.findall(r"[a-z']+", (heard or '').lower())
    said = ' '.join(words)
    one = words[0] if len(words) == 1 else ''
    tip = sounds.tip_of(t)
    if not words:
        return {'heard': '', 'ok': True, 'note': '这次没听清读的是什么，可以再读一遍', 'tip': '', 'unclear': True, 'reason': 'unclear'}
    hit = re.search(r"(?<![a-z'])" + re.escape(t) + r"(?![a-z'])", said)
    if p and p in words and not hit:
        return {'heard': said, 'ok': False, 'note': f'听起来像 {p}，不像 {t}', 'tip': tip, 'reason': 'pair'}
    if hit:
        return {'heard': said, 'ok': True, 'note': f'听起来是 {t}', 'tip': '', 'reason': 'target'}
    if one and same_sound(t, one):
        return {'heard': said, 'ok': True, 'note': f'听起来是 {t}（和 {one} 同音）', 'tip': '', 'reason': 'same'}
    if p and one and same_sound(p, one):  # the pair word, written as one that sounds like it (right as write)
        return {'heard': said, 'ok': False, 'note': f'听起来像 {p}（和 {one} 同音），不像 {t}', 'tip': tip, 'reason': 'pair_same'}
    if p:  # neither the target nor its pair (语流 B3, 2026-11-25: zinc heard for think must not read as right)
        w, side, how = _third(words, t, p)
        if side == 'target' and how != 'tie' and _spelling(w, t) >= 0.6:
            return {'heard': said, 'ok': True, 'note': f'听起来像 {said}，接近 {t}', 'tip': '', 'reason': 'third_ok'}
        if side == 'pair' and _near(w, p):  # a reference only: never one of the two misses
            note = f'听起来像 {said}，更接近 {p}，不像 {t}' if how == 'sound' else f'听起来像 {said}，不像 {t}'
            return {'heard': said, 'ok': False, 'note': note, 'tip': tip, 'reason': 'third_near_pair', 'reference': True}
        return {'heard': said, 'ok': False, 'note': f'没听出 {t}，听着像 {said}，可以再读一遍', 'tip': '', 'reason': 'third_unclear', 'reference': True}
    other = len(words) == 1 and words[0] != t and nx.lookup(words[0])
    if not other and difflib.SequenceMatcher(None, t, words[0]).ratio() >= 0.6:  # a spelling slip of the recogniser
        return {'heard': said, 'ok': True, 'note': f'听起来接近 {t}', 'tip': '', 'reason': 'near'}
    return {'heard': said, 'ok': False, 'note': f'听起来像 {said}', 'tip': tip, 'reason': 'other'}


def _spelling(a, b):
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def _edits(a, b):
    """Levenshtein distance between two pronunciations as the dictionary writes them (one sound mark, one step)."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


SOUND = re.compile(r'tʃ|dʒ|eɪ|aɪ|ɔɪ|aʊ|əʊ|oʊ|ɪə|eə|ʊə|[^ː]ː?')  # one sound each: affricates, diphthongs, long vowels


def _sounds(form):
    return SOUND.findall(form)


def _sound_edits(a, b):
    """Fewest sound changes between two words' dictionary pronunciations, sound by sound (ʃeɪp is three sounds, one
    from ʃɪp and one from ʃiːp), or None when either has none."""
    sa, sb = sounds_of(a), sounds_of(b)
    return min(_edits(_sounds(x), _sounds(y)) for x in sa for y in sb) if sa and sb else None


def _closer(w, t, p):
    """Which of target t and pair word p a third word w is closer to: ('target' | 'pair' | '', how it was told:
    'sound' or 'spelling'). The pronunciations first; the spelling only when they tie or the dictionary has none."""
    dt, dp = _sound_edits(w, t), _sound_edits(w, p)
    if dt is not None and dp is not None and dt != dp:
        return ('target' if dt < dp else 'pair'), 'sound'
    a, b = _spelling(w, t), _spelling(w, p)
    return ('' if a == b else 'target' if a > b else 'pair'), ('tie' if dt is not None and dp is not None else 'spelling')


def _near(w, x):
    """w is near x: one sound apart (two for a long word), or spelt much alike; banana is near neither think nor sink."""
    d = _sound_edits(w, x)
    if d is not None and d <= max(1, min(len(_sounds(f)) for f in sounds_of(x)) // 3):
        return True
    return _spelling(w, x) >= 0.6


def _third(words, t, p):
    """The heard word nearest either of the two (one word, or the likeliest of several), the side it leans to and how
    that was told (a tie in the pronunciations never makes it right: shape is one sound from both ship and sheep)."""
    w = max(words, key=lambda x: max(_spelling(x, t), _spelling(x, p)))
    side, how = _closer(w, t, p)
    return w, side, how


def say(c, uid, data):
    """One word or short phrase read aloud: did the target sound come through?"""
    import sounds
    from lab_service import audio_enabled
    from audio_validation import validate_audio
    if not audio_enabled():
        return {'error': 'AI 听录音暂未开启，可以先用「对比回放」自己听'}, 503
    target = data.get('text') if isinstance(data.get('text'), str) else ''
    focus, partner = sounds.focus_of(target), sounds.partner_of(target)
    if not focus and not (nx.WORD.fullmatch(target) and nx.lookup(target)):
        return {'error': '只能练发音入门里的词，或词典里的单词'}, 400
    raw_audio = validate_audio(data.get('audio'))
    started = {}  # the local score (the 内测版): started with the judge's call, after run_job's checks, once
    system = ('你是英语语音老师，正在听中国学习者读一个英文词。先写出你实际听到的发音像哪个词；再判断目标音发得对不对。'
              '标准是"母语者能不能听成目标词"，不是完美口音：口音、音色、录音质量都不算错；'
              '只有目标音明显读成了别的音（比如读成了对比词）才判为 false，拿不准时判 true。不要打分。只输出 JSON。' + ai_lang.tail())
    user = (f'目标词：{target}' + (f'\n要练的音：{focus}' if focus else '') + (f'\n最容易读成：{partner}（要分清的对比词）' if partner else '') +
            '\n\n输出 JSON：{"heard":"听起来像哪个英文词","ok":true或false,"note":"' + ai_lang.word() + '：哪里对、哪里不对","tip":"' + ai_lang.word() + '：舌位、口型或气流怎么调整"}')

    def convert(raw):
        if not isinstance(raw, dict):
            raise Shape('json_shape')
        by = getattr(ai_routes.CTX, 'last_service', None)  # the call whose answer this is (same thread, just recorded)
        out = {'heard': _clean(raw.get('heard') or '', 0, 80), 'ok': mbool(raw.get('ok'), 'ok_missing'), 'note': _clean(raw.get('note') or '', 0, 300),
               'tip': _clean(raw.get('tip') or '', 0, 300), 'tentative': (by is not None and by not in say_trusted()) or raw.get('unclear') is True or raw.get('reference') is True,
               'reason': raw.get('reason') if raw.get('reason') in SAY_REASONS else '',
               'text': target}  # kept with the result: 练习记录 shows which word (the word practised, not the learner's)
        loc = nx.local_summary(started['get']()) if started.get('get') else None
        if loc:  # the local model's view of the word, kept; when it and the AI disagree the verdict is not a sure one
            out['local'] = loc
            out['ai_sure'] = not out['tentative']  # for say_judgements: the AI judge's own certainty, not ours
            if out['ok'] != (not loc['bad']):
                out['tentative'] = True
        return out

    import hashlib, ai_routes
    ai_routes.CTX.last_service = None
    spec = {'text': target, 'audio_sha256': hashlib.sha256(raw_audio).hexdigest()}
    judge = say_judge()

    def save_verdict(r, rid):
        key = 'say:' + target.lower()[:60]
        # Judging one short word from a phone recording is not reliable enough to file a mistake on one verdict:
        # a miss asks for another try; a second miss in a row on the same word (within a week) makes the card.
        last = c.execute("SELECT score FROM next_skill_events WHERE user_id=? AND kind='say' AND pack=? AND created>? ORDER BY id DESC LIMIT 1",
                         (uid, key, time.time() - 7 * 86400)).fetchone()
        # a reference verdict counts as practice (today's 发音 step) at a neutral 0.5: never one of the two misses, no pull on 能力
        sk.log(c, uid, 'pronunciation', 'say', 0.5 if r.get('tentative') else 1.0 if r['ok'] else 0.0, pack=key, commit=False)
        # the word is on the screen while it is said: level 2
        __import__('next_service')._evidence(c, uid, key, 'ai:' + rid, 'say', 'sp:' + key, 'sf:' + key, 'speak', 'speech', support=2)
        r['confirmed'] = not r.get('tentative') and not r['ok'] and last is not None and last['score'] == 0
        if r['confirmed']:
            # ai_note: the model wrote the tip (the local judge's comes from the fixed sound tips)
            sk.add_mistake(c, uid, 'sound', target, 'sound:' + target.lower(), r['tip'] or r['note'], '', 'pronunciation',
                           extra={'focus': focus, **({} if judge else {'ai_note': 1})}, commit=False)
        if judge and r.get('reason'):
            log_say(c, target, partner, judge, r['reason'], r['ok'], r.get('ai_sure', not r.get('tentative')))

    if judge:
        import chat_service
        from lab_service import run_job

        def invoke():
            if 'get' not in started:
                started['get'] = nx.local_pron(raw_audio, target)
            if judge == 'asr':
                heard = chat_service.transcribe(data.get('audio'), [target, partner])
            else:
                heard = chat_service.hear_word(data.get('audio'))
            return json.dumps(say_verdict(target, partner, heard), ensure_ascii=False), 'stop'
        result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-say', 'sounds', 'speaking', spec, invoke, convert, mark_replay=True, on_complete=save_verdict)
    else:
        result, status = _ai(c, uid, data, 'next-say', 'sounds', 'speaking', spec, system, user, convert, data.get('audio'), on_complete=save_verdict)
    return result, status


# ---------- routing ----------

AI_PATHS = ('/api/next/retell', '/api/next/dialog', '/api/next/essay', '/api/next/translate/source', '/api/next/translate', '/api/next/say')


SAY_REASONS = ('unclear', 'target', 'pair', 'same', 'pair_same', 'third_ok', 'third_near_pair', 'third_unclear', 'near', 'other')  # say_verdict's ways to decide
SAY_KEEP_DAYS = 14


def log_say(c, word, partner, judge, reason, ok, counted):
    """One 发音 verdict for the spot-check (2026-11-25, the owner: 「先只作参考」, a week of verdicts before deciding whether
    they count): the practice word and its pair word, the judge, say_verdict's reason code, the verdict, whether it
    counted. No account, no recording, nothing the learner said, and only the day (Beijing time), not the moment: a
    moment and a word could be matched to a learner's own practice record. Older than SAY_KEEP_DAYS days: deleted on
    every write and read here, and once a day by prune_say (ai_routes.tick), so they go even when nobody practises."""
    c.execute('INSERT INTO say_judgements(day, word, partner, judge, reason, ok, counted) VALUES(?,?,?,?,?,?,?)',
              (_say_day(), word.lower()[:60], (partner or '').lower()[:60], judge, reason, int(bool(ok)), int(bool(counted))))
    prune_say(c, commit=False)


def _say_day(days_ago=0, now=None):
    import datetime
    t = datetime.datetime.fromtimestamp((now or time.time()) - days_ago * 86400, datetime.timezone(datetime.timedelta(hours=8)))
    return t.strftime('%Y-%m-%d')


def prune_say(c, now=None, commit=True):
    """Verdict rows older than SAY_KEEP_DAYS days go (the privacy chapter: 保留 14 天)."""
    try:
        c.execute('DELETE FROM say_judgements WHERE day<?', (_say_day(SAY_KEEP_DAYS, now),))
        if commit:
            c.commit()
    except Exception:  # noqa: BLE001 - a database without the table yet
        pass


def say_summary(c, days=7):
    """The spot-check's starting point: verdicts per judge and reason code, and the words most often judged wrong (to
    read again with the team's own recordings, never the learners')."""
    prune_say(c)
    since = _say_day(days - 1)
    by = [dict(judge=j, reason=r, ok=bool(o), n=n) for j, r, o, n in c.execute(
        'SELECT judge, reason, ok, COUNT(*) FROM say_judgements WHERE day>=? GROUP BY judge, reason, ok ORDER BY 4 DESC', (since,))]
    wrong = [dict(word=w, partner=p, n=n) for w, p, n in c.execute(
        'SELECT word, partner, COUNT(*) FROM say_judgements WHERE day>=? AND ok=0 GROUP BY word, partner ORDER BY 3 DESC LIMIT 30', (since,))]
    return {'days': days, 'by_reason': by, 'wrong_words': wrong}


def schema(c):
    c.execute('CREATE TABLE IF NOT EXISTS say_judgements(id INTEGER PRIMARY KEY, day TEXT NOT NULL, word TEXT NOT NULL, '
              "partner TEXT NOT NULL DEFAULT '', judge TEXT NOT NULL, reason TEXT NOT NULL, ok INTEGER NOT NULL, counted INTEGER NOT NULL)")
    c.execute('CREATE INDEX IF NOT EXISTS say_judgements_day ON say_judgements(day)')
    c.execute('CREATE TABLE IF NOT EXISTS next_translations(pack TEXT NOT NULL, sentence TEXT NOT NULL, zh TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(pack, sentence))')
    c.execute('CREATE TABLE IF NOT EXISTS next_dialog_openers(pack TEXT NOT NULL, level TEXT NOT NULL, result TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(pack, level))')
    c.commit()


def post(c, uid, path, data):
    routes = {'/api/next/retell': retell, '/api/next/dialog': dialog, '/api/next/essay': essay,
              '/api/next/translate/source': translate_source, '/api/next/translate': translate, '/api/next/say': say}
    fn = routes.get(path)
    return fn(c, uid, data) if fn else None
