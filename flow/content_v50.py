"""Flow Corpus v5: the production corpus (see corpus_data/v5/SPEC.md).

Every file corpus_data/v5/<theme>.<CEFR>.json is a list of complete materials. They are
appended after the earlier corpus so existing ids, attempts and work keep their meaning.
C1 materials are stored with level 'B2' for the classic site and carry the real level in 'cefr'; so are the A1 starter
dialogues (起步, PRODUCT-CHANGES 3), with level 'A2', and a "zh" line for every sentence.
"""
import json
import re
from pathlib import Path

from content_v30 import all_materials as previous_materials, SUPERSEDED  # noqa: F401 (re-exported)

V5_DIR = Path(__file__).resolve().parent / 'corpus_data' / 'v5'
_NAME = re.compile(r'(campus|travel|life|work|culture|science)\.(A1|A2|B1|B2|C1)(?:\.\d+)?\.json')  # e.g. work.B2.json, work.B2.2.json


def v5_materials():
    out = []
    for f in sorted(V5_DIR.glob('*.json')):
        if not _NAME.fullmatch(f.name):
            continue  # EXAMPLE and work-in-progress files are not published
        for p in json.loads(f.read_text(encoding='utf-8')):
            p.setdefault('family', p['id'])
            p.setdefault('grading_basis', {'method': 'authored-v5', 'rationale': 'Flow 编辑部按 CEFR ' + p.get('cefr', p['level']) + ' 原创与校验', 'certified': False})
            out.append(p)
    return out


V5_IDS = {p['id'] for p in v5_materials()}


def all_materials():
    return previous_materials() + v5_materials()


# Question types (SPEC v5.1): 主旨 the gist, 推断 what the text implies, 词义 a word or phrase in context, 细节 a stated fact.
QUESTION_TYPES = {'main': '主旨', 'inference': '推断', 'vocab': '词义', 'detail': '细节'}
_QKEYS = ('prompt', 'options', 'answer', 'evidence')


def reordered(a, b):
    """True when question b is question a with its options in another order and the same option still right
    (tools/question_check.py --fix, PRODUCT-CHANGES 9: the right answers of a set no longer all in one place)."""
    oa, ob = a.get('options'), b.get('options')
    if not (isinstance(oa, list) and isinstance(ob, list) and type(a.get('answer')) is int and type(b.get('answer')) is int
            and 0 <= a['answer'] < len(oa) and 0 <= b['answer'] < len(ob)):
        return False
    return a.get('prompt') == b.get('prompt') and a.get('evidence') == b.get('evidence') \
        and sorted(map(str, oa)) == sorted(map(str, ob)) and oa[a['answer']] == ob[b['answer']]


def same_text(a, b):
    """True when two bodies are one text, perhaps with paragraph breaks added or moved (自然分段, 2026-11-28: a blank line
    in place of the space between two sentences): the same sentences, so recorded narration, dictation_index, sentence
    translations and question evidence still line up."""
    if a == b:
        return True
    nx = __import__('next_service')
    return isinstance(a, str) and isinstance(b, str) and a.replace('\n\n', ' ') == b.replace('\n\n', ' ') \
        and nx.sentences(a) == nx.sentences(b)


def paragraphs_only(old, new):
    """True when new is old with only its text's paragraph breaks changed (the earlier corpus: no other edit applies)."""
    return old.get('body') != new.get('body') and same_text(old.get('body'), new.get('body')) \
        and {**old, 'body': new.get('body')} == new


def additive(old, new):
    """True when new only adds to old: the same text (its paragraph breaks may change, same_text), title and source, and
    old's questions kept, in order, as the first ones (a type label may be added to them, and their options put in
    another order with the same one right).
    Learners' answers are stored by question number, so earlier questions must never move or change their words;
    everything else (guide, tags, purposes, more questions) may grow."""
    if any(old.get(k) != new.get(k) for k in ('title', 'source', 'level', 'cefr')) \
            or not same_text(old.get('body'), new.get('body')):
        return False
    oq, nq = old.get('questions') or [], new.get('questions') or []
    return len(nq) >= len(oq) and all({k: a.get(k) for k in _QKEYS} == {k: b.get(k) for k in _QKEYS} or reordered(a, b) for a, b in zip(oq, nq))


def _moves(a, b):
    """Where each of question a's options went in b (reordered: the same options): old position -> new position."""
    left, out = list(range(len(b['options']))), []
    for o in a['options']:
        j = next((j for j in left if str(b['options'][j]) == str(o)), None)  # as reordered() compares them
        if j is None:
            return None  # not the same options after all: no answer is moved
        left.remove(j); out.append(j)
    return out


def remap_answers(c, pid, old, new):
    """Learners' answers to old's questions that new put in another order (0033, the owner 2026-12-01: 「同时把学员的旧作答
    按新顺序换算过去」), so a past answer still names the option it named: 理解题 (learning_events next-check, its
    choice) and the older 训练's 阅读判题 (lab_work: answer, the choices, and details.results' answer and selected).
    错题本's cards keep their own copy of the options with the answer, so they stay right as they are. Returns the
    rows changed. Run by sync() in the same write as the new content, so once."""
    oq, nq = old.get('questions') or [], new.get('questions') or []
    moves = {i: _moves(a, b) for i, (a, b) in enumerate(zip(oq, nq)) if a.get('options') != b.get('options') and reordered(a, b)}
    moves = {i: m for i, m in moves.items() if m and len(set(m)) == len(m)}
    if not moves:
        return 0
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('learning_events','lab_work')")}
    at = lambda m, x: m[x] if type(x) is int and 0 <= x < len(m) else x
    n = 0
    if 'learning_events' in have:
        for i, m in moves.items():
            for r in c.execute("SELECT id, details FROM learning_events WHERE kind='next-check' AND source=?", (f'next:{pid}:q{i}',)).fetchall():
                try:
                    d = json.loads(r[1] or '{}')
                except ValueError:
                    continue
                if isinstance(d, dict) and type(d.get('choice')) is int:
                    d['choice'] = at(m, d['choice'])
                    c.execute('UPDATE learning_events SET details=? WHERE id=?', (json.dumps(d, ensure_ascii=False), r[0])); n += 1
    if 'lab_work' in have:
        for r in c.execute('SELECT id, answer, details FROM lab_work WHERE pack=?', (pid,)).fetchall():
            try:
                d, ans = json.loads(r[2] or '{}'), json.loads(r[1] or 'null')
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get('kind') != 'comprehension':
                continue
            res = d.get('results') if isinstance(d.get('results'), list) else []
            for i, m in moves.items():
                if isinstance(ans, list) and i < len(ans):
                    ans[i] = at(m, ans[i])
                if i < len(res) and isinstance(res[i], dict):
                    for k in ('answer', 'selected'):
                        res[i][k] = at(m, res[i].get(k))
            c.execute('UPDATE lab_work SET answer=?, details=? WHERE id=?', (json.dumps(ans), json.dumps(d, ensure_ascii=False), r[0])); n += 1
    return n


NOTE_ADDED, NOTE_PARAGRAPHS = '（内容只做了增补，沿用上次的审核状态）', '（正文只加了分段，沿用上次的审核状态）'


def sync(c):
    """Bring additive edits of published v5 materials into the database (r27 content line), and the paragraph breaks
    added to the earlier corpus (paragraphs_only; 自然分段, 2026-11-28).

    lab_packs is written once per material (INSERT OR IGNORE), so a third and fourth question, question types or the
    purposes tags added to a file would otherwise never reach a running site. Only additive edits are applied (see
    additive()); any other change to a published material needs a new id. A material's review state is bound to its
    content hash (quality_service), so the latest review is carried over to the new content: an operator's decision
    (for example a disabled material) still holds. Returns the ids updated."""
    import hashlib
    def digest(p):
        return hashlib.sha256(json.dumps(p, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    has_reviews = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='material_reviews'").fetchone()
    done = []
    v5 = {p['id'] for p in v5_materials()}
    for p in all_materials():
        row = c.execute('SELECT content FROM lab_packs WHERE id=? AND owner IS NULL', (p['id'],)).fetchone()
        if not row:
            continue
        text = json.dumps(p, ensure_ascii=False)
        if row['content'] == text:
            continue
        old = json.loads(row['content'])
        if old == p or not (additive(old, p) if p['id'] in v5 else paragraphs_only(old, p)):
            continue
        # only from the content just read: two processes starting at once (the site and a daily job) must not both move
        # the learners' answers, which would move them twice (review 12-01)
        if c.execute('UPDATE lab_packs SET content=? WHERE id=? AND owner IS NULL AND content=?', (text, p['id'], row['content'])).rowcount != 1:
            continue
        remap_answers(c, p['id'], old, p)  # options put in another order: past answers follow them
        if has_reviews:
            r = c.execute('SELECT status, checks, note, actor FROM material_reviews WHERE pack=? AND content_hash=? ORDER BY id DESC LIMIT 1',
                          (p['id'], digest(old))).fetchone()
            if r:
                c.execute('INSERT INTO material_reviews(pack,content_hash,status,checks,note,actor,created) VALUES(?,?,?,?,?,?,?)',
                          (p['id'], digest(p), r['status'], r['checks'], (r['note'] or '') + (NOTE_ADDED if old.get('body') == p['body'] else NOTE_PARAGRAPHS), r['actor'], __import__('time').time()))
        done.append(p['id'])
    if done:
        c.commit()
    return done
