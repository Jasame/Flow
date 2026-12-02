package cn.flowlang.app.audio

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class LessonStoreTest {
    @Test fun aLessonHasItsOwnFileName() {
        val a = LessonStore.name("https://flow.jasa.hk/audio/listen/a.m4a")
        assertEquals(32, a.length)
        assertEquals(a, LessonStore.name("https://flow.jasa.hk/audio/listen/a.m4a"))
        assertNotEquals(a, LessonStore.name("https://flow.jasa.hk/audio/listen/b.m4a"))
        assertTrue(a.all { it in '0'..'9' || it in 'a'..'f' })
    }

    @Test fun expiry() {
        assertTrue(LessonStore.expired(1_000, 1_000_000))
        assertTrue(LessonStore.expired(1_000, 1_000_001))
        assertFalse(LessonStore.expired(1_001, 1_000_000))
    }

    @Test fun expiredGoFirstThenOnlyTheNewestThreeStay() {
        val now = 1_000_000L
        val kept = mapOf("old" to 500L, "a" to 2_000L, "b" to 3_000L, "c" to 4_000L, "d" to 5_000L)
        assertEquals(setOf("old", "a"), LessonStore.drop(kept, now))
        assertEquals(emptySet<String>(), LessonStore.drop(mapOf("a" to 2_000L, "b" to 3_000L), now))
    }
}
