# Flow front end, by feature

`tools/build_front.py` joins these in name order into `../../next.js` and `../../next.css` (byte for byte).
Commit only these parts: git ignores `next.js` and `next.css`, and a release builds them from the commit
(`tools/build_release.py`), so two pull requests that change different parts never conflict.
The script is one closure: `00-head.js` opens it and `99-boot.js` closes it, so every part can use every
other part's names. `20`–`24` are consecutive slices of `study()` (the four learning steps), not standalone files.

| part | what it holds |
| --- | --- |
| `00-head.js` | page elements, state, utilities, input helpers (touch, typing, scrolling), icons |
| `00-i18n.js` | 全英文界面 (docs/english-ui.md): `uiLang()` read once before the first page, `zhEn(zh, en)`, the English tables (`enTable()`) and the page put into English as it is drawn (`data-zh` stays Chinese), `qty()` `numText()` `dayMonth()` `weekday()` `listJoin()` |
| `01-en-*.js` | the English tables, one per area: `enTable({ '中文': 'English' })`, numbers `{n}`, other parts `{x}` |
| `00-icons.js` | 语流's own icons: one line set for every page, `fi('name')` and `fiTile('name')` (`99-icons.css`); a new icon goes here, not into a page's file |
| `01-audio-offline.js` | browser voice, Kokoro narration, word and sentence clips, mini player, offline review queue |
| `02-shell.js` | sheets (focus, swipe), keyboard shortcuts, session and sign-in, router |
| `07-accent.js` | 主题色 (我的 → 外观): 松绿 (default) or 靛蓝 on `<html data-accent>`; kept with the account (`/api/next/accent`, `profile.accent`), before signing in on the device; `99-accent.css` changes only the `--green*` / `--fill` accent, while `--ok*` (right answers, rises, ✓) and `--brand` (the logo) stay green |
| `07-lang.js` | 界面语言 中文 \| English: `langSwitchHTML()` / `langSwitchWire(root)` for 我的 → 使用习惯, kept with the account (`/api/next/lang`, `profile.lang`), before signing in on the device; switching reloads the page once, with 10 s to undo |
| `08-drafts.js` | drafts: a writing box with `data-draft="<key>"` keeps its text on this device and gets it back when drawn again, with 「已恢复上次没写完的内容 · 清空」 under it (`08-drafts.css`); `draftDone(key)` after sending; only the account that wrote it gets it back, signing out clears all drafts (`snapClear`). Used by retell, translation, IELTS Part 2 typed, the radar's writing check, 我的文章, word-list import, feedback |
| `08-tour.js` | 新手引导 (指一指): the first time a new account opens 今日 (or 我的班级 for a 老师账号), its real buttons one after another; once per account (tour_service.py), 我的 → 帮助 plays it again |
| `09-start.js` | 启动动画 (the mark in next.html, timed against the first page drawn) and 选方向和目标: one page for a new learner (goal, exam and date, the level to reach), the same page edits it from 我的; the 今日 notice for a guessed level |
| `04-home-app.js` | 主屏 App (Safari 「添加到主屏幕」): `html.home-app`, the 返回 button in the top bar (`homeBack`, from `setNav`), the keyboard (visualViewport → `--kb`), and taking a new version after a long sleep (`/api/version`) |
| `10-welcome-today.js` | today's page; its plan in three groups (r28 按时间打包): 必做 within the day's minutes, 还有时间的话 folded, 本周任务; the line once the minutes are past |
| `11-progress.js` | 这周进步 (r27): a card that stands on its own (`weekCardSlot()` where a page wants it, `mountWeekCards(root)`; home data or its own request), its details, 每周进度邮件 in 我的, the mail's unsubscribe page |
| `12-daily-line.js` | 今日好句 (listen, shadow, save) and the 今日热点 card at the top of 今日 |
| `20-study.js` | `study()`: material header, step bar, step bookkeeping |
| `21-study-listen.js` | 听: whole-text playback, shadowing, dictation |
| `22-study-read.js` | 读: reader, read-along, new words, keyboard reading |
| `23-study-check.js` | 理解: comprehension questions, one a screen; after the answer the pick and the right option stay, the evidence and 下一题 under them; a result page that opens each question again (`97-check-one.css`) |
| `24-study-output.js` | 用出来: model sentence, retell, dialogue, translation, essay (closes `study()`); 仿写 in three blocks: the sentence and the task, the writing box, one full-width button (`97-out-model.css`) |
| `25-finish.js` | 这篇完成了 (r27): the finish card after any 用出来, with three lines on what the text gave (expressions, words, a grammar point) |
| `30-lookup.js` | word look-up, AI sentence explanation, saving cards |
| `31-ex-zh.js` | 看中文 under the AI's English explanations (English mode): one 「Show Chinese · 看中文」 after each `data-ex-block`, the block's `data-ex` lines to `/api/next/zh` and back in Chinese under each line; lines added later come in Chinese while it is on (`31-ex-zh.css`) |
| `40-graph.js` | knowledge graph: learning route and full map; grammar-point pages (Chinese-speaker trap, connected points, rounds of 4 from a bank of 10) |
| `41-placement.js` | 语法起点小测: 16 questions band by band, places the learner and lights the graph |
| `42-exam.js` | 考试练习: timed sets for 中考 … 专八 / IELTS, results and their trend |
| `42-sprint.js` | 考试冲刺 (r27): the exam hub (my exam and its date, the countdown word plan, the score trend), the line on 今日, 我的考试, the date on 背词计划, question-type practice (exam_sprint.py, exam_types.py) |
| `43-mix.js` | mixed grammar rounds: today's review, confusable pairs, a whole topic (interleaved) |
| `44-easy.js` | 轻松读: easy texts a level down, reading speed, words read |
| `45-confuse.js` | 词汇辨析: word groups Chinese speakers mix up, interleaved rounds |
| `46-speak.js` | 口语路线: twelve role-play scenes with the AI |
| `46-speak-tablet.js` | a scene on a tablet (`speakTablet`, called once by 46-speak.js): the whole screen, sideways a right column with the tasks, the hint and 用得上的说法, the record key large with the box behind 「打字」, space bar = record key |
| `47-growth.js` | 我的进步: the month in one sentence, seven figures a row each, the three nearest milestones (the rest folded), the way to 周报 (`97-growth.css`) |
| `48-radar.js` | 能力雷达: goals, the radar against them, the test hub and the reading/listening/speaking/writing checks; on a tablet three figures, the six skills a row each, since last time and the one button (`radarStats`, `radarSide`: drawn for every screen, shown by 99-zz-tablet-b5.css only) |
| `49-guide.js` | 操作指南: the in-site guide (table of contents, search, PDF link), rendered from `public/guide/guide.md` by `user_guide.py` |
| `49-practice.js` | 练习 tab: every kind of practice grouped by skill, with one suggestion from the radar on top |
| `50-words.js` | 单词 page, word cards, word-list import, plan, vocabulary test |
| `53-recite.js` | 背稿 (the 内测版 only, recite.py): the texts being learnt, the paste screen, one text (today's task and why, each paragraph's level, the outline), one paragraph at its level 1–5 (`97-recite.css`) |
| `60-review.js` | review session (keys, swipes, mistake cards) |
| `70-learner.js` | ability profile, daily plan, level suggestion, microphone; the record key (`recBtn`, `REC_MARK`: 语流's mark, its waves move while recording, `97-rec-key.css`) |
| `71-import.js` | 我的文章 |
| `72-sounds.js` | 发音入门 and its listening quiz |
| `73-report.js` | weekly report and share picture; the page in blocks: the week in one sentence with seven dots, a block a subject, rows to open, one full-width button (`97-report.css`) |
| `80-library.js` | 全部材料, serial stories and their episode list; the page: two ways out, serial stories as cards to swipe, 单篇 with its filters on one line and the level as a switch (`97-library.css`) |
| `81-me.js` | 我的, email binding; on a tablet the row tapped opens in the column on the right, not in a sheet (`PANE`, `paneHost` / `paneOpen` / `paneDone` used by `openSheet` and `closeSheet` in 02-shell.js), and a 键盘快捷键 row |
| `81-privacy.js` | 年龄段 and a guardian's agreement under 14: the sign-up chips, the one-time ask for older accounts, the prompt when AI needs the agreement |
| `82-class.js` | 班级试用: joining a class with an invite code and leaving it (我的 → 班级), the teacher's whole-class summary (#/class/<id>) |
| `86-history.js` | 练习记录: 之前练过 under a practice page (`historyFold`), every record (#/history), one record as it was (#/history/<id>), deleting one or all (`97-history.css`, `01-en-history.js`) |
| `83-updates.js` | 更新记录 (#/updates, 我的 → 帮助) and 今日's 「语流更新了」 card, first in the one notice slot (updates_service.py) |
| `99-boot.js` | start-up |
| `00-lang.css` | English mode (`html[lang=en]`): Latin fonts first, English for words in CSS `content:`, the language switch and its undo line |
| `05-start.css` | 启动动画 and 选方向和目标 |
| `08-tour.css` | 新手引导: the page dimmed around the button meant, the card beside it; 今日's notices wait that first day |
| `00-base.css` … `70-input-devices.css` | tokens and base; pages; motion and graph; words; listening; phone pass; learner pages; input methods and devices |
| `80-flat.css` | the flat look: surfaces instead of outlines, frosted bars, the home plan and its next-step button, review focus mode |
| `89-radar.css` | the radar chart and its rows |
| `90-practice.css` | the 练习 hub tiles and the in-site guide |
| `88-more.css` | easy reading, word confusables, speaking scenes, my progress |
| `87-route.css` | learning route, relation map, Chinese-speaker traps, mixed rounds, review passage |
| `86-loop.css` | starting check, re-check tags, exam practice, serial episode list |
| `86-sprint.css` | 考试冲刺: the line on 今日, the exam hub, the score trend, question-type practice |
| `85-phone.css` | phone layout from a 360 px audit (16px fields, card layouts, listen controls, one level of surface), the knowledge graph tiles and grammar-point pages |
| `99-simple.css` | 简洁化 (the user's pick, 2026-11-25) for 今日 and 单词, scoped with `#view:has(...)`: no shadows, outlines or lines between rows; kind labels (语流文章, 精选, 待学, 记得) as coloured text |
| `98-home-app.css` | 主屏 App: the top bar clear of the Dynamic Island and the sides (safe areas are `--sat/--sab/--sal/--sar`, 00-base.css), the back button, the sheet on the keyboard, the new-version line |
| `96-tidy.css` | phone tidy-up from a full-length audit: 存到手机 on the kicker line, 听's settings folded into one line, 读's tools in one row, the word-book picker folded, the 练习 list, 全部材料 filters |
| `97-progress.css` | 这周进步: the four-number card, its details sheet, the three lines after a text, the unsubscribe page |
| `97-time-box.css` | 今日's plan groups (r28): 还有时间的话, 本周任务, the line past the day's minutes |
| `98-daily-line.css` | 今日好句 and 今日热点 cards |
| `98-updates.css` | 更新记录 and 今日's 「语流更新了」 card (83-updates.js) |
| `99-zz-shell.css` | the shell (B8, 2026-12-09): a tablet sideways has a column of icons 88 wide on every page (查词 and 收起 at its foot, ⌘\ folds it); 600–959 wide and not wider than 7:4 (iPad upright, opened fold, narrow window) the tabs in a row in the top bar, what sat above the bottom tabs moved down there; phones and mouse computers from 960 untouched (02-shell.js TOP_TABS / RAIL) |
| `99-class.css` | 班级试用: what a teacher sees and not, the class found by its code, the teacher's summary page |
| `99-privacy.css` | 年龄段: the three chips and the guardian's box |
| `99-ai-mark.css` | the line under an AI score (`aiScoreNote`) and the heading rows the AI marks sat in; the marks themselves (`aiTag()`, `aiMark(note)`, `aiVoiceNote`, `aiPartner`, `aiBadge` in `00-head.js`) draw nothing in the test stage (2026-12-09) |
| `99-zz-tablet-b4.css` | 考试做题 (one question at a time, `examPaged` in 42-exam.js), 雅思写作 (the box beside the chart, the criteria and the marking) and 口语情景 on a tablet: the shell's two widths only, nothing for phones or a mouse (tests/test_tablet_pages_b4.py); sorted before the last part |
| `99-zz-tablet-b5.css` | 练习, 能力 and 我的 on a tablet (2026-12-09), inside the shell's two queries only (tests/test_tablet_b5.py): 练习 three tiles across and the groups in three columns sideways, two upright (`body.wide-practice`); 能力 the radar and three figures beside the six rows (`body.wide-radar`); 我的 the list on the left and the row tapped open on the right (`#mePane`). Outside the queries it only hides what is drawn for a tablet |
| `99-zz-tablet.css` | the review on a tablet (touch, ≥ 700 × 600, 2026-12-09): the whole width is the three parts, an edge strip on each side, the part tapped flashes; sideways (≥ 960) the back is two columns (`tabSplit` in 60-review.js); key hints once a key is pressed; after every other sheet on purpose |
| `99-tap.css` | last on purpose: `<select>` drawn by us, not the system (Safari ignored our height and colours), a 44×44 hit area for small buttons, chips, icon buttons, standalone links and fold titles (an invisible `::after`, the layout unchanged); no colours here, those are the palette's (UI audit, 2026-11-25) |

## Page names and words (one word, one meaning)

A page's `<h1>` is the name its entry uses (练习's tiles, 我的's rows, the 单词 tools): 知识图谱, 语法起点小测, 轻松读, 词汇辨析,
口语路线, 雅思口语, 考试练习, 能力雷达, 背词计划, 测词汇量, 周报 — not a slogan; a useful line goes under it, small. What a
first visit needs to read (how it works, how it is scored) folds into a `details.basis` 「怎么练」 under that line, so the
first thing to do stays on the first screen. Disclaimers (不是真题, AI 估计, 不是官方成绩…) and AI marks stay as they are.

- **本周** = Monday to Sunday, only for the weekly goal (每周目标, 今日's 「本周 3/4 天」).
- **周报** = the last 7 calendar days, today included (`skills_service.report`): its page says 「这 7 天」, never 这周.
- 背词计划 (not 词书计划 / 词书和每天新词), 测词汇量 (not 词汇量测试), 词汇辨析 (not 辨析).
