  /* ---------- 口语情景 on a tablet (语流 B9, 2026-12-09: batch 4 of the tablet pages in B8's design). The whole screen
     (body.focus: no icon column, no tabs), the talk on the left; sideways a right column holds the round's tasks, the
     hint for the next line and 用得上的说法 (opened); the record key is large under the talk and the box to type in is
     behind 「打字」; with a keyboard the space bar is the record key. 46-speak.js draws the page and calls this once,
     and nothing it looks up by id leaves the page. The styles are in 99-zz-tablet-b4.css; on a phone the two things
     this adds are hidden and nothing is moved. ---------- */
  function speakTablet(root) {
    if (location.hash.indexOf('#/speak/') !== 0) return;  // drawn late over a page gone to (a slow answer): that page keeps its tabs
    const chat = root.querySelector('#chat'), page = chat.parentNode, goals = page.querySelector('.scene-goals'), useful = page.querySelector('details.useful');
    const box = root.querySelector('#dlgIn'), hint = root.querySelector('#dlgHint'), row = box.querySelector('.chat-in'), mic = root.querySelector('#dlgMic'), text = root.querySelector('#dlgText');
    const side = document.createElement('div'); side.className = 'sp-side';
    page.classList.add('sp-page', 'sp-ready'); page.insertBefore(side, chat);  // sp-ready: until 开始对话 (99-zz-tablet-b4.css)
    row.insertAdjacentHTML('beforeend', '<button class="link sp-type sp-only" type="button" aria-pressed="false">打字</button>');
    box.insertAdjacentHTML('beforeend', '<span class="sp-keys sp-only" aria-hidden="true">按空格开始说，再按一下说完</span>');
    const type = row.querySelector('.sp-type');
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
        else { page.insertBefore(goals, side); if (useful) page.insertBefore(useful, side); box.insertBefore(hint, box.firstChild); }
      }
      fold();
    }
    // 用得上的说法 is open where there is room for it: in the right column, and upright before the talk (the page is
    // empty under the key then). What was opened here is shut again when the room goes; one the learner opened stays.
    function fold() {
      if (!useful) return;
      const want = wide || (on && page.classList.contains('sp-ready'));
      if (want && !useful.open) { useful.open = true; opened = true; } else if (!want && opened) { useful.open = false; opened = false; }
    }
    // the hint goes with the box it belongs to: not there before the talk, gone with the feedback (in the right column it would stay)
    if (window.MutationObserver) new MutationObserver(() => { hint.hidden = box.hidden; if (!box.hidden && page.classList.contains('sp-ready')) { page.classList.remove('sp-ready'); fold(); } }).observe(box, { attributes: true, attributeFilter: ['hidden'] });
    listen(RAIL, set); listen(TOP_TABS, set); set();
  }
