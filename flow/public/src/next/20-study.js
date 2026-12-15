  /* ---------- study ---------- */
  let selbar = null;
  const pendingListens = new Set();
  function hideSelbar() { if (selbar) { selbar.remove(); selbar = null; } }
  const MAT = {}; // the material being studied: step changes reuse it instead of refetching and re-animating the header
  // Help used on a material (G1 review, 2026-12-15): 查词, AI 讲解, and 中文导读 / 中文辅助 shown with its text. Its 理解
  // questions send what was used with each answer, so an answer given after help is not stored as done unaided
  // (next_service._support). Kept a day, per account, on this device, so a reload between 读 and 理解 keeps it (and in
  // memory too, for a browser that keeps nothing); the stored copy is cleared on sign-out (05-data.js snapClear).
  const HELP = {
    KEY: 'flow-next-help', DAY: 864e5, mem: {},
    read() { try { return JSON.parse(localStorage.getItem(this.KEY) || '{}') || {}; } catch (e) { return {}; } },
    use(kind, pack) {
      if (!pack || !S.user) return;
      const id = snapOwner() + '|' + pack, now = Date.now(), seen = this.mem[id];
      if (seen && now - seen.at < 6e4 && seen.k.indexOf(kind) >= 0) return;  // a page drawing many lines with 中文
      const all = this.read();
      [all, this.mem].forEach(box => {
        const had = box[id] && now - box[id].at < this.DAY && Array.isArray(box[id].k) ? box[id].k : [];
        box[id] = { k: had.indexOf(kind) < 0 ? had.concat(kind) : had, at: now };
        Object.keys(box).forEach(x => { if (!(box[x] && now - box[x].at < this.DAY)) delete box[x]; });
      });
      try { localStorage.setItem(this.KEY, JSON.stringify(all)); } catch (e) { /* private mode: this.mem has it */ }
    },
    of(pack) {
      const id = snapOwner() + '|' + pack, now = Date.now(), kinds = [];
      [this.read()[id], this.mem[id]].forEach(r => { if (r && now - r.at < this.DAY && Array.isArray(r.k)) r.k.forEach(k => { if (kinds.indexOf(k) < 0) kinds.push(k); }); });
      return kinds.sort();
    },
  };
  // Under the title: where the text comes from and how AI took part (r20). The writing rules of the originals, or the
  // sources of a news text, are one tap away.
  // 「AI 生成」 (2026-11-25, 人工智能生成合成内容标识办法): every text Flow wrote with AI says so under its title, in the
  // shared style (aiMark, 00-head.js). The user's words for a featured text: 「AI 生成，经规范检查」; 经人工审核 only on
  // one the user has read themselves (reviewed_by_human). null: no mark, an article the learner imported is theirs (only
  // its AI questions are marked); '': the mark alone, the older texts (简版) were written before the writing rules.
  function aiNote(m) {
    const o = m.origin || { kind: 'original' };
    if (o.kind === 'import') return null;
    if (o.kind === 'news') return 'AI 改写 · 未经人工审核';
    return m.featured ? (o.reviewed_by_human ? '经规范检查 · 经人工审核' : '经规范检查') : '';
  }
  // 「经规范检查」 says what was checked: a tap opens that section of the guide (#/guide/ai-check)
  function aiCheckLink(mark) { return mark && `<a class="ai-link" href="#/guide/ai-check" data-tap="study-ai-check" aria-label="AI 生成，经规范检查：看规范检查查什么">${mark}</a>`; }
  function originHTML(m, extra = '') {  // extra: 存到手机 (06-offline.js), on the same line so the step below stays in view
    const o = m.origin || { kind: 'original', label: m.source, ai: '', reviewed: null, url: '', references: m.provenance || [] };
    const note = aiNote(m);
    // 「AI 生成 · 经规范检查」 and 来源 share one grey line under the title (2026-11-25, B7: the same words, quieter); two links stay two
    return `<div class="head-note">${note === null ? '' : m.featured ? aiCheckLink(aiMark(note)) : aiMark(note)}<div class="origin tiny"><span class="muted${!o.url && o.kind !== 'import' ? ' origin-summary' : ''}">来源：${o.url ? `<a class="link" href="${esc(o.url)}" target="_blank" rel="noopener noreferrer">${esc(o.label)}</a>` : esc(o.label)}</span>${note === null && o.ai ? `<span class="otag">${esc(o.ai)}</span>` : ''}${note === null && o.reviewed === false ? '<span class="otag warn">未经人工审核</span>' : ''}${o.kind === 'import' ? '' : `<button class="link tiny hit44" type="button" id="originMore" data-tap="study-origin">${o.references.length ? `${o.kind === 'news' ? '来源' : '参考资料'} ${o.references.length} 条` : '怎么写的'}</button>`}${extra}</div></div>`;
  }
  function originSheet(m) {
    const o = m.origin, news = o.kind === 'news', topic = o.kind === 'topic';
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">这篇材料从哪来</h2>
      ${topic ? '<p class="small">今日一读是 AI 每天写的一篇原创短文：话题从固定的话题池和节日、节气里选，不联网检索，不写新闻、时政、真实人物，也不写具体日期和数字。发布前先查一遍新闻和时政的词，再让 AI 自己查一遍，有一项不过就不发。没有人逐篇读过，当作额外阅读就好。</p>'
        : news ? '<p class="small">今日热点是 AI 联网检索新闻后改写成的学习材料，<b>没有经过人工审核</b>。下面是它检索到的来源，事实以原文为准。</p>'
        : m.featured ? `<p class="small">精选材料由 Flow 编辑部按统一的写作规范原创${o.ai ? `（${esc(o.ai)}）` : ''}：</p>
          <ul class="small origin-rules"><li>不抄、不改写已有的文章、书籍和影视台词；</li><li>只写广为人知、稳定的常识，不写具体的统计数字、年份、价格和研究结论；</li><li>不写在世的真实人物，也不写时事新闻；</li><li>引用名句只用已进入公有领域的，并写明出处；</li><li>每道理解题的答案都要在原文里找得到依据，发布前由程序逐篇检查。</li></ul>`
        : `<p class="small">这是 Flow 编辑部较早用 AI 编写的练习材料${o.ai ? `（${esc(o.ai)}）` : ''}，比精选短，没有中文导读和表达。</p>`}
      ${(o.quotes || []).length ? `<div class="stack-s"><b class="small">文中引用的名句</b>${o.quotes.map(q => `<span class="small">“${esc(q.text)}” · ${esc(q.author)}，${esc(q.work)}（${esc(String(q.year))}）</span>`).join('')}</div>` : ''}
      ${o.references.length ? `<div class="stack-s"><b class="small">${news ? '来源' : '核对事实用的参考资料'}</b>${o.references.map(r => `<a class="link small" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a>`).join('')}</div>` : ''}
      <button class="btn ghost" data-close type="button">知道了</button></div>`);
  }

  const stepInd = { place: null, ro: null };  // the step bar's underline, placed again when the bar's width changes (study() below)
  // an iPad held sideways (B8's tablet shell: a touch screen 960 and wider): 理解 keeps the column too (23-study-check.js)
  const STUDY_TABLET = matchMedia('(min-width:960px) and (pointer:coarse)');
  // 听 and 读 from 1200 wide (99-wide.css): a column on the right with 本篇词汇 while no word is looked up; a word or a
  // sentence looked up opens in the same place, over it (02-shell.js openSheet's side), and closing it shows the list
  // again. A word in the list opens its entry, with this text's sentence. Narrower, nothing here: the list is under the
  // text (读's 词汇). The column is in #view, so another page takes it away; route() drops body's side-aside.
  function studySide(m, id, on, lines, kind) {
    let el = document.getElementById('studySide');
    document.body.classList.toggle('side-aside', on);
    if (!on) { if (el) el.hidden = true; return; }
    const items = m.vocabulary || [];
    if (!el) { el = document.createElement('aside'); el.id = 'studySide'; el.className = 'study-side'; el.setAttribute('aria-label', '本篇词汇'); view.appendChild(el); }
    el.hidden = false;
    el.classList.toggle('chk-side', kind === 'check');
    if (kind === 'check') { el.setAttribute('aria-label', '理解题'); el.innerHTML = ''; return; }   // check() fills it
    el.setAttribute('aria-label', '本篇词汇');
    el.innerHTML = `<h2 class="h2">本篇词汇${items.length ? ` <span class="muted small">${items.length}</span>` : ''}</h2>
      ${items.length ? `<div class="ss-list">${items.map((v, i) => `<button class="ss-row" type="button" data-ssw="${i}"><span class="term">${esc(v.term)}</span><span class="muted small" data-zh>${esc(v.meaning)}</span></button>`).join('')}</div>` : ''}
      <p class="tiny muted">点正文里的词，解释在这里打开</p>`;
    el.querySelectorAll('[data-ssw]').forEach(b => b.onclick = () => { const v = items[Number(b.dataset.ssw)]; lookupSheet(v.term, findContext(v.term, lines()), id); });
  }
  // A refresh started before a rewrite may finish after it. Never let the older response
  // replace the new version in memory, recent materials, or the learner's offline copy.
  function refreshStudyCopy(id, path, owner, kept, fresh, unchanged) {
    if (snapOwner() !== owner || MAT[id] !== kept || (unchanged && !unchanged())) return;
    if (!fresh.answers && kept.answers) {
      // Public questions omit the key and evidence. The same options can have a corrected answer.
      if (matchesReadingKey(fresh, kept)) fresh.answers = kept.answers;
      else if (OFF.has(id)) {
        // Keep the last coherent offline copy while asking for the updated questions and answers together.
        dataGet(path + '&offline=1&check_version=' + encodeURIComponent(fresh.check_version || ''), true).then(pack => {
          if (snapOwner() === owner && MAT[id] === fresh && OFF.has(id) && pack.id === id &&
              matchesReadingKey(fresh, pack) && (!unchanged || unchanged())) {
            fresh.answers = pack.answers;
            OFF.put(id, fresh, unchanged);
          }
        }).catch(() => {});
      }
    }
    if (kept._showOriginal && fresh.original) fresh._showOriginal = true;
    MAT[id] = fresh;
    snapMaterial(path, fresh);
    if (OFF.has(id) && fresh.answers) OFF.put(id, fresh, unchanged);
  }
  async function study(id, step, same, activeStudy = () => true) {
    let m = (same || (MAT[id] && Date.now() - (MAT[id]._preloaded || 0) < 6e5)) && MAT[id];
    // A confirmed expiry must not show the stale question while a background refresh runs.
    const account = snapOwner(), roundSlot = 'flow-next-steps-check:' + account + ':' + id;
    const rejected = step === 'check' && load(roundSlot);
    if (rejected && rejected.expired === true && rejected.owner === account && rejected.pack === id) {
      const path = materialPath(id), unchanged = OFF.watch(id), recent = watchRecent(path), offline = OFF.has(id);
      const fresh = (await request(path + (offline ? '&offline=1' : ''))).j;
      if (!activeStudy() || account !== snapOwner()) return;
      if (fresh.id !== id || typeof fresh.check_version !== 'string' || !fresh.check_version.trim() ||
          fresh.check_version === rejected.version || !unchanged() || !recent()) {
        throw new Error(zhEn('题目正在更新，请刷新后重试。', 'Questions are updating. Reload and try again.'));
      }
      m = MAT[id] = fresh;
      snapMaterial(path, fresh);
      if (offline && matchesReadingKey(fresh, fresh) && OFF.put(id, fresh, unchanged)) {
        // Reopening offline before the first answer must not force another download.
        // Retire only this exact rejection, never a later round from another tab.
        const saved = OFF.get(id);
        if (saved && saved.id === id && matchesReadingKey(fresh, saved) &&
            JSON.stringify(saved.answers) === JSON.stringify(fresh.answers) && account === snapOwner() &&
            JSON.stringify(load(roundSlot)) === JSON.stringify(rejected)) save(roundSlot, null);
      }
    }
    if (m) delete m._preloaded;
    if (!m) {
      // A copy kept on the phone (one of the last five opened) shows at once; the server's copy replaces it for the
      // next step. Otherwise the request is often already on its way: preloaded from 今日 or when the link was touched.
      // A material kept with 存到手机 (06-offline.js) comes first: only that copy has the answers, to grade without a
      // connection, and the fresher copy from the server keeps them.
      const path = materialPath(id), unchanged = OFF.watch(id), recent = watchRecent(path);
      const kept = OFF.get(id) || snapMaterialGet(path);
      if (kept) {
        m = kept; MAT[id] = m;
        const owner = snapOwner();
        api(path).then(f => {
          if (recent()) refreshStudyCopy(id, path, owner, kept, f, unchanged);
        }).catch(() => {});
      }
      else {
        const owner = snapOwner();
        m = await api(path);
        if (!activeStudy() || owner !== snapOwner()) return;
        MAT[id] = m;
        if (unchanged() && recent()) snapMaterial(path, m);
      }
    }
    const studyOwner = snapOwner(), stepKey = 'flow-next-steps-' + studyOwner + ':' + id;
    const done = new Set(m.steps.concat(load(stepKey) || []));
    const listenKey = 'flow-next-steps-listen-day-' + studyOwner + ':' + id;
    let listenDay;
    const st = { step: STEPS.includes(step) ? step : 'listen', showOriginal: !!(m.original && m._showOriginal), blind: false };
    // Only the local playback cursor changes. Requests, history and links still use the pack id.
    const versionKey = () => m.variant && !st.showOriginal ? id + ':variant:' + m.variant.level : id;
    const lines = () => st.showOriginal && m.original ? m.original : m.sentences;

    function markStep(s) {
      // Material ticks are lifetime achievements. A fresh listen also counts for today's plan.
      const daily = s === 'listen' && !!S.user;
      if (!daily && done.has(s)) return;
      const changed = () => studyOwner !== snapOwner() || OUTBOX.ownerChanged(studyOwner);
      if (changed()) return;
      if (!done.has(s)) { done.add(s); save(stepKey, Array.from(done)); }
      // For a quiz only the server's versioned answer receipts can finish the step.
      // A second, unversioned progress POST would falsely look like a successful sync after expiry.
      const quiz = s === 'check' && m.questions.length;
      // without a connection the step waits in the outbox and is sent when the phone is back online
      if (S.user && !quiz) {
        const now = Date.now(), day = daily && planDay(now), pending = daily && listenKey + ':' + day;
        if (daily && (listenDay === day || load(listenKey) === day || pendingListens.has(pending))) return;
        if (daily) pendingListens.add(pending);
        const item = { path: '/api/next/progress', body: { pack: id, step: s } };
        // Preserve the finish time even if this request is replayed after midnight.
        if (daily) item.body.at = Math.floor(now / 1000);
        api(item.path, item.body).then(() => true, e => e.network && !changed() && OUTBOX.push(item, studyOwner))
          .then(recorded => {
            if (daily && recorded && !changed() && day === planDay(Date.now())) {
              listenDay = day;
              save(listenKey, day);
            }
          }).finally(() => { if (daily) pendingListens.delete(pending); });
      }
      const tab = view.querySelector(`[data-step="${s}"]`); if (tab && !tab.querySelector('.ok')) tab.insertAdjacentHTML('beforeend', '<span class="ok">✓</span>');
    }
    function go(s) { location.hash = `#/m/${encodeURIComponent(id)}/${s}`; }

    if (!same) {
      // 存到手机 sits at the right of the kicker line, so the source line under the title stays one line on a phone
      view.innerHTML = `<div class="study-head"><div class="sh-top"><span class="kicker">${m.series ? `<a class="link" href="#/series/${encodeURIComponent(m.series.id)}">连载《${esc(m.series.title)}》第 ${m.series.part} / ${m.series.of} 集</a> · ${m.level}` : `${esc(m.theme_label)} · ${m.level}<span id="studyVersion"></span>${m.featured ? ' · 精选' : ''}`}</span>${offChip(id)}</div>
        <h1 class="h1">${esc(m.title)}</h1>${m.title_en ? `<div class="title-en">${esc(m.title_en)}</div>` : ''}
        ${originHTML(m)}</div>
        <div class="steps" role="tablist"><span class="ind" aria-hidden="true"></span>${STEPS.map(s => `<button role="tab" data-step="${s}" aria-selected="false">${STEP[s]}${done.has(s) ? '<span class="ok">✓</span>' : ''}</button>`).join('')}</div>
        <section id="pane"></section>`;
      view.querySelectorAll('[data-step]').forEach(b => b.onclick = () => go(b.dataset.step));
      const om = view.querySelector('#originMore'); if (om) om.onclick = () => originSheet(m);
    }
    // Slide the tab indicator, and slide the pane in from the direction of travel.
    const tabs = [...view.querySelectorAll('[data-step]')];
    const prev = tabs.findIndex(b => b.getAttribute('aria-selected') === 'true');
    tabs.forEach(b => b.setAttribute('aria-selected', String(b.dataset.step === st.step)));
    const head = view.querySelector('.study-head'); if (head) head.dataset.at = st.step;
    // a material's four steps: on a very short sideways screen the bottom tabs step aside for the text
    // (99-zz-study-short.css); route() takes the class off
    document.body.classList.add('studying');
    function paintVersion() {
      const v = view.querySelector('#studyVersion');
      if (v) v.textContent = m.variant && !st.showOriginal ? ' → ' + m.variant.level : '';
    }
    paintVersion();
    const chkSide = st.step === 'check' && STUDY_TABLET.matches && m.questions.length > 0;
    studySide(m, id, st.step === 'listen' || st.step === 'read' || chkSide, lines, chkSide ? 'check' : '');
    bindOffChip(id);  // phones: a shorter header once past listen and read
    const active = tabs.find(b => b.dataset.step === st.step), ind = view.querySelector('.steps .ind');
    const place = () => { if (!ind.isConnected) return; ind.style.width = active.offsetWidth + 'px'; ind.style.transform = `translateX(${active.offsetLeft}px)`; };
    // the bar made narrower or wider (a desktop window, a fold opened, the column on the right coming or going): the
    // underline follows its tab (B8, 2026-12-01)
    stepInd.place = place;
    if (!stepInd.ro && window.ResizeObserver) stepInd.ro = new ResizeObserver(() => { if (stepInd.place) stepInd.place(); });
    if (stepInd.ro) { stepInd.ro.disconnect(); stepInd.ro.observe(view.querySelector('.steps')); }
    if (prev < 0) { ind.style.transition = 'none'; place(); requestAnimationFrame(() => { ind.style.transition = ''; }); } else requestAnimationFrame(place);
    const pane = view.querySelector('#pane');
    pane.style.setProperty('--dir', (prev > STEPS.indexOf(st.step) ? -14 : 14) + 'px');
    pane.classList.remove('pane-enter'); void pane.offsetWidth; pane.classList.add('pane-enter');
    // Switching steps far down the page: jump so the step bar sits under the header and the new content starts right below
    // it (the header comes back when scrolling up, so its height is always allowed for).
    if (same) { const top = view.querySelector('.study-head').getBoundingClientRect().bottom + scrollY - topBarH(); if (scrollY > top) scrollTo({ top, behavior: 'auto' }); }

