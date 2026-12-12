"""背稿 (语流 F2, plan in shared notes recite-coach/plan.md): the pure part. A recitation said without the text is lined
up word by word against it; each sentence gets a heat (全对 / 小错 / 换了说法 / 卡顿或读错 / 漏了), the findings say what went
wrong first (a sentence left out, the way into a paragraph, halting, changed words), the ladder moves a paragraph up
only on two passes in a row, and one method (maybe a second) is recommended with its reason."""
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import recite as r

SPEECH = """Good morning, everyone. Three years ago, I could not order a coffee in English. Today, I want to tell you how I learned to stop being afraid of my own voice.

For a long time, I believed that I had to be perfect before I could speak. So I waited. I read grammar books, I memorized word lists, and I said nothing.

Then one teacher gave me a simple rule: say one true sentence every day. It did not have to be beautiful. It only had to be mine.

At first my sentences were short and full of mistakes. But every day the words came a little faster, and the fear became a little smaller.

So here is my message: do not wait to be ready. Begin with one sentence, and let it carry you to the next. Thank you."""
PARAS = r.layout(SPEECH)
TEXT = [s['text'] for p in PARAS for s in p['sentences']]


def said(*skip, swap=None):
    """The speech as a transcript would write it (no commas, lower case), without the sentences in skip, with swap
    {sentence: text} said instead."""
    swap = swap or {}
    return ' '.join(swap.get(i, t) for i, t in enumerate(TEXT) if i not in skip).replace(',', '')


def heats(res):
    return [s['heat'] for s in res['sentences']]


class WordsTests(unittest.TestCase):
    def test_contractions_and_spelt_numbers_count_as_the_same_words(self):
        self.assertEqual(r.words("It's twenty five percent, I'm sure we won't"), ['it', 'is', '25%', 'i', 'am', 'sure', 'we', 'will', 'not'])
        self.assertEqual(r.words("don't"), r.words('do not'))
        self.assertEqual(r.words('The 3 of us'), r.words('the three of us'))
        self.assertEqual(r.words("John's book"), ["john's", 'book'])  # a possessive stays a word of its own

    def test_initials_and_keywords(self):
        self.assertEqual(r.initials("I can't wait, really."), 'I c w, r.')
        self.assertEqual(r.keywords('Revenue grew 12% in the third quarter, mostly from new customers.'), ['12%', 'customers'])
        self.assertEqual(len(r.keywords('So I waited.')), 1)


class LayoutTests(unittest.TestCase):
    def test_the_learners_paragraphs_and_the_texts_own_sentence_numbers(self):
        self.assertEqual([len(p['sentences']) for p in PARAS], [3, 3, 3, 2, 3])
        self.assertEqual([s['i'] for p in PARAS for s in p['sentences']], list(range(14)))

    def test_one_block_is_split_so_there_are_parts_to_learn(self):
        block = ' '.join(TEXT[:12])  # twelve sentences on one line, no paragraphs of its own
        self.assertGreater(len(r.layout(block)), 1)

    def test_sense_groups_split_at_punctuation_then_long_pieces_at_a_joining_word(self):
        self.assertEqual(r.groups('Today, I want to tell you how I learned to stop being afraid of my own voice.'),
                         ['Today,', 'I want to tell you how I learned', 'to stop being afraid of my own voice.'])
        self.assertTrue(all(len(g.split()) <= r.GROUP_MAX for s in TEXT for g in r.groups(s)))


class AlignTests(unittest.TestCase):
    def test_said_changed_left_out_and_extra_words(self):
        ops = [o[0] for o in r.align(['a', 'b', 'c', 'd'], ['a', 'x', 'd', 'e'])]
        # b and c: one changed, one left out (either way round); d still lines up with d
        self.assertEqual(sorted(ops), sorted(['ok', 'sub', 'del', 'ok', 'ins']))
        self.assertEqual((ops[0], ops[3], ops[4]), ('ok', 'ok', 'ins'))


class CheckTests(unittest.TestCase):
    def test_said_right_passes_with_nothing_to_fix(self):
        res = r.check(PARAS, said())
        self.assertEqual(heats(res), [4] * 14)
        self.assertEqual(res['findings'], [{'code': 'fine'}])
        self.assertTrue(res['passed'])

    def test_a_whole_paragraph_left_out_is_one_finding_about_its_structure(self):
        res = r.check(PARAS, said(6, 7, 8))
        self.assertEqual(heats(res)[6:9], [0, 0, 0])
        self.assertEqual(res['findings'][0]['code'], 'left')
        self.assertTrue(res['findings'][0]['whole'])
        self.assertEqual(res['findings'][0]['para'], 2)
        self.assertFalse(res['passed'])

    def test_only_the_first_sentence_of_a_paragraph_missing_is_the_way_in(self):
        res = r.check(PARAS, said(6))
        self.assertEqual(res['findings'][0], {'code': 'link', 'para': 2, 'sentences': [6], 'n': 14, 'said': 0})
        self.assertNotIn('left', [f['code'] for f in res['findings']])

    def test_a_sentence_said_in_the_wrong_place_is_out_of_order_not_left_out(self):
        moved = ' '.join(TEXT[:4] + TEXT[5:8] + [TEXT[4]] + TEXT[8:])  # sentence 4 said three sentences late
        res = r.check(PARAS, moved)
        self.assertTrue(res['sentences'][4]['moved'])
        self.assertIn('moved', [f['code'] for f in res['findings']])
        self.assertFalse(res['passed'])

    def test_fillers_a_word_said_twice_and_a_restart_are_halting(self):
        res = r.check(PARAS, said(swap={5: 'I read um grammar books I I memorized word lists and I said nothing.',
                                         1: 'Three years ago I could I could not order a coffee in English.'}))
        self.assertEqual(res['sentences'][5]['halts'], 2)
        self.assertEqual(res['sentences'][5]['heat'], r.HEAT_HALT)
        self.assertGreaterEqual(res['sentences'][1]['halts'], 2)
        self.assertIn('halt', [f['code'] for f in res['findings']])

    def test_a_texts_own_repeated_word_is_not_halting(self):
        paras = r.layout('It was very, very cold. We stayed inside. Nobody went out.')
        res = r.check(paras, 'It was very very cold. We stayed inside. Nobody went out.')
        self.assertEqual(res['halts'], 0)
        self.assertTrue(res['passed'])

    def test_changed_words_matter_word_for_word_and_not_for_the_points(self):
        swap = {7: 'It was not required to be pretty.'}  # three words in other words: the sentence is reworded
        judged = {(ti, hi): 'same' for op, ti, hi in r.align(r.words(' '.join(TEXT)), r.words(said(swap=swap))) if op == 'sub'}
        word = r.check(PARAS, said(swap=swap), r.WORD, judged)
        point = r.check(PARAS, said(swap=swap), r.POINT, judged)
        self.assertEqual(word['sentences'][7]['heat'], r.HEAT_CHANGED)
        self.assertIn('changed', [f['code'] for f in word['findings']])
        self.assertNotIn('changed', [f['code'] for f in point['findings']])
        self.assertTrue(point['passed'])
        self.assertFalse(word['passed'])

    def test_a_word_said_as_one_that_sounds_like_it_is_misread(self):
        swap = {9: 'At first my sentences were short and fill of mistakes.'}
        judged = {(ti, hi): 'misread' for op, ti, hi in r.align(r.words(' '.join(TEXT)), r.words(said(swap=swap))) if op == 'sub'}
        res = r.check(PARAS, said(swap=swap), r.WORD, judged)
        self.assertEqual(res['sentences'][9]['heat'], r.HEAT_HALT)

    def test_skeleton_needs_its_key_sentences_whole(self):
        swap = {13: 'Thanks a lot.'}  # the last sentence is a key one
        self.assertFalse(r.check(PARAS, said(swap=swap), r.BONE)['passed'])
        swap = {7: 'It did not have to be pretty.'}  # a middle one may change a word
        self.assertTrue(r.check(PARAS, said(swap=swap), r.BONE)['passed'])

    def test_a_long_silence_inside_a_sentence_is_halting(self):
        text = said()
        n = len(r.words(text))
        at = sum(len(r.words(x)) for x in TEXT[:2]) + 4  # four words into sentence 2
        dur = 100.0
        res = r.check(PARAS, text, pauses=[(dur * (at + 0.5) / n, dur * (at + 0.5) / n + 2.5)], duration=dur)
        self.assertEqual(res['sentences'][2]['halts'], 1)
        short = r.check(PARAS, text, pauses=[(dur * (at + 0.5) / n, dur * (at + 0.5) / n + 0.8)], duration=dur)
        self.assertEqual(short['halts'], 0)

    def test_cued_and_shadow_passes(self):
        self.assertTrue(r.cued_passed(r.check(PARAS, said())))
        self.assertFalse(r.cued_passed(r.check(PARAS, said(3))))
        self.assertTrue(r.shadow_passed([0.9, 1.0]))
        self.assertFalse(r.shadow_passed([0.9, 0.7]))
        self.assertFalse(r.shadow_passed([]))


class ReviewFixTests(unittest.TestCase):
    """What an independent review found (2026-12-01) and is fixed: each one stays fixed."""

    @staticmethod
    def judged(swap, kind):
        return {(ti, hi): kind for op, ti, hi in r.align(r.words(' '.join(TEXT)), r.words(said(swap=swap))) if op == 'sub'}

    def test_a_sentence_only_partly_said_has_a_finding_and_a_method(self):
        res = r.check(PARAS, said(swap={2: 'Today I want to tell you how much I hate apples and pears.'}))
        self.assertEqual(res['sentences'][2]['heat'], r.HEAT_HALT)
        self.assertIn('part', [f['code'] for f in res['findings']])
        self.assertFalse(res['passed'])
        self.assertEqual(r.recommend([{'level': 6, 'due': True}] * 5, 10, res['findings'])[0]['method'], 'keywords')

    def test_word_for_word_is_the_strictest(self):
        swap = {9: 'At first my sentences were short and fill of mistakes.'}
        res = r.check(PARAS, said(swap=swap), r.WORD, self.judged(swap, 'misread'))
        self.assertFalse(res['passed'])  # a misread word is grey, and grey never passes 逐字
        self.assertEqual([f['code'] for f in res['findings']], ['misread'])
        self.assertEqual(r.recommend([{'level': 6, 'due': True}] * 5, 10, res['findings'])[0]['method'], 'shadow')

    def test_one_synonym_is_no_worse_than_any_other_changed_word(self):
        swap = {1: 'Three years ago I could not buy a coffee in English.'}
        heats = [r.check(PARAS, said(swap=swap), r.WORD, self.judged(swap, k))['sentences'][1]['heat'] for k in ('same', 'other')]
        self.assertEqual(heats, [r.HEAT_SMALL, r.HEAT_SMALL])

    def test_a_sentence_said_late_does_not_mark_the_one_it_landed_beside(self):
        res = r.check(PARAS, ' '.join(TEXT[:2] + [TEXT[4]] + TEXT[2:4] + TEXT[5:]))
        self.assertTrue(res['sentences'][4]['moved'])
        self.assertEqual(res['sentences'][1]['heat'], r.HEAT_FULL)
        self.assertNotIn('changed', [f['code'] for f in res['findings']])

    def test_checking_one_paragraph_names_it_by_its_own_number(self):
        res = r.check([PARAS[3]], '', key=r.key_sentences(PARAS))
        self.assertEqual((res['findings'][0]['code'], res['findings'][0]['para']), ('left', 3))

    def test_the_points_skip_first_letters(self):
        self.assertEqual(r.step(2, 0, True, strict=r.POINT), (4, 0))
        self.assertEqual(r.recommend([{'level': 3, 'due': True}], 10, [{'code': 'fine'}], r.POINT)[0]['method'], 'keywords')

    def test_spelt_numbers_and_cannot(self):
        self.assertEqual(r.words('one hundred and twenty'), ['120'])
        self.assertEqual(r.words('three thousand five hundred'), ['3500'])
        self.assertEqual(r.words('bread and butter'), ['bread', 'and', 'butter'])
        self.assertEqual(r.words('cannot'), r.words("can't"))

    def test_new_paragraphs_start_one_a_day(self):
        state = [{'level': 3, 'due': True, 'started': True}] + [{'level': 1, 'due': True, 'started': False}] * 5
        plan = r.today(state, None, 25)
        self.assertEqual(len([t for t in plan['tasks'] if t['para'] in (1, 2, 3, 4, 5)]), 1)
        self.assertIsNotNone(plan['alt'])

    def test_outlook_counts_the_days_between_levels(self):
        self.assertEqual(r.outlook([3], 5, 25), [0])  # 3→4, wait, 4→5, wait: not at 6 by the last day


class LadderTests(unittest.TestCase):
    def test_two_passes_in_a_row_move_a_paragraph_up(self):
        self.assertEqual(r.step(3, 0, True), (3, 1))
        self.assertEqual(r.step(3, 1, True), (4, 0))
        self.assertEqual(r.step(3, 1, False), (3, 0))
        self.assertEqual(r.step(2, 0, True), (3, 0))  # 跟读's own mark is per sentence already
        self.assertEqual(r.step(6, 1, True), (6, 0))

    def test_a_failed_recitation_goes_back_to_where_the_findings_point(self):
        self.assertEqual(r.back_level(['left', 'halt']), 5)
        self.assertEqual(r.back_level(['changed']), 3)
        self.assertEqual(r.back_level(['halt']), 6)
        self.assertEqual(r.step(6, 0, False, r.back_level(['changed'])), (3, 0))

    def test_learnt_needs_a_second_pass_on_a_later_day(self):
        day = lambda t: datetime.date.fromtimestamp(t)
        t0 = datetime.datetime(2026, 12, 1, 9).timestamp()
        self.assertFalse(r.learnt([(t0, True, True), (t0 + 3600, True, True)], day))
        self.assertFalse(r.learnt([(t0, True, True), (t0 + 86400, False, True)], day))  # one paragraph is not the text
        self.assertTrue(r.learnt([(t0, True, True), (t0 + 86400, True, True)], day))
        parts = [(t0 + 86400 + k, False, True, k) for k in range(3)]  # every paragraph said on its own the next day
        self.assertTrue(r.learnt([(t0, True, True)] + parts, day, paras=3))
        self.assertFalse(r.learnt([(t0, True, True)] + parts[:2], day, paras=3))
        self.assertFalse(r.learnt([(t0, True, True)] + parts, day))  # without the number of paragraphs: as before


class RecommendTests(unittest.TestCase):
    STATE = [{'level': 3, 'due': True}, {'level': 4, 'due': False}, {'level': 2, 'due': True}, {'level': 1, 'due': False}]

    def test_at_most_two_each_with_its_reason(self):
        last = r.check(PARAS, said(6, swap={5: 'I read um grammar books I I memorized word lists and I said nothing.'}))['findings']
        rec = r.recommend(self.STATE, 10, last)
        self.assertEqual([(x['method'], x['why']) for x in rec], [('chain', 'link'), ('repeat', 'halt')])

    def test_first_time_listens(self):
        self.assertEqual(r.recommend(self.STATE, 10, first_time=True)[0]['method'], 'listen')

    def test_two_days_before_only_the_whole_text(self):
        rec = r.recommend(self.STATE, 2, [{'code': 'changed', 'para': 1, 'sentences': [4]}])
        self.assertEqual(rec[0]['method'], 'full')

    def test_changed_words_are_practised_only_word_for_word(self):
        f = [{'code': 'changed', 'para': 1, 'sentences': [4]}]
        self.assertEqual(r.recommend(self.STATE, 10, f, r.WORD)[0]['method'], 'initials')
        self.assertNotEqual(r.recommend(self.STATE, 10, f, r.POINT)[0]['method'], 'initials')

    def test_nothing_wrong_moves_the_lowest_due_paragraph_up(self):
        rec = r.recommend(self.STATE, 10, [{'code': 'fine'}])
        self.assertEqual((rec[0]['method'], rec[0]['para'], rec[0]['why']), ('shadow', 2, 'next'))


class DaysTests(unittest.TestCase):
    def test_stages(self):
        self.assertEqual([r.stage(d) for d in (None, 30, 10, 4, 2, 0, -1)], ['open', 'far', 'mid', 'near', 'eve', 'day', 'past'])

    def test_too_few_days_names_the_paragraphs_that_will_not_make_it(self):
        self.assertEqual(r.outlook([3, 4, 2, 1, 1], 8, 15), [])
        self.assertEqual(r.outlook([6, 6, 5, 1], 4, 10), [3])
        self.assertEqual(r.outlook([1, 1], None, 10), [])

    def test_the_day_itself_and_the_evening_before(self):
        state = [{'level': 6, 'due': False}, {'level': 5, 'due': True}]
        self.assertEqual(r.today(state, 0, 15)['tasks'][0]['why'], 'day')
        eve = r.today(state, 1, 15)
        self.assertEqual(eve['tasks'][0]['method'], 'full')
        self.assertEqual(eve['tasks'][-1]['why'], 'sleep')

    def test_today_fits_the_minutes(self):
        state = [{'level': 3, 'due': True}] * 6
        plan = r.today(state, 10, 15)
        self.assertLessEqual(sum(t['minutes'] for t in plan['tasks']), 15)

    def test_the_length_of_saying_it(self):
        self.assertTrue(50 <= r.seconds_needed(PARAS) <= 75)  # 134 words


if __name__ == '__main__':
    unittest.main()
