  /* ---------- 还有 N 条没上传 (A0 2026-12-15, handoff 交接问题 3): what this phone did without a connection and has not
     sent yet (OUTBOX, 01-audio-offline.js), said where the learner can see it until it is sent: a grey count on 我的's
     tab, and a row at the top of 我的 that opens the list and 现在重试. Only when there is something; never red, never a
     dialog of its own. Other devices see a piece of work once it is sent: this is how to know it is not yet. ---------- */
  function pendingItems() {
    if (!S.user) return [];
    try { return OUTBOX.list(); } catch (e) { return []; }
  }
  // what each kind of queued call is, in the learner's words (an unknown one is still counted, as 「其他记录」)
  const PENDING_KINDS = [
    ['/api/next/review', '复习单词', 'Word reviews'],
    ['/api/next/review/undo', '撤销复习', 'Undone reviews'],
    ['/api/next/check', '阅读题作答', 'Reading answers'],
    ['/api/next/progress', '学习步骤', 'Study steps'],
    ['/api/next/relisten', '重听记录', 'Re-listens'],
    ['/api/next/history/redo', '重做练习', 'Redone practice'],
  ];
  function pendingGroups(items) {
    const out = [];
    items.forEach(it => {
      const k = PENDING_KINDS.find(x => x[0] === it.path), name = k ? zhEn(k[1], k[2]) : zhEn('其他记录', 'Other records');
      const pack = it.body && it.body.pack, m = pack && typeof OFF !== 'undefined' ? OFF.get(pack) : null;
      const title = m && m.title ? m.title : '';
      let g = out.find(x => x.name === name && x.title === title);
      if (!g) out.push(g = { name, title, n: 0 });
      g.n++;
    });
    return out;
  }
  function pendingLabel(n) { return zhEn(`还有 ${n} 条没上传`, `${n} not synced yet`); }
  // the count on 我的's tab (the bottom bar, or the column on the left) and 我的's own row; called whenever the queue is
  // written (OUTBOX.write), on every page change (setNav), and when another tab writes it or the network comes and goes
  function pendingShow() {
    const n = pendingItems().length;
    document.querySelectorAll('[data-nav="me"]').forEach(a => {
      let b = a.querySelector('.nav-up');
      if (!n) { if (b) b.remove(); return; }
      if (!b) { b = document.createElement('span'); b.className = 'nav-up'; a.appendChild(b); }
      b.textContent = String(n); b.setAttribute('aria-label', pendingLabel(n)); b.setAttribute('role', 'status');
    });
    const slot = document.getElementById('mePendingSlot');
    if (slot) {
      slot.hidden = !n;
      slot.innerHTML = n ? `<button class="grow gi me-pending" id="mePending" type="button" data-tap="me-pending">${fi('sync')}<span class="t">${pendingLabel(n)}</span>
        <span class="v small muted">${navigator.onLine === false ? zhEn('联网后自动上传', 'Sends when online') : zhEn('查看', 'View')}</span><span class="go" aria-hidden="true">›</span></button>` : '';
      const b = document.getElementById('mePending');
      if (b) b.onclick = pendingSheet;
    }
    const sheetList = document.getElementById('pendingList');
    if (sheetList) pendingSheetFill();
  }
  function pendingSheet() {
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">${zhEn('还没上传的记录', 'Not synced yet')}</h2>
      <p class="small muted">${zhEn('这些是没网时在这台设备上做的，联网后会自动上传；上传前，别的手机和电脑上看不到。', 'You did these on this device while offline. They send by themselves once you are online; until then, your other devices do not see them.')}</p>
      <div class="glist" id="pendingList"></div><p class="small muted" id="pendingNote" role="status"></p>
      <div class="row"><button class="btn" id="pendingRetry" type="button">${zhEn('现在重试', 'Try again now')}</button><button class="btn ghost" type="button" data-close>${zhEn('关闭', 'Close')}</button></div></div>`, card => {
      pendingSheetFill();
      const r = card.querySelector('#pendingRetry');
      r.onclick = async () => {
        const note = document.getElementById('pendingNote');
        if (navigator.onLine === false) { note.textContent = zhEn('现在没网，连上以后会自动上传。', 'You are offline. They send once you are back online.'); return; }
        r.disabled = true; note.textContent = zhEn('正在上传…', 'Sending…');
        let sent = 0;
        OUTBOX.quiet = true;
        try { sent = await OUTBOX.flush(); } catch (e) { sent = 0; } finally { OUTBOX.quiet = false; }
        if (!r.isConnected) return;
        r.disabled = false; pendingShow();
        const left = pendingItems().length, last = OUTBOX.last, dropped = last ? last.dropped : 0;
        // records the server would not take any more (Q1 on #881): said as they are, never 「都上传了」, with where to ask
        const said = dropped ? (sent ? zhEn(`上传了 ${sent} 条，`, `Sent ${sent}. `) : '') + zhEn(`${dropped} 条已失效（服务器不再接受，比如题目已经更新），已从这里移除。`, `${dropped} no longer valid (the server would not take them, for example the questions changed) and removed here.`)
          : !left ? zhEn('都上传了。', 'All sent.') : '';
        const rest = left ? (sent || dropped ? zhEn(`还有 ${left} 条，稍后再试。`, `${left} left. Try again later.`) : zhEn('这次没传上去，稍后会再试。', 'Nothing could be sent this time. It will try again later.')) : '';
        note.innerHTML = esc([said, rest].filter(Boolean).join(' '))
          + (dropped ? ` <a class="link" href="#/feedback" data-close>${zhEn('觉得不对？反馈给我们', 'Think this is wrong? Tell us')}</a>` : '');
      };
    });
  }
  function pendingSheetFill() {
    const list = document.getElementById('pendingList'); if (!list) return;
    const groups = pendingGroups(pendingItems());
    list.innerHTML = groups.length ? groups.map(g => `<div class="grow"><span class="t">${esc(g.name)}${g.title ? ` · ${esc(g.title)}` : ''}</span><span class="v small muted">${zhEn(`${g.n} 条`, `${g.n}`)}</span><span></span></div>`).join('')
      : `<p class="small muted">${zhEn('没有待上传的记录。', 'Nothing waiting to send.')}</p>`;
  }
  addEventListener('storage', e => { if (e.key === null || (e.key && e.key.indexOf('flow-next-outbox:') === 0)) pendingShow(); });
  addEventListener('online', () => pendingShow());
  addEventListener('offline', () => pendingShow());
