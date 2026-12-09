  /* ---------- 今天这一件 (the 内测版; blueprint/b1-today-one.md, B9's frames in today-one/) ----------
     今日 as one thing: a big button, the day's four steps under it (复习到期的词, 读一篇, 听「今天这篇」, 开口说两句; the data
     is home.path.line, skills_service._line), then the 在桌前 | 随身听 switch, this week in a line, and the way to 练习,
     where what used to sit on 今日 beside the plan (还有时间的话, 也可以读 …) has gone. The first week: only the button, its
     line and the four steps. The steps are the plan's own, nothing here is a new record. 随身听 changes how they are done:
     the button opens the player, a step that needs the desk says so. */
  const ONE_STEP_NAME = { review: '复习', read: '读一篇', listen: '听「今天这篇」', speak: '说两句' };
  // by ear: what each step is called and what it says (the player makes the lesson of the words due and today's text)
  const ONE_EAR = { review: ['听着复习', '个到期的词，听了再想意思'], read: ['听今天这篇', '第一遍，只听'], listen: ['再听一遍', '一句英文，一句中文'], speak: ['开口说两句', '回到桌前再做'] };
  function oneOn(h) { return !!(phase1On() && S.user && h.path && h.path.line && h.path.line.steps && h.path.line.steps.length); }
  function oneRow(s, k, ear, first) {
    const desk = ear && s.key === 'speak', heard = s.state === 'heard', done = s.state === 'done' || heard;
    const t = ear ? ONE_EAR[s.key][0] : s.title, sub = heard && !ear ? '读的时候听过了' : ear ? (s.key === 'review' ? `${(s.sub || '').split(' ')[0]} ${ONE_EAR.review[1]}` : ONE_EAR[s.key][1]) : s.sub;
    const right = done ? '做完了' : desk ? '桌前' : heard ? '听过' : s.minutes ? `约 ${s.minutes} 分钟` : '';
    return `<li><a class="one-step${done ? ' done' : ''}${first ? ' next' : ''}${desk ? ' desk' : ''}" href="${esc(ear && !desk && s.key !== 'speak' ? '#/walk' : s.href)}" data-tap="one-step-${s.key}">`
      + `<span class="n" aria-hidden="true">${done ? '✓' : k + 1}</span><span class="t"><b>${esc(t)}</b>${sub ? `<span class="s">${esc(sub)}</span>` : ''}</span>`
      + `<span class="m">${esc(right)}</span><span class="chev" aria-hidden="true">›</span></a></li>`;
  }
  function renderOne(h) {
    const p = h.path, L = p.line, first = L.stage === 'first-week', ear = !first && todayScene(p) === 'listen';
    const open = L.steps.filter(s => s.state !== 'done'), next = L.steps.find(s => s.state !== 'done') || null, doneN = L.steps.length - open.length;
    const total = L.steps.reduce((n, s) => n + (s.minutes || 0), 0), left = L.minutes_left, name = S.user.username || '';
    let top;
    if (L.done) {
      const spent = L.steps.reduce((n, s) => n + (s.minutes || 0), 0);
      top = `<div class="one-done" role="status"><b>✓ ${zhEn('今天完成', 'Done for today')}</b><span>${zhEn(`今天做了 ${L.steps.length} 步，约 ${spent} 分钟`, `${L.steps.length} steps, about ${spent} min`)}</span></div>`;
    } else if (ear) {
      const m = sceneMinutes(p);
      top = `<a class="one-go" href="#/walk" data-walk-min="${m}" data-tap="one-go-listen">开始听</a><p class="one-line">${zhEn(`约 ${m} 分钟 · 不用看屏幕`, `About ${m} min · no need to look`)}</p>`;
    } else {
      const label = doneN ? `继续：${ONE_STEP_NAME[next.key]}` : '开始今天';
      top = `<a class="one-go" href="${esc(next.href)}" data-tap="one-go">${label}</a><p class="one-line">${doneN ? `还要约 ${left} 分钟 · 做完 ${doneN} 步` : `约 ${total} 分钟 · 四步`}</p>`;
    }
    const stepsHTML = L.steps.map((s, k) => oneRow(s, k, ear, next && s.key === next.key)).join('');
    const hb = h.stats && h.stats.habit, recite = p.steps.find(s => s.key === 'recite');
    const week = hb ? `<button class="one-week" type="button" id="weekCard" data-tap="home-week"><span>${esc(numGlue(`这周学了 ${hb.done} 天，目标 ${hb.goal} 天`))}</span>`
      + `<span class="one-dots" aria-hidden="true">${Array.from({ length: hb.goal }, (_, i) => `<i class="${i < hb.done ? 'on' : ''}"></i>`).join('')}</span><span class="chev" aria-hidden="true">›</span></button>` : '';
    const dated = recite ? `<a class="one-dated" href="${esc(recite.href)}" data-tap="one-dated"><span>${esc(recite.title)}${recite.sub ? ' · ' + esc(recite.sub) : ''}</span><span class="chev" aria-hidden="true">›</span></a>` : '';
    const rest = first ? '' : `${sceneHTML(p)}${dated}<div id="recallSlot"></div>${announceHTML(h) || updateCardHTML(h)}<div id="notice"></div>${trialSurveyHTML(h)}${week}`
      + `<a class="one-more" href="#/practice" data-tap="one-more">${zhEn('更多练习', 'More practice')}<span class="chev" aria-hidden="true">›</span></a>`;
    view.innerHTML = `<div class="greet-row"><span class="kicker greet">${greeting()}${name ? `，<span class="nm">${esc(name)}</span>` : ''}</span></div>`
      + `${top}<section class="one-card" aria-label="${zhEn('今天这一件', 'Today')}"><ol class="one-steps">${stepsHTML}</ol></section>${rest}`;
    document.body.classList.remove('wide-today');
    if (!first) { fillNotice(h); recallFill(); bindAnnounce(h); bindUpdateCard(h); bindTrialSurvey(); bindScene(); }
    const go = view.querySelector('.one-go'); if (go) go.addEventListener('click', () => save('flow-line', { day: sceneDay(), from: next ? next.key : '' }));
    const wk = document.getElementById('weekCard'); if (wk) wk.onclick = weekSheet;
    EGG.bindGreeting(view.querySelector('.greet-row .greet'));
    const readStep = L.steps.find(s => s.key === 'read'); if (readStep && readStep.state !== 'done') setTimeout(() => preloadMaterial(decodeURIComponent(readStep.href.split('/')[2] || '')), 600);
  }
