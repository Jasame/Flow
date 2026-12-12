package cn.flowlang.app.audio

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SentencesTest {
    // the first three sentences of v5-travel-b1-street-food (us-f), as the server's timeline has them
    private val spans = listOf(Span(0.0, 4.779), Span(5.079, 8.364), Span(8.664, 10.093))

    @Test fun locateFollowsThePagesRule() {
        assertEquals(0, Sentences.locate(spans, 0.0))
        assertEquals(0, Sentences.locate(spans, 4.9))          // up to 0.25 s after the end
        assertEquals(1, Sentences.locate(spans, 5.06))         // from 0.02 s before the start
        assertEquals(2, Sentences.locate(spans, 10.3))
        assertEquals(-1, Sentences.locate(spans, 10.4))        // after the last one
        assertEquals(-1, Sentences.locate(spans, 5.05))        // between two sentences
    }

    @Test fun previousGoesBackToTheStartFirst() {
        assertEquals(1, Sentences.stepTarget(spans, 7.0, -1))  // 1.9 s into sentence 1: its start
        assertEquals(0, Sentences.stepTarget(spans, 5.5, -1))  // just started: the one before
        assertEquals(2, Sentences.stepTarget(spans, 5.5, 1))
        assertEquals(2, Sentences.stepTarget(spans, 9.0, 1))   // never past the last
        assertEquals(0, Sentences.stepTarget(spans, 0.5, -1))  // never before the first
    }

    @Test fun repeatsThenMovesOn() {
        assertEquals(0 to 1, Sentences.after(0, 1, 2))         // 复读 2: once more
        assertEquals(1 to 0, Sentences.after(0, 2, 2))         // then the next
        assertEquals(1 to 0, Sentences.after(0, 1, 1))         // no 复读
        assertEquals(0 to 7, Sentences.after(0, 7, 0))         // 0 = until stopped
    }

    @Test fun chaptersBecomeSpansAndTitles() {
        val a = org.json.JSONArray("""[{"kind":"intro","title":"开场","start":0,"end":4.5},{"kind":"words","title":"单词","start":4.5,"end":120},{"kind":"listen","start":120,"end":300}]""")
        val (spans, titles) = Sentences.chapters(a)!!
        assertEquals(listOf(Span(0.0, 4.5), Span(4.5, 120.0), Span(120.0, 300.0)), spans)
        assertEquals(listOf("开场", "单词", "第 3 段"), titles)
        // previous / next move by chapter: well into 单词 "previous" goes to its start, then to 开场
        assertEquals(1, Sentences.stepTarget(spans, 60.0, -1))
        assertEquals(0, Sentences.stepTarget(spans, 5.0, -1))
        assertEquals(2, Sentences.stepTarget(spans, 60.0, 1))
        assertEquals(2, Sentences.stepTarget(spans, 200.0, 1))
    }

    @Test fun badChaptersAreDropped() {
        val a = org.json.JSONArray("""[{"title":"a","start":10,"end":5},{"title":"b","start":-1,"end":3},{"title":"c","start":5,"end":9},{"title":"d","start":2,"end":4},{"title":"e"}]""")
        val (spans, titles) = Sentences.chapters(a)!!
        assertEquals(listOf(Span(5.0, 9.0)), spans)
        assertEquals(listOf("c"), titles)
        assertNull(Sentences.chapters(org.json.JSONArray("[]")))
        assertNull(Sentences.chapters(null))
    }

    @Test fun chaptersTouchSoNoTailAfterTheEnd() {
        val spans = listOf(Span(0.0, 100.0), Span(100.0, 200.0))
        // 0.1 s into the second chapter: it is the second one, and "next" goes on to nothing past it (stays)
        assertEquals(1, Sentences.locate(spans, 100.1, 0.0))
        assertEquals(0, Sentences.locate(spans, 100.1))  // sentences keep the 0.25 s tail
        assertEquals(1, Sentences.stepTarget(spans, 50.0, 1, 0.0))
        assertEquals(1, Sentences.stepTarget(spans, 100.1, 1, 0.0))
        assertEquals(0, Sentences.stepTarget(spans, 100.1, -1, 0.0))  // within 1.5 s of its start: back to the chapter before
    }
}
