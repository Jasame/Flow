  /* ---------- 练习记录 (B9, 2026-11-27) ----------
     The user: 「现在看过这个记录就消失了，但是我想要的是能够把这个留存下来，下次复习的时候还能再看一看」.
     What AI said after a practice, as it was then: the server's own copy of each AI answer (/api/next/history; nothing
     new is stored for this). Three ways in: 「之前练过」 under a practice page's main button (historyFold), 我的 → 进步 →
     练习记录 (#/history), and a mistake card's 「来自 …」 (#/history/<id>, the card is B2's). A record is not reviewed
     on its own: what was corrected is in 错题本 already, a sentence worth keeping is saved into 单词 (收藏).
     D2's rules: only the learner sees it; every record and all of them can be deleted, and deleting asks whether the
     mistakes it left go too (two buttons alike, no default); no recording is kept, so none is played. */
  const HIST_TYPES = [['', '全部'], ['speaking', '口语'], ['writing', '写作'], ['translation', '翻译'], ['assess', '测评'], ['exam', '考试']];
  // D2's sentence. The 180 days are the server's: AI results older than that are cleared every day (ai_quota, #525).
  const HIST_KEEP = '练习记录保存 180 天；录音不保存。';
  const HIST_GO = '<svg class="hist-go" viewBox="0 0 12 12" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 2.5 8 6 4.5 9.5"/></svg>';
  const HIST_DOWN = '<svg class="hist-down" viewBox="0 0 12 12" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5"/></svg>';
  const HIST_MARK = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M7 4h10a1 1 0 0 1 1 1v15l-6-3.6L6 20V5a1 1 0 0 1 1-1z"/></svg>';
  // 「今天」, 「11月6日」, another year with its year; from the server's day (2026-11-06). The server's day is Beijing
  // time, so 「今天」 is Beijing's today too, whatever the phone's own time zone (a learner abroad, a test machine).
  function histDate(day) {
    const p = String(day || '').split('-').map(Number), n = new Date(Date.now() + 8 * 3600000);
    if (p.length !== 3 || !p[0]) return '';
    if (n.getUTCFullYear() === p[0] && n.getUTCMonth() + 1 === p[1] && n.getUTCDate() === p[2]) return '今天';
    return `${p[0] === n.getUTCFullYear() ? '' : p[0] + '年'}${p[1]}月${p[2]}日`;
  }
  // A row: in the whole list it says which practice (口语情景 · 在咖啡店点单); under one practice, which time (11月6日 · 第 1 次)
  function histRow(x, whole) {
    const name = whole ? x.label + (x.title ? ' · ' + x.title : '') : histDate(x.day) + (x.round ? ` · 第 ${x.round} 次` : '');
    return `<a class="hist-row" href="${esc(x.open || '#/history/' + encodeURIComponent(x.id))}" data-tap="history-row"><span class="t"><b>${esc(name)}</b>${x.note ? `<span>${esc(x.note)}</span>` : ''}</span>${x.score ? `<span class="v">${esc(x.score)}</span>` : ''}${HIST_GO}</a>`;
  }
  const histGroups = items => {
    const by = [];
    items.forEach(x => { const g = by[by.length - 1]; if (g && g.day === x.day) g.items.push(x); else by.push({ day: x.day, items: [x] }); });
    return by.map(g => `<p class="hist-day">${histDate(g.day)}</p><div class="hist-list">${g.items.map(x => histRow(x, true)).join('')}</div>`).join('');
  };
  // 「之前练过」 under a practice page's main button: nothing until the learner has practised this before (能点的才有内容)
  async function historyFold(host, kind, pack, version) {
    if (!S.user || !host) return;
    let r;
    try { r = await api(`/api/next/history?kind=${encodeURIComponent(kind)}&pack=${encodeURIComponent(pack)}&limit=3${version ? `&shadow_version=${encodeURIComponent(version)}` : ''}`); } catch (e) { return; }
    if (!r || !r.total || !r.items.length || !host.isConnected) return;
    host.innerHTML = `<details class="hist-fold"><summary data-tap="history-fold"><span>之前练过</span><span class="r">${r.total} 次 · 最近 ${histDate(r.items[0].day)}</span>${HIST_DOWN}</summary>
      <div class="hist-list">${r.items.map(x => histRow(x)).join('')}${r.total > r.items.length ? `<a class="hist-more" href="#/history">全部 ${r.total} 次 ${HIST_GO}</a>` : ''}</div></details>`;
  }
  // 删除: one record (id) or all of them. The question about the mistakes has no default (D2, the user 2026-11-27).
  // marks: 做题记录 (which questions were given and answered) go with 删除全部记录; only: there is nothing else to delete
  function historyDelete(rec, after, marks, only) {
    const one = !!rec, n = one && rec.fixes ? rec.fixes.kept : 0;
    openSheet(`<div class="stack hist-del"><h2 class="h2" id="sheetTitle">${one ? `删除${histDate(rec.day)}的这次记录？` : only ? '删除做题记录？' : '删除全部练习记录？'}</h2>
      <p>${one ? '删掉以后，这一次的反馈和你的回答就看不到了，不能恢复；分数会留着，用来算进步。' : only ? '出题、看提示和看答案的时间、每道题第一次的时间，还有听和说每次作答的记录，会删掉，不能恢复。单词、语法和阅读每道题的对错、用没用提示、是不是第一次答会留着，用来算进步。'
        : '删掉以后，以前每一次的反馈和你的回答就都看不到了，不能恢复；分数会留着，用来算进步。测评和考试的成绩不在这里面。'}</p>
      ${!one && marks && !only ? '<p>做题记录也会删掉：出题、看提示和看答案的时间、每道题第一次的时间，还有听和说每次作答的记录。单词、语法和阅读每道题的对错、用没用提示、是不是第一次答会留着，用来算进步。</p>' : ''}
      ${one ? '' : '<p>没说完就离开的对话、没看反馈就走开的回答也会一起删掉。</p>'}
      ${(!one && !only) || n ? `<p class="q">${one ? `这次练习留下的 ${n} 条错题也一起删掉吗？` : '这些练习留下的错题也一起删掉吗？'}</p>
        <div class="hist-two"><button class="btn" type="button" data-m="1">一起删</button><button class="btn" type="button" data-m="0">${one ? '只删这条记录' : '只删记录'}</button></div>`
        : '<button class="btn block" type="button" data-m="0">删除</button>'}
      <button class="btn ghost block" type="button" data-close>先不删</button><p class="tiny" id="histDelErr" role="alert"></p></div>`, card => {
      card.querySelectorAll('[data-m]').forEach(b => b.onclick = async () => {
        card.querySelectorAll('button').forEach(x => { x.disabled = true; });
        try {
          await api(one ? '/api/next/history/delete' : '/api/next/history/delete-all', one ? { id: rec.id, mistakes: b.dataset.m === '1' } : { mistakes: b.dataset.m === '1' });
          closeSheet(); toast(one ? '这次记录已删除' : only ? '做题记录已删除' : '练习记录已全部删除'); after();
        } catch (e) { card.querySelectorAll('button').forEach(x => { x.disabled = false; }); card.querySelector('#histDelErr').textContent = e.message; }
      });
    });
  }
  // 清空随身听记录 (内测版; B6 12-15): what 随身听 played, the recall answers and the scripts written for them, all at once
  function heardClear(after) {
    openSheet(`<div class="stack hist-del"><h2 class="h2" id="sheetTitle">清空随身听记录？</h2>
      <p>听过的记录、回想小测里每个词的对错和为你写的听力都会删掉，找不回来。只听了随身听的那些天不再算学过；过去已经达成的周不受影响。</p>
      <button class="btn block" type="button" id="heardClearGo">清空</button>
      <button class="btn ghost block" type="button" data-close>先不清空</button><p class="tiny" id="heardClearErr" role="alert"></p></div>`, card => {
      const go = card.querySelector('#heardClearGo');
      go.onclick = async () => {
        go.disabled = true;
        try { await api('/api/next/listen/heard/clear', {}); closeSheet(); toast('随身听记录已清空'); after(); } catch (e) { go.disabled = false; card.querySelector('#heardClearErr').textContent = e.message; }
      };
    });
  }
  // 改完马上再写一遍 (the user, 2026-12-01: 被改的地方挖空重写; the audit's 「改完错不再产出一次」). Under a marked piece of
  // writing (仿写, 写作, 翻译) and on its record: the corrected places, each as the learner's own sentence with a gap
  // where the correction goes, to write again from memory. It opens as a sheet, so the corrections listed on the page
  // are out of sight while writing. Compared on the device (no model, no AI count); each try is kept by the server
  // (history_service.redo) so 「被改 → 自己改对」 can be counted. A correction whose original is not found in what was
  // written (the model reworded around it) is left out.
  const redoNorm = t => String(t || '').toLowerCase().replace(/[\u2018\u2019]/g, "'").replace(/[.,!?;:"\u201c\u201d()\u3002\uff0c\uff01\uff1f\uff1b\uff1a]/g, ' ').replace(/\s+/g, ' ').trim();
  function redoGaps(items, answer) {
    const text = String(answer || ''), low = text.toLowerCase(), out = [];
    items.forEach(it => {
      const from = String(it.from || '').trim(); if (!from || !it.to || redoNorm(from) === redoNorm(it.to)) return;
      const k = low.indexOf(from.toLowerCase()); if (k < 0) return;
      // the sentence around it: back to the last sentence end or line break, forward to the next
      let a = k, b = k + from.length;
      while (a > 0 && !/[.!?\n\u3002\uff01\uff1f]/.test(text[a - 1])) a--;
      while (b < text.length && !/[.!?\n\u3002\uff01\uff1f]/.test(text[b])) b++;
      out.push({ i: it.i, to: it.to, before: text.slice(a, k).replace(/^\s+/, ''), after: text.slice(k + from.length, Math.min(text.length, b + 1)) });
    });
    return out.slice(0, 3);  // the heaviest three (the server lists them heaviest first)
  }
  const redoLine = done => { const n = done.filter(d => d.how === 'write' && d.ok === true).length; return n ? `自己改对了 ${n} 处` : ''; };
  // The offer, its sheet and late callbacks must stay with the account that requested it.
  function redoCurrent(owner) {
    if (owner === snapOwner()) return !OUTBOX.ownerChanged(owner);
    toast(zhEn('账号已切换，请切回原账号并刷新。', 'Account changed. Switch back and refresh.'));
    return false;
  }
  function redoPending(owner, id, how) {
    const pending = OUTBOX.list(owner).some(x => x && x.path === '/api/next/history/redo' &&
      x.body && x.body.id === id && x.body.how === how);
    return pending ? `<p class="tiny muted">${zhEn('本机有重练记录待同步。', 'Pending sync on this device.')}</p>` : '';
  }
  // The server keeps the last arrival for each correction. Never overtake an
  // older offline attempt or a request from a sheet that was closed mid-save.
  const redoJobs = new Map();
  function orderedRedo(owner, { id, i, how }, action) {
    const key = JSON.stringify([owner, id, i, how]);
    const pending = () => OUTBOX.list(owner).some(x => x && x.path === '/api/next/history/redo' && x.body &&
      x.body.id === id && x.body.i === i && x.body.how === how);
    const run = async () => {
      if (!redoCurrent(owner)) return null;
      if (pending()) await OUTBOX.flush();
      if (!redoCurrent(owner)) return null;
      return action(pending);
    };
    const locks = navigator.locks;
    const start = () => locks && locks.request ? locks.request('flow-redo:' + key, run) : run();
    const previous = redoJobs.get(key);
    const job = (previous ? previous.then(start, start) : start()).finally(() => {
      if (redoJobs.get(key) === job) redoJobs.delete(key);
    });
    redoJobs.set(key, job);
    return job;
  }
  function submitRedo(owner, body) {
    const path = '/api/next/history/redo';
    return orderedRedo(owner, body, async pending => {
      if (!pending()) {
        try { return { reply: await api(path, body) }; }
        catch (e) { if (!e.network || !redoCurrent(owner)) return null; }
      }
      return OUTBOX.push({ path, body }, owner) ? { local: true } : null;
    });
  }
  // The local correction or recording is immediate. Only a server receipt changes history.
  function saveRedo(owner, attempt, card, next, confirm) {
    // One identity per attempt, including retries, offline storage and duplicate tab replays.
    const body = { ...attempt, operation_id: rid('redo') };
    const status = card.querySelector('[data-redo-status]');
    status.hidden = false;
    const ai = card.querySelector('#rsAI');
    next.disabled = true;
    if (ai) ai.disabled = true;
    const switched = () => { status.textContent = zhEn('账号已切换，请切回原账号并刷新。', 'Account changed. Switch back and refresh.'); };
    const send = async () => {
      if (!status.isConnected) return;
      if (!redoCurrent(owner)) return switched();
      status.textContent = zhEn('等待保存确认。', 'Awaiting save confirmation.');
      let saved;
      try {
        saved = await submitRedo(owner, body);
      } catch (e) { /* A rejected POST also needs a visible retry. */ }
      if (!redoCurrent(owner)) return switched();
      if (saved && saved.local) {
        status.textContent = zhEn('已存到本机，待同步。', 'Pending sync. Saved on this device.');
      } else if (saved && saved.reply && saved.reply.ok === true) {
        confirm();
        status.textContent = zhEn('进度已保存。', 'Saved to your history.');
      } else {
        status.innerHTML = `<span role="alert">${zhEn('还无法确认进度是否保存。请留在本页重试。', 'Progress not confirmed. Stay on this page and retry.')}</span>
          <button type="button" class="btn block" data-save-retry>${zhEn('重试保存', 'Retry saving')}</button>`;
        status.querySelector('button').onclick = e => { e.currentTarget.disabled = true; send(); };
        return;
      }
      next.disabled = false;
      if (ai) ai.disabled = false;
    };
    send();
  }
  // ref: {rid: the practice's request id} right after it, or {id: the record's}
  async function redoOffer(host, ref, answer) {
    if (!host || !S.user || !answer) return;
    const owner = snapOwner();
    if (!redoCurrent(owner)) return;
    let r;
    try { r = await api('/api/next/history/redo?' + (ref.id ? 'id=' + encodeURIComponent(ref.id) : 'rid=' + encodeURIComponent(ref.rid))); } catch (e) { return; }
    if (!r || r.say || !host.isConnected || !redoCurrent(owner)) return;
    const gaps = redoGaps(r.items || [], answer); if (!gaps.length) return;
    const done = r.done || [];
    const draw = () => {
      host.innerHTML = `<div class="redo-offer"><button class="btn block" type="button" id="redoGo" data-tap="redo-write">把改过的 ${gaps.length} 处自己再写一遍</button>${redoLine(done) ? `<p class="tiny muted redo-done">${redoLine(done)}</p>` : ''}${redoPending(owner, r.id, 'write')}</div>`;
      host.querySelector('#redoGo').onclick = () => redoSheet(owner, r.id, gaps, done, draw);
    };
    draw();
  }
  function redoSheet(owner, id, gaps, done, after) {
    let k = 0, right = 0;
    const step = () => {
      if (!redoCurrent(owner)) return;
      const g = gaps[k];
      openSheet(`<div class="stack redo"><h2 class="h2" id="sheetTitle">再写一遍</h2><p class="tiny muted">第 ${k + 1} 处，共 ${gaps.length} 处 · 空着的地方当时被改过，现在自己写。</p>
        <p class="redo-s" lang="en">${esc(g.before)}<span class="gap" aria-label="空"></span>${esc(g.after)}</p>
        <label class="sr-only" for="redoIn">空里该写什么</label><input class="redo-in" id="redoIn" type="text" lang="en" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" enterkeyhint="done">
        <p class="redo-res" id="redoRes" role="status"></p>
        <div class="small" role="status" data-redo-status hidden></div>
        <button class="btn primary block" type="button" id="redoCheck">对一下</button><button class="btn ghost block" type="button" data-close>先不写了</button></div>`, card => {
        const inp = card.querySelector('#redoIn'), res = card.querySelector('#redoRes'), go = card.querySelector('#redoCheck');
        let checked = false;
        const check = () => {
          if (go.disabled || !redoCurrent(owner)) return;
          if (checked) { k++; if (k < gaps.length) step(); else finish(); return; }
          if (!inp.value.trim()) { inp.focus(); return; }
          const ok = redoNorm(inp.value) === redoNorm(g.to);
          checked = true; inp.readOnly = true; if (ok) right++;
          res.className = 'redo-res ' + (ok ? 'ok' : 'no');
          res.innerHTML = ok ? '对了' : `还差一点。这里是：<b lang="en">${esc(g.to)}</b>`;
          go.textContent = k + 1 < gaps.length ? '下一处' : '写完了';
          saveRedo(owner, { id, i: g.i, how: 'write', ok }, card, go, () => {
            const at = done.findIndex(d => d.i === g.i && d.how === 'write'), row = { i: g.i, how: 'write', ok };
            if (at < 0) done.push(row); else done[at] = row;
          });
        };
        go.onclick = check;
        inp.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); check(); } };
      });
    };
    const finish = () => { closeSheet(); toast(right === gaps.length ? `${gaps.length} 处都自己改对了` : `${gaps.length} 处里自己改对了 ${right} 处`); after(); };
    step();
  }
  // 改完再说一遍 (情景对话; the user, 2026-12-01: 被改的 2–3 句再说一遍). Under a talk's feedback and on its record: the
  // learner's own sentences as they are after the correction (the server gives them), one at a time in a sheet: hear
  // it, say it, hear yourself. No marking by default (the learner compares by ear; the try is kept as 重说了);
  // 「让 AI 听一下」 is a small link that costs one AI use (history_service.resay: written down and compared word by word).
  // The recorder is the shared one (MIC, 70-learner.js; B3): the first use of the microphone opens its own sheet, which
  // brings this one back; closing the sheet stops the microphone and any sound, which closeSheet does not.
  const resayLine = done => { const n = done.filter(d => d.how === 'say').length; return n ? `重说了 ${n} 句` : ''; };
  async function redoSayOffer(host, ref) {
    if (!host || !S.user) return;
    const owner = snapOwner();
    if (!redoCurrent(owner)) return;
    let r;
    try { r = await api('/api/next/history/redo?' + (ref.id ? 'id=' + encodeURIComponent(ref.id) : 'rid=' + encodeURIComponent(ref.rid))); } catch (e) { return; }
    if (!r || !r.say || !host.isConnected || !redoCurrent(owner)) return;
    const items = (r.items || []).filter(it => it && it.text).slice(0, 3); if (!items.length) return;
    const done = r.done || [];
    const draw = () => {
      host.innerHTML = `<div class="redo-offer"><button class="btn block" type="button" id="resayGo" data-tap="redo-say">把改过的 ${items.length} 句再说一遍</button>${resayLine(done) ? `<p class="tiny muted redo-done">${resayLine(done)}</p>` : ''}${redoPending(owner, r.id, 'say')}</div>`;
      host.querySelector('#resayGo').onclick = () => resaySheet(owner, r.id, items, done, draw);
    };
    draw();
  }
  function resaySheet(owner, id, items, done, after) {
    let k = 0, said = 0;
    const quiet = () => { MIC.stop(); TTS.stop(); CLIP.stop(); };
    const note = (i, ok) => { const at = done.findIndex(d => d.i === i && d.how === 'say'), row = { i, how: 'say', ok }; if (at < 0) done.push(row); else done[at] = row; };
    const step = () => {
      if (!redoCurrent(owner)) return;
      const it = items[k]; let url = '', heard = false;
      openSheet(`<div class="stack resay"><h2 class="h2" id="sheetTitle">再说一遍</h2><p class="tiny muted">第 ${k + 1} 句，共 ${items.length} 句 · 这是你那句话改好以后的样子，先听，再自己说。</p>
        <p class="redo-s" lang="en" translate="no">${esc(it.text)}</p>
        <div class="resay-keys"><button class="btn small" type="button" id="rsModel">听示范</button>${recBtn('rsRec', '录音', true)}<button class="btn small" type="button" id="rsMine" disabled>听我说的</button></div>
        <p class="redo-res" id="rsRes" role="status"></p>
        <div class="small" role="status" data-redo-status hidden></div>
        <button class="hist-link" type="button" id="rsAI" hidden data-tap="redo-say-ai">让 AI 听一下 · 算 1 次 AI 次数</button>
        ${aiVoiceNote('示范由 AI 合成')}
        <button class="btn primary block" type="button" id="rsNext">${k + 1 < items.length ? '下一句' : '说完了'}</button><button class="btn ghost block" type="button" data-close>先不说了</button></div>`, card => {
        const here = () => card.isConnected && rec.isConnected && !sheetEl.hidden;
        const res = card.querySelector('#rsRes'), rec = card.querySelector('#rsRec'), mine = card.querySelector('#rsMine'), ai = card.querySelector('#rsAI');
        const next = card.querySelector('#rsNext');
        let blob = null;
        // the sheet closed any way (a button, the backdrop, Escape, another sheet): the microphone and the sound stop
        const watch = new MutationObserver(() => { if (sheetEl.hidden || !here()) { quiet(); if (url) URL.revokeObjectURL(url); watch.disconnect(); } });
        watch.observe(sheetEl, { attributes: true, attributeFilter: ['hidden'] }); watch.observe(sheetCard, { childList: true });
        card.querySelector('#rsModel').onclick = () => { MIC.stop(); CLIP.stop(); TTS.say(it.text); };
        rec.onclick = () => {
          if (!redoCurrent(owner)) return;
          if (!MIC.busy() && !micReady(step)) return;  // the microphone's own sheet took this one's place: its button reopens this sentence
          MIC.toggle(rec, 30, b => {
            if (!here() || !redoCurrent(owner)) return;
            blob = b; if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(b);
            mine.disabled = false; ai.hidden = false; res.className = 'redo-res'; res.textContent = '录好了。听一下示范，再听自己说的，比一比。';
            if (!heard) {
              heard = true; said++;
              saveRedo(owner, { id, i: it.i, how: 'say', ok: null }, card, next, () => note(it.i, null));
            }
          });
        };
        mine.onclick = () => { if (url) { TTS.stop(); CLIP.mine(url); } };
        ai.onclick = async () => {
          if (next.disabled || !blob || !redoCurrent(owner)) return;
          ai.disabled = true; res.className = 'redo-res'; res.innerHTML = '<span class="spin"></span>';
          try {
            const recording = blob, audio = await MIC.payload(recording);
            if (!here() || !redoCurrent(owner)) return;
            // A queued ungraded attempt must arrive before a score for the same sentence.
            const reply = await orderedRedo(owner, { id, i: it.i, how: 'say' }, pending => {
              if (!here() || blob !== recording) return null;
              if (pending()) throw new Error(zhEn('这句的重练记录尚未同步。请联网后再试。', 'Your practice result needs to sync first. Reconnect and try again.'));
              return api('/api/next/history/resay', { id, i: it.i, audio, request_id: sameRid('rs', [id, it.i, audio]) });
            });
            if (!reply || !here() || blob !== recording || !redoCurrent(owner)) return;
            const x = reply.result;
            card.querySelector('[data-redo-status]').textContent = zhEn('进度已保存。', 'Saved to your history.');
            note(it.i, !!x.ok);
            res.className = 'redo-res ' + (x.ok ? 'ok' : 'no');
            res.innerHTML = x.ok ? '每个词都说到了' : `AI 听到的：<span lang="en" translate="no">${(x.words || []).map(w => w.ok ? esc(w.w) : `<span class="miss">${esc(w.w)}</span>`).join(' ')}</span><br><span class="tiny muted">灰色的词没听到，可以再说一遍。</span>`;
          } catch (e) { if (here()) { res.className = 'redo-res'; res.textContent = e.message; } }
          finally { if (here()) ai.disabled = false; }
        };
        next.onclick = () => { quiet(); if (!redoCurrent(owner)) return; k++; if (k < items.length) step(); else { closeSheet(); toast(said ? `重说了 ${said} 句` : '这次没有说'); after(); } };
      });
    };
    step();
  }
  // 周报's fourth row (73-report.js): the AI feedback of these 7 days, to read again. Only when there is some
  // (能点的才有内容); the count is of the records the list gives, 50 at most.
  async function historyWeekRow(host) {
    if (!S.user || !host) return;
    let r;
    try { r = await api('/api/next/history?limit=50'); } catch (e) { return; }
    const since = Date.now() / 1000 - 7 * 86400, n = (r.items || []).filter(x => x.at >= since && !x.open).length;
    if (!n || !host.isConnected) return;
    host.outerHTML = `<a class="rep-row" href="#/history" data-tap="report-history">${fiTile('clock')}<span class="t"><b>${zhEn('练习记录', 'Practice history')}</b><span class="small muted">${zhEn(`这 7 天有 ${n} 次 AI 反馈，可以再看。`, `${n} AI feedback${n === 1 ? '' : 's'} in these 7 days, to read again.`)}</span></span><span class="go" aria-hidden="true">›</span></a>`;
  }
  // #/history: every record, newest first, a day a block; the kinds across the top
  async function historyView() {
    let type = historyView.type || '', items = [], more = false, total = 0, marks = false, heard = false;
    const load = async before => {
      const r = await api('/api/next/history?limit=20' + (type ? '&type=' + type : '') + (before ? '&before=' + before : ''));
      items = before ? items.concat(r.items) : r.items; more = !!r.more; total = r.total || 0; marks = !!r.marks; heard = !!r.heard;
    };
    const list = () => items.length ? histGroups(items)
      : `<div class="empty"><p>${type ? '这一类还没有记录。' : '还没有记录。口语情景、复述、作文、翻译这些练完以后，AI 的反馈会留在这里，以后还能再看。'}</p></div>`;
    const draw = () => {
      view.innerHTML = `<div><a class="link small hit44" href="#/me">← 我的</a></div>
        <div class="hist-head"><h1 class="h1">练习记录</h1><p>AI 给过反馈的练习都在这里</p></div>
        <div class="hist-chips" role="radiogroup" aria-label="按类型看">${HIST_TYPES.map(([id, l]) => `<button class="hist-chip" type="button" role="radio" aria-checked="${id === type}" data-type="${id}">${l}</button>`).join('')}</div>
        <div id="histList">${list()}</div>
        ${more ? `<button class="hist-more" id="histMore" type="button">更早的 ${HIST_DOWN}</button>` : ''}
        ${total ? `<p class="hist-foot">${HIST_KEEP}只有你自己看得到。<br><button class="hist-link" id="histAll" type="button" data-tap="history-delete-all">删除全部记录</button></p>`
          : marks && !type ? '<p class="hist-foot">做题记录记的是哪道题或哪个词、时间、看没看提示和答案，只有你自己看得到。<br><button class="hist-link" id="histAll" type="button" data-tap="history-delete-all">删除全部记录</button></p>' : ''}
        ${heard ? '<p class="hist-foot"><button class="hist-link" id="histHeard" type="button" data-tap="history-clear-heard">清空随身听记录</button></p>' : ''}`;
      view.querySelectorAll('.hist-chip').forEach(b => b.onclick = async () => { type = historyView.type = b.dataset.type; try { await load(); } catch (e) { toast(e.message); return; } draw(); });
      const m = document.getElementById('histMore');
      if (m) m.onclick = async () => { m.disabled = true; try { await load(items[items.length - 1].at); } catch (e) { m.disabled = false; toast(e.message); return; } draw(); };
      const clear = document.getElementById('histHeard');
      if (clear) clear.onclick = () => heardClear(async () => { try { await load(); } catch (e) { /* the page as it is */ } draw(); });
      const all = document.getElementById('histAll');
      if (all) all.onclick = () => historyDelete(null, async () => { try { await load(); } catch (e) { /* the page as it is */ } draw(); }, marks, !total);
    };
    await load(); draw();
  }
  // #/history/<id>: that time's feedback as it was. The blocks follow the practice page's own names (说得好的句子,
  // 可以写得更好, 原文要点, 示范); 改过的地方 says how many are in 错题本 now (D2: by the real count, they may be fewer).
  async function historyRecord(id) {
    const r = await api('/api/next/history/' + encodeURIComponent(id));
    const x = r.result || {};
    // the corrections in the server's own order (every object of the list), so 「加进错题本」 can name one by its place
    const each = r.fixes && r.fixes.each ? r.fixes.each : [];
    const fixes = (x.fixes || x.changes || []).filter(f => f && typeof f === 'object').map((f, i) => ({ f, i, state: each[i] || '' })).filter(o => o.f.to);
    const kept = r.fixes ? r.fixes.kept : 0;
    const fixHead = k => `${fixes.length} 处${k ? (k >= fixes.length ? ' · 都在错题本里' : ` · 其中 ${k} 处在错题本里`) : ''}`;
    const fixGo = k => k ? `<a class="hist-more" href="#/cards/mistake" data-tap="history-mistakes" id="histFixGo">去错题本复习这 ${k} 处 ${HIST_GO}</a>` : '<span id="histFixGo"></span>';
    const saved = new Set((r.saved || []).map(s => String(s).toLowerCase()));
    const keep = t => `<button class="hist-keep${saved.has(t.toLowerCase()) ? ' on' : ''}" type="button" data-keep="${esc(t)}"${saved.has(t.toLowerCase()) ? ' disabled' : ''}>${HIST_MARK}<span>${saved.has(t.toLowerCase()) ? '已收藏' : '收藏'}</span></button>`;
    const blk = (h, right, body) => `<section class="hist-blk"><div class="hist-blk-h"><h2>${h}</h2>${right ? `<span>${right}</span>` : ''}</div>${body}</section>`;
    const pair = f => `<div class="hist-fix">${f.from && f.from !== '—' ? `<div class="a" lang="en">${esc(f.from)}</div>` : ''}<div class="b" lang="en">${esc(f.to)}</div>${f.why ? `<div class="w">${exSpan(f.why)}</div>` : ''}</div>`;
    // one that did not become a card (AI made more corrections than the first few, or its card was deleted) can be added
    const fixRow = o => o.state === 'add' ? pair(o.f).replace(/<\/div>$/, `<button class="hist-add" type="button" data-add="${o.i}" data-tap="history-add-mistake">加进错题本</button></div>`) : pair(o.f);
    const summary = x.summary || x.comment || [x.accuracy, x.fluency].filter(Boolean).join(' ');
    const said = r.said && r.said.length ? r.said : x.transcript ? [x.transcript] : [];
    const points = x.points || [], good = x.good || [], better = (x.better || []).filter(b => b && b.to);
    const versions = (x.versions || []).filter(v => v && v.text);  // 仿写: other ways to write it
    // 跟读 (phase 2 step 4): one record is a day's reading of one text; each sentence as it was last read. Words not read
    // right are grey in the sentence (错的用灰，不用红), then what to work on. What was heard is folded below, as text.
    const read = r.kind === 'shadow' ? (r.items || []).filter(it => it && it.sentence) : [];
    const readLine = it => {
      // the words in the sentence's order, each read right or not (compare_words): every missed one is grey where it stands
      let words = '', at = 0; const low = it.sentence.toLowerCase();
      (it.words || []).forEach(w => {
        const k = low.indexOf(String(w.w).toLowerCase(), at);
        if (k < 0) return;
        const t = it.sentence.slice(k, k + String(w.w).length);
        words += esc(it.sentence.slice(at, k)) + (w.ok ? esc(t) : `<span class="miss">${esc(t)}</span>`); at = k + t.length;
      });
      words += esc(it.sentence.slice(at));
      const notes = (it.sounds || []).map(n => ({ w: n.word, pre: n.sound ? n.sound + '：' : '', t: n.note || '' })).concat((it.issues || []).map(n => ({ w: n.word, pre: '', t: n.note || '' }))).filter(n => n.w && (n.pre || n.t));
      return `<div class="hist-read"><p class="s" lang="en">${words}</p>
        <p class="m">${it.score != null ? `<b>${it.score} 分</b>` : ''}<span>读对 ${it.matched} / ${it.total} 个词</span>${it.tries > 1 ? `<span>读了 ${it.tries} 遍，这是最后一遍</span>` : ''}</p>
        ${notes.map(n => `<p class="n"><b lang="en">${esc(n.w)}</b>：${esc(n.pre)}${exSpan(n.t)}</p>`).join('')}${it.tip ? `<p class="n">${exSpan(it.tip)}</p>` : ''}</div>`;
    };
    // 单词读音 (phase 2 step 4): one record is a day's words read aloud, each as it was last read. 拿不准 (a reference
    // verdict only) is never drawn as wrong; a miss is grey, not red.
    const said1 = r.kind === 'say' ? (r.items || []).filter(it => it && it.text) : [];
    const sayRow = it => {
      const state = it.tentative ? ['', '拿不准'] : it.ok ? [' ok', '读准了'] : [' miss', '没读准'];
      const like = it.heard && String(it.heard).toLowerCase() !== String(it.text).toLowerCase();
      return `<div class="hist-word"><p class="w"><b lang="en">${esc(it.text)}</b><span class="st${state[0]}">${state[1]}</span></p>
        ${like ? `<p class="n">听起来像 <b lang="en">${esc(it.heard)}</b></p>` : ''}${it.note ? `<p class="n">${esc(it.note)}</p>` : ''}${it.tip ? `<p class="n">${esc(it.tip)}</p>` : ''}
        ${it.tries > 1 ? `<p class="m"><span>读了 ${it.tries} 遍，这是最后一遍</span></p>` : ''}</div>`;
    };
    // 听两句、答一句 (phase 2 step 4): one record is a day's answers on one text, each question as it was last answered.
    // The learner's own answer is not kept (B1's rule), so a question shows what AI said about it and a better way.
    const asked = r.kind === 'two' ? (r.items || []).filter(it => it && (it.note || it.better || it.question)) : [];
    const twoRow = it => {
      const met = it.met === 'met', better = esc(it.better || '').replace(/\[\[(.+?)\]\]/g, '<b>$1</b>');
      return `<div class="hist-q">${it.question ? `<p class="q" lang="en">${esc(it.question)}</p>${it.question_zh ? `<p class="z">${esc(it.question_zh)}</p>` : ''}` : ''}
        <p class="m"><span class="st${met ? ' ok' : ''}">${met ? '说到了' : '意思还没到'}</span>${it.assisted ? '<span>看了提示</span>' : ''}${it.tries > 1 ? `<span>答了 ${it.tries} 次，这是最后一次</span>` : ''}</p>
        ${it.note ? `<p class="n">${exSpan(it.note)}</p>` : ''}
        ${better ? `<p class="l">${met ? '还可以这样说' : '可以这样开头'}</p><p class="b" lang="en">${better}</p>` : ''}
        ${it.save ? `<div class="hist-say"><span class="t"><b lang="en">${esc(it.save)}</b></span>${keep(it.save)}</div>` : ''}</div>`;
    };
    const missed = r.fixes ? r.fixes.total : 0;
    if (read.length) said.splice(0, said.length, ...read.map(it => it.heard).filter(Boolean));
    const iw = r.kind === 'write' && /^ielts[12]$/.test(x.type || '');  // 雅思写作练习 (49-write-ielts.js): its own result, and back to its own question
    const again = r.kind === 'shadow' && /\/listen$/.test(r.again || '') ? r.again + '/shadow/' + encodeURIComponent(x.shadow_version || 'original')  // straight to the 跟读 tab (21-study-listen.js)
      : iw && x.prompt && r.again ? '#/write/ielts/' + encodeURIComponent(x.prompt) : r.again;
    const head = `<div><a class="link small hit44" href="#/history">← 练习记录</a></div>
      <div class="hist-head"><span class="kicker"><span>${esc(r.label)}${r.title ? ' · ' + esc(r.title) : ''}</span>${r.round ? ` <span>· 第 ${r.round} 次</span>` : ''}</span><h1 class="h1">${histDate(r.day)}的练习</h1>${aiMark('这是当时的反馈，仅供参考')}</div>`;
    const foot = `${again ? `<a class="btn primary block hist-main" href="${esc(again)}" data-tap="history-again">再练一次</a>` : ''}
      <p class="hist-foot">${HIST_KEEP}${/^x/.test(r.id) || (/^a/.test(r.id) && !r.result) ? '' : '<br><button class="hist-link" id="histDel" type="button" data-tap="history-delete">删除这一次</button>'}</p>`;
    if (r.kind === 'write') {
      // 写作批改: the marking as its page showed it (49-write.js writeResult; 雅思写作练习's: iwResult), with what was written under it
      view.innerHTML = `${head}${iw ? iwResult(x) : writeResult(x)}<div class="redo-host" id="histRedo"></div>
        ${x.task ? blk(x.type === 'zh2en' ? '中文原句' : iw ? '题目' : '题目或要求', '', `<p class="hist-p wr-text"${iw ? ' lang="en"' : ' data-zh'}>${esc(x.task)}</p>`) : ''}
        ${x.text ? `<details class="hist-fold"><summary><span>你写的</span><span class="r">原文</span>${HIST_DOWN}</summary><div class="hist-list"><p class="hist-p wr-text" lang="en">${esc(x.text)}</p></div></details>` : ''}${foot}${iw ? IELTS_TM : ''}`;
      view.querySelectorAll('[data-ex-block]').forEach(b => { b.dataset.exTop = '1'; });  // 「看中文」 above the marking (31-ex-zh.js)
      view.querySelectorAll('.wr-bars i').forEach(i => { i.style.width = i.dataset.w + '%'; });
      writeTap(view);
      if (x.text && /^j/.test(r.id)) redoOffer(document.getElementById('histRedo'), { id: r.id }, x.text);  // 改完再写一遍
      const cp = document.getElementById('wrCopy');
      if (cp) cp.onclick = () => copyOut(x.corrected, true, '已复制改好的全文');  // AI's correction: with its mark
      const del = document.getElementById('histDel');
      if (del) del.onclick = () => historyDelete(r, () => { location.hash = '#/history'; });
      return;
    }
    const body = `
      ${blk('这次的结果', r.minutes ? `约 ${r.minutes} 分钟` : '', `${r.score ? `<p class="hist-big">${esc(r.score)}</p>` : ''}${r.kind === 'ielts' && r.score && !x.thin ? '<p class="hist-note">语流估算，不是官方成绩</p>' : ''}${r.note ? `<p class="hist-note">${esc(r.note)}</p>` : ''}`)}
      ${r.kind === 'assess' && !r.result && /^a/.test(r.id) && r.open !== '#/radar' ? '<p class="small muted">当时的反馈已删除或已过期。</p>' : ''}
      ${r.answer ? `<section class="hist-blk"><div class="hist-blk-h"><h2>你写的</h2></div><p class="hist-p hist-own${String(r.answer).length > 280 ? ' clip' : ''}" lang="en">${esc(r.answer)}</p>${String(r.answer).length > 280 ? '<button class="hist-more" id="histOwnAll" type="button">展开全文</button>' : ''}</section>` : ''}
      ${read.length ? blk('读过的句子', !missed ? `${read.length} 句` : !kept ? `${missed} 个词没读准` : kept >= missed ? `${missed} 个词没读准 · 都在错题本里` : `${missed} 个词没读准 · 其中 ${kept} 个在错题本里`,
        read.map(readLine).join('') + (kept ? `<a class="hist-more" href="#/cards/mistake" data-tap="history-mistakes">去错题本复习这 ${kept} 个词 ${HIST_GO}</a>` : '')) : ''}
      ${said1.length ? blk('读过的词', !missed ? `${said1.length} 个词` : !kept ? `${missed} 个没读准` : kept >= missed ? `${missed} 个没读准 · 都在错题本里` : `${missed} 个没读准 · 其中 ${kept} 个在错题本里`,
        said1.map(sayRow).join('') + (kept ? `<a class="hist-more" href="#/cards/mistake" data-tap="history-mistakes">去错题本复习这 ${kept} 个词 ${HIST_GO}</a>` : '')) : ''}
      ${asked.length ? blk('答过的题', asked.some(it => it.save) ? '收藏后会在单词里复习' : `${asked.length} 道`, asked.map(twoRow).join('')) : ''}
      ${summary && !read.length && !said1.length && !asked.length ? blk('AI 的总结', '', `<p class="hist-p">${exSpan(summary)}</p>`) : ''}
      ${x.strength ? blk('做得好的地方', '', `<p class="hist-p">${exSpan(x.strength)}</p>`) : ''}
      ${(x.next || []).length ? blk('改进建议', '', x.next.map(t => `<p class="hist-p">${exSpan(t)}</p>`).join('')) : ''}
      ${points.length ? blk('原文要点', `讲到 ${points.filter(p => p.covered).length} / ${points.length} 个`, points.map(p => `<p class="hist-pt${p.covered ? ' ok' : ''}"><i aria-hidden="true">${p.covered ? '✓' : '·'}</i><span>${exSpan(p.point)}</span><span class="sr-only">${p.covered ? '讲到了' : '没讲到'}</span></p>`).join('')) : ''}
      ${good.length ? blk('说得好的句子', '收藏后会在单词里复习', good.map(g => `<div class="hist-say"><span class="t"><b lang="en">${esc(g)}</b></span>${keep(g)}</div>`).join('')) : ''}
      ${fixes.length ? blk('改过的地方', `<span id="histFixN">${fixHead(kept)}</span>`, fixes.map(fixRow).join('') + fixGo(kept)) : ''}
      <div class="redo-host" id="histRedo"></div>
      ${better.length ? blk('可以写得更好', '收藏后会在单词里复习', better.map(b => `<div class="hist-say"><span class="t"><b lang="en">${esc(b.to)}</b>${b.why ? `<span>${exSpan(b.why)}</span>` : ''}</span>${keep(b.to)}</div>`).join('')) : ''}
      ${versions.length ? blk('可以这样写', '收藏后会在单词里复习', versions.map(v => `<div class="hist-say"><span class="t"><b lang="en">${esc(v.text)}</b>${v.why && v.why !== '—' ? `<span>${exSpan(v.why)}</span>` : ''}</span>${keep(v.text)}</div>`).join('')) : ''}
      ${x.reference ? blk('参考译文', '', `<p class="hist-p" lang="en">${esc(x.reference)}</p>`) : ''}
      ${x.model ? `<details class="hist-fold"><summary><span>示范</span><span class="r">AI 写的一版</span>${HIST_DOWN}</summary><div class="hist-list"><p class="hist-p" lang="en">${esc(x.model)}</p></div></details>` : ''}
      ${said.length ? `<details class="hist-fold"><summary><span>${read.length ? 'AI 听到的' : '你说的话'}</span><span class="r">${(r.said && r.said.length) || read.length ? said.length + ' 句 · ' : ''}文字</span>${HIST_DOWN}</summary><div class="hist-list">${said.map(s => `<p class="hist-p" lang="en">${esc(s)}</p>`).join('')}</div></details>` : ''}`;
    // English explanations get 「看中文」 (31-ex-zh.js): the feedback is one block, its button above it
    view.innerHTML = `${head}${body.includes('<span data-ex>') ? `<div data-ex-block>${body}</div>` : body}
      ${foot}`;
    view.querySelectorAll('[data-ex-block]').forEach(b => { b.dataset.exTop = '1'; });
    view.querySelectorAll('[data-keep]').forEach(b => b.onclick = async () => {
      b.disabled = true;
      try { await api('/api/next/cards', { text: b.dataset.keep, meaning: '', context: r.title || '', pack: r.pack || null }); b.classList.add('on'); b.querySelector('span').textContent = '已收藏'; toast('已收藏，会在单词里复习'); }
      catch (e) { b.disabled = false; toast(e.message); }
    });
    view.querySelectorAll('[data-add]').forEach(b => b.onclick = async () => {
      b.disabled = true;
      try {
        const a = await api('/api/next/history/keep', { id: r.id, i: Number(b.dataset.add) });
        r.fixes = a.fixes; b.outerHTML = '<span class="hist-added">已加进错题本</span>';
        document.getElementById('histFixN').textContent = fixHead(a.fixes.kept); document.getElementById('histFixGo').outerHTML = fixGo(a.fixes.kept);
        toast('已加进错题本，到期会在「错题和句型复习」里考你');
      } catch (e) { b.disabled = false; toast(e.message); }
    });
    if (r.answer && fixes.length && /^j/.test(r.id)) redoOffer(document.getElementById('histRedo'), { id: r.id }, r.answer);  // 改完再写一遍
    else if (r.kind === 'dialog' && fixes.length && /^j/.test(r.id)) redoSayOffer(document.getElementById('histRedo'), { id: r.id });  // 改完再说一遍
    // 你写的 (phase 2, the user 2026-12-01: what was typed is kept 180 days with its feedback): long ones open in place
    const ownAll = document.getElementById('histOwnAll');
    if (ownAll) ownAll.onclick = () => { view.querySelector('.hist-own').classList.remove('clip'); ownAll.remove(); };
    const del = document.getElementById('histDel');  // 考试 has no feedback to delete; a 测评's feedback goes, its level stays
    if (del) del.onclick = () => historyDelete(r, () => { location.hash = '#/history'; });
  }
