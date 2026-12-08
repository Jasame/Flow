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
  const iwSlot = id => draftSlot('iw-clock-' + id);  // the seconds used on a question's draft: kept and dropped with the drafts (08-drafts.js)
  async function iwBank() {
    if (!ieltsOn()) return null;
    if (!S.iwBank) { try { S.iwBank = await api('/api/next/ielts/writing'); } catch (e) { return null; } }
    return S.iwBank && S.iwBank.ready && S.iwBank.tasks && S.iwBank.tasks.length ? S.iwBank : null;
  }
  const iwBand = r => (r[0] === r[1] ? r[0].toFixed(1) : r[0].toFixed(1) + '–' + r[1].toFixed(1));
  const iwRange = r => Array.isArray(r) && r.length === 2 && typeof r[0] === 'number' && typeof r[1] === 'number';
  const iwNum = v => String(Math.round(v * 100) / 100);
  // 写作批改's page offers the way in, once there is something behind it
  async function iwEntry(host) {
    const bank = await iwBank();
    if (!bank || !host || !host.isConnected) return;
    host.innerHTML = `<a class="card flat iw-entry" href="#/write/ielts" data-tap="iw-entry"><span><b>雅思写作练习</b><span class="tiny muted">Task 1、Task 2，限时写，按四项给 AI 估计的区间</span></span><span aria-hidden="true">›</span></a>`;
  }
  async function ieltsWriteList(task) {
    const bank = await iwBank();
    if (!bank) { location.replace('#/write'); return; }
    const has = k => bank.tasks.some(t => t.task === k), want = task || load('flow-next-iw-task');
    let cur = want === 1 && has(1) ? 1 : has(2) ? 2 : 1;
    const tabs = [[2, 'Task 2 · 议论文'], [1, 'Task 1 · 图表']].filter(([k]) => has(k)), en = uiLang() === 'en';
    view.innerHTML = `<div><a class="link small hit44" href="#/write">← 写作批改</a></div><h1 class="h1">雅思写作练习</h1>
      <span class="muted small">题目是语流自编的，题型参照雅思考试的公开说明。限时写完交给 AI，按四项给估计的区间。</span>
      ${tabs.length > 1 ? `<div class="seg iw-tabs section" role="tablist" aria-label="题型">${tabs.map(([k, l]) => `<button type="button" role="tab" data-k="${k}">${l}</button>`).join('')}</div>` : ''}
      <div class="iw-list" id="iwList"></div>${IELTS_TM}`;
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
    const key = names => `<div class="iw-keys" lang="en">${names.map((s, i) => `<span><i class="iw-key iw-c${i}${ch.type === 'line' ? ' ln' : ''}" aria-hidden="true"></i>${esc(s)}</span>`).join('')}</div>`;
    let svg, keys;
    if (ch.type === 'pie') {
      const vals = ch.series[0].values.map(v => Math.max(0, v)), sum = vals.reduce((a, b) => a + b, 0) || 1;
      let a = -Math.PI / 2;
      svg = `<svg viewBox="0 0 200 200" class="iw-svg pie" role="img" aria-label="${esc(ch.title)}">${vals.map((v, i) => {
        const b = a + v / sum * Math.PI * 2, p = t => (100 + 90 * Math.cos(t)).toFixed(1) + ' ' + (100 + 90 * Math.sin(t)).toFixed(1);
        const d = v >= sum ? 'M100 10A90 90 0 1 1 99.9 10Z' : `M100 100L${p(a)}A90 90 0 ${b - a > Math.PI ? 1 : 0} 1 ${p(b)}Z`;
        a = b; return v ? `<path class="iw-c${i}" d="${d}"><title>${esc(ch.x[i])}: ${iwNum(v)}</title></path>` : '';
      }).join('')}</svg>`;
      keys = key(ch.x.map((x, i) => `${x} ${iwNum(ch.series[0].values[i])}${ch.unit === '%' ? '%' : ''}`));
    } else {
      const W = 320, L = 38, R = 8, T = 8, band = (W - L - R) / n, every = Math.ceil(n / 7);
      // a long name under its group goes on two lines
      const cut = t => { const k = t.lastIndexOf(' ', Math.ceil(t.length / 2) + 2); return k > 0 ? [t.slice(0, k), t.slice(k + 1)] : [t]; };
      const two = ch.x.some(t => t.length * 5.4 > band * every - 4 && cut(t).length > 1), B = two ? 36 : 24, H = 166 + B;
      const top = Math.max.apply(null, all.concat([0])), low = Math.min.apply(null, all.concat([0]));
      const step = Math.pow(10, Math.floor(Math.log(Math.max(top - low, 1e-9)) / Math.LN10)), nice = [0.1, 0.2, 0.5, 1, 2, 5, 10].map(k => k * step);  // round steps, five lines at most
      const unit = nice.filter(k => (top - low) / k <= 5)[0] || step, hi = Math.ceil(top / unit) * unit || unit, lo = Math.floor(low / unit) * unit;
      const y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo)), ticks = [];
      for (let v = lo; v <= hi + unit / 2; v += unit) ticks.push(v);
      const xc = i => L + band * (i + 0.5);
      const axes = ticks.map(v => `<line class="iw-grid" x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/><text class="iw-tick" x="${L - 5}" y="${(y(v) + 3.5).toFixed(1)}" text-anchor="end">${iwNum(v)}</text>`).join('')
        + ch.x.map((x, i) => i % every ? '' : `<text class="iw-tick" y="${H - B + 15}" text-anchor="middle">${(two ? cut(x) : [x]).map((t, k) => `<tspan x="${xc(i).toFixed(1)}" dy="${k ? 11 : 0}">${esc(t)}</tspan>`).join('')}</text>`).join('');
      const marks = ch.type === 'line'
        ? ch.series.map((s, k) => `<polyline class="iw-ln iw-c${k}" points="${s.values.map((v, i) => xc(i).toFixed(1) + ',' + y(v).toFixed(1)).join(' ')}"/>`).join('')
          + ch.series.map((s, k) => s.values.map((v, i) => `<circle class="iw-c${k}" cx="${xc(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="4"><title>${esc((s.name ? s.name + ', ' : '') + ch.x[i])}: ${iwNum(v)}</title></circle>`).join('')).join('')
        : ch.series.map((s, k) => s.values.map((v, i) => {
          const w = band * 0.76 / m, x0 = L + band * i + band * 0.12 + w * k, y0 = y(Math.max(v, 0)), h = Math.abs(y(v) - y(0));
          return `<rect class="iw-c${k}" rx="2" x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${Math.max(w, 2).toFixed(1)}" height="${h.toFixed(1)}"><title>${esc((s.name ? s.name + ', ' : '') + ch.x[i])}: ${iwNum(v)}</title></rect>`;
        }).join('')).join('');
      svg = `<svg viewBox="0 0 ${W} ${H}" class="iw-svg" role="img" aria-label="${esc(ch.title)}">${axes}${marks}</svg>`;
      keys = m > 1 || ch.series[0].name ? key(ch.series.map(s => s.name)) : '';
    }
    return `<div class="card flat stack-s iw-chart">${head}${svg}${keys}<details class="iw-nums"><summary class="link small">看数字</summary><div class="iw-scroll">${grid}</div></details>${foot}</div>`;
  }
  async function ieltsWriteView(id) {
    const bank = await iwBank(), q = bank && bank.tasks.filter(t => t.id === id)[0];
    if (!q) { location.replace(bank ? '#/write/ielts' : '#/write'); return; }
    const limit = q.minutes * 60;
    view.innerHTML = `<div><a class="link small hit44" href="#/write/ielts">← 雅思写作练习</a></div>
      <span class="kicker">雅思写作练习 · Task ${q.task}</span>
      <div class="card flat iw-prompt" lang="en">${esc(q.prompt)}</div>${q.chart ? iwChart(q.chart) : ''}
      <div class="row between iw-bar"><span class="small muted" id="iwClock" role="timer"></span><span class="counter" id="iwN"></span></div>
      <textarea id="iwIn" data-draft="write-ielts-${esc(q.id)}" aria-label="你写的英文" rows="14" maxlength="4000" lang="en" spellcheck="false" autocorrect="off" autocapitalize="off" autocomplete="off" data-submit="#iwGo" placeholder="Write here…"></textarea>
      <p class="tiny muted wr-note">会交给 AI 批改，也会存进你的练习记录 180 天。自动纠错已经关掉，和考试时一样靠自己拼。</p>
      <div class="row between"><span class="small muted" id="iwDraft"></span><button class="btn primary" id="iwGo" data-tap="iw-submit">交给 AI 批改</button></div>
      <div id="iwOut"></div><div class="hist-host"></div>${IELTS_TM}`;
    historyFold(view.querySelector('.hist-host'), 'write', 'write-' + q.type);  // 之前练过 (86-history.js)
    const ta = view.querySelector('#iwIn'), clock = view.querySelector('#iwClock'), n = view.querySelector('#iwN'), out = view.querySelector('#iwOut');
    const words = () => (ta.value.match(/[A-Za-z0-9]+(?:['’.,-][A-Za-z0-9]+)*/g) || []).length;  // as the marking counts (ielts_writing.WORD): a number is a word
    // The clock runs from the first letter typed. A draft given back (08-drafts.js fills the box, then sends an input
    // event that is not the learner's) brings the seconds already used on it, and the clock goes on with the next letter.
    const slot = iwSlot(q.id), kept = load(slot);
    let used = 0, back = false, since = 0, timer = 0, first = null;
    const secs = () => Math.round(used + (since ? (Date.now() - since) / 1000 : 0));
    const show = () => {
      const s = secs();
      clock.textContent = !since && !(back && used) ? `限时 ${q.minutes} 分钟，写下第一个字开始计时` : s > limit ? `已用 ${mmss(s)} · 超过 ${q.minutes} 分钟了` : `限时 ${q.minutes} 分钟 · 已用 ${mmss(s)}`;
      const w = words(); n.textContent = `${w} 词 · 至少 ${q.min_words}`; n.classList.toggle('warn', w > 600);
    };
    const keep = () => save(slot, ta.value.trim() ? { s: secs(), at: Date.now(), who: snapOwner() } : null);
    const stop = () => { if (since) { used = secs(); since = 0; } clearInterval(timer); timer = 0; };
    const start = () => {
      if (since) return;
      if (!back) used = 0;
      since = Date.now(); back = true;
      timer = setInterval(() => { if (!clock.isConnected) { stop(); keep(); return; } show(); if (secs() % 5 === 0) keep(); }, 1000);
    };
    ta.addEventListener('input', e => {
      if (!e.isTrusted && !since) { back = !!ta.value.trim(); used = back && kept && kept.who === snapOwner() ? +kept.s || 0 : 0; }
      else if (ta.value.trim()) start();
      if (since) keep();  // with every letter, as the draft is: leaving the page loses at most the pause after the last one
      show();
    });
    show();
    view.querySelector('#iwGo').onclick = async e => {
      if (!S.user) { needLogin('登录后 AI 会按四项批改你写的这一篇。'); return; }
      if (words() < 10) { toast('至少写 10 个英文词'); return; }
      const btn = e.currentTarget, label = btn.textContent, text = ta.value, took = secs(); stop(); keep();
      btn.disabled = true; btn.innerHTML = '<span class="spin"></span> 正在批改…';
      try {
        const r = rid('wr'), x = (await api('/api/next/writing', { type: q.type, prompt: q.id, text, seconds: took, prev: first, request_id: r })).result;
        if (!out.isConnected) return;  // the learner moved on: nothing written into the newer page
        out.innerHTML = iwResult(x) + '<div class="redo-host"></div>' + (first ? '' : '<div><button class="btn block" type="button" id="iwSecond" data-tap="iw-second">写第二稿</button></div>');
        redoOffer(out.querySelector('.redo-host'), { rid: r }, text);  // 改完再写一遍 (86-history.js)
        const cp = out.querySelector('#wrCopy'), again = out.querySelector('#iwSecond');
        if (cp) cp.onclick = () => (navigator.clipboard ? navigator.clipboard.writeText(x.corrected) : Promise.reject()).then(() => toast('已复制改好的全文'), () => toast('长按选中全文来复制'));
        if (again) again.onclick = () => {
          first = r; again.parentNode.remove(); btn.textContent = '交第二稿'; used = 0; back = false; show();
          view.querySelector('#iwDraft').textContent = '第二稿：在上面直接改，改完再交。';
          bringIntoView(ta); ta.focus();
        };
        if (first) { btn.textContent = '再批改一次'; view.querySelector('#iwDraft').textContent = ''; }
        draftDone('write-ielts-' + q.id); save(slot, null); bringIntoView(out);
      } catch (x) { toast(x.message); btn.textContent = label; }
      btn.disabled = false; if (btn.querySelector('.spin')) btn.textContent = label;
    };
  }
  // One marking as the page shows it (练习记录 shows the same, 86-history.js): the estimate as a range, or that there
  // was too little to judge by; the four criteria; a Task 1's figures against the chart's; then 写作批改's sentences.
  function iwResult(x) {
    const ok = iwRange(x.range), mins = x.seconds ? Math.max(1, Math.round(x.seconds / 60)) : 0;
    const facts = [x.words ? `${x.words} 词` : '', mins ? `用时 ${mins} 分钟` : ''].filter(Boolean).join(' · ');
    const crit = (x.criteria || []).filter(c => c && c.title).map(c => `<div class="card flat stack-s iw-crit"><div class="row between"><b>${esc(c.title)}</b>${iwRange(c.range) ? `<span class="iw-r">${iwBand(c.range)}</span>` : ''}</div>
      ${c.why ? `<span class="small" data-ex>${esc(c.why)}</span>` : ''}${c.good ? `<span class="tiny muted" data-ex>${esc(c.good)}</span>` : ''}</div>`).join('');
    const figs = (x.figures || []).filter(f => f && f.said), note = x.notice ? `<span class="small" data-ex>${esc(x.notice)}</span>` : '';
    return `<div class="result enter stack" data-ex-block>${aiMark('批改和估分由 AI 生成，参照雅思公开的评分标准，仅供参考')}
      ${ok ? `<div class="card flat stack-s iw-est"><b class="iw-big">AI 估计 ${iwBand(x.range)}</b><span class="tiny muted">语流估算，不是官方成绩${facts ? ' · ' + facts : ''}</span>
          ${iwRange(x.prev_range) ? `<span class="small"><span>第一稿 ${iwBand(x.prev_range)}</span> → <span>这一稿 ${iwBand(x.range)}</span></span>` : ''}
          ${x.prev_fixed ? `<span class="small">第一稿指出的地方，这一稿改掉了 ${x.prev_fixed} 处</span>` : ''}${note}</div>`
        : `<div class="card sunk stack-s iw-est"><b>这次样本不够，不估</b>${x.reason ? `<span class="small muted" data-ex>${esc(x.reason)}</span>` : ''}${facts ? `<span class="tiny muted">${facts}</span>` : ''}${note}</div>`}
      ${x.comment ? `<div class="card verdict"><span class="dot"></span><div><span data-ex>${esc(x.comment)}</span></div></div>` : ''}
      ${crit ? `<div class="stack-s"><h2 class="h2">四项</h2>${crit}<span class="tiny muted">每一项写的是：为什么不是更高一档。</span></div>` : ''}
      ${figs.length ? `<div class="card flat stack-s"><b>你写到的数字</b>${figs.map(f => `<div class="small"><span class="${f.ok ? 'ok-mark' : 'iw-off'}">${f.ok ? '✓' : '✗'}</span> <span lang="en">${esc(f.said)}</span>${f.ok || typeof f.real !== 'number' ? '' : ` <span class="muted">图里是 ${iwNum(f.real)}</span>`}</div>`).join('')}</div>` : ''}
      ${writeSentences(x)}${writeCorrected(x)}</div>`;
  }
