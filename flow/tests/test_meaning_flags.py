"""释义准确率 (2026-12-09): 「这条不对」 on dictionary meanings, how long reports wait, and the error rate (word_lookup)."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, flow_admin as fa, next_service as nx, vocab_service as vs, word_lookup as wl

GOOD = {'known': True, 'pos': ['phr.'], 'senses': ['对…一无所知'], 'example': 'I was totally clueless about the new rules.', 'translation': '我对新规定一无所知。'}
OP = {'email': 'a@example.test', 'role': 'admin', 'label': 'a'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        self.e = patch.dict(os.environ, {'FLOW_AI_USER_DAILY_LIMIT': '0'}); self.e.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other', 'third'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()

    def tearDown(self):
        self.c.close(); self.e.stop(); self.p.stop(); self.tmp.cleanup()

    def counts(self):
        return dict(self.c.execute('SELECT what, SUM(n) FROM next_lookup_counts GROUP BY what').fetchall())

    def console(self):
        return fa.console_get(self.c, '/lookup-flagged', lambda k, d=None: d, OP)

    def ask(self, q, uid=1):
        def model(messages, *a, **k):
            return json.dumps(GOOD, ensure_ascii=False), 'stop'
        with patch('chat_service.request_model', model), patch('lab_service.ai_enabled', return_value=True):
            return wl.explain(self.c, uid, {'q': q})


class MeaningFlagTests(Base):
    def test_a_report_waits_in_the_console_and_nothing_is_taken_down(self):
        o, code = wl.flag_meaning(self.c, 1, {'w': ' Commute ', 'why': 'missing', 'note': ' 缺了  通勤 '})
        self.assertEqual(code, 200)
        self.assertEqual(wl.find(self.c, 2, {'q': 'commute'})[0]['entry']['meaning'], nx.dictionary()['commute']['meaning'])
        got = self.console()['meanings']
        self.assertEqual([(x['word'], x['people'], x['whys'], x['notes']) for x in got], [('commute', 1, {'missing': 1}, ['缺了 通勤'])])
        self.assertEqual(got[0]['meaning'], nx.dictionary()['commute']['meaning'])
        self.assertNotIn('user_id', json.dumps(got))  # nobody's name or id on the page

    def test_the_same_learner_again_updates_one_open_report(self):
        wl.flag_meaning(self.c, 1, {'w': 'commute', 'why': 'wrong'})
        wl.flag_meaning(self.c, 1, {'w': 'commute', 'why': 'typo', 'note': 'x'})
        wl.flag_meaning(self.c, 2, {'w': 'commute', 'why': 'bogus'})
        got = self.console()['meanings'][0]
        self.assertEqual((got['people'], got['whys']), (2, {'typo': 1, 'other': 1}))
        self.assertEqual(self.counts().get('flag-dict'), 2)

    def test_only_dictionary_words_and_a_daily_cap(self):
        self.assertEqual(wl.flag_meaning(self.c, 1, {'w': 'blorptastic'})[1], 404)
        self.assertEqual(wl.flag_meaning(self.c, 1, {'w': 12})[1], 404)
        now = time.time()
        words = [w for w in list(nx.dictionary())[:wl.MEANING_DAY + 1]]
        for w in words[:wl.MEANING_DAY]:
            self.assertEqual(wl.flag_meaning(self.c, 1, {'w': w}, now)[1], 200)
        self.assertEqual(wl.flag_meaning(self.c, 1, {'w': words[-1]}, now)[1], 429)
        self.assertEqual(wl.flag_meaning(self.c, 1, {'w': words[0], 'why': 'typo'}, now)[1], 200)  # an open one: an update

    def test_the_learner_takes_it_back(self):
        wl.flag_meaning(self.c, 1, {'w': 'commute'})
        self.assertEqual(wl.unflag_meaning(self.c, 2, {'w': 'commute'})[1], 404)
        self.assertEqual(wl.unflag_meaning(self.c, 1, {'w': 'commute'})[1], 200)
        self.assertEqual(self.console()['meanings'], [])
        self.assertEqual(self.counts().get('flag-dict'), 0)  # taken back: not a report

    def test_a_held_meaning_cannot_be_reported(self):
        with patch.object(nx, 'meanings_held', return_value=frozenset({'commute'})):
            self.assertEqual(wl.flag_meaning(self.c, 1, {'w': 'commute'})[1], 409)

    def test_the_console_closes_a_word_and_logs_it(self):
        wl.flag_meaning(self.c, 1, {'w': 'commute'}); wl.flag_meaning(self.c, 2, {'w': 'commute'})
        self.assertEqual(fa.console_post(self.c, '/lookup-flagged/meaning', {'word': 'commute', 'outcome': 'maybe'}, OP)[1], 400)
        self.assertEqual(fa.console_post(self.c, '/lookup-flagged/meaning', {'word': 'Commute', 'outcome': 'fixed'}, OP)[1], 200)
        self.assertEqual(fa.console_post(self.c, '/lookup-flagged/meaning', {'word': 'commute', 'outcome': 'ok'}, OP)[1], 404)
        self.assertEqual(self.console()['meanings'], [])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_meaning_flags WHERE outcome='fixed'").fetchone()[0], 2)
        # after closing, the learner may report the word again
        self.assertEqual(wl.flag_meaning(self.c, 1, {'w': 'commute'})[1], 200)
        self.assertEqual(self.console()['meanings'][0]['people'], 1)

    def test_handled_reports_go_after_180_days_and_counts_after_a_year(self):
        wl.flag_meaning(self.c, 1, {'w': 'commute'}); wl.meaning_close(self.c, 'commute', 'ok', now=time.time() - 181 * 86400)
        wl.flag_meaning(self.c, 2, {'w': 'commute'})
        self.c.execute("INSERT INTO next_lookup_counts(day, what, n) VALUES('2000-01-01', 'shown-dict', 5)"); self.c.commit()
        self.assertEqual(wl.counts_prune(self.c), 2)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_meaning_flags').fetchone()[0], 1)  # the open one stays

    def test_api_routes(self):
        self.assertEqual(nx.post(self.c, 1, '/api/next/lookup/meaning-flag', {'w': 'commute', 'why': 'wrong'})[1], 200)
        self.assertEqual(nx.post(self.c, 1, '/api/next/lookup/meaning-unflag', {'w': 'commute'})[1], 200)
        self.assertEqual(wl.post(self.c, None, '/api/next/lookup/meaning-flag', {'w': 'commute'})[1], 401)


class WaitTests(Base):
    def test_waiting_counts_each_kind_and_marks_the_late_ones(self):
        self.ask('totally clueless'); wl.flag(self.c, 2, {'q': 'totally clueless'})
        wl.flag_meaning(self.c, 1, {'w': 'commute'}, now=time.time() - 30 * 3600)
        wl.flag_meaning(self.c, 2, {'w': 'commute'})  # the same word: one item, since the first report
        w = wl.waiting(self.c)
        self.assertEqual((w['count'], w['late']), (2, 1))
        self.assertGreaterEqual(w['oldest'], 30)
        self.assertEqual(self.console()['waiting'], w)

    def test_the_first_report_time_is_kept_until_it_is_put_back(self):
        self.ask('totally clueless')
        wl.flag(self.c, 2, {'q': 'totally clueless'})
        t0 = self.c.execute('SELECT flagged_at FROM next_lookup_ai').fetchone()[0]
        self.assertIsNotNone(t0)
        self.c.execute('UPDATE next_lookup_ai SET flagged_at=flagged_at-3600'); self.c.commit()
        wl.flag(self.c, 3, {'q': 'totally clueless'})
        self.assertAlmostEqual(self.c.execute('SELECT flagged_at FROM next_lookup_ai').fetchone()[0], t0 - 3600, places=3)
        self.assertEqual(wl.flagged(self.c)[0]['flagged_at'], self.c.execute('SELECT flagged_at FROM next_lookup_ai').fetchone()[0])
        wl.put_back(self.c, 'totally clueless', 'zh')
        self.assertIsNone(self.c.execute('SELECT flagged_at FROM next_lookup_ai').fetchone()[0])
        self.assertEqual(wl.waiting(self.c)['count'], 0)

    def test_an_old_database_gets_the_column(self):
        c = self.c
        c.execute('DROP TABLE next_lookup_ai')
        c.execute('CREATE TABLE next_lookup_ai(key TEXT PRIMARY KEY, q TEXT NOT NULL, lang TEXT NOT NULL, data TEXT NOT NULL, '
                  'flagged INTEGER NOT NULL DEFAULT 0, hidden INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL)')
        wl.schema(c); wl.schema(c)
        self.assertIn('flagged_at', {r[1] for r in c.execute('PRAGMA table_info(next_lookup_ai)')})


class RateTests(Base):
    def test_shown_and_reported_are_counted_with_no_one_kept(self):
        wl.find(self.c, 1, {'q': 'commute'}); wl.find(self.c, None, {'q': 'cities'})  # a guest cannot report: not counted
        nx.get(self.c, 1, '/api/next/lookup', {'w': ['commute']})
        nx.get(self.c, None, '/api/next/lookup', {'w': ['commute']})  # /about's sound demo
        nx.get(self.c, 1, '/api/next/lookup', {'w': ['commute']})
        self.ask('totally clueless'); self.ask('totally clueless', uid=2)
        wl.flag(self.c, 3, {'q': 'totally clueless'})
        self.ask('totally clueless')  # held now: not shown
        got = self.counts()
        self.assertEqual((got.get('shown-dict'), got.get('shown-ai'), got.get('flag-ai')), (3, 2, 1))
        cols = {r[1] for r in self.c.execute('PRAGMA table_info(next_lookup_counts)')}
        self.assertEqual(cols, {'day', 'what', 'n'})

    def test_a_held_meaning_is_not_counted_as_shown(self):
        with patch.object(nx, 'meanings_held', return_value=frozenset({'commute'})):
            wl.find(self.c, 1, {'q': 'commute'})
            nx.get(self.c, 1, '/api/next/lookup', {'w': ['commute']})
        self.assertIsNone(self.counts().get('shown-dict'))

    def test_the_rate_adds_word_cards_answered_with_the_dictionary_meaning(self):
        cid = nx.save_card(self.c, 1, {'text': 'commute'})[0]['card']['id']
        own = nx.save_card(self.c, 1, {'text': 'borrow', 'meaning': '借'})[0]['card']['id']
        self.assertEqual(vs.rate(self.c, 1, {'id': own, 'rating': 'good'})[1], 200)  # the learner's own meaning: not counted
        self.assertEqual(vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})[1], 200)
        self.assertEqual(self.counts().get('shown-card'), 1)
        vs.undo(self.c, 1, {'id': cid}); self.assertEqual(self.counts().get('shown-card'), 0)
        vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})
        wl.find(self.c, 1, {'q': 'commute'})
        wl.flag_meaning(self.c, 1, {'w': 'commute'})
        r = wl.rates(self.c)
        self.assertEqual((r['dict']['shown'], r['dict']['flags'], r['dict']['per_k']), (2, 1, 500.0))
        self.assertIsNone(r['ai']['per_k'])
        self.assertEqual(self.console()['rates'], r)


class CardTests(Base):
    def test_a_card_with_the_dictionary_meaning_offers_the_report(self):
        cid = nx.save_card(self.c, 1, {'text': 'commute'})[0]['card']['id']
        own = nx.save_card(self.c, 1, {'text': 'borrow', 'meaning': '我自己写的意思'})[0]['card']['id']
        rows = {r['id']: r for r in self.c.execute('SELECT * FROM next_cards WHERE user_id=1')}
        self.assertTrue(vs.card_out(rows[cid], c=self.c).get('meaning_dict'))
        self.assertFalse(vs.card_out(rows[own], c=self.c).get('meaning_dict'))
        first = nx.dictionary()['commute']['meaning'].split('；')[0]  # the learner cut it short: theirs now
        self.assertFalse(nx.dict_copy('commute', first) and first != nx.dictionary()['commute']['meaning'])


if __name__ == '__main__':
    unittest.main()
