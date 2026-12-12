"""Translation must wait for the selected sentence, including on a retry."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which('node'), 'requires Node.js')
class TranslationSourceUI(unittest.TestCase):
    def test_retry_and_late_response(self):
        src = (Path(__file__).resolve().parents[1] / 'public/src/next/24-study-output.js').read_text(encoding='utf-8')
        start = src.index('async function loadSource(')
        loader = src[start:src.index('function render()', start)]
        script = """
const assert = require('assert').strict;
const id = 'pack', variant = {variant_level: 'B1'}, esc = s => s, zhEn = (zh, en) => en, enLookup = () => null;
const calls = [], rid = () => String(calls.length);
const api = (path, body) => new Promise((resolve, reject) => calls.push({body, resolve, reject}));
const retry = {}, source = {isConnected: true, querySelector: () => retry}, button = {};
""" + loader + """
(async () => {
  let wait = loadSource(source, button, 2);
  assert.equal(button.disabled, true);
  calls[0].reject(new Error('offline'));
  await wait;
  assert.equal(button.disabled, true);
  assert.ok(source.innerHTML.includes('Retry'));
  wait = retry.onclick();
  calls[1].resolve({zh:'   '});
  await wait;
  assert.equal(button.disabled, true);
  wait = retry.onclick();
  calls[2].resolve({zh:'原句'});
  await wait;
  assert.equal(source.textContent, '原句');
  assert.equal(button.disabled, false);
  assert.ok(calls.every(c => c.body.i === 2 && c.body.variant_level === 'B1'));
  wait = loadSource(source, button, 3);
  source.isConnected = false;
  calls[3].resolve({zh:'迟到的答复'});
  await wait;
  assert.equal(button.disabled, true);
  assert.notEqual(source.textContent, '迟到的答复');
})().catch(e => {console.error(e); process.exitCode = 1;});
"""
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
