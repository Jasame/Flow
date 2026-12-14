# Flow · 语流

**Practise English with material you actually want to read.**

Flow is a self-hostable English learning app for Chinese-speaking learners. Start with a graded text or paste an article of your own. Listen sentence by sentence, look up words in context, check your understanding, then retell the idea or write a response.

[Try Flow](https://flowlang.cn/) · [Product tour](https://flowlang.cn/about) · [Learner guide](https://flowlang.cn/#/guide) · [中文](README.md)

## From reading to speaking

Preparing a talk? Import your draft, replay a difficult sentence, record yourself and compare the two versions. Save useful expressions with their original context. Come back to illustrated vocabulary cards and spaced reviews scheduled by [FSRS-6](flow/fsrs.py).

- Try listening, reading and comprehension as a guest. Sign in to import material and keep personal progress.
- Before going offline, check that the original, normal-speed audio and matching questions and answers are saved. Signed-in reviews and quiz attempts sync when connectivity permits.
- AI feedback requires a configured provider and a network connection. AI requests and speech synthesis have separate allowances. Browser or system voices may be available when the speech allowance runs out.
- The hosted site, beta channel and self-hosted installations can have different features and interface languages.

## Run locally

Use Python 3.11 or later. The site uses SQLite and can run without AI credentials. Build the browser assets before starting the server.

```bash
git clone https://github.com/Jasame/Flow.git
cd Flow
python3 tools/build_front.py
python3 flow/app.py
```

Open [localhost](http://127.0.0.1:8090). The default database is `flow/data/flow.sqlite3`. Set `FLOW_DATA_DIR` to keep development data separate. Review deployment scripts and paths before using them on your own server.

The web guide works with this setup. To also offer the PDF download, install Playwright and Chrome and run `python3 tools/build_release.py --here` at the repository root.

## Build and contribute

- [Web source map](flow/public/src/next/README.md) · [Build and test tools](tools/README.md) · [Release history](docs/releases.md)
- [Example configuration](flow/flow.env.example) · [Optional AI gateway](flow-gateway/README.md)
- [iOS](ios/README.md) · [Android](android/README.md) · [HarmonyOS](harmony/README.md) · [Desktop](desktop/README.md)
- [Contributing](CONTRIBUTING.md) · [Support](SUPPORT.md) · [Report a security issue privately](SECURITY.md)

Keep learner records, recordings, databases, backups and credentials out of commits and public issues. The [MIT license](LICENSE) covers original program code. Teaching materials, dictionaries and third-party content remain subject to their respective terms.
