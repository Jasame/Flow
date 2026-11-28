#!/usr/bin/env python3
"""Built-in four-choice questions that give the answer away without reading (PRODUCT-CHANGES 9, 2026-11-27).

Usage: python3 tools/question_check.py            report every built-in material's tells
       python3 tools/question_check.py --summary  only the counts
       python3 tools/question_check.py --fix      also move the options of v5 sets whose answers sit in one place

Two tells (flow/question_quality.py): within a material's questions, the right answers mostly in one position (three of
four the same letter, or more than half in a set of six or more), and a right option at least 1.5 times as long as
the longest other one. --fix reorders options only, in the v5 files (corpus_data/v5), the fewest questions possible, the
same way on every run; the words stay as they are, and content_v50.sync brings the new order to a running site. A length
tell needs new words, so it is listed for a person. The older corpus (content_v0x, graded-packs.json,
revised-packs.json) is reported, not changed: it is written once into the database and never synced.
Exit code 1 when a set still has a position tell.
"""
import json, random, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / 'flow'
sys.path.insert(0, str(FLOW))
import question_quality as QQ  # noqa: E402

V5 = FLOW / 'corpus_data' / 'v5'
NAME = re.compile(r'(campus|travel|life|work|culture|science)\.(A1|A2|B1|B2|C1)(?:\.\d+)?\.json')


def enc(s):
    return json.dumps(s, ensure_ascii=False)


def rewrite(text, pid, old, new):
    """The file's text with material pid's questions changed from old to new, where only options (and answers) moved.
    Only those strings change, so the file keeps its own layout. None when the text cannot be matched exactly."""
    at = text.find('"id": ' + enc(pid))
    if at < 0:
        return None
    out, cur = [], at  # (start, end, replacement)
    for a, b in zip(old, new):
        p = text.find(enc(a['prompt']), cur)
        if p < 0:
            return None
        cur = p
        spans = []
        for o in a['options']:
            i = text.find(enc(o), cur)
            if i < 0:
                return None
            spans.append((i, i + len(enc(o)))); cur = i + len(enc(o))
        m = re.compile(r'"answer":\s*(\d+)').search(text, cur)
        if not m or int(m.group(1)) != a['answer']:
            return None
        if a['options'] != b['options']:
            out += [(s, e, enc(o)) for (s, e), o in zip(spans, b['options'])]
            out.append((m.start(1), m.end(1), str(b['answer'])))
        cur = m.end()
    for s, e, r in sorted(out, reverse=True):
        text = text[:s] + r + text[e:]
    return text


def materials():
    """[(where, pack)]: each v5 file's materials by file name, then the older built-in corpus."""
    from content_v50 import previous_materials, SUPERSEDED
    out = [(f.name, p) for f in sorted(V5.glob('*.json')) if NAME.fullmatch(f.name) for p in json.loads(f.read_text(encoding='utf-8'))]
    out += [('older', p) for p in previous_materials() if p['id'] not in SUPERSEDED]
    return out


def fix(path):
    """Reorder the options of each set in one v5 file that has a position tell; returns the ids changed."""
    text = path.read_text(encoding='utf-8')
    packs, done = json.loads(text), []
    for p in packs:
        qs = p.get('questions') or []
        if not QQ.position_tell(qs) or any('why' in q for q in qs):
            continue
        new = QQ.balance(qs, random.Random(p['id']), keep=True)
        t = rewrite(text, p['id'], qs, new)
        if t is None:
            print(f'  ✗ {p["id"]}: 没能在文件里找到原样的选项，请手工处理')
            continue
        want = json.loads(text)
        next(x for x in want if x['id'] == p['id'])['questions'] = new
        if json.loads(t) != want:
            print(f'  ✗ {p["id"]}: 改完和预期不一致，没有写入')
            continue
        text = t; done.append(p['id'])
    if done:
        path.write_text(text, encoding='utf-8')
    return done


def main(args):
    if '--fix' in args:
        for f in sorted(V5.glob('*.json')):
            if NAME.fullmatch(f.name):
                for pid in fix(f):
                    print(f'  已重排选项：{f.name} {pid}')
    place = longer = questions = 0
    lines = []
    for where, p in materials():
        qs = p.get('questions') or []
        questions += len(qs)
        fl = QQ.flags(qs)
        place += sum(x.startswith('答案位置') for x in fl)
        longer += sum(not x.startswith('答案位置') for x in fl)
        if fl:
            answers = ''.join(QQ.LETTERS[q['answer']] for q in qs if 0 <= q.get('answer', -1) < 4)
            lines.append(f'{where}  {p["id"]}  答案 {answers}：' + '；'.join(fl))
    if '--summary' not in args:
        print('\n'.join(lines))
    print(f'\n共 {questions} 道题 · 答案位置太集中 {place} 组（v5 的用 --fix 重排） · 正确项明显更长 {longer} 道（要人改选项的字）')
    return 1 if place else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
