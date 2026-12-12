  /* ---------- boot ---------- */
  // 从提醒邮件点进来 (r29): a mail's link carries ?from=remind&k=review|once|weekly. Counted per day and kind only
  // (/api/next/tap: no account, D2), then taken off the address so a link passed on or bookmarked does not carry it.
  function remindOpen() {
    const q = new URLSearchParams(location.search);
    if (q.get('from') !== 'remind') return;
    const keys = { review: 'remind-review', once: 'remind-once', weekly: 'remind-weekly' };  // flow_admin.TAP_LABEL
    const key = Object.prototype.hasOwnProperty.call(keys, q.get('k')) ? keys[q.get('k')] : 'remind-other';
    try { navigator.sendBeacon('/api/next/tap', JSON.stringify({ k: key })); } catch (x) { /* not counted */ }
    q.delete('from'); q.delete('k');
    const rest = q.toString();
    try { history.replaceState(null, '', location.pathname + (rest ? '?' + rest : '') + location.hash); } catch (x) { /* the address stays */ }
  }
  (async function boot() {
    remindOpen();
    wechatBar();
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
    // A cookie can change in another tab. Never mount a previous account's forms while
    // checking the session. A cached owner is not proof of the current identity.
    const snap = snapGet(), drawn = () => { SPLASH.done(); firstViewDrawn(); prefetchTabs(); keepTodayOffline(); };
    DATA.opening = true;
    await OUTBOX.recover(snap);
    const cached = snap && snap.home && snap.home.session;
    if (cached && !cached.user) {
      S.home = snap.home; S.user = null; S.csrf = ''; DATA.fromSnap = true; S.homeFresh = true; setDueBadge();
      DATA.opening = false;
      const drawnFor = location.hash;
      route().then(drawn);
      try { if (await refreshHome()) redrawQuietly(drawnFor); } catch (e) { DATA.ok(); }
      TIPS.load();
    } else {
      // On a slow Today request a lighter, current session can unlock the saved plan.
      // Do not pay for the second request on normal loads or when opening a private form.
      let check, timer, preview;
      const verify = () => check || (check = request('/api/session', undefined, true).then(r => r.j, () => null));
      const matches = user => user && user.id === cached.user.id && snap.owner === 'u' + user.id;
      try {
        if (cached && !parts()[0]) {
          const hash = location.hash;
          timer = setTimeout(async () => {
            const session = await verify();
            if (!timer || !DATA.opening || hash !== location.hash || !session || !matches(session.user)) return;
            preview = session.user;
            DATA.fromSnap = true;
            applyHome({ ...snap.home, session });
            S.homeFresh = true; DATA.opening = false;
            TIPS.load(); route().then(drawn); OUTBOX.flush();
          }, 250);
          const home = (await request('/api/next/home' + guestQuery(true, true))).j;
          // If the probe is already in flight, neither response alone establishes
          // ownership. Stop previewing, compare both answers, and discard a split pair.
          clearTimeout(timer); timer = null;
          const session = check && await check;
          if (preview) {
            if (S.user !== preview) return;
            if (!home.session || !matches(home.session.user)) { location.reload(); return; }
            if (applyHome(home)) redrawQuietly(hash);
            return;
          }
          const id = s => s && s.user ? s.user.id : null;
          if (session && id(session) !== id(home.session)) {
            // Fresh request after both responses. Do not re-use either cached owner.
            check = null;
            await refreshHome();
          } else applyHome(home);
        } else await refreshHome();
        S.homeFresh = true;
      } catch (e) {
        clearTimeout(timer); timer = null;
        if (preview) return;
        if (cached && e.network) {
          const session = await verify();
          if (session && matches(session.user)) {
            DATA.fromSnap = true; S.homeFresh = true;
            applyHome({ ...snap.home, session });
          } else if (!session || session.user === undefined) {
            // Do not show private drafts from an unverified session, even for one frame.
            // A tab already open can keep working offline. Retry cold starts on reconnect.
            view.innerHTML = `<div class="empty" role="status"><p>${zhEn('暂时无法确认账号，草稿仍保存在本机。联网后会自动重试。', 'Cannot verify your account. Drafts are still on this device. We’ll retry when you reconnect.')}</p><button class="btn" id="retry">${zhEn('重试', 'Retry')}</button></div>`;
            SPLASH.done();
            const retry = () => location.reload();
            view.querySelector('#retry').onclick = retry;
            addEventListener('online', retry, { once: true });
            return;
          }
        }
        DATA.ok();
      } finally { clearTimeout(timer); }
      DATA.opening = false;
      TIPS.load();
      route().then(drawn);
    }
    OUTBOX.flush();
  })();
})();
