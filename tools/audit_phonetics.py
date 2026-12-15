#!/usr/bin/env python3
"""List dictionary transcriptions that are not British.

    python3 tools/audit_phonetics.py        # the words still to fix (tests/test_meaning_fixes.py asks for none)

Word cards mark the transcription 「英」 when the learner hears an American voice, so every one must be British. The
reference list mixes in American ones in Kenyon and Knott's letters, where e is /eɪ/, o is /əʊ/, i is /iː/ and ɔ is /ɔː/:
aids was [edz] and folded was [fold]. Three ways to see one:

  signs(p)       letters British transcriptions do not use: ɚ ɝ, o or ɑ on their own, ɛ, hw, an r before a consonant or at
                 the end; and ɔ on its own next to ɪ or ʊ (the older British letters have ɔ too, but write i and u)
  against(p, q)  a short vowel where another transcription of the same sounds has the long one. q comes from ECDICT, from
                 the word it is built on (walking: walk) or from the parts of a compound (first-class: class). With ECDICT
                 also the American vowels in ordinary IPA: hot [hɑːt], dog [dɔːɡ], current [ˈkɜːrənt], new [nuː]
  spelt(w, p)    what the spelling says by itself, as ECDICT has some American ones too: class [klæs], watertight with ɒ,
                 hostile without aɪ, -ization without aɪ, secretary [ˈsekrəteri], and a few words one by one (KNOWN)

It does not see everything. An American reading of a single word that follows none of these (lasso, plait, matrimony were
found by reading) can slip through, and so can a British one that is simply wrong: a new transcription still needs a reader.
The fix goes into "phonetics" in corpus_data/meaning-fixes.json; then run tools/build_dictionary.py. A word the check
gets wrong goes into REVIEWED with the reason.
"""
import json, re, sys
from pathlib import Path

FLOW = Path(__file__).resolve().parents[1] / 'flow'
sys.path.insert(0, str(FLOW))
import next_service as nx  # noqa: E402

VOWELS = 'aeiouæɑɒɔəɛɜɪʊʌεɨ'
VOWEL = re.compile('aɪə|aʊə|aiə|auə|eɪ|ei|aɪ|ai|ʌɪ|ɔɪ|ɔi|ɒi|aʊ|au|əʊ|əu|oʊ|ou|ɪə|iə|ʊə|uə|[ɛeε]ə|[iuɔɒəɜɑaɛe]ː|[' + VOWELS + 'ɚɝ]')
LONG = {'e': ('ei', 'eɪ'), 'ɔ': ('ɔː', 'ɒː')}
LONG_STRESSED = {'i': ('iː',), 'u': ('uː',), 'ʊ': ('uː',), 'ə': ('ɜː', 'əː'), 'ɪ': ('ɪə', 'iə')}  # short is right where there is no stress: humane [hjʊˈmeɪn]
PARTS = {'æ': ('ɑː', 'aː'), 'ɔː': ('ɒ', 'ɔ')}  # asked of the parts of a word only: ECDICT has some American ones itself
# the word it is built on: the ending, and what to put in its place
ENDINGS = (('ing', ''), ('ing', 'e'), ('ed', ''), ('ed', 'e'), ('ly', ''), ('ness', ''), ('s', ''), ('able', ''), ('able', 'e'), ('er', ''), ('er', 'e'),
           ('or', 'e'), ('est', ''), ('ily', 'y'), ('iness', 'y'), ('ion', 'e'), ('ally', ''), ('ment', ''), ('y', ''))
# with ECDICT only: American vowels in ordinary IPA, and the British one it has
OTHER = {'ɑː': ('ɒ', 'ɔ', 'ɔː', 'ɒː'), 'ɔː': ('ɒ', 'ɔ'), 'ɜː': ('ʌ',), 'eɪ': ('ɑː', 'aː')}
BATH_WORDS = re.compile('(after|answer|ask|aunt|bask|bath|blast|branch|calf|calm|cast|castle|chance|chant|clasp|class|command|craft|dance|demand|'
                        'disaster|draft|example|fast|fasten|father|flask|france|glance|glass|graft|grant|grasp|grass|half|lance|last|laugh|mask|master|mast|'
                        'nasty|palm|pass|past|path|plant|plaster|raft|ranch|rasp|rather|sample|shaft|slant|staff|task|trance|vast)'
                        '(s|es|ed|d|ing|er|ers|erby|by|ly|y|book|word|work|ward|wards|mate|mates|noon|port|time|room|ful)?')
KNOWN = {'schedule': 'ʃ', 'herb': 'h', 'herbs': 'h', 'herbal': 'h', 'vase': 'ɑː', 'tomato': 'ɑː', 'tomatoes': 'ɑː', 'leisure': 'e', 'lieutenant': 'f', 'clerk': 'ɑː'}
REVIEWED = {
    **dict.fromkeys(('against', 'again'), 'both readings are British, the short one first'),
    **dict.fromkeys(('collective', 'contention', 'incense', 'specialist'), 'e is right; ECDICT has ei by mistake'),
    'machete': 'ʃe or tʃe; ECDICT has tʃei',
    **dict.fromkeys(('latter', 'parable'), 'not built on latte, par'),
    'heh': 'a laugh, no settled transcription',
    **dict.fromkeys(('atrium', 'ballpark', 'koran', 'nuanced', 'qualm'), 'British as it is; ECDICT writes another vowel'),
}


def readings(p):
    """The readings of a transcription, without notes such as (for v.), an optional (r) and readings written in part."""
    p = re.sub(r'\((?:for|strong|weak)[^)]*\)|strong form|\(r\)|[()\[\]/]', '', p)
    parts = [q.strip() for q in re.split('[;,；，]', p)]
    return [q for q in parts if q and q[0] not in '-‑' and q[-1] not in '-‑']


def vowels(q):
    """The vowels of one reading, each with whether its syllable is stressed (a word of one syllable is)."""
    out = [(m.group(), bool(re.search(f'[ˈˌ][^{VOWELS}ɚɝ]*$', q[:m.start()]))) for m in VOWEL.finditer(q)]
    return [(v, True) for v, _ in out] if len(out) == 1 else out


def signs(p):
    out = set()
    for q in readings(p):
        q = re.sub('[ˈˌ.‑-]', '', q)
        found = {'ɚ ɝ': '[ɚɝ]', 'o': 'o', 'hw': 'hw', 'ɑ': 'ɑ(?![ːɪʊiũ])', 'ɛ': 'ɛ(?![əː])', 'r': f'r(?![{VOWELS}oɚɝjw ])',
                 'ɔ': '[ɪʊ].*ɔ(?![ːɪi])|ɔ(?![ːɪi]).*[ɪʊ]'}
        out |= {k for k, v in found.items() if re.search(v, q)}
    return out


def against(p, q, long=None, end=False, same=False):
    """Vowels of p that are short where q has the long one: from the start, or from the end. same: only if both have as many."""
    a, b = (vowels(readings(x)[0]) if readings(x) else [] for x in (p, q))
    if same and len(a) != len(b):
        return set()
    if end:
        a, b = a[::-1], b[::-1]
    long = {**LONG, **(long or {})}
    return {f'{x} for {y}' for (x, stressed), (y, _) in zip(a, b)
            if y in long.get(x, ()) or (stressed and y in LONG_STRESSED.get(x, ()))}


def ordinary(word, p, q):
    """American vowels in ordinary IPA, beside ECDICT's transcription of the same word."""
    a, b = (vowels(readings(x)[0]) if readings(x) else [] for x in (p, q))
    if len(a) != len(b):
        return set()
    out = {f'{x} for {y}' for (x, _), (y, _) in zip(a, b) if y in OTHER.get(x, ()) and not (x == 'ɔː' and re.search('or|water', word))}
    if re.search('[tdnθ][uʊ]', readings(p)[0] if a else '') and re.search('[tdnθ]j[uʊ]', q):
        out.add('no j')
    return out


def spelt(word, p):
    """What the spelling asks of a British reading: one of the readings has to have it."""
    long = re.search('[ɑaɔɒ]ː', p)
    out = {'æ for ɑː'} if not long and any(BATH_WORDS.fullmatch(x) for x in word.split('-')) and re.search('[æa]', p) else set()
    if 'water' in word and not re.search('w[ɔɒ]ː', p):
        out.add('ɒ for ɔː')
    if re.search('[^aeiou]ile$', word) and not re.search('[aɑ][ɪi]l|iːl|l[ɪi]]', p):
        out.add('l for aɪl')
    if re.search('i[sz]ations?$', word) and not re.search('[aɑ][ɪi]ˈ?[zs]', p):
        out.add('ə for aɪ')
    if re.search('(ary|ory|ery|mony)$', word):
        v = vowels(readings(p)[0]) if readings(p) else []
        if len(v) > 2 and not v[-2][1] and v[-2][0] in ('e', 'ɛ', 'ɛə', 'eə', 'ɔː', 'ɒː', 'əʊ', 'əu'):
            out.add(f'{v[-2][0]} for ə')
    if KNOWN.get(word, '') not in p:
        out.add(f'no {KNOWN[word]}')
    return out


def american(word, p, d, ec):
    """Why this transcription looks American; empty when it does not."""
    q = nx.ipa((ec.get(word) or [''])[0])
    out = signs(p) | against(p, q, same=True) | ordinary(word, p, q) | spelt(word, p)
    if 'ation' in word and re.search('eˈ?ʃə?n', p):
        out.add('e for eɪ')
    for end, put in ENDINGS:
        base = word[:-len(end)] + put
        if word.endswith(end) and len(base) > 2 and base in d:
            out |= against(p, d[base]['phonetic'], PARTS)
    parts = word.split('-')
    if len(parts) == 2:
        for part, end in zip(parts, (False, True)):
            if part in d:
                out |= against(p, d[part]['phonetic'], PARTS, end)
    return out


def audit(d=None, ec=None):
    d = d or nx.build_dictionary()
    ec = ec or json.loads((FLOW / 'corpus_data' / 'ecdict-flow.json').read_text(encoding='utf-8'))['words']
    return {w: (e['phonetic'], sorted(why)) for w, e in d.items() if e['phonetic'] and w not in REVIEWED
            for why in [american(w, e['phonetic'], d, ec)] if why}


if __name__ == '__main__':
    found = audit()
    for w, (p, why) in found.items():
        print(f'{w}\t{p}\t{", ".join(why)}')
    sys.exit(f'{len(found)} transcriptions are not British' if found else 0)
