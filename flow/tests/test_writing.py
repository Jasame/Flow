"""写作批改 (writing_service.py, 练习 → 说和写): an essay or an email of the learner's own marked by the AI, with the
model stood in for: the answer's shape, the line breaks kept, the corrections in 错题本, the day's AI quota counted,
too much refused, an English page's explanations asked in English, the record in 练习记录, and the page's entry."""
import json, os, re, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app, ai_lang, ui_lang, next_service as nx, writing_service as ws, history_service as hs  # noqa: E402

SRC = ROOT / 'public' / 'src' / 'next'
AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
          'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_TEXT_AI_MODEL': ''}
EMAIL = ('Dear Mr. Chen,\r\n\r\nI am writing for tell you that the delivery will be late one week.   \n'
         'We are very sorry about this and we will send the goods on next Monday.\n\n\n\nBest regards,\nLi Hua')
REPLY = {'comment': '结构清楚，先道歉再说明。', 'scores': {'content': 4, 'organization': 4, 'accuracy': 2, 'range': 3}, 'level': 'B1',
         'email': {'greeting': {'ok': True, 'note': '称呼得体'}, 'paragraphs': {'ok': 'true', 'note': '分段清楚'},
                   'closing': {'ok': True, 'note': '落款完整'}, 'tone': {'ok': False, 'note': '可以更委婉'}},
         'fixes': [{'from': 'writing for tell you', 'to': 'writing to tell you', 'why': '表示目的用 to do', 'node': None},
                   {'from': 'late one week', 'to': 'a week late', 'why': '时间放在 late 前面', 'node': None},
                   {'from': 'on next Monday', 'to': 'next Monday', 'why': 'next Monday 前不用 on', 'node': None},
                   {'from': 'an invented phrase', 'to': 'something', 'why': '原文里没有', 'node': None}],
         'corrected': 'Dear Mr. Chen,\n\nI am writing to tell you that the delivery will be a week late.\n'
                      'We are very sorry about this and we will send the goods next Monday.\n\nBest regards,\nLi Hua'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(app, 'DB', Path(self.tmp.name) / 'w.db'), patch.dict(os.environ, AI_ENV)):
            p.start(); self.addCleanup(p.stop)  # cleanups, so undone after what a test starts later (on())
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'work', 'themes': [], 'minutes': 15})
        self.addCleanup(ui_lang.use, None)
        self.n, self.seen = 0, []

    def tearDown(self):
        self.c.close()

    def mark(self, data, reply=REPLY):
        self.n += 1
        data = {'request_id': f'writing-req-{self.n:06d}', **data}

        def model(msgs, audio=None, grounding=False):
            self.seen.append(msgs)
            return json.dumps(reply), 'stop'
        with patch('chat_service.request_model', side_effect=model):
            return nx.post(self.c, 1, '/api/next/writing', data)


class MarkingTests(Base):
    def test_an_email_comes_back_whole_its_lines_kept(self):
        body, st = self.mark({'type': 'email', 'text': EMAIL, 'task': '回复客户，说明交货要推迟一周'})
        self.assertEqual(st, 200, body)
        r = body['result']
        self.assertEqual(r['type'], 'email')
        # what was pasted keeps its paragraphs (\r\n as \n, line ends trimmed, at most one blank line) on the way out
        user = self.seen[0][1]['content']
        self.assertIn('Dear Mr. Chen,\n\nI am writing for tell you that the delivery will be late one week.\nWe are', user)
        self.assertNotIn('\r', user); self.assertNotIn('\n\n\n', user); self.assertIn('回复客户', user)
        self.assertEqual(r['text'], ws.keep_lines(EMAIL))
        self.assertEqual(r['corrected'].split('\n'), REPLY['corrected'].split('\n'))
        # only corrections of what the learner wrote; each corrected sentence as written and as corrected
        self.assertEqual([f['to'] for f in r['fixes']], ['writing to tell you', 'a week late', 'next Monday'])
        self.assertEqual(len(r['sentences']), 2)
        first = r['sentences'][0]
        self.assertEqual(first['original'], 'I am writing for tell you that the delivery will be late one week.')  # the greeting is its own paragraph now
        self.assertIn('I am writing to tell you that the delivery will be a week late.', first['better'])
        self.assertEqual(first['fixes'], [0, 1])
        self.assertEqual(r['sentences'][1]['better'], 'We are very sorry about this and we will send the goods next Monday.')
        self.assertEqual(r['scores'], {'content': 4, 'organization': 4, 'accuracy': 2, 'range': 3})
        self.assertEqual(r['score'], 0.65); self.assertNotIn('band', r)
        self.assertEqual({k: v['ok'] for k, v in r['email'].items()}, {'greeting': True, 'paragraphs': True, 'closing': True, 'tone': False})
        # the email's own checks are asked for; the format is output_service's correction
        system = self.seen[0][0]['content']
        self.assertIn('称呼（greeting）', system); self.assertIn('"why":"简短中文原因"', system); self.assertIn('原文的分段和换行原样保留', system)

    def test_a_corrected_text_that_lost_its_lines_is_the_learners_with_the_fixes(self):
        body, st = self.mark({'type': 'email', 'text': EMAIL}, {**REPLY, 'corrected': 'Dear Mr. Chen, I am writing to tell you.'})
        self.assertEqual(st, 200, body)
        lines = body['result']['corrected'].split('\n')
        self.assertEqual(lines[0], 'Dear Mr. Chen,'); self.assertEqual(lines[-1], 'Li Hua')
        self.assertIn('I am writing to tell you that the delivery will be a week late.', body['result']['corrected'])

    def test_a_cet_essay_gets_the_writing_tests_scores_and_its_band(self):
        essay = 'Reading is important for students. ' * 12
        reply = {'comment': '切题。', 'scores': {'content': 3, 'organization': 3, 'accuracy': 3, 'range': 3}, 'level': 'B1',
                 'fixes': [], 'corrected': essay.strip()}
        body, st = self.mark({'type': 'cet', 'text': essay}, reply)
        self.assertEqual(st, 200, body)
        self.assertEqual(body['result']['band'], {'range': '7–9', 'of': 15})
        self.assertNotIn('email', body['result']); self.assertEqual(body['result']['sentences'], [])
        self.assertIn('四六级作文', self.seen[0][0]['content']); self.assertIn('不要给出任何官方分数', self.seen[0][0]['content'])
        self.assertEqual([ws.band({k: v for k, v in zip('abcd', s)})['range'] for s in ((1, 1, 1, 1), (2, 2, 2, 2), (4, 4, 4, 4), (5, 5, 5, 5))],
                         ['1–3', '4–6', '10–12', '13–15'])

    def test_a_reply_without_its_parts_is_asked_for_again(self):
        bad = {'comment': '好。', 'fixes': [], 'corrected': 'x'}
        body, st = self.mark({'type': 'email', 'text': EMAIL}, bad)
        self.assertEqual(st, 502, body)  # no scores, three times: 「不完整」, not saved
        self.assertEqual(len(self.seen), 3)
        self.seen.clear()
        body, st = self.mark({'type': 'free', 'text': EMAIL}, {**REPLY, 'email': None})
        self.assertEqual(st, 200, body)  # 自由写 needs no email checks
        self.assertNotIn('email', body['result'])

    def test_chinese_to_english_falls_out_of_the_same_route(self):
        reply = {'comment': '意思准确。', 'fixes': [{'from': 'go to visit', 'to': 'visit', 'why': '不用 go to', 'node': None}],
                 'corrected': 'More and more young people visit museums at weekends.'}
        body, st = self.mark({'type': 'zh2en', 'task': '越来越多的年轻人选择在周末去博物馆参观。', 'text': 'More and more young people go to visit museums at weekends.'}, reply)
        self.assertEqual(st, 200, body)
        r = body['result']
        self.assertNotIn('scores', r); self.assertNotIn('score', r)
        self.assertEqual(r['sentences'][0]['better'], 'More and more young people visit museums at weekends.')
        self.assertIn('中文原句：越来越多的年轻人', self.seen[0][1]['content']); self.assertIn('翻译老师', self.seen[0][0]['content'])
        card = self.c.execute("SELECT skill, extra FROM next_cards WHERE source='mistake'").fetchone()
        self.assertEqual((card['skill'], json.loads(card['extra'])['kind']), ('translation', 'translate'))
        self.assertEqual(self.mark({'type': 'zh2en', 'task': 'no Chinese', 'text': 'Some words here.'})[1], 400)
        self.assertEqual(self.mark({'type': 'zh2en', 'task': '中文', 'text': 'x' * 801})[1], 400)


class SideEffectTests(Base):
    def test_failed_mistake_write_rolls_back_score_and_charge(self):
        data = {'type': 'email', 'text': EMAIL, 'request_id': 'email-write-failure-01'}
        self.c.execute("CREATE TEMP TRIGGER fail_card AFTER INSERT ON next_cards WHEN NEW.source='mistake' BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        try:
            self.assertEqual(self.mark(data)[1], 502)
        finally:
            self.c.execute('DROP TRIGGER fail_card')
        self.assertEqual(self.c.execute('SELECT status FROM lab_jobs').fetchone()[0], 'failed')
        self.assertEqual(self.c.execute("SELECT count(*) FROM next_skill_events WHERE kind='write'").fetchone()[0], 0)
        self.assertEqual(self.mark(data)[1], 200)
        self.assertTrue(self.mark(data)[0]['replayed'])
        self.assertEqual(self.c.execute("SELECT count(*) FROM next_skill_events WHERE kind='write'").fetchone()[0], 1)
        self.assertEqual(len(nx.cards(self.c, 1, f='mistake')['items']), 3)
        self.assertEqual(self.c.execute('SELECT sum(count) FROM ai_usage WHERE user_id=1').fetchone()[0], 1)

    def test_a_fix_across_two_sentences_or_too_long_is_left_out(self):
        # 逐句改错 shows each fix under its sentence: one across a full stop would be shown nowhere, yet go into 错题本;
        # one longer than a card takes would be counted but never kept (review 12-01)
        odd = dict(REPLY, fixes=REPLY['fixes'][:1] + [{'from': 'late one week. We are', 'to': 'a week late. We are', 'why': 'x', 'node': None}])
        body, st = self.mark({'type': 'email', 'text': EMAIL}, reply=odd)
        self.assertEqual((st, [f['to'] for f in body['result']['fixes']]), (200, ['writing to tell you']))
        self.assertEqual([x['text'] for x in nx.cards(self.c, 1, f='mistake')['items']], ['writing to tell you'])
        long_text = 'I think that ' + 'my friends and I ' * 12 + 'goes to the park every weekend.'
        far = {'from': long_text[:-1], 'to': long_text[:-1].replace('goes', 'go'), 'why': 'x', 'node': None}  # over 160 characters
        self.assertEqual(ws._fixes([far, {'from': 'goes to the park', 'to': 'go to the park'}], long_text, set()),
                         [{'from': 'goes to the park', 'to': 'go to the park', 'why': '—', 'node': None}])

    def test_three_at_most_go_into_the_mistake_book(self):
        # the page shows every fix; 错题本 takes the first three of a piece (B7 12-01), and the page says so
        more = dict(REPLY, fixes=REPLY['fixes'][:3] + [{'from': 'very sorry about this', 'to': 'very sorry for this', 'why': 'sorry for', 'node': None}])
        body, st = self.mark({'type': 'email', 'text': EMAIL}, reply=more)
        self.assertEqual((st, len(body['result']['fixes'])), (200, 4))
        self.assertEqual(sorted(x['text'] for x in nx.cards(self.c, 1, f='mistake')['items']), ['a week late', 'next Monday', 'writing to tell you'])
        page = (SRC / '49-write.js').read_text(encoding='utf-8')
        self.assertIn("${fixes.length > 3 ? '前 3 处已经放进错题本' : '这些已经放进错题本'}", page)
        self.assertIn('别贴别人的电话、地址、身份证号和公司的保密内容', page)  # under the box: what not to paste (D2 12-01)

    def test_the_corrections_go_into_the_mistake_book(self):
        body, st = self.mark({'type': 'email', 'text': EMAIL})
        self.assertEqual(st, 200, body)
        cards = nx.cards(self.c, 1, f='mistake')['items']
        self.assertEqual(sorted(x['text'] for x in cards), ['a week late', 'next Monday', 'writing to tell you'])
        row = self.c.execute("SELECT skill, context, extra FROM next_cards WHERE text='next Monday'").fetchone()
        extra = json.loads(row['extra'])
        self.assertEqual((row['skill'], extra['kind'], extra['rid'], extra['from']), ('writing', 'write', body['request_id'], 'on next Monday'))
        self.assertEqual(row['context'], 'We are very sorry about this and we will send the goods on next Monday.')  # the sentence, not the email
        self.assertFalse(self.c.execute("SELECT 1 FROM next_cards WHERE text='something'").fetchone())  # not in the text: not a mistake
        # a retry of the same request is the same answer and files nothing again; the score is a writing event
        self.n -= 1
        again, st = self.mark({'type': 'email', 'text': EMAIL})
        self.assertTrue(again.get('replayed')); self.assertEqual(len(nx.cards(self.c, 1, f='mistake')['items']), 3)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE skill='writing' AND kind='write'").fetchone()[0], 1)

    def test_each_marking_is_one_of_the_days_ai_uses(self):
        import ai_quota
        for _ in range(2):
            self.assertEqual(self.mark({'type': 'email', 'text': EMAIL})[1], 200)
        kinds = {k['kind']: k['count'] for k in ai_quota.today(self.c, 1)['by_kind']}
        self.assertEqual(kinds.get('next-writing'), 2)
        self.assertEqual(ai_quota.NAMES['next-writing'][0], '写作和邮件批改')
        with patch.dict(os.environ, {'FLOW_AI_USER_DAILY_LIMIT': '2'}):
            body, st = self.mark({'type': 'email', 'text': EMAIL})
        self.assertEqual(st, 429, body); self.assertEqual(len(self.seen), 2)  # the day's share is used: no model call

    def test_too_much_or_too_little_is_refused_before_the_model(self):
        long_words = 'word ' * 601
        for data in ({'type': 'email', 'text': long_words}, {'type': 'free', 'text': 'a' * 4001 + ' b c d e f g h i j'},
                     {'type': 'cet', 'text': 'Too short to mark.'}, {'type': 'poem', 'text': EMAIL}, {'type': 'email', 'text': 5},
                     {'type': 'email', 'text': EMAIL, 'task': '要' * 601}):
            body, st = self.mark(data)
            self.assertEqual(st, 400, (data, body))
        self.assertEqual(self.seen, [])
        ui_lang.use('en')
        self.assertEqual(ui_lang.answer(self.mark({'type': 'email', 'text': long_words})[0]), {'error': 'Up to 600 English words (4000 characters)'})

    def test_an_english_page_gets_english_explanations(self):
        ui_lang.use('en')
        body, st = self.mark({'type': 'email', 'text': EMAIL})
        self.assertEqual(st, 200, body)
        self.assertEqual(body['result']['lang'], 'en')
        system, user = self.seen[0][0]['content'], self.seen[0][1]['content']
        self.assertTrue(system.endswith(ai_lang.TAIL)); self.assertIn('"why":"简短英文原因"', system); self.assertIn('两三句英文总评', system)
        import ai_routes
        with ai_routes.task('next-writing'):  # next-writing is an explained task: the last line in English too
            self.assertTrue(ai_lang.last(self.seen[0])[-1]['content'].endswith(ai_lang.LAST))
        ui_lang.use(None)
        self.seen.clear()
        self.mark({'type': 'email', 'text': EMAIL})
        self.assertNotIn('讲解语言：英文', json.dumps(self.seen[0], ensure_ascii=False))
        self.assertIn('两三句中文总评', self.seen[0][0]['content'])

    def test_the_route_is_an_ai_path_behind_the_age_gate(self):
        import privacy_service as pv, ai_routes
        self.assertIn('/api/next/writing', nx.AI_PATHS); self.assertIn('/api/next/writing', pv.GUARDED)
        self.assertIn('next-writing', ai_lang.EXPLAINED); self.assertIn('next-writing', ai_routes.LABEL)

    def test_the_record_in_practice_history_reopens_the_feedback(self):
        body, st = self.mark({'type': 'email', 'text': EMAIL})
        self.assertEqual(st, 200, body)
        self.mark({'type': 'cet', 'text': 'Reading is important for students. ' * 12,
                   'request_id': 'writing-cet-01'}, {**REPLY, 'email': None, 'scores': {'content': 3, 'organization': 3, 'accuracy': 3, 'range': 3}})
        items = hs.listing(self.c, 1, {})[0]['items']
        self.assertEqual([(x['kind'], x['type'], x['title']) for x in items], [('write', 'writing', '四六级作文'), ('write', 'writing', '工作邮件')])
        self.assertEqual((items[0]['label'], items[0]['score']), ('写作批改', '7–9 分档'))
        self.assertEqual((items[1]['score'], items[1]['note']), ('13/20', '改了 3 处'))
        fold = hs.listing(self.c, 1, {'kind': ['write'], 'pack': ['write-email']})[0]
        self.assertEqual(fold['total'], 1)  # 之前练过 under the email page
        rec, st = hs.one(self.c, 1, items[1]['id'])
        self.assertEqual(st, 200)
        self.assertEqual((rec['result']['corrected'], rec['again']), (body['result']['corrected'], '#/write/email'))
        self.assertEqual(rec['fixes'], {'total': 3, 'kept': 3, 'each': ['kept', 'kept', 'kept']})  # each: 练习记录二期 (B9) says which are in 错题本
        self.assertEqual(hs.source_of(self.c, 1, self.c.execute("SELECT * FROM next_cards WHERE text='next Monday'").fetchone())['id'], items[1]['id'])
        ui_lang.use('en')
        self.assertEqual(hs.listing(self.c, 1, {})[0]['items'][0]['title'], 'CET essay')
        ui_lang.use(None)
        self.assertEqual(hs.delete(self.c, 1, {'id': items[1]['id'], 'mistakes': True}), ({'ok': True, 'mistakes': 3}, 200))


class PageTests(unittest.TestCase):
    def test_speak_and_write_has_the_entry_and_the_page_is_routed(self):
        hub = (SRC / '49-practice.js').read_text(encoding='utf-8')
        group = hub[hub.index("['说和写'"):hub.index("['单词'")]
        self.assertIn("['#/write', '写作批改',", group)
        shell = (SRC / '02-shell.js').read_text(encoding='utf-8')
        self.assertIn("name === 'write') { setNav('practice'); await writeView(", shell)
        page = (SRC / '49-write.js').read_text(encoding='utf-8')
        self.assertIn("api('/api/next/writing'", page); self.assertRegex(page, r'\baiMark\(|\baiScoreNote\(')  # the badge, with the score's sentence
        self.assertEqual(re.findall(r"\['(cet|email|free|zh2en)', '", page), [t for t in ws.TYPES if t not in ws.IELTS])  # 雅思: its own pages
        # what was written keeps its line breaks on the page (the box sends it as typed; the text is shown pre-line)
        self.assertIn('white-space:pre-line', (SRC / '98-write.css').read_text(encoding='utf-8'))
        self.assertIn("r.kind === 'write'", (SRC / '86-history.js').read_text(encoding='utf-8'))  # 练习记录 reopens it


class IeltsPromptTests(Base):
    """雅思写作练习的题目 (ielts/split.md 二 4): read from the content file, listed for the page on the 内测版 only."""
    GOOD2 = {'id': 't2-edu-01', 'task': 2, 'topic': '教育', 'prompt': 'Some people think schools should teach practical skills. To what extent do you agree?'}
    GOOD1 = {'id': 't1-line-01', 'task': 1, 'topic': '交通', 'prompt': 'The graph shows how people in one city travelled to work. Summarise the information.',
             'chart': {'type': 'line', 'title': 'Travel to work', 'unit': '%', 'x': [2010, 2015, 2020],
                       'series': [{'name': 'car', 'values': [50, 42, 30]}, {'name': 'bicycle', 'values': [10, 22, 41.5]}]}}

    def file(self, items):
        f = Path(self.tmp.name) / 'ielts_writing.json'
        f.write_bytes(items if isinstance(items, bytes) else (items if isinstance(items, str) else json.dumps(items)).encode())
        p = patch.object(ws, 'IELTS_FILE', f); p.start(); self.addCleanup(p.stop)
        ws._IELTS['mtime'] = None
        self.addCleanup(ws._IELTS.update, {'mtime': None, 'items': []})

    def on(self):
        p = patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}); p.start(); self.addCleanup(p.stop)
        nx.ielts_use(''); self.addCleanup(nx.ielts_use, '')

    def marking(self, *types):
        """Which of the two IELTS types this server marks (whatever the checkout's writing_service.TYPES has)."""
        keep = {k: v for k, v in ws.TYPES.items() if not k.startswith('ielts')}
        keep.update({t: t for t in types})
        p = patch.dict(ws.TYPES, keep, clear=True); p.start(); self.addCleanup(p.stop)

    def test_the_list_is_there_on_the_beta_only(self):
        self.file([self.GOOD2])
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.ielts_use(''); self.addCleanup(nx.ielts_use, '')
            self.assertEqual(nx.get(self.c, 1, '/api/next/ielts/writing', {})[1], 404)
            self.assertEqual(nx.get(self.c, None, '/api/next/ielts/writing', {})[1], 404)
        self.on()
        r, status = nx.get(self.c, 1, '/api/next/ielts/writing', {})
        self.assertEqual((status, [t['id'] for t in r['tasks']]), (200, ['t2-edu-01']))
        # without an account too (雅思备考 offers 写作 to a guest, who signs in to hand a text in): the questions hold
        # nothing of a learner (the marking is a POST: the server asks for the account before it gets here)
        self.assertEqual(nx.get(self.c, None, '/api/next/ielts/writing', {}), (r, 200))

    def test_no_file_means_nothing_to_practise(self):
        self.on()
        with patch.object(ws, 'IELTS_FILE', Path(self.tmp.name) / 'missing.json'):
            self.assertEqual(nx.get(self.c, 1, '/api/next/ielts/writing', {})[0]['tasks'], [])
        for text in ('{not json', '{"a": 1}', b'\xff\xfe not utf-8'):
            self.file(text)
            self.assertEqual(ws.ielts_prompts(), [])

    def test_the_file_is_read_again_only_when_it_changes(self):
        self.file([self.GOOD2])
        first = ws.ielts_prompts()
        with patch.object(ws.json, 'loads', side_effect=AssertionError('read again')):
            self.assertIs(ws.ielts_prompts(), first)
        ws.IELTS_FILE.write_text(json.dumps([self.GOOD2, self.GOOD1]), encoding='utf-8')
        os.utime(ws.IELTS_FILE, (1, 1))  # another time on it, as a new upload has
        self.assertEqual([t['id'] for t in ws.ielts_prompts()], ['t2-edu-01', 't1-line-01'])

    def test_a_question_carries_its_type_words_minutes_and_chart(self):
        self.file([self.GOOD2, self.GOOD1])
        t2, t1 = ws.ielts_prompts()
        self.assertEqual((t2['type'], t2['min_words'], t2['minutes'], 'chart' in t2), ('ielts2', 250, 40, False))
        self.assertEqual((t1['type'], t1['min_words'], t1['minutes']), ('ielts1', 150, 20))
        self.assertEqual(t1['chart']['x'], ['2010', '2015', '2020'])  # labels, as the page writes them
        self.assertEqual(ws.ielts_prompt('t1-line-01')['chart']['series'][1], {'name': 'bicycle', 'values': [10, 22, 41.5]})
        self.assertIsNone(ws.ielts_prompt('nowhere')); self.assertIsNone(ws.ielts_prompt(None))

    def test_an_entry_that_is_not_whole_is_left_out(self):
        n = iter(range(99))
        chart = lambda **k: {**self.GOOD1, 'id': 'x-%d' % next(n), 'chart': {**self.GOOD1['chart'], **k}}
        bad = [{**self.GOOD1, 'id': 't1-none', 'chart': None},  # a Task 1 with nothing to describe
               chart(type='map'),  # not a chart the page can draw
               chart(series=[{'name': 'car', 'values': [1, 2]}]),  # not a number for every label
               chart(series=[{'name': 'car', 'values': [1, 2, 'many']}]),
               chart(type='pie'),  # a pie has one series
               chart(x=[2010]), chart(x=2010), chart(x='2010'), chart(x=[2010, 2015, True]), chart(x=[2010, 2015, ' 2015 ']),  # the labels: a list, each one once
               chart(series='car'), chart(series=[['car', 1, 2, 3]]),
               chart(series=[{'name': 'Car', 'values': [1, 2, 3]}, {'name': ' car', 'values': [3, 2, 1]}]),  # which of the two would a figure be checked against?
               chart(series=[{'name': 'car', 'values': [1, -2, 3]}]), chart(series=[{'name': 'car', 'values': [1, float('nan'), 3]}]),
               chart(series=[{'name': 'car', 'values': [1, 2, 10 ** 6]}]), chart(series=[{'name': 'car', 'values': [0, 0, 0]}]),  # nothing to draw
               chart(type='pie', series=[{'name': '', 'values': [60, 40, 0]}]),  # a part of nothing
               chart(type='pie', x=list('abcdefg'), series=[{'name': '', 'values': [1] * 7}]),  # more parts than colours
               chart(series=[{'name': 'n%d' % i, 'values': [1, 2, 3]} for i in range(7)]),
               chart(x=list(range(13)), series=[{'name': 'car', 'values': [1] * 13}]),
               {**self.GOOD2, 'id': 't2-list', 'task': [2]}, {**self.GOOD2, 'id': 't2-bool', 'task': True}, {**self.GOOD2, 'id': 't2-long', 'prompt': 'word ' * 200},
               {**self.GOOD2, 'id': 'Bad ID'}, {**self.GOOD2, 'id': 't2-short', 'prompt': 'Too short'},
               {**self.GOOD2, 'id': 't2-task', 'task': 3}, {**self.GOOD2}, 'not an entry']
        self.file([self.GOOD2] + bad + [self.GOOD1])
        self.assertEqual([t['id'] for t in ws.ielts_prompts()], ['t2-edu-01', 't1-line-01'])
        ok = [chart(type='pie', x=['a', 'b'], series=[{'values': [60, 40]}]), chart(type='table', series=[{'name': 'car', 'values': [0, 2.5, 999999]}]),
              chart(type='bar', x=list(range(12)), series=[{'name': 'n%d' % i, 'values': [1] * 12} for i in range(6)])]
        self.file(ok)
        self.assertEqual(len(ws.ielts_prompts()), 3)

    def test_ready_only_when_the_marking_is_on_this_server(self):
        self.file([self.GOOD2]); self.on()
        ready = lambda: nx.get(self.c, 1, '/api/next/ielts/writing', {})[0]['ready']
        self.marking()
        self.assertFalse(ready())
        self.marking('ielts2')
        self.assertFalse(ready())  # one of the two is not enough
        self.marking('ielts1', 'ielts2')
        self.assertTrue(ready())


if __name__ == '__main__':
    unittest.main()
