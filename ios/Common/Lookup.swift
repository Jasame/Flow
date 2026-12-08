import Foundation

/// 查词 from outside the app (内测版): the share sheet's 「用语流查词」 (FlowShare) and the Shortcuts action
/// (LookUpIntent). The text is cut to 200 characters and the page is the site's #/lookup/<text>. In the app and in the
/// extensions alike (Common/).
nonisolated enum Lookup {
    static let limit = 200

    /// what a selection often drags along at its ends: 「rainbow.」「“well-being”,」
    private static let edges = CharacterSet(charactersIn: " .,;:!?\"'()[]{}<>…—–“”«»。，；：！？、（）《》「」『』【】")

    /// What is looked up: spaces and line breaks as single spaces, a book's curly apostrophe as the dictionary's ('),
    /// punctuation off the ends, at most 200 characters (counted as the server counts them: Unicode scalars).
    /// nil: nothing to look up.
    static func clean(_ text: String) -> String? {
        let words = text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
            .replacingOccurrences(of: "’", with: "'").replacingOccurrences(of: "‘", with: "'")
            .trimmingCharacters(in: edges)
        let cut = String(String.UnicodeScalarView(words.unicodeScalars.prefix(limit)))
            .trimmingCharacters(in: .whitespaces)
        return cut.isEmpty ? nil : cut
    }

    /// #/lookup/<text>, the text as the page's encodeURIComponent writes it.
    static func path(for text: String) -> String? {
        let allowed = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()")
        guard let q = clean(text), let enc = q.addingPercentEncoding(withAllowedCharacters: allowed) else { return nil }
        return "#/lookup/" + enc
    }

    // ---- the share card's 「在语流里看完整释义」: an extension cannot open the app, so the word waits in the App Group
    static let pendingKey = "lookup-pending"
    static let pendingLife: TimeInterval = 600
    static let notificationID = "lookup"
    /// said across processes (Darwin) when a word is left: an app already on the screen opens it at once
    static var signal: String { (SharedStore.group ?? "cn.flowlang.app") + ".lookup" }

    static func keep(_ text: String, in d: UserDefaults?, now: Date = Date()) {
        guard let q = clean(text) else { return }
        d?.set(["q": q, "at": now.timeIntervalSince1970] as [String: Any], forKey: pendingKey)
    }

    /// The word waiting, once: read and removed; nil when there is none or it is older than ten minutes.
    static func take(from d: UserDefaults?, now: Date = Date()) -> String? {
        guard let kept = d?.dictionary(forKey: pendingKey) else { return nil }
        d?.removeObject(forKey: pendingKey)
        guard let q = kept["q"] as? String, let at = kept["at"] as? TimeInterval,
              now.timeIntervalSince1970 - at < pendingLife, now.timeIntervalSince1970 - at > -60 else { return nil }
        return q
    }
}

/// What POST /api/next/lookup/find {q} answers (word_lookup.find): the dictionary, no sign-in, no AI call.
nonisolated struct LookupAnswer: Decodable, Sendable {
    struct Entry: Decodable, Sendable {
        var lemma: String
        var query: String?
        var phonetic: String?
        var meaning: String?
        var audio: [String: Clip]?

        var senses: [String] {
            (meaning ?? "").split(whereSeparator: { $0 == "；" || $0 == ";" })
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        }

        /// The word's recording as the page asks for it on an iPhone: its own clip cut out of the sprite (American
        /// when there is one, 0.2 s of silence in front: the page's default).
        var clipPath: String? {
            guard let a = audio, let ac = a["us"] != nil ? "us" : a["uk"] != nil ? "uk" : nil, let c = a[ac],
                  c.sprite.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber) }) else { return nil }
            return "/audio/words/\(ac)/\(c.sprite).aac?s=\(c.start)&e=\(c.end)&l=0.2"
        }
    }

    /// [sprite, start, end]
    struct Clip: Decodable, Sendable {
        var sprite: String
        var start: Double
        var end: Double

        init(from decoder: Decoder) throws {
            var c = try decoder.unkeyedContainer()
            sprite = try c.decode(String.self)
            start = try c.decode(Double.self)
            end = try c.decode(Double.self)
        }
    }

    struct Example: Decodable, Sendable {
        var text: String
        var zh: String?
        var ai: Bool?
    }

    /// a word to look up next: from a sentence ("rainbow"), or from Chinese ({word, brief})
    struct Choice: Decodable, Sendable, Hashable {
        var word: String
        var brief: String?

        init(word: String, brief: String? = nil) { self.word = word; self.brief = brief }

        init(from decoder: Decoder) throws {
            if let s = try? decoder.singleValueContainer().decode(String.self) { self.init(word: s); return }
            let c = try decoder.container(keyedBy: Keys.self)
            self.init(word: try c.decode(String.self, forKey: .word), brief: try c.decodeIfPresent(String.self, forKey: .brief))
        }

        private enum Keys: String, CodingKey { case word, brief }
    }

    var mode: String  // word, zh, pick, bad
    var q: String?
    var entry: Entry?
    var examples: [Example]?
    var words: [Choice]?
    var near: [Choice]?
}
