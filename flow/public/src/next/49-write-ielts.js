  /* ---------- 雅思写作练习 (雅思备考 第一期 1e, shared notes ielts/split.md; the 内测版 only: ieltsOn) ----------
     #/write/ielts lists 语流's own questions (GET /api/next/ielts/writing: B4's corpus_data/ielts_writing.json), Task 2
     and Task 1; #/write/ielts/<id> is one question: its text (a Task 1's chart drawn here from the question's own data,
     the same data the marking checks the learner's figures against), a clock that starts with the first letter typed
     (40 or 20 minutes; it only tells, it never stops the writing), a live word count, and a box with the keyboard's
     auto-correction off. The text goes to the marking that 写作批改 uses (POST /api/next/writing, type ielts2 / ielts1,
     B7): each of the four criteria as a range with why it is not a band higher, the corrected sentences as 写作批改
     shows them, and 改完再写一遍 (86-history.js). 写第二稿: the same question again with the first draft's record, the
     two estimates side by side. An estimate is always a range, said as 「AI 估计 X–Y（语流估算，不是官方成绩）」 (D2);
     too little to judge by is said so, with no number. The entry (on 写作批改) and both pages are there only when the
     questions and the marking are on this server (ready), so nothing leads to an empty page. */
  const iwSlot = (id, owner) => draftSlot('iw-clock-' + id, owner);  // the seconds used on a question's draft: kept and dropped with the drafts (08-drafts.js)
  async function iwBank() {
    if (!ieltsOn()) return null;
    if (!S.iwBank) { try { S.iwBank = await api('/api/next/ielts/writing'); } catch (e) { return null; } }
    return S.iwBank && S.iwBank.ready && S.iwBank.tasks && S.iwBank.tasks.length ? S.iwBank : null;
  }
  // an estimate is always written as a range, at least half a band wide (never one number: D2)
  // (one band given twice reads as the half band below it, as the ranges are made; at the bottom, the half band above)
  const iwBand = r => { const one = !(r[1] > r[0]), up = one && r[1] < 1.5, lo = up ? 1 : one ? r[1] - 0.5 : r[0], hi = up ? 1.5 : r[1]; return lo.toFixed(1) + '–' + hi.toFixed(1); };
  const iwRange = r => Array.isArray(r) && r.length === 2 && typeof r[0] === 'number' && typeof r[1] === 'number';
  const iwNum = v => String(Math.round(v * 1e4) / 1e4);
  // 写作批改's page offers the way in, once there is something behind it
  async function iwEntry(host) {
    const bank = await iwBank();
    if (!bank || !host || !host.isConnected) return;
    host.innerHTML = `<a class="card flat iw-entry" href="#/write/ielts" data-tap="iw-entry"><span><b>雅思写作练习</b><span class="tiny muted">Task 1、Task 2，限时写，按四项给 AI 估计的区间</span></span><span aria-hidden="true">›</span></a>`;
  }
  async function ieltsWriteList(task) {
    const at = location.hash, bank = await iwBank();
    if (location.hash !== at) return;  // moved on while the questions were fetched
    if (!bank) { location.replace('#/write'); return; }
    const has = k => bank.tasks.some(t => t.task === k), want = task || load('flow-next-iw-task');
    let cur = want === 1 && has(1) ? 1 : has(2) ? 2 : 1;
    const tabs = [[2, 'Task 2 · 议论文'], [1, 'Task 1 · 图表']].filter(([k]) => has(k)), en = uiLang() === 'en';
    view.innerHTML = `<div><a class="link small hit44" href="#/write">← 写作批改</a></div><h1 class="h1">雅思写作练习</h1>
      <span class="muted small">题目是语流自编的，题型参照雅思考试的公开说明。限时写完交给 AI，按四项给估计的区间。</span>
      ${tabs.length > 1 ? `<div class="seg iw-tabs section" role="tablist" aria-label="题型">${tabs.map(([k, l]) => `<button type="button" role="tab" data-k="${k}">${l}</button>`).join('')}</div>` : ''}
      <div class="iw-list" id="iwList"></div>${IELTS_TM}`;
    document.body.classList.add('wide-iwl');  // two columns of questions on a tablet sideways (99-zz-tablet-b4.css); route() takes it off (clearWide)
    const draw = () => {
      view.querySelectorAll('.iw-tabs button').forEach(b => b.setAttribute('aria-selected', String(+b.dataset.k === cur)));
      view.querySelector('#iwList').innerHTML = bank.tasks.filter(t => t.task === cur).map(t => `<a class="card flat iw-row" href="#/write/ielts/${encodeURIComponent(t.id)}" data-tap="iw-open">
        <span class="iw-q" lang="en">${esc(t.chart ? t.chart.title : t.prompt.split('\n')[0])}</span><span class="tiny muted">${t.topic && !en ? esc(t.topic) + ' · ' : ''}${t.chart ? { line: '折线图', bar: '柱状图', pie: '饼图', table: '表格' }[t.chart.type] + ' · ' : ''}至少 ${t.min_words} 词 · ${t.minutes} 分钟</span></a>`).join('');
    };
    view.querySelectorAll('.iw-tabs button').forEach(b => { b.onclick = () => { cur = +b.dataset.k; save('flow-next-iw-task', cur); draw(); }; });
    draw();
  }
  // A Task 1's chart from its data: lines (each its own dash as well as its colour), grouped bars, a pie, or the table
  // itself. Under a drawn chart 「看数字」 opens the same data as a table (a small screen, a screen reader).
  function iwChart(ch) {
    const n = ch.x.length, m = ch.series.length, all = [].concat.apply([], ch.series.map(s => s.values));
    const grid = `<table class="iw-table"><thead><tr><th></th>${ch.series.map(s => `<th>${esc(s.name || ch.unit)}</th>`).join('')}</tr></thead>
      <tbody>${ch.x.map((x, i) => `<tr><th>${esc(x)}</th>${ch.series.map(s => `<td>${iwNum(s.values[i])}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    const head = `<div class="iw-cap"><b lang="en">${esc(ch.title)}</b>${ch.unit ? `<span class="tiny muted" lang="en">${esc(ch.unit)}</span>` : ''}</div>`;
    const foot = '<span class="tiny muted">数据为虚构，仅供练习。</span>';
    if (ch.type === 'table') return `<div class="card flat stack-s iw-chart">${head}<div class="iw-scroll">${grid}</div>${foot}</div>`;
    const mark = i => (ch.type === 'line' ? `<svg class="iw-key ln" viewBox="0 0 26 6" aria-hidden="true"><line class="iw-ln iw-c${i}" x1="1" y1="3" x2="25" y2="3"/></svg>` : `<i class="iw-key iw-c${i % 6}" aria-hidden="true"></i>`);
    const key = names => `<div class="iw-keys" lang="en">${names.map((s, i) => `<span>${mark(i)}${esc(s)}</span>`).join('')}</div>`;
    let svg, keys;
    if (ch.type === 'pie') {
      const vals = ch.series[0].values.map(v => Math.max(0, v)), sum = vals.reduce((a, b) => a + b, 0) || 1;
      let a = -Math.PI / 2;
      svg = `<svg viewBox="0 0 200 200" class="iw-svg pie" role="img" aria-label="${esc(ch.title)}">${vals.map((v, i) => {
        const b = a + v / sum * Math.PI * 2, p = t => (100 + 90 * Math.cos(t)).toFixed(1) + ' ' + (100 + 90 * Math.sin(t)).toFixed(1);
        const d = v >= sum ? 'M100 10A90 90 0 1 1 99.9 10Z' : `M100 100L${p(a)}A90 90 0 ${b - a > Math.PI ? 1 : 0} 1 ${p(b)}Z`;
        a = b; return v ? `<path class="iw-c${i % 6}" d="${d}"><title>${esc(ch.x[i])}: ${iwNum(v)}</title></path>` : '';
      }).join('')}</svg>`;
      keys = key(ch.x.map((x, i) => `${x} ${iwNum(ch.series[0].values[i])}${ch.unit === '%' ? '%' : ''}`));
    } else {
      const W = 320, L = 38, R = 8, T = 8, band = (W - L - R) / n;
      // The names along the bottom: each under its group, on up to three lines; when they do not fit so, every other one along a
      // line graph's axis (years), and otherwise numbers, with the names listed under the chart. None is left out of a bar chart.
      const fits = (t, room) => t.length * 5.4 <= room - 4, skip = Math.ceil(n / 6);
      const wrap = t => t.split(' ').reduce((ls, w) => { const k = ls.length - 1; if (k >= 0 && fits(ls[k] + ' ' + w, band)) ls[k] += ' ' + w; else ls.push(w); return ls; }, []);
      const rows = ch.x.map(wrap), deep = Math.max.apply(null, rows.map(r => r.length));
      const how = deep <= 3 && rows.every(r => r.every(l => fits(l, band))) ? 'wrap' : ch.type === 'line' && ch.x.every(t => fits(t, band * skip)) ? 'skip' : 'num';
      const every = how === 'skip' ? skip : 1, B = 13 + 11 * (how === 'wrap' ? deep : 1), H = 166 + B;
      const name = (t, i) => (how === 'num' ? [String(i + 1)] : how === 'wrap' ? rows[i] : [t]);
      const top = Math.max.apply(null, all.concat([0])), low = Math.min.apply(null, all.concat([0]));
      const step = Math.pow(10, Math.floor(Math.log(Math.max(top - low, 1e-9)) / Math.LN10)), nice = [0.1, 0.2, 0.5, 1, 2, 5, 10].map(k => k * step);  // round steps, five lines at most
      const unit = nice.filter(k => (top - low) / k <= 5)[0] || step, hi = Math.ceil(top / unit) * unit || unit, lo = Math.floor(low / unit) * unit;
      const y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo)), ticks = [];
      for (let v = lo; v <= hi + unit / 2; v += unit) ticks.push(v);
      const xc = i => L + band * (i + 0.5);
      const axes = ticks.map(v => `<line class="iw-grid" x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/><text class="iw-tick" x="${L - 5}" y="${(y(v) + 3.5).toFixed(1)}" text-anchor="end">${iwNum(v)}</text>`).join('')
        + ch.x.map((x, i) => i % every ? '' : `<text class="iw-tick" y="${H - B + 15}" text-anchor="middle">${name(x, i).map((t, k) => `<tspan x="${xc(i).toFixed(1)}" dy="${k ? 11 : 0}">${esc(t)}</tspan>`).join('')}</text>`).join('');
      const marks = ch.type === 'line'
        ? ch.series.map((s, k) => `<polyline class="iw-ln iw-c${k}" points="${s.values.map((v, i) => xc(i).toFixed(1) + ',' + y(v).toFixed(1)).join(' ')}"/>`).join('')
          + ch.series.map((s, k) => s.values.map((v, i) => `<circle class="iw-c${k}" cx="${xc(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="4"><title>${esc((s.name ? s.name + ', ' : '') + ch.x[i])}: ${iwNum(v)}</title></circle>`).join('')).join('')
        : ch.series.map((s, k) => s.values.map((v, i) => {
          const w = band * 0.76 / m, x0 = L + band * i + band * 0.12 + w * k, y0 = y(Math.max(v, 0)), h = Math.abs(y(v) - y(0));
          return `<rect class="iw-c${k}" rx="2" x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${Math.max(w, 2).toFixed(1)}" height="${h.toFixed(1)}"><title>${esc((s.name ? s.name + ', ' : '') + ch.x[i])}: ${iwNum(v)}</title></rect>`;
        }).join('')).join('');
      svg = `<svg viewBox="0 0 ${W} ${H}" class="iw-svg" role="img" aria-label="${esc(ch.title)}">${axes}${marks}</svg>`;
      keys = (m > 1 || ch.series[0].name ? key(ch.series.map(s => s.name)) : '')
        + (how === 'num' ? `<ol class="iw-cats" lang="en">${ch.x.map(t => `<li>${esc(t)}</li>`).join('')}</ol>` : '');
    }
    return `<div class="card flat stack-s iw-chart">${head}${svg}${keys}<details class="iw-nums"><summary class="link small">看数字</summary><div class="iw-scroll">${grid}</div></details>${foot}</div>`;
  }
  // 「这类题怎么分段」 for a Task 2: the kind is read from the question's last sentence, and each kind has four fixed
  // lines (开头, 第二段, 第三段, 结尾). Shown on a tablet with the four criteria (99-zz-tablet-b4.css), until a marking.
  const IW_PLAN = [
    ['Discuss both views', /discuss both/, [
      zhEn('换个说法复述题目，点出两种看法，再用一句话说你站哪边。', 'Restate the topic, name both views, and say in one sentence which you hold.'),
      zhEn('写第一种看法：为什么有人这样想，给一个例子。', 'The first view: why people hold it, with one example.'),
      zhEn('写第二种看法，同样给理由和例子；你赞成哪边，哪边写得更足。', 'The second view the same way; give more to the side you agree with.'),
      zhEn('两边各用半句带过，再说一次你的看法。', 'Sum up both in a line and state your opinion again.')]],
    ['Advantages and disadvantages', /advantages?\b.*\bdisadvantages?|benefits and drawbacks|outweigh/, [
      zhEn('复述题目；题目问哪边更多（outweigh）时，在这里就表态。', 'Restate the topic; if it asks which side outweighs, say so here.'),
      zhEn('写好处：一到两点，每点有解释或例子。', 'The advantages: one or two, each explained or with an example.'),
      zhEn('写坏处：同样一到两点。', 'The disadvantages, the same way.'),
      zhEn('一句话总结两边；问了哪边更多，就再说一次。', 'Sum up both sides in a line; if asked which outweighs, say it again.')]],
    ['Positive or negative', /positive or (a )?negative|is (it|this) a good thing/, [
      zhEn('复述这个变化，说你认为是好事还是坏事。', 'Restate the change and say whether you think it is positive or negative.'),
      zhEn('题目问了原因，这一段写原因；没问，就写支持你判断的第一个理由。', 'If the question asks why, the reasons go here; if not, the first reason for your judgement.'),
      zhEn('写它带来的影响，说明为什么是好事（或坏事）。', 'What it leads to, and why that is good (or bad).'),
      zhEn('换个说法重申你的判断，不加新观点。', 'State your judgement again in other words; no new ideas.')]],
    ['Problems and solutions', /\bproblems?\b|\bcauses?\b|\breasons for\b|\bsolutions?\b|what can\b|what measures/, [
      zhEn('复述这个现象，预告你会写问题（或原因）和办法。', 'Restate the situation and say you will cover the problems (or causes) and what can be done.'),
      zhEn('写问题或原因：一到两点，各有解释。', 'The problems or causes: one or two, each explained.'),
      zhEn('写办法：和上一段一一对应，写清楚谁来做、怎么做。', 'The solutions, matched to the paragraph above: who does what, and how.'),
      zhEn('总结最要紧的问题和它的办法。', 'Sum up the main problem and its solution.')]],
    ['Agree or disagree', /agree or disagree|do you think|do you agree/, [
      zhEn('复述题目，直接说你同意、不同意，还是部分同意。', 'Restate the statement and say whether you agree, disagree or partly agree.'),
      zhEn('写第一个理由，解释清楚，给一个例子。', 'Your first reason, explained, with an example.'),
      zhEn('写第二个理由；部分同意的话，这一段写你不同意的那一面。', 'Your second reason; if you partly agree, the side you disagree with goes here.'),
      zhEn('换个说法重申立场，不加新观点。', 'State your position again in other words; no new ideas.')]]];
  function iwPlan(q) {
    if (q.task !== 2) return '';
    const ask = String(q.prompt).replace(/\s*(Give reasons|Support your answer)[^]*$/, '').toLowerCase(), k = IW_PLAN.filter(x => x[1].test(ask))[0];
    if (!k) return '';
    const at = [zhEn('开头', 'Opening'), zhEn('第二段', 'Paragraph 2'), zhEn('第三段', 'Paragraph 3'), zhEn('结尾', 'Closing')];
    return `<div class="card flat stack-s iw-rubric iw-rub-plan"><b>${zhEn('这类题怎么分段', 'How to lay out this kind')} · <span lang="en" translate="no">${k[0]}</span></b>${k[2].map((t, i) =>
      `<span class="iw-rub"><span>${at[i]}</span><span class="iw-rub-what">${t}</span></span>`).join('')}</div>`;
  }
  async function ieltsWriteView(id) {
    const at = location.hash, bank = await iwBank(), q = bank && bank.tasks.filter(t => t.id === id)[0];
    if (location.hash !== at) return;
    if (!q) { location.replace(bank ? '#/write/ielts' : '#/write'); return; }
    const limit = q.minutes * 60;
    view.innerHTML = `<div><a class="link small hit44" href="#/write/ielts">← 雅思写作练习</a></div>
      <span class="kicker">雅思写作练习 · Task ${q.task}</span>
      <div class="card flat iw-prompt" lang="en">${esc(q.prompt)}</div>${q.chart ? iwChart(q.chart) : ''}
      <div class="row between iw-bar"><span class="small muted" id="iwClock" role="timer"></span><span class="counter" id="iwN"></span></div>
      <textarea id="iwIn" data-draft="write-ielts-${esc(q.id)}" aria-label="你写的英文" rows="14" maxlength="4000" lang="en" spellcheck="false" autocorrect="off" autocapitalize="off" autocomplete="off" data-submit="#iwGo" placeholder="Write here…"></textarea>
      <p class="tiny muted wr-note">${writeGuestNote() || '会交给 AI 批改，也会存进你的练习记录 180 天。这个框关掉了自动纠错，拼写靠自己。'}</p>
      <div class="row between"><span class="small muted" id="iwDraft"></span><button class="btn primary" id="iwGo" data-tap="iw-submit">交给 AI 批改</button></div>
      <div class="iw-side"><div class="card flat stack-s iw-rubric"><b>批改看这四项</b>${[q.task === 1 ? ['任务完成', 'Task Achievement', zhEn('图里的主要特征写到没有，有没有概述', 'The main features covered, with an overview')]
        : ['任务回应', 'Task Response', zhEn('题目的每一问答到没有，立场清不清楚', 'Every part of the question answered, with a clear position')],
        ['连贯与衔接', 'Coherence and Cohesion', zhEn('段落分得清不清楚，句子接得顺不顺', 'Clear paragraphs, ideas linked smoothly')], ['词汇', 'Lexical Resource', zhEn('用词准不准、够不够丰富，拼写对不对', 'Precise and varied words, spelled right')],
        ['语法', 'Grammatical Range and Accuracy', zhEn('句式有没有变化，错得多不多', 'A range of sentence forms, few mistakes')]].map(([zh, en, what]) => `<span class="iw-rub" translate="no">${uiLang() === 'en' ? `<span lang="en">${en}</span>`
          : `<span>${zh} <span class="tiny muted" lang="en">${en}</span></span>`}<span class="iw-rub-what">${what}</span></span>`).join('')}</div>${iwPlan(q)}
        <div id="iwOut"></div><div class="hist-host"></div></div>${IELTS_TM}`;
    // A tablet sideways (B8's tablet design, its batch 4; 99-zz-tablet-b4.css): the text on the left, and on the right a
    // Task 1's chart (it is looked at with every sentence), the four criteria until there is a marking, then the marking.
    // Upright and on a phone the chart is back under the question.
    document.body.classList.add('wide-iw');  // route() takes it off (clearWide)
    const side = view.querySelector('.iw-side'), chart = view.querySelector('.iw-chart'), promptEl = view.querySelector('.iw-prompt');
    if (chart) {
      const place = () => {
        if (!chart.isConnected) { if (RAIL.removeEventListener) RAIL.removeEventListener('change', place); else if (RAIL.removeListener) RAIL.removeListener(place); return; }
        if (RAIL.matches) side.insertBefore(chart, side.firstChild); else promptEl.parentNode.insertBefore(chart, promptEl.nextSibling);
      };
      if (RAIL.addEventListener) RAIL.addEventListener('change', place); else if (RAIL.addListener) RAIL.addListener(place);
      place();
    }
    // 之前练过 (86-history.js); sideways on a tablet it is open in the right column, under the criteria
    Promise.resolve(historyFold(view.querySelector('.hist-host'), 'write', 'write-' + q.type)).then(() => { const d = side.querySelector('.hist-host details'); if (d && RAIL.matches) d.open = true; });
    const ta = view.querySelector('#iwIn'), clock = view.querySelector('#iwClock'), n = view.querySelector('#iwN'), out = view.querySelector('#iwOut');
    const words = () => (ta.value.match(/[A-Za-z0-9]+(?:['’.,-][A-Za-z0-9]+)*/g) || []).length;  // as the marking counts (ielts_writing.WORD): a number is a word
    // The clock runs from the first letter typed. A draft given back (08-drafts.js fills the box, then sends an input
    // event that is not the learner's) brings the seconds already used on it, and the clock goes on with the next letter.
    // Only the draft sweep can rebind a guest clock and its first marked draft.
    const owner = snapOwner(), slot = iwSlot(q.id, owner), was = load(slot);
    const kept = was && was.who === owner && !draftExpired(was) ? was : null;
    const go = view.querySelector('#iwGo'), tip = view.querySelector('#iwDraft');
    let used = 0, back = false, since = 0, timer = 0, first = null, drafts = 0;
    const secs = () => Math.round(used + (since ? (Date.now() - since) / 1000 : 0));
    const show = () => {
      const s = secs();
      clock.textContent = !since && !(back && used) ? `限时 ${q.minutes} 分钟，写下第一个字开始计时` : s > limit ? `已用 ${mmss(s)} · 超过 ${q.minutes} 分钟了` : `限时 ${q.minutes} 分钟 · 已用 ${mmss(s)}`;
      const w = words(); n.textContent = `${w} 词 · 至少 ${q.min_words}`; n.classList.toggle('warn', w > 600);
    };
    // what the button and the line beside it say: a first draft, the second (after a marked one), or one more
    const stage = () => { go.textContent = !first ? '交给 AI 批改' : drafts < 2 ? '交第二稿' : '再批改一次'; tip.textContent = first && drafts < 2 ? '第二稿：在上面直接改，改完再交。' : ''; };
    // Only input (including restoration) can claim the clock. An old page or
    // background tab may still tick or submit after a different editor took over.
    const editor = rid('iw');
    const live = () => ta.isConnected && owner === snapOwner();
    const ownsClock = () => { const c = load(slot); return c && c.who === owner && c.editor === editor; };
    const keep = (input = false) => {
      if (!live()) return;
      const saved = writeSlotValue(slot);
      if (saved !== null && (!saved || saved.who !== owner)) return;
      if (!input && (!saved || saved.editor !== editor)) return;
      save(slot, ta.value.trim() ? { s: secs(), at: Date.now(), who: owner, editor, first: first || undefined } : null);
    };
    const stop = () => { if (since) { used = secs(); since = 0; } clearInterval(timer); timer = 0; };
    const start = () => {
      if (since || ta.readOnly) return;
      if (!back) used = 0;
      since = Date.now(); back = true;
      timer = setInterval(() => { if (!live()) { stop(); return; } show(); if (secs() % 5 === 0) keep(); }, 1000);
    };
    ta.addEventListener('input', e => {
      if (!live()) return;
      if (!e.isTrusted && !since) {
        back = !!ta.value.trim(); used = back && kept ? +kept.s || 0 : 0;
        if (back && kept && kept.first && !first) { first = String(kept.first); drafts = 1; stage(); }
      } else if (ta.value.trim()) start();
      keep(true);  // with every letter, as the draft is: leaving the page loses at most the pause after the last one
      show();
    });
    show();
    go.onclick = async () => {
      if (!S.user) { needLogin('登录后 AI 会按四项批改你写的这一篇。'); return; }
      if (words() < 10) { toast('至少写 10 个英文词'); return; }
      if (!live() || go.disabled) return;
      const text = ta.value, took = secs(), prev = first, clearSent = submittedDraft(ta);
      stop(); keep();
      go.disabled = true; ta.readOnly = true; go.innerHTML = '<span class="spin"></span> 正在批改…';  // the text sent is the text on the page until the answer is back
      try {
        const r = sameRid('wr', [q.type, q.id, text, prev]), x = (await api('/api/next/writing', { type: q.type, prompt: q.id, text, seconds: took, prev, request_id: r })).result;
        if (!live() || !out.isConnected || ta.value !== text) return;  // the learner moved on: nothing written into the newer page
        // a text marked on this page is a draft: what is handed in after it is compared with the first one
        if (!first) first = r;
        drafts += 1; used = 0; back = false;
        side.classList.add('marked');  // the four criteria give way to the marking, which has them with their ranges
        out.innerHTML = iwResult(x) + '<div class="redo-host"></div>' + (prev ? '' : '<div><button class="btn block" type="button" id="iwSecond" data-tap="iw-second">写第二稿</button></div>');
        redoOffer(out.querySelector('.redo-host'), { rid: r }, text);  // 改完再写一遍 (86-history.js)
        writeTap(out);  // the corrected English taps to the word card (49-write.js)
        const cp = out.querySelector('#wrCopy'), again = out.querySelector('#iwSecond');
        if (cp) cp.onclick = () => (navigator.clipboard ? navigator.clipboard.writeText(x.corrected) : Promise.reject()).then(() => toast('已复制改好的全文'), () => toast('长按选中全文来复制'));
        if (again) again.onclick = () => { again.parentNode.remove(); bringIntoView(ta); ta.focus(); };
        if (ownsClock() && clearSent() && ownsClock()) save(slot, null);
        show(); bringIntoView(out);
      } catch (x) { if (live()) toast(x.message); }
      finally {
        if (live()) { go.disabled = false; ta.readOnly = false; stage(); }
      }
    };
  }
  // One marking as the page shows it (练习记录 shows the same, 86-history.js): the estimate as a range, or that there
  // was too little to judge by; the four criteria; a Task 1's figures against the chart's; then 写作批改's sentences.
  function iwResult(x) {
    const ok = iwRange(x.range), mins = x.seconds > 0 ? Math.ceil(x.seconds / 60) : 0, count = Math.round(+x.words) || 0, gone = Math.round(+x.prev_fixed) || 0;  // (the minutes as the marking's own note counts them)
    const facts = [count ? `${count} 词` : '', mins ? `用时 ${mins} 分钟` : ''].filter(Boolean).join(' · ');
    const crit = (x.criteria || []).filter(c => c && c.title).map(c => `<div class="card flat stack-s iw-crit"><div class="row between"><b>${esc(c.title)}</b>${iwRange(c.range) ? `<span class="iw-r">${iwBand(c.range)}</span>` : ''}</div>
      ${c.why ? `<span class="small" data-ex>${esc(c.why)}</span>` : ''}${c.good ? `<span class="tiny muted" data-ex>${esc(c.good)}</span>` : ''}</div>`).join('');
    const figs = (x.figures || []).filter(f => f && f.said), note = x.notice ? `<span class="small" data-ex>${esc(x.notice)}</span>` : '';
    return `<div class="result enter stack" data-ex-block>${aiMark('批改和估分由 AI 生成，参照雅思公开的评分标准，仅供参考')}
      ${ok ? `<div class="card flat stack-s iw-est"><b class="iw-big">AI 估计 ${iwBand(x.range)}</b><span class="tiny muted">语流估算，不是官方成绩${facts ? ' · ' + facts : ''}</span>
          ${iwRange(x.prev_range) ? `<span class="small"><span>第一稿 ${iwBand(x.prev_range)}</span> → <span>这一稿 ${iwBand(x.range)}</span></span>` : ''}
          ${gone > 0 ? `<span class="small">第一稿指出的地方，这一稿改掉了 ${gone} 处</span>` : ''}${note}</div>`
        : `<div class="card sunk stack-s iw-est"><b>这次样本不够，不估</b>${x.reason ? `<span class="small muted" data-ex>${esc(x.reason)}</span>` : ''}${facts ? `<span class="tiny muted">${facts}</span>` : ''}${note}</div>`}
      ${x.comment ? `<div class="card verdict"><span class="dot"></span><div><span data-ex>${esc(x.comment)}</span></div></div>` : ''}
      ${crit ? `<div class="stack-s"><h2 class="h2">四项</h2>${crit}<span class="tiny muted">每一项写的是：为什么不是更高一档。</span></div>` : ''}
      ${figs.length ? `<div class="card flat stack-s"><b>你写到的数字</b>${figs.map(f => `<div class="small"><span class="${f.ok ? 'ok-mark' : 'iw-off'}">${f.ok ? '✓' : '✗'}</span> <span lang="en">${esc(f.said)}</span>${f.ok || typeof f.real !== 'number' ? '' : ` <span class="muted">图里是 ${iwNum(f.real)}</span>`}</div>`).join('')}<span class="tiny muted">差得不多的算对。图里每个准确的数，在图下面的「看数字」里。</span></div>` : ''}
      ${writeSentences(x)}${writeCorrected(x)}</div>`;
  }
