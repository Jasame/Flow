  /* ---------- 英式、美式拼法都算对 (the owner, 2026-11-28: 「一个单词存在两个拼写的时候，都算对」) ---------- */
  // The same reviewed list and steps as spelling.py (read its notes; test_spelling checks the two agree): centre /
  // center, colour / color, travelled / traveled, organise / organize, grey / gray, learnt / learned. No rule alone
  // (hour is not hor, four is not for); a British word whose American spelling is another word (tyre / tire, cheque /
  // check) one way only: tire is right for tyre, tyre never for tire. spellSame(typed, expected), both lower case:
  // 'exact', 'variant' or ''. Used by 听写 (21-study-listen.js) and 复习's 拼写 and 改错 (60-review.js).
  const SPELL = (() => {
    const pairs = s => s.split(' ').map(p => p.split(':'));
    const both = new Map(pairs('aeroplane:airplane aesthetic:esthetic afterwards:afterward ageing:aging aluminium:aluminum anaemia:anemia ' +
      'anaemic:anemic anaesthetic:anesthetic analogue:analog appal:appall archaeology:archeology arbour:arbor ' +
      'ardour:ardor armour:armor artefact:artifact axe:ax behaviour:behavior burnt:burned calibre:caliber ' +
      'candour:candor catalogue:catalog centimetre:centimeter centre:center clamour:clamor colour:color cosy:cozy ' +
      'counsellor:counselor defence:defense demeanour:demeanor diarrhoea:diarrhea dialogue:dialog disc:disk ' +
      'distil:distill doughnut:donut dreamt:dreamed dwelt:dwelled encyclopaedia:encyclopedia endeavour:endeavor ' +
      'enquire:inquire enquiry:inquiry enrol:enroll enrolment:enrollment enthral:enthrall epicentre:epicenter ' +
      'favour:favor favourite:favorite fervour:fervor fibre:fiber flavour:flavor foetus:fetus fulfil:fulfill ' +
      'fulfilment:fulfillment glamour:glamor gramme:gram grey:gray harbour:harbor honour:honor humour:humor ' +
      'instalment:installment instil:instill jewellery:jewelry judgement:judgment kilometre:kilometer labour:labor ' +
      'leapt:leaped learnt:learned leukaemia:leukemia likeable:likable litre:liter lustre:luster manoeuvre:maneuver ' +
      'marvellous:marvelous meagre:meager mediaeval:medieval millimetre:millimeter mould:mold ' +
      'moult:molt moustache:mustache mum:mom neighbour:neighbor odour:odor offence:offense omelette:omelet ' +
      'orthopaedic:orthopedic paediatric:pediatric paediatrician:pediatrician parlour:parlor plough:plow ' +
      'pretence:pretense programme:program pyjamas:pajamas rancour:rancor rigour:rigor rumour:rumor sabre:saber ' +
      'saviour:savior savour:savor savoury:savory sceptic:skeptic sceptical:skeptical scepticism:skepticism ' +
      'sizeable:sizable skilful:skillful smelt:smelled smoulder:smolder sombre:somber spectre:specter spelt:spelled ' +
      'splendour:splendor spoilt:spoiled theatre:theater towards:toward tumour:tumor valour:valor vapour:vapor ' +
      'vigour:vigor wilful:willful woollen:woolen yoghurt:yogurt'));
    const ize = 'aggrandize agonize amortize analyze annualize antagonize apologize authorize baptize brutalize capitalize ' +
      'catalyze categorize cauterize centralize characterize civilize colonize commercialize computerize ' +
      'conceptualize criminalize criticize crystallize customize decentralize demagnetize demobilize democratize ' +
      'demonize demoralize deputize destabilize digitize disorganize dramatize economize empathize emphasize ' +
      'energize epitomize equalize eulogize externalize familiarize fantasize fertilize finalize formalize ' +
      'fossilize galvanize generalize globalize harmonize homogenize hospitalize humanize hypnotize hypothesize ' +
      'idealize idolize immobilize immortalize immunize industrialize institutionalize internalize jeopardize ' +
      'legalize legitimize liberalize localize magnetize marginalize materialize maximize memorialize memorize ' +
      'mesmerize minimize mobilize modernize monopolize nationalize neutralize normalize optimize organize ' +
      'ostracize oxidize paralyze patronize penalize personalize plagiarize polarize politicize popularize ' +
      'prioritize privatize publicize pulverize randomize rationalize realize recognize reorganize revitalize ' +
      'revolutionize romanticize satirize scrutinize sensitize socialize specialize stabilize standardize sterilize ' +
      'stigmatize subsidize summarize symbolize sympathize synchronize synthesize systematize tantalize terrorize ' +
      'theorize traumatize trivialize urbanize utilize vandalize vaporize victimize visualize';
    ize.split(' ').forEach(z => both.set(z.slice(0, -3) + (z.endsWith('yze') ? 'yse' : 'ise'), z));
    const expected = new Map([...both, ...pairs('cheque:check draught:draft kerb:curb licence:license metre:meter practise:practice storey:story tyre:tire')]);
    const doubleL = new Set(('cancel channel chisel counsel cruel dial duel enamel equal fuel funnel gravel grovel initial jewel kennel ' +
      'label level libel marvel medal model panel pedal pencil quarrel refuel remodel revel rival shovel signal ' +
      'snorkel spiral swivel total towel travel trowel tunnel unravel').split(' '));
    const sufs = 'able ably al ally ation ations d ed er ers est ful hood ing ism ist ists ity less ly ment ments ness ous s'.split(' ').sort((a, b) => b.length - a.length);
    return { both, expected, doubleL, sufs };
  })();
  function spellCanon(w, table) {
    table = table || SPELL.both;
    if (table.has(w)) return table.get(w);
    if (w.endsWith('ies') && table.has(w.slice(0, -3) + 'y')) return table.get(w.slice(0, -3) + 'y').slice(0, -1) + 'ies';
    for (const suf of SPELL.sufs) {
      const stem = w.slice(0, w.length - suf.length);
      if (!w.endsWith(suf) || stem.length < 3) continue;
      // as spelling.py canon: no -our + ous variant (humourous), no -re + al / ous one (centeral, fiberous)
      if (table.has(stem) && !(suf === 'ous' && stem.endsWith('our'))) return table.get(stem) + suf;
      if (table.has(stem + 'e') && suf !== 'al' && suf !== 'ous') { const base = table.get(stem + 'e'); return (base.endsWith('e') ? base.slice(0, -1) : base) + suf; }
      if (stem.endsWith('ll') && SPELL.doubleL.has(stem.slice(0, -1))) return stem.slice(0, -1) + suf;
    }
    return w;
  }
  function spellSame(typed, expected) {
    if (typed === expected) return 'exact';
    return typed && spellCanon(typed) === spellCanon(expected, SPELL.expected) ? 'variant' : '';
  }
  // Two answers word by word (arrays of lower-case words): 'exact', 'variant' (some written the other way) or ''
  function spellWords(typed, expected) {
    if (typed.length !== expected.length) return '';
    const r = typed.map((w, k) => spellSame(w, expected[k]));
    return r.every(Boolean) ? (r.every(x => x === 'exact') ? 'exact' : 'variant') : '';
  }
  // 「英式拼法 centre、美式拼法 center 都对」 for a word written the other way (expected and typed, lower case)
  function spellNote(expected, typed) {
    const br = spellCanon(expected, SPELL.expected) !== expected ? expected : typed;
    return `英式拼法 ${br}、美式拼法 ${br === expected ? typed : expected} 都对`;
  }
