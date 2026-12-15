  /* ---------- 存到手机: materials kept on the phone, to study without a connection ---------- */
  // Today's article and the next two are kept by themselves (when the phone is idle; not with Save-Data or on 2G), any
  // other with 「存到手机」 on its page; ten at most, per account. A kept material has its text, its questions with the
  // answers (graded on the phone without a connection) and its narration (kept by the service worker). What is done
  // offline (steps, answers) waits in the outbox and is sent when the phone is back online, so progress and the
  // mistake book are recorded as usual.
  const OFF = {
    key: 'flow-offline', max: 10,
    all() { const s = load(this.key); return s && s.v === 1 && s.owner === snapOwner() ? s : { v: 1, owner: snapOwner(), mats: {} }; },
    get(id) { const s = this.all(); return s.mats[id] ? s.mats[id].m : null; },
    has(id) { return !!this.all().mats[id]; },
    count() { return Object.keys(this.all().mats).length; },
    list() { const s = this.all(); return Object.keys(s.mats).map(id => s.mats[id].m).filter(Boolean); },
    // Do not turn a foreign or unreadable store into an empty one on the write path.
    writable() {
      try {
        // Both stores can be empty while the other tab is switching accounts.
        if (typeof snapInvalidated === 'function' && snapInvalidated()) return null;
        const owner = snapOwner();
        const read = key => {
          const raw = localStorage.getItem(key);
          return raw == null ? null : JSON.parse(raw);
        };
        const snap = read('flow-snap'), s = read(this.key);
        if (snap !== null && (snap.v !== 1 || snap.owner !== owner)) return null;
        if (s !== null && (s.v !== 1 || !s.mats || typeof s.mats !== 'object' || Array.isArray(s.mats))) return null;
        // A normal login leaves the guest cache behind. Start empty only after the new
        // member's home has been saved; never inherit guest articles or replace another member.
        if (s && s.owner !== owner && !(s.owner === 'guest' && snap && owner !== 'guest')) return null;
        return { snap, store: s && s.owner === owner ? s : { v: 1, owner, mats: {} } };
      } catch (e) { return null; }
    },
    // Versions are opaque. Compare the exact entry observed before starting the request,
    // without invalidating independent saves for other articles.
    watch(id) {
      const before = this.writable();
      if (!before) return () => false;
      const owner = before.store.owner, pinned = !!before.snap;
      const entry = JSON.stringify(before.store.mats[id]);
      return (now = this.writable()) => !!now && now.store.owner === owner && (!pinned || !!now.snap) &&
        JSON.stringify(now.store.mats[id]) === entry;
    },
    put(id, m, unchanged) {
      const now = this.writable();
      if (!now || (unchanged && !unchanged(now))) return false;
      const s = now.store;
      // View-only changes (e.g. original vs rewrite) cannot replace another question version.
      if (!unchanged && s.mats[id] && (!s.mats[id].m || s.mats[id].m.check_version !== m.check_version)) return false;
      s.mats[id] = { at: Date.now(), m };
      Object.keys(s.mats).sort((a, b) => s.mats[b].at - s.mats[a].at).slice(this.max).forEach(k => delete s.mats[k]);
      // save() ignores quota/private-mode errors. Verify this exact write, not just a previous copy.
      try {
        const raw = JSON.stringify(s);
        localStorage.setItem(this.key, raw);
        if (!s.mats[id] || localStorage.getItem(this.key) !== raw) return false;
        // A write can update the open recording or evict the open article.
        if (typeof document !== 'undefined') {
          const chip = document.getElementById('keepOff');
          if (chip && chip.refreshOffline && chip.tagName !== 'BUTTON' &&
              (chip.offId === id || !s.mats[chip.offId])) chip.refreshOffline();
        }
        return true;
      } catch (e) { return false; }
    },
    clear() {
      save(this.key, null);
      // The storage event only reaches other tabs.
      if (typeof document !== 'undefined') refreshOffChip();
      // snapClear runs on account changes. Detach only the previous account's import audio.
      try {
        if (window.caches) {
          caches.delete('flow-own-v1').catch(() => {});  // older worker
          caches.delete('flow-own-v2-' + snapOwner()).catch(() => {});
        }
      } catch (e) { /* storage blocked */ }
    },
  };
  // An open article in MAT can outlive its offline copy. Verify the key before attaching it.
  function matchesReadingKey(current, copy) {
    return Array.isArray(copy.answers) && sameReadingQuestions(current, copy) &&
      copy.answers.length === current.questions.length;
  }
  function sameReadingQuestions(current, copy) {
    return typeof current.check_version === 'string' && !!current.check_version.trim() &&
      current.check_version === copy.check_version && Array.isArray(current.questions) &&
      JSON.stringify(current.questions) === JSON.stringify(copy.questions);
  }
  function offAudioUrls(id, m) {
    const vs = (m && m.audio && m.audio.voices) || [];
    if (!vs.length) return [];
    const base = `/audio/${vs.includes(S.voice) ? S.voice : vs[0]}/${encodeURIComponent(id)}`;
    return ['json', 'mp4'].map(ext => `${base}.${ext}?v=${m.audio.version}`);
  }
  const offDownloads = new Map(); // shared across step changes and reopening the same article
  function offController() { return navigator.serviceWorker && navigator.serviceWorker.controller; }
  async function offBounded(work, ms) {
    let timer;
    try {
      return await Promise.race([work, new Promise((_, reject) => {
        if (typeof setTimeout === 'function') timer = setTimeout(() => reject(Error('timeout')), ms);
      })]);
    } finally { if (timer != null) clearTimeout(timer); }
  }
  // Keep this check identical in 06-offline.js and sw.js. Consume only a disposable response.
  // Inspect the first ISO BMFF box, never decode or buffer the entire recording for a status check.
  async function validRecordingPart(url, response) {
    if (!response || response.status !== 200 || response.headers.get('Content-Length') === '0' ||
        /^(text\/html|application\/xhtml)/i.test(response.headers.get('Content-Type') || '')) return false;
    try {
      if (url.split('?')[0].endsWith('.json')) {
        const data = await response.json(), rows = data && data.sentences;
        return Array.isArray(rows) && rows.length > 0 && rows.every(row =>
          row && Number.isFinite(row.s) && Number.isFinite(row.e) && row.s >= 0 && row.e >= row.s);
      }
      if (!response.body) return false;
      const reader = response.body.getReader();
      try {
        let box = '', offset = 0;
        while (offset < 8) {
          const { done, value } = await reader.read();
          if (done) return false;
          for (let i = 0; i < value.length && offset < 8; i++, offset++) {
            if (offset >= 4) box += String.fromCharCode(value[i]);
          }
        }
        return ['ftyp', 'moov', 'mdat', 'free', 'wide'].includes(box);
      } finally { reader.cancel().catch(() => {}); }
    } catch (err) { return false; }
  }

  async function offMissing(urls) {
    const valid = await offBounded(Promise.all(urls.map(async u =>
      validRecordingPart(u, await caches.match(u, { cacheName: 'flow-audio-v1' })))), 5000);
    return urls.filter((_, i) => !valid[i]);
  }
  function offState(b, state) {
    const labels = {
      text: '✓ 正文已存',
      unknown: '✓ 正文已存，原文常速音频未确认',
      missing: '✓ 正文已存，原文常速音频未齐',
      offline: '✓ 正文已存，原文常速音频未齐，联网后重试',
      busy: '✓ 正文已存，原文常速音频下载中…',
      failed: '✓ 正文已存，原文常速音频下载失败',
      ready: '✓ 正文和音频已存（原文常速）',
    };
    const status = b.querySelector ? b.querySelector('.off-status') : b;
    const retry = b.querySelector && b.querySelector('.off-retry');
    if (status.textContent !== labels[state]) status.textContent = labels[state];
    if (!retry) return;
    const hide = ['text', 'unknown', 'ready'].includes(state);
    if (hide && document.activeElement === retry) status.focus();
    retry.hidden = hide;
    retry.setAttribute('aria-disabled', String(hide || state === 'offline' || state === 'busy'));
  }
  async function offAudioStatus(id, b, failedKey) {
    const owner = snapOwner(), copy = OFF.get(id);
    if (!copy) {
      if (b.isConnected) { b.outerHTML = offChip(id, false); bindOffChip(id); }
      return;
    }
    const urls = offAudioUrls(id, copy), sw = offController();
    const key = JSON.stringify([owner, urls[0]]);
    const check = b.offCheck = {};
    if (key !== b.offKey) {
      b.offFailed = false;
      if (urls.length) offState(b, 'unknown');
    }
    b.offKey = key;
    if (failedKey === key) b.offFailed = true;
    if (!urls.length) return offState(b, 'text');
    if (!sw) return offState(b, 'unknown');
    if (offDownloads.has(key)) return offState(b, 'busy');
    let missing;
    try { missing = await offMissing(urls); } catch (e) { /* unavailable storage */ }
    if (!b.isConnected || check !== b.offCheck || owner !== snapOwner()) return;
    if (sw !== offController() || urls[0] !== offAudioUrls(id, OFF.get(id))[0]) return offAudioStatus(id, b);
    if (!missing) return offState(b, 'unknown');
    if (!missing.length) { b.offFailed = false; return offState(b, 'ready'); }
    offState(b, navigator.onLine === false ? 'offline' : b.offFailed ? 'failed' : 'missing');
  }
  async function retryOffAudio(id, b) {
    const owner = snapOwner(), urls = offAudioUrls(id, OFF.get(id)), sw = offController();
    const key = JSON.stringify([owner, urls[0]]);
    if (!urls.length || !sw || key !== b.offKey || navigator.onLine === false) return offAudioStatus(id, b);
    if (offDownloads.has(key)) return;
    const abort = new AbortController();
    offDownloads.set(key, abort);
    b.offCheck = null;
    offState(b, 'busy');
    let attempted = false;
    try {
      // Recheck on activation: playback or an earlier prefetch may already have filled a gap.
      const missing = await offMissing(urls);
      // Changing steps replaces the header, even when the same article stays open.
      const current = b.isConnected ? b : document.getElementById('keepOff');
      if (abort.signal.aborted || !current || current.offKey !== key || owner !== snapOwner() || sw !== offController() ||
          navigator.onLine === false || urls[0] !== offAudioUrls(id, OFF.get(id))[0]) return;
      // Even older workers store full GETs before replying. Never infer readiness from the response.
      attempted = missing.length > 0;
      const options = { signal: abort.signal, headers: { 'X-Flow-Offline': 'retry' } };
      await offBounded(Promise.allSettled(missing.map(url => fetch(url, options))), 30000);
    } catch (e) { /* timeout or storage failure: recheck below */ }
    finally {
      const abortReasonOffline = abort.signal.aborted;
      abort.abort();
      offDownloads.delete(key);
      await refreshOffChip(attempted && !abortReasonOffline ? key : undefined);
    }
  }
  async function keepOffline(id, quiet) {
    const owner = snapOwner(), unchanged = OFF.watch(id);
    const conflict = () => {
      if (!quiet) toast(zhEn('本机记录已变化或不可用，请刷新后重试。', 'Local data changed or is unavailable. Reload and try again.'));
      return false;
    };
    if (!unchanged()) return conflict();
    try {
      const m = await dataGet(materialPath(id) + '&offline=1', quiet);
      if (owner !== snapOwner()) return false;
      if (!m || m.id !== id || !Array.isArray(m.sentences) || !Array.isArray(m.answers)) {
        if (!quiet) toast('材料不完整，请重新保存');
        return false;
      }
      if (!OFF.put(id, m, unchanged)) {
        if (!unchanged()) return conflict();
        if (!quiet) toast('保存失败，请检查本机存储空间和权限');
        return false;
      }
      const current = MAT[id];
      if (current && !current.answers && matchesReadingKey(current, m)) current.answers = m.answers;
      const urls = offAudioUrls(id, m);
      try {
        const sw = navigator.serviceWorker && navigator.serviceWorker.controller;
        if (urls.length && sw) sw.postMessage({ type: 'prefetch', urls, notifyOffline: true });
      } catch (e) { /* text remains available */ }
      if (!quiet) toast(urls.length ? '正文已存，音频以缓存状态为准' : '正文已存到本机');
      return true;
    } catch (e) { if (!quiet && owner === snapOwner()) toast(e.network ? '现在没网，存不了' : e.message); return false; }
  }
  function keepTodayOffline() {
    if (PRELOAD.frugal() || !S.home) return;
    const owner = snapOwner(), h = S.home, ids = [], read = h.path && h.path.steps && h.path.steps.find(s => s.key === 'read');
    if (read) ids.push(decodeURIComponent(read.href.split('/')[2] || ''));
    (h.today || []).forEach(m => ids.push(m.id));
    idle(() => owner === snapOwner() && [...new Set(ids)].filter(Boolean).slice(0, 3).forEach(id => { if (!OFF.has(id)) keepOffline(id, true); }));
  }
  // On a material's page: 存到手机, or that it is kept.
  function offChip(id, saved = OFF.has(id)) {
    // a phone with a down arrow in front, at the right of the kicker line (the full meaning is in the title and the toast)
    const icon = '<svg class="offi" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M12 7.5v7m-3-3 3 3 3-3"/></svg>';
    return saved ? '<span class="offk on" id="keepOff"><span id="offStatus" class="off-status" role="status" aria-atomic="true" tabindex="-1">✓ 正文已存</span><button class="off-retry link small" type="button" hidden aria-disabled="true" aria-describedby="offStatus" data-tap="study-retry-audio">重试下载音频</button></span>' : `<button class="link small offk" id="keepOff" type="button" data-tap="study-keep" title="存到本机，没网也能学">${icon}<span>存到本机</span></button>`;
  }
  function bindOffChip(id) {
    const b = document.getElementById('keepOff'), owner = snapOwner();
    if (!b) return;
    b.offId = id;
    b.refreshOffline = failedKey => {
      if (!b.isConnected || owner !== snapOwner()) return;
      if (b.tagName === 'BUTTON' && OFF.has(id)) { b.outerHTML = offChip(id); bindOffChip(id); }
      else if (b.tagName !== 'BUTTON') return offAudioStatus(id, b, failedKey);
    };
    if (b.tagName !== 'BUTTON') {
      const retry = b.querySelector('.off-retry');
      retry.onclick = () => {
        if (!b.isConnected || owner !== snapOwner() || retry.hidden || retry.getAttribute('aria-disabled') === 'true') return;
        return retryOffAudio(id, b);
      };
      b.refreshOffline();
      return;
    }
    b.onclick = async () => {
      if (!b.isConnected || owner !== snapOwner()) return;
      b.disabled = true; b.textContent = '正在存…';
      keepStorage();  // asked on the learner's own tap: a browser that asks the person (Firefox) asks now, not mid-lesson
      await keepOffline(id);
      if (!b.isConnected || owner !== snapOwner()) return;
      b.outerHTML = offChip(id); bindOffChip(id);
    };
  }
  // 存储别被回收 (B5 handoff 1215, 交接问题 3): without asking, a browser may reclaim this site's storage under pressure
  // (and Safari in a tab after days unused), taking the kept materials, their audio and the unsent outbox. Ask once to
  // keep it: on 「存到本机」, and when opened as the installed app (no prompt there in Chrome, Edge or Safari). A refusal
  // changes nothing: the page already rechecks what is kept (recheckOffChip) and says so when it is gone.
  function keepStorage() {
    try {
      const s = navigator.storage;
      if (s && s.persist && s.persisted) s.persisted().then(p => p || s.persist()).catch(() => {});
    } catch (e) { /* no Storage API */ }
  }
  try { if (matchMedia('(display-mode: standalone)').matches || navigator.standalone === true) keepStorage(); } catch (e) { /* old browser */ }
  function refreshOffChip(failedKey) {
    const b = document.getElementById('keepOff');
    if (b && b.refreshOffline) return b.refreshOffline(failedKey);
  }
  if (navigator.serviceWorker) {
    navigator.serviceWorker.addEventListener('message', e => {
      if (e.data && e.data.type === 'offline-prefetched') refreshOffChip();
      if (e.data && e.data.type === 'import-audio-owner' && e.source === offController() && e.ports && e.ports[0]) {
        // Require the active account and the shared snapshot to agree, including after a tab switch.
        const owner = snapOwner(), snap = snapGet();
        e.ports[0].postMessage(S.user && snap && snap.owner === owner ? owner : null);
      }
    });
    navigator.serviceWorker.addEventListener('controllerchange', () => refreshOffChip());
  }
  // The voice sheet changes S.voice synchronously but does not rebind the study header.
  addEventListener('click', e => {
    if (e.target.closest && e.target.closest('[data-voice]')) setTimeout(() => refreshOffChip(), 0);
  }, true);
  // Storage can be reclaimed while away. Recheck locally without starting a download.
  function recheckOffChip() {
    if (!document.hidden) return refreshOffChip();
  }
  addEventListener('storage', e => {
    // Recheck an existing claim without replacing a save button during an active request.
    if ((e.key === OFF.key || e.key === null) && document.getElementById('offStatus')) refreshOffChip();
  });
  addEventListener('pageshow', e => { if (e.persisted) recheckOffChip(); });
  addEventListener('focus', recheckOffChip);
  addEventListener('visibilitychange', recheckOffChip);
  // The reading alert already explains how to reconnect. In a short window
  // the general offline notice would cover its retry button.
  function shortReadingRetry() {
    if (innerHeight > 400) return null;
    const button = document.querySelector('.chk-res [data-save-retry]');
    return button && button.getClientRects().length ? button : null;
  }
  function dismissOfflineNotice() {
    if (toast.source !== 'network-offline') return;
    toastEl.hidden = true;  // skip the fade over the button
    toastEl.classList.remove('show');
    toast.source = '';
  }
  // A short lesson can have two sticky rows above a fixed player. Prefer
  // the free strip above the player/nav, then the title above the tabs.
  function fitStudyNotice() {
    toastEl.removeAttribute('data-study-fit');
    toastEl.style.removeProperty('--notice-y');
    toastEl.style.removeProperty('--notice-x');
    toastEl.style.removeProperty('--notice-w');
    if (innerHeight > 400 || toastEl.hidden || !toastEl.classList.contains('show') ||
        !document.querySelector('.study-head:is([data-at=listen],[data-at=read])')) return;
    const rect = el => el.getBoundingClientRect();
    const controls = [...document.querySelectorAll('.steps button,.mp-toolbar button,#readAlong,#toFollow')]
      .map(rect).filter(r => r.width && r.bottom > 0 && r.top < innerHeight);
    // The entrance animation starts 20px lower. Test the resting position.
    const box = rect(toastEl), top = toastEl.offsetTop;
    if (!controls.some(r => r.left < box.right && r.right > box.left &&
        r.top < top + box.height + .5 && r.bottom > top - .5)) return;
    const floor = Math.min(innerHeight, ...[...document.querySelectorAll('.tabs,.mini-player')]
      .map(rect).filter(r => r.width && r.top > 0).map(r => r.top));
    toastEl.dataset.studyFit = '';
    const gap = rows => {
      let end = floor;
      const height = rect(toastEl).height;
      for (const r of rows.sort((a, b) => b.bottom - a.bottom)) {
        if (r.bottom <= end - height) break;
        end = Math.min(end, r.top);
      }
      return end - height;
    };
    const header = [...document.querySelectorAll('#keepOff,#originMore')].map(rect).filter(r => r.width);
    let y = gap(controls.concat(header));
    if (y < 0 && toast.source === 'network-offline') {
      const brief = zhEn('当前离线', 'Offline');
      if (toastEl.textContent !== brief) {
        toastEl.textContent = brief;
        return; // the observer measures the shorter line before paint
      }
    }
    if (y < 0) {
      y = gap(controls);
      // With the player expanded, only the title side of the header may
      // be free. Keep the full message if it wraps above the study tabs.
      const compact = rect(toastEl);
      if (y >= 0 && header.some(r => r.top < y + compact.height && r.bottom > y &&
          r.left < compact.right && r.right > compact.left)) {
        const left = rect(document.querySelector('.study-head')).left;
        const right = Math.min(...header.map(r => r.left)) - 6;
        if (right > left) {
          toastEl.style.setProperty('--notice-w', (right - left) + 'px');
          const next = gap(controls);
          if (next >= 0 && toastEl.scrollWidth <= toastEl.clientWidth) {
            toastEl.style.setProperty('--notice-x', (left + right) / 2 + 'px');
            y = next;
          } else toastEl.style.removeProperty('--notice-w');
        }
      }
    }
    toastEl.style.setProperty('--notice-y', Math.max(0, y) + 'px');
  }
  // Flush confirmations use the same live region. Observe content, not
  // style, and leave unrelated messages and the original timer intact.
  if (typeof toastEl !== 'undefined' && toastEl) {
    new MutationObserver(fitStudyNotice).observe(toastEl, { childList:true });
    addEventListener('scroll', () => {
      if (innerHeight <= 400 && toastEl.classList.contains('show')) fitStudyNotice();
    }, { passive:true });
    addEventListener('resize', fitStudyNotice);
  }
  addEventListener('resize', () => {
    const button = shortReadingRetry();
    if (!button) return;
    dismissOfflineNotice();
    // Rotation can move the focused action offscreen when feedback stops sticking.
    if (button === document.activeElement) button.parentElement.scrollIntoView({ block: 'center' });
  });
  addEventListener('offline', () => {
    for (const job of offDownloads.values()) job.abort();
    refreshOffChip();
    if (shortReadingRetry()) return;
    const n = OFF.count();
    toast(n ? `现在没网：已存到本机的 ${n} 篇还能学` : '现在没网：复习单词还能做，联网后自动同步', 'network-offline');
  });
  addEventListener('online', () => { refreshOffChip(); OUTBOX.flush(); });
