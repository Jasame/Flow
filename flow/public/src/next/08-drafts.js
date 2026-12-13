  /* ---------- drafts: what a learner wrote is still there after leaving the page ---------- */
  // A writing box with data-draft="<key>" keeps its text on this device while it is typed, and gets it back when the
  // box is drawn again (a tab tapped, a back swipe, the app closed), with a line under it: 「已恢复上次没写完的内容」 and
  // 「清空」 (which can be undone for a few seconds). The page calls draftDone(key) once what was written has been sent.
  // Account drafts survive a reload. A guest can sign in from the document where they wrote.
  // A fresh document cannot distinguish an anonymous slot from a failed earlier handoff.
  // signing out clears every draft on the device (snapClear, 05-data.js), so the next person on a shared computer
  // finds none. A draft not touched for 14 days is dropped.
  const DRAFT_PRE = 'flow-next-draft-box-', DRAFT_DAYS = 14;
  // Keep the owner in both the key and the record. Another tab may still be editing as the previous user.
  // The page creates its own namespace. Never discover a writable guest namespace
  // from disk, even after a storage failure, a switch, or logging out on a shared device.
  let guestDraftPrefix, guestAttempt = 0;
  function draftSlot(k, owner = snapOwner()) {
    if (owner !== 'guest') return DRAFT_PRE + owner + ':' + k;
    if (!guestDraftPrefix) {
      guestAttempt++;
      const bytes = crypto.getRandomValues(new Uint8Array(16));
      guestDraftPrefix = DRAFT_PRE + 'guest:g' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('') + ':';
    }
    return guestDraftPrefix + k;
  }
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
    guestAttempt++;
    guestDraftPrefix = null;
    pendingTransfers.clear();
    let failed = false;
    try {
      for (const k of Object.keys(localStorage)) {
        if (!k.startsWith('flow-next-draft-') && !k.startsWith('flow-next-essay-')) continue;
        try {
          // A marker must outlive its source if removing the source is denied.
          if (k.startsWith(DRAFT_PIN)) continue;
          localStorage.removeItem(k);
          if (localStorage.getItem(k) !== null) failed = true;
          else if (backupPins.delete(k)) OUTBOX.fallbackOwner(null, k).catch(() => {});
        } catch (e) { failed = true; }
      }
      for (const k of Object.keys(localStorage).filter(k => k.startsWith(DRAFT_PIN))) {
        if (localStorage.getItem(DRAFT_PRE + k.slice(DRAFT_PIN.length)) === null) localStorage.removeItem(k);
      }
    } catch (e) { failed = true; }
    if (failed) toast(zhEn('本机草稿未能全部清除。共用设备请清除网站数据。', 'Some local drafts remain. On a shared device, clear site data.'));
  }
  const draftOwners = new WeakMap(), draftWarnings = new WeakMap(), draftTips = new WeakMap();
  const draftPages = new WeakMap(), draftRestores = new WeakSet(), composingDrafts = new WeakSet();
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
    if (owner === 'guest' && draftPages.has(t) && draftPages.get(t) !== guestDraftPrefix) return false;
    const slot = localKey(draftSlot(t.dataset.draft, owner)), v = t.value, empty = !v.trim();
    if (owner === 'guest') draftPages.set(t, guestDraftPrefix);
    const tip = draftTips.get(t);
    if (tip && tip.firstElementChild.textContent) tip.firstElementChild.textContent = '';
    try {
      const before = localStorage.getItem(slot);
      if (owner === 'guest' && before && (backupPins.has(slot) ||
          localStorage.getItem(DRAFT_PIN + slot.slice(DRAFT_PRE.length)))) {
        draftWarning(t, zhEn('草稿归属已变更，未覆盖。请另存新内容。', 'Draft ownership changed. Copy your new edits before leaving.'));
        return false;
      }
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
      const draft = { v, at: Date.now(), who: owner };
      // A stale guest tab must not turn an already claimed draft into a new guest's text
      // by updating its timestamp. Keep the start of the same revision chain.
      if (owner === 'guest' && before) {
        const old = JSON.parse(before);
        if (old) draft.started = old.started || old.at;
      }
      const raw = empty ? null : JSON.stringify(draft);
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
  function draftFill(t, checked) {
    if (!draftOwners.has(t)) draftOwners.set(t, snapOwner());
    if (t.value || t.dataset.draftFilled) return;
    t.dataset.draftFilled = '1';
    const k = t.dataset.draft, owner = draftOwners.get(t), slot = localKey(draftSlot(k, owner));
    if (owner !== snapOwner()) return;
    if (owner === 'guest') draftPages.set(t, guestDraftPrefix);
    let d;
    try {
      const raw = localStorage.getItem(slot);
      d = JSON.parse(raw);
      if (d && d.who !== owner) return;
      if (d && owner === 'guest') {
        if (pinsUnknown || backupPins.has(slot) || localStorage.getItem(DRAFT_PIN + slot.slice(DRAFT_PRE.length))) return;
        // A different tab may have signed in and written only a fallback marker since boot.
        // Never flash a guest draft before the check, or apply the result to a different revision.
        if (checked !== raw) {
          OUTBOX.fallbackOwner(undefined, slot).then(pin => {
            if (!t.isConnected || snapOwner() !== owner || t.value) return;
            if (pin && (d.started || d.at) <= pin.at) { backupPins.set(slot, pin); return; }
            delete t.dataset.draftFilled;
            draftFill(t, raw);
          }).catch(() => {
            if (t.isConnected && !t.value && snapOwner() === owner)
              draftWarning(t, zhEn('无法确认草稿归属，请重试。', 'Can’t verify draft ownership. Retry.')).readOnly = true;
          });
          return;
        }
      }
      draftVersions.set(t, raw);
      draftWarning(t, '');
    } catch (e) {
      draftWarning(t, zhEn('无法读取本机草稿，请重试。', 'Could not read the local draft. Retry.')).readOnly = true;
      return;
    }
    if (owner !== 'guest') offerDraftCopy(t, slot, owner);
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
  // If even a small localStorage marker failed, consult the same backup store as the
  // offline queue, with distinct keys. Never copy a draft body to this store.
  const DRAFT_PIN = 'flow-next-draft-claim-', backupPins = new Map();
  let readingPins = false, pinsUnknown = false;
  let draftChannel;
  try {
    draftChannel = new BroadcastChannel('flow-draft-claims');
    draftChannel.onmessage = ({ data }) => {
      if (data && typeof data.slot === 'string' && data.slot.startsWith(DRAFT_PRE) && data.marker) {
        backupPins.set(data.slot, data.marker);
      }
    };
  } catch (e) { /* older webviews still recheck the stored marker before restoring */ }
  async function prepareDraftClaims() {
    let timer;
    try {
      const keys = Object.keys(localStorage).filter(k => {
        if (!k.startsWith(DRAFT_PRE)) return false;
        const name = k.slice(DRAFT_PRE.length);
        if (/^u[0-9]+:/.test(name)) return false;
        if (name.startsWith('guest:')) return true;
        try { return JSON.parse(localStorage.getItem(k)).who === 'guest'; }
        catch (e) { return true; }
      });
      if (!keys.length) return;
      readingPins = true;
      const reads = keys.map(slot => OUTBOX.fallbackOwner(undefined, slot));
      const pins = await Promise.race([Promise.all(reads), new Promise((_, reject) => {
        timer = setTimeout(reject, 800);
      })]);
      pins.forEach((pin, i) => { if (pin) backupPins.set(keys[i], pin); });
    } catch (e) { pinsUnknown = true; }
    finally { clearTimeout(timer); readingPins = false; }
  }
  function markDraftClaim(slot, marker) {
    const key = DRAFT_PIN + slot.slice(DRAFT_PRE.length);
    const raw = JSON.stringify(marker);
    try {
      localStorage.setItem(key, raw);
      if (localStorage.getItem(key) === raw) return;
    } catch (e) { /* blocked or out of space */ }
    backupPins.set(slot, marker);
    if (draftChannel) draftChannel.postMessage({ slot, marker });
    OUTBOX.fallbackOwner(marker, slot).catch(() => {
      toast(zhEn('无法安全转存草稿。共用设备请清除网站数据。', 'Draft transfer failed. On a shared device, clear site data.'));
    });
  }
  function forgetDraftClaim(slot) {
    localStorage.removeItem(DRAFT_PIN + slot.slice(DRAFT_PRE.length));
    if (backupPins.delete(slot)) OUTBOX.fallbackOwner(null, slot).catch(() => {});
  }
  // Upgrade unscoped records by their saved owner, including the IELTS clock (no text field).
  // Pin unreadable or unwritable guest slots separately. Only ownership metadata goes here.
  function migrateDraftSlot(slot, claim, expected) {
    const name = slot.slice(DRAFT_PRE.length), scope = name.match(/^(guest|u[0-9]+):(?:g[a-f0-9]{32}:)?/);
    const account = scope && scope[1] !== 'guest';
    if (claim && account) return;
    if (!account && pinsUnknown && !claim) return;
    let saved = !account && (backupPins.get(slot) || JSON.parse(localStorage.getItem(DRAFT_PIN + name)));
    let owner = claim;
    const remember = () => {
      if (owner && !saved) markDraftClaim(slot, { owner, at: Date.now() });
    };
    const readSource = () => {
      try { return localStorage.getItem(slot); }
      catch (e) { remember(); throw e; }
    };
    let raw = readSource();
    if (raw === null || (expected !== undefined && raw !== expected)) return;
    const d = JSON.parse(raw);
    if (!scope && typeof d === 'string') return;
    if (draftExpired(d)) {
      if (localStorage.getItem(slot) === raw) localStorage.removeItem(slot);
      if (saved) forgetDraftClaim(slot);
      return;
    }
    if (account || !/^(guest|u[0-9]+)$/.test(d.who)) return;
    // If a bound source was read-only after migration, retire only that exact owner and timestamp.
    if (saved && saved.retired && saved.owner === d.who && saved.at === d.at) {
      if (localStorage.getItem(slot) === raw) localStorage.removeItem(slot);
      if (localStorage.getItem(slot) === null) forgetDraftClaim(slot);
      return;
    }
    if (saved && (saved.retired || (d.started || d.at) > saved.at)) { forgetDraftClaim(slot); saved = null; }
    if (d.who === 'guest') {
      if (saved) owner = saved.owner;
      // No proof => leave the source untouched. In particular, never upgrade an
      // unscoped legacy guest record into a new guest's active namespace.
      if (!owner || !/^u[0-9]+$/.test(owner) || readSource() !== raw) return;
      d.who = owner;
      save(slot, d);
      raw = JSON.stringify(d);
      if (readSource() !== raw) { remember(); return; }
    }
    if (saved) forgetDraftClaim(slot);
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
      markDraftClaim(slot, { owner: d.who, at: d.at, retired: true });
    }
  }
  // Transfer may fail even when sign-in succeeded. Give the verified author a
  // chance to copy the original in this page without filling a new account form.
  // Store only a source reference in memory, never a second copy of the text.
  const pendingTransfers = new Map();
  function offerDraftCopy(t, slot, owner) {
    const pending = pendingTransfers.get(slot);
    if (!pending || owner !== pending.owner || !S.csrf) return;
    const note = document.createElement('span');
    note.className = 'draft-warning draft-transfer';
    const status = document.createElement('span'), copy = document.createElement('button');
    status.setAttribute('role', 'status');
    status.textContent = zhEn('访客稿未转存，请在离开前复制。', 'Draft transfer failed. Copy your text before leaving.');
    copy.type = 'button'; copy.className = 'link small';
    copy.textContent = zhEn('复制原稿', 'Copy draft');
    copy.onclick = () => {
      if (!t.isConnected || snapOwner() !== owner || !S.csrf || pendingTransfers.get(slot) !== pending) return;
      const d = load(pending.source);
      if (!d || d.at !== pending.at || (d.who !== 'guest' && d.who !== owner) || !d.v) {
        toast(zhEn('原稿已变更或无法读取', 'Draft changed or unavailable'));
        return;
      }
      copyOut(d.v);
    };
    note.append(status, copy);
    (t.closest('label') || t).insertAdjacentElement('beforebegin', note);
  }
  // Freeze only this document's slots before the user submits login/registration.
  // A refresh, account switch, passive session change or a subsequent sign-in has
  // no authority to claim them. Check the authenticated response against fresh home.
  function takeGuestDrafts() {
    const prefix = !S.user && guestDraftPrefix;
    if (!prefix) return null;
    // Consume the namespace before sending the POST. A lost response can mean
    // the cookie already changed. Only an explicit refusal can release it.
    const attempt = ++guestAttempt;
    guestDraftPrefix = null;
    let entries;
    try {
      entries = Object.keys(localStorage).filter(k => k.startsWith(prefix)).map(slot => {
        try { return [slot, localStorage.getItem(slot)]; }
        catch (e) { return [slot, undefined]; }  // retry the read at binding time
      });
    } catch (e) { return null; }
    if (!entries.length) return null;
    let spent = false;
    const transfer = id => {
      if (spent || attempt !== guestAttempt) return;
      spent = true;
      if (!Number.isSafeInteger(id) || id <= 0 || !S.csrf || !S.user || S.user.id !== id) return;
      const owner = 'u' + id;
      // A prompt and its translation must not compete independently by timestamp.
      const translation = new Map();
      for (const [slot, revision] of entries) {
        if (slot === prefix + 'write-zh-prompt' || slot === prefix + 'write-zh2en') {
          translation.set(slot, revision);
          continue;
        }
        try {
          migrateDraftSlot(slot, owner, revision);
          const before = revision && JSON.parse(revision), source = load(slot);
          if (!before || !before.v || !source || source.at !== before.at || source.v !== before.v) continue;
          const dest = draftSlot(slot.slice(prefix.length), owner), target = load(dest);
          if (!target || target.who !== owner || target.at < source.at)
            pendingTransfers.set(dest, { owner, source: slot, at: source.at });
        } catch (e) { /* a failed read or write never grants another user the slot */ }
      }
      if (translation.size) transferTranslation(prefix, translation, owner);
    };
    transfer.rejected = () => {
      if (!spent && attempt === guestAttempt && !S.user && !guestDraftPrefix) guestDraftPrefix = prefix;
      spent = true;
    };
    return transfer;
  }
  let draftSession;
  function restoreBoundDrafts() {
    if (readingPins) return;
    const owner = S.csrf && S.user ? snapOwner() : null;
    if (draftSession === owner) return;
    draftSession = owner;
    if (owner) guestDraftPrefix = null;
    for (const [slot, pending] of pendingTransfers) {
      if (pending.owner !== owner) pendingTransfers.delete(slot);
    }
    let slots;
    try { slots = Object.keys(localStorage); } catch (e) { return; }
    for (const slot of slots) {
      if (!slot.startsWith(DRAFT_PRE)) continue;
      try { migrateDraftSlot(slot); } catch (e) { /* retry this slot on a later visit */ }
    }
  }
  DATA.ready.then(restoreBoundDrafts);
  new MutationObserver(ms => {
    restoreBoundDrafts();
    for (const m of ms) for (const n of m.addedNodes) {
      if (n.nodeType !== 1) continue;
      if (n.matches('textarea[data-draft]')) draftFill(n);
      else if (n.firstElementChild) n.querySelectorAll('textarea[data-draft]').forEach(draftFill);
    }
  }).observe(document.body, { childList: true, subtree: true });
