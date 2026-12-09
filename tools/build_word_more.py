#!/usr/bin/env python3
"""词根 · 搭配 · 反义词 on the back of a word card (B7's word-extras, the 内测版; A0 12-09) → flow/corpus_data/word-more.tsv.

  python3 tools/build_word_more.py ~/Flow-media/word-extras-1209/extras.jsonl ~/Flow-media/word-extras-1209/extras-risky.jsonl

Only what passed B7's check: roots_check ok and split (not nosplit), colloc_check ok, antonyms_check ok. One line per
word, sorted: `word<TAB>json`, read one line at a time by vocab_service.word_more (the whole file is ~9 MB: never
loaded whole, never sent to the page)."""
import json, re, sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / 'flow' / 'corpus_data' / 'word-more.tsv'
WORD = re.compile(r'[a-z][a-z-]{0,39}')


def text(x, n=200):
    """One line of plain text, at most n characters: no tabs or line breaks reach the file."""
    return re.sub(r'\s+', ' ', str(x or '')).strip()[:n]


def entry(row):
    e = {}
    r = row.get('roots') or {}
    if row.get('roots_check') == 'ok' and r.get('split') and not r.get('nosplit'):
        parts = [[text(p.get('part'), 20), text(p.get('zh'), 40)] for p in r['split'] if isinstance(p, dict)]
        parts = [p for p in parts if p[0]]
        if parts:
            e['r'] = parts
            if text(r.get('story')):
                e['rs'] = text(r.get('story'), 120)
            cog = [[text(x.get('en'), 40), text(x.get('zh'), 30)] for x in (r.get('cognates') or []) if isinstance(x, dict)]
            if any(x[0] for x in cog):
                e['rc'] = [x for x in cog if x[0]][:4]
    if row.get('colloc_check') == 'ok' and row.get('colloc'):
        col = [[text(x.get('en'), 60), text(x.get('zh'), 40), text(x.get('ex'), 160), text(x.get('ex_zh'), 100)]
               for x in row['colloc'] if isinstance(x, dict)]
        if any(x[0] for x in col):
            e['c'] = [x for x in col if x[0]][:5]
    if row.get('antonyms_check') == 'ok' and row.get('antonyms'):
        ant = [[text(x.get('en'), 40), text(x.get('zh'), 30)] for x in row['antonyms'] if isinstance(x, dict)]
        if any(x[0] for x in ant):
            e['a'] = [x for x in ant if x[0]][:4]
    return e


def main(srcs):
    words = {}
    for src in srcs:
        for line in Path(src).expanduser().open(encoding='utf-8'):
            row = json.loads(line)
            w = str(row.get('word', '')).strip().lower()
            e = entry(row)
            if e and WORD.fullmatch(w):
                words[w] = e
    with OUT.open('w', encoding='utf-8') as f:
        for w in sorted(words):
            f.write(w + '\t' + json.dumps(words[w], ensure_ascii=False, separators=(',', ':')) + '\n')
    n = lambda k: sum(k in e for e in words.values())
    print(len(words), 'words (roots', n('r'), 'colloc', n('c'), 'antonyms', n('a'), ') ->', OUT, OUT.stat().st_size, 'bytes')


if __name__ == '__main__':
    main(sys.argv[1:] or ['~/Flow-media/word-extras-1209/extras.jsonl', '~/Flow-media/word-extras-1209/extras-risky.jsonl'])
