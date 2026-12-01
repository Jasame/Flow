import Foundation

/// 「提醒统一」 (路径 × 场景 第一期 1e, the 内测版 only; 语流 B5, shared notes scenes/b5-reminders.md): one local notification
/// a day, at the hour the learner chose, about today's plan (GET /api/next/remind → `today`: what a reminder would say
/// now). It stands in for the word and the day's-plan reminders (ReminderPlan) while the site offers it: the site answers
/// 404 when it is off (the 正式版, the 内测版 with the switch off), and then nothing here changes.
struct RemindAnswer: Equatable {
    struct Today: Equatable {
        var title: String
        var body: String
        var url: String
    }

    var slot: String?     // morning / noon / evening / night / off; nil: not asked yet (the old reminders go on)
    var hour: Int
    var today: Today?     // nil: today's plan is done

    /// From the site's answer: {slot, hour, place, mail, has_email, once, slots, today}.
    init?(json j: [String: Any]) {
        guard let h = Bridge.int(j["hour"]) else { return nil }
        slot = j["slot"] as? String
        hour = h
        if let t = j["today"] as? [String: Any], let title = t["title"] as? String, let body = t["body"] as? String {
            today = Today(title: title, body: body, url: (t["url"] as? String) ?? "#/")
        }
    }

    /// 不用提醒 or not asked: this one sends nothing. Not asked yet (nil): the old reminders are still the learner's.
    var replacesOldOnes: Bool { slot != nil }
}

enum RemindUnified {
    /// The next notification, at most one a day: today at `hour` when that is still ahead and today's plan is not done,
    /// otherwise tomorrow at `hour`. What tomorrow's says is not known yet (the plan is made that day), so it says only
    /// where it leads; the next time the app looks (opened, background refresh) it is replaced by the real one. If the
    /// learner does not open the app for days, that one is all there is: a quiet spell is not nagged (the weekly mail's rule).
    static func slot(_ a: RemindAnswer, now: Date, calendar cal: Calendar = ReminderPlan.serverCalendar) -> ReminderPlan.Slot? {
        guard a.slot != nil, a.slot != "off", ReminderPlan.hours.contains(a.hour) else { return nil }
        let day = cal.startOfDay(for: now)
        guard let todayAt = cal.date(byAdding: .hour, value: a.hour, to: day), let tomorrowAt = cal.date(byAdding: .day, value: 1, to: todayAt) else { return nil }
        let id = "plan-remind"
        if now < todayAt, let t = a.today {
            return ReminderPlan.Slot(id: id, date: todayAt, title: t.title, body: t.body, path: path(t.url))
        }
        // today's is done, or its hour has gone: tomorrow's, as the site says where it leads (listening: 随身听)
        let walk = a.today?.url == "#/walk"
        return ReminderPlan.Slot(id: id, date: tomorrowAt, title: walk ? "语流 · 路上听一听" : "语流 · 今天的学习",
                                 body: walk ? "打开随身听，今天的课已经排好了。" : "打开语流，看看今天的计划。", path: walk ? "#/walk" : "#/")
    }

    /// Only the site's own pages open from a notification.
    static func path(_ url: String) -> String { url.hasPrefix("#/") && url.count <= 200 ? url : "#/" }
}
