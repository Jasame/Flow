"""「这句话用英语怎么说」 (P04-1, A0 2026-12-15; B2; the 内测版 only: next_service.phase1()).

A Chinese sentence typed into 查词 is looked for among the edited samples (say_grade, corpus_data/say_samples.json): which
meaning is asked first, then the line, with its recording, tone and where it fits. No model is asked; a sentence that is
not there is answered 「还没有这一句」. The learner may keep the line. From then on:

- Each kept line is a unit 「say:<intent>/<sense>」. Each ability of it is one row of next_cards, kind 'unit', norm
  「u:<ability>:<unit>」, on its own forgetting curve (fsrs, without same-day steps). The rows are in neither 复习单词 nor
  其他复习 (vocab_service.WORDS / OTHER leave them out) and not in 单词本: they have their own page.
- read (认识): the English line, which of the intent's meanings is it. From the day after it was kept.
- recall (想起): a scene, type the line. Added once read holds UNLOCK days.
- use (会用): the line's other scenes (retest: true), from 7 days after its first answer judged by rule, one at a time
  and a week apart. Only evidence, never the schedule. Nothing of such a scene is sent before its day.
- One question per line per day. A retest comes a whole day or more after the line was last on screen, and nothing asked or
  listed shows it while one is that near.
- Judged here, by rule (say_grade): another good line counts the same; correct English with another meaning is not scored;
  what the lists do not know, and another sense's line, are never a miss: the learner says how it went (at most 模糊). So
  too in a scene where the line does not belong, unless the line is the whole answer.
- Evidence as G1's contract has it (handoff-1215/G1-events.md): nodes u:<ability>:<unit>, families uf:/tf:, task_outcomes
  for the retests: what the rules saw in one row, the learner's own word (the goal alone) in another. Only classes, hints
  and times are kept, never what was typed or looked up.
- To read it: the rules judge only some answers, and not a random part of them. A rate of right answers counts every first
  answer, the unjudged too, and says how many those were (details.match is always there; G1, 2026-12-15).
"""
import datetime
import hashlib
import json
import re
import time

import card_evidence as ce
import event_service as ev
import evidence_rules as ER
import fsrs
import next_service as nx
import say_grade as sg

DAY = fsrs.DAY
KIND = 'unit'
UNLOCK = 3.0        # days read must hold before recall is asked
RETEST_AFTER = 7 * DAY
QUIET = DAY         # between the line last being on screen and a retest
PATIENCE = 3 * DAY  # a retest this late no longer holds back the other questions (a line looked up every day)
ROUND = 10
RATINGS = ('again', 'hard')  # what a learner can say of an answer the rules leave to them
OWN_WORD = ('none', 'sense_mismatch', 'mixed')  # such answers; mixed: the line with more beside it, where it does not belong
OP = re.compile(r'[A-Za-z0-9_-]{8,80}')
GONE = ({'error': '这一题已经换了，刷新一下', 'code': 'gone'}, 409)
BAD = ({'error': '记录格式不正确'}, 400)


def on():
    return nx.phase1()


def _day_start(now):
    d = datetime.datetime.fromtimestamp(now, nx.TZ).date()
    return datetime.datetime.combine(d, datetime.time(), nx.TZ).timestamp()


def node(ability, unit):
    return f'u:{ability}:{unit}'


def family(ability, unit, pid):
    return f'tf:{unit}:{pid}' if ability == 'use' else f"uf:{unit}:{ability}:{pid or 'label'}"


def audio(text):
    d = sg.data()['clips']
    i = d['ids'].get(text)
    return {v: f'/audio/{v}/{i}.mp4' for v in d['voices']} if i else {}  # .mp4: the same file (nx.audio_file)


def line_out(it, s):
    """A sense as the page shows it once it may be seen: never also_ok or avoid, which only judge answers."""
    return {'unit': sg.unit_id(it, s), 'zh': it['zh'], 'label': s['label'], 'say': s['say'], 'next': s['next'],
            'register': s['register'], 'audio': audio(s['say']), 'next_audio': audio(s['next'])}


# ---------- 查词 ----------

def _senses(it):
    return [{'k': k, 'label': s['label']} for k, s in enumerate(it['senses'])]


def lookup(q):
    """For word_lookup.find's Chinese answer: None (a word, not a sentence), {'hit': {intent, zh, ask, senses}} or
    {'hit': None, 'have': the sentences there are}. The English is not in it: the meaning is asked first."""
    if not on():
        return None
    it = sg.find(q)
    if it:
        return {'hit': {'intent': it['id'], 'zh': it['zh'], 'ask': it['ask'], 'senses': _senses(it)}}
    return {'hit': None, 'have': [x['zh'] for x in sg.intents().values()]} if sg.is_sentence(q) else None


def line(c, uid, data):
    """POST /api/next/phrases/line {intent, k}: the line for the meaning chosen (guests too). Of a line not kept nothing is
    recorded: what a learner only looked up is theirs."""
    i, k = data.get('intent'), data.get('k')
    it = sg.intents().get(i) if isinstance(i, str) else None
    if not it or type(k) is not int or not 0 <= k < len(it['senses']):
        return {'error': '没有这一句'}, 404
    s = it['senses'][k]
    out = {**line_out(it, s), 'ask': it['ask'], 'senses': _senses(it)}
    out['kept'] = False
    if uid and uid > 0:
        unit = out['unit']
        out['kept'] = bool(_rows(c, uid, unit))
        if out['kept']:
            with ce.in_passing(c):  # the page opens whether or not it can be noted
                _shown(c, uid, unit, 'say-line', time.time())
    return out, 200


# ---------- kept lines ----------

def _rows(c, uid, unit=None):
    """{unit: {ability: row}} of the learner's kept lines that are still among the samples (or one unit's rows)."""
    out = {}
    for r in c.execute("SELECT * FROM next_cards WHERE user_id=? AND norm>='u:' AND norm<'u;' AND kind='unit' ORDER BY id", (uid,)):
        _, ability, u = r['norm'].split(':', 2)
        if sg.sense(u)[1]:
            out.setdefault(u, {})[ability] = r
    return out.get(unit, {}) if unit else out


def _add(c, uid, it, s, ability, now):
    """One ability of a line, first asked tomorrow: the learner has just seen it."""
    unit = sg.unit_id(it, s)
    return c.execute('INSERT OR IGNORE INTO next_cards(user_id,text,norm,meaning,context,kind,created,due,state,source,extra) '
                     "VALUES(?,?,?,?,'',?,?,?,'new','say',?)",
                     (uid, s['say'], node(ability, unit), s['label'], KIND, now, _day_start(now) + DAY,
                      json.dumps({'rev': s['rev']}))).rowcount


def keep(c, uid, data):
    """POST /api/next/phrases/keep {unit}: the line joins the learner's own."""
    unit = data.get('unit')
    it, s = sg.sense(unit) if isinstance(unit, str) else (None, None)
    if not s:
        return {'error': '没有这一句'}, 404
    now = time.time()
    new = _add(c, uid, it, s, 'read', now)
    _shown(c, uid, unit, 'say-line', now)  # on screen as it is kept
    c.commit()
    return {'ok': True, 'existing': not new, 'first': _day_start(now) + DAY}, 200


def blank_reviews(c, uid, cards=None):
    """Of the answers on kept lines (these rows of next_cards, or all) only that something was answered at the time is left:
    the days studied (连续天数, 今天学了没有) are counted from it. No line, kind of question, rating or time taken."""
    c.execute("UPDATE next_reviews SET card=0, rating='answered', mode='unit-gone', ms=NULL, elapsed=NULL, stability=NULL "
              "WHERE user_id=? AND mode LIKE 'unit-%'" + ('' if cards is None else f" AND card IN ({','.join('?' * len(cards))})"),
              (uid, *(cards or ())))


def remove(c, uid, data):
    """POST /api/next/phrases/remove {unit}: the line, its schedule and everything recorded on it."""
    unit = data.get('unit')
    if not re.fullmatch(r'say:[a-z0-9-]+/[a-z0-9-]+', unit if isinstance(unit, str) else ''):
        return {'error': '记录不存在'}, 404
    ids = [r[0] for r in c.execute("SELECT id FROM next_cards WHERE user_id=? AND kind='unit' AND norm IN (?,?)",
                                   (uid, node('read', unit), node('recall', unit)))]
    blank_reviews(c, uid, ids)
    for i in ids:
        c.execute('DELETE FROM next_cards WHERE id=? AND user_id=?', (i, uid))
    for a in ('read', 'recall', 'use'):
        c.execute('DELETE FROM learning_events WHERE user_id=? AND node=?', (uid, node(a, unit)))
    for t in ('item_exposures', 'item_ledger'):
        c.execute(f"DELETE FROM {t} WHERE user_id=? AND (family LIKE ? OR family LIKE ?)", (uid, f'uf:{unit}:%', f'tf:{unit}:%'))
    c.execute('DELETE FROM task_outcomes WHERE user_id=? AND unit=?', (uid, unit))
    c.commit()
    return ({'ok': True}, 200) if ids else ({'error': '记录不存在'}, 404)


# ---------- evidence ----------

def _events(c, uid):
    """{unit: its answers, oldest first}."""
    out = {}
    for r in c.execute("SELECT * FROM learning_events WHERE user_id=? AND node>='u:' AND node<'u;' AND kind='phrase' ORDER BY created, id", (uid,)):
        _, ability, unit = r['node'].split(':', 2)
        out.setdefault(unit, []).append({**dict(r), 'ability': ability, 'details': json.loads(r['details'] or '{}')})
    return out


def _expose(c, uid, unit, ability, pid, event, surface, now, level=None):
    """One row per question, kind of event and day; shown again the same day, the later time is kept (G1-events §3.4)."""
    fam = family(ability, unit, pid)
    c.execute('INSERT INTO item_exposures(user_id,item,family,event,level,surface,op,created) VALUES(?,?,?,?,?,?,?,?) '
              'ON CONFLICT(user_id,op,item,event) DO UPDATE SET level=MAX(COALESCE(level,0),COALESCE(excluded.level,0)),'
              "created=CASE WHEN event='issued' THEN created ELSE excluded.created END",
              (uid, f'{unit}:{ability}', fam, event, level, surface, f'{surface}:{int(_day_start(now))}:{pid or ""}', now))
    if event != 'support':
        ev._note(c, uid, fam, 'first_' + event, now)


def _shown(c, uid, unit, surface, now):
    """The line was on screen: the answer to its read and recall questions."""
    _expose(c, uid, unit, 'read', None, 'revealed', surface, now)
    _expose(c, uid, unit, 'recall', _first_scene(unit), 'revealed', surface, now)


def _first_scene(unit):
    return next(p['id'] for p in sg.sense(unit)[1]['practice'] if not p.get('retest'))


def _seen_lately(c, uid, unit, now):
    return bool(c.execute("SELECT 1 FROM item_exposures WHERE user_id=? AND event='revealed' AND created>? AND created<? AND "
                          '(family LIKE ? OR family LIKE ?) LIMIT 1', (uid, now - DAY, now, f'uf:{unit}:%', f'tf:{unit}:%')).fetchone())


# ---------- what is asked today ----------

def _last_shown(c, uid):
    """{unit: when its line was last on screen}."""
    out = {}
    for item, at in c.execute("SELECT item, MAX(created) FROM item_exposures WHERE user_id=? AND event='revealed' AND item LIKE 'say:%' GROUP BY item", (uid,)):
        unit = item.rsplit(':', 1)[0]
        out[unit] = max(at, out.get(unit, 0))
    return out


def _retest(s, events, shown=None):
    """(scene id, when it may come, when its week was up) of the line's next new scene, or three times None. shown: when the
    line was last on screen; it may come a day after that at the earliest."""
    used = [e for e in events if e['ability'] == 'use']
    done = {e['details'].get('scene') for e in used}
    left = [p['id'] for p in s['practice'] if p.get('retest') and p['id'] not in done]
    first = next((e['created'] for e in events if e['evaluator'] == 'rule' and e['correct'] is not None), None)
    if not left or first is None or not any(e['ability'] == 'recall' for e in events):
        return None, None, None  # a new scene is for a line that has been recalled at least once
    week = max([first] + [e['created'] for e in used]) + RETEST_AFTER
    return left[0], max(week, (shown or 0) + QUIET), week


def _due(r, now):
    return r['due'] < _day_start(now) + DAY if r['state'] == 'review' else r['due'] <= now


def questions(c, uid, now=None):
    """Today's questions: one a line at most, new scenes first, then what is closest to forgotten."""
    now = now or time.time()
    rows = _rows(c, uid)
    if not rows:
        return []
    events, shown, today, out = _events(c, uid), _last_shown(c, uid), _day_start(now), []
    for unit, by in rows.items():
        it, s = sg.sense(unit)
        past = events.get(unit, [])
        if 'read' not in by or past and past[-1]['created'] >= today:
            continue
        pid, at, week = _retest(s, past, shown.get(unit))
        if pid and at <= now:
            out.append((-1, {'card': by['read']['id'], 'ability': 'use', 'scene': pid, 'unit': unit}))
            continue
        if pid and at - now <= QUIET and now < week + PATIENCE:
            continue
        ready = [(fsrs.retrievability(r['stability'], max(0, now - r['last']) / DAY) if r['last'] else 0, a, r)
                 for a, r in by.items() if _due(r, now)]
        if ready:
            odds, a, r = min(ready, key=lambda x: (x[0], x[1] != 'recall'))
            out.append((odds, {'card': r['id'], 'ability': a, 'scene': _first_scene(unit) if a == 'recall' else None, 'unit': unit}))
    return [q for _, q in sorted(out, key=lambda x: x[0])]


def _ask(q, now):
    """A question as the page gets it. Its unit's name is English (didnt-catch) and stays here; of a scene only where the
    learner is, what the other says and what should come of it (G1: 复测字段白名单), never how to say it."""
    it, s = sg.sense(q['unit'])
    out = {'card': q['card'], 'ability': q['ability'], 'scene': q['scene']}
    if q['ability'] == 'read':
        ks = sorted(range(len(it['senses'])), key=lambda k: hashlib.sha1(f"{q['card']}:{int(_day_start(now))}:{k}".encode()).digest())
        return {**out, 'line': s['say'], 'options': [{'k': k, 'label': it['senses'][k]['label']} for k in ks]}
    p = sg.scene(s, q['scene'])
    return {**out, 'scene_zh': p['scene_zh'], 'other_en': p.get('other_en', ''), 'outcome_zh': p['goal_outcome_zh']}


def round_(c, uid, now=None):
    """GET /api/next/phrases/round."""
    now = now or time.time()
    qs = questions(c, uid, now)
    if qs:
        with ce.in_passing(c):
            for q in qs[:ROUND]:
                _expose(c, uid, q['unit'], q['ability'], q['scene'], 'issued', 'say-' + q['ability'], now)
    return {'items': [_ask(q, now) for q in qs[:ROUND]], 'due': len(qs)}


def today(c, uid, now=None):
    """home.phrases: {due, done} of today for 今日's row, or None with nothing to ask and nothing answered today."""
    if not on() or not uid or uid <= 0:
        return None
    now = now or time.time()
    due = len(questions(c, uid, now))
    done = c.execute("SELECT COUNT(*) FROM learning_events WHERE user_id=? AND node>='u:' AND node<'u;' AND kind='phrase' AND created>=?",
                     (uid, _day_start(now))).fetchone()[0]
    return {'due': due, 'done': done} if due or done else None


def kept(c, uid, now=None):
    """GET /api/next/phrases: the learner's lines, newest first, and where each one is. A line with a question today, or a
    retest within a day, is only named by its Chinese sentence (held): reading the list must not give the answer away."""
    now = now or time.time()
    events, shown, rows, items = _events(c, uid), _last_shown(c, uid), _rows(c, uid), []
    due = questions(c, uid, now)
    asked = {q['unit'] for q in due}
    for unit, by in rows.items():
        it, s = sg.sense(unit)
        past = events.get(unit, [])
        used = [e for e in past if e['ability'] == 'use']
        pid, at, _ = _retest(s, past, shown.get(unit))
        held = unit in asked or bool(pid and at - now <= QUIET)
        dues = [r['due'] for r in by.values()] + ([at] if at else [])
        items.append({**({'unit': unit, 'zh': it['zh']} if held else line_out(it, s)), 'held': held, 'asked': unit in asked, 'kept_at': min(r['created'] for r in by.values()),
                      'stage': 'recall' if 'recall' in by else 'read', 'answers': len(past),
                      'next_at': max(min(dues), _day_start(now) + (DAY if past and past[-1]['created'] >= _day_start(now) else 0)),
                      'scenes': {'tried': len(used), 'used': sum(1 for e in used if e['correct'] == 1), 'at': at}})
    open_ = [x['unit'] for x in items if not x['held']]
    if open_:
        with ce.in_passing(c):
            for unit in open_:
                _shown(c, uid, unit, 'say-list', now)
    items.sort(key=lambda x: -x['kept_at'])
    return {'items': items, 'due': len(due), 'have': [x['zh'] for x in sg.intents().values()]}


# ---------- answering ----------

def _current(c, uid, data, now):
    """The question the page is on, if it is still the one to answer."""
    return next((q for q in questions(c, uid, now) if q['card'] == data.get('card') and q['ability'] == data.get('ability')
                 and q['scene'] == data.get('scene')), None)


def hint(c, uid, data):
    """POST /api/next/phrases/hint {card, ability, scene, step 1|2}: {hint, more: another one may be asked for}. Of the line
    to recall its first word, then every word's first letter; in a new scene what to say, in Chinese, and nothing of the
    line: it may not belong there, and that is the learner's to see. All are cues (level 1): 模糊 at most after one."""
    now, step = time.time(), data.get('step')
    q = _current(c, uid, data, now)
    if not q or q['ability'] == 'read':
        return GONE
    use = q['ability'] == 'use'
    if type(step) is not int or step not in ((1,) if use else (1, 2)):
        return BAD
    _expose(c, uid, q['unit'], q['ability'], q['scene'], 'support', 'say-' + q['ability'], now, 1)
    c.commit()
    s = sg.sense(q['unit'])[1]
    if use:
        return {'goal_zh': sg.scene(s, q['scene'])['goal_zh'], 'more': False}, 200
    return {'hint': sg.hint(sg.first_sentence(s['say']), step), 'more': step == 1}, 200


def _support(c, uid, q, data, now):
    """0 none, 1 a hint opened (on record here), or what the page reports if that is more."""
    r = c.execute("SELECT MAX(level) FROM item_exposures WHERE user_id=? AND family=? AND event='support' AND created>=?",
                  (uid, family(q['ability'], q['unit'], q['scene']), _day_start(now))).fetchone()
    return max(r[0] or 0, ER.client_level(data) or 0)


def _judge(it, s, q, data):
    """(class, what say_grade.judge says about it, None) or (None, None, an error). Classes: right / other for read;
    say_grade's; skip; mixed."""
    if data.get('skip') is True:
        return 'skip', None, None
    if q['ability'] == 'read':
        k = data.get('choice')
        if type(k) is not int or not 0 <= k < len(it['senses']):
            return None, None, BAD
        return ('right' if it['senses'][k] is s else 'other'), None, None
    text = data.get('text')
    if not isinstance(text, str) or not text.strip():
        return None, None, ({'error': '先写一句英文'}, 400)
    if len(text) > sg.MAX_TEXT:
        return None, None, ({'error': '太长了，写一两句就好'}, 400)
    if not nx.WORD.search(sg.plain(text)):
        return None, None, ({'error': '请用英文写'}, 400)
    p = sg.scene(s, q['scene'])
    match, about = sg.judge(it, s, text, p)
    if p.get('expect') == 'not_target' and match in sg.RIGHT and sg.more(text, [s['say'], *s['also_ok'], s['next']]):
        match = 'mixed'  # 「Book it now, and let's see how it goes.」: what stands beside the line may well do the job
    if about and 'text' in about and not sg.more(text, [about['text']]):
        about = {**about, 'text': ''}  # it is all that was typed: nothing to tell it from
    return match, about, None


def _verdict(q, p, match, support):
    """(correct, evaluator, rating) — rating None: the schedule is not touched."""
    if match == 'skip':
        return 0, 'self', 'again'
    if q['ability'] == 'read':
        return (1, 'rule', 'good') if match == 'right' else (0, 'rule', 'again')
    if p.get('expect') == 'not_target':  # the line does not fit here: to answer with it is the mistake
        return (0, 'rule', None) if match in sg.RIGHT else (None, 'self' if match in OWN_WORD else 'rule', None)
    if match in sg.RIGHT:
        return 1, 'rule', 'good' if support == 0 else 'hard' if support == 1 else 'again'
    if match == 'wrong':
        return 0, 'rule', 'again'
    return None, 'self' if match in OWN_WORD else 'rule', None


def _days_to(due, now):
    """In how many days it is asked again: calendar days, as _due opens it, whatever the hour of the answer."""
    return max(1, round((_day_start(due) - _day_start(now)) / DAY))


def _schedule(c, uid, r, rating, now):
    """Asked by the calendar day, so the days since the last answer are calendar days too: yesterday evening to this
    morning is one day, not none."""
    import vocab_service as vs
    last = now - round((_day_start(now) - _day_start(r['last'])) / DAY) * DAY - 1 if r['last'] else None
    n = fsrs.review({**dict(r), 'last': last}, rating, now, vs._retention(c, uid), steps=False)
    c.execute('UPDATE next_cards SET state=?, step=?, stability=?, difficulty=?, last=?, due=?, lapses=?, interval=?, reps=reps+1 WHERE id=?',
              (n['state'], n['step'], n['stability'], n['difficulty'], n['last'], n['due'], n['lapses'], n['interval'], r['id']))
    return n


def _outcome(c, uid, q, p, source, match):
    """What the rules see of an answer in a new scene, in a row of its own (evaluator rule): whether the line was said and,
    where they can tell, whether it did the job and fitted. The learner's word never goes into it (G1, 2026-12-15)."""
    used = int(match in sg.RIGHT or match == 'mixed')
    if p.get('expect') == 'not_target':
        met, fits = (0, 0) if match in sg.RIGHT else (None, None)
    else:
        met, fits = (1, 1) if used else (1, None) if match == 'other_way' else (None, None)
    _task(c, uid, q, source, met, 'rule', target_used=used, pragmatic_ok=fits)


def _task(c, uid, q, source, met, evaluator, **seen):
    ev.outcome(c, uid, f"{q['unit']}#{q['scene']}", family('use', q['unit'], q['scene']), source, met, evaluator, q['unit'], **seen)


def _reply(c, uid, q, it, s, match, about, now):
    about = about or {}
    p = sg.scene(s, q['scene']) if q['scene'] else None
    rows = _rows(c, uid, q['unit'])
    out = {'match': match, 'ability': q['ability'], 'line': line_out(it, s), 'also': s['also_ok'] if p else [],
           'why': about.get('why', ''), 'of': about.get('text', ''), 'means': about.get('means', ''), 'self': match in OWN_WORD,
           'unlocked': q['ability'] == 'read' and 'recall' in rows and not rows['recall']['reps']}
    if p:
        out['goal_zh'] = p['goal_zh']
        out['fits'] = p.get('expect') != 'not_target'
        if not out['fits']:
            out['note'] = s.get('note') or ''
    r = rows.get(q['ability'])
    if r is not None and r['state'] == 'review':
        out['days'] = _days_to(r['due'], now)
    out['left'] = len(questions(c, uid, now))
    return out


def answer(c, uid, data):
    """POST /api/next/phrases/answer {card, ability, scene, operation_id, choice | text | skip, support?, ms?}."""
    op = data.get('operation_id')
    if not isinstance(op, str) or not OP.fullmatch(op):
        return BAD
    source, now = 'say:' + op, time.time()
    with c:
        if not c.in_transaction:
            c.execute('BEGIN IMMEDIATE')  # two pages, or one answer sent twice
        old = c.execute("SELECT node, details FROM learning_events WHERE user_id=? AND source=? AND kind='phrase'", (uid, source)).fetchone()
        if old:
            _, ability, unit = old['node'].split(':', 2)
            d = json.loads(old['details'])
            q = {'card': data.get('card'), 'ability': ability, 'scene': d.get('scene'), 'unit': unit}
        else:
            q = _current(c, uid, data, now)
        if not q or q['ability'] != data.get('ability') or q['scene'] != data.get('scene'):
            return GONE
        it, s = sg.sense(q['unit'])
        if not s or q['scene'] and not sg.scene(s, q['scene']):
            return GONE  # sent again after the samples changed
        match, about, err = _judge(it, s, q, data)
        if err:
            return err
        if old:
            if d.get('match') != match:
                return {'error': '这个操作号已经用过'}, 409
            return {**_reply(c, uid, q, it, s, match, about, now), 'replayed': True}, 200
        p = sg.scene(s, q['scene']) if q['scene'] else {}
        support = _support(c, uid, q, data, now)
        correct, evaluator, rating = _verdict(q, p, match, support)
        ms = data.get('ms') if type(data.get('ms')) is int and 0 <= data['ms'] < 3600000 else None
        r = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (q['card'], uid)).fetchone()
        n = _schedule(c, uid, r, rating, now) if rating and q['ability'] != 'use' else None
        # every answer is a row of the day's record (今天学了没有 reads it); only a rated one moves the schedule
        c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode,ms,elapsed,stability) VALUES(?,?,?,?,?,?,?,?)',
                  (uid, r['id'], rating if n else 'answered', now, 'unit-' + q['ability'], ms,
                   (now - r['last']) / DAY if r['last'] and n else None, n['stability'] if n else None))
        _book(c, uid, q, s, source, match, correct, evaluator, support, ms, now)
        if q['ability'] == 'use':
            _outcome(c, uid, q, p, source, match)
            if match == 'skip':  # 想不起来 is the learner's word
                _task(c, uid, q, source, 0, 'self')
        if q['ability'] == 'read' and n and (n['stability'] or 0) >= UNLOCK and n['state'] == 'review':
            _add(c, uid, it, s, 'recall', now)
        return _reply(c, uid, q, it, s, match, about, now), 200


def _book(c, uid, q, s, source, match, correct, evaluator, support, ms, now):
    """The answer as evidence, and that the line has now been shown."""
    a, unit, fam = q['ability'], q['unit'], family(q['ability'], q['unit'], q['scene'])
    first, seen = ev.firsts(c, uid, fam, support, now)
    assisted = int(support >= 1 or _seen_lately(c, uid, unit, now))
    ev.record(c, uid, node(a, unit), source, 'phrase', f'{unit}:{a}', '', correct, assisted, evaluator,
              {'match': match, 'scene': q['scene'], 'rev': s['rev']}, now, support=support, first=first, family=fam,
              format={'read': 'choice', 'recall': 'recall', 'use': 'task'}[a], channel='tap' if a == 'read' else 'type', ms=ms, seen_answer=seen)
    _expose(c, uid, unit, a, q['scene'], 'revealed', 'say-' + a, now)
    _shown(c, uid, unit, 'say-' + a, now)


def self_rate(c, uid, data):
    """POST /api/next/phrases/self {operation_id, rating again|hard}: the learner's own word on an answer the rules left to
    them (OWN_WORD). Once for an answer; hard is the most it can be."""
    op, rating = data.get('operation_id'), data.get('rating')
    if not isinstance(op, str) or not OP.fullmatch(op) or rating not in RATINGS:
        return BAD
    source, now = 'say:' + op, time.time()
    with c:
        if not c.in_transaction:
            c.execute('BEGIN IMMEDIATE')
        e = c.execute("SELECT * FROM learning_events WHERE user_id=? AND source=? AND kind='phrase'", (uid, source)).fetchone()
        d = json.loads(e['details']) if e else {}
        if not e or d.get('match') not in OWN_WORD:
            return {'error': '记录不存在'}, 404
        _, ability, unit = e['node'].split(':', 2)
        it, s = sg.sense(unit)
        rows = _rows(c, uid, unit)
        if not s or not rows or ability == 'use' and not sg.scene(s, d.get('scene')):
            return {'error': '记录不存在'}, 404
        if 'rating' not in d:
            q = {'ability': ability, 'unit': unit, 'scene': d.get('scene')}
            c.execute('UPDATE learning_events SET details=? WHERE id=?', (json.dumps({**d, 'rating': rating}), e['id']))
            if ability == 'use':
                _task(c, uid, q, source, int(rating == 'hard'), 'self')  # the goal alone: that the line was said is the rules' row
            elif ability in rows and (rows[ability]['last'] or 0) < e['created']:
                # as of when it was answered; a newer answer (another device, the next day) has the last word on the schedule
                r = rows[ability]
                n = _schedule(c, uid, r, rating, e['created'])
                c.execute("UPDATE next_reviews SET rating=?, stability=?, elapsed=? WHERE user_id=? AND card=? AND created=? AND rating='answered'",
                          (rating, n['stability'], (e['created'] - r['last']) / DAY if r['last'] else None, uid, r['id'], e['created']))
        r = _rows(c, uid, unit).get(ability)
        return {'ok': True, 'days': _days_to(r['due'], now) if r is not None and r['state'] == 'review' else None}, 200


# ---------- routes ----------

NOT_HERE = ({'error': '接口不存在'}, 404)


def get(c, uid, path):
    if not on():
        return NOT_HERE
    if path == '/api/next/phrases':
        return kept(c, uid), 200
    if path == '/api/next/phrases/round':
        return round_(c, uid), 200
    return NOT_HERE


def post(c, uid, path, data):
    if not on():
        return NOT_HERE
    f = {'/api/next/phrases/line': line, '/api/next/phrases/keep': keep, '/api/next/phrases/remove': remove,
         '/api/next/phrases/hint': hint, '/api/next/phrases/answer': answer, '/api/next/phrases/self': self_rate}.get(path)
    return f(c, uid, data) if f else NOT_HERE
