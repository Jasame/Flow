#!/usr/bin/env python3
"""单词总览小方块的词根 (the owner 12-09, 方案 A) → flow/corpus_data/word-tile-roots.json.

  python3 tools/build_tile_roots.py ~/Flow-media/word-extras-1209/extras.jsonl ~/Flow-media/word-extras-1209/extras-risky.jsonl

From B7's word-extras: only words whose roots passed the check (roots_check ok) and were split. Only what the list's
square shows: up to two pieces before the suffixes (per·spect, con·text), lower case, no hyphens; a word whose
piece is longer than 7 letters, or whose one piece is longer than 5, is left out (it shows its first letters)."""
import json, re, sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / 'flow' / 'corpus_data' / 'word-tile-roots.json'
WORD = re.compile(r'[a-z][a-z-]{0,39}')
PIECE = re.compile(r'[a-z]{1,7}')


def suffix(p):
    zh = p.get('zh') or ''
    return '后缀' in zh or zh.startswith('…') or str(p.get('part', '')).startswith('-')


def pieces(row):
    r = row.get('roots') or {}
    if row.get('roots_check') != 'ok' or r.get('nosplit') or not r.get('split'):
        return None
    keep = [str(p.get('part', '')).strip('-').lower() for p in r['split'] if not suffix(p)][:2]
    if not keep or not all(PIECE.fullmatch(k) for k in keep):
        return None
    if len(keep) == 1 and len(keep[0]) > 5:  # one long piece (balance in balanced): its letters instead
        return None
    return keep


def main(srcs):
    words = {}
    for src in srcs:
        for line in Path(src).expanduser().open(encoding='utf-8'):
            row = json.loads(line)
            w, k = str(row.get('word', '')).lower(), pieces(row)
            if k and WORD.fullmatch(w):
                words[w] = k
    OUT.write_text(json.dumps({'notice': 'Word roots for the word list\'s squares (B7 word-extras, roots checked; '
                                         'vocab_service.tile_roots). Built by tools/build_tile_roots.py.',
                               'words': dict(sorted(words.items()))}, ensure_ascii=False, separators=(',', ':')) + '\n',
                   encoding='utf-8')
    print(len(words), 'words ->', OUT, OUT.stat().st_size, 'bytes')


if __name__ == '__main__':
    main(sys.argv[1:] or ['~/Flow-media/word-extras-1209/extras.jsonl', '~/Flow-media/word-extras-1209/extras-risky.jsonl'])
