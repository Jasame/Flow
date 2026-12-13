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
  // Bound only the opening reads, including a stalled response body. A truncated
  // response must not turn a private session into an apparent guest session.
  async function openingRead(home, until) {
    const ctl = new AbortController();
    const limit = Math.min(home ? 7000 : 3500, until - Date.now());
    let deadline;
    const timeout = new Promise((resolve, reject) => {
      deadline = setTimeout(() => {
        const error = new Error('Opening timed out');
        error.network = true;
        reject(error);
        ctl.abort();
      }, Math.max(0, limit));
    });
    try {
      const path = home ? '/api/next/home' + guestQuery(true, true) : '/api/session';
      const { j } = await Promise.race([request(path, undefined, true, ctl.signal), timeout]);
      const s = home ? j && j.session : j;
      if (!s || !(s.user === null || (s.user && s.user.id)) || ctl.signal.aborted) {
        const error = new Error('Incomplete session');
        error.network = true;
        throw error;
      }
      return j;
    } finally { clearTimeout(deadline); }
  }

  // Keep the requested page and its hash. A tap and a reconnect in the same turn
  // must start just one attempt, without reloading the app or discarding the cache.
  function waitToReconnect(error) {
    SPLASH.done();
    document.body.classList.add('boot-hold');
    const offline = navigator.onLine === false;
    const rejected = !offline && error && error.status;
    const heading = rejected ? zhEn('暂时无法打开语流', 'Can’t open Flow right now') : offline ? zhEn('网络已断开', 'You’re offline') : zhEn('暂时连不上语流', 'Can’t reach Flow');
    const detail = rejected ? esc(error.message) : zhEn('为保护隐私，确认账号后再显示学习内容。联网后会自动重试。', 'Your work stays private until we verify your account. We’ll retry when you reconnect.');
    view.innerHTML = `<section class="boot-retry" aria-labelledby="retryTitle"><div role="status">
      <h1 class="h2" id="retryTitle">${heading}</h1><p>${detail}</p></div>
      <button class="btn primary" id="retry">${zhEn('重试', 'Retry')}</button></section>`;
    const logo = document.querySelector('.brand svg');
    if (logo) view.querySelector('.boot-retry').prepend(logo.cloneNode(true));
    return new Promise(resolve => {
      const btn = view.querySelector('#retry');
      const retry = () => {
        removeEventListener('online', retry);
        btn.onclick = null;
        btn.disabled = true;
        btn.textContent = zhEn('正在重试…', 'Retrying…');
        resolve();
      };
      // The server may reject an older client (e.g. changed terms). An explicit
      // retry takes the offered update, even if the automatic reload was tried.
      // A network retry never waits for version checks or reloads a private route.
      btn.onclick = () => {
        if (!rejected || !NEW_ASSET) return retry();
        removeEventListener('online', retry);
        btn.disabled = true;
        btn.textContent = zhEn('正在更新…', 'Updating…');
        takeUpdate(true);
      };
      addEventListener('online', retry, { once: true });
    });
  }

  async function openAccount(snap, draw) {
    const cached = snap && snap.home && snap.home.session;
    const until = Date.now() + 11000;
    const read = home => openingRead(home, until);
    const owner = () => { const saved = snapGet(); return saved && saved.owner; };
    const changed = () => owner() !== (snap && snap.owner);
    const matches = user => cached && cached.user && user && user.id === cached.user.id && snap.owner === 'u' + user.id;
    const id = s => s && s.user ? s.user.id : null;
    const show = (home, saved) => {
      DATA.fromSnap = saved;
      applyHome(home);
      S.homeFresh = true;
      draw();
    };
    // Another tab may have switched accounts while our GET was in flight.
    // Retry once from the current cookie. Do not let a second switch race that retry.
    const recheck = async () => {
      const before = owner(), fresh = await read(true);
      if (owner() !== before) throw new Error('Account changed');
      show(fresh, false);
    };
    // A slow Today request can use the cached plan once the lighter session
    // endpoint confirms the account. Private routes never preview a form.
    let check, timer, preview;
    const verify = () => check || (check = read(false).catch(() => null));
    const hash = location.hash;
    if (cached && !parts()[0]) {
      timer = setTimeout(async () => {
        const session = await verify();
        if (!timer || !DATA.opening || hash !== location.hash || changed() || !session || !matches(session.user)) return;
        preview = session.user;
        show({ ...snap.home, session }, true);
      }, 250);
    }
    let home;
    try {
      home = await read(true);
    } catch (e) {
      clearTimeout(timer); timer = null;
      if (preview) return;
      if (!cached || !e.network) throw e;
      const session = await verify();
      if (!session) throw e;
      if (!changed() && matches(session.user)) return show({ ...snap.home, session }, true);
      // Different account. Only a fresh home may render, never the stored plan.
      return recheck();
    } finally { clearTimeout(timer); timer = null; }

    if (preview) {
      if (S.user !== preview) return;
      if (owner() !== snapOwner() || !matches(home.session.user)) { location.reload(); return; }
      if (applyHome(home)) redrawQuietly(hash);
      return;
    }
    if (check) {
      // A missing or contradictory probe cannot vouch for the earlier home.
      const session = await check;
      if (!session || id(session) !== id(home.session)) return recheck();
    }
    if (changed()) return recheck();
    show(home, false);
  }

  (async function boot() {
    remindOpen();
    wechatBar();
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
    DATA.opening = true;
    await Promise.all([OUTBOX.recover(snapGet()), prepareDraftClaims()]);
    const draw = () => {
      DATA.opening = false;
      document.body.classList.remove('boot-hold');
      TIPS.load();
      route().then(() => { SPLASH.done(); firstViewDrawn(); prefetchTabs(); keepTodayOffline(); });
      OUTBOX.flush();
    };
    while (DATA.opening) {
      let reconnected = false;
      const online = () => { reconnected = true; };
      addEventListener('online', online);
      try { await openAccount(snapGet(), draw); }
      catch (e) {
        if (!DATA.opening) throw e;
        // A reconnect can precede the failed session response by a few milliseconds.
        if (!reconnected) await waitToReconnect(e);
      } finally { removeEventListener('online', online); }
    }
  })();
})();
