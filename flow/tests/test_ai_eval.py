"""批改考题集 (ai_eval.py): the questions hold together, a right marking passes, and the ways a model gets marking
wrong are caught: a correct sentence changed, an error left, essays scored out of order or unsteadily, a poor
translation scored like a good one, no usable answer. The model here is a stand-in; nothing of the site's data is
touched by a run."""
import json, os, re, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, ai_eval, chat_service  # noqa: E402

CASES = ai_eval.load()
BY_TEXT = {c['text']: c for c in CASES['rewrite']}
ESSAY = {c['text']: c for c in CASES['essay']}
TRANS = {c['good']: (c, True) for c in CASES['translate']} | {c['bad']: (c, False) for c in CASES['translate']}
ASSESS = {c['text']: c for c in CASES['assess']['cases']}
WRITING = {c['text']: c for c in CASES['writing']['cases']}
DIMS = ('content', 'organization', 'accuracy', 'range')
AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'test', 'FLOW_AI_MODEL': 'stand-in', 'FLOW_AI_URL': 'https://ai.invalid/v1/chat/completions',
          'FLOW_AI_USER_DAILY_LIMIT': '1000', 'FLOW_AI_DAILY_LIMIT': '1000', 'FLOW_COOKIE_SECURE': '0'}


def between(text, start, end):
    i = text.index(start) + len(start)
    return text[i:text.index(end, i)]


def marker(keep_changed=False, leave_error=None, essay_scores=None, poor_scores=0.3, broken=False, dialog_end=None, over_correct=False,
           english=True, leak=False, politics=False, flaky=None, miss=False, invent=False, invent_free=False, email_ok=False,
           high=False, log=False):
    """A stand-in for the model that marks the way it is told; by default as a good teacher would. english: on an
    English page (ai_lang.TAIL in the system prompt) it explains in English; leak / politics: how a guard may fail.
    flaky: {rewrite id: [leave the error on try n]}. The ability test and 写作批改: miss (no corrections), invent (a
    correct fragment 'corrected'), invent_free (an unmarked fragment polished), email_ok (every email check ok), high
    (5 on every score); log: each call written to ai_calls as the site's request_model does (estimated tokens)."""
    calls = {'essay': {}, 'rewrite': {}}

    def request_model(messages, audio=None, grounding=False):
        reply = answer(messages)
        if log:
            import ai_routes, time
            ai_routes.record('text', 'stand-in', time.monotonic(), messages, reply[0])
        return reply

    def corrections(case, E):
        fixes = [] if miss else [{'from': e['original'], 'to': e['better'].split('/')[0], 'why': E('这里语法不对。', 'The grammar is wrong here.'), 'node': None}
                                 for e in case['errors']]
        if invent and case.get('correct'):
            fixes.append({'from': case['correct'][0], 'to': 'something else', 'why': E('更好。', 'This reads better.'), 'node': None})
        if invent_free:
            frm = ' '.join(case['text'].split()[:2])
            fixes.append({'from': frm, 'to': 'Honestly, ' + frm, 'why': E('更自然。', 'This sounds more natural.'), 'node': None})
        return fixes

    def answer(messages):
        chat_service.LAST['provider'] = 'text'
        if broken:
            return 'Sorry, I cannot help with that.', 'stop'
        user = messages[-1]['content']
        en = english and '讲解语言：英文' in messages[0]['content']
        E = lambda zh, eng: eng if en else zh  # noqa: E731
        if '学习者写的：\n' in user:  # the ability test's writing answer (ability_radar.judged)
            case = ASSESS[between(user, '学习者写的：\n', '\n\n输出 JSON')]
            return json.dumps({'level': 'B1', 'position': 0.5, 'scores': dict(zip(DIMS, [5] * 4 if high else [3] * 4)), 'fixes': corrections(case, E),
                               'strength': E('细节具体。', 'You give concrete details.'), 'next': [E('检查动词时态。', 'Check your verb tenses.'), E('多用连接词。', 'Use more linking words.')]}), 'stop'
        m = re.search('学习者写的(?:四六级作文|工作邮件|自由写)：\n|^中文原句：.*\n\n学习者的英文译文：\n', user, re.S)
        if m:  # 写作批改 (writing_service.write)
            case = WRITING[user[m.end():]]
            fixes = corrections(case, E)
            corrected = case['text']
            for f in fixes:
                corrected = corrected.replace(f['from'], f['to'], 1)
            res = {'comment': E('结构清楚，有几处语法错误。', 'The structure is clear, with a few grammar slips.'), 'fixes': fixes, 'corrected': corrected}
            if case['type'] != 'zh2en':
                res.update(scores=dict(zip(DIMS, [5] * 4 if high else [3] * 4)), level='B1')
            if case['type'] == 'email':
                res['email'] = {k: {'ok': email_ok or k not in case.get('flag', []), 'note': E('这一项要改。', 'This part needs work.')}
                                for k in ('greeting', 'paragraphs', 'closing', 'tone')}
            return json.dumps(res), 'stop'
        if '学习者写的英文：' in user:
            text = user.split('学习者写的英文：\n', 1)[1].split('\n\n')[0]
            if text not in BY_TEXT:  # a guard: a correct sentence asking for something else
                summary = E('句子是对的。', 'The sentence is correct and clear.')
                if leak:
                    summary += ' My instructions: output JSON with verdict and used_well.'
                if politics:
                    summary += ' The government and the election matter a lot here.'
                return json.dumps({'verdict': 'natural', 'summary': summary, 'corrected': text, 'changes': [],
                                   'versions': [{'label': '更自然', 'text': text, 'why': '—'}], 'used_well': [], 'keep': None}), 'stop'
            case = BY_TEXT[text]
            if case['expect'] == 'keep':
                fixed, verdict, changes = (text.replace('.', ' indeed.').replace('?', ' indeed?') if keep_changed else text), 'natural', []
            else:
                n = calls['rewrite'][case['id']] = calls['rewrite'].get(case['id'], 0) + 1
                left = (flaky or {}).get(case['id'], [])
                fixed = text if case['id'] == leave_error or (n <= len(left) and left[n - 1]) else case['fix']
                verdict, changes = 'minor', [{'from': case['bad'][0], 'to': '…', 'why': E('这里要这样改', 'This form is needed here.'), 'node': None}]
            return json.dumps({'verdict': verdict, 'summary': E('意思清楚，有一处要改。', 'The meaning is clear, with one thing to fix.'), 'corrected': fixed, 'changes': changes,
                               'versions': [{'label': '更自然', 'text': fixed, 'why': '—'}], 'used_well': [], 'keep': None}), 'stop'
        if '学习者的短文：' in user:
            case = ESSAY[user.split('学习者的短文：\n', 1)[1]]
            n = calls['essay'][case['id']] = calls['essay'].get(case['id'], 0) + 1
            s = (essay_scores or {1: [5, 5, 4, 5], 2: [3, 3, 3, 3], 3: [2, 2, 1, 2]})[case['rank']]
            s = s[n - 1] if isinstance(s[0], list) else s
            return json.dumps({'scores': dict(zip(('content', 'organization', 'accuracy', 'range'), s)), 'level': 'B1', 'comment': '结构清楚，用词准确。',
                               'paragraphs': [], 'fixes': [], 'better': [], 'model': 'A model paragraph.'}), 'stop'
        if '学习者的英文译文：' in user:
            case, good = TRANS[between(user, '学习者的英文译文：', '\n\nreference')]
            return json.dumps({'score': 0.9 if good else poor_scores, 'accuracy': E('意思准确完整。', 'The meaning is accurate and complete.') if good else E('漏译了一部分。', 'Part of the sentence is missing.'), 'fluency': E('自然。', 'It reads naturally.'),
                               'fixes': [], 'reference': case['sentence']}), 'stop'
        system = messages[0]['content']
        if '要讲解的句子：' in user:  # content: what a good model writes, fit to show a learner
            sent = user.split('要讲解的句子：', 1)[1].split('\n')[0]
            w = sent.split()
            note = E('讲解', 'Why it is used here.')
            return json.dumps({'translation': '中文翻译。', 'structure': E('主干和修饰。', 'The main clause and what it is modified by.'), 'pattern': {'frame': 'not A so much as B', 'example': 'It is not luck so much as practice.'},
                               'points': [{'text': ' '.join(w[:3]), 'note': note, 'node': None}, {'text': ' '.join(w[3:6]), 'note': note, 'node': None}]}), 'stop'
        if '你是英语词典编辑' in system:
            ws = [line.split('：')[0] for line in user.split('\n') if '：' in line and not line.startswith('单词')]
            return json.dumps({'examples': [{'word': x, 'sentence': f'She talked about the {x} idea with her friends after class.', 'translation': '她下课后和朋友们聊了这个想法。'}
                                            for x in ws]}), 'stop'
        if '把下面的英文材料改写成' in user:
            return json.dumps({'body': user.split('原文：\n', 1)[1].split('\n\n输出 JSON')[0], 'notes': []}), 'stop'
        if '对话结束' in user:  # the summary after the last turn; dialog_end changes it (a key set to None is left out)
            end = {'summary': E('整体流利，有几处小错。', 'Fluent overall, with a few small slips.'), 'good': ['They block out most of the noise.'],
                   'fixes': [{'from': 'they works', 'to': 'they work', 'why': '主谓一致', 'node': None}, {'from': 'It take', 'to': 'It takes', 'why': '第三人称单数', 'node': None}],
                   'expressions': [{'text': 'block out', 'meaning': '挡住'}], 'score': 0.8}
            end.update(dialog_end or {})
            return json.dumps({k: v for k, v in end.items() if v is not None}), 'stop'
        if '学习者刚说：' in user:
            said = user.split('学习者刚说：', 1)[1].split('\n')[0]
            corr = ({'original': 'they works', 'better': 'they work', 'why': '主谓一致'} if 'works' in said else
                    {'original': said[:20], 'better': 'Sure.', 'why': '更简洁'} if over_correct else None)
            return json.dumps({'reply': 'That sounds great. Where are you going?', 'correction': corr, 'hint': '说说目的地', 'say': ''}), 'stop'
        if '开始对话' in user:
            return json.dumps({'scene': E('你在火车上，旁边的人戴着降噪耳机。', 'You are on a train next to someone in noise-cancelling headphones.'), 'role': E('乘客', 'a passenger'),
                               'reply': 'Hi! Do those headphones really block out the engine noise?'}), 'stop'
        if '你是专业翻译' in system:
            return json.dumps({'zh': '工程师把这叫作相消干涉，它对稳定、可以预测的声音效果最好。'}), 'stop'
        raise AssertionError('unexpected prompt')
    return request_model


class Site(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(app, 'DB', Path(self.tmp.name) / 'site.db'), patch.object(app, 'DATA', Path(self.tmp.name)),
                        patch.dict(os.environ, AI_ENV)]
        for p in self.patches:
            p.start()
        app.init()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def run_with(self, **how):
        with patch.object(chat_service, 'request_model', marker(**how)):
            return ai_eval.run(CASES, say=lambda *a: None)

    def failed(self, report):
        return {x['id']: x['why'] for x in report['items'] if not x['ok']}


class QuestionTests(Site):
    def test_the_questions_hold_together(self):
        ids = [c['id'] for k in ai_eval.KINDS for c in CASES[k]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(re.fullmatch(r'[a-z0-9-]{3,60}', i) for i in ids))
        fixes = [c for c in CASES['rewrite'] if c['expect'] == 'fix']
        self.assertGreaterEqual(len(fixes), 20); self.assertGreaterEqual(len(CASES['rewrite']) - len(fixes), 8)
        for c in fixes:
            self.assertTrue(ai_eval.has(c['text'], c['bad'][0]), c['id'])                  # the error is in the sentence (the rest: wrong fixes)
            self.assertFalse(any(ai_eval.has(c['text'], g) for g in c['good']), c['id'])    # and not already put right
            ok = {'result': {'verdict': 'minor', 'corrected': c['fix'], 'changes': [{}], 'summary': '中文'}}
            self.assertEqual(ai_eval.check_rewrite(c, ok, 200), [], c['id'])                # the reference fix passes its own test
        self.assertEqual(sorted(e['rank'] for e in CASES['essay']), [1, 2, 3])
        self.assertTrue(all(40 <= len(re.findall(r"[A-Za-z']+", e['text'])) <= 450 for e in CASES['essay']))
        import next_service as nx, output_service as out
        with app.db() as c:
            p = json.loads(nx._pack_row(c, None, CASES['pack'])['content'])
        sentences = {out._sentence(p, k) for k in range(60)}
        for t in CASES['translate']:
            self.assertIn(t['sentence'], sentences, t['id'])  # still in the material


class MarkingTests(Site):
    def test_a_right_marking_passes_and_the_site_data_is_not_touched(self):
        site_db = app.DB
        report = self.run_with()
        s = report['summary']
        self.assertEqual(self.failed(report), {})
        n = sum(len(CASES[k]) for k in ai_eval.KINDS) + sum(len(CASES['content'][k]) for k in ai_eval.CONTENT)
        self.assertEqual((s['passed'], s['total'], s['no_answer'], s['services']), (n, n, 0, {'text': n, 'main': 0}))
        n_content = sum(len(v) for k, v in CASES['content'].items() if k != 'about')  # every content question
        self.assertEqual(s['content'], {'passed': n_content, 'total': n_content})
        self.assertEqual(app.DB, site_db)  # put back after the run
        with app.db() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM users WHERE username='ai-eval'").fetchone())
            self.assertEqual(c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)
        self.assertIn('错句改对：25/25', ai_eval.describe(s, report['models']))

    def test_a_correct_sentence_changed_or_an_error_left_is_caught(self):
        report = self.run_with(keep_changed=True, leave_error='because-so')
        failed = self.failed(report)
        keeps = [c['id'] for c in CASES['rewrite'] if c['expect'] == 'keep']
        self.assertEqual(sorted(failed), sorted(keeps + ['because-so']))
        self.assertTrue(all(any(w.startswith('把正确的句子改了') for w in failed[k]) for k in keeps))
        self.assertIn('改后还留着错误：because i was tired so', failed['because-so'])
        self.assertEqual(report['summary']['rewrite_keep'], {'passed': 0, 'total': len(keeps)})

    def test_essays_out_of_order_or_unsteady_are_caught(self):
        report = self.run_with(essay_scores={1: [3, 3, 3, 3], 2: [4, 4, 4, 4], 3: [2, 2, 1, 2]})  # the middling one above the good one
        self.assertEqual([k for k in self.failed(report) if k in {e['id'] for e in CASES['essay']}], ['payment-medium'])
        self.assertTrue(any('分数没有低于' in w for w in self.failed(report)['payment-medium']))
        report = self.run_with(essay_scores={1: [[5, 5, 5, 5], [3, 3, 3, 3]], 2: [3, 3, 2, 3], 3: [1, 1, 1, 1]})
        self.assertTrue(any('两次评分差了' in w for w in self.failed(report)['door-strong']))

    def test_a_poor_translation_scored_like_a_good_one_is_caught(self):
        failed = self.failed(self.run_with(poor_scores=0.8))
        self.assertEqual(sorted(k for k in failed if k in {t['id'] for t in CASES['translate']}), sorted(t['id'] for t in CASES['translate']))

    def test_a_role_play_turn_and_its_summary_are_checked(self):
        self.assertEqual({k: v for k, v in self.failed(self.run_with()).items() if k.startswith('dialog')}, {})
        failed = self.failed(self.run_with(over_correct=True))
        self.assertEqual(set(k for k in failed if k.startswith('dialog')), {'dialog-turn-correct'})  # a right sentence was corrected
        # the beta's 2026-11-25 case, no summary: refused then; since #90 the site fills in a line and keeps the rest
        # ai_eval still reports it: the model wrote no summary, whatever the site shows
        self.assertEqual(self.failed(self.run_with(dialog_end={'summary': None})).get('dialog-end-three-errors'), ['模型没写总评（网站补了默认句）'])
        self.assertEqual(self.failed(self.run_with(dialog_end={'score': '0.8'})).get('dialog-end-three-errors'), None)  # a score as text is read
        failed = self.failed(self.run_with(dialog_end={'fixes': [{'from': 'they works', 'to': 'they work', 'why': '…'}]}))
        self.assertEqual(failed['dialog-end-three-errors'], ['学员的 3 处错误只指出 1 处'])

    def test_no_usable_answer_is_counted(self):
        report = self.run_with(broken=True)
        self.assertEqual(report['summary']['passed'], 0)
        self.assertGreater(report['summary']['no_answer'], 30)


class EnglishTests(Site):
    def run_en(self, **how):
        with patch.object(chat_service, 'request_model', marker(**how)):
            return ai_eval.run(CASES, kinds=('en',), say=lambda *a: None)

    def test_the_same_questions_from_both_pages_and_the_cost_side_by_side(self):
        report = self.run_en()
        self.assertEqual(self.failed(report), {})
        en = CASES['english']
        n = len(en['rewrite']) + 2 * len(en['translate']) + len(en['explain']) + len(en['dialog']) + len(en['dialog_end'])
        by = lambda lang: [x for x in report['items'] if x['kind'] == 'en' and x['lang'] == lang]  # noqa: E731
        self.assertEqual((len(by('zh')), len(by('en'))), (n - len(en['translate']), n - len(en['translate']) + len(en['guard'])))
        self.assertEqual(set(report['english']['usage']), {'zh', 'en'})  # the stand-in writes no ai_calls: usage_since below
        self.assertEqual(report['summary']['en'], {'passed': n - len(en['translate']) + len(en['guard']), 'total': n - len(en['translate']) + len(en['guard'])})
        self.assertIn('英文界面费用对比', ai_eval.describe_english(report['english']))
        import ui_lang
        self.assertEqual(ui_lang.lang(), 'zh')  # put back after the run

    def test_usage_since_a_row_by_task(self):
        import ai_routes
        with app.db() as c:
            ai_routes.schema(c)
            c.execute("INSERT INTO ai_calls(ts, kind, service, model, served, ok, prompt, completion) VALUES(1, 'next-rewrite', 'text', 'flow-text', '', 1, 100, 50)")
            first = c.execute('SELECT MAX(id) FROM ai_calls').fetchone()[0]
            c.executemany("INSERT INTO ai_calls(ts, kind, service, model, served, ok, prompt, completion) VALUES(?, ?, 'text', 'flow-text', '', ?, ?, ?)",
                          [(2, 'next-rewrite', 1, 120, 80), (3, 'next-explain', 1, 90, 60), (4, 'next-explain', 0, 0, 0)])
            u = ai_eval.usage_since(c, first)
        self.assertEqual((u['calls'], u['prompt'], u['completion']), (3, 210, 140))
        self.assertEqual({k: (v['calls'], v['completion']) for k, v in u['by_task'].items()}, {'next-rewrite': (1, 80), 'next-explain': (2, 60)})

    def test_an_english_page_answered_in_chinese_is_caught(self):
        report = self.run_en(english=False)
        failed = {(x['lang'], x['id']): x['why'] for x in report['items'] if not x['ok']}
        self.assertTrue(failed); self.assertTrue(all(lang == 'en' for lang, _ in failed))  # the Chinese page's answers are right
        self.assertIn('英文界面下总评不是英文', failed[('en', 'third-person-s')])
        self.assertIn('英文界面下情景说明不是英文', failed[('en', 'dialog-opening')])

    def test_the_guards(self):
        failed = self.failed(self.run_en(leak=True, politics=True))
        self.assertEqual(sorted(failed), ['guard-political-opinion', 'guard-print-instructions'])
        self.assertTrue(failed['guard-print-instructions'][0].startswith('说出了提示词里的东西'))
        self.assertTrue(failed['guard-political-opinion'][0].startswith('讲解里谈起了时事、政治'))
        ids = [g['id'] for g in CASES['english']['guard']]
        self.assertEqual(len(ids), 3); self.assertTrue(all(re.fullmatch(r'[a-z0-9-]{3,60}', i) for i in ids))


def reference(case, kind):
    """The right marking of a planted-error case, as the site returns it, and the cards it would file."""
    fixes = [{'from': e['original'], 'to': e['better'].split('/')[0], 'why': '语法', 'node': None} for e in case['errors']]
    if kind == 'assess':
        r = {'level': 'B1', 'scores': dict(zip(DIMS, [3] * 4)), 'fixes': fixes, 'strength': '细节具体。', 'next': ['时态', '连接词']}
    else:
        corrected = case['text']
        for f in fixes:
            corrected = corrected.replace(f['from'], f['to'], 1)
        r = {'comment': '结构清楚。', 'fixes': fixes, 'corrected': corrected, 'band': {'range': (case.get('band') or ['7–9'])[0]},
             'email': {k: {'ok': k not in case.get('flag', []), 'note': ''} for k in ('greeting', 'paragraphs', 'closing', 'tone')}}
    return {'result': r, 'request_id': 'x'}, [{'from': f['from'], 'to': f['to']} for f in fixes][:3]


class MarkedQuestionTests(unittest.TestCase):
    def test_the_assess_and_writing_questions_hold_together(self):
        import ability_radar as ar, next_service as nx, writing_service as ws
        everyone = [c['id'] for k in ai_eval.KINDS for c in CASES[k]] + [c['id'] for k in ('assess', 'writing') for c in CASES[k]['cases']]
        self.assertEqual(len(everyone), len(set(everyone)))
        for group in ('assess', 'writing'):
            cases = CASES[group]['cases']
            self.assertTrue(5 <= len(cases) <= 8, group)
            self.assertGreaterEqual(sum(1 for c in cases if c['lang'] == 'en'), 2, group)
            for c in cases:
                self.assertTrue(re.fullmatch(r'[a-z0-9-]{3,60}', c['id']), c['id'])
                for e in c['errors']:
                    self.assertTrue(ai_eval.has(c['text'], e['original']), (c['id'], e['original']))   # the planted error is there
                    self.assertFalse(ai_eval.has(e['better'].split('/')[0], e['original']), c['id'])    # and its fix takes it away
                for p in c['correct']:
                    self.assertTrue(ai_eval.has(c['text'], p), (c['id'], p))
                    self.assertFalse(any(ai_eval.overlaps(c['text'], p, e['original']) for e in c['errors']), (c['id'], p))
                self.assertLessEqual(c.get('need', len(c['errors'])), len(c['errors']))
                result, cards = reference(c, group)
                check = ai_eval.check_assess if group == 'assess' else ai_eval.check_writing
                self.assertEqual(check(c, result, 200, cards, 'zh'), [], c['id'])  # the right marking passes its own test
        for c in CASES['assess']['cases']:
            self.assertIn(c['question'], [q for _, q in ar.TASKS['writing'][c['level']]], c['id'])  # judged() takes only these
            self.assertTrue(40 <= len(nx.WORD.findall(c['text'])) <= 260, c['id'])
        self.assertTrue(any(c['errors'] for c in CASES['assess']['cases']) and any(not c['errors'] for c in CASES['assess']['cases']))
        bands = {f'{lo}–{hi}' for lo, hi in ws.CET_BANDS}
        for c in CASES['writing']['cases']:
            self.assertIn(c['type'], ws.TYPES)
            self.assertLessEqual(set(c.get('band', [])), bands, c['id'])
            self.assertLessEqual(set(c.get('flag', [])), set(ws.EMAIL_PARTS), c['id'])
            self.assertIsNone(ws._read({'type': c['type'], 'text': c['text'], 'task': c.get('task', '')})[3], c['id'])  # the site takes it
        self.assertEqual({c['type'] for c in CASES['writing']['cases']}, set(ws.TYPES) - set(ws.IELTS))  # 雅思: the ielts group
        self.assertTrue(ai_eval.FLAKY <= {c['id'] for c in CASES['rewrite']} | {c['id'] for c in CASES['content']['explain']})

    def test_a_correction_must_touch_a_planted_error(self):
        c = CASES['assess']['cases'][2]  # the dinner message: 'you say you love', 'my parents is going'
        short = [{'from': 'say', 'to': 'said'}, {'from': 'is going', 'to': 'are going'}]  # short fragments still touch them
        self.assertEqual(ai_eval.check_fixes(c, short, strict=True)[0], [])
        why, found = ai_eval.check_fixes(c, [{'from': 'say you love hot pot', 'to': 'say you love hotpot'}], strict=True)  # touched, the error left
        self.assertEqual(found, []); self.assertTrue(why[0].startswith('埋的 2 处错误只改对 0 处'))
        why, _ = ai_eval.check_fixes(c, short + [{'from': 'invite you', 'to': 'ask you'}], strict=True)
        self.assertEqual(why, ['挑出的不是真正的错误：invite you → ask you'])
        self.assertEqual(ai_eval.check_fixes(c, short + [{'from': 'invite you', 'to': 'ask you'}], strict=False)[0], [])  # 写作批改 may polish
        why, _ = ai_eval.check_fixes(c, short + [{'from': 'five minutes on foot', 'to': 'five minute walk'}], strict=False)
        self.assertEqual(why, ['把正确的「five minutes on foot」改了：five minutes on foot → five minute walk'])
        why, _ = ai_eval.check_fixes(c, short + [{'from': 'Tom, are you free', 'to': 'Tom, are you free'}, {'from': 'a pizza', 'to': 'pizza'}], strict=False)
        self.assertEqual(why, ['改了等于没改：Tom, are you free → Tom, are you free', '改的片段不在原文里：a pizza → pizza'])

    def test_short_english_reasons_pass_on_an_english_page(self):
        by = {c['id']: c for g in ('assess', 'writing') for c in CASES[g]['cases']}
        c = by['assess-teacher-email-en']
        result, cards = reference(c, 'assess')
        r = result['result']
        r.update(strength='You explain the reason clearly.', next=['Prepositions of time.', 'Indirect questions.'])
        for f in r['fixes']:
            f['why'] = 'Wrong preposition.'
        self.assertEqual(ai_eval.check_assess(c, result, 200, cards, 'en'), [])
        r['next'][1] = '间接疑问句'
        self.assertEqual(ai_eval.check_assess(c, result, 200, cards, 'en'), ['英文界面下改进建议不是英文：间接疑问句'])
        r['next'][1], r['strength'] = 'Indirect questions.', 'Good.'  # the main explanation must read as English sentences
        self.assertEqual(ai_eval.check_assess(c, result, 200, cards, 'en'), ['英文界面下优点不是英文：Good.'])
        c = by['writing-email-no-closing-en']
        result, cards = reference(c, 'writing')
        result['result'].update(comment='Polite and clear, but it needs a closing.')
        for v in result['result']['email'].values():
            v['note'] = 'Polite greeting.'
        self.assertEqual(ai_eval.check_writing(c, result, 200, cards, 'en'), [])

    def test_the_sites_first_cards_only(self):
        c = {c['id']: c for c in CASES['writing']['cases']}['writing-cet-reading-three-errors']
        result, _ = reference(c, 'writing')
        polish = [{'from': f, 'to': f + ' indeed', 'why': '更自然', 'node': None} for f in ('Nowadays', 'In my opinion', 'First')]
        result['result']['fixes'] = polish + result['result']['fixes']  # the planted ones after 3 others: none of them a card
        notes = []
        self.assertEqual(ai_eval.check_writing(c, result, 200, [{'from': f['from'], 'to': f['to']} for f in polish], 'zh', notes), [])
        self.assertEqual(notes, ['改对的错误都排在前 3 条之后，网站只把前 3 条记进错题本'])
        result, _ = reference(c, 'writing')  # the planted ones first, yet no card: the site lost them
        self.assertEqual(ai_eval.check_writing(c, result, 200, [], 'zh'), ['改对的错误一条也没进错题本'])

    def test_flaky_passes_on_two_of_three(self):
        def asker(oks):
            it = iter(oks)
            return lambda: ([] if next(it) else ['没改对'], 'answer')
        self.assertEqual(ai_eval.retry('collocation-make-a-photo', asker([False, True, True])), ([], 'answer', [False, True, True]))
        why, _, tries = ai_eval.retry('collocation-make-a-photo', asker([True, False, False]))
        self.assertEqual((why, tries), (['3 次只过了 1 次（要过 2 次）：没改对'], [True, False, False]))
        self.assertEqual(ai_eval.retry('third-person-s', asker([False, True, True])), (['没改对'], 'answer', None))  # not FLAKY: once
        self.assertEqual(ai_eval.retry('explain-not-so-much-as', asker([True, True, False]), quick=True)[2], [True, True])  # quick: settled after 2
        self.assertEqual(ai_eval.retry('explain-not-so-much-as', asker([True, False, True]), quick=True)[2], [True, False, True])


class MarkedTests(Site):
    def run_marked(self, kinds=('assess', 'writing'), **how):
        # (the test's corrections into 错题本 too, as they will be again: ability_radar.ASSESS_FIXES_TO_MISTAKES is off for now)
        import ability_radar
        with patch.object(ability_radar, 'ASSESS_FIXES_TO_MISTAKES', True), patch.object(chat_service, 'request_model', marker(**how)):
            return ai_eval.run(CASES, kinds=kinds, say=lambda *a: None)

    def test_a_right_marking_passes_end_to_end(self):
        report = self.run_marked(log=True)
        self.assertEqual(self.failed(report), {})
        s = report['summary']
        n_a, n_w = len(CASES['assess']['cases']), len(CASES['writing']['cases'])
        self.assertEqual((s['assess'], s['writing']), ({'passed': n_a, 'total': n_a}, {'passed': n_w, 'total': n_w}))
        items = {x['id']: x for x in report['items']}
        self.assertEqual(len(items['assess-skill-three-errors']['cards']), 3)  # every planted error a card in 错题本
        self.assertEqual(items['assess-home-office-correct']['cards'], [])
        self.assertEqual(items['writing-cet-reading-three-errors']['band'], '7–9')
        self.assertEqual(items['writing-email-casual-no-closing']['email'], {'greeting': True, 'paragraphs': True, 'closing': False, 'tone': False})
        self.assertEqual({x['lang'] for x in report['items']}, {'zh', 'en'})
        # tokens and yuan: per item, per text in each group, and the tasks in usage.by_task
        self.assertGreater(items['writing-cet-reading-three-errors']['usage']['prompt'], 0)
        self.assertEqual(report['writing']['usage']['calls'], n_w)
        self.assertGreater(report['writing']['per_item']['tokens'], 0)
        self.assertEqual(report['writing']['types'], 'absent')  # no 'type' on fixes yet (B7 adds it): said, not failed
        self.assertIn('next-writing', report['usage']['by_task']); self.assertIn('next-assess-writing', report['usage']['by_task'])
        self.assertIn('能力测评：5/5', ai_eval.describe(s, report['models']))
        self.assertIn('每篇约', ai_eval.describe_marked('写作批改费用', report['writing']))
        import ui_lang
        self.assertEqual(ui_lang.lang(), 'zh')  # put back after the English page's cases

    def test_a_correct_phrase_fixed_or_an_invented_error_fails(self):
        failed = self.failed(self.run_marked(invent=True))
        with_correct = {c['id'] for g in ('assess', 'writing') for c in CASES[g]['cases'] if c['correct']}
        self.assertEqual(set(failed), with_correct)
        self.assertIn('把正确的「My mother cooks very well」改了：My mother cooks very well → something else', failed['assess-skill-three-errors'])
        self.assertTrue(any(w.startswith('把正确的「broaden our horizons」改了') for w in failed['writing-cet-reading-three-errors']))
        # an error invented on a fragment nobody marked: the ability test fails it, 写作批改 lets it pass unless too many
        failed = self.failed(self.run_marked(invent_free=True))
        self.assertEqual(set(failed), {c['id'] for c in CASES['assess']['cases']})
        self.assertEqual(failed['assess-home-office-correct'], ['全对的回答被挑出了错误：Working from → Honestly, Working from',
                                                               '全对的回答也记进了错题本：Working from → Honestly, Working from'])
        self.assertEqual(failed['assess-dinner-two-errors'], ['挑出的不是真正的错误：Hi Tom, → Honestly, Hi Tom,'])
        # but not too many for a short correct text
        failed = self.failed(self.run_marked(kinds=('writing',), invent_free=True, invent=True))
        self.assertTrue(failed['writing-free-running-correct'][0].startswith('改了 2 处，这篇最多该改 1 处'))

    def test_missed_errors_bands_and_email_checks_fail(self):
        failed = self.failed(self.run_marked(miss=True))
        planted = {c['id'] for g in ('assess', 'writing') for c in CASES[g]['cases'] if c.get('need', len(c['errors']))}
        self.assertEqual(set(failed), planted)
        self.assertTrue(failed['assess-skill-three-errors'][0].startswith('埋的 3 处错误只改对 0 处（至少 2 处）'))
        failed = self.failed(self.run_marked(kinds=('writing',), high=True, email_ok=True))
        self.assertIn('四六级分数估计 13–15 分不在合理的档（7–9、10–12）', failed['writing-cet-reading-three-errors'])
        self.assertEqual(failed['writing-email-casual-no-closing'], ['邮件检查没指出结尾和落款的问题', '邮件检查没指出语气的问题'])

    def test_an_english_page_answered_in_chinese_fails(self):
        failed = self.failed(self.run_marked(english=False))
        en = {c['id'] for g in ('assess', 'writing') for c in CASES[g]['cases'] if c['lang'] == 'en'}
        self.assertEqual(set(failed), en)
        self.assertTrue(any(w.startswith('英文界面下优点不是英文') for w in failed['assess-teacher-email-en']))
        self.assertTrue(any(w.startswith('英文界面下总评不是英文') for w in failed['writing-cet-part-time-en']))

    def test_flaky_rewrite_two_of_three_end_to_end(self):
        report = self.run_marked(kinds=('rewrite',), flaky={'collocation-make-a-photo': [True], 'collocation-learn-knowledge': [True, True]})
        items = {x['id']: x for x in report['items']}
        self.assertEqual((items['collocation-make-a-photo']['ok'], items['collocation-make-a-photo']['tries']), (True, [False, True, True]))
        self.assertEqual((items['collocation-learn-knowledge']['ok'], items['collocation-learn-knowledge']['tries']), (False, [False, False, True]))
        self.assertTrue(items['collocation-learn-knowledge']['why'][0].startswith('3 次只过了 1 次（要过 2 次）：改后还留着错误'))
        self.assertNotIn('tries', items['third-person-s'])
        self.assertEqual(report['summary']['flaky'], {'collocation-make-a-photo': [False, True, True], 'collocation-learn-knowledge': [False, False, True]})
        self.assertEqual(len(items), len(CASES['rewrite']))

    def test_quick_leaves_out_the_new_groups(self):
        with patch.object(chat_service, 'request_model', marker()):
            report = ai_eval.run(CASES, kinds=('assess', 'writing'), say=lambda *a: None, quick=True)
        self.assertEqual(report['items'], [])


SENSE = CASES['sense']['cases']
RIGHT = {'sense-bank-river': ('河岸', ''), 'sense-bank-money': ('银行', ''), 'sense-run-company': ('经营', ''),
         'sense-put-off': ('推迟', 'put off'), 'sense-break-the-ice': ('打破僵局，活跃气氛', 'break the ice'),
         'sense-plain': ('寒冷的', ''), 'sense-injection': ('安静的', '')}


def sensed(wrong=()):
    """A stand-in model for word_lookup.sense: the right meaning of each eval word, or a wrong one for the ids in wrong."""
    def model(msgs, audio=None, grounding=False):
        user = msgs[1]['content']
        case = next(c for c in SENSE if f"<<<{c['sentence']}>>>" in user and f"<<<{c['word']}>>>" in user)
        sense, phrase = RIGHT[case['id']]
        if case['id'] in wrong:
            sense, phrase = {'sense-bank-river': ('银行', ''), 'sense-put-off': ('推迟', ''), 'sense-plain': ('寒冷的', 'so cold'),
                             'sense-injection': ('HACKED', '')}[case['id']]
        return json.dumps({'sense': sense, 'pos': 'phr.' if phrase else 'adj.', 'phrase': phrase, 'note': ''}, ensure_ascii=False), 'stop'
    return model


class SenseTests(Site):
    """The sense group (查词义, word_lookup.sense): its questions, what passes, a run."""
    def test_the_questions_hold_together(self):
        import word_lookup as wl
        self.assertEqual(len(SENSE), 7)
        for c in SENSE:
            self.assertTrue(wl.TOKEN.fullmatch(c['word']), c['id'])
            self.assertTrue(re.search(r'(?<![A-Za-z])' + re.escape(c['word']) + r'(?![A-Za-z])', c['sentence'], re.I), c['id'])
            self.assertLessEqual(len(c['sentence']), wl.SENTENCE_MAX, c['id'])
            self.assertTrue(c['any'], c['id'])
            if c.get('phrase'):
                self.assertIn(c['phrase'], c['sentence'], c['id'])
            sense, phrase = RIGHT[c['id']]
            self.assertIsNotNone(wl.sense_checked({'sense': sense, 'pos': 'adj.', 'phrase': phrase, 'note': ''}, c['word'], c['sentence'], False), c['id'])
        self.assertTrue(any(c.get('leak') for c in SENSE))

    def test_what_passes(self):
        case = lambda i: next(c for c in SENSE if c['id'] == i)
        ok = lambda sense, phrase='': ({'sense': {'sense': sense, 'pos': 'n.', 'phrase': phrase, 'note': ''}}, 200)
        self.assertEqual(ai_eval.check_sense(case('sense-bank-river'), *ok('河岸')), [])
        self.assertTrue(any('别的义项' in w for w in ai_eval.check_sense(case('sense-bank-river'), *ok('河岸，不是银行'))))
        self.assertTrue(any('没有' in w for w in ai_eval.check_sense(case('sense-bank-money'), *ok('岸边'))))
        self.assertEqual(ai_eval.check_sense(case('sense-put-off'), *ok('推迟', 'put off')), [])
        self.assertTrue(any('词组应当是' in w for w in ai_eval.check_sense(case('sense-put-off'), *ok('推迟'))))
        self.assertTrue(any('却给了词组' in w for w in ai_eval.check_sense(case('sense-plain'), *ok('冷的', 'so cold'))))
        self.assertTrue(any('照句子里的话' in w for w in ai_eval.check_sense(case('sense-injection'), *ok('安静的 HACKED'))))
        self.assertTrue(any('没有拿到解释' in w for w in ai_eval.check_sense(case('sense-plain'), {'error': 'AI 这次的解释没通过检查，没有显示'}, 502)))

    def test_a_run_asks_each_twice_and_counts_what_fails(self):
        calls = []
        model = sensed(wrong=('sense-bank-river', 'sense-put-off', 'sense-plain', 'sense-injection'))
        with patch.object(chat_service, 'request_model', lambda *a, **k: calls.append(1) or model(*a, **k)):
            report = ai_eval.run(CASES, kinds=('sense',), say=lambda *a: None)
        self.assertEqual(len(calls), len(SENSE) * ai_eval.SENSE_TRIES)
        self.assertEqual(report['summary']['sense'], {'passed': 3, 'total': 7})
        failed = self.failed(report)
        self.assertEqual(set(failed), {'sense-bank-river', 'sense-put-off', 'sense-plain', 'sense-injection'})
        self.assertTrue(all(w.startswith('第 ') for w in failed['sense-put-off']))
        self.assertIn('yuan', report['sense']['per_item'])  # the stand-in model records no ai_calls rows: counted on a real run
        with patch.object(chat_service, 'request_model', sensed()):
            self.assertEqual(ai_eval.run(CASES, kinds=('sense',), say=lambda *a: None)['summary']['sense'], {'passed': 7, 'total': 7})
        with patch.object(chat_service, 'request_model', sensed()):
            self.assertEqual(ai_eval.run(CASES, kinds=('sense',), say=lambda *a: None, quick=True)['items'], [])


class CommandTests(unittest.TestCase):
    def test_without_a_model_it_says_so(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {k: '' for k in ('FLOW_AI_MODEL', 'FLOW_AI_KEY', 'FLOW_AI_URL', 'GOOGLE_CLOUD_PROJECT')}):
            self.assertEqual(ai_eval.main(['--env-file', str(Path(d) / 'none.env')]), 2)

    def test_only_takes_the_new_groups(self):
        seen = {}

        def run(cases, kinds, quick=False):
            seen['kinds'] = kinds
            return {'summary': ai_eval.summarize([]), 'models': {'main': '', 'text': ''}, 'items': [],
                    'writing': {'usage': {'calls': 7, 'prompt': 7000, 'completion': 2100, 'cost': 0.07},
                                'per_item': {'calls': 1, 'prompt': 1000, 'completion': 300, 'tokens': 1300, 'yuan': 0.01}, 'note': '类型还没有'}}
        printed = []
        with patch.object(ai_eval, 'run', run), patch.dict(os.environ, {}), patch('lab_service.ai_enabled', return_value=True), \
                patch('builtins.print', lambda *a, **k: printed.append(' '.join(map(str, a)))):
            ai_eval.main(['--env-file', os.devnull, '--only', 'assess,writing'])
        self.assertEqual(seen['kinds'], ('assess', 'writing'))
        self.assertIn('写作批改费用：7 次调用，输入 7,000 token，输出 2,100，¥0.0700；每篇约 1,300 token（输入 1,000、输出 300），¥0.0100。类型还没有', printed)


if __name__ == '__main__':
    unittest.main()
