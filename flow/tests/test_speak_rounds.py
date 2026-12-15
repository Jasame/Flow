"""r28 口语情景: scenes come back in rounds (a harder requirement, then the roles swapped), so speaking never drops out of
the plan; and the AI pitches each line by the learner's last answer (按回答调难度: length and mistakes, no emotion)."""
import base64, datetime, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app, next_service as nx, scenarios as SC, output_service as out, skills_service as sk, ielts_speaking as IE, ui_lang

DAY = 86400

def every_table(c):
    """Every row of every table, to compare before and after a request sent again."""
    out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
        out[t] = [tuple(r) for r in c.execute('SELECT * FROM "%s"' % t).fetchall()]
    return out

AI_ENV = {'FLOW_AI_PROVIDER': 'openai', 'FLOW_AI_KEY': 'k', 'FLOW_AI_MODEL': 'm', 'FLOW_AI_URL': 'https://x.test/v1/chat/completions',
          'FLOW_AI_DAILY_LIMIT': '0', 'FLOW_AI_USER_DAILY_LIMIT': '0'}


class RoundTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = patch.object(app, 'DB', Path(self.tmp.name) / 'r.db'); self.p.start()
        self.env = patch.dict(os.environ, AI_ENV); self.env.start()
        app.init(); self.c = app.db()
        self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('learner', 'h')); self.c.commit()
        nx.save_profile(self.c, 1, {'level': 'B1', 'goal': 'work', 'themes': [], 'minutes': 30})
        self.now = time.time()

    def tearDown(self):
        self.c.close(); self.env.stop(); self.p.stop(); self.tmp.cleanup()

    def did(self, sid, days_ago, score=0.7):
        self.c.execute("INSERT INTO next_skill_events(user_id,skill,kind,score,level,pack,created) VALUES(1,'speaking','dialog',?,'B1',?,?)",
                       (score, 'scene-' + sid, self.now - days_ago * DAY)); self.c.commit()

    def test_content_covers_every_scene(self):
        self.assertEqual(set(SC.CHALLENGE), set(SC.SCENES)); self.assertEqual(set(SC.SWAP), set(SC.SCENES))
        for k, goals in SC.SWAP.items():
            self.assertEqual(len(goals), len(SC.SCENES[k][7]), k)  # as many goals as the usual part has
        self.assertEqual([SC.mode_of(n) for n in range(1, 7)], ['first', 'challenge', 'swap', 'challenge', 'swap', 'challenge'])

    def test_an_english_page_gets_the_english_names_and_the_ai_is_given_the_same(self):
        zh_pack = SC.pack('cafe-order')
        ui_lang.use('en'); self.addCleanup(ui_lang.use, None)
        items = SC.listing(self.c, 1, 'B1', self.now)['items']
        for x in items:
            _, _, en_title, ai, me = SC.SCENES[x['id']][:5]
            self.assertEqual((x['title'], x['title_en'], x['ai'], x['me']), (en_title, '', SC.ROLES_EN[ai], SC.ROLES_EN[me]), x['id'])
        self.assertEqual(SC.pack('cafe-order'), zh_pack)
        first = IE.listing(self.c, 1)['part1'][0]
        self.assertEqual((first['title'], first['title_en']), (IE.PART1[first['id']][1], ''))
        ui_lang.use(None)
        first = IE.listing(self.c, 1)['part1'][0]
        self.assertEqual((first['title'], first['title_en']), IE.PART1[first['id']][:2])
        x = next(i for i in SC.listing(self.c, 1, 'B1', self.now)['items'] if i['id'] == 'cafe-order')
        self.assertEqual((x['title'], x['title_en']), SC.SCENES['cafe-order'][1:3])

    def test_a_round_two_has_one_more_requirement_and_round_three_swaps_the_roles(self):
        ch = SC.pack('flat-viewing', 'challenge')
        self.assertIn(SC.CHALLENGE['flat-viewing'], ch['body']); self.assertIn(SC.CHALLENGE['flat-viewing'], ch['speaking'])
        self.assertEqual((ch['mode'], ch['challenge']), ('challenge', SC.CHALLENGE['flat-viewing']))
        sw = SC.pack('flat-viewing', 'swap')
        level, title, en, ai, me = SC.SCENES['flat-viewing'][:5]
        self.assertIn(f'The AI plays: {me}. The learner plays: {ai}.', sw['body'])
        self.assertIn(SC.SWAP['flat-viewing'][0], sw['body']); self.assertNotIn('Useful expressions', sw['body'])
        self.assertEqual((sw['mode'], sw['challenge']), ('swap', ''))
        self.assertEqual(SC.pack('flat-viewing')['mode'], 'first')

    def test_rounds_count_days_and_the_next_round_follows(self):
        self.assertEqual(SC.mode_for(self.c, 1, 'cafe-order'), 'first')
        self.did('cafe-order', 20); self.did('cafe-order', 20)  # twice the same day: one round
        it = next(x for x in SC.listing(self.c, 1, 'B1', self.now)['items'] if x['id'] == 'cafe-order')
        self.assertEqual((it['rounds'], it['round'], it['mode'], it['challenge']), (1, 2, 'challenge', SC.CHALLENGE['cafe-order']))
        self.did('cafe-order', 3)
        it = next(x for x in SC.listing(self.c, 1, 'B1', self.now)['items'] if x['id'] == 'cafe-order')
        self.assertEqual((it['round'], it['mode'], it['swap_goals']), (3, 'swap', SC.SWAP['cafe-order']))
        self.assertEqual(SC.mode_for(self.c, 1, 'cafe-order'), 'swap')

    def test_once_all_are_done_the_next_is_a_rested_scene_that_went_least_well(self):
        d = SC.listing(self.c, 1, 'B1', self.now)
        self.assertFalse(d['round_two'])
        for k, sid in enumerate(SC.SCENES):
            self.did(sid, 20 + k, 0.8)
        self.did('return-item', 16, 0.4)  # went least well, and rested
        self.did('job-interview', 3, 0.2)   # went worse, but practised 3 days ago
        d = SC.listing(self.c, 1, 'B1', self.now)
        self.assertTrue(d['round_two']); self.assertEqual(d['done'], d['total'])
        self.assertEqual(d['next'], 'return-item')
        for sid in SC.SCENES:  # everything practised in the last two weeks: the one practised longest ago
            self.did(sid, 1)
        self.did('ask-way', 0.1)
        oldest = min(SC.SCENES, key=lambda s: max(t for (t,) in self.c.execute("SELECT created FROM next_skill_events WHERE pack=?", ('scene-' + s,))))
        self.assertEqual(SC.listing(self.c, 1, 'B1', self.now)['next'], oldest)

    def test_the_plan_keeps_a_speaking_step_after_all_twelve(self):
        for k, sid in enumerate(SC.SCENES):
            self.did(sid, 20 + k, 0.3 if sid == 'flat-viewing' else 0.8)  # one round each; 看房租房 went least well
        # a few words answered yesterday: an ordinary day, not the short day back after days away (r28 回归模式)
        self.c.execute("INSERT INTO next_reviews(user_id,card,rating,created) VALUES(1,0,'good',?)", (self.now - 86400,)); self.c.commit()
        with patch('ability_radar.weakest', return_value='writing'):  # today's output step is an essay, not a spoken retell
            st = {s['key']: s for s in sk.daily_path(self.c, 1, nx.home(self.c, 1), self.now)['steps']}
        s = st['speak']
        self.assertEqual((s['title'], s['href'], s['done']), ('口语：看房租房 · 第 2 轮', '#/speak/flat-viewing', False))
        self.assertEqual(s['sub'], '这次多一条：' + SC.CHALLENGE['flat-viewing'])

    def test_a_scene_done_outside_the_plan_is_said_under_it_and_counts_for_the_week(self):
        """PRODUCT-CHANGES 10 (口语情景算进今日计划): at 10 minutes the plan has no speaking step; a scene finished today is
        「额外做了：…」 under the steps, outside done / total, and a study day for 这周, 每周目标 and the weekly report."""
        nx.save_profile(self.c, 1, {'level': 'B2', 'goal': 'work', 'themes': [], 'minutes': 10})
        p0 = sk.daily_path(self.c, 1, nx.home(self.c, 1), self.now)
        self.assertEqual(p0['also'], [])
        self.did('disagree-meeting', 2 / DAY); self.did('disagree-meeting', 1 / DAY); self.did('cafe-order', 1 / DAY)  # twice the same scene: once
        self.did('flat-viewing', 3)  # an earlier day: not today's
        p = sk.daily_path(self.c, 1, nx.home(self.c, 1), self.now)
        self.assertFalse(any(s['key'] == 'speak' for s in p['steps']))
        self.assertEqual([x['title'] for x in p['also']], ['会上提出不同意见', '在咖啡店点单'])
        self.assertEqual(p['also'][0], {'title': '会上提出不同意见', 'title_en': 'Disagreeing in a meeting', 'href': '#/speak/disagree-meeting'})
        self.assertEqual((p['done'], p['total']), (p0['done'], p0['total']))  # the plan's own count as it was
        today = datetime.datetime.fromtimestamp(self.now, nx.TZ).date().isoformat()
        st = nx.stats(self.c, 1)
        self.assertTrue(next(d for d in st['week'] if d['day'] == today)['active'])
        self.assertTrue(next(d for d in st['habit']['days'] if d['day'] == today)['active'])
        r = sk.report(self.c, 1, self.now)
        self.assertGreaterEqual(r['days'], 1); self.assertEqual(r['speaking']['scenes_week'], 3)
        # the page: one grey line under the steps, in both of 今日's looks, and its English
        js = (Path(app.ROOT) / 'public' / 'src' / 'next' / '13-today-views.js').read_text(encoding='utf-8')
        self.assertEqual(js.count('${stepsHTML(f)}${alsoHTML(f.p)}'), 2)
        self.assertIn('额外做了：${esc(', js)
        self.assertIn("'额外做了：{x} ✓': 'Also done: {1} ✓'", (Path(app.ROOT) / 'public' / 'src' / 'next' / '01-en-today.js').read_text(encoding='utf-8'))

    def test_a_plan_with_a_speaking_step_says_nothing_extra(self):
        self.did('cafe-order', 0)
        with patch('ability_radar.weakest', return_value='writing'):
            p = sk.daily_path(self.c, 1, nx.home(self.c, 1), self.now)  # 30 minutes: the speaking step is there, done
        s = next(s for s in p['steps'] if s['key'] == 'speak')
        self.assertTrue(s['done']); self.assertEqual(p['also'], [])

    def test_pace_follows_the_answer(self):
        self.assertEqual(SC.pace('yes', False), 'easier')
        self.assertEqual(SC.pace('I want buy a ticket', True), 'easier')  # short with a mistake
        self.assertEqual(SC.pace('I would like a large latte with oat milk', True), 'same')
        self.assertEqual(SC.pace('I would like a large latte please', False), 'same')
        self.assertEqual(SC.pace('It is about ten minutes on foot and there is a bus stop outside', False), 'harder')
        self.assertEqual(SC.pace('It is about ten minutes on foot and there is a bus stop outside', True), 'same')

    def test_the_dialogue_pitches_its_lines_and_says_so(self):
        replies = [{'scene': '你在看房。', 'role': '房东', 'reply': 'Hi! Come in. What would you like to know?'},
                   {'reply': 'OK. Is it near your school?', 'correction': None, 'hint': '说说离学校多远', 'say': "It's about ten minutes on foot."},
                   {'reply': 'Nice. How do you feel about sharing a kitchen with two others?', 'correction': None, 'hint': '', 'say': 'Not needed.'},
                   {'summary': '敢开口。', 'good': [], 'fixes': [], 'expressions': [], 'score': 0.6, 'challenge_met': True}]
        calls = []
        def fake(msgs, audio=None):
            calls.append(msgs); return json.dumps(replies[len(calls) - 1], ensure_ascii=False), 'stop'
        self.did('flat-viewing', 20)  # round 2: the challenge
        with patch('chat_service.request_model', side_effect=fake):
            r, code = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': [], 'request_id': 'rounds-req-0001'})
            self.assertEqual((code, r['result']['mode'], r['result']['challenge']), (200, 'challenge', SC.CHALLENGE['flat-viewing']))
            self.assertIn('不到 4 个词', calls[0][0]['content']); self.assertIn(SC.CHALLENGE['flat-viewing'], calls[0][1]['content'])
            hist = [{'role': 'ai', 'text': replies[0]['reply']}]
            r, _ = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': hist, 'text': 'yes', 'request_id': 'rounds-req-0002'})
            self.assertEqual((r['result']['pace'], r['result']['say']), ('easier', "It's about ten minutes on foot."))
            self.assertIn('"say"', calls[1][1]['content'])
            hist += [{'role': 'me', 'text': 'yes'}, {'role': 'ai', 'text': replies[1]['reply']}]
            long = "It's ten minutes on foot, and there's a bus stop right outside the building."
            r, _ = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': hist, 'text': long, 'request_id': 'rounds-req-0003'})
            self.assertEqual((r['result']['pace'], r['result']['say']), ('harder', ''))  # a sentence to use only when slowing down
            hist += [{'role': 'me', 'text': long}, {'role': 'ai', 'text': replies[2]['reply']}]
            r, _ = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': hist, 'end': True, 'request_id': 'rounds-req-0004'})
            self.assertEqual((r['result']['challenge'], r['result']['challenge_met']), (SC.CHALLENGE['flat-viewing'], True))
            self.assertIn('challenge_met', calls[3][1]['content'])
        self.assertEqual(SC.mode_for(self.c, 1, 'flat-viewing'), 'swap')  # round 2 finished today: the next one swaps the roles

    def test_the_same_end_sent_again_gets_the_first_summary_and_costs_nothing(self):
        # Q1 2026-12-15: 结束 saved the round, the next round's mode came out different, the same number was refused (409) and
        # the page's new number cost another call and booked another round
        hist = [{'role': 'ai', 'text': 'Hi! Come in.'}, {'role': 'me', 'text': 'Hello, I like it.'}, {'role': 'ai', 'text': 'Great.'}]
        summary = {'summary': '开口了。', 'good': ['Hello, I like it.'], 'fixes': [], 'expressions': [], 'score': 0.7}
        data = {'scenario': 'flat-viewing', 'history': hist, 'end': True, 'request_id': 'end-again-0001'}
        with patch('chat_service.request_model', return_value=(json.dumps(summary, ensure_ascii=False), 'stop')) as m:
            first, code = out.dialog(self.c, 1, dict(data))
            self.assertEqual((code, first['result']['mode']), (200, 'first'))
            self.assertEqual(SC.mode_for(self.c, 1, 'flat-viewing'), 'challenge')  # the round is booked: the next is another mode
            before = every_table(self.c)
            again, code = out.dialog(self.c, 1, dict(data))
            self.assertEqual(code, 200); self.assertEqual(again['result'], first['result'])
            self.assertEqual(m.call_count, 1)
            self.assertEqual(every_table(self.c), before)  # no table changed: not charged, no second round
            self.assertEqual(self.c.execute("SELECT COUNT(*) FROM next_skill_events WHERE kind='dialog'").fetchone()[0], 1)
            # the same number with other content is still refused
            other = dict(data, history=hist[:2] + [{'role': 'ai', 'text': 'Other.'}])
            r, code = out.dialog(self.c, 1, other)
            self.assertEqual((code, r.get('code')), (409, 'request_reused'))
            self.assertEqual(every_table(self.c), before)

    def test_a_full_round_of_eight_lines_still_ends_with_its_feedback(self):
        # the owner, 2026-11-26: after 8 lines 「对话太长了，先结束这一轮吧」, and 结束并看反馈 was refused by the same limit
        hist = [{'role': 'ai', 'text': 'Hi! Come in. What would you like to know?'}]
        for k in range(out.DIALOG_LINES):
            hist += [{'role': 'me', 'text': f'Line number {k + 1} from me.'}, {'role': 'ai', 'text': f'Answer {k + 1}.'}]
        self.assertEqual(len(hist), 17)
        summary = {'summary': '说满了一轮。', 'good': ['Line number 1 from me.'], 'fixes': [], 'expressions': [], 'score': 0.7}
        with patch('chat_service.request_model', return_value=(json.dumps(summary, ensure_ascii=False), 'stop')) as m:
            r, code = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': hist, 'text': 'one more', 'request_id': 'full-round-09'})
            self.assertEqual((code, r['error']), (400, '对话太长了，先结束这一轮吧'))  # a 9th line: no
            m.assert_not_called()
            r, code = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': hist, 'end': True, 'request_id': 'full-round-end'})
            self.assertEqual((code, r['result']['summary']), (200, '说满了一轮。'))  # 结束并看反馈: yes
            self.assertIn('Line number 8 from me.', m.call_args[0][0][1]['content'])  # every line in the feedback
            r, code = out.dialog(self.c, 1, {'pack': 'v5-science-b2-noise-cancelling', 'history': hist, 'end': True, 'request_id': 'full-round-pk'})
            self.assertEqual(code, 200)  # 读后对话's 结束并总结 too
        r, code = out.dialog(self.c, 1, {'scenario': 'flat-viewing', 'history': hist * 3, 'end': True, 'request_id': 'full-round-big'})
        self.assertEqual(code, 400)  # still a limit (40)

    def test_material_dialogues_are_unchanged(self):
        pid = 'v5-science-b2-noise-cancelling'
        reply = {'heard': 'yes', 'reply': 'Why?', 'correction': None, 'hint': ''}
        with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')) as m, patch('tts_service.start') as soon:
            r, code = out.dialog(self.c, 1, {'pack': pid, 'history': [{'role': 'ai', 'text': 'Do you like them?'}], 'text': 'yes', 'request_id': 'material-req-01'})
        self.assertEqual(code, 200); self.assertNotIn('pace', r['result']); self.assertNotIn('不到 4 个词', m.call_args[0][0][0]['content'])
        self.assertNotIn('voice', r['result']); soon.assert_called_once_with(1, 'Why?', 'us-f')  # the partner speaks in the learner's voice


class HumanTests(RoundTests):
    """像真人 and the voice (owner, 2026-11-24: 「语音比较僵硬，回复速度比较慢，不像真人」): short spoken turns in character,
    each role its own voice, and the server starts making that voice while the reply travels (声音接力)."""

    def test_every_scene_has_a_way_of_talking_and_a_voice(self):
        self.assertEqual(set(SC.PERSONA), set(SC.SCENES))
        self.assertTrue(all(len(p) > 20 and g in ('f', 'm') for p, g in SC.PERSONA.values()))
        self.assertEqual({g for _, g in SC.PERSONA.values()}, {'f', 'm'})  # not one voice for everyone

    def test_the_role_sets_the_voice_and_the_learner_the_accent(self):
        g = SC.PERSONA['see-doctor'][1]
        self.assertEqual(SC.voice_for('see-doctor', 'first', 'uk-f'), 'uk-' + g)
        self.assertEqual(SC.voice_for('see-doctor', 'challenge', 'us-f'), 'us-' + g)
        self.assertEqual(SC.voice_for('see-doctor', 'swap', 'us-f'), 'us-' + ('m' if g == 'f' else 'f'))  # the AI plays the patient
        self.assertEqual(SC.voice_for('see-doctor', 'first', None), 'us-' + g)

    def test_short_spoken_turns_in_character_and_the_voice_starts_at_once(self):
        replies = [{'scene': '你在咖啡店。', 'role': '店员', 'reply': "Hi there! What can I get you?"},
                   {'reply': "Sure thing. Hot or iced?", 'correction': None, 'hint': '', 'say': ''}]
        calls = []
        def fake(msgs, audio=None):
            calls.append(msgs); return json.dumps(replies[len(calls) - 1], ensure_ascii=False), 'stop'
        with patch('chat_service.request_model', side_effect=fake), patch('tts_service.start') as soon:
            r, _ = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': [], 'request_id': 'human-req-0001'})
            voice = SC.voice_for('cafe-order', 'first', 'us-f')
            self.assertEqual(r['result']['voice'], voice); soon.assert_called_with(1, replies[0]['reply'], voice)
            system = calls[0][0]['content']
            for rule in ('1–2 句', '不超过 20 个英文词', '先接住对方刚说的内容', '一次只问一个问题', '不纠错', SC.PERSONA['cafe-order'][0]):
                self.assertIn(rule, system)
            r, _ = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': [{'role': 'ai', 'text': replies[0]['reply']}], 'text': 'A latte, please.',
                                          'request_id': 'human-req-0002'})
            self.assertEqual(r['result']['voice'], voice); soon.assert_called_with(1, replies[1]['reply'], voice)
            # a second learner gets the kept opening, and its voice, without asking the AI
            self.c.execute('INSERT INTO users(username,password) VALUES(?,?)', ('second', 'h')); self.c.commit()
            nx.save_profile(self.c, 2, {'level': 'B1', 'goal': 'daily', 'themes': [], 'minutes': 15})  # the same level: the same opening
            r, _ = out.dialog(self.c, 2, {'scenario': 'cafe-order', 'history': [], 'request_id': 'human-req-0003'})
            self.assertEqual((r.get('cached'), r['result']['reply'], r['result']['voice'], len(calls)), (True, replies[0]['reply'], voice, 2))

    def test_openings_kept_before_the_personas_are_not_used(self):
        old = {'scene': '旧的开场', 'role': '店员', 'reply': 'Welcome to our café, what would you like to order today from our menu?'}
        self.c.execute('INSERT INTO next_dialog_openers VALUES(?,?,?,?)', ('scene-cafe-order', 'B1', json.dumps(old), time.time())); self.c.commit()
        new = {'scene': '你在咖啡店。', 'role': '店员', 'reply': 'Hi! What can I get you?'}
        with patch('chat_service.request_model', return_value=(json.dumps(new, ensure_ascii=False), 'stop')), patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': [], 'request_id': 'human-req-0004'})
        self.assertEqual(r['result']['reply'], new['reply'])

    def test_a_swapped_round_plays_the_learners_usual_part(self):
        self.did('see-doctor', 40); self.did('see-doctor', 20)  # two days done: round 3 swaps
        reply = {'scene': '你是医生。', 'role': '病人', 'reply': "Hi, doctor. I've had a sore throat for three days."}
        with patch('chat_service.request_model', return_value=(json.dumps(reply, ensure_ascii=False), 'stop')) as m, patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'see-doctor', 'history': [], 'request_id': 'human-req-0005'})
        self.assertEqual((r['result']['mode'], r['result']['voice']), ('swap', SC.voice_for('see-doctor', 'swap', 'us-f')))
        self.assertIn('an ordinary person in this part (病人)', m.call_args[0][0][0]['content'])


class LiveSiteTests(unittest.TestCase):
    """What simulated learners saw on the live site (2026-11-27): an opening that told the learner they were the AI's
    part, a turn's correction of an earlier line, and a sentence both praised and corrected in the summary."""
    setUp, tearDown, did = RoundTests.setUp, RoundTests.tearDown, RoundTests.did

    def test_two_mistakes_in_one_line_are_both_kept(self):
        """0040: a list, from/to keys or a second `corrections` list used to drop the whole correction."""
        hist = [{'role': 'ai', 'text': 'Any plans?'}, {'role': 'me', 'text': 'I go to Japan next month.', 'fix': ['I go to', 'next month']},
                {'role': 'ai', 'text': 'Where to?'}]
        said = 'We visiting Kyoto and we eats ramen.'
        two = [{'original': 'We visiting', 'better': "We're visiting", 'why': '少了 be 动词'},
               {'from': 'we eats', 'to': "we'll eat", 'why': '主语是 we'}]
        earlier = {'original': 'I go to Japan', 'better': "I'm going to Japan", 'why': '上一句'}
        shapes = [{'correction': two}, {'corrections': two}, {'correction': two[0], 'corrections': [two[1]]},
                  {'correction': [earlier, *two]}, {'correction': two[0], 'corrections': two}]
        for k, shape in enumerate(shapes):
            raw = {'reply': 'Lovely.', 'hint': '', **shape}
            with patch('chat_service.request_model', return_value=(json.dumps(raw, ensure_ascii=False), 'stop')), patch('tts_service.start'):
                r, code = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': hist, 'text': said, 'request_id': f'two-fixes-000{k}'})
            got = r['result']
            self.assertEqual((code, [f['better'] for f in got['corrections']]), (200, ["We're visiting", "we'll eat"]), shape)
            self.assertEqual(got['correction'], got['corrections'][0])  # what a page from before shows

    def test_a_turn_corrects_the_line_just_said_not_an_earlier_one(self):
        hist = [{'role': 'ai', 'text': 'Any plans for the holiday?'}, {'role': 'me', 'text': 'I go to Japan next month.', 'fix': 'I go'},
                {'role': 'ai', 'text': 'Oh nice! Where in Japan?'}]
        again = {'reply': 'Lovely.', 'correction': {'original': 'I go to Japan', 'better': "I'm going to Japan", 'why': '计划用进行时'}, 'hint': ''}
        with patch('chat_service.request_model', return_value=(json.dumps(again, ensure_ascii=False), 'stop')) as m, patch('tts_service.start'):
            r, code = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': hist, 'text': "We're visiting Kyoto and Osaka.", 'request_id': 'live-turn-0001'})
        self.assertEqual((code, r['result']['correction']), (200, None))  # round 1's line was corrected in round 1
        self.assertIn('只看学习者刚说的这一句', m.call_args[0][0][1]['content'])
        now = {'reply': 'Lovely.', 'correction': {'original': 'We visiting', 'better': "We're visiting", 'why': '少了 be 动词'}, 'hint': ''}
        with patch('chat_service.request_model', return_value=(json.dumps(now, ensure_ascii=False), 'stop')), patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': hist, 'text': 'We visiting Kyoto and Osaka.', 'request_id': 'live-turn-0002'})
        self.assertEqual(r['result']['correction']['better'], "We're visiting")  # this line's own mistake stays
        self.assertTrue(out.quotes('If key test pass … ship', 'If key test pass, we ship on Friday.'))
        self.assertFalse(out.quotes('I go to Japan', "I'm going to Japan."))

    @patch.dict(os.environ, {'FLOW_AI_AUDIO': '1'})
    def test_turn_quotes_keep_numbers(self):
        audio = {'mime_type': 'audio/webm', 'data': base64.b64encode(b'\x1aE\xdf\xa3' + bytes(64)).decode()}
        cases = [
            # Previous only, including a suffix of a different number, then a genuine repeat.
            ('2', '1', '2 apple', '2 apples', False),
            ('2', '12', '2 apple', '2 apples', False),
            ('2', '2', '2 apple', '2 apples', True),
            ('1', '2', '2 apple', '2 apples', True),
            ('2', '1', 'bought … 2 apple', 'bought … 2 apples', False),
            ('500', '1,500', '500 apple', '500 apples', False),
            ('-2', '2', '-2 apple', '-2 apples', False),
            ('+2', '-2', '+2 apple', '+2 apples', False),
            ('5', '.5', '5 apple', '5 apples', False),
            ('500.25', '1,500.25', '500.25 apple', '500.25 apples', False),
            ('2', '1,500.25', '1,500.25 apple', '1,500.25 apples', True),
            ('two', 'one', 'two apple', 'two apples', False),
            ('one', 'two', 'two apple', 'two apples', True),
        ]
        for mode in ('text', 'audio'):
            for i, (old, new, original, better, keep) in enumerate(cases):
                with self.subTest(mode=mode, old=old, new=new, original=original):
                    hist = [{'role': 'ai', 'text': 'What did you buy?'},
                            {'role': 'me', 'text': f'I bought {old} apple yesterday.'},
                            {'role': 'ai', 'text': 'And today?'}]
                    heard = f'Today I bought {new} apple.'
                    corr = {'original': original, 'better': better, 'why': 'plural'}
                    reply = {'heard': heard, 'reply': 'Okay.', 'correction': corr, 'hint': ''}
                    data = {'scenario': 'cafe-order', 'history': hist, mode: audio if mode == 'audio' else heard,
                            'request_id': f'number-turn-{mode}-{i:04}'}
                    with patch('chat_service.request_model', return_value=(json.dumps(reply), 'stop')), patch('tts_service.start'):
                        r, status = out.dialog(self.c, 1, data)
                    self.assertEqual(status, 200)
                    self.assertEqual(r['result']['correction'], corr if keep else None)
                    self.assertEqual(r['result']['pace'], 'easier' if keep else 'same')
        # Summary matching and the word count for pacing still ignore digits.
        self.assertTrue(out.quotes('2 apple', '1 apple'))
        self.assertEqual(SC.pace('I bought 2 apples', False), 'easier')

    def test_turn_number_boundaries(self):
        def matches(part, whole):
            return out.quotes(part, whole, pattern=out._TURN_TOKEN)

        self.assertFalse(matches('500 miles', 'We drove 1,500 miles.'))
        self.assertFalse(matches('-2 degrees', 'It was 2 degrees.'))
        self.assertFalse(matches('2 degrees', 'It was −2 degrees.'))
        self.assertFalse(matches('1.5 miles', 'We drove 1.50 miles.'))
        self.assertFalse(matches('5 miles', 'We drove -.5 miles.'))
        self.assertTrue(matches('-2 degrees', 'It was −2 degrees.'))
        self.assertTrue(matches('1,500 miles', 'We drove 1500 miles.'))
        self.assertTrue(matches('cost … +1,234,567.89', 'It cost us +1,234,567.89.'))
        self.assertTrue(matches('drove...5 miles', 'We drove...5 miles.'))
        self.assertTrue(matches('1, 2', 'Count 1, 2, 3.'))

    def test_a_materials_dialogue_is_headed_as_a_dialogue_not_a_one_minute_talk(self):
        # learner1: 「用 1 分钟说说…」 in bold above a chat with Jo. The heading says it is a conversation, the task is the
        # topic under it without its 「用 1 分钟」, and the opening's scene and role become the heading (no line in the chat)
        import re as _re, shutil, subprocess
        src = (Path(__file__).resolve().parents[1] / 'public' / 'src' / 'next' / '24-study-output.js').read_text(encoding='utf-8')
        pane = src[src.index('function dialogMode()'):src.index('function translateMode()')]
        self.assertIn('<b id="dlgTitle">围绕这篇的话题和 AI 聊几句</b>', pane)
        self.assertNotIn('class="scene small"', pane); self.assertNotIn('esc(m.speaking_task', pane)
        self.assertIn("title.insertAdjacentHTML('beforeend', `<span class=\"muted\">（AI 扮演：${esc(x.role)}）</span>`)", pane)
        if not shutil.which('node'):
            self.skipTest('no node')
        line = _re.search(r'const topic = (.*?);\n', pane).group(1).replace('m.speaking_task', 't')
        tasks = ['用 1 分钟说说：你以前怎么上学？用上 first。', '用 1 分钟说说你的早晨：几点起床。', '用 1 分钟向朋友解释：人为什么会起鸡皮疙瘩。',
                 '和同伴模拟：你们要做一个 10 分钟的小组展示。用 1 分钟商量分工。', '']
        got = json.loads(subprocess.run(['node', '-e', f'console.log(JSON.stringify({json.dumps(tasks, ensure_ascii=False)}.map(t => {line})))'],
                                        capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, ['你以前怎么上学？用上 first。', '说说你的早晨：几点起床。', '向朋友解释：人为什么会起鸡皮疙瘩。', tasks[3], ''])

    def test_the_summary_never_praises_a_sentence_it_corrected(self):
        hist = [{'role': 'ai', 'text': 'Any plans?'}, {'role': 'me', 'text': 'I go to Japan next month.'}, {'role': 'ai', 'text': 'Nice!'},
                {'role': 'me', 'text': 'It was great, I loved it.', 'fix': 'It was great, I loved it'}, {'role': 'ai', 'text': 'Cool.'},
                {'role': 'me', 'text': "I'd love to try the local food."}, {'role': 'ai', 'text': 'Bye!'}]
        summary = {'summary': '说得不错。', 'good': ['I go to Japan next month.', 'It was great, I loved it.', "I'd love to try the local food."],
                   'fixes': [{'from': 'I go to Japan', 'to': "I'm going to Japan", 'why': '计划', 'node': None}], 'expressions': [], 'score': 0.7}
        with patch('chat_service.request_model', return_value=(json.dumps(summary, ensure_ascii=False), 'stop')) as m:
            r, code = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': hist, 'end': True, 'request_id': 'live-end-00001'})
        self.assertEqual(code, 200)
        self.assertEqual(r['result']['good'], ["I'd love to try the local food."])  # corrected here, and corrected in its turn
        self.assertEqual(len(r['result']['fixes']), 1)
        self.assertIn('fixes 里改过的句子不要放进来', m.call_args[0][0][1]['content'])

    def test_the_opening_tells_the_learner_their_own_part(self):
        level, title, en, ai, me = SC.SCENES['disagree-meeting'][:5]
        wrote = {'scene': '学习者的角色是你的同事，你们在开会讨论方案。', 'role': '项目经理', 'reply': "So, I think we should launch in May."}
        with patch('chat_service.request_model', return_value=(json.dumps(wrote, ensure_ascii=False), 'stop')) as m, patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'disagree-meeting', 'history': [], 'request_id': 'live-open-0001'})
        self.assertEqual((r['result']['scene'], r['result']['role']), (f'你是{me}。', ai))  # the scene's roles, not the setup for the AI
        user = m.call_args[0][0][1]['content']
        self.assertIn(f'学习者扮演{me}，你扮演{ai}', user); self.assertNotIn(f'你扮演{me}，AI 扮演', user)
        self.assertIn('用「你」称呼学习者', user)
        # a material's task is the learner's: the AI is told so, and 「你是 Mia 的朋友 Jo（AI 扮演：Jo）」 is not shown
        wrote = {'scene': '你是 Mia 的朋友 Jo，周末想约她出去。', 'role': 'Jo', 'reply': 'Hey Mia! Free this weekend?'}
        with patch('chat_service.request_model', return_value=(json.dumps(wrote, ensure_ascii=False), 'stop')) as m, patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'pack': 'v5-science-b2-noise-cancelling', 'history': [], 'request_id': 'live-open-0002'})
        self.assertEqual((r['result']['scene'], r['result']['role']), ('', 'Jo'))
        self.assertIn('里面的「你」指学习者，不是你', m.call_args[0][0][1]['content'])
        ok = {'scene': '你在咖啡店点单。', 'role': '店员', 'reply': 'Hi! What can I get you?'}
        with patch('chat_service.request_model', return_value=(json.dumps(ok, ensure_ascii=False), 'stop')), patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': [], 'request_id': 'live-open-0003'})
        self.assertEqual((r['result']['scene'], r['result']['role']), ('你在咖啡店点单。', SC.SCENES['cafe-order'][3]))

    def test_an_english_page_names_the_ais_part_in_english(self):
        # the scene's own role is used, so on an English page it is the English name, not 「咖啡店店员」 (review 12-01)
        ok = {'scene': 'You are ordering at a café.', 'role': 'barista', 'reply': 'Hi! What can I get you?'}
        ui_lang.use('en'); self.addCleanup(ui_lang.use, None)
        with patch('chat_service.request_model', return_value=(json.dumps(ok), 'stop')), patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': [], 'request_id': 'live-open-en01'})
        self.assertEqual(r['result']['role'], SC.ROLES_EN[SC.SCENES['cafe-order'][3]])

    def test_the_learners_extra_requirement_is_marked_as_written_to_the_learner(self):
        # 「你」 in a round's extra requirement is the learner: the AI is told so, so it does not play that side (review 12-01)
        task = SC.pack('cafe-order', 'challenge')['speaking']
        self.assertIn('学习者这一轮多一条要求（写给学习者的，「你」指学习者，不是你）：' + SC.CHALLENGE['cafe-order'], task)
        self.assertIn('学习者的目标（写给学习者的，里面的「你」指学习者）：', task)

    def test_a_one_word_fix_does_not_take_out_every_good_sentence(self):
        # 说得好的句子: a corrected line stays out; a fix of one word (in → on) is not looked for in the others (review 12-01)
        hist = [{'role': 'ai', 'text': 'When?'}, {'role': 'me', 'text': 'I arrive in Monday.', 'fix': 'in'},
                {'role': 'ai', 'text': 'Where?'}, {'role': 'me', 'text': 'I live in a small town near the sea.'}, {'role': 'ai', 'text': 'Bye.'}]
        summary = {'summary': '不错。', 'good': ['I live in a small town near the sea.', 'I arrive in Monday.'], 'fixes': [], 'expressions': [], 'score': 0.6}
        with patch('chat_service.request_model', return_value=(json.dumps(summary, ensure_ascii=False), 'stop')):
            r, code = out.dialog(self.c, 1, {'scenario': 'cafe-order', 'history': hist, 'end': True, 'request_id': 'live-good-0001'})
        self.assertEqual((code, r['result']['good']), (200, ['I live in a small town near the sea.']))

    def test_a_swapped_round_does_not_get_the_first_rounds_kept_opening(self):
        first = {'scene': '你来看病。', 'role': '医生', 'reply': 'Hello, what brings you in today?'}
        with patch('chat_service.request_model', return_value=(json.dumps(first, ensure_ascii=False), 'stop')), patch('tts_service.start'):
            out.dialog(self.c, 1, {'scenario': 'see-doctor', 'history': [], 'request_id': 'live-swap-0001'})
        self.did('see-doctor', 40); self.did('see-doctor', 20)  # round 3: swapped
        swapped = {'scene': '你是医生。', 'role': '病人', 'reply': "Hi, doctor. I've had a sore throat for three days."}
        with patch('chat_service.request_model', return_value=(json.dumps(swapped, ensure_ascii=False), 'stop')) as m, patch('tts_service.start'):
            r, _ = out.dialog(self.c, 1, {'scenario': 'see-doctor', 'history': [], 'request_id': 'live-swap-0002'})
        m.assert_called_once()
        self.assertEqual((r['result']['reply'], r['result']['role'], r['result']['mode']), (swapped['reply'], '病人', 'swap'))


if __name__ == '__main__':
    unittest.main()
