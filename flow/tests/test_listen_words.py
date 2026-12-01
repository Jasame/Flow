"""随身听: the words of a lesson (listen_words.py)."""
import datetime, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, listen_words as lw, next_service as nx, vocab_service as vs

NOW = datetime.datetime(2026, 12, 1, 15, 0, tzinfo=nx.TZ).timestamp()
DAY = 86400


class SpokenChineseTests(unittest.TestCase):
    def test_a_first_part_that_is_only_a_note_is_passed_over(self):
        for word, said in (('lay', '放，铺'), ('found', '建立，创立'), ('saw', '锯')):
            self.assertEqual(lw.spoken_zh(nx.dictionary()[word]['meaning']), said, word)

    def test_two_senses_without_part_of_speech_notes_or_symbols(self):
        self.assertEqual(lw.spoken_zh('v. 意思是, 意味着, 打算；adj. 吝啬的'), '意思是，意味着')
        self.assertEqual(lw.spoken_zh('vt. & vi. 挣（钱）, [计] 产生'), '挣，产生')
        self.assertEqual(lw.spoken_zh('n. <<可兰经>>'), '可兰经')
        self.assertEqual(lw.spoken_zh('prep. 在...之间'), '在…之间')
        self.assertEqual(lw.spoken_zh('n. T恤'), 'T恤')

    def test_cut_between_senses_and_a_long_single_sense_whole(self):
        self.assertEqual(lw.spoken_zh('n. 屋子与花园之间的石砌空地, 露台与天井'), '屋子与花园之间的石砌空地')
        long = '屋子与花园之间的一片供晴天休息用的石砌空地'
        self.assertEqual(lw.spoken_zh('n. ' + long), long)

    def test_only_the_meaning_of_a_saved_note_is_said(self):
        self.assertEqual(lw.spoken_zh('有点乱｜a bit of a + 名词，让批评听起来轻一点：…'), '有点乱')
        self.assertEqual(lw.spoken_zh('更正式：用 would you mind 比直接用 can you 更礼貌'), '')
        self.assertEqual(lw.spoken_zh('n. 驾驶/操纵气球的人'), '驾驶或操纵气球的人')
        self.assertEqual(lw.spoken_zh('n. 〈植〉牛至'), '牛至')

    def test_no_chinese_is_empty(self):
        for m in ('', None, 'adj. = Euramerican', 'pron. （作动词的宾语时）'):
            self.assertEqual(lw.spoken_zh(m), '', repr(m))

    def test_almost_every_dictionary_word_can_be_said(self):
        silent = [w for w, e in nx.dictionary().items() if not lw.spoken_zh(e['meaning'])]
        self.assertLess(len(silent), 10, silent[:20])


class LessonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'v.db'); self.p.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'): self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        self.words = iter(w for w, e in nx.dictionary().items() if w.isalpha() and len(w) > 4 and lw.spoken_zh(e['meaning']))

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def card(self, state='review', due=-3600, last=-3 * DAY, uid=1, text=None, meaning='n. 东西', source='saved', kind='word', known=0, stability=5):
        text = text or next(self.words)
        cur = self.c.execute('INSERT INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,stability,difficulty,last,source,known)'
                             ' VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                             (uid, text, text.lower(), meaning, '', '', kind, NOW - 10 * DAY, NOW + due, state,
                              None if state == 'new' else stability, 5, None if state == 'new' else NOW + last, source, known))
        self.c.commit()
        return cur.lastrowid

    def review(self, cid, rating, ago, uid=1):
        self.c.execute('INSERT INTO next_reviews(user_id,card,rating,created) VALUES(?,?,?,?)', (uid, cid, rating, NOW - ago)); self.c.commit()

    def full(self, p):
        return [x for s in p['segments'] if s['kind'] == 'words' for x in s['items']]

    def plan(self, minutes=10, **kw):
        return lw.plan(self.c, 1, minutes, now=NOW, **kw)

    def test_only_reads(self):
        vs.save_plan(self.c, 1, {'book': 'core', 'daily_new': 10})  # a plan whose new words are not created yet
        for _ in range(5): self.card()
        before = self.c.total_changes
        p = self.plan(20)
        self.assertEqual((self.c.total_changes, p['words']), (before, 5))

    def test_no_cards_no_segments(self):
        p = self.plan()
        self.assertEqual((p['words'], p['segments'], p['seconds']), (0, [], 0))
        self.assertRaises(ValueError, self.plan, 15)

    def test_a_third_each_for_misses_and_new_words_then_the_weakest_due(self):
        wrong = [self.card(due=5 * DAY) for _ in range(6)]
        for k, cid in enumerate(wrong): self.review(cid, 'again', 3600 + k)
        new = [self.card('new') for _ in range(6)]
        due = [self.card(last=-(30 - k) * DAY) for k in range(10)]  # the first is the longest unseen: weakest
        got = [x['card'] for x in self.full(self.plan())]
        self.assertEqual(len(got), 12)
        self.assertEqual(set(got), set(wrong[:4] + new[:4] + due[:4]))
        self.assertTrue({wrong[0], new[0], due[0]} <= set(got[:4]))  # every group mixes the sources

    def test_a_miss_older_than_three_days_is_not_recent(self):
        old, recent = self.card(due=5 * DAY), self.card(due=5 * DAY)
        self.review(old, 'again', 3 * DAY); self.review(recent, 'again', 2 * DAY)
        for _ in range(12): self.card()
        got = {x['card'] for x in self.full(self.plan())}
        self.assertIn(recent, got); self.assertNotIn(old, got)

    def test_places_left_over_go_to_new_words_then_todays_then_learned(self):
        new = [self.card('new') for _ in range(7)]
        done = self.card(due=5 * DAY); self.review(done, 'good', 600)
        learned = [self.card(due=5 * DAY, last=-(9 - k) * DAY) for k in range(8)]
        got = {x['card'] for x in self.full(self.plan())}
        self.assertEqual(got, set(new + [done] + learned[:4]))

    def test_what_is_left_out(self):
        self.card(known=1); self.card(kind='sentence', text='I would like some tea.'); self.card(source='mistake', kind='fix')
        self.card(meaning='句型｜例：So do I.', kind='phrase', text='so do i'); self.card(uid=2)
        self.card('new', due=9 * 3600)  # saved today, first reviewed tomorrow: still a word of the learner's, as a fill
        quiet = self.card(kind='phrase', text='kick off', meaning='')
        keep = self.card()
        p = self.plan()
        self.assertEqual([x['card'] for x in self.full(p)], [keep])
        self.assertEqual(p['left_out'], [{'card': quiet, 'text': 'kick off', 'why': 'no_zh'}])

    def test_extra_misses_do_not_come_before_the_rest_of_the_new_words(self):
        wrong = [self.card(due=5 * DAY) for _ in range(12)]
        for k, cid in enumerate(wrong): self.review(cid, 'again', 2 * DAY + k)
        new = [self.card('new') for _ in range(12)]
        got = {x['card'] for x in self.full(self.plan())}
        self.assertEqual((len(got & set(wrong)), len(got & set(new))), (4, 8))

    def test_both_rounds_get_their_share_of_every_source(self):
        new = {self.card('new') for _ in range(12)}
        for _ in range(30): self.card()
        p = self.plan(20)
        rounds = [[x['card'] for s in p['segments'] if s['kind'] == 'words' and s['title'].startswith(f'第 {k} 轮') for x in s['items']] for k in (1, 2)]
        self.assertEqual([len(set(r) & new) for r in rounds], [4, 4])
        for s in (s for s in p['segments'] if s['kind'] == 'words'):
            self.assertLess(len({x['card'] for x in s['items']} & new), 4, s['title'])

    def test_a_word_only_heard_waits_until_it_is_reviewed(self):
        cards = [self.card(last=-(40 - k) * DAY) for k in range(16)]
        heard = {cid: NOW - 3600 for cid in cards[:4]}
        got = {x['card'] for x in self.full(self.plan(heard=heard))}
        self.assertEqual(got, set(cards[4:]))
        # reviewed since it was heard (last review 40 days ago, heard 50): in its usual place again
        self.assertIn(cards[0], {x['card'] for x in self.full(self.plan(heard={cards[0]: NOW - 50 * DAY}))})

    def test_the_heard_record_is_read_when_it_is_there(self):
        cards = [self.card(last=-(40 - k) * DAY) for k in range(13)]
        fake = types.SimpleNamespace(heard_cards=lambda c, uid, since: {cards[0]: NOW - 3600})
        with patch.dict(sys.modules, {'relisten_service': fake}):
            self.assertEqual({x['card'] for x in self.full(self.plan())}, set(cards[1:]))

    def test_every_word_three_times_in_this_order(self):
        for _ in range(12): self.card()
        segs = self.plan()['segments']
        self.assertEqual([s['kind'] for s in segs], ['words', 'review'] * 3 + ['review'])
        self.assertEqual([len(s['items']) for s in segs], [4] * 6 + [12])
        ids = lambda s: [x['card'] for x in s['items']]
        for g in range(3):
            self.assertEqual(ids(segs[2 * g]), ids(segs[2 * g + 1]))  # the quick round keeps the order
            self.assertEqual(sorted(ids(segs[6])[4 * g:4 * g + 4]), sorted(ids(segs[2 * g])))  # the last round: by group
        self.assertEqual(set(segs[1]['items'][0]), {'card', 'text', 'norm', 'zh', 'pause'})
        self.assertEqual(segs[0]['items'][0]['norm'], segs[0]['items'][0]['text'].lower())  # the key of its recording

    def test_small_lessons_balance_the_groups(self):
        for _ in range(5): self.card()
        self.assertEqual([len(s['items']) for s in self.plan()['segments']], [3, 3, 2, 2, 5])
        self.c.execute('DELETE FROM next_cards'); self.card()
        self.assertEqual([s['kind'] for s in self.plan()['segments']], ['words', 'review'])

    def test_twenty_minutes_is_two_rounds_of_different_words(self):
        for _ in range(30): self.card()
        p = self.plan(20)
        first = [x['card'] for x in self.full(p)]
        self.assertEqual((p['words'], len(set(first)), len(p['segments'])), (24, 24, 14))
        self.assertTrue(p['segments'][0]['title'].startswith('第 1 轮 · '))
        self.assertTrue(p['segments'][-1]['title'].startswith('第 2 轮 · '))
        for minutes in (10, 20):  # the word part is about half of the lesson
            self.assertTrue(minutes * 20 < self.plan(minutes)['seconds'] < minutes * 40, self.plan(minutes)['seconds'])

    def test_asked_again_the_same_day_it_is_the_same_lesson(self):
        for _ in range(14): self.card()
        a, b = self.plan(), lw.plan(self.c, 1, 10, now=NOW + 600)
        self.assertEqual((a['lesson'], [[x['card'] for x in s['items']] for s in a['segments']]),
                         (b['lesson'], [[x['card'] for x in s['items']] for s in b['segments']]))

    def test_the_order_does_not_drift_during_the_day(self):
        for k in range(10): self.card(stability=1, last=-2 * DAY - k * 600)
        for k in range(10): self.card(stability=10, last=-20 * DAY - k * 600)
        self.assertEqual({lw.plan(self.c, 1, 10, now=NOW + m * 60)['lesson'] for m in (0, 10, 60, 180)}.__len__(), 1)

    def test_pause_meaning_and_example(self):
        new = self.card('new', text='abandon', source='book', meaning='n. 旧的意思')
        old = self.card(text='kick off', kind='phrase', meaning='开始')
        items = {x['card']: x for x in self.full(self.plan())}
        self.assertEqual((items[new]['pause'], items[new]['new'], items[old]['pause'], items[old]['new']), (2, True, 3, False))
        self.assertEqual(items[new]['zh'], lw.spoken_zh(nx.dictionary()['abandon']['meaning']))  # a book word: the dictionary's
        self.assertIsNone(items[old]['example'])

    def test_example_prefers_a_short_recording_else_the_text_alone(self):
        long, short = 'x ' * 80, 'A short one.'
        rec = lambda text, audio: {'pack': 'p', 'i': 1, 'text': text, 'form': 'w', 'title': 't', 'audio': audio}
        with patch.object(vs, 'examples', return_value=[rec(long, 1), rec(short, 1)]):
            self.assertEqual(lw.example_for(self.c, 'w', 'B1'), {'text': short, 'pack': 'p', 'i': 1, 'audio': 1})
        with patch.object(vs, 'examples', return_value=[rec(long + long, 1), rec(long, 1)]):
            self.assertEqual(lw.example_for(self.c, 'w', 'B1')['text'], long)
        with patch.object(vs, 'examples', return_value=[]):
            self.c.execute("INSERT INTO next_word_examples(norm,sentence,translation,sense,created) VALUES('zzzz','An AI sentence.','','',0)")
            self.assertEqual(lw.example_for(self.c, 'zzzz', 'B1'), {'text': 'An AI sentence.'})
            self.assertIsNone(lw.example_for(self.c, 'qqqq', 'B1'))


if __name__ == '__main__':
    unittest.main()
