  /* ---------- review: recognise -> recall -> spell as an item gets stronger ---------- */
  // Swiping a card (the review, the vocabulary test): right and left call what acts() returns at that moment
  // ({ right, left }, either may be missing). The whole screen takes the swipe, not only the card: on a wide screen (an
  // iPad sideways) the card is a column in the middle and the thumb rests beside it, or below it. Not from a link or a
  // field, and not while a sheet is open. A swipe is mostly sideways, without a strict
  // height limit (on a big screen it drifts). Leaving the page takes it off (swipeOff, in route()).
  let SWIPED = 0, SCROLLED = 0;  // when a swipe last answered; when the page last scrolled (the tap that stops a scroll answers nothing)
  addEventListener('scroll', () => { SCROLLED = Date.now(); }, { passive: true });  // when a swipe last answered: the click a browser may still send after it is not a tap on the card
  function swipeOn(acts) {
    let sx = null;
    const cardEl = () => view.querySelector('.review');
    const settle = () => { const card = cardEl(); if (card) card.style.transform = ''; };
    document.ontouchstart = e => {
      // The card's own buttons count (on a phone the answer buttons are where the thumb rests; a finger that moves does
      // not press them); links, fields and buttons elsewhere (撤销) are left to themselves.
      const t = e.target, off = t.closest('a,input,select,textarea,label,.sheet') || (t.closest('button') && !t.closest('.review'));
      sx = e.touches.length === 1 && sheetEl.hidden && !isTyping(e) && !off ? [e.touches[0].clientX, e.touches[0].clientY] : null;
    };
    document.ontouchmove = e => {
      if (!sx || !acts()) return; const t = e.touches[0], dx = t.clientX - sx[0], card = cardEl();
      if (card && Math.abs(dx) > Math.abs(t.clientY - sx[1])) card.style.transform = `translateX(${dx * 0.35}px) rotate(${dx * 0.02}deg)`;
    };
    document.ontouchend = e => {
      settle(); const a = acts();
      if (!sx || !a) return; const t = e.changedTouches[0], dx = t.clientX - sx[0], dy = t.clientY - sx[1]; sx = null;
      if (Math.abs(dx) > 80 && Math.abs(dx) > Math.abs(dy) * 1.4) { const f = dx > 0 ? a.right : a.left; if (f) { SWIPED = Date.now(); f(); } }
    };
    document.ontouchcancel = () => { sx = null; settle(); };  // the browser took the gesture (a scroll, the system): the card goes back
  }
  function swipeOff() { document.ontouchstart = document.ontouchmove = document.ontouchend = document.ontouchcancel = null; view.onclick = view.onpointerdown = view.onpointermove = view.onpointerup = view.onpointercancel = null; document.querySelectorAll('.zone-flash, .zone-part').forEach(x => x.remove()); activityEnd(); }
  // goOn: 继续复习 past today's share (r28: a day of words has a cap in minutes), or the extra new words of 再学 10 个
  // part 'other': 其他复习 (练习 → 复习; review-split-plan.md): mistakes, saved sentences and patterns, apart from the words
  // The word in one place and on one line (the owner, 2026-11-26: 「单词要固定在一个位置…最好是一行展示完毕，字体太大就按设备
  //尺寸缩放」): the box keeps the height of one line at the full size, so what is under it stays put too; a word wider than
  // the screen gets a smaller size, down to 60% of it, and only past that wraps (a long phrase)
  function fitWords(root) {
    root.querySelectorAll('.review:not(.vtest) .wordbig').forEach(el => {
      el.style.fontSize = ''; el.style.minHeight = ''; el.classList.add('one-line');
      const full = parseFloat(getComputedStyle(el).fontSize), w = el.clientWidth;
      if (!w || !full) return;
      el.style.minHeight = Math.ceil(full * 1.15) + 'px';
      if (el.scrollWidth <= w) return;
      const least = Math.round(full * 0.6);
      let size = Math.max(least, Math.floor(full * w / el.scrollWidth));
      el.style.fontSize = size + 'px';
      while (el.scrollWidth > w && size > least) { size -= 1; el.style.fontSize = size + 'px'; }  // a pixel of rounding left over
      if (el.scrollWidth > w) el.classList.remove('one-line');
    });
  }
  // The back of a word card on a tablet held sideways (TABLET_WIDE): the word and its sound stay where the front had them
  // (the owner, 2026-11-26: 「单词要固定在一个位置」), and under them two columns use the width: on the left what it
  // means (the meaning, its roots, 易混, how well it is held), on the right how it is used (the examples, the
  // collocations and opposites, the nightly extras). A picture or an animation goes at the top on the right, level with
  // the meaning, both seen at once without scrolling; the examples then come under the meaning, so neither column runs
  // long while the other is short. The same parts are moved, not drawn again: turning the iPad
  // upright puts them back in one column in the phone's order, nothing reloaded (a picture, an open fold, a playing
  // animation stay as they are). A back with nothing for the right column stays one column.
  const SPLIT_ORDER = ['.wpic,.pic-nudge', '.mean-a,.mean-bad', '.wroots,.roots', '.ex-wrap,.exs', '.conf-wrap', '.wmore', '.xtra-wrap:not(.wmore)', '.mem-line'];
  const SPLIT_RIGHT = ['.ex-wrap,.exs,.wmore,.xtra-wrap,.pic-nudge', '.wpic,.wmore,.xtra-wrap'];  // without a picture, with one
  const splitRank = el => { for (let i = 0; i < SPLIT_ORDER.length; i++) if (el.matches(SPLIT_ORDER[i])) return i; return -1; };
  // A real picture can share the row with the meaning on an unfolded phone or a short landscape screen.
  const picturePair = matchMedia('(orientation:landscape) and (min-width:480px) and (max-height:460px), (min-width:520px) and (max-height:900px), (min-width:960px)');
  function tabSplit() {
    const card = view.querySelector('.review.open-card'); if (!card) return;
    const sp = card.querySelector(':scope > .tsplit');
    // Keep the layout hooks in sync when a picture is removed or restored (Safari 15.0).
    const illustrated = !!card.querySelector('.wpic');
    card.classList.toggle('illustrated', illustrated);
    const header = view.querySelector('.rhead');
    if (header) header.classList.toggle('illustrated', illustrated);
    const pair = picturePair.matches && illustrated;
    const split = TABLET_WIDE.matches || pair;
    if (split && !sp) {
      const parts = [...card.children].filter(x => splitRank(x) >= 0);
      const right = SPLIT_RIGHT[parts.some(x => x.matches('.wpic')) ? 1 : 0];
      if (!parts.some(x => x.matches(right) && (x.matches('.wpic, .pic-nudge') || x.textContent.trim()))) return;  // 详细 draws .ex-wrap even empty
      const s = document.createElement('div'); s.className = pair ? 'tsplit picture-pair' : 'tsplit';
      s.innerHTML = '<div class="tcol tl"></div><div class="tcol tr"></div>';
      card.insertBefore(s, parts[0]);
      parts.forEach(x => s.children[x.matches(right) ? 1 : 0].appendChild(x));
    } else if (!split && sp) tabUnsplit(card);
  }
  function tabUnsplit(card) {  // the phone's order (answerHTML), a part drawn since in its own place
    const sp = card.querySelector(':scope > .tsplit'); if (!sp) return;
    [...sp.querySelectorAll(':scope > .tcol > *')].map((x, k) => [splitRank(x), k, x]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).forEach(([, , x]) => card.insertBefore(x, sp));
    sp.remove();
  }
  // a part gone or come back after the split (a picture that did not load, 这张图不合适 and its 撤销, one opened from its
  // nudge): the columns drawn again from the phone's order, `put` first set in its place there; false: no answer showing
  function tabRe(put) {
    const card = view.querySelector('.review.open-card'); if (!card) return false;
    tabUnsplit(card);
    if (put) { const r = splitRank(put); card.insertBefore(put, [...card.children].find(x => splitRank(x) > r) || card.querySelector(':scope > .ractions')); }
    tabSplit(); return true;
  }
  // the word's card takes a tablet's whole width (99-zz-tablet.css); 练习, 词汇辨析 and the empty and done pages keep theirs
  function wideCard(on) { document.body.classList.toggle('wreview', on); }
  if (!tabSplit.on) {
    tabSplit.on = true;
    if (picturePair.addEventListener) picturePair.addEventListener('change', tabSplit); else picturePair.addListener(tabSplit);
    if (TABLET_WIDE.addEventListener) TABLET_WIDE.addEventListener('change', tabSplit); else if (TABLET_WIDE.addListener) TABLET_WIDE.addListener(tabSplit);
  }
  // Switching columns moves the same text nodes. Remember a character, not a Range
  // (moving the subtree would reset its endpoints) or an absolute scroll position.
  function readingBand(card) {
    return [Math.max(0, view.querySelector('.rhead').getBoundingClientRect().bottom + 6),
      card.querySelector('.ractions').getBoundingClientRect().top];
  }
  function readingPoint(card) {
    if (scrollY <= 0 || !sheetEl.hidden) return null;
    const [top, bottom] = readingBand(card);
    // At the scroll limit the last examples cannot be brought to the middle.
    const atEnd = scrollY + innerHeight >= document.documentElement.scrollHeight - 1;
    // A different font or line break can put the preferred point in the
    // space between examples. Try a nearby line before giving up the position.
    const texts = card.querySelectorAll('.mean-a, .ex .text');
    const center = (top + bottom) / 2;
    const target = atEnd ? top + (bottom - top) * 2 / 3 : center;
    for (const y of [target, target - 24, target + 24, ...(atEnd ? [center] : [])]) {
      if (y <= top || y >= bottom) continue;
      for (const text of texts) {
        const box = text.getBoundingClientRect();
        if (box.top > y || box.bottom < y) continue;
        const x = box.left + box.width / 2;
        const pos = document.caretPositionFromPoint ? document.caretPositionFromPoint(x, y) : null;
        const range = !pos && document.caretRangeFromPoint ? document.caretRangeFromPoint(x, y) : null;
        const node = pos ? pos.offsetNode : range && range.startContainer;
        if (node && node.nodeType === 3 && text.contains(node) && node.length) {
          return { node, offset: Math.min(node.length - 1, pos ? pos.offset : range.startOffset) };
        }
      }
    }
    return null;
  }
  function keepReading(card, point) {
    if (!point || !card.isConnected || !card.contains(point.node) || !sheetEl.hidden || card.classList.contains('out')) return;
    const { node, offset } = point;
    if (offset >= node.length) return;
    const range = document.createRange();
    range.setStart(node, offset); range.setEnd(node, offset + 1);
    const r = range.getBoundingClientRect(), [top, bottom] = readingBand(card);
    // Leave native anchoring alone if the line is still readable.
    if (r.height && (r.top < top || r.bottom > bottom)) window.scrollBy(0, (r.top + r.bottom - top - bottom) / 2);
  }
  if (!fitWords.on) {
    fitWords.on = true;
    const points = new WeakMap();
    let timer, frame, pending;
    function remember() {
      const card = view.querySelector('.review.open-card');
      if (card) points.set(card, readingPoint(card));
    }
    window.addEventListener('scroll', () => {
      if (timer || !document.body.classList.contains('wreview')) return;
      cancelAnimationFrame(frame); frame = requestAnimationFrame(remember);
    }, { passive: true });
    // A fresh user action during resize wins over the old reading position.
    for (const type of ['pointerdown', 'touchmove', 'wheel', 'keydown']) {
      window.addEventListener(type, () => { pending = null; }, { passive: true });
    }
    window.addEventListener('resize', () => {
      cancelAnimationFrame(frame);
      if (!timer) pending = view.querySelector('.review.open-card');
      clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        fitWords(view);
        if (pending) keepReading(pending, points.get(pending));
        pending = null;
        remember();
      }, 120);
    });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitWords(view)).catch(() => {});
  }
  // Keep the original action and its caller's busy guard alive until saved or the account changes.
  async function saveLearningAction(owner, path, body, host, canGrade = true, validate) {
    let retry;
    const changed = () => typeof OUTBOX !== 'undefined' && typeof OUTBOX.ownerChanged === 'function' && OUTBOX.ownerChanged(owner);
    try {
      while (owner === snapOwner()) {
        if (changed()) return null;
        try {
          if (validate) validate();
          const reply = await api(path, body);
          return owner === snapOwner() && !changed() ? { reply } : null;
        } catch (e) {
          if (owner !== snapOwner() || changed()) return null;
          if (e.network && canGrade) {
            if (owner === 'guest' && path === '/api/next/check') return { local: true };
            // Another tab may have answered during the request, including on a retry.
            const enqueue = () => {
              if (validate) validate(true);
              if (OUTBOX.push({ path, body }, owner)) return { local: true };
              return null;
            };
            const queued = validate ? await queueReadingAnswer(owner, body, enqueue) : enqueue();
            if (queued || owner !== snapOwner()) return queued;
          } else if (!retry || !(e.status >= 500)) throw e;
          if (!retry) {
            retry = document.createElement('div');
            retry.className = 'stack-s';
            retry.innerHTML = `<span role="alert" class="small">${zhEn('还无法确认是否保存。请留在本页，联网后点「重试保存」。', 'Save not confirmed. Stay on this page, reconnect and select Retry saving.')}</span>
              <button type="button" class="btn primary block" data-save-retry>${zhEn('重试保存', 'Retry saving')}</button>`;
            host.append(retry);
          }
          const button = retry.querySelector('button');
          button.disabled = false;
          if (button.isConnected) {
            button.focus();
            if (path === '/api/next/check' && innerHeight <= 400) {
              dismissOfflineNotice();
              retry.scrollIntoView({ block: 'center' });
            }
          }
          const retrying = await new Promise(resolve => {
            const finish = again => {
              button.disabled = true; button.onclick = null;
              removeEventListener('storage', onChange);
              resolve(again);
            };
            const onChange = event => {
              if (button.isConnected === false || (event.key === 'flow-snap' || event.key === 'flow-snap-epoch') && changed()) finish(false);
            };
            addEventListener('storage', onChange);
            button.onclick = () => finish(true);
          });
          if (!retrying) return null;
        }
      }
      return null;
    } finally { if (retry) retry.remove(); }
  }

  // Renderers can have different views of localStorage after an IDB lock changes
  // hands. Commit an opaque claim before touching the queue. Never store answers.
  function queueReadingAnswer(owner, body, enqueue) {
    return new Promise((resolve, reject) => {
      let db, tx, stamp, previous, following, settled = false;
      const timer = setTimeout(() => {
        if (tx) { try { tx.abort(); } catch (err) { /* already committed */ } }
        finish(null);
      }, 2000);
      function finish(value, error) {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        if (db) db.close();
        if (error) reject(error); else resolve(value);
      }
      // A rejected local write must not prevent the learner's explicit retry.
      function release(error) {
        try {
          tx = db.transaction('mutex', 'readwrite');
          tx.oncomplete = tx.onabort = () => finish(null, error);
          const store = tx.objectStore('mutex'), read = store.get(0);
          read.onsuccess = () => store.put((read.result || []).filter(x => x !== stamp), 0);
        } catch (err) { finish(null, error); }
      }
      function commit() {
        if (settled) return;
        if (owner !== snapOwner()) return release();
        try {
          const saved = enqueue();  // recheck the owner, round, and queue after the IDB commit
          if (saved) finish(saved); else release();
        } catch (err) { release(err); }
      }
      function claim() {
        try {
          tx = db.transaction('mutex', 'readwrite');
          tx.onabort = () => finish(null);
          const store = tx.objectStore('mutex'), read = store.get(0);
          read.onsuccess = () => {
            if (settled) return;
            const recent = read.result || [];
            if (recent.includes(stamp) || recent.includes(previous) || recent.includes(following)) {
              finish(null, Object.assign(new Error(zhEn('作答进度已变化，请重新打开材料后继续。',
                'Progress changed. Reopen the article to continue.')), { readingConflict: true }));
              return;
            }
            store.put([stamp, ...recent.slice(0, 31)], 0);
            tx.oncomplete = commit;
          };
        } catch (err) { finish(null); }
      }
      async function openQueue() {
        // Cover the minute boundary without retaining timestamps. An interrupted
        // reservation cannot strand the round indefinitely. Normal queue checks
        // still reject an existing answer after these short-lived claims expire.
        const minute = Math.floor(Date.now() / 60000);
        const fingerprint = async bucket => {
          const key = JSON.stringify([bucket, owner, body.pack, body.check_version, body.round_id, body.index]);
          const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(key));
          return Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, '0')).join('');
        };
        [stamp, previous, following] = await Promise.all([minute, minute - 1, minute + 1].map(fingerprint));
        if (settled) return;
        const open = indexedDB.open('flow-reading-queue', 1);
        open.onupgradeneeded = () => open.result.createObjectStore('mutex');
        open.onerror = open.onblocked = () => finish(null);
        open.onsuccess = () => {
          db = open.result;
          if (settled) db.close(); else claim();
        };
      }
      openQueue().catch(() => finish(null));
    });
  }

  // Shared by dictation and spelling. Exact forms only, paired with skills_service._DICT_SPELLING.
  const SPELLING_PAIRS = [
    ['centre', 'center'], ['centres', 'centers'], ['centred', 'centered'],
    ['centring', 'centering'], ['colour', 'color'], ['colours', 'colors'],
    ['coloured', 'colored'], ['colouring', 'coloring'], ['colourful', 'colorful'],
    ['colourless', 'colorless'], ['organise', 'organize'], ['organises', 'organizes'],
    ['organised', 'organized'], ['organising', 'organizing'], ['organisation', 'organization'],
    ['organisations', 'organizations'], ['travelling', 'traveling'], ['travelled', 'traveled'],
    ['traveller', 'traveler'], ['travellers', 'travelers'], ['favourite', 'favorite'],
    ['favourites', 'favorites'], ['behaviour', 'behavior'], ['behaviours', 'behaviors'],
    ['neighbour', 'neighbor'], ['neighbours', 'neighbors'], ['neighbourhood', 'neighborhood'],
    ['neighbourhoods', 'neighborhoods'], ['labour', 'labor'], ['honour', 'honor'],
    ['humour', 'humor'], ['flavour', 'flavor'], ['flavours', 'flavors'],
    ['recognise', 'recognize'], ['recognises', 'recognizes'], ['recognised', 'recognized'],
    ['recognising', 'recognizing'], ['analyse', 'analyze'], ['analysed', 'analyzed'],
    ['analysing', 'analyzing'], ['jewellery', 'jewelry'], ['pyjamas', 'pajamas'],
    ['cosy', 'cozy'], ['catalogue', 'catalog'], ['catalogues', 'catalogs'],
    ['realise', 'realize'], ['realises', 'realizes'], ['realised', 'realized'], ['realising', 'realizing'], ['realisation', 'realization'],
  ];
  const spellingKeys = new Map(SPELLING_PAIRS);
  const spellingAlternates = new Map(SPELLING_PAIRS);
  for (const [uk, us] of SPELLING_PAIRS) spellingAlternates.set(us, uk);
  function spellingKey(word) {
    const lower = word.toLowerCase();
    return spellingKeys.get(lower) || lower;
  }
  // 拼写的评分 (A0 12-15, B2.md 第 2 节发现 7): right (either spelling of a pair) is good; written but wrong is hard, not again —
  // not spelling a word is not forgetting what it means (S≥21 words are asked this way, and again would drop S from about
  // 25 days to 2); nothing written (不会) stays again. Until P04 gives spelling its own curve.
  function spellRating(got, want) { return !got ? 'again' : spellingKey(got) === spellingKey(want) ? 'good' : 'hard'; }
  function spellCuePattern(c, inflect) {
    // Also hide accepted alternatives in examples and definitions, without changing the saved card.
    const examples = c.examples || [];
    const aliases = [c.text, ...examples.map(e => e && e.form)]
      .filter(w => typeof w === 'string').map(w => spellingAlternates.get(w.trim().toLowerCase())).filter(Boolean);
    return cuePattern(aliases.length ? { ...c, examples: [...examples, ...aliases.map(form => ({ form }))] } : c, inflect);
  }

  async function reviewView(goOn, part) {
    if (!S.user) return needLogin('登录后才能复习。');
    document.body.classList.add('reviewing');
    const other = part === 'other', CACHE = other ? 'flow-next-review-other' : 'flow-next-review-cache';
    // this page's address: a learner who leaves while an answer is being saved gets nothing drawn over the next page
    const HERE = location.hash;
    const R = '/api/next/review' + (other ? '?part=other' : goOn ? '?more=1' : '');
    const NAME = other ? '复习错题和句型' : '复习单词';
    const seenOld = !!(load('flow-next-review-cache') || load('flow-next-swipe-tip'));  // this device reviewed before (the cache is saved just below)
    let first, offline = false;
    try { await OUTBOX.flush(); first = await api(R); save(CACHE, { at: Date.now(), q: first }); if (!other) wordCounts(first); }
    catch (e) {
      const cached = load(CACHE);
      if (!e.network || !cached || Date.now() - cached.at > 2 * 86400000) throw e;
      const done = new Set(OUTBOX.list().filter(x => x.path === '/api/next/review').map(x => x.body.id)); offline = true;
      first = { ...cached.q, items: cached.q.items.filter(x => !done.has(x.id)) };
    }
    if (offline) toast('现在没有网络：先用缓存的复习，联网后自动同步');
    // the file each word will play (CLIP.wordSrc: its own small clip on an iPhone or iPad, its sprite elsewhere)
    prefetchAudio(first.items.flatMap(x => [CLIP.wordSrc(x), ...(x.examples || []).filter(e => e.audio).map(e => `/audio/${S.voice}/${encodeURIComponent(e.pack)}.json?v=${e.audio}`)]));
    const lacking = first.items.filter(x => x.kind === 'word' && !(x.examples || []).length).map(x => x.text.toLowerCase()).slice(0, 8);
    if (lacking.length && !offline) api('/api/next/vocab/examples', { words: lacking, request_id: sameRid('ve', lacking) }).then(r => {
      Object.entries(r.examples || {}).forEach(([w, ex]) => items.forEach(x => { if (x.text.toLowerCase() === w && !(x.examples || []).length) x.examples = ex; }));
    }).catch(() => {});
    const items = first.items.slice(), seen = new Set(items.map(x => x.id));
    let i = 0, doneN = 0, left = first; const tally = { again: 0, hard: 0, good: 0, easy: 0, known: 0 };
    // End-of-round counts only. Each retry has its own mode; a spelling miss may return as recognition.
    const selfRated = { total: 0, recalled: 0 }, spelling = { total: 0, correct: 0 };
    function countAnswer(mode, rating, delta) {
      if (mode === 'spell') {
        spelling.total += delta;
        if (rating === 'good') spelling.correct += delta;
      } else if (['recognize', 'recall', 'cloze'].includes(mode)) {
        selfRated.total += delta;
        if (rating === 'good' || rating === 'easy') selfRated.recalled += delta;
      }
    }
    const OUTCOME = { passed: '过关！这张错题卡完成了，不会再出现', reread: '这题先放下：回原文把那一段再读一遍更有用', later: '后天带着原文再做一次',
      tomorrow: '今天先到这儿，明天再见它', 'once-more': '答对了，下次再换一道题确认一次' };
    // Progress counts cards, not answers: a card shown again to consolidate it does not grow the total.
    const uniq = new Set(items.map(x => x.id)), doneIds = new Set();
    // The cards whose latest answer this round was 忘了 → true when they come back tomorrow (missed twice today, the server's
    // 'tomorrow'), false when later today (a review card's relearning step is ten minutes): the end page says which, so it
    // agrees with 「明天大约复习 N 个」 (vocab forecast[1]). A card forgotten and then remembered in the round is not one of them.
    const missed = new Map(), tmr0 = () => (Math.floor((Date.now() / 1000 + 28800) / 86400) + 1) * 86400 - 28800;  // tomorrow 0:00, UTC+8 (nx.TZ)
    // How long the rest will take, from this session's own pace (about 9 seconds a card until there is one).
    const started = Date.now(); let spent = 0;
    const eta = () => { const rest = uniq.size - doneIds.size; if (rest < 3) return ''; const per = doneN ? spent / doneN : 9000; return ` · 约 ${Math.max(1, Math.round(rest * per / 60000))} 分钟`; };
    // A full batch of the most urgent 40 out of more: said as such (先做 40 个（还有 N 个）), with a place to stop after it.
    const batchN = first.batch || 40, beyond = Math.max(0, (first.due || 0) + (first.new || 0) - first.items.length);
    const pos = () => c.repeat ? '再巩固一次' : `${beyond ? `先做 ${uniq.size} 个（还有 ${beyond} 个） · ` : ''}${Math.min(uniq.size, doneIds.size + 1)} / ${uniq.size}${c.source === 'book' && c.state === 'new' ? ' · 新词' : ''}${eta()}`;
    const foot = () => `<p class="muted tiny tc rfoot">${pos()}</p>`;
    // The buttons at the bottom, in one place on both sides of the card (the user, 2026-11-25: 「把操作的按钮全都放在底部」;
    // AnkiDroid and AnkiMobile keep them there): what is above scrolls when the answer is long, they stay (80-flat.css).
    const actions = (html, over) => `<div class="ractions">${over || ''}${html}${foot()}</div>`;
    // the word itself plays too (like the speaker beside its phonetics); a tap on it answers nothing
    const sayBtn = (label, big) => `<button class="icon-btn ${big ? 'big' : 'say-btn'}" id="sayW" type="button" aria-label="${label}（AI 朗读）">${ICON.speak}</button>`;
    // the word's own letters play it (not the whole row: a tap beside it is a tap on the card, 「点哪儿都行」)
    const wordHTML = (cls) => `<div class="review-term"><div class="wordbig${cls || ''}"><span class="tapsay">${esc(c.text)}</span></div><div class="ph">${phHTML(c.phonetic)}${sayBtn('播放读音')}</div></div>`;
    let undo = null;  // the latest rating, while it can be taken back (撤销)
    // the answer shown and not yet rated: 撤销 turns the card back (a slip on the front, a tap or a button, sent nothing)
    let peek = null;
    // 太简单 (语流 B9, A0): a small button at the top right on both sides of a word card, out of the three parts' way;
    // the card leaves at once, 撤销 for six seconds at the bottom
    // voice: this side plays the word (or its examples) — 「读音由 AI 合成」, one grey line under the progress bar (aiVoiceNote)
    // .rhead: the two lines stay under the top bar while the card scrolls (80-flat.css), as the buttons stay at the bottom
    // 「AI合成」 by the speaker beside the phonetics when the card has one (by the sound, not under 结束);
    // the line under the bar keeps it on a card without (examples only) and keeps 太简单
    const voiceByPh = () => { const v = view.querySelector('.rsub .rvoice'), ph = view.querySelector('.review .ph'); if (!v || !ph) return;
      const rs = v.parentElement; ph.appendChild(v); if (!rs.querySelector('button')) rs.remove(); };
    const top = voice => { requestAnimationFrame(voiceByPh); return topHTML(voice); };
    const topHTML = voice => `<h1 class="sr-only">${NAME}</h1><div class="rhead"><div class="rtop"><a class="link small hit44" href="#/cards">结束</a><div class="bar-progress"><i id="rp"></i></div>${peek ? '<button class="link small undo" id="undo" type="button" aria-label="撤销：回到这一张的正面">↶ 撤销</button>' : undo ? `<button class="link small undo" id="undo" type="button" aria-label="撤销上一张：${esc(undo.c.text)}">↶ 撤销</button>` : '<button class="link small undo" id="undo" type="button" disabled aria-label="撤销（还没有可撤销的）">↶ 撤销</button>'}${viewBtn()}</div>${sub(voice)}</div>`;
    // the line under the bar (B9, 2026-11-26: the top bar is 结束 · 进度条 · 撤销 · 简|详 only, so the bar keeps its width):
    // 「读音由 AI 合成」 on the left, a grey 「太简单」 on the right for a word to recall
    const sub = voice => { const easy = c && c.kind === 'word' && !['fix', 'question', 'sound'].includes(c.mode);
      const vn = voice ? aiVoiceNote('读音由 AI 合成', 'p', 'rvoice') : '';  // '' while AI marks are off (00-head.js): no empty line
      return vn || easy ? `<div class="rsub">${vn || '<span></span>'}${easy ? '<button class="link small easy-btn" id="easyBtn" type="button" aria-label="太简单，以后不用再背">太简单</button>' : ''}</div>` : ''; };
    const badge = res => { if (!other && res && res.due != null) tabCount('dueBadge', res.due + res.new, '单词'); };  // 02-shell.js
    // Touch: swipe the card right for "I know it" (or the main button), left for "I don't".
    let swipe = null;
    const onSwipe = (right, left2) => { swipe = { right, left: left2 }; };
    if (!items.length) {
      document.body.classList.remove('reviewing');
      wideCard(false); view.innerHTML = `<div class="empty"><div class="big">✓</div><p>${other ? '现在没有要复习的错题和句型。' : '现在没有要复习的单词。'}</p><div class="row center">${other ? '<a class="btn" href="#/practice">练习</a>' : '<a class="btn" href="#/cards">单词</a>'}<a class="btn primary" href="#/">回到今日</a></div></div>`; return;
    }
    let c, t0, claim, shownMode, wrongHere = false, picShown = null;  // wrongHere: wrong on this card (不认识, or a spelling not right), for picNudgeHTML
    // picShown: the back drew this card's picture or animation (1) or not (0), sent with the rating (有图 / 无图对照, 内测版)
    const bar = () => {
      fitWords(view);
      const rp = document.getElementById('rp'); if (rp) rp.style.width = (doneIds.size / Math.max(1, uniq.size) * 100) + '%';
      const u = document.getElementById('undo'); if (u) u.onclick = takeBack;
      const eb = document.getElementById('easyBtn'); if (eb) eb.onclick = () => known();
      document.querySelectorAll('#vmode [data-v]').forEach(x => { x.onclick = () => { if ((x.dataset.v === 'detailed') !== detailed()) flipView(); }; });
    };
    // a keyboard on a touch screen (an iPad's Magic Keyboard, a Bluetooth one): its first key shows the keys on the
    // buttons from then on, on this device (html.kbd, 99-zz-tablet.css); a phone or an iPad without one never sees them
    const kbd = () => { if (!TOUCH || document.documentElement.classList.contains('kbd')) return; document.documentElement.classList.add('kbd'); try { localStorage.setItem('flow-kbd', '1'); } catch (e) { /* private mode */ } };
    try { if (TOUCH && localStorage.getItem('flow-kbd') === '1') document.documentElement.classList.add('kbd'); } catch (e) { /* private mode */ }
    const keys = map => { document.onkeydown = e => { if (!sheetEl.hidden || e.metaKey || e.ctrlKey || e.altKey) return; if (e.target.matches && e.target.matches('input,textarea')) { if (e.key === 'Enter' && map.Enter && ['spellIn', 'fixIn'].includes(e.target.id)) { e.preventDefault(); map.Enter(); } return; } const f = map[e.key] || map[e.key.toLowerCase()]; if (f) { e.preventDefault(); kbd(); f(); } }; };
    // the key under each of the three buttons, by place (← · ↓ · →, as KNOW.keys): with a mouse always; on a tablet drawn
    // and shown once a keyboard has been used there (kbd above); never on a phone
    const keyHint = k => !TOUCH ? `<small>${['←', '↓', '→'][k]}</small>` : TABLET.matches ? `<small class="kh" aria-hidden="true">${['←', '↓', '→'][k]}</small>` : '';
    swipeOn(() => swipe);
    // the swipe tip, once; where the zones' first-time guide comes it says this too
    // once per account (08-tips.js: put away on another device, or by seeing the 新手引导 through, it is not said again)
    if (TOUCH && tipSeen('swipe-tip', 'flow-next-swipe-tip') === false && !(KNOW.tap() && (tipSeen('review-zones', 'flow-tap-guide') === false || TABLET.matches && tipSeen('review-zones-tablet', 'flow-tap-guide-tablet') === false))) { TIPS.mark('swipe-tip'); setTimeout(() => toast(KNOW.side() === 'right' ? '小技巧：右滑「认识」，左滑「不认识」' : '小技巧：左滑「认识」，右滑「不认识」'), 600); }
    // A saved sentence pattern: the frame's fixed words become gaps in its example, so the front does not give it away.
    const frameCloze = (example, frame) => {
      const fixed = (frame.match(/[A-Za-z']+/g) || []).filter(w => !/^(A|B|C|sb|sth|do|doing|done|adj|n|v|X|Y)$/.test(w)).map(w => w.toLowerCase());
      const words = /[A-Za-z']+/g;
      let k = 0, complete = false, end = 0, html = '', match;
      while ((match = words.exec(example))) {
        if (match[0].toLowerCase() !== fixed[k]) continue;
        html += esc(example.slice(end, match.index)) + cueGap(match[0]);
        end = words.lastIndex;
        if (++k === fixed.length) { complete = true; k = 0; }
      }
      return complete ? html + esc(example.slice(end)) : '';
    };
    const meaningHTML = x => x.meaning ? `<div class="mean-q" data-zh>${definitionHTML(x, meanAiHTML(x, true))}</div>` : '';

    // Mistakes come back on the forgetting curve too: answer the question again, fix the phrase, say the sound.
    function mistakeAsk() {
      const ex = c.extra || {}, src = ex.exam ? '考试练习' : { reading: '理解题', writing: '写作', speaking: '口语', translation: '翻译', pronunciation: '发音', vocabulary: '词汇辨析', grammar: '语法' }[c.skill] || '错题';
      const tag = `<span class="pill amber rtag">错题 · ${esc(src)}</span>`;
      let body = '';
      if (c.mode === 'question' && c.variant) {
        // A grammar mistake comes back as a different question on the same point: the rule is practised, not one answer.
        const v = c.variant;
        body = `${tag}<div class="tiny muted">${v.kind === 'word' ? '同一组易混词，换一道题：' + esc(c.text) : '同一个语法点，换一道题' + (c.node ? '：' + esc(c.node.title) : '')}</div><div class="prompt-q">${esc(v.prompt)}</div>
          <div class="qopts">${v.options.map((o, k) => `<button class="qopt" data-o="${v.map ? v.map[k] : k}">${esc(o)}</button>`).join('')}</div>`;
      } else if (c.mode === 'question') {
        // A reading question comes back with its part of the text: it is answered by reading, not by remembering.
        // Its options come in an order of their own (optionOrder, 5.11); data-o is still the option's own number.
        const opts = ex.options || [], ps = c.passage;
        body = `${tag}${ps ? `<div class="passage-q"><div class="tiny muted">原文片段${ps.title ? ' · ' + esc(ps.title) : ''}</div><p class="ptext" id="ptext">${ps.start ? '… ' : ''}${esc(ps.text)}${ps.end ? ' …' : ''}</p></div>` : ''}
          <div class="prompt-q">${esc(c.text)}</div>${c.updated ? `<div class="tiny muted">${zhEn('题目已更新：选项的说法改过，答案没变', 'Question updated: options reworded, same answer')}</div>` : ''}<div class="qopts">${optionOrder('mistake:' + (c.pack || '') + ':' + c.text, opts.length).map(k => `<button class="qopt" data-o="${k}">${esc(opts[k])}</button>`).join('')}</div>`;
      } else if (c.mode === 'fix' && c.again) {
        // 错题换语境再考 (内测版): the same rule in a sentence not seen before, so the rule is recalled, not one line.
        const a = c.again, zh = a.kind === 'zh';
        body = `${tag}<div class="muted small">${zh ? '换个句子考一次：用英语写出来' : '换个句子考一次：填空'}</div><div class="prompt-q"${zh ? ' data-zh' : ' lang="en"'}>${esc(a.prompt)}</div>
          ${c.node ? `<div>${nodeChip({ id: c.node.id, title: c.node.title, status: 'watch' })}</div>` : ''}
          <input id="fixIn" class="spell" lang="en" enterkeyhint="done" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="${zh ? '整句英文' : '空格里填什么？'}">
          <div class="row center"><button class="btn primary" id="fixGo">确定</button><button class="btn ghost" id="fixNo">想不起来</button></div>`;
      } else if (c.mode === 'fix') {
        // Just the sentence the mistake was in (older cards kept the whole paragraph), with the wrong part underlined.
        const sent = c.context && ex.from ? (splitSentences(c.context).find(x => x.toLowerCase().includes(ex.from.toLowerCase())) || '') : '';
        const ctx = sent ? highlight(sent, ex.from) : '';
        body = `${tag}<div class="muted small">上次这样写：</div><div class="cloze fixq">${ctx || `<mark>${esc(ex.from || '')}</mark>`}</div>
          ${c.node ? `<div>${nodeChip({ id: c.node.id, title: c.node.title, status: 'watch' })}</div>` : ''}
          <input id="fixIn" class="spell" lang="en" enterkeyhint="done" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder="划线部分应该怎么写？">
          <div class="row center"><button class="btn primary" id="fixGo">确定</button><button class="btn ghost" id="fixNo">想不起来</button></div>`;
      } else {
        body = `${tag}<div class="wordbig">${esc(c.text)}</div><div class="row center">${sayBtn('听', true)}</div>
          ${c.meaning ? `<div class="mean-q small" data-zh>${meanAiHTML(c)}</div>` : ''}
          <div class="row center">${recBtn('sndMic', '读一遍', true)}<span class="muted tiny" id="sndOut">${S.user ? '点录音键读一遍，AI 听你读得准不准' : ''}</span></div>
          ${actions(`<div class="choice">${KNOW.order([['读准了', 'good', 'good'], ['还不稳', '', 'hard'], ['不会读', 'again', 'again']]).map(([t, cls, r]) => `<button class="${cls}" data-self="${r}">${t}</button>`).join('')}</div>`)}`;
      }
      // A question or a sentence to fix has no word to put in the middle of the screen: it starts at the top.
      wideCard(false); view.innerHTML = `${top(c.mode === 'sound')}<div class="review enter${c.mode === 'sound' ? '' : ' q'}">${body}${c.mode === 'sound' ? '' : foot()}</div>`;
      bar(); swipe = null;
      const after = (r, html) => {
        const ms = Date.now() - t0;
        view.querySelector('.review').insertAdjacentHTML('beforeend', `<div class="stack-s enter">${html}<div class="row center"><button class="btn primary" id="go">下一个</button></div>${fromLine(c)}</div>`);  // 来自 … › (练习记录)
        document.getElementById('go').onclick = () => rate(r, ms); keys({ Enter: () => rate(r, ms), ' ': () => rate(r, ms) });
      };
      if (c.mode === 'question' && c.variant) {
        view.querySelectorAll('[data-o]').forEach(b => b.onclick = async () => {
          view.querySelectorAll('[data-o]').forEach(x => { x.disabled = true; });
          let r;
          if (c.variant.kind === 'word') {  // a word group: checked here, the answer recorded for the group's progress
            r = { correct: Number(b.dataset.o) === c.variant.answer, answer: c.variant.answer, explanation: c.variant.explanation };
            api('/api/next/words/confuse/answer', { item: c.variant.id, correct: r.correct, from: 'review' }).catch(() => {});
          } else {
            try { r = await api('/api/next/node/answer', { question: c.variant.id, choice: Number(b.dataset.o), from: 'review', assisted: false }); }
            catch (e) { toast(e.message); view.querySelectorAll('[data-o]').forEach(x => { x.disabled = false; }); return; }
          }
          view.querySelectorAll('[data-o]').forEach(x => { if (Number(x.dataset.o) === r.answer) x.classList.add('right'); });
          if (!r.correct) b.classList.add('wrong');
          after(r.correct ? 'good' : 'again', `<div class="${r.correct ? 'ok' : 'bad'}">${r.correct ? '✓ 换了一道题也答对了' : '这题没答对'}</div><div class="small" data-zh>${esc(r.explanation || '')}</div>
            ${!r.correct && c.variant.kind === 'word' ? `<div class="tiny muted" data-zh>${esc(c.meaning || '')}</div>` : ''}
            ${!r.correct && c.node ? `<a class="link small" href="#/graph/${encodeURIComponent(c.node.id)}">回到「${esc(c.node.title)}」看一遍讲解 →</a>` : ''}`);
        });
        keys({ 1: () => view.querySelector('.qopt:nth-child(1)').click(), 2: () => view.querySelector('.qopt:nth-child(2)').click(), 3: () => view.querySelector('.qopt:nth-child(3)').click(), 4: () => view.querySelector('.qopt:nth-child(4)').click() });
      } else if (c.mode === 'question') {
        view.querySelectorAll('[data-o]').forEach(b => b.onclick = () => {
          const k = Number(b.dataset.o), ok = k === ex.answer, ps = c.passage;
          view.querySelectorAll('[data-o]').forEach(x => { x.disabled = true; if (Number(x.dataset.o) === ex.answer) x.classList.add('right'); });
          if (!ok) b.classList.add('wrong');
          const pt = document.getElementById('ptext'); if (pt && ps && ps.evidence) pt.innerHTML = (ps.start ? '… ' : '') + highlight(ps.text, ps.evidence) + (ps.end ? ' …' : '');
          after(ok ? 'good' : 'again', `<div class="${ok ? 'ok' : 'bad'}">${ok ? '✓ 这次答对了，这道题过关' : '还是没答对'}</div>${ex.evidence && !(pt && ps) ? `<div class="small"><span class="muted">原文依据：</span>${esc(ex.evidence)}</div>` : ''}
            ${!ok && c.pack ? `<a class="link small" href="#/m/${encodeURIComponent(c.pack)}/read">回原文把这一段再读一遍 →</a>` : ''}`);
        });
        keys({ 1: () => view.querySelector('[data-o="0"]').click(), 2: () => view.querySelector('[data-o="1"]').click(), 3: () => view.querySelector('[data-o="2"]').click(), 4: () => view.querySelector('[data-o="3"]').click() });
      } else if (c.mode === 'fix') {
        const inp = document.getElementById('fixIn'); setTimeout(() => inp.focus(), 50);
        // ’ as a phone types it is the ' of the answer; figures count ("at 7" is not "at 8")
        const norm = s => s.toLowerCase().replace(/[‘’]/g, "'").replace(/[^a-z0-9' ]+/g, ' ').replace(/\s+/g, ' ').trim();
        const a = c.again, want = a ? a.answer : c.text;
        // a gap may be answered with its word or with the whole sentence
        const wanted = a && a.kind === 'cloze' ? [want, a.prompt.replace(/_{3,}(?:\s*[(（][^)）]*[)）])?/, () => want)] : [want];
        // after a new sentence: the mistake it came from, so the rule is seen beside both
        const was = a && ex.from ? `<div class="small muted">上次的错：<s>${esc(ex.from)}</s> → ${esc(c.text)}</div>` : '';
        const done = v => {
          view.querySelectorAll('#fixGo,#fixNo').forEach(b => b.remove()); inp.disabled = true;
          const ok = !!v && wanted.some(w => norm(v) === norm(w));
          if (ok || !v) return after(ok ? 'good' : 'again', `<div class="${ok ? 'ok' : 'bad'}">${ok ? (a ? '✓ 换了一句也写对了' : '✓ 改对了') : '应该是'}：<b>${esc(want)}</b></div>${was}${c.meaning ? `<div class="small" data-zh>${meanAiHTML(c)}</div>` : ''}`);
          // Not the same words: often a correct other wording. The learner compares and decides; no loop over one word.
          const ms = Date.now() - t0;
          keys({});  // asked once: Enter again must not add the block twice, and presses the button it is on
          view.querySelector('.review').insertAdjacentHTML('beforeend', `<div class="stack-s enter"><div class="small"><span class="muted">你写的：</span>${esc(v)}</div>
            <div class="small"><span class="muted">${a ? '参考答案：' : '参考改法：'}</span><b>${esc(want)}</b></div>${was}${c.meaning ? `<div class="small muted" data-zh>${meanAiHTML(c)}</div>` : ''}
            <div class="row center"><button class="btn" id="fixSame">我写的也对</button><button class="btn primary" id="fixMiss">没写对，记下了</button></div>${fromLine(c)}</div>`);
          document.getElementById('fixSame').onclick = () => rate('good', ms); document.getElementById('fixMiss').onclick = () => rate('again', ms);
        };
        document.getElementById('fixGo').onclick = () => done(inp.value.trim());
        document.getElementById('fixNo').onclick = () => done('');
        keys({ Enter: () => done(inp.value.trim()) });
      } else {
        document.getElementById('sayW').onclick = () => CLIP.word(c); CLIP.word(c);
        const mic = document.getElementById('sndMic'), out = document.getElementById('sndOut');
        mic.onclick = () => MIC.toggle(mic, 4, async blob => {
          out.innerHTML = '<span class="spin"></span>';
          try { const audio = await MIC.payload(blob), x = (await api('/api/next/say', { text: c.text, audio, request_id: sameRid('sy', [c.text, audio]) })).result; out.innerHTML = aiTag() + ' ' + (x.ok ? '<span class="ok-mark">✓ 这次读准了</span>' : `<span class="bad-mark">AI 听成了「${esc(x.heard || '?')}」</span><div class="tiny muted">${esc(x.tip || x.note || '')}</div>`) + (x.tentative ? '<div class="tiny muted">AI 的判断只作参考，不会进错题本</div>' : ''); }
          catch (e) { out.textContent = e.message; }
        });
        view.querySelectorAll('[data-self]').forEach(b => b.onclick = () => rate(b.dataset.self, Date.now() - t0));
        onSwipe(...KNOW.swipe(() => rate('good', Date.now() - t0), () => rate('again', Date.now() - t0)));
      }
    }
    function ask(quiet) {
      if (location.hash !== HERE) return;
      if (i >= items.length) return more();
      c = items[i]; claim = null; wrongHere = false; picShown = null; t0 = Date.now(); view.onclick = view.onpointerdown = null;
      picWarm(items.slice(i, i + 6));  // this card's picture and the next five's, before their backs are shown
      shownMode = c.mode;
      if (['fix', 'question', 'sound'].includes(c.mode)) return mistakeAsk();
      const pattern = c.kind !== 'word' && /^句型｜例：/.test(c.meaning || '');
      const re = c.mode === 'recognize' || pattern ? null : c.mode === 'spell' ? spellCuePattern(c) : cuePattern(c);
      const sent = pattern ? frameCloze(c.meaning.replace(/^句型｜例：/, ''), c.text) : cueSentence(c, re);
      const enRe = re && c.kind === 'word' ? (c.mode === 'spell' ? spellCuePattern(c, true) : cuePattern(c, true)) : re;
      const cue = cueGloss(c, re, enRe);
      if (!sent && (c.mode === 'recall' || c.mode === 'cloze')) {
        const lang = definitionLang(), en = !cue.meaning_held && cue.meaning_en;
        const gloss = !en || lang === 'zh' ? cue.meaning : lang === 'both' ? cue.meaning + en : en;
        shownMode = !pattern && cue.meaning && /[^_\s]/.test(gloss) ? 'recall' : 'recognize';
      }
      const m = shownMode;
      let body = '', choices = '';
      if (m === 'recognize') {
        body = wordHTML(c.kind === 'word' ? '' : ' phrase') + (detailed() ? `<div class="detail-line">${esc(metaLine())}</div>` : '');
        choices = ['认识', '模糊', '不认识'];
      } else if (m === 'spell') {
        body = `<div class="muted small">听发音，拼出这个词</div><div class="row center">${sayBtn('再听一次', true)}</div>${meaningHTML(cue)}
          ${sent ? `<div class="cloze">${sent}</div>` : ''}
          <input id="spellIn" class="spell" lang="en" enterkeyhint="done" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" aria-label="拼写" placeholder="输入单词">`;
      } else if (pattern) {
        body = `<div class="hint">回忆这个句型${aiUpto(c) ? ' ' + aiTag() : ''}</div><div class="cloze">${sent}</div>`;
        choices = ['想起来了', '有点模糊', '想不起来'];
      } else {
        body = `${meaningHTML(cue) || '<div class="hint">回忆这个表达</div>'}${sent ? `<div class="cloze">${sent}</div>` : `<div class="cloze"><span class="gap">？</span></div>`}
          ${c.kind === 'word' && c.text.length > 1 ? `<div class="muted tiny">首字母 ${esc(c.text[0])} · ${c.text.length} 个字母</div>` : ''}`;
        choices = ['想起来了', '有点模糊', '想不起来'];
      }
      wideCard(true); view.innerHTML = `${top(m === 'recognize' || m === 'spell')}<div class="review enter">${body}
        ${m === 'spell' ? `<div class="row center"><button class="btn primary" id="check">确定</button><button class="btn ghost" id="giveup">不会</button></div>${foot()}`
          : actions(`<div class="choice">${KNOW.order(choices.map((t, k) => [t, ['good', '', 'again'][k], ['know', 'fuzzy', 'forgot'][k]])).map(([t, cls, how], k) => `<button class="${cls}" data-claim="${how}">${t}${keyHint(k)}</button>`).join('')}</div>`)}</div>`;
      // 「认识」 moved to the right (2026-11-25): said once to those who reviewed before, so a habit does not answer wrong
      if (m !== 'spell' && first.veteran && seenOld && KNOW.side() === 'right' && tipSeen('know-side', 'flow-know-tip') === false) {
        (view.querySelector('.review .review-term') || view.querySelector('.review')).insertAdjacentHTML(view.querySelector('.review .review-term') ? 'afterend' : 'afterbegin', `<div class="know-tip" id="knowTip" role="note"><span class="small">「认识」换到右边了，想换回去：我的 → 使用习惯</span><button class="btn small" type="button" id="knowTipOk">知道了</button></div>`);
        document.getElementById('knowTipOk').onclick = () => { TIPS.mark('know-side'); const t = document.getElementById('knowTip'); if (t) t.remove(); };
      }
      bar(); swipe = null;
      sayable();
      if (!quiet && (m === 'recognize' || m === 'spell')) CLIP.word(c);
      if (m === 'spell') {
        const inp = document.getElementById('spellIn'); setTimeout(() => inp.focus(), 50);
        const check = () => { const v = inp.value.trim(); if (!v) return; spellResult(v); };
        document.getElementById('check').onclick = check; document.getElementById('giveup').onclick = () => spellResult('');
        keys({ Enter: check });
      } else {
        view.querySelectorAll('[data-claim]').forEach(b => b.onclick = () => reveal(b.dataset.claim));
        const fronts = [...view.querySelectorAll('[data-claim]')].map(b => () => reveal(b.dataset.claim));
        keys({ ...KNOW.keys(fronts), ArrowDown: fronts[1], ' ': fronts[1], e: () => c.kind === 'word' && known() });  // ← 不会 · ↓ or space 模糊 · → 会 (by place) · E 太简单
        if (KNOW.tap()) tapZones([...view.querySelectorAll('.ractions [data-claim]')]);
        onSwipe(...KNOW.swipe(() => reveal('know'), () => reveal('forgot')));
      }
    }
    // One rule on every side of the card (the owner, 2026-11-26: 「一以贯之的用户操作习惯，不要反直觉」): the page is the
    // buttons below it, part for part — three on the front (不会 · 模糊 · 会), two on the back (记错了 · 没错), and when the
    // back has one button the whole page is it (下一个). 「认识」's side (KNOW) sets which end is which, for taps, swipes and
    // keys alike. What can be tapped (the word, a speaker, 再看, 撤销, links, the top line) does its own thing first; a
    // finger that moved, a swipe just done, or a tap in the first moment after the card turned (a double tap) answers nothing.
    // the button the tapped part stands for lights up for a moment, with its word (不认识, 模糊, 认识 …): an answer is seen
    // to be taken. Over the button, not over the part: the card under it changes at once (the front turns), so a flash the
    // part's size stood over the answer as a dark panel (the owner's Mac, 2026-11-28, 「worthy」); the buttons stay where
    // they are on both sides (80-flat.css), so the flash stays on the one that was taken
    function flash(btn) {
      document.querySelectorAll('.zone-flash').forEach(x => x.remove());
      const f = document.createElement('div'), tone = btn.classList.contains('good') ? 'good' : btn.classList.contains('again') ? 'again' : 'mid', r = btn.getBoundingClientRect();
      if (!r.width || r.bottom <= 0 || r.top >= innerHeight) return;
      f.className = 'zone-flash ' + tone; f.textContent = btn.firstChild.textContent.replace(/，.*$/, ''); f.setAttribute('aria-hidden', 'true');
      Object.assign(f.style, { left: r.left + 'px', width: r.width + 'px', top: r.top + 'px', height: r.height + 'px' });
      document.body.appendChild(f); setTimeout(() => f.remove(), REDUCED ? 250 : 520);
    }
    // on a tablet the part itself lights up too, softly and the whole height between the lines on top and the buttons:
    // the side the thumb took is seen to be that answer, not only the button far below it. Only while a finger is on it
    // (the owner on an iPad, 12-09: 「平板左右都不要显示这种条条，很有压迫感……现在点下去显示判别区域是没问题的」): nothing
    // marks the sides before; the part under the finger lights up the moment it is down and fades when it lifts, and a
    // finger that moves (a scroll, a swipe) takes it away at once. B8 12-09: drawn under the words (they stay clear), soft,
    // and the button below it pressed with it (.zone-on), so the finger's place and the button line up
    function partEl(card, k, n, btn) {
      const r = card.getBoundingClientRect(), hd = view.querySelector('.rhead'), ra = card.querySelector('.ractions');
      const top = Math.max(r.top, hd ? hd.getBoundingClientRect().bottom : 0), bottom = Math.min(innerHeight, ra ? ra.getBoundingClientRect().top : r.bottom);
      if (bottom - top < 40) return null;
      document.querySelectorAll('.zone-part').forEach(x => x.remove());
      document.querySelectorAll('.zone-on').forEach(x => x.classList.remove('zone-on'));
      const f = document.createElement('div'), tone = btn.classList.contains('good') ? 'good' : btn.classList.contains('again') ? 'again' : 'mid';
      f.className = 'zone-part on ' + tone; f.setAttribute('aria-hidden', 'true'); f.dataset.k = k;
      Object.assign(f.style, { left: (r.left + r.width * k / n) + 'px', width: (r.width / n) + 'px', top: top + 'px', height: (bottom - top) + 'px' });
      document.body.appendChild(f); btn.classList.add('zone-on'); f.btn = btn; return f;
    }
    // lit (.on) → fading out (99-zz-tablet.css), then gone; fast: gone at once
    function partOff(f, fast) {
      if (!f || !f.isConnected) return;
      if (f.btn) f.btn.classList.remove('zone-on');  // the finger is off: the button is let go at once
      if (fast) { f.remove(); return; }
      if (REDUCED) { setTimeout(() => f.remove(), 200); return; }  // no fading: lit a moment longer, then gone
      getComputedStyle(f).opacity;  // its lit state drawn first, so a tap as short as a frame still fades
      f.classList.remove('on'); setTimeout(() => f.remove(), 420);
    }
    let turned = 0;
    function tapZones(btns, back) {
      if (!btns.length) return;
      const card = view.querySelector('.review'); if (!card) return;
      card.classList.add('zoned'); turned = Date.now();  // a new card or a turned one: the next 600 ms are not an answer
      // 平板 (the owner 12-09: 「点右边就是没错，点左边就是记错了」): the card is the whole width, so its thirds reach the
      // screen's edges, where the thumbs are. Nothing drawn at the edges (「左右都不要显示这种条条」): the part a finger is
      // on lights up while it is down (partEl), when that tap can answer
      const skip = '.tapsay,#sayW,[data-exp],a,button,input,summary,details,.ractions,.know-tip,.rhead,.rvoice,.sheet';
      const third = x => { const r = card.getBoundingClientRect(); return Math.min(btns.length - 1, Math.max(0, Math.floor((x - r.left) / (r.width / btns.length)))); };
      let down = null, held = null;
      const drop = () => { partOff(held, true); held = null; };
      view.onpointerdown = e => {
        down = [e.clientX, e.clientY];
        if (!e.isPrimary) return;
        drop();
        if (!TABLET.matches || !card.isConnected || card.querySelector('.zone-guide') || e.target.closest(skip)
            || Date.now() - turned < 600 || Date.now() - SCROLLED < 300 || Date.now() - SWIPED < 350) return;  // a tap that answers nothing lights nothing
        const k = third(e.clientX); held = partEl(card, k, btns.length, btns[k]);
      };
      view.onpointermove = e => { if (held && down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 10) drop(); };
      view.onpointerup = e => { if (e.isPrimary) partOff(held); };  // fades; the click after it still knows which part it was
      view.onpointercancel = drop;  // the page took the finger (a scroll)
      view.onclick = e => {
        const d = down, f = held; down = held = null;
        if (!card.isConnected) { view.onclick = view.onpointerdown = view.onpointermove = view.onpointerup = view.onpointercancel = null; return; }  // the card is gone (rated, the round over)
        if (Date.now() - turned < 600 || Date.now() - SCROLLED < 300) { partOff(f, true); return; }  // a double tap, or the tap that ends a scroll
        const g = card.querySelector('.zone-guide'); if (g) { g.remove(); partOff(f, true); return; }  // the first tap puts the guide away, answers nothing
        if (e.target.closest(skip) || !d || Math.hypot(e.clientX - d[0], e.clientY - d[1]) > 10 || Date.now() - SWIPED < 350) { partOff(f, true); return; }
        const k = third(e.clientX);
        flash(btns[k]);
        if (TABLET.matches && !(f && f.isConnected && +f.dataset.k === k)) {  // no finger was seen on that part (a click a frame after the card turned): lit now, fading
          partOff(f, true); const p = partEl(card, k, btns.length, btns[k]); if (p) setTimeout(() => partOff(p), REDUCED ? 0 : 90);
        }
        btns[k].click();
      };
      // the first time on each side: its parts drawn over the card, a tap puts it away (and answers nothing); once per
      // account (08-tips.js), so another phone does not draw it again
      // a tablet's front has its own, once on that tablet even where a phone has shown the phone's: the whole screen is
      // the three parts there, and a keyboard may be on it
      const tab = !back && TABLET.matches && btns.length === 3;
      const tip = tab ? 'review-zones-tablet' : back ? 'review-zones-back' : 'review-zones', local = tab ? 'flow-tap-guide-tablet' : back ? 'flow-tap-guide-back' : 'flow-tap-guide';
      const draw = () => {
        if (!card.isConnected || card.querySelector('.know-tip, #zoneGuide')) return;
        const swipe = KNOW.side() === 'right' ? ['右滑', '左滑'] : ['左滑', '右滑'];
        const lab = b => b.firstChild.textContent;
        const say = tab ? `整个屏幕分左、中、右三块，和下面的按钮一样：点左边是「${lab(btns[0])}」，点右边是「${lab(btns[2])}」，中间是「${lab(btns[1])}」，翻面后也一样。也可以左右滑；接了键盘按 ← ↓ → 或空格。点单词只是播放。点一下收起`
          : !back ? `点左、中、右也能作答，和下面的按钮一样；也可以${swipe[0]}「认识」，${swipe[1]}「不认识」。点单词只是播放。点一下收起`
          : `翻面也是这三块：${swipe[0]}或点${KNOW.side() === 'right' ? '右' : '左'}边是没错，另一边是记错了，中间是模糊。翻面前选的那个加了框${TOUCH ? '' : '，回车或空格就是它'}。点一下收起`;  // no keys on a phone
        card.insertAdjacentHTML('beforeend', `<div class="zone-guide n${btns.length}" id="zoneGuide" aria-hidden="true">${btns.map(b => `<span>${esc(b.firstChild.textContent)}</span>`).join('')}<p>${say}</p></div>`);
        const gd = document.getElementById('zoneGuide'), ra = card.querySelector('.ractions');
        toastEl.classList.add('up');  // a toast already showing (没有放出声音) moves off the guide's text
        if (ra) gd.style.bottom = (card.getBoundingClientRect().bottom - ra.getBoundingClientRect().top) + 'px';  // the buttons stay in view below it
        // shown once: seen now. It lets taps through (pointer-events: none), so the word still plays and the buttons answer;
        // a tap on the page itself only puts it away (above)
        TIPS.mark(tip); TIPS.mark('swipe-tip'); if (tab) TIPS.mark('review-zones');  // the tablet's says what the phone's does
      };
      // not known on this phone yet (a new device): drawn over the card, it can come when the answer does without moving
      // anything; known: now or never
      const seen = tipSeen(tip, local);
      if (seen === false) draw(); else if (seen === null) TIPS.load().then(() => { if (tipSeen(tip, local) === false) draw(); });
    }
    // the speaker and the word play it; the examples' speakers are bound by bindExamples
    function sayable() {
      view.querySelectorAll('#sayW, .review .tapsay').forEach(b => { b.onclick = () => CLIP.word(c); });
    }
    function answerHTML() {
      picShown = picHTML(c) ? 1 : 0;  // the same picHTML as below: what this back shows
      // 简洁: a word without a picture or an animation gets more of its roots and a few collocations in that room
      if (!detailed()) { const pic = picHTML(c); return `${wordHTML()}${pic || picNudgeHTML(c, wrongHere)}
        ${c.meaning ? `<div class="mean-a" data-zh>${definitionHTML(c, meanAiHTML(c, true))}</div>${c.meaning_dict ? meanBadHTML(c.text) : ''}` : heldHTML(c)}${wordRootsHTML(c, !pic)}${examplesHTML({ ...c, examples: (c.examples || []).slice(0, 2) })}${pic ? '' : moreHTML(c, 2, false, true)}`; }
      // 详细 (B9's sheet, words-modes/): the meaning by part of speech, the roots, the examples as many as 简洁 shows (two)
      // and the rest one tap away, the confusable group (词汇辨析) with how to tell them apart, a grey line of how well it is held
      const senses = s => s.split(/；|;/).map(x => x.trim()).filter(Boolean);
      const aiN = aiUpto(c) ? senses(c.meaning.slice(0, aiUpto(c))).length : 0;  // the first aiN senses are AI's: the mark after the last
      const pos = senses(c.meaning || '').map((x, k) => { const m = x.match(/^([a-z]+\.)\s*(.*)$/), t = k === aiN - 1 ? ' ' + aiTag() : '';
        return m ? `<b>${esc(m[1])}</b><span>${esc(m[2])}${t}</span>` : `<span class="all">${esc(x)}${t}</span>`; }).join('');  // a grid: the 词性 column as wide as its widest (B9, r36 audit)
      const g = (c.confuse || [])[0], n = (c.context ? 1 : 0) + (c.examples || []).length, open = 2;
      return `${wordHTML()}${picHTML(c) || picNudgeHTML(c, wrongHere)}${pos ? `<div class="mean-a mean-pos" data-zh>${definitionHTML(c, pos, true)}</div>${c.meaning_dict ? meanBadHTML(c.text) : ''}` : heldHTML(c)}${wordRootsHTML(c, true)}
        <div class="ex-wrap${n > open ? ' fold' : ''}">${examplesHTML(c)}${n > open ? `<button class="ex-more" type="button" id="exMore">再看 ${n - open} 句 ⌄</button>` : ''}</div>
        ${g ? `<details class="conf-wrap"><summary class="conf-line"><span>易混：${g.words.map(w => `<b>${esc(w)}</b>`).join(' / ')}</span><span class="how">怎么区分 ›</span></summary><p class="small" data-zh>${esc(g.how)}</p></details>` : ''}
        ${moreHTML(c, 3, true)}${extrasHTML(c)}
        <div class="mem-line">${esc(memLine())}</div>`;
    }
    // 简洁 / 详细 for this card (KNOW.view): words only, new words and reviews apart; the switch at the top changes it for
    // that kind and keeps it; the card is drawn again in place (not an answer, the clock runs on)
    function detailed() { return !!c && c.kind === 'word' && KNOW.view(c.state === 'new' ? 'new' : 'review') === 'detailed'; }
    function viewBtn() {
      if (!c || c.kind !== 'word' || ['fix', 'question', 'sound'].includes(c.mode)) return '';
      const d = detailed();
      return `<div class="vt" id="vmode" role="radiogroup" aria-label="复习卡">${[['simple', '简', '简洁'], ['detailed', '详', '详细']].map(([v, t, l]) => `<button type="button" role="radio" data-v="${v}" aria-label="${l}" aria-checked="${(v === 'detailed') === d}"${(v === 'detailed') === d ? ' class="on"' : ''}>${t}</button>`).join('')}</div>`;
    }
    function flipView() {
      KNOW.setView(c.state === 'new' ? 'new' : 'review', detailed() ? 'simple' : 'detailed');
      if (view.querySelector('.open-card') && claim) reveal(claim, true);
      else { const t = t0; ask(true); t0 = t; }
    }
    const TAGS = { zk: '中考', gk: '高考', cet4: '四级', cet6: '六级', ky: '考研', tem4: '专四', tem8: '专八', ielts: '雅思', toefl: '托福', gre: 'GRE' };
    const ago = s => { const d = Math.floor((Date.now() / 1000 - s) / 86400); return d <= 0 ? '今天' : d === 1 ? '昨天' : d + ' 天前'; };
    // 详细's grey line on the front: which exams list it, how common it is, how many times seen — nothing of its meaning
    function metaLine() {
      const r = c.rank || 0, freq = !r ? '' : r <= 2000 ? '最常用' : r <= 5000 ? '常用' : r <= 10000 ? '较常用' : '';
      const seen = c.state === 'new' || !c.reps ? '新词' : `第 ${c.reps + 1} 次见${c.last ? ' · 上次 ' + ago(c.last) : ''}`;
      return [...(c.tags || []).map(t => TAGS[t]).filter(Boolean).slice(0, 3), freq, seen].filter(Boolean).join(' · ');
    }
    function memLine() {
      if (c.state === 'new' || !c.reps) return '新词 · 第一次见';
      const r = c.recall == null ? null : c.recall;
      return `记得的把握：${r == null ? '—' : r >= 0.9 ? '高' : r >= 0.7 ? '中' : '低'} · 复习过 ${c.reps} 次${c.lapses ? `，忘过 ${c.lapses} 次` : ''}`;
    }
    function reveal(how, quiet) {
      claim = how; wrongHere = how === 'forgot'; const ms = Date.now() - t0; peek = { t0 };
      if (!quiet) haptic('select');
      // The back has the front's three parts too, the same width, place and colour (the owner: 「只做了一个界面的三分点」):
      // left 记错了 (again), middle 模糊 (hard), right 没错 (good). The one the front chose is framed: ↵ and space take it, and
      // the back can still change it (认识 thought, the answer seen, it was wrong: the left). After 不认识 the right says
      // 其实认识 — a slip on the front, mended — never 记住了: what is rated is what was recalled before the answer.
      const right = how === 'forgot' ? '其实认识' : '没错';
      const want = { know: 'good', fuzzy: 'hard', forgot: 'again' }[how];
      const next = KNOW.order([[right, 'good', 'good'], ['模糊', 'hard', ''], [how === 'forgot' ? '不认识' : '记错了', 'again', 'again']]);
      wideCard(true); view.innerHTML = `${top(true)}<div class="review open-card">${answerHTML()}
        ${actions(`<div class="choice">${next.map(([t, r, cls], k) => `<button class="${cls}${r === want ? ' def' : ''}" data-rate="${r}"${r === want ? ' aria-describedby="defNote"' : ''}>${t}${keyHint(k)}</button>`).join('')}</div><span class="sr-only" id="defNote">翻面前选的就是这一个，回车或空格就是它</span>`)}</div>`;
      bar(); bindExamples(view, c); bindExtras(view, c); bindPic(view, c); bindMeanBad(view); sayable(); tabSplit();
      const em = document.getElementById('exMore'); if (em) em.onclick = () => { em.closest('.ex-wrap').classList.remove('fold'); em.remove(); };
      if (!quiet && shownMode !== 'recognize') CLIP.word(c);
      view.querySelectorAll('[data-rate]').forEach(b => b.onclick = () => rate(b.dataset.rate, ms));
      const acts = next.map(([, r]) => () => rate(r, ms));
      keys({ ...KNOW.keys(acts), ArrowDown: acts[1], Enter: () => rate(want, ms), ' ': () => rate(want, ms), x: () => rate('again', ms), e: () => known() });
      onSwipe(...KNOW.swipe(() => rate('good', ms), () => rate('again', ms)));  // the same way as on the front
      if (KNOW.tap()) tapZones([...view.querySelectorAll('.ractions [data-rate]')], true);
    }
    function spellResult(v) {
      const ms = Date.now() - t0, want = c.text.toLowerCase(), got = v.toLowerCase();
      const dist = (a, b) => { const d = Array.from({ length: a.length + 1 }, (_, k) => [k]); for (let j = 1; j <= b.length; j++) d[0][j] = j;
        for (let k = 1; k <= a.length; k++) for (let j = 1; j <= b.length; j++) d[k][j] = Math.min(d[k - 1][j] + 1, d[k][j - 1] + 1, d[k - 1][j - 1] + (a[k - 1] === b[j - 1] ? 0 : 1)); return d[a.length][b.length]; };
      const r = spellRating(got, want), ok = r === 'good', near = !ok && !!got && want.length > 4 && dist(got, want) === 1;
      wrongHere = !ok;
      const msg = ok ? '<div class="ok">✓ 拼对了</div>' : near ? `<div class="warn">差一点：你写的是 <s>${esc(v)}</s></div>` : got ? `<div class="bad">你写的是 <s>${esc(v)}</s></div>` : '';
      wideCard(true); view.innerHTML = `${top(true)}<div class="review open-card">${answerHTML()}${actions('<div class="choice one"><button class="primary" id="go">下一个</button></div>')}</div>`;
      const ph = view.querySelector('.open-card .review-term'); if (ph && msg) ph.insertAdjacentHTML('afterend', msg);  // under the word: the word keeps its place
      bar(); bindExamples(view, c); bindExtras(view, c); bindPic(view, c); bindMeanBad(view); sayable(); tabSplit(); CLIP.word(c);
      const em = document.getElementById('exMore'); if (em) em.onclick = () => { em.closest('.ex-wrap').classList.remove('fold'); em.remove(); };
      document.getElementById('go').onclick = () => rate(r, ms); keys({ Enter: () => rate(r, ms), ' ': () => rate(r, ms) });
      onSwipe(...KNOW.swipe(() => rate(r, ms), null));
    }
    const reviewOwner = snapOwner();
    let busy = false, knownRun = 0, easyTold = false;
    const EASY_RUN = 5;  // new words in a row known: then the tip
    tipSeen('too-easy');  // asks for what this account has put away, so it is known by the fifth card
    async function rate(r, ms) {
      const card = view.querySelector('.review');
      if (busy || !card || card.classList.contains('out') || reviewOwner !== snapOwner()) return;
      if (typeof OUTBOX !== 'undefined' && typeof OUTBOX.ownerChanged === 'function' && OUTBOX.ownerChanged(reviewOwner)) return;
      busy = true; document.onkeydown = null; peek = null; view.onclick = view.onpointerdown = null;  // one answer per card
      try {
        const owner = snapOwner();
        const body = { operation_id: rid('review'), id: c.id, rating: r, mode: shownMode, ms: Math.min(ms, 3599999), at: Math.floor(Date.now() / 1000), pic: picShown,
          claim: shownMode === 'spell' ? null : claim, view: detailed() ? 'detailed' : 'simple' };  // the last three: 有图 / 无图对照, kept only for who takes part
        const before = { owner, c, r, i, had: doneIds.has(c.id), left, inserted: -1, offline: false, body, miss: missed.get(c.id), run: knownRun };
        const saved = await saveLearningAction(owner, '/api/next/review', body, card.querySelector('.ractions') || card);
        if (!saved || owner !== snapOwner()) return;
        let res = saved.reply;
        if (saved.local) {
          before.offline = true;  // offline: keep going, sync later
          const learning = c.state !== 'review' || r === 'again';
          res = { card: { ...c, state: learning && r !== 'easy' ? (c.state === 'review' ? 'relearning' : 'learning') : 'review' }, due: left ? left.due : 0, new: left ? left.new : 0 };
          if (r === 'good' && c.state === 'learning' && (c.step || 0) >= 1) res.card.state = 'review';
          res.card.step = (c.step || 0) + 1;
        }
        countAnswer(body.mode, r, 1);
        tally[r]++; doneN++; left = res; i++; doneIds.add(c.id); badge(res); spent += Math.min(ms, 60000); undo = before;
        // new words answered right one after another: once per account, where 「太简单」 and the vocabulary test are
        if (!other && c.kind === 'word' && c.state === 'new' && !c.repeat) {
          knownRun = r === 'good' || r === 'easy' ? knownRun + 1 : 0;
          if (knownRun >= EASY_RUN && !easyTold && tipSeen('too-easy') === false) { easyTold = true; TIPS.mark('too-easy'); setTimeout(() => toast('太简单？点右上「太简单」就不再背，或去「测词汇量」跳过你认识的词'), 400); }
        }
        haptic(r === 'again' ? 'warning' : r === 'hard' ? 'tap' : 'success');
        if (!other) activity('review', doneIds.size, uniq.size);
        const n = res.card;
        if (r === 'again') missed.set(c.id, res.outcome === 'tomorrow' || !before.offline && n.due >= tmr0()); else missed.delete(c.id);
        if (res.outcome && OUTCOME[res.outcome]) toast(OUTCOME[res.outcome]);
        // Only what is due again within minutes (a miss, or a fuzzy new card) comes back in this session, a few cards later;
        // a card answered right waits for its next step (10 minutes, then days) and is picked up by "继续" or the next session.
        const soon = n.due ? n.due * 1000 - Date.now() < 5 * 60000 : r === 'again';
        // At most one more try in this session; a card missed again waits for tomorrow (the server moves it there too).
        const parked = ['tomorrow', 'later', 'passed', 'reread'].includes(res.outcome) || (c.tries || 0) >= 1;
        if ((n.state === 'learning' || n.state === 'relearning') && soon && !parked) {
          const again = { ...c, ...n, mode: c.kind === 'word' ? 'recognize' : c.mode, repeat: true, tries: (c.tries || 0) + 1 };
          before.inserted = Math.min(items.length, i + 4); items.splice(before.inserted, 0, again);
        }
        card.classList.add('out');
        setTimeout(ask, REDUCED ? 0 : 180);
      } catch (e) { toast(e.message); keys({}); }
      finally { busy = false; }
    }
    // 撤销: the latest rating taken back (a slip of the finger); the same card comes up again to answer.
    async function takeBack() {
      if (peek && !busy) { const t = peek.t0; peek = null; ask(true); t0 = t; haptic('tap'); return; }  // the front again; the time runs on
      const u = undo; if (!u || busy) return; busy = true;
      try {
        if (typeof OUTBOX !== 'undefined' && typeof OUTBOX.ownerChanged === 'function' && OUTBOX.ownerChanged(reviewOwner)) return;
        if (u.known) return await unknown(u);  // the latest was 太简单: taken back as by the bar's own 撤销
        if (u.owner !== snapOwner()) return;
        let res = u.left, pending = false;
        if (u.offline) {
          // The rating may have reached the server before the connection dropped, or via another tab.
          const path = '/api/next/review/undo', body = { ...u.body, cancel_pending: true };
          try {
            const reply = await api(path, body);
            if (reply.card) res = reply;
          } catch (e) {
            if (!e.network) throw e;
            if (!OUTBOX.push({ path, body }, u.owner)) return;
            pending = true;
          }
          OUTBOX.unpush({ path: '/api/next/review', body: u.body }, u.owner);
        } else res = await api('/api/next/review/undo', { ...u.body });  // the whole answer: the server can tell it is the same one
        if (u.owner !== snapOwner()) return;
        if (u.body.mode) countAnswer(u.body.mode, u.r, -1);
        tally[u.r]--; doneN--; if (!u.had) doneIds.delete(u.c.id);
        if (u.miss == null) missed.delete(u.c.id); else missed.set(u.c.id, u.miss);
        if (u.inserted >= 0) items.splice(u.inserted, 1);
        i = u.i; left = res; undo = null; badge(res); knownRun = u.run;  // 撤销: the run of known new words as before that answer
        toast(pending ? zhEn('已在本机撤销，联网后同步', 'Undone here. Will sync when online.') : '已撤销，再答一次这一张'); haptic('tap'); ask();
      } catch (e) {
        toast(e.message);
        if (e.network) return;  // no answer came: 撤销 stays, to try again
        if (!(u.known && undo === u)) { undo = null; const b = document.getElementById('undo'); if (b) b.remove(); }  // 太简单 not taken back: try again
      }
      finally { busy = false; }
    }
    async function known() {
      if (busy) return; busy = true; peek = null; view.onclick = view.onpointerdown = null;
      const was = { c, i, miss: missed.get(c.id), had: doneIds.has(c.id), known: true };
      try { const res = await api('/api/next/vocab/known', { id: c.id, known: true }); missed.delete(c.id); tally.known++; doneN++; i++; doneIds.add(c.id); left = res; undo = was; haptic('tap'); easyBar(was); ask(); }
      catch (e) { toast(e.message); } finally { busy = false; }
    }
    // 太简单 taken back (the bar's 撤销, or the top 「↶ 撤销」 while it is the latest): the card comes back to be answered
    // Once only: the top 撤销 and the bar's 撤销 tapped one after the other (the first still waiting for the server) took it
    // back twice, the card put back two times (2026-12-01 audit); undone is set before the wait.
    async function unknown(was) {
      if (was.undone) return; was.undone = true;
      if (undo === was) undo = null;
      if (was.bar) was.bar.remove();
      try { left = (await api('/api/next/vocab/known', { id: was.c.id, known: false })); }
      catch (e) { was.undone = false; if (!undo) undo = was; throw e; }  // not taken back: the top 撤销 can try again
      tally.known--; doneN--; if (!was.had) doneIds.delete(was.c.id); if (was.miss != null) missed.set(was.c.id, was.miss); items.splice(i, 0, was.c); haptic('tap'); toast('已撤销，再答一次这一张'); ask();
    }
    // 「已标为太简单，不再复习 · 撤销」 at the bottom for six seconds; 撤销 brings the card back to be answered
    function easyBar(was) {
      document.querySelectorAll('.easy-bar').forEach(x => x.remove());
      const b = document.createElement('div'); b.className = 'easy-bar'; b.setAttribute('role', 'status');
      b.innerHTML = `<span>已标为太简单，「${esc(was.c.text)}」不再复习</span><button class="link small" type="button">撤销</button>`;
      document.body.appendChild(b); was.bar = b;
      const gone = setTimeout(() => b.remove(), 6000);
      b.querySelector('button').onclick = async () => {
        if (busy) return; busy = true;  // as the top 撤销: one step at a time
        clearTimeout(gone); b.remove();
        try { await unknown(was); } catch (e) { toast(e.message); } finally { busy = false; }
      };
    }
    async function more() {
      document.onkeydown = null;
      try {
        const q = await api(R);
        const fresh = q.items.filter(x => !seen.has(x.id) || (x.state !== 'new' && x.due * 1000 <= Date.now()));
        const extra = fresh.filter(x => !items.slice(i).some(y => y.id === x.id));
        // this batch's own cards due again (a miss, a learning step) are finished first; after a full batch, the next
        // one waits behind a place to stop
        const back = extra.filter(x => seen.has(x.id)), next = extra.filter(x => !seen.has(x.id));
        const go = back.length ? back : uniq.size >= batchN ? [] : next;
        if (go.length) { go.forEach(x => { seen.add(x.id); uniq.add(x.id); items.push(x); }); return ask(); }
        left = q; if (!other) wordCounts(q);  // the dots (单词 tab, 练习's 复习单词) go at once, not after refreshHome
      } catch (e) { /* show the summary anyway */ }
      refreshHome().catch(() => {});
      if (location.hash !== HERE) return;
      swipeOff(); document.body.classList.remove('reviewing');
      undo = null;
      const rated = tally.again + tally.hard + tally.good + tally.easy, mins = Math.max(1, Math.round((Date.now() - started) / 60000));
      const tmrN = [...missed.values()].filter(Boolean).length, soonN = missed.size - tmrN;
      const missLine = [soonN && `${soonN} 个过一会儿再来`, tmrN && `${tmrN} 个明天再来`].filter(Boolean).join(' · ');
      const scores = [selfRated.total && `自评记得 ${selfRated.recalled}/${selfRated.total}`,
        spelling.total && `拼对 ${spelling.correct}/${spelling.total}`].filter(Boolean).join(' · ');
      const title = tally.known ? `本轮看过 ${doneIds.size} 张卡片` : `这一轮复习了 ${doneIds.size} 个`;
      wideCard(false); view.innerHTML = `<h1 class="sr-only">${NAME}</h1><div class="card done-card enter">${doneRing}<h2 class="h2">${title}</h2>
        <p class="small rsum">用时约 ${mins} 分钟<span id="tmr"></span></p>
        ${rated ? `<p class="small">本轮答题 ${rated} 次（含重答）</p>` : ''}
        ${scores ? `<p class="small">${scores}</p>` : ''}
        ${tally.known ? `<p class="muted small">手动标为熟知 ${tally.known} 次</p>` : ''}
        ${missLine ? `<p class="muted small">${missLine}</p>` : ''}
        ${scores ? '<p class="small cheer">隔天再试，看看还记不记得。</p>' : ''}
        ${left && !(left.due + left.new) && left.later ? `<p class="small stop-ok" id="capDone"><b>今天的单词做完了。</b>还有 ${left.later} 个复习留到之后几天，最容易忘的排在前面。想多背可以继续。</p>` : ''}
        ${left && (left.due + left.new) ? (uniq.size >= batchN
          ? `<p class="small stop-ok" id="stopOk"><b>今天做到这里也行。</b>最要紧的 ${uniq.size} 个已经复习过了，还有 ${left.due + left.new} 个，之后几天接着来，最容易忘的排在前面。</p>`
          : `<p class="small">还有 ${left.due + left.new} 个可以继续。</p>`) : ''}
        <div class="row center">${left && (left.due + left.new) && uniq.size >= batchN
          ? `<button class="btn" id="again">再做 ${Math.min(batchN, left.due + left.new)} 个</button><a class="btn primary" href="#/">今天就到这里</a>`
          : `${left && !(left.due + left.new) && left.later ? '<button class="btn" id="againMore">继续复习</button>' : (other ? '<a class="btn" href="#/practice">练习</a>' : '<a class="btn" href="#/cards">单词</a>')}${left && (left.due + left.new) ? '<button class="btn primary" id="again">继续</button>' : '<a class="btn primary" href="#/">回到今日</a>'}`}</div>
        ${left && !(left.due + left.new) && !left.later ? '<div class="row center"><button class="btn ghost small" id="moreNew">还想多背：再学 10 个新词</button></div>' : ''}
        ${left && !(left.due + left.new) ? '<div class="row center"><button class="link small hit44" type="button" id="onceAsk">今天或明天什么时候有空复习？</button></div>' : ''}</div>`;
      api('/api/next/vocab').then(o => { const t = document.getElementById('tmr'); if (t && o.forecast && o.forecast[1] != null) t.textContent = ` · 明天大约复习 ${o.forecast[1]} 个`; }).catch(() => {});
      const ag = document.getElementById('again'); if (ag) ag.onclick = () => reviewView(goOn);
      const am = document.getElementById('againMore'); if (am) am.onclick = () => reviewView(true);
      const oa = document.getElementById('onceAsk'); if (oa) oa.onclick = () => remindOnce();
      const mn = document.getElementById('moreNew');
      if (mn) mn.onclick = async () => { mn.disabled = true; try { const r = await api('/api/next/vocab/more', { n: 10 }); if (r.added) reviewView(true); else { toast('词书里的词都学过了'); } } catch (e) { toast(e.message); mn.disabled = false; } };
    }
    ask();
  }

