"""Every CSS variable the front end reads is set somewhere.

var(--x) with no fallback, where --x is defined nowhere, is empty: a background that should be a white block turns
transparent (12-08: 查词's suggestion list used --card, which the front end never had, and the words under it showed
through, light and dark). A variable is defined by a rule (--x: …) in a stylesheet or a style string, or set from the
scripts with setProperty('--x', …). One read with a fallback, var(--x, …), is fine on its own."""
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'
NAME = r'--[A-Za-z0-9_-]+'


def scan(files):
    defined, bare = set(), {}
    for p in files:
        text = p.read_text(encoding='utf-8')
        defined |= set(re.findall(r'(' + NAME + r')\s*:', text))
        defined |= set(re.findall(r"setProperty\(\s*['\"](" + NAME + r")['\"]", text))
        for m in re.finditer(r'var\(\s*(' + NAME + r')\s*\)', text):
            bare.setdefault(m.group(1), set()).add(p.name)
    return {k: sorted(v) for k, v in bare.items() if k not in defined}


class CssVarTests(unittest.TestCase):
    def test_every_variable_read_without_a_fallback_is_defined(self):
        files = sorted(SRC.glob('*.css')) + sorted(SRC.glob('*.js'))
        self.assertGreater(len(files), 50)
        missing = scan(files)
        self.assertEqual(missing, {}, '这些 CSS 变量没有定义，又没给默认值（var(--x, 默认值)），读出来是空的：' + repr(missing))

    def test_the_scan_catches_a_missing_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / 'a.css', Path(d) / 'b.js'
            a.write_text(':root{--paper:#fff}.x{background:var(--card)}.y{color:var(--paper)}.z{margin:var(--gap,4px)}', encoding='utf-8')
            b.write_text("root.style.setProperty('--kb', '0px'); el.style.cssText = 'padding:var(--kb)';", encoding='utf-8')
            self.assertEqual(scan([a, b]), {'--card': ['a.css']})


if __name__ == '__main__':
    unittest.main()
