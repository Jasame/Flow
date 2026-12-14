  /* ---------- 今天这一件 in the steps (15-today-one.js; blueprint/b1-today-one.md, A0's pick: 一步做完直接进下一步) ----------
     Opened from 今日's button or one of its four steps (flow-line is saved the day it was tapped), a step's own page gets a
     bar on top: ✕ back to 今日, four segments, 「2 / 4 · 读」; and once the plan says the step is done, a button at its foot,
     「下一步：…」, to the next one that is open (or 「今天完成」 to 今日). Nothing here is a record: the done marks are the
     plan's own (home.path.line), asked again every few seconds while the bar is there. */
  const FLOW_SHORT = { review: '复习', read: '读', listen: '听', speak: '说' };
  let flowTimer = 0;
  function flowStepNow(L) {
    const h = location.hash.split('?')[0];
    // Bare bookmarks still open Listen. Only this text's comprehension belongs to Read.
    const check = /^(#\/m\/[^/?#]+)\/check$/.exec(h);
    if (check) return L.steps.find(s => s.key === 'read' && oneStepHref(s) === check[1] + '/read') || null;
    const close = /^(#\/m\/[^/?#]+\/listen)\/close$/.exec(h);
    if (close) return L.steps.find(s => s.key === 'listen' && s.href === close[1]) || null;
    const target = /^#\/m\/[^/?#]+$/.test(h) ? h + '/listen' : h;
    return L.steps.find(s => oneStepHref(s) === target) || null;
  }
  function flowDraw(host, L, cur) {
    // Listening in the hands-free player counts as heard, not completion of the plan step.
    const k = L.steps.indexOf(cur), next = L.steps.find(s => s.state !== 'done');
    const seg = L.steps.map((s, i) => `<i class="${s.state === 'done' ? 'on' : i === k ? 'cur' : ''}"></i>`).join('');
    host.innerHTML = `<a class="of-x" href="#/" aria-label="${zhEn('回今日', 'Back to Today')}">✕</a><span class="of-seg" aria-hidden="true">${seg}</span><span class="of-t">${k + 1} / ${L.steps.length} · ${esc(zhEn(FLOW_SHORT[cur.key] || '', FLOW_SHORT_EN[cur.key] || ''))}</span>`;
    let go = document.getElementById('oneFlowGo');
    if (cur.state !== 'done') { if (go) go.remove(); return; }
    const label = next ? zhEn(`下一步：${ONE_STEP_NAME[next.key]}`, `Next: ${ONE_STEP_NAME_EN[next.key] || ''}`) : zhEn('今天完成', 'Done for today');
    if (!go) { go = document.createElement('a'); go.id = 'oneFlowGo'; go.className = 'one-flow-go'; view.appendChild(go); }
    go.href = next ? oneStepHref(next) : '#/'; go.textContent = label;
  }
  const FLOW_SHORT_EN = { review: 'Review', read: 'Read', listen: 'Listen', speak: 'Speak' };
  const ONE_STEP_NAME_EN = { review: 'Review', read: 'Read a text', listen: "Listen to today's text", speak: 'Say two lines' };
  function oneFlowMount() {
    clearInterval(flowTimer);
    const old = view.querySelector('.one-flow'); if (old) old.remove();
    const action = document.getElementById('oneFlowGo'); if (action) action.remove();
    const saved = load('flow-line');
    if (!phase1On() || !S.user || !saved || saved.day !== sceneDay() || !S.home || !S.home.path || !S.home.path.line) return;
    const L = S.home.path.line, cur = flowStepNow(L); if (!cur) return;
    const bar = document.createElement('div'); bar.className = 'one-flow'; view.insertBefore(bar, view.firstChild);
    flowDraw(bar, L, cur);
    const timer = setInterval(async () => {
      if (!document.body.contains(bar)) { clearInterval(timer); return; }
      try { await refreshHome(); } catch (e) { return; }
      if (!document.body.contains(bar)) return;
      const l2 = S.home && S.home.path && S.home.path.line, c2 = l2 && flowStepNow(l2);
      if (c2) flowDraw(bar, l2, c2);
      else oneFlowMount();
    }, 5000);
    flowTimer = timer;
  }
