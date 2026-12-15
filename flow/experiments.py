"""效果对比 (the owner 2026-12-15, terms by D2): comparing how well different ways of practising work. 用户协议 第 6 章 and
隐私和数据「效果对比」say what this does; keep them true.

- A comparison is an entry in EXPERIMENTS with its start, its end (92 days at most) and its arms. None is set yet: each
  one comes with its own change, which also says in the privacy chapter what differs.
- arm(c, uid, name) gives the account its group, by a salted hash of the account (FLOW_EXPERIMENT_SALT on the server, not
  in the repository), and keeps it: the same on every device. None means "do it the ordinary way": no comparison running,
  no salt, not the 内测版, not signed in, a teacher, under 14 or no age on record, or 「参加效果对比」 switched off.
- Only that one row is kept (which comparison, which group, when): 90 days past the end it goes (prune), and switching
  off deletes the account's rows at once. The picture comparison splits words, not accounts: its group is
  next_reviews.pic_held (vocab_service.pic_pair), emptied at the same moment. Nothing else is collected, and the pages of consent, privacy, fees and AI
  quota are never what is compared.
"""
import hashlib, os, time

DAY = 86400
MAX_SPAN = 92 * DAY      # a comparison runs three months at most
KEEP_AFTER = 90 * DAY    # its rows go this long after it ended
# name -> {'start': ts, 'end': ts, 'arms': ('now', 'new'), 'version': 1}
EXPERIMENTS = {}


def schema(c):
    c.execute('CREATE TABLE IF NOT EXISTS exp_assignments(user_id INTEGER NOT NULL REFERENCES users(id), exp TEXT NOT NULL, '
              'arm TEXT NOT NULL, version INTEGER NOT NULL, assigned REAL NOT NULL, PRIMARY KEY(user_id, exp))')
    # who switched 「参加效果对比」 off (on is the default: no row)
    c.execute('CREATE TABLE IF NOT EXISTS exp_optout(user_id INTEGER PRIMARY KEY REFERENCES users(id), created REAL NOT NULL)')


def offered(c, uid):
    """Whether this account takes part at all, switch aside: then 我的 → 设置 shows the switch."""
    if not uid or not __import__('next_service').phase1():
        return False
    u = c.execute('SELECT age_band, role FROM users WHERE id=?', (uid,)).fetchone()
    # no age on record may be a child: left out until it is asked
    return bool(u) and u['role'] != 'teacher' and u['age_band'] in ('14-17', '18+')


def switched_off(c, uid):
    return c.execute('SELECT 1 FROM exp_optout WHERE user_id=?', (uid,)).fetchone() is not None


def state(c, uid):
    """For the page: None (no switch), else whether it is on."""
    return (not switched_off(c, uid)) if offered(c, uid) else None


def set_switch(c, uid, data):
    """POST /api/next/experiments {on: bool}: off deletes the account's groups at once, the ones in its reviews too."""
    if not offered(c, uid):  # no switch for this account (隐私和数据「谁不参加」): nothing is kept about it either
        return {'error': '接口不存在'}, 404
    on = data.get('on')
    if type(on) is not bool:
        return {'error': '参数不正确'}, 400
    if on:
        c.execute('DELETE FROM exp_optout WHERE user_id=?', (uid,))
    else:
        c.execute('INSERT OR IGNORE INTO exp_optout(user_id, created) VALUES(?,?)', (uid, time.time()))
        c.execute('DELETE FROM exp_assignments WHERE user_id=?', (uid,))
        c.execute('UPDATE next_reviews SET pic_held=NULL WHERE user_id=? AND pic_held IS NOT NULL', (uid,))
    c.commit()
    return {'on': on}, 200


def running(name, now=None):
    """The entry of comparison `name` while it runs and the server has the key, else None."""
    exp, now = EXPERIMENTS.get(name), now or time.time()
    return exp if exp and os.getenv('FLOW_EXPERIMENT_SALT', '').strip() and exp['start'] <= now < exp['end'] else None


def taking_part(c, uid, name, now=None):
    """Whether the account is in comparison `name`: the same tests as arm, and nothing is written — safe inside a
    transaction (arm commits when it first assigns a group)."""
    return bool(running(name, now)) and offered(c, uid) and not switched_off(c, uid)


def arm(c, uid, name, now=None):
    """The account's group in comparison `name`, or None (the ordinary way). Commits when it first assigns one."""
    now = now or time.time()
    if not taking_part(c, uid, name, now):
        return None
    exp, salt = EXPERIMENTS[name], os.getenv('FLOW_EXPERIMENT_SALT', '').strip()
    r = c.execute('SELECT arm, version FROM exp_assignments WHERE user_id=? AND exp=?', (uid, name)).fetchone()
    if r and r['version'] == exp['version']:
        return r['arm']
    pick = exp['arms'][int(hashlib.sha256(f'{salt}\x1f{name}\x1f{uid}'.encode()).hexdigest(), 16) % len(exp['arms'])]
    c.execute('INSERT OR REPLACE INTO exp_assignments(user_id, exp, arm, version, assigned) VALUES(?,?,?,?,?)',
              (uid, name, pick, exp['version'], now))
    c.commit()
    return pick


def prune(c, now=None):
    """Once a day (ai_routes.tick): rows of a comparison that ended more than 90 days ago go; a row of one no longer
    listed goes once the longest it could have run is over too. Returns how many."""
    now = now or time.time()
    n = 0
    for (name,) in c.execute('SELECT DISTINCT exp FROM exp_assignments').fetchall():
        exp = EXPERIMENTS.get(name)
        if exp:
            if now >= exp['end'] + KEEP_AFTER:
                n += c.execute('DELETE FROM exp_assignments WHERE exp=?', (name,)).rowcount
        else:
            n += c.execute('DELETE FROM exp_assignments WHERE exp=? AND assigned<?', (name, now - MAX_SPAN - KEEP_AFTER)).rowcount
    c.commit()
    return n
