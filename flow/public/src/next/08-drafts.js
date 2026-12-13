  /* ---------- drafts: what a learner wrote is still there after leaving the page ---------- */
  // A writing box with data-draft="<key>" keeps its text on this device while it is typed, and gets it back when the
  // box is drawn again (a tab tapped, a back swipe, the app closed), with a line under it: 「已恢复上次没写完的内容」 and
  // 「清空」 (which can be undone for a few seconds). The page calls draftDone(key) once what was written has been sent.
  // A draft belongs to the account that wrote it and is only given back to it (one written before signing in goes to
  // whoever signs in: write first, then 「登录后 AI 会…」);
  // signing out clears every draft on the device (snapClear, 05-data.js), so the next person on a shared computer
  // finds none. A draft not touched for 14 days is dropped.
  const DRAFT_PRE = 'flow-next-draft-box-', DRAFT_DAYS = 14;
  // Keep the owner in both the key and the record. Another tab may still be editing as the previous user.
  const draftSlot = (k, owner = snapOwner()) => DRAFT_PRE + owner + ':' + k;
  const draftExpired = d => !d || !Number.isFinite(d.at) || Date.now() - d.at > DRAFT_DAYS * 864e5;
  const draftHash = s => { let h = 5381; for (const ch of String(s)) h = (h * 33 + ch.charCodeAt(0)) >>> 0; return h.toString(36); };  // a key for a long question
  const draftNotes = k => document.querySelectorAll(`.draft-note[data-for="${CSS.escape(k)}"]`);
  function draftDone(k) { save(draftSlot(k), null); draftNotes(k).forEach(n => n.remove()); }
  // Capture the exact saved version. The caller owns page lifetime (a timer can outlive its field).
  function submittedDraft(t) {
    const key = t.dataset.draft, owner = snapOwner(), sent = t.value, slot = localKey(draftSlot(key));
    let snapshot;
    try { snapshot = localStorage.getItem(slot); } catch (e) { /* storage unavailable */ }
    return function clearSent() {
      if (!snapshot || owner !== snapOwner() || t.value !== sent) return false;
      try {
        const d = JSON.parse(snapshot);
        if (!d || d.who !== owner || d.v !== sent || localStorage.getItem(slot) !== snapshot) return false;
        localStorage.removeItem(slot);
        // load() also returns null on a read error, which cannot confirm deletion.
        if (localStorage.getItem(slot) !== null) return false;
      } catch (e) { return false; }
      snapshot = null;
      draftNotes(key).forEach(n => n.remove());
      return true;
    };
  }
  function draftClearAll() {
    try { Object.keys(localStorage).filter(k => k.startsWith('flow-next-draft-') || k.startsWith('flow-next-essay-')).forEach(k => localStorage.removeItem(k)); } catch (e) { /* private mode */ }
  }
  const draftOwners = new WeakMap();
  document.addEventListener('input', e => {
    const t = e.target;
    if (!t || !t.dataset || !t.dataset.draft) return;
    if (draftOwners.has(t) && draftOwners.get(t) !== snapOwner()) return;
    save(draftSlot(t.dataset.draft), t.value.trim() ? { v: t.value, at: Date.now(), who: snapOwner() } : null);
  });
  // Fill a new box from its draft, unless its page has already put text in it. An input event follows, so the
  // page's own counter ("0 / 1000", "12 词") and checks see the text as if it had been typed.
  function draftFill(t) {
    if (!draftOwners.has(t)) draftOwners.set(t, snapOwner());
    if (t.value || t.dataset.draftFilled) return;
    t.dataset.draftFilled = '1';
    const k = t.dataset.draft, d = load(draftSlot(k));
    if (!d || !d.v) return;
    if (d.who !== snapOwner()) return;
    if (draftExpired(d)) { save(draftSlot(k), null); return; }
    t.value = d.v;
    t.dispatchEvent(new Event('input', { bubbles: true }));
    const note = document.createElement('p');
    note.className = 'draft-note tiny muted'; note.dataset.for = k; note.setAttribute('role', 'status');
    const say = (msg, btn, act) => { note.innerHTML = `<span>${msg}</span><button type="button" class="link small">${btn}</button>`; note.querySelector('button').onclick = act; };
    const gone = () => note.remove();  // typing again after 清空: the undo is no longer offered
    const restored = () => say('已恢复上次没写完的内容', '清空', () => {
      const was = t.value;
      t.value = ''; t.dispatchEvent(new Event('input', { bubbles: true }));
      t.addEventListener('input', gone, { once: true });
      say('已清空', '撤销', () => { t.removeEventListener('input', gone); t.value = was; t.dispatchEvent(new Event('input', { bubbles: true })); restored(); });
      clearTimeout(note.t); note.t = setTimeout(() => { if (!t.value) gone(); }, 6000);
      if (!TOUCH) t.focus();
    });
    restored();
    // Keep the space between the editor and its actions free for a landscape keyboard.
    t.insertAdjacentElement(t.hasAttribute('data-draft-above') ? 'beforebegin' : 'afterend', note);
  }
  // Upgrade unscoped records by their saved owner, including the IELTS clock (no text field).
  // On sign-in, move all guest records together even when the first page has no editors.
  function draftSweep(claim) {
    try {
      for (const slot of Object.keys(localStorage)) {
        if (!slot.startsWith(DRAFT_PRE)) continue;
        const name = slot.slice(DRAFT_PRE.length), scope = name.match(/^(guest|u[0-9]+):/);
        if (claim && scope && scope[1] !== 'guest') continue;
        let raw = localStorage.getItem(slot), d;
        try { d = JSON.parse(raw); } catch (e) { /* malformed draft */ }
        // Older material drafts used flow-next-draft-<id> and stored a plain string.
        if (!scope && typeof d === 'string') continue;
        if (draftExpired(d)) {
          if (localStorage.getItem(slot) === raw) localStorage.removeItem(slot);
          continue;
        }
        if (!/^(guest|u[0-9]+)$/.test(d.who)) continue;
        const key = scope ? name.slice(scope[0].length) : name;
        if (scope && scope[1] !== 'guest') continue;
        if (claim && d.who === 'guest') {
          // Bind before copying. If storage fills up, a later login must not inherit this draft.
          if (localStorage.getItem(slot) !== raw) continue;
          d.who = claim;
          save(slot, d);
          raw = JSON.stringify(d);
        }
        const dest = draftSlot(key, d.who);
        if (dest === slot) continue;
        if (localStorage.getItem(slot) !== raw) continue;
        const current = load(dest);
        if (draftExpired(current) || current.who !== d.who || current.at < d.at) {
          save(dest, d);
          if (localStorage.getItem(dest) !== JSON.stringify(d)) continue;
        }
        if (localStorage.getItem(slot) === raw) localStorage.removeItem(slot);
      }
    } catch (e) { /* private mode */ }
  }
  draftSweep();
  let draftSession;
  function claimGuestDrafts() {
    const owner = S.csrf && S.user ? snapOwner() : null;
    if (draftSession === owner) return;
    draftSession = owner;
    if (owner) draftSweep(owner);
  }
  DATA.ready.then(claimGuestDrafts);
  new MutationObserver(ms => {
    claimGuestDrafts();
    for (const m of ms) for (const n of m.addedNodes) {
      if (n.nodeType !== 1) continue;
      if (n.matches('textarea[data-draft]')) draftFill(n);
      else if (n.firstElementChild) n.querySelectorAll('textarea[data-draft]').forEach(draftFill);
    }
  }).observe(document.body, { childList: true, subtree: true });
