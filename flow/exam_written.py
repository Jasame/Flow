"""四六级整套卷的写作题和翻译段落 (考试练习, PRODUCT-CHANGES 第 6 条, 2026-11-27). Flow 自编.

Every essay task and every Chinese paragraph here was written for 语流. None is taken or adapted from a past paper, a
test-prep book or any other source: they follow the exam's form only (an essay task with its word limits, a Chinese
paragraph on China's life and culture to put into English). The translation paragraphs are shorter than the exam's
(四级 140–160 字, 六级 180–200 字), so a set stays a practice set. The marking is writing_service's (写作批改): the essay
as a 四六级作文 (type cet), the paragraph as 中译英 (type zh2en).

Three of each per exam; a learner gets them in turn (exam_service.paper).
"""
SOURCE = 'Flow 自编'
# the exam's own word limits for the essay (shown with the task, and in the essay box's counter)
WORDS = {'cet4': (120, 180), 'cet6': (150, 200)}

WRITING = {
    'cet4': [
        {'id': 'cet4-w1', 'title': 'A Skill I Learned Outside Class',
         'prompt': 'Write an essay about a skill you learned outside the classroom. Explain how you learned it and why it matters to you.',
         'zh': '写一篇作文，讲一项你在课堂以外学会的本领：怎么学会的，为什么对你重要。'},
        {'id': 'cet4-w2', 'title': 'Part-time Jobs at College',
         'prompt': 'Some college students take part-time jobs during term time. Write an essay on whether this is a good idea. Give reasons and examples.',
         'zh': '有的大学生在学期中做兼职。写一篇作文，谈谈这样做好不好，并给出理由和例子。'},
        {'id': 'cet4-w3', 'title': 'Staying Close to Family',
         'prompt': 'Many students live far from home while at college. Write an essay on how they can stay close to their families.',
         'zh': '很多学生上大学离家很远。写一篇作文，谈谈他们怎样和家人保持亲近。'},
    ],
    'cet6': [
        {'id': 'cet6-w1', 'title': 'Learning from Failure',
         'prompt': 'Write an essay on why it matters to learn from failure. You may begin with a short example from your own life.',
         'zh': '写一篇作文，谈谈为什么要从失败中学习；可以从自己经历过的一件小事写起。'},
        {'id': 'cet6-w2', 'title': 'Short Videos and Attention',
         'prompt': 'Some people believe that watching short videos makes it harder to focus on long tasks. Write an essay giving your view, with reasons and examples.',
         'zh': '有人认为看短视频让人更难专注于需要很长时间的事。写一篇作文，说说你的看法，并给出理由和例子。'},
        {'id': 'cet6-w3', 'title': 'What Volunteering Gives',
         'prompt': 'Write an essay on what young people can gain from volunteer work in their own community. Support your view with examples.',
         'zh': '写一篇作文，谈谈年轻人在自己的社区做志愿者能有什么收获，并用例子说明。'},
    ],
}

TRANSLATION = {
    'cet4': [
        {'id': 'cet4-t1', 'title': '高铁',
         'zh': '中国的高速铁路发展很快。如今，很多城市之间坐高铁只要两三个小时。高铁不仅让出行更方便，也让更多人愿意在周末去别的城市看看。'
               '买票很简单，在手机上几分钟就能完成。有些上班族住在房价较低的城市，每天坐高铁去另一个城市上班。可以说，高铁正在改变人们的生活方式。'},
        {'id': 'cet4-t2', 'title': '饺子',
         'zh': '饺子是中国北方很受欢迎的食物，春节的时候更是少不了。一家人常常围坐在一起，一边包饺子一边聊天。'
               '饺子的馅有很多种，可以用肉，也可以用各种蔬菜。有的人家会在一个饺子里放一枚硬币，据说吃到它的人新的一年会有好运气。对很多人来说，饺子的味道就是家的味道。'},
        {'id': 'cet4-t3', 'title': '公园',
         'zh': '在中国的城市里，公园是人们休闲的好去处。每天早上，很多老人在公园里散步、打太极拳或者跳舞。'
               '到了周末，年轻的父母常常带着孩子来这里放风筝、做游戏。近年来，不少城市建了新的公园，大多数公园都免费开放。公园让忙碌的城市生活多了一份轻松。'},
    ],
    'cet6': [
        {'id': 'cet6-t1', 'title': '手机支付',
         'zh': '近十年来，手机支付在中国迅速普及。无论是在大商场购物，还是在街边小店买早餐，人们只需用手机扫一下二维码就能付款。'
               '这种方式既省去了找零的麻烦，也让小商户的经营更加便利。与此同时，如何保护个人信息和资金安全，也成了人们关心的问题。'
               '有关部门正在不断完善相关规定，让手机支付更加安全可靠。'},
        {'id': 'cet6-t2', 'title': '古镇',
         'zh': '中国南方有许多历史悠久的古镇，镇上小河穿过，石桥相连，保留着几百年前的老房子。过去，这些地方交通不便，很少有外人来访。'
               '如今，随着旅游业的发展，越来越多的游客来这里感受传统的生活。旅游给当地带来了收入，但也带来了噪音和拥挤。'
               '怎样在发展旅游的同时保护古镇原来的样子，是一个值得思考的问题。'},
        {'id': 'cet6-t3', 'title': '书法',
         'zh': '书法是中国独特的艺术形式，有两千多年的历史。古人用毛笔在纸上写字，不同的书写风格体现了不同的个性和时代特点。'
               '虽然今天人们大多用电脑和手机打字，但学习书法的人并没有减少。很多学校开设了书法课，让学生体会汉字的美。'
               '练习书法不仅能写出一手好字，还能让人静下心来，培养耐心。'},
    ],
}
