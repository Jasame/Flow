package cn.flowlang.app.audio

import android.content.Context
import cn.flowlang.app.Site
import android.webkit.CookieManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * 随身听: today's lesson kept on the phone so it plays with no network and is never swept out by the audio cache
 * (150 MB, least recently used). The page says how long it may be kept (`pin: {until}`, the lesson's `expires`, seconds
 * since 1970); past that it goes, and at most [MAX] lessons stay. Only this site's own files, with the login cookie, as
 * the player fetches them. Nothing here is the learner's name: the file is the lesson (which lists their words), so it
 * goes with the account (FlowAudio.forget).
 */
object LessonStore {
    const val MAX = 3
    private const val MAX_BYTES = 120L * 1024 * 1024
    private const val DIR = "lessons"

    /** A file name for [src]: its hash, so a lesson that changes (another address) is another file. */
    fun name(src: String): String =
        MessageDigest.getInstance("SHA-256").digest(src.toByteArray()).joinToString("") { "%02x".format(it) }.take(32)

    fun expired(untilSec: Long, nowMs: Long): Boolean = untilSec * 1000 <= nowMs

    /** Which of [kept] (name → until) go: the expired ones, then the oldest `until` beyond [MAX]. */
    fun drop(kept: Map<String, Long>, nowMs: Long): Set<String> {
        val gone = kept.filter { expired(it.value, nowMs) }.keys.toMutableSet()
        val live = kept.filterKeys { it !in gone }.entries.sortedByDescending { it.value }
        live.drop(MAX).forEach { gone += it.key }
        return gone
    }

    /** Bumped when everything goes (clear): a download that began before it must not store anything after it. */
    @Volatile private var generation = 0
    /** Lessons being fetched now (one fetch per lesson: two would write the same part file). */
    private val busy = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    private fun dir(c: Context) = File(c.filesDir, DIR).also { it.mkdirs() }
    private fun audio(c: Context, src: String) = File(dir(c), name(Site.abs(src)) + ".m4a")
    private fun meta(f: File) = File(f.path.removeSuffix(".m4a") + ".until")

    private fun until(f: File): Long = try { meta(f).readText().trim().toLong() } catch (e: Exception) { 0L }

    /** The kept file for [src], if there is one and it has not expired. */
    fun file(c: Context, src: String): File? {
        val f = audio(c, src)
        return if (f.isFile && f.length() > 0 && !expired(until(f), System.currentTimeMillis())) f else null
    }

    /** Fetch [src] into the store unless it is there; false if it could not be had (the player streams meanwhile). */
    suspend fun pin(c: Context, src: String, untilSec: Long): Boolean = withContext(Dispatchers.IO) {
        val url = Site.abs(src)
        if (!Site.isOwn(url) || expired(untilSec, System.currentTimeMillis())) return@withContext false
        val key = name(url)
        if (!busy.add(key)) return@withContext false  // the same lesson is on its way already
        val mine = generation
        try {
        purge(c)
        val f = audio(c, src)
        if (file(c, src) != null) { meta(f).writeText(untilSec.toString()); return@withContext true }
        val part = File(f.path + ".part")
        val conn = URL(url).openConnection() as HttpURLConnection
        try {
            conn.connectTimeout = 10_000; conn.readTimeout = 30_000; conn.instanceFollowRedirects = false; conn.useCaches = false
            conn.setRequestProperty("User-Agent", Site.userAgent)
            try { CookieManager.getInstance().getCookie(url) } catch (e: Exception) { null }?.let { conn.setRequestProperty("Cookie", it) }
            if (conn.responseCode !in 200..299) return@withContext false
            var total = 0L
            conn.inputStream.use { ins -> part.outputStream().use { out ->
                val buf = ByteArray(32 * 1024)
                while (true) {
                    val n = ins.read(buf); if (n < 0) break
                    total += n
                    if (total > MAX_BYTES) throw IOException("too big")
                    out.write(buf, 0, n)
                }
            } }
            // a cut-off or empty body is not a lesson; nor is anything stored after the account changed
            val length = conn.contentLengthLong
            if (total == 0L || (length > 0 && total != length) || mine != generation) return@withContext false
            meta(f).writeText(untilSec.toString())  // before the file shows: a lesson without its date is never played
            if (!part.renameTo(f)) { meta(f).delete(); return@withContext false }
            if (mine != generation) { f.delete(); meta(f).delete(); return@withContext false }
            purge(c)
            true
        } catch (e: Exception) {
            false
        } finally {
            conn.disconnect()
            part.delete()
        }
        } finally {
            busy.remove(key)
        }
    }

    /** Expired lessons and any beyond [MAX] go. */
    fun purge(c: Context) {
        val files = dir(c).listFiles { x -> x.name.endsWith(".m4a") }.orEmpty()
        val gone = drop(files.associate { it.name.removeSuffix(".m4a") to until(it) }, System.currentTimeMillis())
        files.filter { it.name.removeSuffix(".m4a") in gone }.forEach { it.delete(); meta(it).delete() }
        dir(c).listFiles { x -> x.name.endsWith(".part") }?.forEach { if (System.currentTimeMillis() - it.lastModified() > 60 * 60_000) it.delete() }
    }

    /** One lesson that would not play from the phone: it goes (the player streams it instead). */
    fun forget(c: Context, src: String) { val f = audio(c, src); f.delete(); meta(f).delete() }

    /** Another account, or the agreement withdrawn: every lesson goes, and downloads under way store nothing. */
    fun clear(c: Context) { generation++; dir(c).listFiles()?.forEach { it.delete() } }
}
