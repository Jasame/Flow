  /* ---------- me: one grouped list, like a phone's settings; each row opens a page or a sheet ---------- */
  // A row: a link (to starts with # or /) or a button (to is its id); the value sits on the right, greyed.
  // icon (00-icons.js): the soft square in front, as 设置's rows have it
  function grow(to, label, value, vid, tapKey, icon) {
    const tag = /^(#|\/|https?:)/.test(to) ? 'a' : 'button';
    return `<${tag} class="grow${icon ? ' gi' : ''}" ${tag === 'a' ? `href="${to}"` : `type="button" id="${to}"`}${tapKey ? ` data-tap="${tapKey}"` : ''}>${icon ? fiTile(icon) : ''}<span class="t">${label}</span><span class="v small muted"${vid ? ` id="${vid}"` : ''}>${value || ''}</span><span class="go" aria-hidden="true">›</span></${tag}>`;
  }
  // 全英文界面: rows about agreeing and privacy stay in Chinese in English mode too (data-zh, docs/english-ui.md)
  const zhRow = html => html.replace('class="grow"', 'class="grow" data-zh');
  // 帮助 → 更多: the two rows that are not looked at every week (简洁化, the user's pick 2026-11-25)
  function moreSheet() {
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">更多</h2><div class="glist">${grow('/about', '认识语流', '一页看完语流能帮你做什么', '', 'me-about')}${grow('/survey', '匿名问卷', '你想要什么样的英语学习网站', '', 'me-survey')}
      ${S.user ? grow('meTour', '再看一遍新手引导', '底下五个地方各是做什么的', '', 'me-tour') : ''}${grow('meTips', '重新显示使用提示', '比如「点词查词」，用到时再说一次', '', 'me-tips')}</div>
      <button class="btn ghost" data-close type="button">关闭</button></div>`, card => {
      const t = card.querySelector('#meTour'); if (t) t.onclick = () => { closeSheet(); tourAgain(); };  // 08-tour.js
      card.querySelector('#meTips').onclick = async () => {  // 08-tips.js
        try { await TIPS.reset(); closeSheet(); toast('使用提示会在用到时再出现一次'); } catch (e) { toast(e.message); }
      };
    });
  }
  // 我的 → 内测版: this 内测 version's number and when it went up, and what changed in it (the ledger's beta entry)
  function betaInfo() {
    fetch('/api/deploy-status', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).then(d => {
      const el = document.getElementById('meBetaVer'), t = d && d.started ? new Date(d.started) : null;
      if (el && d && d.tag) el.textContent = ` 现在是 ${d.tag}${t && !isNaN(t) ? `（${t.getMonth() + 1} 月 ${t.getDate()} 日 ${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')} 更新）` : ''}。`;
    }).catch(() => {});
    fetch('/api/next/updates', { credentials: 'same-origin' }).then(r => (r.ok ? r.json() : null)).then(x => {
      // the ledger's beta entry (语流 A3, updates_service): {changed, new, better, fixed}, each a list of {text, link?} —
      // 「用法变了」 (changed) first and marked; a link is always inside the site (#/…)
      const b = x && x.beta, el = document.getElementById('meBetaNew'); if (!el || !b) return;
      const item = (v, changed) => { const t = typeof v === 'string' ? v : (v && v.text) || '', link = v && typeof v === 'object' && /^#\//.test(v.link || '') ? v.link : '';
        return t ? `<li${changed ? ' class="beta-changed"' : ''}>${changed ? '<b>用法变了：</b>' : ''}<span data-zh>${esc(t)}</span>${link ? ` <a class="link" href="${esc(link)}">去看看</a>` : ''}</li>` : ''; };
      const lines = [...(b.changed || []).map(v => item(v, true)), ...[...(b.new || []), ...(b.better || []), ...(b.fixed || [])].map(v => item(v, false))].filter(Boolean).slice(0, 5);
      if (!lines.length) return;
      el.innerHTML = `<div class="small"><b>这一版内测改了什么</b></div><ul class="small">${lines.join('')}</ul>`; el.hidden = false;
    }).catch(() => {});
  }
  // 语流's own app with a settings page of its own (iOS 专属功能: 锁屏听读、小组件、Siri…, ios-27-features.md; 语流 C1,
  // 2026-11-25): one row in 设置 opens it (FlowApp.call('app.settings')). Shown only where the app says it has one.
  const APP_SETTINGS = { ios: ['iOS 专属功能', '锁屏、小组件、Siri 等'], android: ['安卓专属功能', ''], windows: ['Windows 专属功能', ''], macos: ['Mac 专属功能', ''] };
  const appSettings = () => { try { return window.FlowApp && FlowApp.has && FlowApp.has('settings') ? APP_SETTINGS[FlowApp.platform] || ['App 专属功能', ''] : null; } catch (e) { return null; } };
  // 「AI 用量」 (2026-11-26, the owner in A0: a learner sees their own AI use of the day): ai_quota.today (语流 B7 #405),
  // read fresh each time (not the data layer's copy: an AI answer a moment ago changed it).
  const aiRowLabel = a => a.stopped === 'paused' ? '暂停中' : a.stopped === 'day_full' || a.stopped === 'site' ? '今天已满'
    : a.limit == null ? '不限次数' : a.remaining > 0 ? `还能用 ${a.remaining} 次` : '今天已用完';
  function usageSummary(a) {
    const base = aiRowLabel(a);
    if (!a.voice) return base;
    const t = a.voice;
    const voice = !t.enabled ? zhEn('朗读未开启', 'Voice off') : t.site_full || a.paused || a.stopped === 'day_full'
      ? zhEn('朗读暂不可用', 'Voice unavailable')
      : t.limit === 0 ? zhEn('未分配每日朗读额度', 'No daily voice allowance')
      : zhEn('朗读剩 ' + t.remaining + ' 字符', t.remaining + (t.remaining === 1 ? ' voice character left' : ' voice characters left'));
    return base + ' · ' + voice;
  }
  function voiceUsageStatus(a) {
    const t = a.voice;
    return !t.enabled ? zhEn('AI 朗读暂未开启', 'AI voice is off')
      : a.paused ? zhEn('账号已暂停使用 AI', 'AI is paused on this account')
      : a.stopped === 'day_full' ? zhEn('全站 AI 用量已满，北京时间 00:00 恢复', 'Site AI budget reached until midnight Beijing time')
      : t.site_full ? zhEn('全站朗读额度已用完', 'Site voice allowance used up')
      : t.limit === 0 ? zhEn('此账号未分配每日朗读额度', 'No daily voice allowance for this account')
      : !t.remaining ? zhEn('个人朗读额度已用完', 'Personal voice allowance used up')
      : t.import_limit === 0 ? zhEn('此账号未分配每日导入朗读额度', 'No daily import allowance for this account')
      : t.imports_busy ? zhEn('全站今天暂停生成导入文章的朗读', 'New audio for imports is on hold across the site today')
      : !t.import_remaining ? zhEn('导入朗读额度已用完', 'Import allowance used up') : '';
  }
  function voiceUsageHTML(a) {
    const t = a.voice;
    if (!t) return '';
    const status = voiceUsageStatus(a);
    const row = (name, left, limit) => `<div class="voice-balance"><span>${name}</span><b>${left} / ${limit}</b></div>`;
    return `<section class="voice-usage" data-voice-usage>
      <h3 class="h3">${zhEn('AI 朗读', 'AI voice')}</h3>
      <p class="tiny muted">${zhEn('剩余 / 每日额度（字符） · 北京时间 00:00 重置', 'Left / daily allowance in characters · Resets at midnight Beijing time')}</p>
      ${status ? `<p class="small"><b>${status}</b></p>` : ''}
      ${row(zhEn('个人总量', 'Personal total'), t.remaining, t.limit)}
      ${row(zhEn('其中：导入额度', 'Import allowance'), t.import_remaining, Math.min(t.limit, t.import_limit))}
      ${Number.isFinite(t.used) && Number.isFinite(t.import_used) ? `<p class="small">${zhEn('今日已用 ' + t.used + ' 字符，其中导入 ' + t.import_used + ' 字符', 'Used today: ' + t.used + ' · Imports: ' + t.import_used)}</p>` : ''}
      <p class="tiny muted">${zhEn('导入文章生成的朗读计入总量。全站暂停时，个人有余额也无法生成。汉字算 2 个字符，其他算 1 个。已有录音可继续听。', 'Audio for imports counts toward your total. A site-wide pause applies even if you have characters left. Chinese characters count as two, others as one. Existing recordings still play.')}</p>
      <p class="tiny muted">${window.FlowApp ? zhEn('额度不足时，设备支持的话会改用系统朗读。', 'When the allowance runs out, system speech is used if available.') : zhEn('额度不足时，浏览器有可用语音才能在本机朗读新句子。', 'When the allowance runs out, your browser can read new sentences if a local voice is available.')}</p>
    </section>`;
  }
  let usageTurn = 0;
  function fillAiRow() {
    const v = document.getElementById('meAiV'), owner = snapOwner(), turn = ++usageTurn;
    const put = t => { if (v && v.isConnected && owner === snapOwner() && turn === usageTurn) v.textContent = t; };
    request('/api/account/ai', undefined, true).then(r => put(usageSummary(r.j))).catch(() => put(zhEn('点按重试', 'Tap to retry')));
  }
  async function aiUsageSheet({ current, update } = {}) {
    const open = meSheetLater('#meAi');
    const owner = snapOwner(), page = routeTurn, hash = location.hash, turn = ++usageTurn;
    const active = () => owner === snapOwner() && page === routeTurn && hash === location.hash && turn === usageTurn && (!current || current());
    let a;
    try { a = (await request('/api/account/ai')).j; }
    catch (e) {
      if (active()) {
        if (update) update(null);
        else { const v = document.getElementById('meAiV'); if (v) v.textContent = zhEn('点按重试', 'Tap to retry'); }
        toast(e.message);
      }
      return;
    }
    if (!active()) return;
    if (update) update(a);
    const until = a.paused_until ? new Date(a.paused_until * 1000) : null;
    open(`<div class="stack"><h2 class="h2" id="sheetTitle">AI 用量</h2>
      <div class="aiq-num"><b>${a.used}</b><span class="muted">${a.limit != null ? ` / ${a.limit} 次` : ' 次'}</span><span class="small muted">今天</span></div>
      ${a.limit ? `<progress class="aiq-bar${a.level !== 'ok' ? ' low' : ''}" max="${a.limit}" value="${Math.min(a.used, a.limit)}" aria-label="今天用了 ${a.used} 次，共 ${a.limit} 次"></progress>` : ''}
      <p class="small">${esc(a.note)}${until ? `预计 ${until.getMonth() + 1} 月 ${until.getDate()} 日恢复。` : ''}${a.stopped === 'paused' ? ' <a class="link" href="#/feedback" data-close>去问题反馈</a>' : ''}</p>
      ${a.by_kind && a.by_kind.length ? `<ul class="aiq-kinds">${a.by_kind.map(k => `<li><span>${esc(k.label)}</span><span class="muted">${k.count} 次</span></li>`).join('')}</ul>` : ''}
      <p class="tiny muted">用到 AI 的批改、讲解、出题和对话，每次算一次；大家共用的讲解和例句、没有成功的那次不算。AI 朗读另有字数上限，不算在这里。${a.adjusted ? '你的额度由管理员调整过。' : ''}</p>
      ${voiceUsageHTML(a)}
      <button class="btn ghost" data-close type="button">完成</button></div>`);
    const v = document.getElementById('meAiV'); if (v) v.textContent = usageSummary(a);
  }
  // 我的 (B9's batch 1, the user 2026-11-26 15:3x; ui-refine/batch1/me-*.png and spec.md): a white card with who you are
  // and one line on this week; 进步 as three tiles; 设置 one white card, an icon in front of each row and its value on
  // the right; 账号和隐私 and 帮助 each a fold that opens in place (D2's fold rules: the name in ink, what is inside on the
  // right, never 「8 项」). #/me/account and #/me/help open their fold (the guide's and the mails' links); a fold
  // opened stays open on the way back from a page it led to.
  const ME_OPEN = {};
  const ME_FOLDS = { account: ['shield', '账号和隐私', '导出、注销、数据存放'], help: ['help', '帮助', '指南、隐私说明、反馈'] };
  function meFold(id, rows, foot) {
    const [icon, name, inside] = ME_FOLDS[id];
    return `<details class="me-fold" id="meFold-${id}" data-fold="${id}"${ME_OPEN[id] ? ' open' : ''}><summary class="fold-s"><span class="fold-r">${fi(icon)}<span class="fold-n">${name}</span><span class="fold-v">${inside}</span>
      <svg class="fold-a" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9.5 6 6 6-6"/></svg></span></summary>
      <div class="fold-b"><div class="glist">${rows.join('')}</div>${foot ? `<p class="tiny muted gfoot">${foot}</p>` : ''}</div></details>`;
  }
  const meTile = (href, icon, name, line, vid, tap) => `<a class="me-tile" href="${href}" data-tap="${tap}">${fiTile(icon)}<b>${name}</b><span class="me-tv"${vid ? ` id="${vid}"` : ''}>${line}</span></a>`;
  // 错题本's tile: how many there are (the list's own count, asked for after the page is drawn)
  function fillMistakeTile() {
    api('/api/next/cards?f=mistake&page=1').then(r => { const el = document.getElementById('meMistakeV'); if (el) el.textContent = r.total ? `${r.total} 道` : '还没有'; }).catch(() => {});
    // 练习记录 (86-history.js): when the last one was; none yet says so
    api('/api/next/history?limit=1').then(r => { const el = document.getElementById('meHistV'); if (el) el.textContent = r.total && r.items.length ? `最近 ${histDate(r.items[0].day)}` : '还没有'; }).catch(() => {});
  }
  // 提醒和每周邮件 (B9: 「每天提醒」「每周进度邮件」 as one row): the two, each to its own sheet
  function remindMailSheet(minutes) {
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">提醒和每周邮件</h2><div class="glist">${grow('rmDay', '每天提醒', '加到手机日历')}${grow('rmMail', '每周进度邮件', weeklyMailLabel(), '', 'me-weekly-mail')}</div>
      <button class="btn ghost" data-close type="button">关闭</button></div>`, card => {
      card.querySelector('#rmDay').onclick = () => remindSheet(minutes);
      card.querySelector('#rmMail').onclick = weeklyMailSheet;  // 11-progress.js
    });
  }
  // 提醒统一 (第一期 1e, the 内测版: vocab_service.remind): one screen for when, where, the mail, the calendar, the app and the
  // weekly mail. What a reminder says is today's plan (随身听 for one out then); 不用提醒 hides the rest but the weekly mail.
  const REMIND_SLOTS = [['morning', '早上'], ['noon', '中午'], ['evening', '晚上'], ['night', '睡前'], ['off', '不用提醒']];
  async function remindAllSheet(minutes) {
    const open = meSheetLater();
    let r; try { r = (await api('/api/next/remind')); } catch (e) { toast(e.message); return; }
    const app = !!(window.FlowApp && FlowApp.notify);
    const hours = () => { const s = r.slots[r.slot]; return s ? Array.from({ length: s[1] - s[0] }, (_, k) => s[0] + k) : []; };
    const ics = () => `/api/next/vocab/reminder.ics?kind=plan&hour=${r.hour}&minutes=${minutes}`;
    const body = () => `<div class="stack-s"><h3 class="h3" id="rmWhenH">一般什么时候学？</h3>
        <div class="chips" role="radiogroup" aria-labelledby="rmWhenH">${REMIND_SLOTS.map(([v, l]) => `<button class="chip" type="button" role="radio" data-rs="${v}" aria-checked="${r.slot === v}">${l}</button>`).join('')}</div></div>
      ${r.slot && r.slot !== 'off' ? `<div class="row between"><label class="small" for="rmHour">几点提醒</label><select id="rmHour">${hours().map(h => `<option value="${h}" ${h === r.hour ? 'selected' : ''}>${h}:00</option>`).join('')}</select></div>
      <div class="stack-s"><h3 class="h3" id="rmWhereH">这个时候一般在哪？</h3>
        <div class="chips" role="radiogroup" aria-labelledby="rmWhereH">${[['walk', '在路上'], ['desk', '在桌前']].map(([v, l]) => `<button class="chip" type="button" role="radio" data-rp="${v}" aria-checked="${r.place === v}">${l}</button>`).join('')}</div>
        <p class="tiny muted">${r.place === 'walk' ? '这个时段打开「今日」，先给你随身听；提醒也说能听的那几项。' : '提醒说今天计划里还剩哪几项。'}</p></div>
      <div class="glist"><label class="grow gswitch gi" for="rmMail"><span class="t">邮件提醒${r.has_email ? '' : '<span class="tiny muted">（先在「账号和隐私」里绑定邮箱）</span>'}</span><input type="checkbox" class="sw-in" id="rmMail" role="switch"${r.mail ? ' checked' : ''}${r.has_email ? '' : ' disabled'}><span class="sw" aria-hidden="true"></span></label>
        <a class="grow" id="rmCal" href="${ics()}" data-tap="remind-calendar"><span class="t">加到手机日历<span class="tiny muted">每天 ${r.hour}:00，不用装 App、不用邮箱</span></span><span class="go" aria-hidden="true">›</span></a>
        </div>
      ${r.today ? `<p class="tiny muted">现在提醒的话会说：<span data-zh>${esc(r.today.title.replace(/^语流 · /, ''))}。${esc(r.today.body)}</span></p>` : '<p class="tiny muted">今天的计划做完了，今天不会再提醒。</p>'}` : ''}
      ${app ? '<div class="glist"><div class="grow" id="rmAppRow"></div></div>' : ''}
      <p class="tiny muted">一天最多提醒一次，今天的计划做完了就不提醒；几天没学，就改成一周提醒一次，不催。</p>
      <div class="glist">${grow('rmMailW', '每周进度邮件', weeklyMailLabel(), '', 'me-weekly-mail')}</div>`;
    // the app's own notification follows the hour (and 不用提醒 turns it off): synced as the word plan page does (50-words.js)
    const syncApp = async () => {
      if (!app) return;
      try {
        if (r.slot === 'off') { if (typeof FlowApp.notify.off === 'function' && await appOn()) await Promise.resolve(FlowApp.notify.off()); return; }
        const v = await api('/api/next/vocab'); appNotify({ ...v.reminder, forecast: v.forecast });
      } catch (e) { /* the app's own business */ }
    };
    const save = async patch => {
      try { r = await api('/api/next/remind', patch); syncApp(); } catch (e) { toast(e.message); }
      draw();
    };
    let card = null;
    const draw = () => {
      const box = card && card.querySelector('#rmBody'); if (!box) return;
      box.innerHTML = body(); wire();
    };
    const wire = () => {
      card.querySelectorAll('[data-rs]').forEach(b => b.onclick = () => save({ slot: b.dataset.rs }));
      card.querySelectorAll('[data-rp]').forEach(b => b.onclick = () => save({ place: b.dataset.rp }));
      const h = card.querySelector('#rmHour'); if (h) h.onchange = () => save({ hour: Number(h.value) });
      const m = card.querySelector('#rmMail'); if (m) m.onchange = () => save({ mail: m.checked });
      card.querySelector('#rmMailW').onclick = weeklyMailSheet;  // 11-progress.js
      const row = card.querySelector('#rmAppRow');
      if (row) appOn().then(on => {  // the app's own notification (50-words.js): asked once, then scheduled from the reminder
        if (!document.contains(row)) return;
        row.innerHTML = appRowHTML(on);
        const ask = row.querySelector('#rApp');
        if (ask) ask.onclick = async () => {
          let ok = false; try { ok = await Promise.resolve(FlowApp.notify.ask()); } catch (e) { ok = false; }
          if (!ok) { toast(`通知没有打开：可以到${appPlace()[1]}里打开`); return; }
          try { const v = await api('/api/next/vocab'); appNotify({ ...v.reminder, forecast: v.forecast }); toast(`好，每天 ${r.hour}:00 用 App 通知提醒你`); } catch (e) { toast(e.message); }
          draw();
        };
        const off = row.querySelector('#rAppOff');
        if (off) off.onclick = async () => { try { await Promise.resolve(FlowApp.notify.off()); toast('App 通知提醒关了；邮件和日历提醒照旧'); } catch (e) { toast(e.message || '没有关掉，再试一次'); } draw(); };
        const set = row.querySelector('#rAppSet');
        if (set) set.onclick = () => { try { FlowApp.notify.settings(); } catch (e) { toast(`可以到${appPlace()[1]}里改`); } };
      });
    };
    open(`<div class="stack"><h2 class="h2" id="sheetTitle">提醒和每周邮件</h2><div class="stack" id="rmBody"></div>
      <button class="btn ghost" data-close type="button">完成</button></div>`, c2 => { card = c2; draw(); });
  }
  // Completed texts accumulate. The word list is its current size, including phrases, excluding mistakes
  // and patterns. Older snapshots without word_cards show the texts only.
  function meTotals(st, days) {
    const words = st.word_cards;
    return `这周学了 ${days} 天 · 累计 ${st.materials_done} 篇${words == null ? '' : ` · 单词本现有 ${words} 个`}`;
  }
  // 我的 on a tablet (the user's tablet design, 2026-12-09; 99-zz-tablet-b5.css): like the iPad's own 设置, the grouped list on
  // the left and the row tapped opened in the column on the right (#mePane), sideways and upright. What a row opens as a
  // sheet on a phone is drawn there instead, 使用习惯 too (81-habits.js); a row that leads to a page of its own still goes
  // there. The row stays lit; coming back to 我的 it is open again; nothing chosen yet, 使用习惯 is (the column is full
  // with it: no bare half of a screen, the user's rule 2026-12-09).
  // What goes to the column is said outright, nothing is guessed from when it happens (the shell's owner and a review,
  // 2026-12-09):
  //  · only the sheets of 我的's rows can: they open with meSheet() where every other sheet opens with openSheet()
  //    (signing in, a word looked up, 年龄段 asked once, a notice: always a sheet, 我的 on screen or not);
  //  · a tap on a row, or in the column, is a ticket (PANE.tap) for as long as that tap is being handled: a row's sheet
  //    opened then is that row's (row '': from inside the column, the row lit stays);
  //  · a row's sheet that asks the server first takes its place before it waits (meSheetLater): when the answer comes
  //    and another row was tapped meanwhile, or the page left, it is dropped, not put under the wrong row and never a
  //    sheet over another page;
  //  · what a tap inside the column led to keeps to the same rule when it comes later (a code sent, the next step): the
  //    column while its row is still the one open, dropped once another row was tapped or the page left (PANE.from);
  //  · asked by a key (the ? list) or by a tap outside the list, a row's sheet is a sheet as on a phone.
  // Phones and computers have no column: #mePane is not shown and meSheet() is openSheet().
  const PANE = { seq: 0, at: null, tap: null, from: -1, moved: null, nested: false, field: null, off: false, sel: '', title: '', stale: false, left: false, who: '', wait: null, habits: 'a[href="#/me/habits"]', spare: '#meVoice',
    once: ['#chPw', '#outAll', '#meDelete'] };  // once: never open by itself on coming back to 我的
  const paneOn = () => RAIL.matches || TOP_TABS.matches;
  // something typed into a form of the column: a quiet redraw waits (02-shell.js redrawQuietly)
  function paneFilling() { return [].some.call(document.querySelectorAll('#mePane form input:not([type=checkbox]):not([type=radio]):not([type=hidden]),#mePane form textarea'), x => x.value); }
  function paneCol() { const el = document.getElementById('mePane'); return el && paneOn() && view.contains(el) ? el : null; }
  // where a row's sheet asked for now will open: null a sheet, else the column. own: the row of a sheet nobody tapped for
  // (the invite link's 加入班级)
  function paneAt(own) {
    if (PANE.off) return null;
    const t = PANE.tap;
    const col = paneCol();
    if (t || own) return col ? { seq: PANE.seq, row: t ? t.row : own, hand: !!(t && t.hand) } : null;
    // no tap is being handled: the answer to something tapped a moment ago. In a sheet that is open, the sheet's; on 我的
    // in a phone's shape (a fold shut since), a sheet as there; else the column's own, held to the row it was tapped under
    const el = document.getElementById('mePane');
    if (PANE.from < 0 || !sheetEl.hidden || (!col && el && view.contains(el))) return null;
    return { seq: PANE.from, row: '', hand: false };
  }
  function meSheet(html, onMount, opts) {
    const at = opts && 'at' in opts ? opts.at : paneAt();
    if (!at) { openSheet(html, onMount, opts); return; }
    if (at.seq !== PANE.seq) return;  // another row tapped, or the page left, while this one waited
    const pane = paneCol();
    if (pane) paneOpen(pane, html, onMount, at);
    else if (document.getElementById('mePane')) openSheet(html, onMount);  // turned to a phone's shape meanwhile
  }
  // const open = meSheetLater(); … await …; open(html, onMount)
  function meSheetLater(own) {
    if (own && paneCol()) PANE.seq++;  // what the row opened again is still waiting for gives way to it
    const at = paneAt(own); return (html, onMount) => meSheet(html, onMount, { at });
  }
  function paneRow(sel) { const c = document.querySelector('.me-cols'); return sel && c ? c.querySelector('.me-main ' + sel + ',.me-side ' + sel) : null; }
  function paneMark() {
    document.querySelectorAll('.me-cols .me-on').forEach(x => { x.classList.remove('me-on'); x.removeAttribute('aria-current'); });
    const row = paneRow(PANE.sel); if (row) { row.classList.add('me-on'); row.setAttribute('aria-current', 'true'); }
    const fold = row && row.closest('details.me-fold'); if (fold && !fold.open) fold.open = true;  // 账号和隐私 folded: the row lit is seen
  }
  // one #sheetTitle on the page (a sheet may open over 我的 with its own): in the column the heading is #paneTitle
  function paneTitle(box, from, to) {
    const t = box.querySelector('#' + from); if (t) t.id = to;
    box.querySelectorAll('[aria-labelledby="' + from + '"]').forEach(x => x.setAttribute('aria-labelledby', to));
    return t ? t.textContent : '';
  }
  function paneOpen(pane, html, onMount, at) {
    PANE.stale = false;
    if (at.row) PANE.sel = at.row;
    pane.innerHTML = `<div class="me-pane-in" tabindex="-1" role="region" aria-labelledby="paneTitle">${html}</div>`;
    const box = pane.firstChild, title = paneTitle(box, 'sheetTitle', 'paneTitle');
    // opened from a row: that row is lit. Something else opened from inside the column (每周进度邮件 from 提醒和每周邮件): the row
    // stays lit, and what closes it (完成, 取消: not shown otherwise, a column has nothing to close) leads back to the row's own
    if (at.row) PANE.title = title; else if (title !== PANE.title) box.setAttribute('data-nested', '');
    pane.scrollTop = 0; paneMark();
    if (onMount) onMount(box);
    // opened by hand: a keyboard goes on inside it. The box and not a field, so a touch screen's keyboard stays down
    if (at.hand) box.focus({ preventScroll: true });
  }
  // 使用习惯: its page, drawn in the column
  function paneHabits(pane, hand) {
    PANE.sel = PANE.habits; PANE.title = '使用习惯'; PANE.stale = false;
    pane.innerHTML = '<div class="me-pane-in" tabindex="-1" role="region" aria-labelledby="paneTitle"></div>'; pane.scrollTop = 0;
    habitsView(pane.firstChild); paneMark();
    if (hand) pane.firstChild.focus({ preventScroll: true });
  }
  // closeSheet() from what is open in the column (saved, done): the row is opened again, with what is true now. No column
  // (a phone, a computer, another page): false at once, nothing touched
  function paneDone() {
    const el = paneCol();
    if (!el || !el.firstChild) return false;
    PANE.stale = true; setTimeout(paneFresh, 60);
    return true;
  }
  function paneFresh() {
    const el = paneCol();
    if (el && PANE.stale && S.user) paneAgain(el, true);  // not when what was saved signed the learner out (修改密码, 退出所有设备, 注销账号)
  }
  // the page opens a row itself (coming to 我的, 完成, a save): not a tap of the learner's, so it is not counted as one
  // (02-shell.js sends every click on [data-tap])
  function paneTap(row) {
    const k = row.getAttribute('data-tap'); if (k) row.removeAttribute('data-tap');
    row.click(); if (k) row.setAttribute('data-tap', k);
    PANE.tap = null;
  }
  // the row opened (again). back: what was open is done, so focus goes back to the row as it does when a sheet closes
  // (not when it is somewhere else by now: a field of the page, the bar)
  function paneAgain(pane, back) {
    PANE.stale = false;
    let row = paneRow(PANE.sel), wait = '';
    // the row remembered cannot be opened yet (邮箱, until the account's answer says whether mail is on): 使用习惯 for now,
    // the row itself as soon as it can be (paneReady), unless something else was tapped by then
    if (row && row.disabled) { wait = PANE.sel; row = null; }
    if (!row) row = paneRow(PANE.habits) || paneRow(PANE.spare);
    if (!row) return;
    const at = document.activeElement, lost = !at || at === document.body || pane.contains(at);
    paneTap(row);
    if (wait) PANE.wait = { sel: wait, seq: PANE.seq };
    else if (back && lost) row.focus({ preventScroll: true });
  }
  function paneReady(sel) {
    const w = PANE.wait; if (!w || w.sel !== sel) return;
    if (w.seq !== PANE.seq || !paneCol()) { PANE.wait = null; return; }
    const row = paneRow(sel);  // the page may have been drawn again meanwhile: the row on screen, when that one is ready
    if (row && !row.disabled) { PANE.wait = null; paneTap(row); }
  }
  // a tablet's list has every group open and nothing to fold (the summary is a heading there: no tap, no Tab stop); a
  // phone's folds are as the learner left them
  function paneFolds() {
    const tab = !!S.user && paneOn(), lit = tab ? paneRow(PANE.sel) : null;
    view.querySelectorAll('details.me-fold').forEach(d => {
      const on = foldFixed(d);
      d.open = on || !!(tab ? TAB_OPEN : ME_OPEN)[d.dataset.fold] || !!(lit && d.contains(lit));
      const s = d.querySelector('summary'); if (!s) return;
      if (on) s.setAttribute('tabindex', '-1'); else s.removeAttribute('tabindex');
    });
  }
  // a group that is a heading (always open) rather than a fold: a tablet's, except 账号和隐私 (A0 2026-12-15: folded at
  // first as on a phone, so 退出登录 is not two screens down; open while the column shows one of its rows)
  function foldFixed(d) { return !!S.user && paneOn() && d.dataset.fold !== 'account'; }
  // what a tablet's list has opened, apart from a phone's (turned to a phone's width, the phone's folds are as it left them)
  const TAB_OPEN = {};
  // after 我的 is drawn: kept is what the column held before the page was drawn again (a quiet redraw keeps it as it was)
  function paneSetup(kept) {
    const cols = view.querySelector('.me-cols'), pane = document.getElementById('mePane');
    paneWhere();
    if (!cols || !pane) return;
    cols.addEventListener('click', e => {
      if (!paneOn()) return;
      PANE.off = false;  // Enter on a row: the key's own click asks for the row
      const inPane = pane.contains(e.target), row = e.target.closest(inPane ? 'button,.grow' : '.grow,#meSwitchTop');
      if (!row || row.disabled || row.id === 'out') return;
      if (!inPane && row.matches(PANE.habits)) { e.preventDefault(); PANE.seq++; paneHabits(pane, e.isTrusted); return; }
      if (row.tagName !== 'BUTTON' || !(inPane || row.id)) return;  // a link: a page of its own, a file; a switch: itself
      if (inPane) PANE.from = PANE.seq; else PANE.seq++;  // another row: what an earlier one is still waiting for is not wanted any more
      const t = PANE.tap = { row: inPane ? '' : row.id === 'meSwitchTop' ? '#meSwitch' : '#' + row.id, hand: e.isTrusted };
      setTimeout(() => { if (PANE.tap === t) PANE.tap = null; }, 0);  // after every handler of this tap has run
    }, true);
    // 完成 / 取消 in the column (the sheet's own listener is on the sheet, not here): done, the row's own again
    pane.addEventListener('click', e => { const c = e.target.closest('[data-close]'); if (c && !c.getAttribute('href') && sheetEl.hidden) paneDone(); });
    // the field of the column being typed in (paneTurn). Left by the learner it is forgotten; the focus taken because
    // the column is no longer shown (the layout changed), it is still the one
    pane.addEventListener('focusin', e => { PANE.field = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) ? e.target : null; });
    pane.addEventListener('focusout', e => { if (PANE.field === e.target && pane.getClientRects().length) PANE.field = null; });
    if (!paneOn()) return;
    if (PANE.left) { PANE.left = false; if (PANE.once.indexOf(PANE.sel) >= 0) PANE.sel = ''; }  // not straight onto 注销账号 again
    if (kept && kept.length && !PANE.stale && paneRow(PANE.sel)) { kept.forEach(n => pane.appendChild(n)); paneMark(); return; }
    paneAgain(pane, PANE.stale);
  }
  // asked by a key or by a tap outside the list (the ? key's list, a button of the bar): a sheet. Enter is left out: on a
  // row its click follows and asks for the column, in a form it sends the form
  function paneOff() { if (PANE.off) return; PANE.off = true; setTimeout(() => { PANE.off = false; }, 0); }
  document.addEventListener('keydown', e => { if (e.key !== 'Enter') paneOff(); }, true);
  document.addEventListener('click', e => { if (!(e.target.closest && e.target.closest('.me-cols'))) paneOff(); }, true);
  // the page left: what a row was waiting for is not wanted there. Asked from the address's own event and before 我的 is
  // set up (the page may be drawn inside that event, before this listener's turn): once for each change
  function paneWhere() {
    if (PANE.at === location.hash) return;
    PANE.at = location.hash; PANE.seq++;
    if (!/^#\/me(\/(account|help))?$/.test(location.hash)) PANE.left = true;
  }
  window.addEventListener('hashchange', paneWhere);
  // turned, folded, the window made narrow or wide: the column comes and goes with the layout, and nothing is drawn again
  // (a form half filled in keeps what was typed and where the cursor is). Sideways and upright it is the same column.
  // To a phone's shape (in the apps the keyboard can make an opened fold that flat): a form being filled in goes on in a
  // sheet as it is, anything else is put away until its row is tapped. To a column: the groups open, the row opened.
  function paneTurn() {
    const pane = document.getElementById('mePane');
    if (!paneOn()) PANE.from = -1;  // a phone's shape has no column to answer to
    if (!pane || !view.contains(pane)) return;
    paneFolds();
    if (paneOn()) {
      const m = PANE.moved; PANE.moved = null;
      if (m && !sheetEl.hidden && sheetEl.contains(m)) {  // the form that went on in a sheet comes back as it is: one form, not two
        const at = document.activeElement, typing = m.contains(at);
        pane.innerHTML = ''; m.className = 'me-pane-in'; m.setAttribute('tabindex', '-1'); m.setAttribute('role', 'region'); m.setAttribute('aria-labelledby', 'paneTitle');
        paneTitle(m, 'sheetTitle', 'paneTitle'); if (PANE.nested) m.setAttribute('data-nested', '');
        pane.appendChild(m); closeSheet(); paneMark();
        if (typing) { at.focus({ preventScroll: true }); setTimeout(() => { if (document.contains(at)) at.focus({ preventScroll: true }); }, 60); }
        return;
      }
      if (!pane.firstChild) paneAgain(pane, false);
      return;
    }
    const box = pane.firstChild; if (!box) return;
    // the field being typed in: the one with the focus, or the one that had it until the column was hidden a moment ago
    // (a browser may take the focus from a field that is no longer shown before it says the layout changed)
    let at = document.activeElement, typing = box.contains(at) && /^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName);
    const f = PANE.field;
    if (!typing && f && box.contains(f) && (!at || at === document.body)) { at = f; typing = true; }
    const filled = typing || [].some.call(box.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=hidden]),textarea'), x => x.value);
    if (!filled) { pane.innerHTML = ''; return; }
    if (!sheetEl.hidden) return;  // a sheet is over it already: it waits where it is
    PANE.nested = box.hasAttribute('data-nested');
    ['class', 'tabindex', 'role', 'aria-labelledby', 'data-nested'].forEach(a => box.removeAttribute(a)); paneTitle(box, 'paneTitle', 'sheetTitle');
    // typing: the sheet does not take the focus a moment later (the field would lose it, the keyboard go down, and in the
    // apps the screen change shape again)
    openSheet('', card => card.appendChild(box), typing ? { focus: false } : null); PANE.moved = box;
    if (typing) at.focus({ preventScroll: true });
  }
  [RAIL, TOP_TABS].forEach(q => { if (q.addEventListener) q.addEventListener('change', paneTurn); else if (q.addListener) q.addListener(paneTurn); });
  // 常用 (A0 2026-12-15): 设置、AI 用量、切换账号、退出登录 on the first screen of a phone and an upright tablet, under
  // who; each does what its row further down does (the rows stay). From 1200 wide (two columns) everything is on the
  // first screen already and the row is not shown (98-me.css)
  function meQuick() {
    const b = (id, icon, name) => `<button class="me-q" id="${id}" type="button">${fi(icon)}<span>${name}</span></button>`;
    return `<div class="me-quick">${b('meQSet', 'sliders', '设置')}${b('meQAi', 'gauge', 'AI 用量')}${b('meQSwitch', 'people', '切换账号')}${b('meQOut', 'out', '退出登录')}</div>`;
  }
  function meQuickWire() {
    const on = (id, f) => { const el = document.getElementById(id); if (el) el.onclick = f; };
    on('meQSet', () => { const h = view.querySelector('.me-side .me-sec') || view.querySelector('.me-list'); if (h) h.scrollIntoView({ block: 'start', behavior: 'auto' }); });
    on('meQAi', () => { const r = document.getElementById('meAi'); if (r) r.click(); });
    on('meQSwitch', () => { const r = document.getElementById('meSwitch'); if (r) r.click(); });
    on('meQOut', () => { const r = document.getElementById('out'); if (r) r.click(); });  // as the row: whatever it asks first
  }
  async function meView(fold, fresh) {
    if (!S.meta) S.meta = await api('/api/next/meta');
    if (ME_FOLDS[fold]) ME_OPEN[fold] = TAB_OPEN[fold] = true;  // #/me/account, #/me/help
    const p = (S.home && S.home.profile) || S.guest || {}, u = S.user, st = S.home && S.home.stats;
    const lv = S.meta.levels.find(l => l.id === p.level), untested = levelUntested(p);  // 现在的水平 never measured: 还没测
    // 学英语为了什么: every goal chosen, the main one first (2026-11-26; an older profile has goal only)
    const goalNames = ((p.goals && p.goals.length ? p.goals : p.goal ? [p.goal] : [])).map(id => (S.meta.goals.find(g => g.id === id) || {}).label).filter(Boolean);
    const installed = HOME_APP;  // the home-screen app, an install, or one of Flow's apps: nothing to add to the desktop
    const days = st ? (st.habit ? st.habit.done : st.week.filter(d => d.active).length) : 0;
    const app = appSettings();
    const settings = [grow('#/welcome/edit', '学习目标和水平', [goalNames.length && esc(goalNames.join('、')), p.target && '目标 ' + p.target, lv && (p.target ? '现在 ' : '') + (untested ? '还没测' : lv.id)].filter(Boolean).join(' · ') || '未设置', '', 'me-level', 'target'),
      u ? grow('meExam', '我的考试', examLabel(p), 'meExamV', 'me-exam', 'cap') : '', u ? grow('meHabit', '每周目标', `每周 ${(st && st.habit && st.habit.goal) || 4} 天`, 'meHabitV', 'me-habit', 'calok') : '',
      grow('meVoice', '朗读声音', VOICE_LABELS[S.voice] || VOICE_LABELS['us-f'], 'meVoiceV', 'me-voice', 'voice'), WORD_CLIPS ? grow('meSound', '单词读音方式', soundLabel(), 'meSoundV', 'me-sound', 'book') : '',
      grow('#/me/habits', '使用习惯', habitsLabel(), '', 'me-habits', 'sliders'),  // 今日的样子、主题色、卡片、「认识」、字号 (81-habits.js)
      grow('meKeys', '键盘快捷键', '', '', '', 'keys').replace('class="grow gi"', 'class="grow gi tb-only"'),  // a tablet only (99-zz-tablet-b5.css): the list the ? key shows
      u ? grow('meRemind', '提醒和每周邮件', weeklyMailLabel(), 'meMailV', 'me-remind', 'bell') : grow('meRemind', '每天提醒', '', '', 'me-remind', 'bell'),
      u && !u.teacher ? grow('meClass', '班级', '<span class="spin"></span>', 'meClassV', 'me-class', 'people') : '',
      u ? grow('meAi', 'AI 用量', '<span class="spin"></span>', 'meAiV', 'me-ai', 'gauge') : '',
      installed ? '' : grow('meInstall', '添加到桌面', '', '', 'me-install', 'layers'),
      app ? grow('meApp', app[0], app[1], '', 'me-app-settings', 'spark') : '',
      // 按我的学习记录推荐: the switch on its row and the grey line under it (the user's pick, 2026-11-26; 81-privacy.js)
      u && S.home && S.home.profile ? personalizeRow() + `<p class="tiny muted me-pfoot">${PERSONALIZE_FOOT}</p>` : '',
      u && S.home && typeof S.home.compare === 'boolean' ? compareRow() + `<p class="tiny muted me-pfoot">${COMPARE_FOOT}</p>` : ''];
    const groups = [
      // 内测版 (flow.jasa.hk) only: what the line under the top bar said, kept here (the line can be closed): the
      // version and what changed in it (/api/deploy-status, /api/next/updates), 去正式版 (not in Flow's apps: it would
      // open the system browser), feedback
      BETA && ['内测版', [grow('#/feedback', '问题反馈', '', '', 'me-beta-feedback'),
        IN_FLOW_APP ? '' : grow(MAIN_SITE + '/', '去正式版', 'flowlang.cn', '', 'me-beta-main'), '<div class="beta-new" id="meBetaNew" hidden></div>'],
        '这里是语流的内测版（flow.jasa.hk），新功能先在这里试。账号和数据都和正式版分开，内测期间可能会清空。<span id="meBetaVer"></span>'],
      // 安卓 App 1.0.4+ (81-privacy.js appPrivacy): 撤回同意 and the system permissions, for the app stores
      // and the two lists the stores ask for (隐私和数据, #342), a tap from 我的
      appPrivacy() && ['隐私', [zhRow(grow('#/guide/info-list', '个人信息收集清单', '', '', 'me-info-list')), zhRow(grow('#/guide/sharing-list', '第三方信息共享清单', '', '', 'me-sharing-list')),
        zhRow(grow('meWithdraw', '撤回同意', '', '', 'me-withdraw')), grow('mePerms', '系统权限', '麦克风、通知', '', 'me-permissions')],
        '<span data-zh>撤回同意以后，App 清掉这台手机上的登录和缓存，回到第一次打开时的样子。服务器上的账号和学习记录还在：要停下来，请在「账号和隐私 → 数据存放」里撤回；要删除，请注销账号。</span>'],
    ].filter(Boolean);
    const sec = (h, body, foot) => `<section class="me-sec" aria-label="${h}"><h2 class="me-h">${h}</h2>${body}${foot ? `<p class="tiny muted gfoot">${foot}</p>` : ''}</section>`;
    // From 1200 wide two columns (99-wide.css; the user's pick 2026-12-01): who and the progress tiles on the left, the
    // settings and the rest on the right; narrower, the wrappers change nothing
    // another account (signed out and in, switched, the last one deleted): its 我的 starts with nothing opened before
    const who = u ? String(u.id || u.username || '-') : '', same = PANE.who === who;
    if (!same) { PANE.who = who; PANE.sel = ''; PANE.title = ''; PANE.stale = false; PANE.wait = null; PANE.from = -1; PANE.seq++; }
    const paneWas = document.getElementById('mePane'), kept = same && paneWas && view.contains(paneWas) ? [...paneWas.childNodes] : null;
    view.innerHTML = `${u ? '<div class="me-cols"><div class="me-main">' : ''}<section class="me-card me-head">${u ? `<span class="avatar" aria-hidden="true">${esc([...u.username][0].toUpperCase())}</span>` : ''}
        <div class="t"><div class="sw-nameline"><h1 class="me-name">${u ? esc(u.username) : '我的'}${BETA ? ' <span class="beta-pill" aria-label="内测版">内测</span>' : ''}</h1>
          ${u ? '<button class="link small me-switch-top" id="meSwitchTop" type="button" hidden>切换 ›</button>' : ''}</div>
          <span class="me-line">${[untested ? '水平还没测' : lv ? `${esc(lv.label)}（${lv.id}）` : '还没有设置水平', minutesSet(p) ? `每天 ${p.minutes} 分钟` : '每天多久还没设', p.exam && examShort(p.exam)].filter(Boolean).join(' · ')}</span>
          ${st ? `<span class="me-line">${meTotals(st, days)}</span>` : u ? '' : '<span class="me-line">登录后才能保存进度、收藏表达和使用 AI。</span>'}</div>
        ${u ? '' : '<button class="btn primary small" id="lg" type="button">登录 / 注册</button>'}</section>
      ${u ? '<div id="meTeach"></div><div class="me-pending-slot" id="mePendingSlot" hidden></div>' + meQuick() : ''}
      ${u ? sec('进步', `<div class="me-tiles four">${meTile('#/growth', 'trend', '我的进步', st && st.habit ? `达标 ${st.habit.weeks || 0} 周` : '', '', 'me-growth')}${meTile('#/report', 'week', '周报', '最近 7 天', '', 'me-report')}${meTile('#/cards/mistake', 'bookx', '错题本', '', 'meMistakeV', 'me-mistake')}${meTile('#/history', 'clock', '练习记录', '', 'meHistV', 'me-history')}</div>`) : ''}
      ${u ? '</div><div class="me-side">' : ''}
      ${sec('设置', `<div class="glist me-list">${settings.join('')}</div>`)}
      ${groups.map(([h, rows, foot]) => sec(h, `<div class="glist">${rows.join('')}</div>`, foot)).join('')}
      <div class="me-folds">${u ? meFold('account', [grow('meSwitch', '切换账号', '<span class="spin"></span>', 'meSwitchV', 'me-switch'), grow('bindMail', '邮箱', '<span class="spin"></span>', 'acctEmail'), grow('chPw', '修改密码'), grow('outAll', '退出所有设备'),
        zhRow(grow('meAge', '年龄段', ageLabel(u && u.age), 'meAgeV', 'me-age')), zhRow(grow('meStorage', '数据存放', '已同意 · 香港')), zhRow(grow('#/guide/terms', '用户协议', '和隐私说明一起同意')), zhRow(grow('#/guide/privacy', '隐私说明', '', '', 'me-privacy')),
        grow('meData', '导出我的数据', '', '', 'me-data'), grow('meDelete', '注销账号', '', '', 'me-delete')],
        '绑定邮箱后，可以用验证码登录，忘记密码时自己找回。30 天内来过就一直保持登录；在别人的手机或电脑上用完，记得退出。') : ''}
      ${meFold('help', [grow('#/guide', '操作指南', '', '', 'me-guide'), grow('#/updates', '更新记录', '', '', 'me-updates'), grow('#/feedback', '问题反馈', '', '', 'me-feedback'), zhRow(grow('#/guide/privacy', '隐私说明', '', '', 'me-privacy')), grow('meMore', '更多', '认识语流、匿名问卷、新手引导', '', 'me-more')])}</div>
      ${appPrivacy() ? '<p class="tiny muted me-beian"><span id="meBeian" hidden></span></p>' : ''}
      ${u ? '<div class="me-out"><button class="grow danger" id="out" type="button"><span class="t">退出登录</span></button></div></div><div class="me-pane" id="mePane"></div></div>' : ''}`;
    document.body.classList.toggle('wide-me', !!u);  // route() takes it off again (clearWide)
    // a tablet's list has every group open (no folds there); what a phone remembers as opened is not touched by it
    view.querySelectorAll('details.me-fold').forEach(d => {
      d.addEventListener('toggle', () => { if (!foldFixed(d)) (u && paneOn() ? TAB_OPEN : ME_OPEN)[d.dataset.fold] = d.open; });
      const sm = d.querySelector('summary'); if (sm) sm.addEventListener('click', e => { if (foldFixed(d)) e.preventDefault(); });
    });
    paneFolds();
    // 累计 N 篇 and this week's days come from the home data, which may be from before the text just finished (a learner,
    // 2026-11-27: 学完一整篇，我的 still said 累计 0 篇): asked again, the page drawn again quietly if anything changed (as 练习)
    if (u && !fresh) { const drawnFor = location.hash; refreshHome().then(changed => { if (changed) redrawQuietly(drawnFor); }).catch(() => {}); }
    const opened = ME_FOLDS[fold] && document.getElementById('meFold-' + fold);
    if (opened) requestAnimationFrame(() => opened.scrollIntoView({ block: 'start', behavior: 'auto' }));
    const lg = document.getElementById('lg'); if (lg) lg.onclick = () => openLogin();
    document.getElementById('meVoice').onclick = voiceSheet;
    if (document.getElementById('meSound')) document.getElementById('meSound').onclick = soundSheet;
    const mh = document.getElementById('meHabit'); if (mh) mh.onclick = habitSheet;
    const me = document.getElementById('meExam'); if (me) me.onclick = () => examGoalSheet(() => { if (/^#\/me(\/|$)/.test(location.hash)) meView(); });  // saved, and the learner has not gone to another page meanwhile
    document.getElementById('meRemind').onclick = () => (u ? (phase1On() ? remindAllSheet : remindMailSheet) : remindSheet)(p.minutes || 10);
    if (u) fillMailRow();  // 11-progress.js
    const mai = document.getElementById('meAi'); if (mai) { mai.onclick = () => aiUsageSheet(); fillAiRow(); }
    compareWire();
    personalizeWire();  // the switch and 「了解更多」 (81-privacy.js)
    const mi = document.getElementById('meInstall'); if (mi) mi.onclick = installSheet;
    const mw = document.getElementById('meWithdraw'); if (mw) mw.onclick = withdrawInApp;  // 81-privacy.js
    const mpm = document.getElementById('mePerms'); if (mpm) mpm.onclick = permissionsSheet;
    fillBeian();
    const ma = document.getElementById('meApp'); if (ma) ma.onclick = () => FlowApp.call('app.settings').catch(() => toast('打不开 App 的设置页，把语流 App 更新到最新版再试'));
    document.getElementById('meMore').onclick = moreSheet;
    const mk = document.getElementById('meKeys'); if (mk) mk.onclick = shortcutHelp;  // 02-shell.js
    if (BETA) betaInfo();
    if (u) {
      fillMistakeTile();
      const mc = document.getElementById('meClass'); if (mc) mc.onclick = () => classSheet();  // a 老师账号 has no 班级 row
      meClass();
      const b = document.getElementById('bindMail'); b.disabled = true;
      api('/api/account').then(a => {
        const el = document.getElementById('acctEmail'); if (!el) return;
        el.textContent = a.email || '还没有绑定';
        if (a.mail_enabled) { b.disabled = false; b.setAttribute('aria-label', a.email ? '邮箱：' + a.email + '，点这里更换' : '绑定邮箱'); b.onclick = () => bindEmailSheet(a.email); paneReady('#bindMail'); }
        else if (!a.email) el.textContent += '（邮件服务暂未开启）';
      }).catch(() => { const el = document.getElementById('acctEmail'); if (el) el.textContent = ''; });
      document.getElementById('chPw').onclick = () => changePasswordSheet();
      document.getElementById('outAll').onclick = () => signOutEverywhere();
      document.getElementById('meData').onclick = dataSheet;
      document.getElementById('meAge').onclick = () => ageSheet(false);
      document.getElementById('meStorage').onclick = storageSheet;
      document.getElementById('meDelete').onclick = deleteAccountSheet;
      document.getElementById('meSwitch').onclick = () => switchSheet(); const swt = document.getElementById('meSwitchTop'); if (swt) swt.onclick = () => switchSheet();
      fillSwitchRow();  // 切换账号 (81-switch.js)
      meQuickWire();
      pendingShow();  // 还有 N 条没上传 (06-pending.js)
      // 退出登录: only this account; with others remembered here, they are offered (none is opened by itself)
      document.getElementById('out').onclick = () => signOutSheet(false);
      paneSetup(kept);  // a tablet: the column on the right
    }
  }
  // iPhones and iPads: how words, examples and short sentences are played (01-audio-offline.js AUDIO / CLIP), and the
  // silence in front of a word in 标准. Kept on this phone: the app on the home screen keeps its own, and has no address
  // bar for ?audio= and ?lead= (the owner compares the two ways on an iPhone before the default is chosen).
  const SOUND_MODES = [['auto', '连续', '从第一个音开始放；连着点单词时，灵动岛会一直显示「语流 · 单词」，停下 20 秒后收起。（默认）'],
    ['compat', '标准', '每个词是一个前面留了一点静音的小音频，大部分单词不会出现在灵动岛上。「连续」没有声音时选这个。']];
  const soundLabel = () => AUDIO.mode() === 'compat' ? `标准 · 前面 ${AUDIO.lead()} 秒` : '连续';
  function soundSheet() {
    const leadChips = () => AUDIO.LEADS.map(v => `<button class="chip" type="button" data-lead="${v}" aria-pressed="${AUDIO.lead() === v}">${v} 秒${v === AUDIO.LEAD_DEFAULT ? '（默认）' : ''}</button>`).join('');
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">单词读音方式</h2>
      <div class="choice" role="radiogroup" aria-labelledby="sheetTitle">${SOUND_MODES.map(([k, t, d]) => `<button class="opt" type="button" role="radio" data-sound="${k}" aria-checked="${AUDIO.mode() === k}" aria-pressed="${AUDIO.mode() === k}"><b>${t}</b><span class="small muted">${d}</span></button>`).join('')}</div>
      <div class="stack-s" id="leadBox"><b class="small" id="leadTitle">「标准」时单词前面留的静音</b><div class="chips" role="group" aria-labelledby="leadTitle">${leadChips()}</div>
      <p class="tiny muted">开头还被吞，就选长一点；开头都全，可以选短一点，出现在灵动岛上的单词会更少。</p></div>
      <p class="muted small">两种方式在静音键打开时都能听到。只影响这台手机。</p><button class="btn ghost" data-close type="button">完成</button></div>`, card => {
      const shown = () => { const v = document.getElementById('meSoundV'); if (v) v.textContent = soundLabel(); };
      card.querySelectorAll('[data-sound]').forEach(b => b.onclick = () => {
        AUDIO.setMode(b.dataset.sound);
        card.querySelectorAll('[data-sound]').forEach(x => { x.setAttribute('aria-checked', String(x === b)); x.setAttribute('aria-pressed', String(x === b)); });
        shown(); toast('单词读音方式：' + soundLabel());
      });
      card.querySelectorAll('[data-lead]').forEach(b => b.onclick = () => {
        AUDIO.setLead(Number(b.dataset.lead));
        card.querySelectorAll('[data-lead]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
        shown(); toast(`「标准」时单词前面留 ${AUDIO.lead()} 秒静音`);
      });
    });
  }
  const VOICE_TRY = 'It was a bright, cold morning, and the streets were almost empty.';
  function voiceSheet() {
    // Each voice with a key to hear it say one sentence (a tablet's column: four cards, 99-zz-tablet-b5.css; a phone's
    // sheet keeps its four chips: the wrapper is no box there and 试听 is not shown). 试听 does not choose the voice. The
    // sentence is the server voice's (made once for everyone); where that is off there is no key.
    const cards = `<div class="voices mv-cards" role="radiogroup" aria-label="朗读声音">${Object.entries(VOICE_LABELS).map(([k, l]) =>
      `<div class="mv-card${S.voice === k ? ' on' : ''}"><button class="chip small" role="radio" data-voice="${k}" aria-checked="${S.voice === k}" aria-pressed="${S.voice === k}">${l}</button><span class="mv-now tb-only" aria-hidden="true">正在用</span>${
        SV.on() ? `<button class="link mv-try tb-only" type="button" data-try="${k}" aria-label="试听${l}">${fi('voice')}<span>试听</span></button>` : ''}</div>`).join('')}</div>`;
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">朗读声音</h2>${cards}${aiVoiceNote('AI 合成')}
      <p class="muted small">语流里的读音和朗读都是 AI 合成的，不是真人录的：精选材料和单词用 Kokoro，其余（AI 的回复、口语情景、没有录音的句子）用 CosyVoice，都是自然人声。学一篇材料时，也可以在「听」这一步随时切换声音。</p><p class="muted small">词典里的音标是英式的。选美音时，音标前面会标一个「英」。</p><button class="btn ghost" data-close type="button">完成</button></div>`, card => {
      card.querySelectorAll('[data-voice]').forEach(b => b.onclick = async () => {
        await setVoice(b.dataset.voice);
        card.querySelectorAll('[data-voice]').forEach(x => { x.setAttribute('aria-pressed', String(x === b)); x.setAttribute('aria-checked', String(x === b)); x.parentNode.classList.toggle('on', x === b); });
        const v = document.getElementById('meVoiceV'); if (v) v.textContent = VOICE_LABELS[b.dataset.voice];
        toast('朗读声音：' + VOICE_LABELS[b.dataset.voice]);
      });
      card.querySelectorAll('[data-try]').forEach(b => b.onclick = () => TTS.say(VOICE_TRY, null, null, { voice: b.dataset.try, rate: 1, title: '语流 · 试听' }));
    });
  }
  function remindSheet(minutes) {
    const ics = h => `/api/next/vocab/reminder.ics?kind=plan&hour=${h}&minutes=${minutes}`;
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">每天提醒</h2>
      <p class="muted small">加到手机日历：每天到点提醒你打开今天的计划。不用装 App、不用邮箱，iPhone 和安卓都能用。</p>
      <div class="row"><select id="mHour" aria-label="提醒时间">${Array.from({ length: 18 }, (_, k) => k + 6).map(h => `<option value="${h}" ${h === 20 ? 'selected' : ''}>每天 ${h}:00</option>`).join('')}</select>
        <a class="btn primary" id="mCal" href="${ics(20)}">加到手机日历</a></div>
      <p class="tiny muted">打开下载的文件，选「添加到日历」即可；不想要了就在日历里删掉这个日程。</p><button class="btn ghost" data-close type="button">完成</button></div>`, card => {
      const hour = card.querySelector('#mHour'), cal = card.querySelector('#mCal');
      hour.onchange = () => { cal.href = ics(hour.value); };
    });
  }
  /* ---------- on the home screen: two steps for the phone in hand, or one tap where the browser offers it ---------- */
  const STANDALONE = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const IN_WECHAT = /MicroMessenger/i.test(navigator.userAgent);  // WeChat cannot install; its own bar says how to leave it
  function installKind() {
    const ua = navigator.userAgent, ipad = /iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);  // iPadOS says Mac
    if (IN_WECHAT && !/iPhone|iPod/.test(ua) && !ipad) return 'wechat';
    if (/iPhone|iPod/.test(ua) || ipad) return /CriOS|FxiOS|EdgiOS|OPiOS|MicroMessenger|QQ\//.test(ua) ? 'ios-other' : ipad ? 'ipad' : 'iphone';
    if (installPrompt) return 'prompt';
    if (/Android/i.test(ua)) return 'android';
    // HarmonyOS NEXT (鸿蒙 5 and up: 华为浏览器 and other ArkWeb browsers) says OpenHarmony and no Android; without this it
    // was told to use Chrome or Edge, as on a computer. HarmonyOS 4 and before say Android and keep the Android steps.
    return /OpenHarmony/i.test(ua) ? 'harmony' : 'desktop';
  }
  addEventListener('appinstalled', () => { save('flow-installed', Date.now()); installPrompt = null; const n = document.getElementById('installNudge'); if (n) n.remove(); });
  // The 今日 notice: a phone browser (not WeChat, not already on the home screen) of a learner who has studied once.
  function installNudgeDue(h) {
    return !!(S.user && TOUCH && !IN_WECHAT && !STANDALONE() && !load('flow-installed') && h.stats && (h.stats.materials_done || 0) >= 1
      && Date.now() - (load('flow-install-later') || 0) > 30 * 864e5);
  }
  function installSheet() {
    const k = installKind(), share = '<svg class="ishare" viewBox="0 0 24 24" aria-label="分享按钮"><path d="M12 15V3M8 7l4-4 4 4"/><path d="M7 10H6v10h12V10h-1"/></svg>';
    const steps = {
      iphone: [`点屏幕<b>底部中间</b>的分享按钮 ${share}`, '往下滑，点「<b>添加到主屏幕</b>」，再点右上角的「添加」'],
      ipad: [`点<b>右上角</b>的分享按钮 ${share}`, '往下滑，点「<b>添加到主屏幕</b>」，再点「添加」'],
      'ios-other': ['苹果手机要用 <b>Safari</b> 才能放到桌面：点下面的「复制网址」，打开 Safari，粘贴并前往', `在 Safari 里点底部中间的分享按钮 ${share}，选「<b>添加到主屏幕</b>」`],
      wechat: ['微信里不能放到桌面：点右上角「<b>···</b>」，选「<b>在浏览器打开</b>」', '在浏览器里打开「我的 → 添加到桌面」，按那里的两步做'],
      android: ['点浏览器右上角的 <b>⋮</b>（有的浏览器在底部，是 <b>≡</b>）', '选「<b>添加到主屏幕</b>」或「<b>安装应用</b>」（有的手机叫「添加到桌面」）'],
      harmony: ['点浏览器的菜单按钮（华为浏览器在底部，是 <b>≡</b>）', '找到「<b>添加到桌面</b>」点一下（有的版本叫「添加至桌面」）'],
      desktop: ['用 Chrome 或 Edge 打开语流，点地址栏右边的「安装」图标', '装好以后，可以从开始菜单或程序坞打开'],
    }[k];
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">把语流放到桌面</h2>
      <p class="muted small">像 App 一样从桌面一点就开，界面全屏；听过的音频会缓存下来，网络差的时候也能复习。</p>
      ${k === 'prompt' ? '<button class="btn primary" id="doInstall" type="button">安装到桌面</button>' : `<ol class="isteps">${steps.map(x => `<li>${x}</li>`).join('')}</ol>`}
      ${k === 'ios-other' ? '<button class="btn" id="copyUrl" type="button">复制网址</button>' : ''}
      <button class="btn ghost" data-close type="button">${k === 'prompt' ? '取消' : '知道了'}</button></div>`, card => {
      const di = card.querySelector('#doInstall');
      if (di) di.onclick = async () => {
        const p = installPrompt; if (!p) return closeSheet();
        let ok = false; p.prompt(); try { ok = (await p.userChoice).outcome === 'accepted'; } catch (e) { /* dismissed */ }
        installPrompt = null; closeSheet();
        if (ok) { save('flow-installed', Date.now()); toast('放好了，在桌面上找「语流」'); }
        route(true);
      };
      const cu = card.querySelector('#copyUrl');
      if (cu) cu.onclick = () => { const u = location.origin + '/'; (navigator.clipboard ? navigator.clipboard.writeText(u) : Promise.reject()).then(() => toast('网址已复制，去 Safari 粘贴打开'), () => prompt(zhEn('复制这个网址，到 Safari 里打开', 'Copy this link and open it in Safari'), u)); };
    });
  }

  // Binding an email: the current password, then a 6-digit code sent to the new address (as at sign-up).
  function bindEmailSheet(cur) {
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">${cur ? '更换' : '绑定'}邮箱</h2>
      <p class="muted small">先输入当前密码确认是你本人，再把发到新邮箱的 6 位验证码填回来。</p>
      <form id="bm" class="stack" novalidate><label class="field">邮箱<input name="email" type="email" autocomplete="email" inputmode="email" autocapitalize="off" spellcheck="false" required></label>
        ${pwField('当前密码', 'password', 'current-password')}
        <div class="code-row"><label class="field">验证码<input name="code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required></label>
          <button class="btn small" type="button" data-send>发送验证码</button></div>
        <button class="btn primary" type="submit">完成绑定</button></form>
      <p class="err" id="bmErr" role="alert"></p><button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      bindEyes(card);
      const form = card.querySelector('#bm'), err = card.querySelector('#bmErr'), send = card.querySelector('[data-send]');
      send.onclick = async () => {
        err.textContent = ''; send.disabled = true;
        try { const r = await api('/api/account/email/request', { email: form.email.value.trim(), password: form.password.value, mode: 'code' }); toast(r.message || '验证码已发送'); countdown(send); form.code.focus(); }
        catch (x) { fieldError(form, err, { message: x.message, field: x.field || 'email' }); send.disabled = false; }
      };
      form.onsubmit = async e => {
        e.preventDefault(); err.textContent = '';
        if (!/^\d{6}$/.test(form.code.value.trim())) return fieldError(form, err, { message: '请先发送验证码，再填邮件里的 6 位数字', field: 'code' });
        const b = form.querySelector('[type=submit]'); b.disabled = true;
        try { await api('/api/account/email/confirm', { email: form.email.value.trim(), code: form.code.value.trim() }); closeSheet(); toast('邮箱已绑定，忘记密码时可以自己找回了'); await refreshHome(); route(true); }
        catch (x) { fieldError(form, err, x); b.disabled = false; }
      };
    });
  }
  // A new password ends every session, this one too: sign in again with it.
  function changePasswordSheet() {
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">修改密码</h2>
      <p class="muted small">改好以后，所有手机和电脑上的登录都会退出，用新密码重新登录就行。</p>
      <form id="cp" class="stack" novalidate>${pwField('原密码', 'old', 'current-password')}${pwField('新密码', 'new', 'new-password', '至少 10 位，最好是一句只有你知道的话')}
        ${pwField('再输一次新密码', 'again', 'new-password')}<button class="btn primary" type="submit">保存新密码</button></form>
      <p class="err" id="cpErr" role="alert"></p><button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      bindEyes(card);
      const form = card.querySelector('#cp'), err = card.querySelector('#cpErr');
      form.onsubmit = async e => {
        e.preventDefault(); err.textContent = '';
        if (form.new.value.length < 10) return fieldError(form, err, { message: '新密码至少 10 位', field: 'new' });
        if (form.new.value !== form.again.value) return fieldError(form, err, { message: '两次输入的新密码不一样', field: 'again' });
        const b = form.querySelector('[type=submit]'); b.disabled = true;
        try {
          await api('/api/password', { old_password: form.old.value, new_password: form.new.value });
          S.user = null; S.csrf = ''; closeSheet(); await refreshHome(); route();
          openLogin('密码已修改，请用新密码登录。', 'pw');
        } catch (x) { fieldError(form, err, { message: x.message, field: /原密码/.test(x.message) ? 'old' : /新密码/.test(x.message) ? 'new' : '' }); b.disabled = false; }
      };
    });
  }
  // 我的数据 (account_data.py): the word book for Excel/WPS/Numbers or for Anki, or every record of the account. Plain
  // links: the server sends them as files. WeChat does not save files, so there the way out is the phone's browser.
  const EXPORTS = [['/api/next/export/cards.csv', '单词本 · Excel 表格', '.csv', 'export-csv'],
    ['/api/next/export/cards-anki.txt', '单词本 · 导入 Anki', '.txt', 'export-anki'],
    ['/api/next/export/records.json', '全部学习记录', '.json', 'export-json']];
  function dataSheet() {
    const n = S.home && S.home.stats ? S.home.stats.cards : null;
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">导出我的数据</h2>
      ${IN_WECHAT ? '<p class="small card sunk">微信里不能保存文件：点右上角「…」，选「在浏览器打开」，再到「我的 → 导出我的数据」。</p>' : ''}
      <div class="glist">${EXPORTS.map(([href, label, ext, tap], k) => `<a class="grow" href="${href}" download data-tap="${tap}"><span class="t">${label}</span><span class="v small muted">${k < 2 && n != null ? n + ' 条 · ' : ''}${ext}</span><span class="go" aria-hidden="true">↓</span></a>`).join('')}</div>
      <p class="tiny muted">表格用 Excel、WPS 或 Numbers 直接打开：英文、中文意思、原文例句、来源和复习情况各占一列。Anki：在电脑上「文件 → 导入」选这个文件，正面是英文，背面是中文意思和原文例句。全部学习记录是一个 JSON 文件，有单词本、每次复习、学过的材料、测评和设置，留底或换地方用。</p>
      <button class="btn ghost" data-close type="button">完成</button></div>`);
  }
  // 注销账号: what goes (all of it, for good), a copy first if wanted, the password once more. Afterwards this phone
  // forgets the account too.
  function deleteAccountSheet() {
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">注销账号</h2>
      <p class="small">注销后，这个账号和它的全部学习记录都会删除，<b>不能恢复</b>：单词本和复习安排、学过的材料、测评和能力雷达、写作和口语的批改记录、发过的问题反馈和截图。同样的用户名和邮箱以后可以重新注册，但会从头开始。</p>
      <p class="small">想留一份？<button class="link" id="dlFirst" type="button">先导出单词本和学习记录</button></p>
      <form id="da" class="stack" novalidate>${pwField('输入密码确认', 'password', 'current-password')}
        <button class="btn danger-btn" type="submit">永久注销这个账号</button></form>
      <p class="err" id="daErr" role="alert"></p><button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      bindEyes(card);
      card.querySelector('#dlFirst').onclick = dataSheet;
      const form = card.querySelector('#da'), err = card.querySelector('#daErr');
      form.onsubmit = async e => {
        e.preventDefault(); err.textContent = '';
        if (!form.password.value) return fieldError(form, err, { message: '请输入密码', field: 'password' });
        const b = form.querySelector('[type=submit]'); b.disabled = true;
        try {
          await api('/api/account/delete', { password: form.password.value });
          forgetAccountHere(); S.user = null; S.csrf = ''; accountChanged(); closeSheet(); await refreshHome();
          location.hash = '#/'; route(); toast('账号已注销，学习记录已全部删除');
        } catch (x) { fieldError(form, err, { message: x.message, field: 'password' }); b.disabled = false; }
      };
    });
  }
  // What this phone kept for the account: the copies (snapClear) and the small notes of where the learner was.
  // The phone's own choices (voice, text size, 复读) stay.
  function forgetAccountHere() {
    save(OUTBOX.key(snapOwner()), null);
    if ((load('flow-next-outbox-owner') || OUTBOX.pendingOwner) === snapOwner()) {
      // Keep the owner pin if storage refuses deletion. A later login must not adopt the queue.
      save('flow-next-outbox', null);
      try {
        const raw = localStorage.getItem('flow-next-outbox');
        if (raw == null || raw === 'null') {
          OUTBOX.pendingOwner = null; OUTBOX.unpinned = false;
          OUTBOX.fallbackOwner(null).catch(() => {});
          save('flow-next-outbox-owner', null);
        }
      } catch (e) { /* cannot confirm removal */ }
    }
    snapClear();
    save('flow-progress:' + snapOwner(), null);  // after stopping playback, which saves its last position
    try {
      ['flow-habit-lastweek', 'flow-habit-cheered', 'flow-next-mail-nudge', 'flow-next-suggest-skip', 'flow-words-stats'].forEach(k => localStorage.removeItem(k));
      Object.keys(localStorage).filter(k => k.startsWith('flow-next-steps-')).forEach(k => localStorage.removeItem(k));
    } catch (e) { /* private mode */ }
  }
  // A lost phone, a shared computer: end the account's sessions everywhere, this one included.
  async function logoutHere(button, all, offerSwitch, clear) {
    if (button.disabled) return;
    button.disabled = true;
    const owner = snapOwner();
    try {
      await OUTBOX.flush();
      await OUTBOX.beforeAccountChange();
      if (owner !== snapOwner()) return;
      const reply = await api('/api/logout', all ? { all: true } : {});
      if (!reply || reply.ok !== true) throw new Error(zhEn('退出未确认，请重试', 'Sign-out was not confirmed. Try again.'));
      if (owner !== snapOwner()) return;
    } catch (err) {
      toast(err.message); return;
    } finally { button.disabled = false; }
    snapClear(); S.user = null; S.csrf = ''; S.home = null; closeSheet(); accountChanged();
    if (clear) clearStudyHere();
    toast(clear ? (all ? zhEn('已在所有设备上退出，这台设备上的学习设置也清掉了', 'Signed out everywhere. This device\'s learning settings are cleared too')
      : zhEn('已退出，这台设备上的学习设置也清掉了', 'Signed out. This device\'s learning settings are cleared too')) : all ? '已在所有设备上退出' : '已退出');
    await route();
    if (offerSwitch && !S.user) switchSheet(true);
  }
  function signOutEverywhere() { signOutSheet(true); }
  // 退出登录 and 退出所有设备 ask first, and whether this device's learning settings go too (handoff 5.14: on a shared phone
  // the next person, signed out, saw the last one's 学习目标 and 水平). Unticked it is as before; ticked, clearStudyHere().
  function signOutSheet(all) {
    const what = zhEn('学习目标和水平、每天多久、没登录时选的话题、口音和界面语言、这台设备登录过的记号（下次打开登录框停在「注册」）', 'your learning goal and level, minutes a day, the topic, accent and language chosen while signed out, and the mark that this device has signed in (the sign-in box opens on Sign up next time)')
      + (appNotifyHere() ? zhEn('，还有这台设备上 App 的复习提醒', ', and the app\'s review reminders on this device') : '');
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">${all ? '退出所有设备？' : zhEn('退出登录？', 'Sign out?')}</h2>
      <p class="small">${all ? '所有手机、平板和电脑上的语流都会退出登录，包括这一台。学习记录不会丢，重新登录就回来了。' : zhEn('这台设备会退出登录。学习记录不会丢，重新登录就回来了。', 'This device will sign out. Your learning records stay; sign in again and they\'re back.')}</p>
      <label class="checkline">${tickbox('clear')}<span>${zhEn('也清掉这台设备上的学习设置', 'Also clear this device\'s learning settings')}</span></label>
      <p class="tiny muted" id="soWhat">${what}${zhEn('。公用设备上建议勾上；朗读声音、字号这些本机偏好会留着。存到本机的材料和没写完的草稿，退出时本来就会清掉。', '. Tick it on a shared device; this device\'s voice and text size stay. Saved materials and unfinished drafts are cleared on sign-out anyway.')}</p>
      <button class="btn primary" id="soGo" type="button">${all ? '退出所有设备' : '退出登录'}</button><button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      const box = card.querySelector('input[name=clear]'); box.setAttribute('aria-describedby', 'soWhat');  // what goes is read with the box
      card.querySelector('#soGo').onclick = e => logoutHere(e.currentTarget, all, !all, box.checked);
    });
  }
  // the app on this device has its own review reminders (not HarmonyOS, not a browser)
  const appNotifyHere = () => { try { return !!(window.FlowApp && FlowApp.has && FlowApp.has('notify') && FlowApp.notify); } catch (e) { return false; } };
  // What this device keeps for whoever uses it signed out, and hands to the next account that signs in: 学习目标, 水平 and
  // 每天多久 (S.guest), the library topic, the 口音 and interface language waiting for an account, the 水平 hint put off;
  // and the account's little markers (this week's cheer, the mail nudge…). The review copies (both, flow-next-review-other
  // too) go with snapClear already. The app's reminders go off (off(); an older app: sync(null)). The device's own choices
  // (voice, text size, look) stay.
  function clearStudyHere() {
    S.guest = null; S.placed = '';
    ['flow-next-guest', 'flow-next-lib-theme', 'flow-accent-guest', 'flow-lang-guest', 'flow-level-hint-later', 'flow-next-review-cache', 'flow-next-review-other',
      'flow-habit-lastweek', 'flow-habit-cheered', 'flow-next-mail-nudge', 'flow-next-suggest-skip', 'flow-words-stats', 'flow-signed-in'].forEach(k => save(k, null));
    try { ['flow-next-review-cache', 'flow-next-review-other'].forEach(k => localStorage.removeItem(k)); } catch (e) { /* private mode */ }
    if (appNotifyHere()) {
      try { const n = FlowApp.notify; Promise.resolve(typeof n.off === 'function' ? n.off() : n.sync(null)).catch(() => { /* the app's own business */ }); }
      catch (e) { /* the app's own business */ }
    }
  }


