import unittest, tempfile, sys, os, re, sqlite3, time, json, base64, datetime
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, fsrs, next_service as nx, vocab_service as vs



def saved_earlier(c, cid):
    """A card saved some time ago: due now (a word saved today waits for tomorrow, next_service.save_card)."""
    c.execute('UPDATE next_cards SET due=created WHERE id=?', (cid,)); c.commit()

class FsrsTests(unittest.TestCase):
    def test_new_item_goes_through_steps_then_grows(self):
        now = 1_800_000_000
        a = fsrs.review({}, 'good', now, rnd=None)
        self.assertEqual((a['state'], a['step'], a['due'] - now), ('learning', 1, 600))
        b = fsrs.review(a, 'good', now + 600, rnd=None)
        self.assertEqual(b['state'], 'review'); self.assertGreaterEqual(b['interval'], 1)
        c = fsrs.review(b, 'good', b['due'], rnd=None)
        self.assertGreater(c['interval'], b['interval']); self.assertGreater(c['stability'], b['stability'])
        d = fsrs.review(c, 'again', c['due'], rnd=None)
        self.assertEqual((d['state'], d['lapses'], d['due'] - c['due']), ('relearning', 1, 600))
        self.assertLess(d['stability'], c['stability'])

    def test_retention_target_changes_interval(self):
        self.assertGreater(fsrs.interval_days(10, 0.8), fsrs.interval_days(10, 0.9))
        self.assertGreater(fsrs.interval_days(10, 0.9), fsrs.interval_days(10, 0.95))
        self.assertEqual(fsrs.interval_days(10, 0.9), 10)  # stability is defined at 90% recall
        self.assertAlmostEqual(fsrs.retrievability(10, 10), 0.9, places=6)

    def test_fuzz_stays_near_interval(self):
        for days in (3, 10, 50, 300):
            for r in (0.0, 0.5, 0.999):
                f = fsrs.fuzz(days, lambda: r)
                self.assertLessEqual(abs(f - days), max(2, days * 0.1)); self.assertGreaterEqual(f, 2)


class VocabTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def age(self, cid, days):
        self.c.execute('UPDATE next_cards SET due=?, last=? WHERE id=?', (time.time() - 1, time.time() - days * 86400, cid)); self.c.commit()

    def test_saved_expression_review_cycle(self):
        cid = nx.save_card(self.c, 1, {'text': 'make the bus'})[0]['card']['id']; saved_earlier(self.c, cid)
        q = vs.queue(self.c, 1); self.assertEqual((q['due'], q['new'], q['items'][0]['mode']), (0, 1, 'recall'))
        r = vs.rate(self.c, 1, {'id': cid, 'rating': 'good', 'mode': 'recall', 'ms': 2300})[0]
        self.assertEqual(r['card']['state'], 'learning'); self.assertEqual(vs.queue(self.c, 1)['items'], [])
        self.c.execute('UPDATE next_cards SET due=0 WHERE id=?', (cid,)); self.c.commit()
        r = vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})[0]['card']; self.assertEqual(r['state'], 'review')
        s1 = r['stability']; self.age(cid, 3)
        r = vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})[0]['card']; self.assertGreater(r['stability'], s1)
        self.age(cid, 10)
        r = vs.rate(self.c, 1, {'id': cid, 'rating': 'again'})[0]['card']
        self.assertEqual((r['state'], r['lapses']), ('relearning', 1))
        self.assertEqual(vs.rate(self.c, 2, {'id': cid, 'rating': 'good'})[1], 404)
        self.assertEqual(vs.rate(self.c, 1, {'id': cid, 'rating': 'meh'})[1], 400)
        self.assertEqual(nx.stats(self.c, 1)['reviews_week'], 4)
        logged = self.c.execute('SELECT mode, ms FROM next_reviews ORDER BY id LIMIT 1').fetchone()
        self.assertEqual((logged['mode'], logged['ms']), ('recall', 2300))

    def test_new_words_of_todays_texts_come_first(self):
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5})[1], 200)
        self.c.execute('DELETE FROM next_cards'); self.c.commit()
        skip = vs._skip_below('core', vs.plan(self.c, 1).get('skip_rank'))
        ahead = [w for _, w in vs._coming('core', set(), skip)][:vs.TEXT_REACH]
        idx = vs.examples_index()[0]
        # a real text as today's (which texts are recommended changes with the day): one with a few of the words ahead
        texts = {}
        for w in ahead:
            for pid, _, form in idx.get(w, ()):
                if form[:1].islower() and not vs._verb_form(w, nx.dictionary()) and w not in texts.setdefault(pid, []):
                    texts[pid].append(w)
        pid, here = max(sorted(texts.items()), key=lambda x: len(x[1]))
        with patch.object(nx, 'home', return_value=[pid]):
            self.assertEqual(vs.introduce(self.c, 1), 5)
        got = [r['norm'] for r in self.c.execute('SELECT norm FROM next_cards ORDER BY id')]
        self.assertEqual(got[:min(5, len(here))], here[:5])
        self.assertEqual(len(nx.home(self.c, 1, picks_only=True)), 3)

    def test_names_and_verb_forms_are_not_taken_early(self):
        idx = {'cart': [('t', 0, 'Carter')], 'saying': [('t', 1, 'saying')], 'running': [('t', 1, 'running')], 'oven': [('t', 2, 'oven')]}
        ahead = [(1, 'apple'), (2, 'cart'), (3, 'saying'), (4, 'running'), (5, 'oven')]
        with patch.object(nx, 'home', return_value=['t']), patch.object(vs, 'examples_index', return_value=(idx, {})):
            self.assertEqual([w for _, w in vs._read_today_first(self.c, 1, ahead, 5)], ['oven', 'apple', 'cart', 'saying', 'running'])

    def test_adding_the_words_does_not_change_todays_texts(self):
        for book, level in (('gre', 'C1'), ('high', 'C1'), ('cet6', 'B2')):
            self.c.execute('DELETE FROM next_cards'); self.c.execute('DELETE FROM next_vocab_plans'); self.c.commit()
            nx.save_profile(self.c, 1, {'level': level, 'goal': 'exam'})
            self.assertEqual(vs.save_plan(self.c, 1, {'book': book, 'daily_new': 20})[1], 200)
            self.c.execute('DELETE FROM next_cards'); self.c.commit()
            before = nx.home(self.c, 1, picks_only=True)
            self.assertGreater(vs.introduce(self.c, 1), 3, book)  # as many as the day's minutes hold
            self.assertEqual(nx.home(self.c, 1, picks_only=True), before, book)

    def test_new_words_keep_the_book_order_without_recommendations(self):
        ahead = [(1, 'a'), (2, 'b')]
        with patch.object(nx, 'home', side_effect=RuntimeError('no')):
            self.assertEqual(vs._read_today_first(self.c, 1, ahead, 5), ahead)

    def test_a_correction_is_asked_in_a_new_sentence_from_the_second_review(self):
        sk = __import__('skills_service')
        again = {'kind': 'zh', 'prompt': '他每天骑车上班。', 'answer': 'He rides a bike to work every day.', 'focus': 'rides'}
        cid = sk.add_mistake(self.c, 1, 'fix', 'He goes', 'fix:he go > he goes', '第三人称单数', 'He go to school.', 'writing', None, None, {'from': 'He go', 'again': again})
        card = lambda: vs.card_out(self.c.execute('SELECT * FROM next_cards WHERE id=?', (cid,)).fetchone(), rich=True, c=self.c)
        try:
            with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
                nx.phase1_use('')
                self.assertNotIn('again', card())  # the first review: the learner's own sentence
                vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
                got = card()
                self.assertEqual(got['again'], {'kind': 'zh', 'prompt': again['prompt'], 'answer': again['answer']})
                self.assertNotIn('again', got['extra'])
                for bad in (None, 'text', {}, {'kind': 'mc', 'prompt': 'p', 'answer': 'a'}, {'kind': 'zh', 'prompt': ' ', 'answer': 'a'},
                            {'kind': 'zh', 'prompt': 'p', 'answer': 3}, {'kind': 'cloze', 'prompt': 'no gap', 'answer': 'goes'},
                            {'kind': 'cloze', 'prompt': 'He ___ home and ___.', 'answer': 'went'},
                            {'kind': 'zh', 'prompt': 'p' * 301, 'answer': 'a'}):
                    self.c.execute('UPDATE next_cards SET extra=? WHERE id=?', (json.dumps({'from': 'He go', 'again': bad}), cid))
                    got = card(); self.assertNotIn('again', got, bad); self.assertNotIn('again', got['extra'])
                self.c.execute('UPDATE next_cards SET extra=? WHERE id=?', (json.dumps({'from': 'He go', 'again': {'kind': 'cloze', 'prompt': 'She ___ (go) home.', 'answer': 'goes'}}), cid))
                self.assertEqual(card()['again']['kind'], 'cloze')
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):  # 正式版: the old sentence, and nothing of the new one is sent
                nx.phase1_use('')
                got = card(); self.assertNotIn('again', got); self.assertNotIn('again', got['extra'])
        finally:
            nx.phase1_use('')

    def test_word_book_plan_daily_new_and_known(self):
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'nope'})[1], 400)
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 7})[1], 200)  # any number from 1 to 200
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 500})[1], 400)
        o = vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})[0]
        self.assertEqual(o['plan']['book'], 'core'); self.assertGreater(o['books'][0]['size'], 1500)
        q = vs.queue(self.c, 1)
        words = [i for i in q['items'] if i['source'] == 'book']
        self.assertEqual(len(words), 5); self.assertEqual(q['new'], 5)
        self.assertTrue(all(i['mode'] == 'recognize' and i['kind'] == 'word' and i['meaning'] for i in words))
        self.assertEqual(len([i for i in vs.queue(self.c, 1)['items'] if i['source'] == 'book']), 5)  # no top-up twice a day
        self.c.execute("UPDATE next_cards SET created=created-86400 WHERE source='book'"); self.c.commit()
        self.assertEqual(vs.introduce(self.c, 1), 0)  # yesterday's five are still unstudied: don't pile up more
        first = words[0]['id']
        self.assertEqual(vs.set_known(self.c, 1, {'id': first})[1], 200)
        self.assertNotIn(first, [i['id'] for i in vs.queue(self.c, 1)['items']])
        o = vs.overview(self.c, 1)
        self.assertEqual(o['mastered'], 1); self.assertEqual(o['book']['started'], 1)  # 已学: studied or known, not merely queued
        self.assertIsNotNone(o['book']['finish']); self.assertGreater(o['book']['skipped'], 100)  # the everyday words of 基础词汇
        self.assertEqual(len(o['forecast']), 7); self.assertEqual(len(o['calendar']), 35)
        self.assertEqual(vs.overview(self.c, 2)['total'], 0)

    def test_examples_audio_and_reading_links(self):
        ex = vs.examples('decision', 'B1')
        self.assertTrue(ex); self.assertTrue(all('decision' in e['text'].lower() for e in ex))
        self.assertEqual(len({e['pack'] for e in ex}), len(ex))
        cid = nx.save_card(self.c, 1, {'text': 'decision', 'context': 'It was a hard decision.'})[0]['card']['id']; saved_earlier(self.c, cid)
        item = vs.queue(self.c, 1)['items'][0]
        self.assertEqual(item['id'], cid); self.assertEqual(item['mode'], 'recognize')
        self.assertTrue(all(e['text'] != 'It was a hard decision.' for e in item['examples']))
        mine = vs.mine_in_text(self.c, 1, 'Two decisions were made. Nothing else.')
        self.assertEqual(mine, [{'form': 'decisions', 'id': cid}])
        self.assertIsNone(vs.met_in_reading(self.c, 1, 'decisions'))  # still new: nothing to bring forward
        self.c.execute("UPDATE next_cards SET state='review', stability=10, difficulty=5, last=?, due=? WHERE id=?",
                       (time.time() - 2 * 86400, time.time() + 8 * 86400, cid)); self.c.commit()
        self.assertTrue(vs.met_in_reading(self.c, 1, 'decisions')['moved'])
        self.assertLessEqual(self.c.execute('SELECT due FROM next_cards WHERE id=?', (cid,)).fetchone()[0], time.time())
        self.assertEqual(vs.queue(self.c, 1)['due'], 1)

    def test_modes_follow_stability(self):
        row = lambda **k: {'kind': 'word', 'context': '', 'text': 'x', 'state': 'review', 'stability': 1, **k}
        self.assertEqual(vs.mode(row(state='new', stability=None)), 'recognize')
        self.assertEqual(vs.mode(row(stability=1)), 'recognize')
        self.assertEqual(vs.mode(row(stability=8)), 'recall')
        self.assertEqual(vs.mode(row(stability=40)), 'spell')
        self.assertEqual(vs.mode(row(kind='phrase', text='make it', context='We can make it.')), 'cloze')

    def test_vocab_test_estimate_corrects_for_guessing(self):
        items = vs.test_items(seed=1)['items']
        self.assertGreaterEqual(len(items), 40)
        fakes = [w for w in items if w in vs.PSEUDO]; self.assertEqual(len(fakes), 6)
        band = {w: k for k in vs.BOOKS for _, w in vs.book_words()[k]}
        honest = {w: band.get(w) in ('core', 'mid') for w in items}
        r = vs.score_test(self.c, None, {'answers': honest})[0]
        sizes = {k: len(vs.book_words()[k]) for k in vs.BOOKS}
        self.assertEqual(r['suggest'], 'high'); self.assertAlmostEqual(r['estimate'], sizes['core'] + sizes['mid'], delta=200)
        self.assertFalse(r['guessing']); self.assertEqual(r['titles']['high'], '高阶词汇')
        r = vs.score_test(self.c, None, {'answers': {w: True for w in items}})[0]
        self.assertTrue(r['guessing']); self.assertEqual(r['estimate'], 0)
        self.assertEqual(vs.score_test(self.c, None, {'answers': {}})[1], 400)

    def test_book_progress_is_what_the_word_page_shows(self):
        self.assertIsNone(vs.book_progress(self.c, 1, 'nope'))
        self.assertEqual(vs.book_progress(self.c, 1, 'cet4'), {'started': 0, 'size': len(vs.book_words()['cet4']), 'skipped': 0})
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5})[1], 200)
        ids = [i['id'] for i in vs.queue(self.c, 1)['items']]
        vs.rate(self.c, 1, {'id': ids[0], 'rating': 'good'}); vs.set_known(self.c, 1, {'id': ids[1]})
        got, shown = vs.book_progress(self.c, 1, 'core'), vs.overview(self.c, 1)['book']
        self.assertEqual(got, {k: shown[k] for k in ('started', 'size', 'skipped')})
        self.assertEqual(got['started'], 2); self.assertGreater(got['skipped'], 100)
        self.assertEqual(vs.book_progress(self.c, 1, 'cet4')['skipped'], 0)  # skipping belongs to the plan's book
        self.assertEqual(vs.book_progress(self.c, 2, 'core')['started'], 0)

    def test_import_words_and_phrases(self):
        r = vs.import_words(self.c, 1, {'text': 'serendipity\nmake ends meet, 中文\nDecisions'})[0]
        self.assertEqual((r['added'], r['skipped']), (3, 0))
        rows = {x['norm']: x for x in self.c.execute('SELECT * FROM next_cards WHERE user_id=1')}
        self.assertEqual(rows['make ends meet']['kind'], 'phrase'); self.assertEqual(rows['serendipity']['source'], 'import')
        self.assertEqual(vs.import_words(self.c, 1, {'text': 'serendipity'})[0]['skipped'], 1)
        self.assertEqual(vs.import_words(self.c, 1, {'text': '只有中文'})[1], 400)

    def test_sm2_cards_migrate_without_losing_progress(self):
        c = sqlite3.connect(':memory:'); c.row_factory = sqlite3.Row
        c.executescript('''CREATE TABLE users(id INTEGER PRIMARY KEY);
CREATE TABLE next_cards(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, text TEXT NOT NULL, norm TEXT NOT NULL, meaning TEXT NOT NULL DEFAULT '',
 context TEXT NOT NULL DEFAULT '', pack TEXT, kind TEXT NOT NULL DEFAULT 'phrase', created REAL NOT NULL, due REAL NOT NULL,
 interval REAL NOT NULL DEFAULT 0, ease REAL NOT NULL DEFAULT 2.5, reps INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0, last REAL);
CREATE TABLE next_reviews(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, card INTEGER NOT NULL, rating TEXT NOT NULL, created REAL NOT NULL);
INSERT INTO next_cards(user_id,text,norm,created,due,interval,ease,reps) VALUES(1,'a','a',0,0,6,2.2,3),(1,'b','b',0,0,0,2.5,0);''')
        vs.schema(c)
        a, b = c.execute('SELECT state, stability, difficulty FROM next_cards ORDER BY id').fetchall()
        self.assertEqual((a['state'], a['stability']), ('review', 6.0)); self.assertGreater(a['difficulty'], 5)
        self.assertEqual((b['state'], b['stability']), ('new', None))
        vs.schema(c)  # running again changes nothing
        self.assertEqual(c.execute('SELECT stability FROM next_cards WHERE id=1').fetchone()[0], 6.0)


if __name__ == '__main__':
    unittest.main()


AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
          'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_AI_AUDIO': '1'}



class BacklogTests(unittest.TestCase):
    """A day of words that can be done: reviews due by the day, new words held back when reviews pile up, estimates
    from the learner's own pace (ux-longterm-audit 1.1, 1.3, 10, 11, 17)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password,email) VALUES(?,?,?)', ('learner', 'h', 'learner@example.test'))
        self.c.commit()
        self.now = datetime.datetime.now(nx.TZ).replace(hour=8, minute=0, second=0, microsecond=0).timestamp()
        self.day = vs._day_start(self.now)

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def card(self, word, state, due):
        self.c.execute("INSERT INTO next_cards(user_id,text,norm,meaning,context,kind,created,due,state,source,stability,difficulty,last) "
                       "VALUES(1,?,?,'',' ','word',?,?,?,'saved',3,5,?)", (word, word, self.now - 9 * 86400, due, state, self.now - 3 * 86400))
        self.c.commit()

    def test_a_review_card_is_due_all_of_its_day_a_learning_step_only_from_its_minute(self):
        self.card('tonight', 'review', self.day + 20 * 3600)      # due this evening: due all day today
        self.card('tomorrow', 'review', self.day + 86400 + 60)     # tomorrow just after midnight: not yet
        self.card('in-ten', 'learning', self.now + 600)            # a learning step ten minutes away: not yet
        self.card('stepped', 'relearning', self.now - 60)          # a step that has come round: due
        self.assertEqual(vs.counts(self.c, 1, self.now)['due'], 2)
        with patch.object(vs.time, 'time', lambda: self.now):
            self.assertEqual(sorted(i['text'] for i in vs.queue(self.c, 1)['items']), ['stepped', 'tonight'])

    def test_new_words_wait_a_day_while_reviews_pile_up(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})
        self.c.execute("DELETE FROM next_cards"); self.c.commit()
        for k in range(16):  # more than 5 x 3 reviews due
            self.card(f'w{k}', 'review', self.now - 3600)
        self.assertEqual(vs.introduce(self.c, 1, self.now), 0)
        n = vs.counts(self.c, 1, self.now)
        self.assertEqual((n['due'], n['new'], n['new_paused']), (16, 0, True))
        self.c.execute("UPDATE next_cards SET known=1"); self.c.commit()  # the reviews done: still none today
        self.assertEqual(vs.introduce(self.c, 1, self.now + 3600), 0)
        self.assertTrue(vs.counts(self.c, 1, self.now + 3600)['new_paused'])
        tomorrow = self.now + 86400
        self.assertEqual(vs.introduce(self.c, 1, tomorrow), 5)
        self.assertFalse(vs.counts(self.c, 1, tomorrow)['new_paused'])
        self.assertEqual(vs.PAUSE_OVER, 3)  # the word page says 「超过每天新词的 3 倍」 (50-words.js)

    def test_a_few_reviews_do_not_hold_back_new_words(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})
        self.c.execute("DELETE FROM next_cards"); self.c.commit()
        for k in range(15):  # exactly 5 x 3: not over
            self.card(f'w{k}', 'review', self.now - 3600)
        self.assertEqual(vs.introduce(self.c, 1, self.now), 5)

    def test_the_estimate_follows_the_learners_own_pace(self):
        self.assertEqual(vs.answer_seconds(self.c, 1, self.now), vs.ANSWER_SECONDS)
        self.assertEqual(vs.minutes_for(100, 20, 9.5), round((100 * 1.2 + 20 * 3) * 9.5 / 60))
        for k in range(30):
            self.c.execute('INSERT INTO next_reviews(user_id,card,rating,created,ms) VALUES(1,1,?,?,5000)', ('good', self.now - k * 60))
        self.c.execute('INSERT INTO next_reviews(user_id,card,rating,created,ms) VALUES(1,1,?,?,600000)', ('good', self.now))  # looked away
        self.c.commit()
        self.assertEqual(vs.answer_seconds(self.c, 1, self.now), 5.0)
        for k in range(40):
            self.card(f'w{k}', 'review', self.now - 3600)
        self.assertEqual(vs.counts(self.c, 1, self.now)['minutes'], vs.minutes_for(40, 0, 5.0))  # 40 x 1.2 x 5 s = 4 min

    def test_the_plan_page_gets_the_same_numbers(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 20, 'retention': 0.9})
        load = vs.overview(self.c, 1)['load']
        self.assertEqual((load['per_review'], load['per_new'], load['answer_seconds']), (1.2, 3, 9.5))
        self.assertEqual(set(load['month_reviews_per_new']), {str(r) for r in vs.RETENTION})
        self.assertEqual(load['month_reviews_per_new']['0.9'], 6)
        # a month in at 20 a day and 90 %: about 120 reviews, half an hour with the new words (the audit simulated 33 minutes)
        self.assertEqual(vs.minutes_for(20 * 6, 20, 9.5), 32)

    def test_a_reminder_for_a_pile_asks_for_the_first_forty(self):
        self.assertTrue(vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})[0]['enabled'])
        at = self.day + 20 * 3600 + 300
        for k in range(120):
            self.card(f'w{k}', 'review', self.now - 3600)
        sent = []
        self.assertEqual(vs.send_reminders(self.c, at, lambda to, sub, text, html=None: sent.append((sub, text, html))), 1)
        sub, text, html = sent[0]
        self.assertIn('先复习最要紧的 40 个', sub); self.assertIn('先复习最要紧的 40 个', text); self.assertIn('先复习最要紧的 40 个', html)
        self.assertNotIn('120', sub + text)
        self.assertIn('做完这些就是很好的一天', text); self.assertNotIn('今天就可以停', text)  # encouraged, not told to stop (2026-11-28)
        self.assertIn(f"约 {vs.minutes_for(40, 0, vs.ANSWER_SECONDS)} 分钟", sub)
        # the card layout (mail_layout): the same words as text and HTML, a button to the review, the way to turn it off
        self.assertIn('去复习：', text); self.assertIn('/?from=remind&k=review#/review', text); self.assertIn('调整计划', text.split('——')[-1])
        self.assertIn('class="fl-btn"', html); self.assertIn('from=remind', html); self.assertIn('#/review', html); self.assertIn('/#/vocab/plan', html)


    def test_a_reminder_goes_as_text_and_the_card_layout(self):
        """Through the real mail function (the outbox in tests): the .txt and the .html beside it, same words."""
        self.assertTrue(vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})[0]['enabled'])
        for k in range(3):
            self.card(f'w{k}', 'review', self.now - 3600)
        box = Path(self.tmp.name) / 'outbox'
        with patch.dict(os.environ, {'FLOW_MAIL_OUTBOX': str(box)}):
            self.assertEqual(vs.send_reminders(self.c, self.day + 20 * 3600 + 300), 1)
        txt = next(box.glob('*.txt')).read_text(encoding='utf-8'); html = next(box.glob('*.html')).read_text(encoding='utf-8')
        self.assertIn('今天有 3 个单词该复习了', txt); self.assertIn('今天有 3 个单词该复习了', html)
        self.assertIn('去复习：', txt); self.assertIn('class="fl-card"', html)
        self.assertIn('learner，你好：', txt)


class Stale:
    """A connection for a request that read before another one wrote (b38, 2026-11-25: 今日 opened at once twice):
    it sees no book words added today and no cards; everything else as it is."""
    def __init__(self, c): self.c = c
    def execute(self, sql, params=()):
        if sql.startswith("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND source='book'"):
            return self.c.execute('SELECT 0')
        if sql.startswith('SELECT norm FROM next_cards WHERE user_id=?') or sql.startswith('SELECT 1 FROM next_cards WHERE user_id=? AND norm=?'):
            return self.c.execute('SELECT 1 WHERE 0')
        return self.c.execute(sql, params)
    def __getattr__(self, k): return getattr(self.c, k)


class ConcurrentWriteTests(unittest.TestCase):
    """Two requests of one learner at once: the second one's insert of a word the first just added is passed over, not a
    500 on UNIQUE(user_id, norm), and today's new words are added once, not twice."""
    setUp, tearDown = BacklogTests.setUp, BacklogTests.tearDown

    def book_cards(self):
        return self.c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=1 AND source='book'").fetchone()[0]

    def test_todays_new_words_are_added_once_when_two_requests_read_at_the_same_time(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})
        self.c.execute('DELETE FROM next_cards'); self.c.commit()
        self.assertEqual(vs.introduce(self.c, 1, self.now), 5)
        self.assertEqual(vs.introduce(Stale(self.c), 1, self.now), 0)  # it read before the first wrote: nothing new, no error
        self.assertEqual(self.book_cards(), 5)
        self.assertEqual(vs.more_new(Stale(self.c), 1, {'n': 5})[0]['added'], 0)  # 再学 10 个 tapped twice: the same, once
        self.assertEqual(self.book_cards(), 5)

    def test_a_word_list_imported_twice_at_once_skips_what_the_other_added(self):
        self.c.execute('DELETE FROM next_cards'); self.c.commit()
        self.assertEqual(vs.import_words(self.c, 1, {'text': 'deadline\ncommute'})[0]['added'], 2)
        r, st = vs.import_words(Stale(self.c), 1, {'text': 'deadline\ncommute\nnegotiate'})
        self.assertEqual((st, r['added'], r['skipped']), (200, 1, 2))


class OnceReminderTests(unittest.TestCase):
    """这次什么时候复习 (a trial student, 2026-11-25): a time today or tomorrow for the next reminder only; the mail goes
    then if there are words and none went that day, and the reminder is back to every day at its hour."""
    setUp, tearDown, card = BacklogTests.setUp, BacklogTests.tearDown, BacklogTests.card

    def mails(self, at):
        sent = []
        n = vs.send_reminders(self.c, at, lambda to, sub, text, html=None: sent.append((to, sub, text)))
        self.assertEqual(n, len(sent))
        self.links = [re.search(r'from=remind&k=(\w+)', t[2]).group(1) for t in sent]  # which reminder brought the visit back
        return n

    def test_a_time_tonight_takes_the_place_of_the_hour_and_then_the_hour_is_back(self):
        vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})
        self.card('w1', 'review', self.now - 3600)
        r, st = vs.set_once(self.c, 1, {'at': self.day + 21 * 3600 + 17}, now=self.now)
        self.assertEqual((st, r['once']), (200, self.day + 21 * 3600))  # to the minute
        self.assertEqual(self.mails(self.day + 20 * 3600 + 300), 0)  # 20:05: not the daily one while a time is chosen
        self.assertEqual(self.mails(self.day + 21 * 3600 + 60), 1)  # 21:01: the chosen time
        self.assertEqual(self.links, ['once'])  # its button says so (?from=remind&k=once)
        self.assertIsNone(vs.reminder(self.c, 1, self.day + 21 * 3600 + 60)['once'])
        self.assertEqual(self.mails(self.day + 21 * 3600 + 600), 0)  # once a day
        self.assertEqual(self.mails(self.day + 86400 + 20 * 3600 + 300), 1)  # tomorrow: every day at 20:00 again
        self.assertEqual(self.links, ['review'])
        mailed = lambda: self.c.execute('SELECT last_sent, last_mailed FROM next_reminders WHERE user_id=1').fetchone()
        tomorrow = datetime.datetime.fromtimestamp(self.day + 86400, nx.TZ).date().isoformat()
        self.assertEqual(tuple(mailed()), (tomorrow, tomorrow))  # a mail went: both say so
        self.c.execute("DELETE FROM next_cards WHERE user_id=1"); self.c.commit()
        self.assertEqual(self.mails(self.day + 2 * 86400 + 20 * 3600 + 300), 0)  # nothing to review: the hour is handled, no mail
        self.assertEqual(tuple(mailed()), (datetime.datetime.fromtimestamp(self.day + 2 * 86400, nx.TZ).date().isoformat(), tomorrow))

    def test_tomorrow_morning_comes_instead_of_tonight_and_that_day_has_no_second_mail(self):
        vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})
        self.card('w1', 'review', self.now - 3600)
        vs.set_once(self.c, 1, {'at': self.day + 86400 + 8 * 3600}, now=self.now)
        self.assertEqual(self.mails(self.day + 20 * 3600 + 300), 0)
        self.assertEqual(self.mails(self.day + 86400 + 8 * 3600 + 60), 1)
        self.assertEqual(self.mails(self.day + 86400 + 20 * 3600 + 300), 0)

    def test_nothing_to_review_at_the_chosen_time_sends_nothing_and_the_hour_still_may(self):
        vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})
        vs.set_once(self.c, 1, {'at': self.day + 12 * 3600}, now=self.now)
        self.assertEqual(self.mails(self.day + 12 * 3600 + 60), 0)
        self.assertIsNone(vs.reminder(self.c, 1, self.day + 12 * 3600 + 60)['once'])  # used up all the same
        self.card('w1', 'review', self.day + 13 * 3600)
        self.assertEqual(self.mails(self.day + 20 * 3600 + 300), 1)

    def test_a_chosen_time_mails_even_without_the_daily_mail_and_a_long_past_one_is_only_cleared(self):
        self.card('w1', 'review', self.now - 3600)
        vs.set_once(self.c, 1, {'at': self.day + 9 * 3600}, now=self.now)
        self.assertFalse(vs.reminder(self.c, 1, self.now)['enabled'])
        self.assertEqual(self.mails(self.day + 9 * 3600 + 60), 1)  # asked for just now: it goes
        vs.set_once(self.c, 1, {'at': self.day + 86400 + 9 * 3600}, now=self.now)
        self.assertEqual(self.mails(self.day + 86400 + 15 * 3600), 0)  # six hours late (the server was down): not now
        self.assertIsNone(vs.reminder(self.c, 1, self.day + 86400 + 15 * 3600)['once'])

    def test_only_today_or_tomorrow_and_none_clears_it(self):
        for at in (self.now + 60, self.now + 3 * 86400, True, 'tonight', [1]):
            self.assertEqual(vs.set_once(self.c, 1, {'at': at}, now=self.now)[1], 400, at)
        vs.set_once(self.c, 1, {'at': self.now + 3600}, now=self.now)
        r, st = vs.set_once(self.c, 1, {'at': None}, now=self.now)
        self.assertEqual((st, r['once'], r['hour']), (200, None, 20))
        r, st = vs.post(self.c, 1, '/api/next/vocab/reminder/once', {'at': time.time() + 7200})  # the route the sheet posts to
        self.assertEqual((st, r['once']), (200, float(int((time.time() + 7200) // 60 * 60))))

    def test_the_calendar_gets_one_event_at_that_time(self):
        at = int(self.day + 86400 + 8 * 3600)
        cal = vs.ics(20, at=at)
        self.assertNotIn('RRULE', cal); self.assertIn(f'UID:flow-vocab-once-{at}@flow', cal)
        start = datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        self.assertIn(f'DTSTART:{start}', cal)
        self.assertIn('RRULE:FREQ=DAILY', vs.ics(20))  # the daily one unchanged

    def test_the_daily_plan_event_lasts_as_long_as_the_learners_daily_time(self):
        for m in nx.MINUTES:  # 45 and 60 too (语流 20: they came out as 10)
            cal = vs.ics(20, 'plan', m)
            self.assertIn(f'约 {m} 分钟', cal); self.assertIn(f'DURATION:PT{m}M', cal)
        self.assertIn('约 10 分钟', vs.ics(20, 'plan', 7))  # not a choice of 我的: the usual 10

class WordCapTests(unittest.TestCase):
    """r28 section 3 (the owner chose the recommended plan, 2026-11-25): a day of words capped in minutes, reviews most
    at risk first and new words in the time left; after a break the most urgent 40, the rest over 5 days; a finished
    book names the next one."""
    setUp, tearDown = BacklogTests.setUp, BacklogTests.tearDown  # the same learner, without running BacklogTests twice

    def review(self, word, recall_days, due=None):
        """A review card due now; recall_days: days since its last review at stability 3 (more days: more at risk)."""
        self.c.execute("INSERT INTO next_cards(user_id,text,norm,meaning,context,kind,created,due,state,source,stability,difficulty,last) "
                       "VALUES(1,?,?,'',' ','word',?,?,'review','saved',3,5,?)", (word, word, self.now - 30 * 86400, due or self.now - 60, self.now - recall_days * 86400))

    def answered(self, n, at=None):
        for _ in range(n):
            self.c.execute("INSERT INTO next_reviews(user_id,card,rating,created) VALUES(1,0,'good',?)", (at or self.now - 60,))
        self.c.commit()

    def plan(self, minutes=5, book='core', daily=10):
        vs.save_plan(self.c, 1, {'book': book, 'daily_new': daily, 'retention': 0.9, 'word_minutes': minutes})
        self.c.execute('DELETE FROM next_cards'); self.c.commit()

    def test_a_cap_gives_todays_share_most_at_risk_first(self):
        self.plan(5)
        for k in range(28):
            self.review(f'w{k:02d}', 3 + k)  # w27 the most at risk
        self.c.commit()
        holds = int(5 * 60 / vs.ANSWER_SECONDS // vs.ANSWERS_PER_REVIEW)  # 26 reviews in 5 minutes at 9.5 s an answer
        n = vs.counts(self.c, 1, self.now, cap=5)
        self.assertEqual((n['due'], n['later'], n['cap'], n['catch_up']), (holds, 28 - holds, 5, None))
        self.assertLessEqual(n['minutes'], 5)
        with patch.object(vs.time, 'time', lambda: self.now):
            q = vs.queue(self.c, 1)
            self.assertEqual(len(q['items']), holds)
            self.assertNotIn('w00', [i['text'] for i in q['items']]); self.assertNotIn('w01', [i['text'] for i in q['items']])  # the safest wait
            self.assertEqual(len(vs.queue(self.c, 1, more=True)['items']), 28)  # 继续复习: everything due
        self.assertEqual(vs.counts(self.c, 1, self.now)['due'], 28)  # without a cap, as before (今日 before r28, the badge)

    def test_answers_today_use_up_the_share(self):
        self.plan(5)
        for k in range(20):
            self.review(f'w{k}', 5)
        self.c.commit()
        self.assertEqual(vs.counts(self.c, 1, self.now, cap=5)['due'], 20)
        self.answered(12)  # about ten cards done: the share is what is left of the time
        n = vs.counts(self.c, 1, self.now, cap=5)
        self.assertEqual(n['due'], int((5 * 60 / vs.ANSWER_SECONDS - 12) // vs.ANSWERS_PER_REVIEW))
        self.answered(30)  # past the cap: today's words are done, the rest is for later
        n = vs.counts(self.c, 1, self.now, cap=5)
        self.assertEqual((n['due'], n['new'], n['minutes'], n['later']), (0, 0, 0, 20))

    def test_home_counts_todays_share_as_the_review_does(self):
        # 「复习单词」 and the 「单词」 tab's dot come from nx.stats: the share the review gives, not every word due (the
        # owner, 2026-11-26: the review said nothing was due and the dot stayed)
        self.plan(5)
        for k in range(30):
            self.review(f'w{k}', 5)
        self.c.commit()
        with patch.object(vs.time, 'time', lambda: self.now), patch.object(nx.time, 'time', lambda: self.now):
            st, q = nx.stats(self.c, 1), vs.queue(self.c, 1)
            self.assertEqual((st['due'], st['new']), (q['due'], q['new'])); self.assertLess(st['due'], 30)
            self.answered(60)  # today's share done: 今天的单词做完了, the rest later
            st, q = nx.stats(self.c, 1), vs.queue(self.c, 1)
            self.assertEqual((st['due'] + st['new'], q['due'] + q['new'], q['later']), (0, 0, 30))

    def test_home_word_count_is_the_word_pages(self):
        # 我的's 「N 个词」 (B9's audit 第 7 条): words and phrases only, as the 单词 page's 「共 N 个」; cards counts all
        self.plan(5)
        for k in range(3):
            self.review(f'w{k}', 5)
        self.c.execute("INSERT INTO next_cards(user_id,text,norm,meaning,context,kind,created,due,state,source) "
                       "VALUES(1,'He go home.','he go home.','','','fix',?,?,'new','mistake')", (self.now - 60, self.now - 60))
        self.c.commit()
        with patch.object(vs.time, 'time', lambda: self.now), patch.object(nx.time, 'time', lambda: self.now):
            st, o = nx.stats(self.c, 1), vs.overview(self.c, 1)
        self.assertEqual((st['word_cards'], st['cards']), (o['total'], o['total'] + 1)); self.assertGreaterEqual(o['total'], 3)  # + today's book words
        # said as 「单词本 N 个」, not 「累计 N 个词」 (PRODUCT-CHANGES 10): today's new words are in it, not learned yet
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '81-me.js').read_text(encoding='utf-8')
        self.assertIn('累计 ${st.materials_done} 篇${words == null ? \'\' : ` · 单词本 ${words} 个`}', js); self.assertNotIn('个词`', js)
        self.assertIn("'这周学了 {n} 天 · 累计 {n} 篇 · 单词本 {n} 个':", (Path(app.ROOT) / 'public' / 'src' / 'next' / '01-en-me.js').read_text(encoding='utf-8'))

    def test_new_words_come_in_the_time_the_reviews_leave(self):
        self.plan(5, daily=10)
        self.assertEqual(vs.introduce(self.c, 1, self.now), 10)  # nothing due: 5 minutes hold 10 new words (3 answers each)
        self.c.execute('DELETE FROM next_cards'); self.c.execute("UPDATE next_vocab_plans SET paused_on=NULL"); self.c.commit()
        for k in range(15):
            self.review(f'w{k}', 5)
        self.c.commit()
        left = 5 * 60 / vs.ANSWER_SECONDS - 15 * vs.ANSWERS_PER_REVIEW
        self.assertEqual(vs.introduce(self.c, 1, self.now), int(left // vs.ANSWERS_PER_NEW))
        self.assertEqual(vs.introduce(self.c, 1, self.now), 0)  # asked again: no more than fits
        self.assertEqual(vs.fit_new(5, 0.9, vs.ANSWER_SECONDS), 3)  # what 5 minutes keep up with a month in

    def test_the_cap_is_the_learners_own_else_the_days_plan_and_an_exam_date_raises_it(self):
        import types
        self.plan(0)
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})
        self.assertEqual(vs.word_cap(self.c, 1, self.now), __import__('time_budget').budget(15)['words'])  # the day's plan (time_budget, r28 第 1 段)
        tb = types.ModuleType('time_budget'); tb.budget = lambda minutes, exam=False: {'words': {15: 5}.get(minutes, 9)}
        with patch.dict(sys.modules, {'time_budget': tb}):
            self.assertEqual(vs.word_cap(self.c, 1, self.now), 5)
            self.assertEqual(vs.word_cap(self.c, 1, self.now, default=4), 4)  # the caller's budget
            self.c.execute('UPDATE next_vocab_plans SET word_minutes=8'); self.c.commit()
            self.assertEqual(vs.word_cap(self.c, 1, self.now, default=4), 8)  # 单词每天 set on the plan page wins
            with patch('exam_sprint.countdown', return_value={'need': 20, 'book': 'core', 'plan_book': 'core'}):
                per = vs.ANSWERS_PER_NEW + vs.MONTH_REVIEWS_PER_NEW[0.9] * vs.ANSWERS_PER_REVIEW
                self.assertEqual(vs.word_cap(self.c, 1, self.now), -(-20 * per * vs.ANSWER_SECONDS // 60))  # 20 new a day to make the exam
            # 19 days before the exam with most of the book left: ~300 new a day would be needed. The sprint page says
            # that is too many and suggests EASY_MAX; the words get the minutes of that pace, not of the impossible one
            import exam_sprint
            with patch('exam_sprint.countdown', return_value={'need': 294, 'book': 'core', 'plan_book': 'core', 'too_many': True, 'suggest': exam_sprint.EASY_MAX}):
                cap = vs.word_cap(self.c, 1, self.now)
                self.assertEqual(cap, -(-exam_sprint.EASY_MAX * per * vs.ANSWER_SECONDS // 60))
                self.assertLess(cap, 90)  # (it said 单词每天 475 分钟)

    def test_after_a_break_the_most_urgent_40_then_the_rest_over_5_days_without_new_words(self):
        self.plan(5, daily=10)
        self.answered(1, at=self.now - 4 * 86400)  # last review four days ago
        for k in range(140):
            self.review(f'w{k:03d}', 3 + k % 20)
        self.c.commit()
        n = vs.counts(self.c, 1, self.now, cap=5)
        self.assertEqual((n['due'], n['new'], n['later']), (vs.BATCH, 0, 100))
        holds = int(5 * 60 / vs.ANSWER_SECONDS // vs.ANSWERS_PER_REVIEW)
        # today 40; the other 100 over 5 days, or faster when a day's cap holds more than 100 / 5
        self.assertEqual(n['catch_up'], {'left': 140, 'days': 1 + -(-100 // max(holds, 20))})
        self.assertEqual(vs.introduce(self.c, 1, self.now), 0)  # no new words until caught up
        self.assertEqual((vs.BACK_DAYS, vs.SPREAD_DAYS), (3, 5))  # r28 section 2 (回来模式) says 3 days and 5 days
        # the next day, 100 left: a day's share is the larger of the cap and 100 / 5
        self.c.execute("DELETE FROM next_cards WHERE norm IN (SELECT norm FROM next_cards ORDER BY norm LIMIT 40)"); self.c.commit()
        self.answered(48, at=self.now)
        tomorrow = self.now + 86400
        n = vs.counts(self.c, 1, tomorrow, cap=5)
        self.assertEqual(n['due'], max(26, 20)); self.assertIsNotNone(n['catch_up'])
        # once a day's cap holds what is due, catching up is over and new words come back
        self.c.execute("DELETE FROM next_cards WHERE norm IN (SELECT norm FROM next_cards ORDER BY norm LIMIT 80)"); self.c.commit()
        n = vs.counts(self.c, 1, tomorrow + 86400, cap=5)
        self.assertIsNone(n['catch_up']); self.assertIsNone(vs.plan(self.c, 1)['catch_up'])

    def test_a_short_break_or_a_small_heap_is_not_catching_up(self):
        self.plan(5)
        self.answered(1, at=self.now - 86400)  # yesterday
        for k in range(60):
            self.review(f'w{k}', 5)
        self.c.commit()
        self.assertIsNone(vs.counts(self.c, 1, self.now, cap=5)['catch_up'])
        self.c.execute('DELETE FROM next_reviews'); self.answered(1, at=self.now - 3 * 86400)
        self.assertIsNone(vs.counts(self.c, 1, self.now, cap=5)['catch_up'])  # two days without a review in between: not yet
        self.c.execute('DELETE FROM next_reviews'); self.answered(1, at=self.now - 5 * 86400)
        self.c.execute('DELETE FROM next_cards WHERE rowid > 10'); self.c.commit()  # 10 due: a day's cap holds them
        self.assertIsNone(vs.counts(self.c, 1, self.now, cap=5)['catch_up'])

    def test_a_finished_book_names_the_next_one_and_a_book_nearly_done_says_so(self):
        books = {**vs.book_words(), 'zk': [(1, 'apple'), (2, 'banana'), (3, 'cherry')], 'gk': [(1, 'apple'), (2, 'cherry'), (3, 'date'), (4, 'elder')]}
        with patch.object(vs, 'book_words', lambda: books):
            self.plan(0, book='zk', daily=10)
            for w in ('apple', 'banana'):
                self.review(w, 5, due=self.now + 9 * 86400)
            self.c.commit()
            b = vs.overview(self.c, 1)['book']
            self.assertEqual((b['left'], b['soon'], b['done']), (1, True, False))
            self.assertEqual(b['next'], {'id': 'gk', 'title': vs.book_title('gk'), 'new': 3})  # apple is known already
            self.review('cherry', 5, due=self.now + 9 * 86400); self.c.commit()
            b = vs.overview(self.c, 1)['book']
            self.assertTrue(b['done']); self.assertIsNone(b['finish']); self.assertEqual(b['next']['new'], 2)
            self.assertEqual(vs.next_book(self.c, 1, 'cet6'), 'ky')
            nx.save_profile(self.c, 1, {'level': 'B2', 'goal': 'abroad', 'themes': [], 'minutes': 30})
            self.assertEqual(vs.next_book(self.c, 1, 'cet6'), 'ielts')  # going abroad: 雅思 after 六级
            self.assertIsNone(vs.next_book(self.c, 1, 'gre'))

    def test_the_plan_page_counts_the_exam_floor_under_the_chosen_minutes(self):
        # 单词每天 30 分钟 and 40 new words a day with an exam to make (a learner, 2026-11-27): the 单词 page said 单词每天
        # 65 分钟 (the exam's floor) while the plan page worked from 30: 「每天大约能学 18 个新词」, 学完 in 298 days, not 134
        import exam_sprint
        self.plan(30, daily=40)
        with patch('exam_sprint.countdown', return_value={'need': 294, 'book': 'core', 'plan_book': 'core', 'too_many': True, 'suggest': exam_sprint.EASY_MAX}), \
                patch.object(vs.time, 'time', lambda: self.now):
            o = vs.overview(self.c, 1)
        self.assertEqual(o['word_floor'], -(-exam_sprint.EASY_MAX * vs._per_new(0.9) * vs.ANSWER_SECONDS // 60))
        self.assertEqual(o['cap'], o['word_floor']); self.assertGreater(o['word_floor'], 30)
        self.assertEqual(o['book']['pace'], 40)  # the server's own estimate: the floor holds 40 new words a day
        self.assertEqual(vs.fit_new(o['word_floor'], 0.9, vs.ANSWER_SECONDS), 40)
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '50-words.js').read_text(encoding='utf-8')
        self.assertIn('const cap = wm ? Math.max(wm, floor) : o.word_auto', js)  # the plan page: the same cap, so the same days

    def test_the_plan_keeps_its_word_minutes(self):
        self.plan(8)
        self.assertEqual(vs.plan(self.c, 1)['word_minutes'], 8)
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})  # left out: kept
        self.assertEqual(vs.plan(self.c, 1)['word_minutes'], 8)
        self.assertEqual(vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9, 'word_minutes': 7})[1], 400)
        o = vs.overview(self.c, 1)
        self.assertEqual(o['word_minutes_options'], list(vs.WORD_MINUTES)); self.assertEqual(o['cap'], 8)
        self.assertEqual(vs.get(self.c, 1, '/api/next/review', {'more': ['1']})[0]['more'], True)


class ReviewEndTests(unittest.TestCase):
    """The end of a round of words: 「忘了的 N 个明天再来」 and 「明天大约复习 N 个」 (forecast[1]) say the same (two learners
    saw 「明天大约复习 0 个」 over 「忘了的 2 个明天再来」, 2026-11-27)."""
    setUp, tearDown = BacklogTests.setUp, BacklogTests.tearDown
    card = BacklogTests.card

    def test_a_word_forgotten_once_comes_back_today_twice_tomorrow(self):
        self.card('harbour', 'review', self.now - 60)
        cid = self.c.execute("SELECT id FROM next_cards WHERE norm='harbour'").fetchone()[0]
        with patch.object(vs.time, 'time', lambda: self.now):
            r, _ = vs.rate(self.c, 1, {'id': cid, 'rating': 'again'})
            f = vs.overview(self.c, 1)['forecast']
        self.assertLess(r['card']['due'], self.day + fsrs.DAY)  # relearning: ten minutes, not tomorrow
        self.assertEqual((f[0], f[1]), (1, 0))
        with patch.object(vs.time, 'time', lambda: self.now + 700):
            r, _ = vs.rate(self.c, 1, {'id': cid, 'rating': 'again'})
            f = vs.overview(self.c, 1)['forecast']
        self.assertEqual(r['outcome'], 'tomorrow'); self.assertEqual((f[0], f[1]), (0, 1))
        # the page counts a word by its latest answer and when it comes back, not every 忘了 as 「明天再来」
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertNotIn('忘了的 ${tally.again} 个明天再来', js)
        for s in ("missed.set(c.id, res.outcome === 'tomorrow' || !before.offline && n.due >= tmr0())", '个过一会儿再来', '${tmrN} 个明天再来'):
            self.assertIn(s, js)

    def test_under_half_remembered_the_heading_says_they_come_back(self):
        """PRODUCT-CHANGES 10 (鼓励文案): below half remembered, with some forgotten, the heading is 「这一轮复习了 N 个，
        忘了的明天再来」 and the share goes into the grey line; at half or more, as before."""
        import shutil, subprocess
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '60-review.js').read_text(encoding='utf-8')
        self.assertIn('<h2 class="h2">${endHead(doneIds.size, pct, soonN, tmrN)}</h2>', js)
        self.assertIn('<span class="muted"> · 记住了 ${pct}%</span>', js)
        en = (Path(app.ROOT) / 'public' / 'src' / 'next' / '01-en-words.js').read_text(encoding='utf-8')
        for k in ('这一轮复习了 {n} 个，忘了的明天再来', '这一轮复习了 {n} 个，忘了的过一会儿再来', '这一轮复习了 {n} 个，忘了的过一会儿和明天再来',
                  '记得的都往后推了。忘了再想起来，正是记牢的过程。', '忘了再想起来，正是记牢的过程。'):
            self.assertIn(f"'{k}':", en)
        if not shutil.which('node'):
            self.skipTest('no node')
        fn = re.search(r'    const endHead = .*?;\n', js).group(0)
        cases = [(12, 29, 0, 5), (12, 40, 3, 0), (12, 20, 2, 4), (12, 50, 0, 3), (12, 80, 0, 1), (12, None, 0, 0), (12, 0, 0, 0)]
        out = json.loads(subprocess.run(['node', '-e', fn + f'console.log(JSON.stringify({json.dumps(cases)}.map(a => endHead(...a))))'],
                                        capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out, ['这一轮复习了 12 个，忘了的明天再来', '这一轮复习了 12 个，忘了的过一会儿再来', '这一轮复习了 12 个，忘了的过一会儿和明天再来',
                               '这一轮复习了 12 个', '这一轮复习了 12 个', '这一轮复习了 12 个', '这一轮复习了 12 个'])


class ReadingLinkedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'r.db'); self.p.start()
        self.env = patch.dict(os.environ, AI_ENV); self.env.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'A2', 'goal': 'daily', 'themes': [], 'minutes': 10})

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def test_preread_words_then_add_them_in_one_go(self):
        m, _ = nx.material(self.c, 1, 'v5-science-b2-noise-cancelling')
        pre = m['preread']
        self.assertTrue(1 <= len(pre) <= 5); self.assertTrue(all(w['meaning'] for w in pre))
        r = vs.add_many(self.c, 1, {'pack': m['id'], 'items': [{'word': w['form'], 'sentence': m['sentences'][0]} for w in pre]})[0]
        self.assertEqual(r['added'], len(pre))
        again = nx.material(self.c, 1, 'v5-science-b2-noise-cancelling')[0]
        self.assertFalse({w['word'] for w in again['preread']} & {w['word'] for w in pre})  # already being learned
        self.assertTrue(again['mine'])
        self.assertEqual(vs.add_many(self.c, 1, {'items': [{'word': pre[0]['word']}]})[0]['skipped'], 1)
        r = vs.add_many(self.c, 1, {'min_rank': 1500, 'items': [{'word': 'the'}, {'word': 'scrutiny'}, {'word': 'not a word!'}]})[0]
        self.assertEqual((r['added'], r['skipped']), (1, 2))
        self.assertEqual(vs.add_many(self.c, 1, {'items': []})[1], 400)

    def test_examples_roots_and_ai_examples(self):
        self.assertTrue(any(r['part'].startswith('ben') for r in vs.roots('beneficial')))
        self.assertEqual(vs.extra_examples(None, 'even')[0]['title'], '词典例句')
        word = next(w for _, w in vs.book_words()['gre'] if not vs.examples(w) and not vs.extra_examples(self.c, w))
        reply = json.dumps({'examples': [{'word': word, 'sentence': f'She used the word {word} in her essay.', 'translation': '她在文章里用了这个词。'},
                                         {'word': 'nonsense', 'sentence': 'x', 'translation': ''}]})
        with patch('chat_service.request_model', return_value=(reply, 'stop')):
            out, s = vs.ai_examples(self.c, 1, {'words': [word, 'decision'], 'request_id': 'next-ex-0001'})
        self.assertEqual(s, 200); self.assertEqual(list(out['examples']), [word])
        self.assertEqual(vs.extra_examples(self.c, word)[0]['title'], 'AI 例句')
        self.assertEqual(vs.ai_examples(self.c, 1, {'words': [word]})[0], {'examples': {}})  # cached: no second call

    def test_test_skips_known_bands_in_exam_books(self):
        band = {w: k for k in vs.BOOKS for _, w in vs.book_words()[k]}
        items = vs.test_items(seed=3)['items']
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9})
        r = vs.score_test(self.c, 1, {'answers': {w: band.get(w) in ('core', 'mid') for w in items}})[0]
        self.assertEqual(r['skip_rank'], 5000)
        q = vs.queue(self.c, 1)
        self.assertTrue(q['items']); self.assertTrue(all((i.get('stability') is None) for i in q['items']))
        ranks = [self.c.execute('SELECT rank FROM next_cards WHERE id=?', (i['id'],)).fetchone()[0] for i in q['items']]
        self.assertTrue(all(r > 5000 for r in ranks), ranks)
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9, 'skip_known': False})
        self.assertEqual(vs.plan(self.c, 1)['skip_rank'], 0)

    def test_offline_reviews_keep_their_time(self):
        cid = nx.save_card(self.c, 1, {'text': 'serendipity'})[0]['card']['id']
        at = int(time.time()) - 3600
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good', 'at': at})
        self.assertEqual(int(self.c.execute('SELECT last FROM next_cards WHERE id=?', (cid,)).fetchone()[0]), at)
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good', 'at': 1})  # too old: ignored, now is used
        self.assertGreater(self.c.execute('SELECT last FROM next_cards WHERE id=?', (cid,)).fetchone()[0], time.time() - 60)

    def test_reminder_email_and_calendar(self):
        self.assertEqual(vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})[1], 400)  # no email yet
        self.c.execute("UPDATE users SET email='learner@example.test' WHERE id=1"); self.c.commit()
        self.assertEqual(vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 25})[1], 400)
        self.assertTrue(vs.set_reminder(self.c, 1, {'enabled': True, 'hour': 20})[0]['enabled'])
        nx.save_card(self.c, 1, {'text': 'make ends meet'})
        sent = []
        # tomorrow 20:05: a word saved today is due from tomorrow (next_service.save_card)
        at8 = (datetime.datetime.now(nx.TZ) + datetime.timedelta(days=1)).replace(hour=20, minute=5, second=0).timestamp()
        self.assertEqual(vs.send_reminders(self.c, at8, lambda to, sub, text, html=None: sent.append((to, sub))), 1)
        self.assertEqual(sent[0][0], 'learner@example.test'); self.assertIn('单词', sent[0][1])
        self.assertEqual(vs.send_reminders(self.c, at8 + 60, lambda *a, **kw: sent.append(a)), 0)  # once a day
        self.assertEqual(vs.send_reminders(self.c, at8 - 3600, lambda *a, **kw: sent.append(a)), 0)  # other hours
        cal = vs.ics(21)
        self.assertIn('RRULE:FREQ=DAILY', cal); self.assertIn('DTSTART:', cal); self.assertTrue(cal.endswith('\r\n'))
        self.assertTrue(vs.overview(self.c, 1)['reminder']['has_email'])

    def test_on_the_beta_one_reminder_says_todays_plan(self):
        """提醒统一 (第一期 1e): a part of the day and where the learner is then; the mail says today's plan (随身听 for one
        out then); nothing when the plan is done or 不用提醒; after a quiet spell once a week; off (语流): 404."""
        self.addCleanup(nx.phase1_use, '')
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertEqual(vs.remind(self.c, 1)[1], 404)
            self.assertEqual(vs.set_remind(self.c, 1, {'slot': 'evening'})[1], 404)
            self.assertNotIn('scene_default', nx.home(self.c, 1))
        with patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}):
            nx.phase1_use('')
            r, code = vs.remind(self.c, 1)
            self.assertEqual((code, r['slot'], r['place'], r['hour']), (200, None, None, 20))
            self.assertTrue(r['today']['title'].startswith('语流 · 今天的计划'))
            r, _ = vs.set_remind(self.c, 1, {'slot': 'evening', 'place': 'walk'})
            self.assertEqual((r['slot'], r['place'], r['hour'], r['today']['url']), ('evening', 'walk', 19, '#/walk'))
            for bad in ({'slot': 'dawn'}, {'place': 'bus'}, {'hour': 9}, {'hour': True}, {'mail': True}):  # 9 is outside 晚上; no email yet
                self.assertEqual(vs.set_remind(self.c, 1, bad)[1], 400, bad)
            self.assertEqual(vs.set_remind(self.c, 1, {'slot': ['evening']})[1], 400)
            self.assertEqual(vs.set_remind(self.c, 1, {'hour': 20})[0]['hour'], 20)
            # an hour set on the word plan page (the old reminder) outside 晚上 does not lock the rest: back to the part's own
            self.c.execute('UPDATE next_reminders SET hour=9 WHERE user_id=1'); self.c.commit()
            r, code = vs.set_remind(self.c, 1, {'place': 'walk'})
            self.assertEqual((code, r['hour']), (200, 19))
            vs.set_remind(self.c, 1, {'hour': 20})
            at = lambda d, h: (datetime.datetime.now(nx.TZ) + datetime.timedelta(days=d)).replace(hour=h, minute=5, second=0).timestamp()
            self.assertEqual(vs.scene_default(self.c, 1, at(0, 18)), 'listen')
            self.assertIsNone(vs.scene_default(self.c, 1, at(0, 8)))
            self.c.execute("UPDATE users SET email='learner@example.test' WHERE id=1"); self.c.commit()
            self.assertTrue(vs.set_remind(self.c, 1, {'mail': True})[0]['mail'])
            sent = []
            send = lambda to, sub, text, html=None: sent.append((sub, text))
            self.assertEqual(vs.send_reminders(self.c, at(0, 20), send), 1)
            self.assertIn('路上听一听', sent[0][0]); self.assertIn('#/walk', sent[0][1])
            self.assertEqual(vs.send_reminders(self.c, at(0, 20) + 60, send), 0)  # once a day
            # a quiet spell: studied 5 days ago, so only on that weekday, and not pressing
            self.c.execute("INSERT INTO next_skill_events(user_id,skill,kind,score,created) VALUES(1,'reading','gist',1,?)", (time.time() - 5 * 86400,)); self.c.commit()
            ago = datetime.datetime.fromtimestamp(time.time() - 5 * 86400, nx.TZ).date()
            days = {d: vs.plan_mail(self.c, 1, at(d, 20)) for d in range(1, 8)}
            sends = [d for d, m in days.items() if m]
            self.assertEqual(len(sends), 1, days)
            self.assertEqual(datetime.datetime.fromtimestamp(at(sends[0], 20), nx.TZ).weekday(), ago.weekday())
            self.assertIn('想回来的时候', days[sends[0]][0])
            # 不用提醒: no mail, the mail switch off
            r, _ = vs.set_remind(self.c, 1, {'slot': 'off'})
            self.assertEqual((r['slot'], r['mail']), ('off', False))
            self.assertIsNone(vs.plan_mail(self.c, 1, at(0, 20)))

    def test_writing_with_a_studied_word_counts_as_a_review(self):
        cid = nx.save_card(self.c, 1, {'text': 'devise'})[0]['card']['id']
        self.c.execute("UPDATE next_cards SET state='review', stability=5, difficulty=5, last=?, due=? WHERE id=?",
                       (time.time() - 4 * 86400, time.time() + 86400, cid)); self.c.commit()
        pid = nx.home(self.c, 1)['today'][0]['id']
        reply = {'verdict': 'natural', 'summary': '很好。', 'corrected': 'We devised a plan.', 'changes': [],
                 'versions': [{'label': '更自然', 'text': 'We came up with a plan.', 'why': '口语'}], 'used_well': [],
                 'word_use': [{'word': 'devise', 'ok': True, 'note': '“想出（计划）”用得对'}, {'word': 'plan', 'ok': True, 'note': 'x'}]}
        with patch('chat_service.request_model', return_value=(json.dumps(reply, ensure_ascii=False), 'stop')) as model:
            out, s = nx.rewrite(self.c, 1, {'pack': pid, 'text': 'We devised a clever plan.', 'request_id': 'next-rw-word-0001'})
        self.assertEqual(s, 200); self.assertIn('devise', model.call_args[0][0][1]['content'])
        self.assertEqual(out['result']['word_use'], [{'word': 'devise', 'ok': True, 'note': '“想出（计划）”用得对'}])
        row = self.c.execute('SELECT stability, reps FROM next_cards WHERE id=?', (cid,)).fetchone()
        self.assertGreater(row['stability'], 5); self.assertEqual(row['reps'], 1)
        self.assertEqual(self.c.execute("SELECT rating FROM next_reviews WHERE card=? ORDER BY id DESC", (cid,)).fetchone()[0], 'used')

    def test_shadowing_feedback(self):
        self.assertEqual([w['ok'] for w in nx.compare_words('A pair of noisy headphones.', 'a pair of headphones')], [True, True, True, False, True])
        audio = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + b'\0' * 64).decode()}
        reply = json.dumps({'transcript': 'The first time you switch a pair of headphones', 'issues': [{'word': 'on', 'note': '漏读了 on'}],
                            'tip': '把 switch on 连起来读', 'fluency': 'ok'}, ensure_ascii=False)
        with patch('chat_service.request_model', return_value=(reply, 'stop')) as model:
            out, s = nx.shadow(self.c, 1, {'pack': 'v5-science-b2-noise-cancelling', 'i': 0, 'audio': audio, 'request_id': 'next-sh-0001'})
        self.assertEqual(s, 200); self.assertEqual(model.call_args.kwargs['audio'], audio)
        self.assertIn('连字符', ' '.join(m['content'] for m in model.call_args[0][0]))  # spelling and hyphens are not what was heard (Omni, 2026-11-25)
        r = out['result']
        self.assertEqual(r['issues'][0]['word'], 'on'); self.assertLess(r['matched'], len(r['words']))
        self.assertEqual(nx.shadow(self.c, 1, {'pack': 'v5-science-b2-noise-cancelling', 'i': 999, 'audio': audio})[1], 400)
        with patch.dict(os.environ, {'FLOW_AI_AUDIO': '0'}):
            self.assertEqual(nx.shadow(self.c, 1, {'pack': 'v5-science-b2-noise-cancelling', 'i': 0, 'audio': audio})[1], 503)
        self.assertIsNone(r['score'])  # an older-style reply (no estimate) shows no score

    def test_a_right_reading_files_nothing_and_a_misread_word_files_that_word(self):
        pid = 'v5-science-b2-noise-cancelling'
        sentence = nx.sentences(next(x for x in __import__('content_v50').v5_materials() if x['id'] == pid)['body'])[0]
        audio = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + b'\0' * 80).decode()}
        listed = {'sounds': [{'sound': '/θ/', 'word': 'the', 'note': '舌尖再往前', 'set': 'th-s'}],
                  'issues': [{'word': 'pair of noise-cancelling headphones on a train', 'note': '连读'}], 'tip': '', 'fluency': 'ok', 'accuracy': 90, 'fluency_score': 85}
        cards = lambda: [r[0] for r in self.c.execute("SELECT text FROM next_cards WHERE user_id=1 AND kind='sound' ORDER BY id")]
        with patch('chat_service.request_model', return_value=(json.dumps({**listed, 'transcript': sentence}, ensure_ascii=False), 'stop')):
            said, _ = nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': audio, 'request_id': 'next-sh-right-01'})
        self.assertEqual(said['result']['sounds'], [])  # read right: no 要练的音, whatever the model listed (the owner, 2026-12-01)
        self.assertEqual(cards(), [])
        with patch('chat_service.request_model', return_value=(json.dumps({**listed, 'transcript': sentence.replace('train', 'rain')}, ensure_ascii=False), 'stop')):
            nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': audio, 'request_id': 'next-sh-wrong-01'})
        self.assertEqual(cards(), ['train'])  # the phrase files its misread word, not the whole phrase

    def test_shadowing_pronunciation_score(self):
        pid = 'v5-science-b2-noise-cancelling'
        audio = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + b'\0' * 80).decode()}
        reply = {'transcript': 'The thirst time you swish a pair of headphones', 'accuracy': 81.4, 'fluency_score': 70, 'fluency': 'ok',
                 'sounds': [{'sound': '/θ/', 'word': 'think', 'note': '不在原句里，不该出现', 'set': 'th-s'},
                            {'sound': '/ɪ/', 'word': 'switch', 'note': '读成了 /iː/：短一点、放松', 'set': 'i-long-short'},
                            {'sound': '/f/', 'word': 'first', 'note': 'f 要上齿碰下唇', 'set': 'no-such-set'}],
                 'issues': [{'word': 'on', 'note': '漏读了 on'}], 'tip': '把 switch on 连起来读'}
        with patch('chat_service.request_model', return_value=(json.dumps(reply, ensure_ascii=False), 'stop')) as model:
            out, s = nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': audio, 'request_id': 'next-sh-score-1'})
        self.assertEqual(s, 200)
        prompt = model.call_args[0][0][1]['content']
        self.assertIn('th-s（/θ/ 和 /s/）', prompt)  # the AI picks from 发音入门's own sets
        r = out['result']
        self.assertEqual([x['word'] for x in r['sounds']], ['switch', 'first'])  # a word not in the sentence is dropped
        self.assertEqual((r['sounds'][0]['set'], r['sounds'][0]['set_title']), ('i-long-short', '/iː/ 和 /ɪ/'))
        self.assertEqual(r['sounds'][1]['set'], '')  # unknown set ids are not linked
        sc = r['score']
        self.assertEqual((sc['accuracy'], sc['fluency']), (81, 70))
        self.assertEqual(sc['complete'], round(100 * r['matched'] / len(r['words'])))
        self.assertEqual(sc['total'], round(0.5 * 81 + 0.25 * 70 + 0.25 * sc['complete']))
        ev = self.c.execute("SELECT skill, score FROM next_skill_events WHERE user_id=1 AND kind='shadow-pron'").fetchall()
        self.assertEqual([(e['skill'], e['score']) for e in ev], [('pronunciation', sc['total'] / 100)])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE user_id=1 AND kind='shadow'").fetchone()[0], 1)
        mk = self.c.execute("SELECT text, meaning FROM next_cards WHERE user_id=1 AND kind='sound' ORDER BY id").fetchall()
        # only what the transcript shows went wrong is filed (语流 12, 2026-11-25: models list sounds on right readings too):
        # "switch" and "first" were misread, "on" not heard; the first two make the day's cards
        self.assertEqual(sorted(m['text'] for m in mk), ['first', 'switch'])
        # the same request again is a replay: same score, nothing logged twice
        with patch('chat_service.request_model', return_value=(json.dumps(reply, ensure_ascii=False), 'stop')):
            again, _ = nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': audio, 'request_id': 'next-sh-score-1'})
        self.assertEqual(again['result']['score'], sc)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE user_id=1 AND kind='shadow-pron'").fetchone()[0], 1)
        # nothing of the sentence heard: no score (the page asks to read it again)
        with patch('chat_service.request_model', return_value=(json.dumps({**reply, 'transcript': '[听不清]'}, ensure_ascii=False), 'stop')):
            quiet, _ = nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': audio, 'request_id': 'next-sh-score-2'})
        self.assertIsNone(quiet['result']['score'])
        self.assertEqual(nx.pron_score({'accuracy': 90, 'fluency_score': None, 'words': [{'ok': True}], 'matched': 1}),
                         {'accuracy': 90, 'fluency': 72, 'complete': 100, 'total': round(45 + 18 + 25)})

    def test_admin_learning_dashboard(self):
        import flow_admin
        nx.mark(self.c, 1, 'v5-science-b2-noise-cancelling', 'read')
        cid = nx.save_card(self.c, 1, {'text': 'serendipity'})[0]['card']['id']
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        d = flow_admin.learning(self.c)
        self.assertEqual(d['active_today'], 1); self.assertEqual(d['funnel_7d']['read'], 1)
        self.assertEqual(d['ratings_7d'], {'good': 1}); self.assertEqual(len(d['active_days']), 14)
        self.assertGreaterEqual(d['materials'], 192)


class SaveCardTwiceTests(unittest.TestCase):
    """A word saved twice at once (a double tap, the page open twice): both saves answer 200 and there is one card; a
    save of a card already there still takes the meaning and the sentence it brings (语流 02, 2026-11-25: a 500 on
    UNIQUE(user_id, norm) when the check and the insert were two steps)."""
    setUp, tearDown = BacklogTests.setUp, BacklogTests.tearDown

    def test_two_saves_at_once_both_answer_and_leave_one_card(self):
        import threading
        words = [f'serendipity{k}' for k in range(30)]
        gate, out = threading.Barrier(2), []

        def saver():
            c = app.db()
            try:
                for w in words:
                    gate.wait(timeout=10)
                    out.append(nx.save_card(c, 1, {'text': w, 'context': f'It was pure {w}.'})[1])
            finally:
                c.close()
        ts = [threading.Thread(target=saver) for _ in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(out, [200] * 60)
        rows = dict(self.c.execute("SELECT norm, COUNT(*) FROM next_cards WHERE user_id=1 AND norm LIKE 'serendipity%' GROUP BY norm").fetchall())
        self.assertEqual(rows, {w: 1 for w in words})

    def test_saving_again_takes_the_new_meaning_and_keeps_the_card(self):
        first, st = nx.save_card(self.c, 1, {'text': 'decisions', 'context': 'We need to explain our decisions.'})
        self.assertEqual((st, first['existing']), (200, False))
        again, st = nx.save_card(self.c, 1, {'text': 'Decisions!', 'meaning': '决策'})
        self.assertEqual((st, again['existing'], again['card']['id']), (200, True, first['card']['id']))
        self.assertEqual(again['card']['meaning'], '决策'); self.assertEqual(again['card']['context'], 'We need to explain our decisions.')  # an empty one keeps it



class ReviewSplitTests(unittest.TestCase):
    """单词 and 其他复习 apart (the owner, 2026-11-25; review-split-plan.md): the word queue, its counts and the word page
    hold words and phrases only; mistakes, saved sentences and patterns are 其他复习 (练习 → 复习), with their own queue
    and counts, the same forgetting curve and records."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password,email) VALUES(?,?,?)', ('learner', 'h', 'learner@example.test'))
        self.c.commit()
        self.now = datetime.datetime.now(nx.TZ).replace(hour=8, minute=0, second=0, microsecond=0).timestamp()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def card(self, text, kind='word', source='saved', meaning='', norm=None, state='review'):
        self.c.execute("INSERT INTO next_cards(user_id,text,norm,meaning,context,kind,created,due,state,source,stability,difficulty,last) "
                       "VALUES(1,?,?,?,' ',?,?,?,?,?,3,5,?)", (text, norm or text, meaning, kind, self.now - 9 * 86400, self.now - 3600, state, source, self.now - 3 * 86400))
        self.c.commit()
        return self.c.execute('SELECT id FROM next_cards WHERE norm=?', (norm or text,)).fetchone()[0]

    def fill(self):
        self.card('borrow'); self.card('make a decision', kind='phrase')
        self.card('Which is right?', kind='question', source='mistake', norm='gq:1')
        self.card('they went', kind='fix', source='mistake', norm='fix:they go > they went')
        self.card('as soon as', kind='phrase', meaning='句型｜例：Call me as soon as you land.')
        self.card('I would rather stay at home than go out tonight.', kind='sentence')

    def test_the_word_queue_and_counts_hold_words_and_phrases_only(self):
        self.fill()
        with patch.object(vs.time, 'time', lambda: self.now):
            words = sorted(i['text'] for i in vs.queue(self.c, 1)['items'])
            other = sorted(i['text'] for i in vs.queue(self.c, 1, part='other')['items'])
        self.assertEqual(words, ['borrow', 'make a decision'])
        self.assertEqual(other, sorted(['Which is right?', 'they went', 'as soon as', 'I would rather stay at home than go out tonight.']))
        self.assertEqual(vs.counts(self.c, 1, self.now)['due'], 2)
        o = vs.other_counts(self.c, 1, self.now)
        self.assertEqual((o['due'], o['mistakes']), (4, 2))  # 错题本 counts its two mistakes; the pattern and sentence are 其他 too
        self.assertEqual(o['minutes'], max(1, round(4 * vs.OTHER_SECONDS / 60)))

    def test_a_new_mistake_counts_in_its_own_queue_not_as_a_new_word(self):
        self.card('borrow')
        self.card('Which is right?', kind='question', source='mistake', norm='gq:2', state='new')
        self.assertEqual(vs.counts(self.c, 1, self.now)['new'], 0)
        self.assertEqual(vs.other_counts(self.c, 1, self.now)['due'], 1)

    def test_answering_returns_the_counts_of_its_own_queue_and_undo_restores_it(self):
        self.fill()
        gq = self.c.execute("SELECT id FROM next_cards WHERE norm='gq:1'").fetchone()[0]
        with patch.object(vs.time, 'time', lambda: self.now):
            res, code = vs.rate(self.c, 1, {'id': gq, 'rating': 'good', 'mode': 'question', 'ms': 8000})
        self.assertEqual(code, 200)
        self.assertEqual((res['due'], res['new']), (3, 0))                      # 其他复习 left, not the words
        self.assertEqual(vs.counts(self.c, 1, self.now)['done_today'], 0)        # a mistake answered is no word answered
        with patch.object(vs.time, 'time', lambda: self.now):
            back, code = vs.undo(self.c, 1, {'id': gq})
        self.assertEqual(back['due'], 4)

    def test_the_word_list_leaves_mistakes_to_the_mistake_book(self):
        self.fill()
        texts = {i['text'] for i in nx.cards(self.c, 1)['items']}
        self.assertNotIn('Which is right?', texts); self.assertNotIn('they went', texts)
        self.assertIn('as soon as', texts)                                       # a saved pattern is still in the list, reviewed apart
        self.assertEqual({i['text'] for i in nx.cards(self.c, 1, f='mistake')['items']}, {'Which is right?', 'they went'})

    def test_home_stats_and_the_api_carry_the_other_count(self):
        self.fill()
        with patch.object(vs.time, 'time', lambda: self.now), patch.object(nx.time, 'time', lambda: self.now):
            st = nx.stats(self.c, 1)
            self.assertEqual((st['due'], st['other_due']), (2, 4))
            out, code = vs.get(self.c, 1, '/api/next/review', {'part': ['other']})
            words, _ = vs.get(self.c, 1, '/api/next/review', {})
            ov, _ = vs.get(self.c, 1, '/api/next/vocab', {})
        self.assertEqual((code, len(out['items']), out['part']), (200, 4, 'other'))
        self.assertEqual(len(words['items']), 2)
        self.assertEqual(ov['other']['due'], 4)


class WordPlanGoalTests(unittest.TestCase):
    """PRODUCT-CHANGES 5 (背词计划：显示近期目标，跳过已经会的词): the plan's main figure is this week's new words and, with
    an exam date, the share of the book learned by then; the words a vocabulary test showed as known are left out only
    with a measured size, shown (估计已会) and put back with one tap; a new word is studied before it is asked."""
    setUp, tearDown = BacklogTests.setUp, BacklogTests.tearDown
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def known_up_to_mid(self):
        band = {w: k for k in vs.BOOKS for _, w in vs.book_words()[k]}
        return {'answers': {w: band.get(w) in ('core', 'mid') for w in vs.test_items(seed=3)['items']}}

    def test_the_week_and_the_share_learned_by_the_exam(self):
        self.assertEqual(vs.week_goal(100, 900, 20), {'week': 140, 'exam': None})
        self.assertEqual(vs.week_goal(0, 50, 20)['week'], 50)  # fewer left than a week holds
        g = vs.week_goal(100, 900, 20, 30)['exam']  # 30 days: the last 7 for review, 23 for new words
        self.assertEqual((g['study_days'], g['reach'], g['share']), (23, 460, 56))  # (100 + 460) / 1000, rounded down
        self.assertEqual(vs.week_goal(100, 300, 20, 30)['exam']['share'], 100)
        self.assertEqual(vs.week_goal(0, 1000, 20, 12)['exam']['study_days'], 8)  # a short run-up: a third for review
        self.assertEqual(vs.week_goal(999, 1, 1, 30)['exam']['share'], 100)
        self.assertLess(vs.week_goal(0, 1000, 43, 30)['exam']['share'], 100)  # 989 of 1000: not said as 100%
        self.assertIsNone(vs.week_goal(0, 100, 10, 0)['exam'])  # the exam is today or past: no share
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 20, 'retention': 0.9})
        with patch.object(vs.time, 'time', lambda: self.now):
            b = vs.overview(self.c, 1)['book']
            self.assertEqual((b['week'], b['exam']), (140, None))  # no exam date
            with patch('exam_sprint.countdown', return_value={'book': 'cet6', 'plan_book': 'cet6', 'days': 30}):
                b = vs.overview(self.c, 1)['book']
            self.assertEqual(b['exam'], vs.week_goal(b['started'], b['left'], b['pace'], 30)['exam'])
            self.assertEqual(b['exam']['reach'], 460); self.assertEqual(b['exam']['share'], 460 * 100 // b['left'])
            with patch('exam_sprint.countdown', return_value={'book': 'cet4', 'plan_book': 'cet6', 'days': 30}):
                self.assertIsNone(vs.overview(self.c, 1)['book']['exam'])  # the exam is on another book

    def test_the_plan_page_works_its_figure_out_as_the_server(self):
        import shutil, subprocess
        if not shutil.which('node'):
            self.skipTest('no node')
        src = (self.SRC / '50-words.js').read_text(encoding='utf-8')
        fn = re.search(r'  function planGoal\(.*?\n  }\n', src, re.S).group(0)
        cases = [(100, 900, 20, 30), (0, 50, 20, 0), (100, 300, 20, 30), (0, 1000, 20, 12), (0, 1000, 43, 30), (250, 4000, 40, 90), (0, 10, 3, 1)]
        js = fn + f'console.log(JSON.stringify({json.dumps(cases)}.map(a => planGoal(...a))));'
        got = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, [vs.week_goal(*a) for a in cases])
        for s in ('const g = planGoal(done, left, pace, xd)', '这周学 ${g.week} 个新词', '到考试前能学完 ${g.exam.share}%', '学完《${b.title}》大约要 ${capDays} 天'):
            self.assertIn(s, src)
        self.assertIn('这周学 ${o.book.week} 个', src)  # the word page's book block leads with it too

    def test_known_words_are_offered_only_with_a_measured_size(self):
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9})
        self.assertIsNone(vs.overview(self.c, 1)['book']['guess'])
        self.assertEqual(vs.guessed(self.c, 1)['total'], 0)
        self.assertEqual(vs.guess(self.c, 1, {'all': False})[1], 400)
        self.assertEqual(vs.overview(self.c, 1)['book']['skipped'], 0)  # nothing left out without a test
        r = vs.score_test(self.c, 1, self.known_up_to_mid())[0]
        n = sum(1 for k, _ in vs.book_words()['cet6'] if k <= 5000)
        self.assertEqual((r['skip_rank'], r['guess']['n'], r['guess']['book']), (5000, n, 'cet6'))  # the result page says so
        b = vs.overview(self.c, 1)['book']
        self.assertEqual((b['skipped'], b['guess']), (n, {'n': n, 'rank': 5000, 'on': True}))
        g = vs.guessed(self.c, 1)
        self.assertEqual((g['total'], g['on'], g['back'], len(g['words']), g['pages']), (n, True, 0, vs.GUESS_PAGE, -(-n // vs.GUESS_PAGE)))
        self.assertFalse(any(w['back'] for w in g['words']))
        # a frequency book chosen by level skips nothing, so offers nothing; nor does 基础词汇 (its everyday words go for all)
        for book in ('mid', 'core'):
            vs.save_plan(self.c, 1, {'book': book, 'daily_new': 10, 'retention': 0.9})
            self.assertIsNone(vs.overview(self.c, 1)['book']['guess']); self.assertEqual(vs.guessed(self.c, 1)['total'], 0)

    def test_one_word_put_back_and_taken_back(self):
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9})
        vs.score_test(self.c, 1, self.known_up_to_mid())
        b0 = vs.overview(self.c, 1)['book']
        w = vs.guessed(self.c, 1)['words'][0]['norm']
        r, code = vs.guess(self.c, 1, {'word': w, 'back': True})
        self.assertEqual((code, r['back'], r['fresh'], r['skipped']), (200, True, True, b0['skipped'] - 1))
        b1 = vs.overview(self.c, 1)['book']
        self.assertEqual((b1['skipped'], b1['left']), (b0['skipped'] - 1, b0['left'] + 1))
        self.assertTrue(vs.guessed(self.c, 1)['words'][0]['back']); self.assertEqual(vs.guessed(self.c, 1)['back'], 1)
        q = vs.queue(self.c, 1)
        self.assertEqual(q['items'][0]['text'].lower(), w)  # first in line among the new words (the most common)
        # taken back while never studied: out of the plan again, as before
        r, code = vs.guess(self.c, 1, {'word': w, 'back': False})
        self.assertEqual((code, r['back']), (200, False))
        self.assertIsNone(self.c.execute('SELECT 1 FROM next_cards WHERE user_id=1 AND norm=?', (w,)).fetchone())
        self.assertEqual(vs.overview(self.c, 1)['book']['skipped'], b0['skipped'])
        # once studied, it stays to learn (the word list's 标为熟知 is the way out then)
        vs.guess(self.c, 1, {'word': w, 'back': True})
        cid = self.c.execute('SELECT id FROM next_cards WHERE user_id=1 AND norm=?', (w,)).fetchone()[0]
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        self.assertEqual(vs.guess(self.c, 1, {'word': w, 'back': False})[1], 409)
        self.assertEqual(vs.guessed(self.c, 1)['words'][0]['fresh'], False)
        self.assertEqual(vs.guess(self.c, 1, {'word': 'zzzz', 'back': True})[1], 404)  # not one of them

    def test_a_word_put_back_that_the_dictionary_lacks(self):
        """估计已会: a word of the book with no dictionary entry is put back too (it raised KeyError, 2026-12-01 audit)."""
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9})
        vs.score_test(self.c, 1, self.known_up_to_mid())
        w = vs.guessed(self.c, 1)['words'][0]['norm']
        with patch.object(vs.nx, 'dictionary', return_value={}):
            r, code = vs.guess(self.c, 1, {'word': w, 'back': True})
        self.assertEqual((code, r['back']), (200, True))
        self.assertEqual(tuple(self.c.execute('SELECT text, meaning FROM next_cards WHERE user_id=1 AND norm=?', (w,)).fetchone()), (w, ''))

    def test_all_of_them_back_into_the_plan_and_out_again(self):
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9})
        vs.score_test(self.c, 1, self.known_up_to_mid())
        n = vs.overview(self.c, 1)['book']['skipped']
        g, code = vs.guess(self.c, 1, {'all': False})
        self.assertEqual((code, g['on'], g['total']), (200, False, n))  # still listed, now as in the plan
        b = vs.overview(self.c, 1)['book']
        self.assertEqual((b['skipped'], b['guess']['on']), (0, False))
        q = vs.queue(self.c, 1)  # the book's most common words come first again
        ranks = [self.c.execute('SELECT rank FROM next_cards WHERE id=?', (i['id'],)).fetchone()[0] for i in q['items']]
        self.assertTrue(ranks and min(ranks) <= 5000, ranks)
        g, _ = vs.guess(self.c, 1, {'all': True})
        self.assertTrue(g['on']); self.assertEqual(vs.plan(self.c, 1)['skip_rank'], 5000)
        # the words introduced meanwhile have cards: they stay to learn, the rest is left out again
        self.assertEqual(vs.overview(self.c, 1)['book']['skipped'], n - sum(1 for r in ranks if r <= 5000))

    def test_a_test_taken_before_the_plan_counts_when_the_plan_is_made(self):
        r = vs.score_test(self.c, 1, self.known_up_to_mid())[0]  # no plan yet (or a guest's test saved after signing in)
        self.assertIsNone(vs.plan(self.c, 1)); self.assertIsNone(r['guess'])
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9})
        p = vs.plan(self.c, 1)
        self.assertEqual((p['estimate'], p['skip_rank'], p['test_skip']), (r['estimate'], 5000, 5000))
        self.assertTrue(vs.overview(self.c, 1)['book']['guess']['on'])
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 10, 'retention': 0.9, 'skip_known': False})
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 15, 'retention': 0.9})  # a later change: the learner's choice kept
        self.assertEqual(vs.plan(self.c, 1)['skip_rank'], 0)

    def test_a_new_words_first_card_is_to_study_not_a_question(self):
        import shutil, subprocess
        js = (self.SRC / '60-review.js').read_text(encoding='utf-8')
        ask = re.search(r'    function ask\(quiet\) \{.*?\n    \}\n', js, re.S).group(0)
        self.assertLess(ask.index('if (firstSight(c)) return study(quiet);'), ask.index("choices = ['认识', '模糊', '不认识']"))
        study = re.search(r'    function study\(quiet\) \{.*?\n    \}\n', js, re.S).group(0)
        self.assertIn('data-study>下一个', study); self.assertIn('answerHTML()', study)
        self.assertIn('items.splice(Math.min(items.length, i + STUDY_GAP), 0, { ...c, studied: true })', study)  # asked later
        for s in ('api(', 'rate(', 'tally', 'missed', 'doneIds'):  # nothing sent or counted for the look: the end page as before
            self.assertNotIn(s, study)
        if not shutil.which('node'):
            self.skipTest('no node')
        fs = re.search(r'    const firstSight = x => .*?;\n', js).group(0)
        cases = [{'state': 'new', 'reps': 0, 'source': 'book', 'kind': 'word'},
                 {'state': 'new', 'reps': 0, 'source': 'import', 'kind': 'phrase'},
                 {'state': 'new', 'reps': 0, 'source': 'book', 'kind': 'word', 'studied': True},  # the second appearance: asked
                 {'state': 'learning', 'reps': 1, 'source': 'book', 'kind': 'word'},
                 {'state': 'new', 'reps': 0, 'source': 'reading', 'kind': 'word'},  # saved while reading: looked up already
                 {'state': 'new', 'reps': 0, 'source': 'mistake', 'kind': 'question'}]
        out = json.loads(subprocess.run(['node', '-e', fs + f'console.log(JSON.stringify({json.dumps(cases)}.map(firstSight)))'],
                                        capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out, [True, True, False, False, False, False])
        # the server: a new word's first rating is still its first answer (one review row, a learning step)
        vs.save_plan(self.c, 1, {'book': 'cet6', 'daily_new': 3, 'retention': 0.9})
        q = vs.queue(self.c, 1)
        first = q['items'][0]
        self.assertEqual((first['state'], first['reps'], first['source']), ('new', 0, 'book'))
        r = vs.rate(self.c, 1, {'id': first['id'], 'rating': 'good'})[0]
        self.assertEqual(r['card']['state'], 'learning')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews WHERE user_id=1').fetchone()[0], 1)


class PhoneticAccentTests(unittest.TestCase):
    """PRODUCT-CHANGES 10 (音标和朗读口音一致): the dictionary's transcriptions are British; they always show, and with an
    American voice (S.voice us-*, the default) they are marked 「英」 (英式音标 for a screen reader), on every page."""
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def test_the_dictionarys_transcriptions_are_british(self):
        d = nx.dictionary()
        for w, ph in (('water', 'ˈwɔːtə'), ('car', 'kɑː'), ('hot', 'hɒt'), ('go', 'əʊ'), ('nurse', 'nɜːs')):
            self.assertIn(ph, d[w]['phonetic'], w)  # no r after a vowel, ɒ and əʊ: British, not American

    def test_with_an_american_voice_it_is_marked_british(self):
        import shutil, subprocess
        head = (self.SRC / '00-head.js').read_text(encoding='utf-8')
        self.assertIn("const PH_ACCENT = 'uk';", head)
        for f in ('60-review.js', '50-words.js', '30-lookup.js', '21-study-listen.js', '42-exam.js', '72-sounds.js'):
            js = (self.SRC / f).read_text(encoding='utf-8')
            self.assertIn('phHTML(', js, f)
            self.assertNotRegex(js, r'esc\((?:c|w|x|e)\.phonetic', f)  # none drawn without the mark
        self.assertIn('.ph-tag{', (self.SRC / '30-words.css').read_text(encoding='utf-8'))
        self.assertIn('音标前面标一个「英」', (self.SRC / '81-me.js').read_text(encoding='utf-8'))
        if not shutil.which('node'):
            self.skipTest('no node')
        fn = re.search(r"  const PH_ACCENT = 'uk';\n  function phHTML\(p\) \{.*?\n  \}\n", head, re.S).group(0)
        stub = "const S = {}; let LANG = 'zh'; const zhEn = (zh, en) => LANG === 'en' ? en : zh; const esc = s => String(s).replace(/</g, '&lt;');"
        js = stub + fn + """const out = []; for (const v of ['us-f', 'uk-m', '']) { S.voice = v; out.push(phHTML('[ˈwɔːtə]'), phHTML(null)); }
          LANG = 'en'; S.voice = 'us-m'; out.push(phHTML('[kɑː]')); console.log(JSON.stringify(out));"""
        out = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
        mark = lambda zh, sr, p: f'<span class="ph-uk"><span class="ph-tag" aria-hidden="true">{zh}</span><span class="sr-only">{sr}</span>{p}</span>'
        self.assertEqual(out, [mark('英', '英式音标', '[ˈwɔːtə]'), '', '[ˈwɔːtə]', '', mark('英', '英式音标', '[ˈwɔːtə]'), '',  # no voice: us-f
                               mark('UK', 'UK phonetics', '[kɑː]')])


class ExamTagTests(unittest.TestCase):
    """PRODUCT-CHANGES 10 (词卡上的考试标签): a word card's 详细 line names the exam of the book being learned (or the
    learner's exam), the other exams' lists behind 「+N」; with neither, up to three as before."""
    setUp, tearDown = BacklogTests.setUp, BacklogTests.tearDown
    SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

    def test_the_review_names_the_books_exam(self):
        self.assertIsNone(vs.exam_focus(self.c, 1))
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 5, 'retention': 0.9})  # a frequency book: no exam
        self.assertIsNone(vs.exam_focus(self.c, 1))
        with patch.object(nx, 'profile', lambda c, uid: {'exam': 'cet6'}):
            self.assertEqual(vs.exam_focus(self.c, 1), 'cet6')  # the learner's exam, with a frequency book
        vs.save_plan(self.c, 1, {'book': 'cet4', 'daily_new': 5, 'retention': 0.9})
        self.assertEqual(vs.exam_focus(self.c, 1), 'cet4')
        q = vs.queue(self.c, 1)
        self.assertEqual(q['exam'], 'cet4')
        words = [x for x in q['items'] if x['kind'] == 'word']
        self.assertTrue(words and all('cet4' in x['tags'] for x in words))  # all from the 四级 book
        # a data book (专四 is not an ECDICT tag): a word in its list gets the tag for the line
        if 'tem4' in vs.book_words():
            w = vs.book_words()['tem4'][0][1]
            with patch.object(vs, 'exam_focus', lambda c, uid: 'tem4'):
                out = vs._focus({'items': [{'text': w, 'tags': []}, {'text': 'zzzz', 'tags': ['gre']}]}, self.c, 1)
            self.assertEqual([x['tags'] for x in out['items']], [['tem4'], ['gre']])
            shared = ['gre']  # the dictionary's cached list for the word: never changed in place (2026-12-01 audit)
            with patch.object(vs, 'exam_focus', lambda c, uid: 'tem4'):
                out = vs._focus({'items': [{'text': w, 'tags': shared}]}, self.c, 1)
            self.assertEqual((out['items'][0]['tags'], shared), (['gre', 'tem4'], ['gre']))

    def test_the_line_shows_that_exam_and_folds_the_rest(self):
        import shutil, subprocess
        js = (self.SRC / '60-review.js').read_text(encoding='utf-8')
        self.assertIn('const [mine, rest] = examTags(c.tags, first.exam);', js)
        self.assertIn('id="tagsMore" aria-expanded="false"', js)
        self.assertIn("'还有 {n} 个考试的词表里有这个词':", (self.SRC / '01-en-words.js').read_text(encoding='utf-8'))
        if not shutil.which('node'):
            self.skipTest('no node')
        fn = re.search(r"    const TAGS = \{.*?\};\n", js).group(0) + re.search(r"    const examTags = .*?;\n", js).group(0)
        cases = [(['cet4', 'ielts', 'gre'], 'cet4'), (['ielts', 'gre'], 'cet6'), (['cet6', 'ky', 'ielts', 'toefl'], None), ([], 'cet4'), (None, None)]
        out = json.loads(subprocess.run(['node', '-e', fn + f'console.log(JSON.stringify({json.dumps(cases)}.map(a => examTags(...a))))'],
                                        capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out, [[['四级'], ['雅思', 'GRE']], [[], ['雅思', 'GRE']], [['六级', '考研', '雅思'], []], [[], []], [[], []]])
