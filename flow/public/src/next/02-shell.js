  /* ---------- sheet ---------- */
  let sheetReturn = null;
  // Screen readers read the page in Chinese (lang="zh-CN"); English on it (a text, a question, a word, an example)
  // gets lang="en" as it appears, so it is read with an English voice. An element is marked when all of its text is
  // English; one that mixes both is left as it is (VoiceOver and TalkBack still switch for the Latin letters).
  // In English mode (00-i18n.js) the other way round: the page is lang="en" and Chinese on it (a meaning, a translation)
  // gets lang="zh-CN" (and data-lz, taken off again if the text is put into English later).
  const HAN = /[\u3400-\u9fff\uf900-\ufaff]/, LATIN2 = /[A-Za-z]{2}/;  // Chinese characters (not the full-width punctuation)
  function markEnglish(root) {
    const en = uiLang() === 'en', want = en ? HAN : LATIN2, other = en ? LATIN2 : HAN;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), seen = new Set(); let n;
    while ((n = w.nextNode())) {
      const el = n.parentElement;
      if (!el || seen.has(el) || !want.test(n.nodeValue)) continue;
      seen.add(el);
      const own = el.closest('[lang]');
      if (own && own !== document.documentElement) continue;  // it says its language already
      if (!other.test(el.textContent) && !/^(SCRIPT|STYLE|TEXTAREA|OPTION)$/.test(el.tagName)) {
        if (en) { el.lang = 'zh-CN'; el.setAttribute('data-lz', ''); } else el.lang = 'en';
      }
    }
  }
  const EN_NEW = new Set(); let enFrame = 0;
  new MutationObserver(ms => {
    for (const m of ms) for (const x of m.addedNodes) { const e = x.nodeType === 1 ? x : x.parentElement; if (e) EN_NEW.add(e); }
    if (EN_NEW.size && !enFrame) enFrame = requestAnimationFrame(() => { enFrame = 0; EN_NEW.forEach(e => { if (e.isConnected) markEnglish(e); }); EN_NEW.clear(); });
  }).observe(document.body, { childList: true, subtree: true });
  // opts.side (a word looked up, a sentence explained; 30-lookup.js): from 1200 wide the sheet is a panel on the right that
  // leaves the text beside it to read and to tap (no dimming, no locked page, focus free to go back to the text; B8's
  // device plan, the user's pick 2026-12-01); narrower, the usual sheet.
  // (a tablet sideways from 960 on a touch screen too: 99-wide.css's 听 / 读 page, the left column folded to icons)
  const SIDE = matchMedia('(min-width:1200px), (min-width:960px) and (pointer:coarse)');
  // Stop a detached login from changing cookies after another form signs in.
  function cancelLogin() {
    const form = sheetCard.querySelector('#authForm');
    if (form && form.loginController) form.loginController.abort();
    if (form && form.keyboardObserver) form.keyboardObserver.disconnect();
    if (form && form.disposeQuickLogin) form.disposeQuickLogin();
    if (form && form.langUndo) form.langUndo.hidden = false;
  }
  // A dialog over the page (a sheet, 81-privacy.js's document layer): everything else on the page is put out of reach
  // while it is open — no focus, no tap, not read out (inert; aria-hidden for a screen reader on Safari before 15.5) —
  // and given back as it was when it closes (handoff 5.13). The toast stays: it says what just happened. What is already
  // out of reach (a dialog under this one, the closing sheet's copy) is left to whoever put it there.
  function isolateBehind(keep) {
    const done = [];
    [...document.body.children].forEach(c => {
      if (c === keep || c.contains(keep) || c.id === 'toast' || c.hasAttribute('inert') || /^(SCRIPT|STYLE|LINK|NOSCRIPT|TEMPLATE)$/.test(c.tagName)) return;
      done.push([c, c.getAttribute('aria-hidden')]);
      c.setAttribute('inert', ''); c.setAttribute('aria-hidden', 'true');
    });
    return () => done.forEach(([c, was]) => { c.removeAttribute('inert'); if (was == null) c.removeAttribute('aria-hidden'); else c.setAttribute('aria-hidden', was); });
  }
  // the sheet's own: on while a sheet (not the side panel beside a text) is open
  let sheetFree = null;
  function sheetIsolate() {
    const on = !sheetEl.hidden && !sheetEl.classList.contains('side');
    if (on && !sheetFree) sheetFree = isolateBehind(sheetEl);
    else if (!on && sheetFree) { sheetFree(); sheetFree = null; }
  }
  function openSheet(html, onMount, opts) {
    cancelLogin();
    if (sheetEl.hidden) sheetReturn = document.activeElement;
    const side = !!(opts && opts.side && SIDE.matches);
    sheetEl.classList.toggle('side', side); sheetCard.setAttribute('aria-modal', String(!side));
    document.body.classList.toggle('side-sheet', side);
    sheetCard.innerHTML = '<div class="grab" aria-hidden="true"></div>' + html; sheetEl.hidden = false; document.body.classList.toggle('sheet-open', !side);
    if (sheetFree) { sheetFree(); sheetFree = null; }  // a side column turned into a sheet, or the other way: as it is now
    sheetIsolate();
    // A finger does not need a focused field (it would pop the keyboard up over the sheet); a keyboard user does.
    const f = sheetCard.querySelector(TOUCH ? '[autofocus]' : '[autofocus],input,button:not([data-close])');
    const content = sheetCard.firstElementChild;
    if (!(opts && opts.focus === false)) setTimeout(() => {
      // A tap or password manager may already have focused a field while
      // the sheet was opening. Never steal Enter or focus a replaced sheet.
      if (!content.isConnected || sheetEl.hidden || sheetCard.contains(document.activeElement)) return;
      // Sending a code can disable the focused button before this timer fires.
      if (sheetCard.querySelector('#authForm [data-send]:disabled')) return;
      (f || sheetCard).focus({ preventScroll: true });
    }, 30);
    if (onMount) onMount(sheetCard);
  }
  // Closing slides the sheet down and fades it (0.16 s; B9's design audit, 2026-11-25), from wherever a finger let it
  // go. The sheet itself is closed at once (everything that asks whether one is open, focus, a sheet opened right after);
  // what moves is a copy of it, without ids, that nothing can reach and a screen reader does not see.
  function sheetGhost() {
    if (REDUCED || sheetEl.hidden || !sheetCard.firstChild) return;
    const g = sheetEl.cloneNode(true), c = g.querySelector('.sheet-card');
    g.removeAttribute('id'); g.querySelectorAll('[id]').forEach(x => x.removeAttribute('id'));
    g.classList.add('sheet-ghost'); g.setAttribute('aria-hidden', 'true'); g.inert = true;
    document.body.appendChild(g); if (c) c.scrollTop = sheetCard.scrollTop;
    setTimeout(() => g.remove(), 200);
  }
  // Turned upright (or the window made narrow) with a word open in the panel: the same words as the usual sheet, at once, so
  // nothing is lost and nothing is left half-laid-out.
  function sideToSheet() {
    if (sheetEl.hidden || !sheetEl.classList.contains('side') || SIDE.matches) return;
    sheetEl.classList.remove('side'); sheetCard.setAttribute('aria-modal', 'true');
    document.body.classList.remove('side-sheet'); document.body.classList.add('sheet-open');
    sheetIsolate();
  }
  if (SIDE.addEventListener) SIDE.addEventListener('change', sideToSheet); else if (SIDE.addListener) SIDE.addListener(sideToSheet);
  // Both delayed layout passes must yield to the same scroll gesture, even before the first scroll event.
  function watchScrollIntent(cancel) {
    const intent = e => {
      if (e.type === 'keydown' && !['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(e.key)) return;
      if (e.type === 'pointermove' && !(e.buttons & 1)) return;
      cancel();
    };
    const events = ['wheel', 'touchmove', 'pointermove', 'keydown'];
    events.forEach(type => window.addEventListener(type, intent, { passive: true, capture: true }));
    return () => events.forEach(type => window.removeEventListener(type, intent, true));
  }
  // The steps move as the navigation slides away. Follow their sticky inset, not
  // their initial document position below the article heading.
  function watchPlayerToolbar(toolbar) {
    const steps = view.querySelector('.steps');
    if (!steps) return;
    let frame = 0;
    const place = () => {
      const y = (parseFloat(getComputedStyle(steps).top) || 0) + steps.offsetHeight;
      toolbar.style.setProperty('--mp-top', y + 'px');
    };
    const track = e => {
      if (e.target !== steps || e.propertyName !== 'top') return;
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      place();
      if (e.type === 'transitionrun') {
        const tick = () => { place(); frame = requestAnimationFrame(tick); };
        frame = requestAnimationFrame(tick);
      }
    };
    const events = ['transitionrun', 'transitionend', 'transitioncancel'];
    events.forEach(name => steps.addEventListener(name, track));
    const resize = typeof ResizeObserver !== 'undefined' && new ResizeObserver(place);
    if (resize) { resize.observe(steps); resize.observe(bar); }
    // keepPlace restores the top line after a turn. If the playing line used to be in sight,
    // make sure the shorter viewport hasn't left it behind the tabs. Respect manual scrolling.
    let away = null, pending = 0;
    const active = () => view.querySelector('.line.now, .sent.now');
    const note = () => {
      if (pending || document.hidden) return;
      const line = active();
      if (!line) { away = null; return; }
      const r = line.getBoundingClientRect(), { top, bottom } = studyBounds();
      const middle = r.top + r.height / 2;
      away = middle < top || middle > bottom ? line : null;
    };
    const cancel = () => { clearTimeout(pending); pending = 0; };
    const refit = () => {
      place();
      cancel();
      const line = active();
      if (!line || line === away || document.hidden) return;
      pending = setTimeout(() => {
        pending = 0;
        if (!toolbar.isConnected || document.hidden || line !== active()) return;
        const r = line.getBoundingClientRect(), { top, bottom } = studyBounds();
        const fits = r.height <= bottom - top;
        const visible = fits ? r.top >= top && r.bottom <= bottom : r.bottom > top && r.top < bottom;
        if (!visible) centerStudyLine(line);
      }, 150);  // after keepPlace's final adjustment at 120 ms
    };
    window.addEventListener('resize', refit);
    window.addEventListener('scroll', note, { passive: true });
    const unwatch = watchScrollIntent(cancel);
    document.addEventListener('visibilitychange', refit);
    const removal = new MutationObserver(() => {
      if (toolbar.isConnected && steps.isConnected) return;
      if (frame) cancelAnimationFrame(frame);
      if (resize) resize.disconnect();
      removal.disconnect();
      events.forEach(name => steps.removeEventListener(name, track));
      cancel();
      window.removeEventListener('resize', refit);
      window.removeEventListener('scroll', note);
      unwatch();
      document.removeEventListener('visibilitychange', refit);
    });
    removal.observe(view, { childList: true });
    place();
  }

  function studyBounds() {
    const steps = view.querySelector('.steps'), tools = view.querySelector('.mp-toolbar');
    const top = (steps ? (parseFloat(getComputedStyle(steps).top) || 0) + steps.offsetHeight : topBarH()) + (tools ? tools.offsetHeight : 0);
    let bottom = innerHeight;
    for (const el of [MINI.el, document.querySelector('.tabs')]) {
      if (!el || !el.offsetHeight) continue;
      const r = el.getBoundingClientRect();
      if (r.top > 0 && r.width > innerWidth / 2) bottom = Math.min(bottom, r.top);
    }
    return { top, bottom };
  }

  function centerStudyLine(el) {
    const behavior = REDUCED ? 'auto' : 'smooth';
    // Only the first sentence shares the viewport with the active follow switch.
    // Keep subsequent sentences independent so a long text can scroll normally.
    const follow = el.matches('.line[data-i="0"]') && view.querySelector('#lsFollow[aria-pressed=true]');
    if (!follow && !MINI.collapsed()) { el.scrollIntoView({ block: 'center', behavior }); return; }
    const { top, bottom } = studyBounds(), r = el.getBoundingClientRect();
    let target = Math.max(top + 6, (top + bottom - r.height) / 2);
    if (follow) {
      const first = top + 8 + r.top - follow.getBoundingClientRect().top;
      if (bottom - first >= Math.min(44, r.height)) target = Math.max(target, first);
    }
    window.scrollBy({ top: r.top - target, behavior });
  }

  function followTop(button, desired) {
    const { top, bottom } = studyBounds();
    return Math.max(top + 8, Math.min(desired, bottom - button.offsetHeight - 8));
  }
  // Turn the tablet, or split the screen, while reading or listening: the line that was at the top of the screen stays there (the
  // text is laid out again in another width; B8, the user's 「转屏时……读到的位置……都不能丢」 2026-12-09). The line is noted while
  // scrolling and put back after the resize (twice: the layout and the fonts settle a frame later).
  const rememberFollow = (function keepPlace() {
    const SEL = '#view [data-si], #view .line[data-i]';
    let el = null, off = 0, raf = 0, quiet = 0;
    function note() {
      raf = 0;
      if (Date.now() < quiet) return;
      el = null;
      // Keep a visible recording stop or follow switch reachable. If scrolled away, keep the text.
      const follow = document.querySelector('.line.sh .rec[aria-pressed=true], #lsFollow[aria-pressed=true]');
      if (follow) {
        const r = follow.getBoundingClientRect();
        if (r.height && follow.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))) {
          el = follow; off = r.top; return;
        }
      }
      const all = document.querySelectorAll(SEL);
      const edge = all.length && MINI.collapsed() ? studyBounds().top : 80;
      for (let i = 0; i < all.length; i++) { const r = all[i].getBoundingClientRect(); if (r.bottom > edge) { el = all[i]; off = r.top; return; } }
    }
    function put() {
      if (!el || !el.isConnected) return;
      const follow = el.id === 'lsFollow' || el.matches('.line.sh .rec');
      if (follow && el.getAttribute('aria-pressed') !== 'true') return;
      const d = el.getBoundingClientRect().top - (follow ? followTop(el, off) : off);
      if (Math.abs(d) > 2) window.scrollBy(0, d);
    }
    let frame = 0, settle = 0;
    const cancelRestore = () => {
      cancelAnimationFrame(frame); clearTimeout(settle);
      quiet = 0;  // note the position chosen by the user, even inside the resize quiet period
    };
    watchScrollIntent(cancelRestore);
    window.addEventListener('scroll', () => { if (!raf) raf = requestAnimationFrame(note); }, { passive: true });
    window.addEventListener('resize', () => {
      cancelRestore();
      quiet = Date.now() + 500;
      put();
      frame = requestAnimationFrame(() => { put(); settle = setTimeout(put, 120); });
    });
    // Entering follow mode can fall inside the previous viewport's resize quiet
    // period. Record the new position even if scrolling fires no further event.
    return button => {
      quiet = 0;
      el = button;
      off = button.getBoundingClientRect().top;
    };
  })();
  function closeSheet() {
    if (sheetEl.hidden && paneDone()) return;  // what was opened in 我的's column on a tablet: the row drawn again (81-me.js)
    cancelLogin();
    sheetGhost();
    sheetEl.hidden = true; sheetCard.innerHTML = ''; sheetCard.style.transform = ''; document.body.classList.remove('sheet-open', 'side-sheet');
    sheetEl.classList.remove('side'); sheetCard.setAttribute('aria-modal', 'true');
    sheetIsolate();
    if (sheetReturn && document.contains(sheetReturn) && sheetReturn.focus) sheetReturn.focus({ preventScroll: true });
    sheetReturn = null;
  }
  const sheetLocked = () => !!sheetCard.querySelector('[data-lock]');  // a sheet that waits for an answer (askAgeOnce)
  sheetEl.addEventListener('click', e => { const c = e.target.closest('[data-close]'); if (c && (!sheetLocked() || sheetCard.contains(c))) closeSheet(); });
  document.addEventListener('keydown', e => {
    if (sheetEl.hidden) return;
    if (e.key === 'Escape') { e.preventDefault(); if (!sheetLocked()) closeSheet(); return; }
    if (e.key !== 'Tab' || sheetEl.classList.contains('side')) return;  // a side panel: Tab goes on to the text
    const f = [...sheetCard.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),textarea:not([disabled]),select,[tabindex="0"]')].filter(x => x.offsetParent !== null);
    if (!f.length) return;
    if (!sheetCard.contains(document.activeElement)) { e.preventDefault(); f[0].focus(); return; }  // focus had slipped out
    if (e.shiftKey && (document.activeElement === f[0] || document.activeElement === sheetCard)) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
  // While a sheet is open, focus cannot wander into the page behind it (e.g. Tab pressed while it was still loading).
  document.addEventListener('focusin', e => { if (!sheetEl.hidden && !sheetEl.hasAttribute('inert') && !sheetEl.classList.contains('side') && !sheetEl.contains(e.target)) sheetCard.focus({ preventScroll: true }); });
  (function sheetSwipe() {  // drag the sheet down to close it, like any phone sheet
    let y0 = null, dy = 0;
    sheetCard.addEventListener('touchstart', e => { y0 = sheetCard.scrollTop <= 0 && e.touches.length === 1 ? e.touches[0].clientY : null; dy = 0; }, { passive: true });
    sheetCard.addEventListener('touchmove', e => { if (y0 == null) return; dy = e.touches[0].clientY - y0; if (dy > 0) sheetCard.style.transform = `translateY(${dy}px)`; }, { passive: true });
    sheetCard.addEventListener('touchend', () => { if (y0 == null) return; y0 = null; if (dy > 90 && !sheetLocked()) closeSheet(); else sheetCard.style.transform = ''; });
  })();
  // On phones the bottom tabs step aside while typing, so the keyboard never covers the field and its button.
  document.addEventListener('focusin', e => { if (TOUCH && isTyping(e)) document.body.classList.add('typing'); });
  document.addEventListener('focusout', () => setTimeout(() => { if (!isTyping({ target: document.activeElement })) document.body.classList.remove('typing'); }, 80));
  // ⌘/Ctrl + Enter sends any writing box that says where its button is (data-submit).
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || !(e.metaKey || e.ctrlKey) || !e.target.dataset || !e.target.dataset.submit) return;
    const b = document.querySelector(e.target.dataset.submit); if (b && !b.disabled) { e.preventDefault(); b.click(); }
  });
  // Site-wide keys: ? lists the shortcuts, / jumps to the search box.
  document.addEventListener('keydown', e => {
    if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || isTyping(e) || !sheetEl.hidden) return;
    if (e.key === '?') { e.preventDefault(); shortcutHelp(); }
    else if (e.key === '/') { const q = view.querySelector('input[type=search]'); if (q) { e.preventDefault(); q.focus(); } }
  });
  function shortcutHelp() {
    const rows = [['通用', [['?', '显示这张快捷键表'], ['/', '跳到搜索框'], ['⌘/Ctrl + K', '查词'], ['Esc', '关闭弹窗；顶栏有「返回」时，返回上一页'], ['⌘/Ctrl + ↵', '提交写作、复述、翻译']]
        .concat(RAIL.matches ? [['⌘ + \\', '收起或展开左边的图标栏']] : [])],
      ['听', [['空格 / K', '播放、暂停或继续全文']]], ['读', [['Tab 进入正文，← →', '逐词移动'], ['↵', '查当前的词'], ['E', 'AI 讲解当前这句']]],
      ['复习', [['← ↓ →', '正面：不认识 / 模糊 / 认识（「认识」放在左边时左右反过来）'], ['← ↓ →', '翻面：记错了 / 模糊 / 没错'], ['1 / 2 / 3', '从左到右的按钮'], ['↵ 或 空格', '翻面：加了框的那个（正面选的那一个）'], ['E', '太简单，以后不用再背'], ['X', '其实记错了'],
        ['← →', '测词汇量：默认不认识 / 认识（「认识」放在左边时反过来）']]]];  // 「认识」放在 (50-words.js KNOW): by place on screen
    meSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">键盘快捷键</h2>${rows.map(([t, ks]) => `<div class="stack-s"><div class="kicker">${t}</div><dl class="keys">${ks.map(([k, d]) => `<dt><kbd>${esc(k)}</kbd></dt><dd>${esc(d)}</dd>`).join('')}</dl></div>`).join('')}
      ${TOUCH ? '<p class="muted small">触屏：复习时左滑「不认识」、右滑「认识」；弹窗向下拖可以关闭。</p>' : ''}<button class="btn ghost" data-close>关闭</button></div>`);
  }

  /* ---------- session ---------- */
  // The home data carries the session too (who is signed in, the CSRF token): one request, not two in a row,
  // which on a line from mainland China to the server is about a second saved. Signed in, the server ignores the
  // guest's level and themes in the query, so asking before S.user is known gives the same answer.
  // The home data: who is signed in, today's plan and counts. Kept on the phone for the next visit (05-data.js).
  // Says whether anything changed since the copy the page was drawn from.
  const SIGNED_IN = 'flow-signed-in';  // this device has signed in at least once (openLogin's first tab)
  async function refreshHome() {
    const home = await api('/api/next/home' + guestQuery(true, true));
    // Stop the old owner's playback before a background refresh changes the session.
    // Explicit sign-in applies its own verified home and finishes the handoff first.
    if (checkOpenStudy && home.session) {
      const user = home.session.user;
      checkOpenStudy(user ? 'u' + user.id : 'guest');
    }
    return applyHome(home);
  }
  function applyHome(home) {
    const before = S.home ? JSON.stringify(S.home) : '', previousOwner = snapOwner();
    S.home = home;
    if (S.home.session) { S.user = S.home.session.user; S.csrf = S.user ? S.user.csrf : ''; setTimeout(askAgeOnce, 400); }
    if (S.user && !load(SIGNED_IN)) save(SIGNED_IN, 1);  // this device has signed in: the sign-in sheet opens on 登录 from now on
    if (previousOwner !== snapOwner()) S.placed = '';
    if (S.user) {
      // Never use a previous visitor's identity, grade or exam to fill an account.
      guestProgress = {};
      pendingGuestLogin = null;
      if (S.guest) { S.guest = null; save('flow-next-guest', null); }
    }
    roleTabs();
    S.homeFromSnap = false; DATA.ok();
    const changed = before !== JSON.stringify(S.home);
    if (changed) snapHome();
    if (S.home.profile && S.home.profile.voice) { S.voice = S.home.profile.voice; save('flow-next-voice', S.voice); markVoice(); }
    if (S.user && S.home.profile) accentFromAccount(S.home.profile);  // 主题色 kept with the account (07-accent.js)
    if (S.user && S.home.profile) langFromAccount(S.home.profile);  // and 界面语言 (07-lang.js)
    if (S.user && S.home.profile) prefsFromAccount(S.home.profile);  // and the rest of 使用习惯 (07-prefs.js)
    setDueBadge();
    return changed;
  }
  // 底栏 「练习」「单词」: a small ink dot when something waits, never a number (the user, 2026-11-26: 少数字，角标给人压力;
  // B9); a screen reader still hears how many, in the tab's own name: 「单词，有 10 项」
  function tabCount(id, n, name, what) {
    const b = document.getElementById(id); if (!b) return;
    b.hidden = !n; b.textContent = '';
    const a = b.closest('a'); if (a) { if (n) a.setAttribute('aria-label', `${name}，有 ${n} 项${what || ''}`); else a.removeAttribute('aria-label'); }
  }
  // Today's words as the review or the 单词 page just counted them (today's share, 'more' = 继续复习 past it): kept in
  // the home data, so 练习's 「复习单词」 and the 「单词」 tab lose their dot the moment the last word is done (the owner,
  // 2026-11-26: the dot stayed with nothing left to review). 继续复习's counts are everything due: not today's share.
  function wordCounts(o) {
    const st = S.home && S.home.stats;
    if (!st || !o || o.due == null || o.more) return;
    st.due = o.due; st.new = o.new || 0; if (o.minutes != null) st.minutes = o.minutes;
    setDueBadge();
  }
  function setDueBadge() {
    const st = S.home && S.home.stats, due = st ? st.due + st.new : 0, other = st ? st.other_due || 0 : 0;
    tabCount('dueBadge', due, '单词');
    tabCount('otherBadge', other, '练习');  // the mistakes, patterns and sentences due again (练习 → 复习, 49-practice.js)
    tabCount('radarBadge', st ? st.radar_due || 0 : 0, '能力', '该测了');  // 底栏「能力」: skills due to be measured (48-radar.js)
  }
  // The page drawn again with fresher data, without the loading skeleton or the entrance animation, and only when it
  // would not take anything from the learner (a sheet open, typing in a field, another page by now, a whole text being
  // read or paused, a sound or a recording going: a redraw stops them — 语流 07's iPhone run, 2026-11-25: 播放全文 tapped
  // right after opening an article, the fresher 今日 came in and the reading was gone, as if read to its end).
  function redrawQuietly(drawnFor) {
    if (location.hash !== drawnFor || !sheetEl.hidden || (document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName))) return;
    if (LONG.r || audioBusy() || paneFilling()) return;  // a form being filled in in 我的's column on a tablet (81-me.js)
    S.homeFresh = true; route(true, true);
  }
  // Back in front after a while (the phone unlocked the next morning, a tab left open): the page still said what was
  // true when it was drawn, yesterday's 已完成 3 / 3, a tab's dot for words reviewed since on another device (B9's
  // audit, 2026-11-26: 提醒和真实状态对不上). The home data is asked for again: the tabs' dots follow at once, and 今日 and
  // 练习, which are made of it, are drawn again quietly if anything changed. A short look away asks nothing.
  const AWAY = { at: 0, long: 5 * 60000 };
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') { AWAY.at = Date.now(); return; }
    if (checkOpenStudy && !checkOpenStudy()) return;
    if (!AWAY.at || !S.home) return;
    const now = Date.now();
    const rollover = planDay(now) !== planDay(AWAY.at);
    if (!rollover && now - AWAY.at < AWAY.long) return;
    AWAY.at = 0;
    const drawnFor = location.hash, name = parts()[0], owner = snapOwner();
    if (rollover) DATA.rolloverOwner = owner;
    refreshHome().then(changed => {
      if (owner !== snapOwner() || snapInvalidated()) return;
      if (DATA.rolloverOwner === owner) DATA.rolloverOwner = null;
      if (changed && (name === '' || name === 'practice')) redrawQuietly(drawnFor);
    }).catch(() => { /* keep a failed rollover pending until reconnect */ });
  });
  function needLogin(reason) { openLogin(reason); return false; }
  /* ---------- sign in, sign up, a forgotten password ---------- */
  // With mail configured (production), sign-up, code login and a forgotten password use an emailed 6-digit code;
  // without it only username + password is offered, as the server then accepts.
  async function mailOn() {
    if (S.home && S.home.session && 'mail' in S.home.session) return !!S.home.session.mail;  // carried by the home data
    if (S.mail == null) { try { const h = await api('/api/health'); S.mail = !!h.mail; S.inviteOnly = !!h.invite; } catch (e) { return true; } }
    return S.mail;
  }
  // 内测版 (FLOW_SIGNUP_INVITE_ONLY, beta_invites.py): a new 学生账号 needs an invite code; 语流's sign-up asks for none
  async function inviteOn() {
    if (S.home && S.home.session && 'invite' in S.home.session) return !!S.home.session.invite;
    if (S.inviteOnly == null) await mailOn();
    return !!S.inviteOnly;
  }
  // An account without an email cannot reset a forgotten password by itself: say so on 今日 until it binds one
  // (or the learner says 以后再说, which waits 14 days).
  function mailNudgeHTML() {
    const u = S.user, mail = S.home && S.home.session && S.home.session.mail;
    if (!u || u.email_bound !== false || !mail || Date.now() - (load('flow-next-mail-nudge') || 0) < 14 * 864e5) return '';
    // one line, put away with ✕ (以后再说: 14 days), not a card with two buttons (学优秀 UI 第一批, the user's pick 2026-11-25)
    return `<div class="mail-nudge mail-line" id="mailNudge" role="note"><span>绑定邮箱，忘记密码时可以自己找回</span>
      <button class="link small" id="mnBind" type="button" data-tap="notice-mail">去绑定</button><button class="mn-x" id="mnLater" type="button" aria-label="以后再说，14 天后再提醒">✕</button></div>`;
  }
  // A few entry points are counted, how many taps a day and nothing about who, so the operator console can compare
  // the weeks before and after a release (flow_admin.TAP_LABEL lists them). Best effort: a lost count does not matter.
  document.addEventListener('click', e => {
    const t = e.target.closest && e.target.closest('[data-tap]'); if (!t) return;
    const fold = t.tagName === 'SUMMARY' && t.parentElement; if (fold && fold.open) return;
    try { navigator.sendBeacon('/api/next/tap', JSON.stringify({ k: t.dataset.tap })); } catch (x) { /* not counted */ }
  }, true);
  // In WeChat's built-in browser: a slim bar, under the top bar, on opening the page in the phone's browser, where every
  // sound plays and the app can be put on the home screen. Closed, it stays away for a week.
  function wechatBar() {
    if (!WECHAT) return;
    const ios = /iPhone|iPad|iPod/i.test(navigator.userAgent), menu = ios ? '在默认浏览器中打开' : '在浏览器打开';
    // The first visit in WeChat: an arrow to the ··· menu, the two steps, and a way to copy the address instead.
    if (!load('flow-wx-guide')) {
      save('flow-wx-guide', Date.now());
      const g = document.createElement('div'); g.className = 'wx-guide'; g.setAttribute('role', 'dialog'); g.setAttribute('aria-label', '在浏览器里打开');
      g.innerHTML = `<svg class="wx-arrow" viewBox="0 0 120 120" aria-hidden="true"><path d="M20 110 C 40 60, 70 40, 104 16" /><path d="M86 14 L106 14 L102 34" /></svg>
        <div class="wx-steps"><b>在浏览器里打开，用起来更顺</b>
          <ol><li>点右上角的「···」</li><li>选「${menu}」</li></ol>
          <span class="small">在浏览器里可以听全部录音、用浏览器朗读，还能把语流放到手机桌面。</span>
          <div class="row"><button class="btn" type="button" id="wxCopy">复制网址</button><button class="btn primary" type="button" id="wxStay">先在微信里看看</button></div></div>`;
      document.body.appendChild(g);
      g.querySelector('#wxStay').onclick = () => g.remove();
      g.querySelector('#wxCopy').onclick = async () => {
        const url = location.origin + '/';
        try { await navigator.clipboard.writeText(url); toast('网址已复制，到浏览器里粘贴打开'); } catch (e) { toast('长按复制：' + url); }
      };
    }
    if (Date.now() - (load('flow-wx-bar') || 0) < 7 * 864e5) return;
    const el = document.createElement('div'); el.className = 'wx-bar'; el.setAttribute('role', 'note');
    el.innerHTML = `<span>微信里部分声音和安装功能用不了。点右上角「···」，选「${menu}」，可以听全部音频，还能把语流装到桌面。</span>
      <button type="button" class="wx-x" aria-label="关闭提示">×</button>`;
    el.querySelector('.wx-x').onclick = () => { save('flow-wx-bar', Date.now()); el.remove(); };
    document.getElementById('bar').after(el);
  }
  function bindMailNudge(after) {
    const b = document.getElementById('mnBind'), l = document.getElementById('mnLater');
    if (b) b.onclick = () => bindEmailSheet('');
    if (l) l.onclick = () => { save('flow-next-mail-nudge', Date.now()); if (after) after(); else { const n = document.getElementById('mailNudge'); if (n) n.remove(); } };
  }
  const USERNAME_OK = /^[^\s@<>"'\\/]{2,40}$/;
  function pwField(label, name, auto, hint) {
    return `<label class="field">${label}<span class="pw-wrap"><input ${auto === 'current-password' ? 'id="current-password"' : ''} name="${name}" type="password" autocomplete="${auto}" ${auto === 'new-password' ? 'minlength="10"' : ''} required>
      <button class="pw-eye" type="button" aria-label="显示密码" aria-pressed="false" data-eye>${ICON.eye}</button></span>${hint ? `<span class="hint">${hint}</span>` : ''}</label>`;
  }
  function bindEyes(card) {
    card.querySelectorAll('[data-eye]').forEach(b => b.onclick = () => {
      const i = b.previousElementSibling, show = i.type === 'password';
      i.type = show ? 'text' : 'password'; b.setAttribute('aria-pressed', String(show)); b.setAttribute('aria-label', show ? '隐藏密码' : '显示密码'); i.focus();
    });
  }
  function fieldError(form, err, x) {  // the message under the form, and the field it is about marked and focused
    err.textContent = x.message;
    form.querySelectorAll('[aria-invalid]').forEach(i => i.removeAttribute('aria-invalid'));
    const f = x.field && form.elements[x.field]; if (f && f.setAttribute) { f.setAttribute('aria-invalid', 'true'); f.focus(); } else if (f && f[0]) f[0].focus();  // a radio group: its first
  }
  // opts.teacher: the token of a 老师注册链接 (teacher_service.py): only the sign-up, no 年龄段, and the account is a teacher's.
  // Device preferences may survive a reload. They are not proof of who chose
  // them. Only transfer choices and test answers made in this guest document.
  let guestProgress = {}, pendingGuestLogin = null;
  // Which tab the sheet opens on when the caller names none (a 「登录 / 注册」 button, an AI feature for a guest): 注册 on a
  // device that has never signed in, 登录 on one that has (handoff 5.15: new learners landed on 登录 and looked for a way
  // in). The mark is set whenever the server says someone is signed in (refreshHome), so a device signed in before the
  // mark existed gets it on its next visit; 退出登录 with 「也清掉这台设备上的学习设置」 clears it (81-me.js). A button
  // that says only 登录 asks for 'pw'.
  // A device signed out before the mark existed (Q1 on #904): what an account left here that signing out keeps (a
  // listening position, 每周目标 lowered) says so too. Failing those, the accounts remembered for 切换账号 (on the server,
  // 81-switch.js) are asked for in the background while 注册 shows: any there sets the mark for the next time (the sheet
  // does not jump under the learner's finger).
  function authTabFirst() {
    let seen = !!load(SIGNED_IN);
    if (!seen) try { seen = load('flow-goal-lower') != null || Object.keys(localStorage).some(k => /^flow-progress:u\d/.test(k)); } catch (e) { /* private mode */ }
    if (seen) { save(SIGNED_IN, 1); return 'pw'; }
    if (navigator.onLine !== false) request('/api/account/list', undefined, true).then(x => { if (x.j && Array.isArray(x.j.items) && x.j.items.length) save(SIGNED_IN, 1); }).catch(() => {});
    return 'reg';
  }
  async function openLogin(reason, tab, opts) {
    let quickAllowed = true;
    // 安卓 App 的基本模式（1.0.4 起：没同意《用户协议》《隐私和数据》）：登录、注册、验证码都会被 App 拦下（403 app-consent）。
    // 先请 App 再问一次同意（它等学员答完才回 'agreed' 或 'basic'）：同意了就接着打开这个框，还是不同意就不打开，
    // 免得填完才被拦（C2，docs/native-bridge.md §10）
    if (window.FlowApp && FlowApp.has && FlowApp.has('privacy')) {
      let st = null; try { st = await FlowApp.call('privacy.state'); } catch (e) { /* the app could not say: as in a browser */ }
      quickAllowed = !!st && st.state === 'agreed';
      if (st && st.state === 'basic') {
        let r = null; try { r = await FlowApp.call('privacy.ask'); } catch (e) { /* no answer: as not agreed */ }
        if (r !== 'agreed') return;
        quickAllowed = true;
      }
    }
    // opts.add: 切换账号 → 添加账号 (81-switch.js): the account in use stays on this device (account_switch.py)
    const mail = await mailOn(), teacher = opts && opts.teacher, invite = !teacher && await inviteOn(), add = !!(opts && opts.add);
    const more = add ? { add: true } : {};
    tab = teacher ? 'reg' : tab || authTabFirst(); if (!mail && (tab === 'code' || tab === 'reset')) tab = 'pw';
    // 注册 and 登录 side by side, one level (the owner on WeChat, 2026-11-25: 「注册一般和登录是一级的」); 密码 or 验证码 is
    // a choice inside 登录, a link under its form
    const tabs = [['reg', '注册', 'reg'], ['pw', '登录', 'pw code']];
    const reset = tab === 'reset';
    const unverified = () => !S.user && pendingGuestLogin && !pendingGuestLogin.id;
    openSheet(`<div class="stack auth">
      <div><h2 class="h2" id="sheetTitle">${teacher ? (add ? '把老师账号加到这台设备' : '注册老师账号') : reset ? '找回密码' : add ? '添加账号' : tab === 'reg' ? '注册语流' : '登录语流'}</h2>${reason ? `<p class="muted small">${esc(reason)}</p>` : ''}</div>
      ${teacher ? '' : reset ? '<p class="small">填绑定的邮箱，收到验证码后设一个新密码。设好就直接登录，其他手机和电脑上的登录会退出。</p>'
        : `<div class="seg two" role="tablist" aria-label="注册或登录">${tabs.map(([k, l, on]) => `<button role="tab" type="button" data-tab="${k}" aria-selected="${on.split(' ').includes(tab)}">${l}</button>`).join('')}</div>`}
      <p id="guestWarning" class="small" role="status" hidden></p>
      ${tab === 'pw' && quickAllowed && !S.user && !teacher && !add ? '<section class="quick-login" hidden></section>' : ''}
      <form id="authForm" class="stack" novalidate>${authFields(tab, mail, teacher, invite)}</form>
      <p class="err" id="authErr" role="alert"></p>
      ${reset ? '<button class="btn ghost" type="button" data-tab="pw">返回登录</button>' : `<button class="btn ghost" data-close type="button">${tab === 'reg' && !teacher ? '先不注册' : '先不登录'}</button>`}</div>`, card => {
      // A short landscape sheet may still be scrolled to the previous
      // method's footer. Start at the new heading without opening a keyboard.
      card.scrollTop = 0;
      bindEyes(card);
      if (tab === 'reg' && !teacher) bindAge(card, false);
      const form = card.querySelector('#authForm'), err = card.querySelector('#authErr');
      // A recent language change puts Undo above the account rows on small screens.
      // Keep its original expiry and restore it on dismissal if still present.
      form.langUndo = document.querySelector('.lang-undo:not([hidden])');
      if (form.langUndo) form.langUndo.hidden = true;
      const warnIfUnverified = () => {
        const warning = card.querySelector('#guestWarning');
        warning.hidden = !unverified();
        form.parentElement.classList.toggle('auth-warning', !warning.hidden);
        if (!warning.hidden) warning.textContent = zhEn('上次登录中断，无法确认账号。本页的访客进度不会转入账号。如有草稿，请只关闭登录框，先另存草稿。请勿刷新或关闭网页。', 'We couldn’t verify your last sign-in. Guest progress won’t transfer. If you have a draft, close only the sign-in dialog and save a copy first. Don’t refresh or close the page.');
      };
      warnIfUnverified();
      // Only carry the identifier between views of this dialog. Never persist
      // an email, copy secrets, or carry consent over to a different form.
      const fields = !teacher && !add && !S.user ? (opts && opts.fields || {}) : null;
      if (fields) {
        if (form.email && fields.email) form.email.value = fields.email;
        if (form.username) form.username.value = (tab === 'pw' && fields.email) || fields.name || '';
      }
      card.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => {
        if (fields) {
          if (form.email) fields.email = form.email.value.trim();
          if (form.username) {
            const value = form.username.value.trim();
            if (tab === 'pw' && value.includes('@')) fields.email = value;
            else {
              fields.name = value;
              if (tab === 'pw') fields.email = '';
            }
          }
        }
        openLogin(reason, b.dataset.tab, add && b.dataset.tab !== 'reset' ? { add: true } : { fields });
      });
      const suggest = form.querySelector('#suggestName');
      if (suggest) suggest.onclick = () => {
        const random = crypto.getRandomValues(new Uint32Array(1))[0].toString(36);
        form.username.value = 'Flow' + random;
        form.username.removeAttribute('aria-invalid');
        form.username.focus();
        form.username.select();
      };
      if (typeof ResizeObserver !== 'undefined') {
        form.keyboardObserver = new ResizeObserver(() => {
          const field = document.activeElement;
          if (!form.contains(field) || field.tagName !== 'INPUT') return;
          const r = field.getBoundingClientRect(), bounds = card.getBoundingClientRect();
          if (r.top < bounds.top || r.bottom > bounds.bottom) field.scrollIntoView({ block: 'nearest' });
        });
        form.keyboardObserver.observe(card);
      }
      const sendBtn = card.querySelector('[data-send]');
      const invalidEmail = () => form.email && !form.email.validity.valid;
      const emailError = () => fieldError(form, err, { field: 'email', message: zhEn('请填写有效的邮箱地址', 'Enter a valid email address.') });
      let stopCountdown;
      if (sendBtn) {
        form.code.addEventListener('paste', e => {
          if (!e.clipboardData) return;
          const digits = e.clipboardData.getData('text/plain').normalize('NFKC').replace(/[\s-]/g, '');
          if (!/^\d{6}$/.test(digits)) {
            if (digits.length < 6) return;
            e.preventDefault(); // maxlength must not turn a longer number into a valid code
            form.code.value = '';
            return fieldError(form, err, { field: 'code', message: zhEn('请输入邮件里的 6 位验证码') });
          }
          e.preventDefault();
          form.code.value = digits;
          form.code.removeAttribute('aria-invalid');
          form.code.dispatchEvent(new Event('input', { bubbles: true }));
        });
        // Autofill can repeat the current address, including one carried over from another tab.
        let lastEmail = form.email.value.trim();
        const emailChanged = () => {
          const email = form.email.value.trim();
          if (email === lastEmail) return;
          lastEmail = email;
          form.code.value = '';
          if (stopCountdown) { stopCountdown(); stopCountdown = null; }
          form.email.removeAttribute('aria-invalid');
        };
        form.email.addEventListener('input', emailChanged);
        form.email.addEventListener('change', emailChanged);
      }
      if (sendBtn) sendBtn.onclick = async () => {
        if (invalidEmail()) return emailError();
        const email = form.email.value.trim();
        const active = () => form.isConnected && form.email.value.trim() === email;
        // Disabling Send normally moves focus to the body. If the user has
        // started typing elsewhere, never move their next keystroke.
        const canFocus = () => document.activeElement === document.body || document.activeElement === sendBtn;
        err.textContent = ''; sendBtn.disabled = true;
        try {
          // from a class invite link (82-class.js joinRoute): the class's own code allowance, not this network's (auth_service)
          const r = await api('/api/auth/code', { email, purpose: { reg: 'register', code: 'login', reset: 'reset' }[tab], ...(tab === 'reg' && S.invite ? { class: S.invite } : {}), ...(tab === 'reg' && invite ? { invite: form.invite.value.trim() } : {}) });
          if (!active()) { sendBtn.disabled = false; return; }
          toast(r.message || '验证码已发送，请查看邮箱');
          stopCountdown = countdown(sendBtn);
          if (canFocus()) form.code.focus();
        } catch (x) {
          if (active()) fieldError(form, err, { message: x.message, field: canFocus() ? x.field || 'email' : null });
          sendBtn.disabled = false;
        }
      };
      const login = async quick => {
        if (quick && (S.user || !form.hidden || !form.isConnected)) return;
        const v = n => (form.elements[n] ? form.elements[n].value : '');
        if (tab === 'pw' && !quick) {
          if (!v('username').trim()) return fieldError(form, err, { field: 'username', message: zhEn('请输入用户名或邮箱') });
          if (!v('password')) return fieldError(form, err, { field: 'password', message: zhEn('请输入密码') });
        }
        // If nothing was sent, the same guest may still hand off their work
        // after reconnecting. A lost response after POST remains ambiguous.
        if (navigator.onLine === false) {
          err.textContent = zhEn('目前离线，尚未提交。请在联网后重试。', 'You’re offline. Nothing was sent. Try again when connected.');
          return;
        }
        err.textContent = '';
        // the checks the server would make, said at once and without a round trip
        if (tab === 'reg' && invite && !v('invite').trim()) return fieldError(form, err, { message: '内测版要凭邀请码注册，请填写收到的邀请码', field: 'invite' });
        if (tab === 'reg' && !USERNAME_OK.test(v('username').trim())) return fieldError(form, err, { message: '用户名需 2–40 个字符，不能有空格和 @', field: 'username' });
        if (invalidEmail()) return emailError();
        if ((tab === 'reg' || tab === 'reset') && v('password').length < 10) return fieldError(form, err, { message: '密码至少 10 位', field: 'password' });
        if ((tab === 'code' || tab === 'reset' || (tab === 'reg' && mail)) && !/^\d{6}$/.test(v('code').trim())) return fieldError(form, err, { message: '请输入邮件里的 6 位验证码', field: 'code' });
        const ag = teacher ? {} : readAge(form), agp = tab === 'reg' && !teacher ? ageProblem(ag, true, false) : '';
        if (agp) return fieldError(form, err, { message: agp, field: ag.age ? 'guardian' : 'age' });
        if (tab === 'reg' && !form.consent.checked) return fieldError(form, err, { message: '请先勾选同意：数据存放在香港，以及《用户协议》和《隐私和数据》', field: 'consent' });
        const btn = form.querySelector('[type=submit]');
        if (btn.disabled) return;
        btn.disabled = true;
        const lock = card.querySelectorAll('.quick-login button, [data-tab]');
        lock.forEach(el => { el.disabled = true; });
        if (quick) {
          const choice = card.querySelector('[data-quick-id="' + quick.id + '"]');
          if (choice) choice.setAttribute('aria-busy', 'true');
          err.textContent = zhEn('正在登录…', 'Signing in…');
        }
        const previous = pendingGuestLogin;
        let reservation, give, progress, accepted = false;
        const controller = form.loginController = new AbortController();
        const authPost = (path, data) => api(path, data, controller.signal);
        try {
          await OUTBOX.beforeAccountChange();
          if (!form.isConnected) return;
          if (quick && S.user) throw new Error(zhEn('账号已切换，请重新打开登录。', 'Account changed. Reopen sign-in.'));
          // A lost POST response can mean the session already changed. Reserve
          // this document's guest progress before POST and only release it on an
          // explicit refusal. A known ID may retry, an unknown ID cannot transfer.
          if (!add && !reset && !S.user) {
            give = takeGuestDrafts();
            progress = guestProgress.answers || guestProgress.profile ? guestProgress : null;
            if (previous || give || progress) {
              reservation = { id: previous ? previous.id : quick ? quick.id : null };
              pendingGuestLogin = reservation;
            }
          }
          let r;
          if (quick) {
            const reply = await authPost('/api/account/switch', { id: quick.id });
            if (!reply || reply.ok !== true) throw new Error(zhEn('登录未确认，请重新登录。', 'Sign-in not confirmed. Try again.'));
            // The ID came from the selected row. afterLogin verifies it against
            // fresh session data before applying home or transferring any work.
            r = { user_id: quick.id, username: quick.username };
          } else if (tab === 'pw') r = await authPost('/api/login', { username: v('username').trim(), password: v('password'), ...more });
          else if (tab === 'code') r = await authPost('/api/login', { method: 'code', email: v('email').trim(), code: v('code').trim(), ...more });
          else if (reset) r = await authPost('/api/auth/reset', { email: v('email').trim(), code: v('code').trim(), password: v('password') });
          else r = await authPost('/api/register', teacher ? { email: v('email').trim(), code: v('code').trim(), username: v('username').trim(), password: v('password'), teacher, storage: true, terms: true, ...more }
            : { email: v('email').trim(), code: v('code').trim(), username: v('username').trim(), password: v('password'), age: ag.age, guardian: ag.guardian, storage: true, terms: true, ...(invite ? { invite: v('invite').trim() } : {}), ...more });
          if (!form.isConnected || controller.signal.aborted) return;
          accepted = true;
          if (reservation && !previous && !quick) reservation.id = r.user_id;
          if (add) { snapClear(); S.user = null; S.csrf = ''; S.home = null; accountChanged(); }  // the last account's copies go (81-switch.js)
          const transfer = reservation && reservation.id === r.user_id && { give, progress };
          const syncWarning = await afterLogin(add, reset, transfer, r.user_id, form);
          if (!form.isConnected) return;
          if (quick) accountChanged();
          closeSheet();
          if (add) { switchedBar((S.user && S.user.username) || r.username || ''); if (location.hash && location.hash !== '#/') location.hash = '#/'; else route(true); return; }
          const name = (S.user && S.user.username) || r.username || '';
          if (syncWarning) toast(syncWarning);
          else toast(reset ? '密码已重设，已经登录' : teacher ? `老师账号注册好了，欢迎你${name ? '，' + name : ''}` : tab === 'reg' ? `注册成功，欢迎你${name ? '，' + name : ''}` : `欢迎回来${name ? '，' + name : ''}`);
          route(true);
        } catch (x) {
          if (!accepted && reservation && pendingGuestLogin === reservation &&
              x.status >= 400 && x.status < 500 && x.status !== 408) pendingGuestLogin = previous;
          if (!form.isConnected) return;
          warnIfUnverified();
          lock.forEach(el => { el.disabled = false; el.removeAttribute('aria-busy'); });
          btn.disabled = false;
          if (quick) {
            // A stale list must never retry by itself or submit any password.
            form.clearQuickLogin();
            err.textContent = x.code === 'switch_gone' ? zhEn('本机登录已过期，请重新登录。', 'Saved sign-in expired. Sign in again.') : x.message;
            // Disabling the tapped account can already have sent focus to body.
            if (document.activeElement === document.body || document.activeElement === sheetCard) {
              if (!TOUCH) form.elements.username.focus();
              else { err.tabIndex = -1; err.focus(); }
            }
          } else fieldError(form, err, x);
        }
      };
      form.onsubmit = e => { e.preventDefault(); if (!form.hidden) login(null); };
      offerQuickLogin(form, err, login);
    });
  }
  function authFields(tab, mail, teacher, invite) {
    const email = '<label class="field">邮箱<input name="email" type="email" autocomplete="email" inputmode="email" autocapitalize="off" spellcheck="false" required></label>';
    const code = `<div class="code-row"><label class="field">验证码<input name="code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="\\d{6}" required></label>
      <button class="btn small" type="button" data-send>发送验证码</button></div><span class="hint">验证码 10 分钟内有效。收不到就看看垃圾邮件，60 秒后可以重发。</span>`;
    if (tab === 'pw') return `<label class="field">用户名或邮箱<input id="username" name="username" type="text" autocomplete="username" autocorrect="off" autocapitalize="off" spellcheck="false" required></label>
      ${pwField('密码', 'password', 'current-password')}
      <div class="auth-links">${mail ? '<button class="link small" type="button" data-tab="code">用邮箱验证码登录</button><button class="link small" type="button" data-tab="reset">忘记密码？</button>' : '<span class="tiny muted">忘记密码：请联系老师或管理员重设。</span>'}</div>
      <button class="btn primary block" type="submit">登录</button>`;
    if (tab === 'code') return email + code + '<div class="auth-links"><button class="link small" type="button" data-tab="pw">用密码登录</button></div><button class="btn primary block" type="submit">登录</button>';
    if (tab === 'reset') return email + code + pwField('新密码', 'password', 'new-password', '至少 10 位，最好是一句只有你知道的话') + '<button class="btn primary block" type="submit">设置新密码并登录</button>';
    const inv = invite ? `<label class="field">邀请码<input name="invite" type="text" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" required value="${esc(S.betaInvite || '')}">`
      + '<span class="hint">内测版要凭邀请码注册。字母不分大小写，横线可以不写。</span></label>' : '';
    return inv + (mail ? email + code : '') + `<div class="field"><span class="join-title"><label for="username">用户名</label>${teacher ? '' : '<button class="link small" type="button" id="suggestName">' + zhEn('帮我取名', 'Suggest a name') + '</button>'}</span>
        <input id="username" name="username" type="text" autocomplete="username" autocorrect="off" autocapitalize="off" spellcheck="false" maxlength="40" aria-describedby="usernameHint" required>
        <span class="hint" id="usernameHint">2–40 个字符，可以用中文，不能有空格和 @。登录时用户名和邮箱都可以用。</span></div>
      ${pwField('密码', 'password', 'new-password', '至少 10 位，最好是一句只有你知道的话')}
      ${mail ? '' : '<span class="hint">注册后可以在「我的」里绑定邮箱，忘记密码时用它找回。</span>'}
      ${teacher ? '' : ageFields('', false)}
      ${consentField()}
      <button class="btn primary block" type="submit">${teacher ? '注册老师账号并登录' : '注册并登录'}</button>`;
  }
  // Email and admin-issued reset links use /#reset=<token>: set the new password here, then sign in with it.
  function resetByLink(token) {
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">设置新密码</h2><p class="small">邮件中的重设链接有效期为 30 分钟，管理员生成的链接有效期为 24 小时。请使用最新链接。重设后，其他设备会退出登录，请用新密码登录。</p>
      <form id="rlForm" class="stack" novalidate>${pwField('新密码', 'password', 'new-password', '至少 10 位')}<button class="btn primary block" type="submit">保存新密码</button></form>
      <p class="err" id="rlErr" role="alert"></p><button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      bindEyes(card);
      const form = card.querySelector('#rlForm'), err = card.querySelector('#rlErr');
      form.onsubmit = async e => {
        e.preventDefault(); err.textContent = '';
        if (form.password.value.length < 10) return fieldError(form, err, { message: '密码至少 10 位', field: 'password' });
        const b = form.querySelector('[type=submit]'); b.disabled = true;
        try { await api('/api/recovery/reset', { token, password: form.password.value }); toast('密码已重设'); openLogin('密码已重设，请用新密码登录。', 'pw'); }
        catch (x) { fieldError(form, err, x); b.disabled = false; }
      };
    });
  }
  function countdown(btn) {
    const until = Date.now() + 60000;
    const stop = () => { clearInterval(timer); btn.disabled = false; btn.textContent = '重新发送'; };
    const update = () => {
      const n = Math.ceil((until - Date.now()) / 1000);
      if (n <= 0 || !btn.isConnected) stop();
      else btn.textContent = `${n} 秒后可重发`;
    };
    const timer = setInterval(update, 1000);
    update();
    return stop;
  }
  async function afterLogin(added, reset, transfer, userId, form) {
    // A different tab might have replaced the new cookie. Check the fresh
    // response before applying home, uploading any guest work or showing success.
    const { signal } = form.loginController;
    const { j: home } = await request('/api/next/home', undefined, true, signal);
    if (!form.isConnected || signal.aborted) return;
    const user = home && home.session && home.session.user;
    if (!user || !user.csrf || (!reset &&
        (!Number.isSafeInteger(userId) || userId <= 0 || user.id !== userId)))
      throw new Error(zhEn('无法确认登录账号，请重新登录。', 'Can’t verify the account. Sign in again.'));
    applyHome(home);
    if (transfer && transfer.give) transfer.give(userId);
    OUTBOX.flush();
    if (added || reset || !transfer || !transfer.progress) return;
    const { profile, answers } = transfer.progress;
    let warning;
    if (!S.home.profile && profile && profile.level) {
      try { await api('/api/next/profile', profile); await refreshHome(); }
      catch (e) { warning = zhEn('学习目标未同步，请在「我的」中确认。', 'Check your learning goals in Me. They didn’t sync.'); }
    }
    if (answers && S.user && S.user.id === userId) {
      try { await api('/api/next/vocab/test', { answers }); }
      catch (e) { return zhEn('词测结果未能保存，请重新测试。', 'Result not saved. Take the vocabulary test again.'); }
    }
    return warning;
  }

  /* ---------- 显示: 标准 / 大字舒展 / 紧凑 (舒适度 S1), set on <html data-look> before anything is drawn ---------- */
  // Chosen in 我的 → 使用习惯 (81-habits.js) or 读和听's 「Aa」 (B3), kept on this device in flow-next-text.look and with
  // the account (prefs.look, 07-prefs.js). Until one is chosen it comes from the 字号和行距 of before: 大, 特大 or 宽松 →
  // 大字舒展, else 标准 (also when only those old keys come from the account).
  const TEXT = Object.assign({ size: 'm', lh: 'n' }, load('flow-next-text') || {});
  const LOOKS = [['std', '标准'], ['big', '大字舒展'], ['tight', '紧凑']];
  const isLook = v => LOOKS.some(x => x[0] === v);
  function lookNow() { return isLook(TEXT.look) ? TEXT.look : (TEXT.size === 'l' || TEXT.size === 'xl' || TEXT.lh === 'w' ? 'big' : 'std'); }
  function applyText() { document.documentElement.dataset.look = lookNow(); }
  // setLook(v): kept here and with the account, applied at once; whatever shows the choice hears 'flow-look' on document
  function setLook(v) {
    if (!isLook(v)) return;
    TEXT.look = v; save('flow-next-text', TEXT); applyText(); prefSave('look', v);
    try { document.dispatchEvent(new CustomEvent('flow-look', { detail: { look: v } })); } catch (e) { /* a very old browser: nothing listens there */ }
  }
  applyText();
  // Older iPhone Safari shows a :active style only on a page that listens for touches (按下去有反应, 20-motion-graph.css).
  document.addEventListener('touchstart', function () {}, { passive: true });

  /* ---------- the tab bar's place ---------- */
  // On phones (under 600 wide, or wider than 7:4: a phone sideways) the tabs are fixed to the bottom, outside the
  // sticky top bar: iOS Safari moves a fixed element along with a sticky ancestor, and inside the bar the tabs slid up
  // the screen on a long page. From 960 (computers, tablets sideways) the bar is a column down the left and the tabs
  // are a list in it, under the logo (00-base.css, 99-wide.css; the user's pick 2026-12-01).
  // From 600 to 959 wide and not wider than 7:4 (an iPad upright, an opened fold, a narrow window; the user 2026-12-09, B8's
  // shell) they are in the top bar too, a row in the middle (99-zz-shell.css; the same query there). A phone, upright or
  // sideways, keeps them at the bottom. The shape and not the height: in the apps the keyboard makes the page shorter, and
  // an opened fold would jump to the phone's layout while typing.
  const WIDE = matchMedia('(min-width:960px)');
  const TOP_TABS = matchMedia('(min-width:600px) and (max-width:959px) and (max-aspect-ratio:7/4)');
  function placeTabs() {
    const t = document.querySelector('.tabs'), bar = document.getElementById('bar'), top = WIDE.matches || TOP_TABS.matches;
    if (!t || !bar) return;
    if (top && t.parentElement !== bar) bar.insertBefore(t, bar.querySelector('.bar-tools'));  // before 查词, as on the screen (Tab)
    else if (!top && t.parentElement === bar) bar.after(t);
  }
  placeTabs();
  [WIDE, TOP_TABS].forEach(q => { if (q.addEventListener) q.addEventListener('change', placeTabs); else if (q.addListener) q.addListener(placeTabs); });

  // A tablet sideways (960 up, a touch screen): the column of icons folds away with ⌘\ or its 「收起」, and comes back with
  // ⌘\ or the button left at the bottom corner. Kept on this device (B8's tablet shell; 99-zz-shell.css).
  const RAIL = matchMedia('(min-width:960px) and (pointer:coarse)');
  function railOff(off, byKey) {
    document.body.classList.toggle('rail-off', off); save('flow-rail-off', off ? 1 : null);
    const f = document.getElementById(off ? 'railShow' : 'railFold');
    if (!byKey && f) f.focus({ preventScroll: true });
  }
  if (load('flow-rail-off')) document.body.classList.add('rail-off');
  (function railButtons() {
    const fold = document.getElementById('railFold'), show = document.getElementById('railShow');
    if (fold) fold.onclick = () => railOff(true);
    if (show) show.onclick = () => railOff(false);
  })();
  // ⌘K / Ctrl+K: 查词, its box ready to type in (51-lookup.js asks findKey); ⌘\: the column above; Esc with no panel open:
  // 返回, where the top bar has it (the home-screen app and Flow's apps). Esc waits for the page's own keys to have their
  // say first (a tour, the first-visit pages, a panel closing): they mark the key as used.
  let FIND_AT = 0;
  const findKey = () => { const k = Date.now() - FIND_AT < 3000; FIND_AT = 0; return k; };
  document.addEventListener('keydown', e => {
    const mod = (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey;
    if (mod && (e.key === 'k' || e.key === 'K')) {
      if (!sheetEl.hidden && sheetLocked() || isTyping(e) && !e.target.closest('input[type=search]')) return;  // a writing box keeps its text
      e.preventDefault();
      const box = /^#\/lookup(\/|$)/.test(location.hash) && view.querySelector('.lk-in');
      if (box) { box.focus(); box.select(); return; }
      FIND_AT = Date.now(); location.hash = '#/lookup';
    } else if (mod && e.key === '\\' && RAIL.matches) {
      e.preventDefault(); railOff(!document.body.classList.contains('rail-off'), true);
    } else if (e.key === 'Escape' && !e.repeat && !e.metaKey && !e.ctrlKey && !e.altKey && !isTyping(e)) {
      setTimeout(() => {
        if (e.defaultPrevented || !sheetEl.hidden) return;
        const b = document.getElementById('backBtn'), folded = RAIL.matches && document.body.matches('.rail-off:not(.reviewing):not(.focus)');
        if (b && !b.hidden && (b.getClientRects().length || folded)) b.click();  // the folded column has 返回 in it
      }, 0);
    }
  });

  // A 老师账号's first tab is its classes (#/ is the teacher page, 82-class.js); everyone else's is 今日.
  function roleTabs() { const t = document.querySelector('[data-nav="today"] span'); if (t) t.textContent = S.user && S.user.teacher ? '班级' : '今日'; }

  /* ---------- router ---------- */
  function setNav(name) { document.querySelectorAll('[data-nav]').forEach(a => a.dataset.nav === name ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')); homeBack(name); pendingShow(); }
  // The skip link targets the current main region. Changing the hash would start a new route.
  const skipMain = document.querySelector('a.skip[href="#view"]');
  if (skipMain) skipMain.addEventListener('click', e => {
    e.preventDefault();
    view.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  });
  function parts() { return location.hash.replace(/^#\/?/, '').split('/'); }
  // Coming to a page already seen: 返回 (the page's own line, the browser's, the phone's), a tab tapped again (the
  // user, 2026-11-26: 从一个页面返回到另外一个页面的时候，整个页面就会稍微抖动一下……可以知道是刷新了，但是没必要抖动).
  // Such a page gets no skeleton in between and does not rise: the page left stays on screen until the one come to is
  // drawn, and the scroll moves in that same frame: to where the page was left when this is the way back to the page
  // before, else to the top. Meanwhile #view says data-busy="again": taps on the page left do nothing, and if the data
  // takes long it goes pale (after 0.4 s, 20-motion-graph.css); still no skeleton, so nothing jumps. A page opened for
  // the first time is drawn as before (skeleton, then the rise). The tests wait for both to be gone (ui_test.py settle).
  const SEEN = new Map();  // route → how far down it was when it was left
  let landing = null;      // from hashchange, for the route() it starts: { again, y }
  let routeTurn = 0;       // a route() still waiting for its data when the next page is asked for leaves the page alone
  try { history.scrollRestoration = 'manual'; } catch (e) { /* a browser without it puts the scroll back itself */ }
  // A page laid out in two columns from 1200 wide (今日, 我的, 单词; 99-wide.css) says so on body (wide-<page>); the next
  // page starts without it
  function clearWide() { [...document.body.classList].filter(c => c.indexOf('wide-') === 0).forEach(c => document.body.classList.remove(c)); }
  function stopPageMedia() {
    NAR.loading = null;  // Ignore a delayed timing response from the page being retired.
    LONG.stop(); TTS.stop(); NAR.stop(); CLIP.stop(); MIC.stop(); rcLeave(); MINI.undock(); MINI.hide();
  }
  // Keep the same owner check alive after study() has rendered, including a BFCache return.
  let checkOpenStudy = null;
  addEventListener('storage', e => {
    if (checkOpenStudy && (e.key === SNAP || e.key === SNAP_EPOCH || e.key === null)) checkOpenStudy();
  });
  addEventListener('pageshow', () => { if (checkOpenStudy) checkOpenStudy(); });

  async function route(keepScroll, quiet) {
    if (DATA.opening) return;  // boot draws the latest hash after checking the session
    if (/^#reset=/.test(location.hash)) {  // email or admin reset link
      const token = decodeURIComponent(location.hash.slice(7)); history.replaceState(null, '', location.pathname + location.search + '#/');
      setTimeout(() => resetByLink(token), 0);
    }
    checkOpenStudy = null;
    stopPageMedia(); if (parts()[0] !== 'walk') WALK.leave(); hideSelbar(); swipeOff(); document.body.classList.remove('reviewing', 'wreview', 'onboarding', 'focus', 'studying'); clearWide(); bar.classList.remove('hide'); document.onselectionchange = null; document.onkeydown = null;
    const [name, a, b] = parts();
    if (name === 'about') { location.replace('/about'); return; }  // 认识语流 is its own page (the guide links here)
    const last = S.lastRoute.split('/');
    const sameMaterial = name === 'm' && last[0] === 'm' && last[1] === a && !!view.querySelector('#pane');
    if (!sameMaterial) document.body.classList.remove('side-aside');  // 听 / 读's column on the right (20-study.js studySide)
    S.prevRoute = S.lastRoute; S.lastRoute = parts().join('/');  // 问题反馈 says which page it came from
    const land = landing; landing = null;
    const again = !!land && land.again && !sameMaterial && !quiet;
    if (!quiet) { routeTurn++; view.removeAttribute('data-busy'); }
    const turn = routeTurn, hash = location.hash;
    const activeRoute = () => turn === routeTurn && hash === location.hash;
    if (again) { view.classList.remove('enter'); view.setAttribute('data-busy', 'again'); }  // 'enter' off: else what is drawn into it would rise
    else if (!sameMaterial && !quiet) view.innerHTML = skeleton();
    let fresh = S.homeFresh; S.homeFresh = false;  // home data fetched just before this page: today() need not ask again
    try {
      if (!S.home) { await refreshHome(); fresh = true; }
      if (!activeRoute()) return;
      // 认识语流's 「注册账号」 (/#/join): the first page with the sign-up sheet open over it; signed in, just the first page.
      // /#/join/<码>: the 内测版's invite link (console 内测邀请码): the same, with the code filled in (beta_invites).
      if (name === 'join') { if (a) S.betaInvite = decodeURIComponent(a).slice(0, 12); location.replace('#/'); if (!S.user) setTimeout(() => openLogin('', 'reg'), 0); return; }
      // 数据存放在香港 not agreed (an older account, or paused): that page first, every page but the guide (81-privacy.js)
      if (S.user && (S.user.storage !== 'ok' || S.user.terms !== 'ok') && name !== 'guide') { setNav(''); await storageView(); }
      // 选方向和目标 is the first-time page: a guest lands on it (no goals yet), and when it signs in there (「已有账号？
      // 登录」, or 认识语流's 「免费开始学」 → the sign-in sheet over it) to an account that has its goals, 今日 follows instead
      // of the questions again (the owner, 2026-11-26: an older account was asked again after signing in from a link)
      else if (name === 'welcome' && a !== 'edit' && S.user && S.home && S.home.profile) { location.replace('#/'); return; }
      else if (name === 'welcome') { setNav(''); await welcome(a === 'edit'); }
      // 老师模式 (82-class.js): #/teacher/<token> is a 老师注册链接; a teacher account's home is its classes
      else if (name === 'teacher') { setNav(''); await teacherSignup(decodeURIComponent(a || '')); }
      else if (name === 'teach' || (name === '' && S.user && S.user.teacher)) { setNav('today'); await teachHome(); }
      // Only the personalised home needs the level questions first; everything else works for a new guest too.
      else if (!hasProfile() && !(phase1On() && (name === 'say' || name === 'phrases')) && !['lookup', 'walk', 'follow', 'me', 'vocab', 'sounds', 'library', 'graph', 'm', 'cards', 'import', 'report', 'review', 'placement', 'exam', 'series', 'mix', 'easy', 'words', 'speak', 'write', 'growth', 'radar', 'practice', 'ielts', 'guide', 'feedback', 'weekly-off', 'invite', 'class', 'updates', 'history'].includes(name)) { location.replace('#/welcome'); return; }
      else if (name === 'placement') { setNav('practice'); await placementView(); }
      else if (name === 'exam') { setNav('practice'); await (b ? examTypeView(a, decodeURIComponent(b)) : examView(a)); }
      else if (name === 'series') { setNav('today'); await seriesView(decodeURIComponent(a || '')); }
      else if (name === 'dictation') { setNav('practice'); await dictationView(a || '', b ? decodeURIComponent(b) : ''); }  // 听写三级 (52-dictation.js)
      else if (name === 'follow') { setNav('practice'); await followView(); }  // 跟读 (54-follow.js)
      else if (name === 'recite') { setNav('practice'); await reciteView(a || '', b || '', parts()[3] || ''); }  // 背稿 (53-recite.js)
      else if (name === 'easy') { setNav('practice'); await (a ? easyRead(decodeURIComponent(a)) : easyView()); }
      else if (name === 'words' && a === 'confuse') { setNav('cards'); await (b ? confuseRound(decodeURIComponent(b)) : confuseView()); }
      else if (name === 'speak') { setNav('practice'); await (a === 'ielts' ? (b ? ieltsPractice(decodeURIComponent(b)) : ieltsView()) : a ? speakScene(decodeURIComponent(a)) : speakView()); }
      else if (name === 'radar') { setNav('radar'); await (a === 'goals' ? radarGoals() : a === 'test' && (b === 'reading' || b === 'listening') ? assessComprehension(b) : a === 'test' && (b === 'speaking' || b === 'writing') ? assessJudged(b) : a === 'test' ? radarTests() : radarView()); }
      else if (name === 'growth') { setNav('me'); await growthView(a ? decodeURIComponent(a) : ''); }
      else if (name === 'two') { setNav('today'); await twoView(decodeURIComponent(a || '')); }  // 听两句、答一句 (26-two-lines.js)
      else if (name === 'mix') { setNav('practice'); await mixView(['pair', 'topic', 'exam', 'more', 'node', 'firm', 'recheck'].indexOf(a) >= 0 ? a : 'due', b ? decodeURIComponent(b) : ''); }
      else if ((name === 'm' && a) || name === 'walk') {
        const walk = name === 'walk';
        setNav(walk ? 'practice' : 'today');
        const owner = snapOwner();
        const activeStudy = (nextOwner = owner) => {
          // walk/new and endFollow() normalize the hash in place without a new route.
          const endedFollow = name === 'm' && b === 'listen' && hash === location.hash + '/follow';
          if (turn !== routeTurn || (!activeRoute() && !endedFollow && !(walk && parts()[0] === 'walk'))) return false;
          // A different tab can switch accounts without changing this page's user or hash.
          const snap = snapGet();
          if (nextOwner === owner && owner === snapOwner() && !snapInvalidated() && (!snap || !snap.owner || snap.owner === owner)) return true;
          checkOpenStudy = null;
          routeTurn++;  // neither an outstanding response nor its error handler may replace the notice
          view.removeAttribute('data-busy');
          stopPageMedia();
          if (walk) { WALK.invalidate(); walkWide(false); }
          // Manual shadow recording owns a separate stream. Cancel before the tab can be frozen.
          view.dispatchEvent(new Event('studyinvalidated'));
          NATIVE.reset();  // discard pending native state before it can restore the player
          hideSelbar(); swipeOff();
          document.onselectionchange = null; document.onkeydown = null;
          document.body.classList.remove('side-aside', 'focus');
          bar.classList.remove('hide');
          if (!sheetEl.hidden) closeSheet();
          document.querySelectorAll('.sheet-ghost').forEach(g => g.remove());
          view.innerHTML = `<div class="empty"><p role="alert">${zhEn('账号已切换，请刷新页面确认当前账号。', 'Account changed. Reload to confirm the current account.')}</p>
            <button class="btn" id="reloadStudy">${zhEn('刷新页面', 'Reload page')}</button></div>`;
          announce(view.querySelector('[role=alert]').textContent);
          view.querySelector('#reloadStudy').onclick = () => location.reload();
          return false;
        };
        if (!activeStudy()) return;
        checkOpenStudy = activeStudy;
        if (walk) await walkView(a || '');
        else await study(decodeURIComponent(a), b || 'listen', sameMaterial, activeStudy);
      }
      else if (name === 'graph') { setNav('practice'); await (a ? nodeView(decodeURIComponent(a)) : graphView()); }
      // 查词 (51-lookup.js): #/lookup/<词> (a phone's 分享 brings a passage here too; the page picks the words out of it)
      else if (name === 'lookup') { setNav('cards'); let w = ''; try { w = parts().slice(1).map(x => decodeURIComponent(x)).join('/'); } catch (e) { w = ''; } await lookupView(w); }
      // 这句话用英语怎么说 (55-say.js; the 内测版 only): the line for a meaning; the learner's own lines and today's questions on them
      else if (name === 'say' && phase1On()) { setNav('cards'); await sayView(decodeURIComponent(a || ''), b || ''); }
      else if (name === 'phrases' && phase1On()) { setNav('cards'); await (a === 'go' ? phrasesRound() : phrasesView()); }
      else if (name === 'cards' && a === 'mistake') { setNav('practice'); await mistakeView(); }  // 错题本: 练习 → 复习
      // #/cards/find/<词>: the words list with that word searched (the iPhone's system search opens a word this way, 语流 C1)
      // (a 「/」 left unencoded, as in borrow / lend, is still part of the word)
      else if (name === 'cards' && a === 'find') { setNav('cards'); await vocabView(parts().slice(2).map(x => decodeURIComponent(x)).join('/').slice(0, 80), 1, ''); const sf = document.getElementById('sf'); if (sf) sf.scrollIntoView({ block: 'start' }); }
      else if (name === 'cards') { setNav('cards'); await vocabView('', 1, a || ''); }
      else if (name === 'import') { setNav('practice'); await importView(); }
      else if (name === 'sounds') { setNav('practice'); await soundsView(a ? decodeURIComponent(a) : ''); }
      // #/write/ielts[/<题目>], and ielts1 / ielts2 (a record's 再练一次): 雅思写作练习 (49-write-ielts.js); with 雅思备考 off they are 写作批改's
      else if (name === 'write' && /^ielts[12]?$/.test(a || '') && ieltsOn()) { setNav('practice'); await (a === 'ielts' && b && !/^[12]$/.test(b) ? ieltsWriteView(decodeURIComponent(b)) : ieltsWriteList(+(b || a.slice(5)))); }  // 雅思写作练习: a question, or a list (#/write/ielts/1 from the week's plan)
      else if (name === 'write') { setNav('practice'); await writeView(a ? decodeURIComponent(a) : ''); }  // 写作批改 (49-write.js)
      else if (name === 'report') { setNav('me'); await reportView(); }
      else if (name === 'today') { setNav('today'); todayEditView(); }  // 调整顺序 (#/today/edit, 13-today-views.js)
      else if (name === 'weekly-off') { setNav('me'); await weeklyOffView(decodeURIComponent(a || '')); }  // the link in the Sunday mail
      else if (name === 'vocab') { setNav('cards'); await (a === 'plan' ? planView() : a === 'test' ? vocabTest() : vocabView()); }
      else if (name === 'review') { setNav(a === 'other' ? 'practice' : 'cards'); await reviewView(a === 'more', a === 'other' ? 'other' : 'words'); }
      else if (name === 'library') { setNav('practice'); await libraryView(); }
      else if (name === 'practice') { setNav('practice'); document.body.classList.add('wide-practice'); await practiceView(fresh); }  // wide-practice: a tablet's columns (99-zz-tablet-b5.css)
      else if (name === 'ielts' && ieltsOn()) { setNav('practice'); await ieltsHome(); }  // 雅思备考 (47-ielts-home.js; the 内测版 only)
      else if (name === 'guide') { setNav('practice'); await guideView(a ? decodeURIComponent(a) : ''); }
      else if (name === 'me') { setNav('me'); if (a === 'habits') habitsView(); else await meView(a, fresh); }  // #/me/account, #/me/help: that fold open; 使用习惯 (81-habits.js)
      else if (name === 'invite') { setNav('me'); await joinRoute(decodeURIComponent(a || '')); }
      else if (name === 'class' && a) { setNav(S.user && S.user.teacher ? 'today' : 'me'); await classView(decodeURIComponent(a)); }
      else if (name === 'feedback') { setNav('me'); await feedbackView(); }
      else if (name === 'updates') { setNav('me'); await updatesView(); }  // 更新记录 (83-updates.js)
      else if (name === 'history') { setNav('me'); await (a ? historyRecord(decodeURIComponent(a)) : historyView()); }  // 练习记录 (86-history.js)
      else { setNav('today'); await today(fresh); }
      if (!activeRoute()) return;
      if (again) window.scrollTo(0, land.y);
      else if (!sameMaterial && name !== 'welcome' && !quiet) enter(view);
      if (!sameMaterial && !quiet) { const h = view.querySelector('h1'); announce(h ? h.textContent : document.title); }
      oneFlowMount();  // 今天这一件: the bar on top of a step's page, 「下一步」 at its foot (16-today-one-flow.js)
      homeBackLink();  // 主屏 App: the page's own 「← 上一级」 line gives way to the top bar's 返回 (04-home-app.js)
      if (!quiet) tourMaybe();  // 新手引导: 今日 (or 我的班级) the first time a new account opens it (08-tour.js)
    } catch (e) {
      if (!activeRoute()) return;
      if (checkOpenStudy && !checkOpenStudy()) return;
      checkOpenStudy = null;
      if (again) window.scrollTo(0, 0);
      const kept = e.network ? OFF.list() : [];  // offline: what can still be studied
      view.innerHTML = `<div class="empty"><div class="big">⚠︎</div><p>${esc(e.message)}</p><button class="btn" id="retry">重试</button>
        ${kept.length ? `<p class="small">没网时，这些已存到本机的材料还能学：</p><div class="mlist">${kept.map(k => mrow(k, null, '', '')).join('')}</div>` : ''}
        <p class="small"><a class="link" href="#/feedback">反馈这个问题</a></p></div>`;
      // A failed material fetch can recover while the version endpoint is still unreachable.
      const direct = name === 'm' && e.network;
      document.getElementById('retry').onclick = async ev => {
        const button = ev.currentTarget;
        button.disabled = true;
        if (!direct && await retryOrUpdate()) return;
        if (activeRoute() && button.isConnected) route();
      };
      if (!direct) errorPageUpdate();
    } finally { if (again && activeRoute()) view.removeAttribute('data-busy'); if (activeRoute() && !keepScroll && !sameMaterial && !quiet && !(view.contains(document.activeElement) && isTyping({ target: document.activeElement }))) view.focus({ preventScroll: true }); }  // a box the page put the cursor in keeps it (查词 by ⌘K)
  }
  // How the page changed (the Navigation API where there is one; else a longer history means a link, and a back or a
  // redirect cannot be told apart, so neither closes a sheet)
  const NAV = { type: '', len: history.length };
  if (window.navigation && navigation.addEventListener) navigation.addEventListener('navigate', e => { NAV.type = e.navigationType || ''; });
  window.addEventListener('hashchange', () => {
    const [name, a] = parts(), last = S.lastRoute.split('/'), to = parts().join('/');
    const inMaterial = name === 'm' && last[0] === 'm' && last[1] === a;
    // The way back to the page before: the browser says so (traverse), or the page come to is the one before the page
    // being left (04-home-app.js's HIST: its own listener runs after this one, so here it still ends with that page).
    const back = NAV.type === 'traverse' || (HIST.length > 1 && HIST[HIST.length - 2] === (location.hash || '#/'));
    SEEN.set(S.lastRoute, window.scrollY);
    const again = !inMaterial && SEEN.has(to);
    landing = { again, y: back && again ? SEEN.get(to) : 0 };
    if (!inMaterial && !again) window.scrollTo(0, 0);
    // another page the learner went to (a link, 返回, the browser's or the phone's back): a sheet of the page left closes
    // with it (one waiting for an answer stays). The app's own redirects (location.replace: #/join → #/ → #/welcome) keep
    // the sheet a route opened on the way (#/join's 注册). A tip the page left showed is put away, one said on the way
    // here (「已保存」) stays.
    const redirect = NAV.type ? NAV.type === 'replace' : history.length === NAV.len; NAV.type = ''; NAV.len = history.length;
    if (!redirect && !sheetEl.hidden && !sheetLocked()) closeSheet();
    if (Date.now() - (toast.at || 0) > 400) toastEl.classList.remove('show');
    route();
  });
  // Focus mode: while reading, the top bar slides away on scroll down and comes back on scroll up.
  let lastY = 0;
  window.addEventListener('scroll', () => {
    const y = window.scrollY, reading = /^#\/m\//.test(location.hash);
    // a move of 2 px or less changes nothing (a finger resting on the glass, a rubber-band settling): before, it showed
    // the bar again, and the next scroll hid it, so it flickered (handoff 5.16)
    if (!reading || y <= 140 || y < lastY - 2) bar.classList.remove('hide');
    else if (y > lastY + 2) bar.classList.add('hide');
    lastY = y;
  }, { passive: true });

