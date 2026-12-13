"""Silent, offline Chrome tests for the real walk completion view and learning queue."""
import unittest

from test_learn_queue import SRC, browser_session, section


SCRIPT = section('00-i18n', 'function uiLangOpen()', 'function enTextNode') + ''.join(
    part.read_text() for part in sorted(SRC.glob('01-en-*.js'))) + """
const view = document.body, parts = () => ['walk'], walkWide = () => {}, walkClock = () => '1:00';
const esc = String, toast = s => notices.push(s), notices = [], calls = [], store = new Map();
const load = k => JSON.parse(store.get(k) || 'null'), snapOwner = () => owner;
let owner = 'u1', denied = true, mode = 'offline';
function save(k,v) { if (!denied) store.set(k, JSON.stringify(v)); }
async function api(path, body) {
  calls.push({path, body});
  if (mode === 'hold') await new Promise(resolve => window.release = resolve);
  if (mode === 'known' || (mode === 'reject' && body.pack === 'one'))
    return {label:body.understood === 3 ? '几乎都懂' : '大部分', known:true};
  if (['reject','queued-first'].includes(mode) && body.pack === 'two') throw {status:503, message:'Unavailable'};
  if (mode === 'online' || (mode === 'partial' && body.pack === 'one')) return {label:'大部分', next_days:5};
  throw {network:true};
}
const WALK = {};
""" + section('01-audio-offline', 'const OUTBOX =', '// sent when the phone') + section(
    '60-review', 'async function saveLearningAction', 'async function reviewView')
walk = (SRC / '27-walk.js').read_text()
SCRIPT += walk[walk.index('  function walkWordsBind'):]
SCRIPT += """
window.start = ([lang, packs]) => {
  uiLang.v = lang;
  WALK.s = {data:{chapters:[{kind:'listen', items:packs.map(pack => ({pack}))},{kind:'own', items:[{pack:'private'}]}]}};
  walkEndPage();
};
"""


class WalkRelisten(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = cls.enterClassContext(browser_session())

    def page(self, lang='zh', packs=('one',)):
        p = self.browser.new_page(offline=True, service_workers='block')
        self.addCleanup(p.close)
        p.route('**/*', lambda r: r.abort())
        p.set_default_timeout(1800)
        p.add_script_tag(content=SCRIPT)
        p.evaluate('start', [lang, packs])
        return p

    def test_known_feedback_and_english_schedule(self):
        for lang, choice, mode, expected in [
            ('zh', 2, 'known', '记下了：听懂了大部分。这篇已经听熟了。'),
            ('en', 2, 'known', 'Most. No further listening review'),
            ('en', 3, 'known', 'Almost all. No further listening review'),
            ('en', 2, 'online', 'Most. Listen again in 5 days.'),
        ]:
            with self.subTest(lang=lang, choice=choice, mode=mode):
                p = self.page(lang)
                p.evaluate('m => {mode=m}', mode)
                p.click(f'[data-und="{choice}"]')
                feedback = p.inner_text('#wkAsk > span')
                self.assertIn(expected, feedback)
                if lang == 'en':
                    self.assertNotRegex(feedback, '[一-龥]')

    def test_all_offline_counts_unique_listening_texts(self):
        p = self.page('en', ['one', 'one', 'two', 'three'])
        self.assertIn('all 3 texts', p.inner_text('#wkAsk b'))
        p.evaluate('denied=false')
        p.click('[data-und="2"]')
        self.assertIn('0 texts synced. 3 texts pending sync.', p.inner_text('#wkAsk'))
        self.assertEqual(p.evaluate('OUTBOX.list().map(x=>x.body.pack)'), ['one', 'two', 'three'])

    def test_queued_pack_is_not_counted_as_synced_when_next_pack_fails(self):
        p = self.page('en', ['one', 'two', 'three'])
        p.evaluate("mode='queued-first';denied=false")
        p.click('[data-und="2"]')
        feedback = p.inner_text('#wkAsk > span')
        self.assertIn('0 texts synced. 1 text pending sync.', feedback)
        self.assertIn('retry the remaining 2 texts', feedback)
        p.evaluate("mode='online'")
        p.click('[data-und="2"]')
        self.assertEqual(p.inner_text('#wkAsk > span'), '2 texts synced. 1 text pending sync.')
        self.assertEqual(p.evaluate('calls.map(c=>c.body.pack)'), ['one', 'two', 'two', 'three'])
        self.assertEqual(p.evaluate('OUTBOX.list().map(x=>x.body.pack)'), ['one'])

    def test_single_pack_refusal_then_online_retry(self):
        p = self.page()
        p.click('[data-und="2"]')
        self.assertIn('还无法确认是否保存', p.inner_text('#wkAsk'))
        self.assertNotIn('记下了', p.inner_text('#wkAsk'))
        self.assertEqual(p.evaluate('OUTBOX.list()'), [])
        p.evaluate("mode='online'")
        p.click('[data-save-retry]')
        self.assertIn('5 天后', p.inner_text('#wkAsk'))
        self.assertEqual(p.evaluate('calls.map(c=>c.body.understood)'), [2, 2])
        self.assertEqual(p.locator('[data-save-retry]').count(), 0)

    def test_partial_server_error_keeps_prior_selection(self):
        p = self.page(packs=['one', 'two'])
        self.assertIn('这 2 篇', p.inner_text('#wkAsk b'))
        p.evaluate("mode='reject'")
        p.click('[data-und="2"]')
        self.assertNotIn('记下了', p.inner_text('#wkAsk'))
        self.assertIn('已同步 1 篇', p.inner_text('#wkAsk'))
        self.assertIn('再点原选项重试剩下 1 篇', p.inner_text('#wkAsk'))
        self.assertEqual(p.evaluate('notices'), ['Unavailable'])
        self.assertTrue(p.is_disabled('[data-und="1"]'))
        p.evaluate("mode='online'")
        p.click('[data-und="2"]')
        self.assertEqual(p.evaluate('calls.map(c=>c.body.pack)'), ['one', 'two', 'two'])
        self.assertIn('已同步 2 篇', p.inner_text('#wkAsk'))
        self.assertNotRegex(p.inner_text('#wkAsk'), '5 天后|听熟|重试')

    def test_denied_then_retry_only_unsaved_pack(self):
        for lang, warning, success in [('zh', '还无法确认是否保存', '已同步 1 篇，待同步 1 篇'), ('en', 'Save not confirmed', '1 text synced. 1 text pending sync.')]:
            with self.subTest(lang=lang):
                p = self.page(lang, ['one', 'one', 'two'])
                p.evaluate("mode='partial'")
                p.click('[data-und="2"]')
                text = p.inner_text('#wkAsk')
                self.assertIn(warning, text)
                self.assertIn('已同步 1 篇' if lang == 'zh' else '1 text synced', text)
                self.assertNotRegex(text, '记下了|Noted|联网后同步|syncs')
                self.assertEqual(p.evaluate('OUTBOX.list()'), [])
                p.evaluate('denied=false')
                p.click('[data-save-retry]')
                self.assertIn(success, p.inner_text('#wkAsk'))
                self.assertNotIn(warning, p.inner_text('#wkAsk'))
                self.assertEqual(p.evaluate('calls.map(c=>c.body.pack)'), ['one', 'two', 'two'])
                self.assertEqual(p.evaluate('OUTBOX.list()'), [
                    {'path': '/api/next/relisten', 'body': {'pack': 'two', 'understood': 2}}])

    def test_switched_before_click_in_flight_or_waiting(self):
        for when in ('before', 'other-tab', 'during', 'retry'):
            with self.subTest(when=when):
                p = self.page('en', ['one', 'two'])
                if when == 'before':
                    p.evaluate("owner='u2'")
                if when == 'other-tab':
                    p.evaluate("store.set('flow-snap', JSON.stringify({owner:'u2',v:1}))")
                if when == 'during':
                    p.evaluate("mode='hold';denied=false")
                p.click('[data-und="2"]')
                if when == 'during':
                    p.evaluate("owner='u2';release()")
                if when == 'retry':
                    self.assertTrue(p.is_visible('[data-save-retry]'))
                    p.evaluate("""store.set('flow-snap', JSON.stringify({owner:'u2',v:1}));
                                  dispatchEvent(new StorageEvent('storage',{key:'flow-snap'}))""")
                self.assertIn('Account changed', p.inner_text('#wkAsk'))
                self.assertNotRegex(p.inner_text('#wkAsk'), 'Noted|syncs')
                self.assertEqual(p.locator('[data-save-retry]').count(), 0)
                self.assertEqual(p.evaluate('calls.length'), 0 if when in ('before', 'other-tab') else 1)
                self.assertEqual(p.evaluate("OUTBOX.list('u1').concat(OUTBOX.list('u2'))"), [])

    def test_online_result_keeps_schedule_and_payload(self):
        p = self.page()
        p.evaluate("mode='online'")
        p.click('[data-und="2"]')
        self.assertIn('5 天后', p.inner_text('#wkAsk'))
        self.assertEqual(p.evaluate('calls'), [
            {'path': '/api/next/relisten', 'body': {'pack': 'one', 'understood': 2}}])


if __name__ == '__main__':
    unittest.main()
