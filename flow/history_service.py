"""练习记录 (the page: practice-history/api.md, 2026-11-27): a learner's own finished practices that had AI feedback,
read back from what is already kept. Nothing new is stored.

- lab_jobs: each AI result as the practice page got it (lab_service.run_job), kept 180 days (ai_quota.JOB_KEEP_DAYS).
  One record is one finished practice: a dialog's end (its rounds are the turns before it), the IELTS feedback (Part 1's
  answers are the rows before it), and each retelling, essay, translation, rewrite and 写作批改 (writing_service).
- next_assess and next_exam_results: in the list only. They are results, and are not deleted here.

Deleting a record takes its rows (a dialog's rounds with it), the disputes on it and the copy the old dispute route
kept (teaching_corrections, kind 'feedback'), the sentences 周报 kept from it (next_evidence), and, when
the learner says so, the mistake cards it made. The scores (next_skill_events) stay: they hold no content, and 进步,
周报 and the radar read them. Every read and delete is for the signed-in learner's own rows only."""
import datetime
import hashlib
import json
import math
import re
from urllib.parse import quote

import next_service as nx
import ui_lang

JOB_KINDS = {'next-dialog': 'dialog', 'next-ielts': 'ielts', 'next-retell': 'retell', 'next-essay': 'essay',
             'next-translate': 'translate', 'next-rewrite': 'rewrite', 'next-shadow': 'shadow', 'next-say': 'say',
             'next-two-check': 'two', 'next-writing': 'write'}
JOB_OF = {v: k for k, v in JOB_KINDS.items()}
KINDS = tuple(JOB_KINDS.values()) + ('assess', 'exam')
TYPES = ('speaking', 'writing', 'translation', 'assess', 'exam')
LIMIT, MAX_LIMIT = 20, 50
GAP = 30 * 60  # a dialog's rounds (and Part 1's answers) follow each other within this; a longer pause is another sitting
BEIJING = datetime.timezone(datetime.timedelta(hours=8))

# 跟读, 单词读音, 听两句答一句 (step 4): one record is one text (or 今日好句; 单词读音's pack is always sounds) on one
# Beijing day, its newest row. The field is what was practised (the sentence, the word: kept since #557; the question the
# server asked: since #556); older rows have none and stay out, and so does 没听清 (not an answer).
DAILY = {'next-shadow': 'sentence', 'next-say': 'text', 'next-two-check': 'question'}


def _daily(col, kind, rows=False):
    """SQL: this row has what was practised (and, for the record itself, is an answer: 没听清 is not). rows: the rows of
    a record, 没听清 included, so 删除这一次 takes them too."""
    has = lambda f: "CASE WHEN json_valid(%s) THEN json_type(%s,'$.%s') END" % (col, col, f)
    return has(DAILY[kind]) + ' IS NOT NULL' + (' AND ' + has('heard_nothing') + ' IS NULL' if kind == 'next-two-check' and not rows else '')


def _shadow_key(col):
    # Unversioned legacy readings stay together, separate from every known revision.
    return "COALESCE(CASE WHEN json_valid(%s) THEN json_extract(%s,'$.shadow_version') END,'')" % (col, col)


def _same_text(c, pack, version):
    """The version numbers that name the text `version` names in this pack: itself, and the number the text had before
    paragraph breaks were added to it (next_service._shadow_versions), so a record made then is still found."""
    if not version or not pack:
        return (version or '',)
    nx = __import__('next_service')
    r = c.execute('SELECT content FROM lab_packs WHERE id=?', (pack,)).fetchone()
    try:
        texts = [(None, json.loads(r['content'])['body'])] if r else []
    except (ValueError, KeyError, TypeError):
        texts = []
    texts += [(v['level'], v['body']) for v in c.execute('SELECT level, body FROM next_variants WHERE pack=?', (pack,))]
    for level, body in texts:
        if isinstance(body, str) and version in nx._shadow_versions(body, level):
            return nx._shadow_versions(body, level)
    return (version,)


def _fns(c):
    """shadow_rev(pack, version): the one version number a 跟读 row counts under, whichever of its text's numbers it was made
    with (_same_text), so a day's practice made before and after paragraph breaks were added is one record. Registered on
    the connection before any query that holds _rec(uid); read only, writes nothing."""
    seen = {}

    def shadow_rev(pack, v):
        k = pack, v
        if k not in seen:
            seen[k] = _same_text(c, pack, v)[0]
        return seen[k]
    c.create_function('shadow_rev', 2, shadow_rev, deterministic=True)


def _in(col, versions):
    return ' AND ' + _shadow_key(col) + ' IN (' + ','.join('?' * len(versions)) + ')', tuple(versions)


def _revision(row, c=None):
    if row['kind'] != 'next-shadow':
        return '', ()
    v = _load(row['result']).get('shadow_version') or ''
    return _in('result', _same_text(c, row['pack'], v) if c is not None else (v,))


# The row that is the record: a dialog's end has a summary, IELTS's feedback the four criteria; every row of the others.
# CASE first, so a row that is not JSON is never read as JSON.
_JSON = "CASE WHEN json_valid(result) THEN json_type(result,'$.%s') END IS NOT NULL"
def _rec(uid):
    """SQL: this row is the record. Of a day's rows of one text (跟读, 单词读音, 复述检查) only the newest is, found in one
    pass: the newest id of each (text, day [, version]) group of this learner's rows, not a look-back per row (which cost a
    pass over all of a learner's rows for each of them). A row with no text is none. uid is the learner's own id, put
    in as a number so the group is read once; shadow_rev must be registered on the connection (_fns)."""
    uid = int(uid)
    return ("(kind IN ('next-retell','next-essay','next-translate','next-rewrite','next-writing')"
            " OR (kind='next-dialog' AND " + _JSON % 'summary' + ")"
            " OR (kind='next-ielts' AND " + _JSON % 'criteria' + ")"
            + ''.join(" OR (kind='%s' AND %s AND id IN (SELECT MAX(g.id) FROM lab_jobs g WHERE g.user_id=%d AND g.kind='%s'"
                      " AND g.pack IS NOT NULL AND g.status='complete' AND %s"
                      " GROUP BY g.pack, date(g.created+28800,'unixepoch')%s))"
                      % (k, _daily('result', k), uid, k, _daily('g.result', k),
                         ", shadow_rev(g.pack," + _shadow_key('g.result') + ")" if k == 'next-shadow' else '')
                      for k in DAILY)
            + ")")


DAY_SQL = "date(created+28800,'unixepoch')"  # the Beijing day of a row
TYPE_SQL = {'speaking': "(kind IN ('next-dialog','next-ielts','next-shadow','next-say') OR (kind IN ('next-retell','next-two-check') AND skill='speaking'))",
            'writing': "(kind IN ('next-essay','next-rewrite') OR (kind IN ('next-retell','next-two-check') AND skill!='speaking')"
                       " OR (kind='next-writing' AND skill NOT IN ('speaking','translation')))",
            'translation': "(kind='next-translate' OR (kind='next-writing' AND skill='translation'))"}

LABELS = {'scene': ('口语情景', 'Speaking scene'), 'dialog': ('对话', 'Dialogue'), 'ielts': ('雅思口语练习', 'IELTS speaking practice'),
          'retell': ('复述', 'Retelling'), 'essay': ('作文批改', 'Essay feedback'), 'translate': ('翻译', 'Translation'),
          'rewrite': ('仿写', 'Rewriting'), 'shadow': ('跟读', 'Shadowing'),
          'say': ('单词读音', 'Word sounds'), 'two': ('听两句答一句', 'Two lines, one reply'), 'assess': ('能力测评', 'Skill test'), 'exam': ('考试练习', 'Exam practice'),
          'write': ('写作批改', 'Writing feedback'), 'zh2en': ('中译英', 'Chinese to English')}
VERDICTS = {'natural': ('自然', 'Natural'), 'minor': ('小改', 'Small fixes'), 'rewrite': ('要重写', 'Rewrite')}
SKILLS_EN = {'listening': 'Listening', 'reading': 'Reading', 'vocab': 'Vocabulary', 'grammar': 'Grammar',
             'speaking': 'Speaking', 'writing': 'Writing'}
OUTPUT = {'dialog': 'dialog', 'retell': 'retell', 'essay': 'essay', 'translate': 'translate', 'rewrite': ''}  # #/m/<pack>/output/<this>


# what a refused request says, in the page's language (全英文模式; E1's check 2026-12-01)
ERR = {'筛选条件不对': ('筛选条件不对', 'That filter is not valid'),
       '没有这条记录': ('没有这条记录', 'This record does not exist'),
       '这一处加不进错题本': ('这一处加不进错题本', 'This one cannot be added to the mistake log'),
       '请选择错题要不要一起删': ('请选择错题要不要一起删', 'Choose whether the mistakes go too'),
       '测评和考试的成绩不在这里删': ('测评和考试的成绩不在这里删', 'Test and exam results are not deleted here')}


def _L(pair):
    return ui_lang.L(*pair)


def _load(text):
    try:
        r = json.loads(text or '')
    except ValueError:
        return {}
    return r if isinstance(r, dict) else {}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _day(t):
    return datetime.datetime.fromtimestamp(t, BEIJING).date().isoformat()


def _fixes(r):
    xs = r.get('changes') if 'changes' in r else r.get('fixes')  # 仿写 calls them changes
    return [x for x in xs if isinstance(x, dict)] if isinstance(xs, list) else []


def _norms(r):
    """The mistake cards a result made, by the norm skills_service.mistakes_from_changes gives them (same rule;
    test_history locks it). Matching on the text is exact for old cards too, which have no request id."""
    if isinstance(r.get('sentence'), str) and isinstance(r.get('transcript'), str) and 'accuracy' in r:  # 跟读: its sound cards
        return [('sound:' + nx._norm(w))[:300] for w in _missed(r)]
    if _is_say(r):  # 单词读音: its card, when this one was a sure miss (output_service.say files it on the second in a row)
        return [_say_norm(r['text'])] if _say_missed(r) else []
    out = []
    for ch in _fixes(r):
        frm, to = (ch.get('from') or '').strip(), (ch.get('to') or '').strip()
        if not to or frm in ('', '—') or frm.lower() == to.lower() or len(frm) > 160:
            continue
        out.append(('fix:' + nx._norm(frm + ' > ' + to))[:300])
    return out


def _missed(r):
    """跟读: the words of the sentence the transcript did not have, as the page marks them (compare_words)."""
    return [w['w'] for w in nx.compare_words(r['sentence'], r.get('transcript') or '') if not w['ok']]


def _is_say(r):
    return isinstance(r.get('text'), str) and 'ok' in r and 'tentative' in r and 'heard' in r


def _say_missed(r):
    """A sure miss: a verdict that was not sure (tentative) is not counted as not read right."""
    return r.get('ok') is False and not r.get('tentative')


def _say_norm(text):
    return ('sound:' + text.lower())[:300]  # as output_service.say files it


def _say_items(rows):
    """单词读音's items, from the day's rows (row, result) oldest first: the newest try at each word, with how many tries,
    in the order of those tries."""
    by = {}
    for x, r in rows:
        k = r['text'].lower()
        by[k] = {'row': x, 'r': r, 'tries': by[k]['tries'] + 1 if k in by else 1}
    out = [{'text': v['r']['text'], 'ok': bool(v['r'].get('ok')), 'tentative': bool(v['r'].get('tentative')), 'heard': v['r'].get('heard') or '',
            'note': v['r'].get('note') or '', 'tip': v['r'].get('tip') or '', 'tries': v['tries'], 'at': int(v['row']['created'])} for v in by.values()]
    return sorted(out, key=lambda it: it['at'])


def _two_items(rows):
    """听两句答一句's items, from the day's rows (row, result) oldest first: the newest answer to each question, with how
    many answers, in the order of those answers. The answer itself is never kept (B1), so it is not here."""
    by = {}
    for x, r in rows:
        if r.get('heard_nothing'):  # 没听清: not an answer
            continue
        k = r['question']
        by[k] = {'row': x, 'r': r, 'tries': by[k]['tries'] + 1 if k in by else 1}
    out = [{'question': v['r']['question'], 'question_zh': v['r'].get('zh') or '', 'met': v['r'].get('met') or '', 'note': v['r'].get('note') or '',
            'better': v['r'].get('better') or '', 'save': v['r'].get('save') or '', 'assisted': v['r'].get('assisted'),
            'tries': v['tries'], 'at': int(v['row']['created'])} for v in by.values()]
    return sorted(out, key=lambda it: it['at'])


def _shadow_items(rows):
    """跟读's items, from the day's rows (row, result) oldest first: the newest reading of each sentence, with how many
    times it was read; words (each of the sentence's words in order, ok or not: which one to grey), matched and score
    worked out as the page does (they are not kept)."""
    by, order = {}, []
    for x, r in rows:
        key = r.get('i') if r.get('i') is not None else r.get('sentence')
        if key not in by:
            order.append(key)
            by[key] = {'tries': 0}
        by[key].update(row=x, r=r)
        by[key]['tries'] += 1
    out = []
    for key in order:
        x, r = by[key]['row'], by[key]['r']
        words = nx.compare_words(r['sentence'], r.get('transcript') or '')
        matched = sum(1 for w in words if w['ok'])
        score = nx.pron_score({**r, 'words': words, 'matched': matched})
        out.append({'sentence': r['sentence'], 'i': r.get('i'), 'score': score['total'] if score else None, 'matched': matched, 'total': len(words),
                    'missed': [w['w'] for w in words if not w['ok']], 'words': words, 'sounds': r.get('sounds') or [], 'issues': r.get('issues') or [],
                    'tip': r.get('tip') or '', 'heard': r.get('transcript') or '', 'tries': by[key]['tries'], 'at': int(x['created'])})
    if all(isinstance(it['i'], int) for it in out):
        out.sort(key=lambda it: it['i'])  # in the text's order; 今日好句 is one line
    return out


def _norm_of(ch):
    """One correction's card norm, or '' when it cannot be a card (the rule of _norms, one at a time)."""
    frm, to = (ch.get('from') or '').strip(), (ch.get('to') or '').strip()
    if not to or frm in ('', '—') or frm.lower() == to.lower() or len(frm) > 160:
        return ''
    return ('fix:' + nx._norm(frm + ' > ' + to))[:300]


def _fix_states(c, uid, r):
    """For each correction, in the result's own order: 'kept' (its card is in 错题本 now), 'add' (it can be added: AI
    made more corrections than became cards, or the learner deleted the card), or '' (not a card: nothing was wrong
    before it, or it is too long)."""
    norms = [_norm_of(ch) for ch in _fixes(r)]
    have = set()
    for part in _chunks({n for n in norms if n}):
        have |= {x['norm'] for x in c.execute("SELECT norm FROM next_cards WHERE user_id=? AND source='mistake' AND norm IN (%s)"
                                             % ','.join('?' * len(part)), (uid, *part))}
    return ['kept' if n and n in have else 'add' if n else '' for n in norms]


def _chunks(xs, n=500):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def _cards(c, uid, norms):
    out = []
    for part in _chunks(set(norms)):
        out += [r['id'] for r in c.execute("SELECT id FROM next_cards WHERE user_id=? AND source='mistake' AND norm IN (%s)"
                                           % ','.join('?' * len(part)), (uid, *part))]
    return out


def _saved(c, uid, r):
    """The sentences of this feedback the learner can 收藏 (expressions, 值得收藏, versions, word use) that are in the
    word book now, compared by text as save_card keeps it."""
    texts = []
    for k in ('expressions', 'versions', 'word_use', 'used_well'):
        for x in r.get(k) if isinstance(r.get(k), list) else []:
            t = x.get('text') if isinstance(x, dict) else x if isinstance(x, str) else None
            if isinstance(t, str) and t.strip():
                texts.append(t.strip())
    if isinstance(r.get('keep'), dict) and isinstance(r['keep'].get('text'), str):
        texts.append(r['keep']['text'].strip())
    norms = {nx._norm(t): t for t in texts if nx._norm(t)}
    if not norms:
        return []
    have = {row['norm'] for row in c.execute("SELECT norm FROM next_cards WHERE user_id=? AND COALESCE(source,'')!='mistake' AND norm IN (%s)"
                                             % ','.join('?' * len(norms)), (uid, *norms))}
    return [t for n, t in norms.items() if n in have]


# ---------- what a record is called ----------

def _title(c, uid, pack, cache):
    if pack in cache:
        return cache[pack]
    t = ''
    if pack == 'daily-line':
        t = ui_lang.L('今日好句', 'Line of the day')
    elif pack.startswith('write-'):  # 写作批改 (writing_service): what was written, by its type; 中译英 is its own label
        ws = __import__('writing_service')
        t = ui_lang.L(ws.TYPES[pack[6:]], ws.TYPES_EN[pack[6:]]) if pack[6:] in ws.TYPES and pack != 'write-zh2en' else ''
    elif pack.startswith('scene-'):
        s = __import__('scenarios').SCENES.get(pack[6:])
        t = ui_lang.L(s[1], s[2]) if s else ''
    elif pack.startswith('ielts-p'):
        ie = __import__('ielts_speaking')
        part, _, key = pack[7:].partition('-')
        v = (ie.PART1 if part == '1' else ie.PART2 if part == '2' else {}).get(key)
        t = 'Part %s · %s' % (part, ui_lang.L(v[0], v[1])) if v else ''
    else:
        row = c.execute("SELECT json_extract(content,'$.title') t, json_extract(content,'$.title_en') e FROM lab_packs "
                        "WHERE id=? AND (owner IS NULL OR owner=?)", (pack, uid)).fetchone()
        if row and row['t']:
            t = ui_lang.L(row['t'], row['e'] or row['t'])
    cache[pack] = t
    return t


def _label(kind, pack):
    if kind == 'write' and pack == 'write-zh2en':
        return _L(LABELS['zh2en'])
    return _L(LABELS['scene' if kind == 'dialog' and (pack or '').startswith('scene-') else kind])


def _points(v):
    n = round(v * 100)
    return ui_lang.L('%d 分' % n, '%d/100' % n)


def _band(r):
    """雅思口语's estimate as its practice page writes it: a range, never one number, and nothing estimated when too
    little was said. A record kept before the ranges has only its overall band: the same range is worked out from it."""
    if r.get('thin'):
        return ui_lang.L('样本不够，不估', 'Too little to estimate')
    rng = r.get('range')
    if not (isinstance(rng, list) and len(rng) == 2 and all(_num(v) for v in rng)):
        rng = __import__('ielts_speaking').band_range(r['overall']) if _num(r.get('overall')) else None
    return ui_lang.L('AI 估计 %.1f–%.1f' % tuple(rng), 'AI estimate %.1f–%.1f' % tuple(rng)) if rng else ''


def _score(kind, r):
    if kind in ('dialog', 'translate') and _num(r.get('score')):
        return _points(r['score'])
    if kind == 'retell' and isinstance(r.get('points'), list) and r['points'] and isinstance(r.get('fixes'), list):
        return _points(__import__('output_service').retell_score(r))
    if kind == 'ielts':
        return _band(r)
    if kind == 'essay':
        if r.get('level'):
            return r['level']
        return '%d/20' % sum(r['scores'].values()) if isinstance(r.get('scores'), dict) else ''  # out of 20, not 100 like the others
    if kind == 'write':  # 四六级作文: its band of 15; 雅思: its estimate's range; the others their four scores out of 20, as an essay's
        if 'range' in r and 'criteria' in r:
            rng = r['range']
            return ui_lang.L('AI 估计 %.1f–%.1f' % tuple(rng), 'AI estimate %.1f–%.1f' % tuple(rng)) if isinstance(rng, list) and len(rng) == 2 else ''
        if isinstance(r.get('band'), dict) and r['band'].get('range'):
            return ui_lang.L('%s 分档' % r['band']['range'], 'Band %s/15' % r['band']['range'])
        return '%d/20' % sum(r['scores'].values()) if isinstance(r.get('scores'), dict) else ''
    if kind == 'rewrite' and r.get('verdict') in VERDICTS:
        return _L(VERDICTS[r['verdict']])
    return ''


def _fixed(n):
    return ui_lang.L('改了 %d 处' % n, '%d fix%s' % (n, '' if n == 1 else 'es')) if n else ui_lang.L('没有要改的', 'Nothing to fix')


def _note(kind, r, rounds):
    n = len(_fixes(r))
    if kind == 'dialog':
        bits = [ui_lang.L('说了 %d 句' % len([x for x in rounds if 'heard' in x[1]]), '%d lines' % len([x for x in rounds if 'heard' in x[1]]))] if rounds else []
        if 'challenge_met' in r:
            bits.append(ui_lang.L('挑战完成', 'Challenge met') if r['challenge_met'] else ui_lang.L('挑战没完成', 'Challenge not met'))
        return ' · '.join(bits + [_fixed(n)])
    if kind == 'ielts':
        if _num(r.get('answered')):
            return ui_lang.L('答了 %d 题' % r['answered'], '%d answers' % r['answered']) + ' · ' + _fixed(n)
        if _num(r.get('seconds')) and r['seconds']:
            return ui_lang.L('说了 %d 秒' % r['seconds'], '%d s' % r['seconds']) + ' · ' + _fixed(n)
        return _fixed(n)
    if kind == 'retell' and isinstance(r.get('points'), list) and r['points']:
        got = sum(1 for x in r['points'] if isinstance(x, dict) and x.get('covered'))
        return ui_lang.L('讲到 %d/%d 个要点' % (got, len(r['points'])), '%d of %d points' % (got, len(r['points']))) + ' · ' + _fixed(n)
    return _fixed(n)


def _again(c, uid, kind, pack):
    """Where 再练一次 goes: the practice page itself; nothing when the text is no longer there."""
    if kind == 'dialog' and pack.startswith('scene-'):
        return '#/speak/' + quote(pack[6:], safe='') if pack[6:] in __import__('scenarios').SCENES else ''
    if kind == 'ielts':
        return '#/speak/ielts/' + quote(pack[6:], safe='')  # ielts-p1-<key> → #/speak/ielts/p1-<key>
    if kind == 'say':
        return '#/sounds'  # 发音入门
    if kind == 'two':
        return '#/two/' + quote(pack, safe='') if nx._pack_row(c, uid, pack) else ''
    if kind == 'shadow':
        return '#/' if pack == 'daily-line' else '#/m/' + quote(pack, safe='') + '/listen' if nx._pack_row(c, uid, pack) else ''
    if kind == 'assess':
        return '#/radar/test/' + pack if pack in ('listening', 'reading', 'speaking', 'writing') else '#/radar/test'
    if kind == 'exam':
        return '#/exam/' + quote(pack, safe='')
    if kind == 'write':  # 写作批改: its page, on the same type (#/write/<type>)
        return '#/write/' + quote(pack[6:], safe='') if pack.startswith('write-') else '#/write'
    if kind in OUTPUT and nx._pack_row(c, uid, pack):
        return '#/m/' + quote(pack, safe='') + '/output' + ('/' + OUTPUT[kind] if OUTPUT[kind] else '')
    return ''


# ---------- the rows of one record ----------

def _rounds(c, uid, row):
    """The rows before a record that belong to it, oldest first, as (row, result): a dialog's turns and its opening,
    IELTS Part 1's answers. Same account and pack, after the previous record there, each within GAP of the next, at
    most the lines a round can have; an opening is where a dialog starts. Nothing else ties them together (no shared id)."""
    _fns(c)
    kind, pack = row['kind'], row['pack'] or ''
    if kind in DAILY:  # 跟读, 单词读音: the day's other rows of this text (with what was practised kept)
        revision, args = _revision(row, c)
        return [(x, _load(x['result'])) for x in c.execute(
            "SELECT id, request_id, result, created FROM lab_jobs WHERE user_id=? AND kind=? AND pack=? AND status='complete' "
            "AND id!=? AND " + DAY_SQL + "=date(?+28800,'unixepoch') AND " + _daily('result', kind, rows=True) + revision + " ORDER BY created, id",
            (uid, kind, pack, row['id'], row['created'], *args))]
    if kind == 'next-dialog':
        most = __import__('output_service').DIALOG_LINES
    elif kind == 'next-ielts' and pack.startswith('ielts-p1-'):
        most = len(__import__('ielts_speaking').PART1.get(pack[9:], ('', '', ()))[2]) or 6
    else:
        return []
    prev = c.execute("SELECT MAX(created) m FROM lab_jobs WHERE user_id=? AND kind=? AND pack=? AND status='complete' AND created<? AND "
                     + _rec(uid), (uid, kind, pack, row['created'])).fetchone()['m'] or 0
    out, t, lines = [], row['created'], 0
    for x in c.execute("SELECT id, request_id, result, created FROM lab_jobs WHERE user_id=? AND kind=? AND pack=? AND status='complete' "
                       "AND created>? AND created<? ORDER BY created DESC, id DESC LIMIT ?", (uid, kind, pack, prev, row['created'], most * 2 + 2)):
        r = _load(x['result'])
        if t - x['created'] > GAP:
            break
        if 'heard' in r:
            if lines == most:
                break
            lines += 1
        elif 'scene' not in r:
            continue
        out.append((x, r))
        t = x['created']
        if 'scene' in r:  # the opening: the AI's first line, the start of this dialog
            break
    return out[::-1]


def _round(c, uid, row):
    """This is the learner's nth go at this practice (same kind and text)."""
    _fns(c)
    return c.execute("SELECT COUNT(*) n FROM lab_jobs WHERE user_id=? AND kind=? AND pack=? AND status='complete' AND created<=? AND "
                     + _rec(uid), (uid, row['kind'], row['pack'], row['created'])).fetchone()['n']


def _minutes(kind, r, rounds, row):
    if rounds:
        return max(1, math.ceil((row['created'] - rounds[0][0]['created']) / 60))
    if kind == 'ielts' and _num(r.get('seconds')) and r['seconds']:
        return max(1, math.ceil(r['seconds'] / 60))
    return None


def _job_item(c, uid, row, cache, r=None, rounds=None):
    kind = JOB_KINDS[row['kind']]
    r = _load(row['result']) if r is None else r
    rounds = _rounds(c, uid, row) if rounds is None and kind in ('dialog', 'shadow', 'say', 'two') else rounds or []
    if kind == 'say':
        items = _say_items(rounds + [(row, r)])
        n = len(items)
        missed = sum(1 for it in items if not it['ok'] and not it['tentative'])
        return {'id': 'j%d' % row['id'], 'kind': kind, 'type': 'speaking', 'title': ui_lang.L('%d 个词' % n, '%d word%s' % (n, '' if n == 1 else 's')),
                'label': _label(kind, row['pack']), 'at': int(row['created']), 'day': _day(row['created']), 'score': '',
                'note': ui_lang.L('%d 个没读准' % missed, '%d to work on' % missed) if missed else ui_lang.L('都读准了', 'All clear'),
                'round': None, 'open': '', 'items': items}
    if kind == 'two':
        items = _two_items(rounds + [(row, r)])
        met = sum(1 for it in items if it['met'] == 'met')
        return {'id': 'j%d' % row['id'], 'kind': kind, 'type': 'speaking' if row['skill'] == 'speaking' else 'writing',
                'title': _title(c, uid, row['pack'] or '', cache), 'label': _label(kind, row['pack']), 'at': int(row['created']),
                'day': _day(row['created']), 'score': ui_lang.L('答到了 %d / %d' % (met, len(items)), '%d/%d met' % (met, len(items))),
                'note': '', 'round': None, 'open': '', 'items': items}
    if kind == 'shadow':
        items = _shadow_items(rounds + [(row, r)])
        label = _label(kind, row['pack'])
        if r.get('variant_level'):
            label += ' · ' + ui_lang.L('改写 ', 'Rewrite ') + r['variant_level']
        scored = [it['score'] for it in items if it['score'] is not None]
        missed = {w for it in items for w in it['missed']}
        note = ui_lang.L('读了 %d 句' % len(items), '%d sentence%s' % (len(items), '' if len(items) == 1 else 's')) + ' · ' + (
            ui_lang.L('%d 个词没读准' % len(missed), '%d word%s to work on' % (len(missed), '' if len(missed) == 1 else 's')) if missed
            else ui_lang.L('都读准了', 'All clear'))
        return {'id': 'j%d' % row['id'], 'kind': kind, 'type': 'speaking', 'title': _title(c, uid, row['pack'] or '', cache),
                'label': label, 'at': int(row['created']), 'day': _day(row['created']),
                'score': ui_lang.L('平均 %d 分' % round(sum(scored) / len(scored)), 'avg %d' % round(sum(scored) / len(scored))) if scored else '',
                'note': note, 'round': None, 'open': '', 'items': items}
    typ = 'speaking' if kind in ('dialog', 'ielts') or (kind == 'retell' and row['skill'] == 'speaking') else \
        'translation' if kind == 'translate' or (kind == 'write' and row['skill'] == 'translation') else 'writing'
    return {'id': 'j%d' % row['id'], 'kind': kind, 'type': typ, 'title': _title(c, uid, row['pack'] or '', cache),
            'label': _label(kind, row['pack']), 'at': int(row['created']), 'day': _day(row['created']),
            'score': _score(kind, r), 'note': _note(kind, r, rounds), 'round': _round(c, uid, row), 'open': ''}


JUDGED = ('speaking', 'writing')  # the tests the AI judges (ability_radar.judged): their feedback is in lab_jobs


def _assess_item(row):
    dims = dict(__import__('ability_radar').DIMS)
    return {'id': 'a%d' % row['id'], 'kind': 'assess', 'type': 'assess',
            'title': ui_lang.L(dims.get(row['skill'], row['skill']), SKILLS_EN.get(row['skill'], row['skill'])),
            'label': _L(LABELS['assess']), 'at': int(row['created']), 'day': _day(row['created']), 'score': row['level'] or '',
            'note': '', 'round': None, 'open': '' if row['skill'] in JUDGED else '#/radar'}  # 口语/写作: its own feedback, as the others


def _assess_job(c, uid, row):
    """A 口语/写作测评's AI feedback (lab_jobs, kind next-assess-<skill>): by the request id the test keeps (detail.rid),
    an older test's by its job just before it. None for 阅读/听力 (no AI) or when it has gone (180 days)."""
    if row['skill'] not in JUDGED:
        return None
    rid, kind = _load(row['detail']).get('rid'), 'next-assess-' + row['skill']
    if rid:
        return c.execute("SELECT id, result FROM lab_jobs WHERE user_id=? AND request_id=? AND kind=? AND status='complete'",
                         (uid, str(rid), kind)).fetchone()
    # an older test (no rid): its job is the latest in the 10 minutes before it, and after the test before it of the same
    # skill, so a deleted feedback is not stood in for by the earlier test's (which deleting again would take too)
    before = c.execute('SELECT MAX(created) FROM next_assess WHERE user_id=? AND skill=? AND created<?', (uid, row['skill'], row['created'])).fetchone()[0]
    return c.execute("SELECT id, result FROM lab_jobs WHERE user_id=? AND kind=? AND status='complete' AND created BETWEEN ? AND ? "
                     "ORDER BY created DESC LIMIT 1", (uid, kind, max(row['created'] - 10 * 60, (before or 0) + 1e-6), row['created'])).fetchone()


def _exam_item(row):
    e = __import__('exam_service').EXAMS.get(row['exam']) or {}
    mins = max(1, math.ceil((row['seconds'] or 0) / 60)) if row['seconds'] else 0
    return {'id': 'x%d' % row['id'], 'kind': 'exam', 'type': 'exam', 'title': e.get('title', row['exam']),
            'label': _L(LABELS['exam']), 'at': int(row['created']), 'day': _day(row['created']),
            'score': '%d/%d' % (row['score'], row['total']), 'note': ui_lang.L('用时 %d 分钟' % mins, '%d min' % mins) if mins else '',
            'round': None, 'open': '#/exam/' + quote(row['exam'], safe='')}


def _table(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


# ---------- 1. the list ----------

def _sources(typ, kind):
    if kind:
        return ('assess',) if kind == 'assess' else ('exam',) if kind == 'exam' else ('job',)
    if typ:
        return ('assess',) if typ == 'assess' else ('exam',) if typ == 'exam' else ('job',)
    return ('job', 'assess', 'exam')


def _where(src, uid, typ, kind, pack, before, version, c=None):
    if src == 'job':
        w, a = ["user_id=?", "status='complete'", _rec(uid)], [uid]
        if kind:
            w.append('kind=?'); a.append(JOB_OF[kind])
        if kind == 'shadow' and version:
            q, vs = _in('result', _same_text(c, pack, version) if c is not None else (version,))
            w.append(q[5:]); a.extend(vs)
        if typ:
            w.append(TYPE_SQL[typ])
        col = 'pack'
    else:
        w, a, col = ['user_id=?'], [uid], 'skill' if src == 'assess' else 'exam'
    if pack:
        w.append(col + '=?'); a.append(pack)
    if before is not None:
        w.append('created<?'); a.append(before)
    return ' AND '.join(w), a


TABLE = {'job': 'lab_jobs', 'assess': 'next_assess', 'exam': 'next_exam_results'}
COLS = {'job': 'id, request_id, kind, pack, skill, result, created', 'assess': 'id, skill, level, detail, created',
        'exam': 'id, exam, score, total, seconds, created'}


def listing(c, uid, q):
    _fns(c)
    one = lambda k: (q.get(k) or [''])[0]
    typ, kind, pack = one('type'), one('kind'), one('pack')
    if (typ and typ not in TYPES) or (kind and kind not in KINDS) or (pack and not kind):
        return {'error': _L(ERR['筛选条件不对'])}, 400
    try:
        limit = max(1, min(MAX_LIMIT, int(one('limit') or LIMIT)))
        before = float(one('before')) if one('before') else None
    except ValueError:
        return {'error': _L(ERR['筛选条件不对'])}, 400
    if typ and kind and (kind in ('assess', 'exam') or typ in ('assess', 'exam')) and kind != typ:
        return {'items': [], 'more': False, 'total': 0, 'last': None}, 200  # e.g. a translation that is a test: none
    rows, total, last = [], 0, None
    for src in _sources(typ, kind):
        if not _table(c, TABLE[src]):
            continue
        w, a = _where(src, uid, typ, kind, pack, before, one('shadow_version'), c)
        rows += [(r['created'], src, r) for r in c.execute('SELECT %s FROM %s WHERE %s ORDER BY created DESC, id DESC LIMIT ?'
                                                           % (COLS[src], TABLE[src], w), (*a, limit + 1))]
        w, a = _where(src, uid, typ, kind, pack, None, one('shadow_version'), c)
        n = c.execute('SELECT COUNT(*) n, MAX(created) m FROM %s WHERE %s' % (TABLE[src], w), a).fetchone()
        total += n['n']
        last = n['m'] if n['m'] is not None and (last is None or n['m'] > last) else last
    rows.sort(key=lambda x: -x[0])
    cache = {}
    items = [_job_item(c, uid, r, cache) if src == 'job' else _assess_item(r) if src == 'assess' else _exam_item(r)
             for _, src, r in rows[:limit]]
    for it in items:
        it.pop('items', None)  # 跟读's sentences, 单词读音's words, 听两句答一句's questions: on the record only
    # marks: 做题记录 are kept (which items were given and answered, no feedback to list): 删除全部记录 deletes them too,
    # so the page offers it to someone who has only done questions (B6 12-15). 内测版 only, where they are kept
    marks = {'marks': any(c.execute(f'SELECT 1 FROM {t} WHERE user_id=? LIMIT 1', (uid,)).fetchone()
                          for t in ('item_ledger', 'item_exposures'))} if nx.phase1() else {}  # a copy on the phone is only in the second
    heard = {'heard': __import__('relisten_service').heard_any(c, uid)} if nx.phase1() else {}  # 清空随身听记录, offered with or without a practice record
    return {'items': items, 'more': len(rows) > limit, 'total': total, 'last': int(last) if last is not None else None, **marks, **heard}, 200


# ---------- 2. one record ----------

def _job(c, uid, rid):
    _fns(c)
    if not (rid[:1] == 'j' and rid[1:].isdigit()):
        return None
    return c.execute("SELECT id, request_id, kind, pack, skill, result, answer, created FROM lab_jobs WHERE id=? AND user_id=? AND status='complete' AND "
                     + _rec(uid), (int(rid[1:]), uid)).fetchone()


def one(c, uid, rid):
    if rid[:1] in ('a', 'x') and rid[1:].isdigit():
        src = 'assess' if rid[0] == 'a' else 'exam'
        if not _table(c, TABLE[src]):
            return {'error': _L(ERR['没有这条记录'])}, 404
        row = c.execute('SELECT %s FROM %s WHERE id=? AND user_id=?' % (COLS[src], TABLE[src]), (int(rid[1:]), uid)).fetchone()
        if not row:
            return {'error': _L(ERR['没有这条记录'])}, 404
        item = _assess_item(row) if src == 'assess' else _exam_item(row)
        pack = row['skill'] if src == 'assess' else row['exam']
        job = _assess_job(c, uid, row) if src == 'assess' else None
        r = _load(job['result']) if job else None  # 口语/写作测评: the feedback as the page got it
        return {**item, 'lang': (r or {}).get('lang') or 'zh', 'minutes': None, 'result': r, 'answer': None, 'said': None,
                'fixes': {'total': len(_fixes(r)), 'kept': len(_cards(c, uid, _norms(r)))} if r else None, 'saved': [],
                'again': _again(c, uid, src, pack)}, 200
    row = _job(c, uid, rid)
    if not row:
        return {'error': _L(ERR['没有这条记录'])}, 404
    kind, r = JOB_KINDS[row['kind']], _load(row['result'])
    rounds = _rounds(c, uid, row)
    item = _job_item(c, uid, row, {}, r, rounds)
    if kind == 'retell' and 'score' not in r and isinstance(r.get('points'), list) and r['points'] and isinstance(r.get('fixes'), list):
        r['score'] = __import__('output_service').retell_score(r)  # as the page got it (added after the result was kept)
    if kind == 'essay' and 'score' not in r and isinstance(r.get('scores'), dict):
        r['score'] = __import__('output_service').essay_score(r)
    said = [x[1]['heard'] for x in rounds if isinstance(x[1].get('heard'), str)] if rounds and kind not in ('shadow', 'say', 'two') else None
    del item['open']
    if kind == 'shadow':  # fixes: the words not read right (newest reading of each sentence), and those in the mistake book
        missed = sorted({w for it in item['items'] for w in it['missed']})
        fixes = {'total': len(missed), 'kept': len(_cards(c, uid, [('sound:' + nx._norm(w))[:300] for w in missed]))}
    elif kind == 'two':  # no mistake cards; 收藏 is the phrase to learn of each answer, in the word book now or not
        fixes = {'total': 0, 'kept': 0}
    elif kind == 'say':  # the words not read right for sure (newest try at each), and those in the mistake book
        missed = [it['text'] for it in item['items'] if not it['ok'] and not it['tentative']]
        fixes = {'total': len(missed), 'kept': len(_cards(c, uid, [_say_norm(w) for w in missed]))}
    else:
        fixes = {'total': len(_fixes(r)), 'kept': len(_cards(c, uid, _norms(r))), 'each': _fix_states(c, uid, r)}
    return {**item, 'lang': r.get('lang') or 'zh', 'minutes': _minutes(kind, r, rounds, row), 'result': r, 'answer': row['answer'], 'said': said,
            'fixes': fixes, 'saved': _saved(c, uid, {'expressions': [it['save'] for it in item['items']]} if kind == 'two' else r),
            'again': _again(c, uid, kind, row['pack'] or '')}, 200


ANSWER_KINDS = ('next-essay', 'next-retell', 'next-translate', 'next-rewrite')


def keep_answer(c, uid, request_id, text):
    """练习记录 「你写的」 (二期, the owner 2026-12-01): what the learner typed for this AI result, on its lab_jobs row,
    from this release on. Essay, typed retelling, translation, rewrite only, at their own input limits. It goes with the
    row: 180 days, deleting the record, deleting the account; the export has it. Not committed here (the caller's
    next write commits)."""
    if not uid or not request_id or not isinstance(text, str) or not text.strip():
        return
    c.execute("UPDATE lab_jobs SET answer=? WHERE user_id=? AND request_id=? AND status='complete' AND answer IS NULL AND kind IN (%s)"
              % ','.join('?' * len(ANSWER_KINDS)), (text, uid, str(request_id), *ANSWER_KINDS))


def origin(c, uid, request_id, cache=None):
    """错题卡的「来自 …」 (B2): the record a mistake card came from, by the request id the card keeps (extra.rid);
    None when there is none or the record has gone (deleted, or past 180 days)."""
    _fns(c)
    if not request_id:
        return None
    row = c.execute("SELECT id, kind, pack, created FROM lab_jobs WHERE user_id=? AND request_id=? AND status='complete' AND "
                    + _rec(uid), (uid, str(request_id))).fetchone()
    if not row:  # a 口语/写作测评's mistakes: that test's record
        a = c.execute("SELECT id, skill, level, detail, created FROM next_assess WHERE user_id=? AND skill IN ('speaking','writing') AND "
                      "CASE WHEN json_valid(detail) THEN json_extract(detail,'$.rid') END=?", (uid, str(request_id))).fetchone() if _table(c, 'next_assess') else None
        return {k: v for k, v in _assess_item(a).items() if k in ('id', 'label', 'title', 'at')} if a else None
    return {'id': 'j%d' % row['id'], 'label': _label(JOB_KINDS[row['kind']], row['pack']),
            'title': _title(c, uid, row['pack'] or '', {} if cache is None else cache), 'at': int(row['created'])}


def source_of(c, uid, card, cache=None):
    """错题卡的「来自 …」 for a next_cards row (B2: vocab_service.card_out, nx.cards): {id, label, title, at} or None.
    A card with extra.rid (the request id of the practice that first made it) is that record; an older card is the
    record of its pack and kind (extra.kind) made in the minutes before the card whose corrections give the card's
    text (the rule _norms shares with mistakes_from_changes). None when it is not a mistake card or nothing matches
    (deleted, or past 180 days)."""
    _fns(c)
    get = (lambda k: card[k] if k in card.keys() else None) if hasattr(card, 'keys') else (lambda k: None)
    if (get('source') or '') != 'mistake':
        return None
    extra = get('extra')
    if isinstance(extra, str):
        try:
            extra = json.loads(extra or '{}')
        except ValueError:
            extra = {}
    extra = extra if isinstance(extra, dict) else {}
    if extra.get('rid'):
        return origin(c, uid, extra['rid'], cache)
    if not get('pack') or not _num(get('created')) or not get('norm'):
        return None
    kinds = [JOB_OF[extra['kind']]] if extra.get('kind') in JOB_OF else list(JOB_KINDS)
    for row in c.execute("SELECT id, kind, pack, result, created FROM lab_jobs WHERE user_id=? AND pack=? AND status='complete' AND kind IN (%s) "
                         "AND created BETWEEN ? AND ? AND " % ','.join('?' * len(kinds)) + _rec(uid) + " ORDER BY created DESC",
                         (uid, get('pack'), *kinds, get('created') - 10 * 60, get('created') + 60)):
        if get('norm') in _norms(_load(row['result'])):
            return {'id': 'j%d' % row['id'], 'label': _label(JOB_KINDS[row['kind']], row['pack']),
                    'title': _title(c, uid, row['pack'] or '', {} if cache is None else cache), 'at': int(row['created'])}
    return None


# ---------- 3. delete ----------

def _remove(c, uid, rows, results, mistakes):
    """Deletes these lab_jobs rows (with the disputes on them and the 周报 sentences kept from them); with mistakes, the
    mistake cards the results made, as delete_card does (their review history stays, unlinked). Returns the cards gone."""
    ids = [r['id'] for r in rows]
    if _table(c, 'task_outcomes'):  # what these practices left as learning evidence goes with them (B6, 12-15)
        for part in _chunks(['ai:' + r['request_id'] for r in rows if r['request_id']]):
            q = ','.join('?' * len(part))
            c.execute("DELETE FROM learning_events WHERE user_id=? AND node LIKE 'u:%%' AND source IN (%s)" % q, (uid, *part))
            c.execute('DELETE FROM task_outcomes WHERE user_id=? AND attempt IN (%s)' % q, (uid, *part))
        for job in ids:
            c.execute('DELETE FROM task_outcomes WHERE user_id=? AND attempt LIKE ?', (uid, f'redo:{job}:%'))
    for part in _chunks(['j%d' % x for x in ids]):  # its 「让 AI 听一下」 tries (resay): they hold the learner's line
        ids += [x[0] for x in c.execute("SELECT id FROM lab_jobs WHERE user_id=? AND kind='next-resay' AND CASE WHEN json_valid(result) "
                                        "THEN json_extract(result,'$.record') END IN (%s)" % ','.join('?' * len(part)), (uid, *part))]
    gone = 0
    if mistakes:
        norms = [n for r in results for n in _norms(r)]
        for part in _chunks(_cards(c, uid, norms)):
            q = ','.join('?' * len(part))
            gone += c.execute('DELETE FROM next_cards WHERE user_id=? AND id IN (%s)' % q, (uid, *part)).rowcount
            c.execute('UPDATE next_reviews SET card=-card WHERE user_id=? AND card IN (%s)' % q, (uid, *part))
            if _table(c, 'next_meets'):
                c.execute('DELETE FROM next_meets WHERE user_id=? AND card IN (%s)' % q, (uid, *part))
    if _table(c, 'next_evidence'):
        for part in _chunks({'ev:' + r['request_id'] for r in rows if r['request_id']}):
            c.execute('DELETE FROM next_evidence WHERE user_id=? AND source IN (%s)' % ','.join('?' * len(part)), (uid, *part))
    for part in _chunks(ids):
        q = ','.join('?' * len(part))
        if _table(c, 'feedback_disputes'):
            c.execute('DELETE FROM feedback_disputes WHERE job IN (%s)' % q, part)  # these ids are the learner's own rows
        if _table(c, 'teaching_corrections'):  # the old dispute route's copy of the result (ai_quota.prune drops it at 180 days too)
            c.execute("DELETE FROM teaching_corrections WHERE kind='feedback' AND ref IN (%s)" % q, part)
        if _table(c, 'next_meets'):
            c.execute('DELETE FROM next_meets WHERE user_id=? AND job IN (%s)' % q, (uid, *part))
        c.execute('DELETE FROM lab_jobs WHERE user_id=? AND id IN (%s)' % q, (uid, *part))
    return gone


def keep(c, uid, data):
    """POST /api/next/history/keep {id, i}: correction i of this record becomes a mistake card, as the first few did
    when the practice was marked (skills_service.mistakes_from_changes: the same norm, the practice's request id, so
    the card says 「来自 …」 and goes with the record when the learner chooses so). Nothing new is noted for 周报."""
    row = _job(c, uid, str(data.get('id') or ''))
    if not row:
        return {'error': _L(ERR['没有这条记录'])}, 404
    r, i = _load(row['result']), data.get('i')
    fixes = _fixes(r)
    if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(fixes) or not _norm_of(fixes[i]):
        return {'error': _L(ERR['这一处加不进错题本'])}, 400
    ch, kind = fixes[i], JOB_KINDS[row['kind']]
    if _fix_states(c, uid, r)[i] == 'kept':  # a second tap: the card is there, and is left as it is (not brought back to today)
        return {'ok': True, 'fixes': {'total': len(fixes), 'kept': len(_cards(c, uid, _norms(r))), 'each': _fix_states(c, uid, r)}}, 200
    frm, to = (ch.get('from') or '').strip(), (ch.get('to') or '').strip()
    answer = row['answer'] if 'answer' in row.keys() and isinstance(row['answer'], str) else ''
    ctx = next((x for x in nx.sentences(answer) if frm.lower() in x.lower()), '')[:600]
    sk = __import__('skills_service')
    sk.add_mistake(c, uid, 'fix', to, _norm_of(ch), ch.get('why') or '', ctx, row['skill'], ch.get('node'), row['pack'],
                   {'from': frm, 'kind': kind, 'rid': str(row['request_id'])}, commit=False)
    c.commit()
    return {'ok': True, 'fixes': {'total': len(fixes), 'kept': len(_cards(c, uid, _norms(r))), 'each': _fix_states(c, uid, r)}}, 200


def _mistakes(data):
    m = data.get('mistakes')
    return m if isinstance(m, bool) else None


def delete(c, uid, data):
    m = _mistakes(data)
    rid = str(data.get('id') or '')
    if m is None:
        return {'error': _L(ERR['请选择错题要不要一起删']), 'code': 'mistakes'}, 400
    if rid[:1] == 'x' or (rid[:1] == 'a' and not rid[1:].isdigit()):
        return {'error': _L(ERR['测评和考试的成绩不在这里删'])}, 400
    if rid[:1] == 'a':
        # 口语/写作测评 (opened since 0012, with what was said or written): its AI feedback goes (lab_jobs); the result
        # stays in next_assess (a level, no text) for 进步 and the radar, as every record's score does
        a = c.execute('SELECT id, skill, detail, created FROM next_assess WHERE id=? AND user_id=?', (int(rid[1:]), uid)).fetchone() \
            if _table(c, 'next_assess') else None
        job = _assess_job(c, uid, a) if a else None
        if not job:
            return {'error': _L(ERR['没有这条记录'])}, 404
        job = c.execute('SELECT id, request_id, result FROM lab_jobs WHERE id=?', (job['id'],)).fetchone()
        gone = _remove(c, uid, [job], [_load(job['result'])], m)
        c.commit()
        return {'ok': True, 'mistakes': gone}, 200
    row = _job(c, uid, rid)
    if not row:
        return {'error': _L(ERR['没有这条记录'])}, 404
    r = _load(row['result'])
    rounds = _rounds(c, uid, row)
    gone = _remove(c, uid, [row] + [x[0] for x in rounds], [r] + [x[1] for x in rounds], m)  # 跟读: every reading's cards
    c.commit()
    return {'ok': True, 'mistakes': gone}, 200


def delete_all(c, uid, data):
    """Every record from lab_jobs, and the rest of those practices' rows too (a dialog left before its end, Part 1
    answers without the feedback), 口语/写作测评's feedback included; a job still being answered is left to finish.
    The results of 测评 and 考试 stay (next_assess, next_exam_results: levels and scores, no text)."""
    _fns(c)
    m = _mistakes(data)
    if m is None:
        return {'error': _L(ERR['请选择错题要不要一起删']), 'code': 'mistakes'}, 400
    kinds = tuple(JOB_KINDS) + ('next-resay',) + tuple('next-assess-' + k for k in JUDGED)  # 再说一遍 too; 测评's feedback too (its results stay)
    q = ','.join('?' * len(kinds))
    records = c.execute("SELECT COUNT(*) FROM lab_jobs WHERE user_id=? AND status='complete' AND " + _rec(uid), (uid,)).fetchone()[0]
    rows = c.execute("SELECT id, request_id, result FROM lab_jobs WHERE user_id=? AND status!='pending' AND kind IN (%s)" % q, (uid, *kinds)).fetchall()
    gone = _remove(c, uid, rows, [_load(r['result']) for r in rows], m)  # every row's cards (跟读 files them per reading)
    # 做题记录 too (G1 contract, B6 12-15): which items were given, help and answers seen, and each item's firsts.
    # A question answered before still counts as an old one: its answer in learning_events stays (event_service.answered_before).
    # Only what the ledger alone knew is new again: the exam's reading, an answer seen and never given (G1 12-15)
    c.execute('DELETE FROM item_exposures WHERE user_id=?', (uid,))
    c.execute('DELETE FROM item_ledger WHERE user_id=?', (uid,))
    c.execute("DELETE FROM learning_events WHERE user_id=? AND node LIKE 'u:%'", (uid,))  # listening answers have no job
    c.execute('DELETE FROM task_outcomes WHERE user_id=?', (uid,))
    __import__('say_service').blank_reviews(c, uid)  # the answers on 存下来的说法; the lines and when they are due stay, as words do
    c.commit()
    return {'ok': True, 'records': records, 'mistakes': gone}, 200


# ---------- 改完马上再写、再说 (the owner 2026-12-01; pages B9, interface in the shared notes scenes/redo-api.md) ----------
# After a correction the learner writes the corrected part again (the page blanks it and compares on the device, no AI)
# or says the corrected sentence again (heard by the learner, or by AI on request: resay). Each try is one row in
# next_redo, for 「被改以后自己改对」. The row hangs on the practice row (ON DELETE CASCADE): it goes when the record is
# deleted, at 180 days (ai_quota.prune) and with the account (account_data: a user_id table).

FIX_TYPES = {'article': ('冠词', 'Articles'), 'tense': ('时态', 'Tenses'), 'agreement': ('主谓一致', 'Agreement'),
             'preposition': ('介词', 'Prepositions'), 'form': ('词形', 'Word forms'), 'word': ('用词', 'Word choice'),
             'collocation': ('搭配', 'Collocations'), 'spelling': ('拼写', 'Spelling'), 'order': ('语序', 'Word order'),
             'register': ('语域', 'Register'), 'cohesion': ('衔接', 'Linking'), 'other': ('其他', 'Other')}
SAY_KINDS = ('dialog', 'ielts', 'two')  # what is said again; the others are written again
MARK = re.compile(r'\[\[|\]\]')


def types():
    """GET /api/next/history/types: the correction types' names, in the page's language."""
    return {'types': {k: _L(v) for k, v in FIX_TYPES.items()}}, 200


def _redo_table(c):
    c.execute('CREATE TABLE IF NOT EXISTS next_redo(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), '
              'job INTEGER NOT NULL REFERENCES lab_jobs(id) ON DELETE CASCADE, i INTEGER NOT NULL, how TEXT NOT NULL, ok INTEGER, '
              'created REAL NOT NULL, UNIQUE(user_id, job, i, how))')


def _redo_items(c, uid, rid):
    """(row, kind, items) of a record whose corrections can be done again; items [{i, text, from, to}], text being what
    to say again for a spoken one: the learner's own line with the correction made in it when the line is known
    (said), else the corrected part; 听两句答一句's better sentence. (None, None, None) when there is no such record."""
    row = _job(c, uid, rid)
    if not row:
        return None, None, None
    body, status = one(c, uid, rid)
    if status != 200:
        return None, None, None
    kind = body['kind']
    if kind == 'two':
        return row, kind, [{'i': n, 'text': MARK.sub('', it['better']), 'from': '', 'to': MARK.sub('', it['better'])}
                           for n, it in enumerate(body['items']) if it.get('better')]
    if kind in ('shadow', 'say'):
        return row, kind, []
    said = body.get('said') or []
    out = []
    for n, ch in enumerate(_fixes(body['result'] or {})):
        frm, to = (ch.get('from') or '').strip(), (ch.get('to') or '').strip()
        if not to:
            continue
        out.append({'i': n, 'text': _corrected(said, frm, to) if kind in SAY_KINDS else to, 'from': frm, 'to': to})
    return row, kind, out


def _corrected(said, frm, to):
    """The first of the learner's lines that has frm as whole words ('is' is not the one in 'This', 'a' not the one in
    'have'), with the correction made in it; else just the corrected part."""
    if frm:
        pat = re.compile(r"(?<![A-Za-z0-9'])" + re.escape(frm) + r"(?![A-Za-z0-9'])", re.I)
        for line in said:
            m = pat.search(line)
            if m:
                return line[:m.start()] + to + line[m.end():]
    return to


def record_id(c, uid, rid='', request_id=''):
    """The record's id (j123) from either its id or a practice's request id (the page knows only that right after the
    practice, B9): the row with that request id when it is a record, else the record of its day (跟读, 单词读音,
    听两句答一句, whose record is the day's newest row). '' when there is none."""
    _fns(c)
    if rid:
        return str(rid)
    if not request_id:
        return ''
    row = c.execute("SELECT id, kind, pack, created, result FROM lab_jobs WHERE user_id=? AND request_id=? AND status='complete'",
                    (uid, str(request_id)[:120])).fetchone()
    if not row:
        return ''
    if _job(c, uid, 'j%d' % row['id']):
        return 'j%d' % row['id']
    if row['kind'] in DAILY:
        revision, args = _revision(row, c)
        rec = c.execute("SELECT id FROM lab_jobs WHERE user_id=? AND kind=? AND pack IS ? AND status='complete' AND " + DAY_SQL +
                        "=date(?+28800,'unixepoch') AND " + _rec(uid) + revision, (uid, row['kind'], row['pack'], row['created'], *args)).fetchone()
        return 'j%d' % rec['id'] if rec else ''
    return ''


def redo_get(c, uid, q):
    """GET /api/next/history/redo?id=j123 (or ?rid=<request id>) -> {id, kind, say, items: [{i, text, from, to}],
    done: [{i, how, ok, at}]}."""
    rid = record_id(c, uid, (q.get('id') or [''])[0], (q.get('rid') or [''])[0])
    row, kind, items = _redo_items(c, uid, rid)
    if not row:
        return {'error': _L(('没有这条记录', 'No such record'))}, 404
    _redo_table(c)
    done = [{'i': r['i'], 'how': r['how'], 'ok': None if r['ok'] is None else bool(r['ok']), 'at': int(r['created'])}
            for r in c.execute('SELECT i, how, ok, created FROM next_redo WHERE user_id=? AND job=? ORDER BY i, how', (uid, row['id']))]
    return {'id': rid, 'kind': kind, 'say': kind in SAY_KINDS, 'items': items, 'done': done}, 200


def _note_redo(c, uid, job, i, how, ok):
    _redo_table(c)
    c.execute('INSERT INTO next_redo(user_id, job, i, how, ok, created) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id, job, i, how) '
              'DO UPDATE SET ok=excluded.ok, created=excluded.created', (uid, job, i, how, None if ok is None else int(ok), __import__('time').time()))
    if __import__('next_service').phase1():  # 改错重做 done or not, as the learner (or the page) reports it
        __import__('event_service').outcome(c, uid, 'redo:' + how, f'tf:redo:{job}:{i}', f'redo:{job}:{i}:{how}', ok, 'self')


def redo(c, uid, data):
    """POST /api/next/history/redo {id, i, how: 'write'|'say', ok: true|false|null, operation_id?}: one try at a correction, written
    again (compared on the device) or said again (heard by the learner: ok null). The latest try of each counts."""
    row, kind, items = _redo_items(c, uid, record_id(c, uid, str(data.get('id') or ''), str(data.get('rid') or '')))
    if not row:
        return {'error': _L(('没有这条记录', 'No such record'))}, 404
    i, how, ok = data.get('i'), data.get('how'), data.get('ok')
    if (not isinstance(i, int) or isinstance(i, bool) or i not in {it['i'] for it in items} or how not in ('write', 'say')
            or not (ok is None or isinstance(ok, bool))):
        return {'error': _L(('这一处不能再练', 'This one cannot be done again'))}, 400
    op = data.get('operation_id')
    if 'operation_id' in data:
        from vocab_service import _valid_review_id
        if not _valid_review_id(op):
            return {'error': _L(('保存标识不正确', 'Invalid operation ID'))}, 400
    with c:
        if op:
            # Slash is outside the client ID alphabet. Only the parent job ID is needed for cleanup.
            scope = [uid, row['id'], i, how, op]
            key = 'redo/%d/' % row['id'] + hashlib.sha256(json.dumps(scope).encode()).hexdigest()
            fingerprint = hashlib.sha256(json.dumps([*scope, ok]).encode()).hexdigest()
            if not c.in_transaction:
                c.execute('BEGIN IMMEDIATE')
            # A deletion (and possible rowid reuse) can race the initial correction lookup.
            current = _job(c, uid, rid_of(row))
            if not current or current['request_id'] != row['request_id']:
                return {'error': _L(('没有这条记录', 'No such record'))}, 404
            # Also runs during the 180-day prune with foreign keys disabled.
            c.execute("""CREATE TRIGGER IF NOT EXISTS next_redo_clear_operations AFTER DELETE ON lab_jobs BEGIN
                DELETE FROM next_review_operations WHERE user_id=OLD.user_id
                AND operation_id BETWEEN 'redo/' || OLD.id || '/' AND 'redo/' || OLD.id || '/~';
            END""")
            prior = c.execute('SELECT fingerprint FROM next_review_operations WHERE user_id=? AND operation_id=?',
                              (uid, key)).fetchone()
            if prior:
                if prior[0] != fingerprint:
                    return {'error': _L(('保存标识已用于其他内容', 'Operation ID already used for different data'))}, 409
                return {'ok': True}, 200
            c.execute('INSERT INTO next_review_operations(user_id,operation_id,fingerprint) VALUES(?,?,?)',
                      (uid, key, fingerprint))
        _note_redo(c, uid, row['id'], i, how, ok)
    return {'ok': True}, 200


def resay(c, uid, data):
    """POST /api/next/history/resay {id, i, audio, request_id}: the corrected sentence said again and heard by AI (the
    page's 「让 AI 听一下」): written down once (chat_service.write_down) and compared word by word as 跟读 is
    (compare_words). One AI use; the recording is not kept. -> {result: {ok, words, heard, target}, request_id, remaining}."""
    from lab_service import audio_enabled, run_job
    row, kind, items = _redo_items(c, uid, record_id(c, uid, str(data.get('id') or ''), str(data.get('rid') or '')))
    if not row:
        return {'error': _L(('没有这条记录', 'No such record'))}, 404
    if kind not in SAY_KINDS:
        return {'error': _L(('这条记录不用说', 'This record is not a spoken one'))}, 400
    i = data.get('i')
    it = next((x for x in items if x['i'] == i), None) if isinstance(i, int) and not isinstance(i, bool) else None
    if not it:
        return {'error': _L(('这一处不能再练', 'This one cannot be done again'))}, 400
    if data.get('audio') is None:
        return {'error': _L(('请先录音', 'Record it first'))}, 400
    if not audio_enabled():
        return {'error': _L(('AI 听录音暂未开启，可以先自己听对比', 'AI listening is off for now: compare it by ear'))}, 503
    from audio_validation import validate_audio
    import chat_service
    raw = validate_audio(data.get('audio'))
    target = it['text']

    def invoke():
        return json.dumps({'heard': chat_service.write_down(data.get('audio'))}, ensure_ascii=False), 'stop'

    def convert(raw_reply):
        heard = (raw_reply.get('heard') if isinstance(raw_reply, dict) else '') or ''
        words = nx.compare_words(target, heard)
        return {'heard': heard[:2000], 'target': target, 'words': words, 'ok': bool(words) and all(w['ok'] for w in words), 'record': rid_of(row), 'i': i}

    spec = {'record': row['id'], 'i': i, 'target': target, 'audio_sha256': hashlib.sha256(raw).hexdigest()}
    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-resay', row['pack'] or '', 'speaking', spec, invoke, convert, mark_replay=True)
    if status == 200 and not _job(c, uid, rid_of(row)):  # the record was deleted while the AI listened: its try goes too
        c.execute("DELETE FROM lab_jobs WHERE user_id=? AND kind='next-resay' AND request_id=?", (uid, str(data.get('request_id', ''))))
        c.commit()
        return {'error': _L(('没有这条记录', 'No such record'))}, 404
    if status == 200 and not result.get('replayed'):
        _note_redo(c, uid, row['id'], i, 'say', result['result']['ok'])
        c.commit()
    return result, status


def rid_of(row):
    return 'j%d' % row['id']
