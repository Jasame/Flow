"""干扰项改写 (B4, 5.11 length, A0 12-15 方案 A): a built-in question may have only its wrong options reworded, with
its rev raised (content_v50.distractors_only, written strict); a running site takes that at start, a round of 理解
answers goes on under the same version (next_service._check_version rests on prompt, answer and its text), every answer
records the rev it was given on, and a mistake card made before the change shows today's options and says so."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, content_v50
import next_service as nx
import vocab_service as vs

Q = {'prompt': 'Why did Maya book early?', 'options': ['Short', 'Because rooms are shared by several classes', 'Rain', 'Cost'],
     'answer': 1, 'evidence': 'shared', 'type': 'detail'}


def rewritten(q, rev=2):
    out = json.loads(json.dumps(q))
    out['options'] = [o if k == q['answer'] else f'A longer wrong option number {k} about the room' for k, o in enumerate(q['options'])]
    out['rev'] = rev
    return out


class RuleTests(unittest.TestCase):
    def test_only_wrong_options_with_a_higher_rev(self):
        self.assertTrue(content_v50.distractors_only(Q, rewritten(Q)))
        bad = {
            'rev not raised': rewritten(Q, rev=1),
            'answer text': {**rewritten(Q), 'options': ['a', 'b', 'c', 'd']},
            'answer number': {**rewritten(Q), 'answer': 2},
            'prompt': {**rewritten(Q), 'prompt': 'Why?'},
            'evidence': {**rewritten(Q), 'evidence': 'x'},
            'type': {**rewritten(Q), 'type': 'main'},
            'an option fewer': {**rewritten(Q), 'options': rewritten(Q)['options'][:3]},
            'two the same': {**rewritten(Q), 'options': ['x', Q['options'][1], 'x', 'y']},
            'an empty one': {**rewritten(Q), 'options': ['', Q['options'][1], 'x', 'y']},
            'a new field': {**rewritten(Q), 'hint': 'look'},
            'nothing reworded': {**Q, 'rev': 2},
        }
        for why, q in bad.items():
            self.assertFalse(content_v50.distractors_only(Q, q), why)

    def test_version_rests_on_what_grading_uses(self):
        v = nx._check_version([Q])
        self.assertEqual(nx._check_version([rewritten(Q)]), v)
        self.assertNotEqual(nx._check_version([{**Q, 'prompt': 'Why?'}]), v)
        self.assertNotEqual(nx._check_version([{**Q, 'answer': 2}]), v)
        self.assertNotEqual(nx._check_version([Q, Q]), v)


FLAWS = Path(__file__).resolve().parents[1] / 'corpus_data' / 'question-flaws.json'


def long_answer(q):
    """the answer at least 30% longer than every wrong option: guessable by length (5.11)"""
    lens = [len(o) for o in q['options']]
    a = lens.pop(q['answer'])
    return a >= 1.3 * max(lens)


class FlawTableTests(unittest.TestCase):
    """G1 12-15: the versions with a flaw are listed ({material: {question number: [rev]}}); answers on them are kept
    but a right one counts as L2, not independent (G1-rules §3, LAD-21–23). B1 reads the list when it writes evidence."""

    def test_every_guessable_question_is_listed_at_its_rev(self):
        flaws = json.loads(FLAWS.read_text())['flaws']
        missing = [(p['id'], i, q.get('rev', 1)) for p in content_v50.all_materials() if p['id'].startswith(('v5-', 'graded-'))
                   for i, q in enumerate(p.get('questions') or []) if len(q.get('options') or []) >= 3 and long_answer(q)
                   and q.get('rev', 1) not in flaws.get(p['id'], {}).get(str(i), [])]
        self.assertEqual(missing, [])

    def test_each_entry_is_a_question_and_a_rev_it_has_had(self):
        flaws = json.loads(FLAWS.read_text())['flaws']
        packs = {p['id']: p for p in content_v50.all_materials()}
        v5 = sum(len(v) for k, v in flaws.items() if k.startswith('v5-'))
        self.assertGreaterEqual(v5, 569)  # 5.11 measured 569 in the v5 texts; entries are never taken away
        for pid, qs in flaws.items():
            for i, revs in qs.items():
                q = packs[pid]['questions'][int(i)]
                self.assertTrue(revs and all(type(r) is int and 1 <= r <= q.get('rev', 1) for r in revs), (pid, i))


BASELINE = Path(__file__).with_name('question_flaws_1215.txt')
BASELINE_SHA256 = 'e2e7b10fe53f3d9cc34ee788a38ae154fd97884c5088c3434e17e71a68556fa1'  # the 644 entries of 2026-12-15; this file is never edited


class FlawTableKeepsTests(unittest.TestCase):
    """G1 12-15: an entry is never taken away (a past answer is judged by the version it was given on), so the table
    only grows: it holds every entry of the first list, and every entry main has (where the checkout has main)."""

    def entries(self, table):
        return {f'{pid}:{i}:{r}' for pid, qs in table.items() for i, rs in qs.items() for r in rs}

    def test_the_first_list_is_all_still_there(self):
        import hashlib
        text = BASELINE.read_text()
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), BASELINE_SHA256)
        now = self.entries(json.loads(FLAWS.read_text())['flaws'])
        self.assertEqual(sorted(set(text.split()) - now), [])

    def test_nothing_main_has_is_gone(self):
        import subprocess
        r = subprocess.run(['git', 'show', 'origin/main:flow/corpus_data/question-flaws.json'], cwd=FLAWS.parent,
                           capture_output=True, text=True)
        if r.returncode:
            self.skipTest('no origin/main copy in this checkout')
        was = self.entries(json.loads(r.stdout)['flaws'])
        self.assertEqual(sorted(was - self.entries(json.loads(FLAWS.read_text())['flaws'])), [])


class ResumeTests(unittest.TestCase):
    """Q1 on #905: a half round saved on the device under the old version (before v2-) goes on after the update."""

    def test_the_page_resumes_under_the_saved_version(self):
        src = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '23-study-check.js').read_text()
        self.assertIn("(item.version === version || (was !== null && item.version === was))", src)
        self.assertIn("roundId = item.round; version = item.version;", src)
        self.assertIn("check_version: version }", src)
        self.assertNotIn("check_version: m.check_version", src)


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'd.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def stored(self, pid):
        return json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])

    def edit_file(self, pid, k, q):
        """content_v50.all_materials() as if the file had question k of pid replaced by q"""
        ms = json.loads(json.dumps(content_v50.all_materials()))
        next(m for m in ms if m['id'] == pid)['questions'][k] = q
        return patch.object(content_v50, 'all_materials', return_value=ms), patch.object(
            content_v50, 'v5_materials', return_value=[m for m in ms if m['id'] in content_v50.V5_IDS])

    def test_sync_takes_reworded_options_and_nothing_more(self):
        v5 = next(m for m in content_v50.v5_materials() if len(m['questions']) >= 2)
        early = next(m for m in content_v50.all_materials() if m['id'].startswith('graded-') and m.get('questions'))
        for pack in (v5, early):
            pid, q = pack['id'], self.stored(pack['id'])['questions'][0]
            a, b = self.edit_file(pid, 0, rewritten(q))
            with a, b:
                self.assertIn(pid, content_v50.sync(self.c))
            self.assertEqual(self.stored(pid)['questions'][0]['rev'], 2)
            a, b = self.edit_file(pid, 0, {**rewritten(q, rev=3), 'prompt': q['prompt'] + ' Really?'})
            with a, b:
                self.assertNotIn(pid, content_v50.sync(self.c))  # a reworded prompt never goes through
            self.assertEqual(self.stored(pid)['questions'][0]['prompt'], q['prompt'])

    def test_a_round_goes_on_across_the_change_and_records_the_rev(self):
        pack = next(m for m in content_v50.v5_materials() if len(m['questions']) >= 2)
        pid = pack['id']
        qs = self.stored(pid)['questions']
        version = nx.material(self.c, 1, pid)[0]['check_version']
        r, code = nx.check(self.c, 1, {'pack': pid, 'index': 0, 'choice': qs[0]['answer'], 'round_id': 'r1', 'check_version': version})
        self.assertEqual(code, 200)
        a, b = self.edit_file(pid, 1, rewritten(qs[1]))
        with a, b:
            content_v50.sync(self.c)
        wrong = (qs[1]['answer'] + 1) % len(qs[1]['options'])
        r, code = nx.check(self.c, 1, {'pack': pid, 'index': 1, 'choice': wrong, 'round_id': 'r1', 'check_version': version})
        self.assertEqual((code, r['correct']), (200, False))  # same round, same version: nothing lost
        revs = [json.loads(e['details'] or '{}').get('rev') for e in self.c.execute(
            "SELECT details FROM learning_events WHERE user_id=1 AND kind='next-check' ORDER BY id")]
        self.assertEqual(revs, [1, 2])
        # the mistake made on rev 2 is on the card with its rev; a card from rev 1 shows today's options and says so
        card = self.c.execute("SELECT * FROM next_cards WHERE user_id=1 AND kind='question'").fetchone()
        self.assertEqual(json.loads(card['extra'])['rev'], 2)
        self.assertNotIn('updated', vs.card_out(card, rich=True, c=self.c))
        extra = {**json.loads(card['extra']), 'options': qs[1]['options'], 'rev': 1}
        self.c.execute('UPDATE next_cards SET extra=? WHERE id=?', (json.dumps(extra), card['id'])); self.c.commit()
        out = vs.card_out(self.c.execute('SELECT * FROM next_cards WHERE id=?', (card['id'],)).fetchone(), rich=True, c=self.c)
        self.assertTrue(out['updated'])
        self.assertEqual(out['extra']['options'], self.stored(pid)['questions'][1]['options'])
        # a card whose prompt or evidence is not today's is not dressed in today's options (Q1 on #905)
        for field, value in (('text', None), ('evidence', 'another sentence')):
            row = dict(self.c.execute('SELECT * FROM next_cards WHERE id=?', (card['id'],)).fetchone())
            if field == 'text':
                row['text'] = row['text'] + ' (as it was)'
            else:
                row['extra'] = json.dumps({**json.loads(row['extra']), 'evidence': value})
            out = vs.card_out(row, rich=True, c=self.c)
            self.assertNotIn('updated', out, field)
            self.assertEqual(out['extra']['options'], qs[1]['options'], field)

    def test_a_round_begun_on_the_old_version_formula_goes_on(self):
        pack = next(m for m in content_v50.v5_materials() if len(m['questions']) >= 2)
        qs = self.stored(pack['id'])['questions']
        m = nx.material(self.c, 1, pack['id'])[0]
        self.assertTrue(m['check_version'].startswith('v2-'))
        self.assertEqual(m['check_version_was'], nx._legacy_check_version(qs))  # the page resumes a saved round with it
        for k, q in enumerate(qs):  # the whole round under the old key: it is counted as done
            r, code = nx.check(self.c, 1, {'pack': pack['id'], 'index': k, 'choice': q['answer'], 'round_id': 'old',
                                           'check_version': m['check_version_was']})
            self.assertEqual(code, 200, r)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_progress WHERE user_id=1 AND pack=? AND step='check'", (pack['id'],)).fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
