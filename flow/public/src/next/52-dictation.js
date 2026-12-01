  /* ---------- 听写三级 (scenes/dictation-page.md, B9; A0 12-01): 单词、句子、段落 — the 内测版 only (phase1On) ----------
     #/dictation lists the three; #/dictation/word|sentence|passage[/<id>] is one page for all three: a big play button,
     a box to write in (no autocorrect, no capitals, no spell check: the spelling is what is tested), no text; then 「对一下」
     marks it on the server (skills_service.dictation_check: the words aligned, each wrong one with a reason a rule can
     tell). 段落 plays three times: at speed, read slowly in sense groups with time to write, at speed again. */
  const DICT_LEVELS = { word: '单词', sentence: '句子', passage: '段落' };
  const DICT_PASS = [['常速', 'at speed'], ['按意群慢读', 'slowly, in sense groups'], ['常速', 'at speed again']];
  const passLabel = p => zhEn(`第 ${p + 1} / 3 遍：${DICT_PASS[p][0]}`, `Pass ${p + 1} of 3: ${DICT_PASS[p][1]}`);
  const DICT_WHY = {
    missing: x => `漏了 ${x.w}`,
    spelling: x => `${x.w}：听对了，拼成了 ${x.wrote}`,
    same: x => `${x.w}：写成了同音的 ${x.wrote}`,
    heard: x => `${x.w}：听成了 ${x.wrote}`,
    weak: x => (x.wrote ? `${x.w}：这里读得很轻，写成了 ${x.wrote}` : `${x.w}：这里读得很轻`),
    link: x => `${x.w}：和前面的 ${x.prev} 连在一起读了`,
  };
  async function dictationView(level, pid) {
    if (!S.user || !phase1On()) { location.replace('#/practice'); return; }
    if (!DICT_LEVELS[level]) return dictationHome();
    return dictationRound(level, pid);
  }
  async function dictationHome() {
    const d = await api('/api/next/dictation');
    const row = (lv, line, icon, tap) => `<a class="pc-row" href="#/dictation/${lv}" data-tap="${tap}">${fi(icon)}<span class="pc-name">${DICT_LEVELS[lv]}</span><span class="tiny muted dict-n">${line}</span></a>`;
    const rows = [
      d.word.n ? row('word', `今天 ${d.word.n} 个词`, 'book', 'dictation-word') : '',
      d.sentence.n ? row('sentence', d.sentence.last != null ? `上次 ${Math.round(d.sentence.last * 100)}%` : `${d.sentence.n} 句`, 'read', 'dictation-sentence') : '',
      d.passage.n ? row('passage', `做过 ${d.passage.done} / ${d.passage.of} 段`, 'docpen', 'dictation-passage') : '',
    ].join('');
    view.innerHTML = `<div><a class="link small" href="#/practice">← 练习</a></div>
      <div><h1 class="h1">听写</h1><p class="muted small">听一遍写下来，看哪里没听出来、为什么。录音由 AI 朗读（自然人声）。</p></div>
      ${rows ? `<section class="pc-card dict-levels" aria-label="听写的三级">${rows}</section>` : '<div class="empty"><p>今天没有可以听写的内容：先背几个词，或者学一篇文章。</p></div>'}
      ${d.passage.n ? `<p class="tiny muted">「备考专四」的里程碑：近 60 天听写 ${d.passage.milestone.total} 段、每段八成以上，现在 ${d.passage.milestone.n} 段。</p>` : ''}`;
  }
  async function dictationRound(level, pid) {
    const src = level === 'passage' ? await api('/api/next/dictation/passage' + (pid ? '?id=' + encodeURIComponent(pid) : ''))
      : await api('/api/next/dictation/' + level);
    const items = level === 'passage' ? [src] : src.items;
    if (!items.length) { view.innerHTML = '<div><a class="link small" href="#/dictation">← 听写</a></div><div class="empty"><p>今天这一级没有可以听写的内容。</p></div>'; return; }
    let k = 0;
    const voiceOf = vs => (vs.includes(S.voice) ? S.voice : vs[0]);
    const draw = () => {
      const it = items[k], st = { pass: 0, next: 0, tok: 0, timer: 0 };  // pass: the one playing or last played; next: what 播放 plays
      const head = level === 'passage' ? `第 ${it.index} / ${it.of} 段 · ${esc(it.level)} · ${it.words} 词` : `第 ${k + 1} / ${items.length} 个`;
      const multi = level === 'passage';
      view.innerHTML = `<div><a class="link small" href="#/dictation">← 听写</a></div>
        <div class="study-head"><span class="kicker">听写 · ${DICT_LEVELS[level]} · ${head}</span>${level === 'passage' ? `<h1 class="h1">${esc(it.title_en || it.title)}</h1>` : ''}</div>
        ${aiVoiceNote('朗读由 AI 合成')}
        <div class="dict-box stack-s" id="dBox">
          <div class="row dict-play"><button class="btn primary" type="button" id="dPlay">${playIcon(false, 15)}<span>播放</span></button>
            ${level === 'sentence' ? '<button class="chip small" type="button" id="dSlow" aria-pressed="false">慢速</button>' : ''}
            <span class="tiny muted" id="dPass" aria-live="polite">${multi ? passLabel(0) : ''}</span></div>
          ${multi ? '<p class="tiny muted">放完一遍会接着放下一遍：常速一遍，按意群慢读一遍（每个意群后停一下，留时间写），再常速一遍。</p>' : ''}
          ${level === 'word' ? '<input class="spell" id="dIn" type="text" lang="en" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" enterkeyhint="done" aria-label="听到的词">'
            : `<textarea class="dict-in" id="dIn" lang="en" rows="${multi ? 6 : 3}" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" aria-label="听到的内容"></textarea>`}
          <div class="row between"><button class="link small" type="button" id="dAgain">重听这一遍</button><button class="btn" type="button" id="dCheck">对一下</button></div>
        </div>
        <div id="dRes"></div>`;
      const inp = view.querySelector('#dIn'), play = view.querySelector('#dPlay'), check = view.querySelector('#dCheck'), passEl = view.querySelector('#dPass');
      // one solid button on the page: 播放 until something is written, then 对一下
      const primary = () => { const w = !!inp.value.trim(); play.classList.toggle('primary', !w); check.classList.toggle('primary', w); };
      inp.oninput = primary;
      let slow = false;
      const passSrc = p => `/audio/${voiceOf(it.voices)}/${encodeURIComponent(it.id + (p === 1 ? '-slow' : ''))}.mp4?v=${it.version}`;
      // the three passes one after another; a new play, 对一下 or leaving the page ends the chain (st.tok). After a pass the
      // play button says which pass comes next, so a phone that refuses to start it on its own needs one tap.
      const stopChain = () => { st.tok++; clearTimeout(st.timer); };
      const playPass = (p, chain) => {
        stopChain();
        const tok = st.tok;
        st.pass = p; if (passEl) passEl.textContent = passLabel(p);
        CLIP.play(passSrc(p), 0, Infinity, '', () => {
          if (tok !== st.tok || !chain) return;
          st.next = p >= 2 ? 0 : p + 1;
          play.querySelector('span').textContent = p >= 2 ? zhEn('从头再放', 'Play again') : zhEn(`放第 ${p + 2} 遍`, `Play pass ${p + 2}`);
          if (p >= 2) return;
          st.timer = setTimeout(() => { if (tok === st.tok && document.body.contains(play)) playPass(p + 1, true); }, 2000);
        }, null, { rate: 1 });
      };
      // 句子: its recording loaded before the tap (WeChat and iPhones play only what a tap starts, not after an await)
      let narReady = null;
      if (level === 'sentence') narReady = NAR.load(it.pack, voiceOf(it.voices), it.version).then(ok => ok && NAR.meta && NAR.meta.sentences[it.i]);
      let narAt = null;
      if (narReady) narReady.then(x => { narAt = x || null; });
      const sayIt = again => {
        if (level === 'word') { CLIP.word({ audio: it.audio, text: '' }); return; }
        if (level === 'passage') { if (again) playPass(st.pass, false); else playPass(st.next, true); return; }
        if (!narAt) { toast('这一句的录音还没准备好'); return; }
        NAR.play(narAt.s, narAt.e, null, null); NAR.audio.playbackRate = slow ? 0.75 : 1;
      };
      play.onclick = () => sayIt(false);
      view.querySelector('#dAgain').onclick = () => sayIt(true);
      const sl = view.querySelector('#dSlow');
      if (sl) sl.onclick = () => { slow = !slow; sl.setAttribute('aria-pressed', String(slow)); sl.classList.toggle('on', slow); };
      check.onclick = async () => {
        if (!inp.value.trim()) { toast('先写下听到的内容'); inp.focus(); return; }
        stopChain(); CLIP.stop(); NAR.stop(); check.disabled = true;
        const body = level === 'word' ? { level, id: it.id, typed: inp.value } : level === 'sentence' ? { level, pack: it.pack, i: it.i, typed: inp.value } : { level, id: it.id, typed: inp.value };
        let r;
        try { r = await api('/api/next/dictation/check', body); } catch (e) { toast(e.message); check.disabled = false; return; }
        view.querySelector('#dBox').hidden = true;
        result(it, r, inp.value);
      };
    };
    // 对答案: what was written over the text, word by word; a wrong word on a grey ground (not red) and why
    function result(it, r, typed) {
      const wrong = r.words.filter(x => x.extra || !x.ok);
      const marked = r.words.map(x => x.extra ? `<s class="dict-x">${esc(x.extra)}</s>` : x.ok ? esc(x.w) : `<mark class="dict-w">${esc(x.w)}</mark>`).join(' ');
      const why = wrong.map(x => {
        const line = x.extra ? `多写了 ${x.extra}` : DICT_WHY[x.why](x);
        const add = level !== 'word' && x.why === 'spelling' ? ` <button class="link tiny" type="button" data-add="${esc(x.w)}">加进生词本</button>` : '';
        return `<li>${esc(line)}${add}</li>`;
      }).join('');
      // 段落: the sense groups with something missed in them, each to hear again from the slow reading
      const groups = level === 'passage' ? missedGroups(r) : [];
      const last = k + 1 >= items.length;
      view.querySelector('#dRes').innerHTML = `<div class="card stack-s dict-res">
          <div class="row between"><b>对一下</b><span class="dict-pct">${Math.round(r.score * 100)}%</span></div>
          <div class="tiny muted">写对 ${r.right} / ${r.of} 个词</div>
          <div class="dict-mine"><span class="tiny muted">你写的</span><p lang="en">${esc(typed)}</p></div>
          <div class="dict-key"><span class="tiny muted">原文</span><p lang="en">${marked}</p></div>
          ${why ? `<ul class="dict-why small">${why}</ul>` : '<p class="small">全对。</p>'}
          ${groups.length ? `<div class="stack-s"><span class="tiny muted">没听出来的地方，按意群慢读再听：</span>${groups.map(g => `<div class="row between dict-g"><span lang="en">${esc(g.text)}</span><button class="link small" type="button" data-g="${g.k}">再听这一句</button></div>`).join('')}</div>` : ''}
          <div class="row between"><button class="link small" type="button" id="dRedo">再听写一遍</button>
            <button class="btn primary" type="button" id="dNext">${level === 'passage' ? '下一段' : last ? '做完了' : '下一个'}</button></div></div>`;
      const box = view.querySelector('#dRes');
      box.querySelectorAll('[data-add]').forEach(b => b.onclick = async () => {
        b.disabled = true;
        try { const a = await api('/api/next/vocab/add', { items: [{ word: b.dataset.add, sentence: r.text }] }); b.textContent = a.added ? '已加进生词本' : '生词本里已经有了'; }
        catch (e) { toast(e.message); b.disabled = false; }
      });
      box.querySelectorAll('[data-g]').forEach(b => b.onclick = () => playGroup(it, Number(b.dataset.g)));
      box.querySelector('#dRedo').onclick = () => draw();
      box.querySelector('#dNext').onclick = () => {
        if (level === 'passage') { location.hash = it.next === it.id ? '#/dictation' : '#/dictation/passage/' + encodeURIComponent(it.next); return; }
        if (last) { location.hash = '#/dictation'; return; }
        k++; draw(); window.scrollTo(0, 0);
      };
      box.scrollIntoView({ block: 'start', behavior: REDUCED ? 'auto' : 'smooth' });
    }
    // which sense groups (chunks) hold a word not written right: the passage's words counted chunk by chunk
    function missedGroups(r) {
      const sizes = (r.chunks || []).map(t => (t.replace(/’/g, "'").match(/[A-Za-z]+(?:'[A-Za-z]+)?/g) || []).length), out = [];  // as the server counts (skills_service.DICT_TOKEN)
      const words = r.words.filter(x => !x.extra);
      let at = 0;
      sizes.forEach((n, k) => { if (words.slice(at, at + n).some(x => !x.ok)) out.push({ k, text: r.chunks[k] }); at += n; });
      return out;
    }
    let slowMeta = null;
    async function playGroup(it, k) {
      const voice = voiceOf(it.voices);
      try { if (!slowMeta || slowMeta.id !== it.id) slowMeta = { id: it.id, meta: await mediaJSON(`/audio/${voice}/${encodeURIComponent(it.id)}.json?v=${it.version}`) }; }
      catch (e) { toast('这一句的录音还没准备好'); return; }
      const t = (slowMeta.meta.slow_times || [])[k];
      if (t) CLIP.play(`/audio/${voice}/${encodeURIComponent(it.id)}-slow.mp4?v=${it.version}`, t[0], t[1] + 0.2, '', null, null, { rate: 1 });
      else toast('这一句的录音还没准备好');
    }
    draw();
  }
