import SwiftUI

struct LookupCardView: View {
    let model: LookupModel
    let done: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    switch model.state {
                    case .loading: ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
                    case .nothing: Text("没有拿到要查的文字。先选中一个单词或短语，再点分享。")
                    case .failed(let why): Text(why)
                    case .answer(let a): answer(a)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(20)
            }
            .navigationTitle("查词")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("完成", action: done) } }
            .safeAreaInset(edge: .bottom) { if !model.query.isEmpty { footer } }
        }
    }

    @ViewBuilder private func answer(_ a: LookupAnswer) -> some View {
        if let e = a.entry {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(e.lemma).font(.title2.bold())
                if let p = e.phonetic, !p.isEmpty { Text(p).foregroundStyle(.secondary) }
                Spacer()
                if let clip = e.clipPath {
                    Button { Task { await model.play(clip) } } label: { Image(systemName: "speaker.wave.2.fill") }
                        .accessibilityLabel("听 \(e.lemma)（AI 朗读）")
                }
            }
            if e.clipPath != nil { Text("读音由 AI 合成").font(.caption).foregroundStyle(.secondary) }
            if let q = e.query, q.lowercased() != e.lemma {
                Text("「\(q)」是 \(e.lemma) 的变形。").font(.footnote).foregroundStyle(.secondary)
            }
            ForEach(e.senses, id: \.self) { Text($0) }
            ForEach(Array((a.examples ?? []).prefix(2).enumerated()), id: \.offset) { _, x in
                VStack(alignment: .leading, spacing: 2) {
                    Text(x.text).font(.callout)
                    if let zh = x.zh, !zh.isEmpty { Text(zh).font(.footnote).foregroundStyle(.secondary) }
                    if x.ai == true { Text("AI 生成").font(.caption).foregroundStyle(.secondary) }
                }
            }
        } else {
            switch a.mode {
            case "pick": choices("选一个词查：", a.words)
            case "zh": choices((a.words ?? []).isEmpty ? "词典里没找到这个意思。" : "这些词有这个意思：", a.words)
            case "bad": Text("只能查英文单词、短语或中文意思。")
            default:
                Text("词典里没有「\(a.q ?? model.query)」。")
                if !(a.near ?? []).isEmpty { choices("你是不是要查：", a.near) }
            }
        }
    }

    @ViewBuilder private func choices(_ title: String, _ words: [LookupAnswer.Choice]?) -> some View {
        Text(title).foregroundStyle(.secondary)
        ForEach(Array((words ?? []).enumerated()), id: \.offset) { _, w in
            Button { Task { await model.look(w.word) } } label: {
                HStack(alignment: .firstTextBaseline) {
                    Text(w.word)
                    if let b = w.brief { Text(b).font(.footnote).foregroundStyle(.secondary).lineLimit(1) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 6)
            }
        }
    }

    private var footer: some View {
        VStack(spacing: 6) {
            if let said = model.handedOver {
                Text(said).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            } else {
                Button { Task { await model.openInApp() } } label: {
                    Text("在语流里看完整释义").frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity)
        .background(.bar)
    }
}
