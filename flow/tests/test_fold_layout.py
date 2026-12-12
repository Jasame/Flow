"""Foldable screens can change width without remounting the current page."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next'


class FoldLayoutTests(unittest.TestCase):
    def test_today_caption_cannot_resize_review_word(self):
        css = (SRC / '97-today-one.css').read_text(encoding='utf-8')
        # Review adds one-line while measuring the headword. A bare rule made it 14.5px.
        self.assertNotRegex(css, r'(?:^|[{},])\s*\.one-line\s*\{')
        self.assertIn('.one-foot .one-line', css)

    def test_short_cards_keep_their_actions_reachable(self):
        css = (SRC / '97-today-views.css').read_text(encoding='utf-8')
        # Even the week card's action can fall below the 136px height on a sideways phone.
        for selector in ('.tv-dc:not(.tv-plan)', '.tv-plan .tv-items', '.tv-plan .tv-summary'):
            self.assertRegex(css, re.escape(selector) + r'\s*\{[^}]*overflow(?:-y)?:auto', selector)

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_expanding_in_place_restores_neighbours(self):
        source = (SRC / '13-today-views.js').read_text(encoding='utf-8')
        mount = re.search(r'  function mountDeck\(start\).*?\n  }', source, re.S).group()
        js = """
const cards = Array.from({length: 3}, () => ({offsetWidth: 340, style: {}}));
const dk = {children: cards, isConnected: true, clientWidth: 390, style: {setProperty(){}},
            getBoundingClientRect: () => ({top: 95}), addEventListener(){}};
let resize, innerWidth = 390, innerHeight = 844, scrollY = 0;
const window = {}, document = {getElementById: id => id === 'tvDeck' ? dk : null,
                               querySelector: () => null, querySelectorAll: () => []};
const matchMedia = () => ({matches: false}), getComputedStyle = () => ({columnGap: 10, paddingLeft: 25});
function addEventListener(type, callback) { if (type === 'resize') resize = callback; }
mountDeck(0);
const dim = Number(cards[1].style.opacity);
dk.clientWidth = innerWidth = 1180;
resize();
console.log(JSON.stringify([dim, cards.map(c => [c.style.opacity, c.style.transform])]));
"""
        result = subprocess.check_output(['node', '-e', mount + js], text=True)
        opacity, styles = json.loads(result)
        self.assertGreater(opacity, 0)
        self.assertLess(opacity, 1)
        self.assertEqual(styles, [['', '']] * 3)
