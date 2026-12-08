  /* ---------- 雅思目标分 (雅思备考 1a, the 内测版 only: ieltsOn; exam_sprint.parse_target) ----------
     A row under the exam chips, shown when the exam is IELTS: the overall band aimed at, 5.5–8 in half bands, or none
     (选填). Used by 开局 (08-intro.js), 学习目标和水平 (09-start.js) and 我的考试 (42-sprint.js). st: {exam, band} */
  const IELTS_BANDS = [5.5, 6, 6.5, 7, 7.5, 8];
  const ieltsBandOf = p => (p && p.exam_target && p.exam_target.overall) || null;
  function ieltsTargetHTML(band, id) {
    return `<div class="stack-s ielts-target" id="${id}" hidden><h3 class="h3" id="${id}H">雅思目标分（选填）</h3>
      <div class="chips" role="radiogroup" aria-labelledby="${id}H"><button class="chip" type="button" role="radio" data-ib="" aria-checked="${!band}">不填</button>${IELTS_BANDS.map(b => `<button class="chip" type="button" role="radio" data-ib="${b}" aria-checked="${band === b}">${b.toFixed(1)}</button>`).join('')}</div>
      <p class="tiny muted">只用来排每周的练习、看离目标还有多远。分数都是语流的估算，不是官方成绩。</p></div>`;
  }
  // returns sync(): call it after the exam changes (the row shows for IELTS only)
  function ieltsTargetWire(root, id, st) {
    const box = root.querySelector('#' + id);
    const sync = () => {
      if (!box) return;
      box.hidden = !(ieltsOn() && st.exam === 'ielts');
      box.querySelectorAll('[data-ib]').forEach(b => b.setAttribute('aria-checked', String((Number(b.dataset.ib) || null) === (st.band || null))));
    };
    if (box) box.querySelectorAll('[data-ib]').forEach(b => b.onclick = () => { st.band = Number(b.dataset.ib) || null; sync(); });
    sync();
    return sync;
  }
  // what a save sends on the 内测版: the band for IELTS, null otherwise (so a guest's saved choices hold no old target)
  const ieltsTargetField = st => (ieltsOn() ? { exam_target: st.exam === 'ielts' && st.band ? { overall: st.band } : null } : {});
