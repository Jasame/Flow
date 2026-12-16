'use strict';
/* Flow — one learning loop: listen → read → check → use it → review what you saved,
   steered by the knowledge graph (18 grammar nodes) and AI. See NEXT.md. */
(function () {
  const view = document.getElementById('view');
  const bar = document.getElementById('bar');
  // What the top bar takes of the screen's top, for scrolling something to just under it: nothing from 960 up, where the
  // bar is the column down the left (00-base.css, 99-wide.css; B8 2026-12-01), nor when it is not shown (phones in the app).
  const sideBar = () => { const w = bar.getBoundingClientRect().width; return w > 0 && w < innerWidth / 2; };
  const topBarH = () => (sideBar() ? 0 : bar.offsetHeight);
  const sheetEl = document.getElementById('sheet');
  const sheetCard = document.getElementById('sheetCard');
  const toastEl = document.getElementById('toast');
  const S = { user: null, csrf: '', meta: null, home: null, homeFresh: false, placed: '', guest: load('flow-next-guest'), lastRoute: '', voice: load('flow-next-voice') || 'us-f' };
  // Pre-upgrade devices may still have a full profile in the anonymous slot.
  if (S.guest && typeof S.guest === 'object') { delete S.guest.identity; delete S.guest.grade; }
  const VOICE_LABELS = { 'us-f': '美音 · 女', 'us-m': '美音 · 男', 'uk-f': '英音 · 女', 'uk-m': '英音 · 男' };
  // 音标前的「英」: the dictionary's transcriptions are all British (tools/audit_phonetics.py), so with an American voice —
  // the default — a small 「英」 in front says the two differ. The voice is kept on <html> (data-ph), and 30-words.css takes the mark
  // away for a British one: a change of voice, or the account's voice arriving late, needs no redraw.
  const markVoice = () => document.documentElement.setAttribute('data-ph', String(S.voice).slice(0, 2));
  markVoice();
  function phHTML(p) {
    return p ? `<span class="ph-uk"><span class="ph-tag" role="img" aria-label="${zhEn('英式音标', 'British pronunciation')}">${zhEn('英', 'UK')}</span><span class="ph-ipa" lang="en">${esc(p)}</span></span>` : '';
  }
  const STEP = { listen: '听', read: '读', check: '理解', output: '用出来' };
  const STEPS = Object.keys(STEP);
  const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- utilities ---------- */
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
  // AI 标识（测试阶段先不显示）：aiTag / aiMark / aiVoiceNote / aiPartner / aiBadge 现在什么都不画，调用的地方都留着，
  // 以后要恢复只改这里（和 99-ai-mark.css）。aiScoreNote 只留告诉学员分数是什么意思的那句（「……仅供参考」）。
  // 页面上不显示，读屏的按钮名字（sayIcon 的「（AI 朗读）」）、音频和图片文件里的标记照旧。
  function aiTag(tip) { return ''; }
  function aiPill() { return ''; }
  function aiVoiceNote(text, tag, cls) { return ''; }
  function aiBadge() { return ''; }
  // a speaker in a list of many (单词表、对比的句子、用得上的说法、改写的几种说法): 「（AI 朗读）」 in its name for screen readers
  function sayIcon(attrs, label) { return `<button class="icon-btn has-ai" type="button" ${attrs} aria-label="${esc(label)}（AI 朗读）">${ICON.speak}${aiBadge()}</button>`; }
  function aiMark(note) { return ''; }
  // a score AI gave (发音分、评分): what the score is, without who made it — 「发音分和点评由 AI 估计，仅供参考」 shows as 「发音分和点评仅供参考」
  function aiScoreNote(note) { return `<div class="ai-line ai-score"><span>${esc(String(note || '').replace(/由 ?AI ?(?:生成|估计)，?/, ''))}</span></div>`; }
  function aiPartner() { return ''; }
  // Review caches share the same readers in the old and new review screens.
  function localKey(k) {
    return k === 'flow-next-review-cache' || k === 'flow-next-review-other' ? k + ':' + snapOwner() : k;
  }
  function load(k) { k = localKey(k); try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } }
  function save(k, v) { k = localKey(k); try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private mode */ } }
  function rid(prefix) { return prefix + '-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10); }
  // A request whose reply never came keeps its request_id: when the reply is lost on the way back and the learner taps
  // again, the server returns the finished job instead of asking the AI and counting a use a second time (A2 2026-12-15).
  // Once a reply has come (answered), the id is let go: tapping again, even with the very same words (再练一次), is a new
  // practice, counted and recorded as one (A0/Q1 12-15). Any change in what is sent (text, history, recording, the
  // learner's level where the server uses it) is a new request too. Keyed by a hash, so recordings stay small.
  const SAME_RID = new Map();
  function sameRid(prefix, body) {
    const s = uiLang() + JSON.stringify(body);  // an English page's request is another request on the server (ai_lang)
    // a recording is up to ~2 MB of base64: about 64k characters of it, spread over the whole, are enough. Two recordings that
    // still met would be one id with another fingerprint on the server: 409 request_reused, and api() sends a new id
    const step = Math.max(1, Math.floor(s.length / 65536));
    let a = 0x811c9dc5, b = 5381;
    for (let i = 0; i < s.length; i += step) { const ch = s.charCodeAt(i); a = Math.imul(a ^ ch, 16777619); b = (Math.imul(b, 33) + ch) | 0; }
    const k = prefix + ':' + s.length + ':' + (a >>> 0).toString(36) + (b >>> 0).toString(36);
    let id = SAME_RID.get(k);
    if (!id) { id = rid(prefix); SAME_RID.set(k, id); if (SAME_RID.size > 40) SAME_RID.delete(SAME_RID.keys().next().value); }
    return id;
  }
  function dropRid(id) { for (const [k, v] of SAME_RID) if (v === id) SAME_RID.delete(k); }
  // a reply came for this request (an answer or a replay of one): its id is not reused
  function answered(body) { if (body && typeof body.request_id === 'string') dropRid(body.request_id); }
  // .up: the review card's first-time guide is on screen; its text is where a toast would be, so the toast goes to the top
  function toast(msg, source = '') {
    toast.source = source;
    toastEl.hidden = false;
    toastEl.textContent = msg;
    toastEl.classList.toggle('up', !!document.getElementById('zoneGuide'));
    toastEl.classList.add('show');
    toast.at = Date.now();
    clearTimeout(toast.t);
    toast.t = setTimeout(() => { toastEl.classList.remove('show'); toast.source = ''; }, 2400);
  }
  // An AI request still running after 15 s (the AI busy, a queue at the gateway): a line under the button just pressed,
  // 「AI 还在听…」 for a recording, 「AI 还在想…」 otherwise, gone when the answer comes. Background fills (example
  // sentences while reviewing) have no button and show nothing. Buttons pressed by click, tap or keyboard alike.
  const AI_WAIT_MS = 15000, AI_QUIET = /^\/api\/next\/vocab\/examples/;
  let lastPress = { el: null, at: 0 };
  document.addEventListener('click', e => { const b = e.target && e.target.closest && e.target.closest('button, .btn, [role=button]'); if (b) lastPress = { el: b, at: Date.now() }; }, true);
  function aiWait(path, body) {
    if (!body || typeof body.request_id !== 'string' || AI_QUIET.test(path)) return () => {};
    const btn = Date.now() - lastPress.at < 1500 ? lastPress.el : null;
    if (!btn || btn.closest('[data-own-wait]')) return () => {};  // the page shows its own progress (口语情景: seconds, resend)
    let line = null;
    const t = setTimeout(() => {
      if (!btn.isConnected) return;
      // under the row of buttons when the button sits in one, else right under the button
      let host = btn, up = btn.parentElement;
      if (up && getComputedStyle(up).display.includes('flex') && !getComputedStyle(up).flexDirection.startsWith('column')) host = up;
      line = document.createElement('p');
      line.className = 'ai-wait small';
      line.setAttribute('role', 'status');
      line.textContent = body.audio ? 'AI 还在听，可能要多等一会儿' : 'AI 还在想，可能要多等一会儿';
      host.insertAdjacentElement('afterend', line);
    }, AI_WAIT_MS);
    return () => { clearTimeout(t); if (line) line.remove(); };
  }
  // Each account's AI calls of the day (ai_quota.header, 语流 B7 #405): an AI answer says "<remaining>/<limit>/<level>".
  // Once a day, when under a fifth is left (low) or the last one was just used (out), one line says so; 「我的 → 设置 →
  // AI 用量」 has the rest. A refused call says its own words (the error), so nothing more then.
  const AIQ = { told: '' }, bjDay = () => new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
  function aiQuotaSeen(h, ok) {
    const m = /^(\d*)\/(\d*)\/(ok|low|out)$/.exec(h || '');
    if (!m || !ok || !m[2] || m[3] === 'ok') return;
    const mark = bjDay() + ':' + m[3];  // the count's day starts at 00:00 Beijing (ai_quota._today)
    let told = AIQ.told; try { told = localStorage.getItem('flow.aiQuotaTold') || told; } catch (e) { /* the memory copy */ }
    if (told === mark) return;
    AIQ.told = mark; try { localStorage.setItem('flow.aiQuotaTold', mark); } catch (e) { /* the memory copy */ }
    setTimeout(() => toast(m[3] === 'out' ? `今天的 ${m[2]} 次 AI 用完了，北京时间 00:00 重置；学材料、背单词和做题照常能用`
      : `今天的 AI 还剩 ${m[1]} 次，北京时间 00:00 重置`), 800);  // after the answer is on the page
  }
  const NO_REPLY = () => zhEn('没收到回复，可能已经成功了，先看一下再重试', 'No reply. It may have gone through: check before trying again');
  // One request to the server: an error becomes a message the page can show, and a session that ended asks to sign in
  // again (not for a preload: quiet). Returns the answer parsed (j) and as text (t, for the data layer to share).
  async function request(path, body, quiet, signal) {
    const opt = { credentials: 'same-origin', headers: {} };
    if (signal) opt.signal = signal;
    if (uiLang() === 'en') opt.headers['X-Flow-Lang'] = 'en';  // the server answers in English too (ui_lang.py)
    // X-Requested-With: our own header (切换账号 needs it signed out too: another site's form cannot send it, account_switch.py)
    if (body !== undefined) { opt.method = 'POST'; opt.headers['Content-Type'] = 'application/json'; opt.headers['X-Requested-With'] = 'flow'; if (S.csrf) opt.headers['X-CSRF-Token'] = S.csrf; opt.body = JSON.stringify(path === '/api/next/check' || path === '/api/next/review' ? Object.assign({}, body, { sent: Date.now() / 1000 }) : body); }
    // No answer at all (a weak network that keeps the connection open) must not leave a button waiting for ever (A2
    // 2026-12-15: an import held 60 s, button still disabled, nothing said). Give up after a while and say so, as for a
    // lost connection: 30 s, plus time to send a big body (a screenshot, a recording) at ~200 kbit/s; an AI call (it
    // carries a request_id) and an offline download wait 130 s, just over the server's own 120 s (nginx), so a slow AI
    // answer still arrives. The server may have done it: callers say 「未能确认」 and a retry is safe (request_id,
    // operation_id). No AbortController (before iOS 12.1): as before.
    const limit = (body && typeof body.request_id === 'string') || /[?&]offline=1/.test(path) ? 130000 : 30000 + Math.round((opt.body ? opt.body.length : 0) / 25);
    const ctl = typeof AbortController === 'function' ? new AbortController() : null;
    let late = false;
    const timer = ctl ? setTimeout(() => { late = true; ctl.abort(); }, limit) : 0;
    if (ctl) {
      if (signal) { if (signal.aborted) ctl.abort(); else signal.addEventListener('abort', () => ctl.abort(), { once: true }); }
      opt.signal = ctl.signal;
    }
    // Something sent without an id and not answered may have been done all the same (the server saves, then answers), and
    // sent again it may count twice: say so. Not signing in or out, nor a device that knew it was offline.
    const blind = body !== undefined && !hasId(body) && navigator.onLine !== false && !/^\/api\/(login|logout|auth\/code)$/.test(path);
    const tooLate = () => {
      noteIssue('api', '等不到回复', path.split('?')[0]);
      const e = new Error(blind ? NO_REPLY() : zhEn('网络太慢，等了很久没有回复，请稍后重试', 'The network is too slow: no answer came. Try again later')); e.network = true; e.timeout = true; return e;
    };
    let r;
    const waiting = aiWait(path, body);
    const cut = () => { noteIssue('api', '网络连接失败', path.split('?')[0]); const e = new Error(blind ? NO_REPLY() : '网络连接失败，请检查网络'); e.network = true; return e; };
    const unsure = what => {
      noteIssue('api', what, path.split('?')[0]);
      const e = new Error(blind ? NO_REPLY() : hasId(body) ? zhEn('没收到回复，请再试一次，不会重复提交', 'No reply. Try again: it will not be submitted twice') : '网络连接失败，请检查网络');
      e.network = true; e.unsure = true; return e;
    };
    try { r = await fetch(path, opt); } catch (x) { clearTimeout(timer); waiting(); if (late) throw tooLate(); if (signal && signal.aborted) throw x; throw cut(); }
    let broke = null;
    const t = await r.text().catch(x => { broke = x || new Error('cut'); return ''; });
    clearTimeout(timer); waiting();
    if (broke && late) throw tooLate();
    if (broke && signal && signal.aborted) throw broke;  // the page itself let it go: no fault of the network
    let j = null; try { j = t ? JSON.parse(t) : null; } catch (x) { /* not JSON: a page from something in between */ }
    const ours = !!j && typeof j === 'object';
    // 200, but the answer broke off half way or is not ours (a sign-in page of the network, 2026-12-15): no answer came.
    // Taken for an empty one, a text was kept on the phone with nothing in it, a wrong mark was shown, and a record
    // waiting on the device was dropped as sent. unsure: what was sent may have been saved (the server saves, then answers).
    if (r.ok && !ours) throw unsure(broke ? '回复没有收全' : '回复不是语流的内容');
    if (!ours) j = {};
    aiQuotaSeen(r.headers.get('X-Flow-AI-Quota'), r.ok);
    if (!r.ok) {
      if (r.status >= 500) noteIssue('api', `服务器返回 ${r.status}`, path.split('?')[0]);  // 4xx are answers (a wrong password …), not faults
      // No message of ours (an nginx page while the server restarts, a gateway timeout, an upload too large): plain words,
      // no status code (UI audit 2026-11-25: 「请求失败（502）」 on every page during a release). The server's own messages stay.
      const plain = r.status === 413 ? '内容太大，传不上去，换小一点的再试' : r.status >= 500 || r.status === 429 ? '服务暂时有点忙，请稍后重试' : '没有成功，请稍后重试';
      const e = new Error(j.error || plain); e.status = r.status; e.field = j.field; e.code = j.code;
      e.noRoute = r.status === 404 && (j.error === '接口不存在' || j.error === 'Not found');  // the server went back to a version without it
      e.ours = typeof j.error === 'string';  // the server's own refusal, not a page of nginx or of something in between
      if (j.code === 'check_already_answered') e.firstCorrect = j.first_correct;
      // Signed out on the server (30 days away, a password change, 退出所有设备): say so and offer to sign in again.
      if (r.status === 401 && S.user && !quiet && !/^\/api\/(login|register|auth\/)/.test(path)) {
        S.user = null; S.csrf = ''; e.message = '登录已过期，请重新登录';
        if (sheetEl.hidden) setTimeout(() => openLogin('登录已过期，请重新登录。登录后会回到这一页。'), 0);
      }
      // under 14 without a guardian's agreement: the AI on the learner's own words waits for it (81-privacy.js)
      if (r.status === 403 && j.code === 'guardian' && !quiet) setTimeout(() => guardianSheet(), 0);
      // 数据存放在香港 or 用户协议 not agreed on the server while this page thought they were (drawn from the copy kept on
      // the phone, or withdrawn on another device; feedback #1, 2026-11-25: 单词 stuck on 「重试」): read the account again
      // and let the router show the consent page (one line, 「同意，继续学习」, then 导出 / 注销 / 退出), once in a while
      if (r.status === 403 && j.code === 'storage' && S.user && !quiet && Date.now() - (request.held || 0) > 3000) {
        request.held = Date.now();
        setTimeout(() => { dataForget(); S.home = null; route(); }, 0);
      }
      // the day's AI stop (ai_routes.day_full: 429 code ai_day_full, back at 00:00 Beijing): also what still works.
      // AI voice says its own line (01-audio-offline.js).
      if (j.code === 'ai_day_full' && !path.startsWith('/api/next/tts')) e.message = (j.error || '今天的 AI 用量已满，北京时间 00:00 恢复。') + zhEn('学材料、背单词、复习和做题照常能用。', ' Texts, words, review and exercises still work.');
      throw e;
    }
    return { j, t };
  }
  // A streamed answer has no X-Flow-AI-Quota header: its result says how many are left (a number, null with no ceiling); the last
  // one used says so, once a day, as aiQuotaSeen does
  function aiQuotaLeft(n) {
    if (n !== 0) return;
    const mark = bjDay() + ':out';
    let told = AIQ.told; try { told = localStorage.getItem('flow.aiQuotaTold') || told; } catch (e) { /* the memory copy */ }
    if (told === mark) return;
    AIQ.told = mark; try { localStorage.setItem('flow.aiQuotaTold', mark); } catch (e) { /* the memory copy */ }
    setTimeout(() => toast('今天的 AI 次数用完了，北京时间 00:00 重置；学材料、背单词和做题照常能用'), 800);
  }
  // A POST the server may answer as a stream of events (口语提速, 2026-12-09: /api/next/dialog on a scene, FLOW_DIALOG_STREAM):
  // `event: heard|sentence|audio|result|error` + `data: {json}`, each call of on(name, data) as it arrives; resolves to the
  // result's JSON ({result, remaining, request_id}, the same as api() gives). Where the browser cannot read a stream, the server
  // answers with plain JSON (switch off or an old server), a stream breaks before its result, or the first answer is an error:
  // the same request goes again as an ordinary one (same request_id: the server gives a kept answer again, no second charge).
  const CAN_STREAM = typeof ReadableStream !== 'undefined' && typeof TextDecoder !== 'undefined' && typeof fetch === 'function';
  async function requestStream(path, body, on) { const j = await streamOnce(path, body, on); answered(body); return j; }
  async function streamOnce(path, body, on) {
    const owner = snapOwner();
    const whole = async () => {
      if (owner !== snapOwner()) throw new Error(zhEn('账号已切换', 'Account changed'));  // never sent again for the next account
      return (await request(path, body)).j;
    };
    if (!CAN_STREAM) return (await requestTwice(path, body, undefined, owner)).j;
    await DATA.ready;
    const headers = { 'Content-Type': 'application/json', 'X-Requested-With': 'flow', Accept: 'text/event-stream' };
    if (uiLang() === 'en') headers['X-Flow-Lang'] = 'en';
    if (S.csrf) headers['X-CSRF-Token'] = S.csrf;
    let r;
    try { r = await fetch(path, { method: 'POST', credentials: 'same-origin', headers, body: JSON.stringify(body) }); }
    catch (x) { return whole(); }
    const type = r.headers.get('Content-Type') || '';
    if (!r.ok) {
      // an error comes as it does for request(): the server's own words, else plain ones; a sign-in that ended, a refused
      // guardian or storage consent go the long way (request() has the sheets for them)
      const t = await r.text().catch(() => ''); let j = {}; try { j = t ? JSON.parse(t) : {}; } catch (x) { /* not JSON */ }
      if (r.status === 401 || (r.status === 403 && (j.code === 'guardian' || j.code === 'storage')) || j.code === 'ai_day_full') return whole();
      if (r.status >= 500) noteIssue('api', `服务器返回 ${r.status}`, path.split('?')[0]);
      const e = new Error(j.error || (r.status === 413 ? '内容太大，传不上去，换小一点的再试' : r.status >= 500 || r.status === 429 ? '服务暂时有点忙，请稍后重试' : '没有成功，请稍后重试'));
      e.status = r.status; e.code = j.code; throw e;
    }
    if (!/text\/event-stream/.test(type) || !r.body) {
      const t = await r.text().catch(() => ''); let j = null; try { j = JSON.parse(t); } catch (x) { /* not JSON */ }
      if (j && j.result) { dataForget(); return j; }
      return whole();
    }
    let result = null, failed = null;
    try {
      const rd = r.body.getReader(), dec = new TextDecoder();
      let buf = '';
      const take = chunk => {
        let name = 'message', data = '';
        chunk.split('\n').forEach(line => { if (line.startsWith('event:')) name = line.slice(6).trim(); else if (line.startsWith('data:')) data += line.slice(5).trim(); });
        if (!data) return;
        let d; try { d = JSON.parse(data); } catch (x) { return; }
        if (name === 'result') result = d; else if (name === 'error') failed = d;
        try { on(name, d); } catch (x) { /* the page must not stop the stream */ }
      };
      for (;;) {
        const { value, done } = await rd.read();
        if (value) buf += dec.decode(value, { stream: !done });
        let k;
        while ((k = buf.indexOf('\n\n')) >= 0) { take(buf.slice(0, k)); buf = buf.slice(k + 2); }
        if (done) { if (buf.trim()) take(buf); break; }
      }
    } catch (x) { /* broken: below */ }
    if (result) { dataForget(); aiQuotaLeft(result.remaining); return result; }
    if (failed) { const e = new Error(failed.error || '服务暂时有点忙，请稍后重试'); e.status = failed.status; throw e; }
    return whole();
  }
  // Reading goes through the data layer (05-data.js: shared, kept a short while, preloaded). Sending waits until the
  // server has said who is signed in (the page may first be drawn from the copy kept on the phone), and empties the
  // data layer's memory, since what was sent may change what the pages show.
  // Sent twice with the same id, the server does it once and answers the second time from what it kept: an AI request
  // (request_id: run_job), a review or a practice (operation_id), an answer to a reading question (its round).
  function hasId(body) { return !!body && ['request_id', 'operation_id', 'round_id'].some(k => typeof body[k] === 'string' && !!body[k]); }
  // Something sent whose answer did not arrive whole goes once more, word for word, when it has an id (A0 2026-12-15: the
  // AI use is already counted, so without it the learner would have to tap again to see the answer). Not for the next
  // account, not once the page let it go, and never without an id: it could count twice.
  async function requestTwice(path, body, signal, owner) {
    try { return await request(path, body, false, signal); }
    catch (e) {
      if (!e.unsure || !hasId(body) || owner !== snapOwner() || (signal && signal.aborted)) throw e;
      try { return await request(path, body, false, signal); }
      catch (again) {
        // Not a new id here: the first one may well have been done, and a new one would be a second use of the AI.
        if (again.code === 'request_reused') throw new Error(zhEn('没收到回复，可能已经有结果了，请到练习记录里看看', 'No reply. The result may be in your practice history'));
        // The server away (a release) or a page of a proxy says nothing of the first one, which may be done: still 「no reply」,
        // so a review waits in the queue with its id and is not made a second time under a new one (Q1 2026-12-15).
        if (again.status >= 500 || (again.status && !again.ours)) throw e;
        throw again;
      }
    }
  }
  async function api(path, body, signal) {
    if (body === undefined) return dataGet(path);
    const owner = snapOwner();
    if (body && typeof body === 'object') OUTBOX.owners.set(body, owner);
    await DATA.ready;
    if (owner !== snapOwner()) throw new Error(zhEn('账号已切换', 'Account changed'));
    let reply;
    try { reply = await requestTwice(path, body, signal, owner); }
    catch (e) {
      // A caller may create a fresh body for offline replay. Never attribute a late failure to the next account.
      if (e.network && owner !== snapOwner()) throw new Error(zhEn('账号已切换', 'Account changed'));
      // the kept request_id (sameRid) met content the server reads itself and that changed since (an edited 背稿): a new id, once
      if (e.code !== 'request_reused' || !body || typeof body.request_id !== 'string') throw e;
      if (owner !== snapOwner()) throw new Error(zhEn('账号已切换', 'Account changed'));  // never resent for the next account
      dropRid(body.request_id);
      body = { ...body, request_id: rid(body.request_id.split('-')[0] || 'rq') };
      OUTBOX.owners.set(body, owner);
      reply = await requestTwice(path, body, signal, owner);
    }
    const { j } = reply;
    answered(body);
    dataForget();
    return j;
  }
  const ICON = {
    play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
    speak: '<svg viewBox="0 0 24 24"><path d="M4 10v4h4l5 4V6L8 10zM16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/></svg>',
    eye: '<svg viewBox="0 0 24 24"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    star: '<svg viewBox="0 0 24 24"><path d="m12 3 2.8 5.8 6.2.9-4.5 4.4 1 6.2L12 17.4l-5.5 2.9 1-6.2L3 9.7l6.2-.9z"/></svg>',
    trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
    stop: '<svg viewBox="0 0 24 24"><rect x="6.5" y="6.5" width="11" height="11" rx="2"/></svg>',
  };
  const playIcon = (on, size) => (on ? ICON.stop : ICON.play).replace('<svg', `<svg width="${size || 18}" height="${size || 18}" fill="currentColor"`);
  const skeleton = () => '<div class="skeleton" aria-hidden="true"><i class="t"></i><i class="s"></i><i class="b"></i><i></i><i></i><i class="s"></i></div>';
  const doneRing = '<svg class="done-ring" viewBox="0 0 72 72" aria-hidden="true"><circle cx="36" cy="36" r="30"/><path d="M24 37l8 8 16-17"/></svg>';
  function level() { return (S.home && S.home.level) || (S.guest && S.guest.level) || 'B1'; }
  // 路径 × 场景 第一期 (2026-12-01): on the 内测版 only (next_service.phase1, carried by the session); every part asks
  // this, and off, every page is as before
  function phase1On() { return !!(S.home && S.home.session && S.home.session.paths); }
  // 雅思备考 (2026-12-08, ielts/split.md): its own switch, the same way (next_service.ielts); the IELTS speaking practice there
  // already does not ask it
  function ieltsOn() { return !!(S.home && S.home.session && S.home.session.ielts); }
  // 导入文件 (B4, 2026-12-15): subtitle files and PDFs read in the browser into the paste box; 内测版 only. Not in the
  // HarmonyOS app yet: its shell up to 1000002 has no file picker for web pages (语流 C4; 1000003 adds one, to be tried on a phone first)
  function importFilesOn() {
    if (window.FlowApp && window.FlowApp.platform === 'harmony') return false;
    return !!(S.home && S.home.session && S.home.session.import_files);
  }
  // 内置题选项的显示顺序 (B4, 5.11, 2026-12-15): the built-in reading questions had the answer at B far more often than
  // chance, so each question shows its options in an order fixed by its key (the text's id and the question's number):
  // the same every time and on every device, different from question to question. Only the screen changes: the
  // buttons still send the option's own number (data-o / data-bf), so answers and the records kept are as before.
  function optionOrder(key, n) {
    let h = 2166136261;
    const s = String(key);
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    const out = [];
    for (let i = 0; i < n; i++) out.push(i);
    for (let i = n - 1; i > 0; i--) {
      h = (Math.imul(h ^ (h >>> 15), 2246822507) + 0x6D2B79F5) >>> 0;
      const j = h % (i + 1), t = out[i]; out[i] = out[j]; out[j] = t;
    }
    return out;
  }
  function hasProfile() { return S.user ? !!(S.home && S.home.profile) : !!(S.guest && S.guest.level); }
  // goal: 今日 also ranks a guest's texts by the main 学习目的 kept on the device (the server only ranks by it, stores nothing)
  function guestQuery(first, goal) {
    if (S.user) return '';
    const g = S.guest || {};
    return (first ? '?' : '&') + 'level=' + encodeURIComponent(g.level || 'B1') + (g.themes && g.themes.length ? '&themes=' + encodeURIComponent(g.themes.join(',')) : '')
      + (goal && g.goal ? '&goal=' + encodeURIComponent(g.goal) : '');
  }
  function enter(el) { if (!el) return; el.classList.remove('enter'); void el.offsetWidth; el.classList.add('enter'); }
  const ST_LABEL = { untouched: '还没接触', met: '读到过', used: '用出来过', watch: '需要留意', tried: '做对过', solid: '做题已验证' };  // next_service.STATUS_LABEL
  function nodeChip(n) { const st = n.status || 'untouched'; return `<a class="node-chip st st-${esc(st)}" href="#/graph/${encodeURIComponent(n.id || n.node)}" title="${esc(ST_LABEL[st] || '')}" aria-label="${esc(n.title)}，${esc(ST_LABEL[st] || '')}">${esc(n.title)}</a>`; }
  // Input: coarse pointer = finger. Hover-only affordances and keyboard hints are adjusted for it.
  const TOUCH = matchMedia('(pointer: coarse)').matches;
  // 平板 (an iPad either way up, a big Android tablet; not a phone held sideways, which is under 600 high, nor a computer):
  // the review card takes the whole width, its left and right thirds answer to the screen's edges (60-review.js,
  // 99-zz-tablet.css). TABLET_WIDE (sideways, or a 12.9" upright): the back in two columns. Asked again when they change.
  const TABLET = matchMedia('(pointer: coarse) and (min-width: 700px) and (min-height: 600px)');
  const TABLET_WIDE = matchMedia('(pointer: coarse) and (min-width: 960px) and (min-height: 600px)');
  const isTyping = e => !!(e && e.target && e.target.closest && e.target.closest('input:not([type=checkbox]):not([type=radio]),textarea,select,[contenteditable]'));
  const srEl = document.getElementById('sr');
  let announceTimer;
  function announce(t) {
    if (!srEl || !t) return;
    // A superseded title must not reappear after an account change.
    clearTimeout(announceTimer);
    srEl.textContent = '';
    announceTimer = setTimeout(() => { srEl.textContent = t; }, 40);
  }
  // Scroll so an element sits just below the sticky header (and the study step bar when there is one).
  function bringIntoView(el, smooth) {
    if (!el) return;
    const steps = view.querySelector('.steps');
    const off = topBarH() + (steps && !steps.contains(el) ? steps.offsetHeight : 0) + 10;
    scrollTo({ top: Math.max(0, el.getBoundingClientRect().top + scrollY - off), behavior: smooth === false || REDUCED ? 'auto' : 'smooth' });
  }

