  /* ---------- 背稿 (recite.py, F2 R4; plan: shared notes recite-coach/plan.md 2.1, 2.3, 4): the 内测版 only (phase1On) ----------
     #/recite: the texts being learnt (a pasted one, or an article imported before) and 「新稿子」; #/recite/new: the paste
     screen (one screen: the text, 用在哪 → its 程度, 哪天要用, 每天练); #/recite/<id>: one text, today's recommended task
     first with its reason (「换个练法」: today.alt), each paragraph's level as a six-step bar, the outline (AI once, the
     learner can change it), 删掉; #/recite/<id>/<k>[/<method>]: one paragraph at its own level, or at a task's method;
     #/recite/<id>/all/<method>: the whole text (听一遍, 看提纲说一遍). Levels 1–5 are marked here (1: heard twice, 2: 跟读
     through /api/next/shadow, 3–5: 「说对了 / 卡住了」); level 6 (脱稿, recorded and diagnosed) is R5/R6. A mark only says
     「过了 / 还差一点」, never a number (B9, D2). */
  const RC_PURPOSE = [['speech', '演讲'], ['lesson', '课文'], ['report', '汇报'], ['pitch', '路演'], ['interview', '面试'], ['toast', '致辞'], ['ielts', '雅思'], ['other', '其他']];
  const RC_STRICT_OF = { speech: 'word', lesson: 'word', report: 'bone', pitch: 'bone', interview: 'word', toast: 'word', ielts: 'point', retell: 'point', other: 'bone' };  // recite.PURPOSES
  const RC_STRICT = [['word', '逐字'], ['bone', '骨架'], ['point', '要点']];
  const RC_STRICT_LINE = { word: '每个词都要对。', bone: '开头、结尾、关键句和数字逐字，中间可以换说法。', point: '意思和顺序对就行。' };
  const RC_LEVELS = ['听熟', '跟读', '首字母', '关键词', '提纲', '脱稿'];  // recite.LEVELS, levels 1–6
  const RC_METHOD = { listen: '听熟', shadow: '跟读', initials: '首字母', keywords: '关键词', outline: '提纲', full: '脱稿', chain: '接龙', repeat: '再说一遍' };
  const RC_LEVEL_OF = { listen: 1, shadow: 2, initials: 3, keywords: 4, outline: 5, full: 6 };
  // today.tasks[].why → one line on why (para is 0-based: shown + 1)
  const RC_WHY = {
    first: () => '第一次打开这篇：先听熟，再跟读',
    new: p => `第 ${p} 段还没开始，先听熟`,
    next: p => `第 ${p} 段该往上走一级了`,
    due: p => `第 ${p} 段今天该复习了`,
    left: p => `因为上次第 ${p} 段有句子漏了`,
    moved: p => `因为上次第 ${p} 段的句子顺序乱了`,
    link: p => `因为上次第 ${p} 段开头接不上`,
    part: p => `因为上次第 ${p} 段有的句子只说出一部分`,
    halt: p => `因为上次第 ${p} 段卡顿多`,
    changed: p => `因为上次第 ${p} 段有几句换了说法`,
    misread: p => `因为上次第 ${p} 段有词读错了`,
    soon: () => '离那天只剩一两天：整篇不看稿说一遍',
    'soon-weak': p => `离那天很近了，第 ${p} 段还没背熟`,
    day: () => '今天就是那天：看提纲说一遍，不学新东西',
    'every-other-day': () => '隔一天整篇脱稿一遍，看看还记得多少',
    near: () => '离那天不到一周：每天整篇脱稿一遍',
    sleep: () => '睡前把整篇再听一遍',
    keep: () => '每段都到了脱稿：整篇再说一遍，保持住',
  };
  // page: this drawing of a recite page; leaving it (route(), a redraw) moves it on, so a recording or an answer that
  // comes back later is dropped (rcLeave). shadow: the 跟读 sentences already passed on this paragraph and level.
  const RC = { tok: 0, mr: null, timer: 0, page: 0, recording: false, shadow: null };
  const rcWhy = t => (RC_WHY[t.why] ? RC_WHY[t.why](t.para == null ? '' : t.para + 1) : '');
  const rcLabel = (list, v) => { const x = list.find(r => r[0] === v); return x ? x[1] : ''; };
  const rcTask = t => t;
  const rcHref = (id, t) => `#/recite/${id}/${t.para == null ? 'all' : t.para}/${t.method}`;
  const rcBar = lv => `<span class="rc-bar" role="img" aria-label="${esc(RC_LEVELS[lv - 1] || '')}">${RC_LEVELS.map((x, k) => `<i${k < lv ? ' class="on"' : ''}></i>`).join('')}</span>`;
  const rcDays = s => (s.days_left == null ? '' : s.days_left < 0 ? '那天已经过了' : s.days_left === 0 ? '就是今天' : `离那天还有 ${s.days_left} 天`);
  // still on this text (a late answer must not draw over another page)
  const rcOn = id => new RegExp('^#/recite/' + id + '(/|$)').test(location.hash);
  // a late answer from the text's own page (settings, outline) redraws it only while that page is still open:
  // not over one of its paragraphs, where it would end a recording
  const rcRedraw = id => { if (location.hash === '#/recite/' + id) reciteView(String(id), '', ''); };
  // the day picker's range: today (Beijing's day, as recite.day) to a year on
  function rcDates() {
    const day = ms => new Date(Date.now() + 8 * 3600e3 + ms).toISOString().slice(0, 10);
    return [day(0), day(366 * 86400e3)];
  }
  function rcStop() { RC.tok++; TTS.stop(); CLIP.stop(); if (RC.mr && RC.mr.state === 'recording') RC.mr.stop(); }
  // leaving the page or drawing it again (route() calls this where it stops the other recorders)
  function rcLeave() { RC.page++; rcStop(); }
  // a list of sentences read one after another (the server voice of this text when it is on, else the browser's);
  // done(all said): false when the browser could not say one (no voice), so a play that was not heard is not counted
  function rcPlay(texts, pack, done) {
    rcStop();
    const tok = RC.tok;
    let k = 0, bad = false;
    const next = () => {
      if (tok !== RC.tok) return;
      if (k >= texts.length) { if (done) done(!bad); return; }
      const t = texts[k++];
      if (SV.on()) TTS.say(t, next, null, { pack, title: '背稿' });
      else TTS.browser(t, next, null, () => { bad = true; next(); }, null);
    };
    next();
  }
  async function reciteView(a, b, m) {
    if (!S.user || !phase1On()) { location.replace('#/practice'); return; }
    rcLeave();
    const at = location.hash;
    if (a === 'new') return reciteNew(false, at);
    if (!a) return reciteHome(at);
    let r;
    try { r = await api('/api/next/recite/one?id=' + encodeURIComponent(a)); }
    catch (e) { if (location.hash === at) view.innerHTML = `<div><a class="link small" href="#/recite">← 背稿</a></div><div class="empty"><p>${esc(e.message)}</p></div>`; return; }
    if (location.hash !== at) return;
    if (b === 'all') return recitePart(r, null, m);
    if (b !== '' && /^\d+$/.test(b) && Number(b) < r.paragraphs.length) return recitePart(r, Number(b), m);
    return reciteOne(r);
  }
  // an in-page 「真的删吗」 (the browser's own dialogs do not work everywhere: WeChat, the apps)
  function rcAskDelete(host, id, after) {
    host.innerHTML = `<div class="card stack-s rc-confirm" role="alertdialog" aria-label="删掉这篇稿子"><p class="small">稿子、提纲和练习记录会一起删掉，删了就找不回来。</p>
      <div class="row"><button class="btn" type="button" data-rc-yes>删掉</button><button class="link small" type="button" data-rc-no>先不删</button></div><p class="tiny muted" data-rc-err hidden></p></div>`;
    host.querySelector('[data-rc-no]').onclick = () => { host.innerHTML = ''; };
    host.querySelector('[data-rc-yes]').onclick = async e => {
      e.target.disabled = true;
      try { await api('/api/next/recite/delete', { id }); after(); }
      catch (x) { const el = host.querySelector('[data-rc-err]'); el.textContent = x.message; el.hidden = false; e.target.disabled = false; }
    };
  }
  async function reciteHome(at) {
    const d = await api('/api/next/recite');
    if (location.hash !== at) return;
    if (!d.items.length) return reciteNew(true, at);
    const row = s => s.missing
      ? `<div class="stack-s"><div class="rc-item"><div class="rc-item-t"><b>原文已删除</b><span class="tiny muted">这篇稿子用的课文或材料已经不在网站上了。</span></div>
          <button class="link small" type="button" data-rc-del="${s.id}">删掉</button></div><div data-rc-host="${s.id}"></div></div>`
      : `<a class="rc-item" href="${esc(s.open)}"><span class="rc-item-t"><b translate="no">${esc(s.title)}</b>
          <span class="tiny muted">${esc([rcLabel(RC_PURPOSE, s.purpose), `${s.paras} 段`, s.learnt ? '背过了' : '', s.archived ? '已归档' : rcDays(s)].filter(Boolean).join(' · '))}</span></span>
          ${rcBar(Math.min.apply(null, s.levels.length ? s.levels : [1]))}</a>`;
    view.innerHTML = `<div><a class="link small" href="#/practice">← 练习</a></div>
      <div><h1 class="h1">背稿</h1><p class="muted small">贴一篇要背的英文稿子，每段一级一级往上背：听熟、跟读、首字母、关键词、提纲、脱稿。</p></div>
      <section class="card stack-s rc-list" aria-label="在背的稿子">${d.items.map(row).join('')}</section>
      <a class="btn primary block" href="#/recite/new" data-tap="recite-new">新稿子</a>`;
    view.querySelectorAll('[data-rc-del]').forEach(btn => btn.onclick = () => {
      rcAskDelete(view.querySelector(`[data-rc-host="${btn.dataset.rcDel}"]`), Number(btn.dataset.rcDel), () => { if (location.hash === at) reciteHome(at); });
    });
  }
  // 新稿子: one screen (plan 2.1). first: #/recite with nothing yet (no way back to a list)
  async function reciteNew(first, at) {
    const owner = snapOwner(), turn = routeTurn;
    const current = () => owner === snapOwner() && location.hash === at && turn === routeTurn;
    const mine = await api('/api/next/import').catch(() => ({ items: [] }));
    if (!current()) return;
    const pm = S.home && S.home.profile && S.home.profile.minutes;
    const st = { purpose: 'speech', strict: 'word', due: '', minutes: [25, 15, 10].find(x => x <= (pm || 0)) || 10, pack: '', mine: false };
    const radio = (attr, v, on, label) => `<button class="chip" type="button" role="radio" data-${attr}="${esc(v)}" aria-checked="${on}">${label}</button>`;
    const segBtn = (attr, v, on, label) => `<button type="button" role="radio" data-${attr}="${esc(v)}" aria-checked="${on}">${label}</button>`;
    const dates = rcDates();
    view.innerHTML = `${first ? '<div><a class="link small" href="#/practice">← 练习</a></div>' : '<div><a class="link small" href="#/recite">← 背稿</a></div>'}
      <div><h1 class="h1">${first ? '背稿' : '新稿子'}</h1><p class="muted small rc-lede">贴一篇要背的英文稿子，一段一段往上背。 <button class="link small" type="button" id="rcHow" aria-expanded="false" aria-controls="rcHowBody">怎么用<span aria-hidden="true"> ⌄</span></button></p>
        <p class="muted small" id="rcHowBody" hidden>每段一级一级往上背：听熟、跟读、首字母、关键词、提纲、脱稿。</p></div>
      <section class="card stack-s rc-new">
        <div class="stack-s" id="rcPasteBox"><textarea id="rcText" data-draft="recite" rows="8" lang="en" aria-label="要背的稿子" placeholder="把要背的英文稿子贴在这里（60–8000 个字符）"></textarea>
          <p class="tiny muted">稿子会交给 AI 朗读和批改。别贴公司的保密内容、客户名单、没公开的数字，可以用『某公司』『X%』代替。</p></div>
        ${mine.items.length ? `<div class="stack-s"><button class="link small" type="button" id="rcMineBtn" aria-expanded="false">用导入的文章</button>
          <div class="stack-s rc-mine" id="rcMine" hidden role="radiogroup" aria-label="我的文章">${mine.items.slice(0, 20).map(x => `<button class="chip rc-pick" type="button" role="radio" aria-checked="false" data-pack="${esc(x.id)}"><span translate="no">${esc(x.title)}</span></button>`).join('')}</div></div>` : ''}
      </section>
      <section class="card stack-s rc-new">
        <h2 class="h3" id="rcPurH">用在哪</h2>
        <div class="chips" role="radiogroup" aria-labelledby="rcPurH">${RC_PURPOSE.map(([v, l]) => radio('pur', v, v === st.purpose, l)).join('')}</div>
        <h2 class="h3" id="rcStrH">要背到</h2>
        <div class="seg" role="radiogroup" aria-labelledby="rcStrH">${RC_STRICT.map(([v, l]) => segBtn('str', v, v === st.strict, l)).join('')}</div>
        <p class="tiny muted" id="rcStrLine">${RC_STRICT_LINE[st.strict]}</p>
        <h2 class="h3"><label for="rcDue">哪天要用</label></h2>
        <input id="rcDue" type="date" min="${dates[0]}" max="${dates[1]}">
        <p class="tiny muted">不填就是没有固定日子。</p>
        <h2 class="h3" id="rcMinH">每天练</h2>
        <div class="seg" role="radiogroup" aria-labelledby="rcMinH">${[10, 15, 25].map(v => segBtn('min', v, v === st.minutes, `${v} 分钟`)).join('')}</div>
      </section>
      <p class="small muted" id="rcErr" aria-live="polite" hidden></p>
      <div class="rc-go"><button class="btn primary block" type="button" id="rcGo" data-tap="recite-start">开始</button></div>`;
    const how = view.querySelector('#rcHow');
    how.onclick = () => { const box = view.querySelector('#rcHowBody'), open = box.hidden; box.hidden = !open; how.setAttribute('aria-expanded', String(open)); };
    const pick = (attr, v) => view.querySelectorAll(`[data-${attr}]`).forEach(x => x.setAttribute('aria-checked', String(x.dataset[attr] === String(v))));
    view.querySelectorAll('[data-pur]').forEach(x => x.onclick = () => {
      st.purpose = x.dataset.pur; st.strict = RC_STRICT_OF[st.purpose] || 'bone';
      pick('pur', st.purpose); pick('str', st.strict); view.querySelector('#rcStrLine').textContent = RC_STRICT_LINE[st.strict];
    });
    view.querySelectorAll('[data-str]').forEach(x => x.onclick = () => { st.strict = x.dataset.str; pick('str', st.strict); view.querySelector('#rcStrLine').textContent = RC_STRICT_LINE[st.strict]; });
    view.querySelectorAll('[data-min]').forEach(x => x.onclick = () => { st.minutes = Number(x.dataset.min); pick('min', st.minutes); });
    const mineBtn = view.querySelector('#rcMineBtn');
    if (mineBtn) mineBtn.onclick = () => {
      const box = view.querySelector('#rcMine'), open = box.hidden;
      box.hidden = !open; mineBtn.setAttribute('aria-expanded', String(open)); st.mine = open;
      mineBtn.textContent = open ? zhEn('还是贴稿子') : zhEn('用导入的文章');
      view.querySelector('#rcPasteBox').hidden = open;
      if (!open) { st.pack = ''; pick('pack', ''); }
    };
    view.querySelectorAll('[data-pack]').forEach(x => x.onclick = () => { st.pack = x.dataset.pack; pick('pack', st.pack); });
    const go = view.querySelector('#rcGo'), err = view.querySelector('#rcErr');
    const input = view.querySelector('#rcText');
    go.onclick = async () => {
      if (go.disabled || !current() || !go.isConnected) return;
      const text = input.value, due = view.querySelector('#rcDue').value || '';
      const say = m => { err.textContent = m; err.hidden = false; };
      if (st.mine && !st.pack) { say(zhEn('先选一篇文章', 'Pick a text first')); return; }
      if (!st.mine && text.trim().length < 60) { say(zhEn('先贴进稿子（至少 60 个字符）', 'Paste your text first (at least 60 characters)')); return; }
      const body = { purpose: st.purpose, strict: st.strict, minutes: st.minutes, due };
      const imported = st.mine, pack = st.pack, clearSent = imported ? null : submittedDraft(input);
      go.disabled = true; err.hidden = true;
      try {
        const res = imported ? await api('/api/next/recite/new', Object.assign({ pack }, body))
          : await api('/api/next/recite/paste', Object.assign({ text }, body));
        if (!current() || !go.isConnected) return;
        if (clearSent) clearSent();
        if (imported !== st.mine || pack !== st.pack || text !== input.value) {
          toast(zhEn('上一份已加入背稿，当前内容还未提交。', 'The previous text was added. Your current selection hasn’t been submitted.'));
          return;
        }
        location.hash = '#/recite/' + res.id;
      } catch (e) { if (current() && go.isConnected) say(e.message); }
      finally { if (current() && go.isConnected) go.disabled = false; }
    };
  }
  // one text: today first, then the paragraphs, the outline, the settings, 删掉
  function reciteOne(r) {
    const td = r.today || { tasks: [], behind: [] }, tasks = td.tasks.map(rcTask), first = tasks[0], more = tasks.slice(1), alt = rcTask(td.alt);
    const taskLine = t => `${RC_METHOD[t.method] || ''} · ${t.para == null ? '整篇' : `第 ${t.para + 1} 段`}${t.minutes ? ` · 约 ${t.minutes} 分钟` : ''}`;
    // an outline is kept (made by the AI or by hand): 重新整理 replaces it, so it asks first
    const outlined = r.paragraphs.some(p => p.title || p.link || p.lang);
    const behind = (td.behind || []).map(k => String(k + 1));
    const dates = rcDates();
    const paraRow = (p, k) => {
      const lv = r.states[k].level, head = p.sentences.length ? p.sentences[0].text : '';
      return `<a class="rc-para" href="#/recite/${r.id}/${k}"><span class="rc-para-t"><span><b>第 ${k + 1} 段</b>${p.title ? ` <b translate="no">${esc(p.title)}</b>` : ''}</span>
        <span class="tiny muted rc-head" lang="en" translate="no">${esc(head)}</span></span><span class="rc-lv">${rcBar(lv)}<span class="tiny muted">${RC_LEVELS[lv - 1]}</span></span></a>`;
    };
    view.innerHTML = `<div><a class="link small" href="#/recite">← 背稿</a></div>
      <div><h1 class="h1" translate="no">${esc(r.title)}</h1>
        <p class="muted small">${esc([rcLabel(RC_PURPOSE, r.purpose), rcLabel(RC_STRICT, r.strict), `每天 ${r.minutes} 分钟`, rcDays(r), r.learnt ? '背过了' : ''].filter(Boolean).join(' · '))}</p></div>
      <section class="card stack-s rc-today" aria-labelledby="rcTodayH"><h2 class="h3" id="rcTodayH">今天练这个</h2>
        ${first ? `<b>${taskLine(first)}</b>${rcWhy(first) ? `<span class="small muted">${esc(rcWhy(first))}</span>` : ''}
          <a class="btn primary block" href="${rcHref(r.id, first)}" data-tap="recite-task">开始</a>
          ${alt ? `<button class="link small" type="button" id="rcAltBtn" aria-expanded="false">换个练法</button>
            <a class="rc-task" id="rcAlt" hidden href="${rcHref(r.id, alt)}"><b>${taskLine(alt)}</b><span class="tiny muted">${esc(rcWhy(alt))}</span></a>` : ''}
          ${more.length ? `<div class="stack-s"><span class="tiny muted">时间够的话还有：</span>${more.map(t => `<a class="rc-task" href="${rcHref(r.id, t)}"><b>${taskLine(t)}</b><span class="tiny muted">${esc(rcWhy(t))}</span></a>`).join('')}</div>` : ''}`
        : `<p class="small muted">${td.stage === 'past' ? '那天已经过了，这篇已经归档。改一个新的日子就能接着练。' : '今天没有要练的了。'}</p>`}
        ${behind.length ? `<p class="small muted">${esc(zhEn(`照现在的进度，第 ${listJoin(behind)} 段到那天可能还背不下来。可以把程度改成「骨架」，或带一张提示卡上台。`,
          `At this pace, ${behind.length > 1 ? 'paragraphs' : 'paragraph'} ${listJoin(behind)} may not be learnt by the day. You could switch to Backbone, or take a cue card with you.`))}</p>` : ''}
      </section>
      ${rcHistory(r)}<section class="card stack-s" aria-labelledby="rcParasH"><div class="row between"><h2 class="h3" id="rcParasH">每段走到哪一级</h2><button class="link small" type="button" id="rcEditBtn">改提纲</button></div>
        ${outlined ? aiMark('小标题和关键词由 AI 整理，可以自己改') : ''}<div class="stack-s" id="rcParas">${r.paragraphs.map(paraRow).join('')}</div>
        <div class="stack-s" id="rcPrepBox"><button class="btn" type="button" id="rcPrep">${outlined ? '重新整理提纲' : '整理提纲'}</button>
          <p class="tiny muted" id="rcPrepLine">让 AI 给每段起个小标题、找出每句的关键词，用一次 AI 次数。</p></div>
      </section>
      <section class="card stack-s rc-set" aria-labelledby="rcSetH"><h2 class="h3" id="rcSetH">设置</h2>
        <div class="chips" role="radiogroup" aria-label="要背到">${RC_STRICT.map(([v, l]) => `<button class="chip" type="button" role="radio" data-set-str="${v}" aria-checked="${v === r.strict}">${l}</button>`).join('')}</div>
        <div class="chips" role="radiogroup" aria-label="每天练">${[10, 15, 25].map(v => `<button class="chip" type="button" role="radio" data-set-min="${v}" aria-checked="${v === r.minutes}">${v} 分钟</button>`).join('')}</div>
        <label class="small" for="rcSetDue">哪天要用</label><input id="rcSetDue" type="date" min="${dates[0]}" max="${dates[1]}" value="${esc(r.due || '')}">
        <p class="tiny muted" id="rcSetLine" aria-live="polite"></p>
      </section>
      <div class="stack-s"><button class="link small rc-del" type="button" id="rcDel">删掉这篇稿子</button><div id="rcDelHost"></div></div>`;
    const altBtn = view.querySelector('#rcAltBtn');
    if (altBtn) altBtn.onclick = () => { const a = view.querySelector('#rcAlt'); a.hidden = !a.hidden; altBtn.setAttribute('aria-expanded', String(!a.hidden)); };
    // settings: each change saved at once
    const setLine = view.querySelector('#rcSetLine');
    const saveSet = async body => {
      try { await api('/api/next/recite/edit', Object.assign({ id: r.id }, body)); rcRedraw(r.id); }
      catch (e) { setLine.textContent = e.message; }
    };
    view.querySelectorAll('[data-set-str]').forEach(x => x.onclick = () => saveSet({ strict: x.dataset.setStr }));
    view.querySelectorAll('[data-set-min]').forEach(x => x.onclick = () => saveSet({ minutes: Number(x.dataset.setMin) }));
    // the day: saved only when it is a whole date in range (a picker half typed sends nothing), or cleared
    view.querySelector('#rcSetDue').onchange = e => {
      const v = e.target.value || '';
      if (v && !(/^\d{4}-\d{2}-\d{2}$/.test(v) && v >= dates[0] && v <= dates[1])) { setLine.textContent = zhEn('日期要在今天到一年以内'); return; }
      if (v !== (r.due || '')) saveSet({ due: v });
    };
    // 整理提纲: the AI once; then the text again. With an outline kept, the first tap says it will be replaced.
    const prep = view.querySelector('#rcPrep'), prepLine = view.querySelector('#rcPrepLine');
    prep.onclick = async () => {
      if (outlined && !prep.dataset.sure) {
        prep.dataset.sure = '1'; prep.textContent = zhEn('确定重新整理'); prepLine.textContent = zhEn('重新整理会换掉现在的提纲，包括你改过的地方。'); return;
      }
      prep.disabled = true; prep.innerHTML = '<span class="spin"></span> ' + esc(zhEn('正在整理…', 'Working on it…'));
      const q = sameRid('rp', [r.id, outlined]);
      try { await api('/api/next/recite/prep', { id: r.id, request_id: q }); rcRedraw(r.id); }  // answered: 重新整理 is a new request
      catch (e) { prep.disabled = false; delete prep.dataset.sure; prep.textContent = outlined ? zhEn('重新整理提纲') : zhEn('整理提纲'); prepLine.textContent = e.message; }
    };
    view.querySelector('#rcEditBtn').onclick = () => rcEditOutline(r);
    view.querySelector('#rcDel').onclick = () => rcAskDelete(view.querySelector('#rcDelHost'), r.id, () => { if (rcOn(r.id)) location.hash = '#/recite'; });
  }
  // 改提纲: each paragraph's title, how it follows the one before, each sentence's key words (comma-separated; an
  // emptied box is sent as no key words)
  function rcEditOutline(r) {
    const box = view.querySelector('#rcParas');
    view.querySelector('#rcPrepBox').hidden = true; view.querySelector('#rcEditBtn').hidden = true;
    box.innerHTML = r.paragraphs.map((p, k) => `<div class="stack-s rc-edit" data-k="${k}"><b>第 ${k + 1} 段</b>
        <input type="text" data-f="title" maxlength="40" value="${esc(p.title || '')}" aria-label="小标题" placeholder="小标题">
        ${k ? `<input type="text" data-f="link" maxlength="140" value="${esc(p.link || '')}" aria-label="和上一段怎么接" placeholder="和上一段怎么接">` : ''}
        ${p.sentences.map(s => `<label class="tiny muted rc-kw"><span lang="en" translate="no">${esc(s.text)}</span>
          <input type="text" data-i="${s.i}" maxlength="120" lang="en" value="${esc((s.keywords || []).join(', '))}" aria-label="这一句的关键词"></label>`).join('')}</div>`).join('')
      + '<p class="tiny muted">关键词用逗号分开。</p><div class="row"><button class="btn" type="button" id="rcEditSave">保存提纲</button><button class="link small" type="button" id="rcEditNo">不改了</button></div><p class="tiny muted" id="rcEditErr" hidden></p>';
    box.querySelector('#rcEditNo').onclick = () => reciteOne(r);
    box.querySelector('#rcEditSave').onclick = async e => {
      const outline = r.paragraphs.map((p, k) => {
        const el = box.querySelector(`.rc-edit[data-k="${k}"]`), kws = {};
        el.querySelectorAll('[data-i]').forEach(x => { kws[x.dataset.i] = x.value.split(/[,，、]/).map(w => w.trim()).filter(Boolean).slice(0, 6); });
        const link = el.querySelector('[data-f="link"]');
        // lang: the language the outline is written in (kept; a first outline by hand is in the page's language)
        return { title: el.querySelector('[data-f="title"]').value.trim(), link: link ? link.value.trim() : '', keywords: kws, lang: p.lang || (uiLang() === 'en' ? 'en' : 'zh') };
      });
      e.target.disabled = true;
      try { await api('/api/next/recite/edit', { id: r.id, outline }); rcRedraw(r.id); }
      catch (x) { const el = box.querySelector('#rcEditErr'); el.textContent = x.message; el.hidden = false; e.target.disabled = false; }
    };
  }
  // one paragraph (k) at a method; k null: the whole text. Marked on the server only at the paragraph's own level 1–5.
  function recitePart(r, k, method) {
    const para = k == null ? null : r.paragraphs[k], lv = k == null ? 0 : r.states[k].level;
    const own = ['listen', 'shadow', 'initials', 'keywords', 'outline', 'full'];
    let m = RC_METHOD[method] ? method : k == null ? 'outline' : own[lv - 1];
    if (m === 'chain' && !k) m = k == null ? 'outline' : own[lv - 1];  // no paragraph before the first
    if (m === 'full' && k != null && lv < 6) m = 'outline';  // one paragraph is said from memory once it has climbed there
    if (m === 'full') return reciteSay(r, k);
    const counts = k != null && RC_LEVEL_OF[m] === lv && lv <= 5;  // this try moves the paragraph (else: practice only)
    const task = [].concat(r.today ? r.today.tasks : [], r.today && r.today.alt ? [r.today.alt] : []).map(rcTask).find(t => t.method === m && t.para === k);
    const sents = para ? para.sentences : [].concat.apply([], r.paragraphs.map(p => p.sentences));
    const texts = sents.map(s => s.text);
    const head = k == null ? `整篇 · ${RC_METHOD[m]}` : `第 ${k + 1} 段 · ${RC_METHOD[m]}`;
    const textHTML = list => `<div class="rc-text stack-s" lang="en" translate="no">${list.map(s => `<p>${esc(s.text)}</p>`).join('')}</div>`;
    const peek = `<button class="link small" type="button" id="rcPeek" aria-expanded="false">看原文</button><div id="rcPeekBox" hidden>${textHTML(sents)}</div>`;
    const marks = '<div class="row rc-marks"><button class="btn primary" type="button" data-ok="1">说对了</button><button class="btn" type="button" data-ok="0">卡住了</button></div>';
    let body = '';
    if (m === 'listen') {
      body = `${aiVoiceNote('朗读由 AI 合成')}${textHTML(sents)}
        <div class="row"><button class="btn primary" type="button" id="rcPlay">${playIcon(false, 15)}<span>${k == null ? '播放整篇' : '播放这一段'}</span></button><span class="tiny muted" id="rcTimes" aria-live="polite"></span></div>
        ${k == null ? '' : '<p class="small muted">边听边看，听两遍以上。</p><button class="btn" type="button" id="rcHeard" disabled>我听了两遍</button>'}`;
    } else if (m === 'shadow') {
      body = `${aiVoiceNote('朗读由 AI 合成')}${aiMark('「过了 / 还差一点」由 AI 听了判断，仅供参考')}<p class="small muted">每一句：先点 ▶ 听，再点录音键跟着说一遍（再点一次停止）。说完语流会听一下这一句，每句用一次 AI 次数。</p>
        <div class="stack-s">${sents.map((s, j) => `<div class="rc-sh" data-j="${j}"><p lang="en" translate="no">${esc((s.groups && s.groups.length ? s.groups : [s.text]).join(' / '))}</p>
          <div class="row"><button class="icon-btn" type="button" data-o="${j}" aria-label="听原声">${ICON.play.replace('<svg', '<svg fill="currentColor"')}</button>
            <button class="icon-btn rec" type="button" data-r="${j}" aria-label="录音" aria-pressed="false">${REC_MARK}</button><span class="small muted" data-out="${j}" aria-live="polite"></span></div></div>`).join('')}</div>
        <button class="btn" type="button" id="rcShDone" disabled>这一段跟读完了</button>`;
    } else if (m === 'initials' || m === 'keywords') {
      body = `<p class="small muted">${m === 'initials' ? '看每个词的首字母，把整句说出来，说完点一下结果。' : '看每句的关键词，把整句说出来，说完点一下结果。'}</p>
        <div class="rc-cue stack-s" lang="en" translate="no">${sents.map(s => `<p>${esc(m === 'initials' ? s.initials : (s.keywords || []).join(' … '))}</p>`).join('')}</div>${peek}${marks}`;
    } else if (m === 'outline') {
      const list = k == null ? r.paragraphs.map((p, j) => [j, p]) : [[k, para]];
      body = `<p class="small muted">${k == null ? '看每段的小标题，把整篇说一遍。' : '看这一段的小标题，把整段说出来。'}</p>${r.paragraphs.some(p => p.title) ? '' : '<p class="small muted">还没有提纲：先在稿子页点「整理提纲」，现在先看每段第一句的关键词。</p>'}
        <div class="rc-cue stack-s">${list.map(([j, p]) => `<p><b>第 ${j + 1} 段</b> <span translate="no">${esc(p.title || (p.sentences[0] && p.sentences[0].keywords || []).join(' … '))}</span>${p.link ? `<br><span class="tiny muted" translate="no">${esc(p.link)}</span>` : ''}</p>`).join('')}</div>
        ${peek}${k == null ? '' : marks}`;
    } else if (m === 'chain') {
      const prev = r.paragraphs[k - 1].sentences;
      body = `<p class="small muted">听上一段的最后一句，接着说出这一段的第一句。</p>
        <div class="rc-cue"><span class="tiny muted">上一段最后一句</span><p lang="en" translate="no">${esc(prev[prev.length - 1].text)}</p></div>
        <button class="link small" type="button" id="rcChainPlay">听这一句</button>
        <button class="link small" type="button" id="rcPeek" aria-expanded="false">看原文</button><div id="rcPeekBox" hidden>${textHTML(sents.slice(0, 1))}</div>${marks}`;
    } else {  // repeat
      const pick = task && task.sentences && task.sentences.length ? sents.filter(s => task.sentences.indexOf(s.i) >= 0) : sents;
      body = `<p class="small muted">不看稿子，把这几句各说三遍。</p>
        <div class="rc-cue stack-s">${pick.map(s => `<p>第 ${sents.indexOf(s) + 1} 句 <span class="tiny muted" lang="en" translate="no">${esc(s.initials)}</span></p>`).join('')}</div>
        <button class="link small" type="button" id="rcPeek" aria-expanded="false">看原文</button><div id="rcPeekBox" hidden>${textHTML(pick)}</div>${marks}`;
    }
    view.innerHTML = `<div><a class="link small" href="#/recite/${r.id}">← 这篇稿子</a></div>
      <div class="study-head"><span class="kicker">${head}</span><h1 class="h1" translate="no">${esc(r.title)}</h1>
        ${k == null ? '' : `<p class="row rc-now">${rcBar(lv)}${para.title ? `<b class="small" translate="no">${esc(para.title)}</b>` : ''}<span class="small muted">现在在「${RC_LEVELS[lv - 1]}」</span></p>`}
        ${task && rcWhy(task) ? `<p class="small muted">${esc(rcWhy(task))}</p>` : ''}</div>
      <section class="card stack rc-part">${body}</section>
      <div id="rcRes" aria-live="polite"></div>`;
    const res = view.querySelector('#rcRes');
    // 「过了 / 还差一点」, and what changed on the ladder
    const result = (ok, out) => {
      const up = out && out.up, line = !counts ? '' : up ? `这一段升到「${RC_LEVELS[out.level - 1]}」了。` : ok ? (out && out.streak ? '再过一次就升一级。' : '') : '多看几遍，等会儿再试。';
      res.innerHTML = `<div class="card stack-s rc-res"><b class="rc-verdict">${ok ? '过了' : '还差一点'}</b>${line ? `<span class="small muted">${line}</span>` : ''}
        <div class="row"><a class="link small" href="#/recite/${r.id}">回到这篇稿子</a>${up ? '<button class="link small" type="button" id="rcNext">接着练下一级</button>' : `<button class="link small" type="button" id="rcAgain">再来一遍</button>`}</div></div>`;
      const again = res.querySelector('#rcAgain'); if (again) again.onclick = () => reciteView(String(r.id), k == null ? 'all' : String(k), m);
      // the next level: the paragraph's own page (drawn here when the address is already that page: no hashchange then)
      const nextBtn = res.querySelector('#rcNext'); if (nextBtn) nextBtn.onclick = () => { const h = `#/recite/${r.id}/${k}`; if (location.hash === h) reciteView(String(r.id), String(k), ''); else location.hash = h; };
      res.scrollIntoView({ block: 'start', behavior: REDUCED ? 'auto' : 'smooth' });
    };
    // a mark that did not go through: its message; the buttons work again unless the paragraph moved on (409)
    const fail = e => {
      res.innerHTML = `<div class="card stack-s"><p class="small muted">${esc(e.message)}</p><a class="link small" href="#/recite/${r.id}">回到这篇稿子</a></div>`;
      if (e.status === 409) return;
      view.querySelectorAll('[data-ok], #rcHeard').forEach(x => { x.disabled = false; });
      const fin = view.querySelector('#rcShDone'); if (fin) fin.disabled = false;
    };
    const mark = async (body2, ok) => {
      if (!counts) { result(ok, null); return; }
      try {
        const out = await api('/api/next/recite/self', Object.assign({ id: r.id, para: k, level: lv }, body2));
        if (out.up) RC.shadow = null;
        result(body2.ratios ? !!out.up : ok, out);
      } catch (e) { fail(e); }
    };
    const pk = view.querySelector('#rcPeek');
    if (pk) pk.onclick = () => { const b = view.querySelector('#rcPeekBox'); b.hidden = !b.hidden; pk.setAttribute('aria-expanded', String(!b.hidden)); pk.textContent = b.hidden ? zhEn('看原文') : zhEn('收起原文'); };
    view.querySelectorAll('[data-ok]').forEach(b => b.onclick = () => {
      view.querySelectorAll('[data-ok]').forEach(x => { x.disabled = true; });
      mark({ ok: b.dataset.ok === '1' }, b.dataset.ok === '1');
    });
    const chainPlay = view.querySelector('#rcChainPlay');
    if (chainPlay) chainPlay.onclick = () => { const prev = r.paragraphs[k - 1].sentences; rcPlay([prev[prev.length - 1].text], r.pack); };
    if (m === 'listen') {
      let times = 0;
      const play = view.querySelector('#rcPlay'), heard = view.querySelector('#rcHeard'), tm = view.querySelector('#rcTimes');
      play.onclick = () => rcPlay(texts, r.pack, said => {
        if (!said) return;  // no voice on this device: not a play
        times += 1; tm.textContent = zhEn(`听了 ${times} 遍`, `Heard ${times} ${times === 1 ? 'time' : 'times'}`);
        if (heard && times >= 2) { heard.disabled = false; play.classList.remove('primary'); heard.classList.add('primary'); }  // one solid button
      });
      if (heard) heard.onclick = () => { rcStop(); heard.disabled = true; mark({ ok: true }, true); };
    }
    if (m === 'shadow') rcShadowWire(r, k, lv, sents, ratios => mark({ ratios }, ratios.every(x => x >= 0.8)));
  }
  // ---------- 脱稿 (R5 server, /recite/check · confirm · fix; plan 3.3, 10.5): said without the text ----------
  // Strict: a recitation that looks like a pass counts only when the learner says so (pending); 「我说的是对的」
  // overrules one sentence. These results are kept with the recite tries only: they say the text is known by heart,
  // nothing about using the English in a new situation.
  const RC_HEAT = ['漏了', '卡顿或读错', '换了说法', '小错', '全对'];
  const rcCell = (h, label) => `<span class="rc-cell h${h}" title="${esc(label || RC_HEAT[h])}"></span>`;
  const rcLegend = () => `<div class="rc-legend small muted">${[4, 3, 2, 1, 0].map(h => `<span>${rcCell(h)}${RC_HEAT[h]}</span>`).join('')}</div>`;
  const rcSecs = s => zhEn(`${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒`, `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`);
  // one finding, with what it rests on (para is 0-based, sentence numbers are the text's own)
  function rcFinding(f) {
    const nos = (f.sentences || []).map(i => i + 1).join('、'), p = f.para == null ? 0 : f.para + 1;
    if (f.code === 'fine') return zhEn('没有要改的地方。', 'Nothing to fix.');
    if (f.code === 'left') return zhEn(`第 ${p} 段漏了第 ${nos} 句：原稿 ${f.n} 个词，说出了 ${f.said} 个。`, `Paragraph ${p} missed sentence ${nos}: ${f.said} of ${f.n} words said.`);
    if (f.code === 'moved') return zhEn(`第 ${p} 段第 ${nos} 句说错了位置。`, `Paragraph ${p}: sentence ${nos} was said in the wrong place.`);
    if (f.code === 'link') return zhEn(`第 ${p} 段开头没接上（第 ${nos} 句）。`, `Paragraph ${p}: the opening (sentence ${nos}) did not come.`);
    if (f.code === 'part') return zhEn(`第 ${p} 段第 ${nos} 句只说出一部分：${f.n} 个词说出了 ${f.said} 个。`, `Paragraph ${p}: only part of sentence ${nos}: ${f.said} of ${f.n} words.`);
    if (f.code === 'halt') return zhEn(`第 ${p} 段卡了 ${f.n} 次（第 ${nos} 句）。`, `Paragraph ${p}: ${f.n} stumbles (sentence ${nos}).`);
    if (f.code === 'changed') return zhEn(`第 ${p} 段第 ${nos} 句换了说法。`, `Paragraph ${p}: sentence ${nos} was reworded.`);
    if (f.code === 'misread') return zhEn(`第 ${p} 段第 ${nos} 句有词可能读错了音。`, `Paragraph ${p}: sentence ${nos} may have a word said wrong.`);
    return '';
  }
  // the sentences said, by paragraph, as coloured cells; a cell opens what was heard for it
  function rcHeat(r, res, ks) {
    const by = {}; res.sentences.forEach(x => { by[x.i] = x; });
    return `<div class="stack-s rc-heat">${ks.map(k => `<div class="rc-heat-row"><span class="tiny muted">第 ${k + 1} 段</span><span class="rc-cells">${r.paragraphs[k].sentences
      .filter(s => by[s.i]).map(s => `<button class="rc-cell h${by[s.i].heat}" type="button" data-s="${s.i}" aria-label="第 ${s.i + 1} 句：${RC_HEAT[by[s.i].heat]}"></button>`).join('')}</span></div>`).join('')}</div>`;
  }
  function rcSentence(r, res, i) {
    const x = res.sentences.filter(v => v.i === i)[0], s = [].concat.apply([], r.paragraphs.map(p => p.sentences)).filter(v => v.i === i)[0];
    const W = res.words || [], H = res.heard || [];
    const lines = [];
    (x.changed || []).forEach(c => lines.push(zhEn(`原稿 ${W[c[0]]}，听到 ${H[c[1]]}`, `Text: ${W[c[0]]}. Heard: ${H[c[1]]}`)));
    if ((x.left || []).length) lines.push(zhEn(`没听到：${x.left.map(t => W[t]).join(' ')}`, `Not heard: ${x.left.map(t => W[t]).join(' ')}`));
    if ((x.extra || []).length) lines.push(zhEn(`多说了：${x.extra.map(h => H[h]).join(' ')}`, `Added: ${x.extra.map(h => H[h]).join(' ')}`));
    if (x.halts) lines.push(zhEn(`卡了 ${x.halts} 次`, `${x.halts} stumbles`));
    return `<div class="rc-detail stack-s"><b class="small">${zhEn(`第 ${i + 1} 句`, `Sentence ${i + 1}`)} · ${RC_HEAT[x.heat]}</b>
      <p class="rc-text-s" lang="en" translate="no">${esc(s ? s.text : '')}</p>${lines.map(l => `<p class="small muted">${esc(l)}</p>`).join('')}
      ${x.heat < 4 && !x.fixed ? '<button class="link small" type="button" id="rcFix">我说的是对的</button>' : ''}</div>`;
  }
  // record → /recite/check → the result. k null: the whole text.
  function reciteSay(r, k) {
    const ks = k == null ? r.paragraphs.map((p, j) => j) : [k];
    const head = k == null ? '整篇 · 脱稿' : `第 ${k + 1} 段 · 脱稿`;
    const outline = `#/recite/${r.id}/${k == null ? 'all' : k}/outline`;
    view.innerHTML = `<div><a class="link small" href="#/recite/${r.id}">← 这篇稿子</a></div>
      <div class="study-head"><span class="kicker">${head}</span><h1 class="h1" translate="no">${esc(r.title)}</h1></div>
      <section class="card stack rc-part"><p class="small muted">不看稿子说一遍，说完语流会听一下。每遍用一次 AI 次数，每天最多 20 遍。</p>
        <div class="row"><button class="btn primary" type="button" id="rcSay" data-tap="recite-say" aria-pressed="false">开始录</button><span class="tiny muted" id="rcClock" aria-live="polite"></span></div>
        <a class="link small" href="${outline}">先看提纲说一遍</a></section>
      <div id="rcRes" class="stack" aria-live="polite"></div>`;
    const btn = view.querySelector('#rcSay'), clock = view.querySelector('#rcClock'), res = view.querySelector('#rcRes');
    const say = (html) => { res.innerHTML = `<div class="card stack-s"><p class="small muted">${html}</p></div>`; };
    let tick = 0, began = 0;
    const idle = () => { clearInterval(tick); clock.textContent = ''; btn.textContent = res.querySelector('.rc-res') ? zhEn('再录一遍') : zhEn('开始录'); btn.setAttribute('aria-pressed', 'false'); btn.disabled = false; };
    const send = async (blob, secs, pauses, page) => {
      if (!blob) { say(zhEn('录音太短，没有交给语流。', 'Too short: not sent.')); return; }
      if (blob.size > 1400000) { say(zhEn('录音太长了，请一段一段背。', 'Too long: say it one paragraph at a time.')); return; }
      btn.disabled = true; res.innerHTML = '<div class="card"><span class="spin"></span></div>';
      try {
        const data = await new Promise((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result).split(',')[1]); fr.onerror = no; fr.readAsDataURL(blob); });
        if (page !== RC.page) return;
        const mime = /wav/.test(blob.type) ? 'audio/wav' : /mp4|m4a|aac/.test(blob.type) ? 'audio/mp4' : /ogg/.test(blob.type) ? 'audio/ogg' : 'audio/webm';
        const out = await api('/api/next/recite/check', { id: r.id, para: k, audio: { mime_type: mime, data }, duration: Math.round(secs * 10) / 10, pauses, request_id: sameRid('rc', [r.id, k, data, secs, pauses]) });
        if (page !== RC.page) return;
        const x = out.result;
        if (x.nothing_heard) { say(esc(x.note || zhEn('没听清你说的，再说一遍试试。', "I didn't catch that. Say it again."))); idle(); return; }
        rcResult(r, k, ks, x);
      } catch (e) {
        if (page !== RC.page) return;
        say(esc(e.message) + (e.code === 'recite_too_long' ? ` <a class="link small" href="#/recite/${r.id}">${zhEn('回到这篇稿子，一段一段背', 'Back to the text: one paragraph at a time')}</a>` : ''));
        // no answer: the recording is kept for another try, the same request (one use of the day's 20), not said again
        if (e.network || e.status === 409 || e.status >= 500) {
          res.querySelector('.card').insertAdjacentHTML('beforeend', `<button class="btn" type="button" id="rcAgain">${zhEn('用刚才的录音再试一次', 'Try again with this recording')}</button>`);
          res.querySelector('#rcAgain').onclick = () => { if (page === RC.page) send(blob, secs, pauses, page); };
        }
      }
      idle();
    };
    btn.onclick = async () => {
      if (RC.mr && RC.mr.state === 'recording') { RC.mr.stop(); return; }
      if (!micReady(() => btn.click())) return;
      rcStop(); res.innerHTML = '';
      const page = RC.page;
      let stream;
      try { stream = await micOpen(); } catch (e) { toast(e.message); return; }
      if (page !== RC.page) { micClose(stream); return; }
      const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(t => window.MediaRecorder && MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || '';
      let mr; try { mr = recorderFor(stream, Object.assign(type ? { mimeType: type } : {}, { audioBitsPerSecond: 32000 }), 180); } catch (e) { mr = new MediaRecorder(stream); }
      // silence on the page (Web Audio): pauses of 1.5 s or more; the apps record natively and send none
      const pauses = [], chunks = []; let ac = null, poll = 0, quiet = 0;
      const t0 = Date.now(), now = () => (Date.now() - t0) / 1000;
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC && !stream.app) {
        try {
          ac = new AC();
          const an = ac.createAnalyser(); an.fftSize = 512; ac.createMediaStreamSource(stream).connect(an);
          const buf = new Uint8Array(an.fftSize);
          let since = null, heard = false;
          poll = setInterval(() => {
            an.getByteTimeDomainData(buf);
            let sum = 0; for (let j = 0; j < buf.length; j++) { const v = (buf[j] - 128) / 128; sum += v * v; }
            const low = Math.sqrt(sum / buf.length) < 0.015;
            if (!low) { if (heard && since != null && now() - since >= 1.5) pauses.push([Math.round(since * 10) / 10, Math.round(now() * 10) / 10]); since = null; heard = true; } else if (since == null) since = now();
          }, 100);
        } catch (e) { ac = null; }
      }
      RC.mr = mr;
      mr.ondataavailable = e => { if (e.data && e.data.size && page === RC.page) chunks.push(e.data); };
      mr.onstop = () => {
        micClose(stream); clearInterval(poll); if (ac) ac.close(); clearTimeout(RC.timer); clearInterval(tick); RC.recording = false;
        if (page !== RC.page) return;  // left the page: dropped, never sent
        const secs = now();
        btn.textContent = zhEn('正在听…', 'Listening…'); btn.setAttribute('aria-pressed', 'false');
        send(secs < 0.7 || !chunks.length ? null : new Blob(chunks, { type: mr.mimeType || type || 'audio/webm' }), secs, pauses, page);
      };
      mr.start(); RC.recording = true; began = t0;
      btn.textContent = zhEn('说完了', 'Done'); btn.setAttribute('aria-pressed', 'true');
      tick = setInterval(() => { clock.textContent = rcSecs(Math.floor((Date.now() - began) / 1000)); }, 500);
      RC.timer = setTimeout(() => { if (mr.state === 'recording') mr.stop(); }, 180 * 1000);
    };
  }
  // the result of one check: the verdict (or the learner's confirm), the findings, the heat map, the next step
  function rcResult(r, k, ks, x) {
    const res = view.querySelector('#rcRes');
    const by = {}; x.sentences.forEach(v => { by[v.i] = v; });
    const left = x.sentences.filter(v => v.heat === 0).length;
    const notes = [];
    if (x.cut) notes.push(zhEn('这一遍太长，转写没听全，只给你看看，不算数。', 'Too long to hear it all: shown for you, not counted.'));
    if (x.too_fast) notes.push(zhEn('录音比读这些词需要的时间短很多，请想一想是不是都说了。', 'Much shorter than these words take: did you say them all?'));
    if (x.judge_failed) notes.push(zhEn('换掉的词这次没判出来。', 'The changed words could not be judged this time.'));
    if (x.misread_only) notes.push(zhEn('只有几个词可能被听错了。', 'Only a few words may have been misheard.'));
    let verdict = '';
    if (x.state === 'pending') verdict = `<b class="rc-verdict">这一遍看着都背出来了</b><p class="small muted">真的是不看稿子背出来的吗？</p>
      <div class="row rc-marks"><button class="btn primary" type="button" data-yes="1">这几句我都是背出来的</button><button class="btn" type="button" data-yes="0">没背出来</button></div>`;
    else if (x.state === 'confirmed') verdict = '<b class="rc-verdict">过了</b>';
    else if (x.state !== 'cut') verdict = '<b class="rc-verdict">还差一点</b>';
    res.innerHTML = `<div class="card stack-s rc-res">${verdict}${notes.map(n => `<p class="small muted">${esc(n)}</p>`).join('')}<p class="small muted" id="rcLevel" hidden></p></div>
      <div class="card stack-s"><ul class="rc-find">${(x.findings || []).map(f => `<li>${esc(rcFinding(f))}</li>`).join('')}</ul>
        ${aiScoreNote(zhEn('仅供参考', 'A guide only'))}
        <p class="tiny muted">${esc(zhEn(`漏了 ${left} 句 · 卡顿 ${x.halts || 0} 次 · 用时 ${rcSecs(x.seconds || 0)}，照读约 ${rcSecs(x.needed || 0)}`, `${left} missed · ${x.halts || 0} stumbles · ${rcSecs(x.seconds || 0)}, reading takes about ${rcSecs(x.needed || 0)}`))}</p></div>
      <div class="card stack-s"><h2 class="h3">每一句</h2>${rcHeat(r, x, ks)}${rcLegend()}<div id="rcDetail"></div></div>
      <a class="btn block" id="rcNextStep" href="#/recite/${r.id}">下一步</a>`;
    const detail = res.querySelector('#rcDetail');
    const mic = view.querySelector('#rcSay');  // one solid button: the confirm while one waits, else the record key
    if (mic) mic.classList.toggle('primary', x.state !== 'pending');
    res.querySelectorAll('[data-s]').forEach(b => b.onclick = () => {
      detail.innerHTML = rcSentence(r, x, Number(b.dataset.s));
      const fix = detail.querySelector('#rcFix');
      if (fix) fix.onclick = async () => {
        fix.disabled = true;
        try {
          const out = await api('/api/next/recite/fix', { id: r.id, try: x.try_id, i: Number(b.dataset.s) });
          rcResult(r, k, ks, out.result);
        } catch (e) { detail.insertAdjacentHTML('beforeend', `<p class="small muted">${esc(e.message)}</p>`); }
      };
    });
    res.querySelectorAll('[data-yes]').forEach(b => b.onclick = async () => {
      res.querySelectorAll('[data-yes]').forEach(v => { v.disabled = true; });
      try {
        const out = await api('/api/next/recite/confirm', { id: r.id, try: x.try_id, ok: b.dataset.yes === '1' });
        const box = res.querySelector('.rc-res');
        box.querySelector('.rc-verdict').textContent = out.state === 'confirmed' ? zhEn('过了') : zhEn('还差一点');
        box.querySelectorAll('.rc-marks, .rc-verdict + p').forEach(v => v.remove());
        if (mic) mic.classList.add('primary');
        const lv = k == null ? '' : zhEn(`这一段现在在「${RC_LEVELS[out.levels[k] - 1]}」。`, `This paragraph is now at “${enText(RC_LEVELS[out.levels[k] - 1])}”.`);
        const line = res.querySelector('#rcLevel'); line.textContent = (out.learnt ? zhEn('这篇背过了。', 'You know this text.') + ' ' : '') + lv; line.hidden = !line.textContent;
      } catch (e) {
        res.querySelectorAll('[data-yes]').forEach(v => { v.disabled = false; });
        const line = res.querySelector('#rcLevel'); line.textContent = e.message; line.hidden = false;
      }
    });
    // the next step: today's first task on this text, else back to it
    api('/api/next/recite/one?id=' + r.id).then(n => {
      const a = res.querySelector('#rcNextStep'), t = n.today && n.today.tasks && n.today.tasks[0];
      if (a && t) a.setAttribute('href', rcHref(r.id, t));
    }).catch(() => {});
    res.scrollIntoView({ block: 'start', behavior: REDUCED ? 'auto' : 'smooth' });
  }
  // 和上次比: the last recitations without the text, one row each (newest last), as the same coloured cells
  function rcHistory(r) {
    const rows = r.history.filter(h => h.method === 'full' && h.heat).slice(0, 4).reverse();
    if (rows.length < 1) return '';
    return `<section class="card stack-s"><h2 class="h3">脱稿记录</h2>${rows.map(h => `<div class="rc-heat-row"><span class="tiny muted">${h.para == null ? '整篇' : `第 ${h.para + 1} 段`} · ${new Date(h.at * 1000).toLocaleDateString(uiLang() === 'en' ? 'en' : 'zh-CN', { month: 'numeric', day: 'numeric' })}</span><span class="rc-cells">${h.heat.map(v => rcCell(v)).join('')}</span></div>`).join('')}${rcLegend()}</section>`;
  }
  // 跟读 one sentence at a time (/api/next/shadow, as on 听 → 跟读; one AI use a sentence): each sentence's share of its
  // words heard; the paragraph's ratios go to /recite/self (passed at 0.8 each, on the server). A sentence that passed
  // is kept for 再来一遍 (only the others are said again).
  function rcShadowWire(r, k, lv, sents, done) {
    const key = `${r.id}/${k}/${lv}`, kept = RC.shadow && RC.shadow.key === key ? RC.shadow.ratios : [];
    const ratios = sents.map((s, j) => (kept[j] >= 0.8 ? kept[j] : null)), finish = view.querySelector('#rcShDone');
    RC.shadow = { key, ratios };
    const sync = () => {
      const ready = !RC.recording && ratios.every(v => v != null);
      finish.disabled = !ready; finish.classList.toggle('primary', ready);
    };
    ratios.forEach((v, j) => { if (v != null) view.querySelector(`[data-out="${j}"]`).textContent = zhEn('这句过了'); });
    sync();
    view.querySelectorAll('[data-o]').forEach(b => b.onclick = () => rcPlay([sents[Number(b.dataset.o)].text], r.pack));
    const check = async (j, blob, page) => {
      const out = view.querySelector(`[data-out="${j}"]`);
      if (!blob) { out.textContent = zhEn('录音太短，没有交给语流', 'Too short: not sent'); sync(); return; }
      if (blob.size > 1400000) { out.textContent = zhEn('录音太长了，说这一句就好', 'Too long: just this sentence'); sync(); return; }
      out.innerHTML = '<span class="spin"></span>';
      try {
        const data = await new Promise((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result).split(',')[1]); fr.onerror = no; fr.readAsDataURL(blob); });
        if (page !== RC.page) return;
        const mime = /wav/.test(blob.type) ? 'audio/wav' : /mp4|m4a|aac/.test(blob.type) ? 'audio/mp4' : /ogg/.test(blob.type) ? 'audio/ogg' : 'audio/webm';
        const x = (await api('/api/next/shadow', { pack: r.pack, i: sents[j].i, shadow_version: r.shadow_version, audio: { mime_type: mime, data }, request_id: sameRid('rs', [r.pack, sents[j].i, r.shadow_version, mime, data]) })).result;
        if (page !== RC.page) return;
        const ws = x.words || [], miss = ws.filter(w => !w.ok).map(w => w.w);
        ratios[j] = ws.length ? ws.filter(w => w.ok).length / ws.length : 0;
        out.textContent = ratios[j] >= 0.8 ? zhEn('这句过了') : miss.length ? zhEn(`还差一点：没听到 ${miss.slice(0, 6).join(', ')}`, `Not yet: missed ${miss.slice(0, 6).join(', ')}`) : zhEn('还差一点');
      } catch (e) { if (page !== RC.page) return; out.textContent = e.message; }
      sync();
    };
    view.querySelectorAll('[data-r]').forEach(b => b.onclick = () => {
      const j = Number(b.dataset.r), n = (sents[j].text.match(/\S+/g) || []).length;
      rcRecord(b, n * 1.0 + 4, (blob, page) => check(j, blob, page), sync);
    });
    finish.onclick = () => { rcStop(); finish.disabled = true; done(ratios.map(v => Math.max(0, Math.min(1, v)))); };
  }
  // one recording (the record key: tap to start, tap again to stop; stops on its own after secs, at most 25).
  // done(blob, page): blob null when shorter than 0.7 s (a stray tap, not sent to the AI); nothing when the page was
  // left meanwhile (the recording is dropped). state(): called when recording starts and stops.
  async function rcRecord(btn, secs, done, state) {
    if (RC.mr && RC.mr.state === 'recording') { RC.mr.stop(); return; }
    if (!micReady(() => rcRecord(btn, secs, done, state))) return;
    rcStop();
    const page = RC.page;
    let stream;
    try { stream = await micOpen(); } catch (e) { toast(e.message); return; }
    if (page !== RC.page) { micClose(stream); return; }
    const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(t => window.MediaRecorder && MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || '';
    const mr = recorderFor(stream, type ? { mimeType: type } : undefined, 25), chunks = [];
    const t0 = Date.now();
    RC.mr = mr;
    mr.ondataavailable = e => { if (e.data && e.data.size && page === RC.page) chunks.push(e.data); };
    mr.onstop = () => {
      micClose(stream); clearTimeout(RC.timer); RC.recording = false;
      btn.classList.remove('on'); btn.setAttribute('aria-pressed', 'false'); btn.setAttribute('aria-label', zhEn('录音'));
      if (page !== RC.page) return;  // left the page: dropped, never sent
      if (state) state();
      if (Date.now() - t0 < 700) { done(null, page); return; }
      if (chunks.length) done(new Blob(chunks, { type: mr.mimeType || type || 'audio/webm' }), page);
    };
    mr.start(); RC.recording = true; btn.classList.add('on'); btn.setAttribute('aria-pressed', 'true'); btn.setAttribute('aria-label', zhEn('停止录音'));
    if (state) state();
    RC.timer = setTimeout(() => { if (mr.state === 'recording') mr.stop(); }, Math.min(25, secs) * 1000);
  }
