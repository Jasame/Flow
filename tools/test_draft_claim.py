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

    def start(self, fault, newer=False):
        self.page.add_init_script("""if (!sessionStorage.seeded) {
          sessionStorage.seeded = '1';
          const src = 'flow-next-draft-box-guest:import', dst = 'flow-next-draft-box-u7:import';
          const seed = (slot, who, v, age) => localStorage.setItem(slot, JSON.stringify({who, v, at:Date.now()-age}));
          seed(src, 'guest', 'guest text', 5000);
          if (NEWER) seed(dst, 'u7', 'newer text', 0);
          localStorage.setItem('flow-next-draft-box-guest:iw-clock-example',
            JSON.stringify({who:'guest',at:Date.now(),s:37}));
          const fail = (method, slot, silent=false) => {
            const original = Storage.prototype[method];
            Storage.prototype[method] = function(k, ...args) {
              if (k !== slot) return original.call(this, k, ...args);
              if (!silent) throw new Error('storage unavailable');
            };
          };
          window.blockDestination = () => fail('setItem', dst);
          FAULT
        }""".replace('NEWER', 'true' if newer else 'false').replace('FAULT', fault))
        self.case.open('import')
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
                p.add_init_script("""const slot = 'flow-next-draft-box-guest:import';
                  localStorage.setItem(slot,JSON.stringify({who:'guest',at:Date.now(),v:'only for seven'}));
                  const orig = Storage.prototype.setItem;
                  Storage.prototype.setItem = function(k, v) {
                    if (this===localStorage && k.startsWith('flow-next-draft-')) throw Error('full');
                    orig.call(this, k, v);
                  };""")
            p.goto('https://flow.invalid/#/import')
            field = p.locator('#impF textarea')
            expect(field).to_have_value('only for seven' if i == 2 else '')
            if i == 0:
                p.wait_for_function("""async () => {
                  const db = await new Promise((ok, fail) => {
                    const req = indexedDB.open('flow-outbox-owner',1);
                    req.onerror = fail; req.onsuccess = () => ok(req.result);
                  });
                  const req = db.transaction('legacy').objectStore('legacy').get('flow-next-draft-box-guest:import');
                  db.close();
                  return new Promise(ok=>{req.onsuccess=()=>ok(req.result && req.result.owner==='u7')});
                }""", timeout=2500)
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
        self.page.evaluate('''localStorage.setItem('flow-next-draft-box-guest:import',
           JSON.stringify({who:'guest', at:Date.now()+1, v:'later guest'}))''')
        expect(self.case.second_account().locator('#impF textarea')).to_have_value('later guest')
        self.page.reload()
        expect(self.field).to_have_value('')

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
