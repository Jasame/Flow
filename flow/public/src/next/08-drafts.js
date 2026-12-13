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
  const draftVersions = new WeakMap();  // raw confirmed revision, null for empty, absent for an unread slot
  const draftUnverified = new WeakMap();  // set/remove returned but readback threw
  function draftDone(k) {
    const [field] = document.querySelectorAll(`textarea[data-draft="${CSS.escape(k)}"]`);
    if (field && !field.value && persistDraft(field)) draftNotes(k).forEach(n => n.remove());
  }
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
      snapshot = null; draftVersions.set(t, null); draftUnverified.delete(t);
      draftNotes(key).forEach(n => n.remove());
      return true;
    };
  }
  function draftClearAll() {
    try { Object.keys(localStorage).filter(k => k.startsWith('flow-next-draft-') || k.startsWith('flow-next-essay-')).forEach(k => localStorage.removeItem(k)); } catch (e) { /* private mode */ }
  }
  const draftOwners = new WeakMap(), draftWarnings = new WeakMap(), draftTips = new WeakMap();
  const draftRestores = new WeakSet(), composingDrafts = new WeakSet();
  let draftWarningId = 0;
  function draftWarning(t, message) {
    let note = draftWarnings.get(t);
    if (!message) {
      if (!note) return;
      const ids = (t.getAttribute('aria-describedby') || '').split(/\s+/).filter(id => id && id !== note.id);
      if (ids.length) t.setAttribute('aria-describedby', ids.join(' '));
      else t.removeAttribute('aria-describedby');
      note.remove(); draftWarnings.delete(t);
      return;
    }
    if (!note) {
      note = document.createElement('span');
      note.id = 'draft-warning-' + ++draftWarningId;
      note.className = 'draft-warning';
      note.innerHTML = '<span role="status"></span><button type="button" class="link small"></button>';
      const retry = note.lastElementChild;
      retry.textContent = zhEn('重试', 'Retry');
      retry.onclick = () => {
        if (!t.isConnected || draftWarnings.get(t) !== note || composingDrafts.has(t)) return;
        if (draftOwners.get(t) !== snapOwner()) return;
        if (note.readOnly && !t.value) {
          delete t.dataset.draftFilled;
          draftFill(t);
        } else persistDraft(t);
        if (!draftWarnings.has(t)) t.focus({ preventScroll: true });
      };
      // The import form owns role=alert. Keep the line out of labels and above the editor, away from Submit.
      (t.closest('label') || t).insertAdjacentElement('beforebegin', note);
      t.setAttribute('aria-describedby', ((t.getAttribute('aria-describedby') || '') + ' ' + note.id).trim());
      draftWarnings.set(t, note);
    }
    const status = note.firstElementChild;
    if (status.textContent !== message) status.textContent = message;
    note.readOnly = false;
    return note;
  }
  function persistDraft(t) {
    const owner = snapOwner();
    if (!draftOwners.has(t)) draftOwners.set(t, owner);
    if (draftOwners.get(t) !== owner) return false;
    const slot = localKey(draftSlot(t.dataset.draft, owner)), v = t.value, empty = !v.trim();
    const tip = draftTips.get(t);
    if (tip && tip.firstElementChild.textContent) tip.firstElementChild.textContent = '';
    try {
      const before = localStorage.getItem(slot);
      // Readback can fail even after a successful write. Only accept the exact attempted revision.
      if (draftUnverified.get(t) === before) {
        draftVersions.set(t, before);
        draftUnverified.delete(t);
        if (empty ? before === null : before && JSON.parse(before).v === v) {
          draftWarning(t, '');
          return true;
        }
      }
      // No blind replacement on the first edit after a read error, or from an outdated tab.
      if (before !== (draftVersions.has(t) ? draftVersions.get(t) : null)) {
        draftWarning(t, zhEn('本机有其他更改，未覆盖。离开前请另存。', 'Local draft changed. Copy your edits before leaving.'));
        return false;
      }
      const raw = empty ? null : JSON.stringify({ v, at: Date.now(), who: owner });
      if (empty) localStorage.removeItem(slot);
      else localStorage.setItem(slot, raw);
      draftUnverified.set(t, raw);
      const stored = localStorage.getItem(slot);
      draftUnverified.delete(t);
      if (stored === raw) {
        draftVersions.set(t, raw);
        draftWarning(t, '');
        return true;
      }
    } catch (e) { /* A blocked or full store leaves the editor usable. */ }
    draftWarning(t, empty
      ? zhEn('本机草稿可能未删除，重开时可能恢复。', 'Local draft may reappear when reopened.')
      : zhEn('最新修改未存到本机，离开前请另存。', 'Draft not saved locally. Copy before leaving.'));
    return false;
  }
  document.addEventListener('compositionstart', e => {
    if (e.target.dataset && e.target.dataset.draft) composingDrafts.add(e.target);
  });
  document.addEventListener('compositionend', e => {
    const t = e.target;
    if (!t.dataset || !t.dataset.draft) return;
    composingDrafts.delete(t);
    persistDraft(t);
  });
  document.addEventListener('input', e => {
    const t = e.target;
    if (!t.dataset || !t.dataset.draft || draftRestores.has(e) || e.isComposing || composingDrafts.has(t)) return;
    persistDraft(t);
  });
  // Fill a new box from its draft, unless its page has already put text in it. An input event follows, so the
  // page's own counter ("0 / 1000", "12 词") and checks see the text as if it had been typed.
  function draftFill(t) {
    if (!draftOwners.has(t)) draftOwners.set(t, snapOwner());
    if (t.value || t.dataset.draftFilled) return;
    t.dataset.draftFilled = '1';
    const k = t.dataset.draft, owner = draftOwners.get(t), slot = localKey(draftSlot(k, owner));
    if (owner !== snapOwner()) return;
    let d;
    try {
      const raw = localStorage.getItem(slot);
      d = JSON.parse(raw);
      if (d && d.who !== owner) return;
      draftVersions.set(t, raw);
      draftWarning(t, '');
    } catch (e) {
      draftWarning(t, zhEn('无法读取本机草稿，请重试。', 'Could not read the local draft. Retry.')).readOnly = true;
      return;
    }
    if (!d || !d.v) return;
    if (draftExpired(d)) { persistDraft(t); return; }
    t.value = d.v;
    // Refresh counters without treating this already stored revision as a new edit.
    const restoredInput = new Event('input', { bubbles: true });
    draftRestores.add(restoredInput);
    t.dispatchEvent(restoredInput);
    const note = document.createElement('p');
    note.className = 'draft-note tiny muted'; note.dataset.for = k; note.setAttribute('role', 'status');
    const say = (msg, btn, act) => { note.innerHTML = `<span>${msg}</span><button type="button" class="link small">${btn}</button>`; note.querySelector('button').onclick = act; };
    const gone = () => note.remove();  // typing again after 清空: the undo is no longer offered
    draftTips.set(t, note);
    const restored = () => say(draftWarnings.has(t) ? zhEn('仅放回输入框', 'Text back in field only') : '已恢复上次没写完的内容', '清空', () => {
      if (draftOwners.get(t) !== snapOwner()) return;
      const was = t.value;
      t.value = ''; t.dispatchEvent(new Event('input', { bubbles: true }));
      t.addEventListener('input', gone, { once: true });
      say(draftWarnings.has(t) ? zhEn('仅清空输入框', 'Field cleared only') : '已清空', '撤销', () => {
        if (draftOwners.get(t) !== snapOwner() || t.value) return;
        t.removeEventListener('input', gone); t.value = was; t.dispatchEvent(new Event('input', { bubbles: true })); restored();
      });
      clearTimeout(note.t); note.t = setTimeout(() => { if (!t.value) gone(); }, 6000);
      if (!TOUCH) t.focus();
    });
    restored();
    // Keep the space between the editor and its actions free for a landscape keyboard.
    t.insertAdjacentElement(t.hasAttribute('data-draft-above') ? 'beforebegin' : 'afterend', note);
  }
  // Upgrade unscoped records by their saved owner, including the IELTS clock (no text field).
  // Pin unreadable or unwritable guest slots separately. Only ownership metadata goes here.
  function migrateDraftSlot(slot, claim) {
    const name = slot.slice(DRAFT_PRE.length), scope = name.match(/^(guest|u[0-9]+):/);
    const account = scope && scope[1] !== 'guest';
    if (claim && account) return;
    const pin = 'flow-next-draft-claim-' + name;
    let saved = !account && Object.prototype.hasOwnProperty.call(localStorage, pin) && JSON.parse(localStorage.getItem(pin));
    let owner = claim;
    const remember = () => {
      if (owner && !saved) localStorage.setItem(pin, JSON.stringify({ owner, at: Date.now() }));
    };
    const readSource = () => {
      try { return localStorage.getItem(slot); }
      catch (e) { remember(); throw e; }
    };
    let raw = readSource();
    if (raw === null) return;
    const d = JSON.parse(raw);
    if (!scope && typeof d === 'string') return;
    if (draftExpired(d)) {
      if (localStorage.getItem(slot) === raw) localStorage.removeItem(slot);
      if (saved) localStorage.removeItem(pin);
      return;
    }
    if (account || !/^(guest|u[0-9]+)$/.test(d.who)) return;
    // If a bound source was read-only after migration, retire only that exact owner and timestamp.
    if (saved && saved.retired && saved.owner === d.who && saved.at === d.at) {
      if (localStorage.getItem(slot) === raw) localStorage.removeItem(slot);
      if (localStorage.getItem(slot) === null) localStorage.removeItem(pin);
      return;
    }
    if (saved && (saved.retired || d.at > saved.at)) { localStorage.removeItem(pin); saved = null; }
    if (d.who === 'guest') {
      if (saved) owner = saved.owner;
      if (owner) {
        if (!/^u[0-9]+$/.test(owner) || readSource() !== raw) return;
        d.who = owner;
        save(slot, d);
        raw = JSON.stringify(d);
        if (readSource() !== raw) { remember(); return; }
      }
    }
    if (saved) localStorage.removeItem(pin);
    const dest = draftSlot(scope ? name.slice(scope[0].length) : name, d.who);
    if (dest === slot || localStorage.getItem(slot) !== raw) return;
    // An unreadable destination might contain newer work. Leave the bound source for retry.
    const current = JSON.parse(localStorage.getItem(dest));
    if (draftExpired(current) || current.who !== d.who || current.at < d.at) {
      save(dest, d);
      if (localStorage.getItem(dest) !== JSON.stringify(d)) return;
    }
    // A failed deletion must not replay this source after the user clears the destination.
    if (localStorage.getItem(slot) !== raw) return;
    try { localStorage.removeItem(slot); } catch (e) { /* verify and invalidate below */ }
    if (localStorage.getItem(slot) !== raw) return;
    try { localStorage.setItem(slot, 'null'); } catch (e) { /* both operations refused */ }
    if (localStorage.getItem(slot) === raw) {
      localStorage.setItem(pin, JSON.stringify({ owner: d.who, at: d.at, retired: true }));
    }
  }
  function draftSweep(claim) {
    let slots;
    try { slots = Object.keys(localStorage); } catch (e) { return; }
    for (const slot of slots) {
      if (!slot.startsWith(DRAFT_PRE)) continue;
      try { migrateDraftSlot(slot, claim); } catch (e) { /* retry this slot on a later visit */ }
    }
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
