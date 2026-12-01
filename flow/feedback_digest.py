#!/usr/bin/env python3
"""The 内测版's new 问题反馈 as one page of Markdown, for the daily triage (A0 reads it; the owner 2026-12-01).

    python3 feedback_digest.py [database] [--after ID]

Read-only (the database opens with mode=ro; no status is changed). Default database: the 内测版's. For each report
after ID: number, time, version, page, device (phone or computer, which Flow app, screen, theme, language), kind,
how many screenshots (the pictures stay on the server), the last script errors, and the words only when the
learner ticked 「交给 Claude 整理」 (feedback.ai_ok), is signed in and is not 不满 14 岁 (D2's option A, chosen by the
owner): otherwise 「（没有同意交给 AI 整理，正文不列出）」. Never the account, a username, an email, or the contact the
learner left; e-mail addresses and phone numbers inside the words are masked."""
import argparse, datetime, json, re, sqlite3, sys

BETA_DB = '/www/wwwroot/flow-beta/data/flow.sqlite3'
KINDS = {'display': '页面显示不对', 'broken': '功能用不了', 'content': '内容有错', 'idea': '建议', 'other': '其他'}
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
PHONE = re.compile(r'(?<!\d)(?:\+?86[- ]?)?1[3-9]\d(?:[- ]?\d){8}(?!\d)')
WITHHELD = '（没有同意交给 AI 整理，正文不列出）'


def mask(text):
    return PHONE.sub('〔手机号〕', EMAIL.sub('〔邮箱〕', text or ''))


def device(raw):
    try:
        d = json.loads(raw or '{}')
    except ValueError:
        d = {}
    ua = d.get('ua') or ''
    app = next((n for k, n in (('FlowiOS/', 'iOS App'), ('FlowAndroid/', '安卓 App'), ('FlowHarmony/', '鸿蒙 App'), ('FlowDesktop/', '桌面版'))
                if k in ua), '')
    kind = ('iPad' if 'iPad' in ua else 'iPhone' if 'iPhone' in ua else '安卓' if 'Android' in ua else '鸿蒙' if 'OpenHarmony' in ua
            else 'Mac' if 'Macintosh' in ua else 'Windows' if 'Windows' in ua else '其他')
    where = app or ('微信里' if d.get('wechat') else '主屏幕' if d.get('standalone') else '浏览器')
    bits = [kind, where, f"{d.get('w', 0)}×{d.get('h', 0)}", d.get('theme') or '', d.get('lang') or '']
    return ' · '.join(b for b in bits if b), [e for e in (d.get('errors') or [])][:2]


def text_allowed(r):
    return bool(r['ai_ok']) and bool(r['user_id']) and r['age_band'] in ('14-17', '18+')


def digest(c, after=0, site='内测版'):
    rows = c.execute('SELECT f.*, u.age_band FROM feedback f LEFT JOIN users u ON u.id=f.user_id WHERE f.id>? ORDER BY f.id', (after,)).fetchall()
    day = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    out = [f'# {site}反馈摘要（{day}，编号 {after} 以后，共 {len(rows)} 条）', '']
    for r in rows:
        dev, errs = device(r['device'])
        shots = len(json.loads(r['images'] or '[]'))
        out += [f"## #{r['id']} · {datetime.datetime.fromtimestamp(r['created']).strftime('%m-%d %H:%M')} · {r['release'] or '版本不明'} · {KINDS.get(r['kind'], r['kind'])}",
                f"- 页面：{r['page'] or '（没带）'}", f'- 设备：{dev}',
                f"- 截图：{shots} 张（在后台看）" if shots else '- 截图：没有',
                f"- 登录：{'是' if r['user_id'] else '没登录'}；联系方式：{'留了（在后台看）' if r['contact'] else '没留'}"]
        out += [f'- 页面报错：{mask(e)[:200]}' for e in errs]
        out += ['', mask(r['text'])[:600] if text_allowed(r) else WITHHELD, '']
    if rows:
        out.append(f"下一次从 `--after {rows[-1]['id']}` 接着看。")
    return '\n'.join(out) + '\n'


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('db', nargs='?', default=BETA_DB)
    a.add_argument('--after', type=int, default=0)
    a.add_argument('--site', choices=('内测版', '正式版'), help='the title; by default from the database path (flow-beta: 内测版)')
    args = a.parse_args(argv)
    c = sqlite3.connect(f'file:{args.db}?mode=ro', uri=True)
    c.row_factory = sqlite3.Row
    site = args.site or ('内测版' if 'flow-beta' in args.db else '正式版')
    sys.stdout.write(digest(c, args.after, site))


if __name__ == '__main__':
    main()
