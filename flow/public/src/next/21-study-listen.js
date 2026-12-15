    /* 中文辅助 (07-prefs.js zhHelp, PRODUCT-CHANGES 3): a sentence's Chinese under it on 听 and 读, where one is kept
       (m.sentence_zh: the translation written with a sentence's AI 讲解; nothing is asked of the AI when the page opens) */
    const sentZh = (s, cls) => {
      const zh = zhHelp() && (m.sentence_zh || {})[s];
      if (zh) HELP.use('zh', id);  // shown with the text: help for its 理解 questions (20-study.js HELP)
      return zh ? `<span class="${cls}" data-zh lang="zh-CN">${esc(zh)}</span>` : '';
    };
    const zhHelpNote = ls => zhHelp() && ls.some(s => !(m.sentence_zh || {})[s])
      ? `<p class="tiny muted zh-help-note">${ls.some(s => (m.sentence_zh || {})[s]) ? '有的句子还没有中文' : '这篇的句子还没有中文'}：在「读」里点句尾 ✦，AI 讲解里有整句的中文，以后就显示在句子下面。</p>` : '';
    /* listen: sentence list, word-by-word highlight while it plays */
    // Narration is usable when this material has the chosen voice and the shown text is the original.
    // slow: web 精听 reads at 0.75× or 0.6× from the voice's own slower recording when this text has one (内测版 only); every
    // other use (读, 听写, 跟读) plays the normal recording
    const slowSpeed = () => {
      // Native players apply the selected rate, including lock-screen changes. Keep their source and timings at 1×.
      if (NATIVE.on()) return 1;
      const voices = (m.audio && m.audio.voices) || [], voice = voices.includes(S.voice) ? S.voice : voices[0], sl = (m.audio && m.audio.slow) || {};
      const key = TTS.rate === 0.75 ? 's075' : TTS.rate === 0.6 ? 's060' : '';
      return phase1On() && key && (sl[key] || []).includes(voice) ? TTS.rate : 1;
    };
    async function narration(ls, slow) {
      const voices = (m.audio && m.audio.voices) || [];
      if (!voices.length || (m.variant && !st.showOriginal)) return null;
      // not recorded in the learner's voice: another of its recordings, for this text only (S.voice, the setting, stays)
      const voice = voices.includes(S.voice) ? S.voice : voices[0];
      const ok = await NAR.load(id, voice, m.audio.version, slow ? slowSpeed() : 1);
      return ok && NAR.meta && NAR.meta.sentences.length === ls.length ? NAR.meta : null;
    }
    // Repeat and pause settings belong to the device. A previous listener's recording switch never does.
    const LOOP = Object.assign({ rep: 1, gap: 0, all: false, fx: 1.5 }, load('flow-next-loop') || {});
    if ('rec' in LOOP) { delete LOOP.rec; save('flow-next-loop', LOOP); }
    function endFollow() {
      LOOP.gap = 0; save('flow-next-loop', LOOP);
      if (parts()[3] === 'follow') history.replaceState(history.state, '', location.hash.replace(/\/follow$/, ''));
      NATIVE.retune();
    }
    const FOLLOW_FX = [1, 1.5, 2, 2.5];
    // the text last practised this way, for 练习 → 跟读's 「接着上次」 (54-follow.js)
    const followLast = () => save('flow-next-follow-last', { id, title: m.title, level: m.level || m.user_level || '' });
    // 复听 (relisten_service), from 今日: the text hidden at first; after a listen, how much was understood, then the text.
    const RELISTEN = [[3, '几乎都懂'], [2, '大部分'], [1, '一半左右'], [0, '很少']];
    function relistenHTML() {
      return st.relistened ? `<div class="card sunk stack-s relisten" id="relisten" aria-live="polite"><b>${esc(st.relistened)}</b><span class="small muted">原文出来了：没听懂的句子，点句子前面的喇叭单独再听几遍。</span></div>`
        : `<div class="card sunk stack-s relisten" id="relisten"><b>复听：先不看原文，从头听一遍</b>
          <span class="small">点「播放全文」。听完选一下听懂了多少，原文就会出来，再看没听懂的句子。</span>
          <div class="chips" role="group" aria-label="听懂了多少">${RELISTEN.map(([k, l]) => `<button class="chip" type="button" data-und="${k}">${l}</button>`).join('')}</div></div>`;
    }
    let pendingRelisten;
    function bindRelisten() {
      if (pendingRelisten) { pane.querySelector('#relisten').replaceWith(pendingRelisten); return; }
      const showText = () => {
        st.blind = false; pane.querySelectorAll('.line .txt').forEach(t => t.classList.remove('blind'));
        document.querySelectorAll('#blind, #psBlind').forEach(bl => { bl.classList.remove('on'); bl.setAttribute('aria-pressed', 'false'); });  // 👁 is in the bar
        const box = pane.querySelector('#relisten'); if (box) box.outerHTML = relistenHTML();
      };
      pane.querySelectorAll('[data-und]').forEach(b => b.onclick = async () => {
        if (pendingRelisten || studyOwner !== snapOwner() || OUTBOX.ownerChanged(studyOwner)) return;
        const body = { pack: id, understood: Number(b.dataset.und), operation_id: rid('relisten') }, label = b.textContent;
        pendingRelisten = b.closest('#relisten');
        b.setAttribute('aria-pressed', 'true');
        pendingRelisten.querySelectorAll('[data-und]').forEach(x => { x.disabled = true; });
        try {
          const saved = await saveLearningAction(studyOwner, '/api/next/relisten', body, pendingRelisten);
          if (!saved || studyOwner !== snapOwner()) return;
          const r = saved.reply;
          st.relistened = saved.local ? `记下了：听懂了${label}，联网后同步。`
            : `记下了：听懂了${r.label}。` + (r.known ? '这篇已经听熟了，以后不再安排复听。' : `${r.next_days} 天后再听一次。`);
        } catch (e) {
          toast(e.message); b.removeAttribute('aria-pressed');
          pendingRelisten.querySelectorAll('[data-und]').forEach(x => { x.disabled = false; }); return;
        } finally { pendingRelisten = null; }
        showText();
      });
    }
    // 先盲听 (product-audit input.md 4a, the owner's OK 2026-12-01): from B1 up, a text not yet listened to plays with
    // its text hidden; after hearing at least half of it, one or two of its questions (the gist, a detail: m.listen_qs,
    // graded as listening by /api/next/listen-check) are answered by ear, and then the text is shown (setBlind).
    const BF_LEVELS = ['B1', 'B2', 'C1'];
    function bfHTML() {
      const b = st.bf;
      if (!b) return '';
      if (b.done) return `<div class="card stack-s bf" id="bf" aria-live="polite"><b>${b.right == null ? '原文出来了' : `听懂题答对 ${b.right} / ${m.listen_qs.length}`}</b><span class="small muted">没听懂的句子，点句子前面的喇叭单独再听几遍。</span></div>`;
      const k = b.k, qi = m.listen_qs[k], q = k == null ? null : m.questions[qi];
      return `<div class="card stack-s bf" id="bf" aria-live="polite">
        ${q ? `<span class="tiny muted">听懂题 ${k + 1} / ${m.listen_qs.length}</span><div class="prompt">${esc(q.prompt)}</div>
          <div class="stack-s">${optionOrder(id + ':' + qi, q.options.length).map((j, pos) => `<button class="ans" type="button" data-bf="${j}"><span class="k">${'ABCD'[pos]}</span><span class="t">${esc(q.options[j])}</span></button>`).join('')}</div><div class="small" id="bfFb"></div>`
        : `<span class="small">听完一遍，点这里答题。</span>
          <div class="row"><button class="btn small" type="button" id="bfGo">听完了，答题</button><button class="link tiny" type="button" id="bfSkip">先看原文</button></div>`}</div>`;
    }
    // Ordinary listening can continue in the background. A microphone request cannot:
    // revoke it even if permission is still pending when the page goes into the background.
    function guardStudyMic(button, cancel) {
      function check() {
        if (document.hidden || !button.isConnected || snapOwner() !== studyOwner) revoke();
      }
      function revoke() { release(); cancel(); }
      function release() {
        clearInterval(timer);
        document.removeEventListener('visibilitychange', check);
        window.removeEventListener('pagehide', revoke);
        view.removeEventListener('studyinvalidated', revoke);
        window.removeEventListener('hashchange', revoke);
      }
      const timer = setInterval(check, 200);  // also covers a session expiring without navigation
      document.addEventListener('visibilitychange', check);
      window.addEventListener('pagehide', revoke);
      view.addEventListener('studyinvalidated', revoke);
      window.addEventListener('hashchange', revoke);
      return release;
    }
    // closes the count of the sentence being heard (精听 and 跟读 both stop it); see hearing() below
    const heardStop = () => { const count = st.count; st.count = null; clearInterval(st.tick); if (count) count(true); };
    async function listen() {
      MINI.undock();  // 精听 docks it again below; 跟读 and 听写 have their own buttons
      const again = parts()[3] === 'again' && !!S.user;
      if (again && !st.againSet) { st.againSet = true; st.mode = 'listen'; st.blind = true; }
      if (!again && !st.bfSet) {  // 先盲听: once per visit, signed in (a guest's steps are not kept), before the step is done, on the original text
        st.bfSet = true;
        if (S.user && BF_LEVELS.includes(m.user_level) && !(m.steps || []).includes('listen') && (m.listen_qs || []).length && !m.variant) { st.bf = { k: null }; st.blind = true; }
      }
      st.heard = st.heard || {};  // the sentences played on this visit: 听完了 counts when at least half of them were
      // A sentence is heard once more than half of it has played (2026-12-15: the tap on ▶ used to be enough). The time
      // is counted only while something is sounding, so a pause, a stop or the next tap a moment later does not count.
      // Counted by the clock, not by ticks: a hidden page or a locked phone runs a timer once a second or not at all while
      // the sound goes on. When the sentence is closed (the next one, or a stop), the time since the last tick is added
      // if it was sounding then.
      const hearing = (i, secs, playing) => {
        heardStop();
        if (i < 0 || st.heard[i]) return;
        let ms = 0, last = performance.now(), was = false;
        const count = closing => {
          const now = performance.now(), on = closing ? was : playing();
          if (on) ms += now - last;
          last = now; was = on;
          if (ms > secs * 500) { st.heard[i] = 1; if (!closing) heardStop(); }
        };
        st.count = count;
        st.tick = setInterval(() => { if (!pane.isConnected) heardStop(); else count(false); }, 100);
      };
      const sounding = () => !NAR.audio.paused || !CLIP.audio.paused || SV.active || (TTS.ok && speechSynthesis.speaking);
      // how long sentence i takes: its part of the recording at the player's rate, else about three words a second
      const saidSecs = (nm, ls, i) => (nm ? (nm.sentences[i].e - nm.sentences[i].s) / NAR.eff() : ls[i].split(' ').length * 0.33 / TTS.rate);
      if (parts()[3] === 'shadow' && !st.shadowSet) { st.shadowSet = true; st.mode = 'shadow'; }  // from a 跟读 record's 再练一次 (86-history.js)
      // from 练习 → 跟读 and 读's 「跟读」 button: 精听 with 跟读模式 on
      if (parts()[3] === 'follow' && !st.followSet) {
        st.followSet = true; st.mode = 'listen'; st.bf = null; st.bfSet = true; st.blind = false;
        if (LOOP.gap !== -1) { LOOP.gap = -1; save('flow-next-loop', LOOP); }
        st.followTell = true;
      }
      if (st.mode === 'shadow') return shadowMode();
      if (st.mode === 'dictate') return dictateMode();
      const ls = lines();
      let nm = await narration(ls, true);  // changed when the speed moves to or from a slower recording
      if (!pane.isConnected || !activeStudy()) return;
      const voices = (m.audio && m.audio.voices) || [];
      // The user's pick (语流 B9's design, 2026-11-25): 播放全文, 「AI 合成」, the speed and 👁 sit in the bar above the tabs
      // (MINI, docked), where the thumb is, and the text starts high on the first screen (B9's r36 audit F1: no row of tools
      // above the sentences); 播放设置 opens from 「1×」 as a sheet, with 「从头开始」 and 只听不看 at its top, playing or not;
      // the how-to is a first-use tip (08-tips.js). A tap on a sentence's blank (the user, 2026-12-01) reads on from there;
      // a tap on a word still looks it up.
      const rateL = r => `${r}×`;
      // 「AI 合成」 is said once, in the bar by the play button (the user, 2026-11-25: no second line); the browser's own
      // voice is not AI, and only this line says so
      // a recording this device cannot play (no AAC decoder): said here too, as the reason the text is read sentence by sentence
      const lead = voices.length && !NAR.aac ? (SV.on() ? '这台设备放不了录音的格式，改用 AI 朗读一句一句读。' : '这台设备放不了录音的格式，先用浏览器朗读。')
        : nm || SV.on() ? '' : '这篇还没有录音，先用浏览器朗读。';
      // the first-use tip above the sentences; while the text is hidden for 先盲听 it is that, with 「先看原文」 (P2, 2026-12-09:
      // it was a toast over the text), and the hint on tapping a sentence waits until the text is shown
      const lsTip = hint => (st.bf && !st.bf.done && st.bf.k == null
        ? `<div class="tip-once" id="tip-listen-bf" role="note"><span>先只听，听完答 ${m.listen_qs.length} 道题</span><button class="link small" type="button" id="bfTipSkip">先看原文</button></div>`
        : st.blind ? '' : tipSlot('listen', hint));
      const hint = `点句子空白处从那句读，👁 只听不看${TOUCH ? '' : '；空格键播放 / 暂停'}。`;  // one line on SE (F1)
      // Only an explicit tap in this listening view enables recording. A late permission response
      // cannot re-enable it after changing users, closing follow mode or starting a new request.
      let recOwner = null, recAttempt = 0, unguard = null;
      const canRecord = () => !document.hidden && recOwner === studyOwner && studyOwner === snapOwner() && LOOP.gap === -1 && lf.isConnected;
      pane.innerHTML = `${again ? relistenHTML() : ''}${modeTabs()}${prereadHTML()}
        <div class="listen-body">
        <div class="row follow-row${LOOP.gap === -1 ? ' active-follow' : ''}"><button class="chip small${LOOP.gap === -1 ? ' on' : ''}" type="button" id="lsFollow" aria-pressed="${LOOP.gap === -1}">${fi('mic')}<span>${LOOP.gap === -1 ? '关闭跟读模式' : '跟读模式'}</span></button><span class="tiny muted" id="lsFollowSay">${followSay()}</span></div>
        <p class="tiny muted sv-prep" id="lsPrep" role="status" hidden></p>
        ${!nm && !TTS.can() ? '<p class="err">这个浏览器不支持朗读，可以直接去「读」。</p>' : ''}
        <p class="muted tiny listen-tip">${lead}</p>${zhHelpNote(ls)}
        <div id="lsTipHost">${lsTip(hint)}</div>
        <div class="lines">${ls.map((s, i) => `<div class="line jump${i && textParas(st.showOriginal ? m : m.variant || m).includes(i) ? ' para' : ''}" data-i="${i}"><button class="icon-btn" data-say="${i}" aria-label="播放第 ${i + 1} 句">${ICON.speak}</button><div class="txt ${st.blind ? 'blind' : ''}">${wordSpans(s, () => 'kw')}${sentZh(s, 'line-zh')}</div></div>`).join('')}</div>${bfHTML()}
        </div>
        <div class="section row between"><span class="muted small">共 ${ls.length} 句${nm ? ' · ' + Math.round(nm.duration / 60 * 10) / 10 + ' 分钟' : ''} ${parasSwitch(st.showOriginal ? m : m.variant || m, true)}</span><button class="btn" id="toRead">听完了，去读 →</button></div>`;
      let shown = -1, held = -1;  // held: a sentence just tapped, not scrolled to if it is on screen already
      // 单句循环 on the bar: the sentence being read again and again until it is pressed again; not kept (leaving the
      // page turns it off, 播放设置's 「每句」 stays as it was). since: when the sentence being read started (上一句)
      let one = false, since = 0;
      // 段落循环 (内测版): the stretch of sentences {lo, hi} read again and again; like 单句循环 not kept
      let ab = null, abLo = -1, swapping = false;  // swapping: a slower recording is being fetched, nothing starts meanwhile
      const repN = () => (one ? 0 : LOOP.rep);
      // 按原文显示 / 自动分段 (29-paras.js): only the lines' spacing changes, so what is playing goes on
      const paraSwitch = () => {
        const source = st.showOriginal ? m : m.variant || m, ps = textParas(source);
        pane.querySelectorAll('.line').forEach(el => { const i = Number(el.dataset.i); el.classList.toggle('para', i > 0 && ps.includes(i)); });
        const b = pane.querySelector('[data-paras]'); if (b) b.outerHTML = parasSwitch(source, true);
        bindParasSwitch(pane, paraSwitch);
      };
      bindParasSwitch(pane, paraSwitch);
      const lineEl = i => pane.querySelector(`.line[data-i="${i}"]`);
      const heardEnough = () => Object.keys(st.heard).length * 2 >= ls.length;
      const setNow = i => {
        // played on this visit (听完了, 先盲听); LONG says when it is playing (the app's own player has no <audio> here)
        hearing(i, i >= 0 ? saidSecs(nm, ls, i) : 0, () => { const r = LONG.of(PKEY); return r ? r.state === 'playing' : sounding(); });
        pane.querySelectorAll('.line').forEach(el => { const on = Number(el.dataset.i) === i; el.classList.toggle('now', on); if (!on) el.querySelectorAll('.cur').forEach(x => x.classList.remove('cur')); });
      };
      const light = (el, c) => { if (!el) return; if (c == null) el.querySelectorAll('.cur').forEach(x => x.classList.remove('cur')); else lightWord(el, c); };
      // 播放全文 (LONG, 01-audio-offline.js): 暂停 / 继续, and where it was left kept on this phone: 「从第 N 句继续」.
      // #playAll is the bar's button: its start label is painted here, its 暂停 / 继续 by the player (MINI.paint).
      const PKEY = 'listen:' + versionKey();
      const setBtn = () => {
        const b = document.getElementById('playAll'), rs = document.getElementById('playRestart'), rb = MINI.el && MINI.el.querySelector('.speed-set');
        const r = LONG.of(PKEY), at = r ? r.i : PROG.at(PKEY, ls.length);
        if (rs) rs.hidden = !at;
        if (rb) rb.textContent = rateL(TTS.rate);
        const el = MINI.el, i = r ? r.i : at, loop = el && el.querySelector('#mpLoop'), seek = el && el.querySelector('.mp-seek');
        const on = one || LOOP.rep === 0;
        if (loop) { loop.setAttribute('aria-pressed', String(on)); loop.classList.toggle('on', on); }
        const mark = el && el.querySelector('.mp-top .one'); if (mark) { mark.hidden = !(on || ab); mark.textContent = ab ? zhEn(`${ab.lo + 1}–${ab.hi + 1} 句循环`) : zhEn('单句循环'); }
        if (seek && !seek.dataset.drag) { seek.value = String(i); seek.style.setProperty('--at', (ls.length > 1 ? i / (ls.length - 1) * 100 : 0) + '%'); }
        if (!b || MINI.h) { if (MINI.collapsed()) MINI.syncCompact(); return; }
        const pos = el.querySelector('.mp-top .pos'); if (pos) pos.textContent = at ? `从第 ${at + 1} 句继续` : `共 ${ls.length} 句`;
        b.innerHTML = `${playIcon(false, 15)}<span>${at ? `从第 ${at + 1} 句继续` : '播放全文'}</span>`;
        b.setAttribute('aria-pressed', 'false');
        MINI.syncCompact();
      };
      const prepLine = (note, paused = false) => {
        const p = pane.querySelector('#lsPrep');
        if (!p) return;
        p.classList.toggle('paused-note', paused && !!note);
        p.textContent = note || ''; p.hidden = !note;
        // Only the duplicate speech toast can cover the tabs when the short player opens.
        if (paused && note && toastEl.textContent === note && toastEl.classList.contains('show')
            && getComputedStyle(p).position === 'static') {
          toastEl.hidden = true;
          toastEl.classList.remove('show');
        }
      };
      const stopAll = () => { loopTok++; clearTimeout(loopTimer); LONG.stop(); TTS.stop(); NAR.stop(); shown = -1; setNow(-1); MINI.hide(); setBtn(); };
      // 复读: a sentence said LOOP.rep times (0: until stopped), with a pause after it: none, 2 s, or as long as the
      // sentence itself and a little more, to say it back.
      let loopTok = 0, loopTimer = 0, activeRecorder = null;
      function stopFollowRecorder() {
        const mr = activeRecorder;
        if (mr && mr.state === 'recording') { try { mr.stop(); } catch (e) { mr.onerror(); } }
      }
      function disableRecording() {
        recAttempt++; recOwner = null;
        if (unguard) { unguard(); unguard = null; }
        stopFollowRecorder();
      }
      // 跟读模式 / 留时间跟说: the sentence's own length times LOOP.fx (1.5 unless changed), at least 1.5 s
      const gapMs = i => (LOOP.gap === -1 ? Math.max(1500, (nm ? (nm.sentences[i].e - nm.sentences[i].s) * 1000 : ls[i].split(' ').length * 350) * (LOOP.fx || 1.5)) : LOOP.gap * 1000);
      // 跟读模式's 录下来回放 (内测版; not where the app's own player plays the text, NATIVE): the pause after a sentence
      // records the learner, then plays it back, then the text goes on. Nothing is kept: the recording is dropped once heard.
      const followRec = (i, ms, then, alive) => {
        if (!canRecord()) return false;
        const attempt = recAttempt, current = () => attempt === recAttempt && canRecord();
        (async () => {
          let stream = null, cut = 0;
          const r = LONG.of(PKEY); if (r) r.hold = true;  // the microphone is not "another sound" here (in an app: LONG.other)
          try { stream = await micOpen(); } catch (e) {
            if (!alive()) return;
            if (current()) { disableRecording(); followBar(); toast(e.message); }
            loopTimer = setTimeout(then, ms); return;
          } finally { if (r) r.hold = false; }
          if (!alive() || !current()) { micClose(stream); if (alive()) then(); return; }
          const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || '';
          let mr; try { mr = recorderFor(stream, type ? { mimeType: type } : undefined, 25); } catch (e) { micClose(stream); disableRecording(); followBar(); then(); return; }
          const chunks = [], el = lineEl(i);
          let closed = false;
          const watch = setInterval(() => {
            if (activeRecorder === mr && (!alive() || !current())) stopFollowRecorder();
          }, 200);
          mr.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
          mr.onerror = () => {
            if (closed) return;
            chunks.length = 0;
            mr.onstop();
            if (current()) { disableRecording(); followBar(); toast(zhEn('录音中断，请重试。', 'Recording interrupted. Please try again.')); }
          };
          mr.onstop = () => {
            if (closed) return;
            closed = true;
            clearInterval(watch); clearTimeout(cut); micClose(stream);
            if (activeRecorder !== mr) return;
            activeRecorder = null; prepLine('');
            if (el) el.classList.remove('rec-now');
            if (!alive()) return;
            if (!current() || !chunks.length) { then(); return; }
            const url = URL.createObjectURL(new Blob(chunks, { type: mr.mimeType || type || 'audio/webm' }));
            prepLine('听听你刚才读的');
            LONG.own(() => CLIP.mine(url, () => { if (alive()) { prepLine(''); then(); } }, true));
          };
          if (el) el.classList.add('rec-now');
          prepLine('跟着读，正在录音…');
          activeRecorder = mr;
          try { mr.start(); } catch (e) { mr.onerror(); return; }
          cut = setTimeout(() => { if (activeRecorder === mr) stopFollowRecorder(); }, Math.min(ms, 25000));
        })();
        return true;
      };
      const sayRepeated = (i, then, n = 0) => {
        const tok = loopTok;
        sayLine(i, () => {
          if (tok !== loopTok) return;
          const more = repN() === 0 || n + 1 < repN(), next = () => { if (tok === loopTok) { if (more) sayRepeated(i, then, n + 1); else if (then) then(); } };
          const g = more || then ? gapMs(i) : 0;
          if (g) loopTimer = setTimeout(next, g); else next();
        });
      };
      const looping = () => one || !!ab || LOOP.rep !== 1 || LOOP.gap !== 0;
      // one sentence: its part of the recording, else the server voice (the browser voice only when that cannot)
      const sayLine = (i, then) => {
        if (nm) { NAR.play(nm.sentences[i].s, nm.sentences[i].e, t => { const [si, wc] = NAR.locate(t); if (si === i) lightAt(lineEl(i), wc); }, then); return; }
        const el = lineEl(i); TTS.say(ls[i], then, c => lightWord(el, c), { pack: id, title: '语流 · ' + m.title });
      };
      // 语速 and 复读 set from outside (the iOS app's lock screen, NATIVE.takeKnobs): kept; the bar's 1× and an open 播放设置 follow
      const knobsShown = () => {
        setBtn();
        document.querySelectorAll('#sheet [data-rate]').forEach(x => x.setAttribute('aria-pressed', String(Number(x.dataset.rate) === TTS.rate)));
        document.querySelectorAll('#sheet [data-rep]').forEach(x => x.setAttribute('aria-pressed', String(Number(x.dataset.rep) === LOOP.rep)));
      };
      const readAll = (from, auto) => (LOOP.gap === -1 && S.user && followLast(), LONG.start({
        key: PKEY, texts: ls, nm, pack: id, title: m.title, loop: looping(), rep: repN, gap: gapMs, during: followRec, range: () => ab, label: i => `第 ${i + 1} / ${ls.length} 句`, auto: !!auto,
        setRep: n => { one = false; LOOP.rep = n; save('flow-next-loop', LOOP); }, onKnobs: knobsShown,
        onState: (state, i, note) => {
          if (state === 'idle' || state === 'paused') stopFollowRecorder();
          setBtn(); prepLine(note, state === 'paused');
          if (state === 'idle') { shown = -1; setNow(-1); return; }
          if (i !== shown) {
            since = Date.now(); shown = i; setNow(i); const el = lineEl(i), stay = i === held && onScreen(el); held = -1;
            if (el && state !== 'paused' && !stay) centerStudyLine(el);
          }
        },
        onWord: (i, c) => light(lineEl(i), c),
        onDone: () => {
          markStep('listen'); st.heardAll = true; if (st.bf && !st.bf.done && st.bf.k == null) bfAsk();
          if (LOOP.all && phase1On() && !(st.bf && !st.bf.done)) { PROG.clear(PKEY); readAll(0); }  // 整篇循环: once more from the top
        },
      }, from));
      const onScreen = el => { if (!el) return false; const r = el.getBoundingClientRect(), { top, bottom } = studyBounds(); return r.top >= top && r.bottom <= bottom; };
      // a tap on a sentence's blank: the whole text goes on from that sentence, playing, paused or stopped
      const jumpTo = i => { if (swapping || (!nm && !TTS.can())) return; stopAll(); held = i; readAll(i); };
      const cur = () => { const r = LONG.of(PKEY); return r ? r.i : PROG.at(PKEY, ls.length); };
      const clamp = i => Math.max(0, Math.min(ls.length - 1, i));
      // 上一句: more than 1.5 s into the sentence, back to its start; again, the one before. 下一句. Both read on.
      const prev = () => { const r = LONG.of(PKEY); jumpTo(clamp(r && r.state === 'playing' && Date.now() - since > 1500 ? r.i : cur() - 1)); };
      const next = () => jumpTo(clamp(cur() + 1));
      const drag = i => { const p = MINI.el && MINI.el.querySelector('.mp-top .pos'); if (p) p.textContent = `第 ${i + 1} / ${ls.length} 句`; const s = MINI.el && MINI.el.querySelector('.mp-seek'); if (s) s.style.setProperty('--at', (ls.length > 1 ? i / (ls.length - 1) * 100 : 0) + '%'); };
      const toggleOne = () => {
        const was = one || LOOP.rep === 0, r = LONG.of(PKEY), at = cur();
        if (was) { one = false; if (LOOP.rep === 0) { LOOP.rep = 1; save('flow-next-loop', LOOP); } } else one = true;
        toast(one ? '单句循环：反复读这一句，再点一次关掉' : '单句循环关了');
        NATIVE.retune();
        // a recording read straight through reads sentence by sentence to repeat one: started again at this sentence
        if (one && r && r.cont) { if (r.state === 'playing') jumpTo(at); else stopAll(); }
        setBtn();
      };
      const playAll = () => {
        if (swapping) return;
        if (LONG.of(PKEY)) { LONG.toggle(); return; }
        loopTok++; clearTimeout(loopTimer);  // a sentence repeating
        const at = PROG.at(PKEY, ls.length);
        readAll(ab && (at < ab.lo || at > ab.hi) ? ab.lo : at);
      };
      // 播放设置 from 「1×」: 语速, 复读 (times, the pause after), 声音; it takes effect at once, also on what is playing
      // 盲听 (只听不看): the bar's 👁, the switch in 播放设置, and the sentences, kept in step
      const tipPaint = () => {
        const h = pane.querySelector('#lsTipHost'); if (!h) return;
        h.innerHTML = lsTip(hint); const k = h.querySelector('#bfTipSkip'); if (k) k.onclick = () => bfOpen(null);
      };
      const setBlind = on => {
        st.blind = on; tipPaint(); pane.querySelectorAll('.txt').forEach(t => t.classList.toggle('blind', on));
        document.querySelectorAll('#blind, #psBlind').forEach(b => { b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
        toast(on ? '盲听：只听不看，再点一次显示原文' : '已显示原文');
      };
      // 跟读模式 (内测版; the learner's ask, 2026-12-09): in 播放设置 and as a chip under the text. On: a pause after every
      // sentence to say it back (LOOP.fx times the sentence), each sentence 「每句」 times, then on to the next; and
      // 录下来回放 (not where the app's own player plays the text: NATIVE)
      function followSay() { return LOOP.gap === -1 ? `每句后停原句的 ${LOOP.fx || 1.5} 倍${canRecord() && !NATIVE.on() ? '，录下来回放' : ''}，在播放设置里调` : '每句放完停一下，你跟着读'; }
      function followSetHTML() {
        const on = LOOP.gap === -1, hid = on ? '' : ' hidden';
        return `<div class="lg" role="group" aria-label="跟读模式"><span class="tiny muted">跟读</span><button class="chip small${on ? ' on' : ''}" type="button" id="psFollow" aria-pressed="${on}">跟读模式</button></div>
          <div class="lg follow-more" role="group" aria-label="跟读：停多久"${hid}><span class="tiny muted">停多久</span>${FOLLOW_FX.map(x => `<button class="chip small" type="button" data-fx="${x}" aria-pressed="${(LOOP.fx || 1.5) === x}">${x} 倍</button>`).join('')}</div>
          ${NATIVE.on() ? '' : `<div class="lg follow-more" role="group" aria-label="跟读：录音"${hid}><span class="tiny muted">录音</span><button class="chip small${canRecord() ? ' on' : ''}" type="button" id="psRec" aria-pressed="${canRecord()}">录下来，回放对比</button></div>`}
          <p class="tiny muted follow-more"${hid}>每句放完停下来等你跟读，停的时间是原句的几倍；「每句」设读几遍，读完自动接下一句。</p>`;
      }
      function followBar() {  // the chip under the text and its line
        const b = pane.querySelector('#lsFollow'), on = LOOP.gap === -1;
        if (b) {
          b.parentElement.classList.toggle('active-follow', on);
          b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); b.querySelector('span').textContent = on ? '关闭跟读模式' : '跟读模式';
        }
        const t = pane.querySelector('#lsFollowSay'); if (t) t.textContent = followSay();
      }
      function followPaint(card) {
        const on = LOOP.gap === -1, f = card.querySelector('#psFollow'), r = card.querySelector('#psRec');
        if (f) { f.classList.toggle('on', on); f.setAttribute('aria-pressed', String(on)); }
        card.querySelectorAll('.follow-more').forEach(x => { x.hidden = !on; });
        card.querySelectorAll('[data-fx]').forEach(x => x.setAttribute('aria-pressed', String(Number(x.dataset.fx) === (LOOP.fx || 1.5))));
        if (r) { r.classList.toggle('on', canRecord()); r.setAttribute('aria-pressed', String(canRecord())); }
        card.querySelectorAll('[data-gap]').forEach(x => x.setAttribute('aria-pressed', String(Number(x.dataset.gap) === LOOP.gap)));
        followBar();
      }
      function setFollow(on) {
        if (!on) {
          stopAll(); disableRecording(); CLIP.stop(); endFollow(); followBar(); prepLine('');
          return;
        }
        LOOP.gap = -1; save('flow-next-loop', LOOP); NATIVE.retune(); followBar();
        // a recording read straight through goes sentence by sentence now (or back again): started again at that sentence
        const r = LONG.of(PKEY); if (r && !r.native && r.cont !== (!!nm && !looping())) { const at = cur(); if (r.state === 'playing') jumpTo(at); else stopAll(); }
      }
      // 录下来回放 on: the microphone is asked for here, inside the tap, not in the middle of the text
      function recSwitch(done) {
        if (canRecord()) { disableRecording(); done(); return; }
        if (unguard) disableRecording();
        const attempt = ++recAttempt;
        const current = () => attempt === recAttempt && !document.hidden && studyOwner === snapOwner() && LOOP.gap === -1 && lf.isConnected;
        const turnOn = async () => {
          if (!current()) return;
          unguard = guardStudyMic(lf, () => { disableRecording(); if (lf.isConnected) done(); });
          const r = LONG.of(PKEY); if (r) r.hold = true;  // the microphone asked for is not "another sound" (in an app: LONG.other)
          try { micClose(await micOpen()); } catch (e) { if (current()) { disableRecording(); toast(e.message); } return; } finally { if (r) r.hold = false; }
          if (!current()) return;
          recOwner = studyOwner; done(); toast('每句放完先录下你读的，再放给你听；录音不保存');
        };
        if (micReady(turnOn)) turnOn();
      }
      const playsetHTML = () => `<div class="stack"><h2 class="h2" id="sheetTitle">播放设置</h2>
        <div class="row between ps-top"><button class="chip small${st.blind ? ' on' : ''}" type="button" id="psBlind" aria-pressed="${st.blind}">${ICON.eye}<span>只听不看</span></button>
          <button class="btn small" type="button" id="playRestart"${PROG.at(PKEY, ls.length) || LONG.of(PKEY) ? '' : ' hidden'}>从头开始</button></div>
        <div class="loopbar">
          ${followSetHTML()}
          <div class="lg" role="group" aria-label="语速"><span class="tiny muted">语速</span>${(phase1On() ? [0.6, 0.75, 0.9, 1, 1.25] : [0.75, 1, 1.25]).map(r => `<button class="chip small" type="button" data-rate="${r}" aria-pressed="${TTS.rate === r}">${r}×</button>`).join('')}</div>
          <div class="lg" role="group" aria-label="复读：每句几遍"><span class="tiny muted">每句</span>${[[1, '1 遍'], [3, '3 遍'], [5, '5 遍'], [0, '循环']].map(([n, l]) => `<button class="chip small" type="button" data-rep="${n}" aria-pressed="${LOOP.rep === n}">${l}</button>`).join('')}</div>
          <div class="lg" role="group" aria-label="复读：句后停顿"><span class="tiny muted">句后</span>${[[0, '不停'], [2, '停 2 秒'], [-1, '留时间跟说']].map(([n, l]) => `<button class="chip small" type="button" data-gap="${n}" aria-pressed="${LOOP.gap === n}">${l}</button>`).join('')}</div>
          ${phase1On() ? `<div class="lg" role="group" aria-label="整篇"><span class="tiny muted">整篇</span><button class="chip small${LOOP.all ? ' on' : ''}" type="button" id="psAll" aria-pressed="${LOOP.all}">读完再来一遍</button></div>
          ${NATIVE.on() ? '' : `<div class="lg" role="group" aria-label="段落循环"><span class="tiny muted">段落循环</span><button class="chip small" type="button" id="psA">${ab ? `起点：第 ${ab.lo + 1} 句` : abLo >= 0 ? `起点：第 ${abLo + 1} 句` : '设当前句为起点'}</button><button class="chip small${ab ? ' on' : ''}" type="button" id="psB" aria-pressed="${!!ab}">${ab ? `终点：第 ${ab.hi + 1} 句` : '设当前句为终点'}</button>${ab || abLo >= 0 ? '<button class="chip small" type="button" id="psAbOff">取消</button>' : ''}</div>`}` : ''}
          ${voices.length ? `<div class="lg"><span class="tiny muted">声音</span>${voiceChips(voices)}</div>` : ''}</div>
        <button class="btn block" type="button" id="psDone" data-close>好</button></div>`;
      const openPlayset = () => openSheet(playsetHTML(), card => {
        card.querySelector('#psBlind').onclick = () => setBlind(!st.blind);
        card.querySelector('#playRestart').onclick = () => { closeSheet(); LONG.stop(); PROG.clear(PKEY); readAll(0); };
        card.querySelectorAll('[data-rep], [data-gap]').forEach(b => b.onclick = () => {
          const k = 'rep' in b.dataset ? 'rep' : 'gap';
          if (k === 'gap' && LOOP.gap === -1 && Number(b.dataset.gap) !== -1) setFollow(false);
          if (k === 'rep') one = false;
          LOOP[k] = Number(b.dataset[k]); save('flow-next-loop', LOOP);
          NATIVE.retune();  // the app playing it gets the new 复读 at once
          card.querySelectorAll(`[data-${k}]`).forEach(x => x.setAttribute('aria-pressed', String(x === b)));
          if (k === 'gap') followPaint(card);
        });
        card.querySelectorAll('[data-rate]').forEach(b => b.onclick = async () => {
          if (swapping) return;
          const was = TTS.rate; TTS.rate = Number(b.dataset.rate); save('flow-next-rate', TTS.rate); NAR.audio.playbackRate = NAR.eff(); NATIVE.retune();
          card.querySelectorAll('[data-rate]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); setBtn();
          // 0.75× and 0.6× are the voice's own slower recordings where there are some (another file with its own timing): the
          // recording is changed, and what was playing goes on from the sentence it was at
          if (nm && TTS.rate !== was && slowSpeed() !== NAR.speed) {
            const r = LONG.of(PKEY), playing = !!r && r.state === 'playing', at = cur();
            stopAll(); swapping = true;
            let next = null;
            try { next = await narration(ls, true); } finally { swapping = false; }
            if (!pane.isConnected || !activeStudy()) return;
            if (next && NAR.meta === next) { nm = next; PROG.set(PKEY, at); setBtn(); if (playing) readAll(at); return; }
            toast('慢速录音没取到，先用原来的');  // the recording before is still the one (NAR.load puts it back)
          }
          // a recording changes speed as it plays; an AI-voice sentence is started again at the new speed (iPhones play it
          // another way at other speeds)
          const r = LONG.of(PKEY); if (r && !r.nm && !r.native && r.state === 'playing' && TTS.rate !== was) LONG.step(0);
          card.querySelectorAll('[data-rate]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); setBtn();
        });
        // 跟读模式: one sentence, then a pause to say it back (句后's 留时间跟说), how long, and 录下来回放
        const follow = card.querySelector('#psFollow');
        if (follow) follow.onclick = () => { setFollow(LOOP.gap !== -1); followPaint(card); };
        card.querySelectorAll('[data-fx]').forEach(b => b.onclick = () => { LOOP.fx = Number(b.dataset.fx); save('flow-next-loop', LOOP); NATIVE.retune(); followPaint(card); });
        const fr = card.querySelector('#psRec');
        if (fr) fr.onclick = () => recSwitch(() => followPaint(card));
        const all = card.querySelector('#psAll');
        if (all) all.onclick = () => { LOOP.all = !LOOP.all; save('flow-next-loop', LOOP); all.classList.toggle('on', LOOP.all); all.setAttribute('aria-pressed', String(LOOP.all)); };
        // 段落循环: the sentence playing (or the one it stopped at) is the start, then the end; both set, it is read from the
        // start again and again
        const abSay = () => setBtn();
        const pa = card.querySelector('#psA'), pb = card.querySelector('#psB'), off = card.querySelector('#psAbOff');
        if (pa) pa.onclick = () => { ab = null; abLo = cur(); closeSheet(); toast(`段落起点：第 ${abLo + 1} 句，再设终点`); abSay(); };
        if (pb) pb.onclick = () => {
          const at = cur(), lo = abLo >= 0 ? abLo : ab ? ab.lo : at;
          ab = { lo: Math.min(lo, at), hi: Math.max(lo, at) }; abLo = -1; one = false; closeSheet();
          toast(`循环第 ${ab.lo + 1}–${ab.hi + 1} 句，在播放设置里可以取消`); abSay(); jumpTo(ab.lo);
        };
        if (off) off.onclick = () => { ab = null; abLo = -1; closeSheet(); toast('段落循环关了'); abSay(); const r = LONG.of(PKEY); if (r && r.cont !== (!!nm && !looping())) { const at = cur(); if (r.state === 'playing') jumpTo(at); else stopAll(); } };
        card.querySelectorAll('[data-voice]').forEach(b => b.onclick = async () => { if (b.disabled) return; closeSheet(); stopAll(); await setVoice(b.dataset.voice); listen(); toast('已切换为' + VOICE_LABELS[b.dataset.voice]); });
      });
      const lf = pane.querySelector('#lsFollow');
      if (lf) lf.onfocus = () => {
        const r = lf.getBoundingClientRect();
        // A hit at the centre can still leave either edge under the player or step bar.
        const delta = r.top - followTop(lf, r.top);
        if (Math.abs(delta) > 1) window.scrollBy(0, delta);
      };
      if (lf) lf.onclick = () => {
        const on = LOOP.gap !== -1; setFollow(on);
        if (!on) {
          // On short screens the inactive switch moves to the end of the article.
          if (document.activeElement === lf && lf.getBoundingClientRect().bottom > innerHeight) {
            const play = document.querySelector('body.mp-collapsed .mp-compact-toggle, body:not(.mp-collapsed) #playAll');
            if (play) play.focus({ preventScroll: true });
          }
          toast('跟读模式关了'); return;
        }
        toast('跟读模式：每句放完停一下，你跟着读；停多久、录音回放在播放设置里调');
        const r = LONG.of(PKEY); if (!r || r.state === 'paused') playAll();
      };
      if (st.followTell) {
        st.followTell = false;
        // The player and a floating hint can cover both the first line and Stop on short phones.
        const hintText = '跟读模式开了：点「播放全文」开始，每句放完停下来跟着读';
        if (innerHeight <= 760) pane.querySelector('#lsFollowSay').textContent = hintText;
        else toast(hintText);
        requestAnimationFrame(() => {
          if (!lf.isConnected || LOOP.gap !== -1) return;
          const first = lineEl(0);
          if (!first) return;
          const room = studyBounds().bottom - first.getBoundingClientRect().top;
          const top = lf.getBoundingClientRect().top;
          window.scrollBy(0, top - followTop(lf, room < 100 ? top - (160 - room) : top));
          rememberFollow(lf);
        });
      }
      // attach: the app plays this text (语流's iOS app, loaded again): the bar becomes its player (NATIVE.adopt)
      MINI.dock({ key: PKEY, ai: () => !!nm || SV.on(), paint: setBtn, play: playAll, rate: openPlayset, attach: () => readAll(PROG.at(PKEY, ls.length), true),
        steps: { n: ls.length, prev, next, drag, seek: i => jumpTo(i), loop: toggleOne },
        blind: { on: () => st.blind, toggle: () => setBlind(!st.blind) } });
      setBtn();
      NATIVE.follow(PKEY, setBtn);  // in the app: the button says where the app got to (it may have played on, or still plays)
      pane.querySelectorAll('[data-say]').forEach(b => b.onclick = () => {
        const i = Number(b.dataset.say); stopAll(); setNow(i);
        if (looping()) MINI.show(`复读第 ${i + 1} 句`, { stop: stopAll, repeat: true, ai: !!nm || SV.on() });  // the bar stays, its big button stops
        sayRepeated(i, () => { setNow(-1); MINI.hide(); });
      });
      pane.querySelectorAll('.line.jump').forEach((line, i) => {
        // a finger that moved or stayed down (scrolling, selecting) is not a tap
        let down = null;
        line.onpointerdown = e => { down = { x: e.clientX, y: e.clientY, s: scrollY, t: Date.now() }; };
        line.onclick = e => {
          const d = down; down = null;
          if (e.target.closest('button, a')) return;
          if (d && (Math.abs(e.clientX - d.x) > 10 || Math.abs(e.clientY - d.y) > 10 || Math.abs(scrollY - d.s) > 4 || Date.now() - d.t > 600)) return;
          if (String(getSelection() || '')) return;  // text being selected
          const w = !st.blind && e.target.dataset.w;  // blind: the words are hidden, so the whole sentence jumps
          if (w) { lookupSheet(w, ls[i], id); return; }
          if (!st.blind && nearWord(line, e.clientX, e.clientY)) return;  // just beside a word: neither, a missed word starts no sound
          jumpTo(i);
        };
      });
      // 听完了 counts only when the text was played (at least half of its sentences, or right through)
      pane.querySelector('#toRead').onclick = () => {
        stopAll();
        if (st.heardAll || heardEnough()) markStep('listen'); else toast('这一步还没打勾：听过一半以上才算听完');
        go('read');
      };
      // 先盲听: the questions by ear, then the text
      // the box sits under the sentences (the first screen stays the text's); its questions are scrolled to
      const bfShow = () => {
        tipPaint();
        const box = pane.querySelector('#bf'); if (box) box.outerHTML = bfHTML(); bindBf();
        const now = pane.querySelector('#bf');
        if (now && st.bf && st.bf.k != null && !st.bf.done) now.scrollIntoView({ block: 'center', behavior: REDUCED ? 'auto' : 'smooth' });
      };
      const bfOpen = right => { st.bf = { done: true, right }; if (st.blind) setBlind(false); bfShow(); };
      function bfAsk() { st.bf = { k: 0, right: 0 }; bfShow(); }
      function bindBf() {
        const go1 = pane.querySelector('#bfGo'), skip = pane.querySelector('#bfSkip');
        if (go1) go1.onclick = () => { if (st.heardAll || heardEnough()) { stopAll(); bfAsk(); } else toast('先点「播放全文」听一遍，听过一半以上再答题'); };
        if (skip) skip.onclick = () => bfOpen(null);
        pane.querySelectorAll('[data-bf]').forEach(b => b.onclick = async () => {
          const k = st.bf.k, qi = m.listen_qs[k], pick = Number(b.dataset.bf);
          pane.querySelectorAll('[data-bf]').forEach(x => { x.disabled = true; });
          let r;
          try { r = await api('/api/next/listen-check', { pack: id, index: qi, choice: pick, operation_id: rid('lc'), support: st.blind ? 0 : 2 }); }
          catch (e) { toast(e.network ? '没联网：先看原文' : e.message); return bfOpen(null); }
          pane.querySelectorAll('[data-bf]').forEach(x => { if (Number(x.dataset.bf) === r.answer) x.classList.add('right'); });
          if (!r.correct) b.classList.add('wrong'); else st.bf.right++;
          const last = k + 1 >= m.listen_qs.length, fb = pane.querySelector('#bfFb');
          fb.innerHTML = `${r.correct ? '✓ 听懂了' : '这题没听出来'}${r.evidence ? `<div class="tiny muted">原文这样说：${esc(r.evidence)}</div>` : ''}
            <button class="btn small" type="button" id="bfNext">${last ? '看原文' : '下一题'}</button>`;
          pane.querySelector('#bfNext').onclick = () => { if (last) bfOpen(st.bf.right); else { st.bf.k = k + 1; bfShow(); } };
        });
      }
      bindBf();
      // the first screen stays the text's (B9's one-screen rule): what 先盲听 is, said once as the page opens
      tipPaint();
      if (again) bindRelisten();
      bindListenHead(stopAll);
      document.onkeydown = e => {
        if (isTyping(e) || !sheetEl.hidden || e.metaKey || e.ctrlKey || e.altKey) return;
        // Native buttons, including loop and blind listening, handle Space on keyup.
        if (e.key === ' ' && e.target instanceof Element && e.target.closest('button, summary, [role="button"], input, select')) return;
        const b = document.getElementById('playAll'); if (b && (e.key === ' ' || e.key === 'k')) { e.preventDefault(); b.click(); }
      };
    }

    // within 4 px of one of the line's words (the finger meant the word)
    const nearWord = (line, x, y) => Array.prototype.some.call(line.querySelectorAll('[data-w]'), w =>
      Array.prototype.some.call(w.getClientRects(), r => x >= r.left - 4 && x <= r.right + 4 && y >= r.top - 4 && y <= r.bottom + 4));

    /* listen modes: 精听 (sentence list) · 跟读 (record, compare, AI feedback) · 听写 (type what you hear) */
    const MODES = { listen: '精听', shadow: '跟读', dictate: '听写' };
    if (!st.mode) {
      // Today's explicit close-listening link overrides the saved mode for this route only.
      const routeParts = parts(), savedMode = load('flow-next-listen-mode');
      st.mode = routeParts[3] === 'close' && routeParts.length === 4 ? 'listen' : MODES[savedMode] ? savedMode : 'listen';
    }
    const stripLabel = s => s.replace(/^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+/, '');  // speaker labels and Q:/A: are shown, not read
    // The words worth knowing before listening, folded into one line (open it for the meaning, the sound, review).
    function prereadHTML() {
      const pr = m._prHidden ? [] : (m.preread || []);
      return pr.length ? `<details class="fold preread"><summary data-tap="listen-preread"><b class="small">读前先认识这 ${pr.length} 个词</b><span class="tiny muted">${pr.map(w => esc(w.word)).join(' · ')}</span></summary>
          <div class="stack-s"><div class="pr-list">${pr.map((w, k) => `<div class="pr"><button class="icon-btn" data-prsay="${k}" aria-label="朗读 ${esc(w.word)}">${ICON.speak}</button>
            <div><b>${esc(w.word)}</b> <span class="ph">${phHTML(w.phonetic)}</span><div class="tiny muted" data-zh>${esc(w.meaning)}</div></div></div>`).join('')}</div>
          <div class="row"><button class="btn small primary" id="prAdd">全部加入复习</button><span class="muted tiny">加入后会在文章里标出来</span></div></div></details>` : '';
    }
    function modeTabs() {
      return `<div class="seg modes" role="tablist" aria-label="听的方式">${Object.entries(MODES).map(([k, l]) => `<button role="tab" data-mode="${k}" aria-selected="${st.mode === k}">${l}</button>`).join('')}</div>`;
    }
    function listenHead() { return modeTabs() + prereadHTML(); }
    function bindListenHead(stop) {
      pane.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => { stop(); st.mode = b.dataset.mode; save('flow-next-listen-mode', st.mode); listen(); });
      const pr = m.preread || [];
      pane.querySelectorAll('[data-prsay]').forEach(b => b.onclick = () => { stop(); const w = pr[Number(b.dataset.prsay)]; CLIP.word({ text: w.word, audio: w.audio }); });
      const add = pane.querySelector('#prAdd');
      if (add) add.onclick = async () => {
        if (!S.user) return needLogin('登录后可以把这些词加入复习，按遗忘曲线安排。');
        add.disabled = true;
        try {
          const r = await api('/api/next/vocab/add', { pack: id, items: pr.map(w => ({ word: w.word, sentence: findContext(w.form, lines()) })) });
          toast(r.added ? `已加入 ${r.added} 个词，读的时候会标出来` : '这些词已经在复习里了');
          m.mine = (m.mine || []).concat(pr.map(w => ({ form: w.form, id: 0 })));
          m._prHidden = true; pane.querySelector('.preread').remove(); refreshHome().catch(() => {});
        } catch (e) { toast(e.message); add.disabled = false; }
      };
    }
    function wordDiff(target, typed) {  // align by spelling, show the sentence as originally written
      const t = (target.toLowerCase().match(/[a-z]+(?:'[a-z]+)?/g) || []), h = (typed.toLowerCase().match(/[a-z]+(?:'[a-z]+)?/g) || []);
      const tk = t.map(spellingKey), hk = h.map(spellingKey);
      const L = Array.from({ length: t.length + 1 }, () => new Array(h.length + 1).fill(0));
      for (let i = t.length - 1; i >= 0; i--) for (let j = h.length - 1; j >= 0; j--) L[i][j] = tk[i] === hk[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
      const out = []; let i = 0, j = 0;
      while (i < t.length) {
        if (j < h.length && tk[i] === hk[j]) { out.push({ w: t[i], ok: true }); i++; j++; }
        else if (j < h.length && L[i][j + 1] >= L[i + 1][j]) j++;
        else { out.push({ w: t[i], ok: false }); i++; }
      }
      return out;
    }
    const wordsHTML = ws => `<div class="wdiff">${ws.map(w => `<span class="${w.ok ? 'ok' : 'miss'}">${esc(w.w)}</span>`).join(' ')}</div>`;

    // 发音分 of 跟读: accuracy and fluency are the AI's estimate from the recording, completeness is counted from what it
    // heard (next_service.pron_score). Each sentence's latest score stays on its row while the material is open.
    function shAvgHTML(shScores) {
      const v = Object.values(shScores);
      return `<p class="tiny muted" id="shAvg"${v.length ? '' : ' hidden'}>${v.length ? `这篇已经点评 ${v.length} 句，发音分平均 ${Math.round(v.reduce((a, b) => a + b, 0) / v.length)}（AI 估计）` : ''}</p>`;
    }
    function pronHTML(x) {
      const sc = x.score;
      if (!sc) return x.matched ? '' : '<div class="small err">AI 没听清这一句。离麦克风近一点，完整读一遍再点评。</div>';
      const bar = (l, v, txt) => `<div class="ab"><span class="nm">${l}</span><span class="vbar"><i data-w="${v}"></i></span><span class="lv">${txt == null ? v : txt}</span></div>`;
      return `<div class="pron"><div class="pron-top"><b class="pron-n">${sc.total}</b><span class="stack-xs"><b>发音分</b></span></div>
          <div class="ab-list">${bar('准确', sc.accuracy)}${bar('流利', sc.fluency)}${bar('完整', sc.complete, `${x.matched}/${x.words.length}`)}</div></div>`;
    }
    function soundsHTML(ss) {
      return ss && ss.length ? `<div class="stack-s"><b class="small">要练的音</b>${ss.map(s => `<div class="snd small"><b class="ph">${esc(s.sound)}</b>
          <span><b>${esc(s.word)}</b>：<span data-ex>${esc(s.note)}</span>${s.set ? ` <a class="link" href="#/sounds/${encodeURIComponent(s.set)}" data-tap="shadow-sound">去练 ${esc(s.set_title)} →</a>` : ''}</span></div>`).join('')}</div>` : '';
    }
    async function shadowMode() {
      const wanted = parts()[3] === 'shadow' && parts()[4];
      if (wanted) {
        const named = x => wanted === x.shadow_version || (x.shadow_alias || []).includes(wanted);  // the number the text had before its paragraphs too
        if (wanted === 'original' || named(m)) st.showOriginal = !!m.original;
        else if (m.variant && named(m.variant)) st.showOriginal = false;
        else {
          pane.innerHTML = `<p role="status">${zhEn('这次练习的版本已过期，请重新选择材料版本。', 'This version has expired. Choose a version again.')}</p>
            <a class="btn" href="#/m/${encodeURIComponent(id)}/read">${zhEn('去阅读', 'Open reading')}</a>`;
          return;
        }
        m._showOriginal = st.showOriginal;
        paintVersion();
      }
      const variant = m.variant && !st.showOriginal ? m.variant : null;
      const version = (variant || m).shadow_version;
      const edition = variant ? zhEn('改写版', 'Rewrite') + ' · ' + variant.level : zhEn('原文', 'Original');
      const scores = m._shScores || (m._shScores = {});
      const shScores = scores[version] || (scores[version] = {});
      const ls = lines(), nm = await narration(ls);
      if (!pane.isConnected || !activeStudy()) return;
      // Every sentence keeps its ▶; the recording tools (the record key, 对比, AI 点评) show under the sentence being practised only,
      // so eleven rows of four buttons do not bury the text. A tap anywhere on a sentence makes it the one.
      pane.innerHTML = `${listenHead()}${m.variant ? `<p class="small"><b>${zhEn('跟读版本', 'Practice text')} · ${esc(edition)}</b></p>` : ''}
        <p class="muted small">${nm || SV.on() ? aiVoiceNote('朗读由 AI 合成。', 'span') : ''}点一句开始练：先点 ▶ 听原声，再点录音键跟着读一遍（再点一次停止）。「对比」先放原声再放你的录音；${S.user ? '「AI 点评」给一个发音分（AI 估计），写出它听到的内容和要练的音。' : '登录后可以让 AI 点评、给发音分。'}</p>
        <button class="btn small sh-follow" type="button" id="shFollow" aria-pressed="${LOOP.gap === -1}">${fi('mic')}<span>${LOOP.gap === -1 ? '关闭跟读模式' : '跟读模式：自动一句一句放，停下来你跟读'}</span></button>${shAvgHTML(shScores)}
        <div class="lines">${ls.map((s, i) => `<div class="line sh${i === 0 ? ' cur' : ''}" data-i="${i}"><div class="txt">${esc(s)}</div>
          <div class="sh-ctl"><button class="icon-btn" data-o="${i}" aria-label="听原声">${ICON.play.replace('<svg', '<svg fill="currentColor"')}</button>
            <button class="icon-btn rec" data-r="${i}" aria-label="录音" aria-pressed="false">${REC_MARK}</button>
            <button class="btn small" data-c="${i}" disabled>对比</button><button class="btn small" data-ai="${i}" disabled>✦ AI 点评</button>${shScores[i] != null ? `<span class="pron-chip" data-sc="${i}" title="这一句的发音分（AI 估计）">${shScores[i]}</span>` : `<span class="pron-chip" data-sc="${i}" hidden></span>`}</div>
          <div class="sh-out"></div></div>`).join('')}</div>
        <div class="section row between"><span></span><button class="btn" id="toRead">去读 →</button></div><div class="hist-host"></div>`;
      if (version) historyFold(pane.querySelector('.hist-host'), 'shadow', id, version);  // 之前练过 (86-history.js): the days this text was read aloud
      const REC = { finish: null, blobs: {}, url: {}, requests: {}, attempt: 0 };
      const row = i => pane.querySelector(`.line[data-i="${i}"]`);
      pane.querySelectorAll('.line.sh').forEach(l => l.addEventListener('click', () => {
        if (l.classList.contains('cur')) return;
        pane.querySelectorAll('.line.sh.cur').forEach(x => x.classList.remove('cur')); l.classList.add('cur');
      }, true));  // capture: a tap on ▶ of another sentence plays it and makes it the one
      const stop = () => { heardStop(); REC.attempt++; TTS.stop(); NAR.stop(); CLIP.stop(); if (REC.finish) REC.finish(); };
      const orig = (i, then) => { hearing(i, saidSecs(nm, ls, i), sounding); if (nm) NAR.play(nm.sentences[i].s, nm.sentences[i].e, null, then); else TTS.say(stripLabel(ls[i]), then, null, { pack: id }); };
      async function record(i, btn) {
        if (REC.finish) { REC.finish(); return; }
        if (document.hidden || studyOwner !== snapOwner() || !btn.isConnected || !micReady(() => record(i, btn))) return;
        stop();
        const attempt = REC.attempt, page = routeTurn, hash = location.hash;
        const current = () => attempt === REC.attempt && page === routeTurn && hash === location.hash && btn.isConnected && !document.hidden && studyOwner === snapOwner();
        let stream, mr, timer, finish, started = false;
        const release = guardStudyMic(btn, () => {
          if (attempt === REC.attempt) { REC.attempt++; if (finish) finish(); }
        });
        try { stream = await micOpen(); } catch (e) { release(); if (current()) toast(e.message); return; }
        if (!current() || !btn.closest('.line.sh.cur')) { release(); micClose(stream); return; }
        const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || '';
        try { mr = recorderFor(stream, type ? { mimeType: type } : undefined, 25); }
        catch (e) { release(); micClose(stream); toast('录音没能开始'); return; }
        const chunks = [];
        mr.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
        REC.finish = finish = MIC.watchRecorder(stream, mr, interrupted => {
          release(); clearTimeout(timer);
          REC.finish = null; btn.classList.remove('on'); btn.setAttribute('aria-label', '录音'); btn.setAttribute('aria-pressed', 'false');
          if (!current()) return;
          if (interrupted) { toast(started ? zhEn('录音中断，请重试。', 'Recording interrupted. Please try again.') : '录音没能开始'); return; }
          if (!chunks.length) return;
          REC.requests[i] = rid('sh');
          REC.blobs[i] = new Blob(chunks, { type: mr.mimeType || type || 'audio/webm' });
          if (REC.url[i]) URL.revokeObjectURL(REC.url[i]);
          REC.url[i] = URL.createObjectURL(REC.blobs[i]);
          row(i).querySelector('[data-c]').disabled = false; row(i).querySelector('[data-ai]').disabled = false;
          if (S.user) aiCheck(i, row(i).querySelector('[data-ai]'));  // 口语提速: the score comes by itself, no button to press
        });
        try { mr.start(); started = true; } catch (e) { mr.onerror(); return; }
        btn.classList.add('on'); btn.setAttribute('aria-label', '停止录音'); btn.setAttribute('aria-pressed', 'true');
        rememberFollow(btn);
        const secs = nm ? (nm.sentences[i].e - nm.sentences[i].s) * 2.2 + 2 : 12;
        timer = setTimeout(finish, Math.min(25, secs) * 1000);
      }
      function compare(i) {
        if (studyOwner !== snapOwner()) return;
        stop(); orig(i, () => { if (studyOwner === snapOwner()) CLIP.mine(REC.url[i]); });
      }
      async function aiCheck(i, btn) {
        if (studyOwner !== snapOwner()) return;
        if (!S.user) return needLogin('登录后，AI 会听你的跟读，指出漏读、读错和需要连读的地方。');
        const blob = REC.blobs[i]; if (!blob) return;
        const stale = () => {
          const out = row(i).querySelector('.sh-out');
          out.setAttribute('role', 'status');
          out.textContent = zhEn('跟读版本已变化，请先回放录音，再刷新材料。', 'This text has changed. Play back your recording before refreshing.');
        };
        if (!version) return stale();
        if (blob.size > 1400000) { toast('录音太长了，读这一句就好'); return; }
        btn.disabled = true; btn.innerHTML = '<span class="spin"></span>';
        try {
          const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1]); r.onerror = no; r.readAsDataURL(blob); });
          const mime = /wav/.test(blob.type) ? 'audio/wav' : /mp4|m4a|aac/.test(blob.type) ? 'audio/mp4' : /ogg/.test(blob.type) ? 'audio/ogg' : 'audio/webm';  // wav: 语流's iOS app
          if (studyOwner !== snapOwner() || !btn.isConnected || REC.blobs[i] !== blob) return;
          const out = row(i).querySelector('.sh-out');
          // 口语提速: the local accuracy (and the sounds it heard wrong) shows the moment it is made; the AI's words, fluency and tip follow
          const quick = d => { out.innerHTML = `<div class="card flat sh-res stack-s enter" data-ex-block><div class="small">发音准确度 <b>${d.total}</b>${d.bad && d.bad.length ? ' · 读得不准：' + [...new Set(d.bad.map(b => b.w))].slice(0, 4).map(w => `<b>${esc(w)}</b>`).join('、') : ''}</div><div class="tiny muted"><span class="spin"></span> 正在写建议…</div></div>`; };
          const body = { pack: id, i, shadow_version: version, audio: { mime_type: mime, data }, request_id: REC.requests[i] };
          if (variant) body.variant_level = variant.level;
          const x = (await requestStream('/api/next/shadow', body, (name, d) => {
            if (studyOwner === snapOwner() && btn.isConnected && REC.blobs[i] === blob && name === 'local' && d && typeof d.total === 'number' && !out.querySelector('.sh-heard')) quick(d);
          })).result;
          if (studyOwner !== snapOwner() || !btn.isConnected || REC.blobs[i] !== blob) return;
          const flu = { smooth: '流畅', ok: '基本流畅', choppy: '有点断断续续' }[x.fluency];
          out.innerHTML = `<div class="card flat sh-res stack-s enter" data-ex-block>${aiScoreNote('发音分和点评由 AI 估计，仅供参考')}${pronHTML(x)}${soundsHTML(x.sounds)}
            ${x.issues.length ? `<div class="stack-s"><b class="small">${x.sounds && x.sounds.length ? '其他要注意的' : '要注意的'}</b>${x.issues.map(it => `<div class="small"><b>${esc(it.word)}</b>：<span data-ex>${esc(it.note)}</span></div>`).join('')}</div>` : ''}
            ${x.tip ? `<div class="small tip">建议：<span data-ex>${esc(x.tip)}</span></div>` : ''}
            ${TAP_NOTE}<div class="stack-xs">${wordsHTML(x.words)}<div class="tiny muted">AI 听到：<span class="sh-heard">${esc(x.transcript || '（没听清）')}</span> · 读到 ${x.matched}/${x.words.length} 个词${x.score ? '' : ' · ' + flu}</div></div></div>`;
          tapEach(out, '.wdiff', false, id); tapEach(out, '.sh-heard', true);  // 查词: the text's sentence, and what the AI heard (the learner's own)
          requestAnimationFrame(() => requestAnimationFrame(() => out.querySelectorAll('.vbar i').forEach(b => { b.style.width = b.dataset.w + '%'; })));
          if (x.score) {
            shScores[i] = x.score.total;
            const chip = row(i).querySelector('[data-sc]'); chip.textContent = x.score.total; chip.hidden = false;
            const avg = pane.querySelector('#shAvg'); if (avg) avg.outerHTML = shAvgHTML(shScores);
          }
        } catch (e) {
          if (studyOwner !== snapOwner() || !btn.isConnected || REC.blobs[i] !== blob) return;
          if (e.code === 'shadow_version' || e.message === '跟读版本已变化，请先回放录音，再刷新材料。') stale();
          else toast(e.message);
        }
        btn.disabled = false; btn.textContent = '✦ AI 点评';
      }
      pane.querySelectorAll('[data-o]').forEach(b => b.onclick = () => { stop(); orig(Number(b.dataset.o)); });
      pane.querySelectorAll('[data-r]').forEach(b => b.onclick = () => record(Number(b.dataset.r), b));
      pane.querySelectorAll('[data-c]').forEach(b => b.onclick = () => compare(Number(b.dataset.c)));
      pane.querySelectorAll('[data-ai]').forEach(b => b.onclick = () => aiCheck(Number(b.dataset.ai), b));
      // 听 counts only when the text was played here too, as on 精听: reading along is not the same as having listened
      pane.querySelector('#toRead').onclick = () => {
        stop();
        if (st.heardAll || Object.keys(st.heard).length * 2 >= ls.length) markStep('listen'); else toast('这一步还没打勾：听过一半以上才算听完');
        go('read');
      };
      const shf = pane.querySelector('#shFollow');  // 跟读模式 is on 精听's player: there, with it on
      if (shf) shf.onclick = () => {
        stop();
        if (LOOP.gap === -1) {
          endFollow(); shf.setAttribute('aria-pressed', 'false');
          shf.querySelector('span').textContent = '跟读模式：自动一句一句放，停下来你跟读';
          toast('跟读模式关了'); return;
        }
        LOOP.gap = -1; save('flow-next-loop', LOOP);
        st.mode = 'listen'; save('flow-next-listen-mode', 'listen'); st.followTell = true; listen();
      };
      if (S.user) followLast();
      bindListenHead(stop);
    }

    async function dictateMode() {
      const ls = lines(), nm = await narration(ls);
      if (!pane.isConnected || !activeStudy()) return;
      const score = m._dictScore || (m._dictScore = { got: 0, total: 0 });
      let i = Math.min(m._dictI || 0, ls.length - 1);
      const stop = () => { TTS.stop(); NAR.stop(); CLIP.stop(); };
      const play = slow => {
        stop(); const keep = TTS.rate; TTS.rate = slow ? 0.75 : keep;
        // the AI voice is asked for first and played later, so 慢速 goes along with the sentence, not through TTS.rate
        if (nm) NAR.play(nm.sentences[i].s, nm.sentences[i].e, null, null); else TTS.say(stripLabel(ls[i]), null, null, { pack: id, rate: slow ? 0.75 : undefined });
        TTS.rate = keep;
      };
      function render() {
        pane.innerHTML = `${listenHead()}<div class="card flat dict stack"><div class="row between"><span class="kicker">听写 · 第 ${i + 1} / ${ls.length} 句</span>
            <span class="muted tiny">${score.total ? '这篇正确率 ' + Math.round(score.got / score.total * 100) + '%' : '可以反复播放'}</span></div>
          <div class="row"><button class="btn primary" id="dPlay">${ICON.play.replace('<svg', '<svg width="16" height="16" fill="currentColor"')}<span>播放这一句</span></button><button class="btn small" id="dSlow">慢速</button>${nm || SV.on() ? aiVoiceNote('AI 合成', 'span') : ''}</div>
          <textarea id="dIn" rows="3" lang="en" enterkeyhint="done" placeholder="听到什么写什么，拼不出的词先空着" autocapitalize="off" autocomplete="off" autocorrect="off" spellcheck="false"></textarea>
          <div class="row"><button class="btn" id="dCheck">检查</button><button class="btn ghost" id="dSkip">跳过这句</button></div><div id="dOut"></div></div>
          <div class="section row between"><span class="muted small">听错的词可以直接加入复习。</span><button class="btn" id="toRead">去读 →</button></div>`;
        const inp = pane.querySelector('#dIn');
        pane.querySelector('#dPlay').onclick = () => { play(false); inp.focus({ preventScroll: true }); };
        pane.querySelector('#dSlow').onclick = () => play(true);
        // 「听」 is ticked only when at least half of the sentences were checked with something written: skipping to the end,
        // or checking an empty box, is having looked through it (2026-12-15)
        const written = () => m._dictSet || (m._dictSet = new Set()), enough = () => written().size * 2 >= ls.length;
        const next = () => { i += 1; m._dictI = i; if (i >= ls.length) { m._dictI = 0; toast(enough() ? '这篇听写完了' : '这一步还没打勾：写过一半以上的句子才算'); i = 0; } render(); play(false); };
        pane.querySelector('#dSkip').onclick = next;
        pane.querySelector('#dCheck').onclick = () => {
          const target = stripLabel(ls[i]), ws = wordDiff(target, inp.value), got = ws.filter(w => w.ok).length;
          score.got += got; score.total += ws.length;
          if (inp.value.trim()) written().add(i); if (enough()) markStep('listen');
          if (S.user && ws.length) api('/api/next/skill', { kind: 'dictation', score: got / ws.length, pack: id, target, typed: inp.value, operation_id: rid('dic') }).catch(() => {});
          const missed = [...new Set(ws.filter(w => !w.ok).map(w => w.w))].filter(w => w.length > 3);
          pane.querySelector('#dOut').innerHTML = `<div class="stack-s enter">${wordsHTML(ws)}<div class="muted tiny">写对 ${got} / ${ws.length} 个词</div>
            <div class="row">${missed.length ? `<button class="btn small" id="dAdd">把听错的 ${missed.length} 个词加入复习</button>` : ''}<button class="btn small primary" id="dNext">${i + 1 < ls.length ? '下一句' : '完成'}</button></div></div>`;
          pane.querySelector('#dNext').onclick = next;
          const add = pane.querySelector('#dAdd');
          if (add) add.onclick = async () => {
            if (!S.user) return needLogin('登录后可以把听错的词加入复习。');
            add.disabled = true;
            try {
              const r = await api('/api/next/vocab/add', { pack: id, min_rank: 1500, items: missed.map(w => ({ word: w, sentence: target })) });
              const rest = missed.length - (r.added || 0);
              toast(r.added ? `已加入 ${r.added} 个词${rest ? `；另外 ${rest} 个是常用词或已在复习里` : ''}` : '这几个都是常用词（不用专门背），或已经在复习里了');
              add.textContent = r.added ? `已加入 ${r.added} 个` : '不用加';
            }
            catch (e) { toast(e.message); add.disabled = false; }
          };
        };
        inp.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); pane.querySelector('#dCheck').click(); } });
        pane.querySelector('#toRead').onclick = () => { stop(); go('read'); };
        bindListenHead(stop);
      }
      render();
    }

