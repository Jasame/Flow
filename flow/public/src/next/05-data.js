  /* ---------- data: pages that show at once, preloading, one request per page at a time ---------- */
  // Three layers, so a page appears without waiting and the next one is often ready before it is tapped:
  // - In memory: GET answers are shared and kept two minutes (the site's lists of levels and goals a day), and a
  //   request in flight is shared too, so a page and a preload of it never fetch twice. Anything sent (a POST) may
  //   change them, so it empties this memory.
  // - On the phone (localStorage): the last 今日 and the last five materials, per account. The next visit draws the
  //   page from them at once while the fresh data loads, and draws it again, quietly, if anything changed. Signing
  //   out clears them; the session's CSRF token is never kept there (sending waits for the server's answer instead).
  // - Preloading: once the first page is on screen and the phone is idle, the data of the other tabs; when a finger
  //   touches a link, the data of the page it leads to. Nothing that changes data is preloaded (the review queue
  //   brings in today's new words, so it is fetched only on a touch of 复习). Not with Save-Data or on 2G, except on
  //   a touch: that page was asked for.
  const DATA = { mem: new Map(), ok: null, ready: null, fromSnap: false };
  DATA.ready = new Promise(ok => {
    DATA.ok = () => {
      ok();
      if (typeof NATIVE !== 'undefined') NATIVE.session();
    };
  });
  // Day-specific plans and queues roll over at midnight in the server's UTC+8 day.
  const planDay = ms => Math.floor((ms + 8 * 3600e3) / 864e5);
  const KEEP_MS = [[/^\/api\/next\/meta$/, 864e5], [/./, 12e4]];
  const parseJSON = t => { try { return t ? JSON.parse(t) : {}; } catch (e) { return {}; } };
  function dataGet(path, quiet) {
    const now = Date.now(), e = DATA.mem.get(path), owner = snapOwner();
    const daily = /^\/api\/next\/(home|review)(?:\?|$)/.test(path);
    const read = t => {
      if (owner !== snapOwner()) throw new Error(zhEn('账号已切换', 'Account changed'));
      // POSTs can clear the cache before an older response lands. Use the learning day itself.
      if (daily && planDay(Date.now()) !== planDay(now)) {
        throw new Error(zhEn('今日计划已更新', 'Today’s plan changed'));
      }
      return parseJSON(t);
    };
    // A new offline save must not replay this tab's earlier material over another tab's copy.
    if (path.includes('&offline=1')) return request(path, undefined, quiet).then(x => read(x.t));
    if (e && e.owner === owner && (!daily || planDay(e.at) === planDay(now)) && now - e.at < KEEP_MS.find(([re]) => re.test(path))[1]) return e.p.then(read);
    const p = request(path, undefined, quiet).then(x => x.t);
    DATA.mem.set(path, { at: now, p, owner });
    p.catch(() => { const x = DATA.mem.get(path); if (x && x.p === p) DATA.mem.delete(path); });
    return p.then(read);
  }
  function dataForget() { for (const k of [...DATA.mem.keys()]) if (!/^\/api\/next\/meta$/.test(k)) DATA.mem.delete(k); }
  function prefetch(path) { if (path) dataGet(path, true).catch(() => {}); }
  const materialPath = id => '/api/next/material?id=' + encodeURIComponent(id) + (S.user ? '' : '&level=' + encodeURIComponent(level()));
  // 全部材料's 话题 starts at the main 学习目的's theme (PRODUCT-CHANGES 1: 工作沟通 → 职场沟通, 考试 → 校园学习, 日常交流 →
  // 日常生活; the others 全部话题) until the learner picks one; from then on their pick, kept on the device ('' = 全部话题).
  const GOAL_THEME = { work: 'work', exam: 'campus', daily: 'life' };
  function libDefault() {
    const picked = load('flow-next-lib-theme'), p = (S.home && S.home.profile) || S.guest || {};
    return { level: hasProfile() ? level() : '', theme: typeof picked === 'string' ? picked : GOAL_THEME[p.goal] || '', page: 1, featured: '1' };
  }
  function libraryPath(f) {
    if (!f) { try { f = JSON.parse(sessionStorage.getItem('flow-next-lib') || 'null'); } catch (e) { f = null; } }
    f = f || libDefault();
    return `/api/next/library?level=${f.level}&theme=${f.theme}&page=${f.page}&featured=${f.featured}`;
  }

  // ---- the copy kept on the phone
  const SNAP = 'flow-snap';
  // Rotate independently of the large home snapshot, even if that write fails.
  // No account data or session token is needed to invalidate an already open tab.
  const SNAP_EPOCH = 'flow-snap-epoch';
  let pageEpoch = load(SNAP_EPOCH);
  function snapInvalidated() {
    const current = load(SNAP_EPOCH);
    return typeof current === 'string' && current !== pageEpoch;
  }
  const snapOwner = () => (S.user ? 'u' + S.user.id : 'guest');
  function snapGet() { const s = load(SNAP); return s && s.v === 1 ? s : null; }
  function snapPut(fn, material = false) {
    if (OUTBOX.unpinned || snapInvalidated()) return;
    try {
      const old = material ? JSON.parse(localStorage.getItem(SNAP)) : snapGet();
      // Only the home/session flow may establish a different snapshot owner.
      if (material && old && (old.v !== 1 || old.owner !== snapOwner())) return;
      const s = old && old.owner === snapOwner() ? old : { v: 1, owner: snapOwner(), mats: {} };
      fn(s); save(SNAP, s);
    } catch (e) { /* full or private mode: the next visit simply waits for the server */ }
  }
  function snapHome() {
    // S.home without the session's CSRF token (sending waits for the server's own answer)
    const h = JSON.parse(JSON.stringify(S.home || {}));
    if (h.session && h.session.user) delete h.session.user.csrf;
    snapPut(s => { s.home = h; s.at = Date.now(); });
  }
  // The recent-material slot can change independently of the offline download.
  function watchRecent(path) {
    const owner = snapOwner(), before = snapGet();
    const value = s => JSON.stringify(s && s.mats ? s.mats[path] : undefined);
    const entry = value(before);
    return () => {
      const current = snapGet();
      return owner === snapOwner() && (!before || (before.owner === owner && !!current)) &&
        (!current || current.owner === owner) && value(current) === entry;
    };
  }
  function snapMaterial(path, m) {
    snapPut(s => {
      s.mats[path] = { at: Date.now(), m };
      Object.keys(s.mats).sort((a, b) => s.mats[b].at - s.mats[a].at).slice(5).forEach(k => delete s.mats[k]);
    }, true);
  }
  // an empty one, kept by an earlier version when the connection broke (request, 00-head.js), is no copy
  function snapMaterialGet(path) { const s = snapGet(), m = s && s.owner === snapOwner() && s.mats[path] ? s.mats[path].m : null; return m && m.id ? m : null; }
  // Copying out: navigator.clipboard where it works, else a hint to long-press. ai: the text was written by AI (kept for
  // the callers; nothing is added to the copied text while AI marks are off, 00-head.js). Every copy button uses this.
  function copyOut(text, ai, done) {
    const t = String(text || '');
    return (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(() => toast(done || '已复制'), () => {
      // no clipboard here (an old browser, an app view): the same text, selected in a box to copy by hand
      openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">长按选中文字来复制</h2><textarea class="copy-box" readonly rows="8">${esc(t)}</textarea><button class="btn ghost" data-close>关闭</button></div>`,
        card => { const ta = card.querySelector('textarea'); ta.focus(); ta.select(); });
    });
  }
  function snapClear() {
    if (typeof NATIVE !== 'undefined') NATIVE.reset();
    if (typeof SV !== 'undefined' && SV.forgetPrivate) SV.forgetPrivate();
    save(SNAP, null);
    const epoch = Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
    save(SNAP_EPOCH, epoch);
    pageEpoch = load(SNAP_EPOCH);
    DATA.rolloverOwner = null;
    DATA.mem.clear(); OFF.clear(); draftClearAll(); walkForget();  // half-written texts too (08-drafts.js)
    // Pending actions survive a failed flush in their owner's partition. Account deletion removes it too.
    save('flow-next-review-cache', null); save('flow-next-review-other', null);
    for (const id of Object.keys(MAT)) delete MAT[id];
    try {
      localStorage.removeItem('flow-next-review-cache'); localStorage.removeItem('flow-next-review-other');
      // Only OUTBOX.migrate retires the legacy queue, after verifying its account copy.
      localStorage.removeItem('flow-lookup-recent'); localStorage.removeItem('flow-next-follow-last');
      localStorage.removeItem('flow-next-help');  // help used on a text (20-study.js HELP; its memory copy is per account)
      Object.keys(localStorage).filter(k => k.startsWith('flow-next-steps-')).forEach(k => localStorage.removeItem(k));
    } catch (e) { /* private mode */ }
  }

  // ---- preloading
  const idle = f => (window.requestIdleCallback ? requestIdleCallback(f, { timeout: 2500 }) : setTimeout(f, 900));
  function prefetchTabs() {
    if (PRELOAD.frugal()) return;
    idle(() => {
      if (S.user) { prefetch('/api/next/vocab'); prefetch('/api/next/cards?q=&page=1&f='); prefetch('/api/next/radar'); }
      if (!S.meta) prefetch('/api/next/meta');
      prefetch(libraryPath());
    });
  }
  // A link's page, and the data it will ask for first: fetched while the finger is still on the screen.
  const ROUTE_DATA = [
    [/^#\/m\/([^/?]+)/, m => [materialPath(decodeURIComponent(m[1]))]],
    [/^#\/cards\/?$/, () => (S.user ? ['/api/next/vocab', '/api/next/cards?q=&page=1&f='] : [])],
    [/^#\/review$/, () => (S.user ? ['/api/next/review'] : [])],
    [/^#\/library$/, () => [libraryPath()]],
    [/^#\/practice$/, () => (S.user ? ['/api/next/radar'] : [])],
    [/^#\/me$/, () => (S.meta ? [] : ['/api/next/meta'])],
    [/^#\/graph$/, () => ['/api/next/graph' + guestQuery(true)]],
    [/^#\/growth$/, () => (S.user ? ['/api/next/growth'] : [])],
    [/^#\/report$/, () => (S.user ? ['/api/next/report'] : [])],
    [/^#\/series\/([^/?]+)/, m => ['/api/next/series?id=' + encodeURIComponent(decodeURIComponent(m[1]))]],
  ];
  function prefetchFor(hash) {
    for (const [re, f] of ROUTE_DATA) { const m = hash.match(re); if (m) { f(m).forEach(prefetch); return; } }
  }
  addEventListener('pointerdown', e => {
    const a = e.target && e.target.closest && e.target.closest('a[href^="#/"]');
    if (a) prefetchFor(a.getAttribute('href'));
  }, { capture: true, passive: true });
