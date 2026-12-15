"""「这句话用英语怎么说」 (say_grade, say_service; P04-1, A0 2026-12-15), against G1's contract (handoff-1215/G1-events.md,
G1-rules.md) and B2.md §5: how an answer is judged (another good line is never a miss), what a kept line asks and when, what
a retest may show, what is recorded, and that deleting a line takes all of it. The 内测版 only."""
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import account_data, app, fsrs, history_service, next_service as nx, progress_service as ps  # noqa: E402
import say_grade as sg, say_service as ss, vocab_service as vs, word_lookup as wl  # noqa: E402

DAY = 86400
CATCH = 'say:didnt-react/didnt-catch'
EAR = 'say:put-on-hold/wait-and-see'


def every():
    for it in sg.intents().values():
        for s in it['senses']:
            yield it, s


class GradeTests(unittest.TestCase):
    def judge(self, unit, text, pid=None):
        it, s = sg.sense(unit)
        return sg.judge(it, s, text, sg.scene(s, pid) if pid else None)[0]

    def test_every_line_in_the_samples_is_judged_as_what_it_is(self):
        for it, s in every():
            for line, want in [(s['say'], 'exact'), *[(x, 'equivalent') for x in s['also_ok']],
                               *[(a['text'], a['kind']) for a in s['avoid']]]:
                for typed in (line, line.lower().rstrip('.?!'), line.replace("'", '’'), 'Oh, ' + line, line + ' Thanks!'):
                    self.assertEqual(sg.judge(it, s, typed)[0], want, (it['id'], s['id'], typed))

    def test_another_sense_of_the_intent_is_not_a_miss(self):
        for it, s in every():
            for o in it['senses']:
                if o is not s:
                    for line in [o['say'], *o['also_ok']]:
                        self.assertEqual(sg.judge(it, s, line), ('sense_mismatch', {'means': o['label']}), (s['id'], line))

    def test_spelling_contractions_and_a_missing_apostrophe_count_the_same(self):
        for typed in ('I did not catch that', 'i didnt catch that', "Sorry, I didn't catch that. Could you say it again?",
                      "Sorry I didn't catch that", "Hey! I didn't catch that, could you say it again?", "I didn't catch that and I need the number"):
            self.assertEqual(self.judge(CATCH, typed), 'exact', typed)
        for typed in ("I didn't realize it at the time.", 'I did not realise it at the time'):
            self.assertEqual(self.judge('say:didnt-react/didnt-realise', typed), 'exact', typed)
        self.assertEqual(self.judge('say:didnt-react/didnt-realise', 'I only realized afterwards'), 'equivalent')

    def test_a_chinese_keyboard_counts_the_same(self):
        for typed in ("Sorry，I didn't catch that。Could you say it again？", "I didn‘t catch that", 'I didn＇t catch that！', "I didn`t catch that、sorry",
                      "I didn't catch that… could you say it again", "I didn't catch that 😅 could you say it again", "I didn't catch that~what was it",
                      "Sorry\nI didn't catch that\r\nCould you say it again", "Ｉ ｄｉｄｎ＇ｔ catch that", "I didn't catch that啊", "I didn\u200b't catch\u00a0that", '「I didn’t catch that」'):
            self.assertEqual(self.judge(CATCH, typed), 'exact', typed)

    def test_every_line_without_its_apostrophes_and_with_please_anywhere(self):
        for it, s in every():
            for line in [s['say'], *s['also_ok']]:
                bare = line.replace("'", '')
                for typed in (bare, bare.rstrip('.?!') + ' please', 'Please ' + bare, bare.rstrip('.?!') + ', please?'):
                    self.assertIn(sg.judge(it, s, typed)[0], sg.RIGHT, typed)
        self.assertEqual(self.judge(CATCH, 'Sorry, could you please repeat that?'), 'equivalent')
        self.assertEqual(self.judge('say:reply-when-free/formal-email', 'Let me know when you have a moment.'), 'none')  # one the line has is part of it

    def test_a_listed_mistranslation_is_never_hidden_by_what_stands_beside_it(self):
        for unit, typed in [('say:reply-when-free/soft-deadline', 'No rush, please reply me before Friday.'),
                            ('say:reply-when-free/formal-email', "There's no hurry. Please reply at your convenient time."),
                            ('say:reply-when-free/they-are-busy', "You are busy, don't need reply now. No rush.")]:
            it, s = sg.sense(unit)
            match, about = sg.judge(it, s, typed, sg.scene(s, 'p1'))
            self.assertEqual((match, about['why']), ('wrong', s['avoid'][0]['why']), typed)
        it, s = sg.sense('say:didnt-react/need-a-second')
        match, about = sg.judge(it, s, "Sorry, my brain didn't react. Could you go over the last step again?", sg.scene(s, 'p1'))
        self.assertEqual((match, about['text']), ('other_way', "My brain didn't react."))  # it did the job, and the mistake is named
        for unit, typed, want in [('say:put-on-hold/later', "Let's put this aside first. Let's come back to this later.", 'equivalent'),
                                  ('say:reply-when-free/no-rush', 'No rush. You reply me when you are convenient.', 'exact')]:
            it, s = sg.sense(unit)
            self.assertEqual(sg.judge(it, s, typed), (want, s['avoid'][0]), typed)

    def test_whether_more_is_said_than_the_line(self):
        _, s = sg.sense('say:reply-when-free/no-rush')
        lines = [s['say'], *s['also_ok']]
        for typed in ('No rush.', 'Oh, no rush, thanks!', s['say'], "No rush. There's no hurry, please.", 'No rush, thank you so much!'):
            self.assertFalse(sg.more(typed, lines), typed)
        for typed in ("There's no hurry, but I need it before tomorrow morning's meeting.", 'No rush, by nine tomorrow please.', 'Yes. No rush.', 'No. No rush.'):
            self.assertTrue(sg.more(typed, lines), typed)

    def test_a_line_inside_a_longer_clause_is_not_that_line(self):
        for typed in ("I said I didn't catch that bus", "Please don't play it by ear", 'catch that', 'No idea'):
            self.assertEqual(self.judge(CATCH, typed), 'none', typed)

    def test_of_a_line_of_two_sentences_the_first_is_the_line(self):
        self.assertEqual(self.judge('say:reply-when-free/no-rush', 'No rush, take your time.'), 'exact')
        self.assertEqual(self.judge('say:put-on-hold/more-urgent', 'That can wait.'), 'exact')

    def test_a_way_that_does_the_job_without_the_line(self):
        self.assertEqual(self.judge(CATCH, 'Sorry, which gate did you say?', 'p1'), 'other_way')
        self.assertEqual(self.judge(CATCH, 'Which gate did you say?'), 'none')  # only as an answer to a scene

    def test_every_word_with_two_spellings_in_the_samples_is_in_the_list(self):
        from skills_service import _DICT_SPELLING as D
        known = set(D) | set(D.values())
        for it, s in every():
            for line in [s['say'], *s['also_ok']]:
                for w in sg.line_words(line):
                    if w.endswith(('ise', 'ised', 'ising', 'ize', 'ized', 'our', 'ours')) and w not in ('our', 'your', 'yours', 'hour', 'surprise'):
                        self.assertIn(w, known, line)

    def test_the_chinese_sentence_is_found_however_it_is_said_and_nothing_else_is(self):
        for q, want in [('我刚才没反应过来', 'didnt-react'), ('刚刚没反应过来。', 'didnt-react'), ('这事先放一放', 'put-on-hold'),
                        ('这个事情，先放一放吧！', 'put-on-hold'), ('您方便的时候回复我就可以了', 'reply-when-free')]:
            self.assertEqual((sg.find(q) or {}).get('id'), want, q)
        for q in ('苹果', '反应', '回复', '方便', '这个事情先做一做', '你方便的时候告诉我一声', '我不想去了', '今天天气怎么样'):
            self.assertIsNone(sg.find(q), q)

    def test_hints_never_hold_the_line(self):
        for _, s in every():
            first = sg.first_sentence(s['say'])
            for step in (1, 2):
                self.assertNotIn(sg.line_words(first), [sg.line_words(sg.hint(first, step))])
            self.assertEqual(sg.hint("I didn't catch that.", 2), 'I d_____ c____ t___.')


class Base(unittest.TestCase):
    beta = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 's.db'); self.p.start()
        self.b = patch.object(nx, 'phase1', lambda: self.beta); self.b.start()
        self.t = vs._day_start(time.time()) + 12 * 3600  # noon, China time
        self.clock = patch('time.time', lambda: self.t); self.clock.start()
        self.fz = patch.object(fsrs, 'fuzz', lambda days, rnd=None: days); self.fz.start()
        app.init(); self.c = app.db()
        for n in ('learner', 'other'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        self.c.commit()
        self.n = 0

    def tearDown(self):
        self.c.close()
        for p in (self.fz, self.clock, self.b, self.p):
            p.stop()
        self.tmp.cleanup()

    def later(self, days):
        self.t += days * DAY

    def keep(self, unit=CATCH, uid=1):
        out, st = ss.keep(self.c, uid, {'unit': unit})
        self.assertEqual(st, 200, out)
        return out

    def round(self, uid=1):
        return ss.round_(self.c, uid)['items']

    def one(self):
        items = self.round()
        self.assertEqual(len(items), 1, items)
        return items[0]

    def send(self, q, uid=1, status=200, **body):
        self.n += 1
        out, st = ss.answer(self.c, uid, {**{k: q[k] for k in ('card', 'ability', 'scene')}, 'operation_id': f'op-{self.n:08d}', **body})
        self.assertEqual(st, status, out)
        return out

    def pick(self, q, right=True):
        labels = {o['label']: o['k'] for o in q['options']}
        it, s = next((i, s) for i, s in every() if s['say'] == q['line'])
        return self.send(q, choice=labels[s['label']] if right else next(k for l, k in labels.items() if l != s['label']))

    def events(self, where='1=1'):
        return [dict(r) for r in self.c.execute(f"SELECT * FROM learning_events WHERE user_id=1 AND kind='phrase' AND {where} ORDER BY id")]

    def card(self, ability, unit=CATCH):
        return self.c.execute('SELECT * FROM next_cards WHERE user_id=1 AND norm=?', (f'u:{ability}:{unit}',)).fetchone()

    def to_recall(self, unit=CATCH):
        """Kept, the two 认识 questions right, and 想起 due."""
        self.keep(unit); self.later(1)
        self.pick(self.one())
        while not self.card('recall', unit):
            self.later(1)
            for q in self.round():
                self.pick(q)
        self.later(1)
        q = self.one()
        self.assertEqual(q['ability'], 'recall')
        return q

    def to_retest(self, unit=CATCH):
        self.send(self.to_recall(unit), text=sg.sense(unit)[1]['say'])
        first = self.events("evaluator='rule' AND correct IS NOT NULL")[0]['created']
        self.t = first + 7 * DAY + 60
        q = self.one()
        self.assertEqual(q['ability'], 'use')
        return q


class LookupTests(Base):
    def find(self, q, uid=1):
        return wl.find(self.c, uid, {'q': q})[0]

    def test_the_meaning_is_asked_before_any_english(self):
        o = self.find('我刚才没反应过来')
        self.assertEqual(o['mode'], 'zh')
        hit = o['say']['hit']
        self.assertEqual([s['label'] for s in hit['senses']], [s['label'] for s in sg.intents()['didnt-react']['senses']])
        it = sg.intents()['didnt-react']
        for s in it['senses']:
            for x in [s['say'], s['next'], *s['also_ok'], *[a['text'] for a in s['avoid']]]:
                self.assertNotIn(x, json.dumps(o, ensure_ascii=False))

    def test_a_sentence_that_is_not_there_says_so_and_words_are_still_found_by_meaning(self):
        o = self.find('我对这个方案还有点顾虑')
        self.assertIsNone(o['say']['hit'])
        self.assertEqual(o['say']['have'], [i['zh'] for i in sg.intents().values()])
        for q in ('通勤', '苹果'):
            o = self.find(q)
            self.assertNotIn('say', o)
            self.assertTrue(o['words'])

    def test_a_line_only_looked_at_leaves_no_record_and_one_kept_was_seen(self):
        seen = lambda: self.c.execute('SELECT COUNT(*) FROM item_exposures').fetchone()[0] + self.c.execute('SELECT COUNT(*) FROM item_ledger').fetchone()[0]
        self.assertEqual(ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})[1], 200)
        self.assertEqual(seen(), 0)
        self.keep()
        self.assertEqual({r[0] for r in self.c.execute('SELECT event FROM item_exposures')}, {'revealed'})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM item_ledger WHERE first_revealed=?', (self.t,)).fetchone()[0], 2)

    def test_nothing_typed_is_kept_and_no_model_is_asked(self):
        import chat_service
        before = self.c.total_changes
        with patch.object(chat_service, 'complete', side_effect=AssertionError('no model'), create=True):
            self.find('我刚才没反应过来'); self.find('我对王总的方案还有点顾虑')
        self.assertEqual(self.c.total_changes, before)

    def test_the_line_of_a_meaning(self):
        o, st = ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})
        self.assertEqual((st, o['unit'], o['say'], o['kept']), (200, CATCH, "I didn't catch that.", False))
        self.assertEqual(set(o), {'unit', 'zh', 'label', 'say', 'next', 'register', 'audio', 'next_audio', 'kept', 'ask', 'senses'})
        self.assertEqual([set(s) for s in o['senses']], [{'k', 'label'}] * 4)
        self.assertTrue(all(u.startswith('/audio/') and nx.NARRATION_ID.fullmatch(Path(u).stem) for u in [*o['audio'].values(), *o['next_audio'].values()]))
        self.keep()
        self.assertTrue(ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})[0]['kept'])
        self.assertEqual(ss.line(self.c, None, {'intent': 'didnt-react', 'k': 0})[1], 200)  # a guest reads it, nothing kept
        for bad in ({}, {'intent': 'didnt-react'}, {'intent': ['x'], 'k': 0}, {'intent': 'didnt-react', 'k': 4}, {'intent': 'didnt-react', 'k': True}):
            self.assertEqual(ss.line(self.c, 1, bad)[1], 404, bad)


class AskTests(Base):
    def test_kept_once_and_first_asked_tomorrow(self):
        self.assertFalse(self.keep()['existing'])
        self.assertTrue(self.keep()['existing'])
        self.assertEqual(self.round(), [])
        self.later(1)
        q = self.one()
        self.assertEqual((q['ability'], q['line'], len(q['options'])), ('read', "I didn't catch that.", 4))
        self.assertNotIn('audio', q)  # 认识 is read, not heard

    def test_one_question_a_line_a_day_whatever_the_answer(self):
        self.keep(); self.keep(EAR); self.later(1)
        self.assertEqual(len(self.round()), 2)
        q = self.round()[0]
        self.pick(q, right=False)
        self.assertEqual(len(self.round()), 1)
        self.send(q, status=409, choice=0)  # another page still on it
        self.later(1)
        self.assertEqual(len(self.round()), 2)

    def test_recall_opens_once_read_holds_and_never_the_same_day(self):
        self.keep(); self.later(1)
        self.pick(self.one(), right=False)
        self.assertIsNone(self.card('recall'))
        self.assertEqual(self.card('read')['state'], 'review')  # no same-day steps
        self.later(1)
        while not self.card('recall'):
            for q in self.round():
                o = self.pick(q)
            self.later(1)
        self.assertGreaterEqual(self.card('read')['stability'], ss.UNLOCK)
        self.assertTrue(o['unlocked'])
        self.assertEqual(self.one()['ability'], 'recall')

    def test_the_list_does_not_give_todays_answer_away(self):
        self.keep()
        self.assertEqual(ss.kept(self.c, 1)['items'][0]['say'], "I didn't catch that.")
        self.later(1)
        o = ss.kept(self.c, 1)
        self.assertEqual((o['due'], o['items'][0]['held'], o['items'][0]['asked']), (1, True, True))
        text = json.dumps(o['items'], ensure_ascii=False).replace(CATCH, '')  # the unit's own name, for 删除
        for x in ("I didn't catch that.", '没听清对方的话', 'say-'):
            self.assertNotIn(x, text)
        self.pick(self.one())
        self.assertFalse(ss.kept(self.c, 1)['items'][0]['held'])

    def test_the_recall_question_shows_the_scene_and_never_the_line_or_its_name(self):
        for it, s in every():
            p = next(p for p in s['practice'] if not p.get('retest'))
            q = ss._ask({'card': 7, 'ability': 'recall', 'scene': p['id'], 'unit': sg.unit_id(it, s)}, self.t)
            self.assertEqual(set(q), {'card', 'ability', 'scene', 'scene_zh', 'other_en', 'outcome_zh'})
            self.assert_hidden(q, it, s, p)

    def assert_hidden(self, q, it, s, p):
        text = json.dumps(q, ensure_ascii=False)
        for x in [s['id'], it['id'], s['say'], s['next'], p['goal_zh'], *p['success'], *s['also_ok'], *[a['text'] for a in s['avoid']], *([p['note']] if p.get('note') else [])]:
            self.assertNotIn(x, text, (s['id'], p['id']))

    def test_the_schedule_by_class_and_help(self):
        line = "I didn't catch that."
        for text, help_, rating in [(line, 0, 'good'), (line, 1, 'hard'), (line, 3, 'again'), ('Sorry, what was that?', 0, 'good')]:
            with self.subTest(text=text, help=help_):
                self.assertEqual(ss._verdict({'ability': 'recall'}, {}, sg.judge(*sg.sense(CATCH), text)[0], help_), (1, 'rule', rating))
        verdict = lambda m: ss._verdict({'ability': 'recall'}, {}, m, 0)
        self.assertEqual(verdict('wrong'), (0, 'rule', 'again'))
        for m in ('differs', 'other_way'):
            self.assertEqual(verdict(m), (None, 'rule', None))
        for m in ('none', 'sense_mismatch'):
            self.assertEqual(verdict(m), (None, 'self', None))

    def test_the_days_between_answers_are_calendar_days(self):
        # 21:00 one day, 20:50 the next: one day later, as the questions are asked, not 「the same day」
        _, s = sg.sense(CATCH)
        self.t = vs._day_start(self.t) + 21 * 3600
        self.keep(); self.later(1)
        self.pick(self.one(), right=False)
        a = self.card('read')['stability']
        for _ in range(3):
            self.t += DAY - 600
            for q in self.round():
                self.pick(q)
        self.assertGreater(self.card('read')['stability'], 2 * a)
        self.assertIsNotNone(self.card('recall'))
        self.assertEqual(self.card('read')['last'], self.events("node LIKE 'u:read:%'")[-1]['created'])  # the real time is kept

    def test_another_senses_line_is_the_learners_call_too(self):
        # 「I know you're busy, so there's no hurry.」 does what they-are-busy asks: not a miss, and not asked for ever
        unit = 'say:reply-when-free/they-are-busy'
        q = self.to_recall(unit)
        o = self.send(q, text="I know you're busy, so there's no hurry.", operation_id='op-sense-001')
        self.assertEqual((o['match'], o['means'], o['self'], o['why']), ('sense_mismatch', '完全不急', True, ''))
        self.assertEqual((self.events()[-1]['correct'], self.events()[-1]['evaluator'], self.card('recall', unit)['reps']), (None, 'self', 0))
        self.assertEqual(ss.self_rate(self.c, 1, {'operation_id': 'op-sense-001', 'rating': 'hard'})[1], 200)
        self.assertEqual(self.card('recall', unit)['reps'], 1)

    def test_which_sentence_is_wrong_is_named_when_more_was_typed(self):
        o = self.send(self.to_recall('say:reply-when-free/they-are-busy'), text="You are busy, don't need reply now. No rush.")
        self.assertEqual((o['match'], o['of'], bool(o['why'])), ('wrong', "You are busy, don't need reply now.", True))

    def test_in_how_many_days_is_the_same_in_the_evening(self):
        self.t = vs._day_start(self.t) + 20 * 3600
        self.keep(); self.later(1)
        self.assertEqual(self.pick(self.one(), right=False)['days'], 1)
        self.later(1)
        n = self.pick(self.one())['days']
        self.later(n - 1)
        self.assertEqual(self.round(), [] if n > 1 else self.round())
        self.later(1)
        self.assertEqual(len(self.round()), 1)

    def test_a_late_word_on_an_old_answer_leaves_a_newer_one_alone(self):
        self.send(self.to_recall(), text='Pardon me, the number please?', operation_id='op-late-0001')
        self.later(1)
        self.send(self.one(), text="I didn't catch that.")
        card, self.t = tuple(self.card('recall')), self.t + 600
        rows = lambda: [tuple(r) for r in self.c.execute("SELECT rating, stability FROM next_reviews WHERE mode='unit-recall' ORDER BY id")]
        before = rows()
        self.assertEqual(ss.self_rate(self.c, 1, {'operation_id': 'op-late-0001', 'rating': 'again'})[1], 200)
        self.assertEqual((tuple(self.card('recall')), rows()), (card, before))
        self.assertEqual(json.loads(self.events("source='say:op-late-0001'")[0]['details'])['rating'], 'again')  # it is on record

    def test_an_answer_sent_again_after_its_sample_is_gone(self):
        q = self.to_recall()
        body = {**{k: q[k] for k in ('card', 'ability', 'scene')}, 'operation_id': 'op-gone-0001', 'text': "I didn't catch that."}
        self.assertEqual(ss.answer(self.c, 1, body)[1], 200)
        with patch.object(sg, 'intents', lambda: {}):
            self.assertEqual(ss.answer(self.c, 1, body)[1], 409)

    def test_the_page_opens_while_another_request_writes(self):
        # as the word review (Q1, 2026-12-15): what is written while reading a page waits a moment, never the 15 seconds
        self.keep(); self.keep(EAR); self.later(1)
        writer = sqlite3.connect(app.DB, isolation_level=None)
        self.addCleanup(writer.close)
        given = lambda: self.c.execute('SELECT COUNT(*) FROM item_exposures').fetchone()[0]
        n = given()
        writer.execute('BEGIN IMMEDIATE')
        for read, want in [(lambda: len(ss.round_(self.c, 1)['items']), 2), (lambda: len(ss.kept(self.c, 1)['items']), 2),
                           (lambda: ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})[0]['kept'], True)]:
            began = time.monotonic()
            self.assertEqual(read(), want)
            self.assertLess(time.monotonic() - began, 10)
            self.assertFalse(self.c.in_transaction)
        self.assertEqual(given(), n)
        writer.execute('ROLLBACK')
        self.round()
        self.assertEqual(given(), n + 2)

    def test_another_meaning_is_explained_and_moves_nothing(self):
        q = self.to_recall()
        before = tuple(self.card('recall'))
        o = self.send(q, text="I didn't react.")
        self.assertEqual(o['match'], 'differs')
        self.assertIn('没有任何反应', o['why'])
        self.assertEqual(o['of'], '')  # which sentence is meant is only said when more was typed
        self.assertEqual(tuple(self.card('recall')), before)
        self.assertIsNone(self.events()[-1]['correct'])
        self.assertEqual(self.round(), [])  # asked today already
        self.later(1)
        self.assertEqual(self.one()['ability'], 'recall')

    def test_what_the_lists_do_not_know_is_the_learners_call_and_hard_at_most(self):
        q = self.to_recall()
        o = self.send(q, text='Pardon me, the number please?', operation_id='op-unknown-1')
        self.assertTrue(o['self'])
        self.assertEqual((self.events()[-1]['correct'], self.events()[-1]['evaluator']), (None, 'self'))
        self.assertEqual(self.card('recall')['reps'], 0)
        for bad in ({'rating': 'good'}, {'rating': 'easy'}, {}):
            self.assertEqual(ss.self_rate(self.c, 1, {'operation_id': 'op-unknown-1', **bad})[1], 400)
        self.assertEqual(ss.self_rate(self.c, 2, {'operation_id': 'op-unknown-1', 'rating': 'hard'})[1], 404)
        for _ in range(2):  # sent twice: once
            self.assertEqual(ss.self_rate(self.c, 1, {'operation_id': 'op-unknown-1', 'rating': 'hard'})[1], 200)
        self.assertEqual(self.card('recall')['reps'], 1)
        self.assertEqual(self.c.execute("SELECT rating FROM next_reviews WHERE mode='unit-recall'").fetchall()[0][0], 'hard')

    def test_a_hint_is_on_record_and_makes_it_hard(self):
        q = self.to_recall()
        ask = lambda step: ss.hint(self.c, 1, {**{k: q[k] for k in ('card', 'ability', 'scene')}, 'step': step})
        self.assertEqual(ask(1)[0], {'hint': 'I …', 'more': True})
        self.assertEqual(ask(2)[0], {'hint': 'I d_____ c____ t___.', 'more': False})
        self.assertEqual(ask(3)[1], 400)
        self.send(q, text="I didn't catch that", support=0)  # the page cannot lower it
        e = self.events()[-1]
        self.assertEqual((e['support'], e['assisted'], e['correct']), (1, 1, 1))
        self.assertEqual(self.c.execute("SELECT rating FROM next_reviews WHERE mode='unit-recall'").fetchone()[0], 'hard')

    def test_a_line_seen_in_the_last_day_is_not_said_on_ones_own(self):
        for look, want in ((False, 0), (True, 1)):
            q = self.to_recall()  # last on screen a whole day ago
            if look:
                self.assertTrue(ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})[0]['kept'])  # looked up again ...
            self.later(2 / 24)
            self.send(q, text="I didn't catch that.")  # ... then answered: no hint asked for, and still help
            self.assertEqual([self.events()[-1][k] for k in ('support', 'assisted', 'seen_answer')], [0, want, 1])
            ss.remove(self.c, 1, {'unit': CATCH})

    def test_opening_the_list_is_seeing_its_lines(self):
        self.keep(); self.later(1)
        surfaces = lambda: {r[0] for r in self.c.execute("SELECT surface FROM item_exposures WHERE user_id=1 AND event='revealed'")}
        self.assertTrue(ss.kept(self.c, 1)['items'][0]['held'])
        self.assertNotIn('say-list', surfaces())  # asked today: the list does not show it
        self.pick(self.one())
        self.assertEqual(self.events()[-1]['assisted'], 0)
        self.later(2 / 24)
        self.assertEqual(ss.kept(self.c, 1)['items'][0]['say'], "I didn't catch that.")
        self.assertIn('say-list', surfaces())
        self.assertEqual(ss._last_shown(self.c, 1)[CATCH], self.t)  # a new scene keeps its day's distance from this too
        self.later(22.5 / 24)  # more than a day after the answer, less than one after the list
        while not self.round():
            ss.kept(self.c, 1); self.later(22.5 / 24)
        self.pick(self.one())
        self.assertEqual([self.events()[-1][k] for k in ('support', 'assisted')], [0, 1])

    def test_giving_up_is_again_and_the_learners_word(self):
        q = self.to_recall()
        o = self.send(q, skip=True)
        self.assertEqual((o['match'], o['line']['say']), ('skip', "I didn't catch that."))
        e = self.events()[-1]
        self.assertEqual((e['correct'], e['evaluator']), (0, 'self'))
        self.assertEqual(self.card('recall')['lapses'] + self.card('recall')['reps'], 1)

    def test_an_answer_sent_twice_is_one(self):
        q = self.to_recall()
        body = {**{k: q[k] for k in ('card', 'ability', 'scene')}, 'operation_id': 'op-same-0001', 'text': "I didn't catch that."}
        a, b = ss.answer(self.c, 1, dict(body)), ss.answer(self.c, 1, dict(body))
        self.assertEqual((a[1], b[1], b[0]['replayed'], a[0]['match']), (200, 200, True, b[0]['match']))
        self.assertEqual(self.card('recall')['reps'], 1)
        self.assertEqual(ss.answer(self.c, 1, {**body, 'text': 'What?'})[1], 409)
        for bad in ({'operation_id': 'x'}, {'operation_id': None}, {'operation_id': 'op-other-001', 'text': ''},):
            self.assertIn(ss.answer(self.c, 1, {**body, **bad})[1], (400, 409), bad)

    def test_answers_that_are_no_answer(self):
        q = self.to_recall()
        for text in ('', '   ', None, 5, '我没听清', 'a' * 301):
            self.send(q, status=400, text=text)
        self.assertEqual(len(self.round()), 1)  # still to be answered

    def test_someone_elses_line_cannot_be_answered(self):
        self.keep(); self.later(1)
        self.send(self.one(), uid=2, status=409, choice=0)


class RetestTests(Base):
    def test_it_comes_seven_full_days_after_the_first_rule_judged_answer_and_before_everything_else(self):
        self.send(self.to_recall(), text="I didn't catch that.")
        first = self.events("evaluator='rule' AND correct IS NOT NULL")[0]['created']
        self.t = first + 7 * DAY - 60
        self.assertEqual(self.round(), [])  # nothing that shows the line in the day before
        self.assertEqual([x['held'] for x in ss.kept(self.c, 1)['items']], [True])  # nor does the list
        self.t = first + 7 * DAY
        self.assertEqual([q['ability'] for q in self.round()], ['use'])

    def test_it_waits_a_day_after_the_line_was_last_on_screen(self):
        # first recalled late (a few days missed): the seventh day is long past, but the line was on screen last night
        self.keep(); self.later(1)
        self.pick(self.one()); self.later(8)
        self.pick(self.one()); self.later(1)
        q = self.one()
        self.assertEqual(q['ability'], 'recall')
        self.send(q, text="I didn't catch that.")
        for hours in (4, 19.5):
            self.t += hours * 3600
            self.assertEqual(self.round(), [], hours)
            self.assertTrue(ss.kept(self.c, 1)['items'][0]['held'])  # and the list does not put it off by showing it
        self.t += 0.5 * 3600
        q = self.one()
        self.assertEqual(q['ability'], 'use')
        self.send(q, text="I didn't catch that.")
        self.assertEqual([e['assisted'] for e in self.events("node LIKE 'u:use:%'")], [0])

    def test_looking_the_line_up_puts_it_off_a_day(self):
        self.to_retest()
        look = lambda: self.assertTrue(ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})[0]['kept'])
        look()
        self.assertEqual(self.round(), [])
        self.later(1)
        self.assertEqual(self.one()['ability'], 'use')
        asked = set()
        for _ in range(10):  # looked up every day before practising: the other questions do not wait for ever
            look()
            for q in self.round():
                asked.add(q['ability']); self.send(q, **({'skip': True} if q['ability'] != 'read' else {'choice': 0}))
            self.later(1)
        self.assertTrue(asked & {'read', 'recall'}, asked)
        self.assertNotIn('use', asked)

    def test_its_hint_is_what_to_say_and_never_the_line(self):
        ask = lambda q, step: ss.hint(self.c, 1, {**{k: q[k] for k in ('card', 'ability', 'scene')}, 'step': step})
        q = self.to_retest()
        goal = sg.scene(sg.sense(CATCH)[1], q['scene'])['goal_zh']
        self.assertEqual(ask(q, 1), ({'goal_zh': goal, 'more': False}, 200))
        self.assertEqual(ask(q, 2)[1], 400)
        self.send(q, text="I didn't catch that.")
        self.assertEqual([(e['support'], e['assisted']) for e in self.events("node LIKE 'u:use:%'")], [(1, 1)])
        for unit in self.misfits():  # the same where the line does not belong: the hint never tells that, nor leads to the mistake
            q = self.to_scene(unit, 'p4')
            out = ask(q, 1)[0]
            self.assertEqual(set(out), {'goal_zh', 'more'})
            self.assertNotRegex(out['goal_zh'], '[A-Za-z]')

    def test_it_shows_where_what_is_said_and_the_outcome_and_nothing_else(self):
        for it, s in every():
            for p in s['practice']:
                q = ss._ask({'card': 7, 'ability': 'use', 'scene': p['id'], 'unit': sg.unit_id(it, s)}, self.t)
                self.assertEqual(set(q), {'card', 'ability', 'scene', 'scene_zh', 'other_en', 'outcome_zh'})
                AskTests.assert_hidden(self, q, it, s, p)

    def test_its_scene_is_nowhere_before_its_day(self):
        hidden = [p['scene_zh'] for p in sg.sense(CATCH)[1]['practice'] if p.get('retest')]
        seen = [json.dumps(ss.line(self.c, 1, {'intent': 'didnt-react', 'k': 0})[0], ensure_ascii=False)]
        q = self.to_recall()
        seen += [json.dumps(x, ensure_ascii=False) for x in (q, self.send(q, text='no idea at all'), ss.kept(self.c, 1))]
        for h in hidden:
            self.assertFalse([x for x in seen if h in x])

    def test_used_in_a_new_scene_is_independent_evidence(self):
        q = self.to_retest()
        reps = (self.card('read')['reps'], self.card('recall')['reps'])
        o = self.send(q, text="Sorry, I didn't catch that.")
        self.assertEqual((o['match'], o['fits']), ('exact', True))
        e = self.events("node LIKE 'u:use:%'")[0]
        self.assertEqual((e['correct'], e['support'], e['assisted'], e['first'], e['seen_answer'], e['evaluator'], e['format'], e['channel'], e['family']),
                         (1, 0, 0, 1, 0, 'rule', 'task', 'type', f"tf:{CATCH}:{q['scene']}"))
        t = dict(self.c.execute('SELECT * FROM task_outcomes').fetchone())
        self.assertEqual((t['goal_met'], t['target_used'], t['pragmatic_ok'], t['evaluator'], t['unit']), (1, 1, 1, 'rule', CATCH))
        self.assertEqual(reps, (self.card('read')['reps'], self.card('recall')['reps']))  # never the schedule

    def test_the_next_scene_waits_another_week(self):
        q = self.to_retest()
        self.send(q, text="I didn't catch that.")
        self.later(1)
        self.assertNotIn('use', [x['ability'] for x in self.round()])
        self.later(6.1)
        nxt = self.one()
        self.assertEqual(nxt['ability'], 'use')
        self.assertNotEqual(nxt['scene'], q['scene'])

    def test_dealing_with_it_another_way_is_the_goal_met_without_the_line(self):
        q = {'ability': 'use', 'unit': CATCH, 'scene': 'p2'}
        _, s = sg.sense(CATCH)
        ss._outcome(self.c, 1, q, sg.scene(s, 'p2'), 'say:op-a', 'other_way')
        ss._outcome(self.c, 1, q, sg.scene(s, 'p2'), 'say:op-b', 'sense_mismatch')
        rows = [tuple(r) for r in self.c.execute('SELECT goal_met, target_used, pragmatic_ok FROM task_outcomes ORDER BY id')]
        self.assertEqual(rows, [(1, 0, None), (None, 0, None)])

    def test_the_line_where_it_does_not_fit_is_the_mistake(self):
        p = next(p for p in sg.sense(EAR)[1]['practice'] if p.get('expect') == 'not_target')
        q = {'ability': 'use', 'unit': EAR, 'scene': p['id']}
        self.assertEqual(ss._verdict(q, p, 'exact', 0), (0, 'rule', None))
        self.assertEqual(ss._verdict(q, p, 'none', 0), (None, 'self', None))
        ss._outcome(self.c, 1, q, p, 'say:op-c', 'equivalent')
        self.assertEqual(tuple(self.c.execute('SELECT goal_met, target_used, pragmatic_ok FROM task_outcomes').fetchone()), (0, 1, 0))

    def misfits(self):
        return [sg.unit_id(it, s) for it, s in every() if any(p.get('expect') == 'not_target' for p in s['practice'])]

    def to_scene(self, unit, pid):
        """At this scene of this line, the only one kept."""
        for x in ss.kept(self.c, 1)['items']:
            ss.remove(self.c, 1, {'unit': x['unit']})
        q = self.to_retest(unit)
        while q['scene'] != pid:
            self.send(q, skip=True)
            self.later(7.01)
            q = next(x for x in self.round() if x['ability'] == 'use')
        return q

    def test_only_the_line_alone_is_the_mistake_where_it_does_not_fit(self):
        rows = lambda op: [tuple(r) for r in self.c.execute('SELECT goal_met, target_used, pragmatic_ok, evaluator FROM task_outcomes WHERE attempt=? ORDER BY id', ('say:' + op,))]
        # the learner did decide, and only said one of the lines beside it
        o = self.send(self.to_scene(EAR, 'p4'), text="Book it now, and let's see how it goes.", operation_id='op-mixed-001')
        self.assertEqual((o['match'], o['fits'], o['self'], o['goal_zh']), ('mixed', False, True, '给出一个明确的决定'))
        self.assertEqual(rows('op-mixed-001'), [(None, 1, None, 'rule')])  # what the rules saw, before and after the learner's word
        self.assertEqual((self.events()[-1]['correct'], self.events()[-1]['evaluator']), (None, 'self'))
        self.assertEqual(ss.self_rate(self.c, 1, {'operation_id': 'op-mixed-001', 'rating': 'hard'})[1], 200)
        self.assertEqual(rows('op-mixed-001'), [(None, 1, None, 'rule'), (1, None, None, 'self')])
        # nothing but the line
        o = self.send(self.to_scene('say:reply-when-free/no-rush', 'p4'), text='Oh, no rush. Thanks!', operation_id='op-alone-001')
        self.assertEqual((o['match'], o['fits'], o['self'], o['goal_zh']), ('exact', False, False, '说清楚你明天上午开会前就要'))
        self.assertEqual(rows('op-alone-001'), [(0, 1, 0, 'rule')])
        self.assertEqual((self.events()[-1]['correct'], self.events()[-1]['evaluator']), (0, 'rule'))
        for text, want in [("Let's play it by ear. We'll decide when we know more.", 'exact'), ("Yes. Let's see how it goes.", 'mixed')]:
            it, s = sg.sense(EAR)  # with the sentence its own page teaches after it: still the mistake; a yes is the decision asked for
            self.assertEqual(ss._judge(it, s, {'ability': 'use', 'scene': 'p4'}, {'text': text})[0], want, text)

    def test_the_learners_word_on_an_unknown_answer(self):
        q = self.to_retest()
        self.send(q, text='The number one more time please', operation_id='op-own-00001')
        rows = lambda: [tuple(r) for r in self.c.execute('SELECT goal_met, target_used, pragmatic_ok, evaluator FROM task_outcomes ORDER BY id')]
        self.assertEqual(rows(), [(None, 0, None, 'rule')])
        for _ in range(2):  # tapped once, sent twice
            self.assertEqual(ss.self_rate(self.c, 1, {'operation_id': 'op-own-00001', 'rating': 'hard'})[1], 200)
        self.assertEqual(rows(), [(None, 0, None, 'rule'), (1, None, None, 'self')])

    def test_not_recalled_is_the_learners_word_too(self):
        self.send(self.to_retest(), skip=True)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT goal_met, target_used, pragmatic_ok, evaluator FROM task_outcomes ORDER BY id')],
                         [(None, 0, None, 'rule'), (0, None, None, 'self')])


class ApartTests(Base):
    """A kept line is in no queue, count or list of words, and the page cannot rate it."""
    def test_words_mistakes_and_lists_do_not_know_it(self):
        nx.save_card(self.c, 1, {'text': 'commute'})
        self.to_recall(); self.keep(EAR); self.later(2)
        self.assertEqual([x['text'] for x in vs.queue(self.c, 1)['items']], ['commute'])
        self.assertEqual(vs.queue(self.c, 1, part='other')['items'], [])
        self.assertEqual(vs.other_counts(self.c, 1)['due'], 0)
        self.assertEqual(vs.overview(self.c, 1)['total'], 1)
        for f in ('', 'word', 'phrase', 'new', 'learning', 'known', 'mistake'):
            self.assertNotIn("I didn't catch that.", [x['text'] for x in nx.cards(self.c, 1, f=f)['items']], f)
        self.assertNotIn("I didn't catch that.", [t for t, _, _ in nx._card_norms(self.c, 1)])

    def test_the_word_routes_refuse_it(self):
        self.keep()
        cid, before = self.card('read')['id'], tuple(self.card('read'))
        self.assertEqual(vs.rate(self.c, 1, {'id': cid, 'rating': 'good'})[1], 404)
        self.assertEqual(vs.set_known(self.c, 1, {'id': cid})[1], 404)
        self.assertEqual(vs.detail(self.c, 1, cid)[1], 404)
        self.assertEqual(tuple(self.card('read')), before)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_reviews').fetchone()[0], 0)

    def test_an_answer_makes_the_day_studied_and_no_word_count(self):
        q = self.to_recall()
        today = ps._local(self.t).date()
        self.assertNotIn(today, ps.study_day_kinds(self.c, 1, self.t - DAY))
        words = vs._answers_today(self.c, 1, self.t)
        self.send(q, text="I didn't react.")  # not even scored
        self.assertIn(today, ps.study_day_kinds(self.c, 1, self.t - DAY))
        self.assertEqual(vs._answers_today(self.c, 1, self.t), words)
        self.assertEqual(ps._answers(self.c, 1, 0, self.t + 1)['total'], 0)  # 做题正确率

    def test_the_word_counts_of_the_report_and_the_console_leave_it_out(self):
        import console_data, flow_admin, skills_service
        q = self.to_recall()
        self.later(1)
        self.send(q, text="I didn't catch that.")
        self.assertTrue(self.c.execute("SELECT COUNT(*) FROM next_reviews WHERE elapsed>=1 AND rating='good'").fetchone()[0])
        self.assertEqual(skills_service.report(self.c, 1)['reviews'], 0)
        self.assertIsNone(console_data.learner(self.c, 1)['retention_30d'])
        console = flow_admin.learning(self.c)
        self.assertEqual((console['mature_reviews_7d'], console['cards_total'], console['ratings_7d'], console['words_added_7d']), (0, 0, {}, {}))

    def test_today_says_how_many_and_the_export_has_it_once(self):
        self.assertIsNone(ss.today(self.c, 1))
        self.to_recall()
        self.assertEqual(ss.today(self.c, 1), {'due': 1, 'done': 0})
        self.send(self.one(), text="I didn't catch that.")
        self.assertEqual(ss.today(self.c, 1), {'due': 0, 'done': 1})
        rows = [r for r in account_data.word_book(self.c, 1) if r['text'] == "I didn't catch that."]
        self.assertEqual([(r['kind'], r['source']) for r in rows], [('表达', '这句话用英语怎么说')])

    def test_the_export_and_the_counts_take_both_questions_of_a_line_as_one(self):
        import console_data
        self.to_recall(); self.keep(EAR)
        rows = account_data.word_book(self.c, 1)
        self.assertEqual(len(rows), 2)
        self.assertEqual(nx.stats(self.c, 1)['cards'], 2)
        self.assertEqual(console_data.learner(self.c, 1)['card_sources'], {'「怎么说」存的说法': 2})
        # known by sight for a long time, and not said when asked: not 已掌握, and the next question has its day
        self.c.execute("UPDATE next_cards SET stability=46, due=? WHERE norm=?", (self.t + 40 * DAY, f'u:read:{CATCH}')); self.c.commit()
        mine = lambda: next(r for r in account_data.word_book(self.c, 1) if r['text'] == "I didn't catch that.")
        self.assertEqual((mine()['state'], bool(mine()['due'])), ('复习中', True))
        reads = self.card('read')['reps']
        self.send(self.one_of(CATCH), skip=True)
        r = mine()
        self.assertNotEqual(r['state'], '已掌握')
        self.assertEqual((r['due'], r['reps']), (account_data._day(self.card('recall')['due']), reads + 1))

    def one_of(self, unit):
        return next(q for q in self.round() if q['card'] in {r[0] for r in self.c.execute('SELECT id FROM next_cards WHERE norm LIKE ?', (f'u:%:{unit}',))})


class PrivacyTests(Base):
    def rows(self):
        n = lambda t, w='1=1': self.c.execute(f'SELECT COUNT(*) FROM {t} WHERE user_id=1 AND {w}').fetchone()[0]
        return {'cards': n('next_cards'), 'events': n('learning_events'), 'given': n('item_exposures'), 'ledger': n('item_ledger'), 'tasks': n('task_outcomes')}

    def test_nothing_typed_is_in_the_database(self):
        q = self.to_retest()
        self.send(q, text='Mister Wangzhqx said zebrafinchqx forty two', operation_id='op-priv-0001')
        ss.self_rate(self.c, 1, {'operation_id': 'op-priv-0001', 'rating': 'hard'})
        wl.find(self.c, 1, {'q': '我对王总的方案还有点顾虑'})
        dump = '\n'.join(self.c.iterdump())
        for x in ('zebrafinchqx', 'Wangzhqx', '王总的方案', '还有点顾虑'):
            self.assertFalse(x in dump, x)  # not assertNotIn: a failure would print the whole database

    def test_deleting_a_line_takes_everything_on_it_and_only_it(self):
        self.keep(EAR)
        other = self.rows()
        ss.remove(self.c, 1, {'unit': EAR})
        self.assertEqual(set(self.rows().values()), {0})
        q = self.to_retest(); self.send(q, text="I didn't catch that.")
        self.keep(EAR)
        self.assertGreater(self.rows()['tasks'], 0)
        out, st = nx.delete_card(self.c, 1, {'id': self.card('read')['id']})  # through the ordinary route too
        self.assertEqual(st, 200, out)
        self.assertEqual(self.rows(), other)
        self.assert_days_only()
        self.assertEqual(ss.remove(self.c, 1, {'unit': CATCH})[1], 404)
        for bad in (None, 5, 'say:%/%', 'say:didnt-react/', ['x']):
            self.assertEqual(ss.remove(self.c, 1, {'unit': bad})[1], 404, bad)

    def test_deleting_all_records_starts_the_retest_over_and_keeps_the_line(self):
        self.to_retest()
        self.assertEqual(history_service.delete_all(self.c, 1, {'mistakes': False})[1], 200)
        self.assertEqual({k: v for k, v in self.rows().items() if k != 'cards'}, {'events': 0, 'given': 0, 'ledger': 0, 'tasks': 0})
        self.assertNotIn('use', [q['ability'] for q in self.round()])
        self.assertEqual(len(ss.kept(self.c, 1)['items']), 1)
        self.assert_days_only()

    def test_after_deleting_the_days_studied_and_the_words_reviewed_stay_as_they_were(self):
        self.to_retest()
        self.c.execute("INSERT INTO next_cards(id,user_id,text,norm,kind,meaning,state,due,created) VALUES(900,1,'commute','commute','word','通勤','review',?,?)", (self.t, self.t - 9 * DAY))
        for at in (self.t - 3 * DAY, self.t):  # a word reviewed on a day with a line, and today
            self.c.execute("INSERT INTO next_reviews(user_id,card,rating,created,mode) VALUES(1,900,'good',?,'recall')", (at,))
        self.c.commit()
        seen = lambda: (sorted(ps.study_day_kinds(self.c, 1, 0)), nx.stats(self.c, 1)['reviews_week'],
                        self.c.execute('SELECT COUNT(*), MAX(created) FROM next_reviews WHERE user_id=1 AND ' + vs.CARD_REVIEW).fetchone()[:], vs._answers_today(self.c, 1, self.t))
        before = seen()
        self.assertGreater(len(before[0]), 2)
        self.assertEqual(before[2][0], 2)
        ss.remove(self.c, 1, {'unit': CATCH})
        self.assertEqual(seen(), before)
        self.keep(); self.later(1)
        self.pick(self.one()); before = seen()
        self.assertEqual(history_service.delete_all(self.c, 1, {'mistakes': False})[1], 200)
        self.assertEqual(seen(), before)

    def assert_days_only(self):
        """Of every answer only the time is left, for the days studied: no line, question, rating or time taken."""
        rows = self.c.execute('SELECT card, rating, mode, ms, elapsed, stability FROM next_reviews WHERE user_id=1').fetchall()
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(tuple(r), (0, 'answered', 'unit-gone', None, None, None))
        self.assertTrue(ps.study_day_kinds(self.c, 1, 0))
        n = lambda rule: self.c.execute('SELECT COUNT(*) FROM next_reviews WHERE user_id=1 AND ' + rule).fetchone()[0]
        self.assertEqual((n(vs.CARD_REVIEW), n(vs.NOT_UNIT), nx.stats(self.c, 1)['reviews_week']), (0, 0, 0))  # never a word reviewed

    def test_what_was_looked_up_is_not_in_a_report(self):
        import feedback_service as fb
        for page, want in [('#/lookup/%E6%88%91%E5%AF%B9%E7%8E%8B%E6%80%BB', '#/lookup'), ('#/lookup/a/b\nc', '#/lookup'), ('#/lookup', '#/lookup'), ('#/m/x/read', '#/m/x/read')]:
            self.assertEqual(fb.submit(self.c, {'text': '页面显示不对，按钮点不动了', 'page': page}, '1.2.3.4', 1)[1], 200)
            self.assertEqual(self.c.execute('SELECT page FROM feedback ORDER BY rowid DESC').fetchone()[0], want)

    def test_only_classes_are_recorded(self):
        self.send(self.to_recall(), text="I didn't catch that.", ms=4200)
        e = self.events()[-1]
        self.assertEqual(json.loads(e['details']), {'match': 'exact', 'scene': 'p1', 'rev': sg.sense(CATCH)[1]['rev']})
        self.assertEqual((e['ms'], e['format'], e['item']), (4200, 'recall', CATCH + ':recall'))


class LiveTests(Base):
    beta = False

    def test_the_production_site_has_none_of_it(self):
        self.assertNotIn('say', wl.find(self.c, 1, {'q': '我刚才没反应过来'})[0])
        for path in ('/api/next/phrases', '/api/next/phrases/round'):
            self.assertEqual(nx.get(self.c, 1, path, {})[1], 404)
        for path in ('keep', 'remove', 'hint', 'answer', 'self'):
            self.assertEqual(nx.post(self.c, 1, '/api/next/phrases/' + path, {'unit': CATCH})[1], 404)
        self.assertEqual(nx.post_public(self.c, 1, '/api/next/phrases/line', {'intent': 'didnt-react', 'k': 0})[1], 404)
        self.assertIsNone(ss.today(self.c, 1))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_cards').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
