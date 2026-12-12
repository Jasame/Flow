package cn.flowlang.app.rec

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PendingRecordingTest {
    @Test fun cancelDiscardsBothPermissionAndUnclaimedCut() {
        val pending = PendingRecording()
        pending.result = JSONObject().put("data", "old")
        val old = pending.begin()
        pending.cancel()
        val current = pending.begin()
        assertFalse(pending.stillWanted(old))
        assertTrue(pending.stillWanted(current))
        assertNull(pending.take())
        assertFalse(pending.stillWanted(current))
    }

    @Test fun backgroundInvalidatesPermissionButKeepsCutResult() {
        val pending = PendingRecording()
        val token = pending.begin()
        val clip = JSONObject().put("data", "cut")
        pending.result = clip
        pending.invalidateStart()
        assertFalse(pending.stillWanted(token))
        assertSame(clip, pending.take())
        assertNull(pending.take())
        assertTrue(pending.stillWanted(pending.begin()))
    }

    @Test fun normalStopKeepsTheResultExactlyOnce() {
        val pending = PendingRecording()
        val data = JSONObject().put("data", "current")
        pending.result = data
        assertSame(data, pending.take())
        assertNull(pending.take())
    }
}
