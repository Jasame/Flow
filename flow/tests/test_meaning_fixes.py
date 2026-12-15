"""corpus_data/meaning-fixes.json: the senses reviewed by hand that override ECDICT on word cards and in look-ups."""
import json, re, shutil, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import next_service as nx, vocab_service as vs

FIXES = json.loads((ROOT / 'corpus_data' / 'meaning-fixes.json').read_text(encoding='utf-8'))['words']
POS = {'n', 'v', 'vt', 'vi', 'adj', 'adv', 'prep', 'conj', 'pron', 'int', 'interj', 'num', 'art', 'aux', 'abbr'}
# one 「；」 part: a part of speech and its senses ("v. 意思是, 意味着"), or a note in full-width brackets first
# ("（find 的过去式）", "（minutes）会议记录"); the card shows each part on its own line
PART = re.compile(r'^(?:([a-z]+)\. (\S.*)|（[^（）]+）.*)$')


class MeaningFixFormatTests(unittest.TestCase):
    def test_every_fix_is_a_dictionary_word(self):
        d = nx.dictionary()
        self.assertEqual([w for w in FIXES if w not in d], [])

    def test_every_fix_is_shown(self):
        """dictionary-flow.json is built with the fixes (tools/build_dictionary.py), so the card shows exactly them."""
        d = nx.dictionary()
        self.assertEqual([w for w, m in FIXES.items() if d[w]['meaning'] != m], [])

    def test_every_fix_has_parts_of_speech_and_clean_text(self):
        bad = []
        for w, m in FIXES.items():
            parts = [PART.match(p) for p in m.split('；')]
            tags = [p.group(1) for p in parts if p and p.group(1)]
            ok = all(parts) and bool(tags) and all(t in POS for t in tags)
            # no ASCII ';' (the card breaks the line there too), no stray \r, backslashes, domain tags or ASCII brackets
            ok = ok and not re.search(r'[;\r\n\t\\\[\]【】()]', m) and m.count('（') == m.count('）')
            ok = ok and not re.search(r',(?! )|, ,|，，|,$', m) and len(m) <= 160
            if not ok:
                bad.append((w, m))
        self.assertEqual(bad, [])

    def test_no_sense_repeats_within_a_part(self):
        bad = []
        for w, m in FIXES.items():
            for p in m.split('；'):
                senses = [s.strip() for s in re.sub(r'^[a-z]+\. ', '', p).split(', ') if s.strip()]
                if len(senses) != len(set(senses)):
                    bad.append((w, p))
        self.assertEqual(bad, [])


class KnownBadMeaningTests(unittest.TestCase):
    """Common words whose ECDICT entry put a rare, technical or wrong sense first (before→after in the notes)."""

    def meaning(self, word):
        return nx.dictionary()[word]['meaning']

    def test_main_sense_and_part_of_speech_come_first(self):
        for word, start in {
            'start': 'v. 开始',      # was n. 惊起
            'keep': 'v. 保持',       # was n. 生计
            'must': 'aux. 必须',     # was n. 必须, 未发酵葡萄汁
            'kill': 'v. 杀死',       # was n. 杀, 杀戮, 小河
            'lot': 'n. 许多',        # was n. 运气, 签, 抽签
            'natural': 'adj. 自然的',  # was n. 白痴
            'hardly': 'adv. 几乎不',  # was adv. 刚刚
            'mere': 'adj. 仅仅的',    # was n. 小湖, 池塘
            'tidy': 'adj. 整洁的',    # was n. 椅子的背罩
            'sorry': 'adj. 抱歉的',   # 抱歉 was missing
            'customer': 'n. 顾客',    # was n. 消费者
            'implement': 'v. 实施',   # was n. 工具
            'sink': 'v. 下沉',        # was n. 藏垢的场所
        }.items():
            self.assertTrue(self.meaning(word).startswith(start), (word, self.meaning(word)))

    def test_computing_junk_and_domain_tags_are_gone(self):
        for word, junk in {'choice': '批处理', 'cat': '计算机', 'aim': '异步接口', 'sort': '标准输出', 'exit': '命令处理器',
                           'online': '[计]', 'leader': '前导字符', 'handle': '句柄', 'form': '表单', 'stale': '尿', 'mute': '排泄'}.items():
            self.assertNotIn(junk, self.meaning(word), word)

    def test_greetings_and_business_words_show_their_main_sense(self):
        for word, start in {'hi': 'int. 你好',             # was interj. 喂
                            'toilet': 'n. 厕所',            # was n. 厕所, 梳妆；vi. 梳妆
                            'equity': 'n. 股本, 股权',      # was n. 公平, 公正 (商务英语 shows it)
                            'dividend': 'n. 股息, 红利',    # was n. 被除数, 股利
                            'portfolio': 'n. 投资组合, 作品集',  # was n. 皮包
                            'sponsorship': 'n. 赞助'}.items():  # was n. 发起, …, 教父的地位
            self.assertTrue(self.meaning(word).startswith(start), (word, self.meaning(word)))
        self.assertNotIn('梳妆', self.meaning('toilet')); self.assertNotIn('教父', self.meaning('sponsorship'))

    def test_picture_words_lead_with_the_everyday_sense(self):
        for word, start in {'kettle': 'n. 水壶',      # was n. 茶壶, 罐 (a kettle boils water; a teapot is teapot)
                            'puddle': 'n. 水坑',      # was n. 小池
                            'faucet': 'n. 水龙头',    # was n. 龙头 (dragon head / leader)
                            'wallet': 'n. 钱包',      # was n. 皮夹
                            'elephant': 'n. 大象',    # was n. 象
                            'ladder': 'n. 梯子',      # was n. 梯
                            'curly': 'adj. 卷曲的',   # was adj. 拳曲的
                            'tow': 'v. 拖',           # was n. 拖, 拖绳 first
                            'yawn': 'v. 打哈欠'}.items():  # was n. 哈欠 first
            self.assertTrue(self.meaning(word).startswith(start), (word, self.meaning(word)))
        self.assertNotIn('茶壶', self.meaning('kettle')); self.assertNotIn('小池', self.meaning('puddle'))

    def test_flagged_common_words_lead_with_the_main_sense(self):
        for word, start in {'a': 'art. 一个',          # was 第一个字母 A + computing abbreviations
                            'actor': 'n. 演员',        # was n. 男演员
                            'teen': 'n. 青少年',       # was n. 愤怒, 悲哀
                            'counter': 'n. 柜台',      # was n. 计算器 first
                            'scary': 'adj. 可怕的',    # was adj. 容易受惊的
                            'monitor': 'n. 显示器',    # 显示器 was missing
                            'mall': 'n. 购物中心',     # was n. 林荫路
                            'pm': 'abbr. 下午',        # was 出纳员, 军需官
                            'ms': 'abbr. 女士',        # was 美国微软公司
                            'medication': 'n. 药物',   # 药物 was missing
                            'running': 'n. 跑步'}.items():  # 跑步 was missing
            self.assertTrue(self.meaning(word).startswith(start), (word, self.meaning(word)))
        self.assertNotIn('累加器', self.meaning('a'))

    def test_true_false_rows_are_not_words(self):
        d = nx.dictionary()
        self.assertNotIn('1', d)
        self.assertNotIn('0', d)
        self.assertTrue(all(k[:1].isalpha() for k in d), [k for k in d if not k[:1].isalpha()][:5])

    def test_inflection_notes_read_as_notes(self):
        self.assertIn('（lose 的过去式和过去分词）', self.meaning('lost'))
        self.assertIn('（drink 的过去分词）', self.meaning('drunk'))  # ECDICT: drink的过去式

    def test_look_up_and_brief_meaning_use_the_fix(self):
        self.assertEqual(vs.brief_meaning(nx.lookup('started')['meaning']), 'v. 开始, 启动, 出发')
        self.assertTrue(nx.lookup('hardly')['meaning'].startswith('adv. 几乎不'))


class HeadwordAndPhoneticTests(unittest.TestCase):
    """ECDICT's misspelt headwords fold into the right spelling, ^ reads as ɡ, and -ing words are said with -ing."""

    def test_misspelt_headwords_and_broken_transcriptions(self):
        import vocab_service as vs
        d = nx.dictionary()
        self.assertNotIn('reservior', d); self.assertIn('cet4', d['reservoir']['tags'])  # 四级 has the right spelling
        self.assertIn('reservoir', {w for _, w in vs.book_words()['cet4']})
        self.assertNotIn('saut', d); self.assertIn('sauté', d['saute']['meaning'])
        self.assertFalse([w for w, e in d.items() if '^' in (e.get('phonetic') or '')])
        for w in ('changing', 'buying', 'generating', 'spraying'):
            self.assertIn('ɪŋ', d[w]['phonetic'], w)


class BritishPhoneticsTests(unittest.TestCase):
    """The transcriptions are British: the pages mark them 「英」 when an American voice reads (phHTML, 00-head.js)."""

    def setUp(self):
        tool = ROOT.parent / 'tools' / 'audit_phonetics.py'
        if not tool.exists():
            self.skipTest('tools/ is not part of this checkout')
        sys.path.insert(0, str(tool.parent))
        import audit_phonetics
        self.audit = audit_phonetics

    def test_none_is_american(self):
        """A new word with an American transcription the check can see fails here (what it cannot see: the notes in the tool).
        Write the British one into "phonetics" (meaning-fixes.json)."""
        self.assertEqual(self.audit.audit(nx.dictionary()), {})

    def test_the_words_that_read_wrongly(self):
        d = nx.dictionary()
        for w, p in {'aids': 'eɪdz', 'arrange': 'əˈreɪndʒ', 'folded': 'ˈfəʊldɪd', 'displaced': 'dɪsˈpleɪst', 'seal': 'siːl', 'walking': 'ˈwɔːkɪŋ',
                     'cooling': 'ˈkuːlɪŋ', 'sharing': 'ˈʃeərɪŋ', 'first-class': 'ˌfɜːstˈklɑːs', 'lowering': 'ˈlaʊərɪŋ', 'apr': 'ˈeɪprəl', 'ad': 'æd', 'hated': 'ˈheɪtɪd',
                     'used': 'juːzd; (for used to) juːst', 'motorbike': 'ˈməʊtəbaɪk', 'plait': 'plæt', 'nowhere': 'ˈnəʊweə'}.items():
            self.assertEqual(d[w]['phonetic'], f'[{p}]', w)
        for w in self.audit.REVIEWED:
            self.assertIn(w, d)

    def test_the_check_sees_american_letters_and_leaves_british_ones(self):
        """What the reference list had before, put back one at a time; and the ways British ones are written here."""
        d = nx.dictionary()
        ec = json.loads((ROOT / 'corpus_data' / 'ecdict-flow.json').read_text(encoding='utf-8'))['words']
        seen = lambda w, p: bool(self.audit.american(w, p, d, ec))
        for w, p in {'aids': 'edz', 'folded': 'fold', 'fiber': 'ˈfaɪbɚ', 'mentor': 'ˈmɛntɔr', 'doc': 'dɑk', 'seal': 'sil', 'competing': 'kəmˈpitɪŋ',
                     'walking': 'ˈwɔkɪŋ', 'cooling': 'ˈkʊlɪŋ', 'first-class': 'ˌfɜːstˈklæs', 'resident': 'ˈrɛzɪdənt', 'irrigation': 'ˌɪrɪˈɡeʃn',
                     'conservatively': 'kənˈsəvətɪvli', 'songwriting': 'ˈsɔŋraɪtɪŋ', 'going': 'ˈɡoɪŋ', 'nowhere': 'ˈnəʊhweə',
                     # ordinary IPA, not Kenyon and Knott's letters
                     'class': 'klæs', 'passerby': 'ˌpæsəˈbaɪ', 'hot': 'hɑːt', 'dog': 'dɔːɡ', 'cross-section': 'ˌkrɔːsˈsekʃn', 'water': 'ˈwɑːtə',
                     'watertight': 'ˈwɒtətaɪt', 'new': 'nuː', 'current': 'ˈkɜːrənt', 'hostile': 'ˈhɒstl', 'secretary': 'ˈsekrəteri',
                     'matrimony': 'ˈmætrɪməʊni', 'generalization': 'ˌdʒenrələˈzeɪʃn', 'schedule': 'ˈskedʒuːl', 'tomato': 'təˈmeɪtəʊ'}.items():
            self.assertTrue(seen(w, f'[{p}]'), w)
        for w, p in {'city': 'ˈsiti', 'organise': 'ˈɒːgənaiz', 'worthy': 'ˈwəːði', 'humane': 'hjʊˈmeɪn', 'other': 'ˈʌðə(r)', 'plastic': 'ˈplæstɪk',
                     'twenty-six': 'ˌtwentiˈsɪks', 'reject': '(for v.) rɪˈdʒekt; (for n.) ˈriːdʒekt'}.items():
            self.assertFalse(seen(w, f'[{p}]'), w)


class PhoneticMarkTests(unittest.TestCase):
    """「英」 before a transcription while an American voice reads; none with a British voice (data-ph on <html>)."""
    SRC = ROOT / 'public' / 'src' / 'next'

    def setUp(self):
        if not self.SRC.exists():
            self.skipTest('the source parts are not part of this checkout')

    def read(self, name):
        return (self.SRC / name).read_text(encoding='utf-8')

    def test_every_page_that_shows_one_marks_it(self):
        shown = {p.name for p in self.SRC.glob('*.js') if re.search(r'\.phonetic\b', p.read_text(encoding='utf-8'))}
        self.assertEqual(shown, {'21-study-listen.js', '30-lookup.js', '42-exam.js', '50-words.js', '51-lookup.js', '60-review.js', '72-sounds.js'})
        for name in shown:
            self.assertNotRegex(self.read(name), r'esc\([^()]*\bphonetic\b', name)  # none drawn without the mark
            self.assertRegex(self.read(name), r'phHTML\(|wordHead\(', name)
        head = re.search(r'function wordHead\(.*?\n  \}', self.read('50-words.js'), re.S).group(0)
        self.assertIn('${phHTML(phonetic)}', head)  # the word card's and the look-up sheet's

    def test_the_mark_follows_the_voice(self):
        for name in ('01-audio-offline.js', '02-shell.js'):  # chosen here, and the account's arriving with the home page
            js = self.read(name)
            self.assertEqual(len(re.findall(r'S\.voice = ', js)), len(re.findall(r'S\.voice = [^\n]*markVoice\(\)', js)), name)
        self.assertIn('[data-ph=uk] .ph-tag{display:none}', self.read('30-words.css'))

    @unittest.skipUnless(shutil.which('node'), 'no node')
    def test_what_is_drawn(self):
        fn = re.search(r"  const markVoice = .*?\n  function phHTML\(p\) \{.*?\n  \}\n", self.read('00-head.js'), re.S).group(0)
        js = """let EN = false; const zhEn = (zh, en) => EN ? en : zh, esc = s => String(s).replace(/</g, '&lt;'), at = {}, S = { voice: 'us-f' };
          const document = { documentElement: { setAttribute: (k, v) => { at[k] = v; } } };
          """ + fn + """const out = [at['data-ph'], phHTML('[ˈwɔːtə]'), phHTML(''), phHTML(null), phHTML('<b>')]; S.voice = 'uk-m'; markVoice(); EN = true;
          console.log(JSON.stringify(out.concat(at['data-ph'], phHTML('[kɑː]'))));"""
        out = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
        mark = lambda sign, said, p: (f'<span class="ph-uk"><span class="ph-tag" role="img" aria-label="{said}">{sign}</span>'
                                      f'<span class="ph-ipa" lang="en">{p}</span></span>')
        self.assertNotIn("'data-voice'", fn)  # a page-wide one would make every tap a change of voice (06-offline.js, closest)
        self.assertEqual(out, ['us', mark('英', '英式音标', '[ˈwɔːtə]'), '', '', mark('英', '英式音标', '&lt;b>'),
                               'uk', mark('UK', 'British pronunciation', '[kɑː]')])


class StudyBookAuditTests(unittest.TestCase):
    """tools/audit_meanings.py: no mechanical problem left in the books learners study most."""

    def test_no_artefacts_tags_or_missing_parts_of_speech(self):
        tool = ROOT.parent / 'tools' / 'audit_meanings.py'
        if not tool.exists():
            self.skipTest('tools/ is not part of this checkout')
        sys.path.insert(0, str(tool.parent))
        import audit_meanings
        left = [(w, sorted(c & {'artefact', 'domain-tag', 'no-pos'}), m) for _, w, m, _, c, _ in audit_meanings.audit()
                if c & {'artefact', 'domain-tag', 'no-pos'}]
        self.assertEqual(left, [])


if __name__ == '__main__':
    unittest.main()
