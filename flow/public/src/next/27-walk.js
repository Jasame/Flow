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
    if (typeof WALK !== 'undefined') WALK.drop();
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
  // 听过, as listen_mix.heard counts it: per word or text, the entries played for 60% of their length, and the seconds
  function walkHeard(lesson, spans) {
    const merged = walkMerge(spans), found = new Map();
    (lesson.chapters || []).forEach(ch => (ch.items || []).forEach(it => {
      const length = it.end - it.start, kind = it.card ? 'words' : it.pack ? 'listen' : '';
      const got = merged.reduce((n, [a, b]) => n + Math.max(0, Math.min(b, it.end) - Math.max(a, it.start)), 0);
      if (!kind || got <= 0 || length <= 0) return;
      const key = kind + ':' + (it.card || it.pack);
      const row = found.get(key) || { kind, [kind === 'words' ? 'card' : 'pack']: it.card || it.pack, count: 0, seconds: 0 };
      row.count += Math.min(got, length) >= 0.6 * length ? 1 : 0;
      row.seconds += Math.min(got, length);
      found.set(key, row);
    }));
    return [...found.values()].map(r => Object.assign(r, { seconds: Math.round(r.seconds) })).slice(0, 100);
  }
  const WALK = {
    s: null,        // what is kept: { user, day, data, t, spans, done, saved (the file is on the phone) }
    audio: null, url: '', span: null, shown: '', saveAt: 0, sentAt: 0, sent: '',
    mine() { return (S.user && S.user.username) || ''; },
    // the lesson kept on this phone: this account's, not past its date
    stored() {
      const s = this.s || load(WALK_KEY);
      return s && s.data && s.user === this.mine() && s.data.expires * 1000 > Date.now() ? s : null;
    },
    keep() { if (this.s) save(WALK_KEY, this.s); },
    drop() {
      if (this.audio) { this.audio.pause(); this.audio.removeAttribute('src'); this.audio.load(); }
      if (this.url) URL.revokeObjectURL(this.url);
      this.audio = null; this.url = ''; this.s = null; this.span = null; this.shown = ''; this.sent = '';
      MS.release('walk');
    },
    // Leaving the page: it stops there (as every sound of a page does), the place kept
    leave() { if (!this.audio) return; this.pause(); this.mark(); this.report(); this.drop(); },
    // The file: from the phone when it is there, else fetched whole and kept. Nothing older stays.
    async file(data) {
      let cache = null;
      try { cache = window.caches ? await caches.open(WALK_CACHE) : null; } catch (e) { cache = null; }
      const hit = cache ? await cache.match(data.audio) : null;
      if (hit) return { blob: await hit.blob(), saved: true };
      let r;
      try { r = await fetch(data.audio, { credentials: 'same-origin' }); } catch (x) { const e = new Error('网络连接失败，请检查网络'); e.network = true; throw e; }
      if (!r.ok || r.status !== 200) { const e = new Error('这节音频没下载下来，请再试一次'); e.status = r.status; throw e; }
      const blob = await r.blob();
      let saved = false;
      if (cache) {
        try {
          for (const k of await cache.keys()) await cache.delete(k);
          await cache.put(data.audio, new Response(blob, { headers: { 'Content-Type': blob.type || 'audio/mp4' } }));
          saved = true;
        } catch (e) { /* no room: played from memory this time */ }
      }
      return { blob, saved };
    },
    async open(state) {
      const f = await this.file(state.data);
      this.drop();
      this.s = state; state.saved = f.saved;
      if (state.heardDay !== walkDay()) { state.heardDay = walkDay(); state.spans = []; }  // 听过 is counted by the day
      this.url = URL.createObjectURL(f.blob);
      const a = this.audio = new Audio();
      a.preload = 'auto'; a.src = this.url;
      const from = state.done ? 0 : Math.max(0, (state.t || 0) - WALK_BACK);
      a.addEventListener('loadedmetadata', () => { if (from && a.currentTime < from) a.currentTime = from; this.draw(true); }, { once: true });
      a.addEventListener('play', () => { this.claim(); this.draw(true); });
      a.addEventListener('pause', () => { this.cut(); this.mark(); this.report(); MS.state('paused'); this.draw(true); });
      a.addEventListener('seeking', () => this.cut());
      a.addEventListener('timeupdate', () => this.tick());
      a.addEventListener('ended', () => { this.cut(); this.s.done = true; this.s.t = 0; this.keep(); this.report(); MS.release('walk'); this.shown = ''; walkEndPage(); });
      this.keep();
    },
    time() { return this.audio ? this.audio.currentTime || 0 : 0; },
    length() { return (this.s && this.s.data.duration) || 0; },
    playing() { return !!this.audio && !this.audio.paused; },
    play() { if (!this.audio) return; const p = this.audio.play(); if (p && p.catch) p.catch(() => toast('点一下播放按钮开始')); },
    pause() { if (this.playing()) this.audio.pause(); },
    toggle() { if (this.playing()) this.pause(); else this.play(); },
    seek(t) {
      if (!this.audio) return;
      this.cut();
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
      if (said.card) {
        const words = items.filter(i => i.card).map(i => i.card).filter((c, k, l) => l.indexOf(c) === k);
        return { head: `${ch.title || '单词'} · 第 ${words.indexOf(said.card) + 1} 个，共 ${words.length} 个`, big: said.word || said.text || '', small: said.zh || '', en: true };
      }
      const lines = items.filter(i => !i.gap);
      return { head: `${ch.title || ''} · 第 ${lines.indexOf(said) + 1} 句，共 ${lines.length} 句`, big: said.text || said.word || '', small: '', en: true, line: true };
    },
    claim() {
      const n = this.now();
      MS.claim('walk', n.big || zhEn('今天的随身听', "Today's listening"), {
        play: () => this.play(), pause: () => this.pause(), stop: () => this.pause(),
        previoustrack: () => this.step(-1), nexttrack: () => this.step(1),
      });
      this.shown = ''; this.lock(n);
    },
    lock(n) {
      const ms = navigator.mediaSession;
      if (!ms || MS.owner !== 'walk' || !window.MediaMetadata || this.shown === n.big) return;
      this.shown = n.big;
      try { ms.metadata = new MediaMetadata({ title: zhEn(n.big), artist: zhEn('语流 · 今天的随身听 · AI 朗读', "Flow · Today's listening · AI voice") }); } catch (e) { /* ignore */ }
    },
    cut() { this.span = null; },
    tick() {
      if (!this.audio || !this.s) return;
      const t = this.time();
      if (this.playing()) {
        // timeupdate comes every quarter second, less often with the screen locked; a longer jump is a seek
        if (this.span && t >= this.span[1] && t - this.span[1] < 5) this.span[1] = t;
        else { this.span = [t, t]; this.s.spans.push(this.span); }
        this.s.done = false;
        const now = Date.now();
        if (now - this.saveAt > 4000) this.mark();
        if (now - this.sentAt > 60000) this.report();
      }
      this.draw(false);
    },
    mark() {
      if (!this.s || !this.audio) return;
      this.saveAt = Date.now();
      if (!this.s.done && this.audio.readyState) this.s.t = this.time();
      this.keep();
    },
    // 听过, cumulative (the server keeps the larger number), so a report sent twice counts once; kept for later offline
    report() {
      if (!this.s || !S.user) return;
      this.sentAt = Date.now();
      this.s.spans = walkMerge(this.s.spans); this.span = null;
      const lesson = this.s.data.lesson, items = walkHeard(this.s.data, this.s.spans), mark = JSON.stringify(items);
      if (!items.length || mark === this.sent) return;
      this.sent = mark;
      const body = { lesson, at: Math.round(Date.now() / 1000), items }, path = '/api/next/listen/heard';
      const later = () => {
        const rest = OUTBOX.list().filter(x => !(x.path === path && x.body.lesson === lesson));
        save(OUTBOX.key, rest.concat({ path, body }).slice(-500));
      };
      if (!navigator.onLine) { later(); return; }
      api(path, body).catch(e => { if (e.network) later(); });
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
      put('#wkSmall', n.small);
      const big = box.querySelector('#wkBig');
      if (big && big.dataset.said !== n.big) {
        big.dataset.said = n.big; big.textContent = n.en ? n.big : zhEn(n.big);
        big.classList.toggle('line', !!n.line);
        if (n.en) big.setAttribute('lang', 'en'); else big.removeAttribute('lang');
      }
      this.lock(n);
      if (all || box.dataset.k !== String(k)) {
        box.dataset.k = String(k);
        box.querySelectorAll('[data-ch]').forEach(b => { const on = Number(b.dataset.ch) === k; b.classList.toggle('on', on); if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
      }
      const go = box.querySelector('#wkPlay');
      if (go && go.dataset.on !== String(this.playing())) {
        go.dataset.on = String(this.playing());
        go.innerHTML = this.playing() ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5h3v14H8zM13 5h3v14h-3z"/></svg>' : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>';
        go.setAttribute('aria-label', zhEn(this.playing() ? '暂停' : '播放'));
      }
    },
  };
  window.addEventListener('pagehide', () => { WALK.mark(); WALK.report(); });

  const walkTop = '<p class="wk-back"><a class="link" href="#/">← 今日</a></p><h1 class="h1">今天的随身听</h1>';
  // The page: the lesson kept on this phone goes on where it stopped; else 10 or 20 minutes and 「开始」
  async function walkView(sub) {
    if (!phase1On()) { location.replace('#/'); return; }
    if (!S.user) {
      view.innerHTML = `${walkTop}<div class="card stack-s"><span>登录以后，语流把今天要复习的词和学过的课文拼成一节音频。</span><button class="btn primary" type="button" id="wkLogin">登录</button></div>`;
      view.querySelector('#wkLogin').onclick = () => openLogin('');
      return;
    }
    if (sub === 'new') { WALK.leave(); history.replaceState(null, '', '#/walk'); S.lastRoute = 'walk'; return walkStart(true); }
    if (WALK.s && WALK.audio && WALK.s.user === WALK.mine()) { if (WALK.s.done) walkEndPage(); else walkPlayerPage(); return; }
    const s = WALK.stored();
    if (s && (!s.done || s.day === walkDay())) {
      try { await WALK.open(s); if (s.done) walkEndPage(); else walkPlayerPage(); return; } catch (e) { /* the file is gone from the phone and there is no network: the start page says it */ }
    }
    walkStart(false);
  }
  // fresh: 「换一节」, a new lesson rather than the one the server pinned for today
  function walkStart(fresh, said) {
    let minutes = load('flow-walk-minutes') === 20 ? 20 : 10;
    view.innerHTML = `${walkTop}
      <div class="card stack wk-start">
        <span>今天要复习的词和学过的课文，拼成一节音频。走路、坐车时戴上耳机听，锁屏也能继续。</span>
        <div class="chips" role="group" aria-label="一节多长">${[10, 20].map(m => `<button class="chip" type="button" data-min="${m}" aria-pressed="${m === minutes}">约 ${m} 分钟</button>`).join('')}</div>
        <button class="btn primary block" type="button" id="wkGo">开始</button>
        <p class="small muted" id="wkSaid" role="status" aria-live="polite">${esc(said || '')}</p>
        <span class="ai-mark">AI 朗读</span>
      </div>`;
    view.querySelectorAll('[data-min]').forEach(b => b.onclick = () => {
      minutes = Number(b.dataset.min); save('flow-walk-minutes', minutes);
      view.querySelectorAll('[data-min]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    });
    const go = view.querySelector('#wkGo');
    go.onclick = async () => {
      const line = view.querySelector('#wkSaid'), here = () => go.isConnected;
      const say = text => { if (here()) line.textContent = zhEn(text); };
      go.disabled = true; say('正在拼今天这一节…');
      try {
        let path = `/api/next/listen-session?minutes=${minutes}${fresh ? '&next=1' : ''}`, data;
        for (let tries = 0; ; tries++) {
          data = (await request(path)).j;
          if (!here()) return;
          if (data.status !== 'preparing') break;
          if (tries > 90) throw new Error('声音还没准备好，过一会儿再试');
          say(`正在准备声音 ${data.ready} / ${data.total}`);
          path = data.again || path;
          await new Promise(r => setTimeout(r, 2000));
          if (!here()) return;
        }
        if (!data.audio) { go.disabled = false; say('现在没有可以听的内容：先去背几个词，或学一篇课文。'); return; }
        say('正在下载到本机…');
        await WALK.open({ user: WALK.mine(), day: walkDay(), data, t: 0, spans: [], done: false });
        if (!here()) { WALK.drop(); return; }
        walkPlayerPage(); WALK.play();
      } catch (e) {
        if (here()) { go.disabled = false; line.textContent = e.message; }
      }
    };
  }
  function walkPlayerPage() {
    const s = WALK.s, d = s.data, list = WALK.chapters();
    const side = (id, label, path) => `<button class="wk-side" type="button" id="${id}" aria-label="${label}"><svg viewBox="0 0 24 24" aria-hidden="true">${path}</svg></button>`;
    view.innerHTML = `${walkTop}
      <p class="small muted wk-sub">约 ${d.minutes || Math.round(d.duration / 60)} 分钟${s.saved ? ' · 已存到本机，没网也能听' : ''}</p>
      <section class="card wk-card" id="walkPlayer" aria-label="播放器">
        <p class="tiny muted" id="wkHead"></p>
        <p class="wk-big" id="wkBig" data-zh></p>
        <p class="wk-small muted" id="wkSmall" data-zh></p>
        <input class="wk-seek" id="wkSeek" type="range" min="0" max="${Math.round(d.duration)}" step="1" value="0" aria-label="播放进度">
        <div class="wk-times tiny muted"><span id="wkAt">0:00</span><span>${walkClock(d.duration)}</span></div>
        <div class="wk-keys">${side('wkPrev', '上一段', '<path d="M7 6v12M19 6l-9 6 9 6z"/>')}<button class="wk-play" type="button" id="wkPlay"></button>${side('wkNext', '下一段', '<path d="M17 6v12M5 6l9 6-9 6z"/>')}</div>
        <div class="wk-chs" role="group" aria-label="章节">${list.map((c, k) => `<button type="button" data-ch="${k}">${esc(c.title)}</button>`).join('')}</div>
        <span class="ai-mark">AI 朗读</span>
      </section>
      <p class="small"><a class="link" href="#/walk/new" id="wkNew">换一节</a></p>`;
    const box = view.querySelector('#walkPlayer'), seek = box.querySelector('#wkSeek');
    box.querySelector('#wkPlay').onclick = () => WALK.toggle();
    box.querySelector('#wkPrev').onclick = () => WALK.step(-1);
    box.querySelector('#wkNext').onclick = () => WALK.step(1);
    box.querySelectorAll('[data-ch]').forEach(b => b.onclick = () => { WALK.seek(WALK.chapters()[Number(b.dataset.ch)].start); WALK.play(); });
    seek.oninput = () => { seek.dataset.held = '1'; seek.style.setProperty('--at', `${seek.value / (d.duration || 1) * 100}%`); view.querySelector('#wkAt').textContent = walkClock(Number(seek.value)); };
    seek.onchange = () => { delete seek.dataset.held; view.querySelector('#wkAt').dataset.said = ''; WALK.seek(Number(seek.value)); };
    WALK.draw(true);
    if (!WALK.playing() && s.t > WALK_BACK) { const sub = view.querySelector('.wk-sub'); sub.insertAdjacentHTML('afterend', `<p class="small" role="status">上次停在 ${walkClock(s.t)}，点播放接着听。</p>`); }
  }
  // 「听完了」: what was heard (听过, not 背过), 复听's question about the text, what was left out
  function walkEndPage() {
    if (!WALK.s || parts()[0] !== 'walk') return;
    const d = WALK.s.data, items = (d.chapters || []).flatMap(c => c.items || []);
    const count = key => new Set(items.map(i => i[key]).filter(Boolean)).size;
    const packs = [...new Set((d.chapters || []).filter(c => c.kind === 'listen').flatMap(c => c.items || []).map(i => i.pack).filter(Boolean))];
    const lines = items.filter(i => i.pack && !i.card).length, words = count('card');
    const why = { no_zh: '没有中文释义', no_audio: '没有声音' };
    view.innerHTML = `<p class="wk-back"><a class="link" href="#/">← 今日</a></p><h1 class="h1">听完了</h1>
      <div class="card stack-s" id="wkEnd">
        <b>这一节 ${walkClock(d.duration)}${words ? ` · 单词 ${words} 个` : ''}${lines ? ` · 精听 ${lines} 句` : ''}</b>
        <span class="small muted">记作听过，不算背过；背单词照常。</span>
      </div>
      ${packs.length ? `<div class="card stack-s" id="wkAsk" aria-live="polite"><b>刚才那篇，听懂了多少？</b>
        <div class="chips" role="group" aria-label="听懂了多少">${[[3, '几乎都懂'], [2, '大部分'], [1, '一半左右'], [0, '很少']].map(([k, l]) => `<button class="chip" type="button" data-und="${k}">${l}</button>`).join('')}</div></div>` : ''}
      ${(d.left_out || []).length ? `<div class="card stack-s" id="wkLeft"><b>这次没放进来的</b>${d.left_out.slice(0, 20).map(x => `<span class="small"><span lang="en" data-zh>${esc(x.text || '')}</span><span class="muted"> · ${why[x.why] || '暂时放不了'}</span></span>`).join('')}</div>` : ''}
      <a class="btn primary block" href="#/">回到今日</a>
      <p class="row wk-more"><button class="link" type="button" id="wkAgain">再听一遍</button><a class="link" href="#/walk/new">换一节</a></p>`;
    view.querySelectorAll('[data-und]').forEach(b => b.onclick = async () => {
      const understood = Number(b.dataset.und), all = [...view.querySelectorAll('[data-und]')];
      all.forEach(x => { x.disabled = true; x.setAttribute('aria-pressed', String(x === b)); });
      let said = '记下了。';
      for (const pack of packs) {
        const body = { pack, understood };
        try { const r = await api('/api/next/relisten', body); if (pack === packs[0]) said = `记下了：听懂了${r.label}。` + (r.known ? '这篇已经听熟了。' : `${r.next_days} 天后再听一次。`); }
        catch (e) {
          if (!e.network) { toast(e.message); all.forEach(x => { x.disabled = false; }); return; }
          OUTBOX.push({ path: '/api/next/relisten', body }); said = '记下了，联网后同步。';
        }
      }
      const box = view.querySelector('#wkAsk'); if (box) box.insertAdjacentHTML('beforeend', `<span class="small">${esc(zhEn(said))}</span>`);
    });
    view.querySelector('#wkAgain').onclick = () => { WALK.s.done = false; WALK.s.t = 0; walkPlayerPage(); WALK.seek(0); WALK.play(); };
  }
