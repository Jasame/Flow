  /* ---------- 写作批改 (练习 → 说和写; PRODUCT-CHANGES 第 4 条, 2026-11-27) ----------
     A learner's own essay or email, pasted with its line breaks (learner2 wanted to practise essays, learner3 to have a
     work email corrected), marked by the AI (writing_service.py, POST /api/next/writing): a comment, each corrected
     sentence in 用出来's format (你写的, struck through, over 改对之后, then each change with its reason and grammar
     point), the whole text corrected, and the corrections put into 错题本. 四六级作文 gets the writing test's four scores
     and the 15-point band they fall in (an estimate, never an official score); 工作邮件 its greeting, paragraphs,
     closing and tone checked. 中译英: one Chinese sentence (one of ours, or a 六级 translation pasted in), the learner's
     English marked the same way. #/write/<type>; each time stays in 练习记录 (kind write). */
  const WRITE_TYPES = [['cet', '四六级作文'], ['email', '工作邮件'], ['free', '自由写'], ['zh2en', '中译英']];
  const WRITE_TASK = { cet: ['作文题目（可不填）', '比如：Write an essay on the importance of reading. You should write at least 150 words.'],
    email: ['这封邮件要做什么（可不填）', '比如：回复客户，说明交货要推迟一周'], free: ['题目或要求（可不填）', '比如：写写你最近读的一本书'] };
  // 中译英's own sentences (语流原创, written for this page): everyday, 四六级-style and work lines; any other can be pasted in
  const WRITE_ZH = ['越来越多的年轻人选择在周末去博物馆参观。', '学好一门外语，最重要的是坚持每天练习。', '这家公司去年推出了一款面向老年人的手机应用。',  // i18n: keep (Chinese to translate)
    '由于天气原因，原定明天的会议推迟到下周一。', '春节是中国最重要的传统节日，家人通常会团聚在一起吃年夜饭。', '我们希望通过这次合作，进一步扩大在海外市场的影响。',  // i18n: keep (Chinese to translate)
    '随着网上购物的普及，快递行业发展得非常迅速。', '如果你对这个方案有任何建议，请在周五之前告诉我。'];  // i18n: keep (Chinese to translate)
  const WRITE_DIMS = { content: '内容切题', organization: '结构衔接', accuracy: '语言准确', range: '词汇句式' };
  const WRITE_EMAIL = { greeting: '称呼', paragraphs: '分段', closing: '结尾和落款', tone: '语气' };
  // A failed read must not be mistaken for a free slot during migration or editing.
  function writeSlotValue(slot) {
    try { return JSON.parse(localStorage.getItem(localKey(slot))); } catch (e) { return undefined; }
  }
  const legacyPrompts = owner => ['flow-next-draft-write-zh:' + owner, 'flow-next-draft-write-zh'];
  function transferTranslation(prefix, revisions, owner) {
    const pair = ['write-zh-prompt', 'write-zh2en'].map(key => {
      const source = prefix + key, dest = draftSlot(key, owner), raw = revisions.get(source);
      const d = writeSlotValue(source);
      if (d && d.who === 'guest' && !draftExpired(d) && typeof d.v === 'string' && d.v.trim() &&
          JSON.stringify(d) === raw) {
        pendingTransfers.set(dest, { owner, source, at: d.at });
        return { source, dest, raw, next: JSON.stringify({ ...d, who: owner }) };
      }
    });
    if (!pair.every(Boolean)) return;
    // A signed-in legacy prompt is also an occupied slot, even before opening this view.
    if (legacyPrompts(owner).some(key => {
      const d = writeSlotValue(key);
      return d === undefined || (d && d.who === owner && d.v);
    })) return;
    try {
      for (const part of pair) {
        part.before = localStorage.getItem(part.dest);
        const d = JSON.parse(part.before);
        if (d && (d.who !== owner || !draftExpired(d))) return;
      }
      // Keep both guest sources available for copying until both writes are verified.
      let done = false;
      try {
        for (const { source, dest, raw, next, before } of pair) {
          if (localStorage.getItem(source) !== raw || localStorage.getItem(dest) !== before) return;
          localStorage.setItem(dest, next);
          if (localStorage.getItem(dest) !== next) return;
        }
        done = true;
      } finally {
        if (!done) for (const { dest, next, before } of pair) {
          if (localStorage.getItem(dest) !== next) continue;
          if (before === null) localStorage.removeItem(dest);
          else localStorage.setItem(dest, before);
        }
      }
      for (const { dest } of pair) pendingTransfers.delete(dest);
      for (const { source, raw } of pair) if (localStorage.getItem(source) === raw) localStorage.removeItem(source);
    } catch (e) { /* Storage unavailable. Never fall back to per-slot migration. */ }
  }
  function writeGuestNote() {
    return S.user ? '' : `<span translate="no">${zhEn('访客草稿仅限本页，刷新或关闭前请先登录或复制。', 'Guest drafts stay on this page. Sign in or copy your draft before you refresh or leave.')}</span> `;
  }
  async function writeView(type) {
    const goal = S.home && S.home.profile && S.home.profile.goal;
    const cur = WRITE_TYPES.some(t => t[0] === type) ? type : load('flow-next-write-type') || (goal === 'work' ? 'email' : goal === 'exam' ? 'cet' : 'free');
    if (cur !== type) { location.replace('#/write/' + cur); return; }
    save('flow-next-write-type', cur);
    const zh2en = cur === 'zh2en', max = zh2en ? 800 : 4000;
    view.innerHTML = `<div><a class="link small hit44" href="#/practice">← 练习</a></div><h1 class="h1">写作批改</h1>
      <span class="muted small">贴一篇作文或邮件（保留换行），AI 逐句改错，再给一版改好的全文；改出来的错误进错题本。</span>
      <div class="seg wr-types section" role="tablist" aria-label="写作类型">${WRITE_TYPES.map(([k, l]) => `<a role="tab" href="#/write/${k}" aria-selected="${k === cur}">${l}</a>`).join('')}</div>
      ${zh2en ? `<div class="card flat task stack-s"><div class="row between"><b>把这句中文译成英文</b><button class="link small" id="wrNext" type="button">换一句</button></div>
          <textarea id="wrTask" data-zh aria-label="要翻译的中文" rows="2" maxlength="300" lang="zh" placeholder="也可以贴一句六级翻译题的中文"></textarea></div>`
        : `<label class="stack-s"><span class="small muted">${WRITE_TASK[cur][0]}</span><textarea id="wrTask" data-draft="write-task-${cur}" rows="2" maxlength="600" placeholder="${esc(WRITE_TASK[cur][1])}"></textarea></label>`}
      <textarea id="wrIn" data-draft="write-${cur}" aria-label="${zh2en ? '你的英文译文' : '你写的英文'}" rows="${zh2en ? 3 : 12}" maxlength="${max}" lang="en" data-submit="#wrGo" placeholder="${zh2en ? '译成英文…' : cur === 'email' ? 'Dear …,' : 'Write or paste here…'}"></textarea>
      <p class="tiny muted wr-note">${writeGuestNote()}会交给 AI 批改，也会存进你的练习记录 180 天。别贴别人的电话、地址、身份证号和公司的保密内容；邮件里的人名可以换成 A、B。</p>
      <div class="row between"><span class="counter" id="wrN"></span><button class="btn primary" id="wrGo">AI 批改</button></div>
      <div id="wrOut"></div><div class="hist-host"></div><div id="wrIelts"></div>`;
    historyFold(view.querySelector('.hist-host'), 'write', 'write-' + cur);  // 之前练过 (86-history.js)
    iwEntry(view.querySelector('#wrIelts'));  // 雅思写作练习 (49-write-ielts.js): only when it is on and has questions
    const ta = view.querySelector('#wrIn'), task = view.querySelector('#wrTask'), n = view.querySelector('#wrN');
    const words = () => (ta.value.match(/[A-Za-z]+(?:'[A-Za-z]+)?/g) || []).length;
    const count = () => { const w = words(); n.textContent = zh2en ? `${ta.value.length} / ${max}` : `${w} 词`; n.classList.toggle('warn', !zh2en && w > 600); };
    ta.addEventListener('input', count); count();
    if (zh2en) {
      // The prompt travels with the translation through the same page-scoped draft sweep.
      const owner = snapOwner(), slot = draftSlot('write-zh-prompt', owner);
      const keys = owner === 'guest' ? [] : legacyPrompts(owner);
      if (owner !== 'guest') offerDraftCopy(task, slot, owner);
      const mine = d => d && d.who === owner && typeof d.v === 'string';
      const current = writeSlotValue(slot);
      const prior = current === null && keys.map(load).find(mine);
      const kept = mine(current) && !draftExpired(current) ? current.v : prior ? prior.v : '';
      const keep = (v, onlyIfEmpty = false) => {
        if (!task.isConnected || owner !== snapOwner()) return;
        const before = writeSlotValue(slot);
        if (before !== null && (onlyIfEmpty || !before || before.who !== owner)) return;
        const next = v ? { who: owner, v, at: Date.now() } : null;
        save(slot, next);
        const saved = writeSlotValue(slot);
        if (next ? !mine(saved) || saved.at !== next.at || saved.v !== v : saved !== null) return;
        // Remove only this account's old copies after confirming the new value.
        for (const key of keys) if (mine(load(key))) save(key, null);
      };
      if (prior) keep(kept, true);
      let k = Math.max(0, WRITE_ZH.indexOf(kept));
      task.value = kept || WRITE_ZH[k];
      task.oninput = () => keep(task.value.trim() ? task.value : null);
      // A visitor may translate the default sentence without ever editing it.
      const keepDefault = e => {
        if (!e.isTrusted || !ta.value.trim()) return;
        if (task.value.trim()) keep(task.value, true);
        ta.removeEventListener('input', keepDefault);
      };
      if (!kept) ta.addEventListener('input', keepDefault);
      view.querySelector('#wrNext').onclick = () => {
        if (!task.isConnected || owner !== snapOwner()) return;
        k = (k + 1) % WRITE_ZH.length; task.value = WRITE_ZH[k]; keep(task.value);
        ta.value = ''; draftDone('write-zh2en'); count(); view.querySelector('#wrOut').innerHTML = '';
      };
    }
    view.querySelector('#wrGo').onclick = async e => {
      if (!S.user) { needLogin('登录后 AI 会逐句批改你写的作文或邮件。'); return; }
      if (zh2en ? !task.value.trim() : words() < 10) { toast(zh2en ? '先写下要翻译的中文' : '至少写 10 个英文词'); return; }
      if (zh2en && words() < 2) { toast('先写下你的英文译文'); return; }
      const btn = e.currentTarget, out = view.querySelector('#wrOut'); btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 正在批改…';
      const owner = snapOwner(), prompt = task.value, clearSent = submittedDraft(ta);
      // 换一句 reuses the textarea and the result container for the next prompt.
      const current = () => out.isConnected && owner === snapOwner() && task.value === prompt;
      try {
        const mine = ta.value, q = sameRid('wr', [cur, mine, prompt]), x = (await api('/api/next/writing', { type: cur, text: mine, task: prompt, request_id: q })).result;
        if (!current()) return;
        out.innerHTML = writeResult(x) + '<div class="redo-host"></div>';
        redoOffer(out.querySelector('.redo-host'), { rid: q }, mine);  // 改完再写一遍 (86-history.js): the corrected places, written again
        out.querySelectorAll('.wr-bars i').forEach(i => { i.style.width = i.dataset.w + '%'; });
        writeTap(out);
        const cp = out.querySelector('#wrCopy');
        if (cp) cp.onclick = () => copyOut(x.corrected, true, '已复制改好的全文');  // AI's correction: with its mark
        clearSent(); bringIntoView(out);
      } catch (x) { if (current()) toast(x.message); }
      finally { btn.disabled = false; btn.textContent = current() ? '再批改一次' : 'AI 批改'; }
    };
  }
  // 逐句改错 and 改好的全文: the two blocks every marking has (雅思写作练习 shows them too, 49-write-ielts.js)
  // 查词 1.1 (B2's tapToLookup, 30-lookup.js): the corrected English taps like a text's words and opens the same word card.
  // Only what was corrected: the learner's own sentence may hold a misspelt word (nothing to look up, and a card made
  // from it would carry a wrong example); scores, reasons and the question stay plain. own: it is still the learner's
  // writing, so nothing of the sentence is kept by the card's AI. Called after the marking is drawn (here, 雅思写作练习
  // and 练习记录); one grey line says the words can be tapped (no line under each word).
  const WRITE_TAP = '<div class="tiny muted wr-tap">改好的英文里，点一个词可以查。</div>';
  function writeTap(root) { root.querySelectorAll('.wr-sent .fixed, .wr-fixed').forEach(el => tapToLookup(el, { pack: null, own: true })); }
  function writeSentences(x) {
    const fixes = x.fixes || [], sents = x.sentences || [];
    const change = f => `<div class="change"><span class="ft"><del>${esc(f.from)}</del> → <ins>${esc(f.to)}</ins></span><span class="why" data-ex>${esc(f.why)}</span>${f.node ? `<span>${nodeChip({ id: f.node, title: f.node_title || f.node, status: 'watch' })}</span>` : ''}</div>`;
    return sents.length ? `<div class="stack-s"><h2 class="h2">逐句改错</h2>${WRITE_TAP}${sents.map(s => `<div class="card compare wr-sent"><div class="yours" lang="en">${esc(s.original)}</div><div class="fixed" lang="en">${esc(s.better)}</div>
          <div>${s.fixes.map(k => fixes[k] ? change(fixes[k]) : '').join('')}</div></div>`).join('')}
        <div class="tiny muted">${fixes.length > 3 ? '前 3 处已经放进错题本' : '这些已经放进错题本'}，会按遗忘曲线回来让你再改一次。</div></div>`
        : '<div class="card sunk small">没有找到要改的错误。</div>';
  }
  const writeCorrected = x => (x.corrected ? `<div class="card flat stack-s"><div class="row between"><b>${x.type === 'zh2en' ? '改好的译文' : '改好的全文'}</b><button class="btn small" id="wrCopy" type="button">复制</button></div>${(x.sentences || []).length ? '' : WRITE_TAP}<div class="text small wr-text wr-fixed" lang="en">${esc(x.corrected)}</div></div>` : '');
  // One marking as the page shows it (and 练习记录 shows the same parts, 86-history.js)
  function writeResult(x) {
    const ok = b => `<span class="${b ? 'ok-mark' : 'bad-mark'}">${b ? '✓' : '✗'}</span>`;
    return `<div class="result enter stack" data-ex-block>${aiScoreNote('批改和评分由 AI 生成，仅供参考')}
      <div class="card verdict"><span class="dot"></span><div><span data-ex>${esc(x.comment)}</span>${x.level ? `<div class="tiny muted">这篇体现的水平约 ${esc(x.level)}</div>` : ''}</div></div>
      ${x.band ? `<div class="card flat stack-s"><b>四六级作文：约 ${esc(x.band.range)} 分档（满分 ${x.band.of} 分）</b><span class="tiny muted">按下面四项的分数估一个分数档，不是官方分数。</span></div>` : ''}
      ${x.scores ? `<div class="card flat ab-list wr-bars">${Object.entries(WRITE_DIMS).map(([k, l]) => `<div class="ab"><span class="nm">${l}</span><span class="vbar"><i data-w="${x.scores[k] * 20}"></i></span><span class="lv">${x.scores[k]} / 5</span></div>`).join('')}</div>` : ''}
      ${x.email ? `<div class="card flat stack-s"><b>邮件格式</b>${Object.entries(WRITE_EMAIL).map(([k, l]) => x.email[k] ? `<div class="small">${ok(x.email[k].ok)} <b>${l}</b>${x.email[k].note ? `：<span data-ex>${esc(x.email[k].note)}</span>` : ''}</div>` : '').join('')}</div>` : ''}
      ${writeSentences(x)}${writeCorrected(x)}</div>`;
  }
