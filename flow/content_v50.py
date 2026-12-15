"""Flow Corpus v5: the production corpus (see corpus_data/v5/SPEC.md).

Every file corpus_data/v5/<theme>.<CEFR>.json is a list of complete materials. They are
appended after the earlier corpus so existing ids, attempts and work keep their meaning.
C1 materials are stored with level 'B2' for the classic site and carry the real level in 'cefr'.
"""
import json
import re
from pathlib import Path

from content_v30 import all_materials as previous_materials, SUPERSEDED  # noqa: F401 (re-exported)

V5_DIR = Path(__file__).resolve().parent / 'corpus_data' / 'v5'
_NAME = re.compile(r'(campus|travel|life|work|culture|science)\.(A2|B1|B2|C1)(?:\.\d+)?\.json')  # e.g. work.B2.json, work.B2.2.json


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


def paragraphs_only(old_body, new_body):
    """True when new_body is old_body with paragraph breaks added or moved (5.12, 2026-12-15): the same words in the
    same order, only spaces turned into blank lines, never a single line break. The sentences and so the recordings'
    timings stay as they were."""
    if not isinstance(old_body, str) or not isinstance(new_body, str) or '\n' in new_body.replace('\n\n', ''):
        return False
    return old_body.split() == new_body.split()


def distractors_only(old_q, new_q):
    """True when new_q is old_q with only its wrong options reworded (5.11, 2026-12-15: answers that gave themselves
    away by length). Written to be strict: the prompt, the answer's number and its text, the evidence, the type, the
    number of options and every other field stay; rev goes up; the options stay distinct and non-empty. A learner's
    stored choice (an option number) keeps its meaning: the right one is still right, a wrong one still wrong."""
    if not isinstance(old_q, dict) or not isinstance(new_q, dict):
        return False
    old_rev, new_rev = old_q.get('rev', 1), new_q.get('rev', 1)
    if type(old_rev) is not int or type(new_rev) is not int or new_rev <= old_rev:
        return False
    if {k: v for k, v in old_q.items() if k not in ('options', 'rev')} != {k: v for k, v in new_q.items() if k not in ('options', 'rev')}:
        return False
    a, oo, no = old_q.get('answer'), old_q.get('options'), new_q.get('options')
    if type(a) is not int or not isinstance(oo, list) or not isinstance(no, list) or len(oo) != len(no) or not 0 <= a < len(no):
        return False
    if oo[a] != no[a] or oo == no or len(set(no)) != len(no):
        return False
    return all(isinstance(x, str) and x.strip() for x in no)


def _same_question(a, b):
    return {k: a.get(k) for k in _QKEYS} == {k: b.get(k) for k in _QKEYS} or distractors_only(a, b)


def additive(old, new):
    """True when new only adds to old: the same text (paragraph breaks may be added: paragraphs_only), title and
    source, and old's questions kept, in order, as the first ones (a type label may be added to them). Learners'
    answers are stored by question number, so earlier questions must never move or change; everything else (guide,
    tags, purposes, more questions) may grow, and a question's wrong options may be reworded (distractors_only)."""
    if any(old.get(k) != new.get(k) for k in ('title', 'source', 'level', 'cefr')):
        return False
    if old.get('body') != new.get('body') and not paragraphs_only(old.get('body'), new.get('body')):
        return False
    oq, nq = old.get('questions') or [], new.get('questions') or []
    return len(nq) >= len(oq) and all(_same_question(a, b) for a, b in zip(oq, nq))  # a question may have its wrong options reworded


def _early_edit(old, new):
    """An earlier material's change the sync applies: paragraph breaks (paragraphs_only) and wrong options reworded
    (distractors_only), and no other field, no question added or taken away."""
    rest = lambda p: {k: v for k, v in p.items() if k not in ('body', 'questions')}
    oq, nq = old.get('questions') or [], new.get('questions') or []
    return (rest(old) == rest(new) and len(oq) == len(nq)
            and all(a == b or distractors_only(a, b) for a, b in zip(oq, nq))
            and (old.get('body') == new.get('body') or paragraphs_only(old.get('body'), new.get('body'))))


def sync(c):
    """Bring additive edits of published v5 materials into the database (r27 content line), and paragraph breaks
    added to any built-in material (5.12: paragraphs_only).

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
    v5 = V5_IDS
    for p in all_materials():
        row = c.execute('SELECT content FROM lab_packs WHERE id=? AND owner IS NULL', (p['id'],)).fetchone()
        if not row:
            continue
        text = json.dumps(p, ensure_ascii=False)
        if row['content'] == text:
            continue
        old = json.loads(row['content'])
        if old == p or not additive(old, p):
            continue
        # the earlier materials (简版 and before) take paragraph breaks and reworded wrong options only, nothing else
        if p['id'] not in v5 and not _early_edit(old, p):
            continue
        c.execute('UPDATE lab_packs SET content=? WHERE id=? AND owner IS NULL', (text, p['id']))
        if has_reviews:
            r = c.execute('SELECT status, checks, note, actor FROM material_reviews WHERE pack=? AND content_hash=? ORDER BY id DESC LIMIT 1',
                          (p['id'], digest(old))).fetchone()
            if r:
                c.execute('INSERT INTO material_reviews(pack,content_hash,status,checks,note,actor,created) VALUES(?,?,?,?,?,?,?)',
                          (p['id'], digest(p), r['status'], r['checks'], (r['note'] or '') + '（内容只做了增补，沿用上次的审核状态）', r['actor'], __import__('time').time()))
        done.append(p['id'])
    if done:
        c.commit()
    return done
