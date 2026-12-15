"""My progress (我的进步): a month at a glance against the month before, and milestones that only count up.

No ranking and no streaks to lose: days studied are counted in total, never as a run that breaks.
"""
import datetime, json, time

import evidence_rules as ER
import next_service as nx
from ui_lang import L

MASTERED = 21  # days of memory stability from which a word counts as known well (the same line as vocab_service)


MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _month(ym=None, now=None):
    """(start, end, label, previous ym) for 'YYYY-MM' (default: this month) in the site's time zone."""
    today = datetime.datetime.fromtimestamp(now or time.time(), nx.TZ)
    if ym:
        try:
            y, m = map(int, ym.split('-'))
            first = datetime.datetime(y, m, 1, tzinfo=nx.TZ)
        except (ValueError, TypeError):
            first = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        first = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    prev = (first - datetime.timedelta(days=1)).replace(day=1)
    label = L(f'{first.year} 年 {first.month} 月', f'{MONTHS[first.month - 1]} {first.year}')
    return first.timestamp(), nxt.timestamp(), label, prev.strftime('%Y-%m'), first.strftime('%Y-%m')


def _words_read(c, uid, lo, hi):
    """Words read in [lo, hi): materials read in the four steps, plus easy reading."""
    packs = {r[0] for r in c.execute("SELECT DISTINCT pack FROM next_progress WHERE user_id=? AND step='read' AND created>=? AND created<?", (uid, lo, hi))}
    words = 0
    if packs:
        for r in c.execute('SELECT content FROM lab_packs WHERE id IN (%s)' % ','.join('?' * len(packs)), list(packs)):
            words += len(nx.WORD.findall(json.loads(r[0]).get('body', '')))
    words += c.execute('SELECT COALESCE(SUM(words),0) FROM next_easy_reads WHERE user_id=? AND created>=? AND created<?', (uid, lo, hi)).fetchone()[0]
    return words


def _days(c, uid, lo, hi):
    """Days studied in [lo, hi), by the same rule as 每周目标 (progress_service.study_days: anything learned)."""
    return len(__import__('progress_service').study_days(c, uid, lo, hi))


def _figures(c, uid, lo, hi):
    q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    speeds = [r[0] for r in c.execute('SELECT wpm FROM next_easy_reads WHERE user_id=? AND created>=? AND created<? AND wpm IS NOT NULL', (uid, lo, hi))]
    return {
        'days': _days(c, uid, lo, hi),
        'words_read': _words_read(c, uid, lo, hi),
        # 学完 = the comprehension questions done (the user, 2026-12-15; 内测版); the 正式版 still counts an output step
        'materials': len(__import__('progress_service')._finished(c, uid, lo, hi, ('check',) if __import__('next_service').phase1() else ('check', 'output'))),
        'wpm': round(sum(speeds) / len(speeds)) if speeds else None,
        'reviews': q('SELECT COUNT(*) FROM next_reviews WHERE user_id=? AND created>=? AND created<? AND ' + __import__('vocab_service').CARD_REVIEW, uid, lo, hi),
        'new_words': __import__('progress_service').new_words(c, uid, lo, hi),  # first answered, not just queued
        'grammar_checks': q("SELECT COUNT(*) FROM learning_events WHERE user_id=? AND node NOT LIKE 'u:%' AND correct IS NOT NULL AND evaluator='rule' AND created>=? AND created<? AND "
                            + __import__('card_evidence').leave_out(), uid, lo, hi),  # a word card's spelling is not 语法做题 (G1 batch 3)
        'speaking': q("SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND skill IN ('speaking','pronunciation') AND created>=? AND created<?", uid, lo, hi),
        'writing': q("SELECT COUNT(*) FROM next_skill_events WHERE user_id=? AND skill IN ('writing','translation') AND created>=? AND created<?", uid, lo, hi),
    }


def _milestones(c, uid):
    q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    words_read = _words_read(c, uid, 0, time.time() + 1)
    known = q('SELECT COUNT(*) FROM next_cards WHERE user_id=? AND kind=\'word\' AND (known=1 OR stability>=?)', uid, MASTERED)
    states = nx.graph_states(c, uid)
    lit = lambda lv: [n for n in nx.LEVEL_NODES.get(lv, ()) if n in states and nx.node_level(n) == lv]
    # 内测版 (G1-rules §6.5 1): what is reached here stays reached, so by the highest level a point got to; a level completed
    # by the old rule keeps its tick and its old name
    on = __import__('event_service').on()
    before = __import__('grammar_bank').passed_before(c, uid) if on else ()
    solid = lambda lv: sum(1 for n in lit(lv) if (states[n]['state']['level'] >= ER.MASTERED_FROM if on else states[n]['status'] == 'solid'))
    days = _days(c, uid, 0, time.time() + 1)
    series = nx.series_list(c, uid)
    scenes = q("SELECT COUNT(DISTINCT pack) FROM next_skill_events WHERE user_id=? AND kind='dialog' AND pack LIKE 'scene-%'", uid)
    out = []

    def add(key, title, have, need, unit):
        out.append({'key': key, 'title': title, 'have': min(have, need), 'need': need, 'done': have >= need, 'unit': unit})
    for n, t, en in ((10000, '读满 1 万词', '10,000'), (50000, '读满 5 万词', '50,000'), (200000, '读满 20 万词', '200,000')):
        add(f'read-{n}', L(t, f'Read {en} words'), words_read, n, L('词', 'words'))
    for n in (100, 500, 1000):
        add(f'words-{n}', L(f'记牢 {n} 个单词', f'Master {n:,} words'), known, n, L('个', 'words'))
    for lv in ('A2', 'B1', 'B2'):
        total = len(lit(lv))
        if total:
            kept = on and all(n in before for n in lit(lv))
            add(f'grammar-{lv}', L(f'{lv} 语法点全部掌握', f'Learn all {lv} grammar points') if on and not kept else
                L(f'{lv} 语法点全部验证', f'Prove all {lv} grammar points'), total if kept else solid(lv), total, L('个点', 'points'))
    for s in series:  # s['title'] is the English one on an English page (next_service._titles)
        add(f'series-{s["id"]}', L(f'读完连载《{s["title"]}》', f'Finish “{s["title"]}”'), s['done'], s['of'], L('集', 'parts'))
    add('scenes-5', L('完成 5 个情景对话', 'Finish 5 role-plays'), scenes, 5, L('个', 'scenes'))
    for n in (30, 100):
        add(f'days-{n}', L(f'累计学习 {n} 天', f'Study on {n} days'), days, n, L('天', 'days'))
    return out


def month(c, uid, ym=None, now=None):
    lo, hi, label, prev_ym, cur_ym = _month(ym, now)
    plo, phi, *_ = _month(prev_ym, now)
    cur, before = _figures(c, uid, lo, hi), _figures(c, uid, plo, phi)
    ms = _milestones(c, uid)
    # 随身听，记住了多少 (第一期 2f, the 内测版 only): the quick recall's figures (listen_words.recall_stats, read-only); the key
    # is not there with the switch off, and None until the learner has listened or been asked
    nx = __import__('next_service')
    listen = {'listen': __import__('listen_words').recall_stats(c, uid, now)} if nx.phase1() else {}
    return {**listen, 'month': cur_ym, 'label': label, 'prev': prev_ym, 'now': cur, 'before': before,
            'current': _month(now=now)[4],  # this month where the months are counted: the device's clock may be in another
            'milestones': sorted(ms, key=lambda m: (m['done'], -m['have'] / max(1, m['need']))),
            'reached': sum(1 for m in ms if m['done']), 'total': len(ms),
            'note': L('只和你自己的上个月比。不排名，也不算连续打卡：学习天数只累计，不会因为哪天没学就清零。',
                      'Compared only with your own last month. No ranking and no streaks: study days only add up, and a missed day never resets them.')}, 200
