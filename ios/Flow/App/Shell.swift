import SwiftUI
import UserNotifications
import UIKit
import WebKit
import BackgroundTasks

/// Everything that lives as long as the app: the web view, the bridge and the native parts behind it.
@MainActor
final class Shell {
    static let shared = Shell()
    static let refreshTask = "cn.flowlang.app.refresh"

    let site: SiteClient
    let player: LongPlayer
    let recorder: Recorder
    let reminders: Reminders
    let bridge: Bridge
    let web: WebViewController
    private let cookies = CookieKeeper()

    private init() {
        site = SiteClient(base: AppConfig.origin)
        player = LongPlayer(site: site)
        recorder = Recorder()
        reminders = Reminders(site: site)
        bridge = Bridge(player: player, recorder: recorder, reminders: reminders)
        web = WebViewController(bridge: bridge, reminders: reminders, site: site)
        let store = web.webView.configuration.websiteDataStore.httpCookieStore
        site.cookieStore = store
        bridge.webView = web.webView
        // the saved session back in WebKit before the first page and before any native request (a refresh in the
        // background launches the app without a page at all)
        let keeper = cookies, site = site
        keeper.changed = { [weak site] in site?.forgetSession() }
        site.ready = Task { if let host = AppConfig.origin.host { await keeper.start(store, host: host) } }
        // the microphone opens: a whole text being read waits, paused where it was (as LONG.other() on the page);
        // when it closes, the audio session stays ours while that text is still there to go on with
        recorder.willRecord = { [weak player] in player?.pause(why: .other) }
        recorder.keepSession = { [weak player] in (player?.state ?? .idle) != .idle }
        watchLookup()
        // 「iOS 专属功能」 switched on the app's page: what acts at once
        Packs.shared.site = site
        Features.changed.append { [weak player, site] f, on in
            switch f {
            case .lockScreenStudy: player?.lockScreenChanged()
            case .offlinePacks:
                if on { Task { await Packs.shared.refresh(force: true) } } else { Packs.shared.clear() }
                Packs.schedule()
            case .frugal: Frugal.shared.update()
            case .reviewActivity: if !on { Task { await ReviewActivities.endAll() } }
            case .wordSearch: Task { if on { await WordSearch.refresh(site: site) } else { await WordSearch.clear() } }
            case .smartResume, .haptics, .siri: break
            }
        }
    }

    func phase(_ p: ScenePhase) {
        switch p {
        case .active:
            bridge.resendState()
            openLookupWaiting()
            Task { [reminders, site] in
                let outcome = await reminders.refresh()
                await WidgetsFeed.publish(reminders.input, outcome: outcome, site: site)  // the widgets' numbers too
            }
            Task { await Packs.shared.refresh() }  // 离线朗读包: today's, over Wi-Fi (at most every 3 hours)
            Task { [site] in await WordSearch.refresh(site: site) }  // 在系统搜索里找生词: only when the list changed
        case .background:
            recorder.cutNow()  // no recording behind the learner's back
            // the counts may have changed while the app was open (a review done): today's reminder follows them
            BackgroundWork.run("reminders") { [reminders] in await reminders.refresh(force: true) }
            Shell.scheduleRefresh()
            Packs.schedule()
        default:
            break
        }
    }

    func open(path: String) { web.open(path: path) }

    /// The share card used over 语流 itself (or beside it on an iPad) changes no scene phase: the card says so, and an
    /// app on the screen opens the word at once.
    private func watchLookup() {
        CFNotificationCenterAddObserver(CFNotificationCenterGetDarwinNotifyCenter(), nil, { _, _, _, _, _ in
            Task { @MainActor in
                if UIApplication.shared.applicationState == .active { Shell.shared.openLookupWaiting() }
            }
        }, Lookup.signal as CFString, nil, .deliverImmediately)
    }

    /// A word the share card left for the app (「在语流里看完整释义」, Common/Lookup.swift): its page, once.
    fileprivate func openLookupWaiting() {
        guard let q = Lookup.take(from: SharedStore.defaults), let path = Lookup.path(for: q) else { return }
        UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: [Lookup.notificationID])
        open(path: path)
    }

    /// The page switched the account, added one, signed out or deleted it (FlowApp.call('account.changed'),
    /// docs/native-bridge.md §5). What is the last account's goes before this answers (the page may move on at once):
    /// the words in the phone's search first, then the review's Live Activity, the widgets' card, the reading and the
    /// places kept, the reminders. The new account's then come in the background, as when the app comes to the front.
    func accountChanged() async -> [String: Any] {
        recorder.cancel()  // include permission in flight and a cut recording not collected yet
        player.forgetAccount()
        Lessons.shared.clear()  // the day's lesson lists the last account's words
        site.forgetSession()
        WidgetsFeed.forget()
        await WordSearch.clear()
        await ReviewActivities.endAll()
        await reminders.forgetAccount()
        Task { [reminders, site] in
            let outcome = await reminders.refresh(force: true)
            await WidgetsFeed.publish(reminders.input, outcome: outcome, site: site)
            await WordSearch.refresh(site: site)
            await Packs.shared.refresh(force: true)  // today's texts are the new account's (Wi-Fi, switched on)
        }
        return ["ok": true]
    }

    // ---- once or twice a day, without the app being opened: the next two weeks of reminders follow the counts
    static func registerBackgroundRefresh() {
        BGTaskScheduler.shared.register(forTaskWithIdentifier: refreshTask, using: .main) { task in
            guard let task = task as? BGAppRefreshTask else { return }
            MainActor.assumeIsolated {
                var done = false
                let job = Task {
                    let outcome = await Shell.shared.reminders.refresh(force: true)
                    await WidgetsFeed.publish(Shell.shared.reminders.input, outcome: outcome, site: Shell.shared.site)
                    if !done { done = true; task.setTaskCompleted(success: true) }
                }
                task.expirationHandler = {  // out of time: say so now (the cookie calls do not stop on cancel)
                    MainActor.assumeIsolated {
                        job.cancel()
                        if !done { done = true; task.setTaskCompleted(success: false) }
                    }
                }
                scheduleRefresh()
            }
        }
    }

    static func scheduleRefresh() {
        let r = BGAppRefreshTaskRequest(identifier: refreshTask)
        r.earliestBeginDate = Date(timeIntervalSinceNow: 6 * 3600)
        try? BGTaskScheduler.shared.submit(r)
    }
}

/// A few seconds of work after the app went to the background. iOS ends an app whose background task is not ended
/// in time, so it ends when the work is done or when iOS says time is up (the work is cancelled then).
@MainActor
final class BackgroundWork {
    private var id = UIBackgroundTaskIdentifier.invalid
    private var job: Task<Void, Never>?

    static func run(_ name: String, _ work: @escaping @MainActor () async -> Void) {
        let w = BackgroundWork()
        w.id = UIApplication.shared.beginBackgroundTask(withName: name) { [w] in
            MainActor.assumeIsolated {
                w.job?.cancel()
                w.end()
            }
        }
        w.job = Task { [w] in
            await work()
            w.end()
        }
    }

    private func end() {
        guard id != .invalid else { return }
        UIApplication.shared.endBackgroundTask(id)
        id = .invalid
    }
}

struct ShellView: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> WebViewController { Shell.shared.web }
    func updateUIViewController(_ controller: WebViewController, context: Context) {}
}
