  /* ---------- 今日的样子 (r39, the user's picks 2026-11-26, B9's v3): 列表 (the default) or 卡片 ---------- */
  // One order for both (the user: 「列表按什么顺序，卡片就按什么顺序」), kept with the account and changed on 调整顺序
  // (#/today/edit): 今天的计划 first by default. The list keeps its top fixed — 这周, 今天的计划, the one green button —
  // and folds the rest under 还有时间的话 in that order; the cards draw one white card each, side by side, the first in
  // the middle whenever 今日 opens (B9's spec, 第 4 版).
  // The same parts in both: a white block, a step row (number, title, time; the next one in ink), one green button.
  // The choice is kept with the account (POST /api/next/today-view); the switch on 今日 and 我的 → 使用习惯 (B5) call
  // setTodayView. Only learners with a plan have it: a guest's 今日 is one article.
  const TODAY_ORDER = ['plan', 'week', 'line', 'mine', 'news', 'extra'];  // next_service.TODAY_KEYS
  const TODAY_NAMES = { week: '这周', plan: '今天的计划', line: '今日好句', mine: '我的材料', news: '今日一读', extra: '还有时间的话' };
  const TODAY_DESC = { plan: '今天要做的几步', week: '学了几天、记住多少', line: '每天一句，能听能跟读', mine: '你自己贴进来的那篇', news: '每天一篇短文', extra: '错题、复听、语法' };
  function todayOrder() {
    const p = S.home && S.home.profile, got = (p && p.today_order || []).filter(k => TODAY_ORDER.indexOf(k) >= 0);
    return got.concat(TODAY_ORDER.filter(k => got.indexOf(k) < 0));
  }
  function todayView() { const p = S.home && S.home.profile; return p && p.today_view === 'cards' ? 'cards' : 'list'; }
  async function setTodayView(v) {
    const p = S.home && S.home.profile;
    if (!p || (v !== 'list' && v !== 'cards') || todayView() === v) return;
    const was = todayView();
    p.today_view = v; redrawToday();
    document.querySelectorAll('[data-today-view]').forEach(b => { const on = b.dataset.todayView === v; b.classList.toggle('on', on); b.setAttribute('aria-checked', String(on)); });
    try { await api('/api/next/today-view', { view: v }); }
    catch (e) { p.today_view = was; redrawToday(); toast(e.message); }
  }
  // 今日 drawn again in the other look, faded in (200 ms) unless the learner asked for less motion
  function redrawToday() {
    if (parts()[0] !== '' || !S.home || !S.home.path) return;
    today(true);
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches && view.animate) view.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'ease-out' });
  }
  // 列表 | 卡片, the look of 背单词's 简 | 详 (.vt): a pair of radios, 44 px to tap
  function todaySwitchHTML() {
    const v = todayView();
    return `<div class="vt vt-today" role="radiogroup" aria-label="今日的样子">${[['list', '列表', 'today-view-list'], ['cards', '卡片', 'today-view-cards']].map(([k, l, tap]) =>
      `<button type="button" role="radio" data-today-view="${k}" data-tap="${tap}" aria-checked="${v === k}"${v === k ? ' class="on"' : ''}>${l}</button>`).join('')}</div>`;
  }
  function bindTodaySwitch() { document.querySelectorAll('.vt-today [data-today-view]').forEach(b => { b.onclick = () => setTodayView(b.dataset.todayView); }); }

  // ---- 场景 (按场景学 第一期 2c, the 内测版 only): 在桌前 | 随身听 at the top of the plan's card, in both looks ----
  // The choice, in order: what was tapped on this phone today (China's day; it ends with the day), else the server's
  // suggestion from 提醒's settings (home.scene_default 'listen'), else 在桌前, which is the plan as it always was.
  // 随身听 changes how the same steps are done, never which they are or how they count.
  const sceneDay = () => new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
  function sceneOffered(p) { return phase1On() && !!p.listen && p.steps.some(s => s.listen); }
  function todayScene(p) {
    if (!sceneOffered(p)) return 'desk';
    const kept = load('flow-scene');
    if (kept && kept.day === sceneDay() && (kept.v === 'desk' || kept.v === 'listen')) return kept.v;
    return S.home.scene_default === 'listen' ? 'listen' : 'desk';
  }
  function sceneHTML(p) {
    if (!sceneOffered(p)) return '';
    const v = todayScene(p);
    return `<div class="vt vt-scene" role="radiogroup" aria-label="场景">${[['desk', '在桌前', 'today-scene-desk'], ['listen', '随身听', 'today-scene-listen']].map(([k, l, tap]) =>
      `<button type="button" role="radio" data-scene="${k}" data-tap="${tap}" aria-checked="${v === k}"${v === k ? ' class="on"' : ''}>${l}</button>`).join('')}</div>`;
  }
  // the lesson's length: what was last chosen on the player, else by the day's minutes
  const sceneMinutes = p => load('flow-walk-minutes') === 20 ? 20 : load('flow-walk-minutes') === 10 ? 10 : p.listen.default;
  function bindScene() {
    view.querySelectorAll('.vt-scene [data-scene]').forEach(b => { b.onclick = () => {
      if (b.classList.contains('on')) return;
      save('flow-scene', { day: sceneDay(), v: b.dataset.scene }); redrawToday();
    }; });
    // the player opens on the length the button said
    view.querySelectorAll('[data-walk-min]').forEach(a => a.addEventListener('click', () => save('flow-walk-minutes', Number(a.dataset.walkMin))));
  }

  // ---- 快速回想 (按场景学 第一期 2e, the 内测版 only): the day after 随身听, a few of the words heard, which meaning? ----
  // GET /api/next/recall (listen_words.recall: 昨天听过的 and, unnamed, ones that were not, a week on again; nothing = no
  // line). One line above the plan, then a sheet with the questions one at a time; 跳过 is sent too, or the word comes
  // back. 不用了 puts the line away for today on this phone. Nothing here touches the plan or its count.
  function recallFill() {
    const slot = document.getElementById('recallSlot'); if (!slot || !phase1On() || !S.user) return;
    const off = load('flow-recall-off'); if (off && off === sceneDay()) return;
    api('/api/next/recall').then(r => {
      const items = r && Array.isArray(r.items) ? r.items : [];
      const el = document.getElementById('recallSlot');
      if (!items.length || !el || !el.isConnected) return;
      el.innerHTML = `<div class="card sunk section notice recall-line" role="status"><span>${zhEn(`昨天听过的词，记得吗？一共 ${items.length} 道，选意思`, `Words you heard before: do you remember them? ${items.length} quick ${items.length === 1 ? 'question' : 'questions'}`)}</span>`
        + `<div class="row"><button class="btn small primary" type="button" id="rcGo" data-tap="recall-start">开始</button><button class="btn small ghost" type="button" id="rcOff" data-tap="recall-off">不用了</button></div></div>`;
      document.getElementById('rcGo').onclick = () => recallSheet(items);
      document.getElementById('rcOff').onclick = () => {
        save('flow-recall-off', sceneDay()); document.getElementById('recallSlot').innerHTML = '';
        items.forEach(it => api('/api/next/recall', { key: it.key, choice: null }).catch(() => {}));  // not now: skipped, or the word is asked again tomorrow
      };
    }).catch(() => {});
  }
  function recallSheet(items) {
    let k = 0, right = 0;
    openSheet(`<div class="stack" id="rcBox"></div>`, card => {
      const box = card.querySelector('#rcBox');
      const send = (it, choice) => api('/api/next/recall', { key: it.key, choice }).catch(() => null);
      const finish = () => {
        box.innerHTML = `<h2 class="h2" id="sheetTitle">${zhEn('答完了', 'All done')}</h2><p>${zhEn(`${items.length} 道里答对 ${right} 道`, `${right} of ${items.length} right`)}</p><button class="btn primary" data-close type="button">${zhEn('完成', 'Done')}</button>`;
        const el = document.getElementById('recallSlot'); if (el) el.innerHTML = '';
      };
      const ask = () => {
        if (k >= items.length) return finish();
        const it = items[k];
        box.innerHTML = `<h2 class="h2" id="sheetTitle" lang="en" translate="no">${esc(it.text)}</h2><p class="tiny muted">${k + 1} / ${items.length}</p>
          <div class="stack-s" role="group" aria-label="${zhEn('选意思', 'Pick the meaning')}">${it.options.map((o, i) => `<button class="btn block rc-opt" type="button" data-i="${i}" data-zh>${esc(o)}</button>`).join('')}</div>
          <button class="link small hit44" type="button" id="rcSkip">${zhEn('跳过', 'Skip')}</button>`;
        box.querySelector('#rcSkip').onclick = async () => { await send(it, null); k++; ask(); };
        box.querySelectorAll('.rc-opt').forEach(b => b.onclick = async () => {
          box.querySelectorAll('.rc-opt').forEach(x => { x.disabled = true; });
          const res = await send(it, Number(b.dataset.i)), ok = !!(res && res.correct);
          if (ok) right++;
          b.classList.add(ok ? 'primary' : 'ghost');
          box.insertAdjacentHTML('beforeend', `<p class="rc-answer" role="status">${ok ? zhEn('对了', 'Right') : zhEn('正确的是：', 'The answer: ') + '<span data-zh>' + esc((res && res.answer) || '') + '</span>'}</p><button class="btn primary" type="button" id="rcNext">${k + 1 < items.length ? zhEn('下一道', 'Next') : zhEn('完成', 'Finish')}</button>`);
          box.querySelector('#rcNext').onclick = () => { k++; ask(); };
        });
      };
      ask();
    });
  }

  // ---- the parts ----
  // 这周: one sentence and the days as dots (progress_service.week and habit, in the home data); a tap opens the details
  // A number and the word beside it on one line (「目标 4 天」「正确率 74%」 at 320 wide; B8's audit item 10): the spaces
  // next to a digit become no-break spaces when drawn. Not spans: the English table matches the whole text, and its \s
  // takes a no-break space as a space; weekFacts' own words, and the aria-label, keep plain spaces.
  function numGlue(s) { return String(s).replace(/(\d) /g, '$1\u00a0').replace(/ (\d)/g, '\u00a0$1'); }
  function weekFacts(h) {
    const st = h.stats, hb = st && st.habit, pr = st && st.progress;
    if (!S.user || !hb) return null;
    const title = hb.met ? `学了 ${hb.done} 天，目标达成` : hb.done ? `学了 ${hb.done} 天，目标 ${hb.goal} 天` : `还没开始，目标 ${hb.goal} 天`;
    const rate = pr && pr.accuracy && pr.accuracy.now ? pr.accuracy.now.rate : null;
    const sub = pr && pr.remembered ? [`记住 ${pr.remembered.now} 个新词`, `学完 ${pr.finished.now} 篇`, rate != null ? `正确率 ${rate}%` : ''].filter(Boolean).join(' · ') : '';
    return { title, sub, days: hb.days || [], label: `这周${title}${sub ? '：' + sub : ''}。点开看明细` };
  }
  function planFacts(h) {
    const p = h.path, must = p.steps.filter(s => (s.group || 'must') === 'must'), extra = p.steps.filter(s => s.group === 'extra'), wk = p.steps.filter(s => s.group === 'week');
    const next = must.find(s => !s.done), read = must.find(s => s.key === 'read');
    const readId = read ? decodeURIComponent(read.href.split('/')[2] || '') : '';
    const art = [h.today[0], h.resume, ...h.today].find(m => m && m.id === readId);
    // 再学一篇 once the plan is done (r27): the next recommendation itself, not the whole library
    const more1 = h.today.find(m => m && m.id !== readId && (!(m.steps || []).includes('check') || m.redo));
    const left = p.must_minutes == null ? `约 ${p.minutes} 分钟` : p.done >= p.total ? (p.studied ? `今天学了约 ${p.studied} 分钟` : '都做完了')
      : p.done ? `还要约 ${p.left_minutes} 分钟` : `约 ${p.must_minutes} 分钟`;
    // by ear the desk's estimate says nothing: the lesson's own length instead
    return { p, must, extra, wk, next, readId, art, more1, left: todayScene(p) === 'listen' ? `这一段约 ${sceneMinutes(p)} 分钟` : left };
  }
  // A step: its number (✓ when done), title, about how long; the next one in ink, the others quieter. No green.
  // The words step (key review, to #/review) is 背单词 here (B9's spec 第 4 版; B2 agreed, 2026-11-26): how many to
  // review and learn, and how a backlog is going, show on the words page; here only the minutes. 选一本词书 (the same
  // key, to #/vocab/plan) keeps its name: it asks for a word book first.
  const stepName = (s, f) => s.key === 'read' && f.art ? f.art.title : s.key === 'review' && s.href === '#/review' ? '背单词' : s.title;
  function stepsHTML(f) {
    // heard: only listened today: an empty ring and 听过, never a tick. In 随身听 the steps that can be done by ear are
    // listed (复听 opens its own page, where saying how much was understood ticks it; the others open the player) and
    // the rest are counted in one line under them.
    const ear = todayScene(f.p) === 'listen', must = ear ? f.must.filter(s => s.listen || s.done) : f.must;  // what is done stays shown
    const heard = s => s.heard || !!(ear && s.listen && s.listen.heard);
    const rows = must.map((s, k) => `<li><a class="tv-step${s.done ? ' done' : heard(s) ? ' heard' : ''}${(ear ? !s.done && must.find(x => !x.done) === s : s === f.next) ? ' next' : ''}" href="${esc(ear && s.listen && s.key !== 'relisten' ? '#/walk' : s.href)}">`
      + `<span class="n" aria-hidden="true">${s.done ? '✓' : k + 1}</span><span class="t">${esc(stepName(s, f))}</span>`
      + `<span class="m">${s.done ? '已完成' : heard(s) ? '听过' : ear ? '' : s.minutes ? `约 ${s.minutes} 分钟` : ''}</span></a></li>`).join('');
    return `${rows ? `<ol class="tv-steps">${rows}</ol>` : ''}${ear && f.p.listen.desk_left ? `<p class="tiny muted tp-note tp-desk">另有 ${f.p.listen.desk_left} 项回到桌前做</p>` : ''}`;
  }
  // 额外做了 (PRODUCT-CHANGES 10): a speaking scene finished today with no speaking step in the plan, one grey line under
  // the steps; the plan's count stays its own (the scene counts as a study day and in the weekly report)
  function alsoHTML(p) {
    return p.also && p.also.length ? `<p class="tiny muted tp-note tp-also">额外做了：${esc(p.also.map(x => zhEn(x.title, x.title_en || x.title)).join(zhEn('、', ', ')))} ✓</p>` : '';
  }
  // the one green button: the plan's next step; once it is done, 再学一篇
  function goHTML(f) {
    if (todayScene(f.p) === 'listen') { const m = sceneMinutes(f.p); return `<a class="tv-btn go-next" href="#/walk" data-walk-min="${m}" data-tap="home-listen">开始听 · 约 ${m} 分钟</a>`; }
    return f.next ? `<a class="tv-btn go-next" href="${esc(f.next.href)}" data-tap="home-start">${f.p.done ? '继续' : '开始'}今天的练习</a>`
      : `<a class="tv-btn go-next" href="${f.more1 ? '#/m/' + encodeURIComponent(f.more1.id) : '#/library'}" data-tap="home-more-one">再学一篇</a>`;
  }
  // 路径 (第一期 2d, the 内测版 only): under the button, where the learner is on their route and how far along that stage
  // is; it opens 能力, where the route and its milestones are. Nothing without a route. The list layout only for now.
  function routeLineHTML() {
    const r = phase1On() && S.home && S.home.route;
    return r ? `<a class="tiny muted hit44 route-line" href="#/radar" data-tap="home-route">${zhEn(`${esc(r.title)} · 这一段 ${r.done} / ${r.total}`, `${esc(r.title)} · ${r.done} of ${r.total} in this stage`)}</a>` : '';
  }
  function doneHTML(f) {
    return f.next ? '' : `<div class="tp-more"><span class="small">都完成了。${f.more1 ? `想多学一点，下一篇是《${esc(f.more1.title)}》。` : '想多学一点，就再挑一篇。'}多学的照样算进「这周进步」。</span>
      <a class="link small hit44" href="#/mix/more" data-tap="home-more-grammar">做 4 道语法题</a>
      <button class="link small hit44 tp-remind" type="button" id="remindOnce" data-tap="home-remind-once">今天或明天什么时候有空复习？</button></div>`;
  }
  // What is not counted in the plan, one line each: 今日好句 (opens in place: 听一遍, 跟读, 收藏), 我的材料, 今日一读
  // (marked AI 生成), then the plan's 还有时间的话. Name on the left, what it is on the right, in grey.
  function moreRows(h, f, news) {
    const by = {}, l = h.line, m = h.mine;
    by.line = [];
    if (l) by.line.push(`<div class="line-row" id="lineCard"><button class="tv-row named" id="lcFold" type="button" aria-expanded="false" aria-controls="lcBody" data-tap="line-fold">`
      + `<span class="t">今日好句</span><span class="m">${esc(l.source)}</span></button><div class="lc-body tv-line" id="lcBody">${lineBodyHTML(l)}</div></div>`);
    by.mine = [];
    if (S.user && m) {
      const it = m.item, href = it ? `#/m/${encodeURIComponent(it.id)}${it.started ? '/' + nextStep(it.steps) : ''}` : '#/import';
      by.mine.push(`<a class="tv-row named" href="${href}" data-tap="home-mine"><span class="t">我的材料</span><span class="m">${it ? `${it.started ? '继续' : '练'}《${esc(it.title)}》` : '贴课本或讲义进来练'}</span></a>`);
    }
    by.news = [];
    if (news) by.news.push(`<a class="tv-row named" href="#/m/${encodeURIComponent(news.id)}" data-tap="home-news"><span class="t">今日一读</span><span class="m">${aiTag()}${news.minutes ? `${aiTag() ? ' · ' : ''}约 ${news.minutes} 分钟` : ''}</span></a>`);
    by.extra = f.extra.map(s => extraRowHTML(s, 'home-extra'));
    const cw = classWeekRow(), ph = phrasesRow();  // 存下来的说法 (55-say.js): after the class's, before the learner's own order
    return todayOrder().filter(k => by[k]).reduce((rows, k) => rows.concat(by[k]), (cw ? [extraRowHTML(cw, 'home-class-week')] : []).concat(ph ? [extraRowHTML(ph, 'home-phrases')] : []));
  }
  // 班级本周练 (第一期, the 内测版): the teacher's pick, always the first of 还有时间的话 in both layouts, whatever the
  // learner's order; never part of the plan or its count. Done: that text's questions answered, or the point practised.
  function classWeekRow() {
    const w = phase1On() && S.home && S.home.class_week;
    if (!w) return null;
    return { title: w.kind === 'node' ? `班级本周练：语法点 ${w.title}` : `班级本周练：《${w.title}》`, done: w.done,
      href: `#/${w.kind === 'node' ? 'graph' : 'm'}/${encodeURIComponent(w.id)}` };
  }
  function extraRowHTML(s, tap) {
    return `<a class="tv-row${s.done ? ' done' : ''}" href="${esc(s.href)}" data-tap="${tap}"><span class="t">${esc(s.title)}</span><span class="m tm">${s.done ? '已完成' : s.minutes ? `约 ${s.minutes} 分钟` : ''}</span></a>`;
  }
  function weekTasksHTML(f) {
    return f.wk.length ? `<div class="tp-week"><div class="tp-week-head"><h2 class="h3">本周任务</h2><span class="tiny muted">这周哪天做都行，不占每天的时间</span></div>
      <div class="tv-card tv-more">${f.wk.map(s => extraRowHTML(s, 'home-week-task')).join('')}</div></div>` : '';
  }
  const CHEV = '<svg class="tv-chev" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  // ---- 列表 ----
  // The top is fixed (the user: 这周 and 今天的计划 together, the green button under them); the rest follows the order.
  function todayListHTML(h, news) {
    const f = planFacts(h), w = weekFacts(h), rows = moreRows(h, f, news);
    const blocks = {
      week: () => w ? `<button class="tv-card tv-week" id="weekCard" type="button" data-tap="home-week" aria-label="${esc(w.label)}"><span class="tv-hd"><b>这周${esc(numGlue(w.title))}</b>`
        + `<span class="tv-days" aria-hidden="true">${w.days.map(d => `<i class="${d.active ? 'on' : ''}${d.heard ? ' heard' : ''}"></i>`).join('')}</span></span>${w.sub ? `<span class="tv-sub">${esc(numGlue(w.sub))}</span>` : ''}</button>` : '',
      plan: () => `<section class="today-plan" aria-labelledby="tpTitle">${backHTML(f.p, f.next)}
        <div class="tv-card tv-plan"><div class="tv-hd"><h1 id="tpTitle">${f.next ? '今天的计划' : '今天的计划完成了'}</h1><span><span class="tp-left">${esc(f.left)}</span> · `
        + `<span class="tp-count" role="img" aria-label="今天的计划，已完成 ${f.p.done} 步，共 ${f.p.total} 步"><span aria-hidden="true">${f.p.done} / ${f.p.total}</span></span></span></div>
          ${sceneHTML(f.p)}${sprintLine(h)}${stepsHTML(f)}${alsoHTML(f.p)}${f.p.note ? `<p class="tiny muted tp-note">${esc(f.p.note)}</p>` : ''}</div>
        ${goHTML(f)}${overLineHTML(f.p, f.next)}${routeLineHTML()}${doneHTML(f)}
        ${rows.length ? `<details class="tp-extra tv-fold"${f.next ? '' : ' open'}><summary><span>还有时间的话</span><span class="tv-n">${rows.length} 项${CHEV}</span></summary>
          <div class="tv-card tv-more">${rows.join('')}</div><a class="link small hit44 tv-edit" href="#/today/edit" data-tap="today-edit">调整顺序</a></details>` : ''}${weekTasksHTML(f)}</section>`
    };
    return ['week', 'plan'].map(k => blocks[k]()).join('');
  }
  function bindTodayList() {
    const wc = document.getElementById('weekCard'); if (wc) wc.onclick = weekSheet;
  }

  // ---- 卡片 ----
  // One screen: the cards in the same order, 今天的计划 in the middle when 今日 opens, a sliver of each neighbour.
  // Native scroll snapping (one card a swipe), the cards beside it a little smaller and fainter while it moves: never
  // tilted, coloured or thrown, so it does not look like answering a word card. Reminders sit in one line above.
  function todayCards(h, news) {
    const f = planFacts(h), w = weekFacts(h), l = h.line, m = S.user && h.mine, it = m && m.item, cw = classWeekRow(), ph = phrasesRow(), extra = (cw ? [cw] : []).concat(ph ? [ph] : [], f.extra, f.wk);
    const WK = uiLang() === 'en' ? 'MTWTFSS' : '一二三四五六日';  // i18n: keep (a day's first letter, Monday first)
    const cards = {
      week: () => w && `<p class="tv-lb">这周</p><h2 class="tv-big">${esc(numGlue(w.title))}</h2>${w.sub ? `<p class="tv-sub">${esc(numGlue(w.sub))}</p>` : ''}
        <div class="tv-wk7 tv-mid" aria-hidden="true">${w.days.map((d, k) => `<span><i class="${d.active ? 'on' : ''}${d.heard ? ' heard' : ''}${d.today ? ' today' : ''}"></i>${WK[k]}</span>`).join('')}</div>
        <button class="tv-act" type="button" id="tvWeek" data-tap="home-week">看明细</button>`,
      plan: () => `<div class="tv-scroll"><div class="tv-summary">${backHTML(f.p, f.next)}<h1 class="tv-lb" id="tpTitle">${f.next ? '今天的计划' : '今天的计划完成了'}</h1><p class="tv-big">${esc(f.left)}</p>
        <p class="tv-sub"><span class="tp-count" role="img" aria-label="今天的计划，已完成 ${f.p.done} 步，共 ${f.p.total} 步"><span aria-hidden="true">${f.p.total} 步，${f.next ? `做完 ${f.p.done} 步了` : '都做完了'}</span></span></p>
        ${sceneHTML(f.p)}${sprintLine(h)}</div><div class="tv-items"><div class="tv-st">${stepsHTML(f)}${alsoHTML(f.p)}</div>${f.p.note ? `<p class="tiny muted tp-note">${esc(f.p.note)}</p>` : ''}${overLineHTML(f.p, f.next)}
        ${f.next ? '' : `<a class="link small hit44 tv-also" href="#/mix/more" data-tap="home-more-grammar">做 4 道语法题</a>`}</div></div>${goHTML(f)}`,  // a short card: the words scroll, the button stays
      line: () => l && `<p class="tv-lb">今日好句</p><p class="tv-quote lc-en${l.say.length > 100 ? ' long' : ''}" lang="en">${lineEnHTML(l)}</p><p class="tv-p lc-zh" data-zh>${esc(l.zh)}</p>
        <p class="tv-sub lc-src">${esc(l.source)}${l.label ? ' · ' + esc(l.label) : ''}${l.href ? ` · <a class="link" href="${esc(l.href)}" data-tap="line-read">读原文</a>` : ''}</p>
        <div class="tv-foot"><div id="lcPanel" hidden></div>${aiVoiceNote('朗读由 AI 合成', 'p', 'tv-ai')}<div class="tv-three"><button class="tv-act" type="button" id="lcSay" data-tap="line-say">听一遍</button>`
        + `<button class="tv-act" type="button" id="lcShadow" data-tap="line-shadow" aria-expanded="false" aria-controls="lcPanel">跟读</button>`
        + `<button class="tv-act" type="button" id="lcKeep" data-tap="line-keep">收藏</button></div></div>`,
      mine: () => m && (it ? `<p class="tv-lb">我的材料</p><h2 class="tv-ttl">${esc(it.title)}</h2>
        <p class="tv-sub">${it.started ? `学了 ${(it.steps || []).length} 步，共 4 步` : [it.level, it.words ? it.words + ' 词' : '', '还没开始'].filter(Boolean).map(esc).join(' · ')}</p>
        ${it.started ? `<div class="tv-bar" aria-hidden="true"><i style="width:${Math.round((it.steps || []).length / 4 * 100)}%"></i></div>` : ''}
        ${it.opening ? `<p class="tv-en" lang="en">${esc(it.opening)}</p>` : ''}
        <a class="tv-act" href="#/m/${encodeURIComponent(it.id)}${it.started ? '/' + nextStep(it.steps) : ''}" data-tap="home-mine">${it.started ? '接着读' : '开始练'}</a>`
        : `<p class="tv-lb">我的材料</p><h2 class="tv-big">贴课本或讲义进来练</h2><p class="tv-sub">课本、讲义、面试题都行，用语流的四步来练</p>
        <a class="tv-act" href="#/import" data-tap="home-mine">贴一篇</a>`),
      news: () => news && `<p class="tv-lb">今日一读${aiTag() ? ' · ' + aiTag() : ''}</p><h2 class="tv-ttl">${esc(news.title)}</h2>
        <p class="tv-sub">${[news.level, news.theme_label, news.minutes ? `约 ${news.minutes} 分钟` : ''].filter(Boolean).map(esc).join(' · ')}</p>${news.preview ? `<p class="tv-p tv-clamp">${esc(news.preview)}</p>` : ''}
        <a class="tv-act" href="#/m/${encodeURIComponent(news.id)}" data-tap="home-news">读这篇</a>`,
      extra: () => extra.length && `<p class="tv-lb">还有时间的话</p><h2 class="tv-big">还可以再练 ${extra.length} 项</h2><p class="tv-sub">不算进今天的计划</p>
        <div class="tv-rows">${extra.map(s => extraRowHTML(s, s === cw ? 'home-class-week' : s === ph ? 'home-phrases' : s.group === 'week' ? 'home-week-task' : 'home-extra')).join('')}</div>`
    };
    const list = todayOrder().map(k => ({ k, html: cards[k] && cards[k]() })).filter(c => c.html);
    const n = list.length, start = 0;  // the learner's first card, in the middle, whenever 今日 opens
    const html = `<div class="tv-deckbox"><button class="tv-arrow prev" type="button" aria-label="上一张" tabindex="-1">‹</button>
      <div class="tv-deck" id="tvDeck" role="list" aria-label="今日，${n} 张卡片，左右翻" tabindex="0">${list.map((c, k) =>
        `<section class="tv-dc tv-${c.k}${c.k === 'plan' ? ' today-plan' : ''}"${c.k === 'line' ? ' id="lineCard"' : ''} role="listitem" aria-label="第 ${k + 1} 张，共 ${n} 张，${TODAY_NAMES[c.k]}" data-card="${c.k}">${c.html}</section>`).join('')}</div>
      <button class="tv-arrow next" type="button" aria-label="下一张" tabindex="-1">›</button></div>
      <div class="tv-under"><span></span><div class="tv-dots" aria-hidden="true">${list.map((c, k) => `<i class="${k === start ? 'on' : ''}"></i>`).join('')}</div>
        <a class="link small hit44 tv-edit" href="#/today/edit" data-tap="today-edit">编辑</a></div>`;
    return { html, start };
  }
  function mountDeck(start) {
    const dk = document.getElementById('tvDeck'); if (!dk) return;
    const cards = [...dk.children], dots = [...document.querySelectorAll('.tv-dots i')];
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    // as tall as the screen allows: the deck, its dots and the tab bar on one screen (shorter on a phone held sideways)
    const fit = () => {
      const tabs = document.querySelector('.tabs'), tb = tabs && getComputedStyle(tabs).position === 'fixed' ? tabs.getBoundingClientRect().top : innerHeight;
      const room = tb - (dk.getBoundingClientRect().top + scrollY) - 60;  // from the page's top (今日 opens there); the dots and 编辑 under it
      dk.style.setProperty('--dk-h', Math.max(innerHeight <= 500 && innerWidth >= 560 && innerWidth < 960 ? 136 : 180, Math.min(560, Math.round(room))) + 'px');  // a phone held sideways: short, its button still on the screen
    };
    // where card k sits: in the middle on a phone (one card a screen); first from the left when two or three fit side
    // by side (a computer, an iPad), where the first card could never be in the middle
    const step = () => cards[0].offsetWidth + (parseFloat(getComputedStyle(dk).columnGap) || 0);
    const pad = () => parseFloat(getComputedStyle(dk).paddingLeft) || 0;
    const side = () => dk.clientWidth > cards[0].offsetWidth * 1.6;
    const left = k => side() ? k * step() : pad() + k * step() + cards[0].offsetWidth / 2 - dk.clientWidth / 2;
    const at = () => Math.max(0, Math.min(cards.length - 1, Math.round(side() ? dk.scrollLeft / step() : (dk.scrollLeft + dk.clientWidth / 2 - pad() - cards[0].offsetWidth / 2) / step())));
    let frame = 0;
    const paint = () => {
      frame = 0;
      const k = at();
      dots.forEach((x, i) => x.classList.toggle('on', i === k));
      if (calm || side()) {
        // Folding out or rotating can expose neighbours painted as narrow-screen previews.
        cards.forEach(c => { c.style.transform = ''; c.style.opacity = ''; });
        return;
      }
      const s = step(), mid = dk.scrollLeft + dk.clientWidth / 2;
      cards.forEach((c, i) => { const d = Math.min(1, Math.abs(pad() + i * s + c.offsetWidth / 2 - mid) / s); c.style.transform = d > 0.01 ? `scale(${1 - 0.04 * d})` : ''; c.style.opacity = d > 0.01 ? String(1 - 0.5 * d) : ''; });
    };
    const go = k => dk.scrollTo({ left: left(Math.max(0, Math.min(cards.length - 1, k))), behavior: calm ? 'auto' : 'smooth' });
    fit();
    dk.scrollLeft = left(start); paint();
    // measured again once the line above has its height (a reminder filled in, closed, or the fonts arriving): one height
    // for all six cards, the dots and 编辑 never moving while the cards are swiped
    const refit = () => { if (!dk.isConnected) return; const k = at(); fit(); dk.scrollLeft = left(k); paint(); };
    const notes = document.querySelector('.tv-notes');
    if (notes && window.ResizeObserver) new ResizeObserver(refit).observe(notes);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(refit);
    dk.addEventListener('scroll', () => { if (!frame) frame = requestAnimationFrame(paint); }, { passive: true });
    dk.addEventListener('keydown', e => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault(); go(at() + (e.key === 'ArrowRight' ? 1 : -1));
    });
    // a reader or the keyboard moving into a card brings it to the middle
    dk.addEventListener('focusin', e => { const c = e.target.closest && e.target.closest('.tv-dc'); if (c && c !== cards[at()]) go(cards.indexOf(c)); });
    const prev = document.querySelector('.tv-arrow.prev'), next = document.querySelector('.tv-arrow.next');
    if (prev) prev.onclick = () => go(at() - 1);
    if (next) next.onclick = () => go(at() + 1);
    const wk = document.getElementById('tvWeek'); if (wk) wk.onclick = weekSheet;
    // a long press on a card (half a second, a short buzz where the phone has one) opens 调整顺序, as on a phone's home
    // screen; a move or a scroll first is a swipe, and the tap after a long press is not a tap on what is under it
    let hold = 0, held = false, x0 = 0, y0 = 0;
    const stop = () => { clearTimeout(hold); hold = 0; };
    dk.addEventListener('pointerdown', e => {
      if (e.button > 0 || !e.target.closest('.tv-dc')) return;
      held = false; x0 = e.clientX; y0 = e.clientY; stop();
      hold = setTimeout(() => { held = true; hold = 0; if (navigator.vibrate) navigator.vibrate(10); location.hash = '#/today/edit'; }, 500);
    });
    dk.addEventListener('pointermove', e => { if (hold && Math.abs(e.clientX - x0) + Math.abs(e.clientY - y0) > 8) stop(); });
    ['pointerup', 'pointercancel', 'scroll'].forEach(t => dk.addEventListener(t, stop, { passive: true }));
    dk.addEventListener('click', e => { if (held) { e.preventDefault(); e.stopPropagation(); held = false; } }, true);
    dk.addEventListener('contextmenu', e => { if (e.target.closest('.tv-dc')) e.preventDefault(); });
    const onResize = () => { if (!dk.isConnected) return removeEventListener('resize', onResize); refit(); };
    addEventListener('resize', onResize);
  }

  // ---- 调整顺序 (#/today/edit): the blocks as small white tiles in two columns, dragged into place ----
  // Held, a tile lifts (a little larger, with a shadow), a grey space stays where it was and the others make room; let
  // go, it drops there. A screen reader hears 「今天的计划，第 1 个，共 6 个」 and has 上移 / 下移; the arrow keys move a
  // tile too. 完成 keeps the order with the account (POST /api/next/today-view {order}) and goes back to 今日, its new
  // first block first. This version only orders: nothing is hidden.
  function todayEditView() {
    if (!S.user || !S.home || !S.home.path) { location.hash = '#/'; return; }
    view.innerHTML = `<div class="greet-row tv-edit-head"><h1 class="tv-edit-t">调整顺序</h1><button class="btn tv-done" type="button" id="tvDone" data-tap="today-edit-done">完成</button></div>
      <ol class="tv-grid" id="tvGrid" aria-label="今日的顺序">${todayOrder().map(k => `<li class="tv-tile" tabindex="0" data-k="${k}"><b>${TODAY_NAMES[k]}</b><span>${TODAY_DESC[k]}</span><i class="tv-ix" aria-hidden="true"></i>`
        + `<button class="sr-only" type="button" data-mv="-1">上移</button><button class="sr-only" type="button" data-mv="1">下移</button></li>`).join('')}</ol>
      <p class="small muted tv-edit-hint">按住一块拖动。排在最前面的，打开今日先看到。</p>`;
    const grid = document.getElementById('tvGrid');
    const tiles = () => [...grid.querySelectorAll('.tv-tile')];
    const renumber = () => { const all = tiles(); all.forEach((t, i) => { t.querySelector('.tv-ix').textContent = i + 1; t.setAttribute('aria-label', `${TODAY_NAMES[t.dataset.k]}，第 ${i + 1} 个，共 ${all.length} 个`); }); };
    const move = (t, by) => {
      const all = tiles(), i = all.indexOf(t), j = Math.max(0, Math.min(all.length - 1, i + by));
      if (i === j) return;
      grid.insertBefore(t, by > 0 ? all[j].nextSibling : all[j]); renumber(); t.focus();
      announce(`${TODAY_NAMES[t.dataset.k]}，第 ${j + 1} 个`);
    };
    renumber();
    grid.addEventListener('click', e => { const b = e.target.closest('[data-mv]'); if (b) move(b.closest('.tv-tile'), Number(b.dataset.mv)); });
    grid.addEventListener('keydown', e => {
      const t = e.target.closest('.tv-tile'); if (!t || e.target !== t) return;
      const by = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }[e.key];
      if (by) { e.preventDefault(); move(t, by); }
    });
    // dragging: the tile follows the finger (fixed, on top); a grey slot moves through the others to where it would drop
    let drag = null;
    grid.addEventListener('pointerdown', e => {
      const t = e.target.closest('.tv-tile'); if (!t || e.button > 0 || e.target.closest('button')) return;
      drag = { t, id: e.pointerId, x0: e.clientX, y0: e.clientY, on: false };
    });
    grid.addEventListener('pointermove', e => {
      if (!drag || e.pointerId !== drag.id) return;
      const t = drag.t;
      if (!drag.on) {
        if (Math.abs(e.clientX - drag.x0) + Math.abs(e.clientY - drag.y0) < 6) return;
        // the page's entry animation (.enter>*, 20-motion-graph.css) stays on the grid at its last frame, and an element
        // with a transform animation is what a fixed child is placed against: the lifted tile went off by the grid's
        // distance from the screen's corner. Taken off the grid for good (back on, it would play again).
        grid.style.animation = 'none';
        const r = t.getBoundingClientRect();
        drag.on = true; drag.slot = document.createElement('li'); drag.slot.className = 'tv-slot'; drag.slot.setAttribute('aria-hidden', 'true');
        grid.insertBefore(drag.slot, t);
        t.classList.add('lift'); t.style.left = r.left + 'px'; t.style.top = r.top + 'px'; t.style.width = r.width + 'px'; t.style.height = r.height + 'px';
        // and whatever else may still place it against something other than the screen: measured once, the difference taken back
        const r2 = t.getBoundingClientRect();
        if (Math.abs(r2.left - r.left) + Math.abs(r2.top - r.top) > 0.5) { t.style.left = (2 * r.left - r2.left) + 'px'; t.style.top = (2 * r.top - r2.top) + 'px'; }
        t.style.transformOrigin = `${drag.x0 - r.left}px ${drag.y0 - r.top}px`;  // it grows around the finger, which keeps its place on it
        try { t.setPointerCapture(e.pointerId); } catch (err) { /* the pointer is gone */ }
      }
      e.preventDefault();
      t.style.transform = `translate(${e.clientX - drag.x0}px, ${e.clientY - drag.y0}px) scale(1.04)`;
      const over = tiles().find(x => x !== t && (b => e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom)(x.getBoundingClientRect()));
      if (over) { const kids = [...grid.children], a = kids.indexOf(drag.slot), b = kids.indexOf(over); grid.insertBefore(drag.slot, a < b ? over.nextSibling : over); }
    });
    const drop = () => {
      if (!drag) return;
      const t = drag.t;
      if (drag.on) { grid.insertBefore(t, drag.slot); drag.slot.remove(); t.classList.remove('lift'); t.style.cssText = ''; renumber(); }
      drag = null;
    };
    grid.addEventListener('pointerup', drop); grid.addEventListener('pointercancel', drop);
    document.getElementById('tvDone').onclick = async e => {
      const order = tiles().map(t => t.dataset.k), b = e.currentTarget;
      b.disabled = true;
      try {
        const r = await api('/api/next/today-view', { order });
        if (S.home && S.home.profile) S.home.profile.today_order = r.today_order;
        location.hash = '#/';
      } catch (err) { b.disabled = false; toast(err.message); }
    };
  }
