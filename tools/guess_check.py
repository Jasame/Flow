#!/usr/bin/env python3
"""四种猜题者 (G1 12-15, G1-review.md 第三节): can a built-in reading question be answered without reading?

Four guessers who only know test tricks answer every question: the longest option, the shortest option, one of middle
length (neither longest nor shortest, at random), and the option sharing the most words with the text. The first three
pass when they hit no more than chance (1/k a question) plus 1.96 standard errors; word overlap is reported only, since
a right answer often restates the text. A guesser facing several equal options picks one at random, so a tie counts as a
share of a hit. --rewritten checks each question type too: a whole batch can be even while its main-idea questions are not. A type with
fewer than 20 rewritten questions is reported only (G1).

  python3 tools/guess_check.py                  the whole bank, by group
  python3 tools/guess_check.py --rewritten      only the questions with a rev above 1 (a batch)
"""
import argparse, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'flow'))
WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
MIN_TYPE = 20  # a question type is held to the limit from this many rewritten questions on


def share(scores, answer):
    """the chance that a guesser taking the highest score (ties at random) takes the answer"""
    top = max(scores)
    return 1 / scores.count(top) if scores[answer] == top else 0.0


def middle(lens, answer):
    """the chance of a guesser taking any option that is neither longest nor shortest (any option when none is)"""
    mid = [i for i, n in enumerate(lens) if min(lens) < n < max(lens)] or list(range(len(lens)))
    return 1 / len(mid) if answer in mid else 0.0


def hits(q, body):
    o, a, text = q['options'], q['answer'], set(WORD.findall(body.lower()))
    overlap = [len(w & text) / max(1, len(w)) for w in (set(WORD.findall(x.lower())) for x in o)]
    return {'longest': share([len(x) for x in o], a), 'shortest': share([-len(x) for x in o], a),
            'middle': middle([len(x) for x in o], a), 'overlap': share(overlap, a)}


def bank():
    """(pack id, question number, question, body) of every built-in reading question with options"""
    import content_v50
    for p in content_v50.all_materials():
        for k, q in enumerate(p.get('questions') or []):
            if isinstance(q, dict) and type(q.get('answer')) is int and len(q.get('options') or []) >= 3:
                yield p['id'], k, q, p['body']


def report(rows):
    """{guesser: (hit rate, limit)}; the limit is chance + 1.96 standard errors over these questions"""
    n = len(rows)
    p = [1 / len(q['options']) for _, _, q, _ in rows]
    limit = sum(p) / n + 1.96 * sum(x * (1 - x) for x in p) ** 0.5 / n
    got = [hits(q, body) for _, _, q, body in rows]
    return {g: (sum(h[g] for h in got) / n, limit) for g in ('longest', 'shortest', 'middle', 'overlap')}


def by_type(rows):
    """{question type: its rows}"""
    kinds = sorted({r[2].get('type') or '?' for r in rows})
    return {t: [r for r in rows if (r[2].get('type') or '?') == t] for t in kinds}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rewritten', action='store_true')
    rows = [r for r in bank() if not ap.parse_args().rewritten or r[2].get('rev', 1) > 1]
    if not rows:
        sys.exit('no such question')
    bad = False
    rewritten = all(r[2].get('rev', 1) > 1 for r in rows)
    parts = [('all', rows), ('v5', [r for r in rows if r[0].startswith('v5-')]), ('earlier', [r for r in rows if not r[0].startswith('v5-')])]
    if rewritten:
        parts += by_type(rows).items()
    for name, part in parts:
        if not part:
            continue
        print(f'{name}: {len(part)} questions')
        for g, (rate, limit) in report(part).items():
            ok = g == 'overlap' or rate <= limit
            bad |= (name == 'all' or rewritten and len(part) >= MIN_TYPE) and not ok
            print(f'  {g:<9}{rate:6.1%}' + ('  (reported only)' if g == 'overlap' else f'  limit {limit:.1%}  {"ok" if ok else "OVER"}'))
    sys.exit(bad)


if __name__ == '__main__':
    main()
