  /* ---------- English: 口语路线 and its scenes (46-speak.js), 雅思口语 (46-ielts.js), 发音入门 (72-sounds.js). Scene and
     Part 1 names and the two parts of a scene come from the server in the page's language (scenarios.listing,
     ielts_speaking.listing); briefs, tasks, tips and meanings stay Chinese (data-zh); docs/english-ui.md ---------- */
  enTable({
    // 46-speak.js: the list
    'AI 扮演店员、房东、面试官……你用英文完成任务，说或打字都行。': 'The AI plays a barista, a landlord, an interviewer and more. Finish your tasks in English, speaking or typing.',
    '怎么练': 'How it works',
    '每说一句，AI 会顺手纠正一处，并按你的回答放慢或加深一点；结束时告诉你哪里说得好、哪里要改。练过的情景过两周会回来：第 2 轮多一条要求，第 3 轮换角色。':
      'After each line the AI corrects one thing and gets a little easier or harder to match you. At the end it tells you what went well and what to fix. A scene comes back after two weeks: round 2 adds a task, round 3 swaps roles.',
    '下一个：{x}': 'Next: {1}', '下一个：{x} · 第 {n} 轮': 'Next: {1} · Round {2}', '对话里的角色由 AI 扮演': 'The AI plays the other role',
    '{n} 个情景都练过了，现在是复练：练过的情景会多一条要求，或者换角色再演一次。': 'You have done all {1} scenes. Now they come back with one more task, or with the roles swapped.',
    '已完成 {n} / {n} 个情景': '{1} of {2} scenes done',
    '雅思口语 · Part 1 和 Part 2': 'IELTS Speaking · Parts 1 and 2',
    '考官提问、话题卡计时，按四项标准给 AI 估计分（练习用，不是官方成绩）': 'Examiner questions and timed cue cards, with AI estimates on 4 criteria (for practice, not official scores)',
    '练过 {n} 轮': '{1} {1|round|rounds}',
    // 46-speak.js: a scene
    '没有这个情景。': 'No such scene.', '角色、纠正和声音都由 AI 生成': 'Roles, corrections and voices are made by AI',
    '这一轮换过来：你扮演{x}，AI 扮演{x}。情景还是：': 'Roles are swapped this round. You: {1}. AI: {2}. Same scene: ',
    '你的任务': 'Your tasks', '你的任务（你是{x}）': 'Your tasks (you: {1})', '这一轮多一条：': 'One more this round: ', '用得上的说法（{n}）': 'Useful phrases ({1})',
    '结束并看反馈': 'End and see feedback',
    '语流 · 口语情景': 'Flow · Speaking scene',
    '正在听你说的…': 'Listening to you…', '对方正在回…': 'Writing a reply…', '这段录音没有发出去。': "This recording didn't go through.", '重发这段录音': 'Send it again',
    '↳ AI 按你的回答{x}': '↳ The AI {1} to match you', '放慢了一点': 'slowed down a little', '加深了一点': 'stepped up a little',
    '可以说': 'You can say', '提示：可以说': 'Hint: you can say', '朗读这句': 'Play this sentence',
    '已经说了 {n} 句，说到 {n} 句左右就可以看反馈': "You've said {1} {1|line|lines}. Feedback is best after about {2}",
    '已经说了 {n} 句，可以看反馈了': "You've said {1} lines. You can get feedback now",
    '先说一两句再看反馈': 'Say a line or two first',
    '要改的地方': 'To fix', '这一轮的要求：': "This round's task: ", '✓ 做到了': '✓ Done', '· 这次还没做到，下一轮再试': '· Not yet. Try again next round',
    '完整完成了一个情景。': 'You finished a whole scene. ', '敢开口就是进步：说错的地方，正是下次能说对的地方。': 'Speaking up is progress: what you got wrong today you can get right next time.',
    '{x}敢开口就是进步：说错的地方，正是下次能说对的地方。': '{1}Speaking up is progress: what you got wrong today you can get right next time.',
    '下一个情景': 'Next scene',
    // 46-ielts.js: the list (the notice is ielts_speaking.NOTICE, also kept in each result)
    '← 雅思口语': '← IELTS Speaking', '上次约 {n}': 'last ≈{1}',
    '像考场一样开口说：Part 1 日常问答；Part 2 话题卡，准备 1 分钟，说 1–2 分钟。': 'Speak as in the test. Part 1: everyday questions. Part 2: a cue card, 1 minute to prepare, 1–2 minutes to talk.',
    '怎么评分': 'How it is scored', '说完按雅思口语的四项标准（流利与连贯、词汇、语法、发音）给出估计分和改法。': 'After you speak, you get estimated scores on the 4 IELTS criteria (fluency and coherence, vocabulary, grammar, pronunciation) and how to improve.',
    'AI 估计，练习用，不是官方成绩。题目是语流原创的练习题，不是真题。': "AI estimates for practice, not official scores. The questions are Flow's own, not real test questions.",
    'Part 1 · 日常问答': 'Part 1 · Everyday questions', '每个话题 4 个问题，大约 3 分钟。考官不打断你，每句下面可以看「这句可以更好」。': '4 questions per topic, about 3 minutes. The examiner does not interrupt; under each answer you can open “A better way”.',
    'Part 2 · 话题卡': 'Part 2 · Cue cards', '准备 1 分钟（可以记关键词），时间到自动开始录音，最多说 2 分钟。': '1 minute to prepare (notes allowed), then recording starts by itself. Speak for up to 2 minutes.',
    '没有这个练习。': 'No such practice.',
    // ielts_speaking.PART2: the cue cards' names
    '课外学会的一项技能': 'A skill learned on your own', '喜欢待的一个地方': 'A favorite place', '帮助陌生人的一次经历': 'Helping a stranger',
    '一件舍不得放弃的东西': "Something you'd keep", '教会你重要一课的人': 'Someone who taught you', '一次难忘的短途出行': 'A memorable short trip',
    '一条后来很有用的建议': 'Useful advice', '想在日常作息里做的改变': 'A change to your routine',
    // 46-ielts.js: the feedback
    '估计分、点评和示范回答由 AI 生成，不是官方成绩': 'Scores, comments and model answers are AI-generated, not official',
    '约 {n}': '≈{1}', '总体估计': 'Overall estimate', '流利与连贯': 'Fluency', '这次是打字作答，不评发音。': 'Typed answer: pronunciation is not scored.',
    '示范回答': 'Model answer', '示范回答：{x}': 'Model answer: {1}', '朗读示范': 'Play the model answer', 'AI 写的示范，学说法，不用背': 'AI model: learn the wording, no need to memorize',
    '换一个': 'Try another', '再试一次': 'Try again',
    // 46-ielts.js: Part 1
    '雅思口语 Part 1 · 练习': 'IELTS Speaking Part 1 · Practice', '考官的声音由 AI 合成': 'AI 合成 · AI voice',
    '考官一题一题问，不会打断你。每题说 2–4 句：先直接回答，再加一个理由或例子。可以说，也可以打字（打字不评发音）。':
      'The examiner asks one question at a time and does not interrupt. Give 2–4 sentences: answer directly, then add a reason or example. Speak or type (typing: no pronunciation score).',
    '说完再点一次录音键停止，最长 45 秒': 'Tap record again to stop. 45 s max', '考官 · 第 {n} / {n} 题': 'Examiner · Question {1} of {2}',
    '登录后可以练雅思口语，AI 会听你的回答并给估计分。': 'Sign in to practice IELTS Speaking. The AI listens and estimates your score.',
    '考官在看你的回答，给四项估计分（约 {n}–{n} 秒）': 'The examiner is scoring your answers on 4 criteria (about {1}–{2} s)',
    '你的回答（{n} 题）': 'Your answers ({1})', '[听不清]': '[unclear]', '这句可以更好 {x}': 'A better way {1}', '这句可以更好': 'A better way', '先回答一题再看反馈': 'Answer one question first',
    // 46-ielts.js: Part 2
    '{x}；也可以打字作答': '{1}. You can also type your answer',
    '雅思口语 Part 2 · 练习': 'IELTS Speaking Part 2 · Practice',
    '点「开始准备」：1 分钟准备，可以在下面记几个关键词；时间到自动开始录音，最多说 2 分钟，到时间自动停。也可以提前开始、提前结束。尽量说满 1 分钟以上。':
      'Tap “Start preparing” for 1 minute of preparation; jot a few key words below. Recording then starts by itself and stops at 2 minutes. You can start or finish early. Try to speak for at least 1 minute.',
    '开始准备': 'Start preparing', '不方便说话？打字作答（不评发音）': "Can't speak now? Type (no pronunciation score)",
    'AI 在听你的回答，按四项标准估计分数（约 {n}–{n} 秒）': 'The AI is listening and scoring on 4 criteria (about {1}–{2} s)',
    '话题卡的 {n} 个要点：': 'Cue card points ({1}): ', '你说的（AI 转写）': 'What you said (AI transcript)', '你说的（AI 转写 · {n}:{n}）': 'What you said (AI transcript · {1}:{2})',
    '正在录音': 'Recording', '你的笔记：': 'Your notes: ', '说完了': "I'm done", '录音太短了。': 'The recording is too short.', '重新开始': 'Start over',
    '准备': 'Preparing', '记几个关键词，例如：cooking · grandma · {n} months · saves money': 'Key words, e.g. cooking · grandma · {1} months · saves money', '提前开始说': 'Start speaking now',
    '登录后可以练雅思口语，AI 会看你的回答并给估计分。': 'Sign in to practice IELTS Speaking. The AI reads your answer and estimates your score.',
    '像说话一样写下你的回答（至少 {n} 个英文词）': 'Write your answer as you would say it (at least {1} words)', '打字作答不评发音，其他三项照常估计': 'No pronunciation score when typing; the other 3 as usual',
    '至少写 {n} 个英文词': 'Write at least {1} English words',
    // sounds.py: the groups' names (the tips stay Chinese)
    '/iː/ 和 /ɪ/': '/iː/ and /ɪ/', '/æ/ 和 /e/': '/æ/ and /e/', '/uː/ 和 /ʊ/': '/uː/ and /ʊ/', '/θ/ 和 /s/': '/θ/ and /s/', '/ð/ 和 /z/、/d/': '/ð/, /z/ and /d/',
    '/v/ 和 /w/': '/v/ and /w/', '/l/ 和 /r/': '/l/ and /r/', '/n/ 和 /l/': '/n/ and /l/', '词尾的清浊辅音': 'Final consonants', '/ʃ/ 和 /s/': '/ʃ/ and /s/',
    '/ɑː/ 和 /ʌ/': '/ɑː/ and /ʌ/', '/n/ 和 /ŋ/ 结尾': 'Final /n/ and /ŋ/',
    // 72-sounds.js
    '中国学习者最容易混的 {n} 组音。先听辨，再跟读；读不准的会进错题本。': "{1} sound pairs Chinese speakers mix up most. Hear the difference, then say them. Words you miss go to your mistake log.",
    '{n} 对': '{1} {1|pair|pairs}', '← 全部': '← All sounds', '先听，再跟读': 'Listen, then say it', '听辨练习': 'Listening quiz',
    '读音由 AI 合成。': '读音由 AI 合成 · AI voice',
    '点 ▶ 听，点录音键读这个词（再点一次停止）；{x}': '. Tap ▶ to listen. Tap record to say the word, and again to stop. {1}',
    'AI 会告诉你目标音发得对不对。': 'The AI tells you whether the sound is right.', '登录后 AI 会告诉你目标音发得对不对。': 'Sign in and the AI tells you whether the sound is right.',
    '听 {x}': 'Play {1}', '跟读 {x}': 'Say {1}', '登录后 AI 会听你的发音。': 'Sign in and the AI listens to your pronunciation.',
    '✓ 读对了': '✓ Correct', '听着像 {x}': 'Sounds like {1}',
    'AI 听成了「{x}」，可以再读一遍': 'The AI heard “{1}”. Try again', 'AI 听成了「{x}」，再读一遍确认一下': 'The AI heard “{1}”. Say it once more to check',
    '听对了 {n} / {n}': '{1} of {2} right', '耳朵已经分得清了，去跟读几遍吧。': 'Your ear can tell them apart. Now say them a few times.', '再多听几遍对比。': 'Listen and compare a few more times. ',
    '听错的：': 'Missed: ', '回到这组': 'Back to this group',
    '听到的是哪一个？': 'Which one did you hear?', '听到的是哪一个？（← → 选，空格再听）': 'Which one did you hear? (← → to choose, Space to replay)',
   
  });
