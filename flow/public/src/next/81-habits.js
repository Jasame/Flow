  /* ---------- 我的 → 使用习惯 (the user, 2026-11-26: 「这些用户习惯的设置都可以放在一起……只有两个的话……点一下右边，
     点一下左边……字体标准大号、特大号……做成那种滑动线条，放在最底部」 and 「能做成一个页面就不要做成两个界面」; B9's
     spec, today-regroup/final): one screen with no sheets: the two-choice settings as switches in two columns (点哪边就是
     哪个), then 显示 at the bottom (标准 / 大字舒展 / 紧凑, 舒适度 S1, in place of 2026-11-26's 字号 slider and 行距 switch;
     a sample that follows). Each takes effect at once and is kept with the account (07-prefs.js; 主题色 07-accent.js;
     今日的样子 is 今日's own switch). 中文辅助 and 单词插图 (07-prefs.js) sit with 显示, how things are shown: a card of
     their own would be a fourth row, past one screen on an iPhone SE. ---------- */
  // 我的's row: the gist of what is chosen (今日的样子, 主题色, 显示)
  function habitsLabel() {
    const tv = typeof todayView === 'function' && S.user && S.home && S.home.profile ? (todayView() === 'cards' ? '今日卡片' : '今日列表') : '';
    const lk = lookNow();
    return [tv, accentLabel(), lk === 'std' ? '显示标准' : LOOKS.find(x => x[0] === lk)[1]].filter(Boolean).join(' · ');
  }
  // into: 我的's column on a tablet (81-me.js), in place of the page
  function habitsView(into) {
    const box = into || view;
    const two = (a, b) => [a, b];
    const blocks = [];
    // 今日的样子: the same setting as the switch on 今日 (B1), for a learner with a plan
    if (typeof todayView === 'function' && typeof setTodayView === 'function' && S.user && S.home && S.home.profile)
      blocks.push(['today', '今日的样子', two(['list', '列表'], ['cards', '卡片']), todayView()]);
    blocks.push(['accent', '主题色', ACCENTS, accentNow()]);
    blocks.push(['card_new', '新词卡', two(['simple', '简洁'], ['detailed', '详细']), KNOW.view('new')]);
    blocks.push(['card_review', '复习卡', two(['simple', '简洁'], ['detailed', '详细']), KNOW.view('review')]);
    blocks.push(['know', '背单词「认识」在', two(['left', '左边'], ['right', '右边']), KNOW.side()]);
    blocks.push(['tap', '点卡片作答', two(['on', '开'], ['off', '关']), KNOW.tap() ? 'on' : 'off']);  // until chosen: this device's own (a finger on, a mouse off)
    // 中文辅助 (07-prefs.js) and 单词插图 (where the site has them, 07-prefs.js picHere): drawn in the 显示 card as rows, how
    // things are shown (a card of their own would be a fourth row of switches, past one screen on an iPhone SE)
    const rows = [['zh', '中文辅助（每句下面有中文）', two(['on', '开'], ['off', '关']), zhHelp() ? 'on' : 'off']];
    if (picHere()) rows.unshift(['pic', picName(), two(['on', '开'], ['off', '关']), picOn() ? 'on' : 'off']);
    const defs = [['auto', '跟随界面'], ['zh', '中文释义'], ['en', '英文释义'], ['both', '中英对照']];
    const chosen = PREF_IO.def_lang.get() || 'auto';
    // 界面语言 on the title row's right (语流 E1, 07-lang.js): 中文 | English
    // in the column it is the heading of a part of 我的 (one h1 on a page), and the column is named by it
    box.innerHTML = `<div class="hb-top">${into ? '<h2 class="h1 hb-h" id="paneTitle">使用习惯</h2>' : '<h1 class="h1 hb-h"><a class="hb-back" href="#/me" aria-label="返回我的">‹</a>使用习惯</h1>'}${typeof langSwitchHTML === 'function' ? langSwitchHTML() : ''}</div>
      <div class="hb-grid">${blocks.map(([key, name, opts, cur]) => `<div class="hb-card"><span class="hb-name" id="hb-${key}">${esc(name)}</span>
        <div class="hb-seg" role="radiogroup" aria-labelledby="hb-${key}">${opts.map(([v, l]) => `<button type="button" role="radio" data-hb="${key}" data-v="${v}" aria-checked="${v === cur}">${key === 'accent' ? `<i class="hb-dot" data-c="${v}" aria-hidden="true"></i>` : ''}${esc(l)}</button>`).join('')}</div></div>`).join('')}</div>
      <div class="hb-card hb-size">${rows.map(([key, name, opts, cur]) => `<div class="hb-row hb-zh"><span class="hb-name" id="hb-${key}">${esc(name)}</span><span class="hb-seg" role="radiogroup" aria-labelledby="hb-${key}">${opts.map(([v, l]) => `<button type="button" role="radio" data-hb="${key}" data-v="${v}" aria-checked="${v === cur}">${l}</button>`).join('')}</span></div>`).join('')}
        <label class="hb-row hb-def"><span class="hb-name">单词释义</span><select id="hb-def-lang">${defs.map(([v, l]) => `<option value="${v}"${chosen === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
        <div class="hb-row hb-look"><span class="hb-name" id="hb-look">显示</span><span class="hb-seg" role="radiogroup" aria-labelledby="hb-look">${LOOKS.map(([v, l]) => `<button type="button" role="radio" data-hb="look" data-v="${v}" aria-checked="${v === lookNow()}">${esc(l)}</button>`).join('')}</span></div>
        <p class="text hb-sample" lang="en">The first time you switch on a pair of noise-cancelling headphones, the world goes quiet.</p></div>`;
    if (typeof langSwitchWire === 'function') langSwitchWire(box);
    box.querySelector('#hb-def-lang').onchange = e => {
      const v = e.target.value;
      PREF_IO.def_lang.put(v); prefSave('def_lang', v);
    };
    box.querySelectorAll('[data-hb]').forEach(b => b.onclick = async () => {
      if (b.getAttribute('aria-checked') === 'true') return;
      const key = b.dataset.hb, v = b.dataset.v, seg = b.parentNode;
      seg.querySelectorAll('[role=radio]').forEach(x => x.setAttribute('aria-checked', String(x === b)));
      if (key === 'today') setTodayView(v);
      else if (key === 'accent') { await setAccent(v); seg.querySelectorAll('[role=radio]').forEach(x => x.setAttribute('aria-checked', String(x.dataset.v === accentNow()))); }  // back, if it could not be saved
      else if (key === 'card_new' || key === 'card_review') KNOW.setView(key === 'card_new' ? 'new' : 'review', v);
      else if (key === 'know') { KNOW.set(v); TIPS.mark('know-side'); }  // chosen here: 「『认识』换到右边了」 is not needed (08-tips.js)
      else if (key === 'tap') KNOW.setTap(v === 'on');
      else if (key === 'zh') setZhHelp(v === 'on');
      else if (key === 'pic') setPic(v === 'on');
      else if (key === 'look') setLook(v);
      // 我的's row beside the column says what is chosen now
      const row = into && document.querySelector('.me-side a[href="#/me/habits"] .v'); if (row) row.textContent = habitsLabel();
    });
    // 显示 chosen elsewhere while this page is open (读和听's 「Aa」): the switch follows
    document.removeEventListener('flow-look', habitsLookShown); document.addEventListener('flow-look', habitsLookShown);
  }
  function habitsLookShown() {
    document.querySelectorAll('[data-hb="look"]').forEach(x => x.setAttribute('aria-checked', String(x.dataset.v === lookNow())));
  }
