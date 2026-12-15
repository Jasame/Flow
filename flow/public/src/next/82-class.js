  /* ---------- 班级试用 (class_service.py): join a class with the teacher's code, leave at any time; a teacher sees the whole class's numbers only ---------- */
  // What a teacher sees and does not, said the same way before joining and on the teacher's own page.
  const CLASS_SEES = ['最近 7 天全班几人在学', '全班最常错的 5 个语法点'];  // i18n: keep (consent)
  const CLASS_NOT = ['你的名字、作业、答题和学习记录', '你一个人学了多少、错了什么'];  // i18n: keep (consent)
  const CLASS_SEES_EN = ['How many in the class studied in the last 7 days', "The class's 5 most-missed grammar points"];
  const CLASS_NOT_EN = ['Your name, work, answers and study records', 'How much you studied or what you got wrong'];
  // What a learner agrees to by joining stays Chinese in English mode, with a grey English line under it (not looked up).
  const consentLine = (zh, en) => (uiLang() === 'en' ? `<span data-zh>${zh}</span><br><span class="tiny muted" lang="en" translate="no">${en}</span>` : zh);
  // 年龄段 and a guardian's agreement (81-privacy.js) asked while joining: Chinese in English mode too, as its errors
  const classAge = html => (uiLang() === 'en' ? `<div class="stack-s" data-zh>${html}</div>` : html);
  const classLink = code => `${location.origin}/#/invite/${encodeURIComponent(code)}`;
  // 第一期 (the 内测版): with 让老师看到我练没练, the name and two ticks are seen for those who agree, so the lists say so
  const CLASS_SEES_P1 = [...CLASS_SEES, '你同意的话：你的称呼，以及每周学过没有、本周练练过没有'];  // i18n: keep (consent)
  const CLASS_SEES_P1_EN = [...CLASS_SEES_EN, "If you agree: your name, and whether you studied and did this week's practice each week"];
  const CLASS_NOT_P1 = ['你写的内容、作业、答题和分数', '你学了多久、错了什么；没同意的话，连你的名字也看不到'];  // i18n: keep (consent)
  const CLASS_NOT_P1_EN = ['What you wrote, your work, answers and scores', "How long you studied or what you got wrong; if you don't agree, not even your name"];
  function classTerms(min) {
    const p1 = phase1On(), sees = p1 ? CLASS_SEES_P1 : CLASS_SEES, seesEn = p1 ? CLASS_SEES_P1_EN : CLASS_SEES_EN;
    const not = p1 ? CLASS_NOT_P1 : CLASS_NOT, notEn = p1 ? CLASS_NOT_P1_EN : CLASS_NOT_EN;
    return `<div class="cls-terms"><div><b>老师能看到</b><ul>${sees.map((x, i) => `<li class="yes">${consentLine(x, seesEn[i])}</li>`).join('')}</ul></div>
      <div><b>老师看不到</b><ul>${not.map((x, i) => `<li class="no">${consentLine(x, notEn[i])}</li>`).join('')}</ul></div></div>
      <p class="tiny muted">${consentLine(`不满 ${min || 5} 人的班不出任何数字。随时可以退出，退出后老师的汇总里就不再算你。`,  // i18n: keep (consent)
        `Classes with fewer than ${min || 5} people show no numbers. You can leave at any time and are then no longer counted.`)}</p>`;
  }
  // 我的 → 班级's value: the class's name (typed by a person: it stays as it is, data-zh) or 未加入
  function meClassValue(name) {
    const v = document.getElementById('meClassV'); if (!v) return;
    if (name) v.setAttribute('data-zh', ''); else v.removeAttribute('data-zh');
    v.textContent = name || '未加入';
  }
  // 我的 → 班级: the class row's value, and the teacher's own group, filled in once /api/next/class answers.
  function meClass() {
    api('/api/next/class').then(k => {
      S.myClass = k;
      classShowOnce(k);  // 让老师看到我练没练: an older member is asked once
      meClassValue(k.member ? k.member.name : '');
      const at = document.getElementById('meTeach');
      if (at && k.teaching.length) at.innerHTML = `<section class="gsec" aria-label="我的班级"><h2 class="ghead">我的班级</h2><div class="glist">${k.teaching.map(t => grow(`#/class/${t.id}`, `<span data-zh>${esc(t.name)}</span>`, t.active ? '全班汇总' : '已停用', '', 'me-class-teach')).join('')}</div>
        <p class="tiny muted gfoot">你是这些班的老师：这里只有全班的数字，看不到任何学生的名字、作业和记录。</p></section>`;
    }).catch(() => { const v = document.getElementById('meClassV'); if (v) v.textContent = ''; });
  }
  async function classSheet(code) {
    if (!S.user) return needLogin('登录后才能加入班级');
    const open = meSheetLater(code && '#meClass');  // 我的's row on a tablet: its column, if that is still wanted when the answer is here; the invite link asks for that row (81-me.js)
    let k = S.myClass;
    try { k = await api('/api/next/class'); S.myClass = k; } catch (e) { if (!k) return toast(e.message); }
    if (k.member) return classMemberSheet(k, open);
    open(`<div class="stack"><h2 class="h2" id="sheetTitle">加入班级</h2>
      <p class="small">${consentLine('老师给你邀请码，加入后老师能看到全班的学习情况，但看不到你一个人的。',  // i18n: keep (consent)
        'Your teacher gives you the invite code. After you join, they see how the class is doing, but nothing about you alone.')}</p>${classTerms(k.min)}
      <form id="clsF" class="stack" novalidate><div class="code-row"><label class="field">邀请码<input name="code" type="text" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" placeholder="6 位，字母和数字" value="${esc(code || '')}" required></label>
        <button class="btn small" type="submit">查找</button></div></form>
      <div id="clsFound" class="stack-s" hidden></div>
      <p class="err" id="clsErr" role="alert"></p><button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      const form = card.querySelector('#clsF'), err = card.querySelector('#clsErr'), found = card.querySelector('#clsFound');
      const look = async () => {
        err.removeAttribute('data-zh'); err.textContent = ''; found.hidden = true;
        const c = form.code.value.trim();
        if (!c) return fieldError(form, err, { message: '请输入老师给你的邀请码', field: 'code' });
        try {
          const r = await api('/api/next/class/find', { code: c });
          // 年龄段 first, and under 14 a guardian's agreement (privacy_service): asked here when not on record yet
          const needAge = !S.user.age || (S.user.age === 'u14' && !S.user.guardian);
          // the teacher's name stays as typed (「还没有指定」 comes from the server in the page's language)
          found.innerHTML = `<div class="card sunk cls-found"><b data-zh>${esc(r.name)}</b><span class="small muted">老师 <span translate="no">${esc(r.teacher)}</span></span></div>
            ${r.teaching ? '<p class="small muted">你是这个班的老师，不用加入；在「我的班级」里看全班汇总。</p>' : `${needAge ? classAge(ageFields(S.user.age, S.user.guardian)) : ''}${phase1On() ? classShowAsk('', S.user.age === 'u14' || needAge) : ''}<button class="btn primary" id="clsJoin" type="button">加入这个班</button>`}`;
          found.hidden = false;
          if (needAge) bindAge(found, S.user.guardian);
          const ask = found.querySelector('#clsShow'); if (ask) bindShowAsk(ask);
          const j = found.querySelector('#clsJoin');
          if (j) j.onclick = async () => {
            const a = needAge ? readAge(found) : {}, p = needAge ? ageProblem(a, true, S.user.guardian) : '';
            if (p) { err.setAttribute('data-zh', ''); err.textContent = p; return; }
            const sh = ask ? readShowAsk(ask) : {};
            if (sh && (a.age || S.user.age) !== 'u14') sh.show_guardian = false;  // the guardian's tick counts under 14 only
            if (!sh) { err.removeAttribute('data-zh'); err.textContent = '请先选「同意」或「先不」：老师能不能看到你每周练没练'; return; }
            err.removeAttribute('data-zh'); j.disabled = true;
            try { S.myClass = await api('/api/next/class/join', { code: c, ...a, ...sh }); if (needAge) Object.assign(S.user, { age: a.age, guardian: S.user.guardian || a.guardian }); closeSheet(); toast(zhEn(`已加入「${r.name}」`, `Joined “${r.name}”`)); meClassValue(r.name); if (location.hash.startsWith('#/invite')) location.replace('#/me'); }
            catch (x) { err.textContent = x.message; j.disabled = false; }
          };
        } catch (x) { fieldError(form, err, { message: x.message, field: 'code' }); }
      };
      form.onsubmit = e => { e.preventDefault(); look(); };
      if (code) look();
    });
  }
  /* ---------- 班级本周练 (class_service.py, 路径 × 场景 第一期: the 内测版 only, phase1On) ----------
     A number is never the ones who did not: the server sends {key} (all / most / few / n), and nothing under k.min. */
  function classCount(x, verb) {
    if (!x) return '';
    return x.key === 'all' ? `全班都${verb}` : x.key === 'most' ? `大部分人${verb}` : x.key === 'few' ? `不到 5 人${verb}` : `${x.n} 人${verb}`;
  }
  function classWeekHref(w) { return w.kind === 'pack' ? `#/m/${encodeURIComponent(w.id)}` : `#/graph/${encodeURIComponent(w.id)}`; }
  function classWeekKind(w) { return w.kind === 'pack' ? '精选文章' : '语法点'; }
  // 我的 → 班级: this week, for a member: the teacher's pick (with their own 已练) and the class's numbers up to yesterday.
  function classWeekMember(m, min) {
    const w = m.week;
    const nums = !m.ready ? `<p class="small muted">班里满 ${min} 人以后，这里会显示全班这周的情况。</p>`
      : m.paused ? '<p class="small muted">这周的全班数字暂不显示。</p>'
      : `<p class="small">${m.studied ? `这周${classCount(m.studied, '学过')}` : '这周的数字明天起显示'}</p>${w ? `<p class="small">${w.practised ? `本周练${classCount(w.practised, '练过')}` : '本周练的数字明天起显示'}</p>` : ''}
        <p class="tiny muted">只算到昨天，看不到任何人的名字和记录。</p>`;
    return `<div class="card flat stack-s cls-week"><b>这周</b>
      ${w ? `<a class="cls-week-pick" href="${classWeekHref(w)}" data-close><span class="small muted">本周练 · ${classWeekKind(w)} · 老师推荐</span><b>${esc(w.title)}</b><span class="small ${w.done ? 'ok' : 'muted'}">你：${w.done ? '已练' : '还没练'}</span></a>`
        : '<p class="small muted">老师这周还没有挑本周练。</p>'}${nums}</div>`;
  }
  // The teacher's page: this week's pick, how many practised it (up to now), and a sheet to pick or change it.
  function classWeekTeach(k) {
    const w = k.week;
    return `<div class="card flat stack-s cls-week" id="clsWeek"><h2 class="h2">本周练</h2>
      ${w ? `<a class="cls-week-pick" href="${classWeekHref(w)}"><span class="small muted">${classWeekKind(w)} · ${esc(w.set)} 挑的</span><b>${esc(w.title)}</b></a>
          <p class="small">${w.practised ? classCount(w.practised, '练过') : w.practised === null ? '几人练过，明天起显示' : `班里满 ${k.min} 人以后显示几人练过`}</p>
          <div class="row"><button class="btn" id="clsWeekPick" type="button">换一个</button><button class="btn ghost" id="clsWeekOff" type="button">这周不练了</button></div>`
        : `<p class="small muted">挑一篇精选文章或一个语法点，班里每个人的「今日」都会多一行「班级本周练」，不算必做。周一到周日有效，下周再挑。</p>
          <button class="btn primary" id="clsWeekPick" type="button">挑本周练</button>`}
      <p class="tiny muted">文章做完「理解」算练过；语法点这周答了 5 题以上算练过。只算到昨天，只显示全班的数字，不到 5 人不显示，也不显示谁没练。</p></div>`;
  }
  async function classWeekSet(k, kind, ref) {
    try { await api('/api/next/class/week', kind ? { id: k.id, kind, ref } : { id: k.id, clear: true }); closeSheet(); toast(kind ? '已设为本周练' : '这周不练了'); route(true); }
    catch (x) { toast(x.message); }
  }
  function classWeekSheet(k) {
    let tab = 'pack', q = '', timer = 0;
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">挑本周练</h2>
      <div class="seg two" role="tablist" aria-label="挑什么"><button role="tab" type="button" data-wt="pack" aria-selected="true">精选文章</button><button role="tab" type="button" data-wt="node" aria-selected="false">语法点</button></div>
      <input class="input" id="clsWeekQ" type="search" placeholder="搜标题" aria-label="搜标题" autocomplete="off">
      <div class="stack-s" id="clsWeekList"><p class="small muted">正在读取…</p></div>
      <button class="btn ghost" data-close type="button">取消</button></div>`, card => {
      const list = card.querySelector('#clsWeekList');
      const draw = async () => {
        let r;
        try { r = await api(`/api/next/class/picks?id=${encodeURIComponent(k.id)}&q=${encodeURIComponent(q)}`); } catch (x) { list.innerHTML = `<p class="err">${esc(x.message)}</p>`; return; }
        const items = tab === 'pack' ? r.packs : r.nodes;
        list.innerHTML = items.length ? items.map(it => `<button class="card flat cls-week-item" type="button" data-ref="${esc(it.id)}"><b>${esc(it.title)}</b>${it.level ? `<span class="small muted">${esc(it.level)}</span>` : ''}</button>`).join('')
          : '<p class="small muted">没有找到，换个词试试。</p>';
        list.querySelectorAll('[data-ref]').forEach(b => { b.onclick = () => { b.disabled = true; classWeekSet(k, tab, b.dataset.ref); }; });
      };
      card.querySelectorAll('[data-wt]').forEach(b => { b.onclick = () => { tab = b.dataset.wt; card.querySelectorAll('[data-wt]').forEach(x => x.setAttribute('aria-selected', String(x === b))); draw(); }; });
      card.querySelector('#clsWeekQ').oninput = e => { q = e.target.value.trim(); clearTimeout(timer); timer = setTimeout(draw, 250); };
      draw();
    });
  }
  /* ---------- 让老师看到我练没练 (class_service.py, 第一期: the 内测版 only): asked once when joining, a switch in 我的 → 班级 ---------- */
  const SHOW_TEXT = '同意的话，老师能看到你在班里的称呼，以及你这周学过没有、本周练练过没有（只有这两个勾）。看不到你写的内容、分数、错题和学了多久。不同意也能加入班级，以后随时可以在设置里改。';
  const SHOW_GUARD = '我是家长（或监护人），也同意老师看到孩子每周练没练（只有两个勾）。';
  // the block itself: the name, then 〔同意〕〔先不〕 with neither chosen; under 14 a guardian's tick once 同意 is chosen
  function classShowAsk(alias, under14) {
    return `<div class="card sunk stack-s cls-show" id="clsShow"><b>老师想看到大家每周练没练</b><p class="small">${SHOW_TEXT}</p>
      <label class="field">老师看到的称呼（可以写名字或昵称，默认是你的用户名）<input name="alias" type="text" maxlength="20" autocomplete="off" placeholder="默认是你的用户名" value="${esc(alias || '')}"></label>
      <div class="row" role="group" aria-label="让老师看到我练没练"><button class="btn" type="button" data-show="1" aria-pressed="false">同意</button><button class="btn" type="button" data-show="0" aria-pressed="false">先不</button></div>
      ${under14 ? `<label class="checkline" id="clsShowG" hidden><input type="checkbox" name="show_guardian"><span>${SHOW_GUARD}</span></label>` : ''}</div>`;
  }
  function bindShowAsk(box) {
    box.querySelectorAll('[data-show]').forEach(b => { b.onclick = () => {
      box.querySelectorAll('[data-show]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
      const g = box.querySelector('#clsShowG'); if (g) g.hidden = b.dataset.show !== '1';
    }; });
  }
  // {show, alias, show_guardian}, or null while neither button is chosen
  function readShowAsk(box) {
    const on = box.querySelector('[data-show][aria-pressed="true"]');
    if (!on) return null;
    const g = box.querySelector('[name=show_guardian]');
    return { show: on.dataset.show === '1', alias: box.querySelector('[name=alias]').value.trim(), show_guardian: !!(g && g.checked) };
  }
  // 我的 → 班级 for a member: the switch, the name, and under 14 the guardian's tick
  function classShowSetting(sh) {
    return `<div class="card flat stack-s cls-show" id="clsShowSet"><label class="checkline"><input type="checkbox" name="show_on" ${sh.on ? 'checked' : ''}><span><b>让老师看到我练没练</b></span></label>
      <p class="small muted">打开后，老师能看到你的称呼，以及这周学过没有、本周练练过没有（只有这两个勾），看不到内容和分数。随时可以关掉。</p>
      <label class="field">老师看到的称呼<input name="alias" type="text" maxlength="20" autocomplete="off" value="${esc(sh.alias || '')}"></label>
      ${sh.under14 ? `<label class="checkline"><input type="checkbox" name="show_guardian" ${sh.guardian ? 'checked' : ''}><span>${SHOW_GUARD}</span></label>` : ''}
      ${sh.on && !sh.shown ? (sh.no_age ? '<p class="small">先选一下年龄段，老师才能看到你。</p>' : '<p class="small">家长还没有勾选，老师现在看不到你。</p>') : ''}
      <button class="btn" type="button" id="clsShowSave">保存</button></div>`;
  }
  async function saveShow(data, done) {
    try { const r = await api('/api/next/class/show', data); if (S.myClass && S.myClass.member) S.myClass.member.show = r.show; toast('已保存'); if (done) done(r.show); }
    catch (x) { toast(x.message); }
  }
  // asked once (an older member, after the feature came): the same block, no joining button
  function classShowOnce(k) {
    const sh = k && k.member && k.member.show;
    if (!sh || sh.asked || !sh.active || S.showAsked || !phase1On()) return;
    S.showAsked = true;
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">${esc(k.member.name)}</h2>${classShowAsk(sh.alias, sh.under14)}
      <p class="err" id="clsShowErr" role="alert"></p><button class="btn primary" id="clsShowOk" type="button">好</button></div>`, card => {
      const box = card.querySelector('#clsShow'); bindShowAsk(box);
      card.querySelector('#clsShowOk').onclick = () => {
        const a = readShowAsk(box);
        if (!a) { card.querySelector('#clsShowErr').textContent = '请先选「同意」或「先不」'; return; }
        saveShow({ on: a.show, alias: a.alias, guardian: a.show_guardian }, () => closeSheet());
      };
    });
  }
  function classMemberSheet(k, open) {
    const m = k.member;
    (open || meSheet)(`<div class="stack"><h2 class="h2" id="sheetTitle">我的班级</h2>
      <div class="card sunk cls-found"><b data-zh>${esc(m.name)}</b><span class="small muted">${zhEn(`老师 ${esc(m.teacher || '还没有指定')} · ${esc(m.joined)} 加入`,  // i18n: keep
        `${m.teacher ? `Teacher <span translate="no">${esc(m.teacher)}</span>` : 'No teacher yet'} · joined ${m.joined ? dayMonth(m.joined, true) : ''}`)}</span></div>
      ${m.active ? '' : '<p class="small">这个班级已经停用：老师不再看到汇总。你可以退出。</p>'}${m.active && phase1On() && m.week !== undefined ? classWeekMember(m, k.min) : ''}${m.active && phase1On() && m.show ? classShowSetting(m.show) : ''}${classTerms(k.min)}
      <div id="clsLeave" class="stack-s"><button class="btn" id="clsOut" type="button">退出班级</button></div>
      <p class="err" id="clsErr" role="alert"></p><button class="btn ghost" data-close type="button">完成</button></div>`, card => {
      const box = card.querySelector('#clsLeave'), err = card.querySelector('#clsErr');
      const set = card.querySelector('#clsShowSet');
      if (set) set.querySelector('#clsShowSave').onclick = () => {
        const g = set.querySelector('[name=show_guardian]');
        saveShow({ on: set.querySelector('[name=show_on]').checked, alias: set.querySelector('[name=alias]').value.trim(), ...(g ? { guardian: g.checked } : {}) },
          () => classMemberSheet(S.myClass));  // drawn again, so what it says matches what was kept
      };
      card.querySelector('#clsOut').onclick = () => {
        box.innerHTML = `<p class="small">退出后，老师的汇总里马上不再算你；你自己的学习记录都还在。以后想回来，再输入一次邀请码就行。</p>
          <div class="row"><button class="btn danger-btn" id="clsOutYes" type="button">确定退出</button><button class="btn ghost" id="clsOutNo" type="button">不退出</button></div>`;
        box.querySelector('#clsOutNo').onclick = closeSheet;
        box.querySelector('#clsOutYes').onclick = async e => {
          e.target.disabled = true;
          try { S.myClass = await api('/api/next/class/leave', {}); closeSheet(); toast(zhEn(`已退出「${m.name}」`, `Left “${m.name}”`)); meClassValue(''); }
          catch (x) { err.textContent = x.message; e.target.disabled = false; }
        };
      };
    });
  }
  // #/invite/<code>: the link a teacher sends: 我的, with the sheet open and the code filled in. (#/join is 认识语流's sign-up.)
  async function joinRoute(code) {
    S.invite = code;  // a sign-up from here counts against the class's allowance, not the school network's (auth_service)
    await meView();
    if (!S.user) return openLogin('注册以后就能加入这个班（已经有账号就点「登录」）', 'reg');  // the link is mostly for new learners
    classSheet(code);
  }

  /* ---------- 老师模式 (teacher_service.py): a 老师账号 signs up with a one-use link; its home lists and makes its classes ---------- */
  const TEACH_SEES = ['全班最近 7 天几人在学，和近 4 周每周的人数', '全班最常错的 5 个语法点（点进去是讲解和练习）'];
  const TEACH_NOT = ['任何学生的名字、作业、答题和学习记录', '某一个学生学了多少、错了什么'];
  // 第一期 (the 内测版): 让老师看到我练没练
  const TEACH_SEES_P1 = ['全班最近 7 天几人在学，和近 4 周每周的人数', '全班最常错的 5 个语法点（点进去是讲解和练习）', '自己同意了的同学：称呼，以及每周学过没有、本周练练过没有'];
  const TEACH_NOT_P1 = ['任何学生写的内容、作业、答题和分数，学了多久、错了什么', '没同意的同学的名字和练没练'];
  function teachTerms(min) {
    const p1 = phase1On();
    return `<div class="cls-terms"><div><b>你能看到</b><ul>${(p1 ? TEACH_SEES_P1 : TEACH_SEES).map(x => `<li class="yes">${x}</li>`).join('')}</ul></div>
      <div><b>你看不到</b><ul>${(p1 ? TEACH_NOT_P1 : TEACH_NOT).map(x => `<li class="no">${x}</li>`).join('')}</ul></div></div>
      <p class="tiny muted">班里不满 ${min || 5} 人时不显示任何数字；学生退出后马上不再计入。学生加入前会先看到这些。</p>`;
  }
  const TEACH_LINK_KEY = 'flow-teacher-link';
  function teachIntro(title) { return `<div><span class="kicker">老师</span><h1 class="h1">${title}</h1></div>`; }
  function teachWhat() {
    return `<div class="card flat stack-s"><b>老师账号能做什么</b><ul class="cls-list"><li>自己建班级，拿到 6 位邀请码、加入链接和二维码，发给学生</li>
      <li>看全班汇总：最近 7 天几人在学、近 4 周每周人数、全班最常错的 5 个语法点</li><li>看不到任何学生的名字、作业、答题和学习记录</li></ul>
      <a class="link small" href="#/guide/teacher">老师操作说明</a></div>`;
  }
  // #/teacher/<token>: the 老师注册链接. The token leaves the address bar at once (kept for this tab only), so it is not
  // left in the history or a screenshot; the sign-up sheet sends it with the form.
  async function teacherSignup(token) {
    if (token) { try { sessionStorage.setItem(TEACH_LINK_KEY, token); } catch (e) { /* the sheet still has it */ } history.replaceState(null, '', location.pathname + location.search + '#/teacher'); }
    else { try { token = sessionStorage.getItem(TEACH_LINK_KEY) || ''; } catch (e) { token = ''; } }
    if (S.user && S.user.teacher) { try { sessionStorage.removeItem(TEACH_LINK_KEY); } catch (e) { /* nothing kept */ } location.replace('#/teach'); return; }
    const page = body => { view.innerHTML = `<div class="stack cls-page">${teachIntro('注册老师账号')}${body}${teachWhat()}</div>`; };
    if (!token) return page('<div class="card flat"><p>老师账号要用语流发给你的「老师注册链接」注册，一条链接只能注册一个老师账号。还没有链接，请联系语流。在登录框里直接注册，得到的是学生账号。</p></div>');
    if (S.user) {
      page(`<div class="card flat stack-s"><p>这台设备上现在登录着一个学生账号。老师账号要另外注册：可以把它加到这台设备上，学生账号留着，以后在「我的 → 账号和隐私 → 切换账号」里点一下就能回去。</p>
        <div class="row"><button class="btn primary" id="tOut" type="button">把老师账号加到这台设备</button></div></div>`);
      // 切换账号 (the owner, 2026-11-26): the student account stays on this device, a tap in 我的 → 切换账号 goes back
      document.getElementById('tOut').onclick = async e => {
        e.target.disabled = true; await OUTBOX.flush(); e.target.disabled = false;
        openLogin('学生账号会留在这台设备上，以后在「我的 → 账号和隐私 → 切换账号」里点一下就能回去。注册时要验证邮箱，忘记密码时用它找回。', 'reg', { teacher: token, add: true });
      };
      return;
    }
    let ok;
    try { ok = await api('/api/teacher/check', { token }); }
    catch (x) { return page(`<div class="card flat"><p>${esc(x.message)}</p></div>`); }
    page(`<div class="card flat stack-s"><p>这是语流发给你的老师注册链接，有效到 ${esc(ok.expires)}（北京时间），只能注册一个老师账号。</p>
      <button class="btn primary" id="tReg" type="button">注册老师账号</button>
      <p class="tiny muted">${zhEn('已经有老师账号了？', 'Already have a teacher account? ')}<button class="link small" type="button" id="tLogin">直接登录</button></p></div>`);
    const open = () => openLogin('用这条链接注册的是老师账号。注册时要验证邮箱，忘记密码时用它找回。', 'reg', { teacher: token });
    document.getElementById('tReg').onclick = open;
    document.getElementById('tLogin').onclick = () => openLogin('', 'pw');
    open();
  }
  // #/teach (and #/ for a teacher account): its classes, and a new one.
  async function teachHome() {
    if (!S.user) {
      view.innerHTML = `<div class="stack cls-page">${teachIntro('我的班级')}<div class="card flat stack-s"><p>登录老师账号后，这里是你的班级。</p><button class="btn primary" id="lg" type="button">登录</button></div>${teachWhat()}</div>`;
      document.getElementById('lg').onclick = () => openLogin('', 'pw'); return;
    }
    const k = await api('/api/next/class'); S.myClass = k;
    if (!S.user.teacher && !k.teaching.length) { location.replace('#/'); return; }  // a 学生账号 has no teacher page
    const rows = k.teaching.map(t => `<a class="card flat cls-row" href="#/class/${t.id}"><span class="stack-s"><b data-zh>${esc(t.name)}</b><span class="small muted">邀请码 ${esc(t.code)}</span></span>
      <span class="small${t.active && t.ready ? '' : ' muted'}">${!t.active ? '已停用' : t.ready ? '看全班汇总 ›' : `还不到 ${k.min} 人 ›`}</span></a>`).join('');
    view.innerHTML = `<div class="stack cls-page">${teachIntro('我的班级')}${S.user.teacher ? '<span class="small muted">老师账号</span>' : ''}
      ${rows ? `<div class="stack-s">${rows}</div>` : '<div class="card flat"><p>还没有班级。先建一个，拿到邀请码发给学生。</p></div>'}
      ${S.user.teacher ? `<form class="card flat stack-s" id="tNew" novalidate><h2 class="h2">新建班级</h2>
        <label class="field">班级名<input name="name" type="text" maxlength="30" placeholder="比如 大学英语（2）班" autocomplete="off" required><span class="hint">2–30 个字。建好以后可以改名。</span></label>
        <button class="btn primary" type="submit">新建班级</button><p class="err" id="tErr" role="alert"></p></form>` : ''}
      <div class="card flat stack-s">${teachTerms(k.min)}</div>
      <p class="small"><a class="link" href="#/guide/teacher">老师操作说明</a></p>
      <p class="tiny muted">想看看学生用的语流，点下面的「练习」「单词」随便用；老师账号不能加入班级，自己学的也不算进任何班级的数字。</p></div>`;
    const f = document.getElementById('tNew');
    if (f) f.onsubmit = async e => {
      e.preventDefault(); const err = document.getElementById('tErr'); err.textContent = '';
      const name = f.name.value.trim();
      if (name.length < 2 || name.length > 30) return fieldError(f, err, { message: '班级名写 2–30 个字', field: 'name' });
      const b = f.querySelector('[type=submit]'); b.disabled = true;
      try { const r = await api('/api/next/class/create', { name }); S.myClass = r; toast('班级建好了：把邀请码发给学生'); location.hash = `#/class/${r.created}`; }
      catch (x) { fieldError(f, err, { message: x.message, field: 'name' }); b.disabled = false; }
    };
  }

  /* A whole-class number as the server words it (class_service.count): never how many did not, nothing under 5. */
  function classShort(x) { return !x ? '' : x.key === 'all' ? zhEn('全班', 'All') : x.key === 'most' ? zhEn('大部分', 'Most') : x.key === 'few' ? zhEn('不到 5', 'Under 5') : String(x.n); }
  function classBar(x, top) { return !x ? 3 : x.key === 'all' ? 100 : x.key === 'few' ? 8 : x.key === 'most' ? 88 : Math.max(3, Math.round(x.n / top * 100)); }
  // 让老师看到我练没练: the ones who agreed, by the name they chose; two ticks this week (to yesterday) and last
  function classRoster(k) {
    const tick = v => v === null || v === undefined ? '<span class="muted">·</span>' : v ? '<span class="ok">✓</span>' : '<span class="muted">—</span>';
    const wk = k.roster_weeks || {}, pt = !!wk.this, pl = !!wk.last;  // a 本周练 column only for a week that had one
    const rows = k.roster.map(r => `<tr><td data-zh>${esc(r.name)}</td><td>${tick(r.this.studied)}</td>${pt ? `<td>${tick(r.this.practised)}</td>` : ''}<td>${tick(r.last.studied)}</td>${pl ? `<td>${tick(r.last.practised)}</td>` : ''}</tr>`).join('');
    return `<div class="card flat stack-s cls-roster"><h2 class="h2">同学这周练没练</h2>
      ${k.roster.length ? `<table class="cls-tbl"><thead><tr><th>称呼</th><th>本周学过</th>${pt ? '<th>本周练</th>' : ''}<th>上周学过</th>${pl ? '<th>上周练</th>' : ''}</tr></thead><tbody>${rows}</tbody></table>`
        : '<p class="small muted">还没有同学打开「让老师看到我练没练」。</p>'}
      ${k.hidden ? `<p class="tiny muted">还有 ${k.hidden} 人没开（同学自己决定，不代表没练）</p>` : ''}
      <p class="tiny muted">只列自己同意的同学，只有这两个勾，只算到昨天。看不到内容、分数、错题和学了多久。</p></div>`;
  }
  /* ---------- the teacher's page: #/class/<id> ---------- */
  async function classView(id) {
    if (!S.user) { view.innerHTML = '<div class="empty"><p>登录老师的语流账号后，才能看班级汇总。</p><button class="btn primary" id="lg">登录</button></div>'; document.getElementById('lg').onclick = () => openLogin('', 'pw'); return; }
    const k = await api(`/api/next/class/teach?id=${encodeURIComponent(id)}`);
    const weeks = k.weeks || [], top = Math.max(1, k.members || 1);
    const body = !k.active ? '<div class="card flat"><p>这个班级已经停用：不能再加入，这里也不再显示汇总。需要重新启用，请联系语流。</p></div>'
      : !k.ready ? `<div class="card flat stack-s"><b>班里还不到 ${k.min} 人</b><p class="small muted">满 ${k.min} 人后，这里显示全班的汇总：最近 7 天几人在学、全班最常错的 5 个语法点。为了保护每个学生，人少的时候不出任何数字。</p></div>`
      : `${k.active_7d === null ? `<div class="card flat stack-s"><p class="small muted">${zhEn(`没开「让老师看到」的同学不到 ${k.min} 人，不显示他们的数字。`, `Fewer than ${k.min} students have it off, so no numbers for them.`)}</p></div>` : `<div class="card flat stack-s cls-now"><div class="cls-big"><b>${classShort(k.active_7d)}</b>${k.active_7d && k.active_7d.key === 'n' ? `<span>${zhEn('人', 'students')}</span>` : ''}</div><span class="small muted">近 7 天在学</span>
          <div class="cls-weeks" role="img" aria-label="${zhEn(`近 4 周每周在学：${weeks.map(w => classShort(w.studied)).join('、')}`, `Studied in each of the last 4 weeks: ${weeks.map(w => classShort(w.studied)).join(', ')}`)}">${weeks.map((w, i) => `<div class="w${i === weeks.length - 1 ? ' now' : ''}"><div class="col"><i data-h="${classBar(w.studied, top)}"></i></div><b>${classShort(w.studied)}</b><span>${esc(w.label)}</span></div>`).join('')}</div>
          <p class="tiny muted">${zhEn(`不写总人数和没学的人数：不到 ${k.min} 人写「不到 ${k.min}」，没学的不到 ${k.min} 人写「大部分」。`, `No totals and never how many did not: under ${k.min} shows as “under ${k.min}”, and “most” when fewer than ${k.min} did not.`)}</p>
          <p class="tiny muted">${esc(k.rule)}</p></div>`}
        <div class="card flat stack-s"><h2 class="h2">近 7 天全班最常错的 5 个语法点</h2>
          ${k.points.length ? `<ol class="cls-points${k.week !== undefined ? ' pick' : ''}">${k.points.map(p => `<li><a href="#/graph/${encodeURIComponent(p.node)}" data-tap="class-point"><span class="t">${esc(p.title)}</span><span class="small muted">${p.learners.key === 'few' ? `不到 ${k.min} 人错过` : `${p.learners.n} 人错过`}</span><span class="go small">讲解 ›</span></a>${k.week !== undefined ? `<button class="link small" type="button" data-week-node="${esc(p.node)}">${k.week && k.week.kind === 'node' && k.week.id === p.node ? '本周练' : '设为本周练'}</button>` : ''}</li>`).join('')}</ol>
            <p class="tiny muted">做语法题、考试练习答错的，和 AI 批改写作时因为这个语法点改过的，都算。点进去是这个语法点的讲解和练习，上课可以直接用。</p>`
            : '<p class="small muted">近 7 天全班还没有做错的语法点（也可能还没人做语法题）。</p>'}</div>`;
    view.innerHTML = `<div class="stack cls-page"><div><a class="kicker link" href="#/teach">‹ 我的班级</a><h1 class="h1" data-zh>${esc(k.name)}</h1><span class="small muted">${k.ready ? zhEn(`${k.members} 人 · `, `${qty(k.members, '人', 'student')} · `) : ''}${k.roster !== undefined && phase1On() ? zhEn('全班汇总，和同意了的同学练没练', 'Class totals, and who practised among those who agreed') : zhEn('全班汇总，只有数字', 'Class totals only')} · <button class="link small" id="clsRename" type="button">改名</button></span></div>
      ${k.week !== undefined && phase1On() ? classWeekTeach(k) : ''}${k.roster !== undefined && phase1On() ? classRoster(k) : ''}${body}
      <div class="card flat stack-s"><h2 class="h2">邀请学生</h2>
        <div class="cls-code" aria-label="邀请码">${esc(k.code)}</div>
        <p class="small muted">学生在「我的 → 设置 → 班级」输入邀请码，或打开下面的链接加入。加入前会先告诉他们你能看到什么、看不到什么。</p>
        <div class="row"><button class="btn" id="clsCopy" type="button">复制链接</button><button class="btn ghost" id="clsQr" type="button">二维码</button></div>
        <canvas id="clsQrC" width="240" height="240" hidden aria-label="加入班级的二维码"></canvas></div>
      <p class="tiny muted">这里只有全班的数字，看不到任何学生的名字、作业和记录；退出班级的学生马上不再计入。</p></div>`;
    view.querySelectorAll('.cls-weeks i').forEach(i => { i.style.height = i.dataset.h + '%'; });  // CSP: no inline style attributes
    const wp = document.getElementById('clsWeekPick'), wo = document.getElementById('clsWeekOff');
    if (wp) wp.onclick = () => classWeekSheet(k);
    if (wo) wo.onclick = () => classWeekSet(k, null);
    view.querySelectorAll('[data-week-node]').forEach(b => { b.onclick = () => { b.disabled = true; classWeekSet(k, 'node', b.dataset.weekNode); }; });
    document.getElementById('clsRename').onclick = async () => {
      const name = (prompt(zhEn('新的班级名（2–30 个字）', 'New class name (2–30 characters)'), k.name) || '').trim();
      if (!name || name === k.name) return;
      try { await api('/api/next/class/rename', { id: k.id, name }); toast('已改名'); route(true); } catch (x) { toast(x.message); }
    };
    const link = classLink(k.code);
    document.getElementById('clsCopy').onclick = () => (navigator.clipboard ? navigator.clipboard.writeText(link) : Promise.reject()).then(() => toast('链接已复制，发给学生就行'), () => prompt(zhEn('复制这个链接发给学生', 'Copy this link and send it to your students'), link));
    document.getElementById('clsQr').onclick = e => {
      const cv = document.getElementById('clsQrC'); cv.hidden = !cv.hidden; e.target.textContent = cv.hidden ? '二维码' : '收起二维码';
      if (!cv.hidden) QR.draw(cv.getContext('2d'), link, 0, 0, 240);
    };
  }
