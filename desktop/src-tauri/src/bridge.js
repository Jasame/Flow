/* 语流 desktop app: window.FlowApp, the same bridge as the iOS and Android apps (shared notes ios-app.md, v1).
 * Injected before the page's own scripts, on the app's own site only. The page checks
 * `window.FlowApp && FlowApp.has(...)` and keeps its web behaviour otherwise.
 *
 * Desktop specifics:
 *  - has('notify'): the review reminders as system notifications (permission / ask / sync, as on iOS).
 *  - has('media'): the system's media controls (Windows SMTC, macOS 「正在播放」, the media keys) follow the
 *    page's navigator.mediaSession; a key runs the action the page registered. The page plays its own audio.
 *  - no 'audio' / 'rec': a desktop webview plays and records like a browser.
 *  - call('account.changed') (切换账号, 添加账号, 退出登录): the reminders follow the account now in use.
 *  - FLOW_MUTE=1 (and every --smoke-test): the page makes no sound — <audio>/<video> muted, Web Audio through a
 *    silent gain, browser speech at volume 0. Everything else (events, timing, media controls) runs as usual.
 */
(() => {
  'use strict';
  if (window.FlowApp || location.origin !== __FLOW_ORIGIN__) return;
  const T = window.__TAURI_INTERNALS__;
  if (!T || typeof T.invoke !== 'function') return;
  const invoke = (cmd, args) => T.invoke(cmd, args || {});
  const MUTE = __FLOW_MUTE__;
  if (MUTE) {
    const conn = AudioNode.prototype.connect;
    AudioNode.prototype.connect = function (dest, ...rest) {
      if (typeof AudioDestinationNode !== 'undefined' && dest instanceof AudioDestinationNode) {
        const ctx = dest.context;
        if (!ctx.__flowSilent) { const g = ctx.createGain(); g.gain.value = 0; conn.call(g, dest); ctx.__flowSilent = g; }
        conn.call(this, ctx.__flowSilent, ...rest);
        return dest;
      }
      return conn.call(this, dest, ...rest);
    };
    if (window.speechSynthesis) {
      const speak = speechSynthesis.speak.bind(speechSynthesis);
      speechSynthesis.speak = u => { try { u.volume = 0; } catch (e) { /* ignore */ } return speak(u); };
    }
  }
  const CAPS = ['notify', 'media'];
  const subs = new Map();
  const emit = (type, detail) => {
    (subs.get(type) || []).slice().forEach(fn => { try { fn(detail); } catch (e) { console.error(e); } });
    try { dispatchEvent(new CustomEvent('flowapp:' + type, { detail })); } catch (e) { /* ignore */ }
  };

  /* ---------- media: follow navigator.mediaSession ---------- */
  const media = { handlers: {}, md: null, state: 'none', el: null, sent: '' };
  let timer = 0;
  const send = () => {
    timer = 0;
    const el = media.el, md = media.md;
    const s = {
      title: md && md.title ? String(md.title) : null,
      artist: md && md.artist ? String(md.artist) : null,
      state: md ? media.state : 'none',
      actions: Object.keys(media.handlers).filter(k => typeof media.handlers[k] === 'function'),
      position: el && isFinite(el.currentTime) ? el.currentTime : null,
      duration: el && isFinite(el.duration) ? el.duration : null,
    };
    const key = JSON.stringify(s);
    if (key === media.sent) return;
    media.sent = key;
    invoke('media_update', { s }).catch(() => {});
  };
  const push = () => { if (!timer) timer = setTimeout(send, 40); };
  const ms = navigator.mediaSession;
  if (ms) {
    const proto = Object.getPrototypeOf(ms);
    const wrap = (name, after) => {
      const d = Object.getOwnPropertyDescriptor(proto, name);
      if (!d || !d.set) return;
      Object.defineProperty(ms, name, {
        configurable: true, enumerable: true,
        get() { return d.get.call(ms); },
        set(v) { try { d.set.call(ms, v); } catch (e) { /* the webview's own check */ } after(v); push(); },
      });
    };
    wrap('metadata', v => { media.md = v ? { title: v.title, artist: v.artist } : null; });
    wrap('playbackState', v => { media.state = String(v || 'none'); });
    const set0 = typeof ms.setActionHandler === 'function' ? ms.setActionHandler.bind(ms) : null;
    ms.setActionHandler = (action, fn) => {
      media.handlers[action] = typeof fn === 'function' ? fn : null;
      // the webview may not know an action (stop, …): the app still does
      try { if (set0) set0(action, fn); } catch (e) { /* ignore */ }
      push();
    };
  } else {
    // a webview without the Media Session API: give the page one, so MS.claim works the same
    if (!window.MediaMetadata) {
      window.MediaMetadata = class MediaMetadata { constructor(o) { Object.assign(this, { title: '', artist: '', album: '', artwork: [] }, o || {}); } };
    }
    let md = null, st = 'none';
    const fake = {
      get metadata() { return md; }, set metadata(v) { md = v; media.md = v ? { title: v.title, artist: v.artist } : null; push(); },
      get playbackState() { return st; }, set playbackState(v) { st = String(v); media.state = st; push(); },
      setActionHandler(a, fn) { media.handlers[a] = typeof fn === 'function' ? fn : null; push(); },
      setPositionState() {},
    };
    try { Object.defineProperty(navigator, 'mediaSession', { value: fake, configurable: true }); } catch (e) { /* ignore */ }
  }
  // which <audio> is playing: for the position and length in the system's controls
  const P = HTMLMediaElement.prototype, play0 = P.play, seen = new WeakSet();
  P.play = function () {
    if (MUTE) this.muted = true;
    media.el = this;
    if (!seen.has(this)) {
      seen.add(this);
      ['playing', 'pause', 'ended', 'seeked', 'ratechange', 'durationchange', 'emptied'].forEach(ev =>
        this.addEventListener(ev, () => { if (media.el === this) { media.sent = ''; push(); } }));
    }
    push();
    return play0.apply(this, arguments);
  };

  /* ---------- the review reminders (docs/native-bridge.md §5) ----------
   * The app plans them from the whole /api/next/vocab answer (due, later, forecast, the book's new words …), fetched
   * here with the page's own login: when the app opens, when it comes back to the front (at most every 30 minutes),
   * and whenever the page calls sync(r) — the page's r says something changed; the server has the details. */
  let account = 0;
  let resetting = null;
  const cancelled = () => ({ ok: false, planned: 0, why: 'cancelled' });
  // The native mutex owns the write queue, even if the page navigates.
  const write = (owner, cmd, args) => owner === account ? invoke(cmd, args) : cancelled();
  const resetAccount = async () => {
    try { return await invoke('notify_account'); }
    catch (e) { return { ok: false, planned: 0, why: 'account reset failed' }; }
  };
  let planning = null;
  let forceQueued = false;
  // A change made after a fetch started needs fresh counts. Coalesce callers
  // waiting for the same follow-up, including when notify_due is still pending.
  const replan = (force, retry = true) => {
    if (planning && (!force || forceQueued)) return planning;
    if (planning) forceQueued = true;
    const owner = account;
    const next = (planning || Promise.resolve()).then(() => {
      if (owner !== account) return cancelled();
      if (force) forceQueued = false;
      return fetchPlan(owner, force, retry);
    }).finally(() => { if (planning === next) planning = null; });
    planning = next;
    return next;
  };
  const fetchPlan = async (owner, force, retry) => {
    try {
      if (resetting) {
        // Keep a failed clear as a barrier. Retry before any new account I/O.
        let reset = await resetting;
        if (owner !== account) return cancelled();
        if (!reset.ok) {
          resetting = resetAccount();
          reset = await resetting;
          if (owner !== account) return cancelled();
          if (!reset.ok) return reset;
        }
        resetting = null;
      }
      if (!force && !(await invoke('notify_due'))) return { ok: true, planned: 0, why: 'off' };
      if (owner !== account) return cancelled();
      const r = await fetch('/api/next/vocab', { credentials: 'same-origin' });
      if (owner !== account) return cancelled();
      if (r.status === 401) return await write(owner, 'notify_signed_out');  // signed out: no word reminders
      if (r.status === 403) {
        // not agreed yet to 「数据存放在香港」 or to the current 用户协议 (the server says code 'storage' for both, with
        // need: 'storage' | 'terms'; 'terms' as a code is accepted too): no reminders at all (the hour
        // stays); they come back by themselves on the first plan after the learner agrees. This runs from the bridge,
        // whatever page is showing.
        const j = await r.json().catch(() => ({}));
        if (j && (j.code === 'storage' || j.code === 'terms')) return await write(owner, 'notify_hold');
      }
      if (!r.ok) return { ok: false, planned: 0, why: 'http ' + r.status };
      const v = await r.json();
      if (owner !== account) return cancelled();
      // 提醒统一 (内测版 only; 404 on 正式版): what a reminder says today. Any failure plans the word reminders as before.
      try {
        const m = await fetch('/api/next/remind', { credentials: 'same-origin' });
        if (m.ok) v.remind = await m.json();
      } catch (e) { /* offline: no today reminder */ }
      const result = await write(owner, 'notify_plan', { v });
      // Retry a rejected or partial write once. Rechecking notify_due means a
      // successful intervening sync or a disabled switch cancels this retry.
      if (owner !== account) return cancelled();
      if (!result.ok && retry) setTimeout(() => owner === account && replan(false, false), 60000);
      return result;
    } catch (e) {
      return { ok: false, planned: 0, why: 'offline' };  // the ones already planned stay
    }
  };
  // account.changed (docs/native-bridge.md §5): the app forgets what it kept for the last account (its planned and
  // shown reminders, the once it saw), then plans from the account now in use. notify_account goes out at once, so
  // it holds even if the page goes away before the answer (the next look then plans without the 30 minutes' wait).
  const accountChanged = () => {
    ++account;
    planning = null;
    forceQueued = false;
    resetting = resetAccount();
    return replan(true);
  };
  // Ctrl + / − / 0 and Ctrl + wheel (a trackpad pinch too): the app zooms and keeps it; macOS uses its menu
  if (__FLOW_PLATFORM__ !== 'macos') {
    const zoom = how => invoke('zoom_key', { how }).catch(() => {});
    addEventListener('keydown', e => {
      if (!e.ctrlKey || e.altKey || e.metaKey) return;
      const how = e.key === '=' || e.key === '+' ? 'in' : e.key === '-' || e.key === '_' ? 'out' : e.key === '0' ? 'reset' : null;
      if (how) { e.preventDefault(); zoom(how); }
    });
    let last = 0;
    addEventListener('wheel', e => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      if (e.deltaY && Date.now() - last > 120) { last = Date.now(); zoom(e.deltaY < 0 ? 'in' : 'out'); }
    }, { passive: false });
  }
  const quietly = () => { if (document.visibilityState === 'visible') replan(false); };
  addEventListener('load', () => setTimeout(quietly, 4000));
  document.addEventListener('visibilitychange', () => setTimeout(quietly, 1500));
  // a window left open for days (or hidden in the Dock / tray): plan again every 3 hours anyway
  setInterval(() => replan(false), 3 * 3600 * 1000);

  const FlowApp = {
    v: 1,
    app: __FLOW_VERSION__,
    build: __FLOW_BUILD__,
    beta: __FLOW_BETA__,
    platform: __FLOW_PLATFORM__,
    has: k => CAPS.includes(k),
    on(type, fn) {
      if (typeof fn !== 'function') return () => {};
      const l = subs.get(type) || []; l.push(fn); subs.set(type, l);
      return () => FlowApp.off(type, fn);
    },
    off(type, fn) { const l = subs.get(type); if (l) subs.set(type, l.filter(f => f !== fn)); },
    call(name) {
      if (name === 'hello') return Promise.resolve({ v: 1, app: FlowApp.app, build: FlowApp.build, platform: FlowApp.platform, features: CAPS.slice() });
      // the page is visible again: send the media state once more (the system's controls follow it)
      if (name === 'app.visible') { media.sent = ''; push(); return Promise.resolve({ ok: true }); }
      if (name === 'account.changed') return accountChanged();
      return Promise.reject(new Error('FlowApp: no command ' + name));
    },
    notify: Object.freeze({
      permission: () => invoke('notify_permission'),
      ask: () => invoke('notify_ask'),
      // null or {app: false}: the learner turned the app's reminders off; anything else: plan again
      sync: r => (!r || r.app === false) ? invoke('notify_off') : replan(true),
      pending: () => invoke('notify_pending'),
    }),
    // the app → the page
    _media(action) {
      const fn = media.handlers[action];
      if (typeof fn === 'function') { try { fn({ action }); } catch (e) { console.error(e); } }
      emit('media', { action });
    },
    _replan: () => replan(true),
    _emit: emit,
  };
  Object.defineProperty(window, 'FlowApp', { value: Object.freeze(FlowApp), configurable: false, writable: false });
})();
