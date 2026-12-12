# Tools: deploy and test

## Front-end source (`flow/public/src/next/`)

`next.js` and `next.css` are built: edit the parts in `flow/public/src/next/`, then run
`python3 tools/build_front.py` to see the change locally. **Commit only the parts**: git ignores the two built files
(since 2026-11-24), and a release builds them from the commit (`tools/build_release.py`, below). The parts are joined
in name order, byte for byte (no transform), so the browser still loads one script and one stylesheet.
`build_front.py --check` fails when a built file is out of date with its parts; the tests and every release build run it.
See `flow/public/src/next/README.md` for which part holds what.

**Files a release builds** (`tools/build_release.py`): `next.js`, `next.css`, the guide's `flow-guide.pdf` and its
`manifest.json`. They are listed in `release-files.txt` like every installed file, but never committed, so pull
requests can no longer conflict over them. `python3 tools/build_release.py --here` builds all four in a checkout (the
PDF only when `guide.md` or a screenshot changed; it needs Playwright, which drives the installed Chrome);
`tools/run_tests.py` and `tools/ui_server.py` build the front end themselves.

`flow/corpus_data/dictionary-flow.json` is built too: after changing `yl-reference.json`, `ecdict-flow.json`,
`meaning-fixes.json` or `irregular-flow.json`, run `python3 tools/build_dictionary.py` (tests and `deploy.sh` check it).
The app loads this compact file instead of parsing ~38 MB of source JSON, which kept the server process ~100 MB larger.
`flow/corpus_data/wordbooks-open.json` (中考, 高考, NAWL, BSL word books) is built by `tools/build_open_wordbooks.py`
from downloaded ECDICT and NGSL Project files; `flow/WORDBOOKS-OPEN.md` has the sources, licences and commands.

`flow/corpus_data/wordbooks.json` (the 专四 / 专八 word books) is built by `python3 tools/build_wordbooks.py` from the
frequency list, the ECDICT subset and the dictionary's word list; `--check` fails when it is out of date (the tests run it).
The selection rule, its sources and sizes are in `flow/WORDBOOKS.md`.

## Deploy (push-to-deploy)

```bash
tools/deploy.sh              # deploy HEAD, then the end-to-end test on the server (real AI, ~20 calls)
tools/deploy.sh --no-e2e     # deploy only
tools/deploy.sh <commit>     # deploy a commit that is already on GitHub
tools/deploy.sh --beta <commit>   # the same for the 内测版 (flow.jasa.hk); see 发布顺序 below
tools/deploy.sh --skip-beta <commit>  # 语流 without the 内测版 first: only when the owner says so
```

`deploy.sh` pushes, then gets the commit's **release build**: `deploy.sh --beta` runs `build_release.py <commit>`, which
builds the files a release builds in a temporary worktree of that commit, checks them the way the tests did while they
were committed (`build_front.py --check`, `test_guide.py` on the PDF and its manifest, `node --check`), commits them on
top of the commit and pushes that as tag `build-<sha12>`. `deploy.sh <commit>` for 语流 reuses that same build commit
(`--reuse`) and refuses one that was never requested on the 内测版, so both sites install the same bytes. A commit from
before 2026-11-24 still has those files in git and is released as it is. Then `deploy.sh` computes the build commit's
manifest hash from git (`release_manifest.py`), writes `<build commit> <manifest> [e2e]` to `REQUEST` on the `release`
branch and tags it `r<N>`. The server needs nothing new: it deploys the build commit like any commit. The release
machine needs Python 3.11 with Playwright for the PDF (`FLOW_PLAYWRIGHT_PYTHON` names one); the 内测版 release
takes about a minute longer for it. On the server,
`flow-autodeploy.timer` runs `flow-autodeploy.py` every minute: it asks jsDelivr for the next tag only
(through jsDelivr: a new tag is never cached, branch heads are; GitHub itself only lists a commit's files when
jsDelivr cannot), takes `flow-pull.sh` and the
test from that commit (sha256-checked), deploys (per-file sha256, manifest, backup, health checks, automatic
rollback), runs `qa_e2e.py` when asked, and writes the outcome to `data/deploy-status.json`, served at
`/api/deploy-status`. `deploy.sh` waits for it and exits non-zero if the deploy or the test failed.
Each tag is handled once; to retry, run `deploy.sh` again (new tag).

**发版请求签名校验.** Next to `REQUEST` (whose first line also says `tag=<tag> tools=<sha256 of TOOLS>`), `deploy.sh`
puts `TOOLS` (the tools the server runs from the release, one `<base64 sha256>  <path>` line each) and `REQUEST.sig`
(`ssh-keygen -Y sign`, namespace `flow-release` for 语流, `flow-beta-release` for the 内测版). A site checks them once its
key has a line in `/etc/flow-release/allowed_signers` (`flow-release namespaces="flow-release" ssh-ed25519 …`, and the
same with `flow-beta-release`); the two sites share the file, and each is switched on by its own line. A missing or bad
signature, a request for another tag, a number not above the last release installed there (`installed` in its
autodeploy folder; the same number again is `NOTHING_TO_DO`), or a TOOLS other than the one signed ends the release as
`BAD_SIGNATURE` before anything is fetched from the commit; a tool that does not match its line in TOOLS ends it as
`ABORT_FETCH` before it runs or replaces the server's copy. Without the site's line it installs as before (the journal
says 本站没开签名校验), so deleting the line, or the file, switches the check off again. When signing is broken and a
release cannot wait, root writes a Unix time at most 24 hours ahead into `/etc/flow-release/unsigned-until`: until then a
missing or bad signature goes through (`signature: UNSIGNED_ALLOWED` in deploy-status, and a mail to `FLOW_ADMIN_EMAILS`),
the rest is still checked. Delete the file afterwards; an expired one, or one more than a day ahead, counts as none.

One-time server setup: `flow-autodeploy.py` in `/root/claude-ops`, the `.service` and `.timer` in
`/etc/systemd/system`, `systemctl enable --now flow-autodeploy.timer`, and the next tag number in
`/root/claude-ops/autodeploy/next`.

## 发布顺序: 内测版 first, then 语流

There are two sites on the Hong Kong server: **语流** (flowlang.cn, the public site; tags `r<N>` on `release`) and
the **内测版** (flow.jasa.hk, its own data, open to anyone with the link; `tools/deploy.sh --beta`, tags `b<N>` on
`release-beta`). The rule is that 语流 only ever gets a commit that ran on the 内测版 first, **the same sha**.
The owner agreed this order on 2026-11-24.

1. **One branch and one PR per change, targeting main.** Don't stack PRs. If one has to sit on another, retarget it
   to main as soon as the one below merges. CI (backend, frontend, ui) must be green.
2. **Merge into main.** No approval needed. main is "waiting for release". Merging changes no site. Green PRs can be
   merged one after another without merging main into each again (the protection rule doesn't require it): the built
   files no longer conflict, and the release lists are sorted, one name per line. A PR that GitHub says conflicts
   merges main, runs `python3 tools/settle_merge.py`, and resolves by hand only what that leaves.
3. **内测版, by itself:** when main's own CI run passes (about 6 minutes after a merge; it tests the PRs together),
   `.github/workflows/beta.yml` runs `tools/deploy.sh --beta <that commit>` on a GitHub runner: it builds next.js,
   next.css and the guide PDF (Noto Sans CJK on the runner), requests `b<N>`, and waits for the 内测版's autodeploy to
   install it and run the **light** `qa_e2e.py` (no recordings sent to the AI, see below). Merges in a row release only
   the newest commit; a failed release or test fails
   the run (Actions → Beta release; GitHub emails it). The 内测版 shows what it runs at https://flow.jasa.hk/api/deploy-status (`tag`, `commit`: the build commit, whose
   parent is the main commit; `result`; `e2e`). Nobody releases the 内测版 by hand any more, unless it is paused (below).
   After each release the run appends it to `LOG.md` on `release-beta` (`tools/changelog.py record`: the commit, the PRs
   merged since the last one and the areas they touch, the e2e result while deploy-status still shows it). A 内测版
   released by hand is logged with `python3 tools/changelog.py record b<N> --push`.
4. **The owner tries flow.jasa.hk.** Pause first, so the version being tried stays there while other PRs merge:
   `gh variable set BETA_AUTO --body off -R Jasame/Flow`; afterwards `gh variable delete BETA_AUTO -R Jasame/Flow`
   (the next green main goes out). A problem goes back through 1–3.
5. **语流, only after the owner says so (「发正式版」; since 2026-11-25 once a night at 21:00, see the working agreement, 6.):** `tools/deploy.sh <the main sha on the 内测版>`, with the
   end-to-end test. It installs the build the 内测版 got, byte for byte, and refuses a commit that never went to the
   内测版. Check the 内测版's run first (Actions → Beta release, or `e2e` in its deploy-status): a failure there is
   either the AI's (rerun it) or a reason not to release. A failed deploy or test on 语流 rolls back by itself.
   Since 2026-12-01 main is not frozen for this: 语流 gets a build the 内测版 has run, plus its update log, with
   `tools/deploy.sh --notes=b<K> <update log commit>` (working agreement, 6.). Every 语流 release, this kind or not,
   refuses a build whose update log lost an entry of the build last requested for 语流 (`build_release.py --log-check`).
   That includes an urgent `--skip-beta` fix: while the update log commit N of the last 更新记录发布 is not merged into
   main yet, a fix cut from main is refused. Merge N first, or cut the fix from N (a hotfix, as in 6. below).
6. **Afterwards:** the ledger, the public changelog, the version in the guide header, the ops log. The ledger is
   [`docs/releases.md`](../docs/releases.md) (every release, both sites; server and settings changes in
   [`docs/server-changes.md`](../docs/server-changes.md)). Right after `deploy.sh`:
   `python3 tools/changelog.py record r<N> --push` (keeps the e2e result in `LOG.md` on `release`), then
   `python3 tools/changelog.py entry r<N>` prints the entry: put it at the top of 正式版, write what learners see in one
   or two plain sentences and the owner's words that let it go out, add the 内测版 rows (`changelog.py rows b<from> b<to>`),
   and merge that as a docs-only PR. A server or settings change gets its own entry in `docs/server-changes.md`.

Conventions:

- **Who merges:** the author of the PR, once CI is green and it merges cleanly (see the working agreement below).
  Before #60 (generated files built at release time, sharded CI) one session merged in order, because the generated
  files made PRs collide.
- **Trying a PR before it merges:** pause the automatic release (`BETA_AUTO` off), merge main into that PR's branch and
  beta-deploy the result by hand (`tools/deploy.sh --beta <branch sha>`). Don't build one-off combination branches.
  语流 still only gets commits from main.
- **Which end-to-end test runs where.** The light one (no recordings to the AI) on every automatic 内测版 release; the
  full one on every 语流 release (`deploy.sh` refuses `--light` there), in the daily run, and on the 内测版 when someone
  asks for it (Run workflow with e2e = full, or `tools/deploy.sh --beta <sha>` without `--light`). Recordings go
  through the Gemini relay, whose two places 语流's learners share: on 2026-11-24 three release tests in half an hour
  made 语流 slow.
- **Hotfixes take the same path.** The beta's e2e run takes a few minutes. Skip the beta only when the owner says so
  (`tools/deploy.sh --skip-beta <sha>`).
- **The pause `BETA_AUTO`** (a repository variable): `off` while the owner is trying a version or a PR branch is on
  the 内测版 for a trial; merges then wait on main. Unset (or anything else), main goes to the 内测版 by itself. A release by
  hand still works either way: `tools/deploy.sh --beta <sha>` on the Mac (it prints the PDF with PingFang there), or
  Actions → Beta release → Run workflow. An e2e failure that is the AI's, not the app's (it happens), is retried with
  Run workflow for the same commit: same build, new `b<N>`.
- **Database schema changes** run against the 内测版's data before they reach 语流's.
- **A commit from before the two-site split** has a `tools/flow-pull.sh` without `F=${FLOW_DIR:-`. That script
  would install into 语流. `deploy.sh --beta` and the beta's autodeploy (status `ABORT_OLD_TOOLS`) both refuse it,
  so merge main into such a branch before beta-deploying it.

### Working agreement (from 2026-11-24)

The owner approved these on 2026-11-24 (「按你的建议改，b6 发完就写进去」). They apply from #60 (in main since 2026-11-24).

1. **Authors merge their own PRs.** When CI is green and the PR merges cleanly into main, the session that wrote it
   turns on auto-merge. The release session (语流 A1（原 2）) handles releases and the servers. 语流 still gets a release only
   when the owner says 「发正式版」. **GitHub as a whole** (the order PRs land in, conflicts, branch cleanup) belongs to the
   ledger session (语流 A3·版本总账（原 18）; the owner's choice, 2026-11-25). When a PR is stuck on a conflict or a flaky check, that
   session merges main into its branch and pushes (never with force), then tells the author to pull. It also deletes
   remote branches that are already in main, after noting each name and sha in the shared note `ledger.md`.
   - The session may turn auto-merge on itself with `gh pr merge <number> --repo Jasame/Flow --auto --merge` (the owner
     allowed it on 2026-11-25, 「允许」, knowing that the app's button asks the owner first and the command does not).
     Only its own PRs; never a draft or a PR marked 「先别合」; and it leaves a one-line note on the PR that it turned
     auto-merge on. It does not ask another session to do it for it.
   - **Sensitive PRs ask first** (the owner, 2026-11-25 11:15: 「全绿自动合，敏感的问我」). Everything else goes on
     auto-merge once its tests are green. A PR that changes CI or the GitHub workflows (`.github/`), a deploy script
     (`tools/deploy.sh`, `flow-pull.sh`, `flow-autodeploy.py`, `build_release.py`), server configuration, or keys and
     signing waits until the owner has said yes in the author's session.
2. **The 内测版 follows main.** Every merge to main that passes CI goes to the beta by itself
   (`.github/workflows/beta.yml`, GitHub Actions, the owner's choice; #66), with the light end-to-end test, so the beta
   always shows main and nobody releases it by hand. To keep a version there while the owner tries it, pause with
   `gh variable set BETA_AUTO --body off -R Jasame/Flow` (`gh variable delete BETA_AUTO -R Jasame/Flow` resumes).
3. **Small steps.** A change goes to 语流 with the next nightly release (6. below), once it has been on the beta. Never "wait until all of version X is done". Unfinished work merges behind a switch that is off on 语流.
4. **One owner per area.** One long-lived session owns each area. Sessions are named by group letter and number since
   2026-11-25 (the owner's choice; the old number in brackets):
   - A, coordination and infrastructure: 语流 A0 总控（原 1）, A1 发版和服务器（原 2）, A2 CI 和构建（原 15）, A3 版本总账（原 18）,
     A4 MSI 测试机（原 24）;
   - B, the website: B1 今日和计划（原 8）, B2 单词（原 11）, B3 听和说（原 9）, B4 内容（原 14）, B5 开局、考试和 App 外壳（原 7）,
     B6 后台、班级、隐私和邮件（原 3）, B7 AI 模型与费用（原 12）;
   - C, the apps: C1 iOS（原 20）, C2 Android（原 21）, C3 桌面版（原 22）;
   - D, projects and compliance: D1 春萌项目（原 10）, D2 知识产权和运营主体（原 23）, D3 宣传和下载页（原 17）.
   
   总控 coordinates. Only the area's owner changes it at a time. A one-off session is archived once its PR is in main.
5. **Habits.**
   - Before pushing, run only `bash tools/msi-run.sh` (the owner, 2026-11-25: 「按推荐改」, after 96 test runs in a day,
     most of them the UI and the whole suite run once before pushing and again in CI). It runs on the MSI, so the Mac
     stays free: the test files for what the branch changed, and CI's checks that need no browser (about 15 s:
     `tools/release-files.txt`, the CI setup, the front end, the guide's test). See 推之前跑哪些测试 below.
     - The UI and the whole suite are CI's: it runs them on every pull request and is the one gate before a merge.
       `--ui <group>` and `--all` are for re-running what failed in CI, nothing else (msi-run says so when used).
     - Exit status 3 means the MSI could not be reached. Then run the same on the Mac:
       `python3 tools/run_tests.py --changed --checks`.
     - At most two `msi-run`s at once, four while CI is light on the MSI; the next waits its turn (first come, first served).
     - A docs-only PR needs nothing before pushing; CI skips the UI shares for it anyway.
   - Tests compute counts from the data. Never hard-code how many questions, columns or items there are.
   - A change to an API response shape updates `tools/qa_e2e.py` in the same PR (b5's e2e broke on exactly this).
   - Progress goes into the area's shared note, so other sessions read it instead of waiting for relayed messages.
6. **语流 when it fits, from a build the 内测版 ran** (the owner, 2026-12-01: 内测版 first, 正式版「合适的时候」, main not
   frozen; before that, 2026-11-25 11:15: 「每天固定一次，一次点头」, once a night at 21:00). The steps below still hold;
   how the 更新记录 gets into a build that was cut before it was written: 更新记录发布, below.
   Earlier rule, kept for its steps: 语流 is released once a day at 21:00,
   and not at all when nothing new is on the beta. At 20:00 the release session (语流 A1（原 2）) gives the owner the list of
   what goes out, the known problems, the full text of the jasa.hk changelog and the sentences learners will read in
   the site's 更新记录. One 「发」 from the owner releases 语流 and publishes the changelog together; the 更新记录
   goes with the release, because it is part of that build. Afterwards the ledger entry, as in 发布顺序 step 6.
   - **更新记录** (the owner: 「然后我们需要完善一下给用户看的版本更新」, 2026-11-25): `flow/corpus_data/updates.json`, read by
     我的 → 帮助 → 更新记录 (#/updates) and by 今日's 「语流更新了」 card (at the very top, where a 公告 would be; a 公告
     goes first; once per release). Each nightly release gets a new entry on top: an internal id (the coming tag, never
     shown), the date and a label such as 「11 月 26 日晚上」, and every change a learner can notice, one sentence each
     saying where and what changed, under `changed` (用法变了: a button moved, a consent to give; shown first and marked),
     `new`, `better`, `fixed`, with a `link` to the page where there is one (「去看看」); an optional `note`, and 2–3 short
     `highlights` for the card (the owner: 「能够让用户看到底有哪些变化，这是比较要紧的事」). Only what really is live; no tags, PR numbers or model names (`tests/test_updates.py`
     checks). The ledger session drafts it from the ledger and merges it into main before the 20:00 list, so the beta
     build shown at 20:00 is the one 语流 installs at 21:00. `beta` lists what is on the 内测版 and not on 语流 yet
     (only the 内测版 shows it); it is emptied into the new entry at each release.
   - **更新记录发布 (no freeze, 2026-12-01).** The owner picks a build the 内测版 has run, `b<K>` (main commit M). The
     ledger session (语流 A3) writes the entry as **one commit N on a branch from M** that changes only
     `flow/corpus_data/updates.json` (the new entry, numbered as the coming tag, and `beta` emptied of what it moves in).
     Its PR carries the `allow-undo` label (#499, #500: on main it looks as if it took back what merged after M), has
     **no auto-merge** and is merged, with a merge commit, only after 语流 runs it. The release session then:
     1. early, so the build (`build-<N12>`: N plus b<K>'s generated files, copied as they are) is made and pushed
        before the 「发」: `T=$(python3 tools/build_release.py --beta-build b<K>) && python3 tools/build_release.py --notes "$T" N`;
     2. shows the owner b<K>, the full entry and the jasa.hk changelog, and asks for 「发」;
     3. `tools/deploy.sh --notes=b<K> N`. It refuses when b<K> was not requested on the 内测版, when N's parent is not
        M or N changes anything besides the update log, and when the update log lost an entry of the build last requested
        for 语流 or brings no newer one (numbered after the last, at most this tag; trying again after a failed request,
        with the same build or a reworded N on the same M, needs none);
     4. merges N's PR (merge commit), then the ledger as usual (`changelog.py entry r<N>` names M, N and the b<K>).
     A fix needed before N reaches main is a hotfix from N (not from main), released the usual way. Until N is merged,
     a release cut from main is refused by the same update log check, so merge N first.
7. **App test builds** (the owner: 「自动打包，发给同学前问我」). iOS, Android and desktop builds are made automatically
   once their change is in main. Sending one to trial students, to TestFlight external testing or to an app store
   needs the owner's yes first.
8. **Reports.** 总控 (语流 A0（原 1）) gives the owner a summary about every two hours.
9. **Automation stays silent** (the owner, 2026-11-25: 「后台运行的应用不要播放系统声音」). Sessions work on the owner's
   Mac, so nothing they run in the background may make a sound:
   - browser automation is muted: every tool that starts a browser calls `silent(pw)` from `tools/quiet.py` right
     after `with sync_playwright()` (`tests/test_ci.py` checks). Chrome starts with `--mute-audio`, and every page gets
     a script first: media at volume 0 once it plays, Web Audio through a gain of 0, the browser voice at volume 0 (on a
     Mac that voice is the system's speech, which `--mute-audio` does not reach). `.muted` is left to the app. Playback
     still runs (play, currentTime, ended, the voice's events), so tests of sound keep checking it, unheard;
   - simulator automation mutes on the web side the same way (`tools/ios_sim_check.py`);
   - no `say`, `afplay` or `osascript` beep;
   - no Escape key press when there is nothing to cancel (macOS beeps);
   - a test that has to be heard is asked for first.
10. **A fork's pull request that touches `.github/` is never approved to run.** GitHub asks the owner to approve
    workflows for outside contributors' pull requests; one that changes anything under `.github/` (workflows,
    actions, settings files) is declined, whatever it says it does: its own workflow would run with what it wrote in
    it. Ask for the change without `.github/`, and a session here makes that part.
11. **A squash never takes back someone else's work** (2026-11-26: #456 was squashed with `git reset --soft
    origin/main` after another session's fetch had moved origin/main, and took #450 and its test out of main).
    - Squash onto the base you worked from, worked out once: `base=$(git merge-base HEAD origin/main)`, then
      `git reset --soft "$base"`. Never onto `origin/main` itself: any session's `git fetch` can move it under you.
      To catch up with main, merge it in (`git merge origin/main`) instead of squashing onto it.
    - Before pushing, read what the PR will change: `git diff --stat origin/main...HEAD`, then the lines it removes.
      A removed line you did not write means stop and look.
    - `tools/msi-run.sh` runs `tools/check_undo.py` first and sends nothing when the branch removes most of what a pull
      request merged in the last 48 hours added and puts back what that one had replaced. Set `FLOW_ALLOW_UNDO=1`
      only when taking it back is the point (and say so in the PR).
12. **When main is red, the line stops** (2026-11-26: #528 and #531 each passed alone and turned main red together;
    every pull request merged in the next 50 minutes landed on a red main). `tools/main_guard.py`:
    - while main's latest finished Tests run failed, a pull request's run fails in its first job (`changes`, step
      "main is green") and auto-merge waits. Its shares never start, so it takes no MSI runner (only the ~1-minute
      frontend job still runs on GitHub's machines). When main is green again, `main-guard.yml` re-runs
      those stopped runs by itself; nobody has to push again;
    - when main turns red, `main-guard.yml` comments on every pull request merged since the last green commit: the
      failing tests (FAIL/ERROR lines of the failed jobs), the last green commit, and the other suspects;
    - **what to do when main is red:** the session that owns a named pull request looks first and either fixes it or
      reverts the pull request at fault. If main is still red 30 minutes after the comment, A2 (CI) takes over and
      decides: a flake (re-run main's failed jobs), a fix, or a revert. That pull request gets the label **`fix-main`**: its run is not stopped
      (add the label, then re-run or push). Only the fix gets the label, nothing else;
    - a flake (the same test passes on a re-run): open main's red run and **Re-run failed jobs**; when it turns green
      the stopped pull requests restart;
    - try it without turning main red: `GITHUB_REPOSITORY=Jasame/Flow GITHUB_TOKEN=$(gh auth token) python3
      tools/main_guard.py after-main --run-id 45874382676 --dry-run` prints the comment it would have left on #531;
    - to turn it off: delete `.github/workflows/main-guard.yml` and the "main is green" step in `tests.yml`.

## 推之前跑哪些测试 (what to run before pushing)

CI runs everything on every pull request, split into shares that run at the same time (`tools/run_tests.py`: 2
website shares and 6 UI shares, about 6 minutes in all, where one job each took 25). So before pushing, run only what
the change touches; don't run the whole suite locally as well. Two rules keep main moving when many PRs are open
(2026-11-25): a run on main is never cancelled by the next merge (only a PR's older run is): the run in progress
finishes, and of the merges waiting behind it the newest runs next, so main's newest commit always reaches the 内测版; and a PR that touches nothing the UI tests depend on (`UI_INPUTS` in `run_tests.py`:
not `flow/`, not the UI tools) skips the 6 UI shares, taking 3 of the account's 20 runners instead of 9.

**Before pushing: `bash tools/msi-run.sh`, nothing else** (on the Mac when the MSI is away:
`python3 tools/run_tests.py --changed --checks`). That is the test files for what the branch changed (the ones that
import a changed module of `flow/`, the changed tests themselves, the ones that read next.js for a front-end part)
and the checks (`--checks`, about 15 s): the repository's own tests (`tests/`: every shipped file listed in
`tools/release-files.txt`, the CI setup, the ledger), the front end built from its parts, the dictionary matching its
sources, the served scripts parsing, the served scripts and stylesheets still running in Safari 15.0 (`tools/check_compat.py`: iOS 15
and up must work, 2026-11-25; a lookbehind in a regular expression had made next.js unreadable before iOS 16.4, and
color-mix() backgrounds were lost before iOS 16.2: a newer CSS value needs a plain one for the same property before it,
a newer selector or container query a `/* compat-ok: <why> */` or an `@supports not (…)` fallback, and a property
Safari reads only with `-webkit-` (user-select, backdrop-filter before 18, appearance and mask before 15.4) the
`-webkit-` one in the same rule), and
`test_guide`. The UI groups and the whole suite are not run before pushing:
CI runs them on every pull request, the one gate before a merge. Running them here as well ran every test twice
(2026-11-25: 96 runs in a day, PRs waiting 26 minutes for the MSI).

| the change touches | before pushing |
| --- | --- |
| anything | `bash tools/msi-run.sh` |
| a few test files you want by name | `bash tools/msi-run.sh test_vocab test_next` (the checks come along) |
| `tools/deploy.sh`, `flow-pull.sh`, `flow-autodeploy.py` | the default, and a full 内测版 release before the PR counts as done |
| a UI group failed in CI | that group only, to look into it: `bash tools/msi-run.sh --ui backlog` |

**How msi-run works:** `bash tools/msi-run.sh` takes `run_tests.py`'s arguments (none = `--changed --checks`;
`--all` = every website test; `--ui <groups>`; `--no-checks` leaves the checks out), sends the branch as it is now (uncommitted changes and new files included, nothing
.gitignore excludes) over `ssh msi-flow`, runs `run_tests.py` there and streams the output back; a UI run's report and
screenshots come back to `msi-out/`. Its exit status is the tests', so `bash tools/msi-run.sh && git push` works. It
shares the MSI with CI: it runs in user.slice, whose CPU weight is 20 against the runners' 100 (CI gets about 83 % of the
CPU when both want it), at most `MSI_RUN_JOBS` (4) processes, two runs at once, four while CI is light, first come first served (see the script's header).

`--list` prints what would run without running it. A UI group is one switch of `ui_test.py`; `run_tests.py --ui` with
no group runs all five CI shares at once on the laptop (about 6 minutes).

## MSI 测试机 (the owner's PC as a test machine)

The owner's MSI (i7-12700, WSL2 Ubuntu 24.04 with 16 processors) runs Tests' heavy jobs — the 2 website shares and
the 6 UI shares — as self-hosted runners `msi-1` … `msi-6`, all labelled `msi`, so they are off GitHub's 20-job limit.
Everything else (`changes`, the gates `backend` / `ui`, `frontend`, the watch, every release and the monitor) stays on
GitHub's machines.

- **Set up** (in WSL, once; safe to run again): `git clone https://github.com/Jasame/Flow.git ~/Flow && cd ~/Flow &&
  bash tools/msi-setup.sh`. It installs Python 3.11, Google Chrome, the Chinese fonts and Playwright, unpacks 6
  sha256-checked runner folders with a clean-up hook, runs a self-check (front end, guide PDF, two test files, one UI
  share), then prints the commands that register the runners: the owner types the token from the GitHub page there;
  the script never sees it. `msi-setup-check.yml` runs the whole script on a GitHub machine whenever it changes.
- **Proxy** (the MSI is in mainland China): the proxy client on Windows (FlClash, with v2rayN as the spare) listens on
  this machine, and a small relay on Windows (`flow-wsl-forward`, an xray started at login) gives WSL one address for
  it, `http://winhost:10818`, using whichever of the two answers; a WSL shell gets it as `https_proxy`. With it,
  `msi-setup.sh` first checks it can reach github.com (if not: 「先开 Windows 上的代理客户端（FlClash，v2rayN 备用）」), then gives it to what does not read the shell's: apt (`/etc/apt/apt.conf.d/95flow-proxy`), the
  commands it runs with sudo, and every runner's `.env` (`https_proxy`, `http_proxy`, `no_proxy=localhost,127.0.0.1,
  ::1,100.64.0.0/10`; a runner is a systemd service), restarting a runner whose `.env` changed. Without a proxy none of
  this is written. A new port: run the script again in a shell that has it. Only a local address is ever written; the
  node links stay in the proxy client. `msi-setup-check.yml` runs the script through a local squid too.
- **How a run picks** (`tools/ci_runner.py pick`, in `changes`): the MSI only if the repository variable `MSI_RUNNER`
  is `on`, the run is main's or a pull request from this repository (never a fork's), fewer than 6 MSI jobs are queued
  or running, and a probe (`msi-probe.yml`) starts on it within 45 s. Otherwise GitHub's machines, exactly as before.
  GitHub never moves a queued job, hence the probe; if the MSI goes away right after answering, `msi-watch` cancels the
  run after 10 minutes without a machine (for main it also starts a new run, which then uses GitHub's machines).
- **Why 6 runners:** a website share keeps 4 processors busy, a UI share about 2; a run's 7 shares then start 6 at once
  (2×4 + 4×2 = 16) and the 7th when a website share ends. More would squeeze the UI tests' timing.
- **Turn it on** (after the runners show Idle under Settings → Actions → Runners): `gh variable set MSI_RUNNER --body on
  -R Jasame/Flow`. **Pause** (every run from the next one on uses GitHub's machines): `gh variable set MSI_RUNNER
  --body off -R Jasame/Flow`. A switched-off or sleeping PC needs nothing: the probe gets no answer and runs go to
  GitHub's machines by themselves.
- **Stop the runners** (in WSL): `for i in $(seq 1 6); do (cd ~/actions-runner/msi-$i && sudo ./svc.sh stop); done`, or
  `wsl --shutdown` in Windows. **Remove them**: `sudo ./svc.sh uninstall` in each folder, then delete them under
  Settings → Actions → Runners (or `./config.sh remove --token <the page's removal token>`).
- **Safety:** no workflow passes a secret to the MSI; its jobs get the run's read-only token (`contents: read`). The
  runners run as the owner's Linux user (no sudo without a password). Each job keeps its temporary files in its
  runner's `_temp` (`TMPDIR`), which the runner clears, and a hook (`ACTIONS_RUNNER_HOOK_JOB_COMPLETED`) empties the
  workspace after every job. A fork's pull request is never sent there by the pick, and because a fork could edit the
  workflow itself, Settings → Actions → General keeps "Require approval for all outside collaborators": never approve a
  fork's run that changes `.github/workflows/` without reading it.
- **Local code mirror** (2026-11-26, to spend less of the proxy): `~/ci-cache/flow.git` holds main (objects are only
  added, `gc.auto=0`), refreshed every 10 minutes by cron (`~/ci-cache/update.sh`: first from msi-run's repository the
  Macs push to over the LAN, then main's new commits from GitHub). Every runner's `.env` has
  `GIT_ALTERNATE_OBJECT_DIRECTORIES` pointing at its objects, so a checkout downloads only what the mirror lacks
  (12 MB → 0 for main), and `PIP_INDEX_URL` at mirrors.aliyun.com (direct, in `NO_PROXY`). Undo: the runners'
  `.env.bak-20261126-mirror`, `crontab -r`. Reloading a runner's `.env` without sudo: kill its idle `Runner.Listener`
  (never one with a `Runner.Worker` child); `RunnerService.js` starts it again within 5 s.
- **Nightly whole-site check** (`tools/nightly_check.py`, run by `tools/nightly-msi.sh` from cron at 01:00 on main as it
  is that night): every UI group, each page in Chinese and English on a phone and a desktop (screenshots, script
  errors, Chinese left in the English pages, time to draw), each material's 读 and 听 pages, and `check_compat.py`
  (static only: no old Safari on Linux). Local server and demo learners only; four cores at the lowest priority, waiting
  while a CI job runs, stopping at 06:30. The report goes to `~/nightly/publish/<date>/`; read it from the Mac with
  `ssh msi-flow cat ~/nightly/publish/$(date +%F)/report.md` (the shots it names are next to it).

## End-to-end test on the server (`qa_e2e.py`)

Four internal test learners (ids from 990001, sessions written straight into the database, no password, no
email so no mail can go out) use the live app at the same time with the real AI and synthesized speech
(`qa-audio/`, made by `qa_clips.py`). It checks API behaviour, limits, isolation between learners and
database invariants, then deletes every row the test accounts created and verifies none is left.

**Light run** (`QA_LIGHT=1`, REQUEST `e2e light`, `deploy.sh --beta --light`): skips the checks that send a recording
to the AI (pronunciation and the sound card, shadowing, a dialogue turn by voice, which becomes a typed one, and a
spoken retell) and notes each skip. **At most `QA_AI_SLOTS` (default 1) AI requests** of a run are in flight at once,
so a test never takes all of a model's places from learners. `report.json` and `/api/deploy-status` record both
(`e2e.light`, `e2e_light`). Each failed check comes with a reason in `e2e.failed_details`: only the error text the app
answered with (and an AI job's kind), an HTTP status or an exception's type, never what anyone wrote; so a release's
Actions log says why without a look at the server. A light run checks 143 things, a full one 150 (against the local UI server, 2026-11-24).

## Multi-device UI test (`ui_test.py`)

```bash
pip install playwright        # uses the installed Google Chrome; no browser download
python3 tools/ui_test.py [out dir] [phone|phone-land|tablet|desktop …]
```

Starts its own local server (`ui_server.py`: throwaway database, simulated AI, a signed-in learner per device)
and checks every page on a phone, a phone held sideways, a tablet and a desktop: no sideways scrolling,
nothing hidden under the bottom tabs, touch targets of at least 32 px, and the input paths — keyboard
shortcuts, Enter in answer boxes, swipes in review, closing sheets by key or by dragging, the playback stop
control, step switching and list filters. Screenshots of every page go to the out dir.

## The iPhone checklist in the iOS Simulator (`ios_sim_check.py`)

```bash
python3 tools/ios_sim_check.py <out dir> [--only shell,keyboard,audio,mic,update] [--udid UDID] [--safari]
python3 tools/ios_sim_check.py <out dir> --host localhost:PORT --ui-server <ui_server state dir>[:learner]
```

Runs the home-screen-app part of the iPhone checklist on the simulator's real WebKit (Mac with Xcode): back
buttons, logo and tabs clear of the Dynamic Island and the home bar, the status-bar strip in light and dark,
landscape, the real on-screen keyboard (judged from the screenshot: iOS 26+ moves the web view without telling the
page), word sound in 连续 and 标准 with the time from tap to sound, the lock-screen title, the microphone sheet and
the microphone let go after recording, and the new-version line. It talks to the simulator's Web Inspector socket,
so it reaches the home-screen app, which safaridriver cannot. Adding the site to the home screen, turning the device
and the system's microphone 「允许」 are taps (steps at the top of the file). On the beta it stays a guest; pages that
need an account run against `ui_server.py` with `--ui-server`. Results and screenshots: `<out dir>/<device>-report.md`.

## Monitoring

- **Server errors**: anything that reaches a learner as 「服务暂时异常」 is written to the journal (`journalctl -u flow`)
  with its stack trace and kept in `server_errors` (last 500, path only, no query or request body). The admin page
  has an 「错误」 tab that groups them by where in the code they happened (`flow/ops_errors.py`).
- **Live status**: `/api/deploy-status` carries `live` (memory, uptime, threads, server errors in 24 h) next to the
  last release and `daily` (the daily end-to-end test).
- **Daily end-to-end test**: `flow-autodeploy.py` runs `qa_e2e.py` once a day between 04:00 and 05:00 server time
  against what is deployed (~17 AI calls).
- **External check**: `.github/workflows/monitor.yml` checks the site every 15 minutes (pages and APIs answer, fewer
  than 10 errors a day, memory under 350 MB, last release fine, daily test recent and passing). GitHub emails a
  failed run to whoever last changed that schedule. It runs from `main`.

## 操作指南 (user guide)

The guide has one source, `flow/public/guide/guide.md`. The site shows it at `#/guide` and offers it as a PDF.
`flow/tests/test_guide.py` fails when the guide falls behind: a page or a 练习 tile that the guide never links, a
missing or unused screenshot, a PDF older than the text (where a PDF was built), or a guide file missing from `release-files.txt`.

When a change adds, renames or removes a page, button or flow:

1. Edit `flow/public/guide/guide.md`. Every page needs a `[去看看](#/page)` line in the chapter that explains it.
2. If what a page looks like changed, run `python3 tools/guide_shots.py [name …]` (local UI server, simulated AI).
3. Add any new screenshot to `tools/release-files.txt` and commit the guide in the same change.
4. Don't commit a PDF: `flow-guide.pdf` and `manifest.json` are printed from the commit when it is released
   (`tools/build_release.py`, which runs `build_guide.py` and then `test_guide.py` on the result). To look at the PDF
   before that, `python3 tools/build_release.py --here`. The e2e test checks on each site that the PDF downloads.

## Text model vendors (xmc-api, api.xmc.hk)

Flow's text calls can use a cheaper model than the main one. With `FLOW_TEXT_AI_MODEL=flow-text` in
`/etc/flow.env`, they go to the same gateway and key as the main model (api.xmc.hk, the xmc-api gateway) under the
model name `flow-text`. The gateway's console (xmc.hk/api-admin/) decides which vendor answers it: DeepSeek, Qwen,
or Gemini. If `flow-text` fails or is switched off, the main model answers. `tools/ai-gateway/README.md` is the
step-by-step checklist (in Chinese), and `flow/ai_check.py` checks the text model on its own.

## Audio: this server first, Cloudflare R2 as the second line and the master copy

`tools/push_media.py` uploads the audio that `tools/gen_audio.py` and `tools/gen_word_audio.py` write to the R2 bucket
(only new or changed files) and writes `flow/corpus_data/media-manifest.json`. After a release with that manifest, the
server fetches a listed file from R2 the first time someone asks for it (`flow/media.py`, with `FLOW_MEDIA_BASE` set),
so audio is never copied onto the server by hand; the page plays from R2 by itself when this server cannot answer.
`tools/media/README.md` is the set-up checklist (in Chinese): bucket, domain, CORS, the upload token, and switching it on.
