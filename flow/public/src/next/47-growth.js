  /* ---------- my progress: this month against the last, and milestones that only count up ---------- */
  // 随身听，记住了多少 (路径 × 场景 第一期 2f; the user, 2026-12-01: 记得住、有效果才是检验真理的唯一标准). From the quick
  // recall the day after a lesson (B2's 2e): by the form a word was heard in, beside words of the same batch that were
  // not heard. A learner gets three words a day, so the numbers jump: under 30 checks only how many so far, no
  // percentage; a row with fewer than 10 of its own says so; the sentence that names a winner is written only when
  // both sides have 15 and are 10 points apart. Nothing at all without the key (the switch off, B2's figures not there
  // yet) or when the learner has neither listened nor been asked.
  function growListen(x) {
    if (!x || (!x.probes && !(x.heard && x.heard.days))) return '';
    const h = x.heard || {}, mins = h.minutes || 0;
    const time = mins >= 60 ? zhEn(`${Math.floor(mins / 60)} 小时 ${mins % 60} 分`, `${Math.floor(mins / 60)} h ${mins % 60} min`) : zhEn(`${mins} 分钟`, `${mins} min`);
    const heard = h.days ? zhEn(`近半年听了 ${h.days} 天 · ${time}`, `${qty(h.days, '天', 'day')} in the last six months · ${time}`) : '';  // the record's 180 days, not the page's month
    const head = `<div class="row between"><h2>随身听，记住了多少</h2>${heard ? `<span class="tiny muted">${heard}</span>` : ''}</div>`;
    const need = x.need || 30;
    if (!x.enough) return `<section class="card flat grow-listen">${head}
      <p class="small gl-wait">${zhEn(`还在攒数据：抽查了 ${x.probes || 0} 次，到 ${need} 次再告诉你。`, `Still gathering: ${x.probes || 0} of ${need} checks so far.`)}</p>
      <span class="vbar"><i data-w="${Math.min(100, Math.round((x.probes || 0) / need * 100))}"></i></span></section>`;
    const rate = r => r.n ? Math.round(r.right / r.n * 100) : 0;
    const line = (label, r, mine) => `<div class="gl-row${mine ? ' mine' : ''}"><span class="t">${esc(label)}</span><b class="num${r.n >= 10 ? '' : ' few'}">${r.n >= 10 ? zhEn(`第二天 ${rate(r)}%`, `${rate(r)}% next day`) : '次数还少'}</b>
      <span class="vbar"><i data-w="${r.n >= 10 ? rate(r) : 0}"></i></span></div>`;
    const NAME = { recall: zhEn('单词回想', 'Word recall') };  // the server names a form in Chinese; the ones the page knows it names itself
    const forms = (x.forms || []).filter(f => f && f.n).map(f => Object.assign({}, f, { label: NAME[f.key] || f.label })), c = x.control || { n: 0, right: 0 };
    const best = forms.filter(f => f.n >= 15 && c.n >= 15 && rate(f) - rate(c) >= 10).sort((a, b) => rate(b) - rate(a))[0];
    const said = best ? zhEn(`${esc(best.label)}对你管用。`, `${esc(best.label)} works for you.`) : c.n >= 15 && forms.some(f => f.n >= 15) ? '和只在桌前背的差别不大，再多听一阵看看。' : '';
    return `<section class="card flat grow-listen">${head}${forms.map(f => line(f.label, f, true)).join('')}${c.n ? line(zhEn('没听过、只在桌前背的', 'Not heard, desk only'), c, false) : ''}
      <p class="tiny muted gl-note">${said}${zhEn(`按 ${x.probes} 次抽查算（语流估算）。`, ` From ${x.probes} checks (Flow's estimate).`)}</p></section>`;
  }
  async function growthView(month) {
    if (!S.user) return needLogin('登录后可以看到每个月的进步。');
    const d = await api('/api/next/growth' + (month ? '?month=' + encodeURIComponent(month) : ''));
    // The page in four blocks (B9, 2026-11-26; the user on the mock-ups: 完全做，按照现在的效果图): one sentence for the month,
    // the other seven figures a row each, the three milestones nearest to done (the rest folded under them), the way to
    // 周报. The theme colour marks what grew and the bars; the month is changed with the two arrows on the right.
    const n = d.now, b = d.before, num = v => v == null ? '—' : v.toLocaleString();
    const more = k => b[k] == null || n[k] == null ? '' : n[k] > b[k] ? zhEn(`多 ${(n[k] - b[k]).toLocaleString()}`, `+${(n[k] - b[k]).toLocaleString()}`)
      : n[k] < b[k] ? zhEn(`上月 ${b[k].toLocaleString()}`, `was ${b[k].toLocaleString()}`) : '';
    const row = (k, icon, label, text) => `<div class="gtile grow-row">${fi(icon)}<span class="t">${label}</span><b>${n[k] == null ? '—' : text(num(n[k]))}</b><span class="d tiny muted">${more(k)}</span></div>`;
    const cur = d.current;  // the server's this month (China time): on the 1st and last day a device elsewhere is a month off
    const ym = d.month.split('-').map(Number), nextYm = ym[1] === 12 ? `${ym[0] + 1}-01` : `${ym[0]}-${String(ym[1] + 1).padStart(2, '0')}`, atNow = d.month >= cur;
    const arrow = p => `<svg viewBox="0 0 12 12" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${p}"/></svg>`;
    const days = n.days == null || b.days == null ? ''
      : n.days > b.days ? `<span class="up">${zhEn(`比上个月多 ${n.days - b.days} 天`, `${qty(n.days - b.days, '天', 'day')} more than last month`)}</span>`
      : n.days < b.days ? zhEn(`上个月 ${b.days} 天`, `Last month: ${qty(b.days, '天', 'day')}`) : '和上个月一样';
    // a figure with its unit: 「1,200 词」 / "1,200 words" (v is the figure as written, k picks the singular)
    const unit = (k, v, zh, one) => zhEn(`${v} ${zh}`, `${v} ${n[k] === 1 ? one : one + 's'}`);
    const mile = (m, k) => `<div class="mile${m.done ? ' done' : ''} pop-in" data-k="${k}"><div class="r"><b>${m.done ? '<span class="mi" aria-hidden="true">✓</span>' : ''}${esc(m.title)}</b><span class="tiny muted">${m.have.toLocaleString()} / ${m.need.toLocaleString()} ${esc(m.unit)}</span></div>
      <span class="vbar"><i data-w="${Math.min(100, Math.round(m.have / m.need * 100))}"></i></span></div>`;
    const open = d.milestones.filter(m => !m.done).sort((x, y) => y.have / y.need - x.have / x.need), near = open.slice(0, 3);
    const rest = d.milestones.filter(m => near.indexOf(m) < 0);
    view.innerHTML = `<div class="stack grow-page"><div><h1 class="h1">我的进步</h1>
        <div class="grow-top"><span class="small muted">${d.month === cur ? '只和自己的上个月比' : `<a class="link" href="#/growth">回到本月</a>`}</span>
          <span class="grow-mon"><a href="#/growth/${encodeURIComponent(d.prev)}" aria-label="上个月">${arrow('M7.5 2.5 4 6l3.5 3.5')}</a><b>${esc(d.label)}</b>${atNow ? `<span class="off" aria-hidden="true">${arrow('M4.5 2.5 8 6 4.5 9.5')}</span>` : `<a href="#/growth/${encodeURIComponent(nextYm)}" aria-label="下个月">${arrow('M4.5 2.5 8 6 4.5 9.5')}</a>`}</span></div></div>
      <section class="card flat gtile grow-hero"><p class="tiny muted">${d.month === cur ? '这个月' : esc(d.label)}</p><h2>${n.days == null ? '还没有记录' : zhEn(`学了 ${n.days} 天`, `${qty(n.days, '天', 'day')} of study`)}</h2>${days ? `<p class="small muted">${days}</p>` : ''}</section>
      <section class="card flat grow-rows">${row('words_read', 'read', '读了', v => unit('words_read', v, '词', 'word'))}${row('materials', 'layers', '学完的材料', v => unit('materials', v, '篇', 'text'))}${row('wpm', 'gauge', '阅读速度', v => zhEn(`每分钟 ${v} 词`, `${v} wpm`))}
        ${row('reviews', 'again', zhEn('复习', 'Reviews'), v => unit('reviews', v, '次', 'review'))}${row('new_words', 'spark', '新学的词', v => unit('new_words', v, '个', 'word'))}${row('grammar_checks', 'graph', '语法做题', v => unit('grammar_checks', v, '题', 'question'))}${row('speaking', 'mic', '开口说', v => unit('speaking', v, '次', 'time'))}</section>
      ${growListen(d.listen)}
      <section class="card flat grow-miles"><div class="row between"><h2>${near.length ? '快到的里程碑' : '里程碑'}</h2><span class="small muted">已达成 ${d.reached} / ${d.total}</span></div>
        <div class="miles">${near.map(mile).join('')}</div>
        ${rest.length ? `<details class="grow-all"${near.length ? '' : ' open'}><summary>全部 ${d.total} 个<svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5"/></svg></summary><div class="miles">${rest.map((m, k) => mile(m, k + near.length)).join('')}</div></details>` : ''}</section>
      <a class="grow-link" href="#/report">${fi('week')}<b>周报</b><span class="go">最近 7 天 ›</span></a>
      <p class="tiny muted grow-note">${esc(d.note)}</p></div>`;
    view.querySelectorAll('.pop-in').forEach(el => el.style.setProperty('--d', Math.min(10, Number(el.dataset.k)) * 60 + 'ms'));
    requestAnimationFrame(() => requestAnimationFrame(() => view.querySelectorAll('.vbar i').forEach(i => { i.style.width = i.dataset.w + '%'; })));
  }
