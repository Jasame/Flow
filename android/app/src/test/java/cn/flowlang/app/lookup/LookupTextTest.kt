package cn.flowlang.app.lookup

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LookupTextTest {
    @Test fun aWordBecomesItsAddress() {
        assertEquals("/#/lookup/serendipity", LookupText.path("  serendipity \n"))
        assertEquals("/#/lookup/look%20up", LookupText.path("look up"))
    }

    @Test fun encodingIsTheSameAsTheSites() {
        // JavaScript: encodeURIComponent("don't (a/b)?#&=%+ 中é") === "don't%20(a%2Fb)%3F%23%26%3D%25%2B%20%E4%B8%AD%C3%A9"
        assertEquals("don't%20(a%2Fb)%3F%23%26%3D%25%2B%20%E4%B8%AD%C3%A9", LookupText.encode("don't (a/b)?#&=%+ 中é"))
        assertEquals("%F0%9F%98%80", LookupText.encode("😀"))
        assertEquals("-_.!~*'()", LookupText.encode("-_.!~*'()"))
    }

    @Test fun nothingToLookUp() {
        assertNull(LookupText.path(null))
        assertNull(LookupText.path("   \n\t　 "))
    }

    @Test fun cutAt200WholeCharacters() {
        assertEquals(200, LookupText.clean("a".repeat(500))!!.length)
        val emoji = "😀".repeat(250)  // two chars each
        val cut = LookupText.clean(emoji)!!
        assertEquals(200, cut.codePointCount(0, cut.length))
        assertEquals("😀", cut.takeLast(2))
        assertEquals("a".repeat(199), LookupText.clean("a".repeat(199) + " bbbb"))
    }
}
