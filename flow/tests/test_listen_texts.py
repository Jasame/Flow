"""每天一段为你写的听力 (listen_texts): the table, the words picked, the checks and the rewrite loop, the topics, Kokoro
with CosyVoice behind it, the routes (内测版 only, the learner's own script only), 「听过」 per due word, and what
清空随身听记录, the account's deletion and cleanup take away. Fixed days only."""
import datetime, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, listen_mix as lm, listen_texts as lt, relisten_service as rl, account_data as ad  # noqa: E402
import privacy_service as pv, vocab_service as vs, tts_service as tts, word_clip, ai_routes  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=8))
NIGHT = datetime.datetime(2026, 12, 9, 23, 0, tzinfo=TZ).timestamp()   # written at 23:00 for 12-10
DAY = '2026-12-10'
FILL = ['Tom walks to the park with his dog every morning.', 'The sun is warm and the sky is blue.', 'He sits on a bench and drinks some water.',
        'Children play near the small lake.', 'An old man reads a book under a tree.', 'Tom smiles and says hello to him.']
WORDS = [('coach', '教练'), ('injury', '受伤；伤'), ('recover', '恢复；康复'), ('opponent', '对手')]
USE = ['His coach waits for him at the gate.', 'The coach tells him to run slowly today.',
       'Last month Tom had a small injury in his leg.', 'The injury does not hurt any more.',
       'He wants to recover before the big game.', 'Doctors say he will recover soon.']


def good_text(uses=USE):
    paras, k = [], 0
    for p in range(5):
        para = [FILL[(p * 6 + j) % len(FILL)] for j in range(6)]
        for at in (2, 4):
            if k < len(uses):
                para.insert(at, uses[k]); k += 1
        paras.append(' '.join(para))
    return '\n\n'.join(paras)


def aac(tag, n=5):
    return [bytes([0x20 | tag, k, 0]) + b'\x55' * 6 for k in range(n)]


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        self.env = {'FLOW_CHANNEL': 'beta', 'FLOW_COOKIE_SECURE': '0', 'FLOW_MEDIA_BASE': '', 'FLOW_KOKORO_DIR': str(root / 'kokoro'),
                    'FLOW_LISTEN_TEXTS': ''}
        self.patches = [patch.object(app, 'DB', root / 't.db'), patch.object(app, 'DATA', root / 'data'),
                        patch.object(nx, 'AUDIO_DIR', root / 'audio'), patch.dict(os.environ, self.env),
                        # the cards here have no review history: picked by the simple rule (B2's picker has tests of its own)
                        patch.object(vs, 'due_for_encounter', lt.pick_here, create=True)]
        for p in self.patches:
            p.start()
        nx.phase1_use('')
        app.init()
        self.c = app.db()
        for n in ('lin', 'mei'):
            self.c.execute("INSERT INTO users(username,password,age_band) VALUES(?,?,'18+')", (n, 'h'))
        self.c.commit()
        self.cards = {}
        for uid in (1, 2):
            for w, m in WORDS[:3]:
                self.cards[uid, w] = self.card(uid, w, m)

    def tearDown(self):
        self.c.close()
        for p in reversed(self.patches):
            p.stop()
        lt._MAKING.clear()
        self.tmp.cleanup()

    def card(self, uid, w, meaning, state='review', due=None):
        return self.c.execute("INSERT INTO next_cards(user_id,kind,text,norm,meaning,state,created,due) VALUES(?,?,?,?,?,?,?,?)",
                              (uid, 'word', w, w, meaning, state, 0, NIGHT - 86400 if due is None else due)).lastrowid

    def notice(self):
        f = lm.tts_file(tts.norm(lm.AI_NOTE), lm.ZH_VOICE)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b''.join(word_clip._adts(x, lm.AOT, lm.SFI, lm.CHANNELS) for x in aac(3)))

    def script(self, uid=1, day=DAY, created=NIGHT, status='written'):
        text = good_text()
        due = [{'card': self.cards[uid, w], 'text': w, 'meaning': m} for w, m in WORDS[:3]]
        _, stats = lt.check(text, 'B1', due)
        words = [{'card': d['card'], 'text': d['text'], 'meaning': d['meaning'], 'count': len(stats['due'][d['text']]),
                  'lines': sorted(set(stats['due'][d['text']]))} for d in due]
        rid = lt.row_id(uid, day)
        self.c.execute("INSERT INTO next_listen_texts(id,user_id,day,level,topic,title,text,words,model,tries,checks,voice,status,created) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, uid, day, 'B1', 't', 'A Morning Walk', text, json.dumps(words), 'm', 1, '{}', 'us-f', status, created))
        self.c.commit()
        return rid

    def kokoro(self):
        for f in ('venv/bin/python', 'models/kokoro-v1.0.int8.onnx', 'models/voices-v1.0.bin'):
            p = self.root / 'kokoro' / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('x')


class TableAndWords(Case):
    def test_the_words_side_may_make_the_table_first(self):
        import sqlite3
        c = sqlite3.connect(':memory:')
        c.execute('CREATE TABLE users(id INTEGER PRIMARY KEY)')
        c.execute('CREATE TABLE IF NOT EXISTS next_listen_texts(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), '
                  "day TEXT NOT NULL, level TEXT, topic TEXT, title TEXT, text TEXT, words TEXT NOT NULL DEFAULT '[]', model TEXT, "
                  "tries INTEGER, checks TEXT, voice TEXT, audio TEXT, status TEXT NOT NULL DEFAULT 'written', created REAL NOT NULL)")
        lt.schema(c)
        lt.schema(c)  # twice is fine
        cols = {r[1] for r in c.execute('PRAGMA table_info(next_listen_texts)')}
        self.assertTrue({'flagged', 'flag_note', 'words', 'status'} <= cols)

    def test_the_table_is_made_with_the_others(self):
        cols = {r[1] for r in self.c.execute('PRAGMA table_info(next_listen_texts)')}
        self.assertTrue({'id', 'user_id', 'day', 'level', 'topic', 'title', 'text', 'words', 'model', 'tries', 'checks', 'voice',
                         'audio', 'status', 'created', 'flagged'} <= cols)
        self.assertEqual(lt.row_id(12, '2026-12-10'), 'pt-12-20261210')
        self.assertEqual(lt.target_day(NIGHT), DAY)
        self.assertEqual(lt.target_day(NIGHT + 4 * 3600), DAY)  # 03:00: the same coming day
        self.assertEqual(self.c.execute('PRAGMA foreign_keys').fetchone()[0], 1)  # app.db: B2's ON DELETE CASCADE works there

    def test_due_review_words_only_and_fewer_than_three_is_no_script(self):
        real = vs.__dict__.pop('due_for_encounter')  # without B2's picker: the one here
        try:
            self.card(1, 'later', '以后', due=NIGHT + 5 * 86400)
            self.card(1, 'fresh', '新的', state='new')
            self.card(1, 'kick off', '开始')
            got = lt.due_words(self.c, 1, DAY)
            self.assertEqual([x['text'] for x in got], ['coach', 'injury', 'recover'])
            self.assertEqual(set(got[0]), {'card', 'text', 'meaning', 'kind'})
            self.c.execute("UPDATE next_cards SET known=1 WHERE id=?", (self.cards[1, 'recover'],)); self.c.commit()
            with patch.object(lt, 'ask', side_effect=AssertionError('no call')):
                self.assertIsNone(lt.write(self.c, 1, DAY, NIGHT))
            self.assertIsNone(self.c.execute('SELECT 1 FROM next_listen_texts').fetchone())
        finally:
            vs.due_for_encounter = real

    def test_b2s_picker_is_used_when_it_is_there(self):
        seen = []
        def pick(c, uid, n=8, now=None):
            seen.append((uid, n, now))
            return [{'card': 7, 'text': 'Harbour', 'meaning': '港口', 'kind': 'word'}, {'card': 8, 'text': 'x', 'meaning': '', 'kind': 'word'},
                    {'card': 9, 'text': 'kick off', 'meaning': '开始', 'kind': 'word'}]
        with patch.object(vs, 'due_for_encounter', pick, create=True):
            got = lt.due_words(self.c, 1, DAY)
        self.assertEqual(got, [{'card': 7, 'text': 'harbour', 'meaning': '港口', 'kind': 'word'}])
        self.assertEqual(seen[0][:2], (1, 8))


class Checks(Case):
    DUE = [{'card': 1, 'text': 'coach', 'meaning': '教练'}, {'card': 2, 'text': 'injury', 'meaning': '受伤'}, {'card': 3, 'text': 'recover', 'meaning': '恢复'}]

    def test_a_good_draft_passes(self):
        probs, stats = lt.check(good_text(), 'B1', self.DUE)
        self.assertEqual(probs, [])
        self.assertGreaterEqual(stats['coverage'], 0.98)
        self.assertEqual(len(stats['due']['injury']), 2)

    def test_each_rule(self):
        once = [u for u in USE if 'recover' not in u] + ['He wants to recover before the big game.']
        probs, _ = lt.check(good_text(once), 'B1', self.DUE)
        self.assertTrue(any('recover' in p and '1 次' in p for p in probs), probs)
        same = good_text(USE[:4] + ['He will recover and recover soon.'])
        self.assertTrue(any('同一句' in p for p in lt.check(same, 'B1', self.DUE)[0]))
        also = good_text(USE + ['She did not recover the lost time, but she will recover.'])  # twice in one sentence, and in others too
        self.assertFalse(any('同一句' in p for p in lt.check(also, 'B1', self.DUE)[0]))
        self.assertTrue(any('长度' in p for p in lt.check(' '.join(USE), 'B1', self.DUE)[0]))
        hard = good_text() + '\n\n' + ' '.join(['The ephemeral quixotic zeitgeist obfuscates ubiquitous paradigms.'] * 3)
        self.assertTrue(any('生词太多' in p for p in lt.check(hard, 'B1', self.DUE)[0]))
        long = good_text() + '\n\nTom ' + 'and the dog ' * 10 + 'walk home.'
        self.assertTrue(any('句超过' in p for p in lt.check(long, 'A2', self.DUE)[0]))
        self.assertTrue(any('中文' in p for p in lt.check(good_text() + ' 你好', 'B1', self.DUE)[0]))
        self.assertTrue(lt.guard('A Walk', 'The government said 40% of people agree.'))
        self.assertEqual(lt.guard('A Walk', good_text()), [])


class Writing(Case):
    def test_rewritten_with_its_problems_then_kept(self):
        sent = []
        replies = iter([{'title': 'Short', 'text': ' '.join(USE)}, {'title': 'A Morning Walk', 'text': good_text()}])
        def ask(msgs):
            sent.append(json.loads(json.dumps(msgs)))
            return next(replies), 'flow-batch-ds-flash'
        with patch.object(lt, 'ask', ask):
            self.assertEqual(lt.write(self.c, 1, DAY, NIGHT), 'written')
        self.assertEqual(len(sent), 2)
        self.assertNotIn('上一稿', sent[0][1]['content'])
        self.assertIn('上一稿', sent[1][1]['content'])
        self.assertIn('长度', sent[1][1]['content'])
        for m in sent:  # only the level, the topic and the due words: no account
            self.assertNotIn('lin', m[1]['content'])
            self.assertIn('coach：教练', m[1]['content'])
        r = self.c.execute('SELECT * FROM next_listen_texts').fetchone()
        self.assertEqual((r['id'], r['status'], r['tries'], r['model']), ('pt-1-20261210', 'written', 2, 'flow-batch-ds-flash'))
        words = json.loads(r['words'])
        self.assertEqual(set(words[0]), {'card', 'text', 'meaning', 'count', 'lines'})
        self.assertEqual({w['text']: w['count'] for w in words}, {'coach': 2, 'injury': 2, 'recover': 2})
        with patch.object(lt, 'ask', side_effect=AssertionError('no second script')):
            self.assertIsNone(lt.write(self.c, 1, DAY, NIGHT))

    def test_given_up_after_two_rewrites(self):
        calls = []
        def ask(msgs):
            calls.append(1)
            if len(calls) == 2:
                raise OSError('gateway')
            return {'title': 'Short', 'text': ' '.join(USE)}, 'm'
        with patch.object(lt, 'ask', ask), patch('sys.stderr') as err:
            self.assertEqual(lt.write(self.c, 1, DAY, NIGHT), 'failed')
        self.assertEqual(len(calls), 1 + lt.REWRITES)
        self.assertIn('pt-1-20261210 failed', ''.join(str(a) for call in err.write.call_args_list for a in call.args))
        r = self.c.execute('SELECT status, tries FROM next_listen_texts').fetchone()
        self.assertEqual(tuple(r), ('failed', 3))
        self.assertEqual(lt.today_api(self.c, 1, NIGHT + 86400)[0], {'ready': False})


class Topics(Case):
    def test_under_18_school_and_daily_only(self):
        self.c.execute("UPDATE users SET age_band='14-17' WHERE id=1"); self.c.commit()
        for d in range(20):
            day = (datetime.date(2026, 12, 1) + datetime.timedelta(days=d)).isoformat()
            self.assertIn(lt.pick_topic(self.c, 1, self.c.execute('SELECT * FROM users WHERE id=1').fetchone(), {'themes': ['work']}, day)[0], lt.SAFE)
        self.assertTrue(lt.minor({'age_band': None}, {}))
        self.assertTrue(lt.minor({'age_band': '18+'}, {'identity': 'school'}))

    def test_not_following_records_the_same_turn_for_everyone_and_no_repeat_in_a_week(self):
        u1, u2 = (self.c.execute('SELECT * FROM users WHERE id=?', (i,)).fetchone() for i in (1, 2))
        off = {'personalize': False, 'themes': ['work']}
        self.assertEqual(lt.pick_topic(self.c, 1, u1, off, DAY), lt.pick_topic(self.c, 2, u2, off, DAY))
        first = lt.pick_topic(self.c, 1, u1, {'themes': ['travel']}, DAY)
        self.assertEqual(first[0], 'travel')
        self.c.execute("INSERT INTO next_listen_texts(id,user_id,day,topic,status,created) VALUES('pt-1-20261205',1,'2026-12-05',?,'written',0)", (first[1],))
        self.assertNotEqual(lt.pick_topic(self.c, 1, u1, {'themes': ['travel']}, DAY)[1], first[1])


class Voice(Case):
    def fake_kokoro(self, fail=False):
        def run(cmd, input=None, **kw):
            job = json.loads(input)
            self.kw = kw
            if fail:
                return subprocess.CompletedProcess(cmd, 1, b'', b'boom')
            files = [f"{job['dir']}/{i:03d}.wav" for i in range(len(job['sentences']))]
            self.jobs.append(job)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(files).encode(), b'')
        self.jobs = []
        return [patch.object(lt.subprocess, 'run', run), patch.object(lt, '_aac', lambda p: aac(6))]

    def test_kokoro_at_night_one_thread_and_the_lesson_shape(self):
        self.kokoro(); self.notice()
        rid = self.script()
        p = self.fake_kokoro()
        with p[0], p[1]:
            out = lt.make_audio(self.c, self.c.execute('SELECT * FROM next_listen_texts').fetchone(), lt.NIGHT_ENGINES)
        self.assertEqual((self.jobs[0]['threads'], self.jobs[0]['voice'], self.jobs[0]['speed']), (1, 'af_heart', 0.85))
        self.assertEqual(set(out), {'lesson', 'audio', 'duration', 'size', 'minutes', 'words', 'chapters', 'left_out', 'ai', 'expires'})
        self.assertEqual(out['lesson'], rid)
        self.assertEqual([ch['kind'] for ch in out['chapters']], ['intro', 'personal'])
        items = out['chapters'][1]['items']
        self.assertEqual(len(items), len(lt.sentences(good_text())))
        self.assertEqual(items[2]['cards'], [self.cards[1, 'coach']])
        f = lm.audio_file(1, out['audio'].rsplit('/', 1)[1])
        self.assertEqual(f.parent.name, 'pt')
        self.assertIn(b'AIGC', f.read_bytes()[:f.read_bytes().index(b'mdat')])
        r = self.c.execute('SELECT status, audio FROM next_listen_texts').fetchone()
        self.assertEqual(r['status'], 'voiced')
        audio = json.loads(r['audio'])
        self.assertEqual((audio['engine'], len(audio['timings'])), ('kokoro', len(items)))

    def test_kokoro_missing_or_failing_falls_back_to_cosyvoice(self):
        self.notice()
        said = []
        def cosy(uid, text, voice):
            said.append((uid, voice))
            return aac(7)
        row = lambda: self.c.execute('SELECT * FROM next_listen_texts').fetchone()
        self.script()
        with patch.object(lt, '_cosy_one', cosy):
            lt.make_audio(self.c, row(), ('kokoro', 'cosyvoice'))  # no Kokoro folder
            self.assertEqual(json.loads(row()['audio'])['engine'], 'cosyvoice')
            self.kokoro()
            p = self.fake_kokoro(fail=True)
            with p[0], p[1]:
                lt.make_audio(self.c, row(), ('kokoro', 'cosyvoice'))
        self.assertEqual(json.loads(row()['audio'])['engine'], 'cosyvoice')
        self.assertEqual(said[0], (1, 'us-f'))
        with self.assertRaises(lt.Missing):  # at night: Kokoro only, nothing paid
            lt.make_audio(self.c, row(), lt.NIGHT_ENGINES)

    def test_cosyvoice_goes_to_the_learners_own_folder(self):
        seen = []
        def ensure(c, who, text, voice, own=False, **kw):
            seen.append((who, own))
            f = tts.own_dir(who) / voice / tts.name_of(text, voice)
            f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b'mp3')
            return '', True
        had = tts.own_dir(1) / 'us-f' / tts.name_of('Three.', 'us-f')  # an article's sentence voiced before: kept
        had.parent.mkdir(parents=True, exist_ok=True); had.write_bytes(b'mp3')
        with patch.object(tts, 'ensure', ensure), patch.object(lm, 'transcode', lambda b: b''.join(word_clip._adts(x, 2, 6, 1) for x in aac(8))):
            got = lt.speak_cosyvoice(1, ['One.', 'Two.', 'One.', 'Three.'], 'us-f')
        self.assertEqual(got, [aac(8)] * 4)
        self.assertEqual(seen, [(1, True)] * 3)  # 'One.' twice in the script: voiced once
        self.assertEqual(list((tts.own_dir(1) / 'us-f').glob('*.mp3')), [had])  # the MP3s made here go once they are AAC

    def test_the_kokoro_child_gets_a_small_environment_and_lowers_itself(self):
        self.kokoro()
        p = self.fake_kokoro()
        with p[0], p[1], patch.dict(os.environ, {'FLOW_AI_KEY': 'secret'}):
            lt.speak_kokoro(['One.'], 'us-f', 'B2')
        self.assertEqual(set(self.kw['env']), {'PATH', 'HOME', 'LANG', 'OMP_NUM_THREADS'})
        self.assertEqual(self.kw['env']['OMP_NUM_THREADS'], '1')
        self.assertNotIn('preexec_fn', self.kw)
        self.assertIn('os.nice(19)', lt.KOKORO_SCRIPT)

    def test_one_kokoro_at_a_time_and_a_play_is_not_queued(self):
        self.kokoro()
        p = self.fake_kokoro()
        with p[0], p[1]:
            with lt.kokoro_turn():
                with self.assertRaises(lt.Missing) as e:
                    lt.speak_kokoro(['One.'], 'us-f', 'B2')
                self.assertIn('busy', str(e.exception))
            self.assertEqual(self.jobs, [])
            lt.speak_kokoro(['One.'], 'us-f', 'B2')  # free again
        self.assertEqual(len(self.jobs), 1)

    def test_a_script_cleared_while_voiced_leaves_no_files(self):
        self.notice()
        self.script()
        def cosy(uid, text, voice):
            other = app.db()  # 清空随身听记录 from another request meanwhile
            other.execute('DELETE FROM next_listen_texts'); other.commit(); other.close()
            return aac(7)
        row = self.c.execute('SELECT * FROM next_listen_texts').fetchone()
        with patch.object(lt, '_cosy_one', cosy), self.assertRaises(lt.Missing):
            lt.make_audio(self.c, row, ('cosyvoice',))
        self.assertEqual(list(lt.audio_dir(1).glob('*')), [])
        self.assertEqual(list(lm.folder(1).glob('lesson-pt-*')), [])


class Routes(Case):
    def test_off_on_production_and_by_its_switch(self):
        rid = self.script(day=lt.today())
        for env in ({'FLOW_CHANNEL': ''}, {'FLOW_LISTEN_TEXTS': 'off'}):
            with patch.dict(os.environ, env):
                nx.phase1_use('')
                self.assertEqual(nx.get(self.c, 1, '/api/next/listen/today', {})[1], 404)
                self.assertEqual(nx.post(self.c, 1, '/api/next/listen/today/flag', {'id': rid})[1], 404)
                self.assertEqual(lm.session(self.c, 1, {'lesson': [rid]})[1], 404)
        nx.phase1_use('')
        self.assertEqual(nx.get(self.c, 1, '/api/next/listen/today', {})[1], 200)

    def test_today(self):
        self.assertEqual(nx.get(self.c, 1, '/api/next/listen/today', {}), ({'ready': False}, 200))
        rid = self.script(day=lt.today(), created=1796000000)
        got, code = nx.get(self.c, 1, '/api/next/listen/today', {})
        self.assertEqual(code, 200)
        self.assertEqual(set(got), {'ready', 'id', 'title', 'minutes', 'words', 'sentences', 'expires'})
        self.assertEqual((got['ready'], got['id'], got['expires']), (True, rid, 1796000000 + 7 * 86400))
        self.assertEqual(got['words'][0], {'card': self.cards[1, 'coach'], 'word': 'coach'})
        self.assertEqual(nx.get(self.c, 2, '/api/next/listen/today', {}), ({'ready': False}, 200))
        self.assertEqual(nx.get(self.c, None, '/api/next/listen/today', {})[1], 401)

    def test_flag_own_only(self):
        rid = self.script()
        self.assertEqual(nx.post(self.c, 2, '/api/next/listen/today/flag', {'id': rid})[1], 404)
        self.assertEqual(nx.post(self.c, 1, '/api/next/listen/today/flag', {'id': rid, 'reason': 5})[1], 400)
        self.assertEqual(nx.post(self.c, 1, '/api/next/listen/today/flag', {'id': rid, 'reason': ' 读错了 '}), ({'ok': True}, 200))
        r = self.c.execute('SELECT flagged, flag_note FROM next_listen_texts').fetchone()
        self.assertTrue(r['flagged'])
        self.assertEqual(r['flag_note'], '读错了')

    def test_session_own_id_only_then_heard_per_due_word(self):
        self.notice()
        rid = self.script()
        self.assertEqual(lm.session(self.c, 2, {'lesson': [rid]})[1], 404)
        self.assertEqual(lm.session(self.c, 1, {'lesson': ['pt-1-20990101']})[1], 404)
        lt._MAKING[rid] = {'done': False, 'failed': False, 'at': NIGHT}  # being voiced: the page asks again
        got, code = lm.session(self.c, 1, {'lesson': [rid]})
        self.assertEqual((code, got['status'], got['again']), (202, 'preparing', f'/api/next/listen-session?lesson={rid}'))
        lt._MAKING.clear()
        with patch.object(lt, '_cosy_one', lambda uid, text, voice: aac(7)):
            out, code = lm.session(self.c, 1, {'lesson': [rid]}, wait=True)
        self.assertEqual(code, 200)
        self.assertEqual(out['lesson'], rid)
        self.assertEqual(lm.session(self.c, 1, {'lesson': [rid]}), (out, 200))  # kept: no second voicing
        coach = [i for i in out['chapters'][1]['items'] if self.cards[1, 'coach'] in i.get('cards', [])]
        played = [[coach[0]['start'], coach[0]['end']], [coach[1]['start'], coach[1]['start'] + 0.01]]
        got, code = nx.post(self.c, 1, '/api/next/listen/heard', {'lesson': rid, 'played': played})
        self.assertEqual((code, got['kept']), (200, 1))
        r = self.c.execute('SELECT lesson, kind, ref, word, count FROM next_heard').fetchone()
        self.assertEqual(tuple(r), (rid, 'words', str(self.cards[1, 'coach']), 'coach', 1))
        self.assertEqual(nx.post(self.c, 2, '/api/next/listen/heard', {'lesson': rid, 'played': played})[1], 404)


class Playing(Case):
    def test_a_busy_kokoro_and_no_cosyvoice_is_503_voice(self):
        self.kokoro(); self.notice()
        rid = self.script()
        def down(uid, text, voice):
            raise lt.Missing('cosyvoice:OSError')
        with patch.object(lt, '_cosy_one', down), lt.kokoro_turn():
            got, code = lm.session(self.c, 1, {'lesson': [rid]}, wait=True)
        self.assertEqual((code, got['code']), (503, 'voice'))
        self.assertEqual(self.c.execute('SELECT status FROM next_listen_texts').fetchone()[0], 'written')
        self.assertEqual(lm.session(self.c, 1, {'lesson': [rid]})[1], 503)  # within RETRY: not tried again at once

    def test_at_most_two_voiced_at_once(self):
        import threading
        rids = [self.script(day=f'2026-12-1{d}') for d in range(4)]
        live, most, go = [0], [0], threading.Event()
        lock = threading.Lock()
        def make(c, row, engines, who=None, wait=False):
            with lock:
                live[0] += 1; most[0] = max(most[0], live[0])
            go.wait(5)
            with lock:
                live[0] -= 1
            raise lt.Missing('test')
        with patch.object(lt, 'make_audio', make):
            for rid in rids:
                self.assertEqual(lm.session(self.c, 1, {'lesson': [rid]})[1], 202)
            time.sleep(0.3)
            self.assertEqual(most[0], 2)
            go.set()
            for _ in range(100):
                if all(lt._MAKING[r]['done'] for r in rids):
                    break
                time.sleep(0.05)
        self.assertEqual(most[0], 2)

    def test_made_but_not_found_is_202_and_old_failures_are_forgotten(self):
        rid = self.script()
        lt._MAKING['pt-1-20200101'] = {'done': True, 'failed': True, 'at': 0}
        with patch.object(lt, 'make_audio', lambda *a, **k: {}), patch.object(lt, '_ready', lambda uid, row: None):
            got, code = lm.session(self.c, 1, {'lesson': [rid]}, wait=True)
        self.assertEqual((code, got['status']), (202, 'preparing'))
        self.assertNotIn('pt-1-20200101', lt._MAKING)

    def test_a_long_meaning_is_cut(self):
        msg = lt.user_prompt('B1', 't', [{'text': 'coach', 'meaning': '教' * 100}])
        self.assertIn('教' * 60, msg)
        self.assertNotIn('教' * 61, msg)


class Deleting(Case):
    def meets(self):
        # B2's table (vocab_service.meets_schema), when its code has not made it already
        self.c.execute('CREATE TABLE IF NOT EXISTS next_meets(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), '
                       'line TEXT NOT NULL, kind TEXT NOT NULL, card INTEGER REFERENCES next_cards(id) ON DELETE CASCADE, key TEXT, '
                       'event TEXT NOT NULL, mode TEXT, job INTEGER, lesson TEXT REFERENCES next_listen_texts(id) ON DELETE CASCADE, '
                       'counted INTEGER NOT NULL DEFAULT 0, src TEXT, prior TEXT, at REAL NOT NULL, UNIQUE(user_id, card, event, src))')

    def files(self, uid=1):
        d = lt.audio_dir(uid); d.mkdir(parents=True, exist_ok=True)
        (d / ('a' * 32 + '.m4a')).write_bytes(b'x')
        (lm.folder(uid) / f'lesson-pt-{uid}-20261210.json').write_text('{}')
        (lm.folder(uid) / 'lesson-2026-12-10-10-abcdabcd.json').write_text('{}')

    def test_clear_takes_scripts_audio_and_b2s_rows_with_or_without_foreign_keys(self):
        self.meets()
        for fk in (1, 0):
            self.c.execute(f'PRAGMA foreign_keys={fk}')
            rid = self.script()
            self.script(uid=2)
            for uid, lesson in ((1, rid), (2, lt.row_id(2, DAY))):
                self.c.execute("INSERT INTO next_meets(user_id, line, kind, card, event, lesson, src, at) VALUES(?,'listening','word',?,'heard_ok',?,?,?)",
                               (uid, self.cards[uid, 'coach'], lesson, 'lesson:' + lesson, NIGHT))
            self.c.commit()
            self.files()
            self.assertEqual(nx.post(self.c, 1, '/api/next/listen/heard/clear', {})[1], 200)
            self.assertEqual([r[0] for r in self.c.execute('SELECT user_id FROM next_listen_texts')], [2])
            self.assertEqual([r[0] for r in self.c.execute('SELECT user_id FROM next_meets')], [2])
            self.assertFalse(lt.audio_dir(1).exists())
            self.assertEqual([f.name for f in lm.folder(1).glob('lesson-*')], ['lesson-2026-12-10-10-abcdabcd.json'])
            self.c.execute('DELETE FROM next_meets'); self.c.execute('DELETE FROM next_listen_texts'); self.c.commit()

    def test_a_folder_that_cannot_be_removed_is_logged(self):
        self.script(); self.files()
        with patch.object(lt.shutil, 'rmtree', side_effect=PermissionError('denied')), patch('sys.stderr') as err:
            lt.clear(self.c, 1)
        self.assertIn('audio not removed', ''.join(str(a) for call in err.write.call_args_list for a in call.args))

    def test_cleanup_runs_once_a_day_from_the_sites_loop(self):
        day = (1796000000 // 86400) * 86400
        with patch.object(lt, 'cleanup') as clean, patch.object(ai_routes, 'check_budget'), patch.object(ai_routes, 'nightly'), \
                patch.object(ai_routes, 'prune'):
            ai_routes.tick(self.c, day + 300)
            clean.assert_not_called()
            ai_routes.tick(self.c, day)
        clean.assert_called_once_with(self.c, day)

    def test_the_account_takes_them(self):
        self.script(); self.script(uid=2)
        self.files()
        ad.forget(self.c, 1)
        self.assertEqual([r[0] for r in self.c.execute('SELECT user_id FROM next_listen_texts')], [2])
        self.assertFalse(lm.folder(1).exists())

    def test_cleanup_audio_after_7_days_text_after_180(self):
        now = NIGHT + 200 * 86400
        self.script(created=now - 181 * 86400, day='2026-06-01')
        keep = self.script(created=now - 10 * 86400, day='2026-06-02')
        d = lt.audio_dir(1); d.mkdir(parents=True)
        old, new = d / ('a' * 32 + '.m4a'), d / ('b' * 32 + '.m4a')
        for f, age in ((old, 8), (new, 6)):
            f.write_bytes(b'x'); os.utime(f, (now - age * 86400, now - age * 86400))
        self.assertEqual(lt.cleanup(self.c, now), {'audio': 1, 'rows': 1})
        self.assertEqual([r[0] for r in self.c.execute('SELECT id FROM next_listen_texts')], [keep])
        self.assertEqual((old.exists(), new.exists()), (False, True))


class Nightly(Case):
    def test_its_own_lessons_do_not_keep_a_learner_recent(self):
        self.c.execute("INSERT INTO next_heard(user_id,day,lesson,kind,ref,count,seconds,created) VALUES(1,'2026-12-09','xxxxxxxx','words','1',1,5,?)", (NIGHT - 3600,))
        self.c.commit()
        lm.folder(1).mkdir(parents=True, exist_ok=True)
        own = lm.folder(1) / 'lesson-pt-1-20261218.json'
        own.write_text('{}')
        later = NIGHT + 8 * 86400
        os.utime(own, (later - 3600, later - 3600))  # voiced last night
        with patch.object(pv, 'consented', lambda u: True):
            self.assertEqual(lt.recent_listeners(self.c, NIGHT), [1])
            self.assertEqual(lt.recent_listeners(self.c, later), [])
            pin = lm.folder(1) / 'today-10.json'  # the learner opened 随身听
            pin.write_text('{}'); os.utime(pin, (later - 60, later - 60))
            self.assertEqual(lt.recent_listeners(self.c, later), [1])

    def test_never_outside_the_beta_even_switched_on(self):
        with patch.dict(os.environ, {'FLOW_CHANNEL': '', 'FLOW_LISTEN_TEXTS': 'on'}), patch.object(lt, 'write', side_effect=AssertionError('no')):
            nx.phase1_use('')
            self.assertEqual(lt.nightly(self.c, now=NIGHT)['stopped'], 'off')
        nx.phase1_use('')


    def test_recent_listeners_written_then_voiced_within_the_limit(self):
        for uid in (1, 2):
            self.c.execute("INSERT INTO next_heard(user_id,day,lesson,kind,ref,count,seconds,created) VALUES(?,?,?,?,?,?,?,?)",
                           (uid, '2026-12-09', 'x' * 8, 'words', '1', 1, 5, NIGHT - 3600))
        self.c.execute("INSERT INTO users(username,password) VALUES('old','h')")  # no listening this week
        self.c.commit()
        self.kokoro(); self.notice()
        asked = []
        def ask(msgs):
            asked.append(1)
            return {'title': 'A Morning Walk', 'text': good_text()}, 'm'
        v = Voice.fake_kokoro(self)
        with patch.object(lt, 'ask', ask), patch.object(pv, 'consented', lambda u: True), patch.object(ai_routes, 'batch_stop', lambda c=None: False), \
                patch('vertex_auth.ai_enabled', return_value=True), v[0], v[1]:
            got = lt.nightly(self.c, limit=1, now=NIGHT)
            self.assertEqual((got['day'], got['candidates'], got['written'], got['voiced']), (DAY, 2, 1, 1))
            again = lt.nightly(self.c, limit=5, now=NIGHT)
            self.assertEqual((again['written'], again['voiced']), (1, 1))
            with patch.dict(os.environ, {'FLOW_CHANNEL': ''}):
                nx.phase1_use('')
                self.assertEqual(lt.nightly(self.c, now=NIGHT)['stopped'], 'off')
            nx.phase1_use('')
        self.assertEqual(len(asked), 2)
        self.assertEqual([r[0] for r in self.c.execute("SELECT status FROM next_listen_texts ORDER BY id")], ['voiced', 'voiced'])

    def test_stops_at_the_budget(self):
        self.c.execute("INSERT INTO next_heard(user_id,day,lesson,kind,ref,count,seconds,created) VALUES(1,'2026-12-09','xxxxxxxx','words','1',1,5,?)", (NIGHT,))
        self.c.commit()
        with patch.object(lt, 'ask', side_effect=AssertionError('no call')), patch.object(pv, 'consented', lambda u: True), \
                patch.object(ai_routes, 'batch_stop', lambda c=None: True), patch('vertex_auth.ai_enabled', return_value=True):
            self.assertEqual(lt.nightly(self.c, now=NIGHT)['stopped'], 'budget')


if __name__ == '__main__':
    unittest.main()
