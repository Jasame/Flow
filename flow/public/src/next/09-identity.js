  /* ---------- 你现在是…… (路径 × 场景 第一期 1a, the 内测版 only: phase1On; the user, 2026-12-01; D2's notes) ----------
     Who the learner is, so the paths can fit: four kinds and 「不想说」, the grade only for the two kinds of university
     student, nothing finer (no school, class or city; nothing more for 中学生). Optional everywhere: a step of 开局
     (08-intro.js), the top of 学习目标和水平 (09-start.js), and once on 今日 for an account that has not said (a notice,
     10-welcome-today.js). Kept with the account (next_service.set_identity / save_profile: identity, grade and the day it was chosen). */
  const IDENTITY = [['tem', '英语专业大学生', '语音语法、专四、翻译写作、专八'], ['college', '其他专业大学生', '四六级、考研英语、学术英语'],
    ['work', '已工作', '工作里用得上的英语'], ['school', '中学生', '课内课外的英语练习']];
  const GRADES = [[1, '大一'], [2, '大二'], [3, '大三'], [4, '大四'], [5, '研究生']];
  const withGrade = id => id === 'tem' || id === 'college';
  // the choices: a radio group of four blocks (two columns, as 学英语为了什么), 不想说 under them, the grade when it applies
  function identityHTML(cur, grade) {
    return `<div class="id-pick"><div class="wg-goals id-opts" role="radiogroup" aria-label="你现在是">${IDENTITY.map(([v, l, d]) => `<button class="opt" type="button" role="radio" data-iv="${v}" aria-checked="${cur === v}">
        <span class="l">${l}</span><span class="d">${d}</span></button>`).join('')}</div>
      <button class="chip id-none" type="button" role="radio" data-iv="" aria-checked="${!cur}">不想说</button>
      <div class="id-grade" ${withGrade(cur) ? '' : 'hidden'}><h3 class="intro-h" id="idGradeH">现在几年级？</h3>
        <div class="chips" role="radiogroup" aria-labelledby="idGradeH">${GRADES.map(([g, l]) => `<button class="chip" type="button" role="radio" data-ig2="${g}" aria-checked="${grade === g}">${l}</button>`).join('')}</div></div>
      <p class="tiny muted id-age" hidden>你的年龄段是 18 岁及以上，确定是中学生吗？年龄段在「我的 → 账号和隐私」里改。</p></div>`;
  }
  // st: {identity, grade}; onChange after each choice
  function identityWire(root, st, onChange) {
    const sync = () => {
      root.querySelectorAll('[data-iv]').forEach(b => b.setAttribute('aria-checked', String((b.dataset.iv || null) === (st.identity || null))));
      root.querySelectorAll('[data-ig2]').forEach(b => b.setAttribute('aria-checked', String(Number(b.dataset.ig2) === st.grade)));
      const g = root.querySelector('.id-grade'); if (g) g.hidden = !withGrade(st.identity);
      const a = root.querySelector('.id-age'); if (a) a.hidden = !(st.identity === 'school' && S.user && S.user.age === '18+');  // D2: ask to check
    };
    root.querySelectorAll('[data-iv]').forEach(b => b.onclick = () => {
      st.identity = b.dataset.iv || null; if (!withGrade(st.identity)) st.grade = null;
      sync(); if (onChange) onChange();
    });
    root.querySelectorAll('[data-ig2]').forEach(b => b.onclick = () => { st.grade = Number(b.dataset.ig2); sync(); if (onChange) onChange(); });
    sync();
  }
  // what 学英语为了什么 starts with for this learner (only a start: every choice stays theirs). 中学生: nothing (D2: no
  // 中考、高考 push beyond what is there)
  function identityGoals(st) {
    const g = st.grade || 0;
    if (st.identity === 'work') return { goals: ['work'], exam: '' };
    if (st.identity === 'tem' && g >= 1 && g <= 4) return { goals: ['exam'], exam: g <= 2 ? 'tem4' : 'tem8' };
    if (st.identity === 'college' && g >= 1 && g <= 4) return { goals: ['exam'], exam: g <= 2 ? 'cet4' : 'cet6' };
    return null;
  }
  // 今日, once: an account that has not said (and was not asked) gets one notice; 选一下 opens the same choices in a sheet
  function identityAskHTML() {
    const p = S.home && S.home.profile;
    if (!phase1On() || !S.user || !p || p.identity || tipSeen('identity') !== false) return '';
    return `<div class="card sunk section notice stack-s" id="idAsk"><b>你现在是……？</b>
      <span class="small">选一下，给你排更合适的路线。选填，也可以不说。</span>
      <div class="row"><button class="btn small primary" id="idAskGo" type="button" data-tap="notice-identity">选一下</button><button class="btn small ghost" id="idAskNo" type="button">不用了</button></div></div>`;
  }
  function bindIdentityAsk(redraw) {
    const no = document.getElementById('idAskNo'), go = document.getElementById('idAskGo');
    if (no) no.onclick = () => { TIPS.mark('identity'); redraw(); };
    if (go) go.onclick = () => identitySheet(redraw);
  }
  function identitySheet(after) {
    const p = (S.home && S.home.profile) || {}, st = { identity: p.identity || null, grade: p.grade || null };
    openSheet(`<div class="stack wg"><h2 class="h2" id="sheetTitle">你现在是……</h2><p class="small muted">选填，只用来给你排路线。以后在「我的 → 学习目标和水平」里随时改。</p>
      ${identityHTML(st.identity, st.grade)}<button class="btn primary block" id="idSave" type="button" data-tap="identity-save">保存</button></div>`, card => {
      identityWire(card, st);
      card.querySelector('#idSave').onclick = async e => {
        const btn = e.currentTarget; btn.disabled = true;
        try {
          const r = await api('/api/next/identity', { identity: st.identity, grade: st.grade });
          if (S.home && S.home.profile) { S.home.profile.identity = r.identity; S.home.profile.grade = r.grade; }
          TIPS.mark('identity'); closeSheet(); toast('已保存'); if (after) after();
        } catch (x) { btn.disabled = false; toast(x.message); }
      };
    });
  }
