  /* ---------- English: exam practice, 考试冲刺 and the skills radar (42-exam.js 42-sprint.js 48-radar.js, exam_service,
     exam_sprint, exam_types, ability_radar); docs/english-ui.md has the terms. 解析 (explanations) and word meanings stay
     Chinese (data-zh); sentences with changing word order are written in the page code with zhEn() ---------- */
  enTable({
    // exam_service.py: the exams, what a set asks, its parts
    '中考英语': 'Zhongkao English', '高考英语': 'Gaokao English', '大学英语四级': 'CET-4', '大学英语六级': 'CET-6', '考研英语': 'Kaoyan English',
    '英语专业四级': 'TEM-4', '英语专业八级': 'TEM-8',
    '中考大纲词汇、基础语法、一篇 A2 阅读': 'Zhongkao words, basic grammar, one A2 text',
    '高考大纲词汇、基础到中级语法、一篇 B1 阅读': 'Gaokao words, A2–B1 grammar, one B1 text',
    '四级大纲词汇、基础到中级语法、一篇 B1 阅读': 'CET-4 words, A2–B1 grammar, one B1 text',
    '六级大纲词汇、中级到中高级语法、一篇 B2 阅读': 'CET-6 words, B1–B2 grammar, one B2 text',
    '考研大纲词汇、中高级到高级语法、一篇 C1 阅读': 'Kaoyan words, B2–C1 grammar, one C1 text',
    '专四词汇（按考纲词汇量编，不是官方词表）、中级到中高级语法、一篇 B2 阅读': 'TEM-4 words (our own list sized to the syllabus, not official), B1–B2 grammar, one B2 text',
    '专八词汇（按考纲词汇量编，不是官方词表）、中高级到高级语法、一篇 C1 阅读': 'TEM-8 words (our own list sized to the syllabus, not official), B2–C1 grammar, one C1 text',
    '雅思常考词汇、中级到高级语法、一篇 B2 阅读': 'Common IELTS words, B1–C1 grammar, one B2 text',
    '按考试难度出的练习题：原创题，由 AI 辅助编写，不是真题；分数只用来看自己的变化，不能换算成考试分数。':
      'Original practice questions at exam level, written with AI help, not past papers. Scores only show your own change; they are not exam scores.',
    '选出单词的中文意思': 'Pick the Chinese meaning of each word', '选出最合适的一项': 'Pick the best answer', '读短文，回答问题': 'Read the texts and answer',
    // 42-exam.js: the list of exams and the chosen one
    '约 {n} 分钟 ›': 'About {1} min ›', '上次 {n}%': 'last {1}%',
    '词汇 {n} 题：{x}里的词，选中文意思': 'Vocabulary, {1} questions: words from {2}, pick the Chinese meaning',
    '语法 {n} 题：这个考试常考的语法点': 'Grammar, {1} questions: points common in this exam',
    '阅读 {n} 篇短文，{n} 题': 'Reading: {1} {1|text|texts}, {2} questions', '开始一套（约 {n} 分钟）': 'Start a set (about {1} min)',
    '你现在就在用「{x}」背单词（{n} 词）。': 'You are learning “{1}” now ({2} words).', '改用「{x}」背单词': 'Switch to “{1}”',
    '{n} 词，按遗忘曲线每天背': '{1} words, daily, with spaced review',
    '登录后成绩会保存，做错的题进错题本，没认出的词可以一键加进单词本。': 'Sign in to keep your scores, save your mistakes to your mistake log and add missed words in one tap.',
    '改成我的考试': 'Make this my exam', '设为我的考试': 'Set as my exam', '还没设定': 'Not set yet', '在准备哪个考试？': 'Which exam are you taking?',
    '设好考试和日期，这一页就是你的备考主页：倒计时、每天该背多少词、成绩走势和题型专练。': 'Set your exam and date, and this page becomes your exam home: countdown, words a day, score trend and question types.',
    '设定我的考试': 'Set my exam', '选一个考试开始': 'Pick an exam to start', '每套约 {n}–{n} 分钟': 'About {1}–{2} min a set',
    '我的考试：{x}。填上日期就能倒计时': 'My exam: {1}. Add the date for a countdown',
    '已改用「{x}」，明天起每天背 {n} 个新词': 'Switched to “{1}”: {2} new words a day from tomorrow',
    // 42-exam.js: a paper and its result
    '题目和解析由 AI 辅助编写': 'Questions and explanations written with AI help', '交卷': 'Hand in',
    '建议 {n} 分钟内完成；超时也可以交卷，只是会标出来。': 'Try to finish in {1} min. You can still hand in later; it will be marked.',
    '还有 {n} 题没做，再点一次交卷': '{1} not answered. Tap again to hand in',
    // a paper on a tablet, one question at a time (examPaged); 结束, 下一题 and 第 {n} 题 are in the other tables
    '再点一次离开，答案不保存': 'Tap again to leave. Answers are not kept', '题号': 'Questions', '上一题': 'Back',
    '共 {n} 题': '{1} in all', '标记，交卷前再看': 'Mark to check before handing in', '按 A–D 选 · ← → 换题': 'A–D to choose · ← → to move',
    '练习结果': 'Result', '{n} 题做对 {n} 题（{n}%）': '{2} of {1} right ({3}%)', '练习结果：{n} 题做对 {n} 题': 'Result: {2} of {1} right',
    '没认出的 {n} 个词': '{1} {1|word|words} you missed', '全部加进单词本': 'Add all to my words', '这些词都已经在单词本里了': 'These words are all in your words already',
    '要补的语法点': 'Grammar to work on', '错题已经放进错题本，这些点也排进了每天的计划。': 'Your mistakes are in your mistake log, and these points are in your daily plan.',
    '登录后错题会进错题本。': 'Sign in to keep mistakes in your mistake log.', '看语法和阅读的解析': 'Grammar and reading explanations',
    '✓ 答对：{x}': '✓ Correct: {1}', '✗ 答案：{x}': '✗ Answer: {1}', '原文依据：{x}': 'From the text: {1}',
    '再来一套': 'New set', '回到考试练习': 'Back to Exam practice',
    // 42-sprint.js: 今日's line, the word pace, the trend, the question types, my exam
    '没填日期': 'no date yet', '填上考试日期 ›': 'Add the exam date ›', '今天考试，加油': 'Exam day. Good luck', '还有 {n} 天': '{1} {1|day|days} left',
    '背词跟得上': 'Words on track', '背词跟不上': 'Words behind', '还没背这本考试词书': 'Not on the exam word book', '词书背完了': 'Word book done',
    '考试日期已经过了': 'The exam date has passed', '改考试或日期': 'Change exam or date', '今天就考试了，加油': 'Exam day. Good luck',
    '今天不背新词了。看看错题本里最近的错题，放松一点，按平时的节奏去考。': 'No new words today. Look over recent items in your mistake log, relax and take the exam at your usual pace.',
    '看错题本': 'Open mistake log', '背词节奏：词书背完了 ✓': 'Word pace: book finished ✓', '还没填考试日期': 'No exam date yet', '填考试日期': 'Add exam date',
    '还没有背词计划': 'No word plan yet', '背词节奏：跟得上 ✓': 'Word pace: on track ✓', '背词节奏：跟不上': 'Word pace: behind',
    '还没做过完整的一套。做完第一套，这里会出现分数；做满两套就能看出走势。': 'No full set yet. Your first score shows here; after two sets you can see a trend.',
    '成绩走势': 'Score trend', '总分': 'Total', '题型专练': 'Question types',
    '题型专练的题目是原创题，由 AI 辅助编写，按这个考试的题型和难度出，不是真题，也不取自任何真题或教辅。':
      "Original questions written with AI help in this exam's formats and level. They are not past papers and come from no exam or prep book.",
    '{n} 题，分 {n} 组': '{1} questions, {2} {2|set|sets}', '上次 {n}/{n}': 'last {1}/{2}', '还没做': 'not done', '阅读一篇': 'One reading',
    '这个考试难度的一篇原创短文，4 题；今日计划里的「考试小练」也会排到它': 'New text at this level, 4 questions',
    '考试练习 · 我的考试': 'Exam practice · My exam', '就是今天': 'today', '已经过了': 'passed', '（最近 {n} 套）': '(last {1} sets)',
    '完整一套': 'Full set', '其他考试（{n} 个）': 'Other exams ({1})',
    '设好考试和日期，「考试练习」会变成你的备考主页：倒计时、每天该背多少词、成绩走势和题型专练；考前最后四周，今日的计划会加上每周一套和这个考试的语法点。':
      "Set your exam and date, and Exam practice becomes your exam home: countdown, words a day, score trend and question types. In the last 4 weeks, Today adds a weekly set and this exam's grammar.",
    '在准备哪个考试': 'Which exam are you taking', '已改成不考试': 'Set to no exam', '考试日期（选填）': 'Exam date (optional)',
    '填上日期，就能算出每天要背多少个新词才来得及。': 'Add the date to see how many new words a day you need.',
    '今天就考试了。': 'The exam is today.', '这个日期已经过了。': 'That date has passed.',
    // 42-sprint.js: one set of a question type
    '考试小练': 'Exam drill', '第 {n} 空，点这里选': 'Blank {1}: tap to choose', '第 {n} 空': 'Blank {1}', '第 {n} 行': 'Line {1}',
    '选项（每个只用一次）': 'Options (use each once)', '标题（每个只用一次，有几个用不上）': 'Headings (use each once; some are extra)', '选标题': 'Pick a heading',
    '第 {n} 组，共 {n} 组': 'Set {1} of {2}', '还有 {n} 题': '{1} left', '清空这一空': 'Clear',
    '看原文（空里填的是答案）': 'See the text (blanks filled in)', '再做一组': 'Another set',
    // exam_types.py: how to do each question type (their names come in English from exam_sprint.TITLE_EN: 改错 is another word elsewhere)
    '先通读全文抓大意，再逐个空看前后搭配和上下文逻辑；选完把整段连起来再读一遍。': 'Read it all for the main idea, then check the words and logic around each blank. Read it through once more at the end.',
    '先看空后面那句话：对方怎么回答，往往就能反推出空里该说什么。选项比空多两个，用不上的是干扰项。': 'Look at the line after each blank: the reply often tells you what was said. Two options are extra.',
    '先读空前空后的句子，找代词、连接词和重复出现的词；7 个选项只用 5 个，每个只用一次。': 'Read the sentences around each blank; look for pronouns, linking words and repeated words. Use 5 of the 7 options, each once.',
    '先判断每个空要什么词性（名词、动词、形容词、副词）和形式，再按意思和搭配选；15 个词只用 10 个，每个只用一次。':
      'Decide the part of speech and form each blank needs, then choose by meaning and word partners. Use 10 of the 15 words, each once.',
    '先读题目划出关键词，再到段落里找意思相同、换了说法的句子；有的段落选两次，有的一次也不选。':
      'Mark key words in each statement, then find the same idea in other words. Some paragraphs are used twice, some not at all.',
    '先读全文把握结构，再看每个空和前后文的关系；7 个选项只用 5 个，每个只用一次。': 'Read it all to see its structure, then how each blank links to the text around it. Use 5 of the 7 options, each once.',
    '每题先看考的是语法结构还是词语搭配，再排除；做完看解析，弄清楚别的选项为什么不对。':
      'Decide if it tests grammar or word partners, then rule options out. Afterwards, read why the others are wrong.',
    '每行有一处错误：有的词用错了，有的词多余。点出错的那个词；正式考试还要写出改法，这里交卷后会给出改法。':
      'Each line has one error: a wrong word or an extra one. Tap it. In the real exam you also write the fix; here you see it after you hand in.',
    // 雅思 (雅思备考 1i): the new question types
    '先读题干划出关键词，回原文找对应的那一段；正确答案通常换了说法，原样照搬原文词句的选项要小心。': 'Mark the key words in the question, then find the matching part of the passage. The right answer is usually reworded; be careful with an option that copies the passage word for word.',
    '先读陈述划出关键词，再到各段里找意思相同、换了说法的句子；有的段落用两次，有的一次也不用。': 'Mark the key words in each statement, then find the paragraph that says the same in other words. A paragraph can be used twice, or not at all.',
    '摘要是对原文一部分的改写：先找到它对应原文的哪一段，再按空前后的词性和意思选；选项比空多，有几个用不上。': 'The summary rewrites part of the passage. Find that part first, then choose by the word class and meaning around each blank. There are more options than blanks.',
    '答案要从原文里原样找出来，不超过题目规定的词数，数字也算一个词；先看空要的是名词、数字还是日期，再回原文找。': 'Take each answer word for word from the passage, within the word limit (a number counts as one word). Decide first whether the blank needs a noun, a number or a date.',
    '每空不超过 {n} 个词，从原文里找，数字也算一个词。': 'No more than {1} words for each blank, from the passage. A number counts as one word.',
    '和原文一致选 TRUE，和原文矛盾选 FALSE，原文没提到选 NOT GIVEN。不要用常识判断，只看原文。':
      'TRUE if it agrees with the text, FALSE if it disagrees, NOT GIVEN if the text does not say. Judge by the text only.',
    '先读每段的第一两句抓主旨，再选最能概括全段的标题；标题比段落多，有几个用不上。':
      'Read the first sentence or two for the main idea, then pick the heading that covers the whole paragraph. Some headings are extra.',
    // 48-radar.js and ability_radar.py: the radar
    '去测': 'Test', '登录后可以设定目标、做能力测评，看到自己每一项离目标还差多少。': 'Sign in to set goals, take skill tests and see how far each skill is from its goal.',
    '还没测过': 'Not tested yet', '测过 {n} 项，还差 {n} 项': '{1} tested, {2} to go', '有 {n} 项该重测了': '{1} due for a retest', '六项都测过了': 'All 6 tested',
    '六项都测一遍': 'Test all 6 skills', '测剩下的 {n} 项': 'Test {1} more', '再测一次': 'Test again', '点一项的名字，测这一项': 'Tap a skill to test it',
    '每项 3–8 分钟，可以分几次测。': 'Each takes 3–8 min. Do them any time.',
    '先定一个目标': 'Set a goal first', '每一项想到什么水平？现在先按你开局选的目标和路线阶段来算，可以随时改。': 'What level do you want in each skill? For now it follows the target you chose at the start and your route stage. You can change it any time.',
    '每一项想到什么水平？现在先按比你的水平高一级来算，可以随时改。': 'What level do you want in each skill? For now it is one above yours; change it any time.',
    '每一项': 'Each skill', '调整目标 ›': 'Edit goals ›', '还没有数据': 'No data yet', '测一测': 'Test it', '重测': 'Retest',
    // the page on a tablet (99-zz-tablet-b5.css): three figures, the six rows, since last time, the one button
    '现在大约': 'Now about', '还没测': 'Not tested', '测过': 'Tested', '最该补': 'Work on', '六项': 'Six skills', '平时练习': 'From practice',
    '和上次比': 'Since last time', '先补{x}': '{1} first', '离目标最远': 'Furthest from your goal', '有分数的几项里，离目标最远': 'Furthest from your goal, of those with a score',
    '先测{x}': 'Test {1} first', '先练{x}': 'Practice {1} first', '先测': 'Test first', '先练': 'Practice first', '测过才知道离目标多远': 'A test shows how far your goal is', '去测{x}': 'Test {1}',
    '有分数的几项里，{x}离目标最远，每天的计划会多安排这方面的练习。': 'Furthest from its goal, of the skills with a score: {1}. Your daily plan gives it more practice.',
    '差距最大：{x}': 'Biggest gap: {1}', '{x}离目标最远，每天的计划会多安排这方面的练习。': '{1} is furthest from its goal, so your daily plan gives it more practice.',
    '雷达图上 100 分 = 稳定达到你设定的目标等级。分数是根据测评和平时练习做出的估计，用来安排学习，不是考试成绩。':
      '100 on the radar means you reliably reach your goal level. Scores are estimates from tests and practice, used to plan study. They are not exam scores.',
    '按平时练习估计': 'Estimate from practice', '近 45 天': 'Last 45 days', '{n} 项，含翻译和发音': '{1} skills, with translation and sounds',
    '登录后可以设定目标。': 'Sign in to set goals.', '← 能力雷达': '← Skills radar', '设定目标': 'Set goals', '每一项想到什么水平？': 'What level do you want in each skill?',
    '目标就是雷达图上的 100 分。可以每项不一样，比如“口语到 B1，阅读到 B2”。': 'Your goal is 100 on the radar. Skills can differ, such as Speaking B1 and Reading B2.',
    '全部设为': 'Set all to', '保存目标': 'Save goals', '目标已保存': 'Goals saved',
    // 48-radar.js: the four tests
    '登录后可以做能力测评。': 'Sign in to take skill tests.', '选一项，测 {n}–{n} 分钟': 'Pick one test: {1}–{2} min',
    '不用一次测完。建议每 4 周测一轮，雷达图会把两次的变化画出来。': 'No need to do them all at once. Test every 4 weeks, and the radar shows what changed.',
    '词汇用「测词汇量」，语法用起点小测；阅读和听力各有 2–3 段短文；口语录一段回答、写作写一小段，由 AI 按 CEFR 描述评分。':
      'Vocabulary uses the vocab test, Grammar a short level test. Reading and Listening have 2–3 short texts. For Speaking you record an answer, for Writing you write a short text; AI scores both by CEFR.',
    '阅读测评': 'Reading test', '听力测评': 'Listening test', '口语测评': 'Speaking test', '写作测评': 'Writing test', '← 能力测评': '← Skills test',
    '阅读测评结果': 'Reading test result', '听力测评结果': 'Listening test result', '口语测评结果': 'Speaking test result', '写作测评结果': 'Writing test result',
    '第 {n} / {n} 段': 'Text {1} of {2}', '第 {n} 段，最多 {n} 段': 'Text {1}, up to {2}',
    '听一段录音，然后回答四道题。最多听两遍，听的时候看不到原文。': 'Listen, then answer 4 questions. You can play it twice; the text stays hidden.',
    '现在学的材料按 {x} 挑。换了以后，文章、听力和每天的计划都按新的水平来。': 'Your texts are picked at {1} now. After the change, texts, listening and your daily plan follow the new level.',
    '用 {x} 学（现在 {x}）': 'Study at {1} (now {2})', '已换成 {x}': 'Switched to {1}',
    '听一段录音，然后回答两道题。最多听两遍，听的时候看不到原文。': 'Listen, then answer 2 questions. You can play it twice; the text stays hidden.',
    '录音由 AI 合成': '录音由 AI 合成 · AI voice', '▶ 播放录音': '▶ Play', '下一段': 'Next', '交卷，看结果': 'Hand in and see the result',
    '正在播放…': 'Playing…', '已经听了两遍': 'Played twice', '▶ 再听一遍': '▶ Play again', '已听 {n} / {n} 遍': 'Played {1} of {2}',
    '暂时没有合适的测评材料。': 'No suitable test text right now.', '开始回答': 'Start answering',
    '正在录音，说完再点一下': 'Recording. Tap again when done', '你的英文回答': 'Your answer in English', '用英文写……': 'Write in English…', 'AI 正在评估…': 'The AI is scoring…',
    '流利度': 'Fluency', '准确度': 'Accuracy', '发音清晰度': 'Clarity', '评分和建议仅供参考': 'Scores and tips are a guide only', '评分和建议由 AI 估计，仅供参考': 'Scores and tips are AI estimates, a guide only',
    'AI 听到的：': 'AI heard: ', '做得好：': 'Done well: ', '和上次差不多': 'About the same as last time', '差不多': 'About the same',
    '测别的项目': 'Test another', '看雷达图': 'See the radar',
  });
