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
  function classTerms(min) {
    return `<div class="cls-terms"><div><b>老师能看到</b><ul>${CLASS_SEES.map((x, i) => `<li class="yes">${consentLine(x, CLASS_SEES_EN[i])}</li>`).join('')}</ul></div>
      <div><b>老师看不到</b><ul>${CLASS_NOT.map((x, i) => `<li class="no">${consentLine(x, CLASS_NOT_EN[i])}</li>`).join('')}</ul></div></div>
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
      meClassValue(k.member ? k.member.name : '');
      const at = document.getElementById('meTeach');
      if (at && k.teaching.length) at.innerHTML = `<section class="gsec" aria-label="我的班级"><h2 class="ghead">我的班级</h2><div class="glist">${k.teaching.map(t => grow(`#/class/${t.id}`, `<span data-zh>${esc(t.name)}</span>`, t.active ? '全班汇总' : '已停用', '', 'me-class-teach')).join('')}</div>
        <p class="tiny muted gfoot">你是这些班的老师：这里只有全班的数字，看不到任何学生的名字、作业和记录。</p></section>`;
    }).catch(() => { const v = document.getElementById('meClassV'); if (v) v.textContent = ''; });
  }
  async function classSheet(code) {
    if (!S.user) return needLogin('登录后才能加入班级');
    let k = S.myClass;
    try { k = await api('/api/next/class'); S.myClass = k; } catch (e) { if (!k) return toast(e.message); }
    if (k.member) return classMemberSheet(k);
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">加入班级</h2>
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
            ${r.teaching ? '<p class="small muted">你是这个班的老师，不用加入；在「我的班级」里看全班汇总。</p>' : `${needAge ? classAge(ageFields(S.user.age, S.user.guardian)) : ''}<button class="btn primary" id="clsJoin" type="button">加入这个班</button>`}`;
          found.hidden = false;
          if (needAge) bindAge(found, S.user.guardian);
          const j = found.querySelector('#clsJoin');
          if (j) j.onclick = async () => {
            const a = needAge ? readAge(found) : {}, p = needAge ? ageProblem(a, true, S.user.guardian) : '';
            if (p) { err.setAttribute('data-zh', ''); err.textContent = p; return; }
            err.removeAttribute('data-zh'); j.disabled = true;
            try { S.myClass = await api('/api/next/class/join', { code: c, ...a }); if (needAge) Object.assign(S.user, { age: a.age, guardian: S.user.guardian || a.guardian }); closeSheet(); toast(zhEn(`已加入「${r.name}」`, `Joined “${r.name}”`)); meClassValue(r.name); if (location.hash.startsWith('#/invite')) location.replace('#/me'); }
            catch (x) { err.textContent = x.message; j.disabled = false; }
          };
        } catch (x) { fieldError(form, err, { message: x.message, field: 'code' }); }
      };
      form.onsubmit = e => { e.preventDefault(); look(); };
      if (code) look();
    });
  }
  function classMemberSheet(k) {
    const m = k.member;
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">我的班级</h2>
      <div class="card sunk cls-found"><b data-zh>${esc(m.name)}</b><span class="small muted">${zhEn(`老师 ${esc(m.teacher || '还没有指定')} · ${esc(m.joined)} 加入`,  // i18n: keep
        `${m.teacher ? `Teacher <span translate="no">${esc(m.teacher)}</span>` : 'No teacher yet'} · joined ${m.joined ? dayMonth(m.joined, true) : ''}`)}</span></div>
      ${m.active ? '' : '<p class="small">这个班级已经停用：老师不再看到汇总。你可以退出。</p>'}${classTerms(k.min)}
      <div id="clsLeave" class="stack-s"><button class="btn" id="clsOut" type="button">退出班级</button></div>
      <p class="err" id="clsErr" role="alert"></p><button class="btn ghost" data-close type="button">完成</button></div>`, card => {
      const box = card.querySelector('#clsLeave'), err = card.querySelector('#clsErr');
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
    if (!S.user) return openLogin('登录后就能加入班级（还没有账号可以先注册）');
    classSheet(code);
  }

  /* ---------- 老师模式 (teacher_service.py): a 老师账号 signs up with a one-use link; its home lists and makes its classes ---------- */
  const TEACH_SEES = ['全班最近 7 天几人在学，和近 4 周每周的人数', '全班最常错的 5 个语法点（点进去是讲解和练习）'];
  const TEACH_NOT = ['任何学生的名字、作业、答题和学习记录', '某一个学生学了多少、错了什么'];
  function teachTerms(min) {
    return `<div class="cls-terms"><div><b>你能看到</b><ul>${TEACH_SEES.map(x => `<li class="yes">${x}</li>`).join('')}</ul></div>
      <div><b>你看不到</b><ul>${TEACH_NOT.map(x => `<li class="no">${x}</li>`).join('')}</ul></div></div>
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
    document.getElementById('tLogin').onclick = () => openLogin('');
    open();
  }
  // #/teach (and #/ for a teacher account): its classes, and a new one.
  async function teachHome() {
    if (!S.user) {
      view.innerHTML = `<div class="stack cls-page">${teachIntro('我的班级')}<div class="card flat stack-s"><p>登录老师账号后，这里是你的班级。</p><button class="btn primary" id="lg" type="button">登录</button></div>${teachWhat()}</div>`;
      document.getElementById('lg').onclick = () => openLogin(); return;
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
  /* ---------- the teacher's page: #/class/<id> ---------- */
  async function classView(id) {
    if (!S.user) { view.innerHTML = '<div class="empty"><p>登录老师的语流账号后，才能看班级汇总。</p><button class="btn primary" id="lg">登录</button></div>'; document.getElementById('lg').onclick = () => openLogin(); return; }
    const k = await api(`/api/next/class/teach?id=${encodeURIComponent(id)}`);
    const weeks = k.weeks || [], top = Math.max(1, k.members || 1);
    const body = !k.active ? '<div class="card flat"><p>这个班级已经停用：不能再加入，这里也不再显示汇总。需要重新启用，请联系语流。</p></div>'
      : !k.ready ? `<div class="card flat stack-s"><b>班里还不到 ${k.min} 人</b><p class="small muted">满 ${k.min} 人后，这里显示全班的汇总：最近 7 天几人在学、全班最常错的 5 个语法点。为了保护每个学生，人少的时候不出任何数字。</p></div>`
      : `<div class="card flat stack-s cls-now"><div class="cls-big"><b>${classShort(k.active_7d)}</b>${k.active_7d.key === 'n' ? `<span>${zhEn('人', 'students')}</span>` : ''}</div><span class="small muted">近 7 天在学</span>
          <div class="cls-weeks" role="img" aria-label="${zhEn(`近 4 周每周在学：${weeks.map(w => classShort(w.studied)).join('、')}`, `Studied in each of the last 4 weeks: ${weeks.map(w => classShort(w.studied)).join(', ')}`)}">${weeks.map((w, i) => `<div class="w${i === weeks.length - 1 ? ' now' : ''}"><div class="col"><i data-h="${classBar(w.studied, top)}"></i></div><b>${classShort(w.studied)}</b><span>${esc(w.label)}</span></div>`).join('')}</div>
          <p class="tiny muted">${zhEn(`不写总人数和没学的人数：不到 ${k.min} 人写「不到 ${k.min}」，没学的不到 ${k.min} 人写「大部分」。`, `No totals and never how many did not: under ${k.min} shows as “under ${k.min}”, and “most” when fewer than ${k.min} did not.`)}</p>
          <p class="tiny muted">${esc(k.rule)}</p></div>
        <div class="card flat stack-s"><h2 class="h2">近 7 天全班最常错的 5 个语法点</h2>
          ${k.points.length ? `<ol class="cls-points">${k.points.map(p => `<li><a href="#/graph/${encodeURIComponent(p.node)}" data-tap="class-point"><span class="t">${esc(p.title)}</span><span class="small muted">${p.learners.key === 'few' ? `不到 ${k.min} 人错过` : `${p.learners.n} 人错过`}</span><span class="go small">讲解 ›</span></a></li>`).join('')}</ol>
            <p class="tiny muted">做语法题、考试练习答错的，和 AI 批改写作时因为这个语法点改过的，都算。点进去是这个语法点的讲解和练习，上课可以直接用。</p>`
            : '<p class="small muted">近 7 天全班还没有做错的语法点（也可能还没人做语法题）。</p>'}</div>`;
    view.innerHTML = `<div class="stack cls-page"><div><a class="kicker link" href="#/teach">‹ 我的班级</a><h1 class="h1" data-zh>${esc(k.name)}</h1><span class="small muted">${k.ready ? zhEn(`${k.members} 人 · `, `${qty(k.members, '人', 'student')} · `) : ''}${zhEn('全班汇总，只有数字', 'Class totals only')} · <button class="link small" id="clsRename" type="button">改名</button></span></div>
      ${body}
      <div class="card flat stack-s"><h2 class="h2">邀请学生</h2>
        <div class="cls-code" aria-label="邀请码">${esc(k.code)}</div>
        <p class="small muted">学生在「我的 → 设置 → 班级」输入邀请码，或打开下面的链接加入。加入前会先告诉他们你能看到什么、看不到什么。</p>
        <div class="row"><button class="btn" id="clsCopy" type="button">复制链接</button><button class="btn ghost" id="clsQr" type="button">二维码</button></div>
        <canvas id="clsQrC" width="240" height="240" hidden aria-label="加入班级的二维码"></canvas></div>
      <p class="tiny muted">这里只有全班的数字，看不到任何学生的名字、作业和记录；退出班级的学生马上不再计入。</p></div>`;
    view.querySelectorAll('.cls-weeks i').forEach(i => { i.style.height = i.dataset.h + '%'; });  // CSP: no inline style attributes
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
