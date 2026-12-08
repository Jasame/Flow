package cn.flowlang.app.lookup

/**
 * What the phone hands over for 查词 (a selection, or something shared), made into the page's address #/lookup/<…>.
 * Only trimmed and cut here: whether it is a word, a phrase or a passage is for the page (51-lookup.js), so that every
 * platform behaves the same.
 */
object LookupText {
    const val MAX = 200

    /** Trimmed, at most [MAX] characters (whole ones: an emoji or a rare letter is never cut in two); null if nothing is left. */
    fun clean(raw: CharSequence?): String? {
        val s = raw?.toString()?.trim { it.isWhitespace() || it == ' ' || it == '　' }.orEmpty()
        if (s.isEmpty()) return null
        if (s.codePointCount(0, s.length) <= MAX) return s
        return s.substring(0, s.offsetByCodePoints(0, MAX)).trim()
    }

    /** As JavaScript's encodeURIComponent: UTF-8, everything but A–Z a–z 0–9 and - _ . ! ~ * ' ( ) as %XX. */
    fun encode(s: String): String = buildString {
        for (b in s.toByteArray(Charsets.UTF_8)) {
            val c = (b.toInt() and 0xFF).toChar()
            if (c in 'A'..'Z' || c in 'a'..'z' || c in '0'..'9' || c in "-_.!~*'()") append(c)
            else append('%').append("%02X".format(b.toInt() and 0xFF))
        }
    }

    /** The path in the site for [raw], or null when there is nothing to look up. */
    fun path(raw: CharSequence?): String? = clean(raw)?.let { "/#/lookup/" + encode(it) }
}
