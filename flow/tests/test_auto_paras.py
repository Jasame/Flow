"""自动分段 (the owner, 2026-12-01: 「导入自己的文档要根据格式分段，识别现有格式，没有格式的文本也建议按规则分段」, and
「自动分，可以改回」): an imported text pasted as one block of sentences is shown in paragraphs found by rules
(next_service.auto_paragraph_starts: a turn such as However / In addition / Finally, a new speaker's quotation, a cap
on sentences and words); only where a paragraph begins is worked out, never a word of the text, and 「按原文显示」
(prefs 'paras') shows it in one block again. Also locked here: the split of every built-in material is the one its
Kokoro narration was recorded on (fixes-plan F: 0018 / 0043 / 0062 must not move a recording's sentence times)."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import import_service as imp
import next_service as nx

SRC = Path(app.ROOT) / 'public' / 'src' / 'next'

# realistic pastes in one block, each with the sentences where 自动分段 begins a paragraph
SAMPLES = {
    'an opinion essay (However, In addition, In conclusion)': (
        'Many students wonder whether they should take a gap year before university. There are good reasons on both sides. '
        'A year away from study can help young people grow up. They learn to manage money and look after themselves. '
        'However, a gap year can also be expensive. Not every family can afford to let a child travel for twelve months. '
        'Some students also find it hard to return to study after a long break. In addition, friends move on to university '
        'without them. This can feel lonely. In conclusion, a gap year is a good choice for some students but not for everyone.'),
    'a news story copied from a web page (no markers: by length)': (
        'The city of Valencia has opened its first fully electric bus line. The new route links the port with the old town and '
        'the main train station. Twenty buses will run every eight minutes during the day. Each bus can carry up to ninety '
        'passengers and charges at the depot overnight. The council says the line will cut carbon emissions by about four '
        'hundred tonnes a year. Local residents have welcomed the quieter streets. Shop owners along the route are less sure. '
        'They worry that roadworks over the past year have already driven customers away. A spokesperson for the transport '
        'company said more electric lines would follow next year. The company plans to replace its entire fleet by 2030. '
        'Tickets on the new line cost the same as on other buses. Passengers can pay by card or with the city\'s travel app.'),
    'a story with dialogue (straight quotes)': (
        'Mia had never been to the mountains before. She stood at the window of the little hotel and watched the snow fall. '
        'Her brother came in with two cups of hot chocolate. "Are you ready for tomorrow?" he asked. "I think so," Mia said. '
        '"But I am a bit scared of the lifts." He laughed and handed her a cup. "Everyone is scared the first time." '
        'The next day they woke up early. The sky was clear and blue. Mia put on her skis and followed her brother to the lift.'),
    'a story with dialogue (curly quotes)': (
        'Tom opened the door slowly. The room was dark and cold. Nobody had lived there for years. “Hello?” he called. '
        'Nothing moved. “Is anyone here?” asked a voice behind him. Tom turned round. It was only his sister, Ruth. '
        '“You scared me,” Tom said. “Sorry,” Ruth replied with a grin.'),
    'how-to steps (First, Second, Next, Finally)': (
        'Making good coffee at home is easier than you think. First, buy fresh beans from a local roaster. Grind them just '
        'before you brew, because ground coffee loses its flavour quickly. Second, use water that is hot but not boiling. '
        'Boiling water burns the coffee and makes it bitter. Next, measure carefully. Most people use too little coffee and '
        'too much water. A good rule is one gram of coffee for every sixteen grams of water. Finally, clean your equipment '
        'every day. Old oil in the machine can spoil even the best beans.'),
    'a science report (For example stays with its point, a quotation)': (
        'Researchers at the University of Oslo have found that people who walk for thirty minutes a day sleep better. The '
        'study followed 2,000 adults for two years. Participants wore a small device that measured their steps and their '
        'sleep. Those who walked more fell asleep faster and woke up less often during the night. The effect was strongest '
        'in people over sixty. For example, older walkers slept on average forty minutes longer than those who did not walk. '
        'The researchers say the reason is not fully clear. One idea is that daylight helps the body keep its natural rhythm. '
        'Another is that gentle exercise lowers stress. Dr. Lena Berg, who led the study, said the results were encouraging. '
        '"You don\'t need to run a marathon," she said. "A short walk after lunch is enough." The team now plans a larger '
        'study in five countries.'),
    'a short text stays one paragraph': (
        'I moved to Leeds in March. The first weeks were hard because I did not know anyone at all. Then I joined a running '
        'club near my flat. Now I run with them every Saturday morning, and I have made good friends.'),
}
STARTS = {
    'an opinion essay (However, In addition, In conclusion)': [4, 7, 9],
    'a news story copied from a web page (no markers: by length)': [5, 10],
    'a story with dialogue (straight quotes)': [3, 5, 9],
    'a story with dialogue (curly quotes)': [3, 6, 10, 11],
    'how-to steps (First, Second, Next, Finally)': [3, 5, 8],
    'a science report (For example stays with its point, a quotation)': [6, 10],
    'a short text stays one paragraph': [],
}

# next_service.sentences as it was on main before 0018 / 0043 / 0062 (2026-12-01, 309a8d65): every Kokoro narration
# (tools/gen_audio.py) was cut on this split, one timing per sentence
RECORDED_SPLIT = lambda body: [s.strip() for s in re.split(r'(?:(?<=[.!?])|(?<=[.!?]["”’]))\s+', body.strip()) if s.strip()]


def node(js):
    if not shutil.which('node'):
        raise unittest.SkipTest('no node')
    return json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)


class RuleTests(unittest.TestCase):
    def test_each_sample(self):
        for name, body in SAMPLES.items():
            self.assertEqual(nx.auto_paragraph_starts(body), STARTS[name], name)
            self.assertEqual(imp.layout(body), body, name)  # one block: the import keeps it as it is

    def test_only_paragraphs_are_added(self):
        """The sentences, their number and their words stay; a paragraph never begins at the first sentence, inside a
        quotation, or before a sentence that goes on from the one before (For example, This means, And …)."""
        for name, body in SAMPLES.items():
            ss, starts = nx.sentences(body), nx.auto_paragraph_starts(body)
            self.assertEqual(starts, sorted(set(starts)), name)
            self.assertTrue(all(0 < i < len(ss) for i in starts), name)
            for i in starts:
                self.assertIsNone(re.match(r'(?:For example|For instance|In other words|This means|And|But|So)\b|[a-z]', ss[i]), (name, ss[i]))
            paras = [ss[a:b] for a, b in zip([0] + starts, starts + [len(ss)])]
            self.assertEqual([s for p in paras for s in p], ss, name)
            self.assertTrue(all(len(p) <= nx.AUTO_HARD for p in paras), name)

    def test_a_text_with_its_own_format_is_left_alone(self):
        """Paragraphs, a list, an email's lines: the text's own format is shown, and short runs are not split again."""
        own = ('Why We Sleep\n\nMost adults need seven to nine hours of sleep a night. Yet many of us get far less.\n\n'
               'During deep sleep the brain clears out waste. It also stores what we learned during the day.')
        self.assertEqual(nx.auto_paragraph_starts(own), [])
        email = 'Hi Daniel,\n\nThanks for the slides. I added two charts. Could you check them?\n\nBest wishes,\nMei'
        self.assertEqual(nx.auto_paragraph_starts(email), [])
        # a heading over one long block: the block is split, the heading is a paragraph already
        essay = SAMPLES['an opinion essay (However, In addition, In conclusion)']
        self.assertEqual(nx.auto_paragraph_starts('Gap Years\n\n' + essay), [i + 1 for i in STARTS['an opinion essay (However, In addition, In conclusion)']])

    def test_a_quotation_over_several_sentences_is_not_cut(self):
        body = ('The guide stopped at the gate. She turned to the group. She smiled at them. "This castle is old. However, '
                'the walls are new. First, they were built in 1990. Finally, they were painted." Everyone laughed. '
                'Then we went inside. It was cold.')
        ss, starts = nx.sentences(body), nx.auto_paragraph_starts(body)
        inside = [i for i, s in enumerate(ss) if s.startswith(('However', 'First', 'Finally'))]
        self.assertTrue(inside and not set(inside) & set(starts), (starts, ss))


class RecordingTests(unittest.TestCase):
    def test_built_in_split_is_the_recorded_one(self):
        """Every built-in material splits as its narration was recorded (sentence numbers of ✦, read-along, the
        recording's start and end times, 听写). Since 5.12 (2026-12-15) the editor's paragraphs are blank lines between
        sentences only: no single line break, and the text without them is the recorded one sentence for sentence."""
        from content_v50 import all_materials
        ms = all_materials()
        self.assertGreater(len(ms), 500)
        for p in ms:
            flat = ' '.join(p['body'].split('\n\n'))
            self.assertEqual(nx.sentences(p['body']), RECORDED_SPLIT(flat), p['id'])
            self.assertEqual(nx.line_starts(p['body']), nx.paragraph_starts(p['body']), p['id'])  # every new line begins a paragraph
            self.assertNotIn('\n', p['body'].replace('\n\n', ''), p['id'])


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'p.db'); self.p.start()
        app.init(); self.c = app.db()
        self.c.execute("INSERT INTO users(username,password) VALUES('learner','h')"); self.c.commit()

    def tearDown(self):
        self.c.close(); self.p.stop(); self.tmp.cleanup()

    def test_an_imported_block_comes_with_its_paragraphs(self):
        body = SAMPLES['a news story copied from a web page (no markers: by length)']
        with patch('tts_service.start_pack'):
            pid = imp.save(self.c, 1, {'title': 'Buses', 'text': body})[0]['id']
        m = nx.material(self.c, 1, pid)[0]
        self.assertEqual((m['paras'], m['breaks'], m['auto_paras']), ([], [], STARTS['a news story copied from a web page (no markers: by length)']))
        self.assertEqual(m['sentences'], nx.sentences(body))
        stored = json.loads(self.c.execute('SELECT content FROM lab_packs WHERE id=?', (pid,)).fetchone()[0])['body']
        self.assertEqual(stored, body)  # the text as pasted: 「按原文显示」 is that text

    def test_rewrite_follows_its_own_sentences(self):
        key = 'a news story copied from a web page (no markers: by length)'
        v = nx._reading_variant('C1', SAMPLES[key], [])
        self.assertEqual(v['sentences'], nx.sentences(SAMPLES[key]))
        self.assertEqual(v['auto_paras'], STARTS[key])
        self.assertTrue(v['auto_paras'])

    def test_built_in_texts_get_none(self):
        pid = self.c.execute("SELECT id FROM lab_packs WHERE id LIKE 'v5-%' LIMIT 1").fetchone()[0]
        self.assertEqual(nx.material(self.c, 1, pid)[0]['auto_paras'], [])

    def test_the_choice_is_kept_with_the_account(self):
        nx.save_profile(self.c, 1, {'level': 'B2'})
        r = nx.post(self.c, 1, '/api/next/prefs', {'paras': 'original'})
        self.assertEqual(r[0]['prefs'].get('paras'), 'original')
        self.assertEqual(nx.post(self.c, 1, '/api/next/prefs', {'paras': 'one-block'})[1], 400)


class PageTests(unittest.TestCase):
    def test_refresh_preserves_selection_and_ignores_stale_results(self):
        src = (SRC / '20-study.js').read_text(encoding='utf-8')
        refresh = src[src.index('  function refreshStudyCopy('):src.index('  async function study(')]
        offline = (SRC / '06-offline.js').read_text(encoding='utf-8')
        matches = offline[offline.index('  function matchesReadingKey('):offline.index('  function offAudioUrls(')]
        js = matches + refresh + """
          const saves = [], snapOwner = () => 'u1', snapMaterial = (key, m) => saves.push(m.title);
          const OFF = {has: () => true, put: (id, m) => saves.push(m.title)};
          const kept = {check_version: 'v1', questions: [{}], answers: [1], _showOriginal: true}, MAT = {p: kept};
          const fresh = {check_version: 'v1', questions: [{}], title: 'updated', original: ['One.']};
          refreshStudyCopy('p', 'url', 'u1', kept, fresh);
          MAT.p = {title: 'rewritten'};
          refreshStudyCopy('p', 'url', 'u1', kept, {title: 'late'});
          refreshStudyCopy('p', 'url', 'u2', MAT.p, {title: 'wrong account'});
          console.log(JSON.stringify([fresh._showOriginal, fresh.answers, MAT.p.title, saves]));
        """
        self.assertEqual(node(js), [True, [1], 'rewritten', ['updated', 'updated']])

    def test_playback_cursor_does_not_cross_versions(self):
        src = (SRC / '20-study.js').read_text(encoding='utf-8')
        keys = src[src.index('    const versionKey ='):src.index('    function markStep(')]
        js = keys + """
          const id = 'p', st = {showOriginal: false};
          const m = {original: ['original'], sentences: ['rewrite'], variant: {level: 'C1'}};
          const out = [versionKey(), lines()];
          st.showOriginal = true; out.push(versionKey(), lines());
          st.showOriginal = false; m.variant.level = 'B2'; out.push(versionKey());
          console.log(JSON.stringify(out));
        """
        self.assertEqual(node(js), ['p:variant:C1', ['rewrite'], 'p', ['original'], 'p:variant:B2'])

    def test_switch_and_what_is_shown(self):
        js = ('let kept = null; const PREF_IO = {paras: {get: () => kept, put: v => { kept = v === "original" ? v : null; }}};'
              'const prefSave = () => {}, toast = () => {};'
              + (SRC / '29-paras.js').read_text(encoding='utf-8') +
              'const m = {paras: [2], breaks: [1, 2], auto_paras: [4, 7]}, out = [];'
              'out.push(textParas(m), textBreaks(m), parasSwitch(m, true), parasSwitch(m, false), parasSwitch({auto_paras: []}, true));'
              'kept = "original"; out.push(textParas(m), textBreaks(m), parasSwitch(m, true));'
              'console.log(JSON.stringify(out));')
        a_paras, a_breaks, sw, sw_variant, sw_none, o_paras, o_breaks, sw_orig = node(js)
        self.assertEqual((a_paras, a_breaks), ([2, 4, 7], [1, 2, 4, 7]))
        self.assertIn('按原文显示', sw); self.assertEqual((sw_variant, sw_none), ('', ''))
        self.assertEqual((o_paras, o_breaks), ([2], [1, 2]))  # 按原文显示: the text's own format only
        self.assertIn('自动分段', sw_orig)

    def test_pages_use_it(self):
        read = (SRC / '22-study-read.js').read_text(encoding='utf-8')
        self.assertIn('textBreaks(orig ? m : m.variant).includes(i)', read); self.assertIn('textParas(orig ? m : m.variant).includes(i)', read)
        self.assertIn('bindParasSwitch(pane, read)', read)
        self.assertIn('bindParasSwitch(pane, paraSwitch)', (SRC / '21-study-listen.js').read_text(encoding='utf-8'))
        self.assertIn("paras: { get:", (SRC / '07-prefs.js').read_text(encoding='utf-8'))
        en = ''.join(f.read_text(encoding='utf-8') for f in SRC.glob('01-en-*.js'))
        for zh in ('按原文显示', '自动分段', '按原文显示（一整段）', '已自动分段'):
            self.assertIn(f"'{zh}':", en, zh)


if __name__ == '__main__':
    unittest.main()
