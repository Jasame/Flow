# 语流 Flow

**把你想读的英语，变成你能用的表达。**

语流是一个可以自托管的英语学习应用。选一篇分级短文，或粘贴自己的英文材料，听原句、读懂意思、回答问题，再用自己的话说一遍或写下来。想留下的词和表达，可以带着原句一起复习。

[开始学习](https://flowlang.cn/) · [认识语流](https://flowlang.cn/about) · [操作指南](https://flowlang.cn/#/guide) · [本地运行](#本地运行) · [English](README.en.md)

<table>
  <tr>
    <td width="33%"><img src="flow/public/about/today.jpg" alt="今日学习计划与练习入口" width="100%"></td>
    <td width="33%"><img src="flow/public/about/listen.jpg" alt="精听时逐句播放文章" width="100%"></td>
    <td width="33%"><img src="flow/public/about/read.jpg" alt="在阅读原文时查词" width="100%"></td>
  </tr>
  <tr><th>今日计划</th><th>逐句精听</th><th>阅读与查词</th></tr>
</table>

## 用自己的材料练一次

比如，你下周要做一次英文分享。把演讲稿粘贴到[导入页](https://flowlang.cn/#/import)，就可以围绕同一篇稿子练习。

1. **听**　先听一遍，没听清的句子可以重播、变速、跟读或听写。
2. **读**　点词查看语境中的意思，把想用的表达和原句一起收下。需要时对照原文与适合自己水平的改写版。
3. **理解**　答题检查自己有没有抓住重点。登录后，在同一设备和浏览器用同一账号回来，只要题目没变、本机进度还在，就能接着答。
4. **用出来**　合上原稿，尝试复述或写出观点。开启 AI 后，可以看反馈，再试一次。

下一次打开，**今日**会列出计划和待复习内容。单词卡支持配图、发音、例句和释义，使用 [FSRS-6](flow/fsrs.py) 安排间隔复习。还可以在练习里选择语法、口语情景和考试专项，在能力页查看练习结果与薄弱点。

## 使用前了解

- **访客与账号**　可以先试读、试听和做理解题。保存个人进度、导入文章和管理单词需要登录。
- **离线学习**　提前保存材料，确认原文常速音频已存、题目和答案版本匹配，就能离线听读和答题。登录后离线完成的理解题与单词复习会在联网后尝试同步。AI 批改需要网络。
- **AI 与朗读**　功能取决于实例配置。AI 请求与 AI 朗读字符分开计量。朗读额度不足时，支持的设备可使用浏览器或系统声音。
- **不同平台**　网页支持手机、平板和桌面浏览器。客户端的构建方式见下表。内测、正式站和自托管实例的可用功能可能不同。

## 本地运行

在干净的开发目录中使用 Python 3.11 或更高版本。主站使用 SQLite，可先不配置模型。首次运行前需要生成前端脚本和样式。

```bash
git clone https://github.com/Jasame/Flow.git
cd Flow
python3 tools/build_front.py
python3 flow/app.py
```

打开 [http://127.0.0.1:8090](http://127.0.0.1:8090)。默认数据库位于 `flow/data/flow.sqlite3`，可通过 `FLOW_DATA_DIR` 指定独立的数据目录。请勿用生产数据库做本地试验。

上述步骤即可查看网页版指南。如需提供 PDF 下载，请先安装 Playwright 和 Chrome，再从仓库根目录运行 `python3 tools/build_release.py --here`。详见[构建说明](tools/README.md)。

## 开发与自托管

| 想做什么 | 从哪里开始 |
| --- | --- |
| 了解当前功能和代码布局 | [主站说明](flow/README.md) · [学习流程](flow/NEXT.md) · [前端模块](flow/public/src/next/README.md) |
| 修改页面 | 编辑 [前端源文件](flow/public/src/next/)，运行 `python3 tools/build_front.py`，不要提交生成的 `next.js` 和 `next.css` |
| 运行测试、构建发布文件 | [开发工具](tools/README.md) · [贡献指南](CONTRIBUTING.md) · [CI](https://github.com/Jasame/Flow/actions/workflows/tests.yml) |
| 配置可选 AI 服务 | [示例配置](flow/flow.env.example) · [Vertex AI](flow/VERTEX_SETUP.md) · [独立网关](flow-gateway/README.md) |
| 构建客户端 | [iOS](ios/README.md) · [Android](android/README.md) · [鸿蒙](harmony/README.md) · [桌面端](desktop/README.md) |
| 查询版本及发布差异 | [发布记录](docs/releases.md) · [学员更新](https://flowlang.cn/#/updates) |

部署及升级脚本面向特定服务器环境。自行部署前核对域名、目录、服务用户和备份策略。[3.4 升级说明](START-HERE.md)及[原交付验收](VALIDATION.md)保留用于历史查阅。当前版本请以所选提交和发布记录为准。

## 数据与隐私

真实数据库、账户资料、学习记录、录音、备份、环境配置、API 密钥和云凭据不纳入公开仓库。只保留示例配置。

教学语料与导入词典应与用户运行数据区分管理；第三方来源内容的许可不随程序源码许可证自动授予。维护者已确认随包词典数据为原创或已获得公开再分发授权，因此本仓库保留该词典。此确认不额外授予超出原有授权的使用权。

## 许可

原创程序源码采用 [MIT 许可证](LICENSE)。教学内容、导入词典及第三方材料不在该源码许可授权范围内；其使用和再分发须遵循各自授权。

## 参与与支持

[贡献指南](CONTRIBUTING.md) · [使用支持](SUPPORT.md) · [安全报告](SECURITY.md) · [报告问题](https://github.com/Jasame/Flow/issues/new/choose)

自动检查：[网站、网关及前端行为测试](https://github.com/Jasame/Flow/actions/workflows/tests.yml)。测试结果以对应提交的 Actions 记录为准。
