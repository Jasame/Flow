  // no lookbehind assertion here: Safari before iOS 16.4 cannot parse one, and then none of next.js runs (2026-11-25)
  const SIDE_OPTS = { side: true };  // on a wide screen, a panel beside the text (02-shell.js openSheet)
  // As next_service.sentences: never an end after a title ("Hi Mr. Chen"), e.g., i.e., vs.; after etc., a.m., p.m., U.S.
  // only before a capital ("at 9 a.m. Please …" ends, "9 a.m. on Monday" goes on).
  const SENT_NO_END = /\b(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|Mt|e\.g|i\.e|vs|cf)\.$/, SENT_END_BEFORE_CAPITAL = /\b(?:etc|a\.m|p\.m|U\.S|U\.K|No|approx)\.$/;
  // a paragraph (blank line) or a list item (- • 1. a) at a line's start) begins a sentence; a list's 「1.」 never ends one
  const SENT_BLOCK = /(\n[ \t]*\n\s*|\n(?=[ \t]*(?:[-•*·–]|\d{1,2}[.)]|[a-zA-Z]\))[ \t]))/, SENT_LIST_NO = /^(?:\d{1,2}|[a-zA-Z])\.$/;
  function splitSentences(body) {
    const blocks = body.trim().split(SENT_BLOCK), out = [];
    for (let b = 0; b < blocks.length; b += 2) {
      const parts = blocks[b].trim().replace(/([.!?]["”’]?)(\s+)/g, '$1\u0001$2\u0001').split('\u0001'), first = out.length;
      for (let k = 0; k < parts.length; k += 2) {
        const s = parts[k], prev = out.length > first ? out[out.length - 1] : null, cap = !!s[0] && s[0] !== s[0].toLowerCase();
        if (prev != null && (SENT_NO_END.test(prev) || (SENT_END_BEFORE_CAPITAL.test(prev) && !cap) || (out.length === first + 1 && SENT_LIST_NO.test(prev)))) out[out.length - 1] += parts[k - 1] + s;
        else out.push(s);
      }
    }
    return out.map(s => s.trim()).filter(Boolean);
  }
  function findContext(term, ls) { const t = term.toLowerCase(); return ls.find(s => s.toLowerCase().includes(t)) || ''; }

  // opts.own: the sentence is the learner's own (a correction, what they said): 查词 1.1's 「在这句里」 keeps nothing of it
  async function lookupSheet(word, sentence, pack, mine, opts) {
    HELP.use('lookup', pack);  // help for that text's 理解 questions (20-study.js)
    if (mine && S.user) api('/api/next/vocab/met', { word }).then(r => { if (r.card && r.card.moved) toast('这个词在你的复习里，查了说明还不熟，已提前安排复习'); }).catch(() => {});
    openSheet(`<p class="loading"><span class="spin"></span></p>`, null, SIDE_OPTS);
    let e = null;
    try { e = (await api('/api/next/lookup?w=' + encodeURIComponent(word))).entry; } catch (x) { /* show fallback */ }
    const meaning = e ? e.meaning : '';
    // The recorded pronunciation when there is one (it plays in every browser, WeChat's too); else the browser voice.
    const sayWord = () => (e && e.audio && (e.audio.us || e.audio.uk) ? CLIP.word({ text: e.word, audio: e.audio }) : TTS.word(e ? e.word : word));
    const mt = MAT[pack];
    // This text's own gloss (本篇词汇) says what the word means here; the dictionary lists every sense.
    const here = mt && (mt.vocabulary || []).find(v => { const t = v.term.toLowerCase(); return t === word.toLowerCase() || (e && t === e.lemma); });
    if (e && mt) { (mt._looked = mt._looked || new Map()).set(e.lemma, { word: e.lemma, meaning: meaning.split('；').slice(0, 2).join('；').slice(0, 40), sentence }); if (mt._onLook) mt._onLook(); }
    openSheet(`<div class="stack">
      ${wordHead(e ? e.word : word, e ? e.phonetic : '', e && e.lemma !== word.toLowerCase() ? ' · 原形 ' + e.lemma : '')}
      ${e && (e.tags || []).indexOf('ielts') >= 0 ? '<div><span class="pill">雅思词汇</span></div>' : ''}
      ${here && !(e && e.meaning_en && definitionLang() === 'en') ? `<div class="here"><span class="pill green">在这篇里</span> <span data-zh>${esc(here.meaning)}</span></div>` : ''}
      ${e && e.meaning_held ? (here ? '' : heldHTML(e)) : `<div class="mean${here ? ' dict' : ''}"${e ? ' data-zh' : ''}>${e ? definitionHTML(e, esc(meaning).replace(/；|;/g, '<br>')) : '<span class="muted">词典里没有这个词，可以先收藏，复习时再查。</span>'}</div>${e && meaning ? meanBadHTML(e.lemma) : ''}`}
      ${e && e.example ? `<div class="small muted text">${esc(e.example)}</div>` : ''}
      ${e && e.confusable && e.confusable.length ? e.confusable.map(g => `<div class="cf-hint"><div><span class="pill amber">容易混</span> <b class="en">${esc(g.words.join(' / '))}</b></div>
        <div class="tiny muted" data-zh>${esc(g.how)}</div><a class="link small" href="#/words/confuse/${encodeURIComponent(g.id)}" data-close>辨析练习 →</a></div>`).join('') : ''}
      <div class="card sunk small text">${esc(sentence)}</div>
      ${sentence && /[A-Za-z]/.test(word) ? '<div id="senseBox" class="stack-s"><button class="btn small" type="button" id="senseAsk">这个词在这句里是什么意思？</button><span class="tiny muted">AI 解释，只发这个词和这一句</span></div>' : ''}
      <div class="row"><button class="btn primary" id="saveW">${ICON.star.replace('<svg', '<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"')}加进复习</button><button class="btn" id="saveS">收藏整句</button><button class="btn" id="exS">✦ AI 讲解整句</button></div>
      <a class="link small" id="fullW" href="${lookupHref(e ? e.lemma : word)}" data-close>完整释义 ›</a>
      <button class="btn ghost" data-close>关闭</button></div>`, card => {
      card.querySelectorAll('#sayW, .tapsay').forEach(b => { b.onclick = sayWord; }); bindMeanBad(card);
      card.querySelector('#saveW').onclick = () => saveCard({ text: e ? e.lemma : word, meaning: here ? (meaning ? here.meaning + '；' + meaning : here.meaning) : meaning, context: sentence, pack, ai: !!here }, card.querySelector('#saveW')).then(ok => {
        if (!ok || !mt) return;
        const forms = new Set([word.toLowerCase(), e ? e.lemma : word.toLowerCase()]);
        mt.mine = (mt.mine || []).concat([...forms].map(f => ({ form: f, id: 0 })));
        document.querySelectorAll('#reader .w').forEach(w => { if (forms.has(w.dataset.w.toLowerCase())) w.classList.add('mine'); });
        if (mt._onLook) mt._onLook();
      });
      card.querySelector('#saveS').onclick = () => saveCard({ text: sentence, meaning: '', context: '', pack }, card.querySelector('#saveS'));
      card.querySelector('#exS').onclick = () => explainSheet(sentence, pack);
      const sa = card.querySelector('#senseAsk'); if (sa) sa.onclick = () => senseAsk(card.querySelector('#senseBox'), word, sentence, pack);
    }, SIDE_OPTS);
    sayWord();
  }
  // 查词 1.1: what the word means in this sentence (word_lookup.sense, AI on request). Only the word and the sentence go; a
  // sentence of Flow's own text is kept for everyone (shared, with 「这条不对」), any other is used and dropped (no 「这条不对」:
  // nothing was kept to correct, D2).
  async function senseAsk(box, word, sentence, pack) {
    if (!S.user) return needLogin('登录后可以让 AI 解释这个词在这句里的意思。');
    const b = box.querySelector('#senseAsk'); b.disabled = true; b.innerHTML = '<span class="spin"></span> AI 正在看这一句…';
    try {
      const r = await api('/api/next/lookup/sense', { word, sentence, pack: pack || null, request_id: sameRid('ls', [word, sentence, pack || null]) });
      if (r.held) { box.innerHTML = '<p class="small muted">这条 AI 解释有人报错，正在复核，先不显示。</p>'; return; }
      const x = r.sense, en = r.lang === 'en', zh = en ? ' lang="en" data-ex' : ' data-zh';  // an English page's explanation is English: 「看中文」 under it
      box.innerHTML = `<div class="card sunk stack-s"${en ? ' data-ex-block' : ''}>${aiMark()}
        ${x.phrase ? `<p class="small">在这句里是词组「${esc(x.phrase)}」的一部分</p>` : ''}
        <p><span class="muted small" lang="en">${esc(x.pos)}</span> <span${zh}>${esc(x.sense)}</span></p>${x.note ? `<p class="small muted"${zh}>${esc(x.note)}</p>` : ''}
        ${r.shared ? '<button class="link small" type="button" id="senseWrong">这条不对</button>' : ''}</div>`;
      const w = box.querySelector('#senseWrong');
      if (w) w.onclick = async () => {
        try { await api('/api/next/lookup/sense/flag', { word, sentence, pack }); box.innerHTML = '<p class="small muted">谢谢，这条解释已经先撤下，我们会复核。</p>'; }
        catch (e) { toast(e.message); }
      };
    } catch (e) { b.disabled = false; b.textContent = '这个词在这句里是什么意思？'; if (e.code !== 'guardian') toast(e.message); }
  }
  // 查词 1.1: English in a correction or a model answer (B9's writing, B3's speaking) taps like a text's words: tapToLookup(el,
  // {pack, own}) wraps each word of el's text in a span once (not inside inputs, buttons, links or [data-notap]) and opens
  // the word card with the sentence it is in. own: the learner's own words (nothing of them is kept by 「在这句里」).
  // not: controls, a learner's struck-out words (del), score bars (.vbar's i carries data-w: its width, B3), and text the
  // English page looks up whole ([data-zh], [data-ex]: split into words it would no longer be found, B9)
  const TAP_SKIP = 'input,textarea,button,a,select,del,.vbar,[data-notap],[data-zh],[data-ex],.wt,script,style';
  function tapToLookup(el, opts) {
    if (!el || el.dataset.tapped) return;
    el.dataset.tapped = '1'; opts = opts || {};
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, { acceptNode: n => (/[A-Za-z]{2}/.test(n.nodeValue) && !(n.parentElement && n.parentElement.closest(TAP_SKIP)) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT) });
    const nodes = []; while (walk.nextNode()) nodes.push(walk.currentNode);
    nodes.forEach(n => {
      const frag = document.createDocumentFragment(), re = /[A-Za-z]+(?:['’-][A-Za-z]+)*/g, s = n.nodeValue; let at = 0, m;
      while ((m = re.exec(s))) {
        if (m.index > at) frag.appendChild(document.createTextNode(s.slice(at, m.index)));
        const w = document.createElement('span'); w.className = 'wt'; w.dataset.w = m[0].replace(/’/g, "'"); w.textContent = m[0]; frag.appendChild(w); at = m.index + m[0].length;
      }
      if (at < s.length) frag.appendChild(document.createTextNode(s.slice(at)));
      n.parentNode.replaceChild(frag, n);
    });
    el.addEventListener('click', ev => {
      const w = ev.target.closest && ev.target.closest('.wt'); if (!w || !el.contains(w) || String(getSelection()).trim()) return;
      // the sentence it is in, cut from el's whole text (marks such as <b> or <ins> may sit inside one, B9): the one that
      // covers where the tapped word starts
      let at = 0; const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      while (walk.nextNode()) { const n = walk.currentNode; if (w.contains(n)) break; at += n.nodeValue.length; }
      const text = el.textContent; let sent = '', from = 0;
      splitSentences(text).some(s => { const k = text.indexOf(s, from); if (k < 0) return false; from = k + s.length; if (at < from) { sent = s; return true; } return false; });
      LONG.other(); TTS.stop();  // a text being read waits where it was (继续 after); an AI reply being said stops (B3)
      lookupSheet(w.dataset.w, (sent || text).slice(0, 300), opts.pack || null, false, { own: !!opts.own });
    });
  }
  async function explainSheet(sentence, pack) {
    if (!S.user) { needLogin('登录后，AI 会结合知识图谱讲解这句话的结构、语气和可模仿的句型。'); return; }
    HELP.use('explain', pack);
    openSheet(`<div class="stack"><div class="kicker">AI 讲解</div><div class="text" id="sheetTitle">${esc(sentence)}</div><p class="loading"><span class="spin"></span> 正在分析这句话…</p></div>`, null, SIDE_OPTS);
    try {
      const r = await api('/api/next/explain', { pack, sentence, request_id: sameRid('nx', [pack, sentence, level()]) });
      const x = r.result;
      if (MAT[pack] && x.translation) MAT[pack].sentence_zh = Object.assign({}, MAT[pack].sentence_zh, { [sentence]: x.translation });  // 中文辅助: under it from now on
      // 「看中文」 (31-ex-zh.js) sits under the explanation itself, above the pattern and 关闭: its own block
      const why = `${x.structure ? `<div class="small muted" data-ex>${esc(x.structure)}</div>` : ''}
        ${x.points.map(p => `<div class="pt"><b>${esc(p.text)}</b><span class="small" data-ex>${esc(p.note)}</span>${p.node ? `<span>${nodeChip({ id: p.node, title: p.node_title || p.node, status: 'met' })}</span>` : ''}</div>`).join('')}`;
      openSheet(`<div class="stack explain enter"><div class="row between"><div class="kicker">AI 讲解</div>${aiTag()}<span class="say-pair"><button class="icon-btn say-btn" id="sayS" type="button" aria-label="朗读这句（AI 朗读）">${ICON.speak}</button>${aiVoiceNote('AI 合成', 'span')}</span></div>
        <div class="text" id="sheetTitle">${esc(sentence)}</div>
        <div class="tr" data-zh>${esc(x.translation)}</div>${why.trim() ? `<div class="stack" data-ex-block>${why}</div>` : ''}
        ${x.pattern ? `<div class="card sunk stack-s"><div class="kicker">可模仿的句型</div><div class="frame">${esc(x.pattern.frame)}</div>${x.pattern.example ? `<div class="text small">${esc(x.pattern.example)}</div>` : ''}<div><button class="btn small" id="savePat">收藏这个句型</button></div></div>` : ''}
        <button class="btn ghost" data-close>关闭</button></div>`, card => {
        card.querySelector('#sayS').onclick = () => TTS.say(sentence, null, null, { pack, rate: 1 });  // an import's sentence: its owner's file
        card.querySelectorAll('.node-chip').forEach(a => a.addEventListener('click', closeSheet));
        const sp = card.querySelector('#savePat'); if (sp) sp.onclick = () => saveCard({ text: x.pattern.frame, meaning: '句型' + (x.pattern.example ? '｜例：' + x.pattern.example : ''), context: sentence, pack, ai: true }, sp);
      }, SIDE_OPTS);
    } catch (e) { openSheet(`<div class="stack"><p class="err">${esc(e.message)}</p><button class="btn" data-close>关闭</button></div>`, null, SIDE_OPTS); }
  }
  async function saveCard(c, btn, from) {
    if (!S.user) { needLogin('登录后才能收藏，并按遗忘曲线提醒你复习。'); return false; }
    try {
      const r = await api('/api/next/cards', c);
      toast(r.existing ? '已经在复习里了，已更新原句' : '已收藏，会按遗忘曲线提醒你复习');
      if (btn) { btn.classList.add('on'); if (btn.classList.contains('btn')) { btn.disabled = true; btn.textContent = r.existing ? '已在复习里 ✓' : '已收藏 ✓'; } }
      if (!r.existing) flyToBank(c.text, btn || from);
      return true;
    } catch (e) { toast(e.message); return false; }
  }
  // A small label flies from where you saved it to the 单词 tab, so you see where it went.
  function flyToBank(text, fromEl) {
    const tab = document.querySelector('[data-nav="cards"]');
    if (!tab) return;
    if (!REDUCED && fromEl && fromEl.getBoundingClientRect) {
      const a = fromEl.getBoundingClientRect(), b = tab.getBoundingClientRect();
      const f = document.createElement('div'); f.className = 'flyer'; f.textContent = text.length > 24 ? text.slice(0, 22) + '…' : text;
      f.style.left = a.left + 'px'; f.style.top = a.top + 'px'; document.body.appendChild(f);
      requestAnimationFrame(() => requestAnimationFrame(() => { f.style.transform = `translate(${b.left + b.width / 2 - a.left - 30}px, ${b.top - a.top}px) scale(.5)`; f.style.opacity = '0'; }));
      setTimeout(() => f.remove(), 700);
    }
    setTimeout(() => { tab.classList.remove('bump'); void tab.offsetWidth; tab.classList.add('bump'); }, REDUCED ? 0 : 520);
  }

