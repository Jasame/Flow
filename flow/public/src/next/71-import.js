  /* ---------- 我的文章: paste any English text and study it with Flow's tools ---------- */
  /* 导入文件 (内测版, importFilesOn): a subtitle file (.srt / .vtt) is read here, in the browser, into plain text for the
     paste box; the file itself is never sent. Cue numbers, timings, styling tags, sound notes like [MUSIC] and lines a
     rolling caption repeats are dropped, and so are sung lines marked with a note sign (lyrics are not study text). subtitleParts cuts a long text at sentence ends into parts of at most 8000
     characters, the most one article takes. Written for old Safari (no optional chaining, no lookbehind). */
  function subtitleText(raw) {
    const lines = String(raw || '').replace(/^﻿/, '').replace(/\r\n?/g, '\n').split('\n');
    const out = [];
    let skipBlock = false, last = '';
    for (let i = 0; i < lines.length; i++) {
      let t = lines[i].trim();
      if (!t) { skipBlock = false; continue; }
      if (i === 0 && /^WEBVTT/.test(t)) { skipBlock = true; continue; }
      if (/^(NOTE|STYLE|REGION)\b/.test(t)) { skipBlock = true; continue; }
      if (skipBlock) continue;
      if (/-->/.test(t) || /^\d+$/.test(t) || /^[♪♫]/.test(t)) continue;
      t = t.replace(/<[^>]*>/g, '').replace(/\{\\[^}]*\}/g, '').replace(/\[[^\]]*\]|\([A-Z][A-Z ]+\)/g, '')
        .replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
        .replace(/^[-–]\s*/, '').replace(/[♪♫]/g, '').replace(/\s+/g, ' ').trim();
      if (!t || t === last) continue;
      out.push(t); last = t;
    }
    return out.join(' ').replace(/\s+([,.!?;:])/g, '$1').trim();
  }
  function subtitleParts(text, max) {
    const most = max || 8000, parts = [];
    const sentences = String(text || '').match(/[^.!?]+[.!?]+["”’)]*\s*|[^.!?]+$/g) || [];
    let cur = '';
    sentences.forEach(x => {
      if (cur && (cur + x).length > most) { parts.push(cur.trim()); cur = ''; }
      cur += x.length > most ? x.slice(0, most) : x;
    });
    if (cur.trim()) parts.push(cur.trim());
    return parts;
  }
  function bindSubtitleFile(f) {
    const box = f.querySelector('#impFile');
    if (!box) return;
    const pick = box.querySelector('input[type=file]'), note = box.querySelector('[data-file-note]'), sel = box.querySelector('select');
    let parts = [], name = '';
    const fill = k => {
      f.text.value = parts[k] || '';
      f.title.value = name.replace(/\.(srt|vtt)$/i, '') + (parts.length > 1 ? ` (${k + 1}/${parts.length})` : '');
      f.dataset.origin = JSON.stringify({ kind: 'subtitle', name: name });
      f.text.dispatchEvent(new Event('input'));
    };
    box.querySelector('[data-file-pick]').onclick = () => pick.click();
    pick.onchange = () => {
      const file = pick.files && pick.files[0];
      pick.value = '';
      if (!file) return;
      if (!/\.(srt|vtt)$/i.test(file.name) || file.size > 2000000) {
        note.textContent = zhEn('只能选 .srt 或 .vtt 字幕文件，不超过 2 MB。', 'Choose an .srt or .vtt subtitle file of 2 MB or less.');
        note.hidden = false; return;
      }
      const r = new FileReader();
      r.onload = () => {
        parts = subtitleParts(subtitleText(r.result));
        name = file.name;
        if (!parts.length) {
          note.textContent = zhEn('这个文件里没有读到字幕文字。', 'No subtitle text was found in this file.');
          note.hidden = false; sel.hidden = true; return;
        }
        sel.innerHTML = parts.map((x, k) => `<option value="${k}">${zhEn('第 ' + (k + 1) + ' 段', 'Part ' + (k + 1))}（${x.length} ${zhEn('字符', 'characters')}）</option>`).join('');
        sel.hidden = parts.length < 2;
        note.textContent = parts.length > 1
          ? zhEn('字幕较长，分成了 ' + parts.length + ' 段，一次存一段。', 'This file is long, so it is split into ' + parts.length + ' parts. Save one at a time.')
          : zhEn('已读出字幕文字，检查一下再保存。', 'Subtitle text is in. Check it, then save.');
        note.hidden = false;
        fill(0);
      };
      r.onerror = () => { note.textContent = zhEn('读不了这个文件。', 'Could not read this file.'); note.hidden = false; };
      r.readAsText(file);
    };
    sel.onchange = () => fill(Number(sel.value) || 0);
  }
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
        ${importFilesOn() ? `<div class="stack-s" id="impFile"><div class="row"><button type="button" class="btn small" data-file-pick>${zhEn('从字幕文件导入（.srt / .vtt）', 'Import a subtitle file (.srt / .vtt)')}</button>
          <input type="file" accept=".srt,.vtt" hidden aria-hidden="true" tabindex="-1"><select aria-label="${zhEn('选择一段', 'Choose a part')}" hidden></select></div>
          <span class="muted tiny" data-file-note hidden></span><span class="muted tiny">${zhEn('字幕在你的设备上读成文字，文件本身不上传。影视字幕只供自己学习，不要分享。', 'The file is read on your device and is not uploaded. Film subtitles are for your own study only; do not share them.')}</span></div>` : ''}
        ${importFilesOn() ? `<div class="stack-s" id="impPdf"><div class="row"><button type="button" class="btn small" data-pdf-pick>${zhEn('从 PDF 导入', 'Import a PDF')}</button>
          <input type="file" accept="application/pdf,.pdf" hidden aria-hidden="true" tabindex="-1"></div>
          <span class="muted tiny" role="status" data-pdf-note hidden></span><span class="muted tiny">${zhEn('PDF 也在你的设备上读，原文件不上传，你选哪几段就存哪几段。扫描版读不出文字。', 'PDFs are read on your device too. The file is not uploaded; only the paragraphs you choose are saved. Scans have no text to read.')}</span></div>` : ''}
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
    bindSubtitleFile(f);
    bindPdfFile(f, current);
    f.text.oninput = () => { document.getElementById('impN').textContent = f.text.value.length + ' 字符'; if (!f.text.value.trim()) delete f.dataset.origin; };
    f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector('button[type="submit"]');
      if (!current() || b.disabled) return;
      const body = { title: f.title.value, text: f.text.value, theme: f.theme.value };
      if (f.dataset.origin && f.text.value.trim()) body.origin = JSON.parse(f.dataset.origin);  // where it came from, if a file filled it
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
      try { await api('/api/next/import/enrich', { id: b.dataset.enrich, request_id: sameRid('ie', b.dataset.enrich) }); if (!current()) return; delete MAT[b.dataset.enrich]; toast('已生成导读、理解题和表达'); importView(); }
      catch (x) { if (!current()) return; toast(x.message); b.disabled = false; b.textContent = '✦ AI 出题和挑表达'; }
    });
    view.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { if (!confirm(zhEn('删除这篇文章？'))) return; try { await api('/api/next/import/delete', { id: b.dataset.del }); if (current()) importView(); } catch (x) { if (current()) toast(x.message); } });
  }

