  /* ---------- exam practice: a timed set at 中考 … 专八 / IELTS difficulty ---------- */
  const mmss = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  async function examView(pick) {
    const o = await api('/api/next/exam');
    // 考试冲刺 (42-sprint.js): with an exam set, the page opens on it; another exam opens in the list as before.
    let cur = null;
    // B9's batch 3 (the user, 2026-11-26; ui-refine/batch23/exam-*.png): the exams in one white card, a row each: the
    // name, 「约 N 分钟 ›」 on the right, a grey line on what it asks (and the last score); the chosen one opens under its row
    const examRow = e => `<a class="ex-row" href="#/exam/${e.id}" aria-pressed="${!!(cur && cur.id === e.id)}"><span class="l">${esc(e.title)}</span><span class="m">约 ${e.minutes} 分钟 ›</span>
        <span class="d">${esc(e.blurb)}${e.history.length ? ` · 上次 ${e.history[e.history.length - 1].pct}%` : ''}</span></a>`;
    const pickList = (list, after) => list.length ? `<div class="ex-list">${list.map(e => examRow(e) + (after && cur && cur.id === e.id ? after : '')).join('')}</div>` : '';
    if (o.goal && (!pick || pick === o.goal.exam) && o.exams.some(e => e.id === o.goal.exam)) return sprintHub(o, pickList);
    cur = o.exams.find(e => e.id === pick) || null;
    // The chosen exam opens right under its own row, inside the card (with eight exams, a block under the list was a
    // scroll away); its name is the row just above, so the block is named for a screen reader only.
    const detail = cur ? `<div class="stack-s exam-cur" id="examCur" role="region" aria-label="${esc(cur.title)}">
        <ul class="steps-list small"><li>词汇 10 题：${esc(cur.book_title)}里的词，选中文意思</li><li>语法 8 题：这个考试常考的语法点</li><li>阅读 2 篇短文，4 题</li></ul>
        ${cur.trend.length ? `<div class="stack-s"><span class="tiny muted">成绩走势</span>${trendHTML(cur.trend)}</div>` : ''}
        <button class="btn primary block" id="exStart">开始一套（约 ${cur.minutes} 分钟）</button>
        ${S.user ? (o.plan && o.plan.book === cur.book ? `<p class="tiny muted">你现在就在用「${esc(cur.book_title)}」背单词（${cur.words} 词）。</p>` :
          `<div class="row"><button class="btn small" id="exBook">改用「${esc(cur.book_title)}」背单词</button><span class="tiny muted">${cur.words} 词，按遗忘曲线每天背</span></div>`) :
          '<p class="tiny muted">登录后成绩会保存，做错的题进错题本，没认出的词可以一键加进单词本。</p>'}
        ${S.user ? `<button class="btn small" type="button" id="exGoal" data-tap="exam-goal">${o.goal ? '改成我的考试' : '设为我的考试'}</button>` : ''}
        ${typesHTML(cur.id, cur.types, o.types_note)}</div>` : '';
    // Signed in without an exam: a white card says what setting it gives, the page's one green button under it (an exam
    // chosen in the list has 开始一套 for that, and 设为我的考试 in its own block)
    const invite = S.user && !o.goal && !cur ? `<section class="ex-mine" aria-labelledby="exMineH"><div class="ex-mine-h"><h2 id="exMineH">我的考试</h2><span>还没设定</span></div>
        <b class="ex-mine-q">在准备哪个考试？</b><p>设好考试和日期，这一页就是你的备考主页：倒计时、每天该背多少词、成绩走势和题型专练。</p></section>
      <button class="btn primary block ex-go" type="button" id="exInvite" data-tap="exam-goal">设定我的考试</button>` : '';
    view.innerHTML = `<div class="ex-page"><h1 class="h1">考试练习</h1>
        <p class="ex-note">${esc(o.note)}</p>
      ${invite}${cur ? '' : '<p class="ex-h">选一个考试开始 · 每套约 12–20 分钟</p>'}
      ${pickList(o.exams, detail)}</div>`;
    drawTrends();
    const inv = document.getElementById('exInvite'); if (inv) inv.onclick = () => examGoalSheet(() => examView());
    if (!cur) return;
    requestAnimationFrame(() => { const d = document.getElementById('examCur'); if (d && d.getBoundingClientRect().bottom > innerHeight) d.scrollIntoView({ block: 'nearest', behavior: REDUCED ? 'auto' : 'smooth' }); });
    document.getElementById('exStart').onclick = () => examPaper(cur.id);
    const mine = document.getElementById('exGoal');
    if (mine) mine.onclick = async () => {
      try { await api('/api/next/exam/goal', { exam: cur.id, date: '' }); await refreshHome(); toast(`我的考试：${cur.short}。填上日期就能倒计时`); examView(cur.id); }
      catch (e) { toast(e.message); }
    };
    const book = document.getElementById('exBook');
    if (book) book.onclick = async () => {
      const p = o.plan || { daily_new: 10, retention: 0.9 };
      try { await api('/api/next/vocab/plan', { book: cur.book, daily_new: p.daily_new, retention: p.retention }); toast(`已改用「${cur.book_title}」，明天起每天背 ${p.daily_new} 个新词`); examView(pick); }
      catch (e) { toast(e.message); }
    };
  }
  async function examPaper(exam) {
    const from = location.hash, p = await api('/api/next/exam/paper', { exam });
    if (location.hash !== from) return;  // another page was gone to while the paper was on its way: that page stays
    const ans = { vocab: [], grammar: [], reading: [] };
    const started = Date.now();
    let n = 0;
    // a word's meanings are Chinese on purpose (data-zh); the grammar and reading options are English
    const q = (key, i, prompt, options, map, sub) => {
      const k = n++;
      return `<div class="q gq" data-key="${key}" data-i="${i}"><div class="q-ask"><div class="prompt">${k + 1}. ${prompt}</div>${sub || ''}</div>
        ${options.map((x, j) => `<button class="ans" data-o="${map ? map[j] : j}"><span class="k">${'ABCD'[j]}</span><span${key === 'vocab' ? ' data-zh' : ''}>${esc(x)}</span></button>`).join('')}</div>`;
    };
    const part = pt => {
      if (pt.key === 'vocab') return pt.items.map((x, i) => q('vocab', i, `<b class="en">${esc(x.word)}</b>`, x.options, null, x.phonetic ? `<div class="tiny muted">${phHTML(x.phonetic)}</div>` : '')).join('');
      if (pt.key === 'grammar') return pt.items.map((x, i) => q('grammar', i, esc(x.prompt), x.options, x.map)).join('');
      let i = 0;
      return pt.passages.map(ps => `<article class="stack-s"><div class="xp-text"><h3 class="h3">${esc(ps.title)} ${aiTag()}</h3><div class="exam-passage">${esc(ps.body)}</div></div>
        ${ps.items.map(x => q('reading', i++, esc(x.prompt), x.options)).join('')}</article>`).join('');
    };
    const total = p.parts.reduce((s, pt) => s + (pt.items ? pt.items.length : pt.passages.reduce((a, ps) => a + ps.items.length, 0)), 0);
    view.innerHTML = `<div class="stack"><div class="exam-bar"><b>${esc(p.title)} · 练习</b><span class="clock" id="exClock" aria-live="off">0:00</span></div>
      ${p.parts.map(pt => `<section class="exam-part"><h2 class="h2">${esc(pt.title)}</h2><p class="tiny muted">${esc(pt.hint)}</p>${pt.key === 'grammar' ? aiMark('题目和解析由 AI 辅助编写') : ''}${part(pt)}</section>`).join('')}
      <button class="btn primary block" id="exDone">交卷</button><p class="tiny muted">建议 ${p.minutes} 分钟内完成；超时也可以交卷，只是会标出来。</p></div>`;
    const clock = document.getElementById('exClock');
    view.querySelector('.exam-bar').style.top = (topBarH() + 6) + 'px';  // just under the app's top bar, whatever its height
    const tick = setInterval(() => {
      if (!document.body.contains(clock)) { clearInterval(tick); return; }
      const s = Math.round((Date.now() - started) / 1000); clock.textContent = mmss(s); clock.classList.toggle('late', s > p.minutes * 60);
    }, 1000);
    const paged = examPaged(view.firstElementChild, exam);
    view.querySelectorAll('.gq').forEach(box => box.querySelectorAll('.ans').forEach(b => b.onclick = () => {
      box.querySelectorAll('.ans').forEach(x => x.classList.toggle('chosen', x === b));
      ans[box.dataset.key][+box.dataset.i] = +b.dataset.o;
      // once the warning is up its number follows the answers (it stayed at what it was when 交卷 was first pressed)
      if (warned) { const left = total - answered(), btn = document.getElementById('exDone'); if (btn && !btn.disabled) btn.textContent = left ? `还有 ${left} 题没做，再点一次交卷` : '交卷'; }
      paged.answered(box);
    }));
    const answered = () => ['vocab', 'grammar', 'reading'].reduce((s, k) => s + ans[k].filter(x => x !== undefined && x !== null).length, 0);
    let warned = false;
    document.getElementById('exDone').onclick = async () => {
      const done = answered();
      const btn = document.getElementById('exDone');
      if (done < total && !warned) { warned = true; btn.textContent = `还有 ${total - done} 题没做，再点一次交卷`; return; }
      btn.disabled = true;
      const fill = (a, len) => Array.from({ length: len }, (_, i) => a[i] === undefined ? null : a[i]);
      const lens = { vocab: 0, grammar: 0, reading: 0 };
      p.parts.forEach(pt => { lens[pt.key] = pt.items ? pt.items.length : pt.passages.reduce((a, ps) => a + ps.items.length, 0); });
      try {
        const r = await api('/api/next/exam/submit', { paper: p.paper, seconds: Math.round((Date.now() - started) / 1000),
          answers: { vocab: fill(ans.vocab, lens.vocab), grammar: fill(ans.grammar, lens.grammar), reading: fill(ans.reading, lens.reading) } });
        clearInterval(tick); paged.end(); window.scrollTo(0, 0); examResult(p, r);
      } catch (e) { btn.disabled = false; toast(e.message); }
    };
  }
  // 考试做题 on a tablet (the shell's two widths, 02-shell.js RAIL and TOP_TABS; B8's tablet design, its batch 4): the whole
  // screen (body.focus), one question at a time. What is read is on the left (the passage, the sentence, the word), its
  // options on the right; the numbers are in the bar (answered ones green, a marked one with a dot); 上一题 and 下一题 at the
  // bottom right, 交卷 in 下一题's place on the last one. With a keyboard A–D choose and ← → move. The questions are the
  // long page's own elements shown one at a time, so a window made narrower than a tablet (Split View, a fold closed)
  // is the long page again with every answer where it was. 99-zz-tablet-b4.css lays it out.
  function examPaged(root, exam) {
    const qs = [].slice.call(root.querySelectorAll('.gq')), bar = root.querySelector('.exam-bar'), done = root.querySelector('#exDone'), note = done.nextElementSibling;
    const tablet = () => RAIL.matches || TOP_TABS.matches;
    bar.insertAdjacentHTML('afterbegin', `<a class="xp-quit xp-only" href="#/exam/${esc(exam)}"><span aria-hidden="true">✕</span> <span>结束</span></a>`);
    bar.insertAdjacentHTML('beforeend', `<nav class="xp-nav xp-only" aria-label="题号">${qs.map((x, i) => `<button type="button" data-n="${i}">${i + 1}</button>`).join('')}</nav>
      <button class="link xp-hand xp-only" type="button">交卷</button>`);
    root.insertAdjacentHTML('beforeend', `<div class="xp-foot xp-only"><button class="link xp-prev" type="button"><span aria-hidden="true">‹</span> 上一题</button>
      <button class="btn primary xp-next" type="button">下一题</button><span class="xp-keys" aria-hidden="true">按 A–D 选 · ← → 换题</span></div>`);
    const count = document.createElement('div'), flag = document.createElement('button');
    count.className = 'xp-count xp-only'; flag.className = 'xp-flag xp-only'; flag.type = 'button'; flag.setAttribute('aria-pressed', 'false');
    flag.innerHTML = '<span aria-hidden="true">☆</span> <span>标记，交卷前再看</span>';
    // A question with no text beside it has the questions of its part as a list (beside it sideways, under it upright):
    // the number, its line, the answer chosen or 未答, the mark; the one on screen is lit and a tap goes to another.
    const list = document.createElement('nav'); list.className = 'xp-list xp-only'; list.setAttribute('aria-label', zhEn('这一部分的题', 'Questions in this part'));
    const line = x => { const p = x.querySelector('.prompt'); return p ? p.textContent.replace(/^\s*\d+\.\s*/, '').trim() : ''; };
    const letter = x => { const o = [].slice.call(x.querySelectorAll('.ans')).findIndex(b => b.classList.contains('chosen')); return o < 0 ? '' : 'ABCD'[o]; };
    const drawList = () => {
      const part = qs[at].closest('.exam-part');
      list.innerHTML = `<b class="xp-list-h">${zhEn('这一部分的题', 'Questions in this part')}</b>` + qs.map((x, i) => { if (x.closest('.exam-part') !== part) return '';
        const a = letter(x), f = chips[i].classList.contains('flag');
        return `<button class="xp-it${a ? ' done' : ''}" type="button" data-n="${i}"${i === at ? ' aria-current="true"' : ''}><span class="k" aria-hidden="true">${i + 1}</span><span class="t" lang="en">${esc(line(x))}</span>${
          f ? `<span class="f" role="img" aria-label="${zhEn('标记了', 'Marked')}">★</span>` : ''}<span class="a">${a || zhEn('未答', 'Not answered')}</span></button>`; }).join('');
    };
    // sideways the list scrolls in its own block (a long part): the question on screen is kept in sight there
    const inSight = () => { const c = list.querySelector('[aria-current]');
      if (c && list.scrollHeight > list.clientHeight + 1) list.scrollTop = c.offsetTop - (list.clientHeight - c.offsetHeight) / 2; };
    const nav = bar.querySelector('.xp-nav'), chips = [].slice.call(nav.children), foot = root.querySelector('.xp-foot'), next = foot.querySelector('.xp-next');
    const prev = foot.querySelector('.xp-prev'), hand = bar.querySelector('.xp-hand'), quit = bar.querySelector('.xp-quit');
    let at = 0, on = false, sure = false;
    const show = n => {
      at = Math.max(0, Math.min(qs.length - 1, n));
      const cur = qs[at], part = cur.closest('.exam-part'), art = cur.closest('article'), last = at === qs.length - 1;
      qs.forEach(x => { x.hidden = on && x !== cur; });
      root.querySelectorAll('.exam-part').forEach(x => { x.hidden = on && x !== part; });
      root.querySelectorAll('.exam-part article').forEach(x => { x.hidden = on && x !== art; });
      chips.forEach((c, i) => { if (i === at) c.setAttribute('aria-current', 'true'); else c.removeAttribute('aria-current'); });
      if (!on) return;
      const h = part.querySelector('h2'), hint = part.querySelector('h2 + p');
      count.innerHTML = `<b>${h ? h.innerHTML : ''} · <span>第 ${at + 1} 题</span> · <span>共 ${qs.length} 题</span></b>${hint ? `<span>${hint.innerHTML}</span>` : ''}`;
      cur.insertBefore(count, cur.firstChild);
      if (art) list.remove(); else { drawList(); cur.appendChild(list); inSight(); }
      cur.appendChild(flag);
      flag.setAttribute('aria-pressed', String(chips[at].classList.contains('flag')));
      prev.disabled = at === 0; next.hidden = last; done.hidden = !last; hand.hidden = last; if (last) foot.insertBefore(done, foot.querySelector('.xp-keys'));
      if (chips[at].scrollIntoView) chips[at].scrollIntoView({ block: 'nearest', inline: 'center' });
      if (TOP_TABS.matches) window.scrollTo(0, 0);
    };
    const key = e => {
      if (!sheetEl.hidden || e.metaKey || e.ctrlKey || e.altKey || e.target.matches && e.target.matches('input,textarea')) return;
      const k = e.key.length === 1 ? e.key.toUpperCase() : e.key, o = 'ABCD'.indexOf(k), b = o < 0 ? null : qs[at].querySelectorAll('.ans')[o];
      if (b) b.click(); else if (k === 'ArrowRight' && at < qs.length - 1) show(at + 1); else if (k === 'ArrowLeft' && at > 0) show(at - 1); else return;
      e.preventDefault();
      // a keyboard on a touch screen shows its keys from its first one on (html.kbd, as 复习 does: 60-review.js)
      if (TOUCH && !document.documentElement.classList.contains('kbd')) { document.documentElement.classList.add('kbd'); try { localStorage.setItem('flow-kbd', '1'); } catch (x) { /* private mode */ } }
    };
    const set = () => {
      if (!root.isConnected) { off(); return; }
      const want = tablet(); if (want === on) return;
      on = want; root.classList.toggle('exam-paged', on); document.body.classList.toggle('focus', on); document.body.classList.toggle('wide-exam', on);  // route() takes both off
      bar.style.top = on ? '' : (topBarH() + 6) + 'px';
      if (on) { try { if (TOUCH && localStorage.getItem('flow-kbd') === '1') document.documentElement.classList.add('kbd'); } catch (x) { /* private mode */ } document.onkeydown = key; }
      else { document.onkeydown = null; done.hidden = false; hand.hidden = false; root.insertBefore(done, note); count.remove(); flag.remove(); list.remove(); }
      show(at);
    };
    const listen = (q, f) => { if (q.addEventListener) q.addEventListener('change', f); else if (q.addListener) q.addListener(f); };
    const unlisten = (q, f) => { if (q.removeEventListener) q.removeEventListener('change', f); else if (q.removeListener) q.removeListener(f); };
    function off() { unlisten(RAIL, set); unlisten(TOP_TABS, set); }
    // The paper is over while its page is still the one on screen (handed in: the result takes its place with no route();
    // 结束): the whole screen and the keys are given back here. off() alone is for a paper already left, whose body
    // classes are another page's by then.
    function end() { off(); if (!on) return; on = false; root.classList.remove('exam-paged'); document.body.classList.remove('focus', 'wide-exam'); document.onkeydown = null; }
    nav.onclick = e => { const b = e.target.closest('button'); if (b) show(+b.dataset.n); };
    prev.onclick = () => show(at - 1); next.onclick = () => show(at + 1);
    flag.onclick = () => { flag.setAttribute('aria-pressed', String(chips[at].classList.toggle('flag'))); if (list.isConnected) drawList(); };
    list.onclick = e => { const b = e.target.closest('.xp-it'); if (b && +b.dataset.n !== at) { show(+b.dataset.n); if (!RAIL.matches) window.scrollTo(0, 0); } };  // upright the list is under the question
    const same = () => { hand.textContent = done.disabled ? '交卷' : done.textContent; };  // 交卷 at the top says what the button says (还有 N 题没做…)
    hand.onclick = () => { done.click(); same(); };
    // Leaving with answers on the page is asked once more: nothing of a paper not handed in is kept. The paper was opened
    // by a button, not a link, so the exam's own page is often this very address: then it is drawn again (no hashchange).
    quit.onclick = e => {
      e.preventDefault();
      if (!sure && root.querySelector('.ans.chosen')) { sure = true; quit.lastElementChild.textContent = '再点一次离开，答案不保存'; return; }
      end(); if (!samePage('#/exam/' + exam)) root.hidden = true;  // on the way to another address the old page stays up till the new one is drawn: not the paper unfolded
    };
    listen(RAIL, set); listen(TOP_TABS, set); set();
    return { answered: box => { const i = qs.indexOf(box); if (i >= 0) chips[i].classList.add('done'); if (list.isConnected) drawList(); same(); }, end };
  }
  // to an address that may be the one the page is already at (a paper and its result are drawn without one of their own)
  function samePage(hash) { const same = location.hash === hash; if (same) { window.scrollTo(0, 0); route(); } else location.hash = hash; return same; }
  function examResultBack() {
    const a = view.querySelector('a.btn.ghost[href^="#/exam/"]');
    if (a) a.onclick = e => { if (location.hash === a.getAttribute('href')) { e.preventDefault(); window.scrollTo(0, 0); route(); } };
  }
  function examResult(p, r) {
    const missed = r.vocab.filter(v => !v.correct), gmiss = r.grammar.filter(g => !g.correct);
    const nodes = [...new Map(gmiss.map(g => [g.node, g.node_title])).entries()];
    // Older servers use zero for both an instant submission and a rejected duration.
    const timed = r.seconds_valid == null ? r.seconds > 0 : r.seconds_valid;
    const late = r.seconds > r.minutes * 60;
    const mistakes = r.saved && r.mistakes;
    view.innerHTML = `<div class="stack"><div><span class="kicker">${esc(r.title)} · 练习结果</span><h1 class="h1">${r.total} 题做对 ${r.score} 题（${r.pct}%）</h1>
        <p class="muted small">${!timed ? zhEn('本次用时无法确认。', 'Elapsed time unavailable.') : zhEn(`用时 ${mmss(r.seconds)}${late ? `，比建议的 ${r.minutes} 分钟多了 ${mmss(r.seconds - r.minutes * 60)}` : `，在建议的 ${r.minutes} 分钟以内`}。`,
          `Time: ${mmss(r.seconds)}, ${late ? `${mmss(r.seconds - r.minutes * 60)} over the suggested ${r.minutes} min` : `within the suggested ${r.minutes} min`}.`)}</p>
        ${mistakes && mistakes.attempted_wrong ? `<p class="small muted">${zhEn(
          `本次答错 ${mistakes.attempted_wrong} 题，其中 ${mistakes.logged} 题已记入错题本。`,
          `Wrong answers recorded in your mistake log — ${mistakes.logged} of ${mistakes.attempted_wrong}.`)}</p>` : ''}</div>
      <div class="exam-score">${r.parts.map(x => `<div><span class="tiny muted">${esc(x.title)}</span><b>${x.right}/${x.of}</b></div>`).join('')}</div>
      ${r.history.length > 1 ? `<div class="stack-s"><span class="tiny muted">成绩走势</span>${trendHTML(r.history.map(x => ({ pct: x.pct, day: x.day || new Date((x.created + 8 * 3600) * 1000).toISOString().slice(0, 10),  // China's date, never UTC's
        parts: Object.fromEntries(x.parts.filter(t => t.of).map(t => [t.key, Math.round(100 * t.right / t.of)])) })))}</div>` : ''}
      ${missed.length ? `<div class="section stack-s"><h2 class="h2">没认出的 ${missed.length} 个词</h2>${aiVoiceNote('读音由 AI 合成')}<div class="plist">${missed.map(v => `<div class="crow">${sayIcon(`data-say="${esc(v.word)}"`, '朗读 ' + v.word)}<span><span class="en">${esc(v.word)}</span><span class="tiny muted" data-zh>${esc(v.answer)}</span></span></div>`).join('')}</div>
        ${S.user ? '<button class="btn" id="exAdd">全部加进单词本</button>' : ''}</div>` : ''}
      ${nodes.length ? `<div class="section stack-s"><h2 class="h2">要补的语法点</h2>${r.saved ? '' : '<p class="small muted">登录后错题会进错题本。</p>'}
        <div class="plist">${nodes.map(([id, t]) => `<a class="nrow st st-watch" href="#/graph/${encodeURIComponent(id)}"><i class="dot" aria-hidden="true"></i><span class="t"><b>${esc(t)}</b></span><span></span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div></div>` : ''}
      <details class="section"><summary class="small">看语法和阅读的解析</summary><div class="stack-s">${aiMark('题目和解析由 AI 辅助编写')}
        ${r.grammar.map((g, i) => { const it = p.parts.find(x => x.key === 'grammar').items[i]; const right = it.options[it.map.indexOf(g.answer)];
          return `<div class="pit"><div class="small">${esc(it.prompt)}</div><div class="${g.correct ? 'good' : 'bad'} small">${g.correct ? '✓ 答对' : '✗ 答案'}：${esc(right)}</div><div class="tiny muted" data-zh>${esc(g.explanation)}</div></div>`; }).join('')}
        ${(() => { const rp = p.parts.find(x => x.key === 'reading'); if (!rp) return ''; const items = rp.passages.flatMap(ps => ps.items);
          return r.reading.map((x, i) => `<div class="pit"><div class="small">${esc(items[i].prompt)}</div><div class="${x.correct ? 'good' : 'bad'} small">${x.correct ? '✓ 答对' : '✗ 答案'}：${esc(items[i].options[x.answer])}</div>${x.evidence ? `<div class="tiny muted">原文依据：${esc(x.evidence)}</div>` : ''}</div>`).join(''); })()}
      </div></details>
      <div class="row"><button class="btn primary" id="exAgain">再来一套</button><a class="btn ghost" href="#/exam/${esc(r.exam)}">回到考试练习</a></div></div>`;
    examResultBack();  // 回到考试练习 from a paper opened on the exam's own page: the same address, so the link alone did nothing
    drawTrends();
    announce(`练习结果：${r.total} 题做对 ${r.score} 题`);
    // a word's own recording, as in the word books; the voice only for a word without one
    view.querySelectorAll('[data-say]').forEach(b => b.onclick = () => {
      const v = missed.find(x => x.word === b.dataset.say);
      if (v && v.audio && (v.audio.us || v.audio.uk)) CLIP.word({ text: v.word, audio: v.audio }); else TTS.word(b.dataset.say);
    });
    const add = document.getElementById('exAdd');
    if (add) add.onclick = async () => {
      add.disabled = true;
      try { const x = await api('/api/next/vocab/add', { items: missed.map(v => ({ word: v.word })) }); add.textContent = x.added ? `已加入 ${x.added} 个词` : '这些词都已经在单词本里了'; }
      catch (e) { add.disabled = false; toast(e.message); }
    };
    document.getElementById('exAgain').onclick = () => examPaper(r.exam);
  }
