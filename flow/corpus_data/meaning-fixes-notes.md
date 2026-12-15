# 释义修订记录（meaning-fixes.json）

`meaning-fixes.json` 里的释义是人工逐条写的，覆盖 ECDICT（MIT）给词卡和查词用的释义
（`next_service.build_dictionary()` 最后一步）。改完要运行 `python3 tools/build_dictionary.py` 重建
`dictionary-flow.json`，测试和 `deploy.sh` 都会检查它是否最新。

## 检查命令

```bash
python3 tools/audit_meanings.py                     # 各类问题的数量，按词书分（core mid high cet4 cet6 ky）
python3 tools/audit_meanings.py --without-fixes     # 假设没有 meaning-fixes.json 时的数量（修订前）
python3 tools/audit_meanings.py --list noun-first --book mid   # 列出被标记的词，词频高的在前
python3 tools/audit_meanings.py --min-rank 0        # 连最常用的 150 个词也算上（基础词书默认跳过它们）
```

检查项是启发式的，只用来找候选词，最后都要人看：`artefact`（\r、反斜杠、方括号、`vt.vi.` 这类残留）、
`domain-tag`（[计] [医] 等领域标签）、`letter-abbr`（字母、缩写义排在前面）、`tech-sense`（混进日常词的计算机术语，
如 handle 的「句柄」）、`no-pos`（某一行没有词性，卡片上每个「；」单独成行）、`noun-first`（参考词表认为主要词性不是名词，
却把名词排在第一；人工审过的词不再计入）、`rare-first`（首义带〔古〕〔俚〕等标记）、`long`（超过 90 字或一个词性下超过 8 个义项）、
`duplicate`（同一行义项重复、同一词性出现两次）、`no-phonetic`（没有音标）。

## 2026-11 这一轮

先审学习者真正在背的六本词书（core、mid、high、cet4、cet6、ky，按词频从高到低），新增 1528 条（原有 84 条未改动，共 1612 条）：

- 基础词书（rank 150–2000）逐词看了一遍，改了 881 条；最常用的 150 个词（查词时最常碰到）改了 49 条；
  进阶词书 306 条、高阶和只在四六级、考研词书里的词 281 条，只修被标记且确实误导的；
  另有 11 条是做专四、专八词表时发现的（browser 只有「吃嫩叶的动物」、prom、pence 等），不在这六本词书里。
- 主要问题和改法：
  - 词性顺序：ECDICT 习惯把名词放第一，start 首先显示「n. 惊起」、keep「n. 生计」、can「vt. 装罐」。改为最常用的词性在前。
  - 罕见或错误的首义：natural「n. 白痴」、mere「n. 小湖」、tidy「n. 椅子的背罩」、stale「n. 尿」、kill「小河」、
    must「未发酵葡萄汁」、hardly「刚刚」、customer 只有「消费者」、sorry 没有「抱歉」。
  - 混进来的 DOS 命令说明和计算机术语：choice、sort、copy、find、exit、cat、aim 后面整句的命令说明，
    handle「句柄」、form「表单」、break「分隔符」、leader「前导字符」、register「寄存器」。
  - 残留：[计] 等领域标签、`vt.vi.`、`n.荒野` 缺空格、「pass的过去分词」这种没词性的行。
  - 太长：turn、cut、play 等一个词性下十几个义项，压到 3–7 个日常义项。
- 写法（和原有 84 条一致）：`词性. 义项, 义项；词性. 义项`；词性用 n. v. adj. adv. prep. conj. pron. aux. int. num. art. abbr.，
  及物与不及物合并写 v.；搭配和说明放全角括号里（「（be able to）」「（读 /led/）」）；词形说明单独一行
  「（lose 的过去式和过去分词）」；不用半角分号（前端遇到 ; 也会换行）。只参考 ECDICT（MIT）和常识自行撰写，
  没有抄任何商业词典或词典 App。

修订前后（rank > 150 的 8354 个词，修订前包含原有 84 条）：

| 问题 | 全部 | core | mid | high | cet4 | cet6 | ky |
|---|---|---|---|---|---|---|---|
| 被标记的词 | 1119 → 262 | 304 → 18 | 367 → 66 | 249 → 80 | 631 → 132 | 785 → 198 | 769 → 183 |
| artefact | 16 → 0 | 1 → 0 | 1 → 0 | 8 → 0 | 3 → 0 | 8 → 0 | 2 → 0 |
| domain-tag | 9 → 0 | 1 → 0 | 1 → 0 | 7 → 0 | 2 → 0 | 2 → 0 | 1 → 0 |
| tech-sense | 16 → 0 | 10 → 0 | 4 → 0 | 2 → 0 | 9 → 0 | 10 → 0 | 10 → 0 |
| no-pos | 76 → 0 | 13 → 0 | 20 → 0 | 32 → 0 | 15 → 0 | 21 → 0 | 17 → 0 |
| long | 142 → 0 | 67 → 0 | 41 → 0 | 20 → 0 | 80 → 0 | 89 → 0 | 79 → 0 |
| duplicate | 35 → 1 | 19 → 0 | 7 → 0 | 7 → 1 | 21 → 0 | 26 → 1 | 27 → 1 |
| noun-first | 896 → 247 | 236 → 18 | 308 → 64 | 188 → 78 | 538 → 126 | 672 → 190 | 677 → 181 |

## 2026-11-24 第二轮：全部 17 本词书

`tools/audit_meanings.py` 改为审计选词书页上的全部词书（`vocab_service.registry()`：按词频、四六级考研、出国三本，
加上专四、专八、中考、高考、学术、商务这些数据词书）。审计时有 1,211 个词被标记，其中 1,207 个不在 meaning-fixes.json 里。
按字母分成四批逐词看过：改写 1,182 条，另有 25 条原样确认（照抄进 meaning-fixes.json，算作已审），共 2,819 条。

- 主要问题：
  - 没有词性的行：429 个，多数是 ECDICT 用「；」隔开义项，或者只剩一行「burn的过去式和过去分词」；
  - 名词排第一：619 个；
  - 残留字符和领域标签：159 个。
- 典型错误：cola 只有「结肠, 冒号」，coursework 是一句关于研究生录取的话，hotdog 只有「卖弄」，mum 是「菊花」，
  forty-eight 是「两天假日」，husky 是「爱斯基摩人」，ohp 是「高架发射」。
- 写法同第一轮。名词排不排第一按词的实际用法定：确实以名词为主的（dream、salary、uniform）只清理不调序。
- 音标：meaning-fixes.json 新增 `phonetics`（`build_dictionary()` 的最后一步）。补上 ECDICT 缺的 69 个音标，
  并改正几个明显错的（pouring [por]、puffing [pufiŋ]、payback [ˈpebæk]），共 77 个。

修订后，rank > 150 的 20,611 个词里只剩 4 个被标记：ie、etc、mm、ohp，它们的主要用法本来就是缩写。
`test_meaning_fixes` 的审计测试现在覆盖全部词书。

## 2026-11-24 词条拼写和音标

- 拼错的词条：`next_service.HEADWORD_FIXES` 把 reservior 并进 reservoir（四级标签一起转过去，四级词书里现在是正确拼写），
  saut 改成 saute（释义注明也写作 sauté）。专八因此少了 saut 一个词（4,892 词）。
- ECDICT 有的音标用 ^ 代替 ɡ（postgraduate、glandular、fungi 等 24 个词），`_ec_phonetic()` 统一换成 ɡ。
- 32 个 -ing 词的音标原来只是原形的读音（changing [tʃendʒ]、buying [bai]），另有 umm、thirds、web-based 等 9 个明显错的，
  在 `phonetics` 里逐个写对，现在共 117 条。

## 2026-11-27 学习者反馈

- hi 只有「喂」（打电话的说法），改成「你好, 嗨」；toilet 去掉古义「梳妆」。
- 商务英语（BSL）词书里的词，ECDICT 只留了日常义或把经济义标成 `[经]`（被 `_ec_meaning()` 去掉）：equity「公平」、
  dividend「被除数」、portfolio「皮包」、sponsorship「教父的地位」。释义是全站共用的，所以把今天最常用的商务义放前面，
  原来的常用义留在后面：equity 股本、股权，dividend 股息、红利，portfolio 投资组合、作品集，sponsorship 赞助。
- 卡片上的「雅思 · GRE」是 ECDICT 的考试标签（这个词在哪些考试词表里），和正在背哪本词书无关，没有改。

## 2026-12-08 单词配图样词

- 给单词配图逐个核对样词时，发现卡片上的第一个释义不对或不常用：kettle「茶壶」（烧水的是水壶，茶壶是 teapot）、
  puddle「小池」、faucet「龙头」（单看像「龙的头」或「领导」）。改成水壶、水坑、水龙头。
- 同一批词里顺手修了不常用的说法：wallet「皮夹」→ 钱包、elephant「象」→ 大象、ladder「梯」→ 梯子、curly「拳曲的」→ 卷曲的；
  tow、yawn 原来名词在前，改成动词在前（这两个词通常作动词用）。

## 2026-12-09 单词配图标出的释义（第一批）

- 给单词配图打标签时标出了 1,282 个释义可疑的词。按词频看了前 100 个，逐条复核，其中 73 个要改，这里改了 69 个：
  - 首义错或主要意思缺了：actor 只有「男演员」、teen「愤怒, 悲哀」、counter「计算器」在前、scary「容易受惊的」、
    monitor 缺「显示器」、gay 首义「欢快的」、mall「林荫路」、pm「出纳员」、ms「美国微软公司」、a「第一个字母 A」加一串计算机缩写，等等；
  - 意思都在、只是第一个不常用：protect、cap、quit、scholarship、jeans、slope、icon，常用义提到前面；
    medication、frustration、running 原来缺「药物」「沮丧」「跑步」，补上并放在前面。
- 原来的常用义大多留在后面（mall 留「林荫路」，hip 去掉「忧郁」「喝彩声」这类古义）。hispanic 用「西班牙语裔的」，不写「拉丁裔」（那是 Latino）。
- lay、bear 早已在这里改过，这次不动。
- 词典里的 1 和 0 两个词条不是单词（参考词表把 true/false 记成了 1/0，释义是「真实的」「伪造的」），
  由 `next_service.NOT_WORDS` 在建词典时去掉。它们从没进过任何词书（词书只收字母词，至少两个字母）；
  学员卡片自己存释义，查词也只匹配字母，所以不碰学员数据。

## 2026-12-09 单词配图核图时标出的释义（第二批）

- 给第二批和第三批单词插图核图时，有些图本身画对了，卡片上却没有那个意思，或者第一个意思不常用、和图对不上。这里改了 49 个：
  - 卡片上没有图上的常用义：comforter 缺「被子」、lifesaver 缺「救生圈」、pylon 缺「高压线铁塔」、roundabout 缺「环岛」、
    topping 缺「配料, 浇头」、marshmallow 只有「药用蜀葵」、copier 只有「誊写者」、pothole 只有「壶穴」、pallet 缺「托盘」、
    paprika「红灯笼辣椒」（应是红辣椒粉）、patty 缺「肉饼」；
  - 第一个意思不常用：lifeguard「卫兵, 禁卫军」、queue「辫子」、harrow「哈罗公学」、cornet「圆锥形纸袋」、cutlery「刀剑制造业」、
    sectional「部分的」、conservatory「保存性的」、lint「绷带用麻布」、dispenser「分配者」、loon「懒人」、peddler「(毒品)小贩」、
    itchy「渴望的」、feeder「饲养者」、windbreaker「防风林」、hump「驼背」、stylus「铁笔」，常用义提到前面；
  - 错字和怪说法：grapefruit「葡萄轴」、bandanna「一各印花大手帕」、garret「层顶层……头」、gadfly「形似苍蝇」、lacy「丝带的」、
    clover「红花草」、eraser「擦子」、dandelion「药蒲公英」、candlestick「蜡杆」、carafe「卡拉夫瓶」、mri 的「Magnatic」；
  - cyclone 原来是「龙卷风」，改成「气旋」（龙卷风是 tornado）；paddy 去掉对爱尔兰人的蔑称和「警察」。
- pop-up 补了「弹出窗口, 快闪店」，同时保留「自动弹起的」（插图画的是弹出吐司的烤面包机）。

## 2026-12-09 单词配图核图时标出的释义（第三批）

- 核图时有 120 个词因为「卡片释义和图对不上」把图扣下了。建议的释义又过了一轮反驳评审：63 条照用，57 条修改，主要是合并重复的词性，以及补回考试常用的意思（bolster「加强」、crow「自鸣得意」、parallel「同时发生的」、mousse「摩丝」等）。改好的 117 条写进来，这些词的图随后放出。
- 改法和第二批一样：
  - 补上图里画的常用义：adapter「转接头」、aerosol「喷雾罐」、puzzle「拼图」、janitor「清洁工」、microwave「微波炉」、marker「记号笔」；
  - 不常用的第一个意思往后放：adorable、barren、cart、reel、shuffle、whisk；
  - 改正错误的意思：mascara 原来是「染眉毛油」，clarinet 去掉「竖笛」，minivan 原来写成货车。
- skip、spoke、tissue 三个词不改：卡片上的第一个意思（跳过；speak 的过去式；纸巾）就是学习者最常用的，图画的是不常用的那个意思，所以图继续不放。

## 还没做的

- 1,282 个可疑词里还剩约 1,140 个，按词频每批 200 个左右继续。

- 目前没有已知的机械问题；审计还剩 ie、etc、mm、ohp 四个按缩写使用的词。

## 2026-12-09 全量重核（B7 两个模型 + 复判，B2 抽样审查）

- 用户把释义准确率定为头号指标，全部释义重核一遍。B7 用两个模型各核全部 21,063 个词，两边都说有问题、改法一致的直接采用，有分歧的交给复判；Sonnet 抽查 10%（错误率 1.2% 和 1.7%，抽到的错已改）。结果在共享笔记 meaning-recheck/。
- 要改的 5,143 条，B2 先做机器检查：对得上现在的释义、没有重复、都是词典里的词；格式按本文件的规矩统一（没有词性的半句并到前一个词性里，全角逗号改成「, 」，英文括号改中文括号，pl. 改 n.）。
- 独立审查（8 个审查员）：随机抽 360 条（两边一致 120、复判 240），更好 336、差不多 4、两边都有毛病 19（用审查员给的写法）、更差 1（niggard，保留原样）。和以前手改重合的 49 个词单独审：明显更好的 32 个采用，9 个合并两边的长处，8 个保留手改（lay、pussy、clover、sleet、seminate、guy、topping；retard 只把「延迟」改成「延缓」）。
- 冒犯、粗俗的义项：有无害常用义的词，无害义放前面（dick、fagot），retard 不加辱称义；粗俗、冒犯义都带标注。
- 一个词里既有现代义又有标「古」「旧」的整段词性的，去掉古旧那一段（30 个，如 habit、witch、plight、relive）；本身就是古词的（thee、hie 等）保留标注。
- 没收的 7 条（词性写法不合规矩：non、pre、mega、thy、whichever、his/her、bring about）保留原释义，留给下一轮手改。
- 没核出结论的 40 个词见 meaning-unverified.txt，页面上显示「释义核对中」（#779）。
- 补核（B7，每次一个词、两个模型、分歧再复判）：没核出结论的 40 个词和词性不合规的 7 条全部有了结论，改 22 个、保留 25 个；词性只用规定的词性表（non、pre、mega、thy、whichever、bring about 已改，his/her 本来就是 pron.）。frigidity 无害义放前面。所以「释义核对中」的名单不用填了（#779 关掉）。
- 12-09 晚（B2，A0 让查缩写和「公司」排第一的义项）：ms 已是「女士」（0f624afa，r43 起两个站都是）；常用缩写（pm、ie、etc、ad、pc、tv、ok、vs、mr、mrs、atm、cd、dvd 等）首义都对。按首义是公司、组织、品牌筛词书里的词，只有 dairy 把「牛奶公司」排在第一，改成乳制品在前。原始的 ecdict-flow.json 不改（ECDICT 原文）；读释义要用 nx.dictionary() 或 dictionary-flow.json，不要直接读 ecdict-flow.json。

## 2026-12-15 音标改成英式（B2）

- 起因：参考词表里混着美式音标，多数用的是美国词典的 KK 写法：e 就是 /eɪ/，o 就是 /əʊ/，i 就是 /iː/，ɔ 就是 /ɔː/。照英式读会读错：aids 写成 [edz]，folded 写成 [fold]。
- 改了 991 个词，写进 meaning-fixes.json 的 `phonetics`（117 → 1108 条）。其中 893 个是美式写法；98 个不是口音问题，是音标本身写错了：写成了词的另一个形式（hated、used、closer）、掉了音或多了音（outraged、waxed、glistening）、双括号（elite）。标了「英」，后面的音标就得是对的，所以一起改了。
- 第一次估的约 450 个偏少。没算上的有：不标长音的（seal [sil]）、用 ɛ 的、class 一类词里写 æ 的、ʊ 当 /uː/ 用的（improved [ɪmˈprʊvd]）、wh 写成 hw 的，和用普通写法写的美音（hot [hɑːt] 这一类）。
- 942 个在语流的词书里，369 个在考试词书里（中考到 GRE、专四专八），65 个在最常用的 5000 词里。
- 逐个手写，没有整批照抄 ECDICT，也没有让模型批量生成。写完后核了三遍：和 espeak 的英式读音比，不同的逐条看；和词卡上的释义对（缩写、一词两读）；另由独立审查逐条核，里面混进故意写错的来试他们看得细不细：第一批 825 条，30 个全找出来；第二批 166 条，12 个找出 11 个，所以又换人看了第二遍，14 个找出 13 个。漏的两个（surgeon、muscle）都是辅音错，和 espeak 比时会显出来。真词条改了 5 个（apr、lowering、preschooler、you-all、closer）。
- 旧的英式写法不算错，没有动：i 当 ɪ、ɔ 当 ɒ、əː、ei、ai、əu。
- 误报，不用改：理由写在 tools/audit_phonetics.py 的 `REVIEWED`。拿不准、没有改：heh；petulant 和 petulance 的 [ˈpetʃə-]（另一种读法是 [ˈpetjʊ-]，两种都有人用）。
- 检查：`python3 tools/audit_phonetics.py` 列出看着像美式的；flow/tests/test_meaning_fixes.py 要求一个都没有。查出来的，把英式写法加进 `phonetics`，再运行 tools/build_dictionary.py。
- 这个检查看不全：改掉的 893 个美式音标里它能认出 813 个，另外 80 个（lasso、plait、matrimony 这一类）是人看出来的；单纯写错、和口音无关的，它不管。新词的音标还是要有人看一遍。
- 看到但这次没动：约 100 个两个音节以上的词没标重音（temperature、thinking、housing），约 100 个词标了两个主重音（characterize）。音没有错，以后单独改。
