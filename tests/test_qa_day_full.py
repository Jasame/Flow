"""Only an AI check whose own request hit the daily stop may be skipped."""
import importlib.util, io, threading, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('qa_e2e', ROOT / 'tools' / 'qa_e2e.py')
qa = importlib.util.module_from_spec(spec)
with patch('urllib.request.urlopen') as on_import:
    spec.loader.exec_module(qa)

FULL = (429, {'code': 'ai_day_full'})


class DayFullTests(unittest.TestCase):
    def setUp(self):
        qa.CHECKS.clear(); qa.NOTES.clear(); qa.DAY_FULL.clear()
        stdout = patch('sys.stdout', io.StringIO())
        stdout.start()
        self.addCleanup(stdout.stop)

    def test_shadow_fixture_targets_the_open_original_even_with_a_rewrite(self):
        cl = qa.Client('b1')
        meta = {'goals': [{'id': 'work'}], 'themes': []}
        article = {'id': qa.PID, 'sentences': ['Test.'], 'shadow_version': 'original-42',
                   'variant': {'level': 'B1', 'shadow_version': 'rewrite-5'}}
        class ReachedScoring(Exception):
            pass
        with patch.object(cl, 'get', side_effect=[(200, meta), (200, article)]), \
             patch.object(cl, 'post', return_value=(200, {})), patch.object(qa, 'spoken', return_value=True), \
             patch.object(qa, 'audio', return_value='clip'), patch.object(cl, 'ai', side_effect=ReachedScoring) as send:
            with self.assertRaises(ReachedScoring):
                qa.persona_b1(cl)
        send.assert_called_once_with('/api/next/shadow', {'pack': qa.PID, 'i': 0, 'audio': 'clip',
                                                         'shadow_version': 'original-42'}, 'sh')

    def test_loading_the_module_makes_no_request(self):
        on_import.assert_not_called()

    def test_a_normal_skill_check_after_a_blocked_ai_reply_still_fails(self):
        cl = qa.Client('a2')
        with patch.object(cl, 'call', side_effect=[FULL, (200, {})]):
            status, body, result = cl.ai('/api/next/say', {'text': 'think'}, 'say')
            qa.check('a2', 'pronunciation', status == 200, result, ai_replies=[(status, body)])
            status, _ = cl.post('/api/next/skill', {'kind': 'grammar', 'score': 0.8})
            qa.check('a2', 'unknown skill kind rejected', status == 400, status)
        self.assertEqual([(x['ok'], x['skipped']) for x in qa.CHECKS], [(True, True), (False, False)])
        self.assertIn('额度已满', qa.CHECKS[0]['detail'])
        self.assertEqual(qa.CHECKS[1]['detail'], '200')
        self.assertTrue(qa.DAY_FULL.is_set())

    def test_other_failures_still_fail(self):
        for reply in ((429, {'code': ''}), (500, {'code': 'ai_day_full'}), (429, b''), (0, None)):
            with self.subTest(reply=reply):
                qa.check('guard', 'AI marks an essay', False, ai_replies=[reply])
                self.assertFalse(qa.CHECKS[-1]['ok'])
                self.assertFalse(qa.CHECKS[-1]['skipped'])
        self.assertFalse(qa.DAY_FULL.is_set())

    def test_other_threads_and_later_answers_do_not_inherit_a_skip(self):
        qa.check('guard', 'AI marks an essay', False, ai_replies=[FULL])
        t = threading.Thread(target=qa.check, args=('exam', 'ordinary failure', False))
        t.start(); t.join()
        qa.check('guard', 'malformed successful reply', False, ai_replies=[(200, {})])
        self.assertEqual([x['ok'] for x in qa.CHECKS], [True, False, False])

    def test_only_a_batch_whose_failures_are_all_daily_stops_can_skip(self):
        for third, skipped in ((FULL, True), ((500, {}), False), ((429, {}), False)):
            with self.subTest(third=third):
                qa.check('guard', 'three queued calls', False, ai_replies=[(200, {}), FULL, third])
                self.assertEqual(qa.CHECKS[-1]['skipped'], skipped)
                self.assertEqual(qa.CHECKS[-1]['ok'], skipped)


if __name__ == '__main__':
    unittest.main()
