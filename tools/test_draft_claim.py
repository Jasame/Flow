"""Run with python tools/test_draft_claim.py. Intercepted, muted Journey fixtures only."""
import unittest

import test_journey_import as journey
from playwright.sync_api import expect, sync_playwright
from quiet import silent


class DraftClaim(unittest.TestCase):
    def setUp(self):
        self.case = journey.Journey()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.page = self.case.page

    def translation(self, prompt=None, answer='', existing=None, blocked=False, legacy=False, fast_fill=False):
        p = self.page
        self.case.bundle = '\n'.join(f.read_text() for f in sorted(journey.SRC.glob('*.js')))
        session = dict(user=None)

        def login(route):
            session['user'] = dict(id=7, csrf='fixture', age='18+', storage='ok', terms='ok')
            route.fulfill(json=dict(ok=True, user_id=7))

        p.route('**/api/login', login)
        p.route('**/api/session', lambda r: r.fulfill(json=session))
        p.route('**/api/next/home*', lambda r: r.fulfill(json=dict(session=session, stats=dict(due=0, new=0))))
        p.route('**/api/next/tips*', lambda r: r.fulfill(json=dict(seen=['beta-note'])))
        p.goto('https://flow.invalid/#/write/zh2en')
        task, text = p.locator('#wrTask'), p.locator('#wrIn')
        default = task.input_value()
        if existing:
            p.evaluate("""pair => pair.forEach((v,i) => {
              if (v) localStorage.setItem('flow-next-draft-box-u7:' + ['write-zh-prompt','write-zh2en'][i],
                JSON.stringify({who:'u7',at:Date.now()-5000,v}));
            })""", existing)
        if legacy:
            p.evaluate("""() => {
              const key = 'flow-next-draft-box-u7:write-zh-prompt';
              localStorage.setItem('flow-next-draft-write-zh:u7', localStorage.getItem(key));
              localStorage.removeItem(key);
            }""")
        if prompt == 'next':
            p.click('#wrNext')
        elif prompt is not None:
            task.fill(prompt)
        if answer:
            text.fill(answer)
        if blocked:
            p.evaluate("""() => {
              const write = Storage.prototype.setItem;
              Storage.prototype.setItem = function(k,v) {
                if (k === 'flow-next-draft-box-u7:write-zh2en') throw Error('full');
                write.call(this,k,v);
              };
            }""")
        guest = (task.input_value(), answer)
        migrate = not existing and all(guest) and not blocked
        expected = existing or (guest if migrate else (default, ''))
        # Exercise a fast password-manager fill before the sheet's deferred focus.
        if fast_fill:
            p.evaluate('''() => {
              const later = window.setTimeout;
              window.setTimeout = (fn, ms, ...args) => {
                if (ms === 30 && document.querySelector('#authForm') && String(fn).includes('.focus(')) {
                  window.deferredFocus = fn;
                  window.setTimeout = later;
                  return 0;
                }
                return later(fn, ms, ...args);
              };
            }''')
        p.click('#wrGo')
        p.click('.auth [data-tab=pw]')  # a device never signed in opens on 注册 (handoff 5.15): this learner has an account
        p.wait_for_selector('.auth [role=tab][data-tab=pw][aria-selected=true]')
        p.fill('input[name=username]', 'fixture')
        p.fill('input[name=password]', 'fixture-only')
        if fast_fill:
            p.evaluate('() => window.deferredFocus()')
            self.assertEqual(p.evaluate('document.activeElement.name'), 'password')
        p.locator('input[name=password]').press('Enter')
        expect(p.locator('.wr-note [translate=no]')).to_have_count(0)
        expect(p.locator('.draft-transfer button')).to_have_count(0 if migrate else sum(map(bool, guest)))
        for refresh in (False, True):
            if refresh:
                p.reload()
            self.assertEqual((task.input_value(), text.input_value()), expected, refresh)
        self.assertFalse(self.case.errors)

    def test_translation_next_preserves_pair(self):
        self.translation('next', existing=('我喜欢苹果。', 'I like apples.'))

    def test_translation_complete_preserves_pair(self):
        self.translation('今天下雨。', 'It rains.', ('我喜欢苹果。', 'I like apples.'))

    def test_translation_legacy_preserves_pair(self):
        self.translation(answer='A new translation.', existing=('我喜欢苹果。', 'I like apples.'), legacy=True)

    def test_translation_prompt_only_account(self):
        self.translation('今天下雨。', 'It rains.', ('我喜欢苹果。', ''))

    def test_translation_default(self):
        self.translation(answer='More young people visit museums.')

    def test_translation_custom(self):
        self.translation('今天下雨。', 'It rains.')

    def test_fast_fill_keeps_password_focus(self):
        self.translation('今天下雨。', 'It rains.', fast_fill=True)

    def test_translation_no_answer(self):
        self.translation('今天下雨。')

    def test_translation_no_prompt(self):
        self.translation('', 'It rains.')

    def test_translation_write_failure(self):
        self.translation('今天下雨。', 'It rains.', blocked=True)

    def start(self, fault, newer=False):
        self.src = journey.guest_signin(self.page, 'import', """
          const dst = 'flow-next-draft-box-u7:import';
          const seed = (key, who, v, age) => localStorage.setItem(key, JSON.stringify({who, v, at:Date.now()-age}));
          seed(src, 'guest', 'guest text', 5000);
          if (NEWER) seed(dst, 'u7', 'newer text', 0);
          localStorage.setItem(slot('iw-clock-example'), JSON.stringify({who:'guest',at:Date.now(),s:37}));
          const fail = (method, key, silent=false) => {
            const original = Storage.prototype[method];
            Storage.prototype[method] = function(k, ...args) {
              if (k !== key) return original.call(this, k, ...args);
              if (!silent) throw new Error('storage unavailable');
            };
          };
          window.blockDestination = () => fail('setItem', dst);
          FAULT
        """.replace('NEWER', 'true' if newer else 'false').replace('FAULT', fault))
        self.field = self.page.locator('#impF textarea')
        self.field.wait_for()

    def check_binding(self, fault):
        self.start(fault)
        expect(self.case.second_account().locator('#impF textarea')).to_have_value('')
        self.page.reload()
        expect(self.field).to_have_value('guest text')
        self.assertEqual(self.page.evaluate("""JSON.parse(localStorage.getItem(
          'flow-next-draft-box-u7:iw-clock-example'))?.s"""), 37)
        self.assertFalse(self.case.errors)

    def test_guest_and_marker_writes_both_denied(self):
        # Real boot checks the fallback ownership store before rendering any form.
        self.case.bundle = '\n'.join(f.read_text() for f in sorted(journey.SRC.glob('*.js')))
        for i, uid in enumerate((7, 8, 7)):
            p = self.case.context.new_page()
            session = dict(user=dict(id=uid, csrf='fixture', age='18+', storage='ok', terms='ok'))
            p.route('**/api/next/home*', lambda r: r.fulfill(json=dict(session=session)))
            p.route('**/api/session', lambda r: r.fulfill(json=session))
            if i == 0:
                src = journey.guest_signin(p, 'import', """
                  localStorage.setItem(src,JSON.stringify({who:'guest',at:Date.now(),v:'only for seven'}));
                  const orig = Storage.prototype.setItem;
                  Storage.prototype.setItem = function(k, v) {
                    if (this===localStorage && k.startsWith('flow-next-draft-')) throw Error('full');
                    orig.call(this, k, v);
                  };""")
            else:
                p.goto('https://flow.invalid/#/import')
            field = p.locator('#impF textarea')
            expect(field).to_have_value('only for seven' if i == 2 else '')
            if i == 0:
                p.wait_for_function("""async src => {
                  const db = await new Promise((ok, fail) => {
                    const req = indexedDB.open('flow-outbox-owner',1);
                    req.onerror = fail; req.onsuccess = () => ok(req.result);
                  });
                  const req = db.transaction('legacy').objectStore('legacy').get(src);
                  db.close();
                  return new Promise(ok=>{req.onsuccess=()=>ok(req.result && req.result.owner==='u7')});
                }""", arg=src, timeout=2500)
            if uid == 8:
                self.assertIsNone(p.evaluate("localStorage.getItem('flow-next-draft-box-u8:import')"))
            p.close()

    def test_guest_read_denied(self):
        self.check_binding("fail('getItem', src)")

    def test_guest_binding_denied(self):
        self.check_binding("fail('setItem', src)")

    def test_guest_binding_silent_failure(self):
        self.check_binding("fail('setItem', src, true)")

    def test_guest_recheck_denied(self):
        self.check_binding('''const read = Storage.prototype.getItem;
          let reads = 0;
          Storage.prototype.getItem = function(k) {
            if (k === src && ++reads === 3) throw new Error('recheck denied');
            return read.call(this, k);
          };''')

    def test_new_guest_does_not_inherit_a_failed_claim(self):
        self.start("fail('getItem', src)")
        # A later revision of the old slot is not covered by the failed claim's marker.
        self.page.evaluate("""src=>localStorage.setItem(src,
          JSON.stringify({who:'guest',at:Date.now()+1,v:'unbound replacement'}))""", self.src)
        other = self.case.context.new_page()
        src = journey.guest_signin(other, 'import', """
          localStorage.setItem(src, JSON.stringify({who:'guest',at:Date.now(),v:'later guest'}));
        """, uid=8)
        self.assertNotEqual(src, self.src)
        expect(other.locator('#impF textarea')).to_have_value('later guest')
        self.page.reload()
        expect(self.field).to_have_value('')

    def test_mismatched_session_cannot_claim(self):
        journey.guest_signin(self.page, 'import', """
          localStorage.setItem(src, JSON.stringify({who:'guest',at:Date.now(),v:'private'}));
        """, uid=8, claimed=7)
        expect(self.page.locator('#impF textarea')).to_have_value('')
        self.assertEqual(self.account_slots(self.page), [])

    @staticmethod
    def account_slots(page):
        return page.evaluate(r"""() => Object.keys(localStorage).filter(k =>
          /^flow-next-draft-box-u[78]:/.test(k))""")

    def cold_guest(self, accounts):
        # Real boot with either account arriving first, including an abandoned page-scoped guest slot.
        self.case.bundle = '\n'.join(f.read_text() for f in sorted(journey.SRC.glob('*.js')))
        for i, uid in enumerate(accounts):
            p = self.case.context.new_page()
            p.on('pageerror', lambda e: self.case.errors.append(str(e)))
            session = dict(user=dict(id=uid, csrf='fixture', age='18+', storage='ok', terms='ok'))
            p.route('**/api/next/home*', lambda r: r.fulfill(json=dict(session=session)))
            p.route('**/api/session', lambda r: r.fulfill(json=session))
            if i == 0:
                p.add_init_script("""const prefix = 'guest:g' + crypto.randomUUID().replaceAll('-', '') + ':';
                  for(const k of ['guest:import', 'words-import', prefix+'write-free', prefix+'iw-clock-example'])
                    localStorage.setItem('flow-next-draft-box-'+k,
                      JSON.stringify({who:'guest',at:Date.now(),v:'unbound',s:37}));""")
            p.goto('https://flow.invalid/#/import')
            expect(p.locator('#impF textarea')).to_have_value('')
            self.assertEqual(self.account_slots(p), [])
            p.goto('https://flow.invalid/#/write/free')
            expect(p.locator('#wrIn')).to_have_value('')
            self.assertEqual(self.account_slots(p), [])
            p.close()
        self.assertFalse(self.case.errors)

    def test_unbound_guest_cold_seven_first(self):
        self.cold_guest((7, 8, 7))

    def test_unbound_guest_cold_eight_first(self):
        self.cold_guest((8, 7, 8))

    def test_already_bound_source_survives_cold_start(self):
        # A previous handoff wrote the owner but could not copy to the destination.
        self.page.add_init_script("""if (!sessionStorage.seeded) {
          sessionStorage.seeded = '1';
          const prefix = 'flow-next-draft-box-guest:g' + crypto.randomUUID().replaceAll('-', '') + ':';
          localStorage.setItem(prefix+'import',JSON.stringify({who:'u7',at:Date.now(),v:'bound'}));
          localStorage.setItem(prefix+'iw-clock-example',JSON.stringify({who:'u7',at:Date.now(),s:37}));
        }""")
        self.case.open('import')
        expect(self.page.locator('#impF textarea')).to_have_value('bound')
        self.assertEqual(self.page.evaluate("""JSON.parse(localStorage.getItem(
          'flow-next-draft-box-u7:iw-clock-example'))?.s"""), 37)
        expect(self.case.second_account().locator('#impF textarea')).to_have_value('')
        self.page.reload()
        expect(self.page.locator('#impF textarea')).to_have_value('bound')
        self.assertFalse(self.case.errors)

    def test_destination_unreadable(self):
        self.start("fail('getItem', dst)", newer=True)
        self.page.reload()
        expect(self.field).to_have_value('newer text')

    def check_clear(self, fault):
        self.start(fault)
        expect(self.field).to_have_value('guest text')
        self.page.locator('.draft-note[data-for="import"] button').click()
        expect(self.field).to_have_value('')
        self.page.evaluate('blockDestination()')
        self.field.fill('new unsaved text')
        self.page.reload()
        expect(self.field).to_have_value('')
        self.assertFalse(self.case.errors)

    def test_source_delete_denied(self):
        self.check_clear("fail('removeItem', src)")

    def test_bound_source_refuses_delete_and_invalidation(self):
        self.check_clear('''seed(src, 'u7', 'guest text', 5000);
          fail('removeItem', src);
          fail('setItem', src);''')

    def test_source_delete_silent_failure(self):
        self.check_clear("fail('removeItem', src, true)")


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        journey.Journey.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        unittest.main()
