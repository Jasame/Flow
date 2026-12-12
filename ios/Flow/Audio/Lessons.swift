import Foundation
import OSLog

/// 随身听's lesson on the phone: one audio file with its chapters (GET /api/next/listen-session, 语流 F4), asked for with
/// FlowApp.audio.play({…, pin: {expires}}). The app keeps the file until the second the site says (`expires`, three days),
/// so the lesson plays with no network: the day's lesson is pinned, not an 离线朗读包 (Packs: 7 days, 9 files, today's
/// texts). It lists the learner's own words: it goes with the account (account.changed), and is not in the backups.
@MainActor
final class Lessons {
    static let shared = Lessons()
    private static let log = Logger(subsystem: "cn.flowlang.app", category: "lessons")

    private let dir: URL
    private let defaults: UserDefaults
    private let indexKey = "flow.lessons"
    private let session: URLSession
    private var generation = 0  // only the most recent pin can replace the one kept lesson

    struct Entry: Codable, Equatable {
        var file: String
        var expires: Double   // Unix seconds
    }

    init(dir: URL? = nil, defaults: UserDefaults = .standard) {
        self.dir = dir ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("lessons", isDirectory: true)
        self.defaults = defaults
        let c = URLSessionConfiguration.default
        c.httpShouldSetCookies = false
        c.httpCookieAcceptPolicy = .never
        c.urlCache = nil
        c.timeoutIntervalForRequest = 30
        c.timeoutIntervalForResource = 300
        c.httpAdditionalHeaders = ["User-Agent": "Yuliu/\(AppConfig.version) \(AppConfig.userAgentSuffix)"]
        session = URLSession(configuration: c)
    }

    private var entries: [String: Entry] {
        get {
            guard let d = defaults.data(forKey: indexKey) else { return [:] }
            return (try? JSONDecoder().decode([String: Entry].self, from: d)) ?? [:]
        }
        set { defaults.set(try? JSONEncoder().encode(newValue), forKey: indexKey) }
    }

    /// The kept file for a lesson on the site, if it is there and the site's date has not passed.
    func local(for url: URL, now: Date = Date()) -> URL? {
        guard let key = Self.key(url), let e = entries[key], e.expires > now.timeIntervalSince1970 else { return nil }
        let f = dir.appendingPathComponent(e.file)
        return FileManager.default.fileExists(atPath: f.path) ? f : nil
    }

    /// /audio/<…>/<name>.m4a (or .mp4) on any of the site's hosts: the key the files are kept by (the query is left out: a
    /// lesson's name is its content's hash)
    nonisolated static func key(_ url: URL) -> String? {
        guard let c = URLComponents(url: url, resolvingAgainstBaseURL: true), c.path.hasPrefix("/audio/"),
              c.path.hasSuffix(".m4a") || c.path.hasSuffix(".mp4"), !c.path.contains("..") else { return nil }
        return c.path
    }

    nonisolated static func fileName(_ key: String) -> String {
        let safe = String(key.unicodeScalars.map { CharacterSet.alphanumerics.contains($0) || "-_.".unicodeScalars.contains($0) ? Character($0) : "_" })
        return String(safe.dropFirst(safe.hasPrefix("_") ? 1 : 0))
    }

    /// Put the lesson on the phone until `until`. true: it is there now (already, or fetched).
    func keep(_ url: URL, until: Date, site: SiteClient,
              download: ((URLRequest) async throws -> (URL, URLResponse))? = nil) async -> Bool {
        guard let key = Self.key(url), until > Date(), AppConfig.isOwn(url) else { return false }
        generation += 1
        let mine = generation
        if local(for: url) != nil {
            var all = entries
            if let old = all[key] { all[key] = Entry(file: old.file, expires: max(old.expires, until.timeIntervalSince1970)) }  // a later date
            entries = all
            return true
        }
        do {
            var req = URLRequest(url: url)
            for (k, v) in HTTPCookie.requestHeaderFields(with: await site.cookies(for: url)) { req.setValue(v, forHTTPHeaderField: k) }
            guard mine == generation, !Task.isCancelled else { return false }
            let (tmp, resp) = try await (download ?? { try await self.session.download(for: $0) })(req)
            defer { try? FileManager.default.removeItem(at: tmp) }
            // No suspension between this check and the move, index update and sweep.
            guard mine == generation, !Task.isCancelled, until > Date(),
                  (resp as? HTTPURLResponse)?.statusCode == 200 else { return false }
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            let name = Self.fileName(key)
            var dest = dir.appendingPathComponent(name)
            try? FileManager.default.removeItem(at: dest)
            try FileManager.default.moveItem(at: tmp, to: dest)
            var v = URLResourceValues()
            v.isExcludedFromBackup = true
            try? dest.setResourceValues(v)
            var all = entries
            all[key] = Entry(file: name, expires: until.timeIntervalSince1970)
            entries = all
            sweep(keeping: key)  // one lesson at a time is what the learner has: yesterday's goes now
            return true
        } catch {
            Self.log.error("lesson not kept: \(String(describing: error), privacy: .public)")
            return false
        }
    }

    /// Lessons past the site's date go, and every one but `keeping` (the day's lesson is the one; a new one replaces it).
    func sweep(keeping: String? = nil, now: Date = Date()) {
        var all = entries
        for (k, e) in all where e.expires <= now.timeIntervalSince1970 || (keeping != nil && k != keeping) {
            try? FileManager.default.removeItem(at: dir.appendingPathComponent(e.file))
            all[k] = nil
        }
        entries = all
        // a file nobody lists (an interrupted run) goes too
        let listed = Set(all.values.map(\.file))
        for f in (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [] where !listed.contains(f) {
            try? FileManager.default.removeItem(at: dir.appendingPathComponent(f))
        }
    }

    /// Another account, signed out: nothing of the last account's lesson stays.
    func clear() {
        generation += 1
        entries = [:]
        try? FileManager.default.removeItem(at: dir)
    }
}
