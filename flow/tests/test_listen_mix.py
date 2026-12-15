"""随身听 (listen_mix): a lesson plan becomes one MP4 of copied AAC frames with silence between, and its chapters; the
file is the learner's own; the plan is fixed for the day; what was heard is worked out from the stretches played."""
import json, os, sys, tempfile, threading, time, types, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, vocab_service as vs, word_clip, listen_mix as lm, tts_service as tts  # noqa: E402
import db_seed

# a recording's frames: each one tells where it came from, so a cut can be checked frame by frame
def frame(tag, k):
    return bytes([0x20 | tag, k % 256, k // 256]) + b'\x55' * 6


def recording(path, tag, count):
    frames = [frame(tag, k) for k in range(count)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(lm.mp4(frames))
    return frames


FPS = lm.RATE / lm.FRAME  # frames a second (23.4375)
PLAN = {'lesson': '2026-12-01-10-abcd1234', 'minutes': 10, 'words': 2, 'seconds': 60, 'left_out': [],
        'segments': [{'kind': 'words', 'title': '单词 第 1 组', 'items': [
                          {'card': 0, 'text': 'apple', 'zh': '苹果', 'pause': 3, 'example': {'text': 'One.', 'pack': 'campus-a2', 'i': 1, 'audio': 1}},
                          {'card': 0, 'text': 'river', 'zh': '河流', 'pause': 2, 'example': None}]},
                     {'kind': 'review', 'title': '快过 第 1 组', 'items': [
                          {'card': 0, 'text': 'apple', 'zh': '苹果', 'pause': 3}, {'card': 0, 'text': 'river', 'zh': '河流', 'pause': 3}]},
                     {'kind': 'someday', 'title': '以后的一种', 'items': []}]}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        audio = root / 'audio'
        self.patches = [patch.object(app, 'DB', root / 't.db'), patch.object(app, 'DATA', root / 'data'),
                        patch.object(nx, 'AUDIO_DIR', audio), patch.object(vs, 'WORD_AUDIO_DIR', audio / 'words'),
                        patch.dict(os.environ, {'FLOW_CHANNEL': 'beta', 'FLOW_COOKIE_SECURE': '0', 'FLOW_MEDIA_BASE': ''})]
        for p in self.patches:
            p.start()
        nx.phase1_use('')
        vs._WA.update(mtime=None, index={})
        # a word sprite: apple at 1.0–1.5 s, river at 2.0–2.6 s
        self.sprite = recording(audio / 'words' / 'us' / 'w001.m4a', 1, 100)
        (audio / 'words' / 'index.json').write_text(json.dumps({'us': {'apple': ['w001', 1.0, 1.5], 'river': ['w001', 2.0, 2.6]}}))
        # a narration: sentence 1 at 2.0–3.0 s
        self.story = recording(audio / 'us-f' / 'campus-a2.m4a', 2, 120)
        (audio / 'us-f' / 'campus-a2.json').write_text(json.dumps({'v': 1, 'sentences': [{'s': 0, 'e': 1.8}, {'s': 2.0, 'e': 3.0}]}))
        (audio / 'index.json').write_text(json.dumps({'campus-a2': ['us-f']}))
        db_seed.init()
        self.c = app.db()
        for n in ('lin', 'mei'):
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', (n, 'h'))
        for uid in (1, 2):
            for w in ('apple', 'river'):
                self.c.execute("INSERT INTO next_cards(user_id,kind,text,norm,state,created,due) VALUES(?,?,?,?,?,?,?)", (uid, 'word', w, w, 'new', 0, 0))
        self.c.commit()
        self.cards = {r['norm']: r['id'] for r in self.c.execute('SELECT id, norm FROM next_cards WHERE user_id=1')}
        self.plan = json.loads(json.dumps(PLAN))
        for seg in self.plan['segments']:
            for it in seg['items']:
                it['card'] = self.cards[it['text']]

    def tearDown(self):
        self.c.close()
        for p in reversed(self.patches):
            p.stop()
        lm._MAKING.clear()
        self.tmp.cleanup()

    def voiced(self, *texts, voice=lm.ZH_VOICE):
        """The server voice's AAC for these texts, as make_tts leaves it."""
        for t in texts:
            f = lm.tts_file(tts.norm(t), voice)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b''.join(word_clip._adts(frame(3, k), lm.AOT, lm.SFI, lm.CHANNELS) for k in range(5)))


class FileTests(Case):
    def test_mp4_holds_the_frames_exactly_with_a_label(self):
        frames = [frame(4, k) for k in range(130)]  # chunks of 48: 48 + 48 + 34
        f = self.root / 'x.m4a'
        f.write_bytes(lm.mp4(frames, b'{"Label":"1"}'))
        buf, scale, offsets, sizes, starts, durs, prime, aot, sfi, ch = word_clip._tables(str(f), 1)
        self.assertEqual((scale, aot, sfi, ch, prime), (24000, 2, 6, 1, 0))
        self.assertEqual([buf[o:o + s] for o, s in zip(offsets, sizes)], frames)
        self.assertEqual(set(durs), {1024})
        self.assertIn(b'AIGC', buf[:buf.index(b'mdat')])
        self.assertLess(buf.index(b'moov'), buf.index(b'mdat'))  # moov first: plays before it is all downloaded

    def test_a_cut_keeps_a_little_quiet_around_the_word(self):
        got = lm.cut(self.root / 'audio' / 'words' / 'us' / 'w001.m4a', 1.0, 1.5)
        first, last = int((1.0 - lm.PAD) * FPS), int((1.5 + lm.TAIL) * FPS)
        self.assertEqual(got, self.sprite[first:last + 1])

    def test_adts_round_trip_and_a_wrong_format_is_refused(self):
        frames = [frame(5, k) for k in range(4)]
        data = b''.join(word_clip._adts(x, 2, 6, 1) for x in frames)
        self.assertEqual(lm.adts_frames(data), frames)
        with self.assertRaises(lm.Missing):
            lm.adts_frames(b''.join(word_clip._adts(x, 2, 3, 2) for x in frames))  # 48 kHz stereo
        with self.assertRaises(lm.Missing):
            lm.adts_frames(b'ID3' + b'\0' * 20)

    def test_silence_is_the_silent_frame(self):
        self.assertEqual(lm.silence(1.0), [lm.SILENT] * 23)
        self.assertEqual(lm.silence(0), [])


class LessonTests(Case):
    def test_chapters_follow_the_plan_and_tile_the_file(self):
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        out = lm.build(self.c, 1, self.plan, 'us-f')
        self.assertEqual([ch['kind'] for ch in out['chapters']], ['intro', 'words', 'review'])  # an unknown kind is skipped
        self.assertEqual(out['words'], 2)
        self.assertRegex(out['audio'], r'^/audio/listen/[0-9a-f]{32}\.m4a$')
        f = lm.audio_file(1, out['audio'].rsplit('/', 1)[1])
        n = len(word_clip._tables(str(f), 1)[3])
        self.assertAlmostEqual(out['duration'], lm.seconds(n), places=2)
        words = out['chapters'][1]
        self.assertEqual([i['word'] for i in words['items']], ['apple', 'river'])
        self.assertEqual(words['items'][0]['card'], self.cards['apple'])
        for ch in out['chapters']:
            for it in ch['items']:
                self.assertTrue(ch['start'] <= it['start'] < it['end'] <= ch['end'])
        self.assertEqual(out['chapters'][-1]['end'], out['duration'])
        # apple's script: word, 0.6 s, word, 3 s to recall, 中文, 0.5 s, the narrated example, 0.5 s, word, 1 s
        w = len(lm.cut(self.root / 'audio' / 'words' / 'us' / 'w001.m4a', 1.0, 1.5))
        ex = len(lm.sentence_frames('us-f', 'campus-a2', 1))
        want = 3 * w + 5 + ex + sum(len(lm.silence(s)) for s in (0.6, 3, 0.5, 0.5, 1.0))
        self.assertAlmostEqual(words['items'][0]['end'] - words['items'][0]['start'], lm.seconds(want), places=2)

    def test_no_lesson_without_its_spoken_ai_notice(self):
        self.voiced('苹果', '河流')
        with self.assertRaises(lm.Missing):
            lm.build(self.c, 1, self.plan, 'us-f')

    def test_a_missing_example_leaves_the_word_in(self):
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        self.plan['segments'][0]['items'][0]['example'] = {'text': 'One.', 'pack': 'campus-zz', 'i': 9, 'audio': 1}
        out = lm.build(self.c, 1, self.plan, 'us-f')
        self.assertEqual([i['word'] for i in out['chapters'][1]['items']], ['apple', 'river'])
        self.assertEqual(out['left_out'], [])
        self.assertEqual(out['chapters'][1]['items'][0]['zh'], '苹果')

    def test_a_voice_tts_does_not_have_is_never_paid_for(self):
        with patch.object(tts, 'ensure') as ensure:
            with self.assertRaises(lm.Missing):
                lm.make_tts(self.c, 1, '苹果', 'zh-nobody')
            ensure.assert_not_called()

    def test_a_word_without_its_chinese_is_left_out_everywhere(self):
        self.voiced(lm.AI_NOTE, '苹果')
        out = lm.build(self.c, 1, self.plan, 'us-f')
        self.assertEqual({i['word'] for ch in out['chapters'] for i in ch['items']}, {'apple'})
        self.assertEqual(out['left_out'], [{'card': self.cards['river'], 'text': 'river', 'why': 'no_zh'}])

    def test_the_same_plan_makes_the_same_file(self):
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        a, b = lm.build(self.c, 1, self.plan, 'us-f'), lm.build(self.c, 1, self.plan, 'us-f')
        self.assertEqual(a['audio'], b['audio'])
        self.assertEqual(len(list(lm.folder(1).glob('*.m4a'))), 1)

    def test_lines_take_a_voice_each(self):
        self.voiced('Hello there.', voice='us-m'); self.voiced('你好。')
        atoms = lm.KINDS['lines'](self.c, 1, {'items': [{'text': 'Hello there.', 'voice': 'us-m', 'speaker': 'A'},
                                                          {'text': '你好。', 'voice': 'zh-xc', 'speaker': '小贴士'}]}, 'us-f')
        self.assertEqual([a[1][0] for a in atoms], [('tts', 'Hello there.', 'us-m'), ('tts', '你好。', 'zh-xc')])
        frames, chapters, left = lm.render([({'kind': 'lines', 'title': '对话'}, atoms)], 'us-f')
        self.assertEqual([i['speaker'] for i in chapters[0]['items']], ['A', '小贴士'])

    def test_listening_slow_first_then_as_written(self):
        slow = recording(self.root / 'audio' / 's075' / 'us-f' / 'campus-a2.m4a', 6, 160)
        (self.root / 'audio' / 's075' / 'us-f' / 'campus-a2.json').write_text(json.dumps({'sentences': [{'s': 0, 'e': 2.5}, {'s': 3.0, 'e': 4.5}]}))
        (self.root / 'audio' / 'index-slow.json').write_text(json.dumps({'campus-a2': {'s075': ['us-f']}}))
        entries = lm.KINDS['listen'](self.c, 1, {'pack': 'campus-a2', 'speed': [0.75, 1, 0.6]}, 'us-f')  # no 0.6 here
        self.assertEqual([(e['i'], e['speed']) for e, _ in entries], [(0, 0.75), (1, 0.75), (0, 1), (1, 1)])
        frames, chapters, left = lm.render([({'kind': 'listen', 'title': '精听'}, entries)], 'us-f')
        self.assertEqual(frames[:len(lm.cut(self.root / 'audio' / 's075' / 'us-f' / 'campus-a2.m4a', 0, 2.5, 0.1, 0.15))],
                         lm.cut(self.root / 'audio' / 's075' / 'us-f' / 'campus-a2.m4a', 0, 2.5, 0.1, 0.15))
        self.assertTrue(frames[0] in slow)

    def test_a_word_in_its_own_voice(self):
        uk = recording(self.root / 'audio' / 'words' / 'uk' / 'w001.m4a', 7, 100)
        idx = json.loads((self.root / 'audio' / 'words' / 'index.json').read_text())
        idx['uk'] = {'apple': ['w001', 1.0, 1.5]}
        (self.root / 'audio' / 'words' / 'index.json').write_text(json.dumps(idx))
        vs._WA.update(mtime=None, index={})
        entries = lm.KINDS['review'](self.c, 1, {'items': [{'card': self.cards['apple'], 'text': 'apple', 'zh': '苹果', 'voice': 'uk-f'}]}, 'us-f')
        self.assertEqual(entries[0][1][0], ('word', 'apple', 'uk-f'))
        self.assertEqual(lm.word_frames('apple', 'uk-f')[0], uk[int((1.0 - lm.PAD) * FPS)])

    def test_what_was_heard_from_the_stretches_played(self):
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        out = lm.build(self.c, 1, self.plan, 'us-f')
        (lm.folder(1) / f"lesson-{out['lesson']}.json").write_text(json.dumps(out))
        apple = [i for ch in out['chapters'] for i in ch['items'] if i.get('word') == 'apple']
        a0, a1 = apple[0], apple[1]
        played = [[a0['start'], a0['end']], [a1['start'], a1['start'] + 0.1]]
        got = lm.heard(self.c, 1, out['lesson'], played)
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]['kind'], got[0]['card'], got[0]['count']), ('words', self.cards['apple'], 1))
        self.assertIsInstance(got[0]['seconds'], int)
        # sent again with overlaps (offline resend, a jump back): the same answer, nothing counted twice
        again = played + [[a0['start'] + 1, a0['end']], [a0['start'], a0['start'] + 2]]
        self.assertEqual(lm.heard(self.c, 1, out['lesson'], again), got)
        self.assertIsNone(lm.heard(self.c, 2, out['lesson'], played))  # another learner has no such lesson
        self.assertIsNone(lm.heard(self.c, 1, '../x', played))
        self.assertIsNone(lm.heard(self.c, 1, 'today-10', played))  # the day's pin is not a lesson

    def test_deleting_the_account_takes_the_lessons(self):
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        lm.build(self.c, 1, self.plan, 'us-f')
        self.assertTrue(lm.folder(1).is_dir())
        lm.forget(1)
        self.assertFalse(lm.folder(1).exists())

    def test_old_lessons_are_pruned(self):
        old = lm.folder(1) / ('a' * 32 + '.m4a')
        old.parent.mkdir(parents=True)
        old.write_bytes(b'x')
        os.utime(old, (time.time() - 4 * 86400,) * 2)
        lm.prune(1)
        self.assertFalse(old.exists())


class SessionTests(Case):
    def setUp(self):
        super().setUp()
        self.calls = []
        fake = types.ModuleType('listen_words')
        fake.plan = lambda c, uid, minutes: (self.calls.append(minutes), json.loads(json.dumps(self.plan)))[1]
        self.patches.append(patch.dict(sys.modules, {'listen_words': fake}))
        self.patches[-1].start()

    def test_off_outside_the_beta(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            nx.phase1_use('')
            self.assertEqual(lm.session(self.c, 1, {'minutes': ['10']}), nx.PHASE1_OFF)

    def test_signed_in_and_ten_or_twenty(self):
        self.assertEqual(lm.session(self.c, None, {})[1], 401)
        self.assertEqual(lm.session(self.c, 1, {'minutes': ['15']})[1], 400)

    def test_preparing_while_the_chinese_is_made_then_the_lesson_all_day(self):
        made = []

        def make(c, who, text, voice):
            made.append(text); self.voiced(text, voice=voice)
        with patch.object(lm, 'make_tts', make), patch.object(tts, 'CONNECT', app.db):
            body, st = lm.session(self.c, 1, {'minutes': ['10']}, wait=True)
            self.assertEqual((st, body['status'], body['total']), (202, 'preparing', 3))
            body, st = lm.session(self.c, 1, {'minutes': ['10']})
        self.assertEqual(st, 200)
        self.assertEqual(sorted(made), sorted([lm.AI_NOTE, '苹果', '河流']))
        again, _ = lm.session(self.c, 1, {'minutes': ['10']})
        self.assertEqual(again, body)
        self.assertEqual(self.calls, [10])  # planned once: the lesson is fixed for the day
        lm.session(self.c, 1, {'minutes': ['10'], 'next': ['1']})
        self.assertEqual(self.calls, [10, 10])

    def test_a_piece_that_failed_is_tried_again_later_not_kept_for_the_day(self):
        def make(c, who, text, voice):
            if text == '河流':
                raise RuntimeError('gateway hiccup')  # not a Missing: still only this piece
            self.voiced(text, voice=voice)
        with patch.object(lm, 'make_tts', make), patch.object(tts, 'CONNECT', app.db):
            body, st = lm.session(self.c, 1, {'minutes': ['10'], 'next': ['1']}, wait=True)
            self.assertEqual((st, body['again']), (202, '/api/next/listen-session?minutes=10'))
            body, st = lm.session(self.c, 1, {'minutes': ['10']})
            self.assertEqual(st, 200)
            self.assertEqual([x['why'] for x in body['left_out']], ['no_zh'])
            self.assertNotIn('out', json.loads(lm._pin(1, 10).read_text()))  # not fixed for the day
            key = (1, self.plan['lesson'])
            lm._MAKING[key]['at'] -= lm.RETRY + 1
            self.assertEqual(lm.session(self.c, 1, {'minutes': ['10']}, wait=True)[1], 202)  # tried again

    def test_without_the_chinese_voice_no_lesson_and_nothing_paid(self):
        with patch.object(tts, 'CONNECT', app.db), patch.object(tts, 'ensure') as ensure, \
                patch.object(tts, 'ZH_VOICES', {}, create=True):
            self.assertEqual(lm.session(self.c, 1, {'minutes': ['10']}, wait=True)[1], 202)
            body, st = lm.session(self.c, 1, {'minutes': ['10']})
        self.assertEqual((st, body['code']), (503, 'voice'))
        ensure.assert_not_called()

    def test_no_words_no_lesson(self):
        self.plan['segments'] = []
        body, st = lm.session(self.c, 1, {'minutes': ['10']})
        self.assertEqual((st, body['lesson'], body['why']), (200, None, 'no_words'))


class ReciteTests(Case):
    """背课文 in a lesson: the learner's built-in text, the paragraph that needs work, at its level's listening form."""

    def setUp(self):
        super().setUp()
        import recite
        self.recite = recite
        # campus-a2's narration: 8 sentences of 1.5 s, 0.5 s apart, each word 0.25 s
        self.story = recording(self.root / 'audio' / 'us-f' / 'campus-a2.m4a', 2, 400)
        body = json.loads(self.c.execute("SELECT content FROM lab_packs WHERE id='campus-a2'").fetchone()[0])['body']
        self.sents = nx.sentences(body)
        timings = [{'s': 2.0 * k, 'e': 2.0 * k + 1.5, 'w': [[0, 2.0 * k + 0.25 * w, 2.0 * k + 0.25 * (w + 1)] for w in range(6)]}
                   for k in range(len(self.sents))]
        (self.root / 'audio' / 'us-f' / 'campus-a2.json').write_text(json.dumps({'sentences': timings}))

    def segment(self, mode, idx=(0, 1)):
        return {'kind': 'recite', 'pack': 'campus-a2', 'mode': mode, 'sentences': [{'i': i, 'text': self.sents[i]} for i in idx]}

    def test_the_four_forms(self):
        kinds = lambda mode: [[a[0] for a in atoms] for _, atoms in lm.KINDS['recite'](self.c, 1, self.segment(mode), 'us-f')]
        self.assertEqual(kinds('listen'), [['sentence', 'silence']] * 2)
        self.assertEqual(kinds('shadow'), [['sentence', 'silence']] * 2)
        self.assertEqual(kinds('next'), [['opt', 'sentence', 'silence']] * 2)
        self.assertEqual(kinds('full'), [['silence']] + [['sentence', 'silence']] * 2)
        shadow = lm.KINDS['recite'](self.c, 1, self.segment('shadow'), 'us-f')
        self.assertEqual(shadow[0][1][1], ('silence', lm.room(self.sents[0])))
        n = len(self.recite.words(self.sents[0]))
        self.assertAlmostEqual(lm.room(self.sents[0]), round(n / 130 * 60 * 1.2 + 1, 1))

    def test_next_says_only_the_first_words(self):
        first = lm.KINDS['recite'](self.c, 1, self.segment('next'), 'us-f')[0][1][0][1][0]
        self.assertEqual(first[-1], 3)  # 'Mia joins an English study group on Tuesday.': 8 words, the first 3
        got = lm.sentence_frames('us-f', 'campus-a2', 0, words=3)
        self.assertEqual(got, lm.cut(self.root / 'audio' / 'us-f' / 'campus-a2.m4a', 0.0, 0.75, 0.1, 0.08))
        whole = lm.sentence_frames('us-f', 'campus-a2', 0)
        self.assertLess(len(got), len(whole))
        frames, chapters, left = lm.render([({'kind': 'recite', 'title': '背课文'}, lm.KINDS['recite'](self.c, 1, self.segment('next'), 'us-f'))], 'us-f')
        self.assertEqual([i['text'] for i in chapters[0]['items']], self.sents[:2])

    def test_first_words_only_where_the_timings_can_be_trusted(self):
        self.assertEqual(lm.first_words('Mia joins an English study group on Tuesday.'), 3)
        self.assertEqual(lm.first_words('Each student brings a story.'), 2)
        self.assertEqual(lm.first_words('See you then.'), 0)              # too short to cut
        self.assertEqual(lm.first_words("It's 5 pm and we start."), 0)    # a number: the timings skip it
        self.assertEqual(lm.first_words('A well-known writer came to town.'), 0)  # hyphenated: split in the timings
        self.assertEqual(lm.first_words('Tom: I cannot go there now.'), 0)   # a speaker's label: left out of the timings
        self.assertEqual(lm.first_words("I can't go there with you today."), 3)

    def test_room_to_say_the_paragraph_is_not_listening_nor_a_chapter_alone(self):
        entries = lm.KINDS['recite'](self.c, 1, self.segment('full'), 'us-f')
        self.assertEqual(entries[0][0], {'gap': True})
        frames, chapters, _ = lm.render([({'kind': 'recite', 'title': 'x'}, entries)], 'us-f')
        self.assertNotIn('pack', chapters[0]['items'][0])
        broken = {**self.segment('full'), 'pack': 'campus-zz'}  # its narration cannot be played
        frames, chapters, _ = lm.render([({'kind': 'recite', 'title': 'x'}, lm.KINDS['recite'](self.c, 1, broken, 'us-f'))], 'us-f')
        self.assertEqual(chapters, [])

    def recite_row(self, levels, due=None, pack='campus-a2'):
        self.c.execute("INSERT INTO next_recite(user_id, pack, own_pack, purpose, strict, due, created) VALUES(1, ?, 0, 'speech', 'word', ?, ?)",
                       (pack, due, time.time()))
        rid = self.c.execute('SELECT MAX(id) FROM next_recite WHERE user_id=1').fetchone()[0]
        for k, lv in enumerate(levels):
            self.c.execute('INSERT INTO next_recite_paras(user_id, recite, para, level, next_day) VALUES(1, ?, ?, ?, ?)', (rid, k, lv, '2000-01-01'))
        self.c.commit()
        return rid

    def test_the_paragraph_that_needs_work_at_its_level(self):
        self.assertIsNone(lm.recite_segment(self.c, 1))  # no text being learnt
        self.recite_row([6, 2])
        seg = lm.recite_segment(self.c, 1)
        self.assertEqual((seg['para'], seg['mode'], seg['title']), (1, 'shadow', '背课文 · 第 2 段 · 跟说'))
        self.assertEqual([x['i'] for x in seg['sentences']], [3, 4, 5, 6, 7])
        self.assertIsNone(lm.recite_segment(self.c, 2))  # another learner's text is not theirs

    def test_started_due_paragraphs_before_new_ones_and_the_top_as_whole(self):
        rid = self.recite_row([3])  # paragraph 1 not started yet
        seg = lm.recite_segment(self.c, 1)
        self.assertEqual((seg['para'], seg['mode']), (0, 'next'))
        self.c.execute('UPDATE next_recite_paras SET level=6'); self.c.commit()
        self.assertEqual((lm.recite_segment(self.c, 1)['para'], lm.recite_segment(self.c, 1)['mode']), (1, 'listen'))  # the new one
        self.c.execute('INSERT INTO next_recite_paras(user_id, recite, para, level, next_day) VALUES(1, ?, 1, 6, ?)', (rid, '2000-01-01')); self.c.commit()
        self.assertEqual(lm.recite_segment(self.c, 1)['mode'], 'full')  # past every level, not yet 背过

    def test_texts_not_played(self):
        self.recite_row([2, 2], due='2000-01-01')
        self.assertIsNone(lm.recite_segment(self.c, 1))  # its day has passed: put away
        self.c.execute("UPDATE next_recite SET due=NULL, learnt=?", (time.time(),)); self.c.commit()
        self.assertIsNone(lm.recite_segment(self.c, 1))  # 背过
        self.c.execute('UPDATE next_recite SET learnt=NULL'); self.c.commit()
        self.assertIsNotNone(lm.recite_segment(self.c, 1))
        timings = json.loads((self.root / 'audio' / 'us-f' / 'campus-a2.json').read_text())
        timings['sentences'] = timings['sentences'][:5]
        (self.root / 'audio' / 'us-f' / 'campus-a2.json').write_text(json.dumps(timings))
        self.assertIsNone(lm.recite_segment(self.c, 1))  # the text changed since it was narrated

    def test_an_unnarrated_text_does_not_hide_the_narrated_one(self):
        self.recite_row([1, 1])
        self.recite_row([1, 1], pack='campus-b1')  # newer, no narration here
        self.assertEqual(lm.recite_segment(self.c, 1)['pack'], 'campus-a2')

    def test_a_lesson_ends_with_the_text_being_learnt(self):
        self.recite_row([1, 1])
        fake = types.ModuleType('listen_words')
        fake.plan = lambda c, uid, minutes: json.loads(json.dumps(self.plan))
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        with patch.dict(sys.modules, {'listen_words': fake}):
            body, st = lm.session(self.c, 1, {'minutes': ['10']})
        self.assertEqual(st, 200)
        self.assertEqual([ch['kind'] for ch in body['chapters']], ['intro', 'words', 'review', 'recite'])
        self.assertEqual(body['chapters'][-1]['title'], '背课文 · 第 1 段 · 听熟')
        heard = lm.heard(self.c, 1, body['lesson'], [[body['chapters'][-1]['start'], body['chapters'][-1]['end']]])
        self.assertEqual(heard, [{'kind': 'listen', 'pack': 'campus-a2', 'count': 3, 'seconds': heard[0]['seconds']}])


class OwnArticleTests(Case):
    """导入的文章 in a lesson (D2, 2026-12-02): the learner's own, in their voice, for them only, no words kept."""
    BODY = ('My aunt runs a small bakery near the station. Every morning she bakes forty loaves before six. '
            'People queue outside in the rain for her rye bread. Last year she finally hired a helper.')

    def setUp(self):
        super().setUp()
        self.c.execute("INSERT INTO lab_packs VALUES(?,?,?,?,?)", ('imp-1', 1, 'import', json.dumps({'title': 'Aunt', 'body': self.BODY}), time.time()))
        self.c.commit()
        self.sents = nx.sentences(self.BODY)

    def own_voiced(self, uid=1, voice='us-f'):
        for t in self.sents:
            f = lm.own_file(uid, t, voice)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b''.join(word_clip._adts(frame(8, k), lm.AOT, lm.SFI, lm.CHANNELS) for k in range(6)))

    def test_a_stretch_of_the_latest_article_without_its_words(self):
        seg = lm.own_segment(self.c, 1)
        self.assertEqual((seg['kind'], seg['pack'], seg['title']), ('own', 'imp-1', '你导入的文章'))
        self.assertEqual(seg['sentences'], list(range(len(self.sents))))
        self.assertNotIn('bakery', json.dumps(seg))
        self.own_voiced()
        frames, chapters, _ = lm.render([({'kind': 'own', 'title': seg['title']}, lm.KINDS['own'](self.c, 1, seg, 'us-f'))], 'us-f')
        self.assertEqual([i['i'] for i in chapters[0]['items']], seg['sentences'])
        self.assertNotIn('bakery', json.dumps(chapters))
        self.assertIsNone(lm.own_segment(self.c, 2))  # not theirs
        self.assertEqual(lm.KINDS['own'](self.c, 2, seg, 'us-f'), [])  # another learner cannot play it

    def test_not_for_an_account_under_14_without_its_guardian(self):
        self.c.execute("UPDATE users SET age_band='u14', guardian_ok=NULL WHERE id=1"); self.c.commit()
        self.assertIsNone(lm.own_segment(self.c, 1))
        self.c.execute("UPDATE users SET guardian_ok=? WHERE id=1", (time.time(),)); self.c.commit()
        self.assertIsNotNone(lm.own_segment(self.c, 1))

    def test_old_articles_are_left_alone(self):
        self.c.execute("UPDATE lab_packs SET created=? WHERE id='imp-1'", (time.time() - 30 * 86400,)); self.c.commit()
        self.assertIsNone(lm.own_segment(self.c, 1))

    def test_made_with_the_import_rules_in_the_learners_own_folder(self):
        import tts_service
        def ensure(c, who, text, voice, own=False, *, version):
            self.assertEqual(version[0], 'imp-1')
            self.assertTrue(own)
            f = tts_service.own_dir(who) / voice / tts_service.name_of(text, voice)
            f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b'ID3')
            return '/audio/own/x', True
        adts = b''.join(word_clip._adts(frame(9, k), 2, 6, 1) for k in range(3))
        with patch.object(tts, 'ensure', ensure), patch.object(lm, 'transcode', lambda mp3: adts):
            self.assertTrue(lm.make_own(self.c, 1, self.sents[0], 'us-f', 'imp-1'))
        f = lm.own_file(1, self.sents[0], 'us-f')
        self.assertTrue(f.is_file())
        self.assertIn('tts-own', str(f))
        self.assertNotIn(str(tts.directory()), str(f))  # never in the shared folder

    def test_deleted_while_transcoding_does_not_publish_aac(self):
        text = self.sents[0]
        mp3 = tts.own_dir(1) / 'us-f' / tts.name_of(text, 'us-f')
        mp3.parent.mkdir(parents=True, exist_ok=True)
        mp3.write_bytes(b'ID3')
        def transcode(data):
            self.c.execute("DELETE FROM lab_packs WHERE id='imp-1'")
            self.c.commit()
            return b'aac'
        with patch.object(tts, 'ensure', return_value=('cached', False)), patch.object(lm, 'transcode', transcode):
            with self.assertRaises(lm.Missing):
                lm.make_own(self.c, 1, text, 'us-f', 'imp-1')
        self.assertFalse(lm.own_file(1, text, 'us-f').exists())

    def test_a_deleted_article_is_never_sent_again(self):
        with patch.object(tts, 'ensure') as ensure:
            with self.assertRaises(lm.Missing):
                lm.make_own(self.c, 2, self.sents[0], 'us-f', 'imp-1')  # not theirs
            self.c.execute("DELETE FROM lab_packs WHERE id='imp-1'"); self.c.commit()
            with self.assertRaises(lm.Missing):
                lm.make_own(self.c, 1, self.sents[0], 'us-f', 'imp-1')  # deleted while the lesson was being made
            ensure.assert_not_called()
        self.assertFalse(lm.own_file(1, self.sents[0], 'us-f').exists())

    def test_heard_keeps_no_article_id(self):
        self.own_voiced()
        seg = lm.own_segment(self.c, 1)
        frames, chapters, _ = lm.render([({'kind': 'own', 'title': seg['title']}, lm.KINDS['own'](self.c, 1, seg, 'us-f'))], 'us-f')
        out = {'duration': lm.seconds(len(frames)), 'chapters': chapters}
        lm.folder(1).mkdir(parents=True, exist_ok=True)
        (lm.folder(1) / 'lesson-2026-12-02-10-abcdabcd.json').write_text(json.dumps(out))
        got = lm.heard(self.c, 1, '2026-12-02-10-abcdabcd', [[0, out['duration']]])
        self.assertEqual([(r['kind'], r['count']) for r in got], [('own', len(seg['sentences']))])
        self.assertNotIn('imp-1', json.dumps(got))

    def test_guardian_checked_again_when_the_lesson_is_made(self):
        seg = lm.own_segment(self.c, 1)
        self.c.execute("UPDATE users SET age_band='u14', guardian_ok=NULL WHERE id=1"); self.c.commit()
        self.assertEqual(lm.KINDS['own'](self.c, 1, seg, 'us-f'), [])

    def test_every_lesson_file_goes_with_the_article(self):
        lm.folder(1).mkdir(parents=True, exist_ok=True)
        old = lm.folder(1) / ('b' * 32 + '.m4a')  # an earlier build of the same lesson, named nowhere any more
        old.write_bytes(b'x')
        lm.forget_pack(1, 'imp-1', self.BODY)
        self.assertFalse(old.exists())

    def test_deleting_the_account_takes_the_copies_and_lessons(self):
        import account_data
        self.own_voiced()
        lm.folder(1).mkdir(parents=True, exist_ok=True)
        (lm.folder(1) / ('c' * 32 + '.m4a')).write_bytes(b'x')
        account_data.forget(self.c, 1)
        self.assertFalse(lm.own_file(1, self.sents[0], 'us-f').exists())
        self.assertFalse(lm.folder(1).exists())

    def test_the_nightly_prune_takes_old_copies_too(self):
        self.own_voiced()
        f = lm.own_file(1, self.sents[0], 'us-f')
        os.utime(f, (time.time() - 61 * 86400,) * 2)
        tts.prune()
        self.assertFalse(f.exists())

    def test_deleting_the_article_takes_its_lessons_and_copies(self):
        import import_service
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        self.own_voiced()
        fake = types.ModuleType('listen_words')
        fake.plan = lambda c, uid, minutes: json.loads(json.dumps(self.plan))
        with patch.dict(sys.modules, {'listen_words': fake}):
            body, st = lm.session(self.c, 1, {'minutes': ['10']})
        self.assertEqual(st, 200)
        self.assertIn('own', [ch['kind'] for ch in body['chapters']])
        self.assertNotIn('bakery', json.dumps(body))
        lesson_files = list(lm.folder(1).glob('*'))
        self.assertTrue(any(f.suffix == '.m4a' for f in lesson_files))
        import_service.delete(self.c, 1, {'id': 'imp-1'})
        self.assertEqual([f.name for f in lm.folder(1).glob('*')], [])
        self.assertFalse(lm.own_file(1, self.sents[0], 'us-f').exists())

    def test_copies_go_after_sixty_days(self):
        self.own_voiced()
        f = lm.own_file(1, self.sents[0], 'us-f')
        os.utime(f, (time.time() - 61 * 86400,) * 2)
        lm._SWEPT['at'] = 0
        lm.sweep()
        self.assertFalse(f.exists())
        self.assertTrue(lm.own_file(1, self.sents[1], 'us-f').exists())


class RouteTests(Case):
    def setUp(self):
        super().setUp()
        self.patches.append(patch('privacy_service.consented', return_value=True))
        self.patches[-1].start()
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()
        super().tearDown()

    def call(self, path, uid=None, headers=None):
        h = dict(headers or {})
        if uid:
            tok = 'tok-%d-%s' % (uid, '0' * 20)
            self.c.execute('INSERT OR REPLACE INTO sessions VALUES(?,?,?,?)', (__import__('auth_service').sid(tok), uid, 'csrf', time.time() + 3600)); self.c.commit()
            h['Cookie'] = 'flow_session=' + tok
        req = urllib.request.Request(f'http://127.0.0.1:{self.srv.server_address[1]}{path}', headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def test_the_lesson_file_is_the_learners_own_and_seekable(self):
        self.voiced(lm.AI_NOTE, '苹果', '河流')
        out = lm.build(self.c, 1, self.plan, 'us-f')
        st, body, h = self.call(out['audio'], 1, {'Range': 'bytes=4-7'})
        self.assertEqual((st, body, h['Content-Type']), (206, b'ftyp', 'audio/mp4'))
        self.assertIn('private', h['Cache-Control'])
        self.assertEqual(self.call(out['audio'], 2)[0], 404)  # another learner
        self.assertEqual(self.call(out['audio'])[0], 404)     # signed out
        self.assertEqual(self.call('/audio/listen/..%2F1%2Fx.m4a', 1)[0], 404)
        self.assertEqual(self.call(out['audio'][:-4] + '.mp4', 1)[0], 200)  # the same file, as narration has both

    def test_the_route_is_there_on_the_beta_only(self):
        self.assertEqual(self.call('/api/next/listen-session?minutes=15', 1)[0], 400)
        with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
            self.assertEqual(self.call('/api/next/listen-session?minutes=10', 1)[0], 404)


if __name__ == '__main__':
    unittest.main()
