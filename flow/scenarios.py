"""The speaking route: role-play scenes from A2 to C1, the situations Chinese learners most need to handle.

Each scene is played with the AI through the existing dialogue endpoint (output_service.dialog with a scenario id):
the AI takes the other part, corrects one thing at a time, and sums up at the end. A scene counts as done once a
dialogue on it has been finished and summed up. All content is original.

Rounds (r28): a scene practised before comes back. Round 2 adds one harder requirement (CHALLENGE); from round 3 the
roles alternate: odd rounds swap them (the learner plays the shop assistant, the landlord…, with SWAP's goals), even
rounds bring back the challenge. Once every scene has been done, 「下一个」 (and the plan's speaking step) is a scene
practised at least REPEAT_DAYS ago, the one that went least well first, so speaking never drops out of the plan.
A round is a day on which the scene was finished.

Workplace scenes (WORKPLACE, 2026-11-27: a tester learning for 工作沟通 found no B1 one) are marked 职场 on the route.
Scenes written since then carry the corpus's mark (corpus_data/v5/SPEC.md v5.1): AI_ASSISTED, shown on the scene's page
as 「情景由 AI 辅助编写」; never 经人工审核 (nobody has read them through). `python3 tools/corpus_validate.py --scenes`
checks the format.
"""
import ui_lang

# id -> level, title, English title, AI's part, learner's part, brief (Chinese), scene for the AI (English), goals, useful expressions
SCENES = {
    'cafe-order': ('A2', '在咖啡店点单', 'Ordering at a café', '咖啡店店员', '顾客',
                   '你走进一家咖啡店，想点一杯热饮和一份吃的。店员会问你要什么尺寸、在这儿喝还是带走。',
                   'A small café. The barista greets the customer, takes the order, asks about size, milk and whether it is for here or to go, and tells the price.',
                   ['点一杯饮料，说清大小和要不要加奶', '加点一样吃的', '说清在店里吃还是带走，并付款'],
                   [('Could I have a …, please?', '我能要一杯……吗？'), ('For here, please. / To go, please.', '在这儿吃 / 带走'),
                    ('Can I pay by card?', '可以刷卡吗？'), ('That\'s all, thanks.', '就这些，谢谢')]),
    'ask-way': ('A2', '问路', 'Asking the way', '路人', '问路的游客',
                '你在一座陌生的城市，想去火车站。拦住一位路人问路，确认怎么走、要多久。',
                'A busy street in a city centre. A friendly local is asked the way to the railway station: about ten minutes on foot, straight on, left at the bank, past a park.',
                ['礼貌地打招呼并说明要去哪', '听懂路线，并复述确认', '问要走多久，最后道谢'],
                [('Excuse me, could you tell me how to get to …?', '打扰一下，请问……怎么走？'), ('Is it far from here?', '离这儿远吗？'),
                 ('So I go straight on and turn left at …?', '所以我直走，在……左转？'), ('Thanks for your help.', '谢谢你的帮助')]),
    'hotel-check-in': ('A2', '酒店入住', 'Checking in at a hotel', '前台接待', '住客',
                       '你预订了两晚的酒店，现在去前台办理入住。顺便问问早餐时间和 Wi-Fi。',
                       'A hotel reception desk in the evening. The receptionist checks the booking (two nights), asks for a passport, explains breakfast times and the Wi-Fi password, and gives the room key.',
                       ['说明你有预订、报上名字', '问早餐时间和 Wi-Fi', '确认退房时间'],
                       [('I have a reservation under the name …', '我用……的名字预订了'), ('What time is breakfast?', '早餐几点？'),
                        ('What\'s the Wi-Fi password?', 'Wi-Fi 密码是多少？'), ('What time do I need to check out?', '几点退房？')]),
    'see-doctor': ('A2', '看医生', 'At the doctor\'s', '医生', '病人',
                   '你感冒三天了，嗓子疼、有点发烧，去社区诊所看医生。说清症状和持续多久。',
                   'A general practitioner\'s room. The doctor asks about symptoms, how long they have lasted, allergies, and gives simple advice and a prescription.',
                   ['说清哪里不舒服、持续多久', '回答过敏和用药的问题', '问清药怎么吃、多久能好'],
                   [('I\'ve had a sore throat for three days.', '我嗓子疼了三天了'), ('I\'ve got a slight fever.', '我有点发烧'),
                    ('I\'m not allergic to anything.', '我没有什么过敏'), ('How often should I take it?', '这个药多久吃一次？')]),
    'flat-viewing': ('B1', '看房租房', 'Viewing a flat', '房东', '想租房的人',
                     '你在看一套出租公寓。问清房租包含什么、押金多少、能住多久，再决定要不要租。',
                     'A small furnished flat near a university. The landlord shows it, answers questions about rent, bills, deposit, contract length and neighbours, and asks a few questions about the tenant.',
                     ['问房租包不包括水电网', '问押金和合同期限', '提出一个顾虑并商量'],
                     [('Does the rent include bills?', '房租包括水电费吗？'), ('How much is the deposit?', '押金多少？'),
                      ('Would it be possible to …?', '有没有可能……？'), ('I\'d like to think about it.', '我想考虑一下')]),
    'return-item': ('B1', '退换货', 'Returning a faulty item', '店员', '顾客',
                    '你上周买的耳机一只耳朵没声音。带着小票去店里，说明问题，要求换货或退款。',
                    'An electronics shop. The shop assistant listens to the complaint about headphones bought last week (one side has no sound), checks the receipt, and offers a repair, an exchange or a refund with some conditions.',
                    ['说清买了什么、什么时候买的、出了什么问题', '说明你想要换货还是退款', '对店员的方案礼貌地回应'],
                    [('I bought these last week, but …', '我上周买的，但是……'), ('One side doesn\'t work.', '有一边不响'),
                     ('I\'d prefer a refund, if possible.', '如果可以，我更想退款'), ('Here\'s the receipt.', '这是小票')]),
    'group-project': ('B1', '小组作业分工', 'Dividing up a group project', '组员', '组员',
                      '你和一位同学要合作完成一个课程报告。商量谁负责哪部分、什么时候碰头、截止日期前怎么检查。',
                      'Two university classmates plan a group presentation due in two weeks. The classmate has opinions about who does the research and the slides, and is busy on Wednesdays.',
                      ['提出分工建议', '协调见面时间', '约定检查进度的方式'],
                      [('How about I take care of …?', '要不……我来负责？'), ('Does Thursday work for you?', '周四你方便吗？'),
                       ('Let\'s check in on Friday.', '我们周五碰一下进度'), ('That sounds fair.', '这样挺公平的')]),
    'phone-booking': ('B1', '电话预约', 'Booking by phone', '餐厅接待', '订位的人',
                      '你打电话给一家餐厅，为周六晚上六个人订位。有人不吃辣，还想要安静一点的位置。',
                      'A restaurant phone line. The host takes a booking for six on Saturday evening, says 7 pm is full but 6:30 or 8 is free, notes dietary needs, and asks for a phone number.',
                      ['说清人数、日期和时间', '提出特殊要求', '确认预订信息'],
                      [('I\'d like to book a table for six.', '我想订六个人的位子'), ('Is 7 o\'clock available?', '七点有位吗？'),
                       ('One of us doesn\'t eat spicy food.', '我们有人不吃辣'), ('Could you confirm that for me?', '能帮我确认一下吗？')]),
    'meet-colleague': ('B1', '自我介绍和寒暄', 'Meeting a new colleague', '隔壁组同事', '新员工',
                       '你第一天到新公司上班，在茶水间遇到隔壁组的一位同事。介绍一下自己，接着聊两句，再问问附近午饭去哪儿吃。',
                       'The office kitchen on the newcomer\'s first morning at a new company. A friendly colleague from the next team says hello, asks which team the newcomer has joined and what they did before, chats about the commute, and is happy to recommend somewhere for lunch.',
                       ['介绍自己：名字、加入哪个组、做什么', '接住对方的话聊两句，再问对方一个问题', '问午饭去哪儿吃，礼貌地结束聊天'],
                       [('Hi, I\'m … I\'ve just joined the … team.', '你好，我是……，刚加入……组'), ('What do you do here?', '你在这儿负责什么？'),
                        ('Is there anywhere good for lunch around here?', '附近有什么好吃的午饭吗？'), ('Nice to meet you. See you around!', '很高兴认识你，回头见！')]),
    'ask-for-help': ('B1', '请同事帮忙', 'Asking a colleague for help', '有经验的同事', '需要帮忙的人',
                     '你明天上午要交一份销售数据表，可是不会做数据透视表。去找一位熟悉表格的同事，说清要帮什么、什么时候要，再好好谢谢对方。',
                     'An open-plan office in the afternoon. The learner must finish a sales spreadsheet by tomorrow morning but does not know how to make a pivot table. An experienced colleague is busy with their own report but can spare fifteen minutes after four, or send a short guide.',
                     ['礼貌地开口，说清你需要什么帮助', '说明时间要求，约一个对方方便的时间', '表示感谢，并主动提出回报'],
                     [('Have you got a minute?', '你现在有空吗？'), ('I was wondering if you could help me with …', '不知道你能不能帮我……'),
                      ('Would after four work for you?', '四点以后你方便吗？'), ('Thanks, I owe you one.', '谢谢，欠你一个人情')]),
    'leave-handover': ('B1', '请假和交接', 'Asking for time off and handing over', '主管', '请假的员工',
                       '你下周三到周五要请三天假回老家办事。去找主管说明，回答主管的问题，说清手上的工作交给谁、怎么交接。',
                       'The manager\'s desk. The learner asks for three days off, next Wednesday to Friday, for a family matter. The manager is fine with it but asks who will cover the weekly client report and the supplier emails, and whether the learner can be reached if something urgent comes up.',
                       ['说清请假的日期和大概的原因', '说明手上的工作交给谁、怎么交接', '回答有急事能不能联系你，并约定下一步'],
                       [('Would it be OK if I took next Wednesday to Friday off?', '下周三到周五我能请假吗？'), ('Lin has agreed to cover the client report.', '林已经答应帮我做客户报告'),
                        ('I\'ll send you a handover note by Tuesday.', '我周二前给你发一份交接说明'), ('You can reach me by phone if it\'s urgent.', '有急事可以打我电话')]),
    'job-interview': ('B2', '求职面试', 'A job interview', '面试官', '求职者',
                      '你在面试一个市场助理的职位。介绍自己的经历，回答“你最大的缺点是什么”，最后问面试官一个问题。',
                      'An interview for a marketing assistant role at a mid-sized company. The interviewer asks about experience, a difficult situation, a weakness, and invites the candidate\'s questions.',
                      ['用一个具体例子介绍经历', '回答缺点问题，并说怎么改进', '问一个有质量的问题'],
                      [('In my last internship, I was responsible for …', '在上一份实习里我负责……'), ('One thing I\'m working on is …', '我正在改进的一点是……'),
                       ('What does a typical day look like?', '这个岗位平常一天是什么样的？'), ('That\'s a good question.', '这是个好问题')]),
    'call-opening': ('B2', '电话会议开场', 'Opening a conference call', '合作方项目经理', '会议主持人',
                     '你主持一个和海外合作方的线上会议。开场先确认对方听得清，说清会议目的、议程和时长；有人迟到、网络卡顿或临时要加议题时，稳住场面。',
                     'A video call with a partner company abroad. The learner hosts. The partner\'s project manager joins, mentions that a colleague is running five minutes late, has a choppy connection at one point, and asks to add an item about the delivery schedule to the agenda.',
                     ['打招呼，确认对方听得清，简单介绍参会的人', '说清会议目的、议程和时长', '处理一个临时情况（有人迟到、网络卡、要加议题），再把会议拉回正题'],
                     [('Can everyone hear me OK?', '大家都能听清吗？'), ('Shall we get started?', '我们开始吧？'),
                      ('The main aim of today\'s call is to …', '今天会议主要是为了……'), ('Sorry, you broke up a bit there. Could you say that again?', '抱歉，刚才你那边声音断了，能再说一遍吗？')]),
    'chase-progress': ('B2', '催进度', 'Chasing up late work', '设计部同事', '项目负责人',
                       '你负责一个产品页面上线，设计部的同事答应上周五交设计稿，到现在还没给。你去问进度，既不伤和气，又要拿到一个确定的时间。',
                       'A quick call between departments. The learner leads a product page that goes live in ten days. A colleague in the design team promised the final designs last Friday and has not sent them. The colleague is a little defensive, explains they were pulled onto an urgent campaign, and at first offers only "sometime next week".',
                       ['友好地开场，说明你在跟进什么', '说清这件事卡住了什么、为什么时间要紧', '拿到一个具体的交付时间，或者商量先交一部分'],
                       [('I just wanted to check in on …', '我想跟进一下……'), ('I know you\'ve got a lot on.', '我知道你手上事情很多'),
                        ('The thing is, we can\'t start testing until …', '问题是，……之前我们没法开始测试'), ('Would Wednesday be realistic?', '周三来得及吗？')]),
    'disagree-meeting': ('B2', '会上提出不同意见', 'Disagreeing in a meeting', '同事', '同事',
                         '开会时同事提议把产品发布提前两周。你认为测试时间不够，要礼貌地提出不同意见，并给出替代方案。',
                         'A team meeting. A colleague proposes launching a product two weeks early to beat a competitor. The learner thinks testing would be rushed. The colleague pushes back but is open to a compromise.',
                         ['先肯定对方的出发点', '说清你的顾虑和理由', '提出一个折中方案'],
                         [('I see where you\'re coming from, but …', '我理解你的出发点，但是……'), ('My concern is that …', '我担心的是……'),
                          ('What if we …?', '如果我们……怎么样？'), ('Could we meet halfway?', '我们能各让一步吗？')]),
    'client-delay': ('B2', '向客户解释延误', 'Explaining a delay to a client', '客户方采购经理', '供应商的项目负责人',
                     '你们答应客户月底交付的一批定制包装要晚一周。你打电话给客户，说明原因、道歉，给出新的时间和补救办法，并回应客户的不满。',
                     'A phone call to a client. The learner\'s company promised a batch of custom packaging by the end of the month, but a machine breakdown at the factory means it will be a week late. The client\'s purchasing manager is unhappy because their own product launch depends on it, asks what exactly went wrong and what the supplier will do, and will accept part of the order early or express shipping at no extra cost.',
                     ['说明来意，直接告诉对方会晚多久、新的时间是哪天', '说清原因并道歉，不推卸责任', '提出补救办法，回应对方的担心，并确认下一步'],
                     [('I\'m calling about your order of …', '我打电话是关于您订的……'), ('I\'m afraid there\'s been a delay.', '恐怕交货要推迟了'),
                      ('I completely understand your concern.', '我完全理解您的担心'), ('What we can do is …', '我们能做的是……')]),
    'landlord-repair': ('B2', '和房东协商修理', 'Getting a repair done', '房东', '租客',
                        '你的公寓暖气坏了一周，你已经发过两次消息。现在打电话给房东，要求尽快修好，并商量这几天的补偿。',
                        'A phone call. The tenant\'s heating has been broken for a week after two messages. The landlord is apologetic but says the engineer is busy; he can be persuaded to send someone sooner and offer something for the inconvenience.',
                        ['说清问题和已经等了多久', '坚定但礼貌地要求时间', '商量合理的补偿'],
                        [('I\'m afraid the heating still isn\'t working.', '恐怕暖气还是没修好'), ('It\'s been a week now.', '已经一周了'),
                         ('Would it be possible to send someone by …?', '能在……之前派人来吗？'), ('I think that\'s reasonable.', '我觉得这样合理')]),
    'presentation-qa': ('C1', '汇报后的答疑', 'Q&A after a presentation', '听众（部门主管）', '汇报人',
                        '你刚汇报完一个用户调研项目。主管提出尖锐的问题：样本够不够、结论是不是太乐观。你要有理有据地回应，承认局限。',
                        'After a presentation of user research (20 interviews, a survey of 300 people) recommending a redesign. A sceptical department head asks about sample size, bias and cost, and wants a clear next step.',
                        ['先复述并确认对方的问题', '用数据回应，同时承认局限', '给出明确的下一步建议'],
                        [('That\'s a fair point.', '这一点说得有道理'), ('To be clear, what we found was …', '准确地说，我们发现的是……'),
                         ('One limitation is …', '一个局限是……'), ('I\'d suggest we start with a small pilot.', '我建议先小范围试点')]),
}
ORDER = ('A2', 'B1', 'B2', 'C1')
WORKPLACE = frozenset({'meet-colleague', 'ask-for-help', 'leave-handover', 'job-interview', 'call-opening', 'chase-progress',
                       'disagree-meeting', 'client-delay', 'presentation-qa'})
AI_ASSISTED = frozenset({'meet-colleague', 'ask-for-help', 'leave-handover', 'call-opening', 'chase-progress', 'client-delay'})
AI_NOTE = 'AI 辅助编写'  # the corpus's word (SPEC v5.1 `ai`)
REPEAT_DAYS = 14

# 全英文界面: the two parts as an English page names them (listing); the AI is given the Chinese either way (pack)
ROLES_EN = {'咖啡店店员': 'Barista', '顾客': 'Customer', '路人': 'Local', '问路的游客': 'Visitor', '前台接待': 'Receptionist',
            '住客': 'Guest', '医生': 'Doctor', '病人': 'Patient', '房东': 'Landlord', '想租房的人': 'Renter', '店员': 'Shop clerk',
            '组员': 'Teammate', '餐厅接待': 'Host', '订位的人': 'Caller', '面试官': 'Interviewer', '求职者': 'Applicant',
            '同事': 'Coworker', '租客': 'Tenant', '听众（部门主管）': 'Department head', '汇报人': 'Presenter',
            # 职场情景 (0031)
            '隔壁组同事': 'Colleague from another team', '新员工': 'New hire', '有经验的同事': 'Experienced colleague',
            '需要帮忙的人': 'Colleague asking for help', '主管': 'Manager', '请假的员工': 'Employee taking leave',
            '合作方项目经理': "Partner's project manager", '会议主持人': 'Meeting host', '设计部同事': 'Design team colleague',
            '项目负责人': 'Project lead', '客户方采购经理': "Client's purchasing manager", '供应商的项目负责人': "Supplier's project lead"}

# round 2 (and later even rounds): one more thing to do, in Chinese, as the learner sees it
CHALLENGE = {
    'cafe-order': '问店员一个关于菜单的问题，比如有没有不含奶的饮品',
    'ask-way': '路线听完以后，用自己的话完整复述一遍再确认',
    'hotel-check-in': '提一个额外的请求，比如换一间安静的房间或者寄存行李',
    'see-doctor': '说清症状是怎么开始的、哪个时候最难受',
    'flat-viewing': '主动问房东一个问题，并且说出你最在意的一点',
    'return-item': '店员先给的方案你不满意，礼貌地说明理由，再争取一次',
    'group-project': '用上 2 个连接词（because、so、but……）说清你为什么这样分工',
    'phone-booking': '最后用一句话把订位信息完整复述一遍',
    'meet-colleague': '说一件你之前工作或学习里的具体小事，再用一个问题把话题交还给对方',
    'ask-for-help': '对方说现在很忙时，提一个让对方更省事的办法（比如只占用十分钟，或者先发个教程给你）',
    'leave-handover': '主动说出交接里可能出问题的一处，并说你打算怎么避免',
    'job-interview': '每个回答都举一个具体的例子',
    'call-opening': '开场时用 first … then … finally … 把议程分成几部分说清，并说好每部分大概多久',
    'chase-progress': '对方说「下周吧」时不接受模糊的时间：提出一个具体日期，并给一个让对方做得到的办法',
    'disagree-meeting': '先复述对方的提议，再说你的方案，并说出一个可以量化的理由',
    'client-delay': '客户追问「怎么保证不会再晚」时，给出一个具体的保证（比如每天发进度、指定一个联系人）',
    'landlord-repair': '把你的要求说成一个具体的期限，并提一个对方也能接受的折中',
    'presentation-qa': '每个回答都先用一句话直接回答，再补充数据或理由',
}
# odd rounds from 3: the learner takes the AI's part; these are the learner's goals then
SWAP = {
    'cafe-order': ['问顾客想喝什么、要多大杯', '推荐一样吃的', '问清在店里吃还是带走，说出价格'],
    'ask-way': ['听懂对方要去哪', '用 straight on、turn left 这样的说法指路', '说清大概要走多久'],
    'hotel-check-in': ['确认预订和入住几晚', '说明早餐时间和 Wi-Fi', '交代退房时间'],
    'see-doctor': ['问清哪里不舒服、多久了', '问有没有过敏', '给出简单的建议和吃药方法'],
    'flat-viewing': ['介绍房子的优点', '回答房租、押金和合同期限', '问对方一两个关于入住的问题'],
    'return-item': ['问清买了什么、什么问题', '查看小票', '给出维修、换货或退款的方案'],
    'group-project': ['提出你想负责的部分', '说出你哪天没空', '同意一个检查进度的时间'],
    'phone-booking': ['问清人数、日期和时间', '说明七点已满，提供别的时间', '记下特殊要求并要电话号码'],
    'meet-colleague': ['主动打招呼，介绍你自己和你的组', '问新同事之前做什么、上班远不远', '推荐一个吃午饭的地方'],
    'ask-for-help': ['说你手上也在忙，问清对方要帮什么', '给出一个你方便的时间或别的办法', '确认约好的时间和地方'],
    'leave-handover': ['问清请假的日期和原因', '问手上的工作谁来接、怎么交接', '问有急事怎么联系，然后同意请假'],
    'job-interview': ['请对方介绍经历', '问一个难处理的情况', '邀请对方提问并回答'],
    'call-opening': ['确认声音清楚，说你的同事会晚几分钟', '在某个时候说你这边网络不好', '请求在议程里加一项：讨论交付时间'],
    'chase-progress': ['解释你被临时拉去做一个紧急项目', '先只给出一个模糊的时间', '被说服后答应一个具体日期，或者先交一部分'],
    'disagree-meeting': ['提议把发布提前两周', '说出提前的好处', '对方提出顾虑时，讨论一个折中'],
    'client-delay': ['问清到底晚多久、为什么', '说明这会耽误你们的产品上市，表达不满', '说出你能接受的补救条件，并要求对方书面确认'],
    'landlord-repair': ['先道歉并说明维修工很忙', '被说服后给出一个更早的时间', '提出一点补偿'],
    'presentation-qa': ['追问样本够不够、有没有偏差', '问成本', '要求一个明确的下一步'],
}


def mode_of(round_no):
    """'first' (round 1), 'challenge' (even rounds) or 'swap' (odd rounds from 3)."""
    return 'first' if round_no <= 1 else 'challenge' if round_no % 2 == 0 else 'swap'


# 像真人 (owner, 2026-11-24: 「语音比较僵硬，回复速度比较慢，不像真人」): each AI role has a way of talking, told to the model
# in English, and a voice: 'f' or 'm' here, the accent from the learner's 朗读声音 (us / uk). In a swapped round the AI plays
# the learner's usual part, in the other voice.
PERSONA = {
    'cafe-order': ('a busy but cheerful barista: quick, friendly, short questions', 'f'),
    'ask-way': ('a helpful local in a bit of a hurry: gives directions in small steps and uses landmarks', 'm'),
    'hotel-check-in': ('a polite, efficient front-desk receptionist', 'f'),
    'see-doctor': ('a calm, patient GP who asks one clear question at a time', 'm'),
    'flat-viewing': ('a chatty landlord who likes the flat and answers honestly when pressed', 'm'),
    'return-item': ('a shop assistant who follows the store policy but wants to help', 'f'),
    'group-project': ('a classmate who is easy-going but busy this week', 'm'),
    'phone-booking': ('a restaurant host on the phone: brisk, and reads details back to check them', 'f'),
    'meet-colleague': ('a friendly colleague who enjoys a chat and makes newcomers feel welcome', 'f'),
    'ask-for-help': ('a helpful but busy colleague in the middle of their own report', 'm'),
    'leave-handover': ('a fair, practical manager who says yes but wants the work covered', 'f'),
    'job-interview': ('a friendly but probing interviewer who asks for specific examples', 'm'),
    'call-opening': ('a polite overseas project manager who is friendly but keen to use the time well', 'm'),
    'chase-progress': ('a stretched designer who gets a little defensive but responds to understanding and clear reasons', 'f'),
    'disagree-meeting': ('a colleague attached to their own plan, but open to good reasons', 'f'),
    'client-delay': ('a client\'s purchasing manager under pressure and annoyed, but reasonable when given a clear plan', 'm'),
    'landlord-repair': ('a landlord who tries to put things off but gives way to firm, polite pressure', 'm'),
    'presentation-qa': ('a sharp department head who asks pointed questions about the data', 'f'),
}


def voice_for(sid, mode, learner_voice):
    """The AI role's voice in this round: its gender (PERSONA, the other one when swapped), the learner's accent."""
    g = PERSONA.get(sid, ('', 'f'))[1]
    if mode == 'swap':
        g = 'm' if g == 'f' else 'f'
    return ('uk' if str(learner_voice or '').startswith('uk') else 'us') + '-' + g


def pack(sid, mode='first'):
    """A scene in the shape the dialogue code expects of a material; mode 'challenge' adds round 2's requirement,
    'swap' gives the learner the other part (and its goals)."""
    s = SCENES.get(sid or '')
    if not s:
        return None
    level, title, title_en, ai, me, brief, scene, goals, useful = s
    persona = PERSONA.get(sid, ('', 'f'))[0]
    if mode == 'swap':
        ai, me, goals = me, ai, SWAP[sid]
        persona = f'an ordinary person in this part ({ai}): relaxed and natural, not an expert'
    body = (f'Scene: {scene}\nThe AI plays: {ai}. The learner plays: {me}.\nThe learner\'s goals: ' + '；'.join(goals) +
            ('' if mode == 'swap' else '\nUseful expressions: ' + '; '.join(u[0] for u in useful)))
    # written to the AI (its prompt calls the AI 你): 「你扮演{me}」 here had the AI take the learner's part (语流, 2026-11-27)
    # the goals and the extra requirement are written to the learner: in them 「你」 is the learner, never the AI
    task = f'情景对话：{title}。学习者扮演{me}，你扮演{ai}。学习者的目标（写给学习者的，里面的「你」指学习者）：' + '；'.join(goals)
    if mode == 'swap':
        body += '\nThis round the roles are swapped: the learner plays the part the AI usually plays. Ask and answer as that character would.'
    if mode == 'challenge':
        body += '\nThis round the learner has one extra requirement (in Chinese): ' + CHALLENGE[sid]
        task += '。学习者这一轮多一条要求（写给学习者的，「你」指学习者，不是你）：' + CHALLENGE[sid]
    return {'id': 'scene-' + sid, 'title': title, 'title_en': title_en, 'body': body, 'cefr': level, 'level': level,
            'speaking': task, 'mode': mode if mode in ('challenge', 'swap') else 'first', 'challenge': CHALLENGE[sid] if mode == 'challenge' else '',
            'persona': persona, 'sid': sid, 'ai': ai, 'me': me}


def _history(c, uid):
    """{scene id: {'rounds': days it was finished, 'last': when, 'score': the last round's score}}."""
    import datetime, next_service as nx
    out = {}
    if not uid:
        return out
    for pk, score, t in c.execute("SELECT pack, score, created FROM next_skill_events WHERE user_id=? AND kind='dialog' AND pack LIKE 'scene-%' "
                                  "ORDER BY created", (uid,)):
        h = out.setdefault(pk[6:], {'days': set(), 'last': 0, 'score': None})
        h['days'].add(datetime.datetime.fromtimestamp(t, nx.TZ).date()); h['last'] = t; h['score'] = score
    return {k: {'rounds': len(v['days']), 'last': v['last'], 'score': v['score']} for k, v in out.items()}


def mode_for(c, uid, sid):
    """The mode of this learner's next round of a scene (see mode_of)."""
    return mode_of(_history(c, uid).get(sid, {'rounds': 0})['rounds'] + 1)


def pace(heard, corrected):
    """How the AI should pitch its next line, from the learner's answer: 'easier' when it was very short or short with
    a mistake, 'harder' when it was long and needed no correction, else 'same'. The same rule is in the AI's prompt."""
    import next_service as nx
    n = len(nx.WORD.findall(heard or ''))
    return 'easier' if n < PACE_SHORT or (corrected and n < PACE_MID) else 'harder' if n >= PACE_LONG and not corrected else 'same'


PACE_SHORT, PACE_MID, PACE_LONG = 4, 8, 10  # words in the learner's answer


def listing(c, uid, level=None, now=None):
    import time
    now = now or time.time()
    hist = _history(c, uid)
    items = []
    en = ui_lang.lang() == 'en'  # an English page: the scene's English name alone, the parts in English
    part = lambda r: ROLES_EN.get(r, r) if en else r
    for k, s in sorted(SCENES.items(), key=lambda kv: ORDER.index(kv[1][0])):
        h = hist.get(k, {'rounds': 0, 'last': 0, 'score': None})
        mode = mode_of(h['rounds'] + 1)
        items.append({'id': k, 'level': s[0], 'title': s[2] if en else s[1], 'title_en': '' if en else s[2], 'ai': part(s[3]), 'me': part(s[4]), 'brief': s[5], 'goals': s[7],
                      'useful': [{'text': u[0], 'meaning': u[1]} for u in s[8]], 'done': h['rounds'] > 0, 'rounds': h['rounds'],
                      'round': h['rounds'] + 1, 'mode': mode, 'challenge': CHALLENGE[k] if mode == 'challenge' else '',
                      'swap_goals': SWAP[k] if mode == 'swap' else [], 'work': k in WORKPLACE,
                      'written': AI_NOTE if k in AI_ASSISTED else ''})
    lv = level if level in ORDER else 'A2' if level == 'A1' else 'B1'  # A1 (起步): the easiest scenes, never B1's
    near = lambda x: (abs(ORDER.index(x['level']) - ORDER.index(lv)), ORDER.index(x['level']))
    # next: the first scene not done at the learner's level, then the levels around it; once all are done, a scene
    # practised REPEAT_DAYS or more ago (the one that went least well first), else the one practised longest ago
    fresh = sorted((x for x in items if not x['done']), key=near)
    if fresh:
        nxt = fresh[0]['id']
    else:
        rested = [x for x in items if hist[x['id']]['last'] <= now - REPEAT_DAYS * 86400]
        nxt = (min(rested, key=lambda x: (hist[x['id']]['score'] if hist[x['id']]['score'] is not None else 1, near(x)))['id'] if rested
               else min(items, key=lambda x: hist[x['id']]['last'])['id'])
    done = sum(1 for x in items if x['done'])
    return {'items': items, 'next': nxt, 'done': done, 'total': len(SCENES), 'round_two': done == len(SCENES)}
