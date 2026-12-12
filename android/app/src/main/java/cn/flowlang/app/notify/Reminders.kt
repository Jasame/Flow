package cn.flowlang.app.notify

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import cn.flowlang.app.MainActivity
import cn.flowlang.app.Mute
import cn.flowlang.app.Accent
import cn.flowlang.app.BuildConfig
import cn.flowlang.app.R
import cn.flowlang.app.net.Http
import cn.flowlang.app.privacy.Consent
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/**
 * FlowApp.notify (docs/native-bridge.md §5): review reminders, and the day's plan, as the phone's own notifications. The
 * site stays the place where the hour and 这次什么时候复习 are set; the app reads them (with the WebView's cookies) when it
 * opens and when it goes to the background, and whenever the page says one changed (sync). Nothing leaves the phone.
 * Planner has the rules (the same as iOS). Exact to the minute where the phone allows exact alarms, else within ten minutes.
 */
object Reminders {
    const val CHANNEL = "review"
    private const val ACTION = "cn.flowlang.app.REMIND"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var lastFetch = 0L
    @Volatile private var pausedCode: String? = null  // the last 403's code: what 「App 通知」 says (Planner.pausedLine)
    private val requests = ReminderRequests()
    private fun agreed(c: Context) = Consent.state(c) == Consent.State.AGREED

    private fun prefs(c: Context) = c.getSharedPreferences("flow-remind", Context.MODE_PRIVATE)

    fun input(c: Context): Planner.Input =
        Planner.Input.fromJson(prefs(c).getString("input", null)?.let { try { JSONObject(it) } catch (e: Exception) { null } })

    private fun save(c: Context, x: Planner.Input) = prefs(c).edit().putString("input", x.toJson().toString()).apply()

    fun channel(c: Context) {
        val nm = c.getSystemService(NotificationManager::class.java) ?: return
        nm.createNotificationChannel(NotificationChannel(CHANNEL, c.getString(R.string.channel_review), NotificationManager.IMPORTANCE_DEFAULT)
            .apply { description = c.getString(R.string.channel_review_about) })
    }

    /** The phone allows the app's notifications (Android 13+: the permission; before: not switched off in settings). */
    fun allowed(c: Context): Boolean {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(c, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return false
        return NotificationManagerCompat.from(c).areNotificationsEnabled()
    }

    /**
     * 'granted': turned on in the app and allowed by the phone. 'undetermined': not turned on yet (or the system's question
     * can still come). 'denied': switched off in the settings, or refused for good (the page points to the settings).
     */
    fun permission(c: Context, askedBefore: Boolean, canAskAgain: Boolean): String = when {
        allowed(c) && input(c).app -> "granted"
        allowed(c) -> "undetermined"
        Build.VERSION.SDK_INT >= 33 && (!askedBefore || canAskAgain) -> "undetermined"
        else -> "denied"
    }

    /** Exact alarms are allowed here (always before Android 12; on 14+ only if the learner allowed 「闹钟和提醒」). */
    fun exact(c: Context): Boolean = Build.VERSION.SDK_INT < 31 || (c.getSystemService(AlarmManager::class.java)?.canScheduleExactAlarms() == true)

    /** The app's reminders on or off (ask() after the phone's permission; notify.off()). */
    fun setApp(c: Context, on: Boolean) {
        if (on && !agreed(c)) return
        val x = input(c); x.app = on; save(c, x)
        schedule(c)
    }

    /**
     * The page's sync(r): r is its `reminder` ({hour, once, …}), maybe with forecast and `app` (true/false); null = off.
     * → {ok, permission, scheduled (how many), next (seconds), exact}
     */
    suspend fun sync(c: Context, r: JSONObject?, permission: String): JSONObject {
        val x = input(c)
        if (r == null) x.app = false else {
            if (r.has("app")) x.app = r.optBoolean("app")
            if (r.has("hour")) r.optInt("hour", -1).takeIf { it in Planner.HOURS }?.let { x.hour = it }
            if (r.has("once")) x.once = if (r.isNull("once")) null else r.optDouble("once").takeIf { !it.isNaN() }
            r.optJSONArray("forecast")?.let { a -> x.forecast = (0 until a.length()).map { a.optInt(it) } }
        }
        save(c, x)
        refresh(c, force = true)
        val list = scheduled(c)
        return JSONObject().put("ok", true).put("permission", permission).put("scheduled", list.size)
            .put("next", list.firstOrNull()?.let { it.at / 1000.0 } ?: JSONObject.NULL).put("exact", exact(c))
    }

    enum class Outcome { FRESH, SIGNED_OUT, PAUSED, OFFLINE }

    /** Ask the site for the counts and the reminder (when it is on), then put the next two weeks on the phone. */
    suspend fun refresh(c: Context, force: Boolean = false): Outcome {
        val app = c.applicationContext
        if (!agreed(app)) return Outcome.PAUSED
        if (!input(app).app) { schedule(app); return Outcome.FRESH }
        if (!force && System.currentTimeMillis() - lastFetch < 10 * 60_000L) { schedule(app); return Outcome.FRESH }
        val mine = requests.begin()
        var outcome = Outcome.FRESH
        try {
            val r = Http.get("/api/next/vocab")
            if (!requests.current(mine, agreed(app))) return Outcome.FRESH  // a newer refresh is under way: its answer counts
            lastFetch = System.currentTimeMillis()
            when {
                r.code == 401 -> { save(app, Planner.signedOut(input(app))); outcome = Outcome.SIGNED_OUT }  // the plan stays
                // a consent not given yet (code 'storage'; `need` says which: 'storage' for 数据存放在香港, 'terms' for the
                // current 用户协议 and 隐私和数据, asked again whenever their version changes): no reminders at all until it is
                // given (the hours are kept). Any 403, so a consent added later stops them too; the page shows what to agree to.
                r.code == 403 -> {
                    pausedCode = Planner.consentNeeded(r.json())
                    save(app, Planner.paused(input(app)))
                    outcome = Outcome.PAUSED
                }
                r.ok -> save(app, Planner.input(r.json(), input(app)))
                else -> outcome = Outcome.OFFLINE
            }
            if (outcome == Outcome.FRESH) refreshWalk(app, mine)
        } catch (e: Exception) {
            outcome = Outcome.OFFLINE  // what was known last time
        }
        if (requests.current(mine, agreed(app))) schedule(app)
        return outcome
    }

    /** 随身听 (内测版 only): what the site would remind of now (GET /api/next/remind; 404 while the switch is off = none). */
    private suspend fun refreshWalk(app: Context, mine: Int) {
        if (BuildConfig.FLAVOR != "beta") return
        try {
            val r = Http.get("/api/next/remind")
            if (!requests.current(mine, agreed(app))) return  // another account since: this answer is not theirs
            when {
                r.ok -> save(app, Planner.walk(r.json(), input(app)))
                r.code == 404 || r.code == 401 || r.code == 403 -> save(app, input(app).copy(walk = null))
            }
        } catch (e: Exception) { /* offline: what was known stays */ }
    }

    fun refreshLater(c: Context, force: Boolean = false) {
        val app = c.applicationContext
        scope.launch { refresh(app, force) }
    }

    /** Put the planned reminders on the phone (taking off the old ones first). */
    fun schedule(c: Context): List<Planner.Slot> {
        if (!agreed(c)) return emptyList()
        cancelAll(c)
        var x = input(c)
        boot(c, x.app && allowed(c))
        if (!x.app || !allowed(c)) { keep(c, emptyList()); return emptyList() }
        val slots = Planner.slots(x, Instant.now())
        x = Planner.remember(x, slots); save(c, x)
        val am = c.getSystemService(AlarmManager::class.java) ?: return emptyList()
        val exact = exact(c)
        slots.forEach { s ->
            val pi = pending(c, s)
            try {
                if (exact) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, s.at, pi)
                else am.setWindow(AlarmManager.RTC_WAKEUP, s.at, 10 * 60_000L, pi)
            } catch (e: SecurityException) {
                am.setWindow(AlarmManager.RTC_WAKEUP, s.at, 10 * 60_000L, pi)
            }
        }
        keep(c, slots)
        return slots
    }

    /**
     * 开机自启动 only with the app's reminders (the stores' rule: no start at boot without a reason the learner chose):
     * RescheduleReceiver is off in the manifest, on while app reminders are on and allowed, off again with them.
     */
    fun boot(c: Context, on: Boolean) {
        val pm = c.packageManager
        val cn = ComponentName(c, RescheduleReceiver::class.java)
        val now = pm.getComponentEnabledSetting(cn) == PackageManager.COMPONENT_ENABLED_STATE_ENABLED
        if (on != now) pm.setComponentEnabledSetting(cn,
            if (on) PackageManager.COMPONENT_ENABLED_STATE_ENABLED else PackageManager.COMPONENT_ENABLED_STATE_DEFAULT, PackageManager.DONT_KILL_APP)
    }

    fun bootOn(c: Context): Boolean =
        c.packageManager.getComponentEnabledSetting(ComponentName(c, RescheduleReceiver::class.java)) == PackageManager.COMPONENT_ENABLED_STATE_ENABLED

    /**
     * account.changed (切换账号, 添加账号, 退出登录, 注销账号; docs/native-bridge.md §5): what the last account had here goes
     * — its counts, its hour, 这次什么时候复习, its reminders on the phone and the review reminder already shown — and, when
     * [fetch] (agreed to the first start's question), the account now in use is asked at once. The switch for the app's
     * reminders and the day's plan belong to this phone, not the account: they stay.
     */
    suspend fun accountChanged(c: Context, fetch: Boolean): Outcome {
        val app = c.applicationContext
        requests.invalidate()  // an answer still on its way was asked with the last account's login: it no longer counts
        lastFetch = 0L
        pausedCode = null
        save(app, Planner.signedOut(input(app)))
        try { NotificationManagerCompat.from(app).cancel(NOTE_REVIEW); NotificationManagerCompat.from(app).cancel(NOTE_WALK) } catch (e: Exception) { /* nothing shown */ }
        if (!fetch) { schedule(app); return Outcome.FRESH }
        return refresh(app, force = true)
    }

    /** The 随身听 reminder was shown: the next one comes from the site (the next look at it), not from what was kept. */
    fun walkShown(c: Context) {
        val x = input(c)
        if (x.walk != null) save(c, x.copy(walk = null))
    }

    /** 不同意 or 撤回同意 (MainActivity.forgetHere): nothing on the phone, the hours and counts forgotten, no start at boot. */
    fun forget(c: Context) {
        requests.invalidate()
        cancelAll(c)
        prefs(c).edit().clear().apply()
        boot(c, false)
        pausedCode = null
        lastFetch = 0L
    }

    private fun intent(c: Context, id: String) = Intent(c, ReminderReceiver::class.java).setAction(ACTION).setData(Uri.parse("flow://remind/$id"))

    private fun pending(c: Context, s: Planner.Slot): PendingIntent = PendingIntent.getBroadcast(c, 0,
        intent(c, s.id).putExtra("id", s.id).putExtra("title", s.title).putExtra("body", s.body).putExtra("path", s.path),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    /** What is on the phone now (kept by the app: the alarm manager cannot be asked). */
    private fun keep(c: Context, slots: List<Planner.Slot>) {
        val a = JSONArray()
        slots.forEach { a.put(JSONObject().put("id", it.id).put("at", it.at).put("title", it.title).put("body", it.body).put("path", it.path)) }
        prefs(c).edit().putString("slots", a.toString()).apply()
    }

    fun scheduled(c: Context): List<Planner.Slot> {
        val a = try { JSONArray(prefs(c).getString("slots", "[]")) } catch (e: Exception) { JSONArray() }
        val now = System.currentTimeMillis()
        return (0 until a.length()).mapNotNull { k -> a.optJSONObject(k) }
            .map { Planner.Slot(it.optString("id"), it.optLong("at"), it.optString("title"), it.optString("body"), it.optString("path")) }
            .filter { it.at > now }
    }

    /** FlowApp.notify.pending() → [{id, at (seconds), title, body}] */
    fun pendingJson(c: Context): JSONArray = JSONArray().also { a ->
        scheduled(c).forEach { a.put(JSONObject().put("id", it.id).put("at", it.at / 1000.0).put("title", it.title).put("body", it.body)) }
    }

    /** Is reminder [id] on the phone now (the tests). */
    fun isScheduled(c: Context, id: String): Boolean =
        PendingIntent.getBroadcast(c, 0, intent(c, id), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_NO_CREATE) != null

    fun cancelAll(c: Context) {
        val am = c.getSystemService(AlarmManager::class.java) ?: return
        val ids = scheduled(c).map { it.id } + (0 until 8).map { it.toString() }  // + the first version's numbered ones
        ids.forEach { id ->
            val pi = PendingIntent.getBroadcast(c, if (id.length == 1) id.toInt() else 0, intent(c, id), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_NO_CREATE)
                ?: return@forEach
            am.cancel(pi); pi.cancel()
        }
        keep(c, emptyList())
    }

    /**
     * 「加到手机日历」 tapped in the app and answered with 「App 通知」 (the phone's permission is given): the word review at its
     * hour, one time (`at`), or the day's plan. → the line to show.
     */
    suspend fun optIn(c: Context, plan: Boolean, hour: Int?, minutes: Int, at: Double?): String {
        val x = input(c)
        x.app = true
        if (plan) { x.planHour = (hour ?: 20).coerceIn(0, 23); x.planMinutes = minutes }
        else { hour?.takeIf { it in Planner.HOURS }?.let { x.hour = it }; at?.let { x.once = it } }
        save(c, x)
        val outcome = refresh(c, force = true)
        val list = scheduled(c)
        if (outcome == Outcome.PAUSED) return Planner.pausedLine(pausedCode)
        if (plan) return if (list.any { it.id.startsWith("plan-") }) "好，每天 ${input(c).planHour}:00 用通知提醒你今天的学习。不想要了，可以在手机的「设置 → 应用 → 语流 → 通知」里关掉。"
            else "没有排上，稍后再试一次。"
        if (outcome == Outcome.SIGNED_OUT) return "登录以后才能用通知提醒复习单词：先登录，再点一次。"
        val words = list.filter { it.id.startsWith("review-") }
        val h = input(c).hour
        if (at != null) return if (words.any { it.id == "review-once" }) "好，${label(at)} 用通知提醒你复习。"
            else "${label(at)} 那时还没有要复习的词，就不提醒了；之后每天 $h:00，有词要复习才提醒。"
        val off = if (outcome == Outcome.OFFLINE) "（现在没网，先按上次的情况排；连上网会自动更新）" else ""
        return if (words.isEmpty()) "好，每天 $h:00 有词要复习时用通知提醒你；这几天没有要复习的词。$off"
            else "好，每天 $h:00 用通知提醒你复习（那天有词要复习才提醒）。$off"
    }

    /** 「今天 12:30」「明天 8:00」 in China time. */
    fun label(secs: Double): String {
        val t = ZonedDateTime.ofInstant(Instant.ofEpochMilli((secs * 1000).toLong()), Planner.ZONE)
        val today = ZonedDateTime.now(Planner.ZONE).toLocalDate()
        val day = when (t.toLocalDate()) { today -> "今天"; today.plusDays(1) -> "明天"; else -> t.format(DateTimeFormatter.ofPattern("M月d日")) }
        return day + " " + t.format(DateTimeFormatter.ofPattern("H:mm"))
    }

    /** UI tests (beta builds): schedule from the given counts, without asking the server. */
    fun test(c: Context, a: JSONObject): JSONObject {
        var x = Planner.input(a, input(c))
        if (a.has("app")) x = x.copy(app = a.optBoolean("app"))
        if (a.has("planHour")) x = x.copy(planHour = if (a.isNull("planHour")) null else a.optInt("planHour"))
        a.optJSONObject("walkAnswer")?.let { x = Planner.walk(it, x) }  // GET /api/next/remind's answer, as the test gives it
        save(c, x)
        schedule(c)
        return JSONObject().put("ok", true).put("pending", pendingJson(c))
    }

    /** The notification itself; a tap opens [path] (#/review, #/), the app running or not. */
    fun show(c: Context, id: String, title: String, body: String, path: String) {
        if (!agreed(c) || !allowed(c)) return
        channel(c)
        val open = PendingIntent.getActivity(c, id.hashCode(), Intent(c, MainActivity::class.java).setAction(Intent.ACTION_VIEW)
            .putExtra(MainActivity.EXTRA_PATH, "/" + path).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(c, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_flow)
            .setColor(Accent.color(c))  // the page's 主题色
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(open)
            .setAutoCancel(true)
            .setSilent(Mute.on)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .build()
        try { NotificationManagerCompat.from(c).notify(if (id.startsWith("plan")) NOTE_PLAN else if (id.startsWith("walk")) NOTE_WALK else NOTE_REVIEW, n) } catch (e: SecurityException) { /* not allowed after all */ }
    }

    const val NOTE_REVIEW = 2001
    const val NOTE_PLAN = 2002
    const val NOTE_WALK = 2003
}

/** A reminder is due: show it, then put the rest back from what is kept (no network needed). */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, intent: Intent) {
        if (Consent.state(c) != Consent.State.AGREED) return
        if ((intent.getStringExtra("id") ?: "").startsWith("walk")) Reminders.walkShown(c)
        Reminders.show(c, intent.getStringExtra("id") ?: "review", intent.getStringExtra("title") ?: "该复习单词了",
            intent.getStringExtra("body") ?: "花几分钟，把今天到期的单词复习一下", intent.getStringExtra("path") ?: "#/review")
        Reminders.schedule(c)
    }
}

/**
 * After a restart, a change of time or time zone, or of the exact-alarm permission: put them back. Only enabled while the
 * app's reminders are on (Reminders.boot), so 语流 never starts at boot otherwise.
 */
class RescheduleReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_TIME_CHANGED, Intent.ACTION_TIMEZONE_CHANGED,
            AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED -> Reminders.schedule(c)
        }
    }
}

/** 语流 itself was updated: its reminders back in place (and RescheduleReceiver on or off with them). No network. */
class UpdatedReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) Reminders.schedule(c)
    }
}

/** All reminder state is changed on the main thread. Re-agreeing must not revive older requests. */
internal class ReminderRequests {
    private var generation = 0
    fun begin(): Int = ++generation
    fun invalidate() { generation++ }
    fun current(token: Int, agreed: Boolean) = agreed && token == generation
}
