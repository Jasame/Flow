  /* ---------- 使用习惯 kept with the account (我的 → 使用习惯, the user and B9, 2026-11-26) ---------- */
  // The pages read this device's copy (KNOW in 50-words.js, TEXT in 02-shell.js), so they draw at once and offline.
  // Signed in, each choice is also kept with the account (/api/next/prefs → profile.prefs, next_service.PREFS), and
  // another phone or computer takes it from there. 主题色 is kept the same way by 07-accent.js; 今日的样子 by 10-*.js.
  const PREF_IO = {
    // the value on this device, or null when nothing was chosen here (the page's default); put(v) writes it here only
    know: { get: () => { try { return localStorage.getItem('flow-know-side') === 'left' ? 'left' : null; } catch (e) { return null; } },
            put: v => { try { if (v === 'left') localStorage.setItem('flow-know-side', 'left'); else localStorage.removeItem('flow-know-side'); } catch (e) { /* private mode */ } } },
    card_new: { get: () => { try { return localStorage.getItem('flow-card-view-new'); } catch (e) { return null; } },
                put: v => { try { localStorage.setItem('flow-card-view-new', v); } catch (e) { /* private mode */ } } },
    card_review: { get: () => { try { return localStorage.getItem('flow-card-view-review'); } catch (e) { return null; } },
                   put: v => { try { localStorage.setItem('flow-card-view-review', v); } catch (e) { /* private mode */ } } },
    tap: { get: () => { try { const v = localStorage.getItem('flow-tap-zones'); return v ? (v === '1' ? 'on' : 'off') : null; } catch (e) { return null; } },
           put: v => { try { localStorage.setItem('flow-tap-zones', v === 'on' ? '1' : '0'); } catch (e) { /* private mode */ } } },
    size: { get: () => (load('flow-next-text') || {}).size || null, put: v => { TEXT.size = v; save('flow-next-text', TEXT); } },
    lh: { get: () => (load('flow-next-text') || {}).lh || null, put: v => { TEXT.lh = v; save('flow-next-text', TEXT); } },
    // 显示 (02-shell.js LOOKS); size and lh are the 字号和行距 of before, still carried for the look they lead to
    look: { get: () => (load('flow-next-text') || {}).look || null, put: v => { TEXT.look = v; save('flow-next-text', TEXT); } },
    // 自动分段 of an imported block of text (29-paras.js): 'original' = 按原文显示
    paras: { get: () => { try { return localStorage.getItem('flow-paras') === 'original' ? 'original' : null; } catch (e) { return null; } },
             put: v => { try { if (v === 'original') localStorage.setItem('flow-paras', 'original'); else localStorage.removeItem('flow-paras'); } catch (e) { /* private mode */ } } },
    // 中文辅助 (PRODUCT-CHANGES 3): each sentence's Chinese under it on 听 and 读, AI 讲解 and 情景对话 in Chinese first
    zh: { get: () => { try { const v = localStorage.getItem('flow-zh-help'); return v ? (v === '1' ? 'on' : 'off') : null; } catch (e) { return null; } },
          put: v => { try { localStorage.setItem('flow-zh-help', v === 'on' ? '1' : '0'); } catch (e) { /* private mode */ } } },
    // Keep 'auto' distinct from a language choice: it follows future interface switches.
    def_lang: { get: () => { const v = load('flow-def-lang'); return ['auto', 'zh', 'en', 'both'].includes(v) ? v : null; },
                put: v => save('flow-def-lang', v) },
    // 单词插图 (both sites since r43, B2 2026-12-09): on until switched off
    pic: { get: () => { try { const v = localStorage.getItem('flow-word-pic'); return v ? (v === '1' ? 'on' : 'off') : null; } catch (e) { return null; } },
           put: v => { try { localStorage.setItem('flow-word-pic', v === 'on' ? '1' : '0'); } catch (e) { /* private mode */ } } },
  };
  function definitionLang() {
    const v = PREF_IO.def_lang.get();
    return !v || v === 'auto' ? uiLang() : v;
  }
  // 中文辅助: on when chosen (「我是零基础，从头开始」, or 我的 → 使用习惯); off until then
  const zhHelp = () => PREF_IO.zh.get() === 'on';
  function setZhHelp(on) { PREF_IO.zh.put(on ? 'on' : 'off'); prefSave('zh', on ? 'on' : 'off'); }
  // 单词插图: where the site has them (the 内测版: session.word_img, vocab_service.images_on) and the learner has not
  // switched them off (我的 → 使用习惯; default on, D2)
  const picHere = () => !!(S.home && S.home.session && S.home.session.word_img);
  const picOn = () => picHere() && PREF_IO.pic.get() !== 'off';
  // the switch's name: 单词插图和动画 where the site has 单词动画 too (the 内测版: session.word_anim)
  const picName = () => (S.home && S.home.session && S.home.session.word_anim ? '单词插图和动画' : '单词插图');
  function setPic(on) { PREF_IO.pic.put(on ? 'on' : 'off'); prefSave('pic', on ? 'on' : 'off'); }
  // one choice made on this device: kept with the account too (a guest: here only, handed over after signing in)
  function prefSave(key, value) {
    if (S.user && S.home && S.home.profile) {
      S.home.profile.prefs = Object.assign({}, S.home.profile.prefs, { [key]: value });
      api('/api/next/prefs', { [key]: value }).catch(() => { /* this device keeps it; the next sign-in hands it over */ });
    }
  }
  // signed in (02-shell.js, with the profile): what the account keeps comes to this device; what was chosen here and the
  // account does not have yet (before signing in, or before 2026-11-26 when these were kept on the device only) goes to it
  function prefsFromAccount(p) {
    const kept = p.prefs || {}, mine = {};
    Object.keys(PREF_IO).forEach(k => {
      const io = PREF_IO[k], here = io.get();
      if (kept[k] != null) { if (here !== kept[k]) io.put(kept[k]); }
      else if (here != null) mine[k] = here;
    });
    if (Object.keys(mine).length) { p.prefs = Object.assign({}, kept, mine); api('/api/next/prefs', mine).catch(() => {}); }
    applyText();
  }
