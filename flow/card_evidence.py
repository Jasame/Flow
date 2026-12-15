"""单词卡的学习证据 (G1's evidence contract, batch 3, B2 2026-12-15: handoff-1215/G1-events.md §2–4, G1-rules.md).

What a word card's answer was like, beside the schedule, which it never changes (fsrs and next_reviews go on as before):
- issued: the cards a round gives (vocab_service.queue), item_exposures + item_ledger.first_issued;
- the answer (vocab_service._apply_rating): one learning_events row — node and item card:<id>, family cf:<norm>:<mode>
  (recognising, recalling, spelling and filling a gap are different families: an answer seen in one does not make the
  spelling an old question), evaluator self for the learner's own rating (认识 / 想起) and rule for a spelling the page
  checked, the help the front had (support, evidence_rules: a recall front shows 「首字母 x · n 个字母」, a cue), first,
  seen_answer, format, channel and ms;
- revealed: a card is rated only after its answer is on screen, so every answer is also its answer shown.
Taking a rating back (撤销) takes its answer row back too; that the answer was shown stays (it was).

Only on the 内测版 (next_service.phase1()), as 隐私和数据 says for these records. What a learner sees does not change:
the counts on their pages leave card: rows out (growth_report, progress_service), and the page's states read nothing
here. Only numbers, kinds and times are kept, never what was typed.
"""
import contextlib
import sqlite3
import time

import evidence_rules as ER

CARD_KINDS = ('word', 'phrase', 'sentence')  # the word cards; mistake cards (fix, question, sound) are the grammar batches'
MODES = ('recognize', 'recall', 'cloze', 'spell')
PAGE_WAIT = 300  # ms


def on():
    return __import__('next_service').phase1()


def item(card):
    return f'card:{card}'


def family(norm, mode):
    return f'cf:{norm}:{mode}'


def surface(kind, text, mode):
    """The front the page drew for this mode (60-review.js question()): its help level is evidence_rules.SURFACE_DEFAULT's.
    None: the page did not say which (an older page), so the help is unknown."""
    if mode == 'recognize':
        return 'card-recognize'
    if mode == 'spell':
        return 'card-spell'
    if mode in ('recall', 'cloze'):  # a word's recall front shows 「首字母 x · n 个字母」; a phrase's does not
        return 'card-recall-letter' if kind == 'word' and len(text or '') > 1 else 'card-recall'
    return None


def _ledger(c, uid, fam, field, at, support=None):
    c.execute('INSERT OR IGNORE INTO item_ledger(user_id, family) VALUES(?,?)', (uid, fam))
    c.execute(f'UPDATE item_ledger SET {field}=MIN(COALESCE({field}, ?), ?) WHERE user_id=? AND family=?', (at, at, uid, fam))
    if support is not None:
        c.execute('UPDATE item_ledger SET max_support=MAX(COALESCE(max_support, ?), ?) WHERE user_id=? AND family=?',
                  (support, support, uid, fam))


def _expose(c, uid, card, fam, event, surf, op, at, level=None):
    c.execute('INSERT OR IGNORE INTO item_exposures(user_id, item, family, event, level, surface, version, op, created) '
              'VALUES(?,?,?,?,?,?,NULL,?,?)', (uid, item(card), fam, event, level, surf or 'review', op, at))


@contextlib.contextmanager
def in_passing(c):
    """For a record written while a page is read: saved at once, and left out whole when another request is writing. It must
    not cost the learner the page, nor the 15 seconds app.db() waits for its turn (Q1, 2026-12-15; the same rule as
    event_service.issue). Any other error is a mistake in the code and is raised."""
    wait = c.execute('PRAGMA busy_timeout').fetchone()[0]
    c.execute(f'PRAGMA busy_timeout={PAGE_WAIT}')
    try:
        yield
        c.commit()
    except sqlite3.OperationalError as e:
        c.rollback()
        if 'locked' not in str(e):
            raise
    finally:
        c.execute(f'PRAGMA busy_timeout={wait}')


def issued(c, uid, rows, mode_of, now=None):
    """A round of cards given (the first request of 复习单词, and 继续复习): each word card in the mode it is due in."""
    rows = [r for r in rows if r['kind'] in CARD_KINDS] if on() else []
    if not rows:
        return
    now = now or time.time()
    op = f'issue:{now:.6f}'
    with in_passing(c):
        for r in rows:
            m = mode_of(r)
            fam = family(r['norm'], m)
            _expose(c, uid, r['id'], fam, 'issued', surface(r['kind'], r['text'], m), op, now)
            _ledger(c, uid, fam, 'first_issued', now)


def source(op, review_id):
    return f'review:{op}' if op else f'review-row:{review_id}'


def answered(c, uid, r, data, rating, at, review_id, fallback_mode, late=False):
    """One answer on a word card (in _apply_rating's transaction). r: the card before it; at: when it was answered."""
    if not on() or r['kind'] not in CARD_KINDS:
        return
    told = data.get('mode') if data.get('mode') in MODES else None  # the mode the page showed; older pages do not say
    m = told or fallback_mode
    fam = family(r['norm'], m)
    led = c.execute('SELECT first_revealed, first_attempt FROM item_ledger WHERE user_id=? AND family=?', (uid, fam)).fetchone()
    first = 1 if not led or led['first_attempt'] is None else 0
    seen = 1 if led and led['first_revealed'] is not None and led['first_revealed'] < at else 0
    surf = surface(r['kind'], r['text'], told) if told else None
    level = ER.support_level(surf, ER.client_level(data)) if surf else ER.support_level('legacy', ER.client_level(data))
    rule = m == 'spell'
    correct = (1 if rating == 'good' else 0) if rule else {'good': 1, 'again': 0}.get(rating)  # a self 模糊 is neither
    ms = data.get('ms') if isinstance(data.get('ms'), int) and 0 <= data.get('ms') < 3600000 else None
    src = source(data.get('operation_id'), review_id)
    details = {'rating': rating}
    if late:
        details['late'] = 1  # sent from the offline queue after the window: booked when it arrived (G1-events §4)
    __import__('event_service').record(
        c, uid, item(r['id']), src, 'card', item(r['id']), '', correct, ER.assisted(None, level), 'rule' if rule else 'self',
        details, at, support=level, first=first, family=fam, format=told, channel=('type' if rule else 'tap') if told else None,
        ms=ms, seen_answer=seen)
    _ledger(c, uid, fam, 'first_attempt', at, level)
    _expose(c, uid, r['id'], fam, 'revealed', surf, src, at)
    _ledger(c, uid, fam, 'first_revealed', at)


def taken_back(c, uid, card, op, review_id):
    """撤销: the answer as if it never was; the ledger's first answer goes back to the one before, if any. The answer
    was on screen, so that stays."""
    if not on():
        return
    src = source(op, review_id)
    row = c.execute('SELECT family FROM learning_events WHERE user_id=? AND node=? AND source=?', (uid, item(card), src)).fetchone()
    if not row:
        return
    c.execute('DELETE FROM learning_events WHERE user_id=? AND node=? AND source=?', (uid, item(card), src))
    fam = row['family']
    if fam:
        left = c.execute('SELECT MIN(created) AS t, MAX(support) AS s FROM learning_events WHERE user_id=? AND family=?', (uid, fam)).fetchone()
        c.execute('UPDATE item_ledger SET first_attempt=?, max_support=? WHERE user_id=? AND family=?', (left['t'], left['s'], uid, fam))


def leave_out(alias=''):
    """SQL: the card rows, left out of the counts a learner sees (语法做题, 做题正确率)."""
    col = f'{alias}.node' if alias else 'node'
    return f"COALESCE({col}, '') NOT LIKE 'card:%'"

