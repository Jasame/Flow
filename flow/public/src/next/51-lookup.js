  /* ---------- 查词 (word_lookup.py): any word from 单词's box or #/lookup/<词> ---------- */
  // The owner, 2026-12-08: 「查词的功能也要做」, then 「按推荐做」 (the plan page: the box on 单词, typing offers words, a form
  // finds its word, Chinese finds words by meaning, near spellings; AI only on request for what the dictionary lacks).
  // The words go in the request body, never in an address the server logs. The last LOOKUP_KEEP stay on this device only
  // (snapClear takes them on signing out or switching accounts: D2).
  const LOOKUP_RECENT = 'flow-lookup-recent', LOOKUP_KEEP = 20;
  function lookupRecent() { const r = load(LOOKUP_RECENT); return Array.isArray(r) ? r.filter(x => typeof x === 'string').slice(0, LOOKUP_KEEP) : []; }
  function lookupRemember(w) { save(LOOKUP_RECENT, [w, ...lookupRecent().filter(x => x !== w)].slice(0, LOOKUP_KEEP)); }
  function lookupHref(w) { return '#/lookup/' + encodeURIComponent(w); }
  // Esc on a tablet: back past every 查词 page to the one 查词 was opened from (04-home-app.js's HIST follows the
  // history), or to 单词 when 查词 was opened directly
  function lookupLeave() {
    let n = 0; while (n < HIST.length && /^#\/lookup(\/|$)/.test(HIST[HIST.length - 1 - n])) n++;
    if (n && n < HIST.length) history.go(-n); else location.replace('#/cards');
  }
  function lookupBox(q, id) {
    return `<form class="lk-form" id="${id || 'lkForm'}" role="search" autocomplete="off"><input class="lk-in" type="search" lang="en" enterkeyhint="search" autocapitalize="off" autocorrect="off" spellcheck="false"
      placeholder="查词：英文单词、词组或中文" aria-label="查词" maxlength="200" value="${esc(q || '')}"><button class="btn small" type="submit">查</button>
      <div class="lk-sug" role="listbox" aria-label="候选词" hidden></div></form>`;
  }
  // typing: words that start with it, the most common first; Enter or 查 opens the result
  // keep (查词 on a tablet): the words offered stay in their column (a row upright) instead of a list that drops down and
  // closes; the one opened is marked; Esc goes back to the page before (B8's 平板 design: 「esc 关掉回到原来的页」)
  function bindLookupBox(form, keep) {
    if (!form) return;
    const inp = form.querySelector('.lk-in'), box = form.querySelector('.lk-sug');
    let t = null, asked = '';
    const hide = () => { box.hidden = true; box.innerHTML = ''; };
    inp.oninput = () => {
      clearTimeout(t); const v = inp.value.trim();
      if (!/^[A-Za-z][A-Za-z' -]{1,39}$/.test(v)) return hide();
      t = setTimeout(async () => {
        asked = v;
        try {
          const r = await api('/api/next/lookup/suggest', { q: v });
          if (asked !== v || inp.value.trim() !== v) return;
          if (!r.words.length) return hide();
          const on = keep && keep.word;
          box.innerHTML = r.words.map(x => `<a class="lk-opt" role="option" href="${lookupHref(x.word)}"${on === x.word ? ' aria-selected="true"' : ''}><b lang="en">${esc(x.word)}</b>${lookupBrief(x)}</a>`).join('');
          // what was typed stays in the box on the word opened (not when it is the word already open: no page is drawn)
          if (keep) box.querySelectorAll('.lk-opt').forEach(a => { a.onclick = () => { if (a.getAttribute('href') !== location.hash) lookupView.typed = inp.value.trim(); }; });
          box.hidden = false;
        } catch (e) { hide(); }
      }, 180);
    };
    const shut = () => { clearTimeout(t); asked = ''; hide(); };
    inp.onkeydown = e => {
      if (e.key === 'Escape') { if (keep) lookupLeave(); else shut(); return; }
      if (!keep || box.hidden || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
      // ↑ ↓ along the words offered, Enter opens the one marked (a keyboard on the tablet)
      e.preventDefault();
      const o = [...box.querySelectorAll('.lk-opt')].filter(a => a.offsetParent !== null), k = o.findIndex(a => a.classList.contains('kb'));  // upright: the first 3 only are shown
      const to = o[Math.max(0, Math.min(o.length - 1, k + (e.key === 'ArrowDown' ? 1 : -1)))];
      o.forEach(a => a.classList.toggle('kb', a === to)); if (to) to.scrollIntoView({ block: 'nearest' });
    };
    if (!keep) inp.onblur = () => setTimeout(() => { if (!form.contains(document.activeElement)) shut(); }, 150);  // a tap on a word still lands
    if (keep && inp.value.trim()) inp.oninput();  // the words for what is in the box, at once
    form.onsubmit = e => {
      e.preventDefault();
      const kb = keep && box.querySelector('.lk-opt.kb');
      if (kb && kb.getAttribute('href') !== location.hash) { lookupView.typed = inp.value.trim(); location.hash = kb.getAttribute('href'); return; }
      if (kb) return;
      const v = inp.value.trim(); if (!keep) hide(); if (v) location.hash = lookupHref(v.slice(0, 200));
    };
  }

  async function lookupView(q) {
    document.body.classList.remove('reviewing', 'wreview');
    q = (q || '').trim().slice(0, 200);
    // a tablet (B8's 平板 design, 第 3 批): sideways the box, the words offered and 最近查过 in a column on the left, the entry
    // on the right; upright the words offered in a row under the box. What was typed stays in the box when one of the words
    // offered is opened (lookupView.typed), so the next one is a tap away.
    const tab = TABLET.matches, typed = lookupView.typed; lookupView.typed = '';
    const boxQ = tab && typed && q && q.toLowerCase().indexOf(typed.toLowerCase()) === 0 ? typed : q;
    view.innerHTML = tab
      ? `<h1 class="vh">查词</h1><div class="lk-split"><div class="lk-side">${lookupBox(boxQ)}<div id="lkSideRecent"></div></div><div id="lkOut" class="stack" aria-live="polite"></div></div>`
      : `<div class="wp-head"><a class="link small" href="#/cards">← 单词</a><h1 class="h1">查词</h1></div>${lookupBox(q)}<div id="lkOut" class="stack" aria-live="polite"></div>`;
    document.body.classList.toggle('wide-lktab', tab);  // 99-zy-words-tab.css; route() takes it off again (clearWide)
    bindLookupBox(document.getElementById('lkForm'), tab ? { word: q.toLowerCase() } : null);
    const out = document.getElementById('lkOut');
    const sideRecent = document.getElementById('lkSideRecent'); if (sideRecent) lookupRecentHTML(sideRecent, true);
    if (!q) { lookupRecentHTML(out); const i = view.querySelector('.lk-in'); if (i && (!TOUCH || findKey())) i.focus(); return; }  // ⌘K on a tablet's keyboard too (02-shell.js)
    out.innerHTML = '<p class="loading"><span class="spin"></span> 正在查…</p>';
    const tok = lookupView.tok = {};
    let o;
    try { o = await api('/api/next/lookup/find', { q }); }
    catch (e) { if (lookupView.tok === tok) out.innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
    if (lookupView.tok !== tok || !document.body.contains(out)) return;  // another look-up, or another page, since
    if (o.mode === 'zh') {
      const say = o.say ? sayAskHTML(o.say, o.q) : '';  // 这句话用英语怎么说 (55-say.js; the 内测版 only)
      out.innerHTML = say && !o.words.length ? say : say + (o.words.length ? `<p class="small muted">意思里有「${esc(o.q)}」的词，常用的在前：</p><div class="lk-list">${o.words.map(lookupRow).join('')}</div>`
        : `<p class="muted">词典里没有意思是「${esc(o.q)}」的词，换个说法试试。</p>`);
      return;
    }
    if (o.mode === 'pick') {
      out.innerHTML = `<p class="small muted">这是一段话，点一个词查：</p><div class="chips">${o.words.map(w => `<a class="chip" lang="en" href="${lookupHref(w)}">${esc(w)}</a>`).join('')}</div>`;
      return;
    }
    if (o.mode === 'bad') { out.innerHTML = '<p class="muted">请输入英文单词、词组或中文。</p>'; return; }
    if (o.entry) { lookupRemember(o.entry.lemma); if (sideRecent) lookupRecentHTML(sideRecent, true); lookupEntry(out, o); return; }
    lookupMissing(out, o);
  }
  // a word's line in a list follows 单词释义, as the word list's preview does (Chinese where there is no English entry)
  function lookupBrief(x) {
    const lang = definitionLang();
    if (lang === 'zh' || !x.meaning_en) return `<span class="muted small" data-zh>${esc(x.brief)}</span>`;
    const en = (x.meaning_en_ai ? aiTag() : '') + `<span lang="en" translate="no">${esc(x.meaning_en)}</span>`;
    return `<span class="muted small">${lang === 'both' && x.brief ? `<span data-zh>${esc(x.brief.split('；')[0])}</span> · ` : ''}${en}</span>`;
  }
  function lookupRow(x) { return `<a class="lk-row" href="${lookupHref(x.word)}"><b lang="en">${esc(x.word)}</b>${lookupBrief(x)}</a>`; }
  function lookupRecentHTML(out, rows) {
    const r = lookupRecent();
    if (rows) {  // the tablet's left column: one word a row
      out.innerHTML = r.length ? `<section class="lk-recent" aria-label="最近查过"><div class="row between"><b class="small muted">最近查过</b><button class="link small" type="button" id="lkClearS">清空</button></div>
        ${r.slice(0, 12).map(w => `<a class="lk-row" lang="en" href="${lookupHref(w)}"><b>${esc(w)}</b></a>`).join('')}</section>` : '';
      const c = document.getElementById('lkClearS'); if (c) c.onclick = () => { save(LOOKUP_RECENT, null); lookupRecentHTML(out, true); const o = document.getElementById('lkOut'); if (o && o.querySelector('#lkRecent')) lookupRecentHTML(o); toast('已清空'); };
      return;
    }
    out.innerHTML = r.length ? `<section class="stack-s" id="lkRecent"><div class="row between"><b class="small">最近查过</b><button class="link small" type="button" id="lkClear">清空</button></div>
        <div class="chips">${r.map(w => `<a class="chip" lang="en" href="${lookupHref(w)}">${esc(w)}</a>`).join('')}</div><p class="tiny muted">只存在这台设备上。</p></section>`
      : '<p class="muted small">输入英文单词、词组，或者中文意思。查过的词会留在这里（只存在这台设备上）。</p>';
    if (phase1On()) out.insertAdjacentHTML('beforeend', `<p class="small muted lk-say">也可以输入一整句中文，问这句话用英语怎么说。</p>${S.user ? '<a class="btn lk-mine" href="#/phrases">我的说法</a>' : ''}`);
    const b = document.getElementById('lkClear'); if (b) b.onclick = () => { save(LOOKUP_RECENT, null); lookupRecentHTML(out); toast('已清空'); };
  }
  // the learner's own card, or a button that adds the word (first review tomorrow, as a saved word)
  function lookupMine(o, word, meaning, ai) {
    const m = o.mine;
    if (m) return `<p class="lk-mine small">在你的单词本里 · ${m.known ? '已标为太简单' : m.mastered ? '已掌握' : m.state === 'new' ? '待学' : esc(dueText(m.due))} <a class="link" href="#/cards/find/${encodeURIComponent(word)}">看这张卡 ›</a></p>`;
    return `<button class="btn primary" type="button" id="lkAdd" data-w="${esc(word)}" data-m="${esc(meaning || '')}"${ai ? ' data-ai="1"' : ''}>加进复习</button>`;
  }
  function bindAdd() {
    const b = document.getElementById('lkAdd'); if (!b) return;
    b.onclick = () => saveCard({ text: b.dataset.w, meaning: b.dataset.m, context: '', pack: null, ai: b.dataset.ai === '1' }, b, b);  // ai: the card keeps that its meaning is AI's (exports say so)
  }
  function lookupEntry(out, o) {
    const e = o.entry, word = e.lemma;
    const senses = (e.meaning || '').split(/；|;/).map(s => s.trim()).filter(Boolean);
    const ex = (o.examples || []).slice(0, 2);
    // what a word card's back shows (A0 12-09, 50-words.js's parts): the picture or animation under the word (beside it on
    // a tablet held sideways, 99-zy-words-tab.css), then its roots, and after the examples its collocations and opposites
    const w = { kind: 'word', text: word, image: e.image || null, roots: e.roots || [], more: e.more, extras: e.extras || [] };
    const pic = picHTML(w), marked = e.marked || [];
    out.innerHTML = `<section class="card lk-card stack-s">
        ${(e.tags || []).indexOf('ielts') >= 0 ? '<div><span class="pill">雅思词汇</span></div>' : ''}
        <div class="lk-top${pic ? ' has-pic' : ''}">
        <div class="lk-head"><b class="lk-hw" lang="en">${esc(word)}</b><span class="lk-pron">${e.phonetic ? `<span class="lk-ipa">${phHTML(e.phonetic)}</span>` : ''}${sayIcon('id="lkSay"', '听 ' + word)}</span>${aiVoiceNote('读音由 AI 合成', 'span', 'lk-voice')}</div>
        ${pic}
        <div class="lk-def stack-s">${e.query && e.query.toLowerCase() !== word ? `<p class="small muted">「${esc(e.query)}」是 ${esc(word)} 的变形。</p>` : ''}
        ${e.meaning_held ? heldHTML(e) : `<div class="lk-senses" data-zh>${definitionHTML(e, senses.map(s => `<p>${esc(s)}</p>`).join(''))}</div>${senses.length ? meanBadHTML(e.lemma || word) : ''}`}</div></div>
        ${wordRootsHTML(w, true)}
        ${ex.length ? `<div class="lk-ex stack-s">${ex.map(x => `<p class="small"><span lang="en">${esc(x.text)}</span>${x.ai ? ' ' + aiTag() : ''}${x.zh ? `<br><span class="muted" data-zh>${esc(x.zh)}</span>` : ''}</p>`).join('')}</div>` : ''}
        ${moreHTML(w, 3, true)}${extrasHTML(w)}
        ${(e.confusable || []).length ? `<p class="small muted">容易和它混：<a class="link" lang="en" href="#/words/confuse/${encodeURIComponent(e.confusable[0].id)}">${esc([].concat(e.confusable[0].words).join(' / '))}</a></p>` : ''}
        ${e.image_marked && picHere() ? '<div class="xtra-marked tiny muted">你标过这张图不合适 <button class="link small" type="button" id="picBack">放回</button></div>' : ''}
        ${marked.length ? `<div class="xtra-marked tiny muted">你标为不对的：${marked.map(m => `<span><b>${esc(m.en)}</b> <button class="link small" type="button" data-xback="${m.id}" aria-label="放回 ${esc(m.en)}">放回</button></span>`).join('　')}</div>` : ''}
        ${lookupMine(o, word, word.indexOf(' ') >= 0 ? (e.meaning || '').slice(0, 300) : '')}</section>`;
    const say = document.getElementById('lkSay'); if (say) say.onclick = () => CLIP.word({ text: word, audio: e.audio || {} });
    bindMeanBad(out);
    bindPic(out, w); bindExtras(out, w);
    if (!S.user) {  // a guest: marking a picture or a collocation needs an account
      out.querySelectorAll('.wpic-bad, .xbad-open').forEach(b => { b.onclick = ev => { ev.stopPropagation(); needLogin('登录后可以标出不对的图和搭配。'); }; });
    }
    // 放回: shown again, the entry drawn again (as the word's details do)
    const tok = lookupView.tok, again = async () => {
      try { const r = await api('/api/next/lookup/find', { q: o.q }); if (lookupView.tok === tok && document.body.contains(out) && r.entry) lookupEntry(out, r); } catch (x) { /* it stays as it is */ }
    };
    const pb = out.querySelector('#picBack'); if (pb) pb.onclick = async () => {
      pb.disabled = true;
      try { await api('/api/next/vocab/image-unflag', { w: e.image_marked.w }); toast('已放回'); again(); } catch (x) { toast(x.message); pb.disabled = false; }
    };
    out.querySelectorAll('[data-xback]').forEach(b => { b.onclick = async () => {
      b.disabled = true;
      try { await api('/api/next/vocab/extra-unflag', { id: +b.dataset.xback }); toast('已放回'); again(); } catch (x) { toast(x.message); b.disabled = false; }
    }; });
    bindAdd();
  }
  function lookupMissing(out, o) {
    const near = o.near || [];
    // the AI's explanation first, the near spellings under it: a slip of the keys is one tap away (the owner 12-09)
    const auto = o.ai_auto && S.user && !o.ai;
    out.innerHTML = `<section class="card lk-card stack-s"><p>词典里没有「${esc(o.q)}」。</p>
        ${auto ? '<div id="lkAi" class="stack-s"></div>' : ''}
        ${near.length ? `<p class="small">${auto ? '是不是拼错了？你要找的可能是：' : '你是不是要找：'}</p><div class="lk-list">${near.map(lookupRow).join('')}</div>` : ''}
        ${auto ? '' : '<div id="lkAi" class="stack-s"></div>'}</section>`;
    const box = document.getElementById('lkAi');
    if (o.ai && o.ai.held) { box.innerHTML = '<p class="small muted">这个词的 AI 解释有人报错，正在复核，先不显示。</p>'; return; }
    if (o.ai) { lookupAi(box, o, o.ai); return; }
    if (!o.ai_ok) return;
    const button = note => {
      box.innerHTML = `<button class="btn" type="button" id="lkAsk">${near.length && !auto ? '都不是，' : ''}让 AI 解释</button><p class="tiny muted">${note || '只把这个词发给 AI；解释给所有人共用。'}</p>`;
      document.getElementById('lkAsk').onclick = ev => {
        if (!S.user) return needLogin('登录后可以让 AI 解释词典里没有的词。');
        const b = ev.currentTarget; b.disabled = true; b.innerHTML = '<span class="spin"></span> AI 正在解释…';
        ask(e => { b.disabled = false; b.textContent = '让 AI 解释'; if (e.code !== 'guardian') toast(e.message); });
      };
    };
    const tok = lookupView.tok;
    async function ask(failed) {
      try {
        const r = await api('/api/next/lookup/ai', { q: o.q, request_id: sameRid('lk', [o.q]) });
        if (lookupView.tok !== tok || !document.body.contains(box)) return;  // another look-up since
        if (r.held) { box.innerHTML = '<p class="small muted">这个词的 AI 解释有人报错，正在复核，先不显示。</p>'; return; }
        lookupAi(box, o, r.ai);
      } catch (e) { if (lookupView.tok === tok && document.body.contains(box)) failed(e); }
    }
    // Asked by itself (the owner 12-09): this page opens only from 查 / Enter, a word tapped or a link, never while typing.
    // Today's 20 used up, or anything else in the way: the button again, with why.
    if (auto) {
      box.innerHTML = '<p class="small muted"><span class="spin"></span> 正在请 AI 解释…</p>';
      ask(e => button(e.code === 'lookup_day' ? '今天的 AI 解释次数用完了，北京时间 00:00 以后可以再点这里。' : ''));
      return;
    }
    button();
  }
  function lookupAi(box, o, ai) {
    if (!ai.known) {
      box.innerHTML = `<p class="small">${aiTag()} <span>AI 认为这可能不是英语里常用的词或词组。</span>${(ai.spellings || []).length ? '<span>你是不是要找：</span>' : ''}</p>${(ai.spellings || []).length ? `<div class="chips">${ai.spellings.map(w => `<a class="chip" lang="en" href="${lookupHref(w)}">${esc(w)}</a>`).join('')}</div>` : ''}`;
      return;
    }
    lookupRemember(o.q.toLowerCase());
    const en = uiLang() === 'en';  // the answer is in the page's language: English senses get 「看中文」
    box.innerHTML = `<div class="lk-ai stack-s">${aiMark()}
        <p class="small muted" lang="en">${esc((ai.pos || []).join(' '))}</p><div class="lk-senses"${en ? ' data-ex-block' : ' data-zh'}>${(ai.senses || []).map(s => `<p${exEn(s) ? ' data-ex' : ''}>${esc(s)}</p>`).join('')}</div>
        <p class="small"><span lang="en">${esc(ai.example)}</span>${ai.translation ? `<br><span class="muted" data-zh>${esc(ai.translation)}</span>` : ''}</p>
        <div class="row">${lookupMine(o, o.q.toLowerCase(), (ai.senses || []).join('；'), true)}<button class="link small" type="button" id="lkWrong">这条不对</button></div></div>`;
    bindAdd();
    document.getElementById('lkWrong').onclick = async () => {
      if (!S.user) return needLogin('登录后可以报告解释不对。');
      try { await api('/api/next/lookup/flag', { q: o.q }); box.innerHTML = '<p class="small muted">谢谢，这条解释已经先撤下，我们会复核。</p>'; }
      catch (e) { toast(e.message); }
    };
  }
