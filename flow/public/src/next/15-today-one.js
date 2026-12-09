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
    // by ear the words are new ones when nothing is due (the player has both, listen_words.py): said as they are
    const fresh = s.key === 'review' && /新词/.test(s.sub || '');
    const t = ear ? (fresh ? '听着认新词' : ONE_EAR[s.key][0]) : s.title, sub = heard && !ear ? '读的时候听过了' : ear ? (s.key === 'review' ? `${(s.sub || '').split(' ')[0]} ${fresh ? '个新词，听了再想意思' : ONE_EAR.review[1]}` : ONE_EAR[s.key][1]) : s.sub;
    const right = done ? '做完了' : desk ? '桌前' : heard ? '听过' : s.minutes ? `约 ${s.minutes} 分钟` : '';
    return `<li><a class="one-step${done ? ' done' : ''}${first ? ' next' : ''}${desk ? ' desk' : ''}" href="${esc(ear && !desk && s.key !== 'speak' ? '#/walk' : s.href)}" data-tap="one-step-${s.key}">`
      + `<span class="n" aria-hidden="true">${done ? '✓' : k + 1}</span><span class="t"><b>${esc(t)}</b>${sub ? `<span class="s">${esc(sub)}</span>` : ''}</span>`
      + `<span class="m">${esc(right)}</span><span class="chev" aria-hidden="true">›</span></a></li>`;
  }
  function renderOne(h) {
    const p = h.path, L = p.line, first = L.stage === 'first-week', ear = !first && todayScene(p) === 'listen';
    const open = L.steps.filter(s => s.state !== 'done'), next = L.steps.find(s => s.state !== 'done') || null, doneN = L.steps.length - open.length;
    const total = L.steps.reduce((n, s) => n + (s.minutes || 0), 0), left = L.minutes_left, name = S.user.username || '';
    let top = '', foot = '';  // foot: the button, its line and the route line, at the bottom of a phone above the tabs (the user, 12-09)
    if (L.done) {
      const spent = L.steps.reduce((n, s) => n + (s.minutes || 0), 0);
      top = `<div class="one-done" role="status"><b>✓ ${zhEn('今天完成', 'Done for today')}</b><span>${zhEn(`今天做了 ${L.steps.length} 步，约 ${spent} 分钟`, `${L.steps.length} steps, about ${spent} min`)}</span></div>`;
    } else if (ear) {
      const m = sceneMinutes(p);
      foot = `<a class="one-go" href="#/walk" data-walk-min="${m}" data-tap="one-go-listen">开始听</a><p class="one-line">${zhEn(`约 ${m} 分钟 · 不用看屏幕`, `About ${m} min · no need to look`)}</p>`;
    } else {
      const label = doneN ? `继续：${ONE_STEP_NAME[next.key]}` : '开始今天';
      foot = `<a class="one-go" href="${esc(next.href)}" data-tap="one-go">${label}</a><p class="one-line">${doneN ? `还要约 ${left} 分钟 · 做完 ${doneN} 步` : `约 ${total} 分钟 · 四步`}</p>`;
    }
    // 路径 (第一期 2d): where the learner is on their route, at the foot of the steps' card, said so a learner can read it
    // (A0 12-09: 「分项突破 · 这一段 0 / 3」 told nothing); opens 能力
    const r = phase1On() && h.route;
    const routeRow = r ? `<a class="one-route route-line" href="#/radar" data-tap="home-route"><span>${zhEn(`本阶段：${esc(r.title)} · 小目标 ${r.done} / ${r.total}`, `This stage: ${esc(r.title)} · ${r.done} of ${r.total} goals`)}</span><span class="chev" aria-hidden="true">›</span></a>` : '';
    // 在桌前 | 随身听 at the head of the same card, named (A0 12-09: alone under the card it said nothing); 随身听 tints the
    // three steps the player does and says so in a line
    const how = !first && sceneOffered(p) ? `<div class="one-how"><span class="k">${zhEn('今天怎么学', 'How today')}</span>${sceneHTML(p)}</div>` : '';
    const earNote = ear ? `<p class="one-ear">${zhEn(`戴上耳机，前三步连着听，约 ${sceneMinutes(p)} 分钟，不用看屏幕；第 4 步回到桌前再做`, `Headphones on: steps 1–3 play one after another, about ${sceneMinutes(p)} min, no need to look; step 4 waits for the desk`)}</p>` : '';
    const stepsHTML = L.steps.map((s, k) => oneRow(s, k, ear, next && s.key === next.key)).join('');
    const hb = h.stats && h.stats.habit, recite = p.steps.find(s => s.key === 'recite');
    const week = hb ? `<button class="one-week" type="button" id="weekCard" data-tap="home-week"><span>${esc(numGlue(`这周学了 ${hb.done} 天，目标 ${hb.goal} 天`))}</span>`
      + `<span class="one-dots" aria-hidden="true">${Array.from({ length: hb.goal }, (_, i) => `<i class="${i < hb.done ? 'on' : ''}"></i>`).join('')}</span><span class="chev" aria-hidden="true">›</span></button>` : '';
    const dated = recite ? `<a class="one-dated" href="${esc(recite.href)}" data-tap="one-dated"><span>${esc(recite.title)}${recite.sub ? ' · ' + esc(recite.sub) : ''}</span><span class="chev" aria-hidden="true">›</span></a>` : '';
    const rest = first ? '<div class="one-notes"><div id="notice"></div></div>' : `${dated}<div id="recallSlot"></div><div class="one-notes">${announceHTML(h) || updateCardHTML(h)}<div id="notice"></div></div>${trialSurveyHTML(h)}`
      + `<div class="one-links">${week}<a class="one-more" href="#/practice" data-tap="one-more">${zhEn('更多练习', 'More practice')}<span class="chev" aria-hidden="true">›</span></a></div>`;  // 这周 and 更多练习 in one block (A0 12-09)
    // 横屏 (B8's today-L): the left column the steps, the right the text for today and the button at its foot; on a phone
    // one column, the button at the foot of the screen above the tabs (.one-go in .one-foot)
    // 今天这篇 (B8's today-L/P; the user 12-09 「尽量不要留空」): what the text is, then its opening in English and the words to
    // know first once the material is here (fetched ahead for 读一篇 anyway, onePrevFill); under the steps on a phone, the
    // right column on a tablet, as tall as the room down to the button
    const pk = h.today && h.today[0];
    const kick = pk ? [zhEn('今天这篇', "Today's text"), pk.level, pk.theme_label].filter(Boolean).join(' · ') : '';
    const prev = pk && !L.done ? `<section class="one-prev" aria-label="${zhEn('今天这篇', "Today's text")}"><span class="k">${esc(kick)}</span><b>${esc(pk.title)}</b>`
      + `${pk.title_en && pk.title_en !== pk.title ? `<i class="en" lang="en">${esc(pk.title_en)}</i>` : ''}${pk.preview ? `<p>${esc(pk.preview)}</p>` : ''}<div class="one-prev-more" id="onePrevMore"></div></section>` : '';
    const dur = L.done ? '' : ear ? zhEn(`约 ${sceneMinutes(p)} 分钟 · 不用看屏幕`, `About ${sceneMinutes(p)} min · no need to look`) : doneN ? `还要约 ${left} 分钟 · 做完 ${doneN} 步` : `约 ${total} 分钟 · 四步`;
    const head = `<div class="one-head"><h1>${zhEn('今天这一件', 'Today')}</h1>${dur ? `<span>${dur}</span>` : ''}</div>`;  // a tablet's (the phone says it under its button)
    const start = !L.done && next ? `<a class="one-start" href="${esc(ear && next.key !== 'speak' ? '#/walk' : next.href)}" data-tap="one-start">${ear ? '开始听' : doneN ? '继续：' + ONE_STEP_NAME[next.key] : '开始今天'}</a>` : '';
    view.innerHTML = `<div class="one-cols${foot ? ' has-foot' : ''}"><div class="one-side"><div class="greet-row"><span class="kicker greet">${greeting()}${name ? `，<span class="nm">${esc(name)}</span>` : ''}</span></div>`
      + `${head}${top}<section class="one-card${ear ? ' ear' : ''}" aria-label="${zhEn('今天这一件', 'Today')}">${how}${earNote}<ol class="one-steps">${stepsHTML}</ol>${routeRow}</section>${rest}</div>`
      + `<div class="one-main">${prev}${start}</div></div>${foot ? `<div class="one-foot">${foot}</div>` : ''}`;  // the foot outside the columns: fixed to the screen on a phone
    document.body.classList.toggle('wide-one', true);
    // from 600 up the one-time notice sits in the right column, above the button (B8's today-L); on a phone under the steps
    const noteHome = view.querySelector('.one-notes'), noteSlot = noteHome && noteHome.parentNode, mm = window.matchMedia('(min-width:600px)');
    const placeNote = () => { const main = view.querySelector('.one-main'), st = view.querySelector('.one-start'); if (!noteHome || !main) return; if (mm.matches) main.insertBefore(noteHome, st || null); else if (noteHome.parentNode !== noteSlot) noteSlot.appendChild(noteHome); };
    placeNote(); if (mm.addEventListener) mm.addEventListener('change', placeNote);
    fillNotice(h);  // 你现在是…… (09-identity.js) and the other one-time notices: also in the first week, one line at a time
    if (!first) { recallFill(); bindAnnounce(h); bindUpdateCard(h); bindTrialSurvey(); bindScene(); }
    view.querySelectorAll('.one-go,.one-start').forEach(go => go.addEventListener('click', () => save('flow-line', { day: sceneDay(), from: next ? next.key : '' })));
    const wk = document.getElementById('weekCard'); if (wk) wk.onclick = weekSheet;
    EGG.bindGreeting(view.querySelector('.greet-row .greet'));
    const readStep = L.steps.find(s => s.key === 'read'), readId = readStep && readStep.state !== 'done' ? decodeURIComponent(readStep.href.split('/')[2] || '') : '';
    const pid = prev ? pk.id : '';
    if (pid && MAT[pid]) onePrevFill(pid);
    setTimeout(() => { if (readId && readId !== pid) preloadMaterial(readId); if (pid && !MAT[pid]) preloadMaterial(pid).then(() => onePrevFill(pid)); }, 600);
  }
  // the opening two sentences (not in English mode: there the preview is already the first) and up to four words to know first
  // (vocab_service.preread: above the learner's level, not being learned yet)
  function onePrevFill(id) {
    const box = document.getElementById('onePrevMore'), m = MAT[id];
    if (!box || !box.isConnected || !m) return;
    const open = uiLang() === 'en' ? '' : (m.sentences || []).slice(0, 2).join(' ');
    const words = (m.preread || []).filter(w => w.word && w.meaning).slice(0, 4);
    box.innerHTML = (open ? `<p class="en-open" lang="en">${esc(open)}</p>` : '')
      + (words.length ? `<div class="one-words"><span class="k">${zhEn('读之前先认这几个词', 'Words to know first')}</span><div class="ow-row">${words.map(w => `<span class="ow"><b lang="en">${esc(w.word)}</b><span>${esc(w.meaning)}</span></span>`).join('')}</div></div>` : '');
  }
