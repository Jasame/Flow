    /* check: one question a screen; answer, then the evidence sentence is swept in under the two options that stay */
    function check() {
      if (!m.questions.length) {
        pane.innerHTML = `<div class="empty"><p>这篇还没有理解题。</p>${m.imported ? '<button class="btn primary" id="mkQ">✦ 让 AI 出几道理解题</button><p class="muted tiny">同时挑出值得学的表达，写一段中文导读（用 1 次 AI）。</p>' : ''}</div><div class="row between"><span></span><button class="btn" id="toOut">去用出来 →</button></div>`;
        pane.querySelector('#toOut').onclick = () => { markStep('check'); go('output'); };
        const mk = pane.querySelector('#mkQ');
        if (mk) mk.onclick = async () => {
          if (!S.user) return needLogin('登录后可以让 AI 出题。');
          mk.disabled = true; mk.innerHTML = '<span class="spin"></span> 正在出题…';
          try { await api('/api/next/import/enrich', { id, request_id: sameRid('ie', id) }); delete MAT[id]; toast('题目出好了'); route(true); }
          catch (e) { toast(e.message); mk.disabled = false; mk.textContent = '✦ 让 AI 出几道理解题'; }
        };
        return;
      }
      // One question a screen (B9, 2026-11-26; the user on the mock-ups: 完全做，按照现在的效果图). A tap answers: the other
      // options fold away, the learner's pick and the right one stay, and the block under them says which was right,
      // shows the sentence in the text, and holds the one button (下一题, 看结果 after the last). The result page lists
      // the questions (a tap opens one again, as it was answered) and leads on to 用出来.
      const n = m.questions.length, got = {};
      // was: the version before v2- (2026-12-15); a round saved on this device under it goes on under it, not lost
      const was = typeof m.check_version_was === 'string' && m.check_version_was.trim() ? m.check_version_was : null;
      let version = m.check_version;
      const all = () => Object.keys(got).length === n;
      // Use the step-data prefix so logout and account removal also clear partial rounds.
      // Save only acknowledged outcomes, never choices, answer keys or evidence text.
      const slot = /^u[0-9]+$/.test(studyOwner) && typeof version === 'string' && version.trim()
        ? 'flow-next-steps-check:' + studyOwner + ':' + id : null;
      let raw = null, roundId = rid('check'), expired = false;
      const sameOwner = (strict = false) => {
        if (studyOwner !== snapOwner() || (typeof snapInvalidated === 'function' && snapInvalidated())) return false;
        try {
          const snap = JSON.parse(localStorage.getItem('flow-snap'));
          return !snap || snap.owner === studyOwner;
        } catch (e) { return !strict; }  // New online rounds can run without local storage.
      };
      if (slot) {
        try {
          if (sameOwner()) {
            raw = localStorage.getItem(slot);
            const item = JSON.parse(raw);
            const matches = item && item.owner === studyOwner && item.pack === id && (item.version === version || (was !== null && item.version === was));
            expired = !!(matches && item.expired === true);
            if (matches && !expired &&
                typeof item.round === 'string' && /^check[-a-zA-Z0-9_]{1,75}$/.test(item.round) &&
                Array.isArray(item.marks) && item.marks.length === n && item.marks.includes(null) &&
                item.marks.some(v => typeof v === 'boolean') && item.marks.every(v => v === null || typeof v === 'boolean')) {
              roundId = item.round; version = item.version;
              item.marks.forEach((correct, k) => { if (correct !== null) got[k] = { correct, resumed: true }; });
            }
          }
        } catch (e) { /* unreadable or malformed storage starts a new round */ }
      }
      const validateAnswer = (k, enqueue = false) => {
        if (!slot) return;
        let stale = false;
        try {
          stale = localStorage.getItem(slot) !== raw;
          if (enqueue) {
            const queue = JSON.parse(localStorage.getItem(OUTBOX.key(studyOwner)));
            if (queue !== null && !Array.isArray(queue)) stale = true;
          }
        } catch (e) { stale = enqueue || raw !== null; }
        if (!sameOwner(enqueue || raw !== null) || stale || expired || OUTBOX.list(studyOwner).some(it => it.path === '/api/next/check' &&
            it.body.pack === id && it.body.check_version === version && it.body.round_id === roundId && it.body.index === k)) {
          const message = expired
            ? zhEn('题目已更新，请联网刷新页面后重练。', 'Questions changed. Reconnect and reload to start again.')
            : zhEn('账号或作答进度已变化，请重新打开材料后继续。', 'Account or progress changed. Reopen the article to continue.');
          throw Object.assign(new Error(message), { readingConflict: true });
        }
      };
      const remember = () => {
        if (!slot) return;
        try {
          // A late response must not replace another tab's progress or revive a completed round.
          if (!sameOwner() || localStorage.getItem(slot) !== raw) return;
          if (expired) {
            localStorage.setItem(slot, JSON.stringify({ owner: studyOwner, pack: id, version, round: roundId, expired: true }));
            return;
          }
          if (all()) {
            try { localStorage.removeItem(slot); } catch (e) { /* verify below */ }
            if (localStorage.getItem(slot) === raw && raw) localStorage.setItem(slot, 'null');
            return;
          }
          const next = JSON.stringify({ owner: studyOwner, pack: id, version, round: roundId,
            marks: m.questions.map((_, k) => got[k] ? got[k].correct : null) });
          localStorage.setItem(slot, next);
          raw = next;
        } catch (e) { /* storage is optional for answering */ }
      };
      const note = m.imported ? aiMark('这些题目由 AI 根据这篇文章出，仅供练习') : '';
      const result = k => { const g = got[k];
        if (g.resumed) return `<p class="chk-h"><b>${g.correct ? zhEn('上次答对了', 'Previously correct') : zhEn('上次答错了', 'Previously incorrect')}</b></p>
          <button class="btn primary block chk-go" id="chkGo" type="button">${all() ? '看结果' : '下一题'}</button>`;
        return `<p class="chk-h"><b>${g.correct ? '答对了' : '正确答案是 ' + 'ABCD'[optionOrder(id + ':' + k, m.questions[k].options.length).indexOf(g.answer)]}</b>${g.evidence ? `<span class="tiny muted">${aside() ? '左边原文已经标出来' : '答案在原文这里'}</span>` : ''}</p>${g.evidence ? `<div class="evidence">${esc(g.evidence)}</div>` : ''}
          <button class="btn primary block chk-go" id="chkGo" type="button">${all() ? '看结果' : '下一题'}</button>`; };
      // The question goes to the top of the screen (the material's title scrolls away), so that on a short phone the two
      // options that stay and the block under them are all on screen; the first question is left where the step opened.
      // Under the step bar when that stays at the top of the screen (its own height and where it sticks), else at the top.
      // 平板横放 (B8, 2026-12-09, the user's tablet design): the text stays on the left where 读 had it, the question goes
      // in the column on the right (20-study.js studySide, 'check'), and the sentence an answer rests on is marked in the
      // text. The header and the steps keep their place from 读 to 理解. Turned upright (or a narrower window), the
      // question is back in the page as on a phone; the answers given so far stay (cur, got).
      const aside = () => STUDY_TABLET.matches && document.body.classList.contains('side-aside') && document.querySelector('#studySide.chk-side');
      const H = () => aside() || pane;
      let cur = 0;
      const article = () => { const ls = lines(), ps = textParas(m);
        pane.innerHTML = `<div class="text chk-text" lang="en" aria-label="原文">${ls.map((t, i) => `<span class="sent${i && ps.includes(i) ? ' turn para' : ''}" data-si="${i}">${esc(t)}</span> `).join('')}</div>`; };
      // the sentence the answer is in: the evidence is one of the sentences, or a part of one, or runs over two
      const markEvidence = ev => { const t = pane.querySelector('.chk-text'); if (!t) return;
        t.querySelectorAll('.ev').forEach(x => x.classList.remove('ev'));
        const flat = x => String(x || '').replace(/\s+/g, ' ').trim().toLowerCase(), e = flat(ev); if (!e) return;
        const hit = [...t.querySelectorAll('.sent')].filter(x => { const f = flat(x.textContent); return f && (e.includes(f) || f.includes(e)); });
        hit.forEach(x => x.classList.add('ev'));
        if (hit[0]) hit[0].scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); };
      // In the column the same sentence is marked in the text on the left, so the quote under the answer takes only the room
      // the options leave: whole when it fits, else as many whole lines as do, and under two lines none. Not marked on the
      // left (the sentence was not found there): whole, as on a phone.
      // Where even that is not enough (large text, a short window) the column moves up to the options that stay.
      const fitQuote = move => {
        const col = aside(), box = col && col.querySelector('.q'), res = box && box.querySelector('.chk-res'), ev = res && res.querySelector('.evidence');
        if (!ev) return;
        ev.hidden = false; ev.classList.remove('cut'); ev.style.removeProperty('--n');
        const prompt = box.querySelector('.prompt'), px = (el, k) => parseFloat(getComputedStyle(el)[k]) || 0, whole = ev.offsetHeight;
        // where the options that stay will be: the others are still folding away, so their places are added up, not read
        const top = prompt.getBoundingClientRect().bottom - col.getBoundingClientRect().top + col.scrollTop + px(prompt, 'marginBottom');
        const ends = [...box.querySelectorAll('.chk-o:not(.gone)')].reduce((y, o) => y + 8 + o.firstElementChild.offsetHeight, top);
        const room = () => col.clientHeight - px(col, 'paddingBottom') - ends - 8 - res.offsetHeight;  // under nought: that much is covered
        if (room() < 0 && pane.querySelector('.chk-text .sent.ev')) {
          const lines = Math.floor((room() + whole - 16) / px(ev, 'lineHeight'));
          if (lines >= 2) { ev.classList.add('cut'); ev.style.setProperty('--n', lines); } else ev.hidden = true;
        }
        if (move) col.scrollTop = Math.max(0, Math.min(Math.ceil(-room()), top));
      };
      // once now, and once when the page's words are in the interface's language (English is longer: more lines)
      const fitAnswer = () => { fitQuote(true); requestAnimationFrame(() => { if (pane._chk === token && cur !== 'end') fitQuote(true); }); };
      const token = {}; pane._chk = token;
      const refit = () => { if (pane._chk !== token || !pane.isConnected) removeEventListener('resize', refit); else if (cur !== 'end') fitQuote(); };
      addEventListener('resize', refit);
      const relayout = () => {
        const head = view.querySelector('.study-head');
        if (pane._chk !== token || !pane.isConnected || !head || head.dataset.at !== 'check') { if (STUDY_TABLET.removeEventListener) STUDY_TABLET.removeEventListener('change', relayout); else STUDY_TABLET.removeListener(relayout); return; }
        studySide(m, id, STUDY_TABLET.matches, lines, 'check');
        const col = document.getElementById('studySide'); if (!aside() && col) col.innerHTML = '';   // no second 下一题 left in the hidden column
        if (aside()) article(); else pane.innerHTML = '';
        if (cur === 'end') end(); else show(cur);
      };
      if (STUDY_TABLET.addEventListener) STUDY_TABLET.addEventListener('change', relayout); else if (STUDY_TABLET.addListener) STUDY_TABLET.addListener(relayout);
      const toQ = (score = null) => {
        if (aside()) return;
        const q = score || H().querySelector('.q'), st = document.querySelector('.steps');
        if (!q) return;
        const cs = st ? getComputedStyle(st) : null, under = cs && cs.position === 'sticky' ? st.getBoundingClientRect().height + (parseFloat(cs.top) || 0) : 0;
        window.scrollTo({ top: Math.max(0, window.scrollY + q.getBoundingClientRect().top - under - 8),
          behavior: score || matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      };
      const toResult = () => {
        end();
        // Keep the usual page top unless the score would sit behind the bottom tabs.
        if (!aside() && matchMedia('(max-height:440px)').matches) {
          const score = pane.querySelector('.chk-score'), tabs = document.querySelector('.tabs');
          const bottom = tabs && getComputedStyle(tabs).position === 'fixed' ? tabs.getBoundingClientRect().top : innerHeight;
          if (score && window.scrollY + score.getBoundingClientRect().bottom > bottom) return toQ(score);
        }
        window.scrollTo(0, 0);
      };
      // In the column the progress is the list of this text's questions: answered ones ticked or crossed, the one on
      // screen marked, a tap goes to that question (in place of the row of dots, which stays on a phone).
      const nav = k => `<nav class="chk-nav" aria-label="这篇的题">${m.questions.map((q, i) => { const g = got[i];
        return `<button class="chk-it" type="button" data-k="${i}"${i === k ? ' aria-current="true"' : ''}><span class="k${g && g.correct ? ' ok' : ''}" aria-hidden="true">${g ? (g.correct ? '✓' : '✕') : i + 1}</span><span class="t" lang="en">${esc(q.prompt)}</span><span class="sr-only">${g ? (g.correct ? '答对了' : '答错了') : '还没答'}</span></button>`; }).join('')}</nav>`;
      const navOn = k => { const v = H().querySelector('.chk-nav'); if (!v) return;
        v.outerHTML = nav(k); H().querySelectorAll('.chk-nav [data-k]').forEach(b => b.onclick = () => { if (Number(b.dataset.k) !== cur) show(Number(b.dataset.k)); }); };
      const onward = () => { const b = H().querySelector('#chkGo'); if (!b) return;
        b.onclick = () => { const next = m.questions.findIndex((q, i) => !got[i]); if (next < 0) toResult(); else { show(next); toQ(); } }; };
      const pending = new Map();
      const show = k => {
        const q = m.questions[k], g = got[k];
        cur = k; if (aside()) markEvidence(g && g.evidence);
        H().innerHTML = `<div class="stack-s chk1">${note}<div class="q" data-q="${k}"><div class="chk-top"><span class="tiny muted">第 ${k + 1} / ${n} 题${q.type ? ` · ${esc(q.type)}` : ''}</span>
          ${aside() ? '' : `<span class="chk-dots" aria-hidden="true">${m.questions.map((x, i) => `<i${i <= k || got[i] ? ' class="on"' : ''}></i>`).join('')}</span>`}</div>
          <div class="prompt">${esc(q.prompt)}</div>
          ${optionOrder(id + ':' + k, q.options.length).map((j, pos) => [q.options[j], j, pos]).map(([o, j, pos]) => `<div class="chk-o${g && j !== g.answer && j !== g.pick ? ' gone' : ''}"><button class="ans${g ? (j === g.answer ? ' right' : j === g.pick ? ' wrong' : '') : ''}" data-q="${k}" data-o="${j}"${g ? ' disabled' : ''}><span class="k">${'ABCD'[pos]}</span><span class="t">${esc(o)}</span>${g && j === g.pick && !g.correct ? '<span class="me">你选的</span>' : ''}</button></div>`).join('')}
          ${aside() ? '<nav class="chk-nav"></nav>' : ''}<div class="fb card flat chk-res" aria-live="polite">${g ? result(k) : ''}</div></div></div>`;
        onward(); navOn(k);
        if (aside()) { aside().scrollTop = 0; fitAnswer(); }
        const box = H().querySelector('.q');
        // A tablet rotation or question change must not create a second attempt.
        if (pending.has(k)) {
          const held = pending.get(k), oldNav = held.querySelector('.chk-nav'), newNav = box.querySelector('.chk-nav');
          if (oldNav) oldNav.remove();
          if (newNav) held.querySelector('.fb').before(newNav);
          box.replaceWith(held); return;
        }
        box.querySelectorAll('.ans').forEach(b => b.onclick = async () => {
          if (got[k] || box.dataset.busy || studyOwner !== snapOwner()) return;
          if (slot && !sameOwner()) {
            box.querySelector('.fb').textContent = zhEn('账号已切换，请刷新后再练习。', 'Account changed. Reload before answering.');
            return;
          }
          if ((version !== m.check_version && version !== was) || typeof version !== 'string' || !version.trim()) {
            box.querySelector('.fb').textContent = zhEn('无法确认题目版本，请联网刷新页面后重新作答。',
              'Cannot verify the question version. Reconnect and reload the page before answering.');
            return;
          }
          pending.set(k, box); b.setAttribute('aria-pressed', 'true');
          const j = Number(b.dataset.o);
          box.dataset.busy = '1'; box.querySelectorAll('.ans').forEach(x => x.disabled = true);
          try {
            // help used on this text before the answer (20-study.js HELP): 查词, AI 讲解, 中文
            const help = HELP.of(id), body = { pack: id, index: k, choice: j, round_id: roundId, check_version: version, assisted: help.length > 0, support: help,
              at: Date.now() / 1000 };  // when: an answer sent later from the queue belongs to its own day (00-head.js adds when it was sent)
            validateAnswer(k);
            // Keep a second attempt behind the first answer during a reconnect.
            const pendingAnswer = () => OUTBOX.list(studyOwner).some(it => it.path === '/api/next/check' &&
              it.body.pack === id && it.body.index === k && it.body.check_version === version);
            if (navigator.onLine !== false && pendingAnswer()) {
              await OUTBOX.flush();
              if (studyOwner !== snapOwner()) return;
              if (pendingAnswer()) throw new Error(zhEn('上次作答还没同步，请稍后重试。', 'Your previous answer is still pending. Try again shortly.'));
            }
            // Refresh can replace MAT while this question still refers to the earlier page.
            const copy = OFF.get(id), current = MAT[id];
            const verified = copy && copy.id === id && matchesReadingKey(m, copy);
            const a = verified ? copy.answers[k] : m.answers && m.answers[k];
            const canGrade = !!a && (copy ? verified : Array.isArray(m.answers) && m.answers.length === n) &&
              (!current || current === m || sameReadingQuestions(m, current));
            const saved = await saveLearningAction(studyOwner, '/api/next/check', body, box.querySelector('.fb'), canGrade,
              slot ? enqueue => validateAnswer(k, enqueue) : null);
            if (studyOwner !== snapOwner()) return;
            if (slot && !sameOwner()) {
              box.querySelector('.fb').textContent = zhEn('账号已切换，请切回原账号后重新打开材料。', 'Account changed. Reopen the article after switching back.');
              return;
            }
            if (!saved) return;
            const r = saved.local ? { correct: j === a.answer, answer: a.answer, evidence: a.evidence } : saved.reply;
            got[k] = { local: !!saved.local, pick: j, answer: r.answer, correct: r.correct, evidence: r.evidence };
            remember();
            if (all()) markStep('check');
            if (!box.isConnected) return;   // the learner went to another step while it was being checked
            box.querySelectorAll('.ans').forEach(x => { const o = Number(x.dataset.o);
              if (o === r.answer) x.classList.add('right');
              else if (o === j) { x.classList.add('wrong'); x.insertAdjacentHTML('beforeend', '<span class="me">你选的</span>'); }
              else x.parentNode.classList.add('gone'); });
            box.querySelector('.fb').innerHTML = result(k);
            if (aside()) markEvidence(r.evidence);
            onward(); navOn(k); fitAnswer(); toQ();
            const go2 = box.querySelector('#chkGo'); if (go2 && !matchMedia('(pointer:coarse)').matches) go2.focus({ preventScroll: true });
          } catch (e) {
            if (studyOwner !== snapOwner()) return;
            const stored = e.network && OFF.get(id);
            if (e.status === 409 && e.code === 'check_version_expired') {
              expired = true;
              remember();
              box.querySelector('.fb').textContent = zhEn('题目已更新，请联网刷新页面后重练。', 'Questions changed. Reconnect and reload to start again.');
            } else if (e.readingConflict) {
              box.querySelector('.fb').textContent = e.message;
            } else if (stored && stored.id === id && typeof stored.check_version === 'string' &&
                stored.check_version.trim() && stored.check_version !== version) {
              box.querySelector('.fb').textContent = zhEn('本机保存的题目版本不同。请离开这篇材料，再从已保存的材料中重新打开。',
                'The saved questions differ. Leave this article and reopen it from your saved materials.');
            } else {
              box.querySelector('.fb').textContent = '';
              toast(e.message);
            }
            b.removeAttribute('aria-pressed'); delete box.dataset.busy; box.querySelectorAll('.ans').forEach(x => x.disabled = false);
          }
          finally { pending.delete(k); }
        });
      };
      const end = () => {
        const right = Object.values(got).filter(g => g.correct).length;
        cur = 'end'; if (aside()) markEvidence('');
        H().innerHTML = `<div class="stack chk1 chk-end"><div class="card flat chk-sum"><p class="tiny muted">理解</p><h2 class="chk-score"><b>${right} / ${n}</b> 题答对</h2>
          ${slot && Object.values(got).some(g => g.local || g.resumed) ? `<p class="small muted chk-local">${zhEn('这里显示本机结果。本轮重复作答时，按最先同步成功的答案计分。', 'This device’s result. For each question, the first answer synced this round counts.')}</p>` : ''}
          <div class="chk-list">${m.questions.map((q, i) => `<button class="chk-it" type="button" data-k="${i}"><span class="k${got[i].correct ? ' ok' : ''}" aria-hidden="true">${got[i].correct ? '✓' : '✕'}</span><span class="t">${esc(q.prompt)}</span><span class="sr-only">${got[i].correct ? '答对了' : '答错了'}，点一下再看这一题</span><span class="go" aria-hidden="true">›</span></button>`).join('')}</div></div>
          <div id="score"><button class="btn primary block chk-go" id="toOut" type="button">去用出来</button>
            ${(m.expressions || []).length ? '<div class="row"><button class="link small" id="shareX" type="button" data-tap="share-material">把学会的一句做成卡片，分享或保存</button></div>' : ''}</div></div>`;
        H().querySelectorAll('.chk-it').forEach(b => b.onclick = () => { show(Number(b.dataset.k)); toQ(); });
        const sx = H().querySelector('#shareX'); if (sx) sx.onclick = () => shareFromMaterial(m);
        H().querySelector('#toOut').onclick = () => go('output');
        // After a first article tried without any questions: offer the level questions (and an account) next.
        if (!S.user && !hasProfile()) H().querySelector('#score').insertAdjacentHTML('beforeend', `<div class="card stack-s enter try-next"><b>觉得有用？按你的目标每天推荐一篇</b>
          <span class="small muted">选学习目标和想达到的水平，大约 20 秒；注册以后，进度和收藏会保存下来。</span>
          <div class="row"><a class="btn primary" href="#/welcome" data-tap="trial-level">选学习目标</a><button class="btn" id="trialReg" type="button">注册 / 登录</button></div></div>`);
        const tr = H().querySelector('#trialReg'); if (tr) tr.onclick = () => openLogin();
      };
      if (aside()) article();
      show(m.questions.findIndex((_, k) => !got[k]));
    }

