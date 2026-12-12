  /* ---------- 跟读 (练习 → 说和写, 正式版 too since 2026-12-09; a learner's ask, 2026-12-09: 「我想练口语…想跟读一下」) ----------
     #/follow: the text practised last (「接着上次」, kept on this phone: 21-study-listen.js followLast) and a few to pick
     from at the learner's level (全部材料's own list). Each opens 精听 with 跟读模式 on (#/m/<id>/listen/follow): every
     sentence, then a pause to say it back; how long, how many times, 录下来回放 in 播放设置. */
  async function followView() {
    const at = location.hash, last = S.user ? load('flow-next-follow-last') : null;
    const href = id => `#/m/${encodeURIComponent(id)}/listen/follow`;
    view.innerHTML = `<h1 class="h1">跟读</h1>
      <p class="small muted">原声一句一句放，每句放完停下来，你跟着读出来。停多久、每句读几遍、要不要录下来回放对比，在播放条的「1×」里调。</p>
      ${last && last.id ? `<section class="pc-card" aria-label="接着上次"><h2 class="pc-h">接着上次</h2><div class="mlist"><a class="mrow" href="${href(last.id)}" data-tap="follow-last"><span class="t"><b>${esc(last.title || '')}</b>
        <span class="tiny muted">${last.level ? esc(last.level) + ' · ' : ''}上次跟读的文章</span></span><span class="go" aria-hidden="true">›</span></a></div></section>` : ''}
      <section class="pc-card" aria-label="挑一篇"><h2 class="pc-h">挑一篇</h2><div class="mlist" id="flList"><p class="tiny muted">正在找适合你的文章…</p></div>
        <a class="link small fl-more" href="#/library" data-tap="follow-library">去全部材料挑 ›</a><p class="tiny muted">在全部材料里打开任意一篇，在「听」下面点「跟读模式」也一样。</p></section>`;
    let d = null;
    try { d = await api(libraryPath(libDefault())); } catch (e) { /* said below */ }
    if (location.hash !== at) return;
    const list = view.querySelector('#flList'); if (!list) return;
    const items = d ? d.items.filter(x => !last || x.id !== last.id).slice(0, 6) : [];
    list.innerHTML = items.length ? items.map(x => mrow(x, false, href(x.id), 'follow-pick')).join('')
      : `<p class="tiny muted">${d ? '这个级别还没有合适的文章，' : '没取到文章列表，'}去全部材料挑一篇吧。</p>`;
  }
