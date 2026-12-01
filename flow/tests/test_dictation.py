"""听写三级 (scenes/dictation-page.md; A0 12-01): 单词、句子、段落 on one page, the 内测版 only. One way to mark what was
written (skills_service.dictation_marks: aligned word by word, each wrong word with a reason a rule can tell), the
words never sent before they are checked, 句子 and 段落 counted as listening, and B9's milestone
dictation_passages (different passages at 80% or better in 60 days)."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import next_service as nx
import skills_service as sk
import vocab_service as vs

SRC = Path(app.ROOT) / 'public' / 'src' / 'next'


class MarkTests(unittest.TestCase):
    def why(self, target, typed):
        return [(x.get('w') or x.get('extra'), x.get('why', 'extra' if 'extra' in x else 'ok')) for x in sk.dictation_marks(target, typed)['words']]

    def test_each_reason(self):
        m = sk.dictation_marks('Students can borrow up to five books.', 'students can borow up to five books')
        self.assertEqual((m['right'], m['of'], m['score']), (6, 7, 0.857))
        self.assertIn(('borrow', 'spelling'), self.why('Students can borrow up to five books.', 'students can borow up to five books'))
        self.assertIn(('their', 'same'), self.why('Put their bags here.', 'put there bags here'))
        self.assertIn(('room', 'heard'), self.why('The quiet room is upstairs.', 'the quiet loom is upstairs'))
        self.assertIn(('and', 'weak'), self.why('Bread and butter.', 'bread butter'))  # a weak word missed
        self.assertIn(('of', 'weak'), self.why('A cup of tea.', 'a cup a tea'))  # a weak word heard as another
        self.assertIn(('it', 'link'), self.why('Look at it now.', 'look at now'))  # at + it run on
        self.assertIn(('library', 'missing'), self.why('Our school library opens.', 'our school opens'))
        self.assertIn(('really', 'extra'), self.why('It is good.', 'it is really good'))
        # in a run that differs, words pair by what they share: 「in an hour」 → 「in our」 is hour heard as our, an missed
        self.assertEqual(self.why('in an hour', 'in our'), [('in', 'ok'), ('an', 'weak'), ('hour', 'same')])
        self.assertIn(('There', 'spelling'), self.why('There is a cat.', 'ther is a cat'))  # a weak word spelt wrong is a spelling
        self.assertEqual(sk.dictation_marks('Hello there.', 'HELLO, there!')['score'], 1.0)  # case and punctuation do not count
        self.assertEqual(sk.dictation_marks('Don’t go.', "don't go")['score'], 1.0)
        self.assertEqual(sk.dictation_marks('', 'x')['score'], 0.0)

    def test_every_passage(self):
        texts = sk.dictation_texts()
        self.assertGreaterEqual(len(texts), 20)
        for t in texts:
            self.assertEqual(sk.dictation_marks(t['text'], t['text'])['score'], 1.0, t['id'])
            self.assertEqual(' '.join(t['chunks']).split(), t['text'].split(), t['id'])  # the sense groups are the text
            self.assertRegex(t['id'], nx.NARRATION_ID)
            self.assertRegex(t['id'] + '-slow', nx.NARRATION_ID)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.audio = Path(self.tmp.name) / 'audio'
        self.patches = [patch.object(app, 'DB', Path(self.tmp.name) / 'd.db'), patch.dict(os.environ, {'FLOW_CHANNEL': 'beta'}),
                        patch.object(nx, 'AUDIO_DIR', self.audio)]
        for p in self.patches:
            p.start()
        nx.phase1_use('')
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})
        self.first = sk.dictation_texts()[0]

    def tearDown(self):
        self.c.close()
        for p in reversed(self.patches):
            p.stop()
        nx.phase1_use('')
        self.tmp.cleanup()

    def install(self, pid, voice='us-f'):
        d = self.audio / voice; d.mkdir(parents=True, exist_ok=True)
        for name in (pid + '.m4a', pid + '-slow.m4a', pid + '.json'):
            (d / name).write_bytes(b'{}')

    def get(self, path, **q):
        return nx.get(self.c, 1, path, {k: [v] for k, v in q.items()})

    def test_passages_only_when_recorded(self):
        self.assertEqual(self.get('/api/next/dictation')[0]['passage']['n'], 0)  # nothing installed: the level is not shown
        self.assertEqual(sk.dictation_passages(self.c, 1)['ready'], 0)  # nor B9's milestone
        self.assertEqual(self.get('/api/next/dictation/passage')[1], 404)
        self.install(self.first['id'])
        r, code = self.get('/api/next/dictation/passage')
        self.assertEqual((code, r['id'], r['voices'], r['of']), (200, self.first['id'], ['us-f'], 1))
        self.assertNotIn('text', r); self.assertNotIn(self.first['text'][:30], json.dumps(r))  # no text before it is checked
        self.assertEqual(nx.audio_file('us-f', self.first['id'] + '-slow', 'm4a'), self.audio / 'us-f' / (self.first['id'] + '-slow.m4a'))

    def test_check_a_passage_and_the_milestone(self):
        for t in sk.dictation_texts()[:3]:
            self.install(t['id'])
        a, b, c3 = sk.dictation_texts()[:3]
        r, code = nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'passage', 'id': a['id'], 'typed': a['text']})
        self.assertEqual((code, r['score'], r['text'], r['chunks']), (200, 1.0, a['text'], a['chunks']))
        half = ' '.join(b['text'].split()[: len(b['text'].split()) // 2])
        nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'passage', 'id': b['id'], 'typed': half})
        nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'passage', 'id': a['id'], 'typed': 'nothing'})  # a worse try later
        ev = [tuple(x) for x in self.c.execute("SELECT skill, kind, pack FROM next_skill_events WHERE user_id=1")]
        self.assertEqual(ev, [('listening', 'dictation', a['id']), ('listening', 'dictation', b['id']), ('listening', 'dictation', a['id'])])
        self.assertEqual(sk.dictation_passages(self.c, 1), {'n': 1, 'total': 20, 'ready': 3})  # the best try of each passage; 3 installed
        self.c.execute("UPDATE next_skill_events SET created=? WHERE pack=?", (time.time() - 61 * 86400, a['id'])); self.c.commit()
        self.assertEqual(sk.dictation_passages(self.c, 1)['n'], 0)  # older than 60 days
        o = self.get('/api/next/dictation')[0]['passage']
        self.assertEqual((o['n'], o['done'], o['of']), (3, 2, 3))
        self.assertEqual(self.get('/api/next/dictation/passage')[0]['id'], c3['id'])  # the next not done yet
        self.assertEqual(nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'passage', 'id': 'nope', 'typed': 'x'})[1], 404)
        self.assertEqual(nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'essay', 'typed': 'x'})[1], 400)

    def test_words_are_not_sent_before_they_are_checked(self):
        now = time.time()
        for w in ('borrow', 'library', 'quiet'):
            self.c.execute("INSERT INTO next_cards(user_id,text,norm,kind,created,due,state,source) VALUES(1,?,?,'word',?,?,'review','book')", (w, w, now, now - 60))
        self.c.commit()
        with patch.object(vs, 'word_audio', lambda n: {'us': ['w001', 0.0, 0.5]} if n != 'quiet' else {}):
            items = self.get('/api/next/dictation/word')[0]['items']
        self.assertEqual(len(items), 2)  # a word without a recording is left out
        self.assertNotIn('borrow', json.dumps(items)); self.assertNotIn('library', json.dumps(items))
        r, code = nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'word', 'id': items[0]['id'], 'typed': 'borow'})
        self.assertEqual((code, r['text'], r['words'][0]['why']), (200, 'borrow', 'spelling'))
        r, _ = nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'word', 'id': items[0]['id'], 'typed': 'borrow borow'})
        self.assertEqual(r['score'], 0.5)  # guesses written beside the word do not make it right
        self.assertEqual(nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'word', 'id': 10 ** 20, 'typed': 'x'})[1], 404)
        self.assertEqual(nx.post(self.c, 2, '/api/next/dictation/check', {'level': 'word', 'id': items[0]['id'], 'typed': 'x'})[1], 404)  # another learner's card
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM next_skill_events').fetchone()[0], 0)  # spelling, not listening

    def test_a_sentence_from_a_recorded_text(self):
        pack = next(p for _, p in nx._public_packs(self.c) if nx.cefr(p) == 'B1' and type(p.get('dictation_index')) is int)
        with patch.object(nx, 'audio_index', lambda: ({pack['id']: ['us-f']}, 7)):
            items = self.get('/api/next/dictation/sentence')[0]['items']
        self.assertEqual([(x['pack'], x['voices'], x['version']) for x in items], [(pack['id'], ['us-f'], 7)])
        line = __import__('lab_service').dictation_line(pack)
        self.assertEqual(nx.sentences(pack['body'])[items[0]['i']], line)  # the narration's sentence number
        self.assertNotIn(line[:25], json.dumps(items))
        r, _ = nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'sentence', 'pack': pack['id'], 'i': items[0]['i'], 'typed': line})
        self.assertEqual(r['score'], 1.0)
        self.assertEqual(tuple(self.c.execute('SELECT skill, kind, level FROM next_skill_events').fetchone()), ('listening', 'dictation', 'B1'))

    def test_off_outside_the_beta(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertEqual(self.get('/api/next/dictation')[1], 404)
            self.assertEqual(nx.post(self.c, 1, '/api/next/dictation/check', {'level': 'word', 'id': 1, 'typed': 'x'})[1], 404)
        nx.phase1_use('')
        self.assertEqual(nx.get(self.c, None, '/api/next/dictation', {})[1], 401)


class PageTests(unittest.TestCase):
    def test_page(self):
        src = (SRC / '52-dictation.js').read_text(encoding='utf-8')
        self.assertIn('autocorrect="off" autocapitalize="off" spellcheck="false"', src)  # the spelling is what is tested
        self.assertIn("if (!S.user || !phase1On()) { location.replace('#/practice'); return; }", src)
        self.assertIsNone(re.search(r'\?\.|\?\?|\|\|=|&&=|\(\?<', src))
        self.assertIn("name === 'dictation'", (SRC / '02-shell.js').read_text(encoding='utf-8'))
        self.assertIn("'#/dictation', '听写'", (SRC / '49-practice.js').read_text(encoding='utf-8'))
        self.assertIn('[去看看](#/dictation)', (Path(app.ROOT) / 'public' / 'guide' / 'guide.md').read_text(encoding='utf-8'))
        en = ''.join(f.read_text(encoding='utf-8') for f in SRC.glob('01-en-*.js'))
        for zh in ('重听这一遍', '再听写一遍', '{x}：听对了，拼成了 {x}', '写对 {n} / {n} 个词'):
            self.assertIn(f"'{zh}':", en)
        labels = __import__('flow_admin').TAP_LABEL
        self.assertTrue(all(k in labels for k in ('practice-dictation', 'dictation-word', 'dictation-sentence', 'dictation-passage')))


if __name__ == '__main__':
    unittest.main()
