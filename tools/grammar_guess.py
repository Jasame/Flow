#!/usr/bin/env python3
"""Can a grammar point be passed without reading the sentence? (B4 and G1, 2026-12-15)

  python3 tools/grammar_guess.py        every point that has new questions, then the others (report only)

One word: a learner who takes the same option whenever it is there (is, that, no article) and guesses the rest. Of the
ten questions agreement-head began with, "is" alone was right in 7.5, enough to pass as 「隔天换题也对」. The best word of a
point may be right in at most 3.5 of its 10 new questions and 9 of all 20. Length: taking the longest, the shortest or a
middle option, on the new questions together, stays under chance plus 1.96 standard errors.
"""
import json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'flow/corpus_data/grammar-questions.json'
NEW_MOST, ALL_MOST = 3.5, 9


def new_questions(path=DATA):
    """{point: [(answer, options)]} of the data file"""
    out = {}
    for b in json.loads(Path(path).read_text(encoding='utf-8'))['batches']:
        for p in b['points']:
            out.setdefault(p['node'], []).extend((q['answer'], [q['answer']] + [w['text'] for w in q['wrong']]) for q in p['questions'])
    return out


def all_questions(c):
    """{point: [(answer, options)]} of every published question in a database, old and new"""
    out = {}
    for node, options, answer in c.execute("SELECT node, options, answer FROM questions WHERE status='published' AND node IS NOT NULL ORDER BY id"):
        options = json.loads(options)
        out.setdefault(node, []).append((options[answer], options))
    return out


def one_word(qs):
    """(right answers, the word) of the best single option to insist on; a question without it counts 1 in 4"""
    low = [(a.lower(), [o.lower() for o in os]) for a, os in qs]
    words = {o for _, os in low for o in os}
    return max((sum((a == w) if w in os else 1 / len(os) for a, os in low), w) for w in sorted(words))


def by_length(qs):
    """{longest, shortest, middle: share right}; options of the same length share the guess"""
    n = {'longest': 0, 'shortest': 0, 'middle': 0}
    for a, os in qs:
        ls = [len(o) for o in os]
        ways = {'longest': [x for x in ls if x == max(ls)], 'shortest': [x for x in ls if x == min(ls)],
                'middle': [x for x in ls if min(ls) < x < max(ls)] or ls}
        for k, pool in ways.items():
            n[k] += (len(a) in pool) / len(pool)
    return {k: v / len(qs) for k, v in n.items()}


def limit(n):
    return 0.25 + 1.96 * (0.25 * 0.75 / n) ** 0.5


def main():
    sys.path.insert(0, str(ROOT / 'flow'))
    with tempfile.TemporaryDirectory() as d:
        import app
        app.DB = Path(d) / 'empty.db'
        app.init()
        c = app.db()
        every, new = all_questions(c), new_questions()
        c.close()
    over = False
    for node in sorted(every, key=lambda n: (n not in new, n)):
        k, w = one_word(every[node])
        if node in new:
            nk, nw = one_word(new[node])
            bad = nk > NEW_MOST or k > ALL_MOST
            over = over or bad
            print(f'{node:26} new {len(new[node])}: {nk:g} ({nw})   all {len(every[node])}: {k:g} ({w}){"   OVER" if bad else ""}')
        else:
            print(f'{node:26} all {len(every[node])}: {k:g} ({w})   no new questions yet')
    qs = [q for v in new.values() for q in v]
    got = by_length(qs)
    over = over or max(got.values()) > limit(len(qs))
    print(f'{len(qs)} new questions by length: ' + ', '.join(f'{k} {v:.1%}' for k, v in got.items()) + f'; at most {limit(len(qs)):.1%}')
    return 1 if over else 0


if __name__ == '__main__':
    sys.exit(main())
