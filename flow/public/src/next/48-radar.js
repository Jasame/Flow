  /* ---------- ability radar: six skills against the learner's own goals, and what moved ---------- */
  const DIM_TEST = { vocab: '#/vocab/test', grammar: '#/placement', reading: '#/radar/test/reading', listening: '#/radar/test/listening', speaking: '#/radar/test/speaking', writing: '#/radar/test/writing' };
  const CONF = { high: '测评', medium: '估计', low: '粗略估计' };  // i18n: keep (the Chinese line only; the English is radarWhen)
  // 全英文界面: where a skill's score comes from and when ("Estimate · tested Nov 22")
  const radarWhen = d => !d.assessed ? (d.confidence === 'low' ? 'rough estimate from practice' : 'estimate from practice')
    : (d.confidence === 'high' ? '' : 'estimate · ') + 'tested ' + dayMonth(new Date(d.assessed * 1000));
  const zhDate = t => new Date(t * 1000).toLocaleDateString('zh-CN');
  // The radar as one part (B9, 2026-11-26; the user: 没测过雷达图就显示 0，点雷达图上面的字就可以对这个模块进行测试): the web is
  // three soft fills, no hairlines; the learner's shape is in the theme colour; the six names around it are links, and a tap on a name
  // starts that skill's check (DIM_TEST). Nothing measured yet: a dot at the centre (all 0) and every name says 去测.
  // A skill with no score last time keeps today's place in the dashed outline (no spike to the centre).
  // opts.prev: last time's scores by id, drawn as a dashed outline. The names sit by percentages, so the part scales with its box.
  function radarChart(dims, opts) {
    const o = opts || {}, W = 320, H = 300, CX = 160, CY = 150, R = 92, n = dims.length;
    const at = (k, r) => { const a = -Math.PI / 2 + k * 2 * Math.PI / n; return [CX + r * Math.cos(a), CY + r * Math.sin(a)]; };
    const ring = r => dims.map((d, k) => at(k, r).map(x => x.toFixed(1)).join(',')).join(' ');
    const shape = vals => vals.map((v, k) => at(k, R * Math.max(0, Math.min(100, v == null ? 0 : v)) / 100).map(x => x.toFixed(1)).join(',')).join(' ');
    const any = dims.some(d => d.score != null);
    // a dot on each skill that has a score: with one or two of the six, the shape alone is only a spoke
    const dots = dims.map((d, k) => { if (d.score == null) return ''; const q = at(k, R * Math.max(0, Math.min(100, d.score)) / 100); return `<circle class="dt" cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="3.2"/>`; }).join('');
    // where each name sits is in 89-radar.css (.rdr-ax.k0 … .k5): the page's rules allow no style attribute in markup
    const names = dims.map((d, k) => {
      const has = d.score != null;
      const say = !has ? zhEn('还没测，点一下去测', 'not tested yet. Tap to test')
        : d.assessed ? zhEn(d.score + ' 分，点一下' + (d.due ? '再测' : '重测'), d.score + ' points. Tap to test again')  // i18n: keep (inside zhEn)
          : zhEn('按平时练习估计 ' + d.score + ' 分，点一下去测', 'about ' + d.score + ' points from practice. Tap to test');  // i18n: keep (inside zhEn)
      return `<a class="rdr-ax k${k}" href="${DIM_TEST[d.id]}" data-tap="radar-name" aria-label="${esc(zhEn(`${d.label}，${say}`, `${enText(d.label)}, ${say}`))}">${esc(d.label)}<small${has ? '' : ' class="go"'}>${has ? d.score : '去测'}</small></a>`;
    }).join('');
    const all = zhEn(`能力雷达：${dims.map(d => d.label + (d.score == null ? '还没测' : ' ' + d.score + ' 分')).join('，')}`,  // i18n: keep (inside zhEn)
      `Skills radar: ${dims.map(d => enText(d.label) + (d.score == null ? ' not tested' : ' ' + d.score)).join(', ')}`);
    return `<div class="rdr" role="group" aria-label="${all}">
      <svg viewBox="0 0 ${W} ${H}" aria-hidden="true"><polygon class="w1" points="${ring(R)}"/><polygon class="w2" points="${ring(R * 2 / 3)}"/><polygon class="w1" points="${ring(R / 3)}"/>
      ${o.prev ? `<polygon class="prev" points="${shape(dims.map(d => o.prev[d.id] == null ? d.score : o.prev[d.id]))}"/>` : ''}
      <g class="cur">${any ? `<polygon class="area" points="${shape(dims.map(d => d.score))}"/>${dots}` : `<circle class="zero" cx="${CX}" cy="${CY}" r="4"/>`}</g></svg>${names}</div>`;
  }
  function spark(vals) {
    const xs = vals.filter(v => v != null); if (xs.length < 2) return '';
    const pts = vals.map((v, k) => v == null ? null : `${(k / (vals.length - 1) * 60).toFixed(1)},${(18 - v / 100 * 16).toFixed(1)}`).filter(Boolean).join(' ');
    return `<svg class="spark" viewBox="0 0 60 20" aria-hidden="true"><polyline points="${pts}"/></svg>`;
  }
  // 路径 (路径 × 场景 第一期 2d; the user, 2026-12-01): under the radar, the learner's route (four stages) and the stage they
  // are in with its milestones. Every milestone is counted by the server from what was really done and opens where it
  // is practised (能点的就有内容); a stage whose practice is not written yet is named in grey and opens nothing. Nothing
  // at all when the switch is off or the learner has not said who they are. Wording is D2's: a practice route by 语流.
  function pathHTML(p) {
    const now = p.stages.find(s => s.state === 'now'), behind = p.shown && p.shown !== p.stage;
    return `<section class="card flat path-card"><div class="row between"><h2>${esc(p.title)}</h2><button class="path-pick" type="button" id="pathPick" data-tap="path-pick">换一段 ›</button></div>
        <ol class="path-stages">${p.stages.map(s => `<li class="${s.state}"><i aria-hidden="true"></i><span><b>${esc(s.title)}</b>${s.state === 'now' ? '<em>现在</em>' : ''}${s.sub ? `<small>${esc(s.sub)}</small>` : ''}</span><span class="sr-only">${s.state === 'done' ? '已完成' : s.state === 'later' ? '还没到' : ''}</span></li>`).join('')}</ol></section>
      ${p.milestones.length ? `<section class="card flat path-ms"><div class="row between"><h2>${behind ? '先把前面这一段补齐' : '这一段的里程碑'}</h2><span class="tiny muted num">${p.done} / ${p.total}</span></div>
        ${behind ? `<p class="tiny muted path-wait">${zhEn(`「${esc(now.title)}」的练习还在准备，先做「${esc(p.shown_title)}」的。`, `Practice for “${esc(now.title)}” is being written. Do “${esc(p.shown_title)}” first.`)}</p>` : ''}
        ${p.milestones.map(m => `<a class="path-row${m.done ? ' done' : ''}" href="${esc(m.open)}" data-tap="path-milestone"><i aria-hidden="true"></i><span class="t">${esc(m.title)}</span><span class="r num">${m.done ? '做到了' : `${m.n} / ${m.total}`}</span></a>`).join('')}
        <p class="tiny muted path-note">${esc(p.note)}</p></section>` : `<p class="tiny muted path-wait">${zhEn(`「${esc(now.title)}」的练习还在准备。`, `Practice for “${esc(now.title)}” is being written.`)}</p>`}`;
  }
  function pathBlock(slot, p) {
    if (!slot) return;
    const draw = () => {
      slot.innerHTML = pathHTML(p);
      slot.querySelector('#pathPick').onclick = () => openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">你现在在哪一段？</h2>
        <p class="small muted">学过的都跟着你，换一段只是换接下来先练什么。</p>
        <div class="path-opts">${p.stages.map(s => `<button class="btn${s.key === p.stage ? ' on' : ''}" type="button" data-stage="${esc(s.key)}" aria-pressed="${s.key === p.stage}">${esc(s.title)}</button>`).join('')}</div>
        ${p.stage_source === 'picked' ? `<button class="btn ghost block" type="button" data-stage="">${p.auto === 'grade' ? '按年级来' : '按默认的来'}</button>` : ''}
        <button class="btn ghost block" type="button" data-close>不换</button><p class="tiny" id="pathErr" role="alert"></p></div>`, card => {
        card.querySelectorAll('[data-stage]').forEach(b => b.onclick = async () => {
          card.querySelectorAll('button').forEach(x => { x.disabled = true; });
          // the sheet may have been closed (or another opened) while the request was out: only this one is touched
          const mine = () => card.isConnected && !!card.querySelector('#pathErr');
          try { p = await api('/api/next/path', { stage: b.dataset.stage || null }); if (mine()) closeSheet(); if (slot.isConnected) draw(); }
          catch (e) { if (mine()) { card.querySelectorAll('button').forEach(x => { x.disabled = false; }); card.querySelector('#pathErr').textContent = e.message; } else toast(e.message); }
        });
      });
    };
    draw();
  }
  // 第一期 (loop.md P3 ②; ability_radar.change): +N / −N only past the threshold with two tests or more, else 和上次差不多
  function radarMove(d, delta) {
    if (d.change === 'same') return '<span class="tiny muted">和上次差不多</span>';
    return d.change ? `<span class="${d.change}">${delta > 0 ? '+' : ''}${delta}</span>` : '';
  }
  // 能力 on a tablet (the user's tablet design, 2026-12-09; 99-zz-tablet-b5.css): sideways the radar and three figures on the
  // left; on the right the six skills a row each (the bar, a line on it where the goal is, the level, when it was last
  // tested, 去测 / 重测), how each moved since last time, and the page's one solid button: the check of the skill furthest
  // from its goal. Upright the radar and the figures side by side on top, the same blocks under them. A phone and a
  // computer show none of it (.rd-stats and .rd-right are drawn only inside the tablet queries) and keep 每一项 below.
  const RADAR_MIN = { vocab: 3, grammar: 5, reading: 6, listening: 8, speaking: 3, writing: 10 };  // minutes a check takes
  // What may be said of the gap (ability_radar.gap_say): 'name' it is furthest from the goal (all: of all six skills, not
  // only of those with a score), 'do' what to practise and no more (another skill has the same score), 'test' a check first
  // (grammar scored by practice alone says how many points were done, not a level); null: nothing.
  function radarGap(r) {
    const s = 'gap_say' in r ? r.gap_say : r.gap ? { say: 'name', skill: r.gap, all: true } : null, d = s && r.dims.find(x => x.id === s.skill);  // an answer kept from before has r.gap alone
    return d ? Object.assign({}, d, { say: s.say, all: s.all }) : null;
  }
  const ofScored = gap => (gap.all ? '' : '有分数的几项里，');
  const testFirst = gap => `${gap.label}要先测一测，才知道离目标多远（约 ${RADAR_MIN[gap.id]} 分钟）。`;
  function radarStats(r, tested) {
    const p = (S.home && S.home.profile) || {}, gap = radarGap(r);
    const cell = (k, v) => `<div class="rd-stat"><span>${k}</span><b>${v}</b></div>`;
    return `<div class="rd-stats">${cell('现在大约', p.level && !levelUntested(p) ? esc(p.level) : '还没测')}${cell('测过', `${tested} / ${r.dims.length}`)}${cell(!gap || gap.say === 'name' ? '最该补' : gap.say === 'do' ? '先练' : '先测', gap ? esc(gap.label) : '—')}</div>`;
  }
  function radarSide(r, head, goText) {
    const gap = radarGap(r);
    const rows = r.dims.map(d => `<div class="rd-row"><b class="rd-n">${esc(d.label)}</b>
        <span class="vbar rd-bar${d.score == null ? ' none' : ''}" role="img" aria-label="${esc(d.score == null ? zhEn('还没有数据') : zhEn(`${d.score} 分，目标 ${d.goal}`, `${d.score} points, goal ${d.goal}`))}"><i data-w="${d.score == null ? 0 : d.score}"></i></span>
        <b class="rd-lv">${d.score == null ? '—' : esc(d.level)}</b>
        <span class="rd-when">${d.assessed ? dayMonth(new Date(d.assessed * 1000)) : d.score == null ? '还没测' : '平时练习'}</span>
        <a class="rd-go" href="${DIM_TEST[d.id]}" data-tap="radar-name">${!d.assessed ? '去测' : d.due ? zhEn('该测了', 'Retest now') : '重测'}</a></div>`).join('');
    const moved = r.dims.some(d => d.score != null && d.prev_score != null);
    const move = d => { const delta = d.score != null && d.prev_score != null ? d.score - d.prev_score : null;
      return d.change === 'same' ? '<span class="tiny">差不多</span>' : 'change' in d ? radarMove(d, delta) || '—' : delta ? `<span class="${delta > 0 ? 'up' : 'down'}">${delta > 0 ? '+' : ''}${delta}</span>` : delta === 0 ? '0' : '—'; };
    return `<div class="rd-right"><section class="rd-card rd-six" aria-labelledby="rdSixH"><div class="rd-h"><h2 id="rdSixH">六项</h2><a class="radar-goals" href="#/radar/goals" data-tap="radar-goals">调整目标 ›</a></div>${rows}</section>
      ${moved ? `<section class="rd-card rd-moves" aria-labelledby="rdMoveH"><h2 class="rd-k" id="rdMoveH">和上次比</h2><div class="rd-mv">${r.dims.map(d => `<div><span>${esc(d.label)}</span><b>${move(d)}</b></div>`).join('')}</div></section>` : ''}
      <section class="rd-card rd-next">${gap && gap.say === 'test' ? `<a class="rd-next-t" href="${DIM_TEST[gap.id]}"><b>先测${esc(gap.label)}</b><span>测过才知道离目标多远</span></a>`
        : gap ? `<a class="rd-next-t" href="${gap.href}"><b>${gap.say === 'do' ? '先练' : '先补'}${esc(gap.label)}</b>${gap.say === 'do' ? '' : `<span>${ofScored(gap)}离目标最远</span>`}<span class="rd-tip">${esc(gap.tip)}</span></a>`
        : `<div class="rd-next-t"><b>${head}</b><span>每项 3–8 分钟，可以分几次测。</span></div>`}
        <a class="rd-btn" href="${gap ? DIM_TEST[gap.id] : '#/radar/test'}" data-tap="radar-go">${gap ? `去测${esc(gap.label)} · 约 ${RADAR_MIN[gap.id]} 分钟` : goText}</a></section></div>`;
  }
  async function radarView() {
    if (!S.user) return needLogin('登录后可以设定目标、做能力测评，看到自己每一项离目标还差多少。');
    // the route (第一期) is asked for with the radar and drawn with it, so nothing below jumps down a moment later
    const got = await Promise.all([api('/api/next/radar'), phase1On() ? api('/api/next/path').catch(() => null) : null]);
    const r = got[0], route = got[1] && got[1].path ? got[1] : null;
    const prev = r.before ? (r.history.find(h => h.created === r.before) || {}).scores : null;
    const known = r.dims.filter(d => d.score != null), gap = radarGap(r);
    // One screen first (the user: 一个屏幕能展示的内容就展示掉): the title, the radar with its six names, the one green
    // button. What the page also had (goals, each skill's detail, the estimate from practice) comes below, nothing dropped.
    // 测过 means a check was done (d.assessed); a score can also be an estimate from practice, and the line in the card says so
    const tested = r.dims.filter(d => d.assessed).length, left = r.dims.length - tested, guessed = known.some(d => !d.assessed);
    const head = !tested ? '还没测过' : left ? `测过 ${tested} 项，还差 ${left} 项` : r.due.length ? `有 ${r.due.length} 项该重测了` : '六项都测过了';
    const goText = !tested ? '六项都测一遍' : left ? `测剩下的 ${left} 项` : '再测一次';
    // .rd-left: a wrapper only a tablet lays out (display:contents everywhere else, so a phone's page is as it was)
    view.innerHTML = `<div class="stack radar-page"><div class="rd-left"><div><h1 class="h1">能力雷达</h1><p class="muted small" id="radarHead">${head} · 点一项的名字，测这一项</p></div>
      <section class="card flat radar-card">${radarChart(r.dims, { prev })}
        <p class="tiny muted radar-key">${zhEn(`外圈是你定的目标${guessed ? '，没测的先按平时练习估计' : ''}${prev ? '，虚线是上次' : ''}`,
          `Outer ring: your goal${guessed ? '. Untested: from practice' : ''}${prev ? '. Dashed: last time' : ''}`)}</p></section>${radarStats(r, tested)}</div>
      <a class="btn primary block radar-go" id="radarGo" href="#/radar/test" data-tap="radar-go">${goText}</a>
      <p class="tiny muted radar-note">每项 3–8 分钟，可以分几次测。</p>
      ${radarSide(r, head, goText)}
      <div id="pathSlot">${route ? pathHTML(route) : ''}</div>
      ${r.goals_chosen ? '' : `<a class="card flat place-cta" href="#/radar/goals"><b>先定一个目标</b><span class="small muted">${phase1On() ? '每一项想到什么水平？现在先按你开局选的目标和路线阶段来算，可以随时改。' : '每一项想到什么水平？现在先按比你的水平高一级来算，可以随时改。'}</span></a>`}
      <section class="card flat radar-each"><div class="row between"><h2>每一项</h2><a class="radar-goals" href="#/radar/goals" data-tap="radar-goals">调整目标 ›</a></div>${r.dims.map((d, k) => { const delta = d.score != null && d.prev_score != null ? d.score - d.prev_score : null;
        return `<div class="rdim pop-in" data-k="${k}"><div class="row between"><b>${esc(d.label)}</b><span class="tiny muted">目标 ${esc(d.goal)}</span></div>
          ${d.score == null ? `<div class="small muted">还没有数据 · <a class="link" href="${DIM_TEST[d.id]}">测一测</a></div>` : `
          <div class="rbar"><span class="vbar"><i data-w="${d.score}"></i></span><b class="num">${d.score}</b>${'change' in d ? radarMove(d, delta) : delta ? `<span class="${delta > 0 ? 'up' : 'down'}">${delta > 0 ? '+' : ''}${delta}</span>` : ''}${spark(r.history.map(h => h.scores[d.id]))}</div>
          <div class="tiny muted">${zhEn(`现在约 ${esc(d.level)} · ${CONF[d.confidence] || ''}${d.assessed ? '（' + zhDate(d.assessed) + ' 测评）' : '（来自平时练习）'}`, `Now about ${esc(d.level)} · ${radarWhen(d)}`)}${d.ai ? zhEn(' · AI 单次估计', ' · one AI estimate') : ''}
            · <a class="link" href="${DIM_TEST[d.id]}">${!d.assessed ? '去测' : d.due ? zhEn('该测了', 'Retest now') : '重测'}</a>${gap && gap.id === d.id && gap.say !== 'test' ? `<a class="link rgap" href="${d.href}">${gap.say === 'do' ? '' : '差距最大：'}${esc(d.tip)}</a>` : ''}</div>`}</div>`; }).join('')}
        ${gap && gap.say !== 'do' ? `<p class="small muted radar-gap">${gap.say === 'test' ? esc(testFirst(gap)) : `${ofScored(gap)}${esc(gap.label)}离目标最远，每天的计划会多安排这方面的练习。`}</p>` : ''}</section>
      <p class="muted small radar-about">${esc(r.note)}</p>
      <details class="card flat fold" id="abFold"><summary><b>按平时练习估计</b><span class="tiny muted">近 45 天 · 8 项，含翻译和发音</span></summary><div id="abSlot"><p class="muted small"><span class="spin"></span></p></div></details></div>`;
    document.body.classList.add('wide-radar');  // a tablet's two columns (99-zz-tablet-b5.css); route() takes it off again (clearWide)
    view.querySelectorAll('.pop-in').forEach(el => el.style.setProperty('--d', Number(el.dataset.k) * 60 + 'ms'));
    if (route) pathBlock(document.getElementById('pathSlot'), route);  // 路径 (第一期, the 内测版 only): the route and this stage's milestones, under the first screen
    // What used to be the 能力画像 card on 我的: loaded when it is opened.
    const fold = document.getElementById('abFold');
    fold.addEventListener('toggle', () => {
      if (!fold.open || fold.dataset.done) return;
      fold.dataset.done = '1';
      api('/api/next/ability').then(ab => {
        const slot = document.getElementById('abSlot'); if (!slot) return;
        slot.innerHTML = abilityHTML(ab);
        requestAnimationFrame(() => requestAnimationFrame(() => slot.querySelectorAll('.vbar i').forEach(i => { i.style.width = i.dataset.w + '%'; })));
      }).catch(e => { const slot = document.getElementById('abSlot'); if (slot) slot.innerHTML = `<p class="muted small">${esc(e.message)}</p>`; delete fold.dataset.done; });
    });
    requestAnimationFrame(() => requestAnimationFrame(() => { view.querySelectorAll('.vbar i').forEach(i => { i.style.width = i.dataset.w + '%'; }); const g = view.querySelector('.rdr .cur'); if (g) g.classList.add('on'); }));
  }
  async function radarGoals() {
    if (!S.user) return needLogin('登录后可以设定目标。');
    const r = await api('/api/next/radar'), g = { ...r.goals }, LV = { A2: '入门', B1: '中级', B2: '中高级', C1: '高级' };
    const draw = () => {
      view.innerHTML = `<div class="stack"><div><a class="link small" href="#/radar">← 能力雷达</a></div><div><span class="kicker">设定目标</span><h1 class="h1">每一项想到什么水平？</h1>
          <p class="muted small">目标就是雷达图上的 100 分。可以每项不一样，比如“口语到 B1，阅读到 B2”。</p></div>
        <div class="row"><span class="small muted">全部设为</span>${r.goal_levels.map(l => `<button class="chip" data-all="${l}">${l}</button>`).join('')}</div>
        ${r.dims.map(d => `<div class="stack-s goal-row"><b>${esc(d.label)}</b><div class="chips">${r.goal_levels.map(l => `<button class="chip" data-d="${d.id}" data-l="${l}" aria-pressed="${g[d.id] === l}">${l} ${zhEn(LV[l])}</button>`).join('')}</div></div>`).join('')}
        <button class="btn primary block" id="gSave">保存目标</button></div>`;
      view.querySelectorAll('[data-d]').forEach(b => b.onclick = () => { g[b.dataset.d] = b.dataset.l; draw(); });
      view.querySelectorAll('[data-all]').forEach(b => b.onclick = () => { r.dims.forEach(d => { g[d.id] = b.dataset.all; }); draw(); });
      document.getElementById('gSave').onclick = async e => { e.currentTarget.disabled = true; try { await api('/api/next/radar/goals', { goals: g }); toast('目标已保存'); location.hash = '#/radar'; } catch (x) { toast(x.message); e.currentTarget.disabled = false; } };
    };
    draw();
  }
  async function radarTests() {
    if (!S.user) return needLogin('登录后可以做能力测评。');
    const r = await api('/api/next/radar');
    const MIN = RADAR_MIN;
    view.innerHTML = `<div class="stack"><div><a class="link small" href="#/radar">← 能力雷达</a></div><div><span class="kicker">能力测评</span><h1 class="h1">选一项，测 3–10 分钟</h1>
        <p class="muted small">不用一次测完。建议每 4 周测一轮，雷达图会把两次的变化画出来。</p></div>
      <div class="plist">${r.dims.map(d => `<a class="nrow ${d.due ? 'st st-untouched' : 'st st-solid'}" href="${DIM_TEST[d.id]}"><i class="dot" aria-hidden="true"></i>
        <span class="t"><b>${esc(d.label)}</b><span class="tiny muted">约 ${MIN[d.id]} 分钟 · ${d.assessed ? zhEn('上次 ' + zhDate(d.assessed), 'last ' + dayMonth(new Date(d.assessed * 1000))) : '还没测过'}${d.due ? ' · 该测了' : ''}</span></span><span></span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div>
      <p class="tiny muted">词汇用「测词汇量」，语法用起点小测；阅读和听力各有 2–3 段短文；口语录一段回答、写作写一小段，由 AI 按 CEFR 描述评分。</p></div>`;
  }
  async function assessComprehension(kind) {
    if (!S.user) return needLogin('登录后可以做能力测评。');
    const t = await api('/api/next/assess/test?kind=' + kind), answers = [];
    let k = 0, plays = 0;
    const name = kind === 'reading' ? '阅读' : '听力';
    // 测评能改难度、也要测得准 (第一期, the 内测版: t.adaptive): one text at a time, four questions; the server picks the next
    // text's level from the answers so far (ability_radar.comprehension_next), two or three texts in all
    const step = () => t.adaptive ? `第 ${k + 1} 段，最多 ${t.max} 段` : `第 ${k + 1} / ${t.passages.length} 段`;
    const last = () => k + 1 >= (t.adaptive ? t.max : t.passages.length);
    const submit = async () => {
      const btn = document.getElementById('aNext'); if (btn) btn.disabled = true;
      let r; try { r = await api('/api/next/assess/comprehension', { kind, answers }); } catch (e) { if (btn) btn.disabled = false; toast(e.message); return; }
      assessResult(name, r.recorded, `<div class="stack-s">${Object.entries(r.levels).map(([lv, x]) => `<div class="row between small"><span>${zhEn(`${lv} 难度`, `${lv} level`)}</span><span>${x.right} / ${x.of}</span></div>`).join('')}</div>`, r.use_level);
    };
    const show = () => {
      const p = t.passages[k]; plays = 0;
      // a title for a screen reader (the page has no visible one: the passage's own heading, or none for 听力; B8 audit)
      view.innerHTML = `<div class="stack"><h1 class="sr-only">${name}测评</h1><div class="row between"><span class="kicker">${name}测评 · ${step()}</span><span class="pill">${esc(p.level)}</span></div>
        ${kind === 'reading' ? `<h2 class="h2">${esc(p.title)} ${aiTag()}</h2><div class="exam-passage">${esc(p.body)}</div>` :
          `<p class="small muted">${p.questions.length === 4 ? '听一段录音，然后回答四道题。最多听两遍，听的时候看不到原文。' : '听一段录音，然后回答两道题。最多听两遍，听的时候看不到原文。'} ${aiTag()} ${aiVoiceNote('录音由 AI 合成', 'span')}</p><button class="btn primary block" id="aPlay">▶ 播放录音</button><p class="tiny muted" id="aNote" role="status" hidden></p><p class="tiny muted" id="aPlays"></p>`}
        <div id="aQs" ${kind === 'listening' ? 'hidden' : ''}>${p.questions.map(q => `<div class="q gq" data-i="${q.i}"><div class="prompt">${esc(q.prompt)}</div>
          ${optionOrder(p.pack + ':' + q.i, q.options.length).map((j, pos) => `<button class="ans" data-o="${j}"><span class="k">${'ABCD'[pos]}</span><span>${esc(q.options[j])}</span></button>`).join('')}</div>`).join('')}
          <button class="btn primary block" id="aNext" disabled>${last() ? '交卷，看结果' : '下一段'}</button></div></div>`;
      const chosen = {};
      view.querySelectorAll('.gq').forEach(box => box.querySelectorAll('.ans').forEach(b => b.onclick = () => {
        box.querySelectorAll('.ans').forEach(x => x.classList.toggle('chosen', x === b)); chosen[box.dataset.i] = Number(b.dataset.o);
        document.getElementById('aNext').disabled = Object.keys(chosen).length < p.questions.length;
      }));
      const play = document.getElementById('aPlay');
      // The recording is loaded before the tap, so the tap itself starts the sound (WeChat's browser allows only that).
      const voices = p.audio.voices || [];
      const loading = voices.length ? NAR.load(p.pack, voices.includes(S.voice) ? S.voice : voices[0], p.audio.version) : Promise.resolve(false);
      let loaded = null; loading.then(ok => { loaded = ok; });
      if (play) play.onclick = async () => {
        if (plays >= 2) return; plays++; play.disabled = true; play.textContent = '正在播放…';
        let over = false;
        const done = () => {
          if (over || !play.isConnected) return; over = true;
          play.disabled = plays >= 2; play.textContent = plays >= 2 ? '已经听了两遍' : '▶ 再听一遍'; document.getElementById('aQs').hidden = false; document.getElementById('aPlays').textContent = `已听 ${plays} / 2 遍`;
        };
        if (loaded === true || (loaded === null && await loading)) { NAR.play(0, null, null, done); return; }
        // No recording: the server's natural voice, sentence by sentence (the first is ready in a moment, not the whole
        // passage at once), never the browser voice unless the server cannot say it, and then the reason is shown.
        // Nothing is kept (key ''): a check is heard from the start. ✕ on the player counts as a play heard.
        const note = document.getElementById('aNote');
        LONG.start({ key: '', texts: splitSentences(p.body.replace(/^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+/gm, '')), nm: null, pack: p.pack, title: '能力测评 · 听力',
          onState: (state, i, why) => { if (note.isConnected) { note.textContent = why || ''; note.hidden = !why; } if (state === 'idle') done(); },
          onDone: done }, 0);
      };
      document.getElementById('aNext').onclick = async () => {
        NAR.stop(); TTS.stop(); LONG.stop();
        const mine = p.questions.map(q => ({ pack: p.pack, i: q.i, choice: chosen[q.i] }));
        if (t.adaptive && !last()) {  // this text's answers are kept only once the next text has come (a retry sends them once)
          const btn = document.getElementById('aNext'); btn.disabled = true;
          let n; try { n = await api('/api/next/assess/next', { kind, answers: answers.concat(mine) }); } catch (e) { btn.disabled = false; toast(e.message); return; }
          mine.forEach(a => answers.push(a)); p.kept = true;
          if (!n.done && n.passage) { t.passages.push(n.passage); k++; window.scrollTo(0, 0); show(); return; }
          submit(); return;
        }
        if (!p.kept) { mine.forEach(a => answers.push(a)); p.kept = true; }  // once, however often 交卷 is tapped after an error
        if (++k < t.passages.length) { window.scrollTo(0, 0); show(); return; }
        submit();
      };
    };
    if (!t.passages.length) { view.innerHTML = '<div class="empty"><p>暂时没有合适的测评材料。</p><a class="btn" href="#/radar/test">返回</a></div>'; return; }
    show();
  }
  async function assessJudged(kind) {
    if (!S.user) return needLogin('登录后可以做能力测评。');
    const owner = snapOwner(), at = location.hash, turn = routeTurn;
    const current = () => owner === snapOwner() && at === location.hash && turn === routeTurn;
    const t = await api('/api/next/assess/task?kind=' + kind), name = kind === 'speaking' ? '口语' : '写作';
    if (!current()) return;
    view.innerHTML = `<div class="stack"><div><a class="link small" href="#/radar/test">← 能力测评</a></div>
      <div><span class="kicker">${name}测评 · ${esc(t.level)}</span><h1 class="h1">${esc(t.question)}</h1><p class="small">${esc(t.task)}</p><p class="tiny muted">${zhEn(`${esc(t.limit)}。AI 按 CEFR 描述从四个方面评分，不看话题难易${kind === 'speaking' ? '，口音不扣分' : ''}。`,
        `${esc(t.limit)}. AI scores 4 areas using the CEFR descriptions. Topic difficulty does not count${kind === 'speaking' ? ', and your accent loses no points' : ''}.`)}</p></div>
      ${kind === 'speaking' ? `<div class="row center">${recBtn('aMic', '开始回答', true)}<span class="small" id="aState">点录音键开始说，说完再点一下结束</span></div>` :
        `<textarea id="aText" data-draft="assess-${kind}-${draftHash(t.question)}" aria-label="你的英文回答" rows="9" lang="en" placeholder="用英文写……" autocapitalize="sentences" spellcheck="false"></textarea><div class="row between"><span class="tiny muted" id="aCount">0 词</span><button class="btn primary" id="aGo">提交</button></div>`}
      <div id="aOut"></div></div>`;
    const out = document.getElementById('aOut'), ta = document.getElementById('aText');
    const button = document.getElementById(kind === 'speaking' ? 'aMic' : 'aGo');
    const active = () => current() && out.isConnected;
    const send = async body => {
      if (!active() || button.disabled) return;
      const clearSent = ta && submittedDraft(ta);
      button.disabled = true;
      out.innerHTML = '<p class="loading"><span class="spin"></span> AI 正在评估…</p>';
      try {
        const x = (await api('/api/next/assess/' + kind, { question: t.question, request_id: sameRid('as', [kind, t.question, body]), ...body })).result;
        if (!active()) return;
        const edited = ta && ta.value !== body.text;
        if (clearSent) clearSent();
        const DIMN = kind === 'speaking' ? { fluency: '流利度', accuracy: '准确度', range: '词汇句式', pronunciation: '发音清晰度' } : { content: '内容切题', organization: '结构衔接', accuracy: '语言准确', range: '词汇句式' };
        assessResult(name, x.recorded, `${aiScoreNote('评分和建议由 AI 估计，仅供参考')}${x.transcript ? `<div class="small"><span class="muted">AI 听到的：</span><span translate="no">${esc(x.transcript)}</span></div>` : ''}
          <div class="ab-list">${Object.entries(x.scores).map(([k2, v]) => `<div class="ab"><span class="nm">${DIMN[k2] || k2}</span><span class="vbar"><i data-w="${v * 20}"></i></span><span class="lv">${v} / 5</span></div>`).join('')}</div>
          <div class="stack" data-ex-block><div class="stack-s">${x.strength ? `<div class="small"><span class="ok">做得好：</span><span data-ex>${esc(x.strength)}</span></div>` : ''}${(x.next || []).map(s => `<div class="small">· <span data-ex>${esc(s)}</span></div>`).join('')}</div>
          ${(x.fixes || []).length ? `<div class="stack-s"><div class="small muted">改过的地方</div>${x.fixes.map(f => `<div class="small"><span lang="en">${f.from && f.from !== '—' ? `<del>${esc(f.from)}</del> → ` : ''}<b>${esc(f.to)}</b></span>${f.why && f.why !== '—' ? ` <span class="muted" data-ex>${esc(f.why)}</span>` : ''}</div>`).join('')}</div>` : ''}</div>`, null, edited ? out : view);
        if (edited) toast(zhEn('下方是上一稿的测评结果，新修改还未提交。', 'The result below is for the previous draft. Your edits haven’t been submitted.'));
      } catch (e) { if (active()) { out.innerHTML = ''; toast(e.message); } }
      finally { if (active()) button.disabled = false; }
    };
    if (kind === 'speaking') {
      const mic = document.getElementById('aMic'), st = document.getElementById('aState');
      mic.onclick = () => { st.textContent = MIC.busy() ? '' : '正在录音，说完再点一下'; MIC.toggle(mic, 75, async blob => {
        st.textContent = ''; let audio;
        try { audio = await MIC.payload(blob); } catch (e) { if (active()) toast(e.message); return; }  // too long: said, not lost silently
        send({ audio });
      }); };
    } else {
      const cnt = document.getElementById('aCount');
      ta.oninput = () => { cnt.textContent = (ta.value.match(/[A-Za-z]+(?:'[A-Za-z]+)?/g) || []).length + ' 词'; };
      button.onclick = () => send({ text: ta.value });
    }
  }
  // use: {level, now} when the check is a band or more from the level the texts are picked at (第一期, loop.md P1 ①)
  function assessResult(name, rec, detail, use, target = view) {
    target.innerHTML = `<div class="stack"><div class="done-burst" aria-hidden="true">${doneRing}</div>
      <div class="tc"><span class="kicker">${esc(name)}测评结果</span><h1 class="h1">${rec ? zhEn(`约 ${esc(rec.level)} · ${rec.score} 分`, `About ${esc(rec.level)} · ${rec.score} points`) : '已完成'}</h1>
        ${rec ? `<p class="small muted">${zhEn(`目标 ${esc(rec.goal)} = 100 分。这是一次测评的估计，和平时练习结合起来看更准。`, `Goal ${esc(rec.goal)} = 100 points. One test gives an estimate; together with your practice it is more accurate.`)}</p>` : ''}</div>
      ${detail}${use ? `<div class="card sunk stack-s" id="useLv"><p class="small">现在学的材料按 ${esc(use.now)} 挑。换了以后，文章、听力和每天的计划都按新的水平来。</p>
        <button class="btn primary block" id="useLvGo" type="button" data-tap="assess-use-level">用 ${esc(use.level)} 学（现在 ${esc(use.now)}）</button></div>` : ''}
      <div class="row center"><a class="btn" href="#/radar/test">测别的项目</a><a class="btn ${use ? '' : 'primary'}" href="#/radar">看雷达图</a></div></div>`;
    const go = document.getElementById('useLvGo');
    if (go) go.onclick = async () => {  // as the grammar check's 用 B2 开始学: the level, now a measured one (level_source 'placed')
      go.disabled = true;
      const cur = (S.home && S.home.profile) || {};
      try { await api('/api/next/profile', { ...cur, level: use.level, level_source: 'placed' }); } catch (e) { go.disabled = false; toast(e.message); return; }
      document.getElementById('useLv').remove(); toast(`已换成 ${use.level}`); await refreshHome().catch(() => {}); S.homeFresh = true;
    };
    requestAnimationFrame(() => requestAnimationFrame(() => view.querySelectorAll('.vbar i').forEach(i => { i.style.width = i.dataset.w + '%'; })));
    if (S.user) refreshHome().catch(() => {});
  }
