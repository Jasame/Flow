"""python3 tools/test_draft_storage.py — full pages, synthetic users, intercepted requests only."""
import unittest
from playwright.sync_api import expect, sync_playwright
from quiet import silent
import test_journey_import as fixture

OLD = 'A message for the reading group. ' * 10
NEW = 'A new message with a different ending. ' * 10
FAULTS = """() => {
  for (const name of ['setItem','removeItem']) {
    const original=Storage.prototype[name];
    Storage.prototype[name]=function(k,...rest){
      if(k.startsWith('flow-next-draft-box-') && window.fault){
        if(fault==='ignore')return;
        throw new DOMException('Synthetic failure',fault);
      }
      return original.call(this,k,...rest);
    };
  }
}"""


class DraftStorage(unittest.TestCase):
    setUp = fixture.Journey.setUp
    respond = fixture.Journey.respond
    open = fixture.Journey.open
    draft = fixture.Journey.draft

    def editor(self, writing=False, english=False):
        p = self.page
        if english:
            p.route('https://flow.invalid/', lambda r: r.fulfill(
                content_type='text/html', body=fixture.HTML.replace('__ENGLISH_UI__', 'on')))
            p.add_init_script("""localStorage.setItem('flow-lang', '"en"')""")
        p.add_init_script('(' + FAULTS + ')()')
        self.open('write/free' if writing else 'import')
        self.key = 'flow-next-draft-box-u7:' + ('write-free' if writing else 'import')
        self.field = p.locator('#wrIn' if writing else '#impF textarea')
        self.go = p.locator('#wrGo' if writing else '#impF [type=submit]')
        self.warning = p.locator('.draft-warning')
        self.note = p.locator('.draft-note')
        self.field.wait_for()

    def block(self, fault=None):
        self.page.evaluate('e=>window.fault=e', fault)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        self.assertEqual(len(self.pending), 0)

    def failure(self, writing, english, error):
        self.editor(writing, english)
        self.field.fill(OLD)
        self.page.reload()
        self.block(error)
        expect(self.field).to_have_value(OLD)
        expect(self.warning).to_have_count(0)
        self.field.fill(NEW)
        expect(self.warning).to_contain_text('not saved locally' if english else '未存到本机')
        expect(self.note).not_to_contain_text('Draft restored' if english else '已恢复')
        self.warning.evaluate("""n=>{window.original=n;window.redraws=0;
          new MutationObserver(()=>redraws++).observe(n,{subtree:true,childList:true,characterData:true})}""")
        self.field.press_sequentially('abc')
        expect(self.field).to_have_value(NEW+'abc')
        self.assertEqual(self.draft(), OLD)
        self.assertTrue(self.warning.evaluate('n=>n===original && !redraws'))
        self.assertTrue(self.go.is_enabled())
        self.warning.locator('button').click()
        expect(self.warning).to_have_count(1)
        self.block()
        self.warning.locator('button').click()
        expect(self.warning).to_have_count(0)
        self.page.reload()
        expect(self.field).to_have_value(NEW+'abc')

    def test_import_quota(self):
        self.failure(False, False, 'QuotaExceededError')

    def test_free_write_denied(self):
        self.failure(True, True, 'SecurityError')

    def test_clear_and_undo(self):
        self.editor()
        self.field.fill(OLD)
        self.page.reload()
        self.block('SecurityError')
        self.note.locator('button').click()
        expect(self.warning).to_contain_text('未删除')
        expect(self.note).not_to_contain_text('已清空')
        self.assertEqual(self.draft(), OLD)
        self.block()
        self.warning.locator('button').click()
        self.assertIsNone(self.draft())
        self.block('ignore')
        self.note.locator('button').click()
        expect(self.field).to_have_value(OLD)
        expect(self.note).not_to_contain_text('已恢复')
        expect(self.warning).to_contain_text('未存到本机')
        self.block()
        self.field.fill(NEW)
        expect(self.warning).to_have_count(0)
        self.assertEqual(self.draft(), NEW)

    def test_ime(self):
        self.editor()
        self.field.fill(OLD)
        self.field.press('End')
        cdp = self.context.new_cdp_session(self.page)
        cdp.send('Input.imeSetComposition', dict(text='zhong', selectionStart=5, selectionEnd=5))
        self.assertIn('zhong', self.field.input_value())
        self.assertEqual(self.draft(), OLD)
        self.block('QuotaExceededError')
        cdp.send('Input.insertText', dict(text='中文'))
        expect(self.warning).to_contain_text('未存到本机')
        self.assertEqual(self.draft(), OLD)
        self.block()
        self.warning.locator('button').click()
        self.assertEqual(self.draft(), self.field.input_value())
        self.assertIn('中文', self.draft())

    def test_newer_copy_and_owner(self):
        self.editor(True)
        self.field.fill(OLD)
        self.block('SecurityError')
        self.field.fill(NEW)
        self.block()
        self.page.evaluate("k=>localStorage.setItem(k,JSON.stringify({who:'u7',v:'another tab',at:Date.now()}))", self.key)
        self.warning.locator('button').click()
        self.assertEqual(self.draft(), 'another tab')
        self.page.evaluate('changeOwner()')
        self.warning.locator('button').click()
        self.field.fill('old field')
        self.key = 'flow-next-draft-box-u8:write-free'
        self.assertIsNone(self.draft())

    def unread(self):
        self.editor()
        self.field.fill(OLD)
        self.page.add_init_script("""const get = Storage.prototype.getItem;
          window.unread = true;
          Storage.prototype.getItem = function(k) {
            if (window.unread && k === 'flow-next-draft-box-u7:import') throw Error('denied');
            return get.call(this,k);
          }""")
        self.page.reload()
        expect(self.warning).to_contain_text('无法读取')
        expect(self.field).to_have_value('')

    def test_retry_unread(self):
        self.unread()
        self.page.evaluate('window.unread=false')
        self.warning.locator('button').click()
        expect(self.field).to_have_value(OLD)
        expect(self.warning).to_have_count(0)

    def test_unread_not_overwritten(self):
        self.unread()
        self.field.fill(NEW)
        self.page.evaluate('window.unread=false')
        self.warning.locator('button').click()
        self.assertEqual(self.draft(), OLD)
        expect(self.field).to_have_value(NEW)
        expect(self.warning).to_contain_text('未覆盖')

    def test_old_tab_cannot_clear(self):
        self.editor()
        self.field.fill(OLD)
        self.page.reload()
        expect(self.field).to_have_value(OLD)
        other = self.context.new_page()
        other.goto(self.page.url)
        other.fill('#impF textarea', NEW)
        self.note.locator('button').click()
        self.assertEqual(self.draft(), NEW)
        expect(self.warning).to_contain_text('未覆盖')
        self.warning.locator('button').click()
        self.assertEqual(self.draft(), NEW)

    def test_old_undo_after_switch(self):
        self.editor()
        self.field.fill(OLD)
        self.page.reload()
        self.note.locator('button').click()
        self.page.evaluate('changeOwner()')
        self.note.locator('button').click()
        expect(self.field).to_have_value('')
        self.key = 'flow-next-draft-box-u8:import'
        self.assertIsNone(self.draft())

    def test_failed_import_landscape_keyboard(self):
        p = self.page
        p.add_init_script("""const vv = new EventTarget();
          Object.defineProperty(window, 'visualViewport', {value: vv});
          Object.assign(vv,{height:390, offsetTop:0, scale:1});
          Object.defineProperty(vv,'pageTop',{get:()=>scrollY + vv.offsetTop});""")
        p.set_viewport_size(dict(width=740, height=390))
        self.editor(english=True)
        self.field.focus()
        p.evaluate("Object.assign(visualViewport,{height:218,offsetTop:20}).dispatchEvent(new Event('resize'))")
        self.block('QuotaExceededError')
        self.field.fill(NEW)
        p.wait_for_timeout(500)
        expect(self.warning).to_be_visible()
        self.assertTrue(self.go.evaluate("""el=>{
          const r=el.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;
          return r.bottom<=238 && y>=20 && el.contains(document.elementFromPoint(x,y));
        }"""), self.go.bounding_box())

    def test_blocked_verification(self):
        self.editor(True)
        self.page.evaluate("""() => {
          const get = Storage.prototype.getItem;
          let reads = 0;
          Storage.prototype.getItem = function(k) {
            if (k.endsWith(':write-free') && ++reads === 2) throw Error('readback failed');
            return get.call(this,k);
          };
        }""")
        self.field.fill(NEW)
        expect(self.warning).to_be_visible()
        self.assertEqual(self.draft(), NEW)
        self.warning.locator('button').click()
        expect(self.warning).to_have_count(0)
        self.field.fill(OLD)
        self.assertEqual(self.draft(), OLD)

    def test_reuse_after_submit(self):
        self.editor(True)
        self.page.route('**/api/next/writing', lambda r: r.fulfill(json={'result': {'comment': 'fixture'}}))
        self.field.fill(OLD)
        self.go.click()
        expect(self.page.locator('#wrOut .result')).to_be_visible()
        self.assertIsNone(self.draft())
        self.field.fill(NEW)
        self.assertEqual(self.draft(), NEW)
        expect(self.warning).to_have_count(0)

    def test_pending_import(self):
        self.editor()
        self.field.fill(OLD)
        with self.page.expect_request('**/api/next/import'):
            self.go.click()
        self.block('SecurityError')
        self.field.fill(NEW)
        self.pending.pop().fulfill(json=fixture.ANSWER)
        expect(self.go).to_be_enabled()
        expect(self.field).to_have_value(NEW)
        expect(self.warning).to_be_visible()
        expect(self.page.locator('#impF [role=alert]')).to_contain_text('后续修改')
        self.block()
        self.warning.locator('button').click()
        self.assertEqual(self.draft(), NEW)


if __name__ == '__main__':
    with sync_playwright() as pw:
        silent(pw)
        DraftStorage.browser = pw.chromium.launch(channel='chrome', args=['--disable-background-networking'])
        unittest.main()
