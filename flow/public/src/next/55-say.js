  /* ---------- 这句话用英语怎么说 (say_service.py; P04-1, A0 2026-12-15; the 内测版 only) ----------
     查词 with a Chinese sentence (51-lookup.js sayAskHTML): which meaning first, then #/say/<intent>/<k>, the line with its
     recording, tone and where it fits. A line kept is asked on its own page (#/phrases/go), one question a line a day:
     认识 (which meaning), 自己说 (a scene, type it), and from a week later 换个场景. The server judges every answer, so
     nothing is asked or queued offline. The address holds the sample's id and a number, never what was typed. */
  const sayHref = (intent, k) => `#/say/${encodeURIComponent(intent)}/${k}`;
  // the learner's own accent of the two recordings; none, or no file: the browser's voice (never an AI one made on request)
  function sayPlay(audio, text) {
    const vs = Object.keys(audio || {}), v = vs.indexOf(S.voice) >= 0 ? S.voice : vs.find(x => x.indexOf(CLIP.accent()) === 0) || vs[0];
    if (!v) { TTS.word(text); return; }
    SV.playUrl(audio[v], text, null, { rate: 1 });
  }
  // a line and its speaker; bindSays() gives every speaker in an element its recording
  function sayLineHTML(text, audio, cls) {
    return `<div class="sy-line ${cls || ''}"><p lang="en" translate="no">${esc(text)}</p>${sayIcon(`data-say="${esc(text)}" data-au="${esc(JSON.stringify(audio || {}))}"`, zhEn('听：', 'Play: ') + text)}</div>`;
  }
  function bindSays(el) {
    el.querySelectorAll('[data-au]').forEach(b => { b.onclick = () => sayPlay(JSON.parse(b.dataset.au), b.dataset.say); });
  }
  // the meanings to choose from: links, so that 返回, a turned tablet and signing in come back to the same one
  function saySensesHTML(intent, ask, senses, at) {
    return `<p class="sy-ask">${zhEn(`<span data-zh>${esc(ask)}</span>`, 'Which of these do you mean?')}</p><div class="sy-pick">${senses.map(s =>
      `<a class="sy-opt" href="${sayHref(intent, s.k)}"${s.k === at ? ' aria-current="true"' : ''}><span data-zh>${esc(s.label)}</span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div>`;
  }
  // in 查词's answer: the question, or that the sentence is not there yet and which ones are
  function sayAskHTML(say, q) {
    const h = say.hit;
    if (h) {
      return `<section class="sy-card" aria-labelledby="syH"><p class="sy-kick">这句话用英语怎么说</p><h2 class="sy-zh" id="syH" data-zh>${esc(h.zh)}</h2>${saySensesHTML(h.intent, h.ask, h.senses)}</section>`;
    }
    return `<section class="sy-card" aria-labelledby="syH"><p class="sy-kick">这句话用英语怎么说</p><h2 class="sy-none" id="syH">还没有这一句</h2>
      <p class="small muted">每一句都要先审过意思、语气和用在哪儿，才放进来，现在还不多。你可以先看看这几句：</p>
      <div class="sy-pick">${say.have.map(zh => `<a class="sy-opt" href="${lookupHref(zh)}"><span data-zh>${esc(zh)}</span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div></section>`;
  }

  async function sayView(intent, k) {
    const at = location.hash;
    let o;
    try { o = await api('/api/next/phrases/line', { intent, k: /^\d$/.test(k) ? Number(k) : -1 }); }
    catch (e) { if (e.status !== 404) throw e; if (location.hash === at) view.innerHTML = `<div><a class="link small" href="#/lookup">← 查词</a></div><div class="empty"><p>${esc(e.message)}</p></div>`; return; }
    if (location.hash !== at) return;
    document.body.classList.add('wide-say');  // a tablet's two columns (97-say.css); route() takes it off again (clearWide)
    view.innerHTML = `<div><a class="link small" href="${lookupHref(o.zh)}">← 查词</a></div>
      <div class="sy-head"><p class="sy-kick">这句话用英语怎么说</p><h1 class="h1" data-zh>${esc(o.zh)}</h1></div>
      <div class="sy-two"><section class="sy-card sy-main" aria-label="说法"><p class="sy-when" data-zh>${esc(o.label)}</p>
          ${sayLineHTML(o.say, o.audio, 'big')}${aiVoiceNote('朗读由 AI 合成', 'p', 'lk-voice')}
          <dl class="sy-facts"><div><dt>语气和场合</dt><dd data-zh>${esc(o.register)}</dd></div>
            <div><dt>接着可以说</dt><dd>${sayLineHTML(o.next, o.next_audio)}</dd></div></dl>
          <div id="syKeep"></div></section>
        <section class="sy-side" aria-label="换一种意思">${saySensesHTML(intent, o.ask, o.senses, Number(k))}</section></div>`;
    bindSays(view);
    const keep = document.getElementById('syKeep');
    const kept = () => { keep.innerHTML = `<p class="small sy-kept"><span aria-hidden="true">✓</span> 已存进我的说法。 <span>从明天起，这句每天最多问一题。</span></p><a class="btn" href="#/phrases">看我的说法</a>`; };
    if (o.kept) { keep.innerHTML = `<p class="small sy-kept"><span aria-hidden="true">✓</span> 在你的说法里。</p><a class="btn" href="#/phrases">看我的说法</a>`; return; }
    keep.innerHTML = `<button class="btn primary block" type="button" id="syKeepB">存下来练</button><p class="tiny muted">先认意思，再自己说；一周后换个场景，看你用不用得上。</p>`;
    document.getElementById('syKeepB').onclick = async e => {
      if (!S.user) { needLogin(zhEn('登录后才能存下来，并按时间问你。', 'Sign in to keep this line and be asked about it later.')); return; }
      const b = e.currentTarget; b.disabled = true;
      try { await api('/api/next/phrases/keep', { unit: o.unit }); if (b.isConnected) { flyToBank(o.say, b); kept(); announce('已存进我的说法'); } }
      catch (x) { b.disabled = false; toast(x.message); }
    };
  }

  /* ---------- 我的说法 (#/phrases) ---------- */
  // whole days from today to a time, by calendar day (as 50-words.js dueText)
  function daysTo(t) { const day = x => { const d = new Date(x); d.setHours(0, 0, 0, 0); return d.getTime(); }; return Math.round((day(t * 1000) - day(Date.now())) / 864e5); }
  function sayWhen(x) {
    if (x.asked) return '今天要问，答完再看';
    if (x.held) return '快到换场景的那天了，先不显示';
    const n = daysTo(x.next_at);
    return n <= 0 ? '今天问' : n === 1 ? '明天问' : `${n} 天后问`;
  }
  async function phrasesView() {
    const at = location.hash;
    if (!S.user) { view.innerHTML = `<h1 class="h1">我的说法</h1><div class="empty"><p>登录后才能存下来，并按时间问你。</p><button class="btn primary" type="button" id="syIn">登录</button></div>`; document.getElementById('syIn').onclick = () => needLogin(''); return; }
    const d = await api('/api/next/phrases');
    if (location.hash !== at) return;
    const row = x => `<li class="sy-row" data-u="${esc(x.unit)}"><div class="sy-row-t">${x.held ? `<p class="sy-zh2" data-zh>${esc(x.zh)}</p>` : `${sayLineHTML(x.say, x.audio)}<p class="small muted" data-zh>${esc(x.label)}</p>`}
        <p class="tiny muted">${[x.stage === 'recall' ? '自己说' : '认意思', sayWhen(x), x.scenes.used ? `换场景用上 ${x.scenes.used} 次` : ''].filter(Boolean).map(t => `<span>${esc(t)}</span>`).join('<span aria-hidden="true"> · </span>')}</p></div>
        <button class="link small sy-del" type="button" data-del aria-label="${esc(zhEn('删除：', 'Delete: ') + (x.held ? x.zh : x.say))}">删除</button></li>`;
    if (d.items.length > 2) document.body.classList.add('wide-say');  // a tablet sideways: two columns of them (97-say.css)
    view.innerHTML = `<div><a class="link small" href="#/cards">← 单词</a></div><h1 class="h1">我的说法</h1>
      ${d.due ? `<a class="btn primary block sy-go" href="#/phrases/go" data-tap="phrases-go">${zhEn(`开始今天的 ${d.due} 题`, `Start today's ${d.due} ${d.due === 1 ? 'question' : 'questions'}`)}</a>` : d.items.length ? '<p class="small muted">今天没有要问的。每句一天最多问一题。</p>' : ''}
      ${d.items.length ? `<ul class="sy-list">${d.items.map(row).join('')}</ul>` : `<div class="sy-card"><h2 class="sy-none">还没有存下来的说法</h2><p class="small muted">在查词里输入一句中文，先选是哪种意思，再把英文说法存下来。现在有这几句：</p>
        <div class="sy-pick">${d.have.map(zh => `<a class="sy-opt" href="${lookupHref(zh)}"><span data-zh>${esc(zh)}</span><span class="go" aria-hidden="true">›</span></a>`).join('')}</div></div>`}`;
    bindSays(view);
    view.querySelectorAll('[data-del]').forEach(b => { b.onclick = () => {
      const li = b.closest('.sy-row');
      openSheet(`<div class="stack"><h2 class="h2" id="sheetTitle">删掉这句说法？</h2><p class="small">它的复习安排和练习记录会一起删掉，删了就找不回来。</p>
        <div class="row"><button class="btn" type="button" id="syYes">删掉</button><button class="link small hit44" type="button" data-close>先不删</button></div></div>`, card => {
        card.querySelector('#syYes').onclick = async e => {
          const y = e.currentTarget; y.disabled = true;
          try { await api('/api/next/phrases/remove', { unit: li.dataset.u }); closeSheet(); toast('已删除'); refreshHome().catch(() => {}); if (location.hash === at) route(true, true); }
          // deleted on another device already: gone is what was asked for
          catch (x) { if (x.status === 404) { dataForget(); closeSheet(); if (location.hash === at) route(true, true); return; } y.disabled = false; toast(x.message); }
        };
      });
    }; });
  }

  /* ---------- 今天的题 (#/phrases/go) ---------- */
  const SAY_HEAD = { right: '对了', other: '不是这个意思', exact: '说对了', equivalent: '可以，这样说也对', other_way: '这样也办到了', sense_mismatch: '英文没错，常用来说另一种意思',
    differs: '意思不太一样', wrong: '这样说不对', none: '这种说法还没收进来，你自己对一下', skip: '先看一遍，下次再说' };
  async function phrasesRound() {
    if (!S.user) { location.replace('#/phrases'); return; }
    const at = location.hash, here = () => location.hash === at;
    const d = await api('/api/next/phrases/round');
    if (!here()) return;
    const items = d.items; let i = 0, good = 0, left = 0;  // left: what is still due after this round's ten
    if (!items.length) { end(); return; }
    ask();

    function ask() {
      const q = items[i], read = q.ability === 'read', t0 = Date.now();
      let op = rid('say'), sent = null, hints = 0, busy = false;
      document.body.classList.add('reviewing');  // a phone: no tabs while answering, as in review; route() takes it off
      view.innerHTML = `<div class="sy-q enter"><div class="chk-top"><span class="tiny muted">${read ? '认意思' : q.ability === 'use' ? '换个场景' : '自己说'} · ${i + 1} / ${items.length}</span><a class="link small hit44" href="#/phrases">退出</a></div>
        ${read ? `<h1 class="sy-en" lang="en" translate="no">${esc(q.line)}</h1><p class="small muted">什么时候会这样说？</p>
          <div class="sy-pick">${q.options.map((o, n) => `<button class="sy-opt" type="button" data-k="${o.k}"><span class="k" aria-hidden="true">${'ABCD'[n]}</span><span class="t" data-zh>${esc(o.label)}</span></button>`).join('')}</div>`
        : `<h1 class="sy-scene" data-zh>${esc(q.scene_zh)}</h1>${q.other_en ? `<p class="sy-other"><span class="tiny muted">对方说</span><span lang="en" translate="no">${esc(q.other_en)}</span></p>` : ''}
          <p class="sy-aim"><span class="tiny muted">你要做到</span><span data-zh>${esc(q.outcome_zh)}</span></p>
          <textarea id="syText" rows="2" maxlength="300" lang="en" spellcheck="false" autocorrect="off" autocapitalize="off" autocomplete="off" data-submit="#sySend" aria-label="用英文怎么说" placeholder="${esc(zhEn('用英文写你会说的话', 'Type what you would say'))}"></textarea>
          <p class="sy-hint" id="syHint" aria-live="polite" hidden></p>
          <div class="sy-acts"><button class="btn primary" type="button" id="sySend">写好了</button><button class="btn" type="button" id="syHintB">给点提示</button><button class="btn" type="button" id="sySkip">想不起来</button></div>`}
        <div class="sy-res" id="syRes" aria-live="polite"></div></div>`;
      window.scrollTo(0, 0);
      const box = view.querySelector('.sy-q'), key = { card: q.card, ability: q.ability, scene: q.scene };
      const lock = on => { busy = on; box.querySelectorAll('button,textarea').forEach(b => { b.disabled = on; }); };
      const send = async (body, b) => {
        if (busy) return;
        const same = JSON.stringify(body);
        if (sent !== null && sent !== same) op = rid('say');  // another answer than the one that did not get through
        sent = same; lock(true);
        let r;
        try { r = await api('/api/next/phrases/answer', { ...key, ...body, operation_id: op, support: Math.min(hints, 1), ms: Math.min(Date.now() - t0, 3599999) }); }
        catch (e) {
          if (!box.isConnected) return;
          lock(false);
          if (e.code === 'gone') { toast(e.message); dataForget(); phrasesRound().catch(x => toast(x.message)); return; }  // answered on another device, or the reply was lost
          toast(e.message); return;
        }
        if (box.isConnected) result(r, b, op);
      };
      if (read) {
        box.querySelectorAll('[data-k]').forEach(b => { b.onclick = () => send({ choice: Number(b.dataset.k) }, b); });
        document.onkeydown = e => { if (!sheetEl.hidden || isTyping(e) || e.altKey) return; const n = Number(e.key); if (n >= 1 && n <= 4 && !e.metaKey && !e.ctrlKey && !busy) { const b = box.querySelectorAll('[data-k]')[n - 1]; if (b) b.click(); } };
      } else {
        const inp = box.querySelector('#syText');
        document.onkeydown = null;
        if (!TOUCH) inp.focus();
        box.querySelector('#sySend').onclick = () => { const text = inp.value.trim(); if (!text) { toast('先写一句英文'); inp.focus(); return; } send({ text }); };
        box.querySelector('#sySkip').onclick = () => send({ skip: true });
        box.querySelector('#syHintB').onclick = async e => {
          const b = e.currentTarget; b.disabled = true;
          try {
            const r = await api('/api/next/phrases/hint', { ...key, step: hints + 1 });
            if (!b.isConnected) return;
            hints++; const h = box.querySelector('#syHint'); h.hidden = false;
            h.innerHTML = `<span class="tiny muted">提示</span> ${r.goal_zh ? `<span data-zh>${esc(r.goal_zh)}</span>` : `<span lang="en" translate="no">${esc(r.hint)}</span>`}`;
            if (r.more) { b.disabled = false; b.textContent = '再提示一点'; } else b.hidden = true;
          } catch (x) { b.disabled = false; toast(x.message); }
        };
      }

      function result(r, b, done) {
        const ok = ['right', 'exact', 'equivalent', 'other_way'].indexOf(r.match) >= 0, misfit = r.fits === false && (r.match === 'exact' || r.match === 'equivalent');
        if (ok && !misfit) good++;
        left = r.left || 0;
        if (read) box.querySelectorAll('[data-k]').forEach(x => {
          const it = q.options.find(o => o.k === Number(x.dataset.k));
          x.classList.toggle('right', it.label === r.line.label); x.classList.toggle('wrong', x === b && it.label !== r.line.label); x.classList.toggle('gone', it.label !== r.line.label && x !== b);
        });
        else { box.querySelector('.sy-acts').hidden = true; const h = box.querySelector('#syHint'); if (h) h.hidden = true; }
        // away: a scene where the line does not belong. What was to be done is said instead of the line, and the learner's
        // own word is asked about that, never by comparing with the line
        const away = r.fits === false, l = r.line, also = (r.also || []).slice(0, 2);
        const head = misfit ? '这句话放在这里不合适' : away && r.self ? '你自己对一下' : SAY_HEAD[r.match];
        const why = !r.why ? '' : `<p class="small">${ok ? '不过这一句英语里不这么说：' : ''}${r.of ? `<span lang="en" translate="no">${esc(r.of)}</span>` : ''}<span data-zh>${esc(r.why)}</span></p>`;
        const note = r.match === 'other_way' ? '<p class="small">没用上你存的那句也没关系，不算错。</p>' : r.means && !away ? `<p class="small">这句一般是说：<span data-zh>${esc(r.means)}</span></p>` : '';
        box.querySelector('#syRes').innerHTML = `<h2 class="sy-h${ok && !misfit ? ' ok' : ''}">${ok && !misfit ? '<span aria-hidden="true">✓</span> ' : ''}${esc(head)}</h2>
          ${why}${note}
          ${away ? `<p>这里该做的是：<span data-zh>${esc(r.goal_zh)}</span></p>${misfit ? '' : `<p class="small muted">这里不该用存的那句：<span lang="en" translate="no">${esc(l.say)}</span></p>`}${r.note ? `<p class="small muted" data-zh>${esc(r.note)}</p>` : ''}`
            : `${read ? '' : '<p class="tiny muted">你存的说法</p>'}${sayLineHTML(l.say, l.audio)}${also.length && !read ? `<p class="tiny muted">也可以说</p>${also.map(t => `<p class="sy-also" lang="en" translate="no">${esc(t)}</p>`).join('')}` : ''}`}
          ${read ? `<p class="small muted" data-zh>${esc(l.register)}</p>` : ''}
          ${r.self ? `<div class="sy-self"><p class="small">${away ? '你写的做到了吗？' : '对着看，你写的意思到了吗？'}</p><div class="row"><button class="btn" type="button" data-self="hard">${away ? zhEn('做到了', 'It did') : '意思到了'}</button><button class="btn" type="button" data-self="again">还差一点</button></div></div>`
            : `<p class="tiny muted" id="syNext">${nextText(r)}</p><button class="btn primary block" type="button" id="syGo">${i + 1 < items.length ? '下一题' : '完成'}</button>`}`;
        bindSays(box); announce(head);
        box.querySelectorAll('[data-self]').forEach(x => { x.onclick = async () => {
          box.querySelectorAll('[data-self]').forEach(y => { y.disabled = true; });
          try { const s = await api('/api/next/phrases/self', { operation_id: done, rating: x.dataset.self }); if (x.dataset.self === 'hard') good++;
            const w = box.querySelector('.sy-self'); if (w) { w.innerHTML = `<p class="tiny muted">${nextText({ ...r, days: s.days })}</p><button class="btn primary block" type="button" id="syGo">${i + 1 < items.length ? '下一题' : '完成'}</button>`; go(); } }
          catch (e) { toast(e.message); if (e.status === 404) { dataForget(); phrasesRound().catch(x => toast(x.message)); return; } box.querySelectorAll('[data-self]').forEach(y => { y.disabled = false; }); }
        }; });
        go();
      }
      function nextText(r) {
        if (r.unlocked) return '意思记牢了，下次改成自己说。';
        return r.ability === 'use' ? '换场景只看你用不用得上，不改复习安排。' : r.days === 1 ? '明天再问。' : r.days ? `${r.days} 天后再问。` : '改天再问。';
      }
      function go() {
        const b = box.querySelector('#syGo'); if (!b) { document.onkeydown = null; return; }
        b.disabled = false; b.onclick = () => { i++; if (i < items.length) ask(); else end(); };
        document.onkeydown = e => { if (!sheetEl.hidden || isTyping(e)) return; if ((e.key === 'Enter' || e.key === ' ') && !e.isComposing && !(e.target.closest && e.target.closest('button,a'))) { e.preventDefault(); b.click(); } };
        b.scrollIntoView({ block: 'nearest', behavior: REDUCED ? 'auto' : 'smooth' }); b.focus({ preventScroll: true });
      }
    }
    function end() {
      document.onkeydown = null; document.body.classList.remove('reviewing');
      const n = items.length;
      view.innerHTML = `<div class="sy-end tc"><h1 class="h1">${left ? '这一轮做完了' : n ? '今天的题做完了' : '今天没有要问的'}</h1><p class="small muted">${n ? (good ? zhEn(`${n} 题里，${good} 题说到位了。`, `${good} of ${n} did the job.`) : '没说上来的，之后还会再问。') : '每句一天最多问一题。'}</p>
        <div class="row center"><a class="btn" href="#/phrases">我的说法</a>${left ? `<button class="btn primary" type="button" id="syMore">${zhEn(`再做 ${left} 题`, `${left} more`)}</button>` : '<a class="btn primary" href="#/">回到今日</a>'}</div></div>`;
      const more = document.getElementById('syMore'); if (more) more.onclick = () => { dataForget(); phrasesRound().catch(x => toast(x.message)); };
      window.scrollTo(0, 0); announce(view.querySelector('h1').textContent);
      if (n) refreshHome().catch(() => {});
    }
  }
  // 今日 and 练习: a row of its own, never part of the plan (home.phrases; say_service.today)
  function phrasesRow() {
    const p = phase1On() && S.user && S.home && S.home.phrases;
    if (!p) return null;
    return { title: p.due ? `存下来的说法：${p.due} 题` : '存下来的说法', done: !p.due, minutes: 1, href: p.due ? '#/phrases/go' : '#/phrases' };
  }
