  /* ---------- 雅思备考 (#/ielts; 雅思备考 第一期 1h, the 内测版 only: ieltsOn) ----------
     One page for a learner preparing for IELTS: the target and the days left, where each skill is now, this week's
     practice, and today's piece as the page's one green button. Every number is exam_sprint.ielts_home's (B5): a skill
     the site has nothing to practise yet (listening) is not in the list, so every row here opens something. A band is
     always the AI's estimate and always a range (D2: 「语流估算，不是官方成绩」); reading shows its practice rate, never a
     band. Without IELTS as 我的考试 the page still opens the three practices, and offers to set it. */
  const IH_OPEN = { speaking: '#/speak/ielts', writing: '#/write/ielts', reading: '#/exam/ielts' };
  const IH_NAME = { speaking: '口语', writing: '写作', reading: '阅读' };
  const IH_UNIT = { speaking: '次', writing: '篇', reading: '组' };
  const ihRange = r => Array.isArray(r) && r.length === 2 && typeof r[0] === 'number' && typeof r[1] === 'number';
  // a range as the page writes one: never a single band (one band given twice reads as the half band under it)
  const ihBand = r => { const one = !(r[1] > r[0]), up = one && r[1] < 1.5, lo = up ? 1 : one ? r[1] - 0.5 : r[0], hi = up ? 1.5 : r[1]; return lo.toFixed(1) + '–' + hi.toFixed(1); };
  // the strip under a skill: bands 1 to 9 from left to right, the estimate as a block, the target as a line. Drawn with
  // SVG attributes (the page's CSP drops inline styles); the row above says the same in words, so it is hidden from readers.
  function ihStrip(range, target) {
    const at = b => Math.max(0, Math.min(100, (b - 1) / 8 * 100));
    const lo = ihRange(range) ? at(Math.min(range[0], range[1] - 0.5)) : 0, hi = ihRange(range) ? at(range[1]) : 0;
    return `<svg class="ih-strip" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">${ihRange(range) ? `<rect class="ih-est" x="${lo.toFixed(2)}" y="0" width="${Math.max(3, hi - lo).toFixed(2)}" height="8"/>` : ''}
      ${typeof target === 'number' ? `<line class="ih-goal" x1="${at(target).toFixed(2)}" y1="0" x2="${at(target).toFixed(2)}" y2="8"/>` : ''}</svg>`;
  }
  async function ieltsHome() {
    const head = '<div><a class="link small hit44" href="#/practice">← 练习</a></div>';
    const ways = '<div class="plist">' + ['speaking', 'writing', 'reading'].map(k => `<a class="nrow st st-untouched" href="${IH_OPEN[k]}" data-tap="ielts-home-skill"><i class="dot" aria-hidden="true"></i>
      <span class="t"><b>${IH_NAME[k]}</b></span><span></span><span class="go" aria-hidden="true">›</span></a>`).join('') + '</div>';
    if (!S.user) {
      view.innerHTML = `${head}<div class="stack ih"><div><h1 class="h1">雅思备考</h1><p class="muted small">口语、写作、阅读的练习都在这里。登录后可以定目标分，看每周练了多少。</p></div>${ways}
        <div><button class="btn primary block" type="button" id="ihLogin">登录</button></div>${IELTS_TM}</div>`;
      view.querySelector('#ihLogin').onclick = () => needLogin('登录后可以定目标分，看每周练了多少。');
      return;
    }
    const at = location.hash, d = await api('/api/next/ielts/home');
    if (location.hash !== at) return;  // moved on while the numbers were fetched
    const target = d.target && typeof d.target.overall === 'number' ? d.target : null, goals = (target && target.skills) || {};
    const sub = [target ? `目标 ${target.overall.toFixed(1)}` : '', typeof d.days === 'number' && d.days > 0 ? `离考试 ${d.days} 天` : d.days === 0 ? '今天考试' : ''].filter(Boolean).join(' · ');
    // where each skill is: an AI estimate as a range on its strip, or what is still missing; reading as its practice rate
    const skill = s => {
      const ai = s.kind === 'ai', has = ai && ihRange(s.range), goal = typeof goals[s.key] === 'number' ? goals[s.key] : target ? target.overall : null;
      const val = has ? `<span class="ih-val">${ihBand(s.range)}</span>` : ai ? `<span class="small muted">${esc(s.need || '还没练过')}</span>`
        : typeof s.rate === 'number' ? `<span class="small muted">练习正确率 ${Math.round(s.rate * 100)}%</span>` : '<span class="small muted">还没做过</span>';
      return `<a class="ih-skill" href="${IH_OPEN[s.key]}" data-tap="ielts-home-skill"><span class="ih-top"><b>${IH_NAME[s.key]}</b>${val}<span class="go" aria-hidden="true">›</span></span>${ai ? ihStrip(s.range, goal) : ''}</a>`;
    };
    const skills = (d.skills || []).filter(s => IH_OPEN[s.key]), est = skills.some(s => s.kind === 'ai' && ihRange(s.range));
    const now = `<section class="card ih-card" aria-labelledby="ihNowH"><div class="ih-h"><h2 class="h2" id="ihNowH">现在大约在哪</h2>${aiTag('这里的区间由 AI 估计，语流估算，不是官方成绩。')}</div>
      ${skills.map(skill).join('')}
      <p class="tiny muted">${target ? '竖线是你的目标。' : ''}${est || target ? '语流估算，不是官方成绩。' : '练过口语或写作以后，这里是 AI 估计的区间。语流估算，不是官方成绩。'}</p></section>`;
    // this week: each skill's count, the dot filled once it is done
    const w = d.week && d.week.items && d.week.items.length ? d.week : null;
    const week = w ? `<section class="card ih-card" aria-labelledby="ihWeekH"><div class="ih-h"><h2 class="h2" id="ihWeekH">这周</h2><span class="small muted">${w.done} / ${w.total}</span></div>
      <div class="ih-week">${w.items.filter(i => IH_NAME[i.key]).map(i => `<a class="nrow st ${i.done >= i.n ? 'st-solid' : 'st-untouched'}" href="${esc(i.open || IH_OPEN[i.key])}" data-tap="ielts-home-week"><i class="dot" aria-hidden="true"></i>
        <span class="t"><b>${IH_NAME[i.key]} ${i.n} ${IH_UNIT[i.key]}</b></span><span class="small muted">${i.done >= i.n ? '做完了' : `做了 ${i.done} ${IH_UNIT[i.key]}`}</span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div></section>` : '';
    const t = d.today && d.today.open ? d.today : null;
    const next = !d.exam ? `<section class="card flat ih-card"><b>把雅思设成我的考试</b><span class="small muted">设好以后可以填目标分和考试日期，这里会排出每周练几次、今天先练哪一项。</span></section>
        <div><button class="btn primary block" type="button" id="ihSet" data-tap="ielts-home-goal">设成我的考试</button></div>`
      : t ? `<div><a class="btn primary block" href="${esc(t.open)}" data-tap="ielts-home-today">今天：${esc(t.title)}${t.minutes ? ` · 约 ${t.minutes} 分钟` : ''}</a></div>`
      : w ? '<p class="small muted ih-done">这周排的都做完了。还想练，从上面任选一项。</p>' : '';
    view.innerHTML = `${head}<div class="stack ih"><div><h1 class="h1">雅思备考</h1>${sub ? `<p class="muted small">${sub}</p>` : ''}
      ${d.exam ? `<button class="link small hit44" type="button" id="ihEdit" data-tap="ielts-home-goal">${target ? '改目标分和日期' : '填目标分和日期'}</button>` : ''}</div>
      ${now}${week}${next}${IELTS_TM}</div>`;
    view.querySelectorAll('#ihSet, #ihEdit').forEach(b => b.onclick = () => examGoalSheet(() => { if (location.hash === at) ieltsHome(); }));
  }
