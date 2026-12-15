"""Exercise the real submit handlers with a deferred local reply and the shared draft store."""
from pathlib import Path
import shutil
import subprocess
import unittest

SRC = Path(__file__).resolve().parents[1] / 'public/src/next'


@unittest.skipUnless(shutil.which('node'), 'requires Node.js')
class OutputDraftGuard(unittest.TestCase):
    def test_only_the_submitted_revision_can_be_removed(self):
        drafts = (SRC / '08-drafts.js').read_text()
        output = (SRC / '24-study-output.js').read_text()
        script = (drafts[:drafts.index('  function draftClearAll')]
                  + drafts[drafts.index('  const pendingTransfers'):drafts.index('  // Freeze only this document')]
                  + (SRC / '49-write.js').read_text()
                  + output[:output.index('    function essayMode')])
        script += r"""
        const assert = require('node:assert/strict');
        const noop = () => {}, esc = String, zhEn = String, rid = String, sameRid = String, recBtn = noop,
          aiMark = noop, aiScoreNote = noop, historyFold = noop, iwEntry = noop, redoOffer = noop,
          fixesHTML = noop, bringIntoView = noop, markStep = noop, showFinish = noop;
        const S = {user:{}}, m = {}, id = 'pack', versionKey = () => id, st = {},
          lines = () => ['First sentence.', 'Second sentence.'];
        const store = new Map(), save = (k,v) => store.set(k,v), load = k => store.get(k) ?? null,
          localKey = String, localStorage = {getItem: k => JSON.stringify(store.get(k)) ?? null,
            removeItem: k => store.delete(k)},
          CSS = {escape:String}, document = {querySelectorAll: () => []}, snapOwner = () => owner;
        const MIC = {toggle: (b,n,done) => done({}), payload: async () => 'mock'};
        let owner, reply, request;
        const api = (path,body) => { request = body; return reply; };
        const toast = msg => { if (msg !== 'retry') throw Error(msg); };
        function node() {
          const children = new Map();
          return {isConnected:true, value:'', dataset:{}, classList:{toggle:noop},
            addEventListener:noop, insertAdjacentHTML:noop, querySelectorAll:() => [],
            querySelector(s) {
              if (!children.has(s)) children.set(s,node());
              return children.get(s);
            },
            set innerHTML(html) {
              for (const n of children.values()) n.isConnected = false;
              children.clear(); this.html = html;
              for (const [,name,k] of html.matchAll(/id="(\w+)" data-draft="([^"]+)"/g))
                this.querySelector('#'+name).dataset.draft = k;
            }};
        }
        let pane, view;
        async function check(mode, change) {
          owner = 'alice'; store.clear(); request = null;
          pane = view = node();
          save('flow-next-trans-dir','en2zh');
          if (mode === 'retell') retellMode();
          else if (mode === 'translate') translateMode();
          else await writeView(mode);
          const [field,go,out] = mode === 'retell' ? ['#rtText','#rtGo','#rtOut'] :
            mode === 'translate' ? ['#trIn','#trGo','#trOut'] : ['#wrIn','#wrGo','#wrOut'];
          const input = view.querySelector(field), button = view.querySelector(go), box = view.querySelector(out);
          assert.ok(input.dataset.draft);
          const slot = draftSlot(input.dataset.draft), text = 'I am writing about what I have learned in this lesson.';
          const type = (v,at) => { input.value = v; save(slot,{who:owner,v,at}); };
          type(text,1);
          if (change === 'audio') pane.querySelector('#rtMic').onclick();
          let finish, fail;
          reply = new Promise((resolve,reject) => {finish = resolve; fail = reject;});
          const pending = button.onclick({currentTarget:button});
          await Promise.resolve();
          assert.ok(request);
          if (change === 'edit') type(text+' ',2);
          if (change === 'tab') save(slot,{who:owner,v:text,at:2});
          if (change === 'account') { owner = 'bob'; type(text,2); }
          if (change === 'leave') { view.innerHTML = ''; save(slot,{who:owner,v:'new page',at:2}); }
          if (change === 'next') { view.querySelector('#wrNext').onclick(); type(text,2); }
          if (change === 'sentence') { pane.querySelector('#trNext').onclick(); pane.querySelector('#trNext').onclick(); save(slot,{who:owner,v:'later',at:2}); }
          const expected = change === 'success' ? null : load(slot);
          if (change === 'fail') fail(Error('retry'));
          else finish({result:{comment:'ok',points:[],used:[],fixes:[],score:1}});
          await pending;
          assert.deepEqual(load(slot),expected,mode+' '+change);
          if (change === 'account' || change === 'next') assert.ok(!box.html);
          if (box.isConnected) assert.equal(button.disabled,false);
          if (change === 'success' || change === 'audio') assert.ok(box.html);
        }
        (async () => {
          for (const mode of ['free','email','cet','zh2en','translate','retell'])
            for (const change of ['success','edit','tab','account','leave','fail']) await check(mode,change);
          await check('zh2en','next'); await check('translate','sentence'); await check('retell','audio');
        })().catch(e => {console.error(e); process.exitCode = 1;});
        """
        result = subprocess.run(['node'], input=script, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
