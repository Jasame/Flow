  /* ---------- 练习: every kind of practice in one place, grouped by skill, with one suggestion on top ---------- */
  // B9's batch 1 (the user, 2026-11-26 15:3x; ui-refine/batch1/practice-*.png): the suggestion is a white card with the
  // page's one green button under it; each group a white card, two columns, one row per practice (44 high, an icon in
  // front, 99-icons.css); something due shows a small ink dot, the number said to a screen reader. A row shows its name
  // only; the line on what it is for stays where it says what AI does. What has an entry of its own elsewhere is not
  // repeated here (今天的材料 is 今日; 周报 and 我的进步 are in 我的; 能力雷达 is its own tab).
  // Each practice: [href, title, one line on what it is for, icon (00-icons.js), 'due' for the word review's count].
  const PRACTICE = [
    ['语法', 'right', [
      ['#/graph', '知识图谱', '44 个语法点，按顺序一个个点亮', 'graph'],
      ['#/mix', '混合练习', '几个语法点打乱一起练，记得更牢', 'shuffle']]],
    ['听和读', 'left', [
      ['#/easy', '轻松读', '读比你低一级的短文，练速度、攒阅读量', 'read'],
      ['#/library', '全部材料', '按话题和级别挑一篇来学', 'layers'],
      ['#/import', '我的文章', '贴一段任何英文，变成可以学的材料', 'docpen']]],
    ['说和写', 'right', [
      ['#/speak', '口语路线', '12 个生活和校园情景，和 AI 对话', 'chat'],
      ['#/sounds', '发音入门', '中国学习者容易混的音，听辨再跟读', 'mic'],
      ['#/write', '写作批改', '作文、邮件、中译英，AI 逐句批改', 'docpen']]],  // 49-write.js
    ['单词', 'left', [
      ['#/review', '复习单词', '到期的单词和短语，一张张过', 'stack', 'due'],
      ['#/words/confuse', '词汇辨析', '最容易混的词放在一起练', 'venn'],
      ['#/vocab/plan', '背词计划', '换词书、改每天学多少', 'cal'],
      ['#/vocab/test', '测词汇量', '5 分钟估一估你认识多少词', 'gauge']]],
    ['考试和测评', 'right', [
      ['#/exam', '考试练习', '中高考、四六级、考研、雅思等，限时做', 'exam'],
      ['#/placement', '语法起点小测', '16 题定出你的语法起点', 'flag']]]];
  // A row: the icon, the name, a dot when something is due (its number in the row's name for a screen reader)
  // said: what a screen reader hears instead of 「有 N 项到期」 (复习单词: its new words are not due, B9's audit 第 1 条)
  // On a tablet every row has its second line (99-zz-tablet-b5.css shows .tb-only there; B8, 2026-12-09: the columns
  // were short and a new learner sees what each one is): `state` when the page has a number to say (3 道该复习了), else
  // the line on what it is for. A phone's row is as it was: the name, and the line only where it says what AI does.
  function practiceRow([href, title, line, icon], n, tap, said, state) {
    const ai = /AI/.test(line), sub = ai ? line : state || line;
    return `<a class="pc-row" href="${href}"${tap ? ` data-tap="${tap}"` : ''}${n ? ` aria-label="${said || `${title}，有 ${n} 项到期`}"` : ''}>${fi(icon)}
      <span class="pc-name">${title}${sub ? `<span class="pc-sub${ai ? '' : ' tb-only'}">${sub}</span>` : ''}</span>${n ? '<i class="pc-dot" aria-hidden="true"></i>' : ''}</a>`;
  }
  const practiceGroup = (name, rows) => `<section class="pc-card" aria-label="${name}"><h2 class="pc-h">${name}</h2>${rows}</section>`;
  // 复习 (the user, 2026-11-25: 「单词复习不要和其他的东西混在一起，其他东西复习单独开个板块」): the mistakes, sentence
  // patterns and whole sentences due again (#/review/other, B2's review-split), with 错题本 beside it; the 「练习」 tab
  // carries their dot (02-shell.js setDueBadge). Nothing due: the row stays, so the way in is always there.
  function reviewGroup(st) {
    if (!S.user) return '';
    const n = st ? st.other_due || 0 : 0;
    return practiceGroup('复习', practiceRow(['#/review/other', '错题和句型', '做错的题和学过的句型，隔几天再练一遍', 'retry'], n, 'practice-review-other', '', n ? `${n} 道该复习了` : '')
      + practiceRow(['#/cards/mistake', '错题本', '做错过的题都收在这里', 'bookx'], 0));
  }
  let foldOpenFor = '';  // whose 全部练习 is open: kept while the app is, so coming back from a row finds it as it was left
  async function practiceView(fresh) {
    // today's words as the review gives them (today's share, the same as the 单词 tab's dot): reviews due and new words
    const st = S.home && S.home.stats, words = { due: st ? st.due || 0 : 0, new: st ? st.new || 0 : 0 }, due = words.due + words.new;
    const wordsNow = words.due ? `${words.due} 个该复习` + (words.new ? `，${words.new} 个新词` : '') : words.new ? `今天还有 ${words.new} 个新词` : '';
    const said = words.due && words.new ? `复习单词，${words.due} 个到期，${words.new} 个新词` : words.due ? '' : `复习单词，今天还有 ${words.new} 个新词`;
    const col = side => (side === 'left' ? reviewGroup(st) + walkGroup() : ieltsGroup()) + PRACTICE.filter(g => g[1] === side)
      .map(([name, , items]) => practiceGroup(name, items.map(x => x[4] === 'due' ? practiceRow(x, due, '', said, wordsNow) : practiceRow(x, 0)).join('') + (name === '说和写' ? reciteRow() + followRow() : ''))).join('');
    const whose = snapOwner(), drawn = view.querySelector('details.pc-fold');  // drawn again (fresher data): 全部练习 stays as the learner left it
    const open = drawn ? drawn.open : foldOpenFor === whose;
    view.innerHTML = `<h1 class="h1">练习</h1>
      <div id="pSuggest">${practiceTip(null, words)}</div>
      <div class="pc-cols"><div class="pc-col">${col('left')}</div><div class="pc-col">${col('right')}</div></div>
      ${tipSeen('guide') === false ? '<a class="guide-cta link" href="#/guide" data-tip-seen="guide">第一次用？看操作指南 ›</a>' : ''}`;  // 一次性 (08-tips.js)
    // 今天这一件 (15-today-one.js): what 今日 used to carry beside the plan (the class's pick, 今日好句, 我的材料, 今日一读 …) is the first card here
    const one = S.user && S.home && oneOn(S.home), more = one ? moreRows(S.home, planFacts(S.home), S.home.news) : [];
    if (one && more.length) { document.getElementById('pSuggest').innerHTML = `<section class="pc-card" aria-label="今天还可以练"><h2 class="pc-h">今天还可以练</h2><div class="pc-more tv-card tv-more">${more.join('')}</div></section>`; bindLine(S.home); }
        // 第一周 (A0's pick, 今天这一件): three rows (轻松读, 随身听, 口语路线) and the rest folded under 「全部练习 N 项」
    if (one && S.home.path.line.stage === 'first-week') {
      const cols = view.querySelector('.pc-cols'), n = cols.querySelectorAll('.pc-row').length;
      // x[4]: the row's second line on a tablet (practiceRow's state: a phone's rows stay names only)
      const three = [['#/easy', '轻松读', '', 'read', '读比你低一级的短文，练速度、攒阅读量'], ['#/walk', '随身听', '', 'phones', '戴上耳机听一节，锁屏也接着放'],
        ['#/speak', '口语路线', '', 'chat', '12 个生活和校园情景，和 AI 对话']].map(x => practiceRow(x, 0, '', '', x[4])).join('');
      const fold = document.createElement('details'); fold.className = 'pc-fold'; fold.open = open;
      fold.addEventListener('toggle', () => { if (fold.isConnected) foldOpenFor = fold.open ? whose : ''; });
      fold.innerHTML = `<summary>${zhEn(`全部练习 ${n} 项`, `All practice (${n})`)}</summary>`; cols.parentNode.insertBefore(fold, cols); fold.appendChild(cols);
      fold.insertAdjacentHTML('beforebegin', `<section class="pc-card" aria-label="${zhEn('先从这几样开始', 'Start with these')}"><h2 class="pc-h">${zhEn('先从这几样开始', 'Start with these')}</h2>${three}</section>`);
    }
    // the dots from fresher home data (words come due during the day; a review just done elsewhere): drawn again quietly,
    // once (fresh: drawn from data just fetched)
    if (S.user && !fresh) { const drawnFor = location.hash; refreshHome().then(changed => { if (changed) redrawQuietly(drawnFor); }).catch(() => {}); }
    if (S.user) api('/api/next/radar').then(r => {
      const el = document.getElementById('pSuggest'); if (el && r && radarGap(r) && !(S.home && oneOn(S.home))) el.innerHTML = practiceTip(r, words);
    }).catch(() => { /* the plain suggestion stays */ });
  }
  // 雅思备考 (47-ielts-home.js; the 内测版 only: ieltsOn): one row to its page, on top of the right column
  function ieltsGroup() { return ieltsOn() ? practiceGroup('雅思', practiceRow(['#/ielts', '雅思备考', '目标、各项的估计和这周的安排', 'target'], 0, 'practice-ielts')) : ''; }
  // 换个地方练 (按场景学 第一期: the 内测版 only): 随身听 (27-walk.js)
  // 听写三级 (52-dictation.js): 单词、句子、段落, the same 内测版 switch
  function walkGroup() { return S.user && phase1On() ? practiceGroup('换个地方练', practiceRow(['#/walk', '随身听', '戴上耳机听一节，锁屏也接着放', 'phones'], 0, 'practice-walk') + practiceRow(['#/dictation', '听写', '单词、句子、段落，听了写下来', 'docpen'], 0, 'practice-dictation')) : ''; }
  // 跟读 (54-follow.js, the learner's ask 2026-12-09): a row of 说和写, on 正式版 too since 2026-12-09 (the user)
  const followRow = () => practiceRow(['#/follow', '跟读', '听一句，停一下，跟着说一句', 'mic'], 0, 'practice-follow');
  // 背稿 (53-recite.js): a row of 说和写, the same 内测版 switch
  const reciteRow = () => (S.user && phase1On() ? practiceRow(['#/recite', '背稿', '把要说的稿子一段一段背下来', 'voice'], 0, 'practice-recite') : '');
  // 今天建议: the skill furthest from the learner's goal, or the check it needs first (能力雷达, radarGap), else the words due, else today's plan. A white card
  // (its icon the one accent tile on the page) and the page's one green button under it.
  const TIP_ICON = { '#/library': 'layers', '#/easy': 'read', '#/vocab/plan': 'cal', '#/mix': 'shuffle', '#/speak': 'chat', '#/write': 'docpen', '#/': 'docpen', '#/review': 'stack' };
  // words: {due, new} of today's share; only the due ones are 「等你复习」, new words are said as new (B9's audit 第 1 条)
  function practiceTip(radar, words) {
    const d = radar && radarGap(radar), w = words || { due: 0, new: 0 };
    const [href, head, sub, go, icon] = d && d.say === 'test' ? [DIM_TEST[d.id], `先测${d.label}`, testFirst(d), `去测${d.label}`, 'target']
      : d ? [d.href, d.tip, d.say === 'do' ? zhEn(`今天练${d.label}`, `Practice ${zhEn(d.label)} today`) : `${ofScored(d)}${d.label}离你的目标最远，先练它`, `去练${d.label}`, TIP_ICON[d.href] || 'target']
      : w.due ? ['#/review', `有 ${w.due} 个词等你复习`, w.new ? `复习完还有 ${w.new} 个新词。` : '先复习再学新的，记得最牢。', '开始复习', 'stack']
      : w.new ? ['#/review', `今天还有 ${w.new} 个新词`, '背完今天的新词，再去练别的。', '开始背新词', 'stack']
      : ['#/', '先做今天的计划', '今日页已经按你的水平排好了顺序。', '打开今日', 'target'];
    return `<section class="pc-tip" aria-labelledby="pcTipH"><div class="pc-tip-t"><h2 class="pc-tip-h" id="pcTipH">今天建议</h2><b class="pc-tip-b">${esc(head)}</b><span class="pc-tip-s">${esc(sub)}</span></div>
      <span class="pc-tip-i" aria-hidden="true">${fi(icon)}</span></section>
      <a class="btn primary block pc-go" href="${esc(href)}" data-tap="practice-tip">${esc(go)}</a>`;
  }
