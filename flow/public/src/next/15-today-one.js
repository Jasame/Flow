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
  // Older plans link reading to the bare material, which the router opens in Listen.
  function oneStepHref(s) {
    return s.key === 'read' && /^#\/m\/[^/?#]+$/.test(s.href) ? s.href + '/read' : s.href;
  }
  function oneRow(s, k, ear, first) {
    const desk = ear && s.key === 'speak', heard = s.state === 'heard', done = s.state === 'done';
    // by ear the words are new ones when nothing is due (the player has both, listen_words.py): said as they are
    const fresh = s.key === 'review' && /新词/.test(s.sub || '');
    const t = ear ? (fresh ? '听着认新词' : ONE_EAR[s.key][0]) : s.title, sub = ear ? (s.key === 'review' ? `${(s.sub || '').split(' ')[0]} ${fresh ? '个新词，听了再想意思' : ONE_EAR.review[1]}` : ONE_EAR[s.key][1]) : s.sub;
    const right = done ? '做完了' : desk ? '桌前' : heard ? '听过' : s.minutes ? `约 ${s.minutes} 分钟` : '';
    return `<li><a class="one-step${done ? ' done' : ''}${first ? ' next' : ''}${desk ? ' desk' : ''}" href="${esc(ear && !desk && s.key !== 'speak' ? '#/walk' : oneStepHref(s))}" data-tap="one-step-${s.key}">`
      + `<span class="n" aria-hidden="true">${done ? '✓' : k + 1}</span><span class="t"><b>${esc(t)}</b>${sub ? `<span class="s">${esc(sub)}</span>` : ''}</span>`
      + `<span class="m">${esc(right)}</span><span class="chev" aria-hidden="true">›</span></a></li>`;
  }
  function renderOne(h) {
    const p = h.path, L = p.line, first = L.stage === 'first-week', ear = !first && todayScene(p) === 'listen';
    const open = L.steps.filter(s => s.state !== 'done'), next = L.steps.find(s => s.state !== 'done') || null, doneN = L.steps.length - open.length;
    // Speaking is a desk step, even when the learner picked hands-free for the other three.
    const finishListen = ear && open.length === 1 && next.key === 'listen' && next.state === 'heard';
    const play = ear && !finishListen && next && next.key !== 'speak';
    const nextHref = next && (play ? '#/walk' : oneStepHref(next) + (finishListen ? '/close' : ''));
    const startLabel = finishListen ? zhEn('去精听完成', 'Finish in Close listening')
      : play ? '开始听' : doneN && next ? '继续：' + ONE_STEP_NAME[next.key] : '开始今天';
    const total = L.steps.reduce((n, s) => n + (s.minutes || 0), 0), left = L.minutes_left, name = S.user.username || '';
    let top = '', foot = '';  // foot: the button, its line and the route line, at the bottom of a phone above the tabs (the user, 12-09)
    const summary = zhEn(`计划完成 ${L.steps.length} 步`, `${L.steps.length} plan ${L.steps.length === 1 ? 'step' : 'steps'} complete`)
      + (Number.isFinite(p.studied) && p.studied > 0 ? zhEn(` · 今天学了约 ${p.studied} 分钟`, ` · About ${p.studied} min studied today`) : '');
    if (L.done) {
      // 学完了 (A0 12-09, a learner on 语流: 「学完再点学习的时候会重复上次的」): where the button was, the day is said done
      // (nothing to tap into the same things again); 再学一点 offers what is new, 再练一遍今天的 what was done
      foot = `<div class="one-go one-fin" role="status">✓ ${zhEn('今天学完了', 'Done for today')}</div><p class="one-line">${summary}</p>`;
    } else if (play) {
      const m = sceneMinutes(p);
      foot = `<a class="one-go" href="#/walk" data-walk-min="${m}" data-tap="one-go-listen">开始听</a><p class="one-line">${zhEn(`约 ${m} 分钟 · 不用看屏幕`, `About ${m} min · no need to look`)}</p>`;
    } else {
      foot = `<a class="one-go" href="${esc(nextHref)}" data-tap="one-go">${startLabel}</a><p class="one-line">${doneN ? `还要约 ${left} 分钟 · 做完 ${doneN} 步` : `约 ${total} 分钟 · 四步`}</p>`;
    }
    // 路径 (第一期 2d): where the learner is on their route, at the foot of the steps' card, said so a learner can read it
    // (A0 12-09: 「分项突破 · 这一段 0 / 3」 told nothing); opens 能力
    const r = phase1On() && h.route;
    const routeRow = r ? `<a class="one-route route-line" href="#/radar" data-tap="home-route"><span>${zhEn(`本阶段：${esc(r.title)} · 小目标 ${r.done} / ${r.total}`, `This stage: ${esc(r.title)} · ${r.done} of ${r.total} goals`)}</span><span class="chev" aria-hidden="true">›</span></a>` : '';
    // 在桌前 | 随身听 at the head of the same card, named (A0 12-09: alone under the card it said nothing); 随身听 tints the
    // three steps the player does and says so in a line
    const how = !first && sceneOffered(p) ? `<div class="one-how"><span class="k">${zhEn('今天怎么学', 'How today')}</span>${sceneHTML(p)}</div>` : '';
    const earNote = finishListen ? `<p class="one-ear">${zhEn('随身听只记为听过。在精听里点「播放全文」，听完即可完成。', 'Hands-free counts as heard. In Close listening, tap “Play all” and listen to the end.')}</p>`
      : play ? `<p class="one-ear">${zhEn(`戴上耳机，前三步连着听，约 ${sceneMinutes(p)} 分钟，不用看屏幕；第 4 步回到桌前再做`, `Headphones on: steps 1–3 play one after another, about ${sceneMinutes(p)} min, no need to look; step 4 waits for the desk`)}</p>` : '';
    const stepsHTML = L.steps.map((s, k) => finishListen && s === next
      ? oneRow({ ...s, href: nextHref }, k, false, true)
      : oneRow(s, k, ear, s === next)).join('');
    const hb = h.stats && h.stats.habit, recite = p.steps.find(s => s.key === 'recite');
    // the days heard only (随身听, 「听过」) come last among the lit dots, lighter (11-progress.js draws them the same way)
    const heard = hb ? hb.days.filter(d => d.heard).length : 0;
    const week = hb ? `<button class="one-week" type="button" id="weekCard" data-tap="home-week"><span>${esc(numGlue(`这周学了 ${hb.done} 天，目标 ${hb.goal} 天`))}</span>`
      + `<span class="one-dots" aria-hidden="true">${Array.from({ length: hb.goal }, (_, i) => `<i class="${i < hb.done ? 'on' : ''}${i < hb.done && i >= hb.done - heard ? ' heard' : ''}"></i>`).join('')}</span><span class="chev" aria-hidden="true">›</span></button>` : '';
    const dated = recite ? `<a class="one-dated" href="${esc(recite.href)}" data-tap="one-dated"><span>${esc(recite.title)}${recite.sub ? ' · ' + esc(recite.sub) : ''}</span><span class="chev" aria-hidden="true">›</span></a>` : '';
    const ph = phrasesRow(), kept = ph && !ph.done ? `<a class="one-dated" href="${esc(ph.href)}" data-tap="home-phrases"><span>${esc(ph.title)}</span><span class="chev" aria-hidden="true">›</span></a>` : '';  // 存下来的说法 (55-say.js), only while there is a question; in the first week too, since the learner kept it
    const rest = first ? `${kept}<div class="one-notes"><div id="notice"></div></div>` : `${dated}${kept}<div id="recallSlot"></div><div class="one-notes">${announceHTML(h) || updateCardHTML(h)}<div id="notice"></div></div>${trialSurveyHTML(h)}`
      + `<div class="one-links">${week}<a class="one-more" href="#/practice" data-tap="one-more">${zhEn('更多练习', 'More practice')}<span class="chev" aria-hidden="true">›</span></a></div>`;  // 这周 and 更多练习 in one block (A0 12-09)
    // 横屏 (B8's today-L): the left column the steps, the right the text for today and the button at its foot; on a phone
    // one column, the button at the foot of the screen above the tabs (.one-go in .one-foot)
    // 今天这篇 (B8's today-L/P; the user 12-09 「尽量不要留空」): what the text is, then its opening in English and the words to
    // know first once the material is here (fetched ahead for 读一篇 anyway, onePrevFill); under the steps on a phone, the
    // right column on a tablet, as tall as the room down to the button
    // the day done: 再学一点 takes the preview's place (the main column on a tablet), the next text its first row
    const readOne = L.steps.find(s => s.key === 'read'), todayId = readOne ? decodeURIComponent(readOne.href.split('/')[2] || '') : '';
    const nextText = L.done ? (h.today || []).find(m => m && m.id !== todayId && (!(m.steps || []).includes('check') || m.redo)) || null : null;
    const pk = !L.done && h.today && h.today[0];
    const kick = pk ? [zhEn('今天这篇', "Today's text"), pk.level, pk.theme_label].filter(Boolean).join(' · ') : '';
    const prev = pk ? `<section class="one-prev" aria-label="${zhEn('今天这篇', "Today's text")}"><span class="k">${esc(kick)}</span><b>${esc(pk.title)}</b>`
      + `${pk.title_en && pk.title_en !== pk.title ? `<i class="en" lang="en">${esc(pk.title_en)}</i>` : ''}${pk.preview ? `<p>${esc(pk.preview)}</p>` : ''}<div class="one-prev-more" id="onePrevMore"></div></section>` : '';
    const dur = L.done ? summary : play ? zhEn(`约 ${sceneMinutes(p)} 分钟 · 不用看屏幕`, `About ${sceneMinutes(p)} min · no need to look`) : doneN ? `还要约 ${left} 分钟 · 做完 ${doneN} 步` : `约 ${total} 分钟 · 四步`;
    const head = `<div class="one-head"><h1>${zhEn('今天这一件', 'Today')}</h1>${dur ? `<span>${dur}</span>` : ''}</div>`;  // a tablet's (the phone says it under its button)
    const start = L.done ? `<div class="one-start one-fin" role="status">✓ ${zhEn('今天学完了', 'Done for today')}</div>` : next ? `<a class="one-start" href="${esc(nextHref)}" data-tap="one-start">${startLabel}</a>` : '';
    const moreDay = L.done ? oneMoreDayHTML(h, L, nextText, readOne) : '';
    view.innerHTML = `<div class="one-cols${foot ? ' has-foot' : ''}"><div class="one-side"><div class="greet-row"><span class="kicker greet">${greeting()}${name ? `，<span class="nm">${esc(name)}</span>` : ''}</span></div>`
      + `${head}${top}<section class="one-card${ear ? ' ear' : ''}" aria-label="${zhEn('今天这一件', 'Today')}">${how}${earNote}<ol class="one-steps">${stepsHTML}</ol>${routeRow}</section>${rest}</div>`
      + `<div class="one-main">${L.done ? start + moreDay : prev + start}</div></div>${foot ? `<div class="one-foot">${foot}</div>` : ''}`;  // the foot outside the columns: fixed to the screen on a phone
    document.body.classList.toggle('wide-one', true);
    // from 600 up the one-time notice sits in the right column, above the button (B8's today-L); on a phone under the steps
    const noteHome = view.querySelector('.one-notes'), noteSlot = noteHome && noteHome.parentNode, mm = window.matchMedia('(min-width:600px)');
    // a page drawn again leaves this one's listener behind: it lets go instead of moving an old notice into the new page
    // (a phone turned sideways showed 「你现在是……？」 twice)
    const placeNote = () => {
      if (!noteSlot || !view.contains(noteSlot)) { if (mm.removeEventListener) mm.removeEventListener('change', placeNote); return; }
      const main = view.querySelector('.one-main'), st = view.querySelector('.one-start'); if (!main) return;
      if (mm.matches) main.insertBefore(noteHome, L.done ? null : st || null);  // the day done: under 再学一点
      else if (noteHome.parentNode !== noteSlot) noteSlot.appendChild(noteHome);
    };
    placeNote(); if (mm.addEventListener) mm.addEventListener('change', placeNote);
    fillNotice(h);  // 你现在是…… (09-identity.js) and the other one-time notices: also in the first week, one line at a time
    if (!first) { recallFill(); bindAnnounce(h); bindUpdateCard(h); bindTrialSurvey(); bindScene(); }
    view.querySelectorAll('a.one-go,a.one-start,a.one-step').forEach(go => go.addEventListener('click', () => {
      const from = go.classList.contains('one-step') ? go.dataset.tap.slice('one-step-'.length) : next ? next.key : '';
      save('flow-line', { day: sceneDay(), from });
    }));
    const mw = document.getElementById('oneMoreWords');
    if (mw) mw.onclick = async () => {  // the same as 单词's 再学 10 个 (50-words.js): one extra batch now
      mw.disabled = true;
      try { const r = await api('/api/next/vocab/more', { n: 10 }); if (r.added) location.hash = '#/review/more'; else { toast('词书里的词都学过了'); mw.disabled = false; } }
      catch (e) { toast(e.message); mw.disabled = false; }
    };
    const wk = document.getElementById('weekCard'); if (wk) wk.onclick = weekSheet;
    EGG.bindGreeting(view.querySelector('.greet-row .greet'));
    const readStep = L.steps.find(s => s.key === 'read'), readId = readStep && readStep.state !== 'done' ? decodeURIComponent(readStep.href.split('/')[2] || '') : '';
    const pid = prev ? pk.id : '';
    if (pid && MAT[pid]) onePrevFill(pid);
    setTimeout(() => { if (readId && readId !== pid) preloadMaterial(readId); if (pid && !MAT[pid]) preloadMaterial(pid).then(() => onePrevFill(pid)); }, 600);
  }
  // 再学一点 (the day done): what is new first, the next text, ten more words from the book, 今日一读, four grammar
  // questions; then, apart, 再练一遍今天的: today's words that came back (line.again, skills_service) and today's text
  function oneMoreDayHTML(h, L, nextText, readOne) {
    const row = (href, tap, t, s) => `<a class="om-row" href="${esc(href)}" data-tap="${tap}"><span class="t"><b>${esc(t)}</b>${s ? `<span>${esc(s)}</span>` : ''}</span><span class="chev" aria-hidden="true">›</span></a>`;
    const words = L.steps.find(s => s.key === 'review'), news = h.news;
    const fresh = [
      nextText ? row(`#/m/${encodeURIComponent(nextText.id)}`, 'one-more-text', zhEn(`下一篇：${nextText.title}`, `Next: ${nextText.title}`), [nextText.level, nextText.minutes ? zhEn(`约 ${nextText.minutes} 分钟`, `about ${nextText.minutes} min`) : ''].filter(Boolean).join(' · '))
        : row('#/library', 'one-more-library', zhEn('挑一篇新的', 'Pick a new text'), zhEn('全部材料', 'All texts')),
      words && words.href === '#/review' ? `<button class="om-row" type="button" id="oneMoreWords" data-tap="one-more-words"><span class="t"><b>${zhEn('再背 10 个新词', '10 more new words')}</b><span>${zhEn('从你的词书里接着往下', 'The next ones in your word book')}</span></span><span class="chev" aria-hidden="true">›</span></button>` : '',
      news && news.id !== (nextText || {}).id ? row(`#/m/${encodeURIComponent(news.id)}`, 'one-more-news', zhEn(`今日一读：${news.title}`, `Today's read: ${news.title}`), [aiTag(), news.minutes ? zhEn(`约 ${news.minutes} 分钟`, `about ${news.minutes} min`) : ''].filter(Boolean).join(' · ')) : '',
      row('#/mix/more', 'one-more-grammar', zhEn('做 4 道语法题', '4 grammar questions'), zhEn('换个题型练练', 'Something different')),
    ].join('');
    const again = [
      L.again ? row('#/review', 'one-again-words', zhEn(`今天的词再过一遍（${L.again} 个）`, `Today's words once more (${L.again})`), zhEn('刚学过，还不太熟的', 'Just learnt, not quite there yet')) : '',
      readOne ? row(oneStepHref(readOne), 'one-again-read', zhEn(`再读一遍《${readOne.sub || ''}》`, `Read “${readOne.sub || ''}” again`), zhEn('今天读过的这篇', "Today's text")) : '',
    ].join('');
    return `<section class="one-moreday" aria-label="${zhEn('再学一点', 'A little more')}"><h2>${zhEn('再学一点', 'A little more')}</h2>${fresh}`
      + `${again ? `<span class="k">${zhEn('再练一遍今天的', "Go over today's again")}</span>${again}` : ''}</section>`;
  }
  // the opening two sentences (not in English mode: there the preview is already the first) and up to four words to know first
  // (vocab_service.preread: above the learner's level, not being learned yet)
  function onePrevFill(id) {
    const box = document.getElementById('onePrevMore'), m = MAT[id];
    if (!box || !box.isConnected || !m) return;
    const open = uiLang() === 'en' ? '' : (m.sentences || []).slice(0, 2).join(' ');
    const words = (m.preread || []).filter(w => w.word && w.meaning).slice(0, 4);
    box.innerHTML = (open ? `<p class="en-open" lang="en">${esc(open)}</p>` : '')
      + (words.length ? `<div class="one-words"><span class="k">${zhEn('读之前先认这几个词', 'Words to know first')}</span><div class="ow-row">${words.map(w => `<span class="ow"><b lang="en">${esc(w.word)}</b><span data-zh>${esc(w.meaning)}</span></span>`).join('')}</div></div>` : '');
  }
