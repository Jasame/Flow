  /* ---------- cards ---------- */
  /* ---------- words: one FSRS memory queue for word books, saved words/expressions and imports ---------- */
  // The part of a card's meaning AI wrote (meaning_ai: how many characters from its start, vocab_service.meaning_ai)
  // carries the AI mark right after it: lists, the card and review show it beside the dictionary's meanings and the
  // texts' own sentences, so the AI part is marked on its own. br: each sense on its own line.
  // 释义核对 (2026-12-09): a word whose dictionary meaning is still being checked comes without it (meaning_held): a grey
  // line in its place, not inside a data-zh block, so the English table translates it
  function heldHTML(x, cls) { return x && x.meaning_held ? `<div class="mean-wait muted small${cls ? ' ' + cls : ''}">${zhEn('释义核对中', 'Meaning being checked')}</div>` : ''; }
  // 释义准确率 (2026-12-09): 「这条不对」 under the dictionary's meaning (a word card, 查词). Nothing is taken down: the
  // report waits in the console's 查词反馈 and is answered within a day; the learner may take it back
  const MEAN_WHY = [['wrong', '意思不对'], ['missing', '缺了常用的意思'], ['order', '常用的意思没排在前面'], ['typo', '有错字'], ['other', '其他']];
  function meanBadHTML(w) { return w ? `<button class="link tiny mean-bad" type="button" data-mbad="${esc(w)}">这条不对</button>` : ''; }
  function bindMeanBad(root) {
    root.querySelectorAll('[data-mbad]').forEach(b => { b.onclick = e => { e.stopPropagation(); meanBad(b.dataset.mbad, b); }; });
  }
  function meanBad(w, btn) {
    if (!S.user) return needLogin('登录后可以报告释义不对。');
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">${zhEn(`「${esc(w)}」的释义哪里不对？`, `What's wrong with the meaning of <span lang="en">${esc(w)}</span>?`)}</h2>
      <div class="xpicks" role="radiogroup" aria-labelledby="sheetTitle">${MEAN_WHY.map(([k, t]) => `<label class="xpick"><input type="radio" name="mwhy" value="${k}"><span>${t}</span></label>`).join('')}</div>
      <label class="stack-s"><span class="small">具体说说（可以不写）</span><textarea id="mNote" rows="2" maxlength="100" placeholder="比如：这里应该是……（不用写你的名字）"></textarea></label>
      <p class="tiny muted">会给语流的管理员看，不显示你的名字，一天之内处理。改好以后，所有人看到的都是新的释义。</p>
      <button class="btn primary" id="mGo" type="button" disabled>提交</button><button class="link small" data-close type="button">取消</button></div>`, card => {
      const go = card.querySelector('#mGo');
      card.querySelectorAll('[name=mwhy]').forEach(r => { r.onchange = () => { go.disabled = false; }; });
      go.onclick = async () => {
        const pick = card.querySelector('[name=mwhy]:checked'); if (!pick) return;
        go.disabled = true;
        try {
          await api('/api/next/lookup/meaning-flag', { w, why: pick.value, note: card.querySelector('#mNote').value });
          closeSheet();
          if (btn) { btn.disabled = true; btn.textContent = '已报告，谢谢'; }
          undoBar(zhEn(`已报告「${w}」的释义不对`, `Reported the meaning of ${w}`), async () => {
            try { await api('/api/next/lookup/meaning-unflag', { w }); if (btn) { btn.disabled = false; btn.textContent = '这条不对'; } toast('已撤回'); } catch (y) { toast(y.message); }
          });
        } catch (y) { toast(y.message); go.disabled = false; }
      };
    });
  }
  function aiUpto(x) { return x && x.meaning && x.meaning_ai ? Math.min(x.meaning_ai, x.meaning.length) : 0; }
  function meanAiHTML(x, br) {
    const m = (x && x.meaning) || '', n = aiUpto(x), f = t => br ? esc(t).replace(/；|;/g, '<br>') : esc(t);
    return n ? f(m.slice(0, n)) + ' ' + aiTag() + f(m.slice(n)) : f(m);
  }
  // The regular -s, -ed, -ing and -er forms of a single word (offer → offering, use → using, plan → planned).
  function inflected(w) {
    if (!/^[a-z]{3,}$/.test(w)) return [w];
    const stem = w.slice(0, -1), out = [w].concat(['s', 'es', 'ed', 'ing', 'er', 'ers'].map(x => w + x));
    if (/e$/.test(w)) out.push(w + 'd', w + 'r', w + 'rs', stem + 'ing');
    if (/ie$/.test(w)) out.push(w.slice(0, -2) + 'ying');
    if (/[^aeiou]y$/.test(w)) out.push(stem + 'ies', stem + 'ied', stem + 'ier', stem + 'iers');
    if (/(^|qu|[^aeiou])[aeiou][b-df-hj-np-tvz]$/.test(w)) ['ed', 'ing', 'er', 'ers'].forEach(x => out.push(w + w.slice(-1) + x));
    return out;
  }
  // Match raw text before escaping. Include the inflections supplied with this card; inflect also adds the regular
  // ones, for the English definition (it often says the word in another form).
  function cuePattern(c, inflect) {
    const forms = [c.text, ...(c.examples || []).map(e => e && e.form)]
      .filter(x => typeof x === 'string' && x.trim()).map(x => x.trim().toLowerCase());
    const all = inflect ? forms.reduce((a, w) => a.concat(inflected(w)), []) : forms;
    const terms = [...new Set(all)].sort((a, b) => b.length - a.length)
      .map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+'));
    return terms.length ? new RegExp('(^|[^A-Za-z])(' + terms.join('|') + ')(?![A-Za-z])', 'gi') : null;
  }
  function cueGap(word) { return `<span class="gap" role="img" aria-label="${zhEn('空格', 'Blank')}">${' '.repeat(Math.max(4, word.length))}</span>`; }
  function cueSentence(c, re) {
    if (!re) return '';
    let fallback = '';
    for (const line of [c.context, ...(c.examples || []).map(e => e && e.text)]) {
      if (!line) continue;
      let html = '', end = 0, count = 0, match;
      while ((match = re.exec(line))) {
        html += esc(line.slice(end, match.index + match[1].length))
          + cueGap(match[2]);
        end = re.lastIndex;
        count++;
      }
      if (count === 1) return html + esc(line.slice(end));
      if (count && !fallback) fallback = html + esc(line.slice(end));
    }
    return fallback;
  }
  function cueGloss(c, re, enRe) {
    // Keep offsets stable for the AI attribution in meanAiHTML.
    const mask = (s, p) => s && p ? s.replace(p, (_, prefix, word) => prefix + '_'.repeat(word.length)) : s;
    return { ...c, meaning: mask(c.meaning, re), meaning_en: mask(c.meaning_en, enRe || re) };
  }
  // Keep the original gloss and AI attribution intact. Old offline cards, imports and
  // words under review may have no verified English entry, so never leave a blank card.
  function definitionHTML(c, chinese, grid = false) {
    const lang = definitionLang();
    if (lang === 'zh' || !c.meaning_en || c.meaning_held) return chinese;
    const en = c.meaning_en;
    const both = lang === 'both' && chinese;
    const lines = en.split('\n').map(line => {
      const m = /^([a-z]+\.)\s+(.+)$/i.exec(line);
      return m ? `<span class="def-pos">${esc(m[1])}</span> <span>${esc(m[2])}</span>` : `<span class="def-whole">${esc(line)}</span>`;
    }).join(' ');
    const english = `<span class="def-en${grid ? ' all' : ''}${both ? ' def-both' : ''}" lang="en" translate="no">${lines}${c.meaning_en_ai ? aiTag() : ''}</span>`;
    return both ? (grid ? chinese : '<span class="def-zh" data-zh>' + chinese + '</span>') + english : english;
  }
  function highlight(ctx, text) {
    if (!ctx) return '';
    const i = ctx.toLowerCase().indexOf(text.toLowerCase());
    return i < 0 ? esc(ctx) : esc(ctx.slice(0, i)) + '<mark>' + esc(ctx.slice(i, i + text.length)) + '</mark>' + esc(ctx.slice(i + text.length));
  }
  // A sentence with the word (as it appears there) turned into a gap, or highlighted once revealed.
  function gapped(sentence, form, open) {
    const re = new RegExp(`(^|[^A-Za-z])(${form.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})(?![A-Za-z])`, 'i');
    const m = re.exec(sentence); if (!m) return esc(sentence);
    const at = m.index + m[1].length, w = sentence.slice(at, at + m[2].length);
    return esc(sentence.slice(0, at)) + (open ? `<span class="gap open">${esc(w)}</span>` : `<span class="gap" aria-label="空格">${' '.repeat(Math.max(4, w.length))}</span>`) + esc(sentence.slice(at + w.length));
  }
  const pct = r => r == null ? '' : Math.round(r * 100) + '%';
  const SOURCE = { book: '词书', saved: '收藏', import: '导入' };
  // By calendar day, not "within 24 hours": a card due tomorrow morning is not "later today".
  function dueText(t) {
    const ms = t * 1000; if (ms <= Date.now()) return '该复习了';
    const day = x => { const d = new Date(x); d.setHours(0, 0, 0, 0); return d.getTime(); };
    const n = Math.round((day(ms) - day(Date.now())) / 864e5);
    return n === 0 ? '今天晚些时候复习' : n === 1 ? '明天复习' : `${n} 天后复习`;
  }
  const WEEKDAY = '日一二三四五六';
  // 练习记录 (B9's practice-history, sheet A): where a mistake came from, one grey line at the bottom of its back and of its
  // sheet in 错题本, a tap opens that record (#/history/<id>); nothing when the card has no from (an older card the
  // record cannot be matched to, or a record deleted). Each part its own text, so the English table finds them.
  function fromLine(c) {
    const f = c && c.from; if (!f || !f.id) return '';
    const d = new Date(f.at * 1000);
    return `<a class="from-line" href="#/history/${encodeURIComponent(f.id)}"><span class="fl-t"><span>来自</span> <span>${d.getMonth() + 1}月${d.getDate()}日</span> · <span>${esc(f.label || '')}</span>${f.title ? `：<span data-zh>${esc(f.title)}</span>` : ''}<span aria-hidden="true"> ›</span></span></a>`;
  }
  // The 单词 page's tool row: [link or button id, label, icon paths].
  const WORD_TOOLS = [['#/vocab/plan', '背词计划', 'cal'], ['#/words/confuse', '词汇辨析', 'venn'], ['#/vocab/test', '测词汇量', 'gauge'], ['imp', '导入', 'inbox']];  // B9's icons (00-icons.js)
  // 「认识」放在 (我的 → 使用习惯; a trial student and the owner, 2026-11-25): on the right by default, as in most word apps;
  // the buttons of the review and of the vocabulary test, their keys (1 2 3, and ← → by their place on screen) and the
  // swipe all follow it: the side 「认识」 is on is the way to swipe for it. Kept on this device, like 单词读音方式.
  // 复习时的轻触震动 (语流 C1; the iOS app's own setting turns it off): a light tap where the app can, nothing in a browser.
  // Turning a card is a light 'select'; a rating says how it went (success, a light tap for 模糊, warning — never error,
  // a word forgotten is no fault); 撤销 and 太简单了 a light tap.
  // 复习进度的实时活动 (语流 C1; the iOS app, off unless the learner turns it on): the lock screen and the Dynamic Island
  // say 「复习单词 done / total」 while a round of words goes on; ended (the last numbers kept a minute) when the round is
  // over or the page is left. Words only. Nothing in a browser; an app without it answers nothing.
  let ACTIVITY = null;
  function activity(kind, done, total) {
    try {
      if (!(window.FlowApp && FlowApp.has && FlowApp.has('activity'))) return;
      if (kind === 'end' && !ACTIVITY) return;
      ACTIVITY = kind === 'end' ? null : { done, total };
      FlowApp.call('activity.' + kind, { done, total }).catch(() => {});
    } catch (e) { /* no app */ }
  }
  function activityEnd() { if (ACTIVITY) activity('end', ACTIVITY.done, ACTIVITY.total); }
  function haptic(kind) { try { if (window.FlowApp && FlowApp.has && FlowApp.has('haptic')) FlowApp.call('app.haptic', { kind }).catch(() => {}); } catch (e) { /* no app */ } }
  const KNOW = {
    side() { try { return localStorage.getItem('flow-know-side') === 'left' ? 'left' : 'right'; } catch (e) { return 'right'; } },
    set(v) { try { if (v === 'left') localStorage.setItem('flow-know-side', 'left'); else localStorage.removeItem('flow-know-side'); } catch (e) { /* private mode */ } prefSave('know', v === 'left' ? 'left' : 'right'); },  // also with the account (07-prefs.js)
    // the choices in their order on screen, from the 「认识」 end of the list
    order(list) { return this.side() === 'right' ? list.slice().reverse() : list.slice(); },
    // what a swipe does, for onSwipe(right, left): 「认识」's side gets know
    swipe(know, other) { return this.side() === 'right' ? [know, other] : [other, know]; },
    // keys by place: 1 2 3 left to right, ← the leftmost, → the rightmost
    keys(acts) { const m = {}; acts.forEach((f, k) => { m[k + 1] = f; }); m.ArrowLeft = acts[0]; m.ArrowRight = acts[acts.length - 1]; return m; },
    // 点卡片作答 (the owner, 2026-11-25): the card's left, middle and right thirds answer like the buttons below them, so
    // 认识 is on its side too. On by default where a finger points; with a mouse a click into the card (to select a word)
    // should not answer, so there it is off until chosen in 我的 → 使用习惯.
    tap() { try { const v = localStorage.getItem('flow-tap-zones'); return v ? v === '1' : matchMedia('(pointer: coarse)').matches; } catch (e) { return false; } },
    setTap(on) { try { localStorage.setItem('flow-tap-zones', on ? '1' : '0'); } catch (e) { /* private mode */ } prefSave('tap', on ? 'on' : 'off'); },
    // 复习卡 简洁 / 详细 (words-modes-plan.md; the owner, 2026-11-25): new words and reviews apart, new words detailed (the
    // first look is the one to take in), reviews simple (quick). Only what is shown changes: the front asks the same
    // (detailed adds a grey line of tags and history, nothing of the answer), so a rating means the same in both.
    view(kind) { const d = kind === 'new' ? 'detailed' : 'simple'; try { const v = localStorage.getItem('flow-card-view-' + kind); return v === 'simple' || v === 'detailed' ? v : d; } catch (e) { return d; } },
    setView(kind, v) { try { localStorage.setItem('flow-card-view-' + kind, v); } catch (e) { /* private mode */ } prefSave(kind === 'new' ? 'card_new' : 'card_review', v); },
  };
  // 这次什么时候复习 (a trial student, 2026-11-25: not everyone is free at the same hour every day): a time today or
  // tomorrow for the next reminder only (vocab_service.set_once), then every day at the usual hour again. Opened from the
  // plan page, the end of a review and 今日's finished plan (语流 08).
  const ONCE_SLOTS = [[0, 12, 30, '今天中午 12:30'], [0, 18, 0, '今天傍晚 18:00'], [0, 21, 0, '今晚 21:00'], [1, 8, 0, '明早 8:00'], [1, 12, 30, '明天中午 12:30'], [1, 20, 0, '明晚 20:00']];
  function onceLabel(sec) {
    const d = new Date(sec * 1000), t = new Date();
    return `${d.toDateString() === t.toDateString() ? '今天' : '明天'} ${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`;
  }
  // 语流 20's iOS app (shared notes ios-app.md): its local notifications follow the reminder; the page tells it whenever
  // the reminder changes (the app also asks for it when it opens). Not in the app: nothing.
  const appNotify = r => { try { if (window.FlowApp && FlowApp.has('notify')) FlowApp.notify.sync(r); } catch (e) { /* the app's own business */ } };
  // the device the app runs on, and where its notifications are turned on (FlowApp.platform; 语流 22's desktop app, 2026-11-25)
  const APP_PLACES = { ios: ['这台 iPhone', 'iPhone 的「设置 → 语流 → 通知」'], android: ['这台手机', '手机的「设置 → 应用 → 语流 → 通知」'],
    windows: ['这台电脑', 'Windows 的「设置 → 系统 → 通知」'], macos: ['这台 Mac', 'Mac 的「系统设置 → 通知」'] };
  const appPlace = () => APP_PLACES[(window.FlowApp && FlowApp.platform) || 'ios'] || ['这台设备', '系统设置里的「通知」'];
  // Every bridge call answers a Promise (native-bridge.md 2: iOS can only answer asynchronously): whether the app's
  // reminder is on is awaited, never compared as it comes (语流 20, 2026-11-25: 「已开启」 never showed in the apps).
  // permission() is the app's reminder: 'undetermined' again after off(); ask() true turns it on again.
  const appOn = async () => { try { return (await Promise.resolve(FlowApp.notify.permission())) === 'granted'; } catch (e) { return false; } };
  // the app's row on the plan page: off, a button to turn it on; on, said so, with 关闭 where the app can (notify.off: iOS,
  // Android) or the system's settings where it opens them (notify.settings); neither: the system's settings say how
  function appRowHTML(on) {
    const [place] = appPlace(), at = `在${place}${/[A-Za-z]$/.test(place) ? ' ' : ''}上`;
    if (!on) return `<button class="btn small" type="button" id="rApp">到点用 App 通知提醒</button><span class="muted tiny" id="rAppNote">${at}，按上面的时间弹通知，不用邮箱</span>`;
    return `<span class="small" id="rAppOn">已开启：${at}到点用 App 通知提醒</span>${typeof FlowApp.notify.off === 'function' ? '<button class="link small hit44" type="button" id="rAppOff">关闭</button>'
      : typeof FlowApp.notify.settings === 'function' ? '<button class="link small hit44" type="button" id="rAppSet">通知设置</button>' : ''}`;
  }
  async function remindOnce(after) {
    if (!S.user) return needLogin('登录后才能设复习提醒。');
    let r, forecast; try { const o = await api('/api/next/vocab'); r = o.reminder; forecast = o.forecast; } catch (e) { toast(e.message); return; }
    const now = Date.now(), slot = ([d, h, m]) => { const x = new Date(); x.setDate(x.getDate() + d); x.setHours(h, m, 0, 0); return x.getTime(); };
    const picks = ONCE_SLOTS.filter(s => slot(s) > now + 30 * 60000).slice(0, 4);
    const last = new Date(); last.setDate(last.getDate() + 1); last.setHours(23, 59, 0, 0);
    const local = ms => { const d = new Date(ms); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">今天或明天什么时候有空复习？</h2>
      <p class="muted small">选一个时间，下一次提醒就在那时候；之后回到每天 ${r.hour}:00。</p>
      <div class="chips" id="oncePicks" role="group" aria-labelledby="sheetTitle">${picks.map(s => `<button class="chip" type="button" data-at="${slot(s) / 1000}" aria-pressed="${r.once === slot(s) / 1000}">${s[3]}</button>`).join('')}</div>
      <div class="row"><label class="small" for="onceOwn">自己选时间：</label><input id="onceOwn" type="datetime-local" min="${local(now + 10 * 60000)}" max="${local(last.getTime())}"><button class="btn small" type="button" id="onceGo">好</button></div>
      <div id="onceDone" aria-live="polite"></div>
      ${r.once ? `<button class="link small" type="button" id="onceOff">取消这次（${onceLabel(r.once)}），按每天 ${r.hour}:00</button>` : ''}
      <button class="btn ghost" data-close type="button">完成</button></div>`, card => {
      const done = card.querySelector('#onceDone');
      const pick = async at => {
        try {
          const x = await api('/api/next/vocab/reminder/once', { at });
          appNotify({ ...x, forecast });
          done.innerHTML = `<p class="small" id="onceOk"><b>好，${onceLabel(x.once)}提醒你复习。</b>${x.has_email ? '到时发邮件提醒（有词要复习才发）。' : '账号还没绑定邮箱，可以'}<a class="btn small" href="/api/next/vocab/reminder.ics?at=${x.once}">加到手机日历</a></p>`;
          if (after) after(x);
        } catch (e) { toast(e.message); }
      };
      card.querySelectorAll('[data-at]').forEach(b => b.onclick = () => { card.querySelectorAll('[data-at]').forEach(y => y.setAttribute('aria-pressed', String(y === b))); pick(Number(b.dataset.at)); });
      card.querySelector('#onceGo').onclick = () => { const v = card.querySelector('#onceOwn').value; if (!v) { toast('先选一个时间'); return; } pick(Math.round(new Date(v).getTime() / 1000)); };
      const off = card.querySelector('#onceOff');
      if (off) off.onclick = async () => { try { const x = await api('/api/next/vocab/reminder/once', { at: null }); appNotify({ ...x, forecast }); toast(`好，按每天 ${x.hour}:00 提醒`); off.remove(); if (after) after(x); } catch (e) { toast(e.message); } };
    });
  }
  function dayLabel(iso) { const [y, m, d] = iso.split('-').map(Number); return (y !== new Date().getFullYear() ? y + '年' : '') + m + '月' + d + '日'; }

  async function vocabView(q, page, f, still) {
    if (!S.user) {
      view.innerHTML = `<h1 class="h1">单词</h1><div class="empty"><div class="big">☆</div><p>选一本词书，每天学几个新词，系统按遗忘曲线安排复习；<br>读文章时点词收藏的单词和表达，也会一起复习。</p>
        <div class="row center"><button class="btn primary" id="lg">登录 / 注册</button><a class="btn" href="#/vocab/test">先测测词汇量</a></div></div>`;
      document.getElementById('lg').onclick = () => openLogin(); return;
    }
    q = q || ''; page = page || 1;
    f = Object.prototype.hasOwnProperty.call(WD_ALL, f || '') ? f : '';  // an address typed by hand (#/cards/…): not a filter → 全部
    const owner = snapOwner(), turn = routeTurn, hash = location.hash;
    const active = () => owner === snapOwner() && turn === routeTurn && hash === location.hash;
    const readList = (q, page, f) => api('/api/next/cards?q=' + encodeURIComponent(q) + '&page=' + page + '&f=' + f);
    const [o, list] = await Promise.all([api('/api/next/vocab'), readList(q, page, f)]);
    if (!active() || (still && !still())) return;
    // A deletion can remove the last page of this search, even when the book still has many words.
    const last = Math.max(1, Math.ceil(list.total / list.per));
    if (page > last) return vocabView(q, last, f, still);
    const st0 = { q, page, f };
    wordCounts(o);  // today's share, the same as 今天要背 below: the tab's dot follows it (02-shell.js)
    const n = o.due + o.new;
    const start = new Date(); start.setHours(0, 0, 0, 0);
    const maxF = Math.max(1, ...o.forecast), maxC = Math.max(1, ...o.calendar.map(d => d.n));
    // r28: under a cap (单词每天, or the day's plan) the card shows today's share; what is beyond it waits (later)
    const capLine = o.cap ? ` · 单词每天 ${o.cap} 分钟` : '';
    const bk = o.book, nb = bk && bk.next;
    let rested = false; try { rested = !!(bk && localStorage.getItem('flow-book-rest-' + bk.id)); } catch (e) { /* private mode */ }
    // B9's 第一批 (the user, 2026-11-26: 「可以，第二批第三批一起做」; ui-refine/batch1/spec.md, README 「单词」): white blocks
    // (titles inside, a grey line on the right), one full-width main button, the word book a block of its own, four equal
    // tool tiles, the stats a fold, a three-way switch by the search, one word a row. Every entry and state of before stays.
    const row = (icon, label, val) => `<div class="wp-row">${fi(icon)}<span>${label}</span><b>${val}</b></div>`;
    const note = (o.catch_up ? `<p class="wp-note" id="catchUp">补积压：还剩 ${o.catch_up.left} 个，大约 ${o.catch_up.days} 天补完。最容易忘的排在前面，补完之前先不加新词。</p>`
      : o.new_paused ? '<p class="wp-note" id="newPaused">到期的词比较多，今天先复习，词书的新词明天继续。</p>' : '');
    const book = o.book ? `<a class="wp-blk wp-book" href="#/vocab/plan">${fiTile('book')}
        <span class="wp-bk"><span class="wp-bk-t"><b>《${esc(o.book.title)}》</b><span class="wp-num">${o.book.started} / ${o.book.size - (o.book.skipped || 0)}</span></span>
          <span class="vbar"><i data-w="${o.book.started / Math.max(1, o.book.size - (o.book.skipped || 0)) * 100}"></i></span>
          <span class="wp-bk-s">${o.plan ? `每天 ${o.plan.daily_new} 个新词 · ` : ''}${o.book.finish ? '预计 ' + dayLabel(o.book.finish) + '学完' : '已全部学过'}${o.book.skipped ? ` · 跳过 ${o.book.skipped} 个常用词` : ''}${o.plan ? ` · 目标记住率 ${Math.round(o.plan.retention * 100)}%` : ''}</span>
          <span class="wp-link">换词书或改计划 ›</span></span></a>` : '';
    // no vocabulary test yet (the learner, 12-08: 「一开始推的都是很简单的词，不知道怎么按自己水平调」; a friend trying it, 12-09:
    // 「有些超简单的可以不用再出现」): the 3-minute test skips the words known (an exam's book, 专四…) or points to the book
    // at the learner's level. Any learner on a book, however far in, until they take it or put it away with 不用了 (once
    // for the account, 08-tips.js; shown while this phone does not know yet, as the line always was)
    const testFirst = bk && !bk.done && !(o.plan && o.plan.estimate != null) && !o.test && tipSeen('vocab-test-hint') !== true
      ? `<section class="wp-blk wp-hint" id="testFirst"><p>没测过词汇量：<a class="link" href="#/vocab/test">先测 3 分钟</a>，跳过你已经认识的词，不用从最简单的背起。</p><button class="link small" type="button" id="testFirstX">不用了</button></section>` : '';
    const soon = bk && !bk.done && bk.soon ? `<p class="wp-note" id="bookSoon">《${esc(bk.title)}》还剩 ${bk.left} 个新词，大约 ${bk.days} 天背完。${nb ? `接下来推荐《${esc(nb.title)}》：你学过的词会跳过，还剩约 ${nb.new.toLocaleString()} 个新词。` : ''}</p>` : '';
    const done = !bk || !bk.done || rested ? '' : `<section class="wp-blk stack-s" id="bookDone"><h2 class="wp-blk-t">《${esc(bk.title)}》背完了</h2>
        <p class="wp-note">${bk.exam_first ? '离考试还有一段时间，先把学过的词复习牢，考完再换下一本。' : nb ? `接下来推荐《${esc(nb.title)}》：你学过的词会跳过，还剩约 ${nb.new.toLocaleString()} 个新词。` : '可以在背词计划里换一本接着背。'}</p>
        <div class="row">${nb && !bk.exam_first ? `<button class="btn small" id="bookNext">换成《${esc(nb.title)}》</button><button class="btn small" id="bookRest">先只复习</button>`
          : bk.exam_first ? `<button class="btn small" id="bookRest">先只复习到考试</button>${nb ? `<button class="btn small" id="bookNext">换成《${esc(nb.title)}》</button>` : ''}`
          : '<a class="btn small" href="#/vocab/plan">换一本</a><button class="btn small" id="bookRest">先只复习</button>'}</div></section>`;
    // today: what is due (复习, 新词, about how long), the one main button under it; done, or more waiting for later days
    const today = o.plan
      ? `<div class="vtoday wp-top"><section class="wp-blk wp-today">
          ${n ? `<div class="wp-blk-h"><h2 class="wp-blk-t">今天要背</h2><span class="wp-blk-r">约 ${o.minutes} 分钟</span></div>${row('again', '复习', o.due + ' 个')}${row('spark', '新词', o.new + ' 个')}
                 ${o.cap || o.done_today ? `<p class="wp-note">${[o.cap ? `单词每天 ${o.cap} 分钟` : '', o.done_today ? `今天已完成 ${o.done_today} 次` : ''].filter(Boolean).join(' · ')}</p>` : ''}`
            : o.later ? `<div class="wp-blk-h"><h2 class="wp-blk-t">今天的单词做完了</h2></div><p class="wp-note" id="laterLine">还有 ${o.later} 个复习留到之后几天，想多背可以继续${capLine}</p>`
            : `<div class="wp-blk-h"><h2 class="wp-blk-t">今天的都完成了</h2></div><p class="wp-note">已完成 ${o.done_today} 次 · 明天预计 ${o.forecast[1]} 个复习</p>`}
          ${note}</section>
          ${n ? '<a class="btn primary wp-go" href="#/review">开始背单词</a>' : o.later ? '<a class="btn primary wp-go" href="#/review/more" id="moreRev">继续复习</a>' : '<button class="btn primary wp-go" type="button" id="moreNew">再学 10 个</button>'}
          ${book}${testFirst}${soon}${done}</div>`
      : `<section class="wp-blk wp-today stack-s"><h2 class="wp-blk-t">开始背单词</h2><p class="wp-lead">选一本词书，每天几个新词，按遗忘曲线复习</p>
          <p class="wp-note">例句来自你读的文章，还能听原文录音。不选词书也可以：读文章时点词收藏，收藏的词同样按遗忘曲线复习。</p>
          ${n ? `<div class="wp-row">${fi('again')}<span>收藏的词：复习 ${o.due} · 待学 ${o.new}</span><a class="wp-link" href="#/review">开始复习 ›</a></div>` : ''}</section>
        <a class="btn primary wp-go" href="#/vocab/plan">选词书</a><p class="tc"><a class="wp-link" href="#/vocab/test">先测词汇量（约 3 分钟）›</a></p>`;
    let statsOpen = false; try { statsOpen = localStorage.getItem('flow-words-stats') === 'open'; } catch (e) { /* private mode */ }
    const est = o.plan && o.plan.estimate != null ? o.plan.estimate : o.test && o.test.estimate;
    const TAP = { '#/vocab/plan': 'words-plan', '#/words/confuse': 'words-confuse', '#/cards/mistake': 'words-mistake', '#/vocab/test': 'words-test', imp: 'words-import' };
    // no words yet (a new account): the block above says how to start; counts of 0, a search box and filters wait for words
    const none = !o.total;
    const tab = TABLET.matches && !none, side = tab && TABLET_WIDE.matches;
    const partA = `<div class="wp-head"><h1 class="h1">单词</h1>${none ? '' : `<span class="wp-sub">共 ${o.total} 个 · 已掌握 ${o.mastered}</span>`}</div>
      ${lookupBox('', 'wpLookup')}
      `;
    const partB = `${today}
      <nav class="tools wp-tools" aria-label="单词工具">${WORD_TOOLS.map(([to, label, icon]) => `${to[0] === '#' ? `<a href="${to}" data-tap="${TAP[to]}">` : `<button type="button" id="${to}" data-tap="${TAP[to]}">`}
        ${fi(icon)}<span>${label}</span>${to[0] === '#' ? '</a>' : '</button>'}`).join('')}</nav>
      ${none ? '' : `<details class="fold wp-stats" id="vStats"${statsOpen ? ' open' : ''}><summary data-tap="words-stats">${fi('bars')}<b>统计和复习预测</b><span class="wp-r">在学 ${o.learning} · 已掌握 ${o.mastered}${est != null ? ` · 词汇量约 ${est.toLocaleString()}` : ''}</span></summary>
        <div class="stack-s wp-stats-in">
        <div class="stat-grid"><div class="card sunk stat"><b>${o.mastered}</b><span class="tiny muted">已掌握</span></div><div class="card sunk stat"><b>${o.learning}</b><span class="tiny muted">学习中</span></div>
          <div class="card sunk stat"><b>${est != null ? est.toLocaleString() : '—'}</b><span class="tiny muted">${est != null ? '词汇量估计' : '<a class="link" href="#/vocab/test">测词汇量</a>'}</span></div></div>
        <div class="row between"><b class="small">未来 7 天的复习量</b><span class="tiny muted">按你的记忆情况算出</span></div>
        ${o.forecast.some(Boolean) ? `<div class="forecast" aria-label="未来 7 天复习量">${o.forecast.map((v, k) => { const d = new Date(start.getTime() + k * 864e5); return `<div><span class="n">${v || ''}</span><i data-h="${v / maxF * 100}"></i><span class="tiny muted">${k === 0 ? '今天' : k === 1 ? '明天' : '周' + '日一二三四五六'[d.getDay()]}</span></div>`; }).join('')}</div>`
          : '<p class="muted tiny">开始学习后，这里会显示每天大约要复习多少个。</p>'}
        <div class="cal" aria-label="最近 5 周每天复习次数">${o.calendar.map(d => `<i class="l${d.n ? Math.min(4, Math.ceil(d.n / maxC * 4)) : 0}" title="${d.day}：${d.n} 次"></i>`).join('')}</div></div></details>`}`;
    const partE = o.total ? '<p class="tc"><button class="link small wp-link" type="button" id="wbExport" data-tap="words-export">导出单词本：Excel 表格或 Anki ›</button></p>' : '';
    // the filter in force is always one of the buttons: a window made narrower (or wider) keeps it, though its own three
    // (or five) do not have it
    const filts = (tab ? WD_FILT : WD_FILT3).slice();
    if (f && !filts.some(x => x[0] === f)) filts.splice(filts.length - (tab ? 1 : 0), 0, [f, WD_ALL[f]]);
    const partC = `      ${none ? '' : `<div class="wp-search"><form class="searchrow" id="sf" role="search"><input type="search" name="q" aria-label="搜索单词、意思或原句" enterkeyhint="search" placeholder="搜单词、意思${TOUCH ? '' : '（按 / 跳到这里）'}" value="${esc(q)}"></form>
        <div class="seg wp-filt${filts.length > 3 && !tab ? ' more' : ''}" role="group" aria-label="筛选">${filts.map(([k, l]) => `<button type="button" data-f="${k}" aria-pressed="${f === k}">${l}</button>`).join('')}</div></div>
      <div id="listSlot">${listHTML(list, q, page, f, false, tab)}</div>`}`;
    // a tablet sideways (B8's 平板 design, 第 3 批): the list on the left, the right side 今天要背 and the tools, or the word
    // tapped (wordPane); upright and on phones one column as before, a word tapped opens over the page (upright) or a sheet
    view.innerHTML = side ? `<div class="wd-split"><div class="wd-l">${partA}${partC}</div><div class="wd-r">${partB}${partE}<div class="wd-pane" id="wdPane" hidden></div></div></div>`
      : partA + partB + partC + partE + (tab ? '<div class="wd-pane" id="wdPane" hidden></div>' : '');
    bindLookupBox(document.getElementById('wpLookup'));  // 查词 (51-lookup.js)
    // from 1200 wide (99-wide.css): 今天要背 and the book on the left, staying in view; the tools, the stats and the word
    // list on the right. Only with a plan and words: otherwise the page is short enough as one column
    document.body.classList.toggle('wide-words', !!(o.plan && !none) && !tab);  // route() takes it off again (clearWide)
    document.body.classList.toggle('wide-wtab', tab);  // a tablet: 99-zy-words-tab.css; route() takes it off too
    WD.st = st0; WD.sel = 0; WD.after = null; document.body.classList.remove('wide-wopen');
    // come back (from another page) to the entry an open word pushed: the word is not open any more, so the entry goes,
    // or the next back would seem to do nothing (a turn of the tablet keeps it: wdTurn opens the word again)
    if (history.state && history.state.wd && !still) history.back();
    requestAnimationFrame(() => requestAnimationFrame(() => {
      view.querySelectorAll('.vbar i').forEach(i => { i.style.width = i.dataset.w + '%'; });
      view.querySelectorAll('.forecast i').forEach(i => { i.style.height = Math.max(3, i.dataset.h) + '%'; });
    }));
    // Filters, search and pages swap only the list: the rest of the page stays put (no reload flash, no lost scroll).
    const mn = document.getElementById('moreNew');
    if (mn) mn.onclick = async () => {  // today's words are done and the learner wants more: one extra batch now
      mn.disabled = true;
      try { const r = await api('/api/next/vocab/more', { n: 10 }); if (r.added) location.hash = '#/review/more'; else { toast('词书里的词都学过了'); } }
      catch (e) { toast(e.message); mn.disabled = false; }
    };
    const bn = document.getElementById('bookNext');
    if (bn) bn.onclick = async () => {  // the next book, with the plan's pace kept; studied words stay and are skipped
      bn.disabled = true;
      try { await api('/api/next/vocab/plan', { book: nb.id, daily_new: o.plan.daily_new, retention: o.plan.retention }); toast(`已换成《${nb.title}》`); refreshHome().catch(() => {}); vocabView(); }
      catch (e) { toast(e.message); bn.disabled = false; }
    };
    const br = document.getElementById('bookRest');
    if (br) br.onclick = () => { try { localStorage.setItem('flow-book-rest-' + bk.id, '1'); } catch (e) { /* private mode */ } const d = document.getElementById('bookDone'); if (d) d.remove(); };
    const tf = document.getElementById('testFirstX');  // 不用了: not again for this account
    if (tf) tf.onclick = () => { TIPS.mark('vocab-test-hint'); const h = document.getElementById('testFirst'); if (h) h.remove(); };
    const st = st0;
    let revision = 0, deleted = false;
    const reload = WD.after = async remove => {
      const slot = document.getElementById('listSlot');
      if (!slot || WD.st !== st || !active()) return;
      const id = ++revision;
      const current = () => id === revision && slot.isConnected && active();
      slot.classList.add('busy');
      try {
        // Refresh the whole overview after a deletion, including when a newer filter overtakes this read.
        if (remove) deleted = true;
        if (deleted) return await vocabView(st.q, st.page, st.f, current);
        const l = await readList(st.q, st.page, st.f);
        if (!current()) return;
        slot.innerHTML = listHTML(l, st.q, st.page, st.f, false, tab); bindList(); wordMark();
      } catch (e) { if (current()) toast(e.message); }
      finally { if (id === revision) slot.classList.remove('busy'); }
    };
    const bindList = () => {
      view.querySelectorAll('#listSlot [data-card]').forEach(b => b.onclick = () => (tab ? wordPane : cardSheet)(Number(b.dataset.card), reload));
      const pv = document.getElementById('pv'), nx = document.getElementById('nx');
      if (pv) pv.onclick = () => { st.page--; reload().then(() => bringIntoView(document.getElementById('sf'))); };
      if (nx) nx.onclick = () => { st.page++; reload().then(() => bringIntoView(document.getElementById('sf'))); };
      const sc = document.getElementById('sfClear'), sa = document.getElementById('sfAll');
      if (sc) sc.onclick = () => { const i = document.querySelector('#sf input'); if (i) { i.value = ''; if (!TOUCH) i.focus(); } st.q = ''; st.page = 1; reload(); };
      if (sa) sa.onclick = () => { st.f = ''; st.page = 1; view.querySelectorAll('[data-f]').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.f === ''))); reload(); };
    };
    if (!none) document.getElementById('sf').onsubmit = e => { e.preventDefault(); st.q = e.target.q.value.trim(); st.page = 1; reload(); };
    view.querySelectorAll('[data-f]').forEach(b => b.onclick = () => { st.f = b.dataset.f; st.page = 1; view.querySelectorAll('[data-f]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); reload(); });
    document.getElementById('imp').onclick = importSheet;
    const wx = document.getElementById('wbExport'); if (wx) wx.onclick = dataSheet;
    const vs = document.getElementById('vStats');
    if (vs) vs.addEventListener('toggle', () => { try { localStorage.setItem('flow-words-stats', vs.open ? 'open' : ''); } catch (e) { /* private mode */ } });
    bindList();
  }
  // 错题本 (练习 → 复习 → 错题本; review-split-plan.md, 语流 B9 and A0): the mistakes on a page of their own under 练习 —
  // not the word page with a filter — with a way to review the ones due (#/review/other), a search, and nothing else
  async function mistakeView(q, page) {
    if (!S.user) return needLogin('登录后才能看错题本。');
    q = q || ''; page = page || 1;
    const st = { q, page };
    const [list, ov] = await Promise.all([api('/api/next/cards?f=mistake&q=' + encodeURIComponent(q) + '&page=' + page), api('/api/next/vocab')]);
    const due = (ov.other || {}).mistakes || 0;  // the mistakes due: this page is about mistakes (the patterns are counted on 练习)
    // B9's 第三批 (the user, 2026-11-26 17:4x: 「完全做，按照现在的效果图」; ui-refine/batch23 「错题本」): ‹ 练习; a white block
    // of what is due (N 道, about how long); the one main button under it when some are due; the search; one mistake a row
    const oc = ov.other || {}, mins = due && oc.due ? Math.max(1, Math.round((oc.minutes || 0) * due / oc.due)) : 0;
    const body = l => l.items.length ? listHTML(l, st.q, st.page, '', true)
      : `<div class="empty"><p>${st.q ? `没找到「${esc(st.q)}」。可以换个写法，或者搜中文。` : '还没有错题。理解题答错、写作和口语里被改出的错误、读不准的发音、做错的语法题和辨析题，都会自动收进来。'}</p>${st.q ? '<div class="row center"><button class="btn small" type="button" id="sfClear">清除搜索</button></div>' : ''}</div>`;
    view.innerHTML = `<div><a class="link small hit44 wp-back" href="#/practice">‹ 练习</a></div>
      <div class="wp-head"><h1 class="h1">错题本</h1><span class="wp-sub">共 ${list.total} 道 · 做错的题都在这里</span></div>
      ${list.total || q || due ? `<section class="wp-blk"><div class="wp-blk-h"><h2 class="wp-blk-t">到期要复习的</h2>${due ? `<span class="wp-blk-r">约 ${mins} 分钟</span>` : ''}</div>
        <p class="wp-big">${due ? `${due} 道` : '现在没有到期的'}</p><p class="wp-note">到期了会在「错题和句型复习」里再考你</p></section>` : ''}
      ${due ? `<a class="btn primary wp-go" href="#/review/other" id="mbReview">复习到期的 ${due} 道</a>` : ''}
      ${list.total || q ? `<form class="searchrow wp-msearch" id="sf" role="search"><input type="search" name="q" aria-label="搜索错题" enterkeyhint="search" placeholder="搜索错题" value="${esc(q)}"></form>` : ''}
      <div id="listSlot">${body(list)}</div>`;
    const reload = async () => {
      const slot = document.getElementById('listSlot'); slot.classList.add('busy');
      try { const l = await api('/api/next/cards?f=mistake&q=' + encodeURIComponent(st.q) + '&page=' + st.page); slot.innerHTML = body(l); bind(); }
      catch (e) { toast(e.message); } finally { slot.classList.remove('busy'); }
    };
    const bind = () => {
      view.querySelectorAll('#listSlot [data-card]').forEach(b => b.onclick = () => cardSheet(Number(b.dataset.card), reload));
      const pv = document.getElementById('pv'), nx = document.getElementById('nx'), sc = document.getElementById('sfClear');
      if (pv) pv.onclick = () => { st.page--; reload(); };
      if (nx) nx.onclick = () => { st.page++; reload(); };
      if (sc) sc.onclick = () => { const i = document.querySelector('#sf input'); if (i) i.value = ''; st.q = ''; st.page = 1; reload(); };
    };
    const sf = document.getElementById('sf'); if (sf) sf.onsubmit = e => { e.preventDefault(); st.q = e.target.q.value.trim(); st.page = 1; reload(); };
    bind();
  }
  function listHTML(list, q, page, f, mistakes, tab) {
    const pages = Math.max(1, Math.ceil(list.total / list.per));
    // nothing found: say what was searched, and a way out (清除搜索; with a filter on, the search across all of them) (语流 B9)
    const FILT = { word: '单词', phrase: '表达', mistake: '错题', new: '待学', learning: '在学', known: '记得' };
    const none = q ? `没找到「${esc(q)}」${f && FILT[f] ? `（只在「${FILT[f]}」里找了）` : ''}。可以换个写法，或者搜中文意思。` : { new: '没有待学的词：词书里的新词都开始学了。', learning: '没有正在学的词。', known: '还没有记得的词：复习得越久，记得的越多。', word: '还没有单词。选一本词书，或者读文章时点词收藏。', phrase: '还没有收藏的表达。读文章时选中一段文字，或在「地道表达」里点 ☆。',
      mistake: '还没有错题。理解题答错、写作和口语里被改出的错误，都会自动收进来。' }[f] || '还没有单词。选一本词书，或者学一篇材料时点词收藏。';
    const sub = c => c.source === 'mistake' ? '错题 · ' + ({ fix: '改错', question: '理解题', sound: '发音' }[c.kind] || '') + (c.context ? ' · ' + esc(c.context) : '')
      // all AI's: the mark first, as a long line is cut at its end; only the text's gloss before the dictionary's: right after it
      : c.meaning_held && !c.meaning ? esc(zhEn('释义核对中', 'Meaning being checked'))
      : aiUpto(c) && aiUpto(c) < c.meaning.length ? meanAiHTML(c) : (aiUpto(c) ? aiTag() + ' ' : '') + esc(c.meaning || c.context || SOURCE[c.source] || '');
    const lang = definitionLang();
    function preview(c) {
      if (lang === 'zh' || !c.meaning_en || c.meaning_held) return sub(c);
      const en = (c.meaning_en_ai ? aiTag() : '') + '<span lang="en" translate="no">' + esc(c.meaning_en.split('\n')[0]) + '</span>';
      return lang === 'en' ? en : sub(c).split('；')[0] + ' · ' + en;
    }
    // one word a row (B9's 第一批): the English left in the serif, its meaning grey on the right; how well it is held is in
    // its sheet (a tap on the row)
    // 错题本 (mistakes): two lines — the question (serif), its kind and where it came from — and on the right when it is
    // due (a mistake is due the moment it is made: 该复习了, not the card state 待学, B9's audit 第 9 条); › apart, so
    // the English table finds the words alone
    const MK = { fix: '改错', question: '理解题', sound: '发音' };
    const mrow = c => `<button class="xrow" type="button" data-card="${c.id}"><span class="t"><span class="x">${esc(c.text)}</span><span class="m">${[MK[c.kind] || '错题', c.context ? esc(c.context) : ''].filter(Boolean).join(' · ')}</span></span><span class="st">${dueText(c.due)}<span aria-hidden="true"> ›</span></span></button>`;
    return `${list.items.length ? `<div class="xlist wp-list${mistakes ? ' wp-mlist' : ''}" id="clist">${list.items.map(c => { const th = mistakes ? '' : rowTile(c); return mistakes ? mrow(c) : `<button class="xrow${th ? ' has-pic' : ''}" type="button" data-card="${c.id}"><span class="x">${esc(c.text)}</span><span class="m"${c.source === 'mistake' || c.meaning_held ? '' : ' data-zh'}>${preview(c)}</span>${tab ? wordState(c) : ''}${th}</button>`; }).join('')}</div>`
        : `<div class="empty"><p>${none}</p>${q ? `<div class="row center">${f && FILT[f] ? '<button class="btn small" type="button" id="sfAll">在全部里找</button>' : ''}<button class="btn small" type="button" id="sfClear">清除搜索</button></div>` : ''}</div>`}
      ${pages > 1 ? `<div class="pager"><button class="btn small" id="pv" ${page <= 1 ? 'disabled' : ''}>上一页</button><span class="muted small">${page} / ${pages}</span><button class="btn small" id="nx" ${page >= pages ? 'disabled' : ''}>下一页</button></div>` : ''}`;
  }

  // ---- 单词 on a tablet (B8's 平板 design, 第 3 批: 列表 + 详情). Sideways the list stays on the left and a word tapped opens
  // on the right in place of 今天要背 and the tools (‹ 单词概览 brings them back); upright the word takes the page (‹ 单词
  // goes back to the list where it was; the browser's back does too), with the word before and after it at the foot and a
  // swipe left or right for them. ↑ ↓ the word before / after, the space bar says it (a keyboard on the tablet).
  // The filters by where a word is: 待学 (not started), 在学, 记得 (held 3 weeks, or marked 熟知); 表达 as before.
  const WD = { st: null, sel: 0, after: null, y: 0 };
  const WD_FILT = [['', '全部'], ['new', '待学'], ['learning', '在学'], ['known', '记得'], ['phrase', '表达']];
  const WD_FILT3 = [['', '全部'], ['word', '单词'], ['phrase', '表达']];
  const WD_ALL = { word: '单词', phrase: '表达', new: '待学', learning: '在学', known: '记得' };
  function wordState(c) {
    if (c.source === 'mistake') return '';
    const [k, l] = c.known || c.mastered ? ['ok', '记得'] : c.state === 'new' ? ['new', '待学'] : ['on', '在学'];
    return `<span class="wst wst-${k}">${l}</span>`;
  }
  function wordRows() { return [...view.querySelectorAll('#listSlot [data-card]')]; }
  function wordMark() { wordRows().forEach(b => { if (+b.dataset.card === WD.sel) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); }); }
  async function wordPane(id, after) {
    const pane = document.getElementById('wdPane');
    if (!pane) return cardSheet(id, after);
    const side = !!view.querySelector('.wd-split');
    if (!side && !WD.sel) { WD.y = window.scrollY; if (!(history.state && history.state.wd)) history.pushState({ wd: 1 }, ''); }
    WD.sel = id; WD.after = after || WD.after; wordMark();
    document.body.classList.add('wide-wopen'); pane.hidden = false;
    pane.innerHTML = '<p class="loading"><span class="spin"></span></p>';
    if (!side) window.scrollTo(0, 0);
    const tok = wordPane.tok = {};
    const current = wordDetailCurrent(pane);
    const top = `<button class="link wd-back" type="button" id="wdBack"><span aria-hidden="true">‹ </span>${side ? '单词概览' : '单词'}</button>`;
    let d; try { d = await api('/api/next/vocab/card?id=' + id); } catch (e) {
      if (wordPane.tok !== tok || !current()) return;
      pane.innerHTML = `<div class="wd-top">${top}</div><p class="err">${esc(e.message)}</p>`;  // a way back while the page is hidden
      pane.querySelector('#wdBack').onclick = () => wordPaneShut(); return;
    }
    if (wordPane.tok !== tok || !current()) return;  // another word, or another page, since
    const rows = wordRows(), k = rows.findIndex(b => +b.dataset.card === id), prev = rows[k - 1], next = rows[k + 1];
    const name = b => esc((b.querySelector('.x') || b).textContent.trim());
    const foot = side ? '' : `<nav class="wd-nav" aria-label="换词">${prev ? `<button class="link" type="button" data-wgo="${prev.dataset.card}">‹ ${name(prev)}</button>` : '<span></span>'}
      <span class="tiny muted">左右滑换词</span>${next ? `<button class="link" type="button" data-wgo="${next.dataset.card}">${name(next)} ›</button>` : '<span></span>'}</nav>`;
    cardBody(d, WD.after, (html, bind) => {
      pane.innerHTML = html + foot; bind(pane);
      pane.querySelector('#wdBack').onclick = () => wordPaneShut();
      pane.querySelectorAll('[data-wgo]').forEach(b => { b.onclick = () => wordPane(+b.dataset.wgo); });
      if (side) { pane.scrollTop = 0; pane.parentNode.scrollTop = 0; }  // .wd-r scrolls on its own (99-zy-words-tab.css)
    }, () => wordPaneShut(), () => wordPane(id), top);
  }
  function wordPaneShut(popped) {
    const pane = document.getElementById('wdPane'); if (!pane || !WD.sel) return;
    wordPane.tok = null; WD.sel = 0; wordMark();
    document.body.classList.remove('wide-wopen'); pane.hidden = true; pane.innerHTML = '';
    if (!popped && history.state && history.state.wd) history.back();  // the entry the open word pushed (upright, or before a turn)
    if (!view.querySelector('.wd-split')) window.scrollTo(0, WD.y);
  }
  function wordStep(d) {
    const rows = wordRows(); if (!rows.length) return;
    const k = rows.findIndex(b => +b.dataset.card === WD.sel), to = rows[Math.max(0, Math.min(rows.length - 1, k < 0 ? 0 : k + d))];
    if (+to.dataset.card === WD.sel) return;
    if (view.querySelector('.wd-split')) to.scrollIntoView({ block: 'nearest' });
    wordPane(+to.dataset.card);
  }
  window.addEventListener('popstate', () => { if (WD.sel && document.getElementById('wdPane')) wordPaneShut(true); });
  document.addEventListener('keydown', e => {
    if (e.defaultPrevented || !document.body.classList.contains('wide-wtab') || !document.getElementById('wdPane') || e.metaKey || e.ctrlKey || e.altKey) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test((e.target && e.target.tagName) || '') || (e.target && e.target.isContentEditable) || document.body.classList.contains('sheet-open')) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); wordStep(e.key === 'ArrowDown' ? 1 : -1); }
    else if (e.key === 'Escape' && WD.sel) { e.preventDefault(); wordPaneShut(); }
    else if (e.key === ' ' && WD.sel && !(e.target && e.target.closest && e.target.closest('button,a,summary,[role=button],[role=option]'))) { const b = document.querySelector('#wdPane #sayW, #wdPane .tapsay'); if (b) { e.preventDefault(); b.click(); } }
  });
  // upright: a swipe across the word, the word before or after it
  let wdTouch = null;
  document.addEventListener('touchstart', e => { const p = e.target.closest && e.target.closest('#wdPane'); wdTouch = p && WD.sel && !view.querySelector('.wd-split') && e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null; }, { passive: true });
  document.addEventListener('touchend', e => {
    if (!wdTouch || !e.changedTouches.length) return;
    const dx = e.changedTouches[0].clientX - wdTouch.x, dy = e.changedTouches[0].clientY - wdTouch.y; wdTouch = null;
    if (Math.abs(dx) > 70 && Math.abs(dy) < Math.abs(dx) / 2) wordStep(dx < 0 ? 1 : -1);
  }, { passive: true });
  // turned between sideways and upright: the page laid out again for the other way, the same word open
  // (the history entry of an open word stays: upright it is not pushed twice, and closing the word takes it back either way)
  // Also into and out of a tablet's size (Split View, Slide Over: under 700 wide is a phone's page). The page drawn again
  // only while it is still the page shown (another tab tapped meanwhile wins); 查词 too.
  const wdTurn = () => {
    const h = location.hash, still = () => location.hash === h;
    if (/^#\/lookup(\/|$)/.test(h)) { let w = ''; try { w = h.split('/').slice(2).map(x => decodeURIComponent(x)).join('/'); } catch (e) { w = ''; } lookupView(w); return; }
    if (!WD.st || !view.querySelector('.wp-search #sf')) return;  // 单词's own list (not 错题本)
    const sel = WD.sel, st = WD.st;
    vocabView(st.q, st.page, st.f, still).then(() => { if (sel && still()) wordPane(sel); }).catch(() => {});
  };
  [TABLET_WIDE, TABLET].forEach(m => { if (m.addEventListener) m.addEventListener('change', wdTurn); else if (m.addListener) m.addListener(wdTurn); });  // addListener: Safari before 14

  // Memory curve: recall chance from the last review onwards, with today and the target retention marked.
  function curveSVG(c, retention) {
    if (!c.stability || !c.last) return '';
    const W = 300, H = 110, P = 22, now = (Date.now() / 1000 - c.last) / 86400, span = Math.max(14, now * 1.4, (c.due - c.last) / 86400 * 1.6);
    const x = t => P + t / span * (W - P - 6), y = r => 8 + (1 - r) * (H - 30);
    let d = ''; for (let k = 0; k <= 60; k++) { const t = span * k / 60; d += (k ? 'L' : 'M') + x(t).toFixed(1) + ' ' + y(recallAt(c.stability, t)).toFixed(1); }
    const dueT = (c.due - c.last) / 86400;
    return `<svg class="curve" viewBox="0 0 ${W} ${H}" role="img" aria-label="记忆曲线：此刻记得的概率 ${pct(c.recall)}">
      <line class="target" x1="${P}" x2="${W - 6}" y1="${y(retention)}" y2="${y(retention)}"/><text class="lbl" x="${W - 8}" y="${y(retention) - 4}" text-anchor="end">目标 ${Math.round(retention * 100)}%</text>
      <path class="line" d="${d}"/>
      <line class="due" x1="${x(dueT)}" x2="${x(dueT)}" y1="6" y2="${H - 22}"/><text class="lbl" x="${Math.max(x(dueT), P + 58)}" y="${H - 8}" text-anchor="${x(dueT) < P + 58 ? 'start' : 'middle'}">下次复习</text>
      <circle class="now" cx="${x(Math.min(now, span))}" cy="${y(recallAt(c.stability, Math.min(now, span)))}" r="4.5"/><text class="lbl" x="${P}" y="${H - 8}">上次复习</text></svg>`;
  }
  function examplesHTML(c, open) {
    const list = [];
    if (c.context) list.push({ text: c.context, form: c.source === 'mistake' ? ((c.extra || {}).from || c.text) : c.text, pack: c.pack, title: c.source === 'mistake' ? '你当时写的' : '你收藏时的原句', audio: 0, mine: true });
    (c.examples || []).forEach(e => list.push(e));
    // many speakers in a list that can scroll: a faint 「AI」 on each (aiBadge); the grey line is the card's (aiVoiceNote)
    return list.length ? `<div class="exs">${list.map((e, k) => `<div class="ex"><button class="icon-btn has-ai" type="button" data-exp="${k}" aria-label="播放例句（AI 朗读）">${ICON.speak}${aiBadge()}</button>
      <div><div class="text">${open === false ? gapped(e.text, e.form || c.text, false) : gapped(e.text, e.form || c.text, true)}</div>${e.zh && open !== false ? `<div class="tiny muted" data-zh>${esc(e.zh)}</div>` : ''}
      ${e.pack ? `<a class="tiny muted link" href="#/m/${encodeURIComponent(e.pack)}/read">${e.mine ? esc(e.title) : '出自《' + esc(e.title) + '》'}${e.audio ? ' · 原文录音' : ''}</a>` : e.ai ? aiTag() : `<span class="tiny muted">${esc(e.title)}</span>`}</div></div>`).join('')}</div>` : '';
  }
  function wordHead(word, phonetic, more) {
    return `<div class="wd-head" style="overflow-wrap:anywhere"><div class="word tapsay" id="sheetTitle">${esc(word)}</div><div class="ph"><span>${phHTML(phonetic)}${esc(more || '')}</span><button class="icon-btn say-btn" id="sayW" type="button" aria-label="播放读音（AI 朗读）">${ICON.speak}</button></div>${aiVoiceNote('读音由 AI 合成')}</div>`;
  }
  // 词根 · 搭配 · 反义词 (B7's checked word-extras, c.more, the 内测版; A0 12-09): B7's roots take the place of the
  // dictionary's (rootsHTML) where a word has them — its pieces, and with full the line on how they make the word and
  // words of the same root; the collocations and antonyms come after the examples (moreHTML). Two blocks of their own
  // (.wroots, .wmore) so a wide screen can put them in a side column with the picture and the examples (B8's 复习).
  function wordRootsHTML(c, full) {
    const m = (c && c.more) || {}, rs = m.roots || [];
    if (!rs.length) return rootsHTML(c);
    const cog = full ? (m.cognates || []) : [];
    return `<div class="wroots"><div class="wr-parts">${rs.map(p => `<span class="wr-p"><b>${esc(p.part)}</b>${p.zh ? ` <span data-zh>${esc(p.zh)}</span>` : ''}</span>`).join('<span class="wr-plus" aria-hidden="true"> + </span>')}</div>
      ${full && m.story ? `<p class="wr-story" data-zh>${esc(m.story)}</p>` : ''}
      ${cog.length ? `<p class="wr-cog"><span class="wr-k">${zhEn('同根词', 'Same root')}</span> ${cog.map(x => `<span class="wr-c"><b>${esc(x.en)}</b>${x.zh ? ` <span data-zh>${esc(x.zh)}</span>` : ''}</span>`).join('<span aria-hidden="true"> · </span>')}</p>` : ''}</div>`;
  }
  // n: how many collocations show (the rest folded); ex: each with its example. simple (简洁, short, nothing folded):
  // drawn without extrasHTML. Where extrasHTML is drawn too, its collocations (with 「这条不对」) win: these then show
  // only the antonyms; on 简洁 they show.
  function moreHTML(c, n, ex, simple) {
    const m = (c && c.more) || {};
    const own = !simple && ((c && c.extras) || []).some(x => x.kind === 'colloc');
    const col = own ? [] : (m.colloc || []), ant = m.ant || [];
    if (!col.length && !ant.length) return '';
    const li = x => `<li><b>${esc(x.en)}</b>${x.zh ? ` <span data-zh>${esc(x.zh)}</span>` : ''}${ex && x.ex ? `<span class="wm-ex">${esc(x.ex)}${x.ex_zh ? ` <span data-zh>${esc(x.ex_zh)}</span>` : ''}</span>` : ''}</li>`;
    const rest = simple ? [] : col.slice(n);
    return `<section class="xtra-wrap wmore" aria-label="${zhEn('常用搭配和反义词', 'Collocations and opposites')}">
      ${col.length ? `<div class="xtra-h">${zhEn('常用搭配', 'Collocations')}</div><ul class="xtra">${col.slice(0, n).map(li).join('')}</ul>` : ''}
      ${rest.length ? `<details class="xtra-more"><summary>${zhEn(`更多 ${rest.length} 条`, `${rest.length} more`)}</summary><ul class="xtra">${rest.map(li).join('')}</ul></details>` : ''}
      ${ant.length ? `<div class="xtra-h">${zhEn('反义词', 'Opposites')}</div><p class="wm-ant">${ant.map(x => `<span><b>${esc(x.en)}</b>${x.zh ? ` <span data-zh>${esc(x.zh)}</span>` : ''}</span>`).join('<span aria-hidden="true"> · </span>')}</p>` : ''}
    </section>`;
  }
  function rootsHTML(c) {
    return c.roots && c.roots.length ? `<div class="roots">${c.roots.map(r => `<span class="root"><span class="k">${esc(r.kind)}</span> <b>${esc(r.part)}</b> ${esc(r.meaning)}</span>`).join('')}</div>` : '';
  }
  function bindExamples(root, c) {
    const list = []; if (c.context) list.push({ text: c.context, audio: 0 }); (c.examples || []).forEach(e => list.push(e));
    root.querySelectorAll('[data-exp]').forEach(b => b.onclick = () => CLIP.sentence(list[Number(b.dataset.exp)]));
  }
  // 常用搭配和近义、易混词 (words-modes-plan.md 第 4 步; B7's word_extras: AI 生成, checked, nothing taken down): a fold like 易混
  // on the 详细 back and in a word's sheet, marked 「AI 生成」 where it shows; each item has 「这条不对」 (hidden for this
  // learner from then on, a note to 语流's admins with no name, an undo; 放回 in the word's sheet)
  function extrasHTML(c) {
    const xs = (c && c.extras) || []; if (!xs.length) return '';
    // the user, 2026-11-26 (「视觉压力小」): no new box or line, no coloured tag — 「AI 生成」 in grey words; a few of each, the rest folded
    const li = x => `<li data-xid="${x.id}"><b>${esc(x.en)}</b>${x.zh ? ` <span data-zh>${esc(x.zh)}</span>` : ''}${x.diff ? `<span class="xd" data-zh> · ${esc(x.diff)}</span>` : ''}</li>`;
    const col = xs.filter(x => x.kind === 'colloc'), near = xs.filter(x => x.kind === 'near'), SHOW = { colloc: 3, near: 2 };
    const part = (g, kind, title) => g.length ? `<div class="xtra-h" data-xk="${kind}">${title}</div><ul class="xtra" data-xk="${kind}">${g.map(li).join('')}</ul>` : '';
    const more = col.slice(SHOW.colloc).length + near.slice(SHOW.near).length;
    return `<section class="xtra-wrap" aria-label="常用搭配和近义、易混词（AI 生成）"><p class="xtra-ai">常用搭配和近义、易混词 ${aiTag()}</p>
      ${part(col.slice(0, SHOW.colloc), 'colloc', '常用搭配')}${part(near.slice(0, SHOW.near), 'near', '近义和易混词')}
      ${more ? `<details class="xtra-more"><summary>更多 ${more} 条</summary>${part(col.slice(SHOW.colloc), 'colloc', '常用搭配')}${part(near.slice(SHOW.near), 'near', '近义和易混词')}</details>` : ''}
      <div class="xtra-foot"><button class="link small xbad-open" type="button">有不对的？</button><a class="link small" href="#/guide/ai-service">AI 服务说明</a></div></section>`;
  }
  function bindExtras(root, c) {
    const b = root.querySelector('.xbad-open'); if (b) b.onclick = e => { e.stopPropagation(); extraBad(c, root); };
  }
  // 「有不对的？」: one quiet way in; the sheet asks which item, a note if they like, no name shown to the admins
  function extraBad(c, root) {
    const xs = c.extras || []; if (!xs.length) return;
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">哪一条不对？</h2>
      <div class="xpicks" role="radiogroup" aria-labelledby="sheetTitle">${xs.map(x => `<label class="xpick"><input type="radio" name="xpick" value="${x.id}"><span><b>${esc(x.en)}</b>${x.zh ? ' ' + esc(x.zh) : ''}</span></label>`).join('')}</div>
      <label class="stack-s"><span class="small">哪里不对？（可以不写）</span><textarea id="xNote" rows="2" maxlength="100" placeholder="比如：意思不对、不常这样说（不用写你的名字）"></textarea></label>
      <p class="tiny muted">留言会给语流的管理员看，不显示你的名字。标了以后这条不再给你看，在这个词的详情里可以放回。</p>
      <button class="btn primary xgo" id="xGo" type="button" disabled>提交</button><button class="link small xcancel" data-close type="button">取消</button></div>`, card => {
      const go = card.querySelector('#xGo');
      card.querySelectorAll('[name=xpick]').forEach(r => { r.onchange = () => { go.disabled = false; }; });
      go.onclick = async () => {
        const pick = card.querySelector('[name=xpick]:checked'); if (!pick) return;
        const id = +pick.value, x = xs.find(y => y.id === id);
        go.disabled = true;
        try {
          await api('/api/next/vocab/extra-flag', { id, note: card.querySelector('#xNote').value });
          closeSheet(); extraGone(c, id, root);
          undoBar(`已标为不对：「${x.en}」不再给你看`, async () => {
            try { await api('/api/next/vocab/extra-unflag', { id }); c.extras = [...(c.extras || []), x]; toast('已放回'); } catch (y) { toast(y.message); }
          });
        } catch (y) { toast(y.message); go.disabled = false; }
      };
    });
  }
  function extraGone(c, id, root) {  // the item leaves the card at once; an empty group, then the whole fold, go too
    c.extras = (c.extras || []).filter(y => y.id !== id);
    const li = root.querySelector(`li[data-xid="${id}"]`); if (!li) return;
    const ul = li.parentNode; li.remove();
    if (!ul.children.length) { const h = root.querySelector(`.xtra-h[data-xk="${ul.dataset.xk}"]`); if (h) h.remove(); ul.remove(); }
    if (!(c.extras || []).length) { const w = root.querySelector('.xtra-wrap:not(.wmore)'); if (w) w.remove(); }  // not 词根·搭配·反义词's
  }
  // 单词插图 (both sites since r43, B2 2026-12-09; D2's wording): drawn before by AI, checked, shown on the back of a word card and in
  // the word's details, under the word; a small one in the list. No AI mark on or beside them for now (the owner 12-09:
  // a trial, the look comes first). 「这张图不合适」: hidden for this
  // learner from then on, a note to 语流's admins with no name, an undo; 放回 in the word's details.
  // 单词动画 (the 内测版, the owner 12-09 「放进内测版试」): k 'anim', in the picture's place and before it; the drawing
  // stops on its telling frame with the system's 减少动态效果 (asked here: inside an <img> the drawing's own rule is not
  // always told), and in the list it is always still.
  // A picture's name (A0 12-09): lower case, a space or a slash a hyphen, an apostrophe dropped — account for →
  // account-for, his/her → his-her, o'clock → oclock. vocab_service.pic_name is the same rule and sends p.w so already;
  // applied again here (it changes nothing then) so a card kept from before still asks for the right file.
  const picFile = s => String(s || '').toLowerCase().replace(/[ \/]/g, '-').replace(/['\u2019]/g, '');
  // the cards that show one: words, and phrases (2 to 6 words: ice cream, account for; vocab_service.PIC_KINDS)
  const picOf = c => c && (c.kind === 'word' || c.kind === 'phrase') && c.image;
  const picSrc = (p, size) => p.k === 'anim'
    ? `/img/words-anim/${encodeURIComponent(picFile(p.w))}.svg?v=${encodeURIComponent(p.v)}${size === 'thumb' || matchMedia('(prefers-reduced-motion: reduce)').matches ? '&still=1' : ''}`
    : `/img/words/${size}/${encodeURIComponent(picFile(p.w))}.webp?v=${encodeURIComponent(p.v)}`;
  // Small first, then big (A0 12-09 「图片和动画提速」): the list's small one (most often already here) fills the place at
  // once, scaled up, and the 512 one takes it over when it has come (bindPic) — no blank and nothing moving.
  function picHTML(c) {
    const p = picOf(c); if (!p || !picOn()) return '';
    return `<figure class="wpic">${picBox(c, p)}
      <figcaption><button class="link tiny wpic-bad" type="button">这张图不合适</button></figcaption></figure>`;
  }
  function picBox(c, p) {
    // an animation has no smaller file (its still frame is the same drawing): it comes alone
    const lo = p.k === 'anim' ? '' : `<img class="wpic-lo" src="${picSrc(p, 'thumb')}" width="40" height="40" alt="" aria-hidden="true" decoding="async">`;
    return `<span class="wpic-box">${lo}` +
      `<img class="wpic-hi" src="${picSrc(p, '512')}" width="512" height="512" decoding="async" alt="${esc(p.k === 'anim' ? zhEn(`${c.text} 的动画`, `Animation of ${c.text}`) : zhEn(`${c.text} 的插图`, `Illustration of ${c.text}`))}"></span>`;
  }
  // 单词总览的小方块 (the owner 12-09 「可以」 to A0's 方案 A): every row of the list ends in the same square — the word's
  // picture, an animation's still frame with a small play mark, or else a pale square of text in the colour of its part
  // of speech (名词 green, 动词 amber, the rest grey): its roots when the card carries them (c.tile_roots, e.g. ['per',
  // 'spect']: vocab_service.tile_roots, B7's checked word-extras), else its first two letters; a long piece a size
  // smaller. Pictures switched off: text squares only.
  // the first part of the meaning that names one (a word saved while reading starts with the article's own gloss: 「预算；n. 预算」)
  const TILE_TONE = m => {
    const parts = String(m || '').split('；');
    for (let i = 0; i < parts.length; i++) {
      const p = /^\s*([a-z]+)\./.exec(parts[i]);
      if (p) return p[1] === 'n' ? 'wtx-n' : /^v[ti]?$/.test(p[1]) ? 'wtx-v' : 'wtx-o';
    }
    return 'wtx-o';
  };
  function rowTile(c) {
    const p = picOf(c);
    if (p && picOn()) {
      return `<span class="wthumb"><img src="${picSrc(p, 'thumb')}" width="44" height="44" alt="" loading="lazy" decoding="async" draggable="false">${p.k === 'anim' ? '<i class="wplay" aria-hidden="true"></i>' : ''}</span>`;
    }
    let roots = (c && Array.isArray(c.tile_roots) ? c.tile_roots : []).filter(x => typeof x === 'string' && x).slice(0, 2);
    // never the word cut in two (volunt / eer read as a broken word, A0 12-09): a word of up to 6 letters whole on one
    // line (7 at the small size is wider than the square: command, 50 px), a longer one its longest piece when that is
    // a root's length (up to 5: dead, count), otherwise its first two letters, as tools/build_tile_roots.py decides
    // (volunt, nounce, stinct are the word with letters chopped off)
    const low = String((c && c.text) || '').toLowerCase();
    if (roots.length > 1 && roots.join('').toLowerCase() === low) {
      const long = roots.reduce((a, b) => b.length > a.length ? b : a);
      roots = low.length <= 6 ? [low] : long.length <= 5 ? [long] : [];
    }
    const t = String((c && c.text) || '').split('').filter(ch => ch.toLowerCase() !== ch.toUpperCase()).join('') || String((c && c.text) || '').trim();
    const two = t.charAt(0).toUpperCase() + t.charAt(1).toLowerCase();
    const small = roots.some(x => x.length > 5) ? ' wtx-s' : '';
    return `<span class="wthumb wtx ${TILE_TONE(c && c.meaning)}${small}" aria-hidden="true">${roots.length ? roots.map(x => `<b>${esc(x)}</b>`).join('') : `<span class="wtx-one">${esc(two)}</span>`}</span>`;
  }
  // Fetched ahead (A0 12-09 「图片和动画提速」): the next few cards' pictures (and animations) while this one is on the
  // screen, so the back shows them at once; the small ones first, they are tiny. Not with 省流量 on, on a 2G line, nor
  // while 语流's iOS app saves power (PRELOAD.frugal, as for the lessons fetched ahead).
  // The browser keeps them for a year (the URL carries the version); the home-screen app keeps them too (sw.js).
  const picWarmed = new Set(), picWarmKeep = [];
  function picWarm(cards) {
    if (!picOn() || PRELOAD.frugal()) return;
    const ps = cards.map(picOf).filter(Boolean);
    ['thumb', '512'].forEach(size => ps.forEach(p => {
      if (size === 'thumb' && p.k === 'anim') return;  // no smaller file (picHTML)
      const u = picSrc(p, size); if (picWarmed.has(u)) return; picWarmed.add(u);
      const im = new Image(); im.decoding = 'async'; im.onerror = () => picWarmed.delete(u); im.src = u;  // a failed one is asked again
      if (size === '512' && im.decode) im.decode().catch(() => {});
      picWarmKeep.push(im); if (picWarmKeep.length > 24) picWarmKeep.shift();  // held until it has come
    }));
  }
  // A learner who turned 单词插图 off and got a pictured word wrong: one small line where the picture would be (a learner's
  // idea, 12-09), 打开 shows it there and then; at most once a week and never after 不再提示 (this device only).
  const PIC_NUDGE = { at: 'flow-pic-nudge-at', off: 'flow-pic-nudge-off', gap: 7 * 864e5 };
  let picNudgeCard = null;
  function picNudgeHTML(c, missed) {
    if (!missed || !picOf(c) || !picHere() || picOn()) return '';
    let at = 0;
    try {
      if (localStorage.getItem(PIC_NUDGE.off) === '1') return '';
      at = Number(localStorage.getItem(PIC_NUDGE.at)) || 0;
    } catch (e) { return ''; }
    if (picNudgeCard !== c.id) {  // drawn again for the same card (a resize): still there
      if (Date.now() - at < PIC_NUDGE.gap) return '';
      picNudgeCard = c.id;
      try { localStorage.setItem(PIC_NUDGE.at, String(Date.now())); } catch (e) { /* private mode: shown this once */ }
    }
    return `<p class="pic-nudge xtra-marked tiny muted">单词记不住？试试打开单词插图 <button class="link small" type="button" data-pn="on">打开</button> · <button class="link small" type="button" data-pn="off">不再提示</button></p>`;
  }
  function bindPic(root, c) {
    const n = root.querySelector('.pic-nudge');
    if (n) {
      n.querySelector('[data-pn="on"]').onclick = e => {
        e.stopPropagation(); setPic(true); n.insertAdjacentHTML('afterend', picHTML(c)); n.remove(); bindPic(root, c); tabRe(); toast('已打开单词插图');
      };
      n.querySelector('[data-pn="off"]').onclick = e => {
        e.stopPropagation(); try { localStorage.setItem(PIC_NUDGE.off, '1'); } catch (x) { /* nothing to keep it in */ } n.remove();
      };
    }
    const f = root.querySelector('.wpic'); if (!f) return;
    f.querySelector('.wpic-bad').onclick = e => { e.stopPropagation(); picBad(c, root); };
    bindPicImages(f, c, picOf(c));
  }
  function bindPicImages(f, c, p) {
    const hi = f.querySelector('.wpic-hi'), lo = f.querySelector('.wpic-lo');
    // A cached thumb can still work offline. Keep it even when the larger request fails first.
    function failed(img) {
      img.onerror = null;
      // Keep the figure and its report handler in place across rotation. Only try an indexed drawing once.
      if (p && p.k === 'anim' && p.img_v) {
        const still = { w: p.w, k: 'img', v: p.img_v };
        f.querySelector('.wpic-box').outerHTML = picBox(c, still);
        bindPicImages(f, c, still);
        return;
      }
      img.remove();
      if (img === hi && lo && f.contains(lo)) {
        lo.alt = hi.alt;
        lo.removeAttribute('aria-hidden');
      }
      if (!f.querySelector('img') && f.isConnected) {
        const review = f.closest('.review.open-card');
        f.remove();
        if (review) tabRe();
      }
    }
    for (const img of [hi, lo]) {
      if (!img) continue;
      img.onerror = () => failed(img);
      if (img.complete && !img.naturalWidth) failed(img);
    }
    if (hi.complete && hi.naturalWidth) { if (lo) lo.remove(); }  // already here (fetched ahead, picWarm): the big one at once
    else { hi.classList.add('wait'); hi.onload = () => { hi.classList.remove('wait'); if (lo) setTimeout(() => lo.remove(), 200); }; }
  }
  function picBad(c, root) {
    const p = c.image; if (!p) return;
    const WHY = [['wrong', '画的不是这个词'], ['unclear', '看不出画的是什么'], ['upsetting', '让人不舒服'], ['other', '其他']];
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">这张图哪里不合适？</h2>
      <div class="xpicks" role="radiogroup" aria-labelledby="sheetTitle">${WHY.map(([v, t]) => `<label class="xpick"><input type="radio" name="ppick" value="${v}"><span>${t}</span></label>`).join('')}</div>
      <label class="stack-s"><span class="small">还想说什么？（可以不写）</span><textarea id="pNote" rows="2" maxlength="100" placeholder="比如：图上画的是另一样东西（不用写你的名字）"></textarea></label>
      <p class="tiny muted">留言会给语流的管理员看，不显示你的名字。标了以后这张图不再给你看，在这个词的详情里可以放回。</p>
      <button class="btn primary xgo" id="pGo" type="button" disabled>提交</button><button class="link small xcancel" data-close type="button">取消</button></div>`, card => {
      const go = card.querySelector('#pGo');
      card.querySelectorAll('[name=ppick]').forEach(r => { r.onchange = () => { go.disabled = false; }; });
      go.onclick = async () => {
        const pick = card.querySelector('[name=ppick]:checked'); if (!pick) return;
        go.disabled = true;
        try {
          await api('/api/next/vocab/image-flag', { w: p.w, why: pick.value, note: card.querySelector('#pNote').value });
          closeSheet(); c.image = null;
          const f = root.querySelector('.wpic'), fAt = f && f.parentNode, fNext = f && f.nextSibling, fCard = f && f.closest('.review.open-card');
          if (f) { f.remove(); if (fCard) tabRe(); }  // a tablet's two columns drawn again without it
          const rows = () => document.querySelectorAll(`.xrow[data-card="${c.id}"]`);
          rows().forEach(r => {  // the list row behind the sheet too
            const t = r.querySelector('.wthumb'); if (t) t.outerHTML = rowTile(c);  // its square of text now
          });
          undoBar('这张图不再给你看了', async () => {
            try {
              await api('/api/next/vocab/image-unflag', { w: p.w }); c.image = p; toast('已放回');
              if (f && fCard && fCard === view.querySelector('.review.open-card')) tabRe(f);  // back in its place on the answer, turned since or not
              else if (f && fAt && fAt.isConnected) fAt.insertBefore(f, fNext && fNext.parentNode === fAt ? fNext : null);
              rows().forEach(r => { const t = r.querySelector('.wthumb'); if (t) t.outerHTML = rowTile(c); });
            } catch (y) { toast(y.message); }
          });
        } catch (y) { toast(y.message); go.disabled = false; }
      };
    });
  }
  // a line at the bottom for six seconds with 撤销 (like 「已标为太简单」 on the review page)
  function undoBar(text, onUndo) {
    document.querySelectorAll('.easy-bar').forEach(b => b.remove());
    const b = document.createElement('div'); b.className = 'easy-bar'; b.setAttribute('role', 'status');
    b.innerHTML = `<span>${esc(text)}</span><button class="link small" type="button">撤销</button>`;
    document.body.appendChild(b);
    const gone = setTimeout(() => b.remove(), 6000);
    b.querySelector('button').onclick = () => { clearTimeout(gone); b.remove(); onUndo(); };
  }
  // One word's card: in a sheet (phones, computers), or in the pane beside the list (a tablet, 单词: wordPane). paint(html,
  // bind) draws it where it goes; shut() leaves it (the sheet closes, the pane goes back to the list).
  function wordDetailCurrent(node) {
    const owner = snapOwner(), page = routeTurn, hash = location.hash;
    return () => node.isConnected && owner === snapOwner() && page === routeTurn && hash === location.hash;
  }
  async function cardSheet(id, after) {
    openSheet(`<p class="loading"><span class="spin"></span></p>`);
    // The sheet container is shared; only this loading node belongs to this request.
    const current = wordDetailCurrent(sheetCard.querySelector('.loading'));
    let d;
    try { d = await api('/api/next/vocab/card?id=' + id); }
    catch (e) { if (current()) openSheet(`<p class="err">${esc(e.message)}</p>`); return; }
    if (!current()) return;
    cardBody(d, after, (html, bind) => openSheet(html, bind), closeSheet, () => cardSheet(id, after));
  }
  function cardBody(d, after, paint, shut, again, pane) {
    const c = d.card;
    const head = wordHead(c.text, c.phonetic);
    const fix = c.source === 'mistake' && (c.extra || {}).from ? `<div class="fixline"><del>${esc(c.extra.from)}</del> → <ins>${esc(c.text)}</ins></div>` : '';
    const mean = c.meaning ? `<div class="mean" data-zh>${definitionHTML(c, meanAiHTML(c, true))}</div>${c.meaning_dict ? meanBadHTML(c.text) : ''}` : heldHTML(c);
    const tl = { again: '忘了', hard: '模糊', good: '记得', easy: '很熟', known: '熟知', lookup: '读文章时查过' };
    const metaHTML = `<div class="wd-meta">${[c.known ? '熟知' : c.state === 'new' ? (c.source === 'mistake' ? dueText(c.due) : '待学') : `${c.mastered ? '已掌握 · ' : ''}<span title="此刻记得的概率">记得 ${pct(c.recall)}</span>`,
        c.stability ? `记忆稳定性 ${c.stability < 1 ? '不到 1 天' : Math.round(c.stability) + ' 天'}` : '', c.state !== 'new' && !c.known ? dueText(c.due) : ''].filter(Boolean).join(' · ')}</div>`;
    const exHTML = `<div id="exSlot">${examplesHTML(c) || (c.kind === 'word' && S.user ? '<p class="muted tiny"><span class="spin"></span> 正在找例句…</p>' : '')}</div>`;
    const markedHTML = `${d.image_marked && picHere() ? `<div class="xtra-marked tiny muted">你标过这张图不合适 <button class="link small" type="button" id="picBack">放回</button></div>` : ''}
      ${(d.marked || []).length ? `<div class="xtra-marked tiny muted">你标为不对的：${d.marked.map(m => `<span><b>${esc(m.en)}</b> <button class="link small" type="button" data-xback="${m.id}" aria-label="放回 ${esc(m.en)}">放回</button></span>`).join('　')}</div>` : ''}`;
    const histHTML = d.history.length ? `<div class="tiny muted">复习记录：${d.history.slice(-8).map(h => `${new Date(h.created * 1000).toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' })} ${tl[h.rating] || h.rating}`).join(' · ')}</div>` : '';
    const actHTML = `<div class="row"><button class="btn" id="known">${c.known ? '取消熟知，继续复习' : '标为熟知，不再复习'}</button><button class="btn ghost" id="del">删除</button>${pane ? '' : '<button class="btn ghost" data-close>关闭</button>'}</div>${fromLine(c)}`;
    // a tablet's pane (B8's 平板 design; A0 12-09: as full as the review's right column): the word and its meaning beside its
    // picture (no picture: they take the whole width, no square of letters); then white blocks: 例句, 词根, 搭配和反义, 我的记录
    const blk = (cls, title, body) => body && body.replace(/<[^>]+>|\s/g, '') ? `<section class="wd-blk ${cls}">${title ? `<div class="xtra-h">${title}</div>` : ''}${body}</section>` : '';
    const roots = wordRootsHTML(c, true), more = moreHTML(c, 3, true) + `<div id="xtraSlot">${extrasHTML(c)}</div>`;
    paint(pane ? `<div class="stack wd-card">
      <div class="wd-top">${pane}</div>
      <div class="wd-hero"><div class="wd-hl">${head}${fix}${mean}</div>${picHTML(c)}</div>
      <div class="wd-blocks">${blk('wd-ex wd-full', '例句', exHTML)}${blk('wd-roots', '词根', roots)}${blk('wd-more', '', more)}
        ${blk('wd-mine' + ([roots, more].filter(x => x.replace(/<[^>]+>|\s/g, '')).length === 1 ? '' : ' wd-full'), '我的记录', metaHTML + curveSVG(c, d.retention) + histHTML + markedHTML)}</div>
      ${actHTML}</div>` : `<div class="stack">
      ${head + picHTML(c) + fix + mean}${wordRootsHTML(c, true)}
      ${metaHTML}
      ${curveSVG(c, d.retention)}
      ${exHTML}
      ${moreHTML(c, 3, true)}<div id="xtraSlot">${extrasHTML(c)}</div>
      ${markedHTML}
      ${histHTML}
      ${actHTML}</div>`, card => {
      card.querySelectorAll('#sayW, .tapsay').forEach(b => { b.onclick = () => CLIP.word(c); });
      const fl = card.querySelector('.from-line'); if (fl && !pane) fl.addEventListener('click', () => closeSheet());  // the record opens on the page, not under the sheet
      bindExamples(card, c);
      bindExtras(card, c); bindPic(card, c); bindMeanBad(card);
      // Empty example blocks are omitted on tablets. The action belongs to this render even without examples.
      const known = card.querySelector('#known'), del = card.querySelector('#del');
      const slot = card.querySelector('#exSlot'), current = wordDetailCurrent(del);
      const pb = card.querySelector('#picBack'); if (pb) pb.onclick = async () => {  // 放回: the picture again, the card drawn again
        pb.disabled = true;
        try { await api('/api/next/vocab/image-unflag', { w: d.image_marked.w }); if (current()) { toast('已放回'); again(); } } catch (e) { if (current()) toast(e.message); pb.disabled = false; }
      };
      card.querySelectorAll('[data-xback]').forEach(b => { b.onclick = async () => {  // 放回: shown again, the card drawn again
        b.disabled = true;
        try { await api('/api/next/vocab/extra-unflag', { id: +b.dataset.xback }); if (current()) { toast('已放回'); again(); } } catch (e) { if (current()) toast(e.message); b.disabled = false; }
      }; });
      if (c.kind === 'word' && S.user && !(c.examples || []).length) {
        api('/api/next/vocab/examples', { words: [c.text.toLowerCase()], request_id: sameRid('ve', [c.text.toLowerCase()]) }).then(r => {
          if (!current()) return;
          const ex = (r.examples || {})[c.text.toLowerCase()];
          if (ex && ex.length) c.examples = ex;
          slot.innerHTML = examplesHTML(c) || '<p class="muted tiny">暂时没有例句。</p>'; bindExamples(slot, c);
        }).catch(() => { if (current()) slot.innerHTML = examplesHTML(c) || (pane ? '<p class="muted tiny">暂时没有例句。</p>' : ''); });
      }
      del.setAttribute('aria-label', '删除 ' + c.text);
      const change = async remove => {
        if (!current() || known.disabled || del.disabled) return;
        if (remove && !confirm(zhEn('删除这个词和它的复习记录？'))) return;
        known.disabled = del.disabled = true;
        try {
          if (remove) await api('/api/next/cards/delete', { id: c.id });
          else await api('/api/next/vocab/known', { id: c.id, known: !c.known });
          if (!current()) return;
          shut();
          if (!remove) { toast(c.known ? '已恢复复习' : '已标为熟知'); refreshHome().catch(() => {}); }
          if (after) after(remove);
        } catch (e) {
          if (current()) { toast(e.message); known.disabled = del.disabled = false; }
        }
      };
      known.onclick = () => change(false);
      del.onclick = () => change(true);
    });
    CLIP.word(c);
  }
  function importSheet() {
    const owner = snapOwner(), page = routeTurn, hash = location.hash;
    const onPage = () => owner === snapOwner() && page === routeTurn && hash === location.hash;
    openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">导入词表</h2>
      <p class="muted small">每行一个单词或短语（也可以用逗号分开），一次最多 500 个。词典里有的会自动配上释义和例句；已经在复习里的会跳过。适合导入老师给的或自己整理的词表。</p>
      <textarea id="impText" data-draft="words-import" rows="8" placeholder="abandon&#10;make ends meet&#10;serendipity"></textarea>
      <div role="alert" class="small" hidden></div>
      <div class="row"><button class="btn primary" id="impGo">导入</button><button class="btn ghost" data-close>取消</button></div></div>`, card => {
      const go = card.querySelector('#impGo'), field = card.querySelector('#impText'), note = card.querySelector('[role=alert]');
      const current = () => go.isConnected && onPage();
      go.onclick = async () => {
        if (go.disabled || !current()) return;
        const text = field.value, clearSent = submittedDraft(field);
        go.disabled = true; note.hidden = true;
        try {
          const r = await api('/api/next/vocab/import', { text });
          if (!current()) return;
          if (field.value !== text) {
            note.textContent = zhEn('已处理提交时的词表。后续修改尚未导入。', 'The submitted list was processed. Later edits have not been imported.');
            note.hidden = false; go.disabled = false; return;
          }
          clearSent(); closeSheet();
          toast(`导入了 ${r.added} 个${r.skipped ? `，跳过 ${r.skipped} 个已有的` : ''}`);
          refreshHome().catch(() => {});
          vocabView('', 1, '', onPage).catch(e => { if (onPage()) toast(e.message); });
        } catch (x) {
          if (!current()) return;
          note.textContent = x.network ? zhEn('未能确认导入结果，请联网后重试。', 'Could not confirm the import. Reconnect and retry.') : x.message;
          note.hidden = false; go.disabled = false;
        }
      };
    });
  }

  async function planView() {
    if (!S.user) return needLogin('登录后才能制定背词计划。');
    const o = await api('/api/next/vocab');
    const cur = o.plan || { book: o.suggested_book, daily_new: 10, retention: 0.9 };
    let book = cur.book, daily = cur.daily_new, ret = cur.retention, wm = cur.word_minutes || 0;
    // 考试冲刺: the chip pressed is the exam being prepared for (saved with the plan), with its date (42-sprint.js).
    const prof = (S.home && S.home.profile) || {}, exam0 = prof.exam || '', date0 = prof.exam_date || '';
    let examSel = exam0;
    // One book in the picker: title, word count and what it is for; a data book (专四、专八…) also says how it was made.
    // a book compiled by Flow (专四、专八) says so on its card, not only inside 「这份词书怎么来的」
    const unofficial = b => !!b.basis && b.basis.indexOf('不是官方词表') >= 0;
    const bookCard = b => `<div class="bookcell"><button class="card flat bookc" data-book="${esc(b.id)}" aria-pressed="${b.id === book}">
        <span class="bk-top"><b>${esc(b.title)}</b><span class="bk-tags">${b.id === o.suggested_book ? '<span class="pill green">推荐</span>' : ''}<span class="pill bk-on">已选</span><span class="tiny muted bk-n">${(b.count || b.size || 0).toLocaleString()} 词</span></span></span>
        ${b.blurb ? `<span class="small">${esc(b.blurb)}</span>` : ''}${unofficial(b) ? '<span class="tiny muted bk-own">语流自编，不是官方词表</span>' : ''}${b.range ? `<span class="tiny muted">词频第 ${b.range} 位</span>` : ''}</button>
        ${b.basis ? `<details class="basis"><summary>这份词书怎么来的</summary><p class="tiny muted">${esc(b.basis)}</p></details>` : ''}</div>`;
    // a vocabulary test, on the plan or taken before there was one (o.test): its known words are skipped unless unticked
    const tested = !!((o.plan && o.plan.estimate != null) || o.test), testSkip = o.plan ? o.plan.test_skip : o.test && o.test.skip_rank;
    // 减负 (P1, 12-08): five counts and 自己定 three to a row; the word time as 「跟着每天计划」, 10, 15 and 更多 for the rest
    const dnMain = o.daily_new_options.filter(v => v <= 30), dnOwn0 = dnMain.indexOf(daily) < 0;
    const wmOpts = o.word_minutes_options || [], wmMain = wmOpts.filter(v => v === 10 || v === 15), wmRest = wmOpts.filter(v => wmMain.indexOf(v) < 0);
    const wmOpen = wmRest.indexOf(wm) >= 0;
    view.innerHTML = `<h1 class="h1">背词计划</h1><span class="muted small">随时可以改，已学的进度不会丢。</span>
      <div class="section glist plan-top">
        <button class="grow" type="button" id="bookRow" aria-expanded="false" aria-controls="bookLayer"><span class="t">词书</span><span class="v" id="bookNow" aria-live="polite"></span><span class="go" aria-hidden="true">›</span></button>
        <button class="grow" type="button" id="impBook"><span class="t">自己的词表</span><span class="v muted">导入老师给的</span><span class="go" aria-hidden="true">›</span></button>
      </div>
      <div id="bookNote"></div>
      <div class="section stack-s plan-layer" id="bookLayer" hidden>
        ${(o.exam_goals || []).length ? `<div class="stack-s"><span class="small" id="goalQ">你在准备什么考试？点一下就选好对应的词书。</span>
          <div class="chips" id="goal" role="group" aria-labelledby="goalQ">${[{ title: '不考试', book: '' }, ...o.exam_goals].map(g => `<button class="chip" data-goal="${esc(g.book)}" data-exam="${g.exam ? esc(g.book) : ''}" aria-pressed="false">${esc(g.title)}</button>`).join('')}</div>${planExamRow(prof, o.today)}</div>` : ''}
        <div id="bookSelInfo"></div>
        <div class="bookgroups" id="allBooks"><span class="muted tiny">按词频的词书从你的水平往上走；其他词书按考试或用途分组，点一本就选中。</span>${(o.groups || [...new Set(o.books.map(b => b.group))]).map(g => `<section class="bookgroup" aria-label="${esc(g)}"><div class="kicker">${esc(g)}</div><div class="books">${o.books.filter(b => b.group === g).map(bookCard).join('')}</div></section>`).join('')}</div>
        <button class="btn ghost small" type="button" id="bookDone">收起</button></div>
      <div class="section card flat stack-s"><h2 class="h2">每天新词</h2><div class="chips grid3" id="dn">${dnMain.map(v => `<button class="chip" data-v="${v}" aria-pressed="${v === daily}">${v} 个</button>`).join('')}<button class="chip" type="button" id="dnMine" aria-pressed="${dnOwn0}" aria-controls="dnOwnRow">自己定</button></div>
        <div class="row" id="dnOwnRow" ${dnOwn0 ? '' : 'hidden'}><label class="small" for="dnOwn">每天</label><input id="dnOwn" type="number" inputmode="numeric" min="1" max="200" step="1" class="num-in" value="${dnOwn0 ? daily : ''}" placeholder="1–200"><span class="small muted">个新词（最多 200）</span></div>
        <span class="muted tiny" id="dnHint"></span><button class="btn small" type="button" id="dnTen" hidden>改成每天 10 个</button></div>
      <div class="section card flat stack-s"><h2 class="h2">单词每天</h2><div class="chips grid3" id="wm"><button class="chip wide" data-m="0" aria-pressed="${!wm}">${o.word_auto ? `跟着每天计划（${o.word_auto} 分钟）` : '不限时间'}</button>${wmMain.map(v => `<button class="chip" data-m="${v}" aria-pressed="${v === wm}">${v} 分钟</button>`).join('')}${wmRest.length ? `<button class="chip" type="button" id="wmMore" aria-expanded="${wmOpen}" ${wmOpen ? 'hidden' : ''}>更多</button>` : ''}${wmRest.map(v => `<button class="chip" data-m="${v}" data-more aria-pressed="${v === wm}" ${wmOpen ? '' : 'hidden'}>${v} 分钟</button>`).join('')}</div>
        <span class="muted tiny" id="wmHint"></span><button class="btn small" type="button" id="wmFit" hidden></button></div>
      <div class="section stack-s"><h2 class="h2">目标记住率</h2><div class="chips" id="rt">${o.retention_options.map(v => `<button class="chip" data-v="${v}" aria-pressed="${v === ret}">${Math.round(v * 100)}%</button>`).join('')}</div>
        <span class="muted tiny">系统会在你记住的概率降到这个数时安排复习。越高记得越牢，但每天复习更多；90% 是比较均衡的选择。</span></div>
      ${tested ? `<label class="section checkline"><input type="checkbox" id="skipKnown" ${(o.plan ? o.plan.skip_rank : o.test.skip_rank) ? 'checked' : ''}>跳过测试显示你已经认识的常用词${testSkip ? `（词频前 ${testSkip} 位）` : ''}，按词频的词书不受影响</label>` : ''}
      <div class="section row savebar"><button class="btn primary" id="savePlan">${o.plan ? '保存' : '开始背'}</button><a class="btn ghost" href="#/cards">取消</a></div>
      <div class="section card flat stack-s" id="remind"><h2 class="h2">复习提醒</h2>
        <span class="muted tiny">遗忘曲线最怕"到期没人提醒"。选一个每天方便的时间：</span>
        <div class="row"><select id="rHour" aria-label="提醒时间">${Array.from({ length: 18 }, (_, k) => k + 6).map(h => `<option value="${h}" ${h === o.reminder.hour ? 'selected' : ''}>每天 ${h}:00</option>`).join('')}</select></div>
        <label class="checkline"><input type="checkbox" id="rMail" ${o.reminder.enabled ? 'checked' : ''} ${o.reminder.has_email ? '' : 'disabled'}><span>到点发邮件提醒（只在有词要复习时发）${o.reminder.has_email ? '' : '<br><span class="muted tiny">账号还没绑定邮箱：可以在<a class="link" href="#/me">「我的」</a>里绑定，或者先用下面的日历提醒。</span>'}</span></label>
        <div class="row"><a class="btn small" id="rCal" href="/api/next/vocab/reminder.ics?hour=${o.reminder.hour}">加到手机日历</a><span class="muted tiny">日历每天到点提醒，不依赖任何 App</span></div>
        ${window.FlowApp && FlowApp.has && FlowApp.has('notify') ? `<div class="row" id="rAppRow">${appRowHTML(false)}</div>` : ''}
        <div class="row between" id="onceRow"><span class="small" id="onceNow">${o.reminder.once ? `下一次：${onceLabel(o.reminder.once)}（只管这一次）` : '哪天这个点没空，可以只改下一次的时间。'}</span><button class="btn small" type="button" id="onceBtn">这次什么时候复习</button></div></div>`;
    const meta = id => o.books.find(b => b.id === id) || {};
    // Days left: words not yet studied, minus the ones this plan skips (everyday words; for exam and data books, what the test showed you know).
    const hint = () => {
      const sk = document.getElementById('skipKnown'), b = meta(book);
      const skip = book === 'core' || (sk ? sk.checked : true) ? (b.skippable || 0) : 0;
      const done = o.book && o.book.id === book ? o.book.started : 0;
      const days = Math.ceil(Math.max(0, (b.size || 0) - skip - done) / daily);
      // the top row names the book whole (a long title wraps, never cut); the rest of what was said about it is in the layer
      document.getElementById('bookNow').textContent = b.title ? `《${b.title}》 · ${(b.count || b.size || 0).toLocaleString()} 词` : '还没选词书';
      document.getElementById('bookNote').innerHTML = (b.title && unofficial(b) ? '<p class="tiny muted bk-own">语流自编，不是官方词表</p>' : '') +
        (b.title && !tested && b.group !== '按词频' ? '<p class="small" id="testFirst">这本书从最常用的词开始。没测过词汇量的话，<a class="link" href="#/vocab/test">先测 3 分钟</a>，跳过你已经认识的词。</p>' : '');
      document.getElementById('bookSelInfo').innerHTML = b.title ? `<div class="card flat booksel stack-s"><span class="small"><b>已选《${esc(b.title)}》</b>${book === o.suggested_book ? ' <span class="pill green">推荐</span>' : ''}</span>${b.blurb ? `<span class="small">${esc(b.blurb)}</span>` : ''}</div>`
        : '<span class="small muted">点上面的考试，或在下面挑一本。</span>';
      const px = document.getElementById('pxRow');
      if (px) { px.hidden = !examSel; document.getElementById('pxHint').textContent = planExamHint(examSel, document.getElementById('pxDate').value, meta(examSel), book, daily, o.book && o.book.id === examSel ? o.book.started : 0, o.today); }
      // a month in: the same numbers as the day's estimate (vocab_service: reviews by target retention, answers, pace)
      const L = o.load || { answer_seconds: 9.5, per_review: 1.2, per_new: 3, month_reviews_per_new: {} };
      const month = Math.round(daily * (L.month_reviews_per_new[String(ret)] || 6));
      const mins = Math.max(1, Math.round((month * L.per_review + daily * L.per_new) * L.answer_seconds / 60));
      // half an hour or more a day: the number as it is, and the way out (10 new words a day), one tap away
      const heavy = b.title && mins >= 30, ten = heavy && daily > 10;
      // 单词每天 (r28): the new words a day that cap keeps up with, a month in; the book's days at that pace
      // an exam date on this plan's book: the words get at least what it needs, whatever 单词每天 says (word_cap's exam floor)
      const floor = wm && o.plan && book === o.plan.book ? o.word_floor || 0 : 0;
      const cap = wm ? Math.max(wm, floor) : o.word_auto, perNew = L.per_new + (L.month_reviews_per_new[String(ret)] || 6) * L.per_review;
      const fit = cap ? Math.max(1, Math.floor(cap * 60 / L.answer_seconds / perNew)) : 0, slow = cap && daily > fit;
      const capDays = cap ? Math.ceil(Math.max(0, (b.size || 0) - skip - done) / Math.min(daily, fit)) : days;
      // one line (P1): days to finish and the minutes a day a month in; how they are worked out is in the guide
      document.getElementById('dnHint').textContent = !b.title ? '先选一本词书。' : `约 ${capDays} 天学完${skip ? `（跳过 ${skip} 个常用词）` : ''} · 一个月后每天约 ${mins} 分钟${ten && !cap ? '，时间紧可以改成每天 10 个' : ''}`;      document.getElementById('dnTen').hidden = !ten || !!cap;
      document.getElementById('wmHint').textContent = !cap ? '不限时间：每天到期的复习和新词都排进今天。'
        : `${floor > wm ? `赶上考试，单词每天至少要 ${floor} 分钟，比选的 ${wm} 分钟多。` : ''}按单词每天 ${cap} 分钟，每天大约能学 ${fit} 个新词${slow ? `。每天 ${daily} 个新词，一个月后单词每天约 ${mins} 分钟，比 ${cap} 分钟多：可以把单词时间改长，或者新词改成 ${fit} 个` : ''}。`;
      const wf = document.getElementById('wmFit'); wf.hidden = !slow; wf.textContent = `新词改成每天 ${fit} 个`; wf.dataset.n = fit;
    };
    // The exam chips follow the chosen book: its exam, or 「不考试」 for a book by frequency; another book (学术、商务…) lights none.
    const syncGoal = () => view.querySelectorAll('[data-goal]').forEach(x => x.setAttribute('aria-pressed', String(examSel ? x.dataset.exam === examSel : x.dataset.goal ? x.dataset.goal === book : meta(book).group === '按词频')));
    const choose = id => { book = id; view.querySelectorAll('[data-book]').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.book === id))); syncGoal(); hint(); };
    view.querySelectorAll('[data-book]').forEach(b => b.onclick = () => choose(b.dataset.book));
    view.querySelectorAll('[data-goal]').forEach(b => b.onclick = () => { examSel = b.dataset.exam || ''; choose(b.dataset.goal || o.suggested_book); });
    const pxDate = document.getElementById('pxDate'); if (pxDate) pxDate.oninput = hint;
    // 词书 opens the layer under the row (exams, the chosen book, every book); 收起 or the row again closes it
    const bookRow = document.getElementById('bookRow'), layer = document.getElementById('bookLayer');
    const openLayer = open => { layer.hidden = !open; bookRow.setAttribute('aria-expanded', String(open)); };
    bookRow.onclick = () => openLayer(layer.hidden);
    document.getElementById('bookDone').onclick = () => { openLayer(false); bookRow.focus(); };
    if (!o.plan) openLayer(true);  // the first plan: the book is the first thing to choose
    syncGoal();
    const pick = (sel, set) => view.querySelectorAll(sel + ' [data-v]').forEach(b => b.onclick = () => { set(Number(b.dataset.v)); view.querySelectorAll(sel + ' [data-v]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); hint(); });
    // 自己定: its own chip; the number field shows only while it is chosen
    const dnMine = document.getElementById('dnMine'), dnRow = document.getElementById('dnOwnRow'), dnIn = document.getElementById('dnOwn');
    const ownMode = on => { dnMine.setAttribute('aria-pressed', String(on)); dnRow.hidden = !on; if (on) view.querySelectorAll('#dn [data-v]').forEach(x => x.setAttribute('aria-pressed', 'false')); else dnIn.value = ''; };
    pick('#dn', v => { daily = v; ownMode(false); }); pick('#rt', v => { ret = v; });
    dnMine.onclick = () => { ownMode(true); if (!dnIn.value) dnIn.value = daily; dnIn.focus(); };
    view.querySelectorAll('#wm [data-m]').forEach(b => b.onclick = () => { wm = Number(b.dataset.m); view.querySelectorAll('#wm [data-m]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); hint(); });
    const wmMore = document.getElementById('wmMore');
    if (wmMore) wmMore.onclick = () => {  // 更多: the other times take its place
      const rest = view.querySelectorAll('#wm [data-more]'); rest.forEach(x => { x.hidden = false; });
      wmMore.setAttribute('aria-expanded', 'true'); wmMore.hidden = true; if (rest[0]) rest[0].focus();
    };
    document.getElementById('wmFit').onclick = e => {  // the new words a day that fit the time, one tap away
      const v = Number(e.currentTarget.dataset.n), chip = view.querySelector(`#dn [data-v="${v}"]`);
      if (chip) chip.click(); else { daily = v; ownMode(true); dnIn.value = v; hint(); }
    };
    document.getElementById('dnTen').onclick = () => { const t = view.querySelector('#dn [data-v="10"]'); if (t) t.click(); };
    dnIn.oninput = e => {
      const v = Math.round(Number(e.target.value));
      if (v >= 1 && v <= 200) { daily = v; hint(); }
    };
    const skBox = document.getElementById('skipKnown'); if (skBox) skBox.onchange = hint;
    document.getElementById('impBook').onclick = importSheet;
    hint();
    const rHour = document.getElementById('rHour'), rMail = document.getElementById('rMail'), rCal = document.getElementById('rCal');
    const saveRemind = async () => { rCal.href = '/api/next/vocab/reminder.ics?hour=' + rHour.value; try { appNotify({ ...(await api('/api/next/vocab/reminder', { enabled: rMail.checked, hour: Number(rHour.value) })), forecast: o.forecast }); toast(rMail.checked ? `每天 ${rHour.value}:00 会提醒你` : '提醒时间已更新'); } catch (x) { toast(x.message); rMail.checked = false; } };
    rHour.onchange = saveRemind; rMail.onchange = saveRemind;
    const bindApp = () => {  // the app (iOS, Android, desktop): ask once for notifications, then schedule them from the reminder
      const row = document.getElementById('rAppRow'); if (!row) return;
      const redo = async () => { const on = await appOn(); if (!document.contains(row)) return; row.innerHTML = appRowHTML(on); bindApp(); };
      const on = document.getElementById('rApp');
      if (on) on.onclick = async () => {
        let ok = false; try { ok = await Promise.resolve(FlowApp.notify.ask()); } catch (e) { ok = false; }
        if (!ok) { toast(`通知没有打开：可以到${appPlace()[1]}里打开`); return; }
        try { const v = await api('/api/next/vocab'); appNotify({ ...v.reminder, forecast: v.forecast }); toast(`好，每天 ${v.reminder.hour}:00 用 App 通知提醒你（有词要复习的日子）`); } catch (e) { toast(e.message); }
        redo();
      };
      const off = document.getElementById('rAppOff');
      if (off) off.onclick = async () => { try { await Promise.resolve(FlowApp.notify.off()); toast('App 通知提醒关了；邮件和日历提醒照旧'); } catch (e) { toast(e.message || '没有关掉，再试一次'); } redo(); };
      const set = document.getElementById('rAppSet');
      if (set) set.onclick = () => { try { FlowApp.notify.settings(); } catch (e) { toast(`可以到${appPlace()[1]}里改`); } };
    };
    bindApp();
    const appRow = document.getElementById('rAppRow');  // drawn as off at first; then as the app says (asynchronously)
    if (appRow) appOn().then(on => { if (on && document.contains(appRow)) { appRow.innerHTML = appRowHTML(true); bindApp(); } });
    document.getElementById('onceBtn').onclick = () => remindOnce(x => { document.getElementById('onceNow').textContent = x.once ? `下一次：${onceLabel(x.once)}（只管这一次）` : '哪天这个点没空，可以只改下一次的时间。'; });
    document.getElementById('savePlan').onclick = async e => {
      const btn = e.currentTarget; btn.disabled = true;
      const sk = document.getElementById('skipKnown');
      const date = examSel && pxDate ? pxDate.value : '';
      try {
        await api('/api/next/vocab/plan', { book, daily_new: daily, retention: ret, word_minutes: wm, ...(sk ? { skip_known: sk.checked } : {}) });
        if (examSel !== exam0 || date !== date0) await api('/api/next/exam/goal', { exam: examSel, date });
        await refreshHome(); toast('计划已保存'); location.hash = '#/cards';
      }
      catch (x) { toast(x.message); btn.disabled = false; }
    };
  }

  async function vocabTest() {
    const session = guestProgress;
    const t = await api('/api/next/vocab/test');
    const items = t.items, answers = {}; let i = 0;
    function show() {
      document.body.classList.add('reviewing');
      if (i >= items.length) return finish();
      view.innerHTML = `<h1 class="sr-only">测词汇量</h1><div class="bar-progress"><i id="rp"></i></div><div class="review vtest enter"><p class="muted small">认识这个词吗？看到能想起大概意思就算认识。<br>有几个是编出来的假词，用来校正估计。</p>
        <div class="wordbig">${esc(items[i])}</div>
        <div class="choice two">${KNOW.order([['1', 'good', '认识'], ['0', '', '不认识']]).map(([a, cls, t], k) => `<button class="${cls}" data-a="${a}">${t}${TOUCH ? '' : `<small>${k ? '→' : '←'}</small>`}</button>`).join('')}</div>
        <p class="muted tiny tc">${i + 1} / ${items.length}</p></div>`;
      document.getElementById('rp').style.width = (i / items.length * 100) + '%';
      view.querySelectorAll('[data-a]').forEach(b => b.onclick = () => answer(b.dataset.a === '1'));
      document.onkeydown = e => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); answer((e.key === 'ArrowRight') === (KNOW.side() === 'right')); } };
    }
    function answer(yes) { answers[items[i]] = yes; haptic('select'); i++; show(); }
    async function finish() {
      document.onkeydown = null; swipeOff(); document.body.classList.remove('reviewing');
      view.innerHTML = `<p class="loading"><span class="spin"></span> 正在估算…</p>`;
      const r = await api('/api/next/vocab/test', { answers });
      if (r.guessing) {
        view.innerHTML = `<div class="card done-card enter stack"><h1>这次测试不计入结果</h1>
          <p>你选了不少假词。请重新测一次，没把握的词选「不认识」。</p>
          <div class="row center"><button class="btn primary" id="retest">重新测</button><a class="btn ghost" href="#/cards">返回单词</a></div></div>`;
        document.getElementById('retest').onclick = () => vocabTest();
        return;
      }
      if (!S.user && session === guestProgress) guestProgress.answers = answers;  // handed off only by this guest's sign-in
      const o = S.user ? await api('/api/next/vocab') : null;
      const titles = r.titles || {}, title = titles[r.suggest] || r.suggest;
      // already on a book not by frequency (雅思、专四…): the test has just set what it skips, so that book goes on
      const onBook = o && o.plan && (o.books || []).find(b => b.id === o.plan.book), keep = onBook && onBook.group !== '按词频' && onBook.id !== r.suggest ? onBook : null;
      view.innerHTML = `<div class="card done-card enter stack"><div class="kicker">词汇量估计</div><div class="huge">${r.estimate.toLocaleString()}</div>
        <p class="muted small">按词频分段抽样估算，误差约几百词。</p>
        <div class="vt-bands">${Object.entries(r.bands).map(([k, v]) => `<div class="row between small"><span>${esc(titles[k] || k)}</span><span class="vbar"><i data-w="${v * 100}"></i></span><span class="muted">${Math.round(v * 100)}%</span></div>`).join('')}</div>
        <p>${r.ceiling ? `常用的 2 万词你几乎都认识，超出了这个测试能测的范围。建议用《${esc(title)}》这类考试词表${o && o.books.some(b => b.group === '英语专业') ? '，或在「背词计划」里选英语专业的词书' : ''}，也可以导入自己的词表。` : `建议从《${esc(title)}》开始。`}</p>
        ${S.user ? '' : '<p class="muted small">在本页登录可保存结果，刷新或关闭后需重测。</p>'}
        ${keep ? `<p id="keepNote">${keep.skippable ? `《${esc(keep.title)}》里你认识的约 ${keep.skippable.toLocaleString()} 个常用词已经跳过，接着背剩下的。` : `《${esc(keep.title)}》照常背；这次测试没有可以跳过的常用词。`}</p>` : ''}
        <div class="row center">${keep ? `<a class="btn primary" id="keepBook" href="#/cards">继续背《${esc(keep.title)}》</a><button class="btn" id="useBook">改用《${esc(title)}》</button>`
          : `<button class="btn primary" id="useBook">用《${esc(title)}》开始</button>`}<button class="btn" id="retest">重新测</button>${keep ? '' : '<a class="btn ghost" href="#/cards">返回单词</a>'}</div></div>`;
      document.getElementById('retest').onclick = () => vocabTest();
      requestAnimationFrame(() => requestAnimationFrame(() => view.querySelectorAll('.vbar i').forEach(x => { x.style.width = x.dataset.w + '%'; })));
      document.getElementById('useBook').onclick = async () => {
        if (!S.user) return needLogin('登录后可以按测试结果制定背词计划。');
        try { const cur = (o && o.plan) || {}; await api('/api/next/vocab/plan', { book: r.suggest, daily_new: cur.daily_new || 10, retention: cur.retention || 0.9 });
          await api('/api/next/vocab/test', { answers }); await refreshHome(); location.hash = '#/cards'; } catch (e) { toast(e.message); }
      };
    }
    swipeOn(() => { if (i >= items.length) return null; const [right, left] = KNOW.swipe(() => answer(true), () => answer(false)); return { right, left }; });  // as on the buttons
    show();
  }

