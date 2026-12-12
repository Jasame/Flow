package cn.flowlang.app.notify

import org.junit.Assert.*
import org.junit.Test

class ReminderRequestsTest {
    @Test fun withdrawingAndAgreeingAgainCannotRestoreOldCounts() {
        val requests = ReminderRequests()
        val vocab = requests.begin()
        assertTrue(requests.current(vocab, agreed = true))
        assertFalse(requests.current(vocab, agreed = false))
        requests.invalidate()
        assertFalse(requests.current(vocab, agreed = true))
        val walk = requests.begin()
        val next = requests.begin()
        assertFalse(requests.current(walk, agreed = true))
        assertTrue(requests.current(next, agreed = true))
    }
}
