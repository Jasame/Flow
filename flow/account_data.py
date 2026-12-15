"""我的数据: what Flow keeps for an account is the learner's, to take away or to delete.

- 导出单词本: the word book (words, expressions, mistakes) as a table for Excel, WPS or Numbers (CSV in UTF-8 with a
  BOM, so Excel reads the Chinese), or as a file Anki imports (tab-separated; its header lines tell Anki how).
- 下载全部学习记录: every row the account has, table by table, as JSON. Password hashes, sessions, sign-in codes and
  reset links are left out.
- 注销账号: with the password once more (wrong ones count toward the same 15-minute pause as signing in), every row
  that belongs to the account is deleted. The rows are found from the database itself, so a table added later is
  not missed: every table with a user_id column, and every row that refers to those rows or to the account (as ON
  DELETE CASCADE would: owned imports, their bookmarks, word-graph nodes and edges ...); the tables that name the
  account in a column of another name, without a foreign key (ACCOUNT_COLUMNS). Then the screenshots it sent with
  问题反馈. Nothing is kept: signing up again with the same name or email starts from nothing.
  tests/test_account_tables.py lists every column of every table that looks like an account (by name, or a foreign
  key to users) and fails until a new one is covered here or said not to be one (NOT_ACCOUNT).
- Rows left from accounts deleted before a table was covered (tts_usage until 2026-11-26):

    python3 account_data.py orphans            # how many rows in each table name an account that no longer exists
    python3 account_data.py orphans --apply    # delete them (the 正式版's database: A1, with the owner's OK)
"""
import csv, datetime, html, io, json, sqlite3, time
from urllib.parse import quote

CN = datetime.timezone(datetime.timedelta(hours=8))
# Tables that name the account in a column other than user_id and without a foreign key to users: deleted with the
# account and in 导出我的数据 like a user_id table. (who 0 and below are the site's own rows, never an account.)
WHO_TABLES = ('tts_usage', 'tts_import')  # AI 朗读's characters a day name the account `who` (0 the site, -1 overnight)
ACCOUNT_COLUMNS = {**{t: 'who' for t in WHO_TABLES},
                   # a learner's own 参考词条 (the classic site's reference_service: owner and actor the learner): the versions
                   # and the audit name the entry by text, not by a foreign key, so they did not go with it
                   'lexicon_versions': 'actor', 'lexicon_audit': 'actor'}
# Columns that look like an account but are not one, and why (tests/test_account_tables.py).
NOT_ACCOUNT = {
    ('meeting_visits', 'visitor'): 'a random id the page makes before anyone signs in, not an account',
    ('flow_admin_log', 'email'): "the staff member's own mail (the console's operator log)",
    ('email_codes', 'email'): 'a sign-in code for an address: deleted by email with the account (forget)',
    ('recovery_tokens', 'email'): 'a reset link for an address; the row has user_id and goes with the account',
    ('beta_invites', 'by'): 'the staff member who made the invite code',
    ('ai_quota', 'changed_by'): 'the staff member who set the AI quota (not exported, LEFT_OUT_COLUMNS)',
    ('ai_quota_log', 'changed_by'): 'the staff member who changed the AI quota (not exported, LEFT_OUT_COLUMNS)',
    ('announcements', 'by'): 'the staff member who wrote the 公告', ('classes', 'by'): 'the staff member who made the class',
    ('class_week', 'by'): "the teacher who picked the class's 本周练 (the class's record, not the teacher's learning)",
    ('teacher_links', 'by'): 'the staff member who made the 老师注册链接', ('material_hidden', 'by'): 'the staff member who hid the material',
    ('vocab_image_hidden', 'by'): 'the staff member who took a 单词插图 down for everyone (the console)',
    ('beta_test_accounts', 'by'): 'the staff member who made the 内测 test account (the account itself is user_id)',
    ('content_audit', 'actor'): 'the staff account that wrote a question (an admin-only route)',
    ('corpus_import_runs', 'actor'): 'who ran a corpus import (the operator)', ('corpus_reviews', 'actor'): 'who reviewed a material (the operator)',
}
LEFT_OUT_TABLES = {'sessions', 'recovery_tokens', 'email_codes', 'login_failures', 'users'}
LEFT_OUT_COLUMNS = {'password', 'token', 'csrf', 'digest', 'salt', 'changed_by', 'rater'}  # changed_by: the staff member who set an AI quota (B6); rater: who judged an attempt
# What the main tables are, for someone reading the file (the rest are from earlier versions of the site).
GUIDE = {
    'ai_usage_kind': 'AI 用量：每天各项 AI 功能用了几次', 'ai_quota': '你的 AI 额度（管理员调整过才有：每天次数、暂停、到期时间和原因）',
    'ai_quota_log': 'AI 额度的调整记录（什么时候、改成什么）', 'tts_usage': 'AI 朗读：每天合成了多少字',
    'tts_quota': 'AI 朗读：个人每日总量和导入额度设置',
    'tts_import': 'AI 朗读：每天为你导入的文章合成了多少字',
    'next_cards': '单词本：单词、表达和错题（含复习安排）；（内测版）从「这句话用英语怎么说」存下来的说法', 'next_corrections': 'AI 改错记录：哪一次练习里改了哪个语法点（看哪些问题反复出现）',
    'next_redo': '改错以后自己重写、重说的结果：第几处、是写还是说、改对没有（不存你写的字和录音）；跟着那次练习一起删，最长保留 180 天',
    'next_evidence': '周报「这周的一次进步」：后来你自己写对的句子（每个语法点最多两句，90 天后删）', 'next_reviews': '每一次复习：什么时候、记得怎么样；（内测版）存下来的说法每次作答也在这里，删掉那句以后只留时间，算学习天数用；参加插图对比时，还有背面有没有显示插图、这个词是不是先不显示插图的那一部分、翻面前你选的是认识、模糊还是不认识、这张卡用的是简洁还是详细',
    'next_lookup_sense_use': '查词时每天问了几次「这个词在这句里是什么意思」（只有次数，不记查了哪个词、哪一句；3 天后删）',
    'next_lookup_ai_use': '查词时每天用了几次「让 AI 解释」（只有次数，不记查了哪些词；3 天后删）',
    'item_exposures': '题目出给你、看过提示、看过答案的记录：题号（单词卡记的是哪个词，存下来的说法记的是哪一句）、提示级别、时间；180 天后删',
    'item_ledger': '每道题第一次出给你、第一次看答案、第一次作答的时间，用来判断对你是不是新题',
    'learning_events': '每次作答的结果和条件（看没看提示、是不是第一次、用时）',
    'task_outcomes': '二人练习、改错重做和（内测版）存的说法换场景练习有没有做到：题目、做到没有、用没用上那句说法、谁判的（规则、AI 或自己）、时间',
    'next_meets': '单词在练习之外又遇到的记录：哪张卡、在为你写的听力里听懂了还是没听懂、有没有因此改复习时间（不存句子，180 天后删）',
    'next_listen_texts': '为你写的每日听力稿：哪天、话题、正文和用到的到期词（清空随身听记录时一起删，180 天后删）',
    'next_heard': '随身听听过的内容：哪天、哪一节、哪个单词或哪篇材料、几遍、多少秒；第二天和一周后的回想小测，每个词答对还是答错（180 天后删）',
    'next_listen_texts': '随身听里为你写的听力稿：哪天、水平、话题、标题和正文、用到的单词（卡片编号、意思、出现几次）、检查结果、朗读声音，你标的「有问题」（180 天后删；朗读音频 7 天后删）',
    'next_focus_day': '今日计划每天按哪一项弱项排的（保留 30 天）',
    'next_progress': '学过的材料和步骤（听、读、理解、用出来）', 'next_profiles': '学习设置：水平、目标、每天几分钟、每周目标、我的考试和日期、朗读声音、主题色；内测版还有身份和年级（identity、grade，可以不填；grade_set 是选年级那天，用来每年自动升一级），以及选了雅思时的目标分（exam_target，选填，换考试时清掉）',
    'next_goals': '能力目标', 'next_assess': '水平测评', 'next_radar': '能力雷达的每次结果', 'next_skill_events': '各项练习的得分',
    'next_exam_results': '考试练习的成绩', 'next_exam_type_results': '题型专练每一组的成绩', 'next_easy_reads': '轻松读：读了什么、多快', 'next_word_practice': '单词练习的每一题',
    'next_node_notes': '语法点笔记', 'next_grammar_review': '语法复习', 'next_vocab_plans': '词书计划', 'next_reminders': '每天提醒',
    'feedback': '你发过的问题反馈（截图不在文件里）', 'lab_packs': '你导入的文章',
    'next_goal_weeks': '每周目标改过几次：每个目标从哪一周开始算', 'next_weeks_reached': '达成每周目标的是哪几周', 'next_weekly': '每周进度邮件：收不收、上次什么时候发的',
    'class_members': '加入过的班级：什么时候加入、什么时候退出（班级名在最上面的「班级」里）；内测版还有老师看到的称呼（alias），和「让老师看到我练没练」同意、关掉的时间（show_ok、show_off，不满 14 岁的家长同意时间 show_guardian）',
    'beta_invite_uses': '内测版注册时用的邀请码和使用时间（只在内测版）',
    'lexicon_versions': '你生成的参考词条以前的版本', 'lexicon_audit': '你生成的参考词条的修改记录',
    'lab_jobs': '每次用 AI 的结果：AI 的批改和反馈；口语练习时，还有 AI 听写出来的你说的话（录音本身不保存）；answer 一列是你在练习里写的原文，保留 180 天',
    'feedback_disputes': '你对某次 AI 批改说「不对」时写下的更正',
    'next_meaning_flags': '你对词典释义点的「这条不对」：哪个词、选的原因和留言、什么时候点的；处理完 180 天后删',
    'vocab_extras_flags': '你在单词卡上标为「这条不对」的 AI 常用搭配和近义、易混词，和你写的留言',
    'exp_assignments': '效果对比的分组：参加了哪次对比、在哪一组、分组时间。对比结束 90 天后删',
    'exp_optout': '你在设置里关掉了「参加效果对比」，和关掉的时间',
    'vocab_image_flags': '你在单词卡上标为「这张图不合适」的单词插图：哪个词、选的原因、你写的留言（语流和内测版都有）',
    'next_recite': '你在背的稿子：用在哪、要背到什么程度、哪天要用、每天练几分钟、提纲（稿子原文在你导入的文章里）',
    'next_recite_paras': '背稿时每一段走到了阶梯的哪一级、下次哪天复习',
    'next_recite_tries': '每一遍背稿的记录：练法、过没过、转写和诊断结果（保存 180 天；录音不保存）',
    'next_recite_daily': '背稿：每天脱稿诊断了几次（用来算每天的上限，7 天后删）',
}


def _day(t):
    return datetime.datetime.fromtimestamp(t, CN).strftime('%Y-%m-%d') if t else ''


def _ids(values, n=400):
    values = list(dict.fromkeys(v for v in values if v is not None))
    for i in range(0, len(values), n):
        yield values[i:i + n]


def _tables(c):
    return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]


def _columns(c, t):
    return [r[1] for r in c.execute(f'PRAGMA table_info("{t}")').fetchall()]


# ---------- the word book ----------

def _titles(c, uid, packs):
    out = {}
    for chunk in _ids(packs):
        q = f'SELECT id, content FROM lab_packs WHERE id IN ({",".join("?" * len(chunk))}) AND (owner IS NULL OR owner=?)'
        for r in c.execute(q, (*chunk, uid)).fetchall():
            try:
                out[r[0]] = str(json.loads(r[1]).get('title') or '')
            except (ValueError, AttributeError):
                pass
    return out


def _kind(r):
    if r['source'] == 'mistake':
        return '错题·' + {'fix': '改错', 'question': '理解题', 'sound': '发音'}.get(r['kind'], '其他')
    return '单词' if r['kind'] == 'word' else '表达'


def _state(card):
    if card['known']:
        return '标记认识'
    if card['mastered']:
        return '已掌握'
    return {'new': '还没学', 'learning': '学习中', 'relearning': '重新学', 'review': '复习中'}.get(card['state'], card['state'] or '')


AI_MARK = '（AI生成）'  # what an exported or copied line written by AI ends with


def _marked(text, upto):
    """text with the AI mark after the part AI wrote (all of it, or a text's gloss before the dictionary's senses)."""
    if not upto or not text:
        return text
    return text + AI_MARK if upto >= len(text) else text[:upto] + AI_MARK + text[upto:]


def _ai_packs(c, uid, packs):
    """The ones of these texts that Flow wrote (with AI: featured, 简版, 热点, 今日一读), not a learner's import."""
    out = set()
    for chunk in _ids(packs):
        q = f'SELECT id, content FROM lab_packs WHERE id IN ({",".join("?" * len(chunk))}) AND (owner IS NULL OR owner=?)'
        for r in c.execute(q, (*chunk, uid)).fetchall():
            try:
                if not json.loads(r[1]).get('imported'):
                    out.add(r[0])
            except (ValueError, AttributeError):
                pass
    return out


def word_book(c, uid):
    """The word book as the learner sees it (the meaning from the dictionary where the list shows it from there),
    oldest first, with the material each came from."""
    import vocab_service, next_service as nx
    rows = c.execute('SELECT * FROM next_cards WHERE user_id=? AND ' + vocab_service.ONE_A_LINE + ' ORDER BY created, id', (uid,)).fetchall()
    recall = {r['norm'].split(':', 2)[2]: r for r in c.execute("SELECT * FROM next_cards WHERE user_id=? AND kind='unit' AND norm LIKE 'u:recall:%'", (uid,))}
    titles, now, words = _titles(c, uid, [r['pack'] for r in rows]), time.time(), nx.dictionary()
    extras = _extras(c, uid, [r['norm'] for r in rows if r['kind'] == 'word'])
    ai_packs = _ai_packs(c, uid, [r['pack'] for r in rows if r['pack']])
    out = []
    for r in rows:
        card = vocab_service.card_out(r, now, c=c)
        entry = words.get(r['norm']) if r['kind'] == 'word' else None
        title = titles.get(r['pack'])
        both = [r] + ([recall[r['norm'].split(':', 2)[2]]] if r['kind'] == 'unit' and r['norm'].split(':', 2)[2] in recall else [])
        if r['kind'] == 'unit':  # 存下来的说法: 已掌握 only once it can be said; its state is that of 自己说 once that was asked
            card = vocab_service.card_out(both[-1], now, c=c) if both[-1]['state'] != 'new' and len(both) > 1 else {**card, 'mastered': False}
            due = min(x['due'] for x in both)  # asked on, mastered or not
        else:
            due = None if r['state'] == 'new' or card['mastered'] else r['due']
        out.append({'text': r['text'], 'meaning': card['meaning'] or '', 'phonetic': (entry or {}).get('phonetic') or '',
                    'context': r['context'] or '', 'kind': _kind(r),
                    'source': f'《{title}》' if title else {'book': '词书', 'import': '导入的词表', 'mistake': '错题', 'say': '这句话用英语怎么说'}.get(r['source'] or '', ''),
                    'added': _day(r['created']), 'due': '' if due is None else _day(due),
                    'reps': sum(x['reps'] or 0 for x in both), 'lapses': sum(x['lapses'] or 0 for x in both), 'state': _state(card),
                    'colloc': '；'.join(extras.get((r['norm'], 'colloc'), [])), 'near': '；'.join(extras.get((r['norm'], 'near'), [])),
                    # written by AI: a sentence from one of Flow's texts (a mistake's sentence is the learner's own), a meaning
                    # saved marked as AI's (查词's 「让 AI 解释」, a text's gloss, AI feedback) or, on an older card, a text's gloss
                    'context_ai': bool(r['context']) and r['pack'] in ai_packs and (r['source'] or '') != 'mistake',
                    'meaning_ai': vocab_service.meaning_ai(r, card['meaning'], c)})  # how many characters from the start AI wrote, 0 none
    return out


def _extras(c, uid, norms):
    """The words' AI 常用搭配和近义、易混词 as the cards show them (vocab_service.extras: checked, not taken down, not marked
    「这条不对」 by this learner): {(norm, 'colloc' | 'near'): ['make a decision 做决定', 'choice 选择（更口语）', ...]}."""
    import vocab_service
    out = {}
    if not vocab_service._has_extras(c):
        return out
    mine = {r[0] for r in c.execute('SELECT extra_id FROM vocab_extras_flags WHERE user_id=?', (uid,))}
    for chunk in _ids(norms):
        for i, norm, kind, en, zh, diff in c.execute(f"SELECT id, norm, kind, en, zh, diff FROM vocab_extras WHERE hidden=0 AND norm IN "
                                                     f"({','.join('?' * len(chunk))}) ORDER BY kind, pos", chunk):
            if i not in mine:
                out.setdefault((norm, kind), []).append(' '.join(x for x in (en, zh, f'（{diff}）' if diff else '') if x).replace(' （', '（'))
    return out


def _cell(v):
    # a cell that starts like a formula stays text in Excel (a leading ' is the spreadsheet's own text marker)
    v = str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@') else v


def cards_csv(c, uid):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\r\n')
    w.writerow(['英文', '中文意思', '音标', '原文例句', '类型', '来源', '加入日期', '下次复习', '复习次数', '忘记次数', '状态',
                '常用搭配（AI 生成，仅供参考）', '近义和易混词（AI 生成，仅供参考）'])
    for x in word_book(c, uid):
        x = {**x, 'meaning': _marked(x['meaning'], x['meaning_ai']), 'context': x['context'] + (AI_MARK if x['context_ai'] else '')}
        w.writerow([_cell(x[k]) for k in ('text', 'meaning', 'phonetic', 'context', 'kind', 'source', 'added', 'due', 'reps', 'lapses', 'state',
                                          'colloc', 'near')])
    return buf.getvalue().encode('utf-8-sig')


def cards_anki(c, uid):
    """Anki: 文件 → 导入, this file. The header lines set the separator and the columns (Anki 2.1.55 and later read
    them; earlier versions ask): 正面 is the English, 背面 the meaning, the phonetic and the sentence it came in."""
    clean = lambda s: html.escape(' '.join(str(s).split()))
    lines = ['#separator:tab', '#html:true', '#columns:正面\t背面\t标签', '#tags column:3']
    for x in word_book(c, uid):
        x = {**x, 'meaning': _marked(x['meaning'], x['meaning_ai']), 'context': x['context'] + (AI_MARK if x['context_ai'] else '')}
        back = [f'<b>{clean(x["meaning"])}</b>' if x['meaning'] else '', f'<span style="color:#888">{clean(x["phonetic"])}</span>' if x['phonetic'] else '',
                f'<i>{clean(x["context"])}</i>' if x['context'] else '', f'<small>{clean(x["source"])}</small>' if x['source'] else '',
                f'<small>常用搭配（AI 生成）：{clean(x["colloc"])}</small>' if x['colloc'] else '',
                f'<small>近义和易混词（AI 生成）：{clean(x["near"])}</small>' if x['near'] else '']
        tag = '语流 ' + x['kind'].replace('·', '_') + (' 语流_AI生成' if x['colloc'] or x['near'] or x['meaning_ai'] or x['context_ai'] else '')  # filtered in Anki at once
        lines.append('\t'.join([clean(x['text']), '<br>'.join(b for b in back if b), tag]))
    return ('\n'.join(lines) + '\n').encode('utf-8')


# ---------- every record ----------

def _value(v):
    if isinstance(v, str) and v[:1] in ('{', '[') and len(v) < 2_000_000:
        try:
            return json.loads(v)
        except ValueError:
            return v
    if isinstance(v, bytes):
        return None  # no binary columns are the learner's own words
    return v


def _ai_row(t, r, ai_entries=(), ai_cards=()):
    """Is this exported row AI's output (the full export marks it, the text itself left as it was)?
    ai_entries: the learner's reference entries AI wrote (lexicon origin 'reference-ai'; 'reference' is a word list's own).
    ai_cards: the cards whose meaning AI wrote (vocab_service.meaning_ai)."""
    if t == 'lab_jobs':  # each AI result: a correction, feedback, a transcript of what was said
        return bool(r.get('result'))
    if t == 'chat_turns':  # the tutor's replies
        return bool(r.get('reply'))
    if t == 'next_recite_tries':  # 背稿's diagnosis
        return bool(r.get('result'))
    if t == 'lexicon':
        return r.get('origin') == 'reference-ai'
    if t == 'lexicon_versions':
        return r.get('entry') in ai_entries
    if t == 'next_recite':  # 背稿's outline is AI's (the learner may change it after)
        return bool(r.get('outline'))
    if t == 'lab_packs':  # a text AI wrote for the learner (an import is the learner's own)
        return r.get('origin') == 'gemini'
    if t == 'next_cards':  # a correction AI made, a meaning from 查词's 「让 AI 解释」, a new question AI wrote for a mistake
        extra = r.get('extra') if isinstance(r.get('extra'), dict) else {}
        norm = str(r.get('norm') or '')
        return (r.get('kind') == 'fix' or bool(extra.get('ai_meaning')) or bool(extra.get('again')) or r.get('id') in ai_cards
                or (r.get('kind') == 'question' and norm.startswith(('q:', 'xq:'))))  # a comprehension question AI wrote
    return False


def records(c, u):
    uid = u['id']
    row = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    import privacy_service as pv
    tables = {}
    for t in _tables(c):
        if t in LEFT_OUT_TABLES:
            continue
        cols = _columns(c, t)
        key = ('user_id' if 'user_id' in cols else 'owner' if t in ('lab_packs', 'lexicon', 'kg_nodes') and 'owner' in cols
               else ACCOUNT_COLUMNS[t] if ACCOUNT_COLUMNS.get(t) in cols else None)
        if not key:
            continue
        keep = [x for x in cols if x not in LEFT_OUT_COLUMNS]
        rows = c.execute(f'SELECT {",".join(chr(34) + x + chr(34) for x in keep)} FROM "{t}" WHERE "{key}"=?', (uid,)).fetchall()
        if rows:
            tables[t] = [{k: _value(r[i]) for i, k in enumerate(keep)} for r in rows]
    ai_entries = {x.get('id') for x in tables.get('lexicon', []) if x.get('origin') == 'reference-ai'}
    import vocab_service
    ai_cards = {r['id'] for r in c.execute("SELECT * FROM next_cards WHERE user_id=? AND meaning!=''", (uid,)).fetchall()
                if vocab_service.meaning_ai(r, r['meaning'], c)}
    for t, rows in tables.items():
        for x in rows:
            if _ai_row(t, x, ai_entries, ai_cards):
                x['ai_generated'] = True
    out = {'说明': '语流 Flow 为这个账号保存的全部学习记录。时间是 Unix 时间戳（秒）；每张表一组记录，常用的几张在「目录」里有说明。'
                   '下面 ai_generated 为 true 的条目是 AI 生成的内容（AI生成），仅供参考。',
           'exported_at': datetime.datetime.now(CN).isoformat(timespec='seconds'),
           'account': {'username': row['username'], 'email': row['email'] or '', '年龄段': pv.label(pv.info(row)['age']),
                       **({'监护人同意': _day(row['guardian_ok'])} if pv.info(row)['guardian'] else {}),
                       '数据存放在香港': {'ok': '同意（' + _day(row['storage_ok']) + '）', 'no': '不同意或撤回（' + _day(row['storage_no']) + '），账号暂停'}.get(pv.storage(row), '还没问') if 'storage_ok' in row.keys() else '还没问',
                       '用户协议和隐私和数据': ('同意 ' + row['terms_version'] + '（' + _day(row['terms_ok']) + '）') if 'terms_version' in row.keys() and row['terms_version'] else '还没同意'},
           **__import__('class_service').export_rows(c, uid),
           '目录': {t: GUIDE[t] for t in tables if t in GUIDE}, 'tables': tables}
    return json.dumps(out, ensure_ascii=False, indent=1).encode('utf-8')


def export(c, u, path):
    """GET /api/next/export/<file>: (body, mime, ASCII file name, file name) or None for an unknown file."""
    day = datetime.datetime.now(CN).strftime('%Y%m%d')
    if path == '/api/next/export/cards.csv':
        return cards_csv(c, u['id']), 'text/csv; charset=utf-8', f'flow-words-{day}.csv', f'语流单词本-{day}.csv'
    if path == '/api/next/export/cards-anki.txt':
        return cards_anki(c, u['id']), 'text/plain; charset=utf-8', f'flow-words-anki-{day}.txt', f'语流单词本-Anki-{day}.txt'
    if path == '/api/next/export/records.json':
        return records(c, u), 'application/json; charset=utf-8', f'flow-records-{day}.json', f'语流学习记录-{day}.json'
    return None


def disposition(ascii_name, name):
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


# ---------- 注销账号 ----------

def _references(c):
    """{parent table: [(child table, child column, parent column)]} from the declared foreign keys (one column each)."""
    out = {}
    for t in _tables(c):
        fks = {}
        for r in c.execute(f'PRAGMA foreign_key_list("{t}")').fetchall():
            fks.setdefault(r[0], []).append(r)
        for rs in fks.values():
            if len(rs) != 1:
                continue
            r = rs[0]
            to = r[4] or next((x[1] for x in c.execute(f'PRAGMA table_info("{r[2]}")').fetchall() if x[5] == 1), 'rowid')
            out.setdefault(r[2], []).append((t, r[3], to))
    return out


def _cascade(c, refs, table, col, values, depth=0):
    """Delete the rows of table whose col is one of values, and every row that refers to them, however deep."""
    values = list(dict.fromkeys(v for v in values if v is not None))
    if not values or depth > 12:
        return 0
    n = 0
    for child, ccol, pcol in refs.get(table, []):
        if child == table and ccol == col:
            continue
        keys = values
        if pcol != col:
            keys = [r[0] for chunk in _ids(values) for r in c.execute(f'SELECT "{pcol}" FROM "{table}" WHERE "{col}" IN ({",".join("?" * len(chunk))})', chunk).fetchall()]
        n += _cascade(c, refs, child, ccol, keys, depth + 1)
    for chunk in _ids(values):
        n += c.execute(f'DELETE FROM "{table}" WHERE "{col}" IN ({",".join("?" * len(chunk))})', chunk).rowcount
    return n


def erase(c, u, data, verify, data_dir=None):
    """POST /api/account/delete {password}: the account and everything it has, gone. ({ok, rows}, 200) or an error."""
    import auth_service
    uid = u['id']
    if u['admin']:
        return {'error': '这是管理员账号，不能在这里注销'}, 400
    p = str(data.get('password', ''))
    if not 1 <= len(p) <= 200:
        return {'error': '请输入密码', 'field': 'password'}, 400
    key = 'u:%d' % uid
    # counted before the password is checked (auth_service.take_try), so tries sent at once cannot get past the pause
    n, until = auth_service.take_try(c, key, auth_service.LOCK_WINDOW, auth_service.LOCK_TRIES)
    if until:
        return {'error': '密码错了太多次，请 %d 分钟后再试' % max(1, round((until - time.time()) / 60)), 'field': 'password'}, 429
    stored = c.execute('SELECT password, email FROM users WHERE id=?', (uid,)).fetchone()
    if not stored or not verify(p, stored['password']):
        left = auth_service.LOCK_TRIES - n
        return {'error': '密码不正确' + ('，再错 %d 次会暂停 15 分钟' % left if 0 < left <= 2 else '，已暂停 15 分钟' if left <= 0 else ''), 'field': 'password'}, 400
    return {'ok': True, 'rows': forget(c, uid, data_dir)}, 200


def forget(c, uid, data_dir=None, *, pause=None):
    """Delete the account uid and everything it has (its rows in every table, its own articles' voice, its feedback
    pictures): 注销账号 once the password is right (erase), and a paused account PAUSE_DAYS on (privacy_service.purge_paused).
    Returns how many rows went. The caller has checked who may; a staff account is never passed here."""
    key = 'u:%d' % uid
    refs = _references(c)
    c.commit()
    c.execute('BEGIN IMMEDIATE')
    try:
        # The purge list is a snapshot. Recheck the exact pause under the deletion lock.
        if pause is not None:
            since, now = pause
            stored = c.execute('SELECT email FROM users WHERE id=? AND storage_no=? AND storage_ok IS NULL '
                               'AND COALESCE(admin,0)=0', (uid, since)).fetchone()
            if not stored or __import__('privacy_service').gone_at(since) > now:
                c.rollback()
                return 0
        else:
            stored = c.execute('SELECT email FROM users WHERE id=?', (uid,)).fetchone()
            if not stored:
                c.rollback()
                return 0
        shots = [r[0] for r in c.execute('SELECT id FROM feedback WHERE user_id=?', (uid,))] if 'feedback' in _tables(c) else []
        if shots:
            c.executemany('INSERT INTO feedback_cleanup(id) VALUES(?)', [(rid,) for rid in shots])
        c.execute('PRAGMA defer_foreign_keys=ON')  # the order of the deletes does not matter: checked at the commit
        n = 0
        for t in _tables(c):
            if t != 'users' and 'user_id' in _columns(c, t):
                n += _cascade(c, refs, t, 'user_id', [uid])
            elif ACCOUNT_COLUMNS.get(t) in _columns(c, t):
                n += c.execute(f'DELETE FROM "{t}" WHERE "{ACCOUNT_COLUMNS[t]}"=?', (uid,)).rowcount
        for t, col, _ in refs.get('users', []):
            if col not in ('user_id', 'owner'):  # a shared record that only names the account (who reviewed a material) keeps the record
                try:
                    c.execute(f'UPDATE "{t}" SET "{col}"=NULL WHERE "{col}"=?', (uid,))
                except sqlite3.IntegrityError:
                    pass  # it cannot be without one: deleted with the account below
        n += _cascade(c, refs, 'users', 'id', [uid])  # what refers to the account by another name (owner), and the account
        if stored['email']:
            n += c.execute('DELETE FROM email_codes WHERE email=?', (stored['email'],)).rowcount
        c.execute('DELETE FROM login_failures WHERE key IN (?, ?, ?)', (key, 'class:%d' % uid, 'pw:%d' % uid))  # and the invite-code and own-password pauses
        if 'mail_limits' in _tables(c):
            c.execute('DELETE FROM mail_limits WHERE key=?', ('bind:%d' % uid,))
        c.commit()
    except Exception:
        c.rollback()
        raise
    __import__('tts_service').forget(uid)  # the voice of the learner's own articles (data/tts-own/<id>)
    __import__('listen_mix').forget(uid)  # 随身听 lessons made for the learner (data/listen/<id>)
    if shots:
        __import__('feedback_service').cleanup(c, data_dir, shots)
    return n


# ---------- rows left from deleted accounts ----------

def orphans(c, apply=False):
    """{table: rows} naming an account (user_id, or ACCOUNT_COLUMNS) that no longer exists; apply: delete them. Ids of 0
    and below are the site's own rows (ai_usage, tts_usage), never touched."""
    found = {}
    for t in _tables(c):
        if t == 'users':
            continue
        cols = _columns(c, t)
        col = 'user_id' if 'user_id' in cols else ACCOUNT_COLUMNS.get(t) if ACCOUNT_COLUMNS.get(t) in cols else None
        if not col:
            continue
        where = f'"{col}" > 0 AND "{col}" NOT IN (SELECT id FROM users)'
        n = c.execute(f'SELECT COUNT(*) FROM "{t}" WHERE {where}').fetchone()[0]
        if n:
            found[t] = n
            if apply:
                c.execute(f'DELETE FROM "{t}" WHERE {where}')
    if apply:
        c.commit()
    return found


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='语流账号数据：已注销账号留下的行')
    sub = ap.add_subparsers(dest='cmd', required=True)
    o = sub.add_parser('orphans', help='列出（--apply 删除）已经不存在的账号留下的行')
    o.add_argument('--apply', action='store_true')
    a = ap.parse_args(argv)
    import app
    with app.db() as c:
        found = orphans(c, apply=a.apply)
    if not found:
        print('没有找到已注销账号留下的行。')
    for t, n in sorted(found.items()):
        print(f'{t}: {n} 行' + ('，已删除' if a.apply else ''))
    if found and not a.apply:
        print('加 --apply 删除这些行。')


if __name__ == '__main__':
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
