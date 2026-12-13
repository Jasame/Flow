  /* ---------- 我的文章: paste any English text and study it with Flow's tools ---------- */
  function bindImportUsage(f, current) {
    const info = f.querySelector('#impBalance'), details = f.querySelector('#impUsage');
    function update(a) {
      const t = a && a.voice;
      if (!t || !Number.isFinite(t.import_remaining)) {
        info.textContent = zhEn('暂时查不到朗读余额。保存文章需要联网。', 'Voice balance unavailable. Saving an article requires a connection.');
        details.textContent = zhEn('重试查看用量', 'Retry usage details');
        return;
      }
      const left = t.import_remaining;
      const status = voiceUsageStatus(a);
      const balance = zhEn('导入朗读还剩 ' + left + ' 字符', 'AI voice for imports: ' + left + (left === 1 ? ' character left' : ' characters left'));
      const reset = zhEn('计入个人总量，每天北京时间 00:00 重置', 'Part of your daily total. Resets at 00:00 Beijing time.');
      info.innerHTML = `<b>${esc(balance)}</b><span class="tiny muted">${reset}</span>` +
        (status ? `<span>${esc(status)}${zhEn('。联网可保存文章。', '. You can save articles when online.')}</span>` : '');
      details.textContent = zhEn('查看用量', 'View usage');
    }
    // A newer details request takes precedence even if the initial lookup finishes last.
    let requested = false;
    request('/api/account/ai', undefined, true).then(r => r.j, () => null).then(a => {
      if (!requested && current()) update(a);
    });
    details.onclick = async () => {
      if (!current() || details.getAttribute('aria-disabled') === 'true') return;
      requested = true;
      details.setAttribute('aria-disabled', 'true');
      try { await aiUsageSheet({ current, update }); }
      finally { details.removeAttribute('aria-disabled'); }
    };
  }
  let importTurn = 0;
  async function importView() {
    if (!S.user) {
      // The sheet can be dismissed or declined by the app's privacy prompt.
      view.innerHTML = `<h1 class="h1">我的文章</h1>
        <div class="card flat section stack">
          <span class="muted">${zhEn('登录后可以导入英文文章，练习听读、查词和复习。', 'Sign in to add your own English texts, listen, look up words and review them.')}</span>
          <div class="row">
            <button class="btn primary" type="button" id="impLogin" aria-haspopup="dialog">登录</button>
            <a class="btn" href="#/library">全部材料</a>
          </div>
        </div>`;
      const login = () => needLogin('登录后可以导入自己想读的英文文章，用点词、AI 讲解、生词复习来学。');
      view.querySelector('#impLogin').onclick = login;
      return login();
    }
    const owner = snapOwner(), page = routeTurn, turn = ++importTurn;
    const onPage = () => owner === snapOwner() && page === routeTurn && parts()[0] === 'import';
    const active = () => onPage() && turn === importTurn;
    const d = await api('/api/next/import');
    if (!active()) return;
    if (!S.meta) S.meta = await api('/api/next/meta');
    if (!active()) return;
    view.innerHTML = `<h1 class="h1">我的文章</h1><span class="muted small">粘贴英文，练听读、查词和复习。文章仅自己可见。</span>
      <form class="card flat section stack" id="impF">
        <div class="imp-usage small">
          <div id="impBalance" role="status" aria-atomic="true">${zhEn('正在查询朗读余额…', 'Checking voice balance…')}</div>
          <button type="button" id="impUsage" class="link" aria-haspopup="dialog" aria-describedby="impBalance">${zhEn('查看用量', 'View usage')}</button>
        </div>
        <input name="title" type="text" maxlength="80" placeholder="标题（可不填）" aria-label="标题">
        <textarea name="text" data-draft="import" data-draft-above rows="8" lang="en" aria-label="英文正文" placeholder="粘贴英文正文（200–8000 个字符）"></textarea>
        <select name="theme" aria-label="话题"><option value="">话题：按内容自动判断</option>${S.meta.themes.map(t => `<option value="${t.id}">话题：${esc(t.label)}</option>`).join('')}</select>
        <div role="alert" class="small" hidden></div>
        <div class="row between"><span class="muted tiny" id="impN">0 字符</span><button type="submit" class="btn primary">保存并开始学</button></div></form>
      <div class="section stack-s"><div class="row between"><h2 class="h2">已保存</h2><span class="muted tiny">${d.items.length} / ${d.max}</span></div>
      ${d.items.length ? `<div class="grid-list">${d.items.map(a => `<div class="card flat stack-s imp"><div class="row between"><b translate="no">${esc(a.title)}</b><span class="pill">${esc(a.level)}</span></div>
        <div class="muted small" translate="no">${esc(a.preview)}…</div><div class="row"><a class="btn small primary" href="#/m/${encodeURIComponent(a.id)}/read">学这篇</a>
        ${a.enriched ? '<span class="pill green">已出题</span>' : `<button class="btn small" data-enrich="${esc(a.id)}">✦ AI 出题和挑表达</button>`}
        <button class="btn small ghost" data-del="${esc(a.id)}">删除</button></div></div>`).join('')}</div>` : '<div class="empty"><p>还没有导入的文章。</p></div>'}</div>`;
    const f = document.getElementById('impF');
    const current = () => f.isConnected && active();
    bindImportUsage(f, current);
    f.text.oninput = () => { document.getElementById('impN').textContent = f.text.value.length + ' 字符'; };
    f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector('button[type="submit"]');
      if (!current() || b.disabled) return;
      const body = { title: f.title.value, text: f.text.value, theme: f.theme.value };
      const clearSent = submittedDraft(f.text), note = f.querySelector('[role=alert]');
      b.disabled = true; note.hidden = true;
      try {
        const r = await api('/api/next/import', body);
        if (!current()) return;
        if (f.title.value !== body.title || f.text.value !== body.text || f.theme.value !== body.theme) {
          note.textContent = zhEn('已保存提交时的文章。后续修改尚未保存。', 'The submitted article was saved. Later edits are unsaved.');
          note.hidden = false; b.disabled = false; return;
        }
        clearSent();
        toast(r.existing ? '这篇已经导入过了' : `已保存，估计难度 ${r.level}`);
        location.hash = `#/m/${encodeURIComponent(r.id)}/read`;
      } catch (x) {
        if (!current()) return;
        note.textContent = x.network ? zhEn('未能确认文章已保存，请联网后重试。', 'Could not confirm the article was saved. Reconnect and retry.') : x.message;
        note.hidden = false; b.disabled = false;
      }
    };
    view.querySelectorAll('[data-enrich]').forEach(b => b.onclick = async () => {
      b.disabled = true; b.innerHTML = '<span class="spin"></span> 正在出题…';
      try { await api('/api/next/import/enrich', { id: b.dataset.enrich, request_id: rid('ie') }); if (!current()) return; delete MAT[b.dataset.enrich]; toast('已生成导读、理解题和表达'); importView(); }
      catch (x) { if (!current()) return; toast(x.message); b.disabled = false; b.textContent = '✦ AI 出题和挑表达'; }
    });
    view.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { if (!confirm(zhEn('删除这篇文章？'))) return; try { await api('/api/next/import/delete', { id: b.dataset.del }); if (current()) importView(); } catch (x) { if (current()) toast(x.message); } });
  }

