"""Question sets that give the answer away (PRODUCT-CHANGES 9): the check's flags, balancing by moving options only,
the corpus kept free of position tells (tools/question_check.py), the order reaching a running site (content_v50.sync),
and 为什么不是你选的 on a wrong answer when the question was made with it."""
import json, os, random, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'flow'))
import app, content_v50, lab_service as lab, next_service as nx, question_quality as QQ

TOOL = ROOT / 'tools' / 'question_check.py'


def q(answer, options=None, **kw):
    return {'prompt': f'Question {answer}?', 'options': options or ['north', 'south', 'east', 'west'], 'answer': answer, 'evidence': 'x', **kw}


class FlagTests(unittest.TestCase):
    def test_position_tells(self):
        self.assertEqual(QQ.position_tell([q(1), q(1), q(1), q(2)]), ('B', 3))  # learner1: three of four B
        self.assertIsNone(QQ.position_tell([q(1), q(1), q(0), q(2)]))  # two of four is no tell
        self.assertEqual(QQ.position_tell([q(2), q(2), q(2)]), ('C', 3))
        self.assertIsNone(QQ.position_tell([q(0), q(0)]))  # two questions are not judged
        self.assertEqual(QQ.position_tell([q(0)] * 4 + [q(1), q(2)]), ('A', 4))  # more than half of six
        self.assertIsNone(QQ.position_tell([q(0)] * 3 + [q(1), q(2), q(3)]))  # half of six
        self.assertEqual(QQ.flags([q(3)] * 4), ['答案位置太集中：4 道题里 4 道选 D'])

    def test_length_tells(self):
        long = q(2, ['A bus', 'A taxi', 'A train that leaves early from the old station', 'A bike'])
        self.assertTrue(QQ.length_tell(long))
        self.assertFalse(QQ.length_tell(q(2, ['A bus at noon', 'A taxi at nine', 'A train at six or seven', 'A bike ride'])))
        self.assertFalse(QQ.length_tell(q(0, ['a cat', 'dog', 'cow', 'pig'])))  # 1.5 times as long, but only a little longer
        self.assertEqual(QQ.flags([q(0), long, q(1)]), ['第 2 题正确项明显比其他选项长'])
        self.assertEqual(QQ.flags('not a list'), [])


class BalanceTests(unittest.TestCase):
    def right(self, qs):
        return [x['options'][x['answer']] for x in qs]

    def test_reshuffle_keeps_the_answer_right(self):
        qs = [q(1, ['a1', 'b1', 'c1', 'd1'], why=['不对1', '对1', '不对1c', '不对1d']), q(1, ['a2', 'b2', 'c2', 'd2']),
              q(1, ['a3', 'b3', 'c3', 'd3']), q(1, ['a4', 'b4', 'c4', 'd4'])]
        for seed in range(40):
            out = QQ.balance(qs, random.Random(seed))
            self.assertEqual(self.right(out), ['b1', 'b2', 'b3', 'b4'])
            self.assertIsNone(QQ.position_tell(out))
            self.assertEqual(sorted(out[0]['options']), ['a1', 'b1', 'c1', 'd1'])
            self.assertEqual(out[0]['why'][out[0]['answer']], '对1')  # the reason moves with its option
            self.assertEqual(dict(zip(out[0]['options'], out[0]['why']))['c1'], '不对1c')
        self.assertEqual([x['answer'] for x in qs], [1, 1, 1, 1])  # the questions given are not changed

    def test_stored_sets_move_as_little_as_possible(self):
        qs = [q(1), q(1), q(1), q(2)]
        out = QQ.balance(qs, random.Random('v5-x'), keep=True)
        self.assertIsNone(QQ.position_tell(out))
        self.assertEqual(sum(a['answer'] != b['answer'] for a, b in zip(qs, out)), 1)
        self.assertEqual(out, QQ.balance(qs, random.Random('v5-x'), keep=True))  # the same on every run
        fine = [q(0), q(1), q(2), q(3)]
        self.assertEqual(QQ.balance(fine, random.Random(1), keep=True), fine)

    def test_all_of_the_above_stays_in_place(self):
        opts = ['To rest', 'To eat', 'To travel', 'All of the above']
        qs = [q(3, list(opts)), q(3, list(opts)), q(3, list(opts)), q(0, list(opts))]
        for seed in range(20):
            out = QQ.balance(qs, random.Random(seed))
            self.assertTrue(all(x['options'][3] == 'All of the above' for x in out))
            self.assertEqual(self.right(out), ['All of the above'] * 3 + ['To rest'])
        mixed = [q(0, ['Both A and B', 'x', 'y', 'z'])] + [q(0)] * 3
        self.assertTrue(all(x['options'][0] == 'Both A and B' for x in QQ.balance(mixed, random.Random(3))[:1]))


class GeneratedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'qq.db'); self.p.start()
        self.env = patch.dict(os.environ, {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_DAILY_LIMIT': '100',
                                           'FLOW_AI_USER_DAILY_LIMIT': '0'}); self.env.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def made(self):
        from content_v06 import material, PACKS
        raw = material(PACKS[0])
        why = ['对：原文说了', '不对：原文没说', '不对：说反了', '不对：没提到']
        raw['questions'] = [dict(x, answer=0, why=list(why)) for x in raw['questions']]  # where models like to put it
        return raw

    def test_generated_questions_are_balanced_and_keep_why(self):
        raw = self.made()
        rights = [x['options'][0] for x in raw['questions']]
        seen = set()
        for n in range(12):
            with patch.object(lab, 'request_model', return_value=(json.dumps(raw), 'stop')):
                out, status = lab.post(self.c, 1, '/api/lab/generate', {'level': 'A2', 'theme': 'campus', 'request_id': f'lab-generated-{n:03d}'})
            self.assertEqual(status, 200)
            self.assertNotIn('why', out['result']['questions'][0])  # nothing of the answer before answering
            p = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (out['result']['id'],)).fetchone()[0])
            self.assertEqual([x['options'][x['answer']] for x in p['questions']], rights)
            self.assertTrue(all(x['why'][x['answer']] == '对：原文说了' for x in p['questions']))
            seen |= {x['answer'] for x in p['questions']}
        self.assertGreater(len(seen), 1)  # not always A, where the model put it

    def test_why_is_dropped_unless_one_line_per_option(self):
        raw = self.made()
        raw['questions'][0]['why'] = ['只有一句']
        raw['questions'][1]['why'] = 'not a list'
        p = lab.validate_pack(raw)
        self.assertTrue(all('why' not in x for x in p['questions']))
        raw = self.made(); raw['questions'][0]['why'][1] = '很长' * 200
        self.assertEqual(len(lab.validate_pack(raw)['questions'][0]['why'][1]), 160)  # shortened, never a failed pack

    def test_wrong_answer_says_why_when_stored(self):
        pid = nx.home(self.c, None, 'B1')['today'][0]['id']
        row = self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()
        p = json.loads(row[0]); a = p['questions'][0]['answer']; wrong = (a + 1) % 4
        r, s = nx.check(self.c, 1, {'pack': pid, 'index': 0, 'choice': wrong})
        self.assertEqual(s, 200); self.assertNotIn('why', r); self.assertTrue(r['evidence'])  # a built-in question: the quote, as before
        p['questions'][0]['why'] = [f'第 {i + 1} 项的理由' for i in range(4)]
        self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p, ensure_ascii=False), pid)); self.c.commit()
        nx._PACKS['key'] = None
        r = nx.check(self.c, 1, {'pack': pid, 'index': 0, 'choice': wrong})[0]
        self.assertEqual(r['why'], f'第 {wrong + 1} 项的理由'); self.assertTrue(r['evidence'])
        self.assertNotIn('why', nx.check(self.c, 1, {'pack': pid, 'index': 0, 'choice': a})[0])  # right: nothing to explain
        # a stored line that is not text (a model's number, an empty one) is not sent as the reason
        p['questions'][0]['why'] = [3, None, {'x': 1}, '  ']
        self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p, ensure_ascii=False), pid)); self.c.commit()
        nx._PACKS['key'] = None
        for ch in range(4):
            if ch != a:
                self.assertNotIn('why', nx.check(self.c, 1, {'pack': pid, 'index': 0, 'choice': ch})[0], ch)
        p['questions'][0]['why'] = [f'第 {i + 1} 项的理由' for i in range(4)]
        self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(p, ensure_ascii=False), pid)); self.c.commit()
        nx._PACKS['key'] = None
        self.assertNotIn('why', json.dumps(nx.material(self.c, 1, pid)[0]['questions']))  # not sent with the questions
        self.assertEqual(nx.material(self.c, 1, pid, offline=True)[0]['answers'][0]['why'][wrong], f'第 {wrong + 1} 项的理由')


class CorpusTests(unittest.TestCase):
    def test_built_in_sets_have_no_position_tell(self):
        from content_v30 import SUPERSEDED
        bad = [p['id'] for p in content_v50.all_materials() if p['id'] not in SUPERSEDED and QQ.position_tell(p.get('questions') or [])]
        self.assertEqual(bad, [])

    def test_tool_reorders_options_in_the_file_as_written(self):
        if not TOOL.exists():
            self.skipTest('the tool only ships with the source repository')
        sys.path.insert(0, str(TOOL.parent))
        import question_check as qc
        packs = [{'id': 'v5-life-b1-test', 'questions': [q(1, ['a', 'b', 'c', 'd']), q(1, ['e', 'f', 'g', 'h']), q(1, ['i', 'j', 'k', 'l']), q(3)]}]
        # the layouts the v5 files use: one option a line, and a question on one line
        text = json.dumps(packs, ensure_ascii=False, indent=2)
        first = json.dumps(packs[0]['questions'][0], ensure_ascii=False, indent=2).replace('\n', '\n      ')
        text = text.replace(first, json.dumps(packs[0]['questions'][0], ensure_ascii=False))
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'life.B1.json'; f.write_text(text, encoding='utf-8')
            self.assertEqual(qc.fix(f), ['v5-life-b1-test'])
            got = json.loads(f.read_text(encoding='utf-8'))[0]['questions']
            self.assertIsNone(QQ.position_tell(got))
            self.assertEqual([x['options'][x['answer']] for x in got], ['b', 'f', 'j', 'west'])
            self.assertEqual(sum(a['options'] != b['options'] for a, b in zip(packs[0]['questions'], got)), 1)
            self.assertEqual(qc.fix(f), [])  # nothing left to do
        self.assertIsNone(qc.rewrite('[{"id": "v5-other"}]', 'v5-life-b1-test', packs[0]['questions'], packs[0]['questions']))

    def test_reordered_options_reach_a_running_site(self):
        p = next(x for x in content_v50.v5_materials() if len(x['questions']) == 4)
        new = json.loads(json.dumps(p))
        q0 = new['questions'][0]; a = q0['answer']; to = (a + 1) % 4
        q0['options'][a], q0['options'][to] = q0['options'][to], q0['options'][a]; q0['answer'] = to
        self.assertTrue(content_v50.additive(p, new))
        wrong = json.loads(json.dumps(new)); wrong['questions'][0]['answer'] = a  # another option right: a different question
        self.assertFalse(content_v50.additive(p, wrong))
        words = json.loads(json.dumps(new)); words['questions'][0]['options'][0] += ' now'
        self.assertFalse(content_v50.additive(p, words))


class PromptShapeTests(unittest.TestCase):
    def test_the_why_example_has_four_lines(self):
        # a model copying a one-line example gives one line, which clean_why drops: the example has one per option (review 12-01)
        for name in ('lab_service.py', 'daily_service.py', 'import_service.py'):
            src = (Path(app.ROOT) / name).read_text(encoding='utf-8')
            self.assertIn('"why":["A 项一句中文：对的说为什么对，错的说为什么不对","B 项一句","C 项一句","D 项一句"]', src, name)


class ReorderAnswersTests(unittest.TestCase):
    """0033 (the owner, 2026-12-01): a running site whose built-in questions get their options in another order converts
    the learners' answers to the new order, in the same sync, once."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'ra.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def test_past_answers_follow_their_options(self):
        new = next(x for x in content_v50.v5_materials() if len(x['questions']) >= 2)
        pid = new['id']
        # the site as it was: question 0 with its options in another order (rotated by one), question 1 as it is
        old = json.loads(json.dumps(new)); q0 = old['questions'][0]
        q0['options'] = q0['options'][1:] + q0['options'][:1]; q0['answer'] = (new['questions'][0]['answer'] - 1) % 4
        self.c.execute('UPDATE lab_packs SET content=? WHERE id=?', (json.dumps(old, ensure_ascii=False), pid)); self.c.commit()
        nx._PACKS['key'] = None
        wrong_old = (q0['answer'] + 1) % 4; picked = q0['options'][wrong_old]
        self.assertFalse(nx.check(self.c, 1, {'pack': pid, 'index': 0, 'choice': wrong_old})[0]['correct'])
        nx.check(self.c, 1, {'pack': pid, 'index': 1, 'choice': new['questions'][1]['answer']})
        choices = [wrong_old, new['questions'][1]['answer']] + [0] * (len(new['questions']) - 2)
        res = [{'correct': a == q['answer'], 'answer': q['answer'], 'selected': a} for a, q in zip(choices, old['questions'])]
        self.c.execute("INSERT INTO lab_work(user_id,pack,skill,answer,details,created) VALUES(1,?,'reading',?,?,0)",
                       (pid, json.dumps(choices), json.dumps({'kind': 'comprehension', 'results': res})))
        self.c.execute("INSERT INTO lab_work(user_id,pack,skill,answer,details,created) VALUES(1,?,'listening','I heard it',?,0)",
                       (pid, json.dumps({'kind': 'dictation'})))
        self.c.commit()
        self.assertIn(pid, content_v50.sync(self.c))
        moved = new['questions'][0]['options'].index(picked)
        ev = {json.loads(r[0])['choice'] for r in self.c.execute("SELECT details FROM learning_events WHERE kind='next-check' AND source=?", (f'next:{pid}:q0',))}
        self.assertEqual(ev, {moved})  # still the option the learner picked
        ev1 = {json.loads(r[0])['choice'] for r in self.c.execute("SELECT details FROM learning_events WHERE kind='next-check' AND source=?", (f'next:{pid}:q1',))}
        self.assertEqual(ev1, {new['questions'][1]['answer']})  # an unchanged question: as it was
        ans, det = self.c.execute("SELECT answer, details FROM lab_work WHERE details LIKE '%comprehension%'").fetchone()
        ans, det = json.loads(ans), json.loads(det)
        self.assertEqual(ans[:2], [moved, new['questions'][1]['answer']])
        self.assertEqual((det['results'][0]['selected'], det['results'][0]['answer'], det['results'][0]['correct']), (moved, new['questions'][0]['answer'], False))
        self.assertEqual(self.c.execute("SELECT answer FROM lab_work WHERE details LIKE '%dictation%'").fetchone()[0], 'I heard it')
        self.assertEqual(content_v50.sync(self.c), [])  # once: nothing more to do
        # a second process that read the old content before this one wrote: it changes nothing and moves no answer again
        stale = {'content': json.dumps(old, ensure_ascii=False)}
        class Stale:  # the connection, but the pack's content read as it was before the other process wrote
            def __init__(self, c): self.c = c
            def __getattr__(self, k): return getattr(self.c, k)
            def execute(self, sql, args=()):
                if sql.startswith('SELECT content FROM lab_packs WHERE id=?') and args and args[0] == pid:
                    return type('R', (), {'fetchone': lambda _: stale})()
                return self.c.execute(sql, args)
        self.assertEqual(content_v50.sync(Stale(self.c)), [])
        self.assertEqual({json.loads(r[0])['choice'] for r in self.c.execute("SELECT details FROM learning_events WHERE source=?", (f'next:{pid}:q0',))}, {moved})
        self.assertIsNone(content_v50._moves({'options': ['a', 'b']}, {'options': ['a', 'c']}))  # not the same options: nothing moved
        self.assertEqual({json.loads(r[0])['choice'] for r in self.c.execute("SELECT details FROM learning_events WHERE source=?", (f'next:{pid}:q0',))}, {moved})


class PageTests(unittest.TestCase):
    def test_why_line_on_the_check_page(self):
        if not shutil.which('node'):
            self.skipTest('no node')
        src = (ROOT / 'flow' / 'public' / 'src' / 'next' / '23-study-check.js').read_text(encoding='utf-8')
        fn = re.search(r'    function whyLine\(.*?\n    }\n', src, re.S).group(0)
        js = ('const esc = s => String(s).replace(/</g, "&lt;");' + fn +
              'console.log(JSON.stringify([whyLine({correct: false, why: "原文说的是<周三>"}), whyLine({correct: true, why: "x"}), whyLine({correct: false, why: ""})]));')
        shown, right, none = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
        self.assertIn('<b>为什么不是你选的</b>', shown); self.assertIn('<span data-zh>原文说的是&lt;周三></span>', shown)
        self.assertEqual((right, none), ('', ''))
        self.assertIn('${whyLine(g)}', src)
        self.assertIn('why: r.why || \'\'', src)
        self.assertIn("'为什么不是你选的': 'Why not your choice'", (ROOT / 'flow' / 'public' / 'src' / 'next' / '01-en-study.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
