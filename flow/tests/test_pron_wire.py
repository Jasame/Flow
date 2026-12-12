"""发音打分接到跟读和单词读音 (the 内测版, FLOW_PRON_LOCAL=1): the local score is the accuracy, its sounds name what went
wrong in the words the transcript shows were missed, it is kept with the result, and when it and the AI disagree on a
word the verdict is not a sure one. Off, nothing changes. The local service is stood in for (pron_score.score)."""
import json, os, re, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, output_service as out, pron_score as ps  # noqa: E402

AI = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
      'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0', 'FLOW_AI_AUDIO': '1'}
AUDIO = {'mime_type': 'audio/webm', 'data': 'eA=='}


class PronWireTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'p.db'); self.p.start()
        self.env = patch.dict(os.environ, AI); self.env.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 30})
        import lab_service
        for p in (patch.object(lab_service, 'audio_enabled', return_value=True), patch('audio_validation.validate_audio', return_value=b'x' * 2000)):
            p.start(); self.addCleanup(p.stop)
        self.n = 0

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def sentence(self):
        pid = nx.home(self.c, 1, 'B1')['today'][0]['id']
        clean = lambda x: re.sub(r'^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+', '', x)
        return pid, clean(nx.sentences(json.loads(nx._pack_row(self.c, 1, pid)['content'])['body'])[0])

    def shadow(self, pid, heard, local, on='1'):
        self.n += 1
        reply = {'transcript': heard, 'accuracy': 90, 'fluency_score': 80, 'fluency': 'ok', 'tip': '慢一点',
                 'sounds': [{'sound': '/v/', 'word': nx._words(heard)[0] if nx._words(heard) else 'x', 'note': 'AI 的说法', 'set': ''}], 'issues': []}
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': on}), patch.object(ps, 'score', return_value=local), \
                patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            r, code = nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': AUDIO, 'request_id': 'pronwire-shadow-%04d' % self.n})
        self.assertEqual(code, 200, r)
        return r['result']

    def test_off_nothing_changes(self):
        pid, s = self.sentence()
        with patch.object(ps, 'score', side_effect=AssertionError('asked while off')):
            r = self.shadow(pid, s, None, on='')
        self.assertNotIn('local', r)
        self.assertEqual(r['score']['accuracy'], 90)

    def test_the_local_score_is_the_accuracy_and_names_the_sound_of_a_missed_word(self):
        pid, s = self.sentence()
        ws = nx._words(s)
        missed, fine = ws[-1], ws[0]
        heard = ' '.join(ws[:-1])                       # the last word missed in the transcript
        local = {'total': 64, 'unknown': [], 'words': [
            {'w': fine, 'score': 50, 'ok': False, 'phones': [{'ph': 'TH', 'ok': False, 'heard': 's'}]},       # read right per the transcript
            {'w': missed, 'score': 40, 'ok': False, 'phones': [{'ph': 'TH', 'ok': False, 'heard': 's'}, {'ph': 'V', 'ok': False, 'heard': 'w'}]}]}
        r = self.shadow(pid, heard, local)
        self.assertEqual(r['score']['accuracy'], 64)    # the local model's, not the AI's 90
        self.assertEqual([x['word'] for x in r['sounds']], [missed, missed])  # only the missed word (the owner's rule)
        th = r['sounds'][0]
        self.assertEqual((th['sound'], th['set'], th['local']), ('/θ/', 'th-s', True))
        self.assertIn('/θ/', th['note']); self.assertNotIn('/s/', th['note'])  # which sound, not what it sounded like
        kept = json.loads(self.c.execute("SELECT result FROM lab_jobs WHERE kind='next-shadow' ORDER BY id DESC").fetchone()[0])
        self.assertEqual(kept['local']['total'], 64)    # kept: 练习记录 shows the same score later
        self.assertEqual(nx.pron_score({**kept, 'words': nx.compare_words(s, heard), 'matched': len(ws) - 1})['accuracy'], 64)

    def test_no_local_score_the_ai_alone_as_before(self):
        pid, s = self.sentence()
        r = self.shadow(pid, s, None)                   # off, too slow or failing: None
        self.assertNotIn('local', r)
        self.assertEqual(r['score']['accuracy'], 90)

    def test_sounds_shown_as_the_site_writes_them_and_never_a_foreign_token(self):  # independent review
        loc = nx.local_summary({'total': 50, 'words': [{'w': 'Right', 'phones': [{'ph': 'R', 'ok': False, 'heard': 'i5'}, {'ph': 'AH', 'ok': False, 'heard': 'ʌ'}]}]})
        self.assertEqual(loc['bad'], [{'w': 'right', 'ph': 'R', 'heard': ''}, {'w': 'right', 'ph': 'AH', 'heard': 'ʌ'}])  # a Mandarin tone token dropped
        titles = {x['id']: x['title'] for x in __import__('sounds').SETS}
        got = nx.local_sounds(loc, {'right'}, titles)
        self.assertEqual([(x['sound'], x['set']) for x in got], [('/r/', 'l-r')])  # /r/ as the site writes it, in the l/r set; AH not named
        self.assertNotIn('像', got[0]['note'])          # says which sound was off, not what it sounded like

    def test_a_replay_does_not_score_again(self):
        pid, s = self.sentence()
        local = {'total': 70, 'unknown': [], 'words': []}
        calls = []
        reply = {'transcript': s, 'accuracy': 90, 'fluency_score': 80, 'fluency': 'ok', 'tip': '', 'sounds': [], 'issues': []}
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1'}), patch.object(ps, 'score', side_effect=lambda a, t: calls.append(t) or local), \
                patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')):
            for _ in range(2):  # the same request id twice: the second is a replay, run_job does not call the AI again
                r, code = nx.shadow(self.c, 1, {'pack': pid, 'i': 0, 'audio': AUDIO, 'request_id': 'pronwire-replay-0001'})
                self.assertEqual(code, 200, r)
        self.assertEqual(len(calls), 1)

    def say(self, heard, local):
        self.n += 1
        with patch.dict(os.environ, {'FLOW_PRON_LOCAL': '1'}), patch.object(ps, 'score', return_value=local), \
                patch.object(out, 'say_judge', return_value='omni'), patch('chat_service.hear_word', return_value=heard):
            r, code = out.say(self.c, 1, {'text': 'think', 'audio': AUDIO, 'request_id': 'pronwire-say-%04d' % self.n})
        self.assertEqual(code, 200, r)
        return r['result']

    def test_a_word_the_two_disagree_on_is_not_a_sure_verdict(self):
        bad = {'total': 40, 'unknown': [], 'words': [{'w': 'think', 'score': 40, 'ok': False, 'phones': [{'ph': 'TH', 'ok': False, 'heard': 's'}]}]}
        good = {'total': 95, 'unknown': [], 'words': [{'w': 'think', 'score': 95, 'ok': True, 'phones': [{'ph': 'TH', 'ok': True, 'heard': None}]}]}
        with patch.object(out, 'say_trusted', return_value=('word',)):  # as if the AI's verdict counted (FLOW_SAY_COUNTS)
            r = self.say('think', bad)                  # the AI heard it right, the local model did not
            self.assertEqual((r['ok'], r['tentative'], r['local']['bad'][0]['ph']), (True, True, 'TH'))
            r = self.say('think', good)                 # both right: as sure as the AI's verdict was
            self.assertEqual((r['ok'], r['tentative']), (True, False))


if __name__ == '__main__':
    unittest.main()
