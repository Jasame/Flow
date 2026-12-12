import Foundation
import UserNotifications

/// What the learner asked for from a 「加到手机日历」 link: the daily word review, the day's plan, or one time.
struct ReminderAsk {
    enum Kind { case vocab, plan }
    var kind: Kind
    var hour: Int?
    var minutes: Int
    var at: Date?

    var when: String {
        if let at { return Reminders.label(at) + " 提醒一次" }
        return "每天 \(hour ?? 20):00（北京时间）" + (kind == .plan ? " 提醒今天的学习" : " 提醒复习单词")
    }
}

/// Review reminders as local notifications (no server push, nothing leaves the phone). The site stays the place
/// where the hour and 这次什么时候复习 are set; the app reads them (with the web view's cookies) when it opens, goes to
/// the background, a few times a day by itself, and whenever the page says it changed one (FlowApp.notify.sync).
@MainActor
final class Reminders {
    enum OptIn { case scheduled(String), denied, failed(String) }
    enum Outcome { case fresh, signedOut, paused, offline }

    /// The two kinds of reminder: 复习单词 (review-…) and the day's plan (plan-…). They group the notifications and
    /// a Focus filter chooses by them.
    nonisolated static let reviewKind = "review"
    nonisolated static let planKind = "plan"
    nonisolated static func kind(of id: String) -> String { id.hasPrefix("plan") ? planKind : reviewKind }

    private let fetch: (String) async throws -> [String: Any]
    private let queue = ReminderQueue()
    private let center = UNUserNotificationCenter.current()
    private let key = "flow.reminders"
    private var lastFetch: Date?
    /// What the site said the last time it answered: .fresh (a signed-in account's counts), .signedOut or .paused.
    /// A refresh within 10 minutes of it gives this back (the widgets and Siri must not take a signed-out phone for one
    /// with nothing to review); while offline Siri goes by it too.
    private(set) var known = Outcome.fresh
    /// 「提醒统一」: what GET /api/next/remind said last (nil: the site has none, 404, or nobody is signed in)
    private(set) var remind: RemindAnswer?
    private var generation = 0  // refreshes overlap (opening, the page's sync, the background): the newest one wins
    private(set) var input: ReminderPlan.Input

    convenience init(site: SiteClient) {
        self.init(fetch: { try await site.json($0) })
    }

    init(fetch: @escaping (String) async throws -> [String: Any]) {
        self.fetch = fetch
        if let d = UserDefaults.standard.data(forKey: key), let x = try? JSONDecoder().decode(ReminderPlan.Input.self, from: d) {
            input = x
        } else {
            input = ReminderPlan.Input()
        }
    }

    /// For the page (docs/native-bridge.md §5, as on Android): the app's reminders as the learner left them.
    func permission() async -> String { Self.pageState(system: await system(), app: input.app) }

    /// 'granted' only while iOS allows them and the learner has them on; turned off in the app (notify.off), or never
    /// turned on: 'undetermined', and the page offers 「到点用 App 通知提醒」 again. iOS's own no stays 'denied'.
    nonisolated static func pageState(system: String, app: Bool) -> String {
        system == "denied" || app ? system : "undetermined"
    }

    /// iOS's own answer
    private func system() async -> String {
        switch await center.notificationSettings().authorizationStatus {
        case .authorized, .ephemeral: return "granted"
        case .provisional: return "provisional"
        case .denied: return "denied"
        default: return "undetermined"
        }
    }

    /// The learner tapped 「到点用 App 通知提醒」: iOS's question (asked only once), and when notifications may be shown,
    /// the app's reminders are on (again, after 关闭). True when they are.
    func ask() async -> Bool {
        var ok = await allowed()
        if !ok { ok = (try? await center.requestAuthorization(options: [.alert, .sound, .badge])) ?? false }
        if ok && !input.app {
            input.app = true
            save()
            await schedule()  // from what is known; the page's sync that follows asks the site
        }
        return ok
    }

    /// Notifications may be shown (quietly too: provisional)
    private func allowed() async -> Bool {
        let p = await system()
        return p == "granted" || p == "provisional"
    }

    /// The page changed a reminder (or the learner turned the app's reminders on/off): r is the page's `reminder`
    /// ({hour, once, …}), optionally with forecast, `app` (true/false) and `ask` (ask iOS's permission first).
    func sync(_ r: [String: Any]) async -> [String: Any] {
        if let on = r["app"] as? Bool { input.app = on }
        if (r["ask"] as? Bool) == true { _ = await ask() }
        if let h = Bridge.int(r["hour"]), ReminderPlan.hours.contains(h) { input.hour = h }
        if r.keys.contains("once") { input.once = Bridge.double(r["once"]) }
        if let f = r["forecast"] as? [Any] { input.forecast = f.compactMap(Bridge.int) }
        save()
        await refresh(force: true)
        let list = await scheduled()
        let next: Any = list.first.map { $0.date.timeIntervalSince1970 as Any } ?? NSNull()
        return ["ok": true, "permission": await permission(), "scheduled": list.count, "next": next]
    }

    /// From a 「加到手机日历」 link tapped in the app, after 「用 App 通知提醒」.
    func optIn(_ a: ReminderAsk) async -> OptIn {
        guard await ask() else { return .denied }
        input.app = true
        if a.kind == .plan {
            input.planHour = a.hour ?? 20
            input.planMinutes = a.minutes
        } else {
            if let h = a.hour { input.hour = h }
            if let at = a.at { input.once = at.timeIntervalSince1970 }
        }
        save()
        let outcome = await refresh(force: true)
        if outcome == .paused { return .failed("先在页面上同意用户协议和隐私说明（含数据存放在香港）：同意以后，提醒会自己排上。") }
        let pending = await scheduled()
        if a.kind == .plan {
            guard pending.contains(where: { $0.id.hasPrefix("plan-") }) else { return .failed("没有排上，稍后再试一次。") }
            return .scheduled("每天 \(input.planHour ?? 20):00 用通知提醒你今天的学习。不想要了，可以在 iPhone 的「设置 → 通知」里关掉。")
        }
        if case .signedOut = outcome { return .failed("登录以后才能用通知提醒复习单词：先登录，再点一次。") }
        let words = pending.filter { $0.id.hasPrefix("review-") }
        if let at = a.at {
            return words.contains(where: { $0.id == "review-once" })
                ? .scheduled("\(Self.label(at)) 用通知提醒你复习。")
                : .scheduled("\(Self.label(at)) 那时还没有要复习的词，就不提醒了；之后每天 \(input.hour):00，有词要复习才提醒。")
        }
        let off = outcome == .offline ? "（现在没网，先按上次的情况排；连上网会自动更新）" : ""
        return words.isEmpty
            ? .scheduled("好，每天 \(input.hour):00 有词要复习时用通知提醒你；这几天没有要复习的词。\(off)")
            : .scheduled("每天 \(input.hour):00 用通知提醒你复习（那天有词要复习才提醒）。\(off)")
    }

    /// Another account (account.changed: switched, added, signed out, deleted): the last account's reminders go now,
    /// pending and already shown, with what was known of it; a refresh under way is its too and is not used. The
    /// device's own settings stay (the app's reminders on or off, the day's plan reminder). The caller then refreshes.
    func forgetAccount() async {
        generation += 1
        lastFetch = nil
        known = .fresh
        remind = nil
        input = ReminderPlan.signedOut(input)  // nobody's words until the site says whose
        save()
        center.removeAllDeliveredNotifications()
        await schedule()
    }

    /// Ask the site for the counts and the reminder, then put the next two weeks on the phone.
    @discardableResult
    func refresh(force: Bool = false) async -> Outcome {
        if !force, let last = lastFetch, Date().timeIntervalSince(last) < 600 { return known }  // as the site said then
        generation += 1
        let mine = generation
        var outcome = Outcome.fresh
        do {
            let j = try await fetch("/api/next/vocab")
            guard mine == generation else { return .fresh }  // a newer refresh is under way: its answer counts
            let answer = await askRemind(keeping: remind)
            guard mine == generation else { return known }
            lastFetch = Date()
            known = .fresh
            input = ReminderPlan.input(from: j, keeping: input)
            remind = answer
        } catch SiteError.signedOut {
            guard mine == generation else { return .signedOut }
            lastFetch = Date()
            known = .signedOut
            remind = nil
            input = ReminderPlan.signedOut(input)  // no word reminders for an account that is not here; the plan stays
            outcome = .signedOut
        } catch SiteError.status(403, "storage", _) {
            guard mine == generation else { return .paused }
            lastFetch = Date()
            known = .paused
            remind = nil
            input = ReminderPlan.paused(input)  // not agreed to 数据存放在香港: no reminders at all until it is
            outcome = .paused
        } catch {
            outcome = .offline  // what was known last time
        }
        guard mine == generation else { return known }  // also discard errors from an older request
        save()
        await schedule()
        return outcome
    }

    /// GET /api/next/remind (the 内测版 with 提醒统一 on): 404 and signed out mean there is none; a bad line keeps what was.
    private func askRemind(keeping old: RemindAnswer?) async -> RemindAnswer? {
        do {
            return RemindAnswer(json: try await fetch("/api/next/remind"))
        } catch SiteError.status(404, _, _), SiteError.signedOut, SiteError.status(403, _, _) {
            return nil
        } catch {
            return old
        }
    }

    func schedule() async {
        await queue.replace(allowed: { await self.allowed() }, plan: { self.plannedSlots(authorized: $0) },
                            clear: { await self.clear() }, add: { await self.add($0) })
    }

    private func plannedSlots(authorized: Bool) -> [ReminderPlan.Slot] {
        var slots: [ReminderPlan.Slot] = []
        if authorized {
            if let r = remind, r.replacesOldOnes, input.app, !input.paused {
                slots = RemindUnified.slot(r, now: Date()).map { [$0] } ?? []  // one a day, in place of the word and plan ones
            } else {
                slots = ReminderPlan.slots(input, now: Date())
            }
        }
        input = ReminderPlan.remember(input, scheduled: slots)
        save()
        return slots
    }

    private func add(_ s: ReminderPlan.Slot) async {
        let c = UNMutableNotificationContent()
        c.title = s.title
        c.body = s.body
        c.sound = .default
        c.threadIdentifier = Self.kind(of: s.id)
        c.filterCriteria = Self.kind(of: s.id)  // a Focus's 「语流的提醒」 lets through by it (ReminderFocusFilter)
        c.userInfo = ["path": s.path]
        let comps = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: s.date)
        let req = UNNotificationRequest(identifier: s.id, content: c, trigger: UNCalendarNotificationTrigger(dateMatching: comps, repeats: false))
        try? await center.add(req)
    }

    private func clear() async {
        let ids = await center.pendingNotificationRequests().map(\.identifier).filter { $0.hasPrefix("review-") || $0.hasPrefix("plan-") }
        center.removePendingNotificationRequests(withIdentifiers: ids)
    }

    private struct Pending { var id: String; var date: Date; var title: String; var body: String }

    private func scheduled() async -> [Pending] {
        await center.pendingNotificationRequests().compactMap { r in
            guard let t = r.trigger as? UNCalendarNotificationTrigger, let d = t.nextTriggerDate() else { return nil }
            return Pending(id: r.identifier, date: d, title: r.content.title, body: r.content.body)
        }.sorted { $0.date < $1.date }
    }

    func pending() async -> [[String: Any]] {
        await scheduled().map { ["id": $0.id, "at": $0.date.timeIntervalSince1970, "title": $0.title, "body": $0.body] }
    }

    #if BETA
    /// UI tests: schedule from the given counts without asking the server.
    func testSchedule(_ a: [String: Any]) async -> [String: Any] {
        input = ReminderPlan.input(from: a, keeping: input)
        if let on = a["app"] as? Bool { input.app = on }
        save()
        await schedule()
        return ["ok": true, "permission": await permission(), "pending": await pending()]
    }
    #endif

    private func save() {
        if let d = try? JSONEncoder().encode(input) { UserDefaults.standard.set(d, forKey: key) }
    }

    /// 「今天 12:30」「明天 8:00」 in China time, as the page's onceLabel on a phone set to it
    static func label(_ d: Date) -> String {
        let cal = ReminderPlan.serverCalendar
        let f = DateFormatter()
        f.calendar = cal
        f.timeZone = cal.timeZone
        f.dateFormat = "H:mm"
        let g = DateFormatter()
        g.calendar = cal
        g.timeZone = cal.timeZone
        g.dateFormat = "M月d日"
        let day = cal.isDateInToday(d) ? "今天" : cal.isDateInTomorrow(d) ? "明天" : g.string(from: d)
        return day + " " + f.string(from: d)
    }
}

/// A system add already in flight cannot be recalled. Drain it before the next clear, and
/// invalidate the remaining work immediately, even while permission or pending IDs are read.
@MainActor
final class ReminderQueue {
    private var tail: Task<Void, Never>?

    func replace(allowed: @escaping @MainActor () async -> Bool,
                 plan: @escaping @MainActor (Bool) -> [ReminderPlan.Slot],
                 clear: @escaping @MainActor () async -> Void,
                 add: @escaping @MainActor (ReminderPlan.Slot) async -> Void) async {
        let previous = tail
        previous?.cancel()
        let job = Task { @MainActor in
            await previous?.value
            guard !Task.isCancelled else { return }
            let authorized = await allowed()
            guard !Task.isCancelled else { return }
            let slots = plan(authorized)
            await clear()
            for slot in slots {
                guard !Task.isCancelled else { return }
                await add(slot)
            }
        }
        tail = job
        await job.value
        if tail == job { tail = nil }
    }
}
