"""英式、美式拼法都算对 (the owner, 2026-11-28: 「一个单词存在两个拼写的时候，都算对」; a learner wrote center for
the text's centre in 听写 and it was marked wrong).

same(typed, expected) says whether a learner's word is the expected one: 'exact', 'variant' (the other spelling of the
same word: centre / center, colour / color, travelled / traveled, organise / organize, grey / gray, programme /
program, learnt / learned) or None. Case is the caller's: every checker compares lower-case words.

No rule is applied on its own, because a rule alone matches words that are not variants (hour is not hor, four is not
for, advise has no advize). The variants are a reviewed list:
- PAIRS: British spelling and American spelling of one word, base forms; the inflected forms follow (canon below:
  colours, centred, organisation, favourable, travellers).
- ONE_WAY: a British word whose American spelling is also a different word (tyre / tire, cheque / check, storey /
  story): the American spelling is right for the British word, never the other way (tire for tired, a check mark).
- IZE: the -ize verbs of the site's dictionary (corpus_data/dictionary-flow.json and ecdict-flow.json, 2026-11-28),
  whose -ise spelling is the usual British one (organise, realise, apologise; analyse for analyze), less the -ize words
  that have no -ise spelling (size, seize, prize, capsize, maize, downsize, oversize). test_spelling checks every word
  here against that dictionary.
- DOUBLE_L: verbs British spelling doubles the l of before -ed, -ing, -er (travelled, cancelling, modeller).

Used where a learner's words are checked against the words expected: 跟读 (next_service.compare_words), 训练's 听写
(lab_service), the older 拼写 and 基础课 checks (adaptive_service, foundation_service); and an AI correction that only
changes the spelling (center -> centre) is not shown as a mistake (output_service, writing_service: only_spelling).
The page has the same list and the same steps (public/src/next/07-spelling.js: 听写 and 复习的拼写 / 改错 are checked
on the page); test_spelling checks that the two lists are the same and give the same answers.
"""
import re

PAIRS = ('aeroplane:airplane aesthetic:esthetic afterwards:afterward ageing:aging aluminium:aluminum anaemia:anemia '
         'anaemic:anemic anaesthetic:anesthetic analogue:analog appal:appall archaeology:archeology arbour:arbor '
         'ardour:ardor armour:armor artefact:artifact axe:ax behaviour:behavior burnt:burned calibre:caliber '
         'candour:candor catalogue:catalog centimetre:centimeter centre:center clamour:clamor colour:color '
         'cosy:cozy counsellor:counselor defence:defense demeanour:demeanor diarrhoea:diarrhea '
         'dialogue:dialog disc:disk distil:distill doughnut:donut dreamt:dreamed dwelt:dwelled encyclopaedia:encyclopedia '
         'endeavour:endeavor enquire:inquire enquiry:inquiry enrol:enroll enrolment:enrollment enthral:enthrall '
         'epicentre:epicenter favour:favor favourite:favorite fervour:fervor fibre:fiber flavour:flavor foetus:fetus '
         'fulfil:fulfill fulfilment:fulfillment glamour:glamor gramme:gram grey:gray harbour:harbor honour:honor '
         'humour:humor instalment:installment instil:instill jewellery:jewelry judgement:judgment kilometre:kilometer '
         'labour:labor leapt:leaped learnt:learned leukaemia:leukemia likeable:likable litre:liter lustre:luster '
         'manoeuvre:maneuver marvellous:marvelous meagre:meager mediaeval:medieval millimetre:millimeter '
         'mould:mold moult:molt moustache:mustache mum:mom neighbour:neighbor odour:odor offence:offense '
         'omelette:omelet orthopaedic:orthopedic paediatric:pediatric paediatrician:pediatrician parlour:parlor '
         'plough:plow pretence:pretense programme:program pyjamas:pajamas rancour:rancor rigour:rigor rumour:rumor '
         'sabre:saber saviour:savior savour:savor savoury:savory sceptic:skeptic sceptical:skeptical '
         'scepticism:skepticism sizeable:sizable skilful:skillful smelt:smelled smoulder:smolder '
         'sombre:somber spectre:specter spelt:spelled splendour:splendor spoilt:spoiled theatre:theater '
         'towards:toward tumour:tumor valour:valor vapour:vapor vigour:vigor wilful:willful woollen:woolen '
         'yoghurt:yogurt').split()
# metre / meter: meter is also the British word for a measuring device (a gas meter), so meter is right for metre, never the
# other way (2026-12-01 audit)
ONE_WAY = 'cheque:check draught:draft kerb:curb licence:license metre:meter practise:practice storey:story tyre:tire'.split()
IZE = ('aggrandize agonize amortize analyze annualize antagonize apologize authorize baptize brutalize capitalize '
       'catalyze categorize cauterize centralize characterize civilize colonize commercialize computerize '
       'conceptualize criminalize criticize crystallize customize decentralize demagnetize demobilize democratize '
       'demonize demoralize deputize destabilize digitize disorganize dramatize economize empathize emphasize '
       'energize epitomize equalize eulogize externalize familiarize fantasize fertilize finalize formalize fossilize '
       'galvanize generalize globalize harmonize homogenize hospitalize humanize hypnotize hypothesize idealize idolize '
       'immobilize immortalize immunize industrialize institutionalize internalize jeopardize legalize legitimize '
       'liberalize localize magnetize marginalize materialize maximize memorialize memorize mesmerize minimize '
       'mobilize modernize monopolize nationalize neutralize normalize optimize organize ostracize oxidize paralyze '
       'patronize penalize personalize plagiarize polarize politicize popularize prioritize privatize publicize '
       'pulverize randomize rationalize realize recognize reorganize revitalize revolutionize romanticize satirize '
       'scrutinize sensitize socialize specialize stabilize standardize sterilize stigmatize subsidize summarize '
       'symbolize sympathize synchronize synthesize systematize tantalize terrorize theorize traumatize trivialize '
       'urbanize utilize vandalize vaporize victimize visualize').split()
DOUBLE_L = ('cancel channel chisel counsel cruel dial duel enamel equal fuel funnel gravel grovel initial jewel '
            'kennel label level libel marvel medal model panel pedal pencil quarrel refuel remodel revel rival shovel '
            'signal snorkel spiral swivel total towel travel trowel tunnel unravel').split()
# the endings an inflected or derived form adds to a base word (longest first; no -es: theatres is theatre + s)
SUFFIXES = sorted('s d ed ing er ers est ly ally ful less ness hood ment ments ation ations able ably ist ists ism ity al ous'.split(),
                  key=len, reverse=True)


def _table():
    both = dict(p.split(':') for p in PAIRS)
    for z in IZE:
        both[z[:-3] + ('yse' if z.endswith('yze') else 'ise')] = z
    return both, {**both, **dict(p.split(':') for p in ONE_WAY)}


BOTH, EXPECTED = _table()


def canon(word, table=BOTH):
    """The word in one spelling for the comparison (the American one): colours -> colors, centred -> centered,
    organisation -> organization, travellers -> travelers. A word not in the list stays as it is."""
    if word in table:
        return table[word]
    if word.endswith('ies') and word[:-3] + 'y' in table:  # enquiries, savouries
        return table[word[:-3] + 'y'][:-1] + 'ies'
    for suf in SUFFIXES:
        stem = word[:-len(suf)]
        if not word.endswith(suf) or len(stem) < 3:
            continue
        # -our + ous is never a British spelling (humorous, vigorous, glamorous in both), and -re words drop the e
        # before -al / -ous on both sides of the Atlantic (central, fibrous): no variant there (review 12-01: humourous,
        # centeral and fiberous were taken as right)
        if stem in table and not (suf == 'ous' and stem.endswith('our')):
            return table[stem] + suf
        if stem + 'e' in table and suf not in ('al', 'ous'):  # organis + ed, centr + ed, favourit + ism
            base = table[stem + 'e']
            return (base[:-1] if base.endswith('e') else base) + suf
        if stem.endswith('ll') and stem[:-1] in DOUBLE_L:  # travell + ed
            return stem[:-1] + suf
    return word


def same(typed, expected):
    """'exact', 'variant' (the other spelling of the expected word) or None, for two lower-case words."""
    if typed == expected:
        return 'exact'
    return 'variant' if typed and canon(typed) == canon(expected, EXPECTED) else None


def same_words(typed, expected):
    """Two answers as lists of lower-case words, word by word: 'exact', 'variant' or None."""
    if len(typed) != len(expected):
        return None
    r = [same(a, b) for a, b in zip(typed, expected)]
    return None if not all(r) else 'exact' if all(x == 'exact' for x in r) else 'variant'


def only_spelling(written, fixed):
    """A model's correction that only changes British spelling to American or back (center -> centre): not a mistake."""
    words = lambda s: re.findall(r"[a-z]+(?:'[a-z]+)?", str(s).lower().replace('’', "'"))
    return same_words(words(written), words(fixed)) == 'variant'
