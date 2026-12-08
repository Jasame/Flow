import AVFoundation
import Foundation
import Observation
import UserNotifications

/// The card's state: what was shared, what the dictionary said, the pronunciation, and the hand-over to the app.
@Observable
final class LookupModel {
    enum State {
        case loading
        case answer(LookupAnswer)
        case failed(String)
        case nothing
    }

    private(set) var state: State = .loading
    private(set) var query = ""
    /// said under the button once the learner asked for the full page
    private(set) var handedOver: String?
    private(set) var playing = false
    private var player: AVAudioPlayer?

    /// The site this build asks (Info.plist FlowSiteURL; a Beta build's tests point it at the local test server).
    static var site: URL {
        #if BETA
        if let s = SharedStore.defaults?.string(forKey: "lookup-site"), let u = URL(string: s), u.host != nil { return u }
        #endif
        let s = (Bundle.main.object(forInfoDictionaryKey: "FlowSiteURL") as? String) ?? ""
        return URL(string: s).flatMap { $0.host == nil ? nil : $0 } ?? URL(string: "https://flow.jasa.hk")!
    }

    /// no cookies, nothing kept on disk: the card is the same for everyone
    private static let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.httpShouldSetCookies = false
        c.timeoutIntervalForRequest = 12
        return URLSession(configuration: c)
    }()

    func start(_ text: String?) async {
        guard let q = text.flatMap(Lookup.clean) else { state = .nothing; return }
        await look(q)
    }

    func look(_ q: String) async {
        query = q
        state = .loading
        handedOver = nil
        player = nil
        var r = URLRequest(url: Self.site.appending(path: "api/next/lookup/find"))
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try? JSONSerialization.data(withJSONObject: ["q": q])
        do {
            let (data, resp) = try await Self.session.data(for: r)
            guard q == query else { return }
            guard (resp as? HTTPURLResponse)?.statusCode == 200 else {
                state = .failed("现在查不了，请到语流里查。")
                return
            }
            state = .answer(try JSONDecoder().decode(LookupAnswer.self, from: data))
        } catch {
            guard q == query else { return }
            state = .failed(error is URLError ? "没连上网，请稍后再试。" : "现在查不了，请到语流里查。")
        }
    }

    func play(_ path: String) async {
        guard !playing, let url = URL(string: path, relativeTo: Self.site) else { return }
        playing = true
        defer { playing = false }
        guard let (data, resp) = try? await Self.session.data(from: url), (resp as? HTTPURLResponse)?.statusCode == 200,
              let p = try? AVAudioPlayer(data: data) else { return }
        // the learner tapped the speaker: heard even with the silent switch on, other sound lowered meanwhile
        try? AVAudioSession.sharedInstance().setCategory(.playback, options: .duckOthers)
        try? AVAudioSession.sharedInstance().setActive(true)
        player = p
        p.play()
        try? await Task.sleep(for: .seconds(p.duration + 0.1))
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    /// 「在语流里看完整释义」: an extension cannot open the app, so the word waits for it, with a notification to tap when
    /// the app may send them.
    func openInApp() async {
        guard !query.isEmpty, let path = Lookup.path(for: query) else { return }
        Lookup.keep(query, in: SharedStore.defaults)
        // after the notification below is in: an app on the screen takes the word (and the notification) at once
        defer {
            CFNotificationCenterPostNotification(CFNotificationCenterGetDarwinNotifyCenter(),
                                                 CFNotificationName(Lookup.signal as CFString), nil, nil, true)
        }
        let center = UNUserNotificationCenter.current()
        let status = await center.notificationSettings().authorizationStatus
        if status == .authorized || status == .provisional {
            let c = UNMutableNotificationContent()
            c.title = "在语流里看完整释义"
            c.body = query
            c.userInfo = ["path": path]
            if (try? await center.add(UNNotificationRequest(identifier: Lookup.notificationID, content: c, trigger: nil))) != nil {
                handedOver = "存好了。语流开着的话已经打开这个词；否则点刚发的通知，或 10 分钟内打开语流。"
                return
            }
        }
        handedOver = "存好了。语流开着的话已经打开这个词；否则 10 分钟内打开语流就能看到。"
    }
}
