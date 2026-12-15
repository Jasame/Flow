#!/usr/bin/env python3
"""单词动画 (B7's SVGs, the owner 12-09 「放进内测版试」) → flow/corpus_data/word-anim.json, one file in the release.

  python3 tools/build_word_anim.py ~/Flow-media/word-anim/batch-1 ~/Flow-media/word-anim/batch-2 ~/Flow-media/word-anim/batch-3

Takes the rows of each <batch>/manifest.tsv whose status is pass (a word in two batches: the later one). Each SVG must be plain drawing and CSS keyframes: no
script, event attributes, links, external files, <image> or SMIL, so it is safe as an <img> and can be stopped by a
stylesheet. One without the reduced-motion rule gets it (the drawing as it stands is the frame that tells the word)."""
import csv, json, re, sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / 'flow' / 'corpus_data' / 'word-anim.json'
NAME = re.compile(r'[a-z][a-z-]{0,39}')
ACTIVE = re.compile(r'<script|<foreignObject|<image|<animate|<set\b|\bon[a-z]+\s*=|href|url\(|@import', re.I)
STILL = '@media (prefers-reduced-motion: reduce){*{animation:none !important}}'
# taken back after review although a manifest says pass (B7 judged them not to tell the word: word-anim/batch-1/结论.md:14;
# B2 12-15, handoff-1215/B2-pictures.md 下架清单). The card shows the word's picture instead. To bring one back, drop it here.
WITHDRAWN = {'hover', 'nod'}


def main(batches):
    words = {}
    for batch in map(lambda b: Path(b).expanduser(), batches):
        add(batch, words)
    write(words)


def add(batch, words):
    for r in csv.DictReader((batch / 'manifest.tsv').open(encoding='utf-8'), delimiter='\t'):
        if r['status'] != 'pass' or r['word'] in WITHDRAWN:
            continue
        w, svg = r['word'], (batch / r['file']).read_text(encoding='utf-8').strip()
        if not NAME.fullmatch(w) or not svg.startswith('<svg') or ACTIVE.search(svg) or svg.count('</style>') != 1:
            sys.exit(f'{w}: not a plain SVG word name / drawing')
        if 'prefers-reduced-motion' not in svg:
            svg = svg.replace('</style>', STILL + '</style>', 1)
        words[w] = svg


def write(words):
    OUT.write_text(json.dumps({'notice': 'Word animations (B7, checked against the card meaning; vocab_service.word_anim). '
                                         'Built by tools/build_word_anim.py from the batch manifest.',
                               'words': dict(sorted(words.items()))}, ensure_ascii=False, indent=0) + '\n', encoding='utf-8')
    print(len(words), 'words ->', OUT, OUT.stat().st_size, 'bytes')


if __name__ == '__main__':
    main(sys.argv[1:] or ['~/Flow-media/word-anim/batch-1', '~/Flow-media/word-anim/batch-2', '~/Flow-media/word-anim/batch-3'])
