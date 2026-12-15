# Flow 服务器和配置的变动

发布（tag）以外，对服务器、设置文件、AI 网关、GitHub 仓库设置做的改动都记在这里。发布本身在 [releases.md](releases.md)。

规矩：

- **不写任何密钥、密码、邮箱地址、IP。** 只写改了哪个文件的哪一项、为什么、谁做的、备份在哪、怎么撤回。
- 服务器按地区叫：**香港**（Flow 两个站、AI 网关）、**杭州**（xmc.hk 后台、jasa.hk 等）。
- 时间是北京时间。备份和日志默认在香港的 `/root/claude-ops/`。
- 每次动服务器以前先备份；改完要从服务本身验证（真的发一次请求，或者看那个进程的环境和挂载），只从外面看不算。
- **`/etc/flow.env`、`/etc/flow-beta.env` 只按行撤回**（语流 A1（原 2） 定的）：这两个文件好几个会话一起改。撤回一律写成
  「删除或改回 XXX 那一行，然后重启 flow-beta / flow」，不要把整份备份拷回去，否则会冲掉别人后来的改动。
  下面写的「备份」是改之前的那一份，只用来对照。nginx 配置也一样：只改回那一项。
- 证书、宝塔、杭州面板和其他项目的维护记在杭州的 ops-log.md，这里只记跟 Flow 有关的。
- 以后每改一次就在最上面加一条。

两个站的设置文件：语流（flowlang.cn）是 `/etc/flow.env` 和 `flow.service`；内测版（flow.jasa.hk）是 `/etc/flow-beta.env` 和
`flow-beta.service`。两个站读同一个声音目录 `/www/wwwroot/flow/audio`。

## 还没做完、在等的

| 事情 | 现在 | 等什么 |
| --- | --- | --- |
| 发音打分（`flow-pron`） | 12-02 12:24 起内测版在用本地打分，正式版没动 | 语流 B7 看效果和内存；上正式版另问用户 |
| 鸿蒙 App 的测试（华为 AppTest） | 1000001 打开的是内测版，11-27 01:4x 停掉；改好的 1.0.0（1000002，打开 flowlang.cn）01:4x 重新提交，等审核；第 2 个邀请码到 12-26 20:13 | 审核结果（语流 C4）；12-19 前后提醒用户续邀请码；下一个版本最晚 2027-02-15 提交 |
| 安全检查的后续（H1） | 用户已经同意；代码都合进 main 了（#242、#259），r33 起发版请求带签名。M8 已经在 2026-11-26 15:40 做完（见那天的几条） | H1 服务器上那几步由语流 A1 做，每一步先问用户。细节不写在这个公开仓库里 |
| Gemini 中转站并发从 2 改成 6（#68） | 代码已合（11-24 22:49），中转站上还是 2 | 用户在 Google Cloud Shell 里执行 `flow-gateway/set_slots.sh 6`（步骤在 #68 和 flow-gateway 的说明里）。上线后语流 B7（原 12） 对比前后的 503/504 和等待时间 |
| 数据库副本只留 14 天（#58） | r27 起正式版满 14 天就删，内测版 11-26 15:52 起也删；不在轮换里的旧副本 11-26 20:53 删掉了 | 语流上最早的副本是 11-23 的，约 12-07 起开始真正删除（语流 A1（原 2） 记着） |
| 发信的后续 | 两个站 11-25 都已改用 flowlang.cn 发信 | DMARC 从 p=none 改成 quarantine（报告干净一段时间后，先问用户）；隐私说明要不要写明发信服务商（用户待定）；网易邮箱和 iCloud 的「重发走备用」还没实测 |
| 上传用过的整包 `/root/claude-ops/flow-audio-packs.tar`（112 MB） | 还在，内容已装好 | 可以删，删以前问一下 |
| 例句还差 89 个词；偏敏感的例句要复核 | 两次补全写进 16,308 条，抽查 41 条里 1 条偏敏感 | 语流 B2（原 11）：#114（不嘲笑、不带刻板印象的复核）合进去以后一起补，花费不到 ¥0.5 |

## 2026-12-15

### 14:05–14:07 · 香港：xmc.hk 的通道重启一次（XMC 准备、用户执行，A1 补验）

- **做了什么**：给 XMC 的 `cloudflared.service` 加一个新域名并重启，期间有临时连接器顶着，没有回退。语流自己的运维通道、nginx 和 AI 网关都没有动。以上是 XMC 报的。
- **和语流的关系**：两个语流后台走这条通道；学员用的两个站不走。XMC 动手前数过，`/etc/flow.env` 和 `/etc/flow-beta.env` 里用到 `api.xmc.hk` 的都是 0 行。
- **补验**（A1，14:09–14:11）：登录状态下两个后台都能打开，接口返回 200，`admin.js` 和各自的版本一致；两个站首页 200，24 小时内服务错误 0。
- **撤回**：在 XMC 那边，不涉及语流的文件。

### 约 13:12、13:20 · 香港：共用 nginx 重载三次（XMC 准备、用户执行，A1 补验）

- **做了什么**：xmc.hk 的品牌网站换了发布目录，nginx 只改了 xmc.hk 的一行 `root`。约 13:12 重载一次（第一次安装没成，退回），约 13:20 重载两次（清理和正式安装）。
  每次都先过了 `nginx -t`，没有重启。语流两个站的配置和后台的别名没有改。以上是 XMC 报的。
- **补验**（A1，13:2x，从外网）：
  - 两个站首页和 `/api/deploy-status` 都是 200，服务没有重启，24 小时内服务错误 0；
  - 录音按字节范围取，两个站都返回 206；App 下载清单和 5 个安装包都能取；
  - 约 2 MB 的上传过得了 nginx（没登录返回 401），4 MB 被挡（413），两个站一样；
  - 内测版用测试账号发一句对话，回答分四次陆续到达，0.85 秒到第一句。正式版没有单独试流式；
  - 两个后台页面、`admin.js` 和接口都是 200，`admin.js` 的 sha256 和各自的版本一致。
- **撤回**：在 XMC 那边，不涉及语流的文件。

### 12:54 · 正式版：清掉旧私教记录（A1）

- **做了什么**：用 flow-ops 登记好的脚本 coach-cleanup，删掉六张旧私教表里的 243 行：对话 47、回顾 40、任务 60、档案 15、评估 27、任务说明 54。
  前五张表从 11-24 起没有新记录。先空跑数行数，用户看过行数、同意并按指纹后才执行。内测版这几张表本来就是空的，没有动。
- **核对**：六张表都是 0 行；备份通过完整性检查，正好 243 行；两个站都正常，正式版 24 小时内服务错误 0。
- **影响**：学员「下载全部学习记录」里不再有这些旧内容，现在的功能不用它们。
- **备份和撤回**：备份在香港 `/var/lib/flow-ops-out/coach-cleanup-prod`，最迟 12-29 12:54 自动删除，之后找不回来。
  在那以前可以照清理脚本开头写的办法恢复。

### 12:49 · 香港：flow-ops 升到 3.1（XMC 安装，A1 登记）

- **做了什么**：清理旧私教记录时，连挂在任务上的任务说明一起数、一起备份、一起删。用户在 XMC 那边同意。别的命令没变。
- **核对**：XMC 安装后的检查通过，A7 从 Mac 上只读复核过。

### 12:40 · 香港：装上「这句话用英语怎么说」24 段例句的录音（A1）

- **做了什么**：用 flow-ops 的 `pack_install prod say` 装 say-1215，24 段、男女两种声音，共 96 个文件。只添加，没有覆盖旧文件。样例数据在 #867。
- **核对**：录音目录从 519 条变成 543 条，正好多 24 条。内测版上 48 段声音都能取到，内容和原文件完全一样。
  正式版现在还取不到（404），因为正式版还没有 #867 的代码，要等下一次发版；另抽的一段旧录音，两个站都照常。
- **撤回**：`pack_undo prod c-20261215-124021-f01ce2`。

### 12:35 · 香港：运维工具 flow-ops 换成第三版（XMC 安装，A1 登记）

- **做了什么**：多了四样：装朗读录音包；跑事先登记好的脚本（先空跑，正式版执行时每次要用户按指纹）；数旧私教表的行数；备份到期后的删除。用户在 XMC 那边同意安装，网站没有停。
- **核对**：XMC 安装后的检查通过，A7 从 Mac 上只读复核过。安装时改过朗读文件夹的归属，所以 A1 在内测版上读了一句没读过的句子：能生成、能存下，第二次直接用存好的文件。
- **撤回**：在香港用 root 运行 `bash /root/flow-ops-undo/undo.sh`。

### 11:31–11:32 · 正式版：下架同一批 42 张单词配图（A1）

- **做了什么**：在正式版后台下架，和上午内测版下架的是同一批；用户同意。先下 1 张，查过没问题再下其余 41 张。每张的理由在后台操作记录里，正好 42 条。没有发版，没动动画和其他图。
- **核对**：正式版 42 张都打不开了；另抽 12 张没动过的图，两个站都照常显示；正式版服务正常，24 小时内服务错误 0。
- **影响**：这些词的卡片改显示词根和搭配。图片地址带版本号，看过的图浏览器最多存一年；但联网时服务器会告诉页面这个词没有图，所以不再显示。断网时用以前存下的卡片数据，可能还看得到旧图（没有实测）。
- **撤回**：图片文件没有删，可以在后台逐张放回。

### 约 10:40 · 香港：四项归属改回 root（XMC 执行，A1 登记）

- **做了什么**：`/root/claude-ops` 目录本身，和里面的 `flow-pull.sh`、`flow-pull-rollback.sh`、`rotate-flow-key.py`，从 `www` 改成 `root`。没有递归，权限位不变。用户在 XMC 那边批准。
- **原因**：11-22 在杭州用宝塔面板建这个目录，面板的默认归属是 `www`，11-23 迁移时带到了香港。
- **影响**：自动发布用的是每次发版自带的脚本，不受影响；XMC 回报改完后自动发布照常跑过，A1 查到两个站服务正常。归属以 XMC 的回报为准，A1 没有另外核对。
- **撤回**：把这四项改回 `www:www`。
- **还要做**：下次正式版发版后，看一眼两个 `flow-pull` 文件是否还归 `root`。

### 10:25 · 香港：删掉 12-01 清旧表前的两个站备份（XMC 执行，A1 登记）

- **做了什么**：永久删除 `/root/claude-ops/backups/2026-12-01-classic-cleanup`，6 个文件，约 47 MB。备份到 12-15 满 14 天，按当时说好的期限删。用户在 XMC 那边批准。删除结果来自 XMC 的回报，A1 没有另外核对。
- **影响**：12-01 清掉的旧版数据从这以后不能再恢复。两个站服务正常。
- **记录**：完整清单在香港 `/var/log/xmc-jobs/classic-cleanup-delete.log`。

### 约 10:10 · 内测版：下架 42 张单词配图（A1）

- 在内测版后台下架，每张的理由在后台操作记录里；正式版没动。图片文件没有删，可以在后台逐张放回。
- 逐张查过：内测版 42 张都打不开了，正式版 42 张照常显示。

### 约 10:00 · 香港 · 两个站只读核查，补记 12-10 到 12-14（A1，只看没改）

- **为什么**：12-11 到 12-14 由 Codex 维护，这几天这里没有新条目，补上能核实的部分。
- **核查结果**：
  - 两个站的登录校验（Cloudflare Access）都在生效：发版自检里，不带令牌访问后台返回 403。管理员名单两个站都有设置项，内容没有看。
  - `FLOW_TTS_URL` 两个站都没有设，朗读地址由 `FLOW_AI_URL` 推出来，走同一个 AI 网关（`tts_service.py` 的 `speech_url`）。
  - 每日朗读上限：正式版 1,000,000 字符，内测版 200,000 字符，和 12-09 设的一样。
  - `FLOW_ENGLISH_UI` 正式版没有设，界面语言切换在正式版仍然不开放（r46 的记录也是这样写的）。
  - 12-15 凌晨两个站的每日备份都成功，恢复校验通过；香港磁盘用了 56%（12-02 停止把 `audio/` 打进每日备份以前约 91%）。
- **这几天随发版换上的服务器程序**：#836（严格核验部署和回滚结果）改了自动发布、安装和备份脚本，内测版从 b321（12-13 00:40）、正式版从 r47（12-13 16:12）开始用。
  这些脚本由发布程序自己替换，没有人手工改；服务器上的文件没有逐个核对。
- **运维工具的变更记录**：12-10 到 12-15 没有装包，也没有改设置；最近一次是 12-09 23:26 的单词配图。
- **没法确认的**：这几天有没有人不经过运维工具改过 `/etc/flow*.env`，或在后台改过额度。Codex 的交接记录里没有提到。

## 2026-12-10

### 09:32–09:38 · 香港 · 正式版：r44 发出，口语流式和跟读本地分打开（A1）

- 用户在 A1 看了更新记录全文，选「发（推荐）」，并在 A0 选了口语流式和跟读出分一起在正式版打开。
- 09:32 正式版自动发布程序换成含 #776 的版本（sha256 `01d52e24…`），为的是 jsDelivr 清单返回 403（仓库超过它的 50 MB 包大小）时改走 GitHub；
  旧版备份 `/root/claude-ops/flow-autodeploy.py.bak-20261210-093212`。
- `/etc/flow.env` 按行加 `FLOW_DIALOG_STREAM=on`（口语对话按流推给页面）和 `FLOW_PRON_LOCAL=1`（跟读先出本地发音分，共用机器上已有的 `flow-pron`，它跑的是内测版目录的 `pron_score.py`）；
  改前备份 `/etc/flow.env.bak-20261210-093212`。撤销：删这两行再重启 flow（按行改，不要整份拷回备份）。
- 09:34:31 `deploy.sh --notes=b299 50d6a754`，09:38:13 装好，完整 e2e 175/175，服务里两个开关已生效。详见 [releases.md](releases.md) 的 r44。
- 发完测速（测试账号，测完删）：情景对话说话 3 次全听到，第一声中位 1.55 秒、整轮 2.75 秒；跟读 3 次都先出本地分，中位 4.4 秒。

## 2026-12-09（晚）

### 18:59–23:28 · 香港 · 内测版和单词配图（A1）

- 18:59 内测版自动发布程序手动换成 #776 版（sha256 `01d52e24…`，从 GitHub 取并核对；备份 `flow-autodeploy.py.bak-20261209-185932`）。
  起因：b271 起 ABORT_FETCH，原因是仓库超过 jsDelivr 的 50 MB 包大小、清单返回 403，旧版遇到 403 不走下一条路。b271–b276 因此没装上，20:27 b277 装好。
- 21:0x 新增 `flow-listen-texts-beta.service` 和 `.timer`（只在内测版）：每天 01:30 跑个人短文夜批（#763），`Nice=19`、`ProtectSystem=strict`，只写内测版的 `data`。
  试跑 `--limit 3` 退出 0，3 次草稿都没过自检，没写、没朗读。撤销：`systemctl disable --now flow-listen-texts-beta.timer`，删两个 unit，`daemon-reload`。正式版没装。
- 21:47–23:27 单词配图第七到十二版：index 从第六版 3,519 词（第六版即 12-09 18:31 那次）增长到 20,768 个词；每版抽查 512 和 thumb、两个站，全部 200 `image/webp`。
  第九版起走 flow-ops 的 `pack_install` 加 `expect`（核对上一版 index）。撤回从最新一包往回：第十二版到第九版用 `pack_undo`，第八、第七版各用自己的 `.sh`。
- 23:00 内测版新增单词配图总览页（`flow.jasa.hk/pictures/`），用户在 A1 批准；只验密码，不登录：页面把密码算成哈希存 cookie，nginx 的 map 里只放哈希，对上了才给总览页。
  只对内测版生效，`flowlang.cn/pictures/` 返回 404；响应头带 noindex 和 no-store。第一次 `nginx -t` 没过（哈希太长），已自动回滚，改用正则匹配后通过。
  撤回：删掉相关的两个 conf，`nginx -t`，重载。密码本身没写进任何文件。

## 2026-12-09

### 18:31 · 香港：单词插图第 4 次增量（B7）

- index 第 6 版，3,519 个词；两个站的单词插图都返回 200（A1 从外网复核）。用户在 B7 点头。
- 撤销：`bash /root/claude-ops/words-img-add4/words-img-add4.sh undo`。

### 18:30 · 香港 · 两个站：朗读每天的总字数上限（A1）

- 用户在 A1 选了「正式 100 万，内测 20 万（推荐）」。`/etc/flow.env` 的 `FLOW_TTS_DAILY_CHARS` 从 30000 改成 1000000；
  `/etc/flow-beta.env` 同一项从 30000 改成 200000。每人每天 2 万字不变。只改这一行，权限不变；改前备份是 `*.bak-tts-20261209-183021`。
- 做法：拿着各自 autodeploy 的锁改完，重启 flow 和 flow-beta；一秒内 health 200，进程环境里已经是新值。正式版后台没有覆盖这一项的设置，直接生效。
- 撤销：把这一行改回 `FLOW_TTS_DAILY_CHARS=30000`，重启对应的服务（按行改，不要整份拷回备份）。

### 18:28 · 正式版 r43 发出（A1）

- 用户在 A1 看了更新记录全文，选了「现在就发（推荐）」。`deploy.sh --notes=b270 18f184e5`，构建 `76889c1`（`build-18f184e58681`），18:28:23 装好；
  49 个文件（6 个新的）；完整 e2e 175/175。b270 = main `95f794e`，18:21:52 装好，e2e 176/176，签名 ok。详见 [releases.md](releases.md) 的 r43。
- 18:29 删掉 GitHub 仓库变量 `BETA_AUTO`，内测版恢复自动跟 main；临时分支 `r43-check` 删了。
- #739 和 #762 都改了 `updates.json`，A3 解决冲突后由 A1 用合并提交合进 main。

### 14:57 · GitHub 仓库变量：内测版自动发布暂停（A1）

- 设 `BETA_AUTO=off`，内测版不再自动跟 main，为的是锁住 r43 要用的内测版：#747、#750 合进去后手动 Run workflow、指定那时 main 的 sha 来发。
- 撤销：`gh variable delete BETA_AUTO -R Jasame/Flow`（18:29 已做）。

### 13:21 · 香港：单词插图第 3 次增量（B7）

- 增加 26 个词，index 3,340 个词。撤销：`bash /root/claude-ops/words-img-add2/words-img-add2.sh undo`。

### 12:46 · 香港：单词插图第 2 次增量（B7）

- `/www/wwwroot/flow/audio/words-img` 增加 874 个词（1,748 个文件），`index.tsv` 换成 3,314 个词（B2 第二版）。用户在 B7 说「可以，传」。
- 13:1x A1 只读核对：`512/` 里 3,314 个 webp，整个目录 63 MB，盘剩 15 GB（用了 62%）；内测版 `/img/words/512/` 下的图返回 200（`image/webp`），
  正式版当时 r42 还没有这条路由，是 404，等 r43。
- 注意：正式版每天的备份跳过 `audio/`（#646），所以这批图不在服务器的每日备份里，原件以 B7 那边的为准。
- 撤销：`bash /root/claude-ops/words-img-add/words-img-add.sh undo`。

### 11:34 · 香港：单词插图第一批 2,440 个词（B7）

- 新目录 `/www/wwwroot/flow/audio/words-img`（512 图、缩略图和 `index.tsv`），共 45 MB，4,881 个文件，没有改动任何已有文件；逐个核对哈希，全部一致。用户在 B7 说「可以，传」。
- 撤销：`rm -rf /www/wwwroot/flow/audio/words-img`。日志在 `/root/claude-ops/words-img.log`。

### 11:30 · 香港 · 正式版：自动部署脚本换成 #701 那一版（A1）

- 正式版的 `/root/claude-ops/flow-autodeploy.py` 换成 #701 的版本（和内测版、main 是同一份，sha256 `43699da2…6e89d`），原来是 5c98f26c 那一版（sha256 `5106dd33…`）。
  用户在 A1 的选项卡上选了「下午先装（推荐）」。
- 为什么换：正式版的旧版没有 GitHub 备用路。12-08 23:24 的 b259 就是 jsDelivr 列不出文件、走 GitHub 才装上的；晚上发 r43 时如果 jsDelivr 又不通，旧版会 ABORT_FETCH，r43 这个号就作废了。
- 做法：换之前核对了来源（内测版那份）和正式版原文件的 sha，Python 编译检查通过；换的时候拿住了正式版 autodeploy 的锁。只换了这一个文件，网站、数据和 env 都没动。
  11:31 那次定时运行 Result=success，下一个号仍是 r43。
- 备份：`/root/claude-ops/flow-autodeploy.py.bak-20261209-113008`。撤销：`cp -p` 把它拷回 `/root/claude-ops/flow-autodeploy.py`。完成记录：`/root/claude-ops/install-prod-autodeploy-701.done`。

### 约 11:33 · 香港：XMC 平滑重载 nginx（只改 xmc.hk 官网）

- `xmc-hk-origin.conf`（xmc.hk 官网）加了 `/llms.txt`、`/brand.json` 两条精确匹配。重载前确认两个站都不在部署中（b260、r42）。Flow 的站点配置没动。
- A1 11:3x 从外网补验：两个站首页、`/api/health` 200，录音 206，约 2 MB 上传过得了 nginx（没登录返回 401），4 MB 被挡（413）。

### 10:40 · XMC 记账（XMC 发的 FYI，A1 转记）

- lacn2：`xmc-gemini-gateway` 试过改成只走 gemini-api，测试 401（密钥随 GCP 项目停用一起失效），于是自动改回 relay+gemini-api，网关重启了两次，xmc-api 没动。
  对 Flow 来说，**Gemini 备用路现在等于用不了**：relay 那台 GCP 机器已停机，gemini-api 的密钥也失效了。Flow 平时走香港 xmc-api 的百炼，不受影响。
- 香港：xmc.hk 官网换了 3 个静态文件（`favicon.svg`、`llms.txt`、`brand.json`），没碰 nginx。
- 香港：旧回滚脚本归档到了 `/root/xmc-archive/`。

### 约 10:25 · 香港：XMC 平滑重载 nginx（撤掉 GCP）

- 改的文件是 `/www/server/panel/vhost/nginx/xmc-get-sub.conf`：get.xmc.hk 上原来转到已停机 GCP 机器的三个路径（`/sub/`、`/internal/billing-usage`、`/_xmc/health`）现在都返回 410。
  改前跑过 `nginx -t`。Flow 的 vhost、3m 上传上限和 flow-* 别名都没动；`flow_window` 10:22 判定是 allow。备份在 `/root/xmc-gcp-decom-a3-*`。
- 同一时段香港 MCP 网关升到了 v2.3.1，不涉及 nginx。

## 2026-12-08

### 18:54 · 香港：XMC 平滑重载 nginx（XMC 模型槽位）

- 只改了 `/www/server/panel/vhost/nginx/xmc-app-home.conf`（app.xmc.hk），加了 `location /api-admin/api/slots/` → 本机 9003；先跑 `nginx -t`，再 reload。
  Flow 的 location、3m 上传上限和按域名分流的 map 都没动，xmc-api 也没动。`flow_window` 判定是 allow。回滚：`bash /root/xmc-jobs/slots-1208/xmc-slots-hk/commands.sh rollback-nginx`，备份在 `/root/xmc-slots-bak-nginx-20261208-185446`。
- A1 19:0x 从外网复查两个站：首页、`/api/health`、`/api/deploy-status` 都是 200；录音按字节范围取返回 206；约 1.85 MB 的录音请求过得了 nginx（没登录返回 401）；4 MB 被挡返回 413，说明 3m 上限还在。
- 没补内测版轻量 e2e：e2e 直连本机 8092，不经过 nginx，验不到这次改动，外网直接查的几项已经代替了它。

### 16:43 · 香港 · 内测版：打开发版签名校验（只开内测版）

- 用户在 A0 说「先在内测版开」，又在 A1 的选项卡上选了「放」。新建 `/etc/flow-release/` 和里面的 `allowed_signers`（只有一行内测版公钥，和仓库 `flow/tests/test_release_signing.py` 里钉的一样）。
  没碰任何私钥，GitHub 的 secrets 和 CI 都没改。
- 放之前：在服务器上用临时文件验了 b243、b244 的 `REQUEST.sig`，都是 Good；又确认这一行验不过正式版的 namespace。安装时拿住了内测版 autodeploy 的锁。
- 放之后：读这个文件的结果是内测版开了校验、正式版没开。第一个开了以后的内测版 b245（17:05–17:08）装成功，deploy-status 里 `signature: "ok"`，健康检查全 200，轻量 e2e 169/169。
- 以后要注意：b 版签名不对就是 `BAD_SIGNATURE`，不装，这个编号会跳过。在 Mac 上手动跑 `deploy.sh --beta`、拿 PR 分支上内测版试、环境密钥没取到时发出的版本，都不带签名，会被拒。
  急用时可以开 `/etc/flow-release/unsigned-until` 应急开关（最多 24 小时，root 来开）。
- 撤销：`rm /etc/flow-release/allowed_signers && rmdir /etc/flow-release`。完成记录：`/root/claude-ops/install-beta-signers.done`。

### 15:15 · 香港 · 内测版：自动部署脚本手动换成 #701 那一版（A1）

- 把新版 `flow-autodeploy.py`（#701，合并提交 e3423797）手动装到 `/root/claude-ops/beta/`。用户经 A0 说「可以，只装内测版」，又在 A1 的选项卡上选了「装」。
- 为什么手动装：jsDelivr 列文件接口超时，内测版从 b231 起每一版都 ABORT_FETCH（b236、b238 也是）。服务器上的 autodeploy 只有在某一版装成功后才会换新，这次故障里换不上。
- 新文件由香港按合并提交从 raw.githubusercontent.com 直接下载，sha256 `43699da2…6e89d`，和 main 上的一致，核对通过；替换前是 `5106dd33…`。只动了这一个文件。
- 结果：b239（15:17–15:25，#706 的构建，里面还没有 #701）autodeploy 用 GitHub 列出了文件，但它自带的 `flow-pull.sh` 是旧版，照样 ABORT_FETCH；b240（15:30–15:33，#701 合并提交的构建）装成功：
  列文件用了 GitHub，32 个文件要装（4 个新的），manifest 核对通过，健康检查全 200，轻量 e2e 169/169。内测站从 b231 起停了约 4 小时，到这里恢复。
- 备份：`/root/claude-ops/beta/flow-autodeploy.py.bak-20261208-151503`。撤销：`cp -p` 把它拷回。完成记录：`/root/claude-ops/install-beta-autodeploy-701.done`。

### 只读检查 · 香港能不能连上 GitHub（A0 要的，什么都没改）

- 为 #701（jsDelivr 列不出文件时改从 GitHub 取）核实。走 xmc-ops 的只读通道，以无特权账户执行：GitHub 的 API 和 raw 都返回 200（0.5 秒左右），
  对照 jsDelivr 的列文件接口 15 秒超时。结论：香港能连上 GitHub，#701 的备用路在服务器上用得上；代码里旧注释说的「服务器连不上 GitHub」不成立，#701 已经改掉了。

## 2026-12-02

### 16:59 · 香港：语音小课录音 tem4-pron-1（语流 B4）

- 211 段 × us-f、uk-m 两个声音，共 844 个文件；`index.json` 从 308 条变成 519 条。A0 批的。这次 A1 用 xmc-ops 的 `xmc_upload.py` 暂存到香港，用户不用动手；
  sha 核对无误，跑 `tem4-pron-1.sh` 得到 `RESULT=DONE`。两个站本机和外网都返回 206。
- 备份 `/root/claude-ops/backup-tem4-pron-1-20261202-165925`，撤销命令在 `/root/claude-ops/tem4-pron-1.log`。暂存目录和上传包都已删除。

### 12:22–12:24 · 香港 · 内测版：发音打分服务（`flow-pron`）装上，只动内测版

- **改了什么**（四步，用户在语流 B7 同意）：
  1. 用户传的模型文件 `/opt/b7-pron/up/xlsr53-int8.onnx` 移成 `/opt/b7-pron/model.onnx`（权限 644）；`/opt/b7-pron` 和 `lib` 改成 755。
  2. 新装 systemd 单元 `/etc/systemd/system/flow-pron.service`（新文件），`enable --now`：
     - 以 `www` 身份跑内测版目录下的 `pron_score.py serve`；`PYTHONPATH=/opt/b7-pron/lib`；`RuntimeDirectory=flow-pron`，
       socket 是 `/run/flow-pron/pron.sock`（`www:www`，0660）；
     - `MemoryMax=1200M`、`CPUQuota=200%`、`Nice=10`、`ProtectSystem=strict`、`PrivateTmp`、`NoNewPrivileges`；
     - 12:23 补了 `IPAddressDeny=any` 和 `RestrictAddressFamilies=AF_UNIX`：一点网络都不让上。起因是模型运行库的日志里冒出一个遥测组件，防它往外发。
       补之前的单元备份在 `/root/claude-ops/flow-pron.service.before-netdeny-202612021223`；
     - 内存约 730 MB。
  3. `flow-beta` 的 drop-in：不需要，在 strict 沙盒里实测能连上 socket。
  4. `/etc/flow-beta.env` 第 65 行加了 `FLOW_PRON_LOCAL=1`（改前备份 `/root/claude-ops/flow-beta.env.bak-pron-202612021224`），重启了 `flow-beta`。
- **谁、为什么**：语流 B7；发音评测「本地模型加云端」的服务端（A0 批，用户 12-01 选的方案）。**只动内测版**，正式版没动。
- **核对**：内测版、正式版都返回 200；在内测版那样的沙盒里打分一句，1.48 秒，91 分（专家给 9/10）。
- **撤回**：把 `/etc/flow-beta.env` 里的 `FLOW_PRON_LOCAL=1` 那一行按行删掉（不要拿备份整份覆盖），重启 `flow-beta`；
  `systemctl disable --now flow-pron`；删 `/etc/systemd/system/flow-pron.service`；要全部清掉再删 `/opt/b7-pron`。

### 12:1x · 香港：系统日志加上限，apt 定期清缓存

- **改了什么**（用户在语流 A1 选了「两个都改（推荐）」）：
  - `/etc/systemd/journald.conf.d/50-flow-size.conf`（新文件）设 `SystemMaxUse=300M`，重启 `systemd-journald` 后系统日志从 696 MB 降到 199 MB，以后不再无限涨；
  - `/etc/apt/apt.conf.d/52-flow-autoclean`（新文件）把 `CleanInterval` 和 `AutocleanInterval` 都设成 7（盖过 `10periodic` 里的 0），apt 的缓存每周自动清。
- **谁、为什么**：语流 A1，起因是盘用到了 91%（见下面 12:0x 那条）。flow 和 flow-beta 一直在跑，盘剩 11 GB。
- **撤回**：删掉这两个文件，再重启 `systemd-journald`。

### 12:0x · 香港：存储清理（A 类，腾出约 7.6 GB）

- **起因**：香港的盘只剩 3.6 GB（用了 91%）。清单在语流 A0 的共享笔记里；用户在语流 A0 回复「A 类删，B 类不动（推荐）」，语流 A1 执行。
- **删掉的**：
  - 发版时从 GitHub 拉下来的旧工作目录：`pull-beta-*` 212 个、`pull-*` 21 个，两类都只留最新 2 个（回退只用 `backup-pull-*`，核对过 `flow-pull-rollback.sh`）；
  - 旧装包里的 tar（`narration-content1/2`、`narration-serials`、`narration-serials-bundle`、`flow-audio-packs`、`words-b`），装包脚本和 `SHA256SUMS` 留着，母本都在 Mac 的 `~/Flow-media`；
  - apt 缓存、`/root/.cache/pip`，以及 snap core20 的停用版本。
- **结果**：可用空间从 3.6 GB 涨到 11 GB（用量 91% → 72%）；删的时候锁住了两个 autodeploy，避免和正在跑的发版撞上。删除清单在 `/root/claude-ops/cleanup-a-20261202.txt`。
- **没动的**：B 类全部、lxd、语流 B7 的临时文件、别人在 `/root/claude-tmp` 里的文件。系统日志当时压到 200M 一个字节也没腾出来（全是正在写的文件），靠上面的 journald 上限解决。
- **撤回**：删掉的是缓存、旧工作目录和有母本的包，不用撤回；需要时按 tag 重新拉。

### 11:40 · 香港 · 正式版：每日备份的脚本热修，不再打包 audio/

- **起因**：12-02 03:16 那份正式版每日备份的源码包有 2.2 GB（原来 0.7 GB），因为把整个 `audio/`（装了慢速朗读以后更大）也打进去了，
  一共留 14 份；盘剩 3.6 GB（用了 91%），照这样 12-04 就会写满。录音的母本在别处，不用备份。
- **改了什么**：`/www/wwwroot/flow/ops.py` 换成 PR #646 的版本（每日备份跳过顶层的 `audio/`）。内容和 #646 完全一样：
  原文件和 main 上的一样，改后的和 #646 分支上的一样。只读模拟：要打包的从约 2.2 GB 降到 424 个文件、28 MB（跳过的 `audio/` 是 2.2 GB）。
- **谁、为什么**：语流 A1。用户在 A1 选了「先热修正式版备份脚本（推荐）」；今天那份 2.2 GB 的备份没删。
- **备份**：原文件在 `/root/claude-ops/backup-ops-py-20261202-114050/ops.py`。
- **撤回**：把备份的内容写回 `/www/wwwroot/flow/ops.py`。
- **后面**：#646 11:52 合进 main；16:29 正式版 r42 装上以后，`ops.py` 换成了 main 上的版本（跳过 `audio/` 和只留 20 份两条都在），这个热修已经被正式代码取代。12-03 03:15 那次备份要核对实际大小和盘的余量（语流 A1）。

### 11:36 · 香港：专四听写录音（180 个文件）

- **改了什么**：语流 F1 的专四听写录音 30 段，常速、`-slow`、`json` 三种，美音 us-f 和英音 uk-m 两个声音，共 180 个文件，
  装进 `/www/wwwroot/flow/audio/<声音>/`，不进 `index.json`（它的 sha 没变）。
- **谁、为什么**：A0 批、用户在面板里选的文件、语流 A1 装，sha 核对过。给内测版的「听写三级」用。
- **核对**：内测版本机和外网都返回 206；正式版 r41 是 404，因为它的 `/audio` 路由还不认这些 id，预期如此。
- **备份和撤回**：备份和清单在 `/root/claude-ops/backup-tem4-dictation-20261202-113616`，日志 `tem4-dictation.log` 里有撤销命令。上传包已删。

## 2026-12-01

### 22:34 · 香港：语流 B7 的发音打分模型文件

- **改了什么**：两个文件传到 `/opt/b7-pron/up/`：本地发音打分的模型（约 317 MB，int8）和一个 5 MB 的词表包。sha 核对通过。
  23:27 和 23:32 出现的这两个文件，是用户自己在面板里直接传的（用户 12-01 23:5x 确认）；上传的 zip 已删，盘剩 6.9 GB。
- **谁、为什么**：语流 A1 负责传和核对；这是发音评测「本地模型加云端」的第一步，A0 批，用户在语流 B7 同意。这条只记文件的传输；打分服务（`flow-pron`）的安装由语流 B7 另报。

### 20:36 · 香港：慢速朗读 s075 / s060（语流 B3）

- **改了什么**：慢速朗读 `s075/`、`s060/`（各 1,792 个 m4a 和 1,792 个 json）和 `index-slow.json`，装在 `/www/wwwroot/flow/audio`。
  现有文件一个没动（装前装后 `index.json` 的 sha 一样）。
- **谁、为什么**：A0 批，用户在 A1 也说了「装」，A1 装。给精听的慢速和随身听用。
- **核对**：两个站的 health 都是 200。装前目录清单在 `/root/claude-ops/backup-slow-narration-20261201-203648`；日志 `slow-narration-20261201.log` 末行是 `RESULT=DONE`。
  上传包已删，盘剩 7.4 GB。从外网取 `/audio/s075/…` 当时是 404：main 上还没有读慢速朗读的代码，预期如此。
- **撤回**：删掉 `s075`、`s060`、`index-slow.json`（日志里有命令）。

### 20:33–20:35 · 香港：cloudflared 重启（XMC，Passkey 第 1 阶段）

- 重启断了约 90 秒。Flow 的 nginx 日志里这几分钟没有 5xx 也没有 499；20:32–20:33 没有请求（晚上人少）；重启后两个站复查正常。

### 19:27 · 香港：内容第 3 批朗读（语流 B4）

- **改了什么**：14 篇 × 4 种声音，112 个文件；`index.json` 的条目从 294 变成 308。
- **谁、为什么**：A0 批，A1 装，sha 核对过。内容第 3 批（B1、B2 各 7 篇精选）的朗读。
- **核对**：两个站本机和外网都返回 206。上传包已删，盘剩 8.4 GB。
- **备份和撤回**：备份在 `/root/claude-ops/backup-narration-content3-20261201-192749`，撤销命令在 `narration-content3.log`。

### 17:53–17:54 · 香港：装 ffmpeg

- **改了什么**：`apt-get install --no-install-recommends ffmpeg`（ffmpeg 7:6.1.1-3ubuntu5，`/bin/ffmpeg`）。新装 125 个包，
  没有升级或删除别的包，占 346 MB，装完磁盘剩 9.4 GB（用了 76%）。没有重启任何服务。
- **谁、为什么**：语流 B7，用户在 B7 同意。随身听把新合成的 mp3 转成 AAC（24 kHz 单声道 32 kbps，和现有录音一样），语流 B3 用。
- **核对**：以 `www`、在 `ProtectSystem=strict` 下把一句中文 mp3 转码成功。
- **记录**：安装日志 `/root/claude-tmp/ffmpeg-install.log`。
- **撤回**：`apt-get remove ffmpeg`，再 `apt-get autoremove`；autoremove 之前先看清要删的包。

### 14:03 · 香港 · AI 网关：朗读接口收语速（speed）

- **改了什么**：`/www/xmc-api/control_plane.py` 的 `/v1/audio/speech`（`flow-tts`）新收 `speed`（0.5–2.0），转成 CosyVoice 的
  `input.rate`；不写 `speed` 或写 1 时请求和以前一样；超出范围返回 400；用量摘要多记 `speed`。改完重启了 xmc-api。
- **谁、为什么**：语流 B7，用户在 B7 同意。给语流 B3 的慢速朗读用，先在内测版用。
- **核对**：实测同一句话，1.0 倍 4.22 秒，0.75 倍 4.94 秒。
- **备份**：`/root/claude-ops/xmc-api-control_plane.py.before-speed-202612011403`。
- **撤回**：之后没人改过这个文件时，把备份的内容写回原文件。改过的话只撤 `speed` 的两处：`sample_rate` 检查后面加的那段
  （从 `speed=body.get…` 到 `meta['summary']['speed']`，带注释共 6 行），和发给上游的请求 `input` 里那段按 `speed` 加 `rate` 的写法
  （`speed!=1` 时才带）。两处都去掉。然后重启 xmc-api。

### 10:3x · 香港 · 语流：删掉旧版（classic）留下的学员数据

- **改了什么**：正式版数据库删掉旧版留下的学员数据 475 行，在 32 张旧表和 `attempts` 的两张子表里。只有从 r20 起就返回 404 的旧接口会写这些表。
  内测版没有要删的（0 行），没有改动。用户、题目和新版的表都没动。
- **谁、为什么**：语流 A1，按语流 D2 定的「一次清掉」。用户的原话：「删，先留备份」。
- **核对**：删之前两个站都做了备份，并核对过能恢复；删完以后 `/api/health` 返回 200。
- **撤回**：从删之前的备份里取回。备份 12-15 删掉，之后不能撤回。

## 2026-11-27

### 00:5x · 语流：单词搭配全量跑完，夜间计划结束

- **结果**：正式版 8,004 个词、30,794 条；复查藏起 3,790 条，学员能看到 27,004 条；至少显示一条的词 7,989 个，57 个词一条也没有。
  范围是中考、高考、四级、六级、雅思这 5 本词书去重后的全部词，别的词书还没有，内测版也没有。今晚一共约 ¥5.42（上限 ¥10）。
- **改了什么**：
  - 正式版的 `data/word-extras/plan.json` 加了 `done = 2026-11-27`，夜间计划结束，「暂时放行预算上限」随之结束。
  - 这次跑的报告和日志拷到了 `/root/claude-ops`（`full.json`、`full.log`、`small2.json`）。
- **谁、为什么**：语流 B7，用户 11-26 22:4x 改成今晚全量（见 11-26 22:41 那条）。
- **代码**：跑的是 `/tmp/b7-wx` 下修好的副本；修复 #508 已在 11-26 23:40 合进 main，下一次发版以后正式版装的代码就和它一致，到时 B7 删掉那个副本。
- **备份**：`/root/claude-ops/word-extras-plan.json.bak-20261127-005xxx`。
- **撤回**：计划已经结束，没有要撤回的。哪一条要下架，在后台「单词搭配反馈」里下架（#439）。

## 2026-11-26

### 22:41 · 语流：单词搭配的定时批量暂停，今晚用修好的副本手动跑

- **改了什么**：
  - 正式版的 `data/word-extras/plan.json` 加了 `paused`，今晚 02:00 的定时批量不再跑。
  - 今晚的批量用修好的副本 `/tmp/b7-wx/code/word_extras.py` 手动跑（修的是写库的顺序，对应 #508，还没合）。正式版装着的代码没改。
  - 22:43–22:5x 先跑了一小批：正式版上 320 个词，1,260 条里显示约 1,080 条，复查时藏起来的不显示。学员页面在 r39 里，所以写进去就显示了。
- **谁、为什么**：语流 B7。用户 22:4x 改成今晚全量：剩下的 7,744 个词等 r40 发完、解冻以后跑，大约 2 小时。
- **内测版**：没有生成。单词搭配只在正式版生成，内测版是另一个数据库，要不要也生成还没定。
- **备份**：`/root/claude-ops/word-extras-plan.json.bak-20261126-2241xx`。
- **撤回**：去掉 `plan.json` 里的 `paused`，02:00 的定时批量就照旧跑。

### 21:58 · 香港：15 篇采访体换成不读「Q」的新录音，录音版本号更新

- **改了什么**：语流 A2 做的替换包 `narration-qa-tags`（15 篇 × 4 种声音，120 个 .m4a 和 .json）同名替换了 `/www/wwwroot/flow/audio`
  里的文件，两个站共用。然后 touch 了 `audio/index.json`（内容不改），录音地址的 `?v=` 从 1795566875 变成 1795701532，
  浏览器和离线缓存里的旧录音就不会再用了。
- **谁、为什么**：语流 A1 装的，包是语流 A2 做的。用户 18:4x 定了「当标签不读，重录这 15 篇」（规则见 #475）；
  21:5x 在语流 A1 的确认框里选了「装，并换版本号（推荐）」。
- **核对**：两个站的端口上都是新录音；从外面用新版本号下载，sha 一致。
- **学员这边**：所有录音下次听的时候会重新下载一次；「存到本机」里存过这几篇的，要重新存。
- **备份**：`/root/claude-ops/backup-narration-qa-tags-20261126-215852/before.tar`（120 个原文件）。
- **撤回**：`tar -xf` 那个 before.tar 到 `/www/wwwroot/flow/audio`（`-C`），再 touch 一次 `index.json`。

### 21:10 · 杭州：xmc.hk 的 nginx 日志每天切分、留 14 天

- **改了什么**：新文件 `/etc/logrotate.d/xmc-hk-nginx`，照香港 `/etc/logrotate.d/flow-nginx` 的写法：每天切一次，留 14 天。
  现有日志里 14 天以前的行（11-10 到 11-12：访问日志 590 行、错误日志 3 行）删了，其余按天存成 .gz。
- **谁、为什么**：语流 A1。杭州的 xmc.hk（语流后台在这里）以前的日志不切分、不删，现在和香港一样只留 14 天。
  用户 21:0x 在语流 A1 的确认框里选了「两处都做（推荐）」。
- **撤回**：删掉 `/etc/logrotate.d/xmc-hk-nginx`；已经删掉的行找不回来。

### 21:10 · 杭州：备份镜像满 14 天也删

- **改了什么**：新文件 `/usr/local/sbin/flow-hk-mirror-age-cap.sh`，和 drop-in `/etc/systemd/system/flow-hk-backup-pull.service.d/20-age-cap.conf`
  （`ExecStopPost`）。每晚 04:30 从香港同步备份之后，不管同步成没成功，都把文件夹名上的日期满 14 天的删掉。
- **谁、为什么**：语流 A1，语流 B6 提的：同步连着失败的时候，杭州会多留旧副本。用户 21:0x 在语流 A1 选了「两处都做（推荐）」。
- **撤回**：删掉这个 drop-in，再 `systemctl daemon-reload`。

### 20:53–20:54 · 杭州和香港：删掉不在轮换里的旧数据库副本（不可恢复）

- **改了什么**：
  - 杭州：删了 `/www/backup/flow/daily` 里杭州时期（11-11 到 11-23）的每日备份目录 14 个；还有 42 个数据库文件：迁移留下的 3 份、
    `/root/claude-ops/backup-*/flow-before.sqlite3` 22 份、已停用的杭州 Flow 数据目录里的旧库，连同各自的 -wal、-shm。
    杭州只留异地镜像 `/www/backup/flow-hk/daily`。
  - 香港：删了 4 份名字不归 14 天清理管的发版前副本（`backup-v5`、`v5b2`、`narration`、`vocab-20261122`，连 -wal、-shm 共 12 个文件）。
- **谁、为什么**：语流 A1。这些副本不归 14 天的自动清理管，永远不会自己删掉；删完以后，留下的数据库副本都在轮换里。
  用户 20:5x 在语流 A1 的确认框里选了「全删（推荐）」。
- **剩下的**：香港正式版的每日备份 6 份、内测版 2 份（各留 14 份）；`backup-pull`、`backup-pull-beta` 里的发版前副本 161 份（满 14 天自动删）；
  杭州的镜像 4 份。
- **撤回**：不能撤回。

### 20:45–20:46 · 两个站：删掉已注销账号留下的行（#416）

- **改了什么**：两个站先各跑一次每日备份服务（正式版 20:45:04、内测版 20:45:56，都核对过能恢复），然后用 www 用户、带那个站的 env
  跑 `account_data.py orphans --apply`。正式版删了 4 行（tts_import 1 行、tts_usage 3 行），内测版删了 6 行（1 + 5），删完再数一遍是 0。
  flow 和 flow-beta 都在正常跑，health 200。
- **谁、为什么**：语流 A1。r39 带上 #416（注销账号和导出把账号列不叫 user_id 的表也算上）以后，20:36 先只数了一遍；
  用户 20:4x 在语流 A1 的确认框里选了「删，先留副本」。
- **备份**：两个站 daily 目录里 `20261126-2045` 开头的那两份。
- **撤回**：删掉的行不能直接撤回；要找回，从这两份备份里取那几行。

### 18:03 · 香港：安卓 1.0.5 放进下载目录

- **改了什么**：
  - 新文件 `/www/wwwroot/flow-downloads/flow-android-1.0.5.apk`（1,147,945 字节，sha256 `b28cd221…c55c8`，code 6，证书和 1.0.4 相同）；
  - `latest.json` 的 android 改成 1.0.5，notes 用的是语流 C2 写的那句；
  - 每个平台只留两版：`flow-android-1.0.1.apk` 和 `1.0.2.apk` 挪进了 `/root/claude-ops/backup-downloads/`，没删，那两个下载链接现在是 404。
- **谁、为什么**：语流 A1，安卓 1.0.5（#467）。用户在 A1 选了「放（推荐）」。
- **备份**：`/root/claude-ops/backup-latest-json-20261126-180316.json`。
- **撤回**：把 `latest.json` 的 android 一项按行改回 1.0.4。已经升到 1.0.5 的手机降不回去。

### 16:40 · 杭州：XMC 工作台首页的语流后台拆成两个入口

- **改了什么**：`/www/wwwroot/xmc.hk/index.html`（XMC 工作台首页）里原来的「语流 Flow 后台」拆成两个：「语流 · 正式版后台」（`/flow/`）和
  「语流 · 内测版后台」（`/flow-beta/`），入口从 25 个变成 26 个。新文件 41,927 字节，sha256 `43d08445…`。
- **谁、为什么**：语流 A1，跟着内测版后台接通。用户在 A1 选了「改（推荐）」。本机 xmc-ui 的 `site-v5/new/index.html` 已经同步成线上这一版，
  AGENT-MANUAL 6.4 也记了一条（这两个文件都还没提交）。
- **备份**：`/www/backup/xmc.hk/index.before-flowbeta-20261126.html`。
- **验证**：语流 A1 从外面核过，用户的 Access 登录状态下，两个入口都能进。
- **撤回**：按行改回：把「语流 · 正式版后台」「语流 · 内测版后台」这两个 `li` 改回原来那一个「语流 Flow 后台」，原文在备份里。
  不要整份存回，这个首页别的会话也会改，整份存回会把别人后来加的入口冲掉。

### 15:52 · 两个站：暂停满 30 天的账号真的删除（env 各加一行）

- **改了什么**：`/etc/flow.env`（54 行变 56 行）和 `/etc/flow-beta.env`（62 行变 64 行）各加了一行注释和 `FLOW_PURGE_PAUSED=on`，flow 和 flow-beta
  各重启一次，health 200。按 #373，暂停满 30 天的账号从此自动删除，备份在才删。两边现在暂停的账号都是 0 个。
- **谁、为什么**：语流 A1。用户在 A1 选了「两边都打开（推荐）」。
- **备份**：`/root/claude-ops/flow.env.bak-purge-20261126-155251` 和 `flow-beta.env.bak-purge-20261126-155251`。
- **撤回**：按行删掉这两行，再各重启一次。

### 15:52 · 内测版：发版前的数据库副本满 14 天就删

- **改了什么**：`/etc/systemd/system/flow-backup-beta.service` 加了一行 `Environment=FLOW_PRUNE_DRY_RUN=0`，然后 `daemon-reload`。从此内测版
  发版前留的数据库副本满 14 天就删，不再只列出来。
- **谁、为什么**：语流 A1。用户在 A1 选了「满 14 天就删（推荐）」。
- **撤回**：按行删掉这一行，再 `daemon-reload`。

### 15:52–15:54 · 香港和杭州：删掉备份里的明文 flow.env（不可恢复）

- **改了什么**：只删了设置文件的明文副本，数据库备份都留着。
  - 香港（15:52）：`/www/backup/flow/daily` 里 4 份，是 11-23、11-24、11-25 和 11-26 03:15 那四份备份里的；
  - 杭州（15:54）：21 份。`/www/backup/flow-hk/daily` 4 份，`/www/backup/flow/daily` 14 份（搬家前的），
    `/root/claude-ops/backup-survey-20261122-*` 2 份，`/root/migration-extra` 1 份。

  删完以后，两台服务器上除了 `/etc` 里正在用的那两份，再没有明文的 flow.env。之后的备份都是加密的（15:40 那条）。
- **谁、为什么**：语流 A1。用户在 A1 选了「删掉（推荐）」，并确认了这是不可恢复的删除。
- **撤回**：没法撤回。

### 15:43 · 语流：手动跑一次备份，确认加密

- **改了什么**：手动跑了一次正式版的 `flow-backup.service`：成功，存下来的是 `flow.env.age`。从今晚 03:15 起每天的备份都加密。
- **谁**：语流 A1。

### 15:41 · 内测版：每天备份（新的 systemd 服务和定时器）

- **改了什么**：新建 `flow-backup-beta.service` 和 `.timer`：每天 03:35，用 `FLOW_CHANNEL=beta` 跑 `/www/wwwroot/flow-beta/ops.py backup`，已经 enable。
  第一次 15:41:35 跑成功，加密，29MB。代码那边是 #435（ops.py 按站点区分），跟 b127 上了内测版。
- **谁、为什么**：语流 A1。用户在 A1 选了「内测版也每天备份（推荐）」。
- **撤回**：disable 并删掉这两个文件，再 `systemctl daemon-reload`。

### 15:40 · 两个站：备份里的设置文件加密（装 age，env 各加一行）

- **改了什么**：
  - 15:40:04 用 apt 装了 age 1.1.1（Ubuntu 官方包），安装日志 `/root/claude-ops/apt-age-20261126-154004.log`；
  - 15:40:12 `/etc/flow.env`（第 54 行）和 `/etc/flow-beta.env`（第 62 行）各加了一行注释和 `FLOW_BACKUP_AGE_RECIPIENT`。值是用户 11-25 生成的
    age 公钥，私钥只在用户自己的密码管理器里。不用重启，`ops.py` 每次自己读这一行。
- **谁、为什么**：语流 A1，#264 一直没做的那步服务器操作。用户在 A1 选了「两边都加密（推荐）」。
- **验证**：A1 说，面板偶尔会把同一条命令跑两遍；这次第一遍做完了，第二遍被脚本开头的检查拦下，什么都没改。
- **备份**：`/root/claude-ops/flow.env.bak-age-20261126-154004` 和 `flow-beta.env.bak-age-20261126-154004`。
- **撤回**：按行删掉这两行（注释和 `FLOW_BACKUP_AGE_RECIPIENT`），之后的备份就又存明文。

### 14:43 · 内测版：新注册要邀请码（`/etc/flow-beta.env` 加两行）

- **改了什么**：`/etc/flow-beta.env` 加了一行注释和 `FLOW_SIGNUP_INVITE_ONLY=1`，58 行变 60 行，然后重启 flow-beta。从这以后，内测版新注册要邀请码；
  已经有的账号和老师注册链接照常。正式版不变。
- **谁、为什么**：语流 A1。打开之前，A1 先在内测版后台发了一个试用码（1 次、3 天，备注「A1 试用」），码本身不写在这里。
  用户在 A1 那边选了「打开（推荐）」。
- **撤回**：按行删掉这两行，重启 flow-beta。

### 14:21 · 杭州：内测版后台接到香港（隧道、页面同步、nginx）

- **改了什么**：
  - 新服务 `flow-admin-hk-beta.service`：SSH 隧道，把杭州本机的 8093 接到香港本机的 8093；
  - 新服务 `flow-admin-beta-ui-sync.service` 和它的 `.timer`：每 10 分钟从香港拉 `/www/wwwroot/xmc.hk/flow-beta` 的三个页面文件；
  - 新目录 `/www/wwwroot/xmc.hk/flow-beta`；
  - nginx 新文件 `/www/server/panel/vhost/nginx/extension/xmc.hk/flow-beta-admin.conf`：`/flow-beta/api/` 转到 8093，`nginx -t` 通过后 reload。

  正式版的 `flow-admin-hk`、`flow-admin-ui-sync` 和 `flow-admin.conf` 都没动。
- **谁、为什么**：语流 A1·发版和服务器，接着 13:15 开端口，给语流 B6 的内测版后台用。用户在 A1 的原话按顺序是「新建一个应用（推荐）」「你来做」「可以（推荐）」。
- **撤回**：停用并删掉这两个服务和定时器，删掉那个 nginx 文件，再 reload。

### 14:14 · 内测版：后台按 Cloudflare Access 认人（`/etc/flow-beta.env` 加三行）

- **改了什么**：`/etc/flow-beta.env` 加了三行：一行注释、`FLOW_ACCESS_TEAM`（照抄正式版那一行）、`FLOW_ACCESS_AUD`（新应用的），55 行变 58 行，
  然后重启 flow-beta。值不写在这里。
- **谁、为什么**：语流 A1，给语流 B6 的内测版后台用。用户的原话见 14:21 那条。
- **撤回**：按行删掉这三行，重启 flow-beta。

### 14:1x · Cloudflare：给内测版后台新建一个 Access 应用

- **改了什么**：Cloudflare Access 新建应用「flow-beta console」，只管 `xmc.hk/flow-beta`；策略用 panel-admins-otp，和 xmc.hk 整站那个应用同一条；
  会话 24 小时。
- **谁、为什么**：语流 A1，给内测版后台用，用户选了「新建一个应用（推荐）」。
- **撤回**：在 Cloudflare 上删掉这个应用。

### 13:46 · 语流：单词搭配计划里改正放行时间

- **改了什么**：`/www/wwwroot/flow/data/word-extras/plan.json` 里 `approved` 那一栏，用户放行的时间原来误写成 14:0x，改成
  「13:4x（写文件前）「可以，今晚开始」」。其他数值没动，文件仍是 www:www 644。
- **谁**：语流 B7。
- **备份**：`/root/claude-ops/word-extras-plan.json.bak-20261126-134653`。
- **撤回**：不用撤，只改了一行说明。

### 13:42 · 语流：单词搭配半量的夜间计划

- **改了什么**：用 www 用户新建了 `/www/wwwroot/flow/data/word-extras/plan.json`（数据目录，不是设置文件）：
  - 词书：中考、高考、四级、六级、雅思；
  - 花费：第一晚最多 ¥2，之后每晚最多 ¥8，总共最多 ¥10，最多 4 晚；2026-11-27 起，12-03 以后不再跑；第一晚跑完自动停下等看结果
    （`hold_after_first`）；用它自己的上限（`own_cap`）。
  - 网站每晚 02:00–05:00 照它跑 word_extras（#334，r37 上线）。计划生效期间，这次跑的花费不算进每天的总预算和每晚的批量上限，
    计划结束后自动恢复。
- **谁、为什么**：语流 B7。写之前先用 www 试跑过，不调 AI：8,061 个词，走批量线路，提示词 v5。
- **用户的原话**：
  - 11-25（经 A0）：半量，每晚批量照原来的上限，不超过 ¥3；
  - 11-26 00:3x 在 B7：「暂时放行预算上限，跑完收紧」；
  - 11-26 13:4x 在 B7 的选项卡上，具体数字写明以后：「可以，今晚开始」，在写文件之前。
- **撤回**：删掉这个 `plan.json`，或者在里面加 `"paused": "原因"`，当晚就不会再跑。已经生成的内容在 `vocab_extras` 表里，
  `hidden` 列可以整批藏起。单词页面上线以前，学员看不到这些内容。

### 13:15 · 内测版：给内测版的后台开端口

- **改了什么**：`/etc/flow-beta.env` 里原来空着的 `FLOW_ADMIN_PORT=` 改成 8093，只听 127.0.0.1；另加一行 `FLOW_ADMIN_EMAILS`，照抄正式版那一行
  （值不写在这里）。然后重启 flow-beta。正式版没动。
- **谁、为什么**：语流 A1·发版和服务器，语流 B6 内测版后台的第 1 步。用户在 A1 那边选了「新建一个应用（推荐）」。
- **备份**：`/root/claude-ops/flow-beta.env.bak-console-20261126-131557`。
- **撤回**：把 `FLOW_ADMIN_PORT=` 改回空的，删掉 `FLOW_ADMIN_EMAILS` 那一行，重启 flow-beta。按行撤回，不要拷回整份备份。

### 11:35 · 语流：删掉关着的 Gemini 主模型名

- **改了什么**：`/etc/flow.env` 删掉 `FLOW_AI_MODEL=` 那一行（第 15 行，54 → 53 行），只删这一行；`FLOW_AI_URL`、`FLOW_AI_KEY`（网关，
  文字和 Omni 也在用）不动。内测版测过以后，语流 A1 11:41 重启 flow。r37（`37fb6e4`）里有 #390（主 AI 关着时，不填主模型名也算 AI 可用）。
- **谁**：语流 B7 改文件，语流 A1 重启。用户在 B7 回了「可以，照这样做」，在 A1 选了「可以，内测版先（推荐）」。
- **验证**：运行中的进程环境里已经没有这一项；主 AI 关着，AI 可用；15 种文字任务和录音任务的线路不变；重启后日志里没有报错。
  重启后学员还没用过 AI，真实调用已经在内测版上验过。
- **备份**：`/root/claude-ops/flow.env.bak-nogemini-20261126-113542`。
- **撤回**：在原来的位置加回 `FLOW_AI_MODEL=` 那一行（原值见备份），重启 flow。按行撤回，不要拷回整份备份。

### 11:27 · 内测版：删掉关着的 Gemini 主模型名

- **改了什么**：`/etc/flow-beta.env` 删掉 `FLOW_AI_MODEL=` 那一行（第 13 行，55 → 54 行），只删这一行；`FLOW_AI_URL`、`FLOW_AI_KEY` 不动。
  语流 A1 11:34 重启 flow-beta，11:52 自动发版又重启了一次。前提是 #390，已经在 b110 里。
- **谁**：语流 B7 改文件，语流 A1 重启。用户的原话同上。
- **验证**：运行中的进程环境里已经没有这一项；AI 可用；15 种文字任务和录音任务的线路不变；11:34 以后 24 次文字调用、2 次朗读
  全部成功，没有一次走 Gemini。
- **备份**：`/root/claude-ops/flow-beta.env.bak-nogemini-20261126-112737`。
- **撤回**：在原来的位置加回 `FLOW_AI_MODEL=` 那一行（原值见备份），重启 flow-beta。按行撤回，不要拷回整份备份。

### 09:34 · 香港：Linux 0.1.1 测试版放进下载目录

- **改了什么**：下载目录加了 Linux 的 AppImage、deb 和 `SHA256SUMS.txt`；`desktop/latest.json` 加了 linux-x86_64（Mac、Windows 不变），
  `latest.json` 加了 linux-appimage、linux-deb。
- **谁、为什么**：语流 A1·发版和服务器，桌面版 Linux（#310）。用户的原话：「放（推荐）」。
- **备份**：两份清单的备份在 `/root/claude-ops/backup-*-20261126-093428.json`。
- **撤回**：两份清单里删掉 linux 那几项；三个文件挪到 `/root/claude-ops`。

### 09:34 · 香港：安卓 1.0.4 放进下载目录

- **改了什么**：下载目录加了 1.0.4 的 apk（1,143,849 字节，sha256 `634fa483…`），`latest.json` 的 android 改成 1.0.4、code 5，
  App 里会提示更新。
- **谁、为什么**：语流 A1，安卓 1.0.4（#332）。用户的原话：「放（推荐）」。
- **备份**：`latest.json` 的备份在 `/root/claude-ops/backup-*-20261126-093428.json`。
- **撤回**：把 `latest.json` 的 android 改回 1.0.2（code 3）。1.0.2 的 apk 还在。

### 09:21 · 香港：下载的 nginx 规则放宽

- **改了什么**：`/www/server/panel/vhost/nginx/extension/flowlang.cn/download.conf`：下载文件名允许大写和下划线，放行 AppImage、deb，
  加上 `/download/SHA256SUMS.txt`。`nginx -t` 通过以后 reload。
- **谁、为什么**：语流 A1，给 Linux 测试版的文件名用。
- **备份**：`/root/claude-ops/backup-download-conf-20261126-092156.conf`。
- **撤回**：只改回下载那一条规则和 `SHA256SUMS.txt` 那一段，`nginx -t` 通过后 reload。

### 09:17 · 香港：nginx 日志按天切，留 14 天

- **改了什么**：新文件 `/etc/logrotate.d/flow-nginx`：`flow.jasa.hk.log` 和 `error.log` 每天切一次，留 14 天。
- **谁**：语流 A1。用户的原话：「按天切，留 14 天（推荐）」。
- **撤回**：删掉 `/etc/logrotate.d/flow-nginx`。

### 00:42 · 两个站：能力测评的口语题走 Omni（`FLOW_AUDIO_ROUTES` 加一段）

- **改了什么**：香港 `/etc/flow.env` 第 41 行、`/etc/flow-beta.env` 第 50 行，`FLOW_AUDIO_ROUTES` 行尾加了 `,*=flow-audio-omni-flash`，
  然后重启了 flow 和 flow-beta。意思是：没有点名的录音任务，都走 `flow-audio-omni-flash`。
- **为什么**：2026-11-25 16:28 关了主 AI（`FLOW_MAIN_AI=off`）以后，录音线路里没有 `next-assess-speaking`，「能力测评 · 口语」从那时起
  每次都失败，今晚有 2 位学员碰到。语流 B7 查出来的，语流 A1 改的。
- **用户的原话**：00:4x 在语流 A1 的确认框里选了「加一条「*」，现在生效（推荐）」。
- **验证**：`audio_route('next-assess-speaking')` → `flow-audio-omni-flash`，其他已经点名的线路不变。
- **备份**：两个文件旁边的 `*.bak-audiostar-20261126-004210`。
- **撤回**：删掉行尾的 `,*=flow-audio-omni-flash`，重启 flow 和 flow-beta。只改这一段，不要拷回整份备份。

## 2026-11-25

### 21:42 · 杭州：ops-log 补记两条（jasa.hk 换片、产品页加「在哪儿都能学」）

- **改了什么**：`/www/wwwroot/jasa-ops/ops-log.md` 补了两条，都写明是补记：
  - 09:46 换片那条，放在早上 09:46 那几条自动记录下面；
  - 21:31「在哪儿都能学」那条，放在 21:32 清缓存下面。

  没有走 `jasa-ops-add` 的 root 任务，用面板的文件接口照同步规矩写的：先用临时名上传、核对；替换前确认服务器上的文件没被改过
  （sha256 一致）；21:42:28 换好，读回来一致，属主和权限仍是 www、755。
- **谁、为什么**：语流 D3·宣传和下载页（原 17）。用户说「ops你来」，所以「在等的」表里那一行删掉了。
- **备份**：`/www/backup/jasa-ops/ops-log.before-flow-d3-20261125.md`。本机镜像 `xmc-ui/jasa-site-ops/ops-log.md` 也同步成了服务器这一版，
  原文件备份在那里的 `backups/ops-log.before-sync-20261125.md`。
- **撤回**：删掉这两条补记，别的内容不动。

### 21:31 · 杭州：jasa.hk 的 Flow 产品页加「在哪儿都能学」

- **改了什么**：jasa.hk 中文 Flow 产品页的页面文件，加了平台卡和「下载安装」按钮，常见问题补了一句。21:32 清了缓存。
- **谁、为什么**：语流 D3·宣传和下载页（原 17），配合今天开放的 App 下载。用户看过预览后说「可以发」。
- **验证**：从公网取回的页面和上传的文件逐字节一致。
- **备份**：`/www/backup/jasa-flow-apps-20261125/`。
- **撤回**：用备份目录里的文件换回来，再清一次缓存。
- 杭州 ops-log 的条目 21:42 由语流 D3 补上了，见上面 21:42 那条。

### 21:16 · 语流：后台按 Cloudflare Access 认人（`/etc/flow.env` 加两行）

- **改了什么**：`/etc/flow.env` 第 52、53 行加了 `FLOW_ACCESS_TEAM` 和 `FLOW_ACCESS_AUD`（值不写在这里），然后重启 flow。
  有了这两行，后台就按 Cloudflare Access 的登录凭证认人（#258）。
- **谁、为什么**：语流 A1·发版和服务器（原 2）。用户 19:58 选了「加（推荐）」，20:20 改成「合 #292，上线后再加（推荐）」；
  #292（发版自检改查「不带凭证会被挡下」）已经跟着 r33 上线。
- **备份**：`/etc/flow.env.bak-access-20261125-211642`。
- **撤回**：删掉 `FLOW_ACCESS_TEAM` 和 `FLOW_ACCESS_AUD` 这两行，重启 flow。

### 18:43 · 香港：桌面版 0.1.1 和自动更新

- **改了什么**（18:3x 上传，18:43 生效）：
  - `/www/wwwroot/flow-downloads/` 加了三个文件：`flow-windows-0.1.1-setup.exe`、`flow-mac-0.1.1.dmg`，还有 Mac 自动更新用的
    `flow-mac-0.1.1.app.tar.gz`。0.1.0 的文件留着。
  - 新文件 `/www/wwwroot/flow-downloads/desktop/latest.json`，对外地址是 `flowlang.cn/desktop/latest.json`，不缓存。这是桌面版的
    自动更新清单，装了 0.1.1 的电脑会来查它。
  - `/download/latest.json`：windows、mac 两项换成 0.1.1。
  - nginx 片段 `extension/flowlang.cn/download.conf`：放行 `.tar.gz`，加上 `/desktop/latest.json`。`nginx -t` 通过后才 reload。
- **谁、为什么**：语流 A1·发版和服务器（原 2），桌面版 0.1.1（#253）。用户在 A1 那边点了「放」。
- **验证**：从外网核对了 sha256、文件类型、不缓存，清单和本地的一字不差。
- **备份**：原来的 nginx 片段和 `latest.json` 都在 `/root/claude-ops`。
- **撤回**：删掉 `desktop/latest.json`，自动更新就停了；`/download/latest.json` 改回 0.1.0；nginx 只改回那两项。

### 18:4x · GitHub：桌面版的 Release `desktop-v0.1.1`

- **改了什么**：在公开仓库建了 Release `desktop-v0.1.1`，tag 打在 `e68fc08`。附件只有 `SHA256SUMS.txt` 和两个 `.sig`，安装包本身
  放在香港的下载目录里。
- **谁、为什么**：语流 A1，用户点了「发」。桌面版的自动更新要核对签名，签名文件就从这里取。
- **撤回**：删掉这个 Release 和 tag。
### 17:27 · 香港：SSH 只开给杭州，root 只能用钥匙登

- **改了什么**（17:27:49）：
  - 防火墙（ufw）：新加一条，22 端口只开给杭州服务器；删掉对全网开放的 22 规则，IPv4、IPv6 都删了。80、443 不变。
  - sshd：`PermitRootLogin` 从 `yes` 改成 `prohibit-password`，root 只能用钥匙登。`sshd -t` 通过以后 reload。
- **谁、为什么**：语流 A1·发版和服务器（原 2），安全检查的一项，接着 17:09 那条做的。用户 17:2x 在 A1 那边点了「都做」。
- **怎么防止把自己锁在外面**：改之前排了一个 10 分钟后自动回退的任务，核对通过以后 17:29:49 取消了。核对了三件事：
  - 杭州照常登录；
  - 后台隧道正常；
  - 外面的连接被防火墙挡下。
- **备份**：`/root/claude-ops/backup-sshd_config-20261125-172748`。
- **撤回**：运行 `/root/claude-ops/ssh-lock-rollback.sh`。它会重新放开 22/tcp、删掉只许杭州那条、恢复 sshd_config 并 reload。

### 17:21 · 香港：安卓 1.0.2 放进下载目录，`latest.json` 换成 1.0.2

- **改了什么**：
  - `/www/wwwroot/flow-downloads/` 加了 `flow-android-1.0.2.apk`（1,106,916 字节，sha256 `5aca76bd…e099`，versionCode 3）。
    1.0.1 的文件留着，回退时用。
  - `latest.json` 的 android 一项换成 1.0.2，新加了 `code` 和 `notes` 两个字段。从 1.0.2 起，App 读这一项来提示更新（#232）。
- **谁、为什么**：语流 A1·发版和服务器（原 2）。用户在 A1 那边同意了：「放」。
- **备份**：原来的 `latest.json` 在 `/root/claude-ops/backup-latest-json-*.json`。
- **撤回**：把 `latest.json` 的 android 一项改回 1.0.1。

### 17:09 · 香港：root 的一把 SSH 钥匙只能从杭州用

- **改了什么**：`/root/.ssh/authorized_keys` 里 `flow-hk-migrate` 那把钥匙前面加了 `from="<杭州服务器>"`，只认杭州来的连接。
  sshd 没重启，别的钥匙没动。
- **谁、为什么**：语流 A1·发版和服务器（原 2），安全检查的一项。用户 17:0x 在 A1 那边同意的：「加限制」。
- **验证**：改完以后杭州登录了 4 次，都通过了，后台隧道也正常。
- **备份**：`/root/claude-ops/backup-authorized_keys-20261125-170942`。
- **撤回**：拿备份里的那一行换回来，只换这一行。

### 16:28 · 语流：学员请求的备用和发音都走百炼（`/etc/flow.env` 加两行）

- **改了什么**：`/etc/flow.env` 末尾加了两行（第 50、51 行），然后重启 flow：
  - `FLOW_MAIN_AI=off`：不再把学员请求交给 Gemini，「发音入门」里读单词改由 Qwen-Omni 来听，结果只作参考；
  - `FLOW_BACKUP_AI_MODEL=flow-text-qwen-plus`：文字 AI 出错时，由百炼上的 qwen-plus 接上。
- **谁、为什么**：语流 A1·发版和服务器（原 2），r32（#175）的第二步。用户在 A1 的确认框里点了「发」，同时点了「加」。
- **验证**：加完以后完整测试 153/153，没有 Gemini 调用，也没有 asr 调用。
- **备份**：`/etc/flow.env.bak-mainoff-20261125-162802`。
- **撤回**：删掉 `FLOW_MAIN_AI` 和 `FLOW_BACKUP_AI_MODEL` 这两行，重启 flow。

### 16:25 · 香港：安卓 1.0.1 放进下载目录

- **改了什么**：`/www/wwwroot/flow-downloads/` 加了 `flow-android-1.0.1.apk`（1,086,436 字节，sha256 `fca780b8…5cf1`），
  `latest.json` 加了 android 一项。nginx 没动（15:51 的片段已经认 `.apk`）。
- **谁、为什么**：语流 A1，用户 15:51 那句「开放，安卓好了也放」；语流 D2 同意了。
- **备份**：原来的 `latest.json` 在 `/root/claude-ops/backup-latest-json-*.json`。
- **撤回**：把 apk 挪到 `/root/claude-ops`，`latest.json` 里删掉 android 那一项。

### 15:51 · 香港：开放 App 下载（flowlang.cn/download/）

- **改了什么**：
  - 新目录 `/www/wwwroot/flow-downloads/`（root，目录 755，文件 644），现在有三个文件：
    - `flow-windows-0.1.0-setup.exe`（1,660,831 字节，sha256 `a516d337…fcff21`）；
    - `flow-mac-0.1.0.dmg`（4,492,575 字节，sha256 `57f88042…2ed85491`）；
    - `latest.json`。
  - 新的 nginx 片段 `/www/server/panel/vhost/nginx/extension/flowlang.cn/download.conf`，15:51 装上，15:53 修正过一次：
    - `/download/latest.json` 不缓存；
    - `/download/flow-*.apk`、`.exe`、`.dmg` 一律作为下载，缓存一年；
    - `/download/` 下面别的都回 404。
  
  Flow 程序和 `/etc/flow.env` 都没动，和发版无关。
- **谁、为什么**：语流 A1（原 2），放桌面版的第一批安装包。用户：「开放，安卓好了也放」。安卓包以后照同样的步骤加，用户已经同意。
- **备份**：第一版 nginx 片段 `/root/claude-ops/backup-download-conf-20261125-155353.conf`。
- **撤回**：删掉 `download.conf`，`nginx -t` 通过后 `nginx -s reload`；三个文件挪到 `/root/claude-ops`。

### 15:50 · 内测版：学员请求的备用和发音都走百炼（`/etc/flow-beta.env` 加三行）

- **改了什么**：`/etc/flow-beta.env` 末尾加了三行（一行注释，加上 `FLOW_MAIN_AI=off` 和 `FLOW_BACKUP_AI_MODEL=flow-text-qwen-plus`），
  然后重启 flow-beta。和语流 16:28 那两行一样，内测版先上。
- **谁、为什么**：语流 B7·AI 模型与费用（原 12）做的，语流 A1 转来记账；配合 #175。
- **备份**：`/root/claude-ops/flow-beta.env.before-mainoff-20261125-154926`。
- **撤回**：删掉末尾这三行，重启 flow-beta。

### 13:10 · AI 网关：给 #175 加两个模型名

- **改了什么**：网关数据库的 models 表加了两个名字，都加进了 flow 这把钥匙的允许列表：
  - `flow-text-qwen-plus` → aliyun 上游的 qwen-plus；
  - `flow-audio-asr-flash` → aliyun 上游的 qwen3-asr-flash。
  
  这两个名字是给 #175（备用改成 qwen-plus、发音换百炼语音识别）准备的，还没有哪个站在用。
- **谁、为什么**：语流 B7（原 12）。用户在选项卡上选了「可以（推荐）」。
- **备份**：`/root/claude-ops/api.sqlite3.before-aliases-20261125-131036`（数据库里有 key，root 600，不外传）。
- **撤回**：`DELETE FROM models WHERE alias IN ('flow-text-qwen-plus','flow-audio-asr-flash');`，再从 flow 钥匙的允许列表里去掉这两个名字。

### 13:05 · 两个站：学员请求不再走 Gemini

- **为什么**：合规。用户在语流 A0（原 1） 选了「换成国内已备案模型（推荐）」。语流 D2（原 23） 的结论是：Gemini 在国内没有生成式 AI 备案，
  学员录音发过去又算个人信息出境。Gemini 只留给内部开发和评测。
- **改了什么**：在香港的 AI 网关里。网关数据库是 `/www/xmc-api/data/api.sqlite3`，每次请求都现读，所以不用重启 xmc-api。改了三处：
  - tokens 表里 name='flow' 这把钥匙（两个站共用）的 allowed_models，从不限改成只列 `flow-*` 的模型名
    （flow-audio-*、flow-batch-*、flow-eval-*、flow-search-*、flow-text、flow-text-ds-flash、flow-text-qwen-plus、flow-tts）。
    这样语流再要 `gemini-3.8-flash` 就回 403。别的钥匙不受影响。
  - model_fallbacks 表：`flow-text-ds-flash` → gemini-flow 这条备用线路关了（enabled=0）。
  - models 表：`flow-text` 原来指 gemini-flow 上的 gemini-3.8-flash，改指 aliyun 上的 deepseek-v4.1-flash。两个站的
    `FLOW_TEXT_AI_MODEL=flow-text` 不用改。
  - 内测版：`/etc/flow-beta.env` 第 50 行 `FLOW_AUDIO_ROUTES` 末尾加 `,next-say=flow-audio-omni-flash`，重启 flow-beta，
    确认运行中的进程已经用上，所以内测版的发音改走 Omni。
  - 语流的设置文件没动。语流的发音（next-say）走的是 Gemini，所以现在回 403，等于暂停；页面上的提示还是 r28、r30 的旧说法。
  - 热点检索这次没改：它走主模型 Gemini 加搜索，所以跟着一起停了。热点本身已经由 #171 暂停。
- **谁**：语流 B7（原 12），用户在语流 B7（原 12） 的选项卡里同意。问的是「现在就停掉学员那边的 Gemini……发音打分怎么办？」，
  用户选了「内测版改 Omni，正式版暂停（推荐）」。
- **核对**：主模型 Gemini 回 403；`flow-text` 由 deepseek-v4.1-flash 回答。正式版 r30 的完整自检里，发音两项和一次语音对话的转写
  回了 403（见 releases.md 的 r30），和预想的一样。
- **备份**（香港，root 600，数据库里有 key，不外传）：`/root/claude-ops/api.sqlite3.before-nogemini-20261125-130550`，
  `/root/claude-ops/flow-beta.env.bak-say-20261125-130550`；日志 `/root/claude-ops/nogemini-20261125.log`。
  网关说明书第 6.5 节和变更记录都同步了，运维记录 13:24 写过。
- **撤回**：撤回会让学员重新用上 Gemini，和合规决定相反，要用户点头才做。在香港对网关数据库用 sqlite3 执行：
  - `UPDATE tokens SET allowed_models='null' WHERE name='flow';`
  - `UPDATE model_fallbacks SET enabled=1 WHERE alias='flow-text-ds-flash' AND upstream_id=(SELECT id FROM upstreams WHERE name='gemini-flow');`
  - `UPDATE models SET upstream_id=(SELECT id FROM upstreams WHERE name='gemini-flow'), target='gemini-3.8-flash' WHERE alias='flow-text';`
  - 内测版：`sed -i '/^FLOW_AUDIO_ROUTES=/ s/,next-say=flow-audio-omni-flash//' /etc/flow-beta.env && systemctl restart flow-beta`
    （只动这一行）。

### 10:27 · AI 网关：不再为已经离开的调用方试备用线路

- **改了什么**：xmc-api 的 `control_plane.py`（patch_nobackup）：调用方已经断开的请求，不再去试备用线路。
  起因是内测版 b30 自检里「导入补题」失败：10:00:36 那次 next-enrich 发给百炼 DeepSeek，600 秒没回。Flow 85 秒就放弃了，
  网关等满 600 秒以后又去问备用的 Gemini，答案没人收。Flow 这边同时有 #130（文字请求 45 秒没回就换）。
- **谁**：语流 B7（原 12）。用户：「测好就装」。
- **备份**：`/root/claude-ops/xmc-api-control_plane.py.before-nobackup-20261125-102756`。
- **撤回**：把这份备份换回去，重启 xmc-api。前提是之后没人再改过这个文件，换之前先对一下。

### 10:20 · AI 网关：客户端断开后放掉位子

- **改了什么**：xmc-api 的 `control_plane.py`（patch_disconnect）：客户端已经断开，或者流交出去 30 秒还没开始，网关就放掉它占的
  并发位子，并照常记账（记成 499）。起因同上（b30 的导入补题）。上游读超时还是 600 秒，以后再定。
- **谁**：语流 B7（原 12）。用户：「测好就装」。
- **备份**：`/root/claude-ops/xmc-api-control_plane.py.before-disconnect-20261125-102016`。
- **撤回**：把这份备份换回去，重启 xmc-api。它在 10:27 那次之前，要撤就两次一起按顺序撤。

### 09:46 · 杭州：jasa.hk 的 Flow 介绍页换成「一分钟看懂语流」

- **改了什么**：09:45:58–09:46:04 通过杭州的宝塔面板，换了 jasa.hk 五个 `/projects/flow/` 页面的视频块：
  - 中文标题「一分钟看懂语流」，另外四种语言是「Flow in about a minute」，配 13 句英文旁白；
  - 新文件 `flow-film-h.mp4`、`flow-film-v.mp4` 和两张封面（`?v=20261125`），旧的 flow-45 文件没动。
  
  09:46:34 清了全站缓存。jasa.hk 在杭州服务器上，不是 Flow 的两个站。
- **谁**：语流 17（宣传资料）。
- **对外**：更新日志 `2026-11-25-flow-film-2` 走 jasa.hk 后台的「草稿 → 发布」，用户看过全文，回答「就这样」。
- **备份**：杭州 `/www/backup/jasa-flow-film2-20261125/`。
- **撤回**：把备份换回去，再清一次缓存。
- **没做完**：杭州 ops-log 的详细条目没写进去。要建一次性 root 任务，被语流 D3（原 17） 的权限检查拦下了；内容在
  `flow-promo/site2/OPS-LOG-ENTRY.md`，等用户自己补（见上表）。

### 08:47 · 语流：朗读改成 22050 采样率

- **改了什么**：`/etc/flow.env` 第 49 行加 `FLOW_TTS_SAMPLE_RATE=22050`，然后重启 flow。
- **谁、为什么**：语流 A1（原 2）。内测版 08:15 起已经是 22050，文件小约 20%，速度不变。用户听了两个试听链接，说「听不出，改」。
- **备份**：`/root/claude-ops/flow.env.bak-ttsrate-20261125-084700`（只用来对照）。
- **核对**：进程读到的是 22050；用服务自己的环境合成了一句（0.95 秒，43.6 KB），外网取得到（200）。
  第 39–42 行（朗读、Omni）和发信备用那几行都没动。
- **影响**：昨晚按 24000 预生成的那批不再用了，要按 22050 重新生成一次，约 ¥1.5。
- **撤回**：删除 `FLOW_TTS_SAMPLE_RATE` 那一行，然后重启 flow：
  `sed -i '/^FLOW_TTS_SAMPLE_RATE=/d' /etc/flow.env && systemctl restart flow`。

### 08:35 · 香港：告警邮件脚本跟着换发信

- **改了什么**：`/usr/local/sbin/xmc-hz-watch`（香港，杭州出问题时给用户发告警）：
  - 按 UTF-8 读配置；
  - EHLO 报 flowlang.cn；
  - 告警先走飞书（`FLOW_SMTP_FALLBACK_*`），失败再走阿里云。告警是发给用户自己的，所以先走用户自己的邮箱。
  
  `--check` 两条通道都能登录。
- **谁**：语流 16，用户同意（08:32，告警优先走飞书）。
- **备份**：`/root/claude-ops/xmc-hz-watch.bak-20261125-mail`。这个脚本只有这一个改动来源，可以整份拷回去再跑 `--check`。
- **要记住**：杭州 `/www/xmc-status/ops` 里的镜像比香港在用的旧，归语流 A1（原 2） 同步。

### 08:34 · 两个站：内容线第 2 批的朗读包

- **改了什么**：装 narration-content2，224 个文件，`audio/index.json` 294 条（原来 266）。两个站读同一个声音目录，装一次两个站都有：
  语流（8090）和内测版（8092）取文件都回 206。
- **谁、为什么**：语流 A1（原 2）。用户：「装」。包是语流 B4（原 14） 做的，经本机中转、用 Chrome 里的宝塔面板分块传上香港，4 个文件的 sha 都核对过。
- **备份**：`/root/claude-ops/backup-narration-content2-20261125-083434`。
- **撤回**：用 `/root/claude-ops/narration-content2.log` 末尾的撤销命令。

### 08:33 · 语流：系统邮件改用 flowlang.cn 发（阿里云邮件推送）

- **改了什么**：`/etc/flow.env` 按键改行：`FLOW_SMTP_*` 改成阿里云邮件推送（465 端口），发件人「语流 Flow」（mail.flowlang.cn
  子域名，不收回信）；另加 `FLOW_SMTP_FALLBACK_*` 指向原来的飞书邮箱，作备用；然后重启 flow。08:33:47 起生效。
  发信规则是 r28 带上的 #93 和 #85：
  - 所有邮件先走阿里云，当场发不出去就换飞书再发一次；
  - 验证码类邮件 10 分钟内重发时，那一封先走飞书；
  - 每周进度和背词提醒不先走飞书；
  - EHLO 报站点域名。
- **谁、为什么**：语流 16。内测版从 00:37 起先用了一晚上。用户 08:32 同意切正式版（SMTP 密码用脚本从内测版配置复制，没人经手）。
- **备份**：`/root/claude-ops/flow.env.bak-20261125-mail`（只用来对照）。
- **核对**：08:34 往 Gmail 发了一封，进了收件箱，SPF、DKIM、DMARC 都 pass，邮件里是新版式，`Received: from flowlang.cn`。
- **撤回**：`python3 /root/claude-ops/mail-sender-undo-prod.py --dry-run` 看要改哪几行，确认后去掉 `--dry-run` 再跑，然后重启 flow。
  它只把 `FLOW_SMTP_HOST/PORT/USER/PASSWORD/FROM` 改回旧值，删掉 `FLOW_SMTP_FALLBACK_*`，别的行不碰。

### 08:3x · 语流：每日 AI 预算定成 ¥5（后台设置）

- **改了什么**：xmc.hk/flow 的 AI 页，每日预算从 ¥6 改成 ¥5，只改了每日那一项。
- **谁、为什么**：语流 A0（原 1），用后台的接口改的。补例句那天临时调到 ¥6，补完以后定下来。用户：「定成 5 元」。
  当天已经花了 ¥6.10，超过 ¥5，所以批量任务当天不再跑，第二天照常。
- **撤回**：同一页改回原来的数。预算经过：01:54 设成 ¥3（语流 A1（原 2））→ 08:1x 临时 ¥6 → 08:3x ¥5。

### 08:30 · 内测版：去掉手工加的写权限 drop-in

- **改了什么**：`/etc/systemd/system/flow-beta.service.d/70-tts-write.conf` 移到
  `/root/claude-ops/backup-flow-beta-dropin-20261125-083059/`（不是直接删），`daemon-reload`，重启 flow-beta。
  部署自己装的 `61-flow-tts.conf` 还在（`ReadWritePaths=-/www/wwwroot/flow/audio/tts`），所以这一份是多余的。
- **谁**：语流 A1（原 2）。用户：「删」。
- **核对**：沙箱里写得进去；用服务自己的环境真的合成了一句（47 个字，1.1 秒，40 KB），外网取得到（200）。
- **撤回**：把文件 mv 回 `flow-beta.service.d/`，`daemon-reload`，重启 flow-beta。

### 08:25 · 语流：跟读也改走 Qwen-Omni

- **改了什么**：`/etc/flow.env` 第 41 行 `FLOW_AUDIO_ROUTES` 的末尾加上 `,next-shadow=flow-audio-omni-flash`，然后重启 flow。
- **谁、为什么**：语流 A1（原 2）。用户：「切，先内测版再正式版」，内测版 08:22 先切过、先测过。
- **备份**：`/root/claude-ops/flow.env.bak-shadow-20261125-082524`（只用来对照）。
- **核对**：完整 e2e 154 项过 153，跟读 3.6 秒，走的是 Omni。没过的一项是一次语音对话 Omni 没给出「听到了什么」，偶发，已转给语流 B7（原 12）。
- **撤回**：只把跟读改回去：`sed -i '/^FLOW_AUDIO_ROUTES=/ s/,next-shadow=flow-audio-omni-flash$//' /etc/flow.env`，然后重启 flow。
- **打分抽查**（语流 B3（原 9），在内测版用临时学员，测完清理了）：同一句读成 4 种，每种 2 次，8 次都由 qwen3.8-omni-flash 回答，每次 3.5–7.9 秒。
  - 读对：85、92 分；
  - 读错 3 个词：78、75 分；
  - 漏读：76、75 分；
  - 只读一半：72 分。
  
  转写逐字正确，读得差的比读对的低 10–20 分；同一段录音打两次分会差几分。有 4 次把 noise-cancelling 里连字符的差别
  当成了问题，#116 改提示词修这个。结论：跟读留在 Omni。

### 08:22 · 内测版：跟读也改走 Qwen-Omni

- **改了什么**：`/etc/flow-beta.env` 第 50 行 `FLOW_AUDIO_ROUTES` 加上 `next-shadow`，然后重启 flow-beta。
- **谁、为什么**：语流 A1（原 2）。用户：「切，先内测版再正式版」。
- **备份**：`/root/claude-ops/flow-beta.env.bak-shadow-20261125-082249`（只用来对照）。核对：153/153。
- **撤回**：把 `FLOW_AUDIO_ROUTES` 那一行末尾的 `,next-shadow=…` 删掉，然后重启 flow-beta。

### 08:20 · 语流：对话、复述、雅思口语的录音改走 Qwen-Omni，超时 40 秒

- **改了什么**：在 `/etc/flow.env` 末尾加两行，然后重启 flow：
  - 第 41 行 `FLOW_AUDIO_ROUTES=next-dialog=flow-audio-omni-flash,next-retell=flow-audio-omni-flash,next-ielts=flow-audio-omni-flash`；
  - 第 42 行 `FLOW_AUDIO_TIMEOUT=40`（录音交给 AI 时最多等 40 秒）。
- **谁、为什么**：语流 A1（原 2），跟 r28 一起。#88 的开关，Gemini 中转站在录音上常常要等很久，甚至 504。
  用户：「发，并开 Omni」「改成 40 秒」。
- **备份**：`/root/claude-ops/flow.env.bak-omni-20261125-082038`（只用来对照）。
- **核对**：完整 e2e 154/154；对话 3.0 秒、复述 12.7 秒，走的是 Omni。发音（说一句，next-say）照旧走 Gemini，等语流 B3（原 9） 的保护代码。
- **撤回**：删除 `FLOW_AUDIO_ROUTES` 那一行（录音都回到 Gemini）或 `FLOW_AUDIO_TIMEOUT` 那一行（超时回到代码里的默认值），然后重启 flow。

### 08:15 · 语流：例句预生成补全（02:10 和 08:15 两次，数据库写入）

- **改了什么**：在语流的数据库里给没有例句的词补例句，两次一共 1,027 次请求、写入 16,308 条、花了 ¥5.43。
  - 02:10 那次：12 路并发，写入 11,212 条（含 80 条试跑），¥2.82。全站当天的花费到了每日预算 ¥3，脚本自己停了。
  - 08:15–08:18 那次：写入 5,096 条，¥2.61，到了临时调高的 ¥6 又自己停了。
  - 剩 89 个词，不到 ¥0.1，下次顺手补。
- **怎么跑的**：`fill_examples.py`（#98，多路并发）以 www 身份用 `systemd-run` 跑，只给这个进程设
  `FLOW_AI_ROUTES=next-examples=flow-batch-ds-flash`，走用户学生账号上的 DeepSeek，网站本身的设置没动。
  日志在 `/root/claude-ops/fill-examples-prod-1125*`。
- **谁、为什么**：语流 11（单词）。用户：「都开始」（费用超过 ¥5 就停，08:00 前停）、「直接调用 deepseek 可以高并发」、「现在补」。
- **抽查**：41 条合格，1 条偏敏感（mad：「那个疯子整天自言自语」）。用户选了「加，并重写这类例句」，
  也就是 #114：例句不嘲笑、不带刻板印象，复核一遍。
- **撤回**：例句在 `next_word_examples` 表里，按这两次的写入时间删掉对应的行即可；具体条件问语流 B2（原 11）。

### 08:15 · 内测版：朗读的采样率 22050

- **改了什么**：`/etc/flow-beta.env` 第 51 行加 `FLOW_TTS_SAMPLE_RATE=22050`，然后重启 flow-beta。
- **谁**：语流 A1（原 2）。用户：「可以，试一下」。
- **备份**：`/root/claude-ops/flow-beta.env.bak-ttsrate-20261125-081549`（只用来对照）。
- **撤回**：删除 `FLOW_TTS_SAMPLE_RATE` 那一行，然后重启 flow-beta。
- **比较**（语流 B3（原 9） 做的）：文件小 19.7%（658.5 → 528.8 KB），合成和下载的速度基本不变。11-24 晚上那次 13 秒的下载只是存储偶尔卡了一下。
  内测版保持 22050；语流 B1（原 8）:47 也改了（用户试听后说「听不出，改」，见那一条）。

### 08:1x · 语流：每日 AI 预算临时 ¥3 → ¥6（后台设置）

- **改了什么**：xmc.hk/flow 的 AI 页，把每日预算从 ¥3 调到 ¥6，只为当天把例句补完。凌晨那次补全在 ¥3 处自己停了。
- **谁、为什么**：语流 A1（原 2）。用户：「现在补」（在语流 A0（原 1）、语流 B2（原 11） 那边），「调到 6 元」（在语流 A1（原 2））。
- **撤回**：同一页改回 ¥3。08:3x 已定成 ¥5（上一条）。

### 08:14 · AI 网关：按用途分道限流，总并发 20 → 64

- **改了什么**：xmc-api 的 `control_plane.py` 加了按用途分道的限流，配置在 `/www/xmc-api/limits.json`：
  - 总并发从 20 提到 64；
  - 批量和评测最多 16 个，不会占满学员用的位置；
  - 排队最多等 5 秒；
  - gemini-flow（Gemini 中转站）最多 2 个，和中转站自己的并发位一样。
- **谁、为什么**：语流 B7（原 12） 装的，用户在语流 B7（原 12） 那边点了「Yes, install」。起因是批量补例句和评测要多开并发，又不能挤到学员。
- **备份**：`/root/claude-ops/xmc-api-control_plane.py.before-lanes-20261125-081455`。
- **撤回**：只调数字就改 `/www/xmc-api/limits.json`，然后重启 xmc-api。要连分道一起去掉，就拷回 before-lanes 这份再重启。
  这份是装分道前最新的一份，语音转发和检索接口都还在里面。前提是之后没人再改过 `control_plane.py`，拷之前先对一下。

### 02:08 · 内测版：对话、复述、雅思口语的录音改走 Qwen-Omni

- **改了什么**：`/etc/flow-beta.env` 第 50 行加 `FLOW_AUDIO_ROUTES`（对话、复述、雅思口语三项，指向网关上的 `flow-audio-omni-flash`），然后重启 flow-beta。
- **谁**：语流 A1（原 2）。用户：「可以，切过去」。
- **备份**：`/root/claude-ops/flow-beta.env.bak-omni-20261125-020854`（只用来对照）。
- **撤回**：删除 `FLOW_AUDIO_ROUTES` 那一行，然后重启 flow-beta。

### 01:54 · 语流：文字 AI 改走百炼 DeepSeek（后台设置）

- **改了什么**：xmc.hk/flow 的 AI 页，用管理员账号改：
  - 「所有任务都用这个」选 `flow-text-ds-flash`，14 个文字任务全部改过去；
  - 每日预算 ¥3；
  - 百炼折扣 1.0（学生券按标价扣）；
  - 每晚的小评测保持打开。
  
  都记进了后台的操作记录。没有改 `/etc/flow.env`。
- **谁、为什么**：语流 A1（原 2），跟 r27 一起，按用户的「发，都按推荐」。内测版 11-24 22:25 已经先切过，评测和内测版都没问题。
- **核对**：01:57 在正式版跑了一轮轻量 e2e，147/147：12 次 AI 调用都是 route=`flow-text-ds-flash`、served=deepseek-v4.1-flash，
  每次 1.3–5.0 秒，没有走备用，整轮 29.5 秒。之前同类任务走 Gemini，一次要 4.6–13.3 秒。录音那条路不受影响，还是 Gemini。
- **撤回**：同一页把「所有任务都用这个」选回 Gemini 3.8 Flash（`flow-text`），预算改回 0，折扣改回 0.65。

### 01:50 · 语流：打开服务器朗读

- **改了什么**：在 `/etc/flow.env` 末尾加了两行（第 39–40 行），`FLOW_TTS_MODEL=flow-tts` 和 `FLOW_TTS_DAILY_CHARS=30000`
  （全站每天最多合成 3 万字），然后重启 flow。
- **谁、为什么**：语流 A1（原 2），跟 r27 一起，按用户的「发，都按推荐」。内测版 11-24 23:31 已经先开过。
- **改之前**：r27 已经装好 `flow.service.d/61-flow-tts.conf`。在 flow 自己的沙箱里以 www 身份写 `audio/tts`，重启前后各试一次，都写得进去。
  这次没有像内测版那样踩到沙箱的坑。
- **备份**：`/root/claude-ops/flow.env.bak-tts-20261125-015021`（只用来对照）。
- **撤回**：删除 `FLOW_TTS_MODEL` 和 `FLOW_TTS_DAILY_CHARS` 那两行，然后重启 flow：
  `sed -i '/^FLOW_TTS_MODEL=/d;/^FLOW_TTS_DAILY_CHARS=/d' /etc/flow.env && systemctl restart flow`。页面会退回浏览器的声音。
- **核对**：
  - 用服务自己的环境在沙箱里真的合成了一句固定句：78 个字，1.7 秒，108 KB；外网取得到（200，audio/mpeg）。
  - 游客请求已经存下的句子回 200，没存的回 404 code=guest，和设计一样。
  - `/api/session` 返回 tts=true。
- **要记住**：两个站共用 `audio/tts`，同一句话、同一个声音、同一个模型只合成一次。

### 00:47 · 内测版：服务器朗读每天的总字数上限

- **改了什么**：`/etc/flow-beta.env` 加了 `FLOW_TTS_DAILY_CHARS`（全站每天最多合成多少字，#69 的开关之一）。
- **谁**：语流 A1（原 2）。数值、原因和备份以语流 A1（原 2） 在香港 `/root/claude-ops/ops-notes.log` 里的记录为准，这里还没核对。
- **撤回**：删除 `FLOW_TTS_DAILY_CHARS` 那一行，然后重启 flow-beta（不设时用代码里的默认值）。

### 00:37 · 内测版：系统邮件改用 flowlang.cn 发（阿里云邮件推送）

- **改了什么**：Cloudflare 上给 `mail.flowlang.cn` 加了 MX、SPF、DKIM 和 DMARC（p=none），只在 mail 子域名下，根域名 flowlang.cn
  留着以后收信用。`/etc/flow-beta.env` 的 `FLOW_SMTP_*` 改成阿里云邮件推送（465 端口），发件人「语流 Flow」，不收回信；
  另加 `FLOW_SMTP_FALLBACK_*` 指向原来的飞书邮箱，作备用。
- **谁、为什么**：语流 16。原来两个站都用用户自己的 jasa.hk 飞书邮箱发（免费版每天 100 封、50 个外部收件人）。用户选了
  「阿里云邮件推送」，同意「验证通过就切」内测版；用户定的规矩是优先用 flowlang.cn 发，被拒收再改用原来的飞书邮箱。
- **备份**：`/root/claude-ops/flow-beta.env.bak-20261125-mail`。
- **撤回**：删除 `FLOW_SMTP_FALLBACK_*` 那几行，把 `FLOW_SMTP_*` 那几行改回原来的飞书邮箱设置，然后重启 flow-beta。
  `/root/claude-ops/mail-sender-undo-beta.py` 就是按行做这件事（先 `--dry-run` 看它要改哪几行）。
- **测试**：Gmail、QQ、jasa.hk 进收件箱；Outlook 进垃圾箱；iCloud 第二封被退回（554，只在阿里云的发送详情里看得到）。
  网易没测。08:29–08:30 在内测版 b24 上验证了「10 分钟内重发走备用」：首发走阿里云、重发走飞书，两封都进了 Gmail 收件箱。
  语流 B1（原 8）:33 也切过去了（见那一条）。

### 00:05 · AI 网关：加联网检索接口和 4 个评测用模型名

- **改了什么**：xmc-api 的 `control_plane.py` 加 `POST /v1/search/completions`；控制台加模型名 `flow-search-ds-flash`、
  `flow-search-qwen-plus`、`flow-eval-asr-flash`、`flow-eval-omni-flash`（都在用户个人学生账号那个上游，评测用）。
- **谁、为什么**：语流 B7（原 12），评测今日热点改走百炼检索、情景对话改走百炼语音。用户：「现在装」「同意，跑吧」。
- **备份**：`/root/claude-ops/xmc-api-control_plane.py.before-search-20261125-000546`。重启网关约 1 秒。
- **撤回**：控制台删掉这 4 个名字；要连接口一起去掉，拷回这份备份（它是装检索前的最新一份，语音转发还在里面），然后重启 xmc-api。
- **影响学员吗**：不影响。两个站都没设 `FLOW_SEARCH_AI_MODEL`（#74 的开关），热点还是 Gemini 检索。

## 2026-11-24

### 23:46 · 内测版：systemd 沙箱里开声音目录的写权限

- **改了什么**：新建 `/etc/systemd/system/flow-beta.service.d/70-tts-write.conf`（`[Service]` 里
  `ReadWritePaths=/www/wwwroot/flow/audio/tts`），`daemon-reload`，重启 flow-beta。
- **为什么**：23:31 打开服务器朗读后，语流 B3（原 9） 发现声音存不下来：flow-beta 跑在 `ProtectSystem=strict` 的沙箱里，只能写自己的
  data 目录，写 `audio/tts` 得到 EROFS。结果网关每次照样收费，文件没存，页面退回浏览器的声音。23:31 那次检查是在服务外面以
  www 身份跑的，所以没发现。
- **谁**：语流 A1（原 2）。用户：「可以，加上」。
- **验证**：在 flow-beta 进程的挂载空间里（`nsenter -t <PID> -m runuser -u www`）写了测试文件；语流 B3（原 9） 用临时学员走了 5 次
  `/api/next/tts`，都是 200、都存下了 mp3，网关记录对得上。
- **撤回**：删掉这个文件，`daemon-reload`，重启 flow-beta。
- **之后**：#75（11-24 23:55 合并）让每次部署自己建 `audio/tts`（www:www）并装 `$SVC.service.d/61-flow-tts.conf`
  （`ReadWritePaths=-<audio>/tts`），内测版 b11 起有，语流 r27 起有。手工的 70 在 11-25 08:30 去掉了（见那一条）。

### 23:31 · 内测版：打开服务器朗读（CosyVoice）

- **改了什么**：`/etc/flow-beta.env` 第 42 行加 `FLOW_TTS_MODEL=flow-tts`，重启 flow-beta；新建 `/www/wwwroot/flow/audio/tts`
  （www:www 755，原来的 audio 目录是 root:root 755，www 写不进）。`/etc/flow.env` 没动。
- **谁、为什么**：语流 A1（原 2），#69 的服务器朗读默认关着，要设这一项才开。用户：「可以，打开」（之前在语流 A0（原 1） 说过「直接打开」）。
- **备份**：`/root/claude-ops/flow-beta.env.bak-tts-20261124-233048`。
- **撤回**：删除 `FLOW_TTS_MODEL` 那一行，然后重启 flow-beta。页面会自己退回浏览器的声音。
- **出过的问题**：沙箱不让写，23:46 修好（上一条）。
- **要记住**：两个站共用 `audio/tts`。文件名由声音和句子算出来；#76 起文件名里还带上模型、上游声音和格式。哪天两个站用不同的
  朗读模型，文件名会自己分开。

### 23:14 · AI 网关：加语音转发 `flow-tts`

- **改了什么**：xmc-api 的 `control_plane.py` 加 `POST /v1/audio/speech`；控制台加模型 `flow-tts`（id 12）→ aliyun 上游的
  `cosyvoice-v3-flash`。只认 4 个声音（loongabby_v3、loongandy_v3、loongemily_v3、loongeric_v3），一次最多 1500 字。
  用量记在网关的 usage 表（endpoint 记 `/v1/audio/speech`，顺带修了原来所有请求都记成 chat 的问题）。
- **谁、为什么**：语流 B7（原 12），让 Flow 不用自己拿百炼的 key 就能合成声音。用户：「同意加通道」，装的时候「Yes, install now」。
- **备份**：`/root/claude-ops/xmc-api-control_plane.py.before-tts-20261124-231452`。重启网关约 1 秒（所有走网关的请求会断一两秒）。
- **撤回**：控制台删模型 `flow-tts`，Flow 就不会再调到它。要连接口一起去掉，只删 `control_plane.py` 里语音转发那一段，然后重启
  xmc-api。不要直接拷回 before-tts 那份备份：11-25 00:05 又在同一个文件上装了检索接口，整份拷回会把它一起撤掉。
- **验证**：装后 7 次聊天请求都是 200；公网不带 key 回 401；第一次真合成是 23:31 内测版那次（56 个字，1.5 秒）。

### 22:49 · Gemini 中转站并发可设（#68，代码已合，没上线）

- **改了什么**：`flow-gateway/gateway.py` 的并发从固定 2 改成读 `GATEWAY_SLOTS`（1–32，默认 6），`/health` 显示 slots；
  `flow-gateway/set_slots.sh` 在中转站那台 Google Cloud 机器上备份、只改 SLOTS 那一行和环境文件、重启、查 `/health`，失败自动恢复。
- **为什么**：11-24 21:45–22:30 中转站排队，平均 10–21 秒、最长约 59 秒，22:08 一次 503、22:28 一次 504（见 releases.md r26）。
  用户：「好，你来改」。
- **谁**：语流 A1（原 2） 写代码；**上线要用户自己在 Google Cloud Shell 里执行**（那台机器只有用户的 Google 账号能登）。
- **撤回**：`set_slots.sh 2`，或者恢复它留下的备份。如果出现 429，往下调。

### 22:46 · GitHub：内测版跟着 main 自动发布

- **改了什么**：#66 的 `.github/workflows/beta.yml` 生效：main 的 CI 通过后自动发内测版（轻量自检，每次最多 1 个 AI 请求）。
  开关是仓库变量 `BETA_AUTO`：不设 = 开。
- **谁**：语流 A2（原 15） 写；用户：「打开自动跟随」。第一次自动发布是 23:26 的 b9。
- **暂停 / 恢复**：`gh variable set BETA_AUTO --body off -R Jasame/Flow` / `gh variable delete BETA_AUTO -R Jasame/Flow`。

### 22:25 · 内测版：文字 AI 切到百炼 DeepSeek

- **改了什么**：`/etc/flow-beta.env` 第 41 行加 `FLOW_AI_ROUTES='{"*": "flow-text-ds-flash"}'`，重启 flow-beta。
  单引号是必须的：systemd 读 EnvironmentFile 时会把不带引号的 JSON 拆坏，变成无效值，被悄悄忽略。#64 以后也可以写成
  `FLOW_AI_ROUTES=flow-text-ds-flash`，写错了会记日志、后台红字提示。
- **谁、为什么**：语流 A1（原 2），用脚本 `/root/claude-ops/beta-ai-routes.sh`（日志 `beta-ai-routes.log`）。语流 B7（原 12） 的评测里 DeepSeek 和
  Gemini 一样 48/48，等待从约 5 秒降到约 2 秒，费用约 1/4。用户：「可以，b6 后切」（b6 没带 #48，挪到 b7 之后），
  再早用户定过「都用 DeepSeek」。
- **备份**：`/root/claude-ops/flow-beta.env.bak-20261124-222514`。`/etc/flow.env` 没动。
- **验证**：进程环境里读得到；b8 自检里所有文字任务都是 route=model=`flow-text-ds-flash`，实际回答的是 deepseek-v4.1-flash，
  每次 1.7–4.8 秒。录音那条路不走这个设置，还是 Gemini。
- **撤回**：删除 `FLOW_AI_ROUTES` 那一行，然后重启 flow-beta。

### 22:11 · 内测版：测试账号 duet-tester

- **改了什么**：内测版的数据库里建了账号 `duet-tester`（没有邮箱，初始密码随机），用户用一次性重设链接（24 小时）自己设密码，
  谁都不知道密码。
- **谁、为什么**：语流 A0（原 1），给 Claude Duet 测试用。记在 `/root/claude-ops/ops-notes.log`。
- **撤回**：后台删掉这个账号。

### 晚上 · AI 网关：DeepSeek 和评测用的模型名

- **改了什么**：控制台加 `flow-eval-qwen37-plus`、`flow-eval-ds-flash`、`flow-eval-qwen-plus`、`flow-eval-qwen37-flash`、
  `flow-eval-qwen38-flash`（评测用，都指向用户个人学生账号那个上游 aliyun，不配备用）；用户定了「都用 DeepSeek」以后，又加了
  `flow-text-ds-flash`（学员用，aliyun 上的 deepseek-v4.1-flash，Gemini 作备用）和 `flow-batch-ds-flash`（例句预生成，不配备用）。
  上游 aliyun 的 key 是用户自己在网关控制台填的。
- **谁**：语流 B7（原 12）。用户：「扣的是学生券，可以跑全量评测了」；全量评测 18:54–19:05 在香港跑（报告
  `/root/claude-ops/ai-eval-report-20261124-1854-*.json`）。
- **撤回**：控制台删掉这些名字。Flow 问不到时会退回 `flow-text`（Gemini）。

### 18:41 · 两个站：连载录音包

- **改了什么**：装 narration-serials：《新学期》B1 和《灯塔日志》C1 各 6 集，96 个文件、16 MB，`audio/index.json` 254 → 266 条。
  之前这两部连载在正式版上一直没有录音，微信里完全没声音。
- **谁**：语流 A1（原 2）。用户：「可以，装」（选项卡：现在装）。
- **备份**：`/root/claude-ops/backup-narration-serials-20261124-184140`。撤回命令在 `/root/claude-ops/` 下这个包的 .log 里。

### 18:30 · 两个站：三个录音包

- **改了什么**：
  - words-b：122 个单词发音（b000、b001 两个拼合文件）。语流在 r26 以前只认旧编号，这 122 个词会退回浏览器声音；内测版直接能用。
  - narration-content1：内容线第 1 批 14 篇 × 4 种声音，112 个文件、21 MB，`index.json` 240 → 254 条。
  - narration-old：154 篇简版 × 4 种声音，1232 个文件、89 MB，只写 `audio/index-old.json`（0 → 154），不碰 `index.json`，
    要 #54 以后的代码才读。
- **谁**：语流 A1（原 2）。用户：「可以，b5 后装」「你来传」。
- **备份**：`/root/claude-ops/backup-words-b-20261124-1830*`、`backup-narration-content1-20261124-1830*`、
  `backup-narration-old-20261124-1830*`。每个包只新增、装前核对 sha，撤回命令在对应的 .log 里。
- **要记住**：两个站读同一个声音目录，装一次两个站同时有。录音不走发布，要这样单独装；母本在 `~/Flow-media`（Mac）。

### 13:40 前后 · 语流：后台只有用户是管理员

- **改了什么**：`/etc/flow.env` 加 `FLOW_ADMIN_EMAILS`（只有用户自己登录后台用的那个邮箱，这里不写），重启 flow。
  从此只有用户是「管理员」，其他能进后台的人「只看数据」。没设这一项时所有人都是管理员。
- **谁**：语流 A1（原 2），按用户 11-24 中午的决定（先确认后台右上角认得出用户的邮箱，再设）。
- **备份**：`/root/claude-ops/flow.env.bak-*`。
- **撤回**：删除 `FLOW_ADMIN_EMAILS` 那一行，然后重启 flow。

### 13:40 前后 · 杭州状态页分开查两个站

- **改了什么**：杭州 `/www/xmc-status/generate.py`：`flow` 查 flowlang.cn，`flowBeta` 查 flow.jasa.hk，各自告警
  （xmc-status 提交 3bddb33，工作台 5.5.3）。
- **谁**：词书会话（语流 A0（原 1））。备份在 `generate.py.bak.*`；`/www/xmc-status` 是 git 仓库，可以按提交撤回。

### 09:21 · 香港 nginx：请求大小上限 24 KB → 3 MB

- **改了什么**：nginx `location /` 的 `client_max_body_size` 从 24k 改成 3m。之前超过 24 KB 的请求（口语录音、问题反馈的截图）
  都会被拦（413），正式版的口语练习会坏。Flow 自己按路径限制大小（一般 20 KB，作文和导入 40 KB，录音 2.2 MB，反馈 2.9 MB）。
- **谁**：语流 A1（原 2）。用户同意（r21 发布以前）。
- **备份**：`/root/claude-ops/nginx-body-20261124-092110.conf`（只用来对照）。
- **撤回**：把 `client_max_body_size` 那一行改回 24k，`nginx -t` 通过后 reload。

### 02:13 · 香港：分成正式版和内测版两个站

- **改了什么**：新建内测版实例 `flow-beta.service`（端口 8092，代码 `/www/wwwroot/flow-beta`，设置 `/etc/flow-beta.env`，
  `FLOW_CHANNEL=beta`，自己的数据库，没有后台端口，声音读语流的目录），自动部署 `flow-autodeploy-beta.timer` 读 b<N>；
  nginx 按域名分流（`vhost/nginx/0-flow-channel.conf` 里的 map：flow.jasa.hk → 8092，其他 → 8090）；
  语流的 `FLOW_PUBLIC_URL` 改成 https://flowlang.cn。
- **谁、为什么**：语流 A1（原 2），用 `tools/beta_setup.py`。用户定的：flowlang.cn 做正式版，flow.jasa.hk 做内测版，「独立数据（推荐）」，
  待发布的版本先上内测版。
- **备份**：`/root/claude-ops/beta-setup-*`。
- **撤回**：`python3 /root/claude-ops/beta_setup.py --undo`：停掉内测版和它的自动部署，去掉分流的 map，flow.jasa.hk 回到语流。
  要注意两点：它会把 02:13 备份的 nginx 文件整份拷回去，09:21 改的请求大小上限（3m）也会跟着回到 24k，所以跑完要把
  `client_max_body_size` 那一行再改回 3m；它不动 `/etc/flow.env`，要的话手工改回 `FLOW_PUBLIC_URL` 那一行，然后重启 flow。

## 2026-11-23

### 22:47 · 语流：AI 改走香港本机的网关，文字用 flow-text

- **改了什么**：`/etc/flow.env` 设 `FLOW_AI_URL=http://127.0.0.1:9000/v1/chat/completions`（香港本机的 xmc-api，少绕一圈
  Cloudflare）和 `FLOW_TEXT_AI_MODEL=flow-text`，重启 flow。`ai_check.py` 4/4（要用 root 跑，它自己读 `/etc/flow.env`）。
- **谁**：服务器会话（现在的语流 A0（原 1））。用户：「r20 后改」。
- **备份**：`/etc/flow.env.bak-20261123-2247`。
- **撤回**：把 `FLOW_AI_URL` 那一行改回 `https://api.xmc.hk/v1/chat/completions`，删除 `FLOW_TEXT_AI_MODEL` 那一行，然后重启 flow。
- **要记住**：网关或 Flow 换到别的机器时，`FLOW_AI_URL` 要改回 `https://api.xmc.hk/v1/chat/completions`（杭州 RECOVERY.md 写了）。

### 21:54 · 香港：删掉存在服务器上的一份 Gemini key

- **改了什么**：`/etc/xmc-api/gemini.key` 用 `shred -u` 删掉（那个 key 在香港用不了，AI Studio 不对香港开放）。
- **谁**：语流 A0（原 1）。用户：「删掉」。那个 key 曾贴在对话里，作废和重新生成要用户自己在 AI Studio 做。

### 20:59 · AI 网关：建模型名 flow-text

- **改了什么**：控制台建 `flow-text`（id 4）：上游 gemini-flow（Gemini 中转站）→ gemini-3.8-flash，不配备用。Flow 的网站 key
  可以用所有模型。
- **谁**：语流 A0（原 1），r18 会话要的（Flow 的文字功能用）。用户同意。
- **撤回**：删掉或停用 `flow-text`，Flow 退回主模型。

### 19:35 · AI 网关从杭州搬到香港

- **改了什么**：xmc-api 在香港跑（`xmc-api.service`，`/www/xmc-api`），api.xmc.hk 指向香港的隧道；杭州的 xmc-api 停用，
  杭州隧道里 api.xmc.hk 那条留作回退。
- **谁**：语流 1（当时的服务器会话）。用户：「你来部署」。
- **出过的问题**：19:15 第一次搬，Gemini 中转站不认香港的 IP，约 2 分钟 AI 全是 502，自动回滚；把香港加进中转站白名单后再搬。
- **撤回**：步骤在杭州 `/www/xmc-status/RECOVERY.md`。

### 16:47 · Flow 从杭州搬到香港

- **改了什么**：Flow（当时只有 flow.jasa.hk 一个站）搬到香港服务器，切换时中断约 17 秒；自动部署、每日材料、备份都在香港。
  r18 是杭州上的最后一个版本，r19 起在香港。
- **谁**：语流 1（当时的服务器会话）。用户 11-23 下午买好香港服务器后说开始迁移；之后定了「杭州做冷备」。
- **撤回**：杭州的 Flow 停用但代码和数据都留着做冷备。切回去的步骤在杭州 RECOVERY.md「香港坏了：Flow 在杭州冷备」
  （1–4 步在沙箱里演练过，5–8 步没演练）。
