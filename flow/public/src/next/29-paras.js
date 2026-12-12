  /* ---------- 自动分段 (the owner, 2026-12-01: 「没有格式的文本也建议按规则分段」, 「自动分，可以改回」) ----------
     An imported text pasted as one block is shown in the paragraphs next_service.auto_paragraph_starts finds
     (m.auto_paras: sentence indices, the text and its sentences unchanged). 「按原文显示」 puts it back in one block;
     the choice is kept on this device and with the account (PREF_IO.paras, 07-prefs.js), for every imported text.
     The text's own paragraphs and lines (m.paras, m.breaks: blank lines, a list, an email) are always shown. */
  function parasAsPasted() { return PREF_IO.paras.get() === 'original'; }
  function autoParas(m) { return parasAsPasted() ? [] : (m.auto_paras || []); }
  // the sentences that begin a paragraph, and those that begin a line (a paragraph too), in what the page shows
  function textParas(m) { return (m.paras || []).concat(autoParas(m)); }
  function textBreaks(m) { return (m.breaks || []).concat(autoParas(m)); }
  // the switch, only on a text 自动分段 has split (and its original shown, not the AI's rewrite)
  function parasSwitch(m, orig) {
    if (!orig || !(m.auto_paras || []).length) return '';
    return parasAsPasted() ? '<button class="link tiny" type="button" data-paras>自动分段</button>'
      : '<button class="link tiny" type="button" data-paras>按原文显示</button>';
  }
  function bindParasSwitch(root, redraw) {
    const b = root.querySelector('[data-paras]');
    if (!b) return;
    b.onclick = () => {
      const v = parasAsPasted() ? 'auto' : 'original';
      PREF_IO.paras.put(v); prefSave('paras', v);
      redraw();
      toast(v === 'original' ? '按原文显示（一整段）' : '已自动分段');
    };
  }
