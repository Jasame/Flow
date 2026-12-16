  /* ---------- the speaking route: role-play scenes from ordering a coffee to answering a sceptical boss ---------- */
  // 查词 1.1 in speaking (B2's tapToLookup, 30-lookup.js): one line above a block says its English words can be tapped (no
  // underline, B9). What the learner said, and a correction of it, is their own (own: nothing of it is kept); the AI's lines
  // and expressions are not. Chinese explanations ([data-zh], [data-ex]) are never split into words.
  const TAP_NOTE = '<p class="tiny muted tap-note">英文单词点一下可以查词</p>';
  const tapEach = (root, sel, own, pack) => { if (root) root.querySelectorAll(sel).forEach(el => tapToLookup(el, { own: !!own, pack: pack || null })); };
  async function speakView() {
    const d = await api('/api/next/speak' + guestQuery(true));
    const LV = { A2: '入门', B1: '中级', B2: '中高级', C1: '高级' };
    view.innerHTML = `<div class="stack speak-path"><div><div class="head-ai"><h1 class="h1">口语路线</h1>${aiTag('对话里的角色由 AI 扮演')}</div>
        <p class="muted small">AI 扮演店员、房东、面试官……你用英文完成任务，说或打字都行。</p>
        <details class="basis"><summary>怎么练</summary><p class="small">每说一句，AI 会顺手纠正一处，并按你的回答放慢或加深一点；结束时告诉你哪里说得好、哪里要改。练过的情景过两周会回来：第 2 轮多一条要求，第 3 轮换角色。</p></details></div>
      ${d.next ? (n => `<a class="btn primary block" href="#/speak/${encodeURIComponent(d.next)}">下一个：${esc(n.title)}${n.rounds ? ` · 第 ${n.round} 轮` : ''}<span aria-hidden="true">→</span></a>`)(d.items.find(x => x.id === d.next)) : ''}
      <p class="small muted">${d.round_two ? `${d.total} 个情景都练过了，现在是复练：练过的情景会多一条要求，或者换角色再演一次。` : `已完成 ${d.done} / ${d.total} 个情景`}</p>
      <a class="card flat ielts-entry" href="#/speak/ielts" data-tap="speak-ielts"><span class="stack-xs"><b>雅思口语练习 · Part 1 和 Part 2</b>
        <span class="tiny muted">模拟考官提问、话题卡计时，按四项标准给 AI 估计分（练习用，不是官方成绩）</span></span><span class="go" aria-hidden="true">›</span></a>
      ${['A2', 'B1', 'B2', 'C1'].map(lv => { const xs = d.items.filter(x => x.level === lv); return xs.length ? `<section class="stack-s section"><h2 class="h2">${lv} · ${LV[lv]}</h2>
        <div class="plist">${xs.map(x => `<a class="nrow ${x.done ? 'st st-solid' : 'st st-untouched'}" href="#/speak/${encodeURIComponent(x.id)}"><i class="dot" aria-hidden="true"></i>
          <span class="t"><b>${esc(x.title)}</b><span class="tiny muted">${esc(zhEn(`你：${x.me} · AI：${x.ai}`, `You: ${x.me} · AI: ${x.ai}`))}${x.rounds ? ` · 练过 ${x.rounds} 轮` : ''}</span></span><span></span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div></section>` : ''; }).join('')}</div>`;
  }
  // 「这一轮 AI 按你的回答放慢了 2 次、加深了 1 次。」: one sentence, put together in the page's language
  function pacedLine(p) {
    const times = n => (n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`);
    const easy = p.easier ? zhEn(`放慢了 ${p.easier} 次`, `slowed down ${times(p.easier)}`) : '';
    const hard = p.harder ? zhEn(`加深了 ${p.harder} 次`, `stepped up ${times(p.harder)}`) : '';
    return zhEn(`这一轮 AI 按你的回答${easy}${easy && hard ? '、' : ''}${hard}。`, `This round the AI ${[easy, hard].filter(Boolean).join(' and ')} to match your answers.`);
  }
  async function speakScene(sid) {
    const d = await api('/api/next/speak' + guestQuery(true)), x = d.items.find(s => s.id === sid);
    if (!x) { view.innerHTML = '<div class="empty"><p>没有这个情景。</p><a class="btn" href="#/speak">口语路线</a></div>'; return; }
    const hist = [], paced = { easier: 0, harder: 0 };
    // round 2, 3…: one more requirement (even rounds) or the roles swapped (odd rounds from 3); scenarios.mode_of
    const swap = x.mode === 'swap', again = x.rounds > 0;
    const goals = swap ? x.swap_goals : x.goals;
    view.innerHTML = `<div><a class="link small" href="#/speak">← 口语路线</a></div>
      <div class="stack"><div><span class="kicker">情景对话 · ${esc(x.level)}${again ? ` · 第 ${x.round} 轮` : ''}</span><h1 class="h1">${esc(x.title)}</h1>${x.title_en ? `<div class="title-en">${esc(x.title_en)}</div>` : ''}
        ${aiPartner()}<p class="small">${swap ? `这一轮换过来：你扮演${esc(x.ai)}，AI 扮演${esc(x.me)}。情景还是：` : ''}<span data-zh>${esc(x.brief)}</span></p></div>
      <div class="scene-goals"><div class="kicker">你的任务${swap ? `（你是${esc(x.ai)}）` : ''}</div><ol class="steps-list small">${goals.map(g => `<li><span data-zh>${esc(g)}</span></li>`).join('')}
        ${x.mode === 'challenge' ? `<li class="round-extra"><b>这一轮多一条：</b><span data-zh>${esc(x.challenge)}</span></li>` : ''}</ol></div>
      ${swap ? '' : `<details class="useful"><summary class="small">用得上的说法（${x.useful.length}）</summary><div class="plist">${x.useful.map(u => `<div class="crow">${sayIcon(`data-say="${esc(u.text)}"`, '朗读')}<span><span class="en">${esc(u.text)}</span><span class="tiny muted" data-zh>${esc(u.meaning)}</span></span></div>`).join('')}</div></details>`}
      <div class="chat" id="chat" data-ex-block></div>
      <div id="dlgIn" class="stack-s" hidden><div class="tiny muted" id="dlgHint"></div>
        <div class="chat-in"><textarea id="dlgText" rows="2" maxlength="480" lang="en" enterkeyhint="send" placeholder="${zhEn('用英文回答，或者点录音键说出来', 'Type or record in English')}"></textarea>${recBtn('dlgMic', '说出来')}<button class="btn primary" id="dlgSend" data-own-wait>发送</button></div>
        <div class="row between"><span class="tiny muted" id="dlgCount"></span><button class="btn small ghost" id="dlgEnd">结束并看反馈</button></div></div>
      <div class="dlg-go"><button class="btn primary block" id="dlgStart">开始对话</button></div><div id="dlgOut"></div><div id="histFold"></div></div>`;
    const before0 = historyFold(document.getElementById('histFold'), 'dialog', 'scene-' + sid);  // 之前练过 (86-history.js): under the main button, gone once the talk starts
    speakTablet(view, before0);  // a tablet: the whole screen, tasks and 用得上的说法 in a right column, the record key large (46-speak-tablet.js)
    view.querySelectorAll('[data-say]').forEach(b => b.onclick = () => TTS.say(b.dataset.say));
    const chat = view.querySelector('#chat');
    const paused = () => !!chat.paused && chat.paused();  // on a tablet: reading back, or a hand on the page (46-speak-tablet.js)
    const bubble = (role, text, extra) => {
      chat.insertAdjacentHTML('beforeend', `<div class="msg ${role}"><div class="b" translate="no">${esc(text)}</div>${extra || ''}</div>`);
      const m = chat.lastElementChild; tapEach(m, '.b', role === 'me'); tapEach(m, '.fix', true);
      if (!paused()) m.scrollIntoView({ block: 'nearest', behavior: REDUCED ? 'auto' : 'smooth' });
      return m;
    };
    // a line already on the page said again as the stream or the result has it (口语提速): the words tappable again. A new
    // .b each time: tapToLookup takes a block once, and the old one's listener would look a word up a second time (B8).
    const setBubble = (m, text, mine) => { const b = m.querySelector('.b'); if (b.textContent === text) return; const n = b.cloneNode(false); n.removeAttribute('data-tapped'); n.innerHTML = esc(text); b.replaceWith(n); tapEach(m, '.b', mine); };
    // 8 lines a round (output_service.DIALOG_LINES): then only 结束并看反馈, which the server takes whatever the length
    const FULL = 8, full = () => mine() >= FULL;
    const busy = on => { ['#dlgSend', '#dlgEnd', '#dlgMic', '#dlgText'].forEach(s => { const b = view.querySelector(s); if (b) b.disabled = (on && s !== '#dlgText') || (s !== '#dlgEnd' && full()); }); };  // the box only when the round is full
    const showInput = () => { const box = view.querySelector('#dlgIn'); if (box && !box.hidden && !paused()) box.scrollIntoView({ block: 'end', behavior: REDUCED ? 'auto' : 'smooth' }); };
    const mine = () => hist.filter(h => h.role === 'me').length;
    let lastRid = '';  // the request id of the latest turn: the end's is the record's (改完再说一遍, 86-history.js)
    // on: the page takes the answer as it comes (口语提速, requestStream: heard / sentence / audio events, then the result); where the
    // server or the browser has no stream the answer is whole and the same
    async function turn(body, on) {
      busy(true);
      try {
        const req = { scenario: sid, history: hist, request_id: (lastRid = sameRid('sp', [sid, hist, body])), ...body };
        const response = on && !body.end ? await requestStream('/api/next/dialog', req, on) : await api('/api/next/dialog', req);
        if (on && response.replayed) on('replay', response.replay_audio || []);
        return response.result;
      }
      catch (e) { toast(e.message); return null; } finally { busy(false); }
    }
    view.querySelector('#dlgStart').onclick = async e => {
      if (!S.user) { needLogin('登录后可以和 AI 做情景对话。'); return; }
      const btn = e.currentTarget; btn.disabled = true; btn.innerHTML = '<span class="spin"></span>';
      const before = document.getElementById('histFold'); if (before) before.remove();
      // 口语提速: a first-time opening is written to the page as it comes and its first sentence said at once (a kept one is one answer)
      const live = { ai: null, texts: [], urls: [], next: 0, playing: false, done: false, sounded: false };
      const pump = () => {
        if (live.playing || !chat.isConnected) return;
        const u = live.urls[live.next], t = live.texts[live.next];
        if (u) { live.next++; live.playing = true; live.sounded = true; SV.playUrl(u, t || '', () => { live.playing = false; pump(); }, { title: '语流 · 口语情景' }); }
        else if (t && live.done && live.sounded) { live.next++; live.playing = true; SV.say(t, () => { live.playing = false; pump(); }, { voice: live.voice, title: '语流 · 口语情景' }); }
      };
      const r = await turn({}, (name, d) => {
        if (name === 'sentence') {
          live.texts[d.i] = d.text; const line = live.texts.filter(Boolean).join(' ');
          if (!live.ai) { btn.parentNode.remove(); live.ai = bubble('ai', line); } else setBubble(live.ai, line, false);
        } else if (name === 'audio') { live.urls[d.i] = d.url; pump(); }
      });
      if (!r) { if (live.ai) live.ai.remove(); if (!btn.isConnected) { chat.insertAdjacentElement('afterbegin', btn.parentNode || btn); } btn.disabled = false; btn.textContent = '开始对话'; return; }
      live.done = true; live.voice = r.voice;
      if (btn.isConnected) btn.parentNode.remove();
      const note = `<div class="scene small"${r.scene ? ' data-ex' : ''}>${esc(r.scene || '')}${r.role ? zhEn(`（AI 扮演：${esc(r.role)}）`, ` (AI plays: ${esc(r.role)})`) : ''}</div>${TAP_NOTE}`;
      if (live.ai) { live.ai.insertAdjacentHTML('beforebegin', note); setBubble(live.ai, r.reply, false); }
      else { chat.insertAdjacentHTML('beforeend', note); bubble('ai', r.reply); }
      if (live.sounded) pump(); else speakReply(r.reply, r.voice);
      hist.push({ role: 'ai', text: r.reply });
      view.querySelector('#dlgIn').hidden = false; showInput(); if (!TOUCH) view.querySelector('#dlgText').focus({ preventScroll: true });
    };
    // The AI's line in its role's voice (r.voice, scenarios.voice_for), which the server began making along with the reply
    // (声音接力), so it is usually there at once. SV.say waits for it with 「正在准备朗读…」 rather than switch to the browser
    // voice for being a few seconds late (the owner hears that as a robot); the browser voice only when the server cannot
    // give it, and one line says why. Played as SV plays (#78): Web Audio where it can, so an iPhone keeps the first word.
    function speakReply(text, voice, onstart) {
      if (!voice || !SV.on()) { TTS.say(text); return false; }
      SV.say(text, null, { voice, title: '语流 · 口语情景', onstart });
      return true;
    }
    // 说完就显示进度: from the moment an answer is sent, a line at the end of the chat says what is happening and for how
    // long (the seconds are not read aloud); a recording that did not get through stays to be sent again, not said twice.
    function waiting(spoken) {
      const el = document.createElement('div'), t0 = Date.now();
      el.className = 'dlg-wait small muted'; el.setAttribute('role', 'status');
      el.innerHTML = `<span class="spin" aria-hidden="true"></span><span>${spoken ? '正在听你说的…' : '对方正在回…'}</span> <span class="secs" aria-hidden="true">0 秒</span>`;
      const secs = el.querySelector('.secs'), timer = setInterval(() => { secs.textContent = Math.floor((Date.now() - t0) / 1000) + ' 秒'; }, 1000);
      chat.append(el); if (!paused()) el.scrollIntoView({ block: 'nearest', behavior: REDUCED ? 'auto' : 'smooth' });
      return {
        el,
        done() { clearInterval(timer); el.remove(); },
        failed(again) {
          clearInterval(timer);
          el.innerHTML = '<span>这段录音没有发出去。</span> <button class="btn small" type="button" data-own-wait>重发这段录音</button>';
          el.querySelector('button').onclick = () => { el.remove(); again(); };
        },
      };
    }
    async function send(text, blob) {
      if (full()) return;
      let w = waiting(!!blob);
      const t0 = performance.now();
      let body;
      try { body = blob ? { audio: await MIC.payload(blob) } : { text }; } catch (e) { w.done(); toast(e.message); return; }
      // 口语等待 (field_service.speak_wait): numbers only, from the answer sent to the AI's voice beginning
      const live = { me: blob ? null : bubble('me', text), ai: null, texts: [], urls: [], next: 0, playing: false, firstAt: null, resultAt: 0, sounded: false };
      if (live.me) live.me.after(w.el);  // typed: the line shows at once, the wait under it
      const waitSent = (sound, server) => beacon('/api/next/speakwait', { mode: blob ? 'spoken' : 'typed', voice: server ? 'server' : 'browser', ai: Math.round(live.firstAt == null ? live.resultAt : live.firstAt), sound: sound == null ? null : Math.round(sound), total: Math.round(sound == null ? (live.firstAt == null ? live.resultAt : live.firstAt) : sound) });
      const pump = () => {
        if (live.playing) return;
        const u = live.urls[live.next], i = live.next, text = live.texts[i];
        // a sentence the server had not made when the result came (no audio event: it waits at most 12 s) is asked for the usual way
        if (!u && live.done && !live.replayed && text) { live.next++; live.playing = true; live.sounded = true; SV.say(text, () => { live.playing = false; pump(); }, { voice: live.voice, title: '语流 · 口语情景', onstart: i === 0 ? () => waitSent(performance.now() - t0, true) : null }); return; }
        if (!u) return;
        live.next++; live.playing = true; live.sounded = true;
        SV.playUrl(u, text || '', () => { live.playing = false; pump(); }, { title: '语流 · 口语情景', onstart: i === 0 ? () => waitSent(performance.now() - t0, true) : null });
      };
      const on = (name, d) => {
        if (name === 'replay') {
          live.replayed = true;
          // A broken stream may already have played some clips. Keep the cursor.
          d.forEach((clip, i) => { live.texts[i] = clip.text; live.urls[i] = clip.url; });
        } else if (name === 'heard' && blob && !live.me && d.text) { w.done(); live.me = bubble('me', d.text); w = waiting(false); live.me.after(w.el); }
        else if (name === 'sentence' && typeof d.text === 'string') {
          if (live.firstAt == null) live.firstAt = performance.now() - t0;
          live.texts[d.i || 0] = d.text;
          const all = live.texts.filter(Boolean).join(' ');
          if (!live.ai) { w.done(); live.ai = bubble('ai', all); } else setBubble(live.ai, all, false);
        } else if (name === 'audio' && typeof d.url === 'string') { live.urls[d.i || 0] = d.url; pump(); }
      };
      const r = await turn(body, on);
      live.resultAt = performance.now() - t0;
      if (!r) {
        if (live.ai) live.ai.remove();
        if (blob) { if (live.me) live.me.remove(); w.failed(() => send('', blob)); return; }
        w.done(); if (live.me) live.me.remove();
        const box = view.querySelector('#dlgText'); if (box && !box.value) box.value = text;  // typed: back in the box
        return;
      }
      w.done();
      const me = r.heard || text;
      // 按回答调难度 (scenarios.pace): the AI's next line follows this answer's length and mistakes; say so in one line
      const pace = r.pace === 'easier' ? '放慢了一点' : r.pace === 'harder' ? '加深了一点' : '';
      if (pace) paced[r.pace] += 1;
      const fixes = r.corrections || (r.correction ? [r.correction] : []);
      const meExtra = (fixes.map(c => `<div class="fix tiny"><del translate="no">${esc(c.original)}</del> → <b translate="no">${esc(c.better)}</b> <span class="muted" data-ex>${esc(c.why)}</span></div>`).join('')
        + (pace ? `<div class="pace tiny muted" data-pace="${r.pace}">↳ AI 按你的回答${pace}</div>` : ''));
      if (live.me) { setBubble(live.me, me, true); live.me.insertAdjacentHTML('beforeend', meExtra); tapEach(live.me, '.fix', true); } else bubble('me', me, meExtra);
      hist.push({ role: 'me', text: me, ...(fixes.length ? { fix: fixes.map(c => c.original) } : {}) });  // what was corrected: the summary does not praise it
      if (live.ai) setBubble(live.ai, r.reply, false); else bubble('ai', r.reply);
      hist.push({ role: 'ai', text: r.reply });
      // the voice: the sentences the stream gave are playing (or played); otherwise now, as before
      live.done = true; live.voice = r.voice;
      if (live.texts.some(Boolean) && SV.on() && r.voice) pump();  // sentences came by stream: the ones still without a sound follow the others
      else if (live.replayed && !live.sounded) waitSent(null, false);
      else if (!live.replayed && !live.sounded && !live.urls.length && !speakReply(r.reply, r.voice, () => waitSent(performance.now() - t0, true))) waitSent(null, false);
      const hint = view.querySelector('#dlgHint');
      const say = r.say ? `<span class="say-line">${r.hint ? '可以说' : '提示：可以说'} <b lang="en" translate="no">${esc(r.say)}</b>${sayIcon('id="dlgSay"', '朗读这句')}</span>` : '';
      hint.innerHTML = r.hint ? exHint(r.hint, zhEn('', ' ') + say) : say;
      const sb = hint.querySelector('#dlgSay'); if (sb) sb.onclick = () => TTS.say(r.say);
      const n = mine(); view.querySelector('#dlgCount').textContent = n >= FULL ? `这一轮说满 ${FULL} 句了，点「结束并看反馈」`
        : n < 4 ? `已经说了 ${n} 句，说到 4 句左右就可以看反馈` : `已经说了 ${n} 句，可以看反馈了`;
      busy(false); showInput();
    }
    view.querySelector('#dlgSend').onclick = () => { const t = view.querySelector('#dlgText'); const v = t.value.trim(); if (!v) return; t.value = ''; send(v); };
    view.querySelector('#dlgText').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); view.querySelector('#dlgSend').click(); } });
    const mic = view.querySelector('#dlgMic'); mic.dataset.ownWait = ''; mic.onclick = () => MIC.toggle(mic, 30, b => send('', b));
    view.querySelector('#dlgEnd').onclick = async e => {
      if (mine() < 1) { toast('先说一两句再看反馈'); return; }
      const btn = e.currentTarget; btn.innerHTML = '<span class="spin"></span>';
      const r = await turn({ end: true }); if (!r) { btn.textContent = '结束并看反馈'; return; }
      view.querySelector('#dlgIn').hidden = true; TTS.stop();
      view.querySelector('#dlgOut').innerHTML = `<div class="result enter stack" data-ex-block>${aiMark('总结和建议由 AI 生成，仅供参考')}${TAP_NOTE}<div class="card verdict"><span class="dot"></span><div data-ex>${esc(r.summary)}</div></div>
        ${r.good.length ? `<div class="stack-s"><b>说得好的句子</b>${r.good.map(g => `<div class="small text" translate="no">${esc(g)}</div>`).join('')}</div>` : ''}
        ${r.fixes.length ? `<div class="stack-s"><b>要改的地方</b>${fixesHTML(r.fixes)}</div><div class="redo-host" id="dlgRedo"></div>` : ''}
        ${r.challenge ? `<div class="round-extra small"><b>这一轮的要求：</b><span data-zh>${esc(r.challenge)}</span>${typeof r.challenge_met === 'boolean' ? (r.challenge_met ? ' <span class="ok-mark">✓ 做到了</span>' : ' <span class="muted">· 这次还没做到，下一轮再试</span>') : ''}</div>` : ''}
        ${paced.easier || paced.harder ? `<p class="tiny muted">${pacedLine(paced)}</p>` : ''}
        ${r.expressions.length ? `<div class="stack-s"><b>可以学的表达</b>${r.expressions.map((ex, k) => `<div class="row between small"><span><b class="kx">${esc(ex.text)}</b> <span class="muted" data-zh>${esc(ex.meaning)}</span></span><button class="btn small" data-kx="${k}">收藏</button></div>`).join('')}</div>` : ''}
        <p class="small cheer">${mine() >= 4 ? '完整完成了一个情景。' : ''}敢开口就是进步：说错的地方，正是下次能说对的地方。</p>
        <div class="row"><button class="btn" id="dlgAgain">${zhEn('再练一次', 'Practice again')}</button><a class="btn primary" href="#/speak">下一个情景</a></div></div>`;
      view.querySelectorAll('[data-kx]').forEach(b => b.onclick = () => { const ex = r.expressions[Number(b.dataset.kx)]; saveCard({ text: ex.text, meaning: ex.meaning, context: '', pack: null, ai: true }, b); });
      const res = view.querySelector('#dlgOut'); tapEach(res, '.result > .stack-s > .text, .change .ft', true); tapEach(res, '.kx', false);
      view.querySelector('#dlgAgain').onclick = () => { scrollTo({ top: 0 }); speakScene(sid); };
      if (r.fixes.length) redoSayOffer(document.getElementById('dlgRedo'), { rid: lastRid });  // 把改过的几句再说一遍
      bringIntoView(view.querySelector('#dlgOut'));
      if (S.user) refreshHome().catch(() => {});
    };
  }
