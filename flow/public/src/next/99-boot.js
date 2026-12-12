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
    // checking the session. Only a network failure can fall back to that device copy.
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
      try { await refreshHome(); S.homeFresh = true; }
      catch (e) {
        if (e.network && cached && snap.owner === 'u' + cached.user.id) {
          S.home = snap.home; S.user = cached.user; S.csrf = ''; DATA.fromSnap = true; S.homeFresh = true; setDueBadge();
        }
        DATA.ok();
      }
      DATA.opening = false;
      TIPS.load();
      route().then(drawn);
    }
    OUTBOX.flush();
  })();
})();
