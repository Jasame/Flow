  // ---------- 能力, 第二版 (B9, 2026-12-15; the rules: G1-rules 6, the interface: 6.4) ----------
  // radarView() (48-radar.js) draws this page instead of its own when 第一期 is on (the 内测版) and GET /api/next/radar?v=2
  // answered in the new shape; any other answer is the page as it was. Nothing here is a 0–100 number: a skill is a range
  // of levels with what it rests on, a grammar point is one of seven statuses, and 下一步 is what the server put first.
  // The server sends codes, never sentences; every sentence is here, in both languages (wording: E1's ability-en.md).
  // Class names all start with ab2-: the prototype's own (.bar .card .btn .next .sheet .dot) are the site's already.
  // Positions and widths are classes or data- attributes set after mounting (the page's HTML carries no style attribute).
  const AB2_BANDS = ['A1', 'A2', 'B1', 'B2', 'C1'];
  const AB2_NAME = { listening: () => zhEn('听力', 'Listening'), reading: () => zhEn('阅读', 'Reading'), vocab: () => zhEn('词汇', 'Vocabulary'),
    grammar: () => zhEn('语法', 'Grammar'), speaking: () => zhEn('口语', 'Speaking'), writing: () => zhEn('写作', 'Writing') };
  const AB2_MIN = { vocab: 3, grammar: 5, reading: 8, listening: 8, speaking: 3, writing: 10 };  // minutes a check takes (G1 12-15)
  // where a skill is practised, when the server's next[] names none (ability_radar.TIPS)
  const AB2_PRACTICE = { listening: '#/library', reading: '#/easy', vocab: '#/vocab/plan', grammar: '#/mix', speaking: '#/speak', writing: '#/write' };
  // the seven statuses of a grammar point (G1-rules 6.2), weakest evidence first; the page never shows L0–L6
  const AB2_KEYS = ['untouched', 'met', 'tried', 'independent', 'later_day', 'other_form', 'new_scene'];
  const AB2_STATE = [
    [() => zhEn('还没试过', 'Not tried yet'), () => zhEn('还没做过这个点的题。', 'No questions on this point yet.')],
    [() => zhEn('读到过', 'Seen in a text'), () => zhEn('在文章或讲解里见过，还没做对过题。', "You've met it in a text or a lesson, but haven't answered a question on it right yet.")],
    [() => zhEn('做对过', 'Answered right'), () => zhEn('对过题，但题数还少，或者看了提示，或者做的是做过的题。', "You got it right, but on too few questions, with a hint, or on a question you'd seen before.")],
    [() => zhEn('独立答对', 'Right without help'), () => zhEn('不看提示，答对的题数超过了靠猜能对的数量。', 'Right with no hints, more often than guessing would give.')],
    [() => zhEn('隔天换题也对', 'Right again a day later'), () => zhEn('隔了一天，换一道没做过的题，还是答对。', 'A day later, on a question you had not seen, you were right again.')],
    [() => zhEn('换形式也对', 'Right in another form'), () => zhEn('换一种题型也答对，比如从选择题换到拼写。', 'Also right in a second kind of question, such as spelling after multiple choice.')],
    [() => zhEn('新场景办成了', 'Used in a new situation'), () => zhEn('一周以后，在没见过的场景任务里用对了。', 'A week or more later, you used it correctly in a new task.')]];
  const ab2En = () => uiLang() === 'en';
  const ab2Bi = b => AB2_BANDS.indexOf(b);
  const ab2Nm = id => AB2_NAME[id]();
  const ab2Low = id => (ab2En() ? ab2Nm(id).toLowerCase() : ab2Nm(id));
  const ab2Cap = s => s.charAt(0).toUpperCase() + s.slice(1);
  const ab2Known = d => d.state === 'ok';
  const ab2Day = d => (d.assessed ? dayMonth(new Date(d.assessed * 1000)) : zhEn('更早', 'earlier'));
  const ab2Rng = r => (r[0] === r[1] ? zhEn(`${r[0]} 附近`, `about ${r[0]}`) : r[0] + '–' + r[1]);
  const ab2Num = n => Number(n).toLocaleString('en-US');
  const ab2Join = a => (ab2En() ? (a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1]) : a.join('、'));
  const ab2SName = i => AB2_STATE[i][0]();
  const ab2SKey = k => Math.max(0, AB2_KEYS.indexOf(k));

  // The answer in the new shape? (第一期 off, or a server that does not know v=2 yet, answers in the old one.)
  function radar2Is(r) { return !!(r && r.v === 2 && Array.isArray(r.dims) && r.dims.length && Array.isArray(r.next)); }
  // What the server sent, with nothing left that the drawing would trip over: a skill it does not know is left out, a
  // range that is not two of the five levels is no range, a count that is not a number is 0.
  function ab2Data(r) {
    const band = b => ab2Bi(b) >= 0, num = v => Number(v) || 0;
    const dims = r.dims.filter(d => d && AB2_NAME[d.id]).map(d => {
      const ok = d.state === 'ok' && Array.isArray(d.range) && band(d.range[0]) && band(d.range[1]);
      return Object.assign({}, d, { state: ok ? 'ok' : d.state === 'wide' || d.state === 'expired' ? d.state : 'untested', range: ok ? d.range : null,
        n: num(d.n), age: num(d.age), tests: num(d.tests) || 1, goal: band(d.goal) ? d.goal : null,
        why: d.state === 'wide' && d.why === 'fake' ? 'fake' : null,  // the word test with too many made-up words said to be known: not counted (G1 12-15)
        prev_range: Array.isArray(d.prev_range) && band(d.prev_range[0]) && band(d.prev_range[1]) ? d.prev_range : null,
        practice: d.practice && band(d.practice.level) ? { level: d.practice.level, count: num(d.practice.count) } : null,
        by_band: Array.isArray(d.by_band) ? d.by_band.filter(b => b && band(b.band) && num(b.n) > 0).map(b => ({ band: b.band, right: num(b.right), n: num(b.n) })) : null,
        size: d.size && num(d.size.lo) ? { lo: num(d.size.lo), hi: d.size.hi == null ? null : num(d.size.hi) } : null });
    });
    const s = r.summary, by = s && s.by ? AB2_KEYS.map(k => num(s.by[k])) : null;
    const sum = by ? { total: num(s.total) || by.reduce((a, b) => a + b, 0), by, mastered: num(s.mastered), watch: num(s.watch), recheck: num(s.recheck), stale: num(s.stale),
      old_mastered: s.old_mastered == null ? null : num(s.old_mastered) } : null;
    const dim = id => dims.filter(d => d.id === id)[0];
    const next = r.next.filter(x => x && (x.kind === 'firm' || x.kind === 'recheck' ? num(x.count) > 0 : (x.kind === 'test' || x.kind === 'retest' || x.kind === 'practice') && dim(x.dim)))
      .slice(0, 3).map(x => Object.assign({}, x, { count: num(x.count) }));
    return { dims, sum, next, dim, had_scores: !!r.had_scores, goals_chosen: !!r.goals_chosen };
  }

  // ---- a skill in words
  function ab2Head(d, short) {
    if (d.state === 'untested') return short ? zhEn('去测', 'Test') : zhEn('还没测', 'Not tested');
    if (d.state === 'wide') return short ? zhEn('再测一次', 'Retest') : d.why === 'fake' ? zhEn('选了不少假词，这次不算', 'Too many made-up words. Not counted') : zhEn('证据不够，区间太宽', 'Too little evidence');
    if (d.state === 'expired') return short ? zhEn('再测一次', 'Retest') : zhEn('上次测评太久了', 'The last test is too old');
    if (short) return ab2Cap(ab2Rng(d.range));
    const one = d.range[0] === d.range[1], b = `<b>${one ? d.range[0] : d.range[0] + '–' + d.range[1]}</b>`, ai = d.basis === 'ai';
    return zhEn(`${ai ? 'AI 估计在 ' : '估计在 '}${b}${one ? ' 附近' : ' 之间'}`, `${ai ? 'AI estimate: ' : 'Estimate: '}${one ? 'about ' : ''}${b}`);
  }
  const ab2Art = n => (/^8/.test(String(n)) || n === 11 || n === 18 ? 'an' : 'a');
  function ab2Count(d) {
    if (d.basis === 'old') return zhEn('依据旧记录', 'From an earlier record');
    if (d.basis === 'ai') return zhEn(`依据 ${d.n} 次 AI 判级`, `From ${d.n}${d.n === 1 ? ' AI rating' : ' AI ratings'}`);
    if (d.tests > 1) return d.unit === 'word' ? zhEn(`依据 ${d.tests} 次测评合起来，${d.n} 词`, `From ${d.tests} tests combined, ${d.n} words`)
      : zhEn(`依据 ${d.tests} 次测评合起来，${d.n} 题`, `From ${d.tests} tests combined, ${d.n} questions`);
    return d.unit === 'word' ? zhEn(`依据 ${d.n} 词测评`, `From ${ab2Art(d.n)} ${d.n}-word test`) : zhEn(`依据 ${d.n} 题测评`, `From ${ab2Art(d.n)} ${d.n}-question test`);
  }
  function ab2Basis(d) {
    if (d.state === 'untested') return d.practice ? zhEn(`最近在练 ${d.practice.level} 材料（${d.practice.count} 题），不算估计`, `Lately practicing ${d.practice.level} material (${d.practice.count} questions). Not an estimate.`)
      : zhEn(`约 ${AB2_MIN[d.id]} 分钟`, `About ${AB2_MIN[d.id]} min`);
    if (d.state === 'expired') return zhEn(`上次是${ab2Day(d)} · ${d.age} 天前`, `Last tested ${ab2Day(d)} · ${d.age} days ago`);
    if (d.why === 'fake') return zhEn(`${ab2Day(d)}测过`, `Tested ${ab2Day(d)}`);
    return ab2Count(d) + ' · ' + (d.due ? zhEn(`${d.age} 天前，该再测了`, `${d.age} days old. Time to test again`) : `<span class="ab2-nw">${ab2Day(d)}</span>`);
  }
  function ab2Goal(d) {
    if (!d.goal) return '';
    const g = zhEn(`目标 ${d.goal}`, `Goal ${d.goal}`), gs = d.goal_status;
    if (!ab2Known(d) || !gs) return g;
    if (d.basis === 'ai' && gs === 'reached') return g + ' · ' + zhEn('AI 估计已到', 'reached (AI estimate)');
    return g + ' · ' + (gs === 'reached' ? zhEn('已到', 'reached') : gs === 'maybe' ? zhEn('可能已到', 'possibly reached') : zhEn('还没到', 'not yet'));
  }
  // up or down only when the server says so, and never for 口语、写作 (one AI rating each) or several tests taken together
  function ab2Change(d, always) {
    if (!ab2Known(d) || !d.change || !d.prev_range || d.basis === 'ai' || d.tests > 1) return '';
    const was = zhEn(`上次 ${ab2Rng(d.prev_range)}`, `${ab2Rng(d.prev_range)} then`);
    if (d.change === 'up') return zhEn(`比上次高了（${was}）`, `Higher than last time (${was})`);
    if (d.change === 'down') return zhEn(`比上次低了（${was}）`, `Lower than last time (${was})`);
    return always ? zhEn(`和上次差不多（${was}）`, `About the same as last time (${was})`) : '';
  }
  function ab2Subs(d) {
    const g = ab2Goal(d), c = ab2Change(d);
    return `<span>${ab2Basis(d)}</span>${g ? `<span>${g}</span>` : ''}${c ? `<span class="ab2-em">${c}</span>` : ''}`;
  }
  // the one sentence under the title: where I am now
  function ab2Lead(dims) {
    const ks = dims.filter(ab2Known), n = dims.length;
    if (!ks.length) return zhEn('还没有能下结论的证据。先测一项，最短 3 分钟。', 'Not enough evidence yet. Test one skill first. The shortest takes 3 minutes.');
    if (ks.length < n - 1) {
      const each = ks.map(d => ab2Low(d.id) + ' ' + ab2Rng(d.range));
      return zhEn(`有估计的是 ${ks.length} 项：${each.join('、')}。其余 ${n - ks.length} 项证据不够，先不下结论。`,
        `${ks.length} of ${n} skills have an estimate: ${ab2Join(each)}. Not enough evidence yet for the other ${n - ks.length}.`);
    }
    const by = s => ks.filter(d => d.goal_status === s).map(d => ab2Low(d.id));
    const a = by('reached'), m = by('maybe'), y = by('not_yet'), zh = [], en = [];
    if (a.length) { zh.push(ab2Join(a) + '已到目标'); en.push(ab2Cap(ab2Join(a)) + (a.length > 1 ? ' have' : ' has') + ' reached the goal'); }
    if (m.length) { zh.push(ab2Join(m) + '可能已到'); en.push(ab2Join(m) + ' may have'); }
    if (y.length) { zh.push(ab2Join(y) + '还没到'); en.push(ab2Join(y) + (y.length > 1 ? ' are' : ' is') + ' not there yet'); }
    if (!zh.length) return zhEn('六项都有估计了。', 'All six skills have an estimate.');
    return zhEn(zh.join('，') + '。', ab2Cap(en.join('; ')) + '.');
  }

  // ---- 下一步: the server's list, at most three; the first is the page's one solid button
  function ab2Href(x) {
    if (typeof x.href === 'string' && x.href.indexOf('#/') === 0) return x.href;
    if (x.kind === 'test' || x.kind === 'retest') return DIM_TEST[x.dim] || '#/radar/test';
    return x.kind === 'practice' ? AB2_PRACTICE[x.dim] || '#/practice' : '#/mix';
  }
  function ab2Step(x, data, first) {
    const d = x.dim ? data.dim(x.dim) : null, name = d ? ab2Nm(d.id) : '', low = d ? ab2Low(d.id) : '', min = d ? AB2_MIN[d.id] : 0;
    const again = sub => ({ t: zhEn(`${name}再测一次`, `Test ${low} again`), s: sub, b: zhEn(`再测${name} · 约 ${min} 分钟`, `Test ${low} again · about ${min} min`) });
    if (x.kind === 'test' && d.state === 'untested') return { t: zhEn(`${first ? '先测' : '测'}${name}`, `Test ${low}${first ? ' first' : ''}`), s: zhEn(`这一项还没有证据 · 约 ${min} 分钟`, `No evidence for it yet · about ${min} min`),
      b: zhEn(`去测${name} · 约 ${min} 分钟`, `Test ${low} · about ${min} min`) };
    if (x.kind === 'test' && d.state === 'expired') return again(zhEn(`上次测评是 ${d.age} 天前，太久了 · 约 ${min} 分钟`, `The last test is ${d.age} days old, too old to use · about ${min} min`));
    if (x.kind === 'test' && d.why === 'fake') return { t: zhEn(`${name}这次不算`, `The last ${low} test is not counted`), b: zhEn(`再测${name} · 约 ${min} 分钟`, `Test ${low} again · about ${min} min`),
      s: zhEn(`再测一次，没把握的请选不认识 · 约 ${min} 分钟`, `Test again, and pick “don't know” when you are not sure · about ${min} min`) };
    if (x.kind === 'test' && d.state === 'wide') return again(zhEn(`上次只有 ${d.n} 题，说哪一档都不准 · 约 ${min} 分钟`, `Only ${d.n} questions last time, too few to set a level · about ${min} min`));
    if (x.kind === 'test' || x.kind === 'retest') return { t: zhEn(`${name}该再测了`, `Time to test ${low} again`), s: zhEn(`上次是 ${d.age} 天前 · 约 ${min} 分钟`, `Last tested ${d.age} days ago · about ${min} min`),
      b: zhEn(`再测${name} · 约 ${min} 分钟`, `Test ${low} again · about ${min} min`) };
    if (x.kind === 'recheck') return { t: zhEn(`用新题确认 ${x.count} 个旧知识点`, `Confirm ${x.count} earlier ${x.count === 1 ? 'point' : 'points'} with new questions`), s: zhEn('旧标准下已验证，新标准还没到', 'Passed under the old rule, not yet under the new one'), b: zhEn('开始确认', 'Start') };
    if (x.kind === 'firm') return { t: zhEn(`巩固 ${x.count} 个知识点`, `Review ${x.count}${x.count === 1 ? ' point' : ' points'} again`), s: zhEn('最近连错，或者你标了「不会」', 'Missed twice lately, or marked by you as not known'), b: zhEn('开始巩固', 'Start') };
    const k = ab2Known(d), gap = k && d.goal ? ab2Bi(d.goal) - ab2Bi(d.range[1]) : 0, ai = k && d.basis === 'ai';
    return { t: zhEn(`多练${name}`, `Practice more ${low}`), b: zhEn(`去练${name}`, `Practice ${low}`),
      s: !k ? '' : zhEn(`${ai ? 'AI ' : ''}估计在 ${ab2Rng(d.range)}${d.goal ? `，目标 ${d.goal}` : ''}${gap > 0 ? `，还差${gap > 1 ? '两档' : '一档'}` : ''}`,
        `${ai ? 'AI estimate ' : 'Estimate '}${ab2Rng(d.range)}${d.goal ? `, goal ${d.goal}` : ''}${gap > 0 ? (gap > 1 ? ', two levels to go' : ', one level to go') : ''}`) };
  }
  function ab2Next(data) {
    const a = data.next.map((x, i) => Object.assign(ab2Step(x, data, !i), { href: ab2Href(x), kind: x.kind })), f = a[0];
    const k = `<p class="ab2-k">${zhEn('下一步', 'NEXT')}</p>`;
    const more = (href, t, s, tap) => `<a class="ab2-more-r" href="${esc(href)}" data-tap="${tap}"><b>${t}</b><i aria-hidden="true">›</i>${s ? `<span>${s}</span>` : ''}</a>`;
    if (!f) return `<section class="card flat ab2-card ab2-next ab2-n0">${k}<div class="ab2-next-t"><b>${zhEn('现在没有特别要补的', 'Nothing in particular to catch up on')}</b><span>${
      zhEn('六项都到了目标，没有该再测的，也没有要巩固的知识点。照常练习就行；想往上走，可以把目标调高一档。', 'All six skills are at their goals, no retest is due and no point needs work. Keep practicing as usual. To go higher, raise a goal by one level.')}</span></div>
      <div class="ab2-more">${more('#/radar/goals', zhEn('调整目标', 'Edit goals'), zhEn('每一项想到什么水平', 'The level you want in each skill'), 'radar-goals')}</div></section>`;
    const open = data.dims.filter(d => d.state === 'untested').length;
    const tip = a.length === 1 && open > 1 ? `<p class="ab2-tip">${zhEn(`其余 ${open - 1} 项，点雷达上的名字随时可以测。一次测一项就行。`, `The other ${open - 1} can be tested any time: tap a name on the radar. One at a time is fine.`)}</p>` : '';
    return `<section class="card flat ab2-card ab2-next ab2-n${a.length}">${k}<div class="ab2-next-t"><b>${f.t}</b>${f.s ? `<span>${f.s}</span>` : ''}</div>
      <a class="btn primary block ab2-go" href="${esc(f.href)}" data-tap="radar-go">${f.b}</a>
      ${a.length > 1 ? `<div class="ab2-more">${a.slice(1).map(s => more(s.href, s.t, s.s, 'radar-next')).join('')}</div>` : ''}${tip}</section>`;
  }

  // ---- the radar: five rings of levels, on each axis a green bar for the estimated range, an ink line for the goals
  function ab2Radar(dims) {
    const W = 320, H = 300, CX = 160, CY = 150, R = 92, R0 = 12, n = dims.length;
    const at = (k, r) => { const a = -Math.PI / 2 + k * 2 * Math.PI / n; return [CX + r * Math.cos(a), CY + r * Math.sin(a)]; };
    const zr = i => R0 + (R - R0) * i / 5, pt = p => p[0].toFixed(1) + ',' + p[1].toFixed(1);
    const ring = r => dims.map((d, k) => pt(at(k, r))).join(' ');
    const lo = d => ab2Bi(d.range[0]), hi = d => ab2Bi(d.range[1]), inn = d => zr(lo(d)) + 1, out = d => zr(hi(d) + 1) - 1;
    let s = '';
    for (let i = 5; i >= 1; i--) s += `<polygon class="ab2-z${(i + 1) % 2}" points="${ring(zr(i))}"/>`;
    s += `<polygon class="ab2-hub" points="${ring(R0)}"/>`;
    dims.forEach((d, k) => { const k2 = (k + 1) % n, e = dims[k2];
      if (ab2Known(d) && ab2Known(e)) s += `<polygon class="ab2-rb" points="${[at(k, out(d)), at(k2, out(e)), at(k2, inn(e)), at(k, inn(d))].map(pt).join(' ')}"/>`; });
    dims.forEach((d, k) => { if (!ab2Known(d)) return; const p = at(k, zr(lo(d)) + 5.5), e = at(k, zr(hi(d) + 1) - 5.5);
      s += `<line class="ab2-rl" x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${e[0].toFixed(1)}" y2="${e[1].toFixed(1)}"/>`; });
    if (dims.every(d => d.goal)) {
      const gp = dims.map((d, k) => at(k, (zr(ab2Bi(d.goal)) + zr(ab2Bi(d.goal) + 1)) / 2));
      s += `<polygon class="ab2-gp" points="${gp.map(pt).join(' ')}"/>` + gp.map(p => `<circle class="ab2-gd" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.4"/>`).join('');
    }
    const la = -Math.PI / 2 + Math.PI / n;
    for (let j = 0; j < 5; j++) { const lr = (zr(j) + zr(j + 1)) / 2 * Math.cos(Math.PI / n); s += `<text class="ab2-zl" x="${(CX + lr * Math.cos(la)).toFixed(1)}" y="${(CY + lr * Math.sin(la)).toFixed(1)}">${AB2_BANDS[j]}</text>`; }
    const narrow = ab2En() && innerWidth < 360;  // "Vocabulary" beside the web does not fit a 320 screen
    const names = dims.map((d, k) => `<button type="button" class="ab2-ax ab2-k${k}" data-dim="${d.id}" aria-label="${ab2Nm(d.id)}${zhEn('，', ', ')}${ab2Head(d).replace(/<[^>]+>/g, '')}">${
      narrow && d.id === 'vocab' ? 'Vocab' : ab2Nm(d.id)}<small${ab2Known(d) ? '' : ' class="ab2-do"'}>${ab2Head(d, true)}</small></button>`).join('');
    return `<section class="card flat ab2-card ab2-radar"><div class="ab2-rdr"><svg viewBox="0 0 ${W} ${H}" aria-hidden="true">${s}</svg>${names}</div>
      <p class="ab2-key">${dims.some(ab2Known) ? `<span><i class="ab2-k-rg"></i>${zhEn('估计的范围，越窄越有把握', 'Estimated range. Narrower means surer')}</span>` : ''}<span><i class="ab2-k-gl"></i>${zhEn('你定的目标', 'Your goal')}</span></p></section>`;
  }

  // ---- 六项和依据: a row each on the same A1…C1 ruler; a row opens what the range rests on
  function ab2Track(d) {
    return `<span class="ab2-tk" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i>${ab2Known(d) ? `<span class="ab2-rg ab2-lo${ab2Bi(d.range[0])} ab2-hi${ab2Bi(d.range[1])}"></span>` : ''}${
      d.goal ? `<span class="ab2-gl ab2-g${ab2Bi(d.goal)}"></span>` : ''}</span>`;
  }
  function ab2Row(d) {
    const go = d.state === 'untested' ? zhEn('去测', 'Test') : d.state === 'wide' || d.state === 'expired' ? zhEn('再测', 'Retest') : d.due ? zhEn('该测了', 'Retest') : zhEn('依据', 'Based on');
    return `<button type="button" class="ab2-row" data-dim="${d.id}"><b class="ab2-n">${ab2Nm(d.id)}</b><span class="ab2-m${ab2Known(d) ? '' : ' ab2-none'}">${ab2Head(d)}</span>${ab2Track(d)}
      <span class="ab2-s">${ab2Subs(d)}</span><span class="ab2-rgo" aria-hidden="true">${go} ›</span></button>`;
  }
  function ab2Six(dims) {
    return `<section class="card flat ab2-card ab2-six"><div class="ab2-hd"><h2 class="h2">${zhEn('六项和依据', 'Skills and evidence')}</h2><a class="ab2-lk" href="#/radar/goals" data-tap="radar-goals">${zhEn('调整目标 ›', 'Edit goals ›')}</a></div>
      <div class="ab2-scale-r"><div class="ab2-scale" aria-hidden="true">${AB2_BANDS.map(b => `<span>${b}</span>`).join('')}</div></div>${dims.map(ab2Row).join('')}
      <p class="ab2-key ab2-six-key">${dims.some(ab2Known) ? `<span><i class="ab2-k-rg"></i>${zhEn('估计的范围', 'Estimated range')}</span>` : ''}<span><i class="ab2-k-tk"></i>${zhEn('目标', 'Goal')}</span></p></section>`;
  }

  // ---- 语法知识点: how many are learned, how many met, how many not tried
  // in the last three statuses but marked 需要巩固, so not counted as learned for now
  const ab2Held = s => Math.max(0, s.by[4] + s.by[5] + s.by[6] - s.mastered);
  function ab2Points(s) {
    const by = s.by, on = Math.max(0, s.total - by[0] - s.mastered), h = ab2Held(s);
    // only one of the last three statuses has points: say its name (G1 12-15)
    const tops = [4, 5, 6].filter(i => by[i]), one = tops.length === 1 ? tops[0] : -1;
    const parts = [['m', s.mastered, zhEn('已掌握', 'Learned')], ['o', on, zhEn('碰到过，还没掌握', 'Met, not learned yet')], ['u', by[0], zhEn('还没试过', 'Not tried yet')]];
    const bar = `<div class="ab2-bar" role="img" aria-label="${parts.map(x => x[2] + ' ' + x[1]).join(zhEn('，', ', '))}">${parts.map(x => (x[1] ? `<i class="ab2-p${x[0]}" data-f="${x[1]}"></i>` : '')).join('')}</div>`;
    const key = `<div class="ab2-pts-k">${parts.slice(1).filter(x => x[1]).map(x => `<span class="ab2-nw"><i class="ab2-dot ab2-p${x[0]}"></i>${x[2]} ${x[1]}</span>`).join('')}</div>`;
    const it = h === 1;
    const watch = s.watch ? `<div class="ab2-pts-w"><i class="ab2-dot ab2-w"></i><span><b>${zhEn(`需要巩固 ${s.watch} 个`, `${s.watch}${s.watch === 1 ? ' needs work' : ' need work'}`)}</b>${
      h ? `<span class="ab2-d">${one >= 0 ? zhEn(`其中 ${h} 个已经到了「${ab2SName(one)}」，巩固好就算已掌握`, `${h} of them ${it ? 'is' : 'are'} already at “${ab2SName(one)}”. Once ${it ? 'it is' : 'they are'} solid again, ${it ? 'it counts' : 'they count'} as learned`)
        : zhEn(`其中 ${h} 个级别已经够了，巩固好就算已掌握`, `${h} of them already ${it ? 'has' : 'have'} a high enough status. Once ${it ? 'it is' : 'they are'} solid again, ${it ? 'it counts' : 'they count'} as learned`)}</span>` : ''}</span></div>` : '';
    return `<section class="card flat ab2-card ab2-pts"><div class="ab2-hd"><h2 class="h2">${zhEn('语法知识点', 'Grammar points')}</h2><button type="button" class="ab2-lk" data-ab2="points">${zhEn('逐个看 ›', 'One by one ›')}</button></div>
      <div class="ab2-pts-n"><b>${zhEn(`已掌握 ${s.mastered} 个`, `${s.mastered} of ${s.total} learned`)}</b>${ab2En() ? '' : `<span>共 ${s.total} 个</span>`}</div>${bar}${key}${watch}
      <div class="ab2-pts-foot"><button type="button" class="ab2-lk" data-ab2="ladder">${zhEn('这些说法是什么意思 ›', 'What these words mean ›')}</button></div></section>`;
  }
  // A learner from before the switch: the count of learned points fell because the bar rose. Said once, until 知道了.
  function ab2Changed(data) {
    const s = data.sum;
    if (!s || !(s.old_mastered > s.mastered) || load('flow-ab2-seen') === S.user.id) return '';
    return `<section class="card flat ab2-card ab2-chg"><b>${zhEn(`已掌握从 ${s.old_mastered} 个变成 ${s.mastered} 个，是标准变严了，不是你退步了。`, `“Learned” went from ${s.old_mastered} to ${s.mastered} because the bar is higher now. You haven't slipped.`)}</b>
      <p>${zhEn(`以前对过两道题、其中隔天又对过一次就算，重做旧题也算。现在要先连对 3 道没做过的题，隔天再对 1 道新题。原来的 ${s.recheck} 个排进了复习，用没做过的题重新确认。`,
        `Before, two right answers were enough, as long as one came a day later, and repeating an old question counted too. Now you first need 3 new questions right in a row, then one more new question a day later. Those ${s.recheck} are in your review queue, to be confirmed with new questions.`)}</p>
      ${data.had_scores ? `<p>${zhEn('分数也换成了等级范围：一次测评定不到 0–100 那么细，范围更接近实际。', "Scores are now level ranges too. One test can't be as exact as 0–100, so a range is closer to the truth.")}</p>` : ''}
      <button type="button" class="ab2-lk" data-ab2="seen">${zhEn('知道了', 'Got it')}</button></section>`;
  }

  // ---- the sheets (the site's own: openSheet / closeSheet)
  const ab2Close = () => `<button type="button" class="ab2-x" data-close aria-label="${zhEn('关闭', 'Close')}">✕</button>`;
  const ab2Bars = card => card.querySelectorAll('[data-w]').forEach(i => i.style.setProperty('width', i.dataset.w + '%'));
  // A skill: what the range rests on, why it is a range, against the goal, since last time
  function ab2SheetDim(data, id) {
    const d = data.dim(id); if (!d) return;
    const name = ab2Nm(id), low = ab2Low(id), f = [], day = ab2Day(d);
    const fact = (k, body) => f.push(`<div><p class="ab2-k">${k}</p>${body}</div>`);
    const bb = d.by_band && d.by_band.length ? `<div class="ab2-bb">${d.by_band.map(b => `<div><b>${b.band}</b><span class="ab2-bt"><i data-w="${Math.round(Math.min(1, b.right / b.n) * 100)}"></i></span><span>${
      zhEn(`对 ${b.right} / ${b.n}`, `${b.right} of ${b.n} right`)}</span></div>`).join('')}</div>` : '';
    const why = zhEn('凭什么这么说', 'THE EVIDENCE');
    if (d.state === 'untested') {
      fact(why, `<p>${zhEn(`120 天内没有${name}测评，所以不给估计。`, `No ${low} test in the last 120 days, so there is no estimate.`)}</p>${
        d.practice ? `<p>${zhEn(`你最近在练 ${d.practice.level} 的材料，做了 ${d.practice.count} 题。练习的对错受难度和提示影响，不拿来估计水平。`,
          `Lately you have practiced ${d.practice.level} material: ${d.practice.count} questions. Practice depends on difficulty and hints, so it is not used to estimate your level.`)}</p>` : ''}`);
    } else if (d.state === 'expired') {
      fact(why, `<p>${zhEn(`上次${name}测评是${day}，已经过去 ${d.age} 天。超过 120 天的测评不再拿来估计，所以现在不给范围。`, `The last ${low} test was on ${day}, ${d.age} days ago. A test older than 120 days is no longer used, so there is no range now.`)}</p>`);
    } else if (d.why === 'fake') {
      fact(why, `<p>${zhEn(`${day}的${name}测评里，你选了不少假词，这次不算，所以不给范围。`, `In the ${low} test of ${day} you picked quite a few made-up words, so it is not counted and there is no range.`)}</p><p>${
        zhEn('再测一次，没把握的请选不认识。', "Test again, and pick “don't know” when you are not sure.")}</p>`);
    } else if (d.state === 'wide') {
      fact(why, `<p>${zhEn(`${day}的${name}测评，${d.n} 题。`, `The ${low} test of ${day}: ${d.n} questions.`)}</p>${bb}<p>${
        zhEn('题太少，估出来的范围跨了三档，说哪一档都不准，所以先不下结论。再测一次，题会多一些。', 'With so few questions the range covers three levels, so no level is given. A second test asks more questions.')}</p>`);
    } else {
      const first = d.basis === 'old' ? zhEn(`${day}的${name}测评，是旧记录，没有每题的对错，范围按宽的算。`, `The ${low} test of ${day}. It is an older record with no per-question results, so the range is kept wide.`)
        : d.basis === 'ai' ? (d.n === 1 ? zhEn(`120 天内 1 次 AI 判级，是${day}。只有 1 次，先按这一档显示。AI 判级不如做题稳，只当参考。`, `1 AI rating in the last 120 days, on ${day}. With only 1 rating, this level is shown for now. An AI rating is less steady than test questions: take it as a guide.`)
          : zhEn(`120 天内 ${d.n} 次 AI 判级，最近一次是${day}。范围取这几次的最低到最高。AI 判级不如做题稳，只当参考。`, `${d.n} AI ratings in the last 120 days, the latest on ${day}. The range runs from the lowest to the highest. An AI rating is less steady than test questions: take it as a guide.`))
        : d.tests > 1 ? zhEn(`最近 45 天里的 ${d.tests} 次${name}测评合起来算，一共 ${d.n} ${d.unit === 'word' ? '个词' : '题'}，最近一次是${day}。单看一次范围太宽。`, `The ${d.tests} ${low} tests of the last 45 days taken together: ${d.n} ${d.unit === 'word' ? 'words' : 'questions'}, the latest on ${day}. One test alone gave too wide a range.`)
        : zhEn(`${day}的${name}测评，${d.n}${d.unit === 'word' ? ' 个词。' : ' 题。'}`, `The ${low} test of ${day}: ${d.n}${d.unit === 'word' ? ' words.' : ' questions.'}`);
      const size = !d.size ? '' : `<p>${d.size.hi == null ? zhEn(`词汇量在 ${ab2Num(d.size.lo)} 词以上。`, `${ab2Num(d.size.lo)} words or more.`) : zhEn(`词汇量大约 ${ab2Num(d.size.lo)}–${ab2Num(d.size.hi)} 词。`, `About ${ab2Num(d.size.lo)}–${ab2Num(d.size.hi)} words.`)}</p>`;
      fact(why, `<p>${first}</p>${bb}${size}${d.due ? `<p>${zhEn(`这次测评已经过去 ${d.age} 天，该再测了。`, `That was ${d.age} days ago: time to retest.`)}</p>` : ''}`);
      if (d.basis === 'test') fact(zhEn('为什么是一个范围', 'WHY A RANGE'), `<p>${zhEn('题数有限，只能定到这么细。题越多，范围越窄。平时练习不算在里面。', 'A test this long can only place you this closely. More questions give a narrower range. Everyday practice is not counted.')}</p>`);
      const gs = d.goal_status;
      if (d.goal && gs) fact(zhEn(`和目标比 · 目标 ${d.goal}`, `AGAINST YOUR GOAL · ${d.goal}`), `<p>${gs === 'reached' ? zhEn(`整个范围都在 ${d.goal} 或以上：已到。`, `The whole range is at ${d.goal} or above: reached.`)
        : gs === 'maybe' && d.basis === 'ai' && d.n === 1 ? zhEn(`这次 AI 判级到了 ${d.goal}，但只有 1 次，还说不准：可能已到。再测一次就能确定一些。`, `This AI rating reached ${d.goal}, but there is only one, so it isn't certain yet: possibly reached. One more test will make it clearer.`)
        : gs === 'maybe' ? zhEn(`范围的上半段到了 ${d.goal}，下半段还没到：可能已到，再测一次能说得更准。`, `The upper part of the range is in ${d.goal}, the lower part is not: possibly reached. Another test would tell more.`)
        : zhEn(`整个范围都在 ${d.goal} 以下：还没到。`, `The whole range is below ${d.goal}: not yet.`)}</p>`);
      const c = ab2Change(d, true);
      if (c) fact(zhEn('和上次比', 'SINCE LAST TIME'), `<p>${c}${zhEn('。两次的范围不重叠，才说涨了或跌了。', '. Up or down is said only when the two ranges do not overlap.')}</p>`);
    }
    const k = ab2Known(d), test = d.state === 'untested' ? zhEn(`去测${name}`, `Test ${low}`) : zhEn(`再测${name}`, `Test ${low} again`);
    openSheet(`<div class="stack ab2-sheet" data-ab2-sheet="${id}"><div class="ab2-sh-h"><h2 class="h2" id="sheetTitle">${name}</h2>${ab2Close()}</div>
      <p class="ab2-big">${ab2Head(d)}</p><div class="ab2-fact">${f.join('')}</div>
      <div class="ab2-btns"><a class="btn primary block" href="${DIM_TEST[id]}" data-close data-tap="radar-test">${test}${zhEn(` · 约 ${AB2_MIN[id]} 分钟`, ` · about ${AB2_MIN[id]} min`)}</a>${
        k ? `<a class="btn block" href="${AB2_PRACTICE[id]}" data-close data-tap="radar-practice">${zhEn(`去练${name}`, `Practice ${low}`)}</a>` : ''}</div></div>`, ab2Bars);
  }
  // The seven statuses with how many points sit on each, and from which one a point counts as learned
  function ab2SheetLadder(sum) {
    const by = sum.by, top = by[4] + by[5] + by[6], h = ab2Held(sum);
    const hint = zhEn('再隔一天对一道新题，就算掌握。', ' One more right answer on a new question, a day later, and it counts as learned.');
    const mark = `<p class="ab2-ld-m">${zhEn('从下面这一条起，算「已掌握」', 'From here on, a point counts as learned')}${!top ? '' : `<span>${
      h ? zhEn(`这几条一共 ${top} 个，其中 ${h} 个要巩固，先不算，所以已掌握是 ${sum.mastered} 个。`, `These lines hold ${top} points. ${h}${h === 1 ? " needs work and doesn't" : " need work and don't"} count for now, so ${sum.mastered}${sum.mastered === 1 ? ' counts' : ' count'} as learned.`)
        : zhEn(`这几条一共 ${top} 个，都算已掌握。`, `These lines hold ${top}${top === 1 ? ' point, and it counts as learned.' : ' points, and all count as learned.'}`)}</span>`}</p>`;
    const line = (dot, name, n, text) => `<div class="ab2-ld-r"><i class="ab2-dot ${dot}"></i><b>${name}</b><em>${n}</em><span>${text}</span></div>`;
    let rows = AB2_STATE.map((s, i) => (i === 4 ? mark : '') + line('ab2-s' + i, s[0](), by[i], s[1]() + (i === 3 && by[i] ? hint : ''))).join('');
    rows += line('ab2-w', zhEn('需要巩固（标记）', 'Needs work (a mark)'), sum.watch, zhEn('最近连错两次，或者你自己标「不会」比标「会了」多。它加在名字旁边，不改名字；有它的点不算已掌握。',
      "Missed twice in a row lately, or marked “don't know” more often than “know”. It sits beside the name and doesn't replace it. A point with this mark doesn't count as learned."));
    if (sum.stale) rows += line('ab2-w', zhEn('久未复测（标记）', 'Not checked for a while (a mark)'), sum.stale, zhEn('90 天没有新的独立答对，级别不变。', 'No new right answer without help in 90 days. It keeps its level.'));
    openSheet(`<div class="stack ab2-sheet" data-ab2-sheet="ladder"><div class="ab2-sh-h"><h2 class="h2" id="sheetTitle">${zhEn('这些说法是什么意思', 'What these words mean')}</h2>${ab2Close()}</div>
      <p class="small muted ab2-sh-p">${zhEn(`每个知识点按证据排在下面某一条上，证据越硬越往下。右边是你现在各有几个，一共 ${sum.total} 个。`,
        `Each point sits on one of these lines, by the evidence for it. Stronger evidence is further down. The number on the right is how many of your ${sum.total} points are there now.`)}</p><div class="ab2-ld">${rows}</div></div>`);
  }
  // One point as the list writes it: its status, the mark beside it, and under it what the next step up takes
  function ab2Proof(f) {
    const to = ab2SName(ab2SKey(f.to)), need = Number(f.need) || 1;
    if (f.kind === 'beat_chance') return zhEn(`不看提示再连对 ${need} 道新题，就到「${to}」`, `Get ${need} more new ${need === 1 ? 'question' : 'questions'} right${need === 1 ? '' : ' in a row'}, with no hints, to reach “${to}”`);
    if (f.kind === 'new_next_day') return f.ready ? zhEn('今天再对一道没做过的题，就算掌握', 'Get one new question right today and it counts as learned') : zhEn('明天再对一道没做过的题，就算掌握（要隔一天）', 'Get one new question right tomorrow and it counts as learned (a day has to pass)');
    if (f.kind === 'recover') return zhEn(`最近答错了，${ab2BackZh(need)}回到「${to}」`, `You missed it recently. ${ab2BackEn(need)} back to “${to}”`);
    return zhEn(`新题不够了：还要 ${need} 道没做过的题才能升到「${to}」。现有的题可以接着练，状态先不变`, `Not enough new questions: “${to}” needs ${need} more you haven't seen. Keep practicing the ones available. The status stays as it is for now`);
  }
  const ab2BackZh = n => (n > 1 ? `再连对 ${n} 题就` : '再答对 1 题就');
  const ab2BackEn = n => (n > 1 ? `${n} right answers in a row bring it` : 'One right answer brings it');
  function ab2PointRow(p) {
    const st = p.state, i = ab2SKey(st.key), notes = Array.isArray(st.notes) ? st.notes : [], old = notes.indexOf('old_solid') >= 0, nt = [];
    if (st.highest && AB2_KEYS.indexOf(st.highest) > i) nt.push(zhEn(`最高到过：${ab2SName(ab2SKey(st.highest))}`, `Highest so far: ${ab2SName(ab2SKey(st.highest)).toLowerCase()}`));
    if (old) nt.push(zhEn('旧标准下已验证，再用新题确认一下', 'Passed under the old rule. Confirm with new questions'));
    if (st.proof && st.proof.kind) nt.push(st.highest && st.proof.kind === 'recover' ? zhEn(`${ab2BackZh(Number(st.proof.need) || 1)}回来`, `${ab2BackEn(Number(st.proof.need) || 1)} back`) : ab2Proof(st.proof));
    if (notes.indexOf('stale') >= 0) nt.push(zhEn('久未复测', 'Not checked for a while'));
    return `<a class="ab2-pl-r" href="#/graph/${encodeURIComponent(p.id)}" data-close><i class="ab2-dot ab2-s${i}"></i><span><b>${esc(p.title)}</b><br><span class="ab2-st"><span class="ab2-nw">${ab2SName(i)}</span>${
      st.watch ? `<u>${zhEn('需要巩固', 'Needs work')}</u>` : ''}</span></span><span class="ab2-pl-go">${old ? zhEn('确认 ›', 'Confirm ›') : st.watch ? zhEn('巩固 ›', 'Review ›') : '›'}</span>${
      nt.length ? `<span class="ab2-nt">${nt.join(' · ')}</span>` : ''}</a>`;
  }
  // 逐个看: the points tried so far, from the grammar map's own data (GET /api/next/graph?v=2, each point with its
  // status object); the ones to work on first. A map that does not send the status yet: the map itself is opened.
  let ab2Busy = false;
  async function ab2SheetPoints() {
    if (ab2Busy) return;
    ab2Busy = true;
    let g = null;
    try { g = await api('/api/next/graph?v=2'); } catch (e) { g = null; }
    ab2Busy = false;
    if (!view.querySelector('.ab2-page')) return;  // the learner went elsewhere while it loaded
    const all = [];
    ((g && g.topics) || []).forEach(t => (t.nodes || []).forEach(n => { if (n && n.state && n.state.key) all.push(n); }));
    if (!all.length) { location.hash = '#/graph'; return; }
    const rank = p => (p.state.watch ? 0 : (p.state.notes || []).indexOf('old_solid') >= 0 ? 1 : 2);
    const tried = all.filter(p => p.state.key !== 'untouched').sort((a, b) => rank(a) - rank(b) || ab2SKey(b.state.key) - ab2SKey(a.state.key));
    const rest = all.length - tried.length;
    openSheet(`<div class="stack ab2-sheet" data-ab2-sheet="points"><div class="ab2-sh-h"><h2 class="h2" id="sheetTitle">${zhEn('逐个看', 'One by one')}</h2>${ab2Close()}</div>
      <p class="small muted ab2-sh-p">${tried.length ? zhEn(`碰到过的 ${tried.length} 个，要巩固的排在前面。点一个，去看讲解和题。`, `The ${tried.length} you have met, with the ones that need work first. Tap one for its notes and questions.`)
        : zhEn('还没有碰到过的知识点。', 'No points met yet.')}</p><div class="ab2-pl">${tried.map(ab2PointRow).join('')}</div>
      <a class="ab2-lk" href="#/graph" data-close>${rest ? zhEn(`还没试过的 ${rest} 个，在知识图谱里 ›`, `Not tried yet: ${rest}. See the Grammar map ›`) : zhEn('在知识图谱里看 ›', 'See them on the Grammar map ›')}</a></div>`);
  }

  // ---- the page. One piece of HTML for every screen: .ab2-l and .ab2-r are columns sideways on a tablet only
  // (89-radar2.css), everywhere else their children are laid out by the page itself, so turning the screen draws nothing.
  function radar2View(r, route) {
    const data = ab2Data(r), sum = data.sum;
    view.innerHTML = `<div class="stack ab2-page${sum ? '' : ' ab2-nopts'}">
      <div class="ab2-l"><div class="ab2-title"><h1 class="h1">${zhEn('能力', 'Skills')}</h1><p class="ab2-lead">${ab2Lead(data.dims)}</p></div>${ab2Radar(data.dims)}${sum ? ab2Points(sum) : ''}</div>
      <div class="ab2-r">${ab2Changed(data)}${ab2Next(data)}${ab2Six(data.dims)}
        <p class="muted small ab2-about">${zhEn('等级是语流按测评估计的范围，用来安排练习，不是考试成绩。', "Levels are ranges Flow estimates from its tests, used to plan your practice. They aren't exam results.")}</p></div>
      <div id="pathSlot" class="ab2-path">${route ? pathHTML(route) : ''}</div>
      <details class="card flat fold ab2-fold" id="abFold"><summary><b>按平时练习估计</b><span class="tiny muted">近 45 天 · 8 项，含翻译和发音</span></summary><div id="abSlot"><p class="muted small"><span class="spin"></span></p></div></details></div>`;
    document.body.classList.add('wide-radar');  // the wide page on a tablet (99-zz-tablet-b5.css); route() takes it off again (clearWide)
    const page = view.querySelector('.ab2-page');
    page.querySelectorAll('.ab2-bar [data-f]').forEach(i => i.style.setProperty('flex-grow', i.dataset.f));
    if (route) pathBlock(document.getElementById('pathSlot'), route);
    page.addEventListener('click', e => {
      const t = e.target.closest('[data-dim],[data-ab2]'); if (!t || !page.contains(t)) return;
      if (t.dataset.dim) ab2SheetDim(data, t.dataset.dim);
      else if (t.dataset.ab2 === 'ladder') ab2SheetLadder(sum);
      else if (t.dataset.ab2 === 'points') ab2SheetPoints();
      else if (t.dataset.ab2 === 'seen') { save('flow-ab2-seen', S.user.id); const c = t.closest('.ab2-chg'); if (c) c.remove(); }
    });
    // 按平时练习估计, as on the page before (48-radar.js radarView): loaded when it is opened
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
  }
