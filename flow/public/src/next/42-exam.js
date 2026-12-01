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
        <ul class="steps-list small">${cur.parts ? cur.parts.map(x => `<li>${esc(x.title)}：约 ${x.minutes} 分钟</li>`).join('')
          : `<li>词汇 10 题：${esc(cur.book_title)}里的词，选中文意思</li><li>语法 8 题：这个考试常考的语法点</li><li>阅读 2 篇短文，4 题</li>`}</ul>
        ${cur.trend.length ? `<div class="stack-s"><span class="tiny muted">成绩走势</span>${trendHTML(cur.trend)}</div>` : ''}
        <button class="btn primary block" id="exStart">开始一套（约 ${cur.minutes} 分钟）</button>
        ${S.user ? (o.plan && o.plan.book === cur.book ? `<p class="tiny muted">你现在就在用「${esc(cur.book_title)}」背单词（${cur.words} 词）。</p>` :
          `<div class="row"><button class="btn small" id="exBook">改用「${esc(cur.book_title)}」背单词</button><span class="tiny muted">${cur.words} 词，按遗忘曲线每天背</span></div>`) :
          cur.parts ? '<p class="tiny muted">登录后才有写作和翻译（交卷后由 AI 批改），成绩也会保存，错题进错题本。</p>'
          : '<p class="tiny muted">登录后成绩会保存，做错的题进错题本，没认出的词可以一键加进单词本。</p>'}
        ${S.user ? `<button class="btn small" type="button" id="exGoal" data-tap="exam-goal">${o.goal ? '改成我的考试' : '设为我的考试'}</button>` : ''}
        ${typesHTML(cur.id, cur.types, o.types_note)}</div>` : '';
    // Signed in without an exam: a white card says what setting it gives, the page's one green button under it (an exam
    // chosen in the list has 开始一套 for that, and 设为我的考试 in its own block)
    const invite = S.user && !o.goal && !cur ? `<section class="ex-mine" aria-labelledby="exMineH"><div class="ex-mine-h"><h2 id="exMineH">我的考试</h2><span>还没设定</span></div>
        <b class="ex-mine-q">在准备哪个考试？</b><p>设好考试和日期，这一页就是你的备考主页：倒计时、每天该背多少词、成绩走势和题型专练。</p></section>
      <button class="btn primary block ex-go" type="button" id="exInvite" data-tap="exam-goal">设定我的考试</button>` : '';
    view.innerHTML = `<div class="ex-page"><h1 class="h1">考试练习</h1>
        <p class="ex-note">${esc(o.note)}</p>
      ${invite}${cur ? '' : '<p class="ex-h">选一个考试开始 · 每个考试右边写着一套要多久</p>'}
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
  // 四级、六级's set (exam_service FULL, PRODUCT-CHANGES 第 6 条): the paper's parts in its order, 写作 → 听力 → 阅读（选词填空、
  // 长篇匹配、仔细阅读）→ 翻译, the intro saying what it covers. 听力 plays as in 能力测评 (48-radar.js): a recording when
  // there is one, else the server's voice sentence by sentence; twice at most, the text not shown. 选词填空 and 长篇匹配 are
  // 题型专练's blocks (typeSet, 42-sprint.js). 写作 and 翻译 are marked after the set is handed in, by 写作批改
  // (POST /api/next/writing with exam_paper, writing_service), and shown in the result as 写作批改 shows them.
  const EX_KEYS = ['vocab', 'grammar', 'listening', 'reading'];
  const exWords = t => (t.match(/[A-Za-z]+(?:'[A-Za-z]+)?/g) || []).length;
  // the passage playing now: another one started stops it, and its button comes back (NAR.stop drops its end callback)
  let exPlaying = null;
  function examListen(ps, box) {
    const play = box.querySelector('[data-play]'), note = box.querySelector('[data-note]'), count = box.querySelector('[data-plays]');
    let plays = 0;
    const voices = ps.audio.voices || [];
    const load = () => voices.length ? NAR.load(ps.pack, voices.includes(S.voice) ? S.voice : voices[0], ps.audio.version) : Promise.resolve(false);
    play.onclick = async () => {
      if (plays >= 2) return; plays++; play.disabled = true; play.textContent = '正在播放…';
      if (exPlaying) exPlaying();
      NAR.stop(); TTS.stop(); LONG.stop();
      let over = false;
      const done = () => {
        if (exPlaying === done) exPlaying = null;
        if (over || !play.isConnected) return; over = true;
        play.disabled = plays >= 2; play.textContent = plays >= 2 ? '已经听了两遍' : '▶ 再听一遍'; count.textContent = `已听 ${plays} / 2 遍`;
      };
      exPlaying = done;
      // two passages on one page share the one recording player: each is loaded when its own button is tapped
      let ready = false;
      try { ready = await load(); } catch (e) { ready = false; }  // no recording after all: the server's voice below
      if (ready) { NAR.play(0, null, null, done); return; }
      LONG.start({ key: '', texts: splitSentences(ps.body.replace(/^(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?|[A-Z]):\s+/gm, '')), nm: null, pack: ps.pack, title: zhEn('考试练习 · 听力', 'Exam practice · Listening'),
        onState: (state, i, why) => { if (note.isConnected) { note.textContent = why || ''; note.hidden = !why; } if (state === 'idle') done(); },
        onDone: done }, 0);
    };
  }
  async function examPaper(exam) {
    const p = await api('/api/next/exam/paper', { exam });
    const ans = { vocab: [], grammar: [], reading: [], listening: [] }, sets = {};
    const started = Date.now();
    let n = 0;
    // a word's meanings are Chinese on purpose (data-zh); the grammar and reading options are English
    const q = (key, i, prompt, options, map, sub) => {
      const k = n++;
      return `<div class="q gq" data-key="${key}" data-i="${i}"><div class="prompt">${k + 1}. ${prompt}</div>${sub || ''}
        ${options.map((x, j) => `<button class="ans" data-o="${map ? map[j] : j}"><span class="k">${'ABCD'[j]}</span><span${key === 'vocab' ? ' data-zh' : ''}>${esc(x)}</span></button>`).join('')}</div>`;
    };
    const part = pt => {
      if (pt.key === 'vocab') return pt.items.map((x, i) => q('vocab', i, `<b class="en">${esc(x.word)}</b>`, x.options, null, x.phonetic ? `<div class="tiny muted">${esc(x.phonetic)}</div>` : '')).join('');
      if (pt.key === 'grammar') return pt.items.map((x, i) => q('grammar', i, esc(x.prompt), x.options, x.map)).join('');
      if (pt.key === 'writing') {
        const t = pt.task;
        return `<div class="card flat stack-s"><b lang="en">${esc(t.title)}</b><p class="small" lang="en">${esc(t.prompt)}</p><p class="tiny muted" data-zh>${esc(t.zh)}</p>
            <span class="tiny muted">${esc(pt.source)} · 至少 ${t.words[0]} 词，不超过 ${t.words[1]} 词</span></div>
          <textarea id="exWrite" data-draft="exam-${esc(t.id)}" aria-label="你的作文" rows="12" maxlength="4000" lang="en" placeholder="Write here…"></textarea><span class="counter" id="exWriteN">0 词</span>`;
      }
      if (pt.key === 'translation') return `<div class="card flat stack-s"><div class="exam-passage" lang="zh-CN" data-zh>${esc(pt.task.zh)}</div><span class="tiny muted">${esc(pt.source)}</span></div>
          <textarea id="exTrans" data-draft="exam-${esc(pt.task.id)}" aria-label="你的英文译文" rows="8" maxlength="1500" lang="en" placeholder="译成英文…"></textarea>`;
      if (pt.key === 'banked' || pt.key === 'match') {
        const a = Array(pt.set.items.length).fill(null), t = sets[pt.key] = { s: pt.set, ans: a, ...typeSet(pt.set, a) };
        return `<div class="xt" data-set="${pt.key}">${pt.set.title ? `<p class="tiny muted" lang="en">${esc(pt.set.title)}</p>` : ''}${t.html}</div>`;
      }
      let i = 0;
      if (pt.key === 'listening') return pt.passages.map((ps, k) => `<article class="stack-s ex-listen" data-pass="${k}"><h3 class="h3">第 ${k + 1} 段录音 ${aiTag()}</h3>
          <button class="btn block" type="button" data-play>▶ 播放录音</button><p class="tiny muted" data-note role="status" hidden></p><p class="tiny muted" data-plays></p>
          ${ps.items.map(x => q('listening', i++, esc(x.prompt), x.options)).join('')}</article>`).join('');
      return pt.passages.map(ps => `<article class="stack-s"><h3 class="h3">${esc(ps.title)} ${aiTag()}</h3><div class="exam-passage">${esc(ps.body)}</div>
        ${ps.items.map(x => q('reading', i++, esc(x.prompt), x.options)).join('')}</article>`).join('');
    };
    const sized = pt => pt.items ? pt.items.length : pt.passages ? pt.passages.reduce((a, ps) => a + ps.items.length, 0) : pt.set ? pt.set.items.length : 0;
    const total = p.parts.reduce((s, pt) => s + sized(pt), 0);
    const head = pt => p.full ? `<div class="row between"><h2 class="h2">${esc(pt.title)}</h2><span class="tiny muted">约 ${pt.minutes} 分钟</span></div>` : `<h2 class="h2">${esc(pt.title)}</h2>`;
    const marks = pt => pt.key === 'grammar' || pt.key === 'banked' || pt.key === 'match' ? aiMark('题目和解析由 AI 辅助编写') : pt.key === 'listening' ? aiVoiceNote('录音由 AI 合成') : '';
    view.innerHTML = `<div class="stack"><div class="exam-bar"><b>${esc(p.title)} · 练习</b>${p.full ? '<span class="tiny muted" id="exNow"></span>' : ''}<span class="clock" id="exClock" aria-live="off">0:00</span></div>
      ${p.intro ? `<div class="card sunk stack-s ex-intro"><p class="small">${esc(p.intro)}</p><span class="tiny muted">${esc(p.note)}</span></div>` : ''}
      ${p.parts.map(pt => `<section class="exam-part" data-part="${pt.key}" data-minutes="${pt.minutes || 0}">${head(pt)}<p class="tiny muted">${esc(pt.hint)}</p>${marks(pt)}${part(pt)}</section>`).join('')}
      <button class="btn primary block" id="exDone">交卷</button><p class="tiny muted">建议 ${p.minutes} 分钟内完成；超时也可以交卷，只是会标出来。</p></div>`;
    const clock = document.getElementById('exClock'), now = document.getElementById('exNow');
    const barEl = view.querySelector('.exam-bar');
    barEl.style.top = (topBarH() + 6) + 'px';  // just under the app's top bar, whatever its height
    // 四六级: which part is on screen and its suggested minutes, by the clock (each part's own time, as in the paper)
    const sections = [...view.querySelectorAll('.exam-part')];
    const onScreen = () => {
      if (!now || !now.isConnected) return;
      const line = barEl.getBoundingClientRect().bottom + 8;
      const cur = sections.filter(x => x.getBoundingClientRect().top <= line).pop() || sections[0];
      now.textContent = cur ? `${cur.querySelector('h2').textContent} · 约 ${cur.dataset.minutes} 分钟` : '';
    };
    if (now) { onScreen(); addEventListener('scroll', onScreen, { passive: true }); }
    const tick = setInterval(() => {
      if (!document.body.contains(clock)) { clearInterval(tick); removeEventListener('scroll', onScreen); return; }
      const s = Math.round((Date.now() - started) / 1000); clock.textContent = mmss(s); clock.classList.toggle('late', s > p.minutes * 60);
    }, 1000);
    view.querySelectorAll('.gq[data-key]').forEach(box => box.querySelectorAll('.ans').forEach(b => b.onclick = () => {
      box.querySelectorAll('.ans').forEach(x => x.classList.toggle('chosen', x === b));
      ans[box.dataset.key][+box.dataset.i] = +b.dataset.o;
    }));
    Object.keys(sets).forEach(k => sets[k].bind(view.querySelector(`[data-set="${k}"]`)));
    const lp = p.parts.find(x => x.key === 'listening');
    if (lp) view.querySelectorAll('.ex-listen').forEach(box => examListen(lp.passages[+box.dataset.pass], box));
    const essay = document.getElementById('exWrite'), essayN = document.getElementById('exWriteN'), trans = document.getElementById('exTrans');
    if (essay) { const w = p.parts.find(x => x.key === 'writing').task.words, count = () => { const k = exWords(essay.value); essayN.textContent = `${k} 词`; essayN.classList.toggle('warn', k > w[1]); };
      essay.addEventListener('input', count); count(); }
    let warned = false;
    document.getElementById('exDone').onclick = async () => {
      const done = EX_KEYS.reduce((s, k) => s + ans[k].filter(x => x !== undefined && x !== null).length, 0) + Object.values(sets).reduce((s, t) => s + t.ans.filter(x => x != null).length, 0);
      const btn = document.getElementById('exDone');
      const unwritten = [essay && exWords(essay.value) < 10 ? zhEn('写作', 'Writing') : '', trans && exWords(trans.value) < 2 ? zhEn('翻译', 'Translation') : ''].filter(Boolean);
      if ((done < total || unwritten.length) && !warned) {
        warned = true; btn.textContent = done < total ? `还有 ${total - done} 题没做，再点一次交卷` : `${listJoin(unwritten)}还没写，再点一次交卷`; return;
      }
      btn.disabled = true; NAR.stop(); TTS.stop(); LONG.stop();
      const fill = (a, len) => Array.from({ length: len }, (_, i) => a[i] === undefined ? null : a[i]);
      const answers = {};
      p.parts.forEach(pt => { if (EX_KEYS.includes(pt.key)) answers[pt.key] = fill(ans[pt.key], sized(pt)); else if (sets[pt.key]) answers[pt.key] = sets[pt.key].ans; });
      try {
        const r = await api('/api/next/exam/submit', { paper: p.paper, seconds: Math.round((Date.now() - started) / 1000), answers });
        clearInterval(tick); removeEventListener('scroll', onScreen); window.scrollTo(0, 0);
        examResult(p, r, sets, { writing: essay ? essay.value : '', translation: trans ? trans.value : '' });
      } catch (e) { btn.disabled = false; toast(e.message); }
    };
  }
  // 写作 or 翻译 of a 四六级 set, marked by 写作批改 into its box in the result (and into the set's result on the server)
  async function examWritten(p, r, key, text, box) {
    const pt = p.parts.find(x => x.key === key);
    if (!text.trim() || (key === 'writing' ? exWords(text) < 10 : exWords(text) < 2)) { box.innerHTML = `<p class="small muted">${key === 'writing' ? '作文没写（至少 10 个英文词才批改）。' : '翻译没写。'}</p>`; return; }
    box.innerHTML = `<p class="loading"><span class="spin"></span> ${key === 'writing' ? 'AI 正在批改作文…' : 'AI 正在批改译文…'}</p>`;
    const body = key === 'writing' ? { type: 'cet', text, task: `${pt.task.title}\n${pt.task.prompt} (${pt.task.words[0]}–${pt.task.words[1]} words)` } : { type: 'zh2en', text, task: pt.task.zh };
    try {
      const x = (await api('/api/next/writing', { ...body, exam_paper: r.paper, request_id: rid('exw') })).result;
      if (!box.isConnected) return;
      box.innerHTML = writeResult(x);
      box.querySelectorAll('.wr-bars i').forEach(i => { i.style.width = i.dataset.w + '%'; });
      const cp = box.querySelector('[data-wr-copy]');
      if (cp) cp.onclick = () => (navigator.clipboard ? navigator.clipboard.writeText(x.corrected) : Promise.reject()).then(() => toast('已复制改好的全文'), () => toast('长按选中全文来复制'));
      draftDone('exam-' + pt.task.id);
      const tile = view.querySelector(`.exam-score [data-k="${key}"] b`);
      if (tile) tile.textContent = key === 'writing' && x.band ? `${x.band.range}` : qty((x.fixes || []).length, '处', 'fix', 'fixes');
    } catch (e) {
      if (!box.isConnected) return;
      box.innerHTML = `<p class="small bad">没有批改：${esc(e.message)}</p><button class="btn small" type="button">再批改一次</button>`;
      box.querySelector('button').onclick = () => examWritten(p, r, key, text, box);
    }
  }
  function examResult(p, r, sets, written) {
    const missed = (r.vocab || []).filter(v => !v.correct), gmiss = (r.grammar || []).filter(g => !g.correct);
    const nodes = [...new Map(gmiss.map(g => [g.node, g.node_title])).entries()];
    const late = r.seconds > r.minutes * 60;
    const wr = r.written || [];
    const tiles = [...r.parts.map(x => `<div data-k="${x.key}"><span class="tiny muted">${esc(x.title)}</span><b>${x.right}/${x.of}</b></div>`),
      ...wr.map(k => `<div data-k="${k}"><span class="tiny muted">${esc(p.parts.find(x => x.key === k).title)}</span><b>…</b></div>`)];
    const passages = key => { const rp = p.parts.find(x => x.key === key); if (!rp || !r[key]) return ''; const items = rp.passages.flatMap(ps => ps.items);
      return r[key].map((x, i) => `<div class="pit"><div class="small">${esc(items[i].prompt)}</div><div class="${x.correct ? 'good' : 'bad'} small">${x.correct ? '✓ 答对' : '✗ 答案'}：${esc(items[i].options[x.answer])}</div>${x.evidence ? `<div class="tiny muted">原文依据：${esc(x.evidence)}</div>` : ''}</div>`).join(''); };
    const gp = p.parts.find(x => x.key === 'grammar');
    view.innerHTML = `<div class="stack"><div><span class="kicker">${esc(r.title)} · 练习结果</span><h1 class="h1">${r.total} 题做对 ${r.score} 题（${r.pct}%）</h1>
        <p class="muted small">${zhEn(`用时 ${mmss(r.seconds)}${late ? `，比建议的 ${r.minutes} 分钟多了 ${mmss(r.seconds - r.minutes * 60)}` : `，在建议的 ${r.minutes} 分钟以内`}。`,
          `Time: ${mmss(r.seconds)}, ${late ? `${mmss(r.seconds - r.minutes * 60)} over the suggested ${r.minutes} min` : `within the suggested ${r.minutes} min`}.`)}${wr.length ? '<span>写作和翻译不算在题数里，AI 批改在下面。</span>' : ''}</p></div>
        ${r.saved && r.score < r.total ? `<p class="small muted">${wr.length ? zhEn('做错的题都放进了错题本，会按遗忘曲线再出现；阅读题也记进了能力雷达。', 'Wrong answers are in your mistake log and come back for review; the reading also counts on your skills radar.') : zhEn('做错的词汇、语法和阅读题都放进了错题本，会按遗忘曲线再出现；阅读题也记进了能力雷达。', 'Wrong answers in words, grammar and reading are in your mistake log and come back for review; the reading also counts on your skills radar.')}</p>` : ''}</div>
      <div class="exam-score">${tiles.join('')}</div>
      ${r.history.length > 1 ? `<div class="stack-s"><span class="tiny muted">成绩走势</span>${trendHTML(r.history.map(x => ({ pct: x.pct, day: x.day || new Date((x.created + 8 * 3600) * 1000).toISOString().slice(0, 10),  // China's date, never UTC's
        parts: Object.fromEntries(x.parts.filter(t => t.of).map(t => [t.key, Math.round(100 * t.right / t.of)])) })))}</div>` : ''}
      ${wr.map(k => `<section class="section stack-s"><h2 class="h2">${esc(p.parts.find(x => x.key === k).title)}</h2><div id="exW-${k}"></div></section>`).join('')}
      ${missed.length ? `<div class="section stack-s"><h2 class="h2">没认出的 ${missed.length} 个词</h2>${aiVoiceNote('读音由 AI 合成')}<div class="plist">${missed.map(v => `<div class="crow">${sayIcon(`data-say="${esc(v.word)}"`, '朗读 ' + v.word)}<span><span class="en">${esc(v.word)}</span><span class="tiny muted" data-zh>${esc(v.answer)}</span></span></div>`).join('')}</div>
        ${S.user ? '<button class="btn" id="exAdd">全部加进单词本</button>' : ''}</div>` : ''}
      ${nodes.length ? `<div class="section stack-s"><h2 class="h2">要补的语法点</h2><p class="small muted">${r.saved ? '错题已经放进错题本，这些点也排进了每天的计划。' : '登录后错题会进错题本。'}</p>
        <div class="plist">${nodes.map(([id, t]) => `<a class="nrow st st-watch" href="#/graph/${encodeURIComponent(id)}"><i class="dot" aria-hidden="true"></i><span class="t"><b>${esc(t)}</b></span><span></span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div></div>` : ''}
      ${r.full ? `<p class="small muted">${r.saved ? '做错的题已经放进错题本。' : '登录后做错的题会进错题本。'}</p>` : ''}
      <details class="section"><summary class="small">${r.full ? '看每道题的答案和依据' : '看语法和阅读的解析'}</summary><div class="stack-s">${aiMark('题目和解析由 AI 辅助编写')}
        ${gp ? r.grammar.map((g, i) => { const it = gp.items[i]; const right = it.options[it.map.indexOf(g.answer)];
          return `<div class="pit"><div class="small">${esc(it.prompt)}</div><div class="${g.correct ? 'good' : 'bad'} small">${g.correct ? '✓ 答对' : '✗ 答案'}：${esc(right)}</div><div class="tiny muted" data-zh>${esc(g.explanation)}</div></div>`; }).join('') : ''}
        ${r.listening ? `<h3 class="h3">${esc(p.parts.find(x => x.key === 'listening').title)}</h3>${passages('listening')}
          <details><summary class="tiny">看听力原文</summary>${p.parts.find(x => x.key === 'listening').passages.map((ps, k) => `<p class="tiny muted">第 ${k + 1} 段录音</p><div class="exam-passage small" lang="en">${esc(ps.body)}</div>`).join('')}</details>` : ''}
        ${['banked', 'match'].filter(k => r[k] && sets[k]).map(k => `<h3 class="h3">${esc(p.parts.find(x => x.key === k).title)}</h3><div class="xt stack-s">${typeRows(sets[k].s, sets[k].ans, r[k], sets[k].label)}</div>`).join('')}
        ${r.full && r.reading ? `<h3 class="h3">${esc(p.parts.find(x => x.key === 'reading').title)}</h3>` : ''}${passages('reading')}
      </div></details>
      <div class="row"><button class="btn primary" id="exAgain">再来一套</button><a class="btn ghost" href="#/exam/${esc(r.exam)}">回到考试练习</a></div></div>`;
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
    // one marking after the other: the essay first, as in the paper
    (async () => { for (const k of wr) { const box = document.getElementById('exW-' + k); if (box) await examWritten(p, r, k, written[k] || '', box); } })();
  }
