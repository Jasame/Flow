"""Phones without the top bar (handoff 5.16): the status bar strip, a micro-scroll, the status bar colour."""
import re
import unittest
from pathlib import Path

NEXT = Path(__file__).resolve().parents[1] / 'public'
SRC = NEXT / 'src' / 'next'


def css(name):
    return (SRC / name).read_text(encoding='utf-8')


class PhoneBarTests(unittest.TestCase):
    def test_the_greeting_stays_clear_of_the_status_bar_without_the_top_bar(self):
        home = css('98-home-app.css')
        block = home[home.index('@media (max-width:599px),(min-width:600px) and (max-width:959px) and (min-aspect-ratio:7/4){'):]
        block = block[:block.index('\n}\n')]
        self.assertIn('html.bar-off body::before{content:\'\';position:fixed;z-index:25;top:0;left:0;right:0;height:var(--sat);background:var(--bg);pointer-events:none}', block)
        self.assertIn('html.bar-off{scroll-padding-top:var(--sat)}', block)
        self.assertIn('html.bar-off #view>.greet-row:first-child{padding-top:', block)
        today = css('10-welcome-today.js')
        self.assertIn('view.innerHTML = `<div class="greet-row">', today)  # the greeting is the page's first thing
        # the upright tablet keeps its bar: the strip is not drawn there
        self.assertNotIn('(min-width:600px) and (max-width:959px) and (max-aspect-ratio:7/4)', block)

    def test_a_scroll_of_two_pixels_or_less_leaves_the_bar_as_it_is(self):
        shell = css('02-shell.js')
        body = shell[shell.index('let lastY = 0;'):]
        body = body[:body.index('lastY = y;')]
        self.assertIn("if (!reading || y <= 140 || y < lastY - 2) bar.classList.remove('hide');", body)
        self.assertIn("else if (y > lastY + 2) bar.classList.add('hide');", body)
        self.assertNotIn("toggle('hide'", body)

    def test_the_status_bar_colour_is_the_page_colour(self):
        html = (NEXT / 'next.html').read_text(encoding='utf-8')
        light = re.search(r'prefers-color-scheme:light\)\{:root\{--bg:(#[0-9a-f]{6})', css('80-flat.css')).group(1)
        dark = re.search(r'--bg:(#[0-9a-f]{6})', css('00-base.css')[css('00-base.css').index('prefers-color-scheme:dark'):]).group(1)
        self.assertIn(f'<meta name="theme-color" content="{light}" media="(prefers-color-scheme: light)">', html)
        self.assertIn(f'<meta name="theme-color" content="{dark}" media="(prefers-color-scheme: dark)">', html)


if __name__ == '__main__':
    unittest.main()
