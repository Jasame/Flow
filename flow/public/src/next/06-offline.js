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
    put(id, m) {
      const s = this.all(); s.mats[id] = { at: Date.now(), m };
      Object.keys(s.mats).sort((a, b) => s.mats[b].at - s.mats[a].at).slice(this.max).forEach(k => delete s.mats[k]);
      // save() ignores quota/private-mode errors. Verify this exact write, not just a previous copy.
      try {
        const raw = JSON.stringify(s);
        localStorage.setItem(this.key, raw);
        return !!s.mats[id] && localStorage.getItem(this.key) === raw;
      } catch (e) { return false; }
    },
    clear() { save(this.key, null); },
  };
  function offAudioUrls(id, m) {
    const vs = (m && m.audio && m.audio.voices) || [];
    if (!vs.length) return [];
    const base = `/audio/${vs.includes(S.voice) ? S.voice : vs[0]}/${encodeURIComponent(id)}`;
    return ['json', 'mp4'].map(ext => `${base}.${ext}?v=${m.audio.version}`);
  }
  async function offAudioStatus(id, b) {
    const owner = snapOwner(), urls = offAudioUrls(id, OFF.get(id));
    b.textContent = urls.length ? '✓ 正文已存，音频未确认' : '✓ 正文已存';
    b.title = '正文已存到本机';
    if (!urls.length || !navigator.serviceWorker || !navigator.serviceWorker.controller) return;
    try {
      // The worker evicts old recordings independently of the texts. Check both files on every visit.
      const hits = await Promise.all(urls.map(u => caches.match(u, { cacheName: 'flow-audio-v1' })));
      if (!b.isConnected || owner !== snapOwner() || urls[0] !== offAudioUrls(id, OFF.get(id))[0]) return;
      const ready = hits.every(r => r && r.status === 200);
      b.textContent = ready ? '✓ 正文和音频已存' : '✓ 正文已存，音频未齐';
      b.title = ready ? '正文和当前朗读都能离线使用' : '当前朗读尚未缓存完整';
    } catch (e) { /* Cache Storage unavailable: confirm only the text */ }
  }
  async function keepOffline(id, quiet) {
    const owner = snapOwner();
    try {
      const m = await dataGet(materialPath(id) + '&offline=1', quiet);
      if (owner !== snapOwner()) return false;
      if (!m || m.id !== id || !Array.isArray(m.sentences) || !Array.isArray(m.answers)) {
        if (!quiet) toast('材料不完整，请重新保存');
        return false;
      }
      if (!OFF.put(id, m)) {
        if (!quiet) toast('保存失败，请检查本机存储空间和权限');
        return false;
      }
      if (MAT[id] && !MAT[id].answers) MAT[id].answers = m.answers;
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
  function offChip(id) {
    // a phone with a down arrow in front, at the right of the kicker line (the full meaning is in the title and the toast)
    const icon = '<svg class="offi" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M12 7.5v7m-3-3 3 3 3-3"/></svg>';
    return OFF.has(id) ? '<span class="offk on" id="keepOff" title="正文已存到本机">✓ 正文已存</span>' : `<button class="link small offk" id="keepOff" type="button" data-tap="study-keep" title="存到本机，没网也能学">${icon}<span>存到本机</span></button>`;
  }
  function bindOffChip(id) {
    const b = document.getElementById('keepOff'), owner = snapOwner();
    if (!b) return;
    b.refreshOffline = () => {
      if (!b.isConnected || owner !== snapOwner()) return;
      if (b.tagName === 'BUTTON' && OFF.has(id)) { b.outerHTML = offChip(id); bindOffChip(id); }
      else if (b.tagName !== 'BUTTON') offAudioStatus(id, b);
    };
    if (b.tagName !== 'BUTTON') { b.refreshOffline(); return; }
    b.onclick = async () => {
      b.disabled = true; b.textContent = '正在存…';
      await keepOffline(id);
      if (!b.isConnected || owner !== snapOwner()) return;
      b.outerHTML = offChip(id); bindOffChip(id);
    };
  }
  if (navigator.serviceWorker) navigator.serviceWorker.addEventListener('message', e => {
    if (!e.data || e.data.type !== 'offline-prefetched') return;
    const b = document.getElementById('keepOff');
    if (b && b.refreshOffline) b.refreshOffline();
  });
  // Losing and finding the connection: said once each way; what waited is sent.
  addEventListener('offline', () => { const n = OFF.count(); toast(n ? `现在没网：已存到本机的 ${n} 篇还能学` : '现在没网：复习单词还能做，联网后自动同步'); });
  addEventListener('online', () => { OUTBOX.flush(); });  // it says how much was synced
