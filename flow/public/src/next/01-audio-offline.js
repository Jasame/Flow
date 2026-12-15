  /* ---------- speech (with word boundaries for read-along highlighting) ---------- */
  // WeChat's built-in browser (and some other in-app browsers) cannot use the browser voice, and plays sound only when it
  // starts inside a tap; the way out it offers is 「在浏览器打开」.
  const WECHAT = /MicroMessenger/i.test(navigator.userAgent);
  // the voice a page falls back to: in a browser its own, in 语流's apps the system's (iOS, Android, desktop: B3, 2026-11-25)
  const SYS_VOICE = () => (window.FlowApp ? '系统自带的声音' : '浏览器的声音');
  function noSound(what) { noteIssue('audio', what + (WECHAT ? '（微信）' : '')); toast(WECHAT ? `微信里${what}：点右上角「···」，选「在浏览器打开」就能听` : `这个浏览器${what}，换 Safari 或 Chrome 试试`); }
  const TTS = {
    ok: 'speechSynthesis' in window, rate: Number(load('flow-next-rate')) || 1, voice: null, token: 0,
    // the browser's English voice in the accent of 朗读声音 (S.voice: us-… or uk-…)
    pick() {
      if (!this.ok) return null;
      const uk = (S.voice || '').startsWith('uk'), vs = speechSynthesis.getVoices().filter(v => /^en[-_]/i.test(v.lang));
      const pref = uk ? ['Daniel', 'Kate', 'Serena', 'Google UK English Female', 'Google UK English Male', 'Microsoft Sonia', 'Microsoft Libby']
        : ['Samantha', 'Google US English', 'Microsoft Aria', 'Microsoft Jenny', 'Karen', 'Daniel', 'Google UK English Female'];
      this.voice = pref.map(n => vs.find(v => v.name.includes(n))).find(Boolean) || vs.find(v => (uk ? /en[-_]GB/i : /en[-_]US/i).test(v.lang)) || vs[0] || null;
      this.accent = uk ? 'uk' : 'us';
      return this.voice;
    },
    // A sentence goes to the server voice whenever it is on (SV below: CosyVoice, made once and stored, works in WeChat
    // too), word highlighting or not: the owner hears the browser voice as a robot (2026-11-25), so a text is lit sentence
    // by sentence rather than read by it. onword counts only where the browser voice reads. o: {pack, voice, title}.
    say(text, onend, onword, o) {
      if (SV.on() && text && text.length <= SV.MAX) { SV.say(text, onend, { ...(o || {}), onword }); return; }
      this.browser(text, onend, onword, null, null, o && o.rate);
    },
    // A word on its own (and a card's example) is said at 1x: 语速 is for the whole text and 伴读 only (the owner,
    // 2026-11-26: at 1.5x a tapped word came out fast too). o.rate does the same for the server voice and CLIP below.
    word(text, onend) { this.say(text, onend, null, { rate: 1 }); },
    // onfail: the sentence was not said (no voice, or iOS dropped it twice); without it, onend is called then, so whoever
    // waits on the sentence goes on (a whole text pauses instead: LONG). onstart: the voice has begun this sentence.
    browser(text, onend, onword, onfail, onstart, rate) {
      LONG.other();
      if (!this.ok) { noSound('不能用电脑朗读的声音'); if (onfail) onfail(); return; }
      const t = ++this.token, busy = speechSynthesis.speaking || speechSynthesis.pending;
      if (busy) speechSynthesis.cancel();
      // iOS sometimes drops an utterance spoken right after cancel() (语流 07 on the iPhone 17e and iPad simulators,
      // 2026-11-25): it ends at once without starting, or it never starts. So: cancel only what is speaking, speak a beat
      // later when something was cancelled, and take an end without a start as a dropped sentence: try it once more,
      // then give up (onfail) rather than count it as said (a whole text would race to its end and be marked heard).
      let tries = 0;
      const say = () => {
        if (t !== this.token) return;
        const u = new SpeechSynthesisUtterance(text), uk = (S.voice || '').startsWith('uk');
        u.lang = uk ? 'en-GB' : 'en-US'; u.rate = rate || this.rate; const v = this.voice && this.accent === (uk ? 'uk' : 'us') ? this.voice : this.pick(); if (v) u.voice = v;
        let started = false, ended = false, poll = 0, heard = 0, reach = -1;
        const give = () => { ended = true; clearTimeout(watch); clearInterval(poll); if (t !== this.token) return; if (onfail) onfail(); else if (onend) onend(); };  // final: an end the cancel brings later is not counted
        const again = () => { clearTimeout(watch); clearInterval(poll); if (t !== this.token) return; if (++tries < 2) setTimeout(say, 250); else give(); };
        const done = () => { if (ended) return; ended = true; clearInterval(poll); if (t === this.token && onend) onend(); };
        // Word boundaries say how far the voice really got (each word as it is said): kept whether or not words are lit
        const words = [...text.matchAll(/\S+/g)], lastWord = words.length ? words[words.length - 1].index : 0;
        u.onboundary = e => {
          if (e.name === 'sentence') return;
          heard = Date.now(); reach = Math.max(reach, e.charIndex);
          if (onword && t === this.token) onword(e.charIndex);
        };
        u.onstart = () => {
          started = true; clearTimeout(watch); if (t === this.token && onstart) onstart();
          // Started, then never said it ended. Two kinds (语流 B5's runs, 2026-11-25), told apart by the word boundaries:
          // - the voice went quiet without an end (speaking false): after half a second the sentence counts as said;
          // - the voice says "speaking" on and on: with the words reported up to the last one and then nothing for a
          //   moment, it was said (end not reported); stuck part-way (an iPad offline: two words, then nothing, the next
          //   sentence pending for ever) it was not: stop it and let the text wait at that sentence, saying why.
          //   A voice that reports no words at all is let go after the longest the sentence could take.
          let quiet = 0;
          const rate = this.rate || 1, t0 = Date.now(), lull = Math.max(2500, 2000 / rate);
          const cap = t0 + Math.max(8000, words.length * 700 / rate + 3000);
          poll = setInterval(() => {
            if (t !== this.token || ended) { clearInterval(poll); return; }
            if (!speechSynthesis.speaking && !speechSynthesis.pending) { if (++quiet >= 2) done(); return; }
            quiet = 0;
            const now = Date.now();
            if (heard && reach >= lastWord && now - heard > 1500 / rate) { clearInterval(poll); speechSynthesis.cancel(); done(); return; }  // all said
            if ((heard && reach < lastWord && now - heard > lull) || now > cap) { clearInterval(poll); speechSynthesis.cancel(); give(); }  // stuck
          }, 250);
        };
        u.onend = () => { clearTimeout(watch); if (t !== this.token || ended) return; if (started) done(); else again(); };
        u.onerror = e => { if (e && /interrupted|canceled/.test(e.error || '')) { clearTimeout(watch); clearInterval(poll); return; } if (!ended) again(); };  // ours: stopped, or a new sentence
        // A browser with speechSynthesis but no voice to speak with (WeChat on Android) neither starts nor fails: after
        // 2.5 s without a start, say so (and stop counting on it) instead of waiting in silence. One that has voices but
        // did not start this time (an iPad offline, 语流 B5's run 2026-11-25) is no reason to send anyone to another
        // browser: a whole text says why at its sentence (onfail), a single sentence asks for one more tap.
        const watch = setTimeout(() => {
          if (t !== this.token || started) return;
          speechSynthesis.cancel();
          if (!speechSynthesis.getVoices().length) { this.ok = false; noSound('不能用电脑朗读的声音'); } else if (!onfail) toast(`${SYS_VOICE()}这次没读出来，再点一次试试`);
          give();
        }, 2500);
        try { speechSynthesis.speak(u); } catch (e) { again(); }  // refused outright: as a dropped sentence
      };
      if (busy) setTimeout(say, 60); else say();
    },
    stop() { this.token++; if (this.ok) speechSynthesis.cancel(); SV.note(''); if (SV.active) { SV.active = false; CLIP.stop(); } },
    can() { return this.ok || SV.on(); },  // some voice can say a sentence here
  };
  if (TTS.ok) speechSynthesis.onvoiceschanged = () => TTS.pick();

  /* ---------- server voice (tts_service): what the browser would say, in CosyVoice, made once and stored for everyone ---------- */
  // The first tap on a sentence asks the server for it (made then, 1–4 s, or already stored: at once); the file is played
  // on the short-clip player, which the first tap anywhere has unlocked (WeChat plays only sound started that way).
  // One address book for every page (听, 读, 跟读, 口语, 雅思…): a sentence is asked for once in a voice, and the answer is
  // kept on this phone for 30 days (at most 600), so what was heard before plays offline too (sw.js keeps the files). A
  // sentence of the learner's own article goes with its pack, so its file is the owner's only (/audio/own/).
  // While a sentence is being made a line says so (after 0.6 s); when the browser voice has to read instead, one line
  // says why (today's share used, offline, the network, too slow), once per reason while the page is open.
  const SV = {
    MAX: 1500, urls: new Map(), active: false, off: '', told: new Set(), KEY: 'flow-sv-urls', KEEP: 600, DAYS: 30, SLOW: 20000,
    on() { const s = S.home && S.home.session; return !!(s && s.tts) && !this.off; },
    key(text, o) { return ((o && o.voice) || S.voice || 'us-f') + '|' + ((o && o.pack) || '') + '|' + text; },
    hash(k) {  // a short name for the address book (cyrb53)
      let a = 0xdeadbeef, b = 0x41c6ce57;
      for (let i = 0; i < k.length; i++) { const c = k.charCodeAt(i); a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677); }
      a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909); b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
      return (b >>> 0).toString(36) + (a >>> 0).toString(36);
    },
    kept() {
      if (!this._kept) { const o = load(this.KEY) || {}, cut = Date.now() - this.DAYS * 864e5; for (const k of Object.keys(o)) if (!Array.isArray(o[k]) || o[k][1] < cut) delete o[k]; this._kept = o; }
      return this._kept;
    },
    // A pack request may be private until the server returns its address. Retain public hits
    // across switches, including public packs. Keep key() compatible with native playback.
    epoch: 0, scoped: new Set(), pending: new WeakSet(),
    sharedOwnerChanged(epoch, owner, pack) {
      if (epoch !== this.epoch || owner !== snapOwner()) return true;
      if (pack && typeof snapInvalidated === 'function' && snapInvalidated()) return true;
      const snap = pack && typeof snapGet === 'function' && snapGet();
      return !!(snap && snap.owner && snap.owner !== owner);
    },
    privateUrl(u) { return typeof u === 'string' && /^(?:https?:\/\/[^/]+)?\/audio\/own\//i.test(u); },
    forgetPrivate() {
      this.epoch++;
      this.note('');
      for (const k of this.scoped) this.urls.delete(k);
      this.scoped.clear();
      clearTimeout(this._save);
      const book = this.kept();
      for (const k of Object.keys(book)) if (this.privateUrl(book[k][0])) delete book[k];
      save(this.KEY, Object.keys(book).length ? book : null);
    },
    keep(k, u) {
      if (this.privateUrl(u)) this.scoped.add(k); else this.scoped.delete(k);
      const o = this.kept(); o[this.hash(k)] = [u, Date.now()];
      const ks = Object.keys(o); if (ks.length > this.KEEP) ks.sort((x, y) => o[x][1] - o[y][1]).slice(0, ks.length - this.KEEP).forEach(x => delete o[x]);
      clearTimeout(this._save); this._save = setTimeout(() => save(this.KEY, o), 400);
    },
    // -> Promise of the sentence's address; rejects with an Error whose .code says why (off, cap, import_cap, busy,
    // guest, store, gateway, offline, net). Online the server is always asked (a stored sentence answers at once); the
    // address kept on the phone is used when it cannot be reached.
    url(text, o) {
      const k = this.key(text, o);
      if (this.urls.has(k)) return this.urls.get(k);
      // No connection at all: the address kept on this device at once, or 'offline' at once, rather than a request that
      // cannot go out (each sentence of a whole text waited 1–2 s under 「正在准备朗读第 N 句…」, B3's offline run 2026-11-26)
      if (navigator.onLine === false) {
        const old = this.kept()[this.hash(k)];
        if (old) return Promise.resolve(old[0]);
        return Promise.reject(Object.assign(new Error('离线中'), { code: 'offline' }));
      }
      const epoch = this.epoch, owner = snapOwner(), pack = o && o.pack, voice = (o && o.voice) || S.voice || 'us-f';
      const stale = () => pack && this.sharedOwnerChanged(epoch, owner, pack);
      if (pack) this.scoped.add(k);
      const p = (async () => {
        await DATA.ready;
        if (stale()) throw Error('account changed');
        try {
          if (this.urls.get(k) !== p) return this.urls.get(k);
          const u = (await request('/api/next/tts', { text, voice, ...(pack ? { pack } : {}) }, true)).j.url;  // not api(): it empties the data layer
          if (stale()) throw Error('account changed');
          if (this.urls.get(k) !== p) return this.urls.get(k);
          this.keep(k, u); return u;
        } catch (e) {
          if (stale()) throw e;
          if (this.urls.get(k) !== p) return this.urls.get(k);
          const old = this.kept()[this.hash(k)];
          if (e.network && old) { if (!this.privateUrl(old[0])) this.scoped.delete(k); return old[0]; }
          const err = new Error(e.message); err.server = e.message;
          err.code = e.network ? (navigator.onLine === false ? 'offline' : 'net') : (e.code || (e.status >= 500 ? 'gateway' : 'other'));
          // Quotas stop new synthesis only. A rejected prefetch must not disable stored audio or tomorrow's requests.
          if (err.code === 'off') this.off = err.code;
          throw err;
        }
      })();
      this.urls.set(k, p);
      this.pending.add(p);
      p.then(() => this.pending.delete(p), () => {
        this.pending.delete(p);
        if (this.urls.get(k) === p) { this.urls.delete(k); this.scoped.delete(k); }
      });
      return p;
    },
    // what is made already, in one request (an article's sentences; an import is made in the background after importing)
    async have(texts, o) {
      if (!this.on() || !texts.length || navigator.onLine === false) return 0;
      const epoch = this.epoch, owner = snapOwner(), pack = o && o.pack, voice = (o && o.voice) || S.voice || 'us-f';
      const lines = texts.slice();
      try {
        await DATA.ready;
        if (this.sharedOwnerChanged(epoch, owner, pack)) return 0;
        const r = await request('/api/next/tts/have', { voice, texts: lines, ...(pack ? { pack } : {}) }, true);
        if (this.sharedOwnerChanged(epoch, owner, pack)) return 0;
        let n = 0;
        r.j.urls.forEach((u, i) => {
          if (typeof u !== 'string' || !u || i >= lines.length) return;
          n++;
          // A confirmed hit can overtake a pending lookahead. Its old callbacks
          // check promise identity before writing either cache or disabling speech.
          const k = this.key(lines[i], { pack, voice }), old = this.urls.get(k);
          if (old && !this.pending.has(old)) return;
          this.urls.set(k, Promise.resolve(u));
          this.keep(k, u);
        });
        return n;
      } catch (e) { return 0; }
    },
    // one line on why the browser voice reads this time; once per reason while the page is open
    why(e) {
      const code = (e && e.code) || 'other';
      this.lines = this.lines || {};
      const v = SYS_VOICE();
      const fallback = window.FlowApp ? window.FlowApp.platform === 'harmony' ? zhEn('先暂停，点「继续」再试', 'Paused. Tap Continue to try again')
        : zhEn('设备支持时改用系统朗读', 'Using system speech if available') : TTS.ok === false
        ? zhEn('此浏览器无法朗读，请换浏览器或直接阅读', 'Browser speech unavailable. Try another browser or read the text.')
        : zhEn('尝试用浏览器朗读', 'Trying browser speech');
      // Voice availability can change after the first attempt. Cache only the latest displayed copy.
      const unavailable = !window.FlowApp && TTS.ok === false;
      const blocked = unavailable && {
        offline: zhEn('离线中，这句还没下载', 'Offline. This sentence is not downloaded'),
        net: zhEn('网络连接失败', 'Connection failed'),
        slow: zhEn('朗读准备超时', 'Audio preparation timed out'),
        guest: zhEn('登录后可用 AI 朗读', 'Sign in for AI speech'),
        off: zhEn('AI 朗读暂不可用', 'AI speech unavailable'),
        ai_day_full: zhEn('今天的 AI 用量已满，北京时间 00:00 恢复', 'Daily AI allowance used up. Resets at midnight Beijing time'),
        ai_paused: zhEn('你的 AI 功能已暂停', 'AI features are paused for this account'),
        guardian: zhEn('导入文章的 AI 朗读需要监护人同意', 'AI speech for imported texts requires guardian consent'),
      }[code];
      const line = unavailable && !['cap', 'site_cap', 'import_cap', 'busy'].includes(code)
        ? (blocked ? blocked + ' · ' : '') + fallback : {
        cap: zhEn('个人朗读余额不够读这句，北京时间 00:00 重置', 'Not enough personal voice credit for this sentence. Resets at midnight Beijing time') + ' · ' + fallback,
        site_cap: zhEn('全站朗读余额不够读这句，北京时间 00:00 重置', 'Not enough site voice credit for this sentence. Resets at midnight Beijing time') + ' · ' + fallback,
        import_cap: zhEn('导入朗读余额不够读这句，北京时间 00:00 重置', 'Not enough import voice credit for this sentence. Resets at midnight Beijing time') + ' · ' + fallback,
        busy: zhEn('全站导入朗读余额不够读这句，北京时间 00:00 重置', 'Not enough site import voice credit for this sentence. Resets at midnight Beijing time') + ' · ' + fallback,
        offline: `离线中，这句还没存到本机，先用${v}`, net: `网络不好，这句先用${v}`, slow: `自然人声这次生成得太慢，先用${v}`,
        guest: `登录后能听 AI 朗读（自然人声），现在先用${v}`, off: `AI 朗读（自然人声）暂时没开，先用${v}`,
        ai_day_full: `今天的 AI 用量已满，北京时间 00:00 恢复；新的句子先用${v}，已经生成过的照常放`,
        ai_paused: `你的 AI 功能暂停中，新的句子先用${v}，已经生成过的照常放`,
        guardian: `不满 14 岁：家长（或监护人）同意以后，你导入的文章才能用 AI 朗读，现在先用${v}` }[code]
        || (e && e.server) || `AI 朗读（自然人声）这次没生成出来，先用${v}`;
      this.lines[code] = line;
      if (!this.told.has(code)) { this.told.add(code); toast(line); if (code !== 'guardian') noteIssue('audio', '服务器朗读退回浏览器声音', code); }  // waiting for a guardian's agreement is not a fault
      return line;
    },
    slow(p) { return Promise.race([p, new Promise((ok, no) => setTimeout(() => no(Object.assign(new Error('slow'), { code: 'slow' })), this.SLOW))]); },
    // 「正在准备朗读…」 over the page, from 0.6 s until the sentence is ready (or something else speaks)
    note(text) {
      let el = document.getElementById('svWait');
      if (!text) { if (el) el.hidden = true; return; }
      if (!el) { el = document.createElement('div'); el.id = 'svWait'; el.className = 'sv-wait'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
      el.textContent = text; el.hidden = false;
    },
    // A sentence the server has already made (口语提速: the dialog stream gives its address): played the way say() plays it
    playUrl(u, text, onend, o) {
      o = o || {};
      const t = ++TTS.token; if (TTS.ok) speechSynthesis.cancel();
      this.note(''); if (o.onstart) o.onstart();
      CLIP.play(u, 0, 1e6, text, () => { this.active = false; if (onend) onend(); }, null, { url: u, from: 0, to: Infinity, title: o.title ? zhEn(o.title) : zhEn('语流', 'Flow'), rate: o.rate });
      this.active = true; TTS.token = t;
    },
    async say(text, onend, o) {
      o = o || {};
      const t = ++TTS.token; if (TTS.ok) speechSynthesis.cancel();
      // A cached promise may still be waiting on a prefetch. Fast hits clear the timer before it fires.
      const epoch = this.epoch, owner = snapOwner();
      const late = setTimeout(() => { if (t === TTS.token && epoch === this.epoch) this.note('正在准备朗读…'); }, 600);
      let u = null, err = null;
      try { u = await this.slow(this.url(text, o)); } catch (e) { err = e; }
      clearTimeout(late);
      if (t !== TTS.token || epoch !== this.epoch) return;  // stopped, or something else spoke, while the sentence was being made
      this.note('');
      if (this.sharedOwnerChanged(epoch, owner, o.pack)) return;
      if (!u) {
        const repeated = this.told.has((err && err.code) || 'other');
        const line = this.why(err);
        if (!window.FlowApp && TTS.ok === false) {
          if (repeated) toast(line);
          return;
        }
        TTS.browser(text, onend, o.onword, null, null, o.rate);
        return;
      }
      if (o.onstart) o.onstart();  // 口语等待 (46-speak.js): the moment the voice begins
      CLIP.play(u, 0, 1e6, text, () => { this.active = false; if (onend) onend(); }, null, { url: u, from: 0, to: Infinity, title: o.title ? zhEn(o.title) : zhEn('语流', 'Flow'), rate: o.rate });  // the lock screen: in the page's language
      this.active = true; TTS.token = t;  // CLIP.play stops the browser voice (a new token); keep this one current
    },
  };
  // Words of one sentence as spans that know their character offset, so boundary events can light them up.
  function wordSpans(sentence, cls, extra) {
    let html = '', off = 0;
    sentence.split(/([A-Za-z]+(?:'[A-Za-z]+)?)/).forEach((part, k) => {
      if (k % 2 === 0) html += esc(part).replace(/\n/g, '<br>');  // a line break the text keeps (an email's 「Hi …,」 line)
      else html += `<span class="${cls(part)}" data-c="${off}" data-w="${esc(part)}"${extra || ''}>${esc(part)}</span>`;
      off += part.length;
    });
    return html;
  }
  function lightWord(container, charIndex) {
    let cur = null;
    container.querySelectorAll('[data-c]').forEach(el => { if (Number(el.dataset.c) <= charIndex) cur = el; });
    container.querySelectorAll('.cur').forEach(el => el.classList.remove('cur'));
    if (cur) cur.classList.add('cur');
  }

  /* ---------- two lines for audio: this server first (fastest from mainland China), then the media domain ---------- */
  // S.home.session.media = {base: '<media domain>/audio', version} when the server keeps audio in R2 (flow/media.py).
  function mediaAlt(url) {
    const m = S.home && S.home.session && S.home.session.media;
    // server-voice files, a learner's own articles' voice (private: never asked of another host) and word clips (.aac, cut
    // by this server from a sprite) are not in R2
    if (navigator.onLine === false || !m || !m.base || !/^\/audio\//.test(url || '') || /^\/audio\/(tts|own)\//.test(url) || /\.aac(\?|$)/.test(url)) return '';
    return `${m.base}/${url.split('?')[0].slice(7).replace(/\.mp4$/, '.m4a')}?v=${encodeURIComponent(m.version)}`;
  }
  const mainDown = () => Date.now() - (S.mediaMainDown || 0) < 120000;  // after a failure, the other line for 2 minutes
  // Include the JSON body in the deadline. A service worker may outlive an abort.
  async function timingRequest(url, ms) {
    const controller = new AbortController();
    let timer;
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => {
        reject(new Error('no audio timing'));
        controller.abort();
      }, ms);
    });
    try {
      const read = fetch(url, { signal: controller.signal }).then(r => {
        if (!r.ok) throw new Error('no audio timing');
        return r.json();
      });
      return await Promise.race([read, deadline]);
    } finally { clearTimeout(timer); }
  }
  async function mediaJSON(url) {
    const alt = mediaAlt(url);
    const tryBoth = alt && !mainDown();
    if (!alt || tryBoth) {
      try { return await timingRequest(url, alt ? 4000 : 8000); }
      catch (e) {
        if (!alt || navigator.onLine === false) throw new Error('no audio timing');
        S.mediaMainDown = Date.now();
      }
    }
    return timingRequest(alt, tryBoth ? 4000 : 8000);
  }
  // Point an <audio> at this server; if it fails, or waits more than 8 s while playing, switch once to the media
  // domain, keeping the position and whether it was playing (a.dataset.want).
  function mediaSrc(a, url) {
    const alt = mediaAlt(url);
    a.dataset.src = url; a.dataset.alt = alt; a.dataset.line = alt && mainDown() ? 'alt' : 'main';
    if (!a.dataset.armed) {
      a.dataset.armed = '1';
      a.addEventListener('error', () => mediaSwap(a));
      a.addEventListener('waiting', () => { clearTimeout(a.stallTimer); a.stallTimer = setTimeout(() => mediaSwap(a), 8000); });
      a.addEventListener('playing', () => clearTimeout(a.stallTimer));
      a.addEventListener('pause', () => clearTimeout(a.stallTimer));
    }
    a.preload = 'auto'; a.src = a.dataset.line === 'alt' ? alt : PRELOAD.url(url);  // this server: the preloaded copy if there is one
  }
  function mediaSwap(a) {
    clearTimeout(a.stallTimer);
    if (!a.dataset.alt || a.dataset.line === 'alt') return false;
    S.mediaMainDown = Date.now();
    // where it was; a file that failed before it loaded starts where it was asked to (a._from: a clip, a sentence)
    const at = a.readyState ? a.currentTime || 0 : a._from || 0, play = a.dataset.want === '1';
    a.dataset.line = 'alt'; a.src = a.dataset.alt; a.load();
    a.addEventListener('loadedmetadata', () => { try { a.currentTime = at; } catch (e) { /* not seekable yet */ } if (play) a.play().catch(() => {}); }, { once: true });
    return true;
  }
  // Both lines failed (or there is only one): nothing more to try for this file.
  const mediaGaveUp = a => !a.dataset.alt || a.dataset.line === 'alt';
  // Recordings and word sounds are AAC (.mp4, .m4a, .aac). A device that cannot decode it (a Linux desktop without its
  // codec, 语流 C3, 2026-11-25) has them read sentence by sentence in AI 朗读 instead, and is told why once, rather than
  // 「音频暂时没加载出来，稍后再点一次」 for a file that can never play there.
  // Only the question with the codec tells: a browser answers 「audio/mp4」 from the container alone (WebKitGTK says
  // 'maybe' with just GStreamer's mp4 demuxer and no AAC decoder, C3), so that one says nothing.
  let AAC = (() => {
    try { return document.createElement('audio').canPlayType('audio/mp4; codecs="mp4a.40.2"') !== ''; }
    catch (e) { return true; }
  })();
  let aacTold = false;
  function noAac() {
    if (aacTold) return; aacTold = true;
    noteIssue('audio', '这台设备放不了 AAC 录音', '');
    toast(SV.on() ? '这台设备放不了录音的格式，改用 AI 朗读一句一句读' : '这台设备放不了录音的格式，先用浏览器的声音读');
  }

  /* ---------- narration: pre-generated Kokoro audio + timings (sentence exact, words estimated) ---------- */
  const NAR = {
    audio: new Audio(), meta: null, key: '', raf: 0, stopAt: null, onTick: null, onEnd: null, aac: AAC, speed: 1,
    // speed 0.75 or 0.6: the slower reading of the same text, in the voice's own recording (内测版: /audio/s075/…, s060/…)
    // and played at 1×; 1 (the default): the normal recording
    eff() { return this.speed !== 1 ? 1 : TTS.rate; },  // the rate the player applies
    async load(id, voice, version, speed) {
      if (!AAC) { noAac(); return false; }
      const load = this.loading = {};
      let sp = speed === 0.75 || speed === 0.6 ? speed : 1;
      const base = `/${voice}/${encodeURIComponent(id)}`;
      const files = rate => {
        const pre = rate === 0.75 ? '/s075' : rate === 0.6 ? '/s060' : '';
        return ['json', 'mp4'].map(ext => `/audio${pre}${base}.${ext}?v=${version}`);
      };
      // A slow timing file can outlive its recording. Offline, use the complete normal
      // pair at the requested playback rate instead of mixing timings or asking for speech.
      if (sp !== 1 && navigator.onLine === false && navigator.serviceWorker && navigator.serviceWorker.controller) {
        try {
          const slow = files(sp);
          const missing = await offMissing(slow);
          if (missing.some(u => !PRELOAD.done.has(u)) && !(await offMissing(files(1))).length) sp = 1;
        } catch (e) { /* unavailable Cache Storage: let the player try its usual source */ }
        if (this.loading !== load) return false;
      }
      const key = voice + '/' + id + '@' + version + (sp === 1 ? '' : '@' + sp);
      if (this.key === key && this.meta) return true;
      const [timing, net] = files(sp);
      this.stop();
      try {
        const meta = await mediaJSON(timing);
        if (this.loading !== load) return false;  // a later voice, rate or material owns the player
        this.meta = meta; this.key = key; this.speed = sp; this.net = net;
        mediaSrc(this.audio, net);  // the copy in memory, when it was preloaded
        PRELOAD.warm(net).then(b => { if (b && this.net === net && this.audio.paused && this.audio.getAttribute('src') === net) this.audio.src = b; });
        return true;
      } catch (e) { return false; }  // a failed timing request leaves the prior pair intact
    },
    play(from, to, onTick, onEnd) {
      if (!AAC) { this.onEnd = onEnd; this.noFormat(); return; }  // found out before (the file would not decode): no try
      LONG.other();
      this.stopLoop(); this.stopAt = to; this.onTick = onTick; this.onEnd = onEnd; this.paused = false;
      const a = this.audio, asked = a.src;
      this.name();
      claim(a); keepPitch(a, this.eff()); a.dataset.want = '1'; a._from = from;
      try { a.currentTime = from; } catch (e) { /* not seekable yet */ }
      // Refused (WeChat: not inside a tap): say how to hear it. A file that fails is tried on the other line first
      // (mediaSwap changes the source, and that play() is the one that counts); only when none is left, give up.
      // A source that cannot be played (NotSupportedError) is left to the 'error' listener: it tells a missing file from
      // one this device cannot decode (noFormat) before saying anything.
      a.play().catch(e => {
        if (e && e.name === 'NotAllowedError') { noSound('没有放出声音'); this.finish(); return; }
        if (a.src !== asked || !mediaGaveUp(a)) return;
        if (e && e.name === 'NotSupportedError' && !a.error) return;  // the 'error' listener comes next and decides
        this.failed();
      });
      const loop = () => {
        const t = this.audio.currentTime;
        if (this.onTick) this.onTick(t);
        if ((this.stopAt != null && t >= this.stopAt) || this.audio.ended) { this.audio.pause(); this.finish(); return; }
        this.raf = requestAnimationFrame(loop);
      };
      this.raf = requestAnimationFrame(loop);
    },
    finish() { this.stopLoop(); this.audio.dataset.want = ''; this.paused = false; MS.release('nar'); const cb = this.onEnd; this.onEnd = null; this.onTick = null; if (cb) cb(); },
    // the lock screen and the Dynamic Island: 「语流 · 标题」, play/pause, and previous/next sentence while a whole text plays
    name() {
      const id = (this.key.split('/')[1] || '').split('@')[0]; let m = null;
      try { m = MAT[id]; } catch (e) { /* the study page's cache (20-study.js) */ }
      // 上一句 / 下一句 on the lock screen and a headset: a recording read straight through moves itself; read sentence by
      // sentence (单句循环, 每句 N 遍, a pause after each) the whole text moves
      const through = this.stopAt == null, bySentence = !through && LONG.self && LONG.r && LONG.r.nm;
      MS.claim('nar', zhEn('语流 · ' + ((m && m.title) || '朗读')), {
        play: () => this.resume(), pause: () => this.audio.pause(), stop: () => { this.stop(); MINI.end(); },
        previoustrack: through ? () => this.step(-1) : bySentence ? () => LONG.step(this.audio.currentTime - this.audio._from > 1.5 ? 0 : -1) : null,
        nexttrack: through ? () => this.step(1) : bySentence ? () => LONG.step(1) : null });
    },
    resume() { if (this.audio.dataset.want === '1') this.audio.play().catch(() => {}); },
    // previous / next sentence of a whole text (the page follows: onTick lights the sentence playing)
    step(d) {
      if (this.stopAt != null || !this.meta) return;
      const ss = this.meta.sentences, t = this.audio.currentTime;
      let i = ss.findIndex(x => t < x.e + 0.25); if (i < 0) i = ss.length - 1;
      if (d < 0 && t - ss[i].s > 1.5) d = 0;  // well into a sentence: back to its start first, as players do
      const j = Math.max(0, Math.min(ss.length - 1, i + d));
      try { this.audio.currentTime = ss[j].s; } catch (e) { /* not seekable yet */ }
    },
    gaveUp() { if (!this.raf && !this.onEnd) return; noteIssue('audio', '全文录音没加载出来', this.net ? this.net.split('?')[0] : ''); toast('音频暂时没加载出来，稍后再点一次'); this.finish(); },
    // Both lines failed: a file this device cannot decode (「not supported」 with the file there: noFormat), or one that
    // did not come (gaveUp). 「not supported」 is also what a missing file says, so the server is asked first.
    failed() {
      const e = this.audio.error, net = this.net;
      if (e && e.code === 4 && net && AAC) { fetch(net, { method: 'HEAD', credentials: 'same-origin' }).then(r => (r.ok ? this.noFormat() : this.gaveUp()), () => this.gaveUp()); return; }
      this.gaveUp();
    },
    // The file came (the server has it) and still would not play: this device cannot decode it, whatever canPlayType
    // said. From now on as with no AAC (NAR.load says no recording), and a whole text playing goes on sentence by sentence.
    noFormat() {
      AAC = false; this.aac = false; noAac();
      const r = LONG.r;
      if (r && r.nm && this.onEnd) { this.stopLoop(); this.audio.dataset.want = ''; this.onEnd = null; this.onTick = null; r.nm = null; r.cont = false; r.at = null; LONG.go(); return; }
      this.finish();
    },
    stopLoop() { cancelAnimationFrame(this.raf); this.raf = 0; },
    stop() { this.stopLoop(); this.audio.dataset.want = ''; this.paused = false; MS.release('nar'); this.onEnd = null; this.onTick = null; try { this.audio.pause(); } catch (e) { /* ignore */ } },
    // -> [sentence index, char offset of the current word] at time t
    locate(t) {
      const ss = this.meta.sentences; let si = -1;
      for (let i = 0; i < ss.length; i++) { if (t >= ss[i].s - 0.02 && t < ss[i].e + 0.25) { si = i; break; } if (t < ss[i].s) break; }
      if (si < 0) return [-1, null];
      let wc = null; for (const w of ss[si].w) { if (t >= w[1]) wc = w[0]; else break; }
      return [si, wc];
    },
  };
  NAR.audio.addEventListener('error', () => { if (mediaGaveUp(NAR.audio)) NAR.failed(); });
  // Paused by something other than the page (a call, the lock screen, another app's sound): the page says so (MINI:
  // 已暂停 and 继续) instead of showing it still playing; playing again (继续, the lock screen) takes it back.
  NAR.audio.addEventListener('pause', () => {
    const a = NAR.audio; if (a.dataset.want !== '1' || a.ended || (NAR.stopAt != null && a.currentTime >= NAR.stopAt)) return;
    NAR.paused = true; MS.state('paused');
    if (LONG.nar()) LONG.held(); else MINI.pause(true, () => NAR.resume());
  });
  NAR.audio.addEventListener('play', () => {
    if (!NAR.paused || NAR.audio.dataset.want !== '1') return;
    NAR.paused = false; NAR.name();
    if (LONG.nar()) LONG.going(); else MINI.pause(false);
  });
  function lightAt(container, charOffset) {
    container.querySelectorAll('.cur').forEach(el => el.classList.remove('cur'));
    if (charOffset == null) return;
    const el = container.querySelector(`[data-c="${charOffset}"]`); if (el) el.classList.add('cur');
  }
  /* ---------- what the lock screen and the Dynamic Island show while 语流 makes a sound (navigator.mediaSession) ---------- */
  // One owner at a time: 'nar' (a whole text, with play/pause and previous/next sentence) or 'short' (Web Audio below).
  // Without it iOS shows the page's address; with it, 「语流 · 标题」 and controls that act on the page.
  const MS = {
    owner: null, ACTIONS: ['play', 'pause', 'stop', 'previoustrack', 'nexttrack'],
    claim(owner, title, handlers) {
      this.owner = owner; const ms = navigator.mediaSession; if (!ms) return;
      // 「AI 朗读」 on the lock screen, the notification shade and a desktop's media controls too (they draw from this, not
      // the page; 《标识办法》): every voice 语流 plays is synthesized (Kokoro, CosyVoice). The same as the desktop app's #199
      try { ms.metadata = window.MediaMetadata ? new MediaMetadata({ title, artist: '语流 Flow' }) : null; } catch (e) { /* ignore */ }
      this.ACTIONS.forEach(k => { try { ms.setActionHandler(k, (handlers && handlers[k]) || null); } catch (e) { /* not supported */ } });
      this.state('playing');
    },
    state(st) { try { if (navigator.mediaSession) navigator.mediaSession.playbackState = st; } catch (e) { /* ignore */ } },
    release(owner) {
      if (this.owner !== owner) return; this.owner = null; const ms = navigator.mediaSession; if (!ms) return;
      try { ms.metadata = null; } catch (e) { /* ignore */ }
      this.ACTIONS.forEach(k => { try { ms.setActionHandler(k, null); } catch (e) { /* ignore */ } });
      this.state('none');
    },
  };

  /* ---------- short sounds on iPhones and iPads ---------- */
  // An <audio> is a media session for iOS: every play() sets one up (the Dynamic Island and Now Playing show it and take
  // it away again), and the moment that takes ate the start of a word (the owner, 2026-11-24). Two ways, both on the
  // 内测版 until the owner has tried them on an iPhone and chosen one before the next release (语流 1, 2026-11-25):
  //  - 连续 (the default): Web Audio (AUDIO, here). A buffer source starts on the context's own clock, so nothing is
  //    lost; the island shows 「语流 · 单词」 while words are being played, and goes 20 s after the last.
  //  - 标准 (我的 → 设置 → 单词读音方式, or ?audio=element in Safari): short <audio> clips cut by the server with
  //    silence in front (CLIP below). Under 0.95 s an <audio> is not shown in Now Playing: about 66% of the American
  //    and 55% of the British words are, with 0.2 s in front.
  // Neither is silenced by the ringer switch. What WebKit does (its source, read 2026-11-25):
  //  - an AudioContext alone is in the Ambient category, which the ringer switch mutes, unless navigator.audioSession.type
  //    is 'playback' (or 'play-and-record'); under those it is eligible for Now Playing (AudioContext::isNowPlayingEligible)
  //    while it runs, so it is named 「语流」 (MS) and suspended 20 s after the last sound;
  //  - an <audio> shorter than 0.95 s is never shown in Now Playing (MediaElementSession, YouveGotMailDuration);
  //  - setting the type is refused where the page may not use the microphone: then this player is not used, and the
  //    short <audio> clips below are (the ringer switch does not mute those);
  //  - iOS 26 home-screen apps: a context may stay silent after the app comes back (WebKit bug 291892): it is closed when
  //    the page is hidden and made again for the next sound.
  const WORD_CLIPS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  (() => {  // switches for trying in Safari: ?audio=element|compat|auto|webaudio, ?lead=0.05–0.4|auto (silence before a word)
    const q = location.search, a = /[?&]audio=(webaudio|element|compat|auto)\b/.exec(q), l = /[?&]lead=([\d.]+|auto)\b/.exec(q);
    if (a) save('flow-audio', a[1] === 'element' || a[1] === 'compat' ? 'compat' : null);
    if (l) save('flow-lead', l[1] === 'auto' ? null : Number(l[1]));
  })();
  // the silence in front of a cut clip: long enough for an iPhone to wake its sound, short enough that most words stay
  // under 0.95 s (word_clip.LEAD; with 0.2 s, 66% of the American and 55% of the British words do)
  // (我的 → 设置 → 单词读音方式 sets it too; read at each play, so a change counts at once)
  const LEADS = [0.1, 0.15, 0.2, 0.25, 0.3], LEAD_DEFAULT = 0.2;
  const clipLead = () => (v => (v >= 0.05 && v <= 0.4 ? v : LEAD_DEFAULT))(Number(load('flow-lead')));
  const AUDIO = {
    ctx: null, src: null, done: null, own: null, token: 0, bufs: new Map(), idle: 0, off: false,
    AC: window.AudioContext || window.webkitAudioContext,
    // not while the page is hidden (the screen locked): the context is closed then (below), and an <audio> plays on there
    // (继续 on the lock screen for a whole text read sentence by sentence)
    usable() { return WORD_CLIPS && !!this.AC && !!navigator.audioSession && !this.off && this.mode() !== 'compat' && document.visibilityState !== 'hidden'; },
    // 我的 → 设置 → 单词读音方式 (iPhones and iPads), kept on this phone (the home-screen app has no address bar for
    // ?audio= and ?lead=, and keeps its own storage): 'auto' = 连续 (Web Audio where it works) or 'compat' = 标准 (the
    // <audio> clips), and the silence in front of a clip
    mode() { return load('flow-audio') === 'compat' ? 'compat' : 'auto'; },
    setMode(m) { save('flow-audio', m === 'compat' ? 'compat' : null); if (m === 'compat') this.drop(); this.off = false; },
    lead() { return clipLead(); },
    setLead(v) { save('flow-lead', LEADS.includes(v) && v !== LEAD_DEFAULT ? v : null); },
    LEADS, LEAD_DEFAULT,
    // The page's audio session type, for this player and for recording (语流 9): AUDIO.session('play-and-record') before
    // the microphone, AUDIO.session('playback') after. Returns the type in effect ('playback', 'play-and-record', 'auto'…),
    // or null where the browser has no navigator.audioSession (then nothing is changed). A type WebKit refuses (no
    // microphone allowed) stays as it was: compare the result with what was asked.
    session(type) {
      const as = navigator.audioSession; if (!as) return null;
      try { if (type && as.type !== type) as.type = type; } catch (e) { /* refused */ }
      return as.type || null;
    },
    context() {
      if (!this.ctx) {
        try { this.ctx = new this.AC(); } catch (e) { this.off = true; return null; }
        this.ctx.onstatechange = () => {  // a call or another app took the sound: what was playing is over (or, for a
          // whole text being read, paused: cut)
          const c = this.ctx; if (!c || !this.src || c.state === 'running') return;
          const end = this.done, cut = this.cut; this.stop(); if (cut) cut(); else if (end) end();
        };
      }
      return this.ctx;
    },
    // the first tap anywhere: the context is started once inside it (later sounds may start it outside a tap: a word
    // said when its look-up arrives), then rests, so nothing shows in the Dynamic Island until a sound plays
    wake() {
      if (!this.usable()) return;
      const c = this.context(); if (!c || c.state === 'running') return;
      c.resume().then(() => { if (!this.src && !this.own) c.suspend().catch(() => {}); }).catch(() => {});
    },
    buffer(url) {
      if (this.bufs.has(url)) { const b = this.bufs.get(url); this.bufs.delete(url); this.bufs.set(url, b); return b; }  // most recent last
      const c = this.ctx;
      const p = fetch(url).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); })
        .then(data => new Promise((ok, no) => { const q = c.decodeAudioData(data, ok, no); if (q && q.then) q.then(ok, no); }));
      p.catch(() => this.bufs.delete(url));
      this.bufs.set(url, p); while (this.bufs.size > 40) this.bufs.delete(this.bufs.keys().next().value);
      return p;
    },
    // url from `from` to `to` seconds (Infinity: to its end) at `rate`. onend when it is over; onfail(error) when it
    // cannot (the caller then plays it the old way). False at once when this player is not to be used here.
    // own: a second slot that does not stop the first (the learner's recording after the original).
    play(url, from, to, rate, onend, onfail, title, own, cut) {
      // 语速 other than 1×: not here. A buffer source's playbackRate moves the pitch with the speed (a slowed voice came
      // out low and muffled, the user 2026-12-01); the <audio> path keeps the pitch
      if (!this.usable() || (rate && rate !== 1)) return false;
      if (this.session('playback') !== 'playback') { this.off = true; return false; }  // refused: the ringer switch would mute it
      const c = this.context(); if (!c) return false;
      if (!own) this.stop();
      const t = own ? 0 : ++this.token;
      clearTimeout(this.idle);
      if (c.state !== 'running') c.resume().catch(() => {});
      MS.claim('short', zhEn(title || '语流'), { pause: () => this.halt(), stop: () => this.halt() });
      this.buffer(url).then(buf => {
        if (!own && t !== this.token) return;
        const s = c.createBufferSource(); s.buffer = buf; s.playbackRate.value = rate || 1; s.connect(c.destination);
        const start = Math.max(0, from || 0), end = Math.min(buf.duration, to === Infinity || to == null ? buf.duration : to);
        s.onended = () => {
          if (own ? this.own !== s : this.src !== s) return;
          if (own) this.own = null; else { this.src = null; this.done = null; }
          this.rest(); if (onend) onend();
        };
        if (own) { if (this.own) { this.own.onended = null; try { this.own.stop(); } catch (e) { /* ignore */ } } this.own = s; } else { this.src = s; this.done = onend; this.cut = cut || null; }
        s.start(c.currentTime + 0.03, start, Math.max(0.01, end - start));
        // a context that would not run (refused outside a tap, or broken): the old way, once
        setTimeout(() => { if ((own ? this.own : this.src) === s && c.state !== 'running') { if (own) this.own = null; else this.stop(); if (onfail) onfail(new Error('not running')); } }, 1500);
      }).catch(e => { if ((own || t === this.token) && onfail) onfail(e); });
      return true;
    },
    stop() { this.token++; const s = this.src; this.src = null; this.done = null; this.cut = null; if (s) { s.onended = null; try { s.stop(); } catch (e) { /* not started */ } } },
    halt() { this.stop(); if (this.own) { this.own.onended = null; try { this.own.stop(); } catch (e) { /* ignore */ } this.own = null; } this.rest(); },
    // 20 s after the last sound the context rests: WebKit takes 语流 out of Now Playing (and the Dynamic Island)
    rest() {
      clearTimeout(this.idle);
      this.idle = setTimeout(() => { if (this.src || this.own || !this.ctx) return; if (this.ctx.state === 'running') this.ctx.suspend().catch(() => {}); MS.release('short'); }, 20000);
    },
    drop() { const cut = this.src && this.cut; this.halt(); clearTimeout(this.idle); const c = this.ctx; this.ctx = null; if (c) c.close().catch(() => {}); MS.release('short'); if (cut) cut(); },
  };
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') AUDIO.drop(); });

  /* ---------- short clips: a word's pronunciation, one sentence of a narration, a sentence of the server voice ---------- */
  // On iPhones and iPads a word (and a sentence of a narration) is its own small file, cut by the server with clipLead()
  // seconds of silence in front (word_clip.py), played from its start on an <audio>: the waking of the sound happens in
  // the silence. Its source is let go when it ends, so WebKit no longer counts it for Now Playing (a page that once was
  // the Now Playing app shows even short sounds there until it has nothing left to show; a paused whole text may still
  // count, which only a phone can tell). Unless 标准 is chosen they play on AUDIO instead, where it works.
  // Elsewhere the sprite and the narration are played as before.
  const CLIP = {
    audio: new Audio(), raf: 0, metas: {}, want: null,
    accent() { return (S.voice || 'us-f').startsWith('uk') ? 'uk' : 'us'; },
    stop() { AUDIO.stop(); if (this.cancelReplay) this.cancelReplay(); cancelAnimationFrame(this.raf); this.want = null; this.audio.dataset.want = ''; try { this.audio.pause(); } catch (e) { /* not playing */ } },
    // play() is called right away, inside the tap: in-app browsers (WeChat) and iPhones refuse a play() that starts
    // later, when the file has loaded. A new file plays muted until it has jumped to the clip.
    // text: said by the browser voice if neither line can play the clip.
    // to: Infinity plays a file to its end (a word clip). fallback: [src, from, to] played instead if src fails.
    // wa: {url, from, to, title}: what AUDIO plays instead, where it is used (no url: the <audio> only).
    // wa.rate: 1 for a word or an example (TTS.word); left out, a sentence of the whole text follows 语速
    // wa.cut: called instead of onend when a call (or the page hidden) cuts the sound off: a whole text pauses there
    play(src, from, to, text, onend, fallback, wa) {
      LONG.other();
      NAR.stop(); TTS.stop(); this.stop();
      const want = this.want = { from, to, text, onend, fallback, title: wa && wa.title, cut: wa && wa.cut, onMediaError: wa && wa.onMediaError, rate: (wa && wa.rate) || TTS.rate };
      if (wa && wa.url && AUDIO.play(wa.url, wa.from, wa.to, want.rate, () => { if (this.want === want) { this.want = null; if (onend) onend(); } },
        () => { if (this.want === want) this.element(src, from, to, text, onend, fallback, want); }, wa.title, false,
        wa.cut && (() => { if (this.want === want) { this.want = null; wa.cut(); } }))) { want.wa = true; return; }
      this.element(src, from, to, text, onend, fallback, want);
    },
    element(src, from, to, text, onend, fallback, want) {
      const a = this.audio; want.src = src;  // what was asked for: the error below says why a word was not heard
      const loop = () => {
        if (this.want !== want) return;
        if (a.currentTime >= to || a.ended) { a.pause(); this.want = null; if (to === Infinity && WORD_CLIPS) { this.letGo(); MS.release('short'); } if (onend) onend(); return; }
        this.raf = requestAnimationFrame(loop);
      };
      const refused = e => { if (this.want === want && e && e.name === 'NotAllowedError') noSound('没有放出声音'); };
      claim(a); keepPitch(a, want.rate || TTS.rate); a.dataset.want = '1'; a._from = from;
      // a word longer than 0.95 s still shows in the Dynamic Island: named, not an address (metadata changes nothing else)
      if (WORD_CLIPS && want.title) MS.claim('short', want.title, { pause: () => this.stop(), stop: () => this.stop() });
      if (a.dataset.src === src && a.readyState >= 1) {
        try { a.currentTime = from; } catch (e) { /* not seekable yet */ }
        a.muted = false; a.play().catch(refused); this.raf = requestAnimationFrame(loop); return;
      }
      mediaSrc(a, src);
      if (!from && to >= 1e6) { a.muted = false; a.play().catch(refused); this.raf = requestAnimationFrame(loop); return; }  // from its start: no jump to wait for
      a.muted = true;
      a.addEventListener('loadedmetadata', () => { if (this.want === want) { try { a.currentTime = from; } catch (e) { /* ignore */ } } }, { once: true });
      a.addEventListener('seeked', () => { if (this.want !== want) return; a.muted = false; this.raf = requestAnimationFrame(loop); }, { once: true });
      a.play().catch(refused);
    },
    letGo() { const a = this.audio; a.dataset.src = ''; a.removeAttribute('src'); try { a.load(); } catch (e) { /* ignore */ } },
    // c: {text, audio: {us: [sprite, start, end], uk: [...]}}; falls back to the browser voice
    word(c) {
      const au = c.audio || {}, ac = au[this.accent()] ? this.accent() : au.us ? 'us' : au.uk ? 'uk' : null;
      if (!ac || !AAC) { if (ac) noAac(); TTS.word(c.text); return; }  // no recording, or none this device can play
      const w = au[ac], sprite = `/audio/words/${ac}/${w[0]}.mp4`, clip = this.wordSrc(c);
      if (WORD_CLIPS) this.play(clip, 0, Infinity, c.text, null, [sprite, w[1], w[2]], { url: clip, from: clipLead() - 0.02, to: clipLead() + w[2] - w[1] + 0.04, title: zhEn('语流 · 单词', 'Flow · Words'), rate: 1 });
      else this.play(sprite, w[1], w[2], c.text, null, null, { rate: 1 });
    },
    // the file word(c) plays: the word's own clip on an iPhone or iPad, its sprite elsewhere (prefetched by the review)
    wordSrc(c) {
      const au = (c && c.audio) || {}, ac = au[this.accent()] ? this.accent() : au.us ? 'us' : au.uk ? 'uk' : null;
      if (!ac) return null;
      const w = au[ac];
      return WORD_CLIPS ? `/audio/words/${ac}/${w[0]}.aac?s=${w[1]}&e=${w[2]}&l=${clipLead()}` : `/audio/words/${ac}/${w[0]}.mp4`;
    },
    // ex: {pack, i, text, audio: narration version or 0}; onend when it has been said (对比回放 plays the recording then)
    async sentence(ex, onend) {
      if (!ex.audio || !AAC) { if (ex.audio) noAac(); TTS.word(ex.text, onend); return; }
      const key = S.voice + '/' + ex.pack;
      try {
        if (!this.metas[key]) this.metas[key] = await mediaJSON(`/audio/${S.voice}/${encodeURIComponent(ex.pack)}.json?v=${ex.audio}`);
        const s = this.metas[key].sentences[ex.i]; if (!s) throw new Error('no sentence');
        const base = `/audio/${S.voice}/${encodeURIComponent(ex.pack)}`, e = s.e + 0.05, cut = `${base}.aac?v=${ex.audio}&s=${s.s}&e=${e}&l=${clipLead()}`;
        const wa = { url: cut, from: clipLead() - 0.02, to: clipLead() + e - s.s + 0.02, title: zhEn('语流 · 例句', 'Flow · Example'), rate: 1 };
        if (WORD_CLIPS) this.play(cut, 0, Infinity, ex.text, onend, [`${base}.mp4?v=${ex.audio}`, s.s, e], wa);
        else this.play(`${base}.mp4?v=${ex.audio}`, s.s, e, ex.text, onend, null, { rate: 1 });
      } catch (e) { TTS.word(ex.text, onend); }
    },
    // Comparisons play after the original. Both replay modes share the cancellable Web Audio slot.
    mine(url, onend, exclusive = false) {
      // Only automatic replay owns its URL. Manual comparisons can reuse the recording.
      let audio = null, done = false;
      const finish = () => {
        if (done) return;
        done = true;
        this.cancelReplay = null;
        if (exclusive) { AUDIO.bufs.delete(url); URL.revokeObjectURL(url); }
        if (onend) onend();
      };
      if (this.cancelReplay) this.cancelReplay();
      this.cancelReplay = () => { if (audio) audio.pause(); onend = null; finish(); };
      const fallback = () => {
        if (done) return;
        audio = new Audio(url); audio.onended = audio.onerror = finish;
        audio.play().catch(finish);
      };
      if (!AUDIO.play(url, 0, Infinity, 1, finish, fallback, zhEn('语流 · 我的录音', 'Flow · My recording'), false)) fallback();
    },
  };
  // paused by something other than the page (a call) while a whole text's sentence plays: it waits there (LONG)
  CLIP.audio.addEventListener('pause', () => {
    const w = CLIP.want, a = CLIP.audio; if (!w || !w.cut || w.wa || a.dataset.want !== '1' || a.ended || a.currentTime >= w.to) return;
    CLIP.want = null; cancelAnimationFrame(CLIP.raf); a.dataset.want = ''; w.cut();
  });
  CLIP.audio.addEventListener('error', () => {
    const w = CLIP.want; if (!w || !mediaGaveUp(CLIP.audio)) return;
    if (w.fallback) { const n = CLIP.want = { ...w, fallback: null }; CLIP.element(w.fallback[0], w.fallback[1], w.fallback[2], w.text, w.onend, null, n); return; }  // no clip from the server: the sprite, as before (once)
    CLIP.stop();
    if (!w.text) return;
    // the clip and the sprite both failed: say why before the browser's voice (audio-inventory.md, 语流 9: never a
    // silent switch to a machine voice); a word has its own two lines, apart from a sentence's (SV.why: once per reason).
    // No browser voice either (WeChat): TTS.browser says how to hear it instead, and nothing is said about a voice.
    const off = navigator.onLine === false;
    if (w.onMediaError) { w.onMediaError(TTS.ok ? { code: off ? 'offline' : 'net' } : null); return; }
    if (TTS.ok) SV.why(/\/audio\/words\//.test(w.src || '')
      ? { code: off ? 'word_offline' : 'word_net', server: off ? `离线中，这个词的读音还没存到本机，先用${SYS_VOICE()}` : `网络不好，这个词的读音没加载出来，先用${SYS_VOICE()}` }
      : { code: off ? 'offline' : 'net' });
    TTS.browser(w.text, w.onend);  // not TTS.say: that may be this player again (the server voice); onend still runs (对比回放 plays the recording then)
  });
  /* ---------- preloading: the recording likely to be played next is fetched while the page is open ---------- */
  // iPhones and WeChat's browser download a recording only when it is played: on a phone network that is a second or
  // two after the tap. The recording being studied (and today's article, from 今日) is fetched in the background and kept
  // in memory as a blob: URL, so a tap plays at once. Not with Save-Data or on 2G; at most 8 recordings are kept.
  // (Word sounds are not preloaded: a word's file holds about 100 words, and the player fetches only that word's bytes.)
  const PRELOAD = {
    done: new Map(), going: new Map(), app: false,
    // Save-Data, 2G, or 语流's iOS app saving power (低电量模式, iOS 27 asking apps to do less: FlowApp 'frugal', C1):
    // nothing fetched ahead (today's texts kept offline, the next material, its recording, the next sentences)
    frugal() { const c = navigator.connection; return this.app || !!(c && (c.saveData || /(^|-)2g$/.test(c.effectiveType || ''))); },
    url(u) { return this.done.get(u) || u; },
    // Consecutive sentences share one lookahead. Defer a recent failed prefetch
    // until its neighbour shows the network is back. Never gate actual playback.
    async ahead(r, tok) {
      const misses = r.prefetchMisses || (r.prefetchMisses = new Map());
      const now = Date.now(), later = [], backoff = 10000;
      for (const [id, until] of misses) if (until <= now) misses.delete(id);
      const current = () => LONG.r === r && r.tok === tok;
      const warm = async (text, retry = false) => {
        const key = SV.key(text, r), cached = SV.urls.has(key);
        if (!retry && !cached && misses.has(key)) { later.push(text); return; }
        let u;
        try { u = await SV.url(text, r); }
        catch (e) {
          if (e.code === 'net') misses.set(key, Date.now() + backoff);
          return;
        }
        if (!current() || !u) return;
        if (!retry && misses.has(u)) { later.push(text); return; }
        if (this.frugal() || this.done.has(u)) return !cached;
        if (await this.warm(u)) return true;
        if (navigator.onLine !== false) misses.set(u, Date.now() + backoff);
      };
      const results = await Promise.all(r.texts.slice(r.i + 1, r.i + 3).map(text => warm(text)));
      if (later.length && current() && SV.on() && results.some(Boolean)) await Promise.all(later.map(text => warm(text, true)));
    },
    warm(u) {
      if (!u) return Promise.resolve(null);
      if (this.done.has(u)) return Promise.resolve(this.done.get(u));
      if (this.going.has(u)) return this.going.get(u);
      if (this.frugal()) return Promise.resolve(null);
      const p = fetch(u).then(r => (r.ok ? r.blob() : null)).then(b => {
        this.going.delete(u); if (!b || !b.size) return null;
        const blob = URL.createObjectURL(b); this.done.set(u, blob);
        for (const [old, ou] of this.done) {  // oldest first; a recording a player is using stays
          if (this.done.size <= 8) break;
          if (![NAR.audio, CLIP.audio].some(a => a.getAttribute('src') === ou)) { this.done.delete(old); URL.revokeObjectURL(ou); }
        }
        return blob;
      }).catch(() => { this.going.delete(u); return null; });
      this.going.set(u, p); return p;
    },
  };
  addEventListener('online', () => { if (LONG.r) LONG.r.prefetchMisses = null; });
  if (window.FlowApp && FlowApp.has && FlowApp.has('frugal')) {
    const take = d => { PRELOAD.app = !!(d && d.on); };
    Promise.resolve(FlowApp.call('app.frugal')).then(take, () => {});
    if (FlowApp.on) FlowApp.on('frugal', take);
  }
  // From 今日: the material most likely opened next, and its recording, so the study page opens and plays without a wait.
  async function preloadMaterial(id) {
    if (!id || MAT[id] || PRELOAD.frugal()) return;
    try {
      const path = materialPath(id), recent = watchRecent(path);
      const m = await api(path);
      if (MAT[id] || !recent()) return;
      MAT[id] = m; m._preloaded = Date.now(); snapMaterial(path, m);
      const vs = (m.audio && m.audio.voices) || [];
      if (vs.length) PRELOAD.warm(`/audio/${vs.includes(S.voice) ? S.voice : vs[0]}/${encodeURIComponent(id)}.mp4?v=${m.audio.version}`);
    } catch (e) { /* it loads when opened */ }
  }

  /* ---------- unlocking: a media element that has played once inside a tap may play later on its own ---------- */
  // WeChat's browser, iPhones and many Android in-app browsers refuse sound that does not start inside a tap, which is
  // what a play after a download is (a word's clip, a sentence after its timings, a reply read out). On the first tap
  // anywhere, both players play a moment of silence; from then on they may play when their file arrives.
  // Four samples of silence, as a blob: URL (the page's CSP allows blob: and 'self' for media, not data:).
  const SILENT = (() => {
    try { const b = atob('UklGRiwAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQgAAAAAAAAAAAAAAA=='), u = new Uint8Array(b.length);
      for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i);
      return URL.createObjectURL(new Blob([u], { type: 'audio/wav' })); } catch (e) { return ''; }
  })();
  function claim(a) { a._uses = (a._uses || 0) + 1; a.muted = false; }
  // an <audio> at the speed asked, its pitch kept (older iPhones: the prefixed name). defaultPlaybackRate too: loading a
  // new file puts playbackRate back to it
  function keepPitch(a, rate) { a.preservesPitch = true; a.webkitPreservesPitch = true; a.defaultPlaybackRate = rate; a.playbackRate = rate; }
  function unlockAudio() {
    ['touchend', 'click', 'keydown'].forEach(t => window.removeEventListener(t, unlockAudio, true));
    AUDIO.wake();
    [NAR.audio, CLIP.audio].forEach(a => {
      const own = a.getAttribute('src'), uses = a._uses || 0;
      if (!own && SILENT) a.setAttribute('src', SILENT);
      a.muted = true;
      const after = () => {
        if ((a._uses || 0) !== uses) return;  // this same tap started real playback: leave it alone
        a.pause(); a.muted = false;
        if (!own && a.getAttribute('src') === SILENT) { a.removeAttribute('src'); a.load(); }
      };
      try { const p = a.play(); if (p && p.then) p.then(after, after); else after(); } catch (e) { after(); }
    });
    if (TTS.ok) { try { const u = new SpeechSynthesisUtterance(' '); u.volume = 0; speechSynthesis.speak(u); } catch (e) { /* ignore */ } }
  }
  ['touchend', 'click', 'keydown'].forEach(t => window.addEventListener(t, unlockAudio, true));
  // Attached to the page: some Android in-app browsers lose a detached player's sound.
  addEventListener('DOMContentLoaded', () => { [NAR.audio, CLIP.audio].forEach(a => { a.hidden = true; document.body.appendChild(a); }); });
  if (document.readyState !== 'loading') [NAR.audio, CLIP.audio].forEach(a => { a.hidden = true; document.body.appendChild(a); });

  /* ---------- mini player: while a whole text plays, its control stays on screen however far the text scrolls ---------- */
  // A whole text (LONG): 暂停 / 继续, and ✕ to close it (where it was is kept). A sentence repeating: 停止. Paused from
  // outside the page (a call, the lock screen): 已暂停, and the button says 继续.
  const pauseIcon = size => `<svg width="${size || 18}" height="${size || 18}" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="5" width="4.5" height="14" rx="1.2"/><rect x="13.5" y="5" width="4.5" height="14" rx="1.2"/></svg>`;
  const stepIcon = d => `<svg viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
  const STEP_ICON = {
    prev: stepIcon('<path d="M6 5v14M19 5l-10 7 10 7z"/>'), next: stepIcon('<path d="M18 5v14M5 5l10 7-10 7z"/>'),
    loop: stepIcon('<path d="M17 3l3 3-3 3M20 6H8a4 4 0 0 0-4 4v1M7 21l-3-3 3-3M4 18h12a4 4 0 0 0 4-4v-1"/>'), x: stepIcon('<path d="M6 6l12 12M18 6L6 18"/>'),
  };
  const MINI = {
    el: null, h: null, label: '', resumeFn: null, dk: null,
    // One presentation choice per visit to a material, shared by listening and reading.
    // The bottom controls stay wired: compact mode never pauses, seeks or closes the player.
    material: '', compactChoice: null, toolbar: null, voiceAI: false,
    collapsed() { return document.body.classList.contains('mp-collapsed'); },
    studyKey() {
      const [page, encoded, step = 'listen'] = parts();
      let id = '';
      if (page === 'm' && encoded) {
        try { id = decodeURIComponent(encoded); } catch (e) { /* invalid route */ }
      }
      if (this.material !== id) { this.material = id; this.compactChoice = null; }
      if (!id || (step !== 'listen' && step !== 'read')) return false;
      const key = this.h && !this.h.repeat ? this.h.key : this.dk && this.dk.key;
      const base = step + ':' + id;
      return key === base || !!(key && key.startsWith(base + ':variant:'));
    },
    compactDefault() {
      const vv = window.visualViewport;
      const w = vv && vv.width || innerWidth, h = vv && vv.height || innerHeight;
      return h <= 500 || (w <= 360 && h <= 600);
    },
    compactButton(cls, title, icon, text) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = cls;
      if (title) { b.title = title; b.setAttribute('aria-label', title); }
      if (icon) b.innerHTML = stepIcon(`<path d="${icon}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`);
      if (text) { const span = document.createElement('span'); span.textContent = text; b.appendChild(span); }
      // Space activates this button, not 精听's page-wide playback shortcut.
      b.onkeydown = e => { if (e.key === ' ') e.stopPropagation(); };
      return b;
    },
    makeToolbar(steps) {
      const toolbar = this.toolbar = document.createElement('div');
      toolbar.className = 'mp-toolbar'; toolbar.setAttribute('role', 'group');
      toolbar.setAttribute('aria-label', zhEn('播放控制', 'Playback controls'));
      const toggle = this.compactButton('mp-compact-toggle');
      toggle.onclick = () => {
        if (!this.collapsed() || this.toolbar !== toolbar) return;
        const action = this.el.querySelector('.toggle') || this.el.querySelector('.stop');
        if (action) action.click();
      };
      const label = document.createElement('span');
      label.className = 'mp-compact-label';  // Do not announce each sentence over its audio.
      const expand = this.compactButton('mp-expand', zhEn('显示底部播放栏', 'Show bottom player'), 'M6 15l6-6 6 6', zhEn('显示播放栏', 'Show player'));
      expand.onclick = () => { this.compactChoice = false; this.syncCompact(true); };
      toolbar.append(toggle, label);
      toolbar.insertAdjacentHTML('beforeend', aiVoiceNote('AI 合成', 'span'));
      toolbar.appendChild(expand);
      steps.after(toolbar);
      if (typeof watchPlayerToolbar === 'function') watchPlayerToolbar(toolbar);
      return toolbar;
    },
    syncCompact(moveFocus = false) {
      const el = this.el, steps = this.studyKey() && el && !el.hidden && view.querySelector('.steps');
      let collapse = el && el.querySelector('.mp-collapse');
      if (steps && !collapse) {
        collapse = this.compactButton('mp-collapse', zhEn('隐藏底部播放栏', 'Hide bottom player'), 'M6 9l6 6 6-6');
        collapse.onclick = () => { this.compactChoice = true; this.syncCompact(true); };
        const top = el.querySelector('.mp-top') || el;
        top.insertBefore(collapse, top.querySelector('.stop'));
      }
      const compact = !!steps && (this.compactChoice === null ? this.compactDefault() : this.compactChoice);
      const focus = moveFocus || (compact ? el.contains(document.activeElement) : this.toolbar && this.toolbar.contains(document.activeElement));
      document.body.classList.toggle('mp-collapsed', compact);
      if (!compact) {
        if (this.toolbar) { this.toolbar.remove(); this.toolbar = null; }
        if (collapse && !steps) collapse.remove();
        else if (collapse && focus) collapse.focus({ preventScroll: true });
        return;
      }
      if (this.toolbar && this.toolbar.previousElementSibling !== steps) { this.toolbar.remove(); this.toolbar = null; }
      const toolbar = this.toolbar || this.makeToolbar(steps), toggle = toolbar.querySelector('.mp-compact-toggle');
      const paused = el.classList.contains('paused'), stop = this.h && (this.h.repeat || !this.h.toggle);
      const action = !this.h ? zhEn('播放全文', 'Play all') : stop ? zhEn('停止', 'Stop') : paused ? zhEn('继续', 'Resume') : zhEn('暂停', 'Pause');
      if (toggle.getAttribute('aria-label') !== action) {
        toggle.setAttribute('aria-label', action);
        toggle.innerHTML = (!this.h || stop || paused ? playIcon(!!stop, 16) : pauseIcon(16)) + `<span>${action}</span>`;
      }
      const label = toolbar.querySelector('.mp-compact-label'), position = el.querySelector('.pos, .lbl');
      const loop = el.querySelector('.mp-top .one:not([hidden])');
      // The compact button already says Resume. Keep the sentence visible while the hidden bar says Paused.
      const progress = paused && this.h && this.h.toggle ? this.label : position && position.textContent;
      const timeout = paused && this.h && this.h.timeoutLabel && this.h.timeoutLabel();
      const text = timeout || [loop && loop.textContent, progress].filter(Boolean).map(t => zhEn(t)).join(' · ');
      if (label.textContent !== text) label.textContent = text;
      const note = toolbar.querySelector('.ai-voice-note'); if (note) note.hidden = !this.voiceAI;
      if (focus) toggle.focus({ preventScroll: true });
    },
    box() {
      if (!this.el) { this.el = document.createElement('div'); this.el.className = 'mini-player'; this.el.setAttribute('role', 'region'); this.el.setAttribute('aria-label', '播放控制'); document.body.appendChild(this.el); }
      this.el.classList.toggle('docked', !!this.dk); this.el.classList.toggle('two', !!this.dk); document.body.classList.toggle('docked', !!this.dk);
      return this.el;
    },
    // 精听 (the user's pick of 语流 B9's design, 2026-11-25): with nothing playing the bar stays above the tabs with the
    // page's start button (#playAll, 「播放全文」 or 「从第 N 句继续」), 「AI 合成」 and the speed; playing, it is the usual
    // player, its 暂停 / 继续 still #playAll for that text. dk: {key, ai, paint(), play(), rate()}. Other pages: only while playing.
    dock(dk) { this.dk = dk; if (!this.h) this.idle(); else this.box(); NATIVE.adopt(); },  // the app playing this text: taken back
    undock() { this.dk = null; document.body.classList.remove('docked'); if (this.el) this.el.classList.remove('docked', 'two'); if (!this.h) this.hide(); },
    // 👁 (盲听) by the speed while nothing plays (B9's r36 audit F1: it had a row of its own above the sentences)
    eye() { const on = !!(this.dk && this.dk.blind && this.dk.blind.on()); return `<button type="button" class="eye${on ? ' on' : ''}" id="blind" aria-pressed="${on}" title="盲听：先只听不看" aria-label="盲听">${ICON.eye}</button>`; },
    // 精听's bar, two rows, the same places playing or not (the user's pick, 2026-12-01): where it is, 「AI 合成」 and ✕ /
    // a line to drag, sentence by sentence / 1×, 上一句, the big play button, 下一句, 单句循环, 👁. dk.steps: {n, prev(),
    // next(), seek(i), drag(i), loop()}
    frame(playing) {
      const dk = this.dk, b = (cls, id, label, inner) => `<button type="button" class="${cls}"${id ? ` id="${id}"` : ''} aria-label="${label}" title="${label}">${inner}</button>`;
      return `<div class="mp-top"><span class="pos${playing ? ' lbl' : ''}"></span><span class="one" hidden>单句循环</span>${aiVoiceNote('AI 合成', 'span')}`
        + (playing ? b('stop close', '', '关闭播放（记住读到哪里）', STEP_ICON.x) : '') + '</div>'
        + `<input type="range" class="mp-seek" min="0" max="${Math.max(0, dk.steps.n - 1)}" step="1" value="0" aria-label="播放进度（按句）">`
        + '<div class="mp-row"><button type="button" class="speed-set" aria-label="播放设置：语速、每句几遍、句后停顿"></button>'
        + b('step', 'mpPrev', '上一句', STEP_ICON.prev) + '<button type="button" class="toggle" id="playAll"></button>' + b('step', 'mpNext', '下一句', STEP_ICON.next)
        + b('step one-loop', 'mpLoop', '单句循环', STEP_ICON.loop) + (dk.blind ? this.eye() : '') + '</div>';
    },
    wire(el) {
      const dk = this.dk, st = dk.steps, q = s => el.querySelector(s), r = q('.mp-seek');
      q('.speed-set').onclick = () => dk.rate();
      q('#mpPrev').onclick = () => st.prev(); q('#mpNext').onclick = () => st.next(); q('#mpLoop').onclick = () => st.loop();
      r.oninput = () => { r.dataset.drag = '1'; st.drag(Number(r.value)); };
      r.onchange = () => { delete r.dataset.drag; st.seek(Number(r.value)); };
      if (dk.blind) q('#blind').onclick = () => dk.blind.toggle();
    },
    idle() {
      const dk = this.dk, el = this.box();
      el.innerHTML = this.frame(false);
      el.querySelector('#playAll').onclick = () => dk.play();
      this.wire(el);
      el.classList.remove('paused'); el.classList.add('idle'); el.hidden = false; document.body.classList.add('playing');
      this.ai(typeof dk.ai === 'function' ? dk.ai() : !!dk.ai);
      dk.paint(); this.syncCompact();
    },
    show(label, h) {
      if (typeof h === 'function') h = { stop: h };
      this.h = h; this.label = label; this.resumeFn = null;
      const el = this.box(), mine = !!(this.dk && h.key && h.key === this.dk.key), again = !!(this.dk && h.repeat);  // again: 精听's one sentence repeating
      el.classList.toggle('two', !!this.dk && (mine || again));
      el.innerHTML = (mine && h.toggle) || again ? this.frame(true) : `<span class="eq" aria-hidden="true"><i></i><i></i><i></i></span><span class="lbl"></span>${aiVoiceNote('AI 合成', 'span')}`
        + (h.toggle ? `<button type="button" class="toggle"></button><button type="button" class="stop close" aria-label="关闭播放（记住读到哪里）">✕</button>`
          : `<button type="button" class="stop">${playIcon(true, 15)}<span>停止</span></button>`);
      el.querySelector('.lbl').textContent = label;
      el.querySelector('.stop').onclick = () => { const st = this.h && this.h.stop; this.hide(); if (st) st(); };
      if (h.toggle) el.querySelector('.toggle').onclick = () => this.h.toggle();
      if (again) el.querySelector('#playAll').onclick = () => el.querySelector('.stop').click();
      if ((mine && h.toggle) || again) this.wire(el);
      el.classList.remove('paused', 'idle'); el.hidden = false; document.body.classList.add('playing');
      this.ai(h.ai !== false);
      this.paint();
      if (mine || again) this.dk.paint();
    },
    paint() {
      if (!this.el || this.el.hidden || !this.h) return;
      const on = this.el.classList.contains('paused'), t = this.el.querySelector('.toggle'), lbl = this.el.querySelector('.lbl'), text = on ? (this.h.timeoutLabel && this.h.timeoutLabel()) || '已暂停' : this.label;
      lbl.textContent = text; this.syncCompact();
      if (t && this.h.repeat) { t.innerHTML = `${playIcon(true, 15)}<span>停止</span>`; t.classList.remove('resume'); t.setAttribute('aria-label', '停止'); return; }
      if (t) { t.innerHTML = on ? `${playIcon(false, 15)}<span>继续</span>` : `${pauseIcon(15)}<span>暂停</span>`; t.classList.toggle('resume', on); t.setAttribute('aria-label', on ? '继续' : '暂停'); }
      let b = this.el.querySelector('.resume:not(.toggle)');
      if (!t && on && !b) { b = document.createElement('button'); b.type = 'button'; b.className = 'resume'; b.innerHTML = `${playIcon(false, 15)}<span>继续</span>`; this.el.insertBefore(b, this.el.querySelector('.stop')); }
      if (b) { if (!t && on) b.onclick = () => { if (this.resumeFn) this.resumeFn(); }; else b.remove(); }
    },
    update(label) { this.label = label; this.paint(); },
    // 「AI 合成」 follows the voice really heard: 语流's own (a recording, AI 朗读) or, fallen back, the browser's (B9, 2026-11-25)
    ai(on) {
      this.voiceAI = !!on;
      for (const root of [this.el, this.toolbar]) {
        const n = root && root.querySelector('.ai-voice-note'); if (n) n.hidden = !on;
      }
    },
    paused(on) { if (this.el && !this.el.hidden && this.h) { this.el.classList.toggle('paused', !!on); this.paint(); } },
    // a recording paused from outside, with no whole text around it: 已暂停, and 继续 calls resume
    pause(on, resume) { if (!this.el || this.el.hidden || !this.h) return; this.resumeFn = resume || null; this.paused(on); },
    // stopped: 精听's bar goes back to its start button; anywhere else the bar goes
    hide() {
      this.h = null;
      if (this.dk) { this.idle(); return; }
      if (this.el) { this.el.hidden = true; this.el.classList.remove('paused', 'idle'); } document.body.classList.remove('playing');
      this.syncCompact();
    },
    end() { const b = this.el && !this.el.hidden && this.el.querySelector('.stop'); if (b) b.click(); },
  };

  addEventListener('hashchange', () => MINI.syncCompact());
  addEventListener('resize', () => MINI.syncCompact());
  if (window.visualViewport) window.visualViewport.addEventListener('resize', () => MINI.syncCompact());

  /* ---------- where a whole text was left: per text and per page (听 / 读), on this phone for 30 days ---------- */
  const PROG = {
    // No owner can be established for the old shared flow-progress map. Never import it.
    get KEY() { return 'flow-progress:' + snapOwner(); }, DAYS: 30, MAX: 100,
    all() { const o = load(this.KEY) || {}, cut = Date.now() - this.DAYS * 864e5; for (const k of Object.keys(o)) if (!o[k] || !(o[k].at > cut)) delete o[k]; return o; },
    get(k) { return (k && this.all()[k]) || null; },
    // the sentence to go on from, when it is not the first and the text still has it
    at(k, n) { const p = this.get(k); return p && p.i > 0 && p.i < n ? p.i : 0; },
    set(k, i) {
      if (!k) return; const o = this.all(); if (i > 0) o[k] = { i, at: Date.now() }; else delete o[k];
      const ks = Object.keys(o); if (ks.length > this.MAX) ks.sort((x, y) => o[x].at - o[y].at).slice(0, ks.length - this.MAX).forEach(x => delete o[x]);
      save(this.KEY, o);
    },
    clear(k) { if (k) { const o = this.all(); delete o[k]; save(this.KEY, o); } },
  };

  /* ---------- in 语流's iOS app the app plays a whole text (ios/README.md, 「网页和 App 之间的桥」) ---------- */
  // window.FlowApp is there only inside the app (Safari, the home-screen app and WeChat do as before). LONG keeps its own
  // state (where it is, MINI, PROG, onState / onWord) and the app plays: on with the screen locked and while this page
  // sleeps, the lock screen's buttons, on again after a call. Its news ('audio') moves LONG along; 'audio-tick' (four a
  // second, the page in front) lights the word of a recording, smoothed between ticks.
  const NATIVE = {
    tick: null, raf: 0, sent: '', lone: null, last: null, watcher: null,
    on() { return !!(window.FlowApp && FlowApp.has && FlowApp.has('audio')); },
    owner: null, generation: 0,
    // The native store echoes opaque keys. Keep page keys unchanged and namespace only at the bridge.
    wire(key) { return key ? 'v2:' + snapOwner() + ':' + key : ''; },
    receive(method, d) {
      if (!d || typeof d.key !== 'string' || this.owner !== snapOwner()) return;
      if (!d.key) {  // a listening assessment has no saved position
        if (LONG.of('')) this[method](d);
        return;
      }
      const prefix = 'v2:' + this.owner + ':';
      if (d.key.startsWith(prefix)) this[method]({ ...d, key: d.key.slice(prefix.length) });
    },
    reset() {
      this.generation++; this.owner = null;
      const orphan = this.lone;
      this.watcher = this.last = this.tick = this.lone = null;
      this.sent = ''; cancelAnimationFrame(this.raf);
      if (LONG.r) LONG.stop();
      else if (orphan) { MINI.hide(); FlowApp.audio.stop().catch(() => {}); }
    },
    session() {
      const owner = snapOwner();
      if (owner === this.owner) return;
      if (this.owner !== null || (LONG.r && LONG.r.owner !== owner) || (this.watcher && this.watcher.owner !== owner)) this.reset();
      this.owner = owner;
      if (!this.on() || LONG.r) return;
      const generation = this.generation;
      FlowApp.audio.state().then(d => {
        if (generation === this.generation && !LONG.r && d && d.state !== 'idle') this.receive('news', d);
      }, () => {});
    },
    // 复读 (times, the pause after each sentence) and 语速, as the page has them now (docs/native-bridge.md §3 set)
    knobs(r) { return { rep: r.rep ? r.rep() : 1, gap: r.texts.map((_, k) => (r.gap ? r.gap(k) : 0)), rate: TTS.rate || 1 }; },
    // changed while the app plays (a 复读 or 语速 chip, or meanwhile): the app gets them at once
    retune(force) {
      const r = LONG.r; if (!r || !r.native) return;
      const k = JSON.stringify(this.knobs(r));
      if (force || k !== this.sent) { this.sent = k; FlowApp.audio.set(this.knobs(r)).catch(() => {}); }
    },
    // The app's own 语速 and 单句循环, changed on the lock screen (iOS 27, 语流 C1's #335: rate, rep and loop in 'audio' and
    // state(), why 'remote'): the page takes them, its chips follow, and nothing is pushed back (a forced set put 1× back).
    // 单句循环 there is rep 0 with loop; turned off, the app sends the page's own back. An older app sends none: false.
    takeKnobs(d, r) {
      if (!d || typeof d.rate !== 'number' || !(d.rate > 0)) return false;
      if (d.rate !== TTS.rate) { TTS.rate = d.rate; save('flow-next-rate', TTS.rate); NAR.audio.playbackRate = NAR.eff(); }
      if (typeof d.rep === 'number' && d.rep >= 0 && r.setRep) r.setRep(d.rep);
      this.sent = JSON.stringify(this.knobs(r));
      if (r.onKnobs) r.onKnobs();
      return true;
    },
    start(r) {
      if (r.owner !== snapOwner()) return;
      const d = this.last;
      if (this.lone === r.key && d && d.key === r.key && d.state !== 'idle') {
        // this page loaded again while the app went on with this very text: take it back where the app is, no new start
        // (r.auto: 精听 took it back by itself, MINI.dock / adopt: a paused text stays paused; a tap on 继续 resumes it)
        const keep = !!r.auto && d.state === 'paused';
        this.lone = null; if (typeof d.i === 'number') r.i = d.i; r.state = d.state === 'paused' && !keep ? 'playing' : d.state; r.note = '';
        if (d.state === 'paused' && !keep) FlowApp.audio.resume().catch(() => {});
        MINI.paused(keep); if (!this.takeKnobs(d, r)) this.retune(true); LONG.save(); LONG.emit(); this.loop(); return;  // the app's knobs, else the page's
      }
      const o = { key: this.wire(r.key), title: r.title || '', from: r.i, ...this.knobs(r) };
      if (S.csrf) o.csrf = S.csrf;
      if (r.nm) { o.src = NAR.net; o.sentences = r.nm.sentences.map(x => [x.s, x.e]); o.loop = !!r.loop; const alt = mediaAlt(NAR.net); if (alt) o.alt = alt; }
      else {  // no recording: each sentence with the address this phone already has for it (SV address book), else null (§3 items)
        const voice = r.voice || S.voice, pack = r.pack;
        o.items = r.texts.map(text => ({ text, url: (SV.kept()[SV.hash(SV.key(text, { voice, pack }))] || [])[0] || null }));
        o.voice = voice; if (pack) o.pack = pack;
      }
      this.sent = JSON.stringify(this.knobs(r));
      FlowApp.audio.play(o).then(x => { if (!(x && x.ok) && LONG.r === r) this.fail(r, x && x.message); }, () => { if (LONG.r === r) this.fail(r); });
    },
    // the app could not (a call going on): this page reads it, as in Safari
    fail(r, why) { if (r.owner !== snapOwner()) return; r.native = false; if (why) toast(why); LONG.go(); },
    news(d) {
      const r = LONG.r;
      if (!r || !r.native || d.key !== r.key) { this.orphan(d); return; }
      if (d.state === 'idle') { if (d.why === 'ended') LONG.finish(); else if (d.why !== 'user') LONG.stop(); return; }
      if (typeof d.i === 'number' && d.i !== r.i) { r.i = d.i; r.n = 0; LONG.save(); }
      // the app fell back to the phone's own voice: why, said by the page as everywhere on the site (SV.why: once a reason)
      r.state = d.state; r.note = d.fail ? SV.why(d.fail) : (d.note || ''); MINI.ai(!!r.nm || !d.fail);
      MINI.paused(d.state === 'paused');
      if (d.why === 'remote') this.takeKnobs(d, r);  // 语速 or 单句循环 changed on the lock screen
      this.retune();  // 复读 or 语速 changed on the page meanwhile
      LONG.emit(); this.loop();
    },
    // the app made a sentence this phone had no address for: kept in the SV address book (§3 audio-made), so it is
    // not made twice and the page finds it too (offline, in Safari)
    made(d) {
      const r = LONG.r;
      if (!d || !d.url || !r || !r.native || d.key !== r.key || !(d.i >= 0) || d.i >= r.texts.length) return;
      SV.keep(SV.key(r.texts[d.i], { voice: r.voice || S.voice, pack: r.pack }), d.url);
    },
    // the sentence moved on between two 'audio' news (they come with each new sentence, §3; a tick says it as well)
    ticked(d) {
      this.tick = d;
      const r = LONG.r;
      if (r && r.native && d && d.key === r.key && typeof d.i === 'number' && d.i !== r.i) { r.i = d.i; r.n = 0; LONG.save(); LONG.emit(); }
    },
    // the app's news kept on this phone too (PROG), so 「从第 N 句继续」 is where the app got to, also after this page
    // loaded again; read to the end clears it, any other stop keeps it (§3 进度)
    keep(d) {
      if (!d || !d.key) return;
      this.last = d;
      if (d.state === 'idle' && d.why === 'ended') PROG.clear(d.key); else if (typeof d.i === 'number') PROG.set(d.key, d.i);
      const w = this.watcher; if (w && w.key === d.key && !LONG.of(d.key)) w.paint();
    },
    // the page with this text's 播放全文 / 伴读 button: in the app the button says where the app got to, its stored place
    // when the page opens and its news while it plays this text without this page (loaded again meanwhile)
    follow(key, paint) {
      this.session();  // a signed-in offline snapshot may be drawn before the home request settles
      const w = this.watcher = { key, paint, owner: snapOwner() };
      this.reconcile(key).then(() => { if (this.watcher === w && w.owner === snapOwner() && !LONG.of(key)) paint(); });
    },
    // where the app got to in a text against this phone's PROG, the newer one counts (§3: the app played on while this
    // page slept, or read it to the end): true when PROG changed, so the page can say 「从第 N 句继续」 again
    reconcile(key) {
      if (!this.on() || !key) return Promise.resolve(false);
      const owner = snapOwner(), generation = this.generation;
      return Promise.resolve(FlowApp.audio.progress(this.wire(key))).then(p => {
        if (generation !== this.generation || owner !== snapOwner() || !p || !(p.at > 0)) return false;
        const mine = PROG.get(key);
        if (mine && mine.at >= p.at) return false;
        if (p.ended || !(p.i > 0)) { if (!mine) return false; PROG.clear(key); return true; }
        if (mine && mine.i === p.i) return false;
        PROG.set(key, p.i); return true;
      }, () => false);
    },
    loop() {
      cancelAnimationFrame(this.raf);
      const r = LONG.r; if (!r || !r.native || !r.nm || r.state !== 'playing' || !r.onWord) return;
      const f = () => {
        const k = this.tick; if (LONG.r !== r || r.state !== 'playing') return;
        if (k && k.key === r.key && NAR.meta === r.nm) { const [si, wc] = NAR.locate(k.t + Math.max(0, Date.now() - k.at) / 1000 * (k.rate || 1)); if (si >= 0 && si === r.i) r.onWord(si, wc); }  // only the app's sentence: an older tick never lights the one before
        this.raf = requestAnimationFrame(f);
      };
      this.raf = requestAnimationFrame(f);
    },
    // the app's text, which this page did not start, after the router hid MINI for a new page: on screen again
    reshow() { const d = this.last; if (this.owner === snapOwner() && !LONG.r && this.lone && d && d.key === this.lone && d.state !== 'idle') this.orphan(d); },
    // the app plays the very text whose 精听 page is open (loaded again, or come back to): the page takes it back by
    // itself, so its one bar is that text's player, the sentence lit; true when it did
    adopt() {
      if (this.owner !== snapOwner()) return false;
      const d = this.last, dk = MINI.dk;
      if (!dk || !dk.attach || LONG.r || !d || this.lone !== d.key || d.key !== dk.key || d.state === 'idle') return false;
      dk.attach(); return true;
    },
    // this page loaded again (a new version, iOS ended it in the background) while the app goes on: its control is back
    orphan(d) {
      this.keep(d);
      if (LONG.r) return;
      if (d.state === 'idle') { if (this.lone) { this.lone = null; MINI.hide(); } return; }
      if (MINI.dk && MINI.dk.key === d.key) { this.lone = d.key; if (this.adopt()) return; }
      const label = (d.title || '朗读') + (d.n ? ` · 第 ${d.i + 1} / ${d.n} 句` : '');
      if (this.lone !== d.key || !MINI.el || MINI.el.hidden || !MINI.h) {  // !MINI.h: 精听's idle bar is there, not the app's player
        this.lone = d.key;
        MINI.show(label, { toggle: () => (MINI.el.classList.contains('paused') ? FlowApp.audio.resume() : FlowApp.audio.pause()), stop: () => { this.lone = null; FlowApp.audio.stop(); } });
      } else MINI.update(label);
      MINI.paused(d.state === 'paused');
    },
  };
  if (NATIVE.on()) {
    // Unscoped legacy events and walk: lessons are not this player's events.
    FlowApp.on('audio', d => NATIVE.receive('news', d));
    FlowApp.on('audio-tick', d => NATIVE.receive('ticked', d));
    FlowApp.on('audio-made', d => NATIVE.receive('made', d));
  }

  /* ---------- a whole text read aloud: 听's 播放全文 and 读's 伴读 (owner, 2026-11-25) ---------- */
  // The recording (Kokoro) when there is one, straight through (or sentence by sentence when 复读 is set); otherwise the
  // server voice sentence by sentence, the next two asked for while one plays, a line while one is being made (never the
  // browser voice for being slow), and the browser voice only for a sentence the server could not give, with the reason.
  // 暂停 / 继续: a recording goes on from the second it stopped, a sentence-by-sentence reading from the start of the
  // sentence it stopped in. The same from the mini player, the lock screen and the Dynamic Island, after a call, the page
  // hidden, or another sound (a word, a recording) started meanwhile. Where it was left is kept per text and page (PROG)
  // until its end is reached: 「从第 N 句继续」. One text at a time.
  // o: {key, texts, nm (Kokoro timings, or null), pack, title, loop (sentence by sentence even with a recording),
  //     rep() (times each sentence, 0 = until stopped), gap(i) (ms after sentence i), during (see after()), label(i),
  //     onState(state, i, note) ('waiting' | 'playing' | 'paused' | 'idle'), onWord(i, charOffset | null), onDone()}
  const LONG = {
    r: null, self: false,
    of(key) { return this.r && this.r.owner === snapOwner() && this.r.key === key ? this.r : null; },
    nar() { return !!(this.r && this.r.nm && NAR.audio.dataset.want === '1'); },
    start(o, from) {
      if (NATIVE.on()) NATIVE.session();
      this.stop();
      const n = o.texts.length, r = this.r = { ...o, owner: snapOwner(), i: Math.max(0, Math.min(from || 0, n - 1)), n: 0, tok: 0, state: o.nm ? 'playing' : 'waiting', note: '', at: null };
      r.cont = !!o.nm && !o.loop;
      r.native = NATIVE.on();
      MINI.show(this.label(), { key: r.key, ai: !!(o.nm || SV.on()), toggle: () => this.toggle(), stop: () => this.stop(),
        // The detailed explanation may be above the viewport after centering a later sentence.
        timeoutLabel: () => r.batch && r.batch.timedOut && zhEn('超时', 'Timeout') + ' · ' + (r.i + 1) + '/' + r.texts.length,
      });
      if (r.native) { this.emit(); NATIVE.start(r); return; }  // 语流's iOS app plays it (NATIVE)
      if (o.nm) { this.emit(); this.go(); return; }  // inside the tap: WeChat plays a recording only when it starts there
      const epoch = SV.epoch, pack = r.pack, key = r.key, lines = r.texts.slice();
      const voice = () => r.voice || S.voice || 'us-f', requested = voice();
      r.batch = { valid: () => !SV.sharedOwnerChanged(epoch, r.owner, pack) &&
        r.pack === pack && r.key === key && voice() === requested && r.texts[r.i] === lines[r.i] };
      this.emit();
      if (this.r === r && !r.tok) this.go();
    },
    // A batch only checks existing audio. Never turn a slow check into speculative synthesis.
    prepare(r, tok) {
      const i = r.i, batch = r.batch;
      batch.timedOut = false;
      if (!batch.valid()) { this.stop(); return; }
      const cached = SV.urls.get(SV.key(r.texts[i], r));
      const hit = cached && !SV.pending.has(cached);
      if (!batch.lookup || (batch.retry && !batch.done && !hit)) {
        batch.retry = false;
        const lookup = batch.lookup = SV.have(r.texts, r);
        lookup.then(() => {
          if (batch.lookup === lookup) batch.done = true;
          else if (batch.checkHit) batch.checkHit();
        });
      }
      if (batch.done || hit) { this.sentence(tok); return; }
      if (r.state !== 'waiting') { r.state = 'waiting'; r.note = ''; this.emit(); }
      let settled = false;
      const ready = timeout => {
        if (settled || this.r !== r || r.tok !== tok || r.state === 'paused' || r.i !== i) return;
        settled = true;
        clearTimeout(r.timer);
        if (!batch.valid()) { this.stop(); return; }
        if (!timeout) { this.sentence(tok); return; }
        batch.retry = true;
        batch.timedOut = true;
        this.held();
        r.note = zhEn('朗读准备超时，点「继续」重试。', 'Audio preparation timed out. Tap Resume to retry.');
        this.emit();
      };
      // A timed-out query may fill the cache while its retry is still waiting.
      // Only the current attempt can consume that hit, through its own token checks.
      batch.checkHit = () => {
        const current = SV.urls.get(SV.key(r.texts[i], r));
        if (current && !SV.pending.has(current)) ready(false);
      };
      r.timer = setTimeout(() => ready(true), 5000);
      batch.lookup.then(() => ready(false));
      // A shared single-sentence request may finish before the batch.
      if (cached) cached.then(u => {
        if (u && SV.urls.get(SV.key(r.texts[i], r)) === cached) ready(false);
      }, () => {});
    },
    label() { const r = this.r; return r.state === 'waiting' ? `准备第 ${r.i + 1} 句…` : (r.label ? r.label(r.i) : `第 ${r.i + 1} / ${r.texts.length} 句`); },
    emit() { const r = this.r; if (!r) return; MINI.update(this.label()); if (r.onState) r.onState(r.state, r.i, r.note); },
    claim() {  // the lock screen for a sentence-by-sentence reading (a recording names itself: NAR.name)
      const r = this.r; if (!r || r.nm || r.native) return;
      MS.claim('long', '语流 · ' + (r.title || '朗读'), { play: () => this.resume(), pause: () => this.pause(), stop: () => { this.stop(); MINI.hide(); },
        previoustrack: () => this.step(-1), nexttrack: () => this.step(1) });
      if (r.state === 'paused') MS.state('paused');
    },
    // inside LONG: what it plays is not "another sound"
    own(f) { this.self = true; try { f(); } finally { this.self = false; } },
    go() {
      const r = this.r; if (!r) return;
      const tok = ++r.tok, s = r.nm && r.nm.sentences[r.i];
      if (r.cont) {
        const from = r.at != null ? r.at : s.s; r.at = null; r.state = 'playing'; this.emit();
        this.own(() => NAR.play(from, null, t => this.tick(t), () => { if (this.r === r && r.tok === tok) this.ended(); }));
        return;
      }
      if (r.nm) {
        r.state = 'playing'; MINI.ai(true); this.emit();
        this.own(() => NAR.play(s.s, s.e, t => { const [si, wc] = NAR.locate(t); if (si === r.i && r.onWord) r.onWord(si, wc); }, () => { if (this.r === r && r.tok === tok) this.after(); }));
        return;
      }
      if (r.batch) this.prepare(r, tok); else this.sentence(tok);
    },
    tick(t) {  // a recording straight through: which sentence, which word
      const r = this.r; if (!r) return;
      const [si, wc] = NAR.locate(t);
      if (si >= 0 && si !== r.i) { r.i = si; this.emit(); this.save(); }
      if (si >= 0 && r.onWord) r.onWord(si, wc);
    },
    ended() {  // the recording stopped by itself: the end, or a file that would not load (then where it was is kept)
      const r = this.r, a = NAR.audio, last = r.nm.sentences[r.nm.sentences.length - 1];
      if (a.ended || a.currentTime >= last.s) this.finish(); else this.stop();
    },
    async sentence(tok) {
      const r = this.r, i = r.i, text = r.texts[i];
      if (SV.on() && (!r.batch || r.batch.done)) PRELOAD.ahead(r, tok);
      let u = null, err = null;
      if (SV.on()) {
        const epoch = SV.epoch, owner = snapOwner();
        const late = setTimeout(() => { if (this.r === r && r.tok === tok && epoch === SV.epoch) { r.state = 'waiting'; r.note = `正在准备朗读第 ${i + 1} 句…`; this.emit(); } }, 400);
        try { u = await SV.slow(SV.url(text, r)); } catch (e) { err = e; }
        clearTimeout(late);
        if (this.r !== r || r.tok !== tok || epoch !== SV.epoch) return;  // paused, stopped or moved on while it was being made
        if (SV.sharedOwnerChanged(epoch, owner, r.pack) || (r.batch && !r.batch.valid())) { this.stop(); return; }
      }
      const next = () => { if (this.r === r && r.tok === tok) this.after(); };
      // A late media failure still belongs to this sentence, not a separate sound that pauses LONG.
      const local = reason => {
        if (this.r !== r || r.tok !== tok) return;
        const cause = reason || (SV.off ? { code: SV.off } : null);
        const unavailable = () => !window.FlowApp && TTS.ok === false;
        const pauseWithReason = () => {
          this.held();
          r.note = unavailable()
            ? cause ? SV.why(cause) : zhEn('此浏览器无法朗读，请换浏览器或直接阅读。', 'Browser speech unavailable. Try another browser or read the text.')
            : `${SYS_VOICE()}没有读出这一句，点「继续」再试一次`;
          this.emit();
        };
        MINI.ai(false);
        if (unavailable()) { pauseWithReason(); return; }
        r.state = 'playing'; r.note = cause ? SV.why(cause) : ''; this.emit();
        const failed = () => {
          clearTimeout(stall);
          if (this.r === r && r.tok === tok) pauseWithReason();
        };
        // and if nothing at all comes back from it (never asked: something else spoke or stopped it in between; or no
        // event of any kind, which an iPad did once offline: 语流 07, 2026-11-25), it is not left "playing" there either
        const stall = setTimeout(failed, 4000);
        this.own(() => TTS.browser(text, () => { clearTimeout(stall); next(); }, c => { if (this.r === r && r.onWord) r.onWord(i, c); }, failed, () => clearTimeout(stall)));
      };
      if (u) {
        r.state = 'playing'; r.note = ''; MINI.ai(true); this.emit();
        this.own(() => CLIP.play(u, 0, 1e6, text, next, null, { url: u, from: 0, to: Infinity, onMediaError: local, title: '语流 · ' + (r.title || '朗读'), cut: () => { if (this.r === r && r.tok === tok) this.held(); } }));
        this.claim();
      } else local(err);
    },
    // one sentence said: again (复读), or the next, after its pause. The pause is the one after the sentence just said
    // (「留时间跟说」 is as long as that sentence), so it is taken before moving on
    // o.during(i, ms, go, alive): 跟读模式's 录下来回放 fills that pause itself (records, plays it back) and calls go()
    // after; alive() is false once the text was paused, stopped or moved on. It returns false to leave the pause plain.
    after() {
      const r = this.r, rep = r.rep ? r.rep() : 1, g = r.gap ? r.gap(r.i) : 0, said = r.i;
      r.n += 1;
      if (!(rep === 0 || r.n < rep)) {
        r.n = 0; r.i += 1;
        // 段落循环 (o.range → {lo, hi}): past its last sentence, back to its first; else the end of the text
        const ab = r.range ? r.range() : null;
        if (ab && r.i > ab.hi) r.i = ab.lo;
        else if (r.i >= r.texts.length) { this.finish(); return; }
        this.save();
      }
      const tok = r.tok, alive = () => this.r === r && r.tok === tok && r.state !== 'paused';
      if (g && r.during && !r.native && r.during(said, g, () => { if (alive()) this.go(); }, alive)) return;
      if (g) r.timer = setTimeout(() => { if (alive()) this.go(); }, g); else this.go();
    },
    toggle() { if (!this.r) return; if (this.r.state === 'paused') this.resume(); else this.pause(); },
    pause() {
      const r = this.r; if (!r || r.state === 'paused') return;
      if (r.native) { FlowApp.audio.pause().catch(() => {}); r.state = 'paused'; r.note = ''; MINI.paused(true); this.save(); this.emit(); return; }
      if (r.cont && NAR.audio.dataset.want === '1') { r.at = NAR.audio.currentTime; NAR.audio.pause(); this.held(); return; }  // the listener calls held() too
      if (r.nm && NAR.audio.dataset.want === '1') { NAR.audio.pause(); this.held(); return; }  // 复读 on a recording: that sentence waits at its second
      r.tok++; clearTimeout(r.timer); this.own(() => { TTS.stop(); CLIP.stop(); });
      this.held();
    },
    held() {  // paused (by the learner, a call, the lock screen, the page hidden, another sound): where it was is kept
      const r = this.r; if (!r || r.state === 'paused') return;
      if (r.cont && r.at == null && NAR.audio.dataset.want === '1') r.at = NAR.audio.currentTime;
      if (!r.nm) { r.tok++; clearTimeout(r.timer); }
      r.state = 'paused'; r.note = ''; MINI.paused(true); MS.state('paused'); this.save(); this.emit();
    },
    going() { const r = this.r; if (!r || r.state !== 'paused') return; r.state = 'playing'; r.at = null; MINI.paused(false); MS.state('playing'); this.emit(); },
    resume() {
      const r = this.r; if (!r || r.state !== 'paused') return;
      if (r.native) {  // the app may have let it go meanwhile (closed by iOS): then it starts again where it was
        r.state = 'playing'; MINI.paused(false); this.emit();
        FlowApp.audio.resume().then(x => { if (this.r === r && r.owner === snapOwner() && (!x || x.key !== NATIVE.wire(r.key) || x.state === 'idle')) NATIVE.start(r); }, () => {});
        return;
      }
      this.own(() => { TTS.stop(); CLIP.stop(); });  // a word looked up may still be sounding
      if (r.nm && NAR.audio.dataset.want === '1') { this.going(); NAR.resume(); return; }  // still there, paused: on from that second
      r.state = 'playing'; MINI.paused(false); this.go();
    },
    // another sound is about to start (a word looked up, a sentence tapped, the microphone): the text waits, paused
    other() {
      const r = this.r; if (!r || this.self || r.hold || r.state === 'paused') return;  // hold: 跟读模式's microphone (21-study-listen.js)
      if (r.native) { this.pause(); return; }
      if (r.cont && NAR.audio.dataset.want === '1') r.at = NAR.audio.currentTime;
      if (r.nm) r.tok++;  // the recording is taken over: 继续 plays it again from r.at
      this.held();
    },
    step(d) {  // previous / next sentence (the lock screen)
      const r = this.r; if (!r) return;
      if (r.native) { FlowApp.audio.step(d).catch(() => {}); return; }
      if (r.cont) { NAR.step(d); return; }
      r.tok++; clearTimeout(r.timer); this.own(() => { TTS.stop(); CLIP.stop(); NAR.stop(); });
      r.i = Math.max(0, Math.min(r.texts.length - 1, r.i + d)); r.n = 0; r.at = null; r.state = 'playing'; MINI.paused(false); this.go();
    },
    save() { const r = this.r; if (r && r.owner === snapOwner() && r.key) PROG.set(r.key, r.i); },
    finish() {
      const r = this.r; if (!r) return;
      if (r.owner !== snapOwner()) { this.stop(); return; }
      this.r = null; r.tok++; PROG.clear(r.key); MINI.hide(); MS.release('long'); cancelAnimationFrame(NATIVE.raf);
      if (r.onState) r.onState('idle', -1, '');
      if (r.onDone) r.onDone();
    },
    // stop reading (✕, leaving the page, another text): where it was is kept
    stop() {
      const r = this.r;
      if (!r) { if (NATIVE.lone) setTimeout(() => NATIVE.reshow(), 0); return; }  // a new page (the router hides MINI): the app's text keeps its control
      if (r.cont && NAR.audio.dataset.want === '1') { const [si] = NAR.locate(NAR.audio.currentTime); if (si >= 0) r.i = si; }
      this.save(); this.r = null; r.tok++; clearTimeout(r.timer);
      if (r.native) { cancelAnimationFrame(NATIVE.raf); FlowApp.audio.stop().catch(() => {}); }
      this.own(() => { TTS.stop(); CLIP.stop(); NAR.stop(); });
      MINI.hide(); MS.release('long');
      if (r.onState) r.onState('idle', -1, '');
    },
  };
  /* ---------- offline: reviews done without a connection are queued and synced with the time they happened ---------- */
  const OUTBOX = {
    owners: new WeakMap(),
    key(owner) { return 'flow-next-outbox:' + owner; },
    // If localStorage refuses even a tiny owner marker, keep only that marker in a separate store.
    // Resolve on transaction completion, not request success (quota errors may arrive at commit).
    fallbackOwner(value, key = 'owner') {
      return new Promise((resolve, reject) => {
        const open = indexedDB.open('flow-outbox-owner', 1);
        open.onupgradeneeded = () => open.result.createObjectStore('legacy');
        open.onerror = open.onblocked = reject;
        open.onsuccess = () => {
          const db = open.result;
          try {
            const tx = db.transaction('legacy', value === undefined ? 'readonly' : 'readwrite');
            const store = tx.objectStore('legacy');
            const req = value === undefined ? store.get(key) : value === null ? store.delete(key) : store.put(value, key);
            tx.oncomplete = () => resolve(req.result);
            tx.onabort = reject;
          } catch (err) { reject(err); }
          finally { db.close(); }
        };
      });
    },
    // A denied read is not an empty queue. Freeze snapshot writes until the
    // original owner can be checked, including when the whole store was offline.
    readLegacy() {
      try {
        const oldRaw = localStorage.getItem('flow-next-outbox');
        const old = oldRaw == null ? null : JSON.parse(oldRaw);
        if (old === null) return { old };
        const pinnedRaw = localStorage.getItem('flow-next-outbox-owner');
        const pinned = pinnedRaw == null ? null : JSON.parse(pinnedRaw);
        if (Array.isArray(old) && (pinned === null || pinned === 'unknown' ||
            (typeof pinned === 'string' && /^u[1-9][0-9]*$/.test(pinned)))) return { old, pinned };
      } catch (e) { /* retry before changing accounts */ }
      this.unpinned = true;
      return null;
    },
    async recover(snap) {
      const legacy = this.readLegacy();
      if (!legacy) return;
      if (!snap && !legacy.pinned && legacy.old && !this.pendingOwner) {
        // Retry a transient snapshot read before yielding to a possible account change.
        const retrySnap = snapGet();
        this.unpinned = true;
        try { this.pendingOwner = await this.fallbackOwner(); }
        catch (err) { this.unpinned = true; return; }
        this.migrate(retrySnap);  // re-read after awaiting IndexedDB
      } else this.migrate(snap, legacy);
    },
    async beforeAccountChange() {
      if (!this.unpinned) return;
      const retry = () => new Error(zhEn('待同步记录还没保存好，请释放本机空间后重试', 'Could not save pending records. Free up device storage and retry.'));
      if (!this.pendingOwner) await this.recover(snapGet());
      if (!this.unpinned) return;
      if (!this.pendingOwner) throw retry();
      this.migrate(null);
      if (this.unpinned) {
        try { await this.fallbackOwner(this.pendingOwner); }
        catch (err) { throw retry(); }
      }
    },
    // A browser may refuse removeItem but still allow a smaller replacement.
    // Verify the actual key: load() also returns null on a read error.
    retire(key, expected) {
      try {
        const before = localStorage.getItem(key);
        if (before == null || before === 'null') return true;
        if (JSON.stringify(JSON.parse(before)) !== JSON.stringify(expected)) return false;
        save(key, null);
        if (localStorage.getItem(key) === before) localStorage.setItem(key, 'null');
        const raw = localStorage.getItem(key);
        return raw == null || raw === 'null';
      } catch (e) { return false; }
    },
    // Pin the owner before copying. Until the source is retired, the first
    // copied entry identifies an interrupted migration, even across restarts.
    migrate(snap, legacy = this.readLegacy()) {
      if (!legacy) return;
      const source = 'flow-next-outbox', marker = 'flow-next-outbox-owner';
      const user = snap && snap.home && snap.home.session && snap.home.session.user;
      const { old, pinned } = legacy;
      if (!old) { this.unpinned = false; this.pendingOwner = null; return; }
      const owner = pinned || this.pendingOwner || (user && user.id && snap.owner === 'u' + user.id ? snap.owner : 'unknown');
      save(marker, owner);
      this.unpinned = load(marker) !== owner;
      if (!this.unpinned && this.pendingOwner) this.fallbackOwner(null).catch(() => {});
      this.pendingOwner = this.unpinned ? owner : null;
      if (this.unpinned || owner === 'unknown') return;
      // A failed read must not look like an empty destination.
      let current;
      try { current = JSON.parse(localStorage.getItem(this.key(owner)) || 'null') || []; }
      catch (e) { return; }
      if (!Array.isArray(current)) return;
      if (current[0] && current[0].legacyPending) {
        // The source may have been rewritten by an old tab. Never discard a different batch.
        const count = current[0].legacyPending;
        delete current[0].legacyPending;
        if (JSON.stringify(current.slice(0, count)) !== JSON.stringify(old)) return;
      } else if (old.length) {
        const batch = old.concat(current);
        batch[0] = { ...batch[0], legacyPending: old.length };
        if (!this.write(owner, batch)) return;
      }
      if (!this.retire(source, old)) return;
      this.retire(marker, owner);
      const queue = this.list(owner);
      if (queue[0] && queue[0].legacyPending) {
        delete queue[0].legacyPending;
        this.write(owner, queue);
      }
    },
    list(owner = snapOwner()) {
      const l = load(this.key(owner));
      return Array.isArray(l) ? l : [];
    },
    write(owner, l, inlineError = false) {
      const key = this.key(owner);
      // Do not erase a later addition when falling back from a refused deletion.
      const before = !l.length && JSON.stringify(this.list(owner));
      save(key, l.length ? l : null);
      if (before && before !== '[]' && JSON.stringify(this.list(owner)) === before) save(key, []);
      const ok = JSON.stringify(this.list(owner)) === JSON.stringify(l);
      if (typeof pendingShow === 'function') { try { pendingShow(); } catch (e) { /* the count is a hint: never break the queue */ } }
      if (!ok && !inlineError) toast(zhEn('未能保存同步记录，请检查本机存储空间', 'Could not save sync records. Check device storage.'));
      return ok;
    },
    // Another tab can replace the shared session without changing this page's S.user.
    // Missing or unreadable snapshots are not proof of an account change.
    ownerChanged(owner, pending = false) {
      const snap = load('flow-snap');
      const other = snap && snap.v === 1 && snap.owner !== owner &&
        (snap.owner === 'guest' || /^u[0-9]+$/.test(snap.owner));
      if (!other && !(typeof snapInvalidated === 'function' && snapInvalidated())) return false;
      toast(pending
        ? zhEn('账号已切换，请切回原账号查看同步情况。', 'Account changed. Switch back to check sync status.')
        : zhEn('账号已切换，本次未保存。请刷新后重试。', 'Account changed. Not saved. Refresh and retry.'));
      return true;
    },
    push(item, owner = this.owners.get(item.body) || snapOwner()) {
      if (owner === 'guest') return false;
      if (['/api/next/check', '/api/next/review', '/api/next/review/undo', '/api/next/relisten'].includes(item.path) &&
          this.ownerChanged(owner)) return false;
      return this.write(owner, this.list(owner).concat(item), item.path === '/api/next/check');
    },
    // Undo only the last matching action, even if a send is already in progress.
    unpush(item, owner = this.owners.get(item.body) || snapOwner()) {
      const bare = x => JSON.stringify({ ...x, noRouteSince: undefined });  // the queue's own note is not part of the action
      const l = this.list(owner), k = l.map(bare).lastIndexOf(bare(item));
      if (k < 0) return false;
      l.splice(k, 1);
      return this.write(owner, l);
    },
    // A refusal for good: our server's own words (e.ours), not a page of nginx or of a proxy, whatever its number, and not
    // 「接口不存在」 (the server went back to an older version for a while).
    refused(e) { return !!e.ours && !e.noRoute && [400, 404, 410, 413, 422].includes(e.status); },
    // 「接口不存在」 for the first entry: it waits, as long as the server takes a late 「听完了」 (7 days from the first time
    // it was met), then counts as no longer valid, so that what comes after it is not held up for ever.
    NO_ROUTE_MS: 7 * 86400000,
    noRouteOver(it, owner) {
      if (it.noRouteSince && Date.now() - it.noRouteSince >= this.NO_ROUTE_MS) return true;
      // every entry for that 「接口」 starts its 7 days now, not once it comes first: one after another they would add up
      const l = this.list(owner), fresh = x => x.path === it.path && !x.noRouteSince;
      if (l.some(fresh)) this.write(owner, l.map(x => fresh(x) ? { ...x, noRouteSince: Date.now() } : x));
      return false;
    },
    jobs: new Map(),
    // what the last send did, for 还有 N 条没上传's 现在重试 (06-pending.js): sent, and how many the server would not take
    // any more (rejected, or answers to questions that changed); null until a send has finished
    last: null, quiet: false,
    flush() {
      const owner = snapOwner();
      if (this.jobs.has(owner)) return this.jobs.get(owner);
      if (!S.user || navigator.onLine === false) return Promise.resolve(0);
      this.last = null;
      const job = this.sendOnce(owner).finally(() => this.jobs.delete(owner));
      this.jobs.set(owner, job);
      return job;
    },
    async sendOnce(owner) {
      // A frozen tab must not hold up login, logout or a review in another tab.
      // The holder drains the shared queue. If it fails, later flushes can retry.
      let started = false;
      try {
        const locks = navigator.locks;
        if (locks && locks.request) {
          return await locks.request('flow-outbox:' + owner, { ifAvailable: true }, lock => {
            started = true;
            return lock ? this.send(owner) : 0;
          });
        }
      } catch (e) {
        // Private browsing may deny the API. Never send twice on a late error.
        if (started) return 0;
      }
      return this.send(owner);
    },
    async send(owner) {
      await DATA.ready;
      const pending = this.list(owner);
      if (owner !== snapOwner() || !pending.length || this.ownerChanged(owner, true)) return 0;
      // A cold offline launch has no live session yet. The public check endpoint can grade as a guest
      // without saving anything, so confirm this account before replaying a check, even with a cached login.
      if (!S.csrf || pending.some(it => it.path === '/api/next/check')) {
        let user;
        try { user = (await request('/api/session', undefined, true)).j.user; } catch (e) { return 0; }
        if (!user || !user.csrf || 'u' + user.id !== owner || owner !== snapOwner() ||
            user.storage !== 'ok' || user.terms !== 'ok') return 0;
        if (this.ownerChanged(owner, true)) return 0;
        S.csrf = user.csrf;
      }
      let sent = 0, rejected = 0, duplicates = 0, stale = 0;
      const expired = new Set();
      while (owner === snapOwner() && navigator.onLine !== false) {
        const it = this.list(owner)[0];
        if (!it) break;
        if (it.legacyPending) {
          // A crash after copying must not turn a read failure into permission to send.
          try {
            const raw = localStorage.getItem('flow-next-outbox');
            if (raw != null && raw !== 'null') break;
          } catch (e) { break; }
        }
        try {
          await api(it.path, it.body);
          // Older clients queued a redundant step notice even for expired quizzes.
          if (!(it.path === '/api/next/progress' && it.body.step === 'check' && expired.has(it.body.pack))) sent++;
        } catch (e) {
          if (it.path === '/api/next/check' && e.status === 409 && e.code === 'check_version_expired') {
            if (owner !== snapOwner()) break;
            // Match the online expiry path without invalidating a newer round opened in another tab.
            const { pack, check_version: version, round_id: round } = it.body;
            const key = 'flow-next-steps-check:' + owner + ':' + pack, saved = load(key);
            if (version && round && saved && saved.owner === owner && saved.pack === pack &&
                saved.version === version && saved.round === round) {
              save(key, { owner, pack, version, round, expired: true });
            }
            expired.add(pack); stale++;
          } else if (it.path === '/api/next/check' && e.status === 409 &&
                     e.code === 'check_already_answered' && it.body.round_id && it.body.check_version) {
            // The server has a receipt for this exact question. Keep its first score and drain later work.
            if (owner !== snapOwner()) break;
            const { pack, check_version: version, round_id: round, index } = it.body;
            const key = 'flow-next-steps-check:' + owner + ':' + pack, saved = load(key);
            if (saved && saved.owner === owner && saved.pack === pack && saved.version === version &&
                saved.round === round && Array.isArray(saved.marks) && typeof saved.marks[index] === 'boolean' &&
                typeof e.firstCorrect === 'boolean') {
              saved.marks[index] = e.firstCorrect;
              save(key, saved);
            }
            duplicates++;
          } else {
            // Unknown conflicts must remain pending.
            if (!this.refused(e) && !(e.noRoute && this.noRouteOver(it, owner))) break;
            rejected++;
          }
        }
        const removed = this.unpush(it, owner);
        // A confirmed receipt belongs to the original queue. Do not start the next
        // request or refresh the home snapshot if the account changed in flight.
        if (owner === snapOwner() && this.ownerChanged(owner, true)) return sent;
        if (!removed) break;  // storage full, or undone while in flight
      }
      if (owner === snapOwner()) {
        this.last = { sent, dropped: rejected + stale };
        if (sent) refreshHome().catch(() => {});
        if (this.quiet) { /* 现在重试 in 还有 N 条没上传's sheet says it there (06-pending.js), not again in a toast */ }
        else if (expired.size) toast(zhEn('阅读题已更新，旧版作答未计分。请刷新材料后重新练习。', 'Questions changed. Old answers not scored. Reload to retry.'));
        else if (duplicates) toast(zhEn('本轮有重复作答，按最先同步成功的答案计分。', 'Repeat answer. The first answer synced this round counts.'));
        else if (rejected) toast(zhEn('有记录已失效，未能同步', 'Some records are no longer valid and could not sync.'));
        else if (sent) toast(`没网时做的 ${sent} 项已同步`);
      }
      return sent;
    },
  };
  // sent when the phone is back online: 06-offline.js (which also says how much was synced)
  // Ask the service worker to keep today's audio (word sprites, example narration) for weak or no network.
  function prefetchAudio(urls) {
    const list = [...new Set(urls)].filter(Boolean).slice(0, 40);
    if (list.length && navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage({ type: 'prefetch', urls: list });
  }
  let installPrompt = null;
  window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); installPrompt = e; });

  // FSRS forgetting curve (same constants as fsrs.py): chance of recall t days after a review with stability s.
  const DECAY = -0.1542, FACTOR = Math.pow(0.9, 1 / DECAY) - 1;
  const recallAt = (s, t) => Math.pow(1 + FACTOR * Math.max(0, t) / s, DECAY);
  async function setVoice(v) {
    S.voice = v; save('flow-next-voice', v); markVoice();
    if (S.user) { try { await api('/api/next/voice', { voice: v }); } catch (e) { /* keep local choice */ } }
  }
  function voiceChips(available) {
    return `<div class="voices" role="radiogroup" aria-label="朗读声音">${Object.entries(VOICE_LABELS).map(([k, l]) =>
      `<button class="chip small" role="radio" data-voice="${k}" aria-checked="${S.voice === k}" aria-pressed="${S.voice === k}" ${available && !available.includes(k) ? 'disabled' : ''}>${l}</button>`).join('')}</div>`;
  }

