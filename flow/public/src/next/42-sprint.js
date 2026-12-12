  /* ---------- 考试冲刺 (r27): my exam and its date, the countdown word plan, the score trend, question-type practice ---------- */
  // The data comes from exam_sprint.py. With an exam set, 考试练习 opens on it (sprintHub): the countdown and whether the
  // word plan keeps up, the trend of the full sets, the question types, the full set; the other exams fold away below.
  const mdDay = iso => dayMonth(String(iso).slice(0, 10));
  const num = n => Number(n || 0).toLocaleString();
  // 全英文界面: "1 word" / "2 words" inside this file's English sentences
  const enCount = (n, word) => `${num(n)} ${Number(n) === 1 ? word : word + 's'}`;
  const PART_TITLE = { vocab: '词汇', grammar: '语法', reading: '阅读' };
  function examShort(id) { return { zk: '中考', gk: '高考', cet4: '四级', cet6: '六级', ky: '考研', tem4: '专四', tem8: '专八', ielts: '雅思' }[id] || id; }
  function examLabel(p) {
    if (!p || !p.exam) return '未设置';
    return `${examShort(p.exam)} · ${p.exam_date ? mdDay(p.exam_date) : '没填日期'}`;
  }
  // 今日: one line under the plan's title, never a card (the top of 今日 belongs to 看得见的进步).
  function sprintLine(h) {
    const s = h && h.sprint;
    if (!s || s.status === 'past') return '';
    const when = s.days == null ? '填上考试日期 ›' : s.days === 0 ? '今天考试，加油' : `还有 ${s.days} 天`;
    // (no plan yet: the plan's first step already says 选一本词书, so this line does not say it again)
    const pace = s.days ? { on_time: '背词跟得上', behind: '背词跟不上', other_book: '还没背这本考试词书', done: '词书背完了' }[s.status] : '';
    return `<a class="sprint-line small${s.status === 'behind' ? ' behind' : ''}" href="#/exam/${esc(s.exam)}" data-tap="home-sprint"><b>${esc(s.short)}</b><span>${when}</span>${pace ? `<span class="pace">${pace}</span>` : ''}</a>`;
  }

  // ---- the countdown word plan, said plainly ----
  function paceHTML(cd) {
    if (!cd) return '';
    const book = zhEn(`《${esc(cd.book_title)}》`, `“${esc(enText(cd.book_title))}”`), btn = (n, label) => `<button class="btn primary small" type="button" data-daily="${n}" data-tap="exam-pace">${label}</button>`;
    const slow = cd.daily && cd.plan_days >= 7 && cd.week_avg < cd.daily * 0.7 ? zhEn(`<p class="small">最近 7 天平均每天只学了 ${cd.week_avg} 个新词，比计划的 ${cd.daily} 个少：计划的数要每天学完才算数。</p>`,
      `<p class="small">In the last 7 days you learned ${enCount(cd.week_avg, 'new word')} a day on average, below the ${cd.daily} in your plan. The plan only works if you finish it every day.</p>`) : '';
    let head = '', body = '', act = '';
    if (cd.status === 'past') { head = '考试日期已经过了'; body = zhEn(`<p class="small">${mdDay(cd.date)} 已经过了。下一个考试是什么？改一下考试和日期，倒计时就会重新算。</p>`,
      `<p class="small">${mdDay(cd.date)} has passed. What is your next exam? Change the exam and date to start a new countdown.</p>`); act = '<button class="btn small" type="button" data-goal-edit>改考试或日期</button>'; }
    else if (cd.status === 'today') { head = '今天就考试了，加油'; body = '<p class="small">今天不背新词了。看看错题本里最近的错题，放松一点，按平时的节奏去考。</p>'; act = '<a class="btn small" href="#/cards/mistake">看错题本</a>'; }
    else if (cd.status === 'done') { head = '背词节奏：词书背完了 ✓'; body = zhEn(`<p class="small">${book}的 ${num(cd.size)} 个词都学过了。考前每天把到期的复习做完，记得更牢。</p>`,
      `<p class="small">You have studied all ${num(cd.size)} words in ${book}. Until the exam, finish your due reviews every day so they stick.</p>`); }
    else if (cd.status === 'no_date') {
      head = '还没填考试日期';
      const when = cd.daily && cd.finish;
      body = zhEn(`<p class="small">${book}还有 ${num(cd.left)} 个词没学${when ? `；按每天 ${cd.daily} 个，${mdDay(cd.finish)} 能学完` : ''}。填上考试日期，就能算出每天该背多少、跟不跟得上。</p>`,
        `<p class="small">${book} has ${enCount(cd.left, 'word')} left${when ? `. At ${cd.daily} a day you finish on ${mdDay(cd.finish)}` : ''}. Add your exam date to see how many a day you need and whether you are on track.</p>`);
      act = '<button class="btn primary small" type="button" data-goal-edit>填考试日期</button>';
    } else if (cd.status === 'no_plan' || cd.status === 'other_book') {
      const other = cd.status === 'other_book';
      head = cd.status === 'no_plan' ? '还没有背词计划' : zhEn(`还没在背${book}`, `Not learning ${book} yet`);
      body = zhEn(`<p class="small">${other ? `你现在背的是《${esc(cd.plan_book_title)}》。` : ''}倒计时按${book}算：还有 ${num(cd.left)} 个词没学，要在 ${mdDay(cd.last_new)} 前（考前留 ${cd.review_days} 天复习）学完，每天要 ${cd.need} 个。</p>
        ${cd.too_many ? `<p class="small">每天 ${cd.need} 个太多了，记不住。建议每天 ${cd.suggest} 个，先背最常用的前 ${num(cd.suggest_reach)} 个（词书越靠前的词越常用）。</p>` : ''}`,
        `<p class="small">${other ? `You are now learning “${esc(enText(cd.plan_book_title))}”. ` : ''}The countdown uses ${book}: ${enCount(cd.left, 'word')} left. To finish by ${mdDay(cd.last_new)} and keep ${enCount(cd.review_days, 'day')} for review, you need ${num(cd.need)} a day.</p>
        ${cd.too_many ? `<p class="small">${num(cd.need)} a day is too many to remember. Try ${cd.suggest} a day and learn the ${num(cd.suggest_reach)} most common words first (word books list common words first).</p>` : ''}`);
      act = btn(cd.suggest, zhEn(`用${book}背，每天 ${cd.suggest} 个`, `Learn ${esc(enText(cd.book_title))}: ${cd.suggest} a day`));
    } else if (cd.status === 'on_time') {
      head = '背词节奏：跟得上 ✓';
      body = zhEn(`<p class="small">${book}还有 ${num(cd.left)} 个词没学。每天 ${cd.daily} 个，${mdDay(cd.last_new)} 前能学完，考前留 ${cd.review_days} 天只复习。</p>`,
        `<p class="small">${book} has ${enCount(cd.left, 'word')} left. At ${cd.daily} a day you finish by ${mdDay(cd.last_new)}, with ${enCount(cd.review_days, 'day')} left just for review.</p>`) + slow;
    } else {
      head = '背词节奏：跟不上';
      body = zhEn(`<p class="small">${book}还有 ${num(cd.left)} 个词没学。现在每天 ${cd.daily} 个，到 ${mdDay(cd.last_new)}（考前留 ${cd.review_days} 天复习）只能学 ${num(cd.reach)} 个。</p>
        ${cd.too_many ? `<p class="small">全部学完每天要 ${cd.need} 个，太多了：一个月后每天要复习好几百个，记不住。建议每天 ${cd.suggest} 个，先背最常用的前 ${num(cd.suggest_reach)} 个（词书越靠前的词越常用）。</p>`
          : `<p class="small">要按时学完，每天需要 ${cd.need} 个。</p>`}`,
        `<p class="small">${book} has ${enCount(cd.left, 'word')} left. At your ${cd.daily} a day, you will learn only ${num(cd.reach)} by ${mdDay(cd.last_new)} (keeping ${enCount(cd.review_days, 'day')} for review).</p>
        ${cd.too_many ? `<p class="small">Finishing them all needs ${num(cd.need)} a day. That is too many: in a month you would review hundreds a day and forget them. Try ${cd.suggest} a day and learn the ${num(cd.suggest_reach)} most common words first (word books list common words first).</p>`
          : `<p class="small">To finish on time you need ${num(cd.need)} a day.</p>`}`) + slow;
      act = cd.daily === cd.suggest ? '' : btn(cd.suggest, zhEn(`改成每天 ${cd.suggest} 个`, `Change to ${cd.suggest} a day`));  // already at the suggestion (40 of too many): nothing to change to
    }
    return `<section class="card flat sp-pace st-${cd.status}" aria-labelledby="spPaceH"><h2 class="h3" id="spPaceH">${head}</h2>${body}${act ? `<div class="row">${act}</div>` : ''}</section>`;
  }
  function bindPace(cd, redraw) {
    view.querySelectorAll('[data-goal-edit]').forEach(b => b.onclick = () => examGoalSheet(redraw));
    view.querySelectorAll('[data-daily]').forEach(b => b.onclick = async () => {
      const n = Number(b.dataset.daily); b.disabled = true;
      try {
        await api('/api/next/vocab/plan', { book: cd.book, daily_new: n, retention: cd.retention || 0.9 });
        await refreshHome(); toast(zhEn(`已改成《${cd.book_title}》每天 ${n} 个新词`, `Now ${enCount(n, 'new word')} a day from “${enText(cd.book_title)}”`)); redraw();
      } catch (e) { b.disabled = false; toast(e.message); }
    });
  }

  // ---- 成绩走势: the total as one line, then 词汇 / 语法 / 阅读 as three small lines side by side ----
  function trendHTML(tr) {
    if (!tr || !tr.length) return '<p class="small muted">还没做过完整的一套。做完第一套，这里会出现分数；做满两套就能看出走势。</p>';
    const parts = ['vocab', 'grammar', 'reading'].filter(k => tr.some(t => t.parts && t.parts[k] != null));
    const first = tr[0], last = tr[tr.length - 1];
    if (tr.length === 1) {
      const by = parts.map(k => `${zhEn(PART_TITLE[k])} ${first.parts[k]}%`).join(' · ');
      return `<p class="small">${zhEn(`第一套：总分 ${first.pct}%（${by}）。再做一套就能看出走势。`, `First set: ${first.pct}% in total (${by}). Do one more to see a trend.`)}</p>`;
    }
    const line = (vals, kind, label) => `<div class="trend-chart ${kind}" data-v="${vals.join(',')}" role="img" aria-label="${esc(label)}"></div>`;
    const ofPart = k => tr.map(t => t.parts[k]).filter(v => v != null);
    return `<div class="trend"><div class="trend-head"><span class="small">总分</span><b>${first.pct}% → ${last.pct}%</b></div>
      ${line(tr.map(t => t.pct), 'big', zhEn(`总分：第一套 ${first.pct}%，最近一套 ${last.pct}%，共 ${tr.length} 套`, `Total score: first set ${first.pct}%, latest ${last.pct}%, ${tr.length} sets`))}
      <div class="trend-parts">${parts.map(k => { const v = ofPart(k);
        return `<div class="tp"><span class="tiny muted">${PART_TITLE[k]}</span><b class="small">${v[0]} → ${v[v.length - 1]}</b>${line(v, 'small', zhEn(`${PART_TITLE[k]}：从 ${v[0]}% 到 ${v[v.length - 1]}%`, `${zhEn(PART_TITLE[k])}: from ${v[0]}% to ${v[v.length - 1]}%`))}</div>`; }).join('')}</div>
      <p class="tiny muted">${zhEn(`${tr.length} 套，从 ${mdDay(first.day)} 到 ${mdDay(last.day)}。分数只用来看自己的变化，不能换算成考试分数。`,
        `${tr.length} sets, ${mdDay(first.day)} to ${mdDay(last.day)}. Scores only show your own change; they are not exam scores.`)}</p></div>`;
  }
  // Drawn at the width the box really has (the page is laid out first), so dots stay round and lines stay thin.
  function drawTrends(root) {
    (root || view).querySelectorAll('.trend-chart').forEach(box => {
      const v = box.dataset.v.split(',').map(Number), big = box.classList.contains('big');
      const W = Math.max(60, Math.round(box.clientWidth)), H = big ? 112 : 40, L = big ? 34 : 4, R = 8, T = 8, B = big ? 10 : 6;
      const x = i => L + (v.length > 1 ? i * (W - L - R) / (v.length - 1) : (W - L - R) / 2), y = p => T + (1 - p / 100) * (H - T - B);
      const grid = big ? [0, 50, 100].map(p => `<line class="g" x1="${L}" x2="${W - R}" y1="${y(p)}" y2="${y(p)}"/><text x="${L - 6}" y="${y(p) + 4}" text-anchor="end">${p}%</text>`).join('') : '';
      const pts = v.map((p, i) => `${x(i).toFixed(1)},${y(p).toFixed(1)}`).join(' ');
      const dots = v.map((p, i) => `<circle class="${i === v.length - 1 ? 'last' : ''}" cx="${x(i).toFixed(1)}" cy="${y(p).toFixed(1)}" r="${big ? (i === v.length - 1 ? 5 : 3.5) : (i === v.length - 1 ? 3.5 : 2.2)}"/>`).join('');
      box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true" focusable="false">${grid}<polyline points="${pts}"/>${dots}</svg>`;
    });
  }
  let trendTimer = 0;
  addEventListener('resize', () => { clearTimeout(trendTimer); trendTimer = setTimeout(() => { if (view.querySelector('.trend-chart')) drawTrends(); }, 150); });

  // ---- 题型专练: the list on an exam ----
  function typesHTML(exam, types, note) {
    if (!types || !types.length) return '';
    return `<section class="section stack-s" aria-labelledby="spTypesH"><h2 class="h2" id="spTypesH">题型专练</h2><p class="tiny muted">${esc(note)}</p>
      <div class="mlist">${types.map(t => `<a class="mrow" href="#/exam/${esc(exam)}/${esc(t.id)}" data-tap="exam-type"><span class="t"><b>${esc(t.title)}</b>
        <span class="tiny muted">${t.items} 题，分 ${t.sets} 组${t.last ? ` · 上次 ${t.last.right}/${t.last.of}` : ' · 还没做'}</span></span><span class="go" aria-hidden="true">›</span></a>`).join('')}
        <a class="mrow" href="#/exam/${esc(exam)}/reading" data-tap="exam-reading"><span class="t"><b>阅读一篇</b><span class="tiny muted">这个考试难度的一篇原创短文，4 题；今日计划里的「考试小练」也会排到它</span></span><span class="go" aria-hidden="true">›</span></a></div></section>`;
  }

  // ---- the hub: 考试练习 when an exam is set ----
  function sprintHub(o, pickList) {
    const g = o.goal, cd = o.countdown, cur = o.exams.find(e => e.id === g.exam);
    const others = o.exams.filter(e => e.id !== g.exam);
    const when = !g.date ? '还没填考试日期' : cd && cd.days > 0 ? `${mdDay(g.date)} · 还有 ${cd.days} 天` : cd && cd.days === 0 ? `${mdDay(g.date)} · 就是今天` : `${mdDay(g.date)} · 已经过了`;
    view.innerHTML = `<div class="stack sprint"><div><span class="kicker">考试练习 · 我的考试</span><h1 class="h1">${esc(cur.title)}</h1>
        <p class="sp-when"><span class="small">${when}</span><button class="link small" type="button" data-goal-edit data-tap="exam-goal">改考试或日期</button></p></div>
      ${paceHTML(cd)}
      <section class="section stack-s" aria-labelledby="spTrendH"><h2 class="h2" id="spTrendH">成绩走势${cur.trend.length > 1 ? `<span class="tiny muted">（最近 ${cur.trend.length} 套）</span>` : ''}</h2>${trendHTML(cur.trend)}</section>
      ${typesHTML(cur.id, cur.types, o.types_note)}
      <section class="section stack-s" aria-labelledby="spFullH"><h2 class="h2" id="spFullH">完整一套</h2>
        <p class="small muted">${zhEn(`词汇 10 题（${esc(cur.book_title)}）· 语法 8 题 · 阅读 2 篇 4 题，计时做完再看解析。${cd && cd.sprint ? '考前这几周，今日的计划里每周排一套。' : ''}`,
          `10 vocabulary (${esc(enText(cur.book_title))}), 8 grammar, 2 texts with 4 questions. Timed; explanations after you hand in.${cd && cd.sprint ? " In these last weeks, Today's plan has one set a week." : ''}`)}</p>
        <button class="btn primary block" id="exStart">开始一套（约 ${cur.minutes} 分钟）</button><p class="tiny muted">${esc(o.note)}</p></section>
      ${others.length ? `<details class="section sp-others"><summary class="small">其他考试（${others.length} 个）</summary>${pickList(others)}</details>` : ''}</div>`;
    drawTrends();
    bindPace(cd, () => examView(g.exam));
    document.getElementById('exStart').onclick = () => examPaper(cur.id);
  }

  // ---- 我的考试: which exam and when (我的, 考试练习; 背词计划 sets it with its chips) ----
  async function examGoalSheet(onSaved) {
    const open = meSheetLater();  // 我的's row on a tablet: its column, if that is still wanted when the answer is here (81-me.js)
    const o = await api('/api/next/exam/goal');
    let exam = o.goal ? o.goal.exam : '';
    const today = o.today || chinaDay();  // China time, as the server checks the date
    open(`<div class="stack"><h2 class="h2" id="sheetTitle">我的考试</h2>
      <p class="muted small">设好考试和日期，「考试练习」会变成你的备考主页：倒计时、每天该背多少词、成绩走势和题型专练；考前最后四周，今日的计划会加上每周一套和这个考试的语法点。</p>
      <div class="chips" role="radiogroup" aria-label="在准备哪个考试">${[{ id: '', short: '不考试' }, ...o.exams].map(e => `<button class="chip" type="button" role="radio" data-exam="${e.id}" aria-checked="${e.id === exam}">${esc(e.short)}</button>`).join('')}</div>
      <div class="stack-s" id="egDate"><label class="small" for="egIn">考试日期（选填，不确定可以先空着）</label>
        <input type="date" id="egIn" min="${today}" value="${esc(o.goal && o.goal.date || '')}"></div>
      ${ieltsTargetHTML(o.goal && o.goal.target ? o.goal.target.overall : null, 'egBand')}
      <p class="err" id="egErr" role="alert"></p>
      <div class="row"><button class="btn primary" type="button" id="egSave">保存</button><button class="btn ghost" type="button" data-close>取消</button></div></div>`, card => {
      const bst = { exam, band: o.goal && o.goal.target ? o.goal.target.overall : null }, bandSync = ieltsTargetWire(card, 'egBand', bst);
      const date = card.querySelector('#egDate'), sync = () => { date.hidden = !exam; bst.exam = exam; bandSync(); };
      card.querySelectorAll('[data-exam]').forEach(b => b.onclick = () => { exam = b.dataset.exam; card.querySelectorAll('[data-exam]').forEach(x => x.setAttribute('aria-checked', String(x === b))); sync(); });
      sync();
      card.querySelector('#egSave').onclick = async e => {
        e.currentTarget.disabled = true;
        try {
          const tf = ieltsTargetField(bst);  // 雅思目标分 (内测版): sent with the exam as target
          const r = await api('/api/next/exam/goal', { exam, date: exam ? card.querySelector('#egIn').value : '', ...('exam_target' in tf ? { target: tf.exam_target } : {}) });
          closeSheet(); await refreshHome();
          toast(r.goal ? zhEn(`我的考试：${r.goal.short}${r.goal.date ? ' · ' + mdDay(r.goal.date) : ''}`, `My exam: ${enText(r.goal.short)}${r.goal.date ? ' · ' + mdDay(r.goal.date) : ''}`) : '已改成不考试');
          if (onSaved) onSaved();
        } catch (x) { e.currentTarget.disabled = false; card.querySelector('#egErr').textContent = x.message; }
      };
    });
  }

  // ---- 背词计划: the date under the exam chips, and how many words a day the date asks for ----
  // Today in China by this device's clock, whatever its time zone: where a page has no fresh date from the server.
  function chinaDay() { return new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10); }
  // today: the server's (China time), as the countdown counts: on a device in another time zone, or with its clock wrong,
  // the plan page said a day more or less than 考试练习
  function planExamRow(p, day) {
    const today = day || chinaDay();  // no day from the server: a server rolled back under a newer page
    return `<div class="stack-s plan-exam" id="pxRow" hidden><label class="small" for="pxDate">考试日期（选填）</label>
      <input type="date" id="pxDate" min="${today}" value="${esc(p && p.exam_date || '')}"><span class="tiny muted" id="pxHint" aria-live="polite"></span></div>`;
  }
  function planExamHint(exam, date, b, chosen, daily, done, today) {
    if (!exam) return '';
    if (!date) return '填上日期，就能算出每天要背多少个新词才来得及。';
    const days = Math.round((Date.parse(date) - Date.parse(today || chinaDay())) / 864e5);  // two calendar days, both read as UTC
    if (days <= 0) return days === 0 ? '今天就考试了。' : '这个日期已经过了。';
    const toGo = `${enCount(days, 'day')} to the exam`;
    if (chosen !== exam) return zhEn(`离考试还有 ${days} 天。倒计时按这个考试的词书算，你现在选的是另一本。`, `${toGo}. The countdown uses this exam's word book; you picked a different one.`);
    const left = Math.max(0, (b.size || 0) - (b.skippable || 0) - done), study = Math.max(1, days - Math.min(7, Math.floor(days / 3))), need = Math.ceil(left / study);
    if (!left) return zhEn(`离考试还有 ${days} 天，这本词书都学过了。`, `${toGo}. You have studied this whole word book.`);
    return zhEn(`离考试还有 ${days} 天，最后 ${days - study} 天留着复习，前 ${study} 天要学完剩下的 ${num(left)} 个词：每天需要 ${need} 个新词` +
      (daily >= need ? '，现在选的够了。' : need > 40 ? `。太多了，记不住：建议每天 40 个，先背最常用的前 ${num(40 * study)} 个。` : `；现在选的每天 ${daily} 个跟不上。`),
      `${toGo}. ${days === study ? 'Learn' : `Keep the last ${days - study === 1 ? 'day' : enCount(days - study, 'day')} for review and learn`} the ${enCount(left, 'word')} left in ${enCount(study, 'day')}: ${enCount(need, 'new word')} a day` +
      (daily >= need ? '. Your choice is enough.' : need > 40 ? `. That is too many to remember: try 40 a day, the ${num(40 * study)} most common words first.` : `. ${daily} a day is not enough.`));
  }

  // ---- one question type: a set of original items, handed in once, then every answer with its reason ----
  const LETTERS = 'ABCDEFGHIJKLMNO', ROMAN = ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii'], TFNG = ['TRUE', 'FALSE', 'NOT GIVEN'];
  const tapWords = line => line.split(/\s+/).filter(Boolean);
  async function examTypeView(exam, tid, setId) {
    const r = await api(`/api/next/exam/type?exam=${encodeURIComponent(exam)}&type=${encodeURIComponent(tid)}${setId ? '&set=' + encodeURIComponent(setId) : ''}`);
    const s = r.set, k = s.kind, n = s.items.length, ans = Array(n).fill(null);
    const label = (i, a) => a == null ? '' : k === 'bank' ? `${LETTERS[a]}. ${s.bank[a]}` : k === 'headings' ? `${ROMAN[a]}. ${s.bank[a]}` : k === 'match' ? zhEn(`${LETTERS[a]} 段`, `Paragraph ${LETTERS[a]}`)
      : k === 'tfng' ? TFNG[a] : k === 'proof' || k === 'gap' ? a : s.items[i].options[a];
    const gapText = t => esc(t).replace(/\{(\d+)\}/g, (_, d) => k === 'bank' ? `<button class="gap" type="button" data-gap="${d - 1}" aria-label="第 ${d} 空，点这里选">(${d}) <span class="gv">＿＿＿</span></button>`
      : `<span class="gap ro" data-gap="${d - 1}">(${d}) <span class="gv">＿＿＿</span></span>`);
    const opts = (i, list, fmt) => `<div class="xt-opts">${list.map((x, j) => `<button class="ans" type="button" data-i="${i}" data-o="${j}"><span class="k">${fmt ? fmt(j) : LETTERS[j]}</span><span>${esc(x)}</span></button>`).join('')}</div>`;
    let body = '';
    if (k === 'cloze') body = `<div class="exam-passage xt-text">${gapText(s.text)}</div><div class="stack-s">${s.items.map((it, i) => `<div class="q gq xt-q" data-q="${i}"><div class="prompt">第 ${i + 1} 空</div>${opts(i, it.options)}</div>`).join('')}</div>`;
    if (k === 'bank') body = `<div class="xt-bank card sunk"><b class="small">选项（每个只用一次）</b><ol class="xt-banklist${s.bank.every(x => x.length <= 16) ? ' words' : ''}">${s.bank.map((x, j) => `<li data-b="${j}"><span class="k">${LETTERS[j]}</span><span>${esc(x)}</span></li>`).join('')}</ol></div>
      <div class="exam-passage xt-text${s.bank.some(x => x.length > 30) ? ' long' : ''}">${gapText(s.text)}</div>`;
    if (k === 'headings') body = `<div class="xt-bank card sunk"><b class="small">标题（每个只用一次，有几个用不上）</b><ol class="xt-banklist">${s.bank.map((x, j) => `<li data-b="${j}"><span class="k">${ROMAN[j]}</span><span>${esc(x)}</span></li>`).join('')}</ol></div>
      ${s.paras.map((p, i) => `<div class="xt-para"><div class="row"><b>${LETTERS[i]}</b><button class="gap" type="button" data-gap="${i}" aria-label="${zhEn(`${LETTERS[i]} 段的标题，点这里选`, `Heading for paragraph ${LETTERS[i]}: tap to choose`)}"><span class="gv">选标题</span></button></div><p class="exam-passage">${esc(p)}</p></div>`).join('')}`;
    if (k === 'match') body = `${s.paras.map((p, i) => `<p class="exam-passage xt-para"><b>${LETTERS[i]}</b> ${esc(p)}</p>`).join('')}
      <div class="stack-s">${s.items.map((it, i) => `<div class="q gq xt-q" data-q="${i}"><div class="prompt">${i + 1}. ${esc(it.prompt)}</div><div class="xt-letters">${s.paras.map((_, j) => `<button class="ans" type="button" data-i="${i}" data-o="${j}" aria-label="${zhEn(`${LETTERS[j]} 段`, `Paragraph ${LETTERS[j]}`)}">${LETTERS[j]}</button>`).join('')}</div></div>`).join('')}</div>`;
    if (k === 'tfng') body = `<div class="exam-passage xt-text">${esc(s.text)}</div><div class="stack-s">${s.items.map((it, i) => `<div class="q gq xt-q" data-q="${i}"><div class="prompt">${i + 1}. ${esc(it.prompt)}</div><div class="xt-tf">${TFNG.map((x, j) => `<button class="ans" type="button" data-i="${i}" data-o="${j}">${x}</button>`).join('')}</div></div>`).join('')}</div>`;
    // 雅思 (1i): the passage over 选择题 and 摘要填空; 填空 typed from it (a gap is an input, at most s.limit words)
    const src = s.source ? `<div class="exam-passage xt-text" lang="en">${esc(s.source)}</div>` : '';
    if (k === 'bank' && src) body = src + body;
    const gapIn = t => esc(t).replace(/\{(\d+)\}/g, (_, d) => `<input class="xt-in" type="text" data-gi="${d - 1}" lang="en" autocapitalize="off" autocomplete="off" spellcheck="false" aria-label="第 ${d} 空">`);
    if (k === 'gap') body = `${src}<p class="tiny muted">${zhEn(`每空不超过 ${s.limit} 个词，从原文里找，数字也算一个词。`, `No more than ${s.limit} words for each blank, from the passage. A number counts as one word.`)}</p>
      ${s.table ? `<div class="xt-table-wrap"><table class="xt-table" lang="en"><thead><tr>${s.table.head.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${s.table.rows.map(r => `<tr>${r.map(c => `<td>${gapIn(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
        : `<div class="exam-passage xt-text${s.form === 'notes' ? ' xt-notes' : ''}" lang="en">${gapIn(s.text)}</div>`}`;
    if (k === 'choice') body = `${s.text ? `<div class="exam-passage xt-text" lang="en">${esc(s.text)}</div>` : ''}<div class="stack-s">${s.items.map((it, i) => `<div class="q gq xt-q" data-q="${i}"><div class="prompt">${i + 1}. ${esc(it.prompt)}</div>${opts(i, it.options)}</div>`).join('')}</div>`;
    // 阅读一篇 (考试小练, r28): a passage at the exam's level, then its questions
    if (k === 'reading') body = `<div class="exam-passage xt-text" lang="en">${esc(s.text)}</div><div class="stack-s">${s.items.map((it, i) => `<div class="q gq xt-q" data-q="${i}"><div class="prompt" lang="en">${i + 1}. ${esc(it.prompt)}</div>${opts(i, it.options)}</div>`).join('')}</div>`;
    if (k === 'proof') body = `<div class="stack-s">${s.lines.map((line, i) => `<div class="q gq xt-q xt-line" data-q="${i}"><div class="tiny muted">第 ${i + 1} 行</div><div class="xt-words">${tapWords(line).map((w, j) => `<button class="xw" type="button" data-i="${i}" data-w="${j}" aria-pressed="false">${esc(w)}</button>`).join('')}</div></div>`).join('')}</div>`;
    view.innerHTML = `<div class="stack xt"><div><span class="kicker">${esc(r.exam_title)} · ${k === 'reading' ? '考试小练' : '题型专练'}</span><h1 class="h1">${esc(r.title)}</h1>
        <p class="small">${esc(r.how)}</p><p class="tiny muted">${esc(r.note)}</p></div>
      ${k === 'reading' ? '' : aiMark('题目和解析由 AI 辅助编写')}
      <div class="row between"><span class="tiny muted">${[r.of > 1 ? `第 ${r.index} 组，共 ${r.of} 组` : '', s.title ? `<span lang="en">${esc(s.title)}</span>${k === 'reading' ? ' ' + aiTag() : ''}` : ''].filter(Boolean).join(' · ')}</span><span class="tiny muted" id="xtLeft">还有 ${n} 题</span></div>
      ${body}
      <button class="btn primary block" id="xtDone" type="button">交卷</button>
      <a class="link small" href="#/exam/${esc(exam)}">回到考试练习</a></div>`;
    const left = () => { const m = ans.filter(a => a == null).length; document.getElementById('xtLeft').textContent = m ? `还有 ${m} 题` : '都做完了'; };
    const fillGap = i => { const g = view.querySelector(`[data-gap="${i}"] .gv`); if (g) g.textContent = ans[i] == null ? (k === 'headings' ? '选标题' : '＿＿＿') : label(i, ans[i]); };
    view.querySelectorAll('.ans').forEach(b => b.onclick = () => {
      const i = +b.dataset.i; ans[i] = +b.dataset.o;
      view.querySelectorAll(`.ans[data-i="${i}"]`).forEach(x => x.classList.toggle('chosen', x === b));
      if (k === 'cloze') fillGap(i);
      left();
    });
    view.querySelectorAll('.xt-in').forEach(f => f.oninput = () => { const v = f.value.trim(); ans[+f.dataset.gi] = v ? v : null; left(); });
    view.querySelectorAll('.xw').forEach(b => b.onclick = () => {
      const i = +b.dataset.i, on = !b.classList.contains('chosen');
      view.querySelectorAll(`.xw[data-i="${i}"]`).forEach(x => { x.classList.toggle('chosen', on && x === b); x.setAttribute('aria-pressed', String(on && x === b)); });
      ans[i] = on ? b.textContent : null; left();
    });
    // 选词填空、七选五、段落标题: tap a gap, pick from the options in a sheet (one already used shows where)
    const used = () => { view.querySelectorAll('.xt-banklist li').forEach(li => li.classList.toggle('used', ans.includes(+li.dataset.b))); };
    view.querySelectorAll('button.gap').forEach(g => g.onclick = () => {
      const i = +g.dataset.gap, fmt = j => k === 'headings' ? ROMAN[j] : LETTERS[j];
      openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">${k === 'headings' ? zhEn(`${LETTERS[i]} 段的标题`, `Heading for paragraph ${LETTERS[i]}`) : `第 ${i + 1} 空`}</h2>
        <div class="stack-s xt-pick">${s.bank.map((x, j) => { const at = ans.indexOf(j);
          return `<button class="ans${ans[i] === j ? ' chosen' : ''}" type="button" data-pick="${j}"><span class="k">${fmt(j)}</span><span>${esc(x)}${at >= 0 && at !== i ? `<span class="tiny muted">${zhEn(`（已用在${k === 'headings' ? ` ${LETTERS[at]} 段` : `第 ${at + 1} 空`}）`, ` (used in ${k === 'headings' ? `paragraph ${LETTERS[at]}` : `blank ${at + 1}`})`)}</span>` : ''}</span></button>`; }).join('')}</div>
        <div class="row">${ans[i] != null ? '<button class="btn ghost" type="button" id="xtClear">清空这一空</button>' : ''}<button class="btn ghost" type="button" data-close>取消</button></div></div>`, card => {
        card.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => {
          const j = +b.dataset.pick, was = ans.indexOf(j);
          if (was >= 0 && was !== i) { ans[was] = null; fillGap(was); }  // one option, one gap: it moves here
          ans[i] = j; fillGap(i); used(); left(); closeSheet();
          const nextGap = view.querySelector(`button.gap[data-gap="${i + 1}"]`); if (nextGap && ans[i + 1] == null) nextGap.focus({ preventScroll: true });
        });
        const cl = card.querySelector('#xtClear'); if (cl) cl.onclick = () => { ans[i] = null; fillGap(i); used(); left(); closeSheet(); };
      });
    });
    let warned = false;
    document.getElementById('xtDone').onclick = async e => {
      const btn = e.currentTarget, m = ans.filter(a => a == null).length;
      if (m && !warned) { warned = true; btn.textContent = `还有 ${m} 题没做，再点一次交卷`; return; }
      btn.disabled = true;
      let out;
      try { out = await api('/api/next/exam/type', { exam, type: tid, set: s.id, answers: ans }); }
      catch (x) { btn.disabled = false; toast(x.message); return; }
      window.scrollTo(0, 0); typeResult(r, ans, out, label);
    };
  }
  function typeResult(r, ans, out, label) {
    const s = r.set, k = s.kind;
    const what = i => k === 'cloze' || k === 'bank' || k === 'gap' ? `第 ${i + 1} 空` : k === 'headings' ? zhEn(`${LETTERS[i]} 段`, `Paragraph ${LETTERS[i]}`) : k === 'proof' ? `第 ${i + 1} 行` : `${i + 1}. ${s.items[i].prompt}`;
    const right = (it, i) => k === 'proof' ? `${it.wrong} → ${it.fix || zhEn('删去', 'delete it')}` : label(i, it.answer);
    const text = k === 'gap' || (k === 'bank' && s.source) ? s.source : k === 'match' || k === 'headings' ? s.paras.map((p, i) => `${LETTERS[i]}  ${p}`).join('\n\n') : k === 'proof' ? s.lines.join('\n')
      : s.text ? s.text.replace(/\{(\d+)\}/g, (_, d) => `(${d}) ${label(d - 1, out.items[d - 1].answer)}`) : '';  // 单选题 have no passage
    view.innerHTML = `<div class="stack xt"><div><span class="kicker">${esc(r.exam_title)} · ${esc(r.title)}</span><h1 class="h1">${out.of} 题做对 ${out.right} 题</h1>
        <p class="small muted">${zhEn(`${out.saved ? `结果已记下，题型列表会显示上次的成绩。${out.right < out.of ? '做错的题放进了错题本，会按遗忘曲线再出现。' : ''}` : '登录后会记下每次的成绩，做错的题进错题本。'}每题都写了答案在原文里的依据。`,
          `${out.saved ? `Saved. The question type list shows your last score.${out.right < out.of ? ' Wrong answers are in your mistake log and come back for review.' : ''}` : 'Sign in to keep your scores and your mistakes.'} ${k === 'reading' ? 'Each answer shows the part of the text it comes from.' : 'Each answer has a note in Chinese on why.'}`)}</p></div>
      <div class="stack-s">${out.items.map((it, i) => `<div class="pit"><div class="small">${esc(what(i))}</div>
        <div class="${it.correct ? 'ok' : 'no'} small">${it.correct ? zhEn('✓ 答对', '✓ Correct') : zhEn('✗ 答错了，答案是', '✗ Wrong. Answer')}${zhEn('：', ': ')}${esc(right(it, i))}${!it.correct && ans[i] != null ? `<span class="tiny muted">${zhEn(`（你选的：${esc(k === 'proof' ? ans[i] : label(i, ans[i]))}）`, ` (you chose: ${esc(k === 'proof' ? ans[i] : label(i, ans[i]))})`)}</span>` : ''}</div>
        <div class="tiny muted"${ZH_CHAR.test(it.why) ? ' data-zh' : ''}>${esc(it.why)}</div></div>`).join('')}</div>
      ${text ? `<details class="section"><summary class="small">看原文${(k === 'cloze' || k === 'bank') && !s.source ? '（空里填的是答案）' : ''}</summary><div class="exam-passage xt-text">${esc(text)}</div></details>` : ''}
      <div class="row"><button class="btn primary" id="xtNext" type="button">${k === 'reading' ? '再读一篇' : '再做一组'}</button><a class="btn ghost" href="#/exam/${esc(r.exam)}">回到考试练习</a></div></div>`;
    announce(`${out.of} 题做对 ${out.right} 题`);
    document.getElementById('xtNext').onclick = () => { window.scrollTo(0, 0); examTypeView(r.exam, r.type, out.next); };
  }
