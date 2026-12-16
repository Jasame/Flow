  /* ---------- 口语情景 on a tablet (语流 B9, 2026-12-09: batch 4 of the tablet pages in B8's design). The whole screen
     (body.focus: no icon column, no tabs), the talk on the left; sideways a right column holds the round's tasks, the
     hint for the next line and 用得上的说法 (opened); the record key is large under the talk and the box to type in is
     behind 「打字」; with a keyboard the space bar is the record key. 46-speak.js draws the page and calls this once,
     and nothing it looks up by id leaves the page. The styles are in 99-zz-tablet-b4.css; on a phone the two things
     this adds are hidden and nothing is moved. ---------- */
  function speakTablet(root, hist) {
    if (location.hash.indexOf('#/speak/') !== 0) return;  // drawn late over a page gone to (a slow answer): that page keeps its tabs
    const chat = root.querySelector('#chat'), page = chat.parentNode, goals = page.querySelector('.scene-goals'), useful = page.querySelector('details.useful');
    const box = root.querySelector('#dlgIn'), hint = root.querySelector('#dlgHint'), row = box.querySelector('.chat-in'), mic = root.querySelector('#dlgMic'), text = root.querySelector('#dlgText');
    const side = document.createElement('div'); side.className = 'sp-side';
    page.classList.add('sp-page', 'sp-ready'); page.insertBefore(side, chat);  // sp-ready: until 开始对话 (99-zz-tablet-b4.css)
    row.insertAdjacentHTML('beforeend', '<button class="link sp-type sp-only" type="button" aria-pressed="false">打字</button>');
    box.insertAdjacentHTML('beforeend', '<span class="sp-keys sp-only" aria-hidden="true">按空格开始说，再按一下说完</span>');
    const type = row.querySelector('.sp-type');
    // Under 开始对话, where the page is empty before the talk: the earlier rounds of this scene opened (之前练过,
    // 86-history.js, which 46-speak.js asks for), or for a first round three lines on how a round goes, each of them
    // what this page does. Both go with the talk's first line (#histFold is taken out; .sp-ready comes off).
    const past = root.querySelector('#histFold'), how = document.createElement('div'); how.className = 'sp-how sp-only'; how.hidden = true;
    how.innerHTML = `<b>${zhEn('怎么练', 'How a round goes')}</b>` + [
      zhEn('点一下录音键开始说，说完再点一下；不方便出声就点「打字」。', 'Tap the record key to speak and tap it again when you are done; tap 打字 to type instead.'),
      zhEn('说到 4 句左右就可以看反馈，一轮最多 8 句。', 'After about 4 lines you can see the feedback; a round has 8 at most.'),
      zhEn('结束后能看到你说得好的句子和可以学的表达。', 'At the end you see the lines you said well and expressions to learn.')].map((t, i) => `<span><i aria-hidden="true">${i + 1}</i>${t}</span>`).join('');
    if (past) past.parentNode.insertBefore(how, past.nextSibling);
    let pastOpened = false;
    Promise.resolve(hist).then(() => { if (past && past.querySelector('details')) fold(); else how.hidden = false; });
    // typing or speaking is the learner's way of doing these: the last choice holds for the next scene (this device only)
    const typing = on => { box.classList.toggle('typing', on); type.setAttribute('aria-pressed', on ? 'true' : 'false'); type.textContent = on ? '用说的' : '打字'; };
    try { if (localStorage.getItem('flow-sp-type') === '1') typing(true); } catch (x) { /* private mode */ }
    type.onclick = () => {
      const on = !box.classList.contains('typing');
      typing(on); try { localStorage.setItem('flow-sp-type', on ? '1' : '0'); } catch (x) { /* private mode */ }
      if (on && !text.disabled) text.focus({ preventScroll: true });
    };
    const key = e => {
      if (e.key !== ' ' || e.repeat || e.metaKey || e.ctrlKey || e.altKey || !sheetEl.hidden) return;  // not behind a word card
      const t = e.target;
      if (t && t.closest && t.closest('textarea,input,select,button,a,summary,[contenteditable]')) return;  // typing, or a key of its own
      if (box.hidden || mic.disabled) return;
      e.preventDefault(); mic.click();
      if (TOUCH && !document.documentElement.classList.contains('kbd')) { document.documentElement.classList.add('kbd'); try { localStorage.setItem('flow-kbd', '1'); } catch (x) { /* private mode */ } }
    };
    let on = false, wide = false, opened = false;
    const listen = (m, f) => { if (m.addEventListener) m.addEventListener('change', f); else if (m.addListener) m.addListener(f); };
    const unlisten = (m, f) => { if (m.removeEventListener) m.removeEventListener('change', f); else if (m.removeListener) m.removeListener(f); };
    function off() { unlisten(RAIL, set); unlisten(TOP_TABS, set); }
    function set() {
      if (!chat.isConnected) { off(); return; }  // another page, or this one drawn again (再练一次)
      const want = RAIL.matches || TOP_TABS.matches, w = RAIL.matches;
      if (want !== on) {
        on = want; document.body.classList.toggle('focus', on); document.body.classList.toggle('wide-speak', on);  // route() takes both off
        if (on) { try { if (TOUCH && localStorage.getItem('flow-kbd') === '1') document.documentElement.classList.add('kbd'); } catch (x) { /* private mode */ } }
        document.onkeydown = on ? key : null;
      }
      if (w !== wide) {
        wide = w;
        if (wide) { side.appendChild(goals); side.appendChild(hint); if (useful) side.appendChild(useful); }
        else { page.insertBefore(goals, side); if (useful) page.insertBefore(useful, side); box.insertBefore(hint, box.firstChild); const k = box.querySelector('.dlg-new'); if (k) box.insertBefore(k, box.firstChild); }
      }
      fold();
    }
    // 用得上的说法 is open where there is room for it: in the right column, and upright before the talk (the page is
    // empty under the key then). What was opened here is shut again when the room goes; one the learner opened stays.
    function fold() {
      const d = past && past.querySelector('details');
      if (d && on && !pastOpened) { d.open = true; pastOpened = true; }  // once: shut by the learner, it stays shut
      if (!useful) return;
      const want = wide || (on && page.classList.contains('sp-ready'));
      if (want && !useful.open && !opened) { useful.open = true; opened = true; } else if (!want && opened) { useful.open = false; opened = false; }
    }
    // the hint goes with the box it belongs to: not there before the talk, gone with the feedback (in the right column it would stay)
    if (window.MutationObserver) new MutationObserver(() => { hint.hidden = box.hidden; if (!box.hidden && page.classList.contains('sp-ready')) { page.classList.remove('sp-ready'); fold(); } }).observe(box, { attributes: true, attributeFilter: ['hidden'] });
    listen(RAIL, set); listen(TOP_TABS, set); set();
    // The bar under the talk is stuck to the foot of the screen (99-zz-tablet-b4.css), so a line the page scrolled to
    // with block:'nearest' counts as in sight while it lies under the bar (B8, 2026-12-15: from the 2nd to 4th line on,
    // the AI's new answer could not be seen). Whenever the talk grows, the bar changes height or the screen does (turned,
    // a keyboard), the last thing in the talk is brought clear of the bar as high as it is now (the record key, or the
    // box; upright the hint is in it too), or of the keyboard where that covers more. A line longer than the room keeps
    // its first words in sight.
    // The learner's own scrolling wins (B8 on an iPad, the same day: scrolled back while an answer was being written
    // out, the page went down to the end again with every sentence). While an answer grows, the page follows it only
    // if the learner is at its end. They have left the end when the page goes back (up) in the moment after a move of
    // theirs: a finger, a wheel, a key or the mouse outside the bar, so 向上翻页 and the scroll bar too. They are back
    // when such scrolling ends at the end. A new line in the talk is gone to as before.
    // - byHand is a time: scrolling counts as the learner's for a moment after their last move and for as long as it
    //   goes on (a flick carries on by itself), not for good. A turn of the screen long after (iOS throws the page to
    //   its top) or a keyboard coming up is not them reading back.
    // - Nothing but time ends that moment. The next sentence may be written in between the finger moving and the
    //   page hearing of the scroll (a slow machine; any iPad now and then): the scroll that comes after is still theirs.
    // - The page's own scrolling goes down, to the end, so it can come in that moment and not be taken for reading back.
    // - The screen turned or a keyboard come up (sized): the page goes to its place in one step, and looks again twice
    //   in the second after. An iPad still turning drops a smooth scroll begun then and sends nothing more, or moves
    //   the page itself up to 0.6 s later (B8), so the last answer stayed out of sight. A learner who has scrolled
    //   back by then is left where they are, as always.
    // - While the learner's hand is on the page (hold: a moment after each move of theirs, and while their scrolling goes
    //   on) the page does not go after a growing answer; it looks again once that is over. An iPad moves the page first
    //   and tells of the scroll a frame or two later, or not before the finger has lifted: the page going to the end in
    //   between stopped a light flick dead, and the learner was back at the end without having read anything (B8).
    // - Any scrolling back is the learner reading back, hand seen or not: a tap on an iPad's status bar (to the start, no
    //   touch on the page), a key with the cursor in the box, a scrollbar held a while first (A1). The two that are not
    //   theirs are known: the page's own step back to the first words of a long line (own), and the browser moving the
    //   page as the screen turns or a keyboard goes (jump; when the scroll came first, sized puts it right).
    // - A finger drawn slowly moves the page a pixel or less at a time: the steps are added up, not each one looked at
    //   by itself and found too small.
    // - Reading back holds until the learner is at the end again, by scrolling there or by a key of the bar that goes on
    //   with the talk (send, the record key, 「有新回答」; not the speaker, 看中文 or 打字). A new line does not end it: the answer come while they read an earlier line stays
    //   under the bar, and 「有新回答」 over the bar says so and goes there (news: something came or grew under the bar
    //   since they left). 46-speak.js asks chat.paused() before its own scrolling to a new line or to the box.
    // - A line sent is gone to: a key of the bar puts the learner at the end. Sending also folds the hint in the bar: the
    //   page is shorter, an iPad steps it back some 40 px, and that is not them reading back (B8): no scroll back with
    //   no hand seen counts for 0.6 s after a key of the bar, nor just after the page got shorter. Their own line is
    //   not gone to for being theirs: a spoken one is written in when it has been made out, a while after the key, and
    //   by then they may be reading an earlier line. A finger that moved on the key, or the space bar that is the record
    //   key, is no hand on the page: the key ends the moment.
    // - 「有新回答」 goes by the words of the AI's answers alone (tailN of them, tailLen in the last): not by height (a
    //   short sentence fits on the last line), not by the last line of the talk, which while waiting is the one that
    //   counts the seconds (a character longer at 10) or the learner's own, written in when it was made out (A1). A
    //   line taken away again (a turn that failed) is nothing new, and takes the key with it (A1). A window made narrow has no bar stuck and no
    //   reading back.
    let tail = null, tailLen = 0, tailN = 0, due = 0, atEnd = true, news = false, byHand = 0, lastY = 0, jump = 0, hold = 0, later = 0, own = 0, left = 0, shrunk = null, lastLine = null, lastTop = 0;
    const more = document.createElement('button'); more.type = 'button'; more.className = 'btn small dlg-new'; more.hidden = true;  // shown only while reading back, which a phone's page never is
    more.textContent = zhEn('有新回答', 'New reply') + ' ↓'; more.setAttribute('aria-label', zhEn('有新回答', 'New reply')); box.insertBefore(more, box.firstChild);
    const mark = () => { if (atEnd) { news = false; delete chat.dataset.back; } else chat.dataset.back = '1'; more.hidden = atEnd || !news; };
    const HAND = ['touchmove', 'wheel', 'keydown', 'mousedown'];
    const vv = window.visualViewport;
    // where the page is now, for the next scroll to be measured from: how far down, and where the learner's last line is seen
    const mine = () => { const a = chat.querySelectorAll('.msg.me'); return a[a.length - 1] || null; };
    const seen = () => { lastY = vv ? vv.pageTop : scrollY; lastLine = mine(); lastTop = lastLine ? lastLine.getBoundingClientRect().top + scrollY - lastY : 0; };
    const where = () => {
      const m = chat.lastElementChild;
      if (!m || box.hidden || getComputedStyle(box).position !== 'sticky') return null;
      const shift = vv ? scrollY - vv.pageTop : 0;  // client rects → what is in sight (04-home-app.js)
      const foot = Math.min(box.getBoundingClientRect().top + shift, vv ? vv.height : innerHeight) - 8, r = m.getBoundingClientRect();
      return { m, under: r.bottom + shift - foot, over: r.top + shift - 12 };
    };
    // 46-speak.js scrolls to a new line and to the box by itself: not while the learner reads back or their hand is on the page
    chat.paused = () => !!where() && (!atEnd || hold > Date.now());
    const gone = () => {
      if (chat.isConnected) return false;
      removeEventListener('scroll', scrolled); removeEventListener('resize', sized); HAND.forEach(n => removeEventListener(n, hand));
      if (vv) vv.removeEventListener('resize', sized);
      if (shrunk) shrunk.disconnect();
      return true;
    };
    const clear = () => {
      due = 0;
      if (gone()) return;
      const w = where();
      if (!w) { tail = chat.lastElementChild; if (!atEnd) { atEnd = true; mark(); } return; }
      const wait = hold - Date.now();
      if (atEnd && wait > 0) { clearTimeout(later); later = setTimeout(soon, wait + 20); return; }  // a new line too: the page moved under a finger stops it dead
      // A status-bar tap can move Safari before it delivers scroll. Account for
      // that move before seen() replaces the reference or a new sentence follows.
      if (atEnd && (vv ? vv.pageTop : scrollY) < lastY - 24) scrolled();
      const fresh = w.m !== tail, ai = chat.querySelectorAll('.msg.ai > .b'), n = ai.length, len = n ? ai[n - 1].textContent.length : 0;
      if (n < tailN) news = false;  // taken away again: the turn failed
      else if (!atEnd && (n > tailN || len > tailLen) && w.under > 1) news = true;
      tail = w.m; tailLen = len; tailN = n;
      if (!atEnd) { mark(); return; }  // reading back
      // Nobody's hand is on the page and it is at the end: measured from here. The page's own move starts here (a keyboard
      // that went late may have moved the page with no scroll told of); and a line that fits with no scrolling is the
      // learner's last line from now on, not the one before it (Q1).
      seen();
      if (w.under <= 1) return;  // clear of the bar already
      const by = Math.min(w.under, w.over);  // a line longer than the room: its first words at the top
      if (fresh && by < -1) own = Date.now() + 700;  // the step back it is about to make
      if (by > 1 || (fresh && by < -1)) scrollBy({ top: by, behavior: REDUCED || Date.now() < jump ? 'auto' : 'smooth' });
    };
    function soon() { if (!due) due = requestAnimationFrame(clear); }
    function sized() { const now = Date.now(); if (now - left < 500) { atEnd = true; mark(); } left = 0; jump = now + 1300; soon(); setTimeout(soon, 400); setTimeout(soon, 1000); }
    // where the learner's own scrolling has left the page
    function scrolled() {
      const now = Date.now(), y = vv ? vv.pageTop : scrollY, m = mine();
      // Something taken away above what is seen (看中文 of an earlier line goes when the next result comes): the browser
      // takes as much off the place, and what is seen has not moved. Going back, the learner's last line goes down. (The
      // AI's line is no measure: what is put right is written in over it.) A line written in since the page last looked
      // (spoken, and come whole with its answer) has no place to be measured from: for that moment only a hand seen is
      // going back; clear() measures it in the next frame (Q1).
      const less = y < lastY - 1, back = less && (m === lastLine ? !(m && m.getBoundingClientRect().top + scrollY - y < lastTop + .5) : now <= byHand);
      if (less || y > lastY) seen();
      if (gone()) return;
      const handed = now <= byHand;
      if (handed) { byHand = now + 400; hold = Math.max(hold, now + 200); }
      const w = where();
      if (!w) return;
      if (w.under <= 24 || w.over <= 24) { if (!atEnd) { atEnd = true; mark(); } }
      else if (back && atEnd && (handed || (now > jump && now > own))) { atEnd = false; left = handed ? 0 : now; mark(); }
    }
    // typing in the box is no hand on the page; the paging keys are, there too
    function hand(e) { if (e.type === 'keydown' && e.defaultPrevented) return; if (e.type === 'touchmove' || e.type === 'wheel' || !box.contains(e.target) || (e.type === 'keydown' && /^Page/.test(e.key || ''))) { byHand = Date.now() + 1200; hold = Date.now() + 400; } }
    if (window.MutationObserver) new MutationObserver(soon).observe(chat, { childList: true, subtree: true, characterData: true });
    if (window.ResizeObserver) { const ro = new ResizeObserver(soon); ro.observe(chat); ro.observe(box); }
    seen();
    box.addEventListener('click', e => {
      const k = e.target.closest('button'); if (!k) return;
      byHand = 0; own = Math.max(own, Date.now() + 600);
      if (!k.matches('#dlgSend,#dlgMic,.dlg-new')) return;  // the speaker, 看中文, 打字: no going on with the talk
      hold = 0; if (atEnd) return;
      atEnd = true; mark(); soon();
    }, true);
    if (window.ResizeObserver) { let docH = 0; shrunk = new ResizeObserver(es => { const h = es[0].contentRect.height; if (h < docH - 1) own = Math.max(own, Date.now() + 300); docH = h; }); shrunk.observe(document.documentElement); }
    addEventListener('scroll', scrolled, { passive: true }); addEventListener('resize', sized);
    HAND.forEach(n => addEventListener(n, hand, { passive: true }));
    if (vv) vv.addEventListener('resize', sized);
  }
