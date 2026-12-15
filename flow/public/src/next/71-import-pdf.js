  /* ---------- 我的文章 · 从 PDF 导入 (内测版, importFilesOn; B4, 2026-12-15) ----------
     The PDF is read here, in the browser, by pdf.js (public/pdfjs-<version>, fetched only when a PDF is chosen;
     its version is in its path, so the library and its worker always match). The learner ticks
     paragraphs page by page and only those go into the paste box; the file itself is never sent. A scanned PDF has no
     text: the page says so, there is no OCR. Written for old Safari (no optional chaining, no lookbehind).
     pdf.js 3.11.174 has CVE-2024-4367 (a font in a PDF can run script): isEvalSupported must stay false in every
     getDocument call. Pages are never drawn, only their text is read. */
  const PDFJS = '3.11.174', PDF_MOST = 20000000, PDF_TEXT_MOST = 8000;
  let pdfLibAsked = null;
  function pdfLib() {
    if (pdfLibAsked) return pdfLibAsked;
    const old = !Array.prototype.at;  // Safari 15.0–15.3: pdf.js needs .at(), here and in its worker (worker.js there)
    if (old) [Array, String, Object.getPrototypeOf(Int8Array)].forEach(T => {
      if (!T.prototype.at) Object.defineProperty(T.prototype, 'at', { configurable: true, writable: true, value: function (n) {
        n = Math.trunc(n) || 0;
        return this[n < 0 ? this.length + n : n];
      } });
    });
    pdfLibAsked = new Promise((ok, no) => {
      const s = document.createElement('script'), dir = '/pdfjs-' + PDFJS + '/';
      const late = setTimeout(() => { s.remove(); no(new Error('net')); }, 30000);
      s.src = dir + 'pdf.min.js';
      s.onload = () => {
        clearTimeout(late);
        if (!window.pdfjsLib) { no(new Error('old')); return; }  // a browser too old to parse it
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = dir + (old ? 'worker.js' : 'pdf.worker.min.js');
        ok(window.pdfjsLib);
      };
      s.onerror = () => { clearTimeout(late); s.remove(); no(new Error('net')); };
      document.head.appendChild(s);
    });
    pdfLibAsked.catch(() => { pdfLibAsked = null; });
    return pdfLibAsked;
  }
  /* A page's text items as lines, in the order of the file: {t, x (left), r (right), y (from the page's bottom), h}.
     Sideways text (a watermark, a note in the margin) is left out. */
  function pdfLines(items) {
    const out = [];
    let cur = null;
    const push = () => {
      if (cur) { cur.t = cur.t.replace(/\s+/g, ' ').trim(); if (cur.t) out.push(cur); }
      cur = null;
    };
    items.forEach(it => {
      const m = it.transform;
      if (typeof it.str !== 'string' || !m) return;
      if (it.str && !(Math.abs(m[1]) > 0.01 * Math.abs(m[0]) || m[0] < 0)) {
        const h = Math.abs(m[3]) || it.height || 10, x = m[4], y = m[5];
        if (cur && (Math.abs(y - cur.y) > 0.5 * Math.max(h, cur.h) || x < cur.x - h)) push();
        if (!cur) { if (it.str.trim()) cur = { t: it.str, x: x, r: x + it.width, y: y, h: h }; }
        else {
          if (x - cur.r > 0.2 * h && !/\s$/.test(cur.t) && !/^\s/.test(it.str)) cur.t += ' ';
          cur.t += it.str; cur.r = Math.max(cur.r, x + it.width);
          if (it.str.trim()) cur.h = Math.max(cur.h, h);
        }
      }
      if (it.hasEOL) push();
    });
    push();
    return out;
  }
  /* Page numbers, and a header or footer that a page next to this one has in the same place, are not study text: at most
     two lines from the top and two from the bottom, stopping at the first that is neither. near: those pages' lines. */
  function pdfBody(lines, near) {
    const same = l => l.t.replace(/\d+/g, '#').toLowerCase();
    const byTop = ls => ls.slice().sort((a, b) => b.y - a.y);
    const extra = l => /^[-–—\s]*\d{1,4}[-–—\s]*$/.test(l.t) || /^page \d+( of \d+)?$/i.test(l.t) ||
      near.some(ls => ls.some(o => Math.abs(o.y - l.y) < 3 && same(o) === same(l)));
    const mine = byTop(lines), drop = [];
    [mine, mine.slice().reverse()].forEach(ls => { for (let i = 0; i < 2 && i < ls.length && extra(ls[i]); i++) drop.push(ls[i]); });
    return lines.filter(l => drop.indexOf(l) < 0);
  }
  /* Lines as paragraphs. A word cut at a line's end keeps its hyphen and the line break (infor-\nmation): the server
     knows which words are one (import_service._block). */
  function pdfParas(lines) {
    const ended = t => /[.!?…:]["”’)\]]*$/.test(t);
    const gaps = [];
    for (let i = 1; i < lines.length; i++) {
      const d = lines[i - 1].y - lines[i].y;
      if (d > 0 && d < 3 * lines[i].h) gaps.push(d);
    }
    gaps.sort((a, b) => a - b);
    const gap = gaps.length ? gaps[Math.floor((gaps.length - 1) / 2)] : 0, out = [];
    let left = 0, right = 0;
    lines.forEach((l, i) => {
      const p = lines[i - 1];
      let fresh = !p;
      if (p) {
        const d = p.y - l.y, goesOn = !ended(p.t) && /^[a-z,;)]/.test(l.t);
        if (d <= 0) fresh = !goesOn;  // the next column
        else fresh = (d > 1.35 * gap && !goesOn) || l.h > 1.15 * p.h || l.h < 0.87 * p.h ||
          /^([-•*·–]|\d{1,2}[.)])\s/.test(l.t) ||
          (ended(p.t) && (l.x > left + 0.8 * l.h || p.r < right - 6 * p.h));
      }
      if (fresh) { out.push(l.t); left = l.x; right = l.r; return; }
      const last = out[out.length - 1];
      out[out.length - 1] = last + (/[A-Za-z]-$/.test(last) && /^[a-z]/.test(l.t) ? '\n' : /­$/.test(last) ? '' : ' ') + l.t;
      left = Math.min(left, l.x); right = Math.max(right, l.r);
    });
    return out.map(t => t.trim()).filter(t => /[A-Za-z]/.test(t));
  }
  /* The ticked paragraphs, in the order of the pages: a blank line between them, and one a page break cut is one again. */
  function pdfJoin(list) {
    return list.reduce((all, t) => {
      if (!all) return t;
      const cut = !/[.!?…:]["”’)\]]*$/.test(all) && /^[a-z]/.test(t);
      return all + (cut ? (/[A-Za-z]-$/.test(all) ? '\n' : ' ') : '\n\n') + t;
    }, '');
  }
  const pdfWhy = x => x && (x.name === 'PasswordException' ? 'lock' : /worker/i.test(x.message) ? 'net' : x.message);  // net, too: the worker file did not arrive
  function pdfError(x) {
    const why = pdfWhy(x);
    return why === 'lock' ? zhEn('这个 PDF 有密码，读不了。', 'This PDF has a password, so it cannot be read.')
      : why === 'old' ? zhEn('这台设备的系统较旧，读不了 PDF。可以把文字复制后粘贴进来。', 'This device is too old to read PDFs here. You can copy the text and paste it in.')
      : why === 'net' ? zhEn('没能下载读取 PDF 的工具，请检查网络。', 'The PDF reader could not be downloaded. Check your connection.')
      : zhEn('读不了这个文件，它可能损坏了。', 'Could not read this file. It may be damaged.');
  }
  function bindPdfFile(f, current) {
    const box = f.querySelector('#impPdf');
    if (!box) return;
    const pick = box.querySelector('input[type=file]'), btn = box.querySelector('[data-pdf-pick]'), note = box.querySelector('[data-pdf-note]');
    let filled = '', titled = '';
    const say = (t, again) => {  // again: the file to read once more, kept so it need not be chosen again
      note.textContent = t; note.hidden = !t;
      if (!again) return;
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'link tiny'; b.textContent = zhEn('重试', 'Try again'); b.onclick = () => read(again);
      note.append(' ', b);
    };
    btn.onclick = () => {  // the picker must open in the tap itself, or iPhone and iPad block it: nothing is loaded first
      if (navigator.onLine === false) say(zhEn('现在没有网络，联网后才能导入 PDF。也可以先粘贴文字。', 'You are offline. Connect to import a PDF, or paste text for now.'));
      else pick.click();
    };
    pick.onchange = () => {
      const file = pick.files && pick.files[0];
      pick.value = '';
      if (file) read(file);
    };
    const read = async file => {
      if (btn.disabled) return;
      if (!/\.pdf$/i.test(file.name) || file.size > PDF_MOST) {
        say(zhEn('只能选 PDF 文件，不超过 20 MB。', 'Choose a PDF file of 20 MB or less.'));
        return;
      }
      btn.disabled = true; say(zhEn('正在准备读取 PDF…', 'Getting ready to read the PDF…'));
      let task = null;
      try {
        const lib = await pdfLib();
        const data = await new Promise((ok, no) => {
          const r = new FileReader();
          r.onload = () => ok(new Uint8Array(r.result)); r.onerror = () => no(new Error('file'));
          r.readAsArrayBuffer(file);
        });
        task = lib.getDocument({ data: data, isEvalSupported: false, isOffscreenCanvasSupported: false, useSystemFonts: false, verbosity: 0 });
        const doc = await task.promise, kept = {};
        const lines = n => {
          if (n < 1 || n > doc.numPages) return Promise.resolve([]);
          if (!kept[n]) kept[n] = doc.getPage(n).then(p => p.getTextContent().then(c => { p.cleanup(); return pdfLines(c.items); }));
          return kept[n];
        };
        const paras = async n => pdfParas(pdfBody(await lines(n), await Promise.all([n - 2, n - 1, n + 1, n + 2].map(lines))));
        let first = 0;
        for (let n = 1; n <= Math.min(doc.numPages, 10) && !first; n++) if ((await paras(n)).length) first = n;
        if (!current()) { task.destroy(); return; }
        if (!first) {
          task.destroy();
          say(zhEn('这个 PDF 读不出英文文字，可能是扫描版或图片。', 'No English text could be read from this PDF. It may be a scan or pictures.'));
          return;
        }
        say('');
        pdfSheet({ name: file.name, pages: doc.numPages, first: first, paras: paras, done: () => task.destroy(), use: text => {
          if (!current()) return;
          if (f.text.value.trim() && f.text.value !== filled && !confirm(zhEn('粘贴框里已经有文字，换成选中的段落？', 'The box already has text. Replace it with the paragraphs you chose?'))) return;
          f.text.value = filled = text;
          if (!f.title.value.trim() || f.title.value === titled) f.title.value = titled = file.name.replace(/\.pdf$/i, '').slice(0, 80);
          f.dataset.origin = JSON.stringify({ kind: 'pdf', name: file.name });
          f.text.dispatchEvent(new Event('input'));
          say(zhEn('选中的段落已放进正文，检查一下再保存。', 'The paragraphs are in the box. Check them, then save.') +
            (/[A-Za-z]-\n[a-z]/.test(text) ? zhEn('行尾断开的单词，保存时会自动接好。', ' Words cut at the end of a line are joined when you save.') : ''));
        } });
      } catch (x) {
        if (task) task.destroy();
        const net = pdfWhy(x) === 'net';
        if (net) { pdfLibAsked = null; delete window.pdfjsLib; }  // pdf.js remembers that its worker failed: 重试 takes a fresh copy
        if (current()) say(pdfError(x), net && file);
      } finally { btn.disabled = false; }
    };
  }
  function pdfSheet(o) {
    const picked = {};  // page → {paragraph number: its text}
    const chosen = () => {
      const out = [];
      Object.keys(picked).map(Number).sort((a, b) => a - b).forEach(p =>
        Object.keys(picked[p]).map(Number).sort((a, b) => a - b).forEach(k => out.push(picked[p][k])));
      return pdfJoin(out);
    };
    let page = o.first, turn = 0;
    openSheet(`<div class="stack pdf-pick"><h2 class="h2" id="sheetTitle">${zhEn('选要学的段落', 'Choose paragraphs to study')}</h2>
      <p class="muted small"><span translate="no">${esc(o.name)}</span><br>${zhEn('PDF 在你的设备上读，没选的段落不会上传。', 'The PDF is read on your device. Paragraphs you do not choose are not uploaded.')}</p>
      <div class="pdf-nav"><button type="button" class="btn small" data-go="-1">${zhEn('上一页', 'Previous')}</button>
        <select aria-label="${zhEn('选择页', 'Choose a page')}">${Array.from({ length: o.pages }, (_, i) => `<option value="${i + 1}">${zhEn('第 ' + (i + 1) + ' / ' + o.pages + ' 页', 'Page ' + (i + 1) + ' of ' + o.pages)}</option>`).join('')}</select>
        <button type="button" class="btn small" data-go="1">${zhEn('下一页', 'Next')}</button></div>
      <div class="pdf-list" aria-live="polite"></div>
      <div class="pdf-foot"><div class="row between"><span class="small" role="status" data-count></span><button type="button" class="link small" data-all>${zhEn('选整页', 'Choose the whole page')}</button></div>
        <div class="row"><button type="button" class="btn primary" data-use>${zhEn('放进正文', 'Put in the box')}</button><button type="button" class="btn ghost" data-close>${zhEn('取消', 'Cancel')}</button></div></div></div>`, card => {
      const root = card.querySelector('.pdf-pick'), list = root.querySelector('.pdf-list'), sel = root.querySelector('select');
      const count = root.querySelector('[data-count]'), use = root.querySelector('[data-use]'), all = root.querySelector('[data-all]');
      const gone = new MutationObserver(() => { if (!root.isConnected) { gone.disconnect(); o.done(); } });  // however the sheet was closed
      gone.observe(card, { childList: true });
      let texts = [];
      const tally = () => {
        const n = chosen().length, over = n > PDF_TEXT_MOST;
        count.textContent = zhEn('已选 ' + n + ' / ' + PDF_TEXT_MOST + ' 字符', n + ' of ' + PDF_TEXT_MOST + ' characters') +
          (over ? zhEn('，太长了，去掉几段', '. Too long: untick some') : n && n < 200 ? zhEn('，至少要 200', '. At least 200 needed') : '');
        count.classList.toggle('pdf-over', over);
        use.disabled = over || n < 200;
        const on = picked[page] ? Object.keys(picked[page]).length : 0;
        all.hidden = !texts.length;
        all.textContent = on && on === texts.length ? zhEn('取消整页', 'Untick the whole page') : zhEn('选整页', 'Choose the whole page');
      };
      const show = async n => {
        const mine = ++turn;
        page = n; texts = []; sel.value = String(n);
        root.querySelector('[data-go="-1"]').disabled = n <= 1;
        root.querySelector('[data-go="1"]').disabled = n >= o.pages;
        list.innerHTML = `<p class="muted small">${zhEn('正在读这一页…', 'Reading this page…')}</p>`; tally();
        let got = null;
        try { got = await o.paras(n); } catch (x) { got = null; }
        if (mine !== turn || !root.isConnected) return;
        texts = got || [];
        const have = picked[n] || {};
        list.innerHTML = texts.length ? texts.map((t, k) => `<label class="pdf-p"><input type="checkbox" data-k="${k}" ${have[k] ? 'checked' : ''}><span lang="en" translate="no">${esc(t.replace(/-\n/g, '-'))}</span></label>`).join('')
          : `<p class="muted small">${got ? zhEn('这一页读不出英文文字，可能是图片或扫描的。', 'No English text on this page. It may be a picture or a scan.') : zhEn('这一页读不了。', 'This page could not be read.')}</p>`;
        tally();
      };
      const set = (k, on) => {
        if (!picked[page]) picked[page] = {};
        if (on) picked[page][k] = texts[k]; else delete picked[page][k];
      };
      list.onchange = e => { const k = e.target.dataset.k; if (k !== undefined) { set(Number(k), e.target.checked); tally(); } };
      all.onclick = () => {
        const on = !picked[page] || Object.keys(picked[page]).length < texts.length;
        texts.forEach((t, k) => set(k, on));
        list.querySelectorAll('[data-k]').forEach(c => { c.checked = on; });
        tally();
      };
      sel.onchange = () => show(Number(sel.value));
      root.querySelectorAll('[data-go]').forEach(b => { b.onclick = () => show(page + Number(b.dataset.go)); });
      use.onclick = () => { const text = chosen(); closeSheet(); o.use(text); };
      show(page);
    });
  }
