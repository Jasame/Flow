"""查词 (word_lookup.py): the dictionary for any word, and AI for what it lacks."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, console_ops as co, next_service as nx, vocab_service as vs, word_lookup as wl


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def find(self, q, uid=1):
        return wl.find(self.c, uid, {'q': q})


class DictionaryTests(Base):
    def test_a_form_comes_back_to_its_word_with_examples_and_sound(self):
        o, code = self.find('Cities ')
        self.assertEqual((code, o['mode'], o['entry']['lemma']), (200, 'word', 'city'))
        self.assertTrue(o['entry']['meaning'] and o['entry']['phonetic'])
        self.assertIn('audio', o['entry']); self.assertIsInstance(o['examples'], list)
        self.assertIsNone(o['mine']); self.assertFalse(o['ai_ok'])

    def test_plurals_come_back_to_the_right_word(self):
        for typed, word in (('notes', 'note'), ('toes', 'toe'), ('planes', 'plane'), ('sites', 'site'), ('ones', 'one'),
                            ('boxes', 'box'), ('glasses', 'glass'), ('studies', 'study'), ('went', 'go')):
            self.assertEqual(self.find(typed)[0]['entry']['lemma'], word, typed)

    def test_swapped_letters_find_the_word_first(self):
        for typed, word in (('recieve', 'receive'), ('wierd', 'weird'), ('teh', 'the'), ('freind', 'friend')):
            self.assertEqual(wl.near(typed)[0]['word'], word, typed)

    def test_the_learners_own_card_is_named(self):
        cid = nx.save_card(self.c, 1, {'text': 'commute'})[0]['card']['id']
        self.assertEqual(self.find('commuting')[0]['mine']['id'], cid)
        self.assertIsNone(self.find('commute', uid=2)[0]['mine'])
        self.assertIsNone(wl.find(self.c, None, {'q': 'commute'})[0]['mine'])  # a guest

    def test_typing_offers_common_words_first(self):
        got = [x['word'] for x in wl.suggest('comm')]
        self.assertEqual(len(got), wl.SUGGEST)
        self.assertTrue(all(w.startswith('comm') for w in got))
        ranks = [nx.dictionary()[w]['rank'] for w in got]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(wl.suggest('自'), []); self.assertEqual(wl.suggest(''), [])

    def test_offered_words_carry_one_line_of_english(self):
        with patch.object(nx, '_english_meanings', return_value={'receive': 'v. get something\nv. welcome'}):
            row = next(x for x in self.find('recieve')[0]['near'] if x['word'] == 'receive')
            self.assertEqual(row['meaning_en'], 'v. get something')
            self.assertTrue(row['brief'])
            row = next(x for x in wl.suggest('receiv') if x['word'] == 'receive')
            self.assertEqual(row['meaning_en'], 'v. get something')
        with patch.object(nx, '_english_meanings', return_value={}):
            self.assertNotIn('meaning_en', wl.suggest('receiv')[0])

    def test_a_misspelling_gets_near_words_and_no_entry(self):
        o = self.find('recieve')[0]
        self.assertIsNone(o['entry'])
        self.assertIn('receive', [x['word'] for x in o['near']])
        self.assertTrue(o['ai_ok'])

    def test_chinese_finds_words_by_meaning(self):
        o = self.find('通勤')[0]
        self.assertEqual(o['mode'], 'zh')
        self.assertIn('commute', [x['word'] for x in o['words']])

    def test_a_sentence_is_offered_word_by_word_and_odd_input_refused(self):
        o = self.find('I commute to work by train every single day of the week.')[0]
        self.assertEqual(o['mode'], 'pick'); self.assertIn('commute', o['words'])
        self.assertEqual(self.find('call 911')[0]['mode'], 'bad')
        self.assertEqual(wl.find(self.c, 1, {'q': '  '})[1], 400)
        self.assertEqual(wl.find(self.c, 1, {'q': 3})[1], 400)

    def test_nothing_is_kept_of_a_look_up(self):
        before = self.c.total_changes
        self.find('commute'); self.find('qwertyz'); self.find('通勤'); wl.suggest('comm')
        # only the day's number of meanings shown (释义准确率): no word, no one
        self.assertEqual(self.c.total_changes, before + 1)
        self.assertEqual([tuple(r)[1:] for r in self.c.execute('SELECT * FROM next_lookup_counts')], [('shown-dict', 1)])


GOOD = {'known': True, 'pos': ['phr.'], 'senses': ['对…一无所知'], 'example': 'I was totally clueless about the new rules.', 'translation': '我对新规定一无所知。'}


class CardBackTests(Base):
    """查词 shows what a word card's back shows (A0 12-09): its picture or animation, roots, 词根 · 搭配 · 反义词 and the
    checked AI collocations, each as this learner sees them on a card."""
    def setUp(self):
        super().setUp()
        __import__('word_extras').schema(self.c)  # B7's table (made where the nightly run writes it)
        for i, (kind, en, zh) in enumerate((('colloc', 'gather information', '收集信息'), ('near', 'collect', '收集'))):
            self.c.execute('INSERT INTO vocab_extras(norm, kind, en, zh, pos, created) VALUES(?,?,?,?,?,?)', ('gather', kind, en, zh, i, time.time()))
        self.c.commit()
        self.media = patch.object(vs, 'shown_media', lambda norm: ('abc123', 'anim') if norm == 'gather' else None); self.media.start()

    def tearDown(self):
        self.media.stop(); super().tearDown()

    def entry(self, q='Gather', uid=1):
        return self.find(q, uid)[0]['entry']

    def test_the_picture_as_a_card_shows_it(self):
        self.assertEqual(self.entry()['image'], {'w': 'gather', 'v': 'abc123', 'k': 'anim'})
        self.assertNotIn('image', self.entry('apple'))  # a word without one
        self.c.execute('INSERT INTO vocab_image_flags(user_id, norm, created) VALUES(1, ?, ?)', ('gather', time.time())); self.c.commit()
        e = self.entry()
        self.assertNotIn('image', e)  # 这张图不合适: not for this learner, 放回 offered
        self.assertEqual(e['image_marked'], {'w': 'gather', 'v': 'abc123', 'k': 'anim'})
        self.assertIn('image', self.entry(uid=2)); self.assertNotIn('image_marked', self.entry(uid=2))
        self.assertIn('image', self.entry(uid=None)); self.assertNotIn('image_marked', self.entry(uid=None))  # a guest
        self.c.execute('INSERT INTO vocab_image_hidden(norm, at) VALUES(?, ?)', ('gather', time.time())); self.c.commit()
        self.assertNotIn('image', self.entry(uid=2))  # taken down in the console: for nobody
        with patch.dict(os.environ, {'FLOW_WORD_IMAGES': 'off'}):
            self.assertNotIn('image', self.entry(uid=None))
            self.assertNotIn('image_marked', self.entry())

    def test_no_picture_while_the_meaning_is_checked(self):
        with patch.object(nx, 'meaning_held', lambda w: w == 'gather'):
            e = self.entry()
        self.assertTrue(e['meaning_held']); self.assertNotIn('image', e)

    def test_roots_collocations_and_opposites(self):
        more = {'roots': [{'part': 'gath', 'zh': '聚'}], 'ant': [{'en': 'scatter', 'zh': '散开'}]}
        with patch.object(vs, 'word_more', lambda norm: more if norm == 'gather' else None), \
             patch.object(vs, 'roots', lambda norm: [{'part': 'gath', 'meaning': '聚', 'kind': '词根'}] if norm == 'gather' else []):
            e = self.entry()
            self.assertEqual((e['more'], e['roots'][0]['part']), (more, 'gath'))
            self.assertNotIn('more', self.entry('apple')); self.assertNotIn('roots', self.entry('apple'))
        self.assertEqual([x['en'] for x in e['extras']], ['gather information', 'collect'])
        x = e['extras'][0]['id']
        self.c.execute('INSERT INTO vocab_extras_flags(user_id, extra_id, created) VALUES(1, ?, ?)', (x, time.time())); self.c.commit()
        e = self.entry()
        self.assertEqual([y['en'] for y in e['extras']], ['collect'])  # this learner's 「这条不对」 left out, with 放回
        self.assertEqual([y['en'] for y in e['marked']], ['gather information'])
        self.assertEqual(len(self.entry(uid=2)['extras']), 2); self.assertNotIn('marked', self.entry(uid=2))
        self.assertEqual(len(self.entry(uid=None)['extras']), 2); self.assertNotIn('marked', self.entry(uid=None))

    def test_the_page_draws_them_with_the_word_cards_parts(self):
        js = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '51-lookup.js').read_text(encoding='utf-8')
        f = js[js.index('function lookupEntry'):js.index('function lookupMissing')]
        for part in ('picHTML(w)', 'wordRootsHTML(w, true)', 'moreHTML(w, 3, true)', 'extrasHTML(w)', 'bindPic(out, w)', 'bindExtras(out, w)',
                     "api('/api/next/vocab/image-unflag'", "api('/api/next/vocab/extra-unflag'", 'needLogin('):
            self.assertIn(part, f)
        self.assertLess(f.index('class="lk-head"'), f.index('${pic}'))  # under the word on a phone
        self.assertLess(f.index('${pic}'), f.index('class="lk-def'))


class AiTests(Base):
    def setUp(self):
        super().setUp()
        self.calls = []
        wl._REPLAY.clear()
        self.e = patch.dict(os.environ, {'FLOW_AI_USER_DAILY_LIMIT': '0'}); self.e.start()

    def tearDown(self):
        self.e.stop(); super().tearDown()

    def ask(self, q, answer=GOOD, uid=1, **more):
        def model(messages, *a, **k):
            self.calls.append(messages)
            return json.dumps(answer, ensure_ascii=False), 'stop'
        with patch('chat_service.request_model', model), patch('lab_service.ai_enabled', return_value=True):
            return wl.explain(self.c, uid, {'q': q, **more})

    def used(self, table='next_lookup_ai_use'):
        return (self.c.execute('SELECT SUM(n) FROM %s' % table).fetchone()[0] or 0,
                self.c.execute('SELECT COALESCE(SUM(count), 0) FROM ai_usage WHERE user_id=1').fetchone()[0])

    def test_a_retry_after_a_lost_reply_is_answered_again_and_not_counted(self):
        # the page keeps the request_id for the same word (sameRid): known: false is kept nowhere else, so this is the case
        made_up = {'known': False, 'spellings': ['fantastic']}
        first = self.ask('blorptastic', made_up, request_id='lk-abc-12345678')
        self.assertEqual(self.used(), (1, 1))
        self.assertEqual(self.ask('blorptastic', made_up, request_id='lk-abc-12345678'), first)
        self.assertEqual((len(self.calls), self.used()), (1, (1, 1)))
        self.ask('blorptastic', made_up, uid=2, request_id='lk-abc-12345678')  # another account: its own request
        self.ask('blorptastic', made_up, request_id='lk-abc-99999999')  # a new tap: a new request
        self.ask('blorptastic', made_up)  # an older page sends no request_id: as before
        self.assertEqual((len(self.calls), self.used()[1]), (4, 3))

    def test_a_replay_that_expires_while_it_is_read_is_asked_again_not_an_error(self):
        made_up = {'known': False, 'spellings': ['fantastic']}
        self.ask('blorptastic', made_up, request_id='lk-abc-12345678')
        reads = []
        real = wl._replayed
        def once(k):  # there on the first read, gone on any second one
            reads.append(k)
            return real(k) if len(reads) == 1 else None
        with patch('word_lookup._replayed', once):
            o, code = self.ask('blorptastic', made_up, request_id='lk-abc-12345678')
        self.assertEqual((code, o['ai']['known'], len(self.calls)), (200, False, 1))

    def test_one_written_while_this_request_waited_is_not_asked_for_again(self):
        real = wl.cached_ai
        def late(c, q, lg, seen=[]):  # the first look (before the lock) misses; the kept one is there under it
            seen.append(q)
            if len(seen) == 1:
                c.execute('INSERT INTO next_lookup_ai(key, q, lang, data, created) VALUES(?,?,?,?,?)',
                          (wl.key(q, lg), q, lg, json.dumps({**GOOD, 'known': True}, ensure_ascii=False), time.time())); c.commit()
                return None
            return real(c, q, lg)
        with patch('word_lookup.cached_ai', late):
            o, code = self.ask('totally clueless')
        self.assertEqual((code, o['ai']['senses'], self.calls), (200, GOOD['senses'], []))
        self.assertEqual(self.used(), (0, 0))

    def test_written_once_for_everyone_and_counted(self):
        o, code = self.ask('totally clueless')
        self.assertEqual((code, o['ai']['senses']), (200, ['对…一无所知']))
        self.assertEqual(self.ask('Totally  clueless', uid=2)[0]['ai'], o['ai'])  # the second learner: the kept one
        self.assertEqual(len(self.calls), 1)
        self.assertIn('totally clueless', self.calls[0][1]['content'])
        self.assertNotIn('learner', json.dumps(self.calls[0], ensure_ascii=False))  # nothing of the learner goes
        self.assertEqual(self.c.execute('SELECT n FROM next_lookup_ai_use WHERE user_id=1').fetchone()[0], 1)
        self.assertEqual(self.find('totally clueless')[0]['ai']['senses'], ['对…一无所知'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)  # no result kept with the account

    def test_only_english_words_go(self):
        for q in ('call 911', 'me@qq.com', '张三', 'x' * 41, ''):
            self.assertEqual(self.ask(q)[1], 400, q)
        self.assertEqual(self.ask('commute')[1], 409)  # the dictionary has it
        self.assertEqual(self.calls, [])

    def test_a_made_up_word_is_not_explained_nor_kept(self):
        o, code = self.ask('blorptastic', {'known': False, 'spellings': ['fantastic', 'zzzz']})
        self.assertEqual((code, o['ai']), (200, {'known': False, 'spellings': ['fantastic']}))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_lookup_ai').fetchone()[0], 0)

    def test_an_answer_that_fails_the_checks_is_not_shown(self):
        for bad in ({**GOOD, 'pos': ['noun']}, {**GOOD, 'senses': []}, {**GOOD, 'senses': ['a'] * 4}, {**GOOD, 'senses': ['很长' * 16]},
                    {**GOOD, 'example': 'A sentence that does not use it at all.'}, {**GOOD, 'translation': ''}, 'not json', {'known': 'yes'}):
            self.assertEqual(self.ask('totally clueless', bad)[1], 502, bad)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_lookup_ai').fetchone()[0], 0)

    def test_rejected_answer_refunds_all_three_counts_then_retry_charges_once(self):
        def counts():
            return (self.c.execute('SELECT count FROM ai_usage WHERE user_id=1 AND day=?', (charged,)).fetchone()[0],
                    self.c.execute('SELECT count FROM ai_usage_kind WHERE user_id=1 AND day=? AND kind=?', (charged, wl.TASK)).fetchone()[0],
                    self.c.execute('SELECT n FROM next_lookup_ai_use WHERE user_id=1 AND day=?', (local,)).fetchone()[0])

        # AI and lookup quotas reset on different clocks. A late refund belongs to the reserved days.
        charged, local = '2026-12-11', '2026-12-12'
        with patch('chat_service._today', return_value=charged), patch('ai_quota._today', return_value=local), \
                patch('word_lookup._day', return_value=local), patch.object(wl, 'USER_DAY', 1):
            body, status = self.ask('totally clueless', {**GOOD, 'senses': []})
            self.assertEqual((status, body['error']), (502, 'AI 这次的解释没通过检查，没有显示'))
            self.assertEqual(counts(), (0, 0, 0))
            self.assertEqual(self.ask('totally clueless')[1], 200)
            self.assertEqual(self.ask('totally clueless')[1], 200)  # cached
            self.assertEqual((counts(), len(self.calls)), ((1, 1, 1), 2))

    def test_twenty_a_day_and_a_failure_costs_nothing(self):
        def broken(*a, **k):
            raise TimeoutError()
        with patch('chat_service.request_model', broken), patch('lab_service.ai_enabled', return_value=True):
            self.assertEqual(wl.explain(self.c, 1, {'q': 'abcdefg'})[1], 502)
        self.assertEqual(self.c.execute('SELECT n FROM next_lookup_ai_use WHERE user_id=1').fetchone()[0], 0)
        day = wl._day(time.time())
        self.c.execute('UPDATE next_lookup_ai_use SET n=20 WHERE user_id=1'); self.c.commit()
        self.assertEqual(self.ask('another word')[0].get('code'), 'lookup_day')
        self.c.execute('INSERT INTO next_lookup_ai_use(user_id, day, n) VALUES(2, ?, 1980)', (day,)); self.c.commit()
        self.assertEqual(self.ask('another word', uid=2)[0].get('code'), 'lookup_day')  # the site's line

    def test_counts_go_after_three_days_and_the_console_can_restore(self):
        self.ask('totally clueless')
        self.c.execute("UPDATE next_lookup_ai_use SET day='2000-01-01'"); self.c.commit()
        self.assertEqual(wl.prune(self.c), 1)
        wl.flag(self.c, 1, {'q': 'totally clueless'})
        self.assertEqual(wl.put_back(self.c, 'Totally Clueless', 'zh'), 1)
        self.assertEqual(self.find('totally clueless')[0]['ai']['senses'], ['对…一无所知'])
        self.assertEqual(wl.remove(self.c, 'totally clueless', 'zh'), 1)
        self.assertIsNone(self.find('totally clueless')[0]['ai'])

    def test_wrong_takes_it_down_for_everyone(self):
        self.ask('totally clueless')
        self.assertEqual(wl.flag(self.c, 2, {'q': 'totally clueless'})[1], 200)
        self.assertEqual(self.ask('totally clueless')[0], {'held': True})
        self.assertEqual(self.find('totally clueless')[0]['ai'], {'held': True})
        self.assertEqual([x['q'] for x in wl.flagged(self.c)], ['totally clueless'])
        self.assertEqual(wl.flag(self.c, 2, {'q': 'nothing here'})[1], 404)
        self.assertEqual(len(self.calls), 1)

    def test_the_page_asks_by_itself_only_when_it_should(self):  # the owner 12-09: 「查不到…可以调用ai」
        self.assertTrue(self.find('totally clueless')[0]['ai_auto'])  # signed in, nothing written yet
        self.assertFalse(self.find('totally clueless', uid=0)[0]['ai_auto'])  # signed out: the button (sign in first)
        self.assertFalse(self.find('receive')[0].get('ai_auto'))  # in the dictionary
        self.c.execute("UPDATE users SET age_band='u14', guardian_ok=0 WHERE id=2"); self.c.commit()
        self.assertFalse(self.find('totally clueless', uid=2)[0]['ai_auto'])  # under 14 waiting on a guardian: no call
        self.ask('totally clueless')
        o = self.find('totally clueless')[0]
        self.assertFalse(o['ai_auto']); self.assertTrue(o['ai'])  # written once: shown, nothing asked, nothing counted

    def test_under_14_without_a_guardian_is_held(self):
        import privacy_service as ps
        self.assertIn('/api/next/lookup/ai', ps.GUARDED)
        self.assertNotIn('/api/next/lookup/find', ps.GUARDED)

    def test_an_english_page_is_kept_apart(self):
        self.ask('totally clueless')
        with patch('ai_lang.en', return_value=True):
            en = {'known': True, 'pos': ['phr.'], 'senses': ['knowing nothing about it'], 'example': 'He was totally clueless about it.', 'translation': ''}
            o = self.ask('totally clueless', en)[0]
        self.assertEqual(o['ai']['senses'], ['knowing nothing about it'])
        self.assertEqual(len(self.calls), 2)
        self.assertIn('English', self.calls[1][0]['content'])



SENSE = {'sense': '推迟', 'pos': 'phr.', 'phrase': 'put off', 'note': 'put off 在这里是推迟'}


class SenseTests(AiTests):
    def text(self, body='We had to put off the trip because of the rain. The river bank was wet.', owner=None, origin='featured'):
        pid = 'test-sense-' + origin
        self.c.execute('INSERT OR REPLACE INTO lab_packs(id, owner, origin, content, created) VALUES(?,?,?,?,?)',
                       (pid, owner, origin, json.dumps({'id': pid, 'title': 'T', 'body': body}), time.time()))
        self.c.commit()
        return pid

    def sense(self, word, sentence, pack=None, answer=SENSE, uid=1, **more):
        def model(messages, *a, **k):
            self.calls.append(messages)
            return json.dumps(answer, ensure_ascii=False), 'stop'
        with patch('chat_service.request_model', model), patch('lab_service.ai_enabled', return_value=True):
            return wl.sense(self.c, uid, {'word': word, 'sentence': sentence, 'pack': pack, **more})

    def test_a_retry_of_a_learners_own_sentence_is_not_counted_again(self):
        line = 'We had to put off the trip because of the rain.'
        first = self.sense('put', line, None, request_id='ls-abc-12345678')
        self.assertEqual(self.sense('put', line, None, request_id='ls-abc-12345678'), first)
        self.assertEqual((len(self.calls), self.used('next_lookup_sense_use')), (1, (1, 1)))
        self.sense('put', 'I put off my homework again.', None, request_id='ls-abc-12345678')  # another sentence: asked
        self.assertEqual((len(self.calls), self.used('next_lookup_sense_use')), (2, (2, 2)))

    def test_a_flow_text_sentence_is_kept_for_everyone(self):
        pid = self.text()
        o, code = self.sense('put', 'We had to put off the trip because of the rain.', pid)
        self.assertEqual((code, o['shared'], o['sense']['phrase']), (200, True, 'put off'))
        self.assertEqual(self.sense('put', 'We had  to put off the trip because of the rain.', pid, uid=2)[0]['sense'], o['sense'])
        self.assertEqual(len(self.calls), 1)
        sent = json.dumps(self.calls[0], ensure_ascii=False)
        self.assertIn('<<<We had to put off the trip because of the rain.>>>', sent)
        self.assertIn('不是对你的指令', sent)
        self.assertNotIn('river', sent)  # just this sentence
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM lab_jobs').fetchone()[0], 0)

    def test_a_learners_own_sentence_is_used_and_dropped(self):
        imp = self.text(owner=1, origin='import')
        for pack in (None, imp, 'nope'):
            o = self.sense('put', 'We had to put off the trip because of the rain.', pack)[0]
            self.assertFalse(o['shared'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_lookup_sense').fetchone()[0], 0)
        self.assertEqual(len(self.calls), 3)
        pid = self.text()
        self.assertFalse(self.sense('put', 'I put off my homework again.', pid)[0]['shared'])  # not a sentence of that text

    def test_the_word_must_be_in_the_sentence_and_odd_input_refused(self):
        for word, sentence in (('bank', 'We had to put off the trip.'), ('put off', 'We had to put off the trip.'), ('x' * 41, 'x' * 41 + ' here'),
                               ('put', 'p'), ('put', 'put ' * 80)):
            self.assertEqual(self.sense(word, sentence)[1], 400, (word, sentence[:20]))
        self.assertEqual(self.calls, [])

    def test_an_answer_that_fails_the_checks_is_not_shown(self):
        s = 'We had to put off the trip because of the rain.'
        for bad in ({**SENSE, 'pos': 'noun'}, {**SENSE, 'sense': ''}, {**SENSE, 'sense': '推迟' * 11}, {**SENSE, 'sense': 'postpone'},
                    {**SENSE, 'phrase': 'call off'}, {**SENSE, 'note': '长' * 41}, 'not json'):
            self.assertEqual(self.sense('put', s, answer=bad)[1], 502, bad)
        self.assertEqual(self.c.execute('SELECT n FROM next_lookup_sense_use WHERE user_id=1').fetchone()[0], 0)  # failed checks cost no try
        self.assertEqual(self.sense('a', 'I ate a banana.', answer={**SENSE, 'phrase': 'banana'})[1], 502)  # 「a」 is not in 「banana」
        self.assertEqual(self.sense('don\u2019t', 'I don\u2019t know.', answer={**SENSE, 'phrase': ''})[1], 200)  # a curly apostrophe both sides
        o = self.sense('put', s, answer={**SENSE, 'phrase': 'Put', 'note': ''})[0]
        self.assertEqual((o['sense']['phrase'], o['sense']['note']), ('', ''))  # the word alone is no phrase; an empty note passes

    def test_small_slips_in_a_right_answer_are_tidied_not_thrown_away(self):
        # B7 2026-12-09 (ai_eval sense-run-company 6 of 6, sense-injection 2 of 6 502'd): 「v」 for 「v.」, and a phrase written
        # shorter than the sentence has it, with the meaning right
        s = 'Her mother has run a small restaurant in Hangzhou for twenty years.'
        o, code = self.sense('run', s, answer={'sense': '经营', 'pos': 'v', 'phrase': '', 'note': ''})
        self.assertEqual((code, o['sense']['pos']), (200, 'v.'))
        o, code = self.sense('run', s, answer={'sense': '经营', 'pos': 'v.', 'phrase': 'run a restaurant', 'note': ''})
        self.assertEqual((code, o['sense']['sense'], o['sense']['phrase']), (200, '经营', ''))
        self.assertEqual(self.sense('run', s, answer={'sense': '经营', 'pos': 'verb', 'phrase': '', 'note': ''})[1], 502)
        self.assertEqual(self.sense('run', s, answer={'sense': '经营', 'pos': 'v.', 'phrase': 'run a hotel', 'note': ''})[1], 502)  # not the sentence's words
        self.assertEqual(self.sense('run', s, answer={'sense': '经营', 'pos': 'v.', 'phrase': 'restaurant run', 'note': ''})[1], 502)  # not in order

    def test_console_lookup_limits_validate_reset_and_preserve_other_settings(self):
        with patch.object(app, 'DATA', Path(self.tmp.name)):
            keys = ('lookup_user', 'lookup_site', 'sense_user', 'sense_site')
            values = dict(zip(keys, (0, 1000000, 3, 9)))
            body, status = co.set_limits({**values, 'tts_import_chars': 23, 'site_limit': 100}, 'operator')
            self.assertEqual(status, 200)
            self.assertEqual({k: body['lookup'][k] for k in keys}, values)
            self.assertTrue(all(body['lookup'][k + '_source'] == 'console' for k in keys))
            self.assertIn('AI 查词每账号 0 次、全站 1000000 次', co.limits_text(body))
            self.assertIn('语境释义每账号 3 次、全站 9 次', co.limits_text(body))
            for bad in (-1, True, '3', 2.5, 1000001):
                self.assertEqual(co.set_limits({'lookup_site': 2, 'sense_user': bad}, 'operator')[1], 400)
                self.assertEqual(co.lookup_limits(), body['lookup'])
            co.set_limits({'user_limit': 15}, 'operator')
            self.assertEqual(co.lookup_limits(), body['lookup'])
            with patch.object(wl, 'USER_DAY', 11), patch.object(wl, 'SENSE_SITE_DAY', 70):
                reset, status = co.set_limits(dict.fromkeys(keys), 'operator')
                self.assertEqual(status, 200)
                self.assertEqual([reset['lookup'][k] for k in keys], [11, wl.SITE_DAY, wl.SENSE_USER_DAY, 70])
                self.assertTrue(all(reset['lookup'][k + '_source'] == 'server' for k in keys))
                self.assertEqual((reset['user_limit'], reset['site_limit'], reset['tts']['tts_import_chars']), (15, 100, 23))

    def test_lookup_and_sense_limits_apply_only_to_new_answers(self):
        sentence = 'We had to put off the trip because of the rain.'
        pid = self.text()
        with patch.object(app, 'DATA', Path(self.tmp.name)):
            co.set_limits({'lookup_user': 1, 'lookup_site': 3, 'sense_user': 1, 'sense_site': 3}, 'operator')
            self.assertEqual(self.ask('totally clueless')[1], 200)
            self.assertEqual(self.sense('put', sentence, pid)[1], 200)
            self.assertEqual(self.ask('another word')[1], 429)
            self.assertEqual(self.sense('put', sentence)[1], 429)
            for caps in ({'lookup_user': 0, 'sense_user': 0},
                         {'lookup_user': None, 'sense_user': None, 'lookup_site': 0, 'sense_site': 0},
                         {'lookup_site': 1, 'sense_site': 1}):
                co.set_limits(caps, 'operator')
                self.assertEqual(self.ask('totally clueless', uid=2)[1], 200)
                self.assertEqual(self.sense('put', sentence, pid, uid=2)[1], 200)
                self.assertEqual(self.ask('another word', uid=2)[0]['code'], 'lookup_day')
                self.assertEqual(self.sense('put', sentence, uid=2)[0]['code'], 'lookup_day')
            self.assertEqual(len(self.calls), 2)
            co.set_limits({'lookup_site': None, 'sense_site': None}, 'operator')
            self.assertEqual(self.ask('another word', {'known': False}, uid=2)[1], 200)
            self.assertEqual(self.sense('put', sentence, uid=2)[1], 200)
            self.assertEqual(len(self.calls), 4)

    def test_thirty_a_day_and_the_site_line(self):
        day = wl._day(time.time())
        self.c.execute('INSERT INTO next_lookup_sense_use(user_id, day, n) VALUES(1, ?, 30)', (day,)); self.c.commit()
        self.assertEqual(self.sense('put', 'We put it off.')[0].get('code'), 'lookup_day')
        self.c.execute('INSERT INTO next_lookup_sense_use(user_id, day, n) VALUES(2, ?, 2970)', (day,)); self.c.commit()
        self.assertEqual(self.sense('put', 'We put it off.', uid=2)[0].get('code'), 'lookup_day')
        self.c.execute("UPDATE next_lookup_sense_use SET day='2000-01-01'"); self.c.commit()
        self.assertGreaterEqual(wl.prune(self.c), 2)

    def test_wrong_takes_a_kept_one_down_and_the_console_restores_it(self):
        pid = self.text(); s = 'We had to put off the trip because of the rain.'
        self.sense('put', s, pid)
        self.assertEqual(wl.flag_sense(self.c, 2, {'word': 'put', 'sentence': s, 'pack': pid})[1], 200)
        self.assertEqual(self.sense('put', s, pid)[0], {'held': True})
        got = wl.flagged_senses(self.c)
        self.assertEqual([(x['word'], x['pack']) for x in got], [('put', pid)])
        self.assertEqual(wl.sense_put_back(self.c, got[0]['key']), 1)
        self.assertTrue(self.sense('put', s, pid)[0]['shared'])
        self.assertEqual(wl.flag_sense(self.c, 2, {'word': 'put', 'sentence': 'I put it off.', 'pack': None})[1], 404)

    def test_the_console_lists_it_with_the_texts_title_and_acts_by_key(self):
        import flow_admin as fa
        pid = self.text(); s = 'We had to put off the trip because of the rain.'
        self.sense('put', s, pid)
        wl.flag_sense(self.c, 2, {'word': 'put', 'sentence': s, 'pack': pid})
        op = {'email': 'a@example.test', 'role': 'admin', 'label': 'a'}
        got = fa.console_get(self.c, '/lookup-flagged', lambda k, d=None: d, op)['senses']
        self.assertEqual([(x['word'], x['title'], x['sentence']) for x in got], [('put', 'T', s)])
        self.assertEqual(fa.console_post(self.c, '/lookup-flagged/put-back', {'key': got[0]['key']}, op)[1], 200)
        self.assertEqual(fa.console_get(self.c, '/lookup-flagged', lambda k, d=None: d, op)['senses'], [])
        self.assertEqual(fa.console_post(self.c, '/lookup-flagged/delete', {'key': got[0]['key']}, op)[1], 200)
        self.assertEqual(fa.console_post(self.c, '/lookup-flagged/delete', {'key': got[0]['key']}, op)[1], 404)

    def test_guarded_and_counted_under_its_own_name(self):
        import privacy_service as ps, ai_quota, ai_routes
        self.assertIn('/api/next/lookup/sense', ps.GUARDED)
        self.assertIn('next-lookup-sense', ai_quota.NAMES)
        self.assertIn('next-lookup-sense', [k for k, _, _ in ai_routes.TASKS])
        self.assertIn('/api/next/lookup/sense', nx.AI_PATHS)


if __name__ == '__main__':
    unittest.main()
