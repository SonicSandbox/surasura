package dev.surasura.piyo.tutor

import dev.surasura.piyo.tutor.Way.KEY
import dev.surasura.piyo.tutor.Way.PC
import org.junit.Assert.assertEquals
import org.junit.Test

class RouteTest {
    @Test
    fun pcFirstThenTheKey() {
        assertEquals(listOf(PC, KEY), Route.ways(on = true, viaPc = true, linked = true, hasKey = true))
        assertEquals(listOf(KEY), Route.ways(on = true, viaPc = true, linked = false, hasKey = true))
        assertEquals(listOf(PC), Route.ways(on = true, viaPc = true, linked = true, hasKey = false))
        assertEquals(listOf(KEY), Route.ways(on = true, viaPc = false, linked = true, hasKey = true))
        assertEquals(emptyList<Way>(), Route.ways(on = false, viaPc = true, linked = true, hasKey = true))
    }

    @Test
    fun thePcsAnswersAreRead() {
        assertEquals(PcAnswer.Judged(Verdict("close", "x")),
            PcReplies.read("judge", 200, """{"verdict":"close","line":"x","checked":true}"""))
        assertEquals(PcAnswer.Hint("Ett fordon."), PcReplies.read("hint", 200, """{"hint":"Ett fordon.","checked":true}"""))
        assertEquals(PcAnswer.Text("うん！"), PcReplies.read("chat", 200, """{"text":"うん！","checked":true}"""))
    }

    @Test
    fun anythingElseFromThePcHasFailed() {
        assertEquals(PcAnswer.Failed, PcReplies.read("judge", 503, """{"why":"busy"}"""))
        assertEquals(PcAnswer.Failed, PcReplies.read("judge", 200, """{"verdict":"maybe","line":"x"}"""))
        assertEquals(PcAnswer.Failed, PcReplies.read("why", 200, """{"text":"  "}"""))
        assertEquals(PcAnswer.Failed, PcReplies.read("hint", 200, "not json"))
        assertEquals(PcAnswer.Failed, PcReplies.read("why", 504, ""))
    }
}
