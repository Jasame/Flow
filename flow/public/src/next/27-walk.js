  /* ---------- 随身听: the lesson player (#/walk, 按场景学 第一期: the 内测版 only; B9's design, shared notes scenes/) ----------
     One lesson is one audio file with its chapters (GET /api/next/listen-session, listen_mix). The whole file is fetched
     on 「开始」, kept on the phone for as long as the server says (`expires`, 3 days; its own cache: sw.js leaves
     /audio/listen/ alone), and played by one <audio>, so it goes on with the screen locked. The lock screen shows what is
     being said; its 上一首 / 下一首 move by chapter. Where the learner stopped is kept (resumed 2 s earlier). The
     stretches played are reported as 听过 (never as 背过). */
  const WALK_CACHE = 'flow-lesson-v1', WALK_KEY = 'flow-walk', WALK_BACK = 2;
  // Signing out, another account: the lesson (it lists the learner's words) goes from this phone (05-data.js snapClear)
  function walkForget() {
    try { localStorage.removeItem(WALK_KEY); } catch (e) { /* private mode */ }
    if (window.caches) caches.delete(WALK_CACHE).catch(() => {});
    if (typeof WALK !== 'undefined') { WALK.gen++; WALK.unprime(); WALK.drop(); }
  }
  const walkClock = s => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.floor(Math.max(0, s) % 60)).padStart(2, '0')}`;
  const walkDay = () => new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);  // China's day, as the server counts it
  // [[start, end], …] merged: what was played, however often
  function walkMerge(spans) {
    const out = [];
    spans.slice().sort((x, y) => x[0] - y[0]).forEach(([a, b]) => {
      const last = out[out.length - 1];
      if (last && a <= last[1] + 0.05) last[1] = Math.max(last[1], b); else out.push([a, b]);
    });
    return out;
  }
  // half a second of silence, made here (a data: address is not allowed by the page's media rules)
  function walkSilence() {
    const n = 4000, b = new DataView(new ArrayBuffer(44 + n * 2)), word = (at, t) => { for (let k = 0; k < t.length; k++) b.setUint8(at + k, t.charCodeAt(k)); };
    word(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); word(8, 'WAVEfmt '); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
    b.setUint32(24, 8000, true); b.setUint32(28, 16000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); word(36, 'data'); b.setUint32(40, n * 2, true);
    return new Blob([b.buffer], { type: 'audio/wav' });
  }
  const WALK = {
    s: null,        // what is kept: { user, day, data, t, spans, done, saved (the file is on the phone) }
    audio: null, url: '', span: null, shown: '', saveAt: 0, sentAt: 0, sent: '',
    app: null,      // in 语流's apps the app plays it: { key, started, playing, t }
    primed: null,   // the player started by a tap, waiting for its file: { audio, url }
    pending: null,  // where to go on from, until the file's length is known; a tap on a chapter or the bar comes first
    gen: 0,         // bumped when the player is left or forgotten: a file still on its way then opens nothing
    texts: {},      // sentences of the learner's own imported texts in this lesson, by pack: in memory only
    mine() { return (S.user && S.user.username) || ''; },
    // Retire only this tab's player. Shared storage may already belong to the new account.
    invalidate() { this.gen++; this.unprime(); this.drop(); },
    valid() {
      const snap = snapGet();
      return !snapInvalidated() && (!snap || !snap.owner || snap.owner === snapOwner());
    },
    // the lesson kept on this phone: this account's, not past its date
    stored() {
      const s = this.s || load(WALK_KEY);
      return s && s.data && s.user === this.mine() && s.data.expires * 1000 > Date.now() ? s : null;
    },
    keep() { if (this.s && this.s.user === this.mine() && this.valid()) save(WALK_KEY, this.s); },
    // An iPhone plays only what a tap started, and the file is asked for first: so the tap itself starts the player,
    // on silence, and the lesson is put into that same player when it is here
    // in an app the lesson is played and pinned by the app (docs/native-bridge.md, §3 lesson), as one text is
    shell() { return window.FlowApp && FlowApp.has && FlowApp.has('lesson') && FlowApp.audio ? FlowApp.audio : null; },
    prime() {
      this.unprime();
      if (this.shell()) return;
      const audio = new Audio(), url = URL.createObjectURL(walkSilence());
      audio.loop = true; audio.src = url;
      const p = audio.play(); if (p && p.catch) p.catch(() => {});
      this.primed = { audio, url };
    },
    unprime() { const p = this.primed; if (!p) return; this.primed = null; p.audio.pause(); URL.revokeObjectURL(p.url); },
    // the kept lesson goes from the phone: past its date, or its file cannot be had or played
    discard() {
      try { localStorage.removeItem(WALK_KEY); } catch (e) { /* private mode */ }
      if (window.caches) caches.delete(WALK_CACHE).catch(() => {});
    },
    sweep() { const s = load(WALK_KEY); if (s && !(s.data && s.data.expires * 1000 > Date.now())) this.discard(); },
    drop() {
      if (this.app) { const sh = this.shell(); if (sh && this.app.started) { try { sh.stop(); } catch (e) { /* the app has gone */ } } this.app = null; }
      if (this.audio) { this.audio.pause(); this.audio.removeAttribute('src'); this.audio.load(); }
      if (this.url) URL.revokeObjectURL(this.url);
      this.audio = null; this.url = ''; this.s = null; this.span = null; this.shown = ''; this.sent = ''; this.texts = {}; this.pending = null;
      if (MS.owner === 'walk' && navigator.mediaSession) { try { navigator.mediaSession.setActionHandler('seekto', null); } catch (e) { /* not supported */ } }
      MS.release('walk');
    },
    // Leaving the page: it stops there (as every sound of a page does), the place kept
    // (in an app it goes on, the screen locked or not: the lesson is the app's, and what is heard is still counted here)
    leave() { this.gen++; this.unprime(); if (this.app) { this.mark(); this.report(); return; } if (!this.audio) return; this.pause(); this.mark(); this.report(); this.drop(); },
    // The file: from the phone when it is there, else fetched whole. {blob, cache, kept}
    async file(data, wanted) {
      let cache = null;
      try { cache = window.caches ? await caches.open(WALK_CACHE) : null; } catch (e) { cache = null; }
      const hit = cache ? await cache.match(data.audio) : null;
      if (!wanted()) return null;
      if (hit) return { blob: await hit.blob(), cache, kept: true };
      const offline = () => { const e = new Error('网络连接失败，请检查网络'); e.network = true; return e; };
      let r, blob;
      // no-store: the browser's own cache would keep the learner's lesson a week, and past signing out
      try { r = await fetch(data.audio, { credentials: 'same-origin', cache: 'no-store' }); } catch (x) { throw offline(); }
      if (!r.ok || r.status !== 200) { const e = new Error('这节音频没下载下来，请再试一次'); e.status = r.status; throw e; }
      try { blob = await r.blob(); } catch (x) { throw offline(); }
      return { blob, cache, kept: false };
    },
    // the one lesson kept on the phone; false: no room, played from memory this time
    async store(f, data, wanted) {
      if (f.kept || !f.cache) return f.kept;
      try {
        for (const k of await f.cache.keys()) {
          if (!wanted()) return false;
          await f.cache.delete(k);
        }
        if (!wanted()) return false;
        await f.cache.put(data.audio, new Response(f.blob, { headers: { 'Content-Type': f.blob.type || 'audio/mp4' } }));
        return true;
      } catch (e) { return false; }
    },
    // false: the page was left, the account changed or another lesson was asked for while the file was on its way, and
    // nothing of this one is kept or played
    async open(state, here) {
      const gen = ++this.gen;
      const wanted = () => gen === this.gen && state.user === this.mine() && parts()[0] === 'walk' && (!here || here()) && this.valid();
      if (!wanted()) return false;
      if (this.shell()) {
        this.drop();
        this.s = state; state.saved = true;  // the app pins the file on its own before it plays
        this.roll();
        this.app = { key: 'walk:' + state.data.lesson, started: false, playing: false, t: state.done ? 0 : Math.max(0, (state.t || 0) - WALK_BACK) };
        this.keep(); this.ownTexts();
        return true;
      }
      const f = await this.file(state.data, wanted);
      if (!f || !wanted()) return false;
      const saved = await this.store(f, state.data, wanted);
      if (!wanted()) return false;
      this.drop();
      this.s = state; state.saved = saved;
      this.roll();
      this.url = URL.createObjectURL(f.blob);
      let a = null;
      if (this.primed) { a = this.primed.audio; a.pause(); a.loop = false; URL.revokeObjectURL(this.primed.url); this.primed = null; } else a = new Audio();
      this.audio = a;
      a.preload = 'auto'; a.src = this.url;
      this.pending = state.done ? null : Math.max(0, (state.t || 0) - WALK_BACK) || null;
      const on = (name, fn, opt) => a.addEventListener(name, () => { if (this.audio === a) fn(); }, opt);  // a player put away says nothing more
      on('loadedmetadata', () => { if (this.pending != null) a.currentTime = this.pending; this.pending = null; this.draw(true); }, { once: true });
      on('error', () => { this.discard(); toast('这节音频放不了，点「换一节」重新拿一节'); });
      on('play', () => { this.claim(); this.draw(true); });
      on('pause', () => { this.cut(); this.mark(); this.report(); MS.state('paused'); this.draw(true); });
      on('seeking', () => this.cut());
      on('timeupdate', () => this.tick());
      on('ended', () => { this.cut(); this.s.done = true; this.s.t = 0; this.keep(); this.report(); MS.release('walk'); this.shown = ''; walkEndPage(); });
      this.keep(); this.ownTexts();
      return true;
    },
    // 听过 is counted by the day: what an earlier day played is reported with that day's time, then counted afresh
    roll() {
      const s = this.s;
      if (s.heardDay === walkDay()) return;
      if (s.heardDay) this.report();
      s.heardDay = walkDay(); s.spans = []; s.heardAt = 0; this.span = null; this.sent = '';
    },
    // 「你导入的文章」 (kind own): the lesson carries no text of it, only which sentence; the sentences come from the text
    // itself. Without them (no network) the page says 「第 N 句」
    ownTexts() {
      const state = this.s;
      const packs = (state.data.chapters || []).flatMap(c => c.items || []).filter(i => i.own && i.pack).map(i => i.pack);
      packs.filter((p, k) => packs.indexOf(p) === k).forEach(pack => {
        api('/api/next/material?id=' + encodeURIComponent(pack)).then(m => {
          if (this.s === state && this.valid() && m && m.sentences) { this.texts[pack] = m.sentences; this.draw(true); }
        }).catch(() => {});
      });
    },
    // The app's news of this lesson (a page that loaded again while it plays gets the last one at once)
    news(d) {
      const a = this.app; if (!a || !d || d.key !== a.key || !this.s) return;
      if (typeof d.t === 'number') a.t = d.t;
      if (d.state === 'playing' || d.state === 'waiting') { a.started = true; a.playing = true; this.roll(); }
      else if (d.state === 'paused') { a.started = true; a.playing = false; }
      else if (d.state === 'idle') {
        a.started = false; a.playing = false;
        if (d.why === 'ended') { this.s.done = true; this.s.t = 0; a.t = 0; this.keep(); }
      }
      if (d.why === 'error') toast('这节音频放不了，点「换一节」重新拿一节');
      if (d.state !== 'playing' && d.state !== 'waiting') { this.cut(); this.mark(); this.report(); }
      this.draw(true);
      if (d.state === 'idle' && d.why === 'ended') walkEndPage();
    },
    ticked(d) { const a = this.app; if (!a || !d || d.key !== a.key || typeof d.t !== 'number') return; a.t = d.t; this.tick(); },
    time() { if (this.app) return this.app.t; return this.pending != null ? this.pending : this.audio ? this.audio.currentTime || 0 : 0; },
    length() { return (this.s && this.s.data.duration) || 0; },
    playing() { return this.app ? this.app.playing : !!this.audio && !this.audio.paused; },
    play() {
      if (!this.valid()) { this.invalidate(); return; }
      if (this.app) {
        const a = this.app, sh = this.shell(), d = this.s.data;
        if (!sh) return;
        a.playing = true; this.draw(true);
        if (a.started) { sh.resume(); return; }
        a.started = true;
        // the chapters as the page moves by them (the spoken opening belongs to the first), the file pinned until it expires
        const chapters = this.chapters().map(c => ({ kind: c.kind, title: c.title, start: c.start, end: c.end }));
        Promise.resolve(sh.play({ key: a.key, title: zhEn('今天的随身听', "Today's listening"), src: new URL(d.audio, location.origin).href, chapters, pin: { until: d.expires }, at: a.t, csrf: S.csrf || '' }))
          .then(r => { if (r && r.ok === false) { a.started = false; a.playing = false; this.draw(true); toast(r.why === 'offline' ? '网络连接失败，请检查网络' : '这节音频放不了，请再试一次'); } },
            () => { a.started = false; a.playing = false; this.draw(true); });
        return;
      }
      if (!this.audio) return; const p = this.audio.play(); if (p && p.catch) p.catch(() => toast('点一下播放按钮开始')); },
    pause() { if (!this.playing()) return; if (this.app) { this.app.playing = false; this.shell().pause(); this.draw(true); } else this.audio.pause(); },
    toggle() { if (this.playing()) this.pause(); else this.play(); },
    seek(t) {
      if (this.app) {
        this.cut(); this.app.t = Math.max(0, Math.min(t, Math.max(0, this.length() - 0.2)));
        if (this.app.started) { const sh = this.shell(); if (sh.seekTo) Promise.resolve(sh.seekTo(this.app.t)).catch(() => {}); }  // a shell without seekTo yet: the bar only moves on the page
        this.mark(); this.draw(true); return;
      }
      if (!this.audio) return;
      this.cut();
      this.pending = null;
      this.audio.currentTime = Math.max(0, Math.min(t, Math.max(0, this.length() - 0.2)));
      this.mark(); this.draw(true);
    },
    // chapters as the learner moves by them: the spoken opening belongs to the first one
    chapters() {
      const list = (this.s.data.chapters || []).filter(c => c.kind !== 'intro');
      return list.map((c, k) => ({ title: c.title || '这一段', start: k ? c.start : 0, end: c.end, kind: c.kind, items: c.items || [] }));
    },
    at(t) { const l = this.chapters(); let k = 0; l.forEach((c, i) => { if (t >= c.start - 0.05) k = i; }); return { list: l, k }; },
    step(dir) {
      const { list, k } = this.at(this.time());
      if (dir < 0) this.seek(this.time() - list[k].start > 3 || !k ? list[k].start : list[k - 1].start);
      else if (k + 1 < list.length) this.seek(list[k + 1].start);
    },
    // What is being said now: { head, big, small, en (big is English) }
    now() {
      const t = this.time(), raw = this.s.data.chapters || [];
      const ch = raw.reduce((x, c) => (t >= c.start - 0.05 ? c : x), raw[0] || null);
      if (!ch) return { head: '', big: '', small: '' };
      if (ch.kind === 'intro') return { head: ch.title || '开始', big: '马上开始', small: '' };
      const items = ch.items || [];
      const it = items.reduce((x, i) => (t >= i.start - 0.05 ? i : x), null);
      if (it && it.gap && t < it.end) return { head: ch.title || '', big: ch.kind === 'recite' ? '先自己背一遍' : '停一下，自己说一说', small: '' };
      const said = items.reduce((x, i) => (!i.gap && t >= i.start - 0.05 ? i : x), null) || items.find(i => !i.gap);
      if (!said) return { head: ch.title || '', big: ch.title || '', small: '' };
      if (!said.card && !said.own && !said.text && !said.word) return { head: ch.title || '', big: said.speaker || ch.title || '对话', small: '' };  // 对话、播客: who speaks
      if (said.card) {
        const words = items.filter(i => i.card).map(i => i.card).filter((c, k, l) => l.indexOf(c) === k);
        return { head: `${ch.title || '单词'} · 第 ${words.indexOf(said.card) + 1} 个，共 ${words.length} 个`, big: said.word || said.text || '', small: said.zh || '', ai: !!(said.zh && said.zh_ai), en: true };
      }
      const lines = items.filter(i => !i.gap);
      const head = `${ch.title || ''} · 第 ${lines.indexOf(said) + 1} 句，共 ${lines.length} 句`;
      const text = said.own ? (this.texts[said.pack] || [])[said.i] : said.text || said.word;
      if (!text && said.own) return { head, big: `第 ${said.i + 1} 句`, small: '' };
      return { head, big: text || '', small: '', en: true, line: true };
    },
    claim() {
      const n = this.now();
      MS.claim('walk', n.big || zhEn('今天的随身听', "Today's listening"), {
        play: () => this.play(), pause: () => this.pause(), stop: () => this.pause(),
        previoustrack: () => this.step(-1), nexttrack: () => this.step(1),
      });
      try { if (navigator.mediaSession) navigator.mediaSession.setActionHandler('seekto', d => { if (d && typeof d.seekTime === 'number') this.seek(d.seekTime); }); } catch (e) { /* not supported */ }
      this.shown = ''; this.lock(n); this.place();
    },
    place() {
      const ms = navigator.mediaSession;
      if (!ms || !ms.setPositionState || MS.owner !== 'walk' || !this.length()) return;
      try { ms.setPositionState({ duration: this.length(), position: Math.max(0, Math.min(this.time(), this.length())), playbackRate: 1 }); } catch (e) { /* not supported */ }
    },
    lock(n) {
      const ms = navigator.mediaSession;
      if (!ms || MS.owner !== 'walk' || !window.MediaMetadata || this.shown === n.big) return;
      this.shown = n.big;
      try { ms.metadata = new MediaMetadata({ title: zhEn(n.big), artist: zhEn('语流 · 今天的随身听', "Flow · Today's listening") }); } catch (e) { /* ignore */ }
    },
    cut() { this.span = null; },
    tick() {
      if ((!this.audio && !this.app) || !this.s) return;
      if (this.s.user !== this.mine()) { this.drop(); return; }  // signed out, or another account: it stops
      const t = this.time();
      if (this.playing()) {
        this.roll();
        // timeupdate comes every quarter second, less often with the screen locked; a longer jump is a seek
        if (this.span && t >= this.span[1] && t - this.span[1] < 5) this.span[1] = t;
        else { this.span = [t, t]; this.s.spans.push(this.span); }
        this.s.done = false; this.s.heardAt = Math.round(Date.now() / 1000);
        const now = Date.now();
        if (now - this.saveAt > 4000) this.mark();
        if (now - this.sentAt > 60000) this.report();
      }
      this.draw(false);
    },
    mark() {
      if (!this.s || !(this.audio || this.app)) return;
      this.saveAt = Date.now();
      if (!this.s.done && (this.app || this.audio.readyState)) this.s.t = this.time();
      this.keep();
    },
    // 听过: the stretches played since the day's first, cumulative (the server works out what was heard and keeps the larger number), so a report sent twice counts once. It waits in the outbox
    // until the server has it: closing the app, no network or a server restarting loses nothing
    report() {
      if (!this.s || !S.user || this.s.user !== this.mine() || !this.valid()) return;
      this.sentAt = Date.now();
      this.s.spans = walkMerge(this.s.spans); this.span = null;
      const lesson = this.s.data.lesson, path = '/api/next/listen/heard';
      const played = this.s.spans.map(([a, b]) => [Math.round(a * 10) / 10, Math.round(b * 10) / 10]).filter(([a, b]) => b > a).slice(-500);
      const at = this.s.heardAt || Math.round(Date.now() / 1000), day = x => new Date(x * 1000 + 8 * 3600e3).toISOString().slice(0, 10);
      const mark = lesson + day(at) + JSON.stringify(played);
      if (!played.length || mark === this.sent) return;
      this.sent = mark;
      const body = { lesson, at, played }, entry = { path, body };
      const rest = OUTBOX.list().filter(x => !(x.path === path && x.body.lesson === lesson && day(x.body.at) === day(at)));
      OUTBOX.write(snapOwner(), rest.concat(entry));
      if (!navigator.onLine) return;
      api(path, body).then(() => OUTBOX.unpush(entry)).catch(e => {
        if ([400, 404, 410, 413, 422].includes(e.status)) OUTBOX.unpush(entry);  // refused for good
        else if (this.sent === mark) this.sent = '';
      });
    },
    draw(all) {
      if (!this.s || parts()[0] !== 'walk') return;
      const box = view.querySelector('#walkPlayer');
      if (!box) return;
      const t = this.time(), n = this.now(), { k } = this.at(t);
      const seek = box.querySelector('#wkSeek');
      if (seek && !seek.dataset.held) { seek.value = String(Math.round(t)); seek.style.setProperty('--at', `${Math.min(100, t / (this.length() || 1) * 100)}%`); seek.setAttribute('aria-valuetext', walkClock(t)); }
      const put = (id, text) => { const el = box.querySelector(id); if (el && el.dataset.said !== text) { el.dataset.said = text; el.textContent = zhEn(text); } };
      put('#wkAt', walkClock(t));
      put('#wkHead', n.head);
      const small = box.querySelector('#wkSmall');  // a word's Chinese meaning: never looked up in the English table
      if (small && small.dataset.said !== n.small) { small.dataset.said = n.small; small.textContent = n.small; }
      const ai = box.querySelector('#wkAi'); if (ai) ai.hidden = !n.ai;  // a meaning AI wrote (a text's gloss, 查词's AI)
      const big = box.querySelector('#wkBig');
      if (big && big.dataset.said !== n.big) {
        big.dataset.said = n.big; big.textContent = n.en ? n.big : zhEn(n.big);
        big.classList.toggle('line', !!n.line);
        if (n.en) big.setAttribute('lang', 'en'); else big.removeAttribute('lang');
      }
      this.lock(n);
      if (all) this.place();
      if (all || box.dataset.k !== String(k)) {
        box.dataset.k = String(k);
        view.querySelectorAll('[data-ch]').forEach(b => { const on = Number(b.dataset.ch) === k; b.classList.toggle('on', on); if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
      }
      walkWideDraw(!!all);
      const go = box.querySelector('#wkPlay');
      if (go && go.dataset.on !== String(this.playing())) {
        go.dataset.on = String(this.playing());
        go.innerHTML = this.playing() ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5h3v14H8zM13 5h3v14h-3z"/></svg>' : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>';
        go.setAttribute('aria-label', zhEn(this.playing() ? '暂停' : '播放'));
      }
    },
  };
  // Native lessons keep playing after navigating away from the lesson page.
  function checkBackgroundLesson() {
    if (WALK.app && !WALK.valid()) WALK.invalidate();
  }
  window.addEventListener('storage', e => {
    if (e.key === SNAP || e.key === SNAP_EPOCH || e.key === null) checkBackgroundLesson();
  });
  window.addEventListener('pageshow', checkBackgroundLesson);
  document.addEventListener('visibilitychange', checkBackgroundLesson);
  window.addEventListener('pagehide', () => { WALK.mark(); WALK.report(); });
  if (window.FlowApp && FlowApp.has && FlowApp.has('lesson') && FlowApp.on) { FlowApp.on('audio', d => WALK.news(d)); FlowApp.on('audio-tick', d => WALK.ticked(d)); }
  WALK.sweep();  // a lesson past its date does not stay on the phone

  const walkTop = '<p class="wk-back"><a class="link" href="#/">← 今日</a></p><h1 class="h1">今天的随身听</h1>';
  // 平板横放 (B8, 2026-12-09, the user's tablet design): the player's page in two columns, the chapters a list on the left and
  // the player on the right (99-zz-tablet.css body.wide-walk); the other pages of 随身听 stay one column. route() takes it
  // off again (clearWide).
  function walkWide(on) { document.body.classList.toggle('wide-walk', on); }
  // No empty space there (the user 12-09: 「尽量不要留空，要看着舒服协调」): the player's card reaches the bottom and holds what goes
  // with what is said — a word's picture and one example (its card, asked once a lesson), the line before and after in a text —
  // and 「接下来」, the next few words or lines: in the left column sideways, under the player upright (the tablet design's
  // portrait). A phone does not ask or draw any of it. TOP_TABS and RAIL (02-shell.js) are the CSS's queries.
  const walkRich = () => RAIL.matches || TOP_TABS.matches;
  const WALK_CARDS = new Map();  // card id → the card, null while asked, false when there is none (offline, gone)
  const walkLine = i => i.card ? (i.word || i.text || '') : i.own ? ((WALK.texts || {})[i.pack] || [])[i.i] || '' : i.text || i.word || '';
  function walkSaid(t) {  // every word or line of the lesson in order, and the one being said at t (-1 before the first)
    const all = [];
    (WALK.s.data.chapters || []).filter(c => c.kind !== 'intro').forEach(c => (c.items || []).forEach(i => { if (!i.gap && (i.card || i.text || i.own || i.word)) all.push({ c, i }); }));
    let at = -1; all.forEach((x, n) => { if (t >= x.i.start - 0.05) at = n; });
    return { all, at };
  }
  function walkWideDraw(force) {
    const ex = view.querySelector('#wkExtra'), nx = view.querySelector('#wkUpNext');  // (#wkNext is the card's 下一章节 key)
    if (!ex || !nx || !walkRich() || !WALK.s) return;
    const { all, at } = walkSaid(WALK.time()), cur = all[at], key = String(at);
    const card = cur && cur.i.card ? WALK_CARDS.get(cur.i.card) : undefined;
    if (!force && ex.dataset.at === key && ex.dataset.got === String(!!card)) return;
    ex.dataset.at = key; ex.dataset.got = String(!!card);
    const next = all.slice(at + 1).filter(x => walkLine(x.i)).slice(0, RAIL.matches ? 6 : 4);
    nx.innerHTML = `<b class="small">接下来要听</b>${next.length ? `<ol>${next.map(x => x.i.card
      ? `<li><b lang="en">${esc(walkLine(x.i))}</b><span class="tiny muted" data-zh>${esc(x.i.zh || '')}</span></li>`
      : `<li><span class="wk-nl" lang="en">${esc(walkLine(x.i))}</span><span class="tiny muted">${esc(x.c.title || '')}</span></li>`).join('')}</ol>` : '<p class="small muted">这一节就快听完了。</p>'}`;
    // sideways the list has the left column's height (99-zz-tablet.css contain:size): as many as fit, none cut in half
    const ol = nx.querySelector('ol');
    if (RAIL.matches) while (ol && ol.children.length > 1 && nx.scrollHeight > nx.clientHeight + 1) ol.lastElementChild.remove();
    if (!cur) { ex.innerHTML = ''; return; }
    if (cur.i.card) {
      if (card === undefined) {
        WALK_CARDS.set(cur.i.card, null);
        api('/api/next/vocab/card?id=' + cur.i.card).then(d => { WALK_CARDS.set(cur.i.card, (d && d.card) || false); walkWideDraw(true); }, () => WALK_CARDS.set(cur.i.card, false));
      }
      const c = card || {}, p = picOf(c) && picOn() ? c.image : null;
      const e = c.context ? { text: c.context, form: c.text } : (c.examples || [])[0];
      ex.innerHTML = (p ? `<img class="wk-pic" src="${picSrc(p, '512')}" width="512" height="512" alt="" decoding="async">` : '')
        + (e && e.text ? `<p class="wk-ex" lang="en">${gapped(e.text, e.form || c.text || cur.i.word || '', true)}</p>${e.zh ? `<p class="tiny muted" data-zh>${esc(e.zh)}</p>` : ''}` : '');
      return;
    }
    // a line of a text: the lines heard just before it (what comes next is in 「接下来」)
    const lines = all.filter(x => x.c === cur.c), k = lines.indexOf(cur);
    const back = lines.slice(Math.max(0, k - (RAIL.matches ? (innerHeight > 900 ? 3 : 2) : 1)), k).filter(x => walkLine(x.i));
    ex.innerHTML = back.length ? `<div class="wk-ctx"><span class="tiny muted">刚才听的</span>${back.map(x => `<p lang="en">${esc(walkLine(x.i))}</p>`).join('')}</div>` : '';
  }
  // turned sideways or upright while it plays: drawn again for that shape
  [RAIL, TOP_TABS].forEach(q => { const f = () => { if (parts()[0] === 'walk') WALK.draw(true); }; if (q.addEventListener) q.addEventListener('change', f); else if (q.addListener) q.addListener(f); });
  // The page: the lesson kept on this phone goes on where it stopped; else 10 or 20 minutes and 「开始」
  async function walkView(sub) {
    if (!phase1On()) { location.replace('#/'); return; }
    if (!S.user) {
      walkWide(false);
      view.innerHTML = `${walkTop}<div class="card stack-s"><span>登录以后，语流把今天要复习的词和学过的课文拼成一节音频。</span><button class="btn primary" type="button" id="wkLogin">登录</button></div>`;
      view.querySelector('#wkLogin').onclick = () => openLogin('', 'pw');
      WALK.gen++; WALK.drop();
      return;
    }
    if (sub === 'new') { WALK.leave(); history.replaceState(null, '', '#/walk'); S.lastRoute = 'walk'; return walkStart(true); }
    WALK.sweep();
    if (WALK.s && WALK.s.user !== WALK.mine()) WALK.drop();
    if (WALK.s && (WALK.audio || WALK.app)) { if (WALK.s.done) walkEndPage(); else walkPlayerPage(); return; }
    const s = WALK.stored();
    if (s && (!s.done || s.day === walkDay())) {
      const gen = WALK.gen + 1;
      try { if (await WALK.open(s)) { if (s.done) walkEndPage(); else walkPlayerPage(); } return; } catch (e) {
        if (gen !== WALK.gen || parts()[0] !== 'walk') return;
        if (e.status === 404) WALK.discard();  // the server no longer has it; without a network the lesson is kept
        return walkStart(false, e.message);
      }
    }
    walkStart(false);
  }
  // fresh: 「换一节」, a new lesson rather than the one the server pinned for today
  function walkStart(fresh, said) {
    let minutes = load('flow-walk-minutes') === 20 ? 20 : 10;
    walkWide(false);
    view.innerHTML = `${walkTop}
      <div id="wkToday"></div>
      <div class="card stack wk-start">
        <span>今天要复习的词和学过的课文，拼成一节音频。走路、坐车时戴上耳机听，锁屏也能继续。</span>
        <div class="chips" role="group" aria-label="一节多长">${[10, 20].map(m => `<button class="chip" type="button" data-min="${m}" aria-pressed="${m === minutes}">约 ${m} 分钟</button>`).join('')}</div>
        <button class="btn primary block" type="button" id="wkGo">开始</button>
        <p class="small muted" id="wkSaid" role="status" aria-live="polite">${esc(said || '')}</p>
        ${aiVoiceNote('AI 朗读', 'span')}
      </div>`;
    view.querySelectorAll('[data-min]').forEach(b => b.onclick = () => {
      minutes = Number(b.dataset.min); save('flow-walk-minutes', minutes);
      view.querySelectorAll('[data-min]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    });
    const go = view.querySelector('#wkGo');
    // one lesson from the server (asked again while its sound is made) to the player; personal: 今天这篇's {id, title, words}
    const begin = async (path, personal, btn, say, noAudio) => {
      const here = () => btn.isConnected && WALK.valid();
      if (!here()) return;
      btn.disabled = true;
      WALK.prime();  // in the tap itself
      try {
        let data;
        for (let tries = 0; ; tries++) {
          data = (await request(path)).j;
          if (!here()) return;
          if (data.status !== 'preparing') break;
          if (tries > 90) throw new Error('声音还没准备好，过一会儿再试');
          say(data.total > 1 ? `正在准备声音 ${data.ready} / ${data.total}` : '正在准备…');
          path = data.again || path;
          await new Promise(r => setTimeout(r, 2000));
          if (!here()) return;
        }
        if (!data.audio) { WALK.unprime(); btn.disabled = false; say(noAudio); return; }
        say('正在下载到本机…');
        const state = { user: WALK.mine(), day: walkDay(), data, t: 0, spans: [], done: false };
        if (personal) state.personal = personal;
        if (!await WALK.open(state, here)) return;
        walkPlayerPage(); WALK.play();
      } catch (e) {
        if (here()) { WALK.unprime(); btn.disabled = false; say(e.message); }
      }
    };
    go.onclick = () => {
      const line = view.querySelector('#wkSaid');
      const say = text => { if (go.isConnected) line.textContent = zhEn(text); };
      say('正在拼今天这一节…');
      begin(`/api/next/listen-session?minutes=${minutes}${fresh ? '&next=1' : ''}`, null, go, say, '现在没有可以听的内容：先去背几个词，或学一篇课文。');
    };
    if (!fresh) walkToday(begin);
  }
  // 今天这篇 (单词一根线 · 做法 1, 内测版): a short text written for this learner's words due, one row above the usual lesson.
  // GET /api/next/listen/today → {ready:false} or {ready:true, id, title, minutes, words:[{card, word}], sentences, expires}; it
  // plays as a lesson (listen-session?lesson=<id>). Nothing shows when it is not there, or the call fails.
  async function walkToday(begin) {
    let t = null;
    try { t = (await request('/api/next/listen/today', undefined, true)).j; } catch (e) { return; }
    const host = view.querySelector('#wkToday');
    if (!WALK.valid() || !host || !t || !t.ready || !t.id || parts()[0] !== 'walk') return;
    const n = (t.words || []).length;
    host.innerHTML = `<div class="card stack-s wk-today"><b>今天这篇（用你的生词写的）</b>
      <span class="small muted">${t.title ? `<span lang="en">${esc(t.title)}</span> · ` : ''}${esc(zhEn(`约 ${t.minutes || 3} 分钟`))}${n ? esc(zhEn(` · 里面有你要复习的 ${n} 个词`)) : ''}</span>
      <button class="btn primary block" type="button" id="wkTodayGo">听这一篇</button>
      <p class="small muted" id="wkTodaySaid" role="status" aria-live="polite"></p></div>`;
    const b = host.querySelector('#wkTodayGo'), line = host.querySelector('#wkTodaySaid');
    b.onclick = () => begin(`/api/next/listen-session?lesson=${encodeURIComponent(t.id)}`, { id: t.id, title: t.title || '', words: (t.words || []).slice(0, 8) }, b,
      text => { if (b.isConnected) line.textContent = zhEn(text); }, '这一篇现在放不了，先听下面的一节。');
  }
  function walkPlayerPage() {
    const s = WALK.s, d = s.data, list = WALK.chapters();
    const side = (id, label, path) => `<button class="wk-side" type="button" id="${id}" aria-label="${label}"><svg viewBox="0 0 24 24" aria-hidden="true">${path}</svg></button>`;
    walkWide(true);
    view.innerHTML = `${walkTop}
      <p class="small muted wk-sub">约 ${d.minutes || Math.round(d.duration / 60)} 分钟${s.saved ? ' · 已存到本机，没网也能听' : ''}</p>
      <div class="wk-main"><section class="card wk-card" id="walkPlayer" aria-label="播放器">
        <p class="tiny muted" id="wkHead"></p>
        <p class="wk-big" id="wkBig" data-zh></p>
        <p class="wk-small muted"><span id="wkSmall" data-zh></span> <span id="wkAi" hidden>${aiTag()}</span></p>
        <div class="wk-extra" id="wkExtra"></div>
        <input class="wk-seek" id="wkSeek" type="range" min="0" max="${Math.round(d.duration)}" step="1" value="0" aria-label="播放进度">
        <div class="wk-times tiny muted"><span id="wkAt">0:00</span><span>${walkClock(d.duration)}</span></div>
        <div class="wk-keys">${side('wkPrev', '上一章节', '<path d="M7 6v12M19 6l-9 6 9 6z"/>')}<button class="wk-play" type="button" id="wkPlay"></button>${side('wkNext', '下一章节', '<path d="M17 6v12M5 6l9 6-9 6z"/>')}</div>
        <div class="wk-chs" role="group" aria-label="章节">${list.map((c, k) => `<button type="button" data-ch="${k}">${esc(c.title)}</button>`).join('')}</div>
        ${aiVoiceNote('AI 朗读', 'span')}
      </section>
      <nav class="wk-q" aria-label="章节">${list.map((c, k) => `<button type="button" data-ch="${k}"><span class="wk-qn">${k + 1}</span><span class="wk-qt"><b>${esc(c.title)}</b><span class="tiny muted">${walkClock(c.start)}</span></span></button>`).join('')}</nav>
      <section class="wk-next" id="wkUpNext" aria-label="接下来要听"></section>
      <p class="small wk-new"><a class="link" href="#/walk/new" id="wkNew">换一节</a>${s.personal ? ' · <button class="link" type="button" id="wkFlag">这段不合适</button>' : ''}</p></div>`;
    const box = view.querySelector('#walkPlayer'), seek = box.querySelector('#wkSeek');
    const fl = view.querySelector('#wkFlag'); if (fl) fl.onclick = () => walkFlag(s.personal.id, fl);
    box.querySelector('#wkPlay').onclick = () => WALK.toggle();
    box.querySelector('#wkPrev').onclick = () => WALK.step(-1);
    box.querySelector('#wkNext').onclick = () => WALK.step(1);
    view.querySelectorAll('[data-ch]').forEach(b => b.onclick = () => { WALK.seek(WALK.chapters()[Number(b.dataset.ch)].start); WALK.play(); });  // the card's row and a tablet's list
    seek.oninput = () => { seek.dataset.held = '1'; seek.style.setProperty('--at', `${seek.value / (d.duration || 1) * 100}%`); view.querySelector('#wkAt').textContent = walkClock(Number(seek.value)); };
    seek.onchange = () => { delete seek.dataset.held; view.querySelector('#wkAt').dataset.said = ''; WALK.seek(Number(seek.value)); };
    WALK.draw(true);
    if (!WALK.playing() && s.t > WALK_BACK) { const sub = view.querySelector('.wk-sub'); sub.insertAdjacentHTML('afterend', `<p class="small" role="status">上次停在 ${walkClock(s.t)}，点播放接着听。</p>`); }
  }
  // 今天这篇's words, said as a flag: 「这段不合适」 (POST /api/next/listen/today/flag), once
  function walkFlag(id, btn) {
    btn.disabled = true;
    request('/api/next/listen/today/flag', { id }).then(() => { btn.textContent = zhEn('记下了，谢谢'); }, e => { btn.disabled = false; toast(e.message); });
  }
  // 听完那一问 of 今天这篇: the words that were written in, tap the ones not heard; they go to the review (B2's words-check). Where the
  // server does not have it yet (404) the question is not asked.
  function walkWordsAsk(p) {
    return `<div class="card stack-s" id="wkWords" aria-live="polite"><b>哪些词没听出来？</b>
      <span class="small muted">这一篇里有你要复习的这几个词。点一下没听出来的，没有就直接点「都听出来了」。</span>
      <div class="chips" role="group" aria-label="没听出来的词">${p.words.map(w => `<button class="chip" type="button" data-miss="${esc(String(w.card))}" aria-pressed="false" lang="en">${esc(w.word)}</button>`).join('')}</div>
      <div class="row"><button class="btn small primary" type="button" id="wkMissGo">都听出来了</button><button class="link tiny" type="button" id="wkFlag2">这段不合适</button></div></div>`;
  }
  function walkWordsBind(p) {
    const box = view.querySelector('#wkWords'); if (!box || !p) return;
    const go = box.querySelector('#wkMissGo'), chips = [...box.querySelectorAll('[data-miss]')];
    const label = () => { const n = chips.filter(c => c.getAttribute('aria-pressed') === 'true').length; go.textContent = zhEn(n ? `记下这 ${n} 个` : '都听出来了'); };
    chips.forEach(c => c.onclick = () => { c.setAttribute('aria-pressed', String(c.getAttribute('aria-pressed') !== 'true')); label(); });
    box.querySelector('#wkFlag2').onclick = e => walkFlag(p.id, e.currentTarget);
    go.onclick = async () => {
      // B2's words-check: {lesson, ok:[card], missed:[card]}; a word not chosen goes in neither. 「都听出来了」 is a choice for all of them
      const missed = chips.filter(c => c.getAttribute('aria-pressed') === 'true').map(c => Number(c.dataset.miss)).filter(Number.isFinite);
      const ok = missed.length ? [] : p.words.map(w => Number(w.card)).filter(Number.isFinite);
      go.disabled = true; chips.forEach(c => { c.disabled = true; });
      const done = text => { const el = box.querySelector('.chips'); el.insertAdjacentHTML('afterend', `<span class="small">${esc(zhEn(text))}</span>`); go.hidden = true; };
      try { await api('/api/next/listen/words-check', { lesson: p.id, ok, missed }); done(missed.length ? '记下了，这几个词会再安排复习。' : '好，都听出来了。'); }
      catch (e) {
        if (e.status === 404) { box.remove(); return; }  // not on the server yet: the question is left out
        go.disabled = false; chips.forEach(c => { c.disabled = false; }); toast(e.message);
      }
    };
  }
  // 「听完了」: what was heard (听过, not 背过), 复听's question about the text, what was left out
  function walkEndPage() {
    if (!WALK.s || parts()[0] !== 'walk') return;
    const d = WALK.s.data, items = (d.chapters || []).flatMap(c => c.items || []);
    const count = key => new Set(items.map(i => i[key]).filter(Boolean)).size;
    const packs = [...new Set((d.chapters || []).filter(c => c.kind === 'listen').flatMap(c => c.items || []).map(i => i.pack).filter(Boolean))];
    const multiple = packs.length > 1;
    const question = multiple ? zhEn(`这 ${packs.length} 篇精听材料整体听懂了多少？每篇都会记录同一选项。`,
      `How much did you understand overall? Your choice applies to all ${packs.length} texts.`) : '刚才那篇，听懂了多少？';
    const sentences = kind => (d.chapters || []).filter(c => c.kind === kind).flatMap(c => c.items || []).filter(i => i.pack).length;
    const lines = sentences('listen'), own = sentences('own'), words = count('card');
    const why = { no_zh: '没有中文释义', no_audio: '没有声音' };
    walkWide(false);
    view.innerHTML = `<p class="wk-back"><a class="link" href="#/">← 今日</a></p><h1 class="h1">听完了</h1>
      <div class="card stack-s" id="wkEnd">
        <b>这一节 ${walkClock(d.duration)}${words ? ` · 单词 ${words} 个` : ''}${lines ? ` · 精听 ${lines} 句` : ''}${own ? ` · 导入的文章 ${own} 句` : ''}</b>
        <span class="small muted">记作听过，不算背过；背单词照常。</span>
      </div>
      ${WALK.s.personal && (WALK.s.personal.words || []).length ? walkWordsAsk(WALK.s.personal) : ''}
      ${packs.length ? `<div class="card stack-s" id="wkAsk" aria-live="polite"><b>${esc(question)}</b>
        <div class="chips" role="group" aria-label="听懂了多少">${[[3, '几乎都懂'], [2, '大部分'], [1, '一半左右'], [0, '很少']].map(([k, l]) => `<button class="chip" type="button" data-und="${k}">${l}</button>`).join('')}</div><span class="small" hidden></span></div>` : ''}
      ${(d.left_out || []).length ? `<div class="card stack-s" id="wkLeft"><b>这次没放进来的</b>${d.left_out.slice(0, 20).map(x => `<span class="small"><span lang="en" data-zh>${esc(x.text || '')}</span><span class="muted"> · ${why[x.why] || '暂时放不了'}</span></span>`).join('')}</div>` : ''}
      <a class="btn primary block" href="#/">回到今日</a>
      <p class="row wk-more"><button class="link" type="button" id="wkAgain">再听一遍</button><a class="link" href="#/walk/new">换一节</a></p>`;
    walkWordsBind(WALK.s.personal);
    const owner = snapOwner(), box = view.querySelector('#wkAsk'), choices = view.querySelectorAll('[data-und]');
    // A later pack can fail after the earlier ones have already been recorded.
    let synced = 0, queued = 0;
    const show = text => {
      const status = box.querySelector('span.small');
      status.textContent = text;
      status.hidden = false;
    };
    const counts = () => {
      const texts = n => n === 1 ? '1 text' : `${n} texts`;
      return zhEn(`已同步 ${synced} 篇` + (queued ? `，待同步 ${queued} 篇。` : '。'),
        `${texts(synced)} synced.` + (queued ? ` ${texts(queued)} pending sync.` : ''));
    };
    choices.forEach(b => b.onclick = async () => {
      if (b.disabled || !box.isConnected) return;
      const understood = Number(b.dataset.und);
      choices.forEach(x => { x.disabled = true; x.setAttribute('aria-pressed', String(x === b)); });
      if (synced + queued) show(counts());  // Clear the previous retry instruction while saving.
      const changed = () => show(zhEn('账号已切换，请刷新后再作答。', 'Account changed. Refresh before answering again.'));
      while (synced + queued < packs.length) {
        const body = { pack: packs[synced + queued], understood };
        try {
          const saved = await saveLearningAction(owner, '/api/next/relisten', body, box);
          if (!box.isConnected) return;
          if (!saved || owner !== snapOwner() || OUTBOX.ownerChanged(owner)) return changed();
          if (saved.local) queued++; else synced++;
          if (multiple) show(counts());
          else if (saved.local) show(zhEn('已存到本机，待同步。', 'Saved on this device. Pending sync.'));
          else {
            const r = saved.reply;
            const schedule = r.known ? zhEn('这篇已经听熟了。', 'No further listening review is scheduled for this text.')
              : zhEn(`${r.next_days} 天后再听一次。`);
            show(zhEn(`已记录「${r.label}」。`, `Noted: ${zhEn(r.label)}. `) + schedule);
          }
        } catch (e) {
          if (!box.isConnected) return;
          if (owner !== snapOwner() || OUTBOX.ownerChanged(owner)) return changed();
          toast(e.message);
          const done = synced + queued, remaining = packs.length - done;
          if (done) show(counts() + zhEn(`再点原选项重试剩下 ${remaining} 篇。`,
            ` Tap the same choice to retry the remaining ${remaining === 1 ? 'text' : remaining + ' texts'}.`));
          choices.forEach(x => { x.disabled = done > 0 && x !== b; });
          return;
        }
      }
    });
    view.querySelector('#wkAgain').onclick = () => { WALK.s.done = false; WALK.s.t = 0; walkPlayerPage(); WALK.seek(0); WALK.play(); };
  }
