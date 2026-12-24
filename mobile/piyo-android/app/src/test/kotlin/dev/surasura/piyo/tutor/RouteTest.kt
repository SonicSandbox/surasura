package dev.surasura.piyo.tutor

import dev.surasura.piyo.tutor.Way.KEY
import dev.surasura.piyo.tutor.Way.PC
import org.junit.Assert.assertEquals
import org.junit.Test

class RouteTest {
    @Test
    fun bothInOrder() {
        assertEquals(listOf(PC, KEY), Route.ways(viaPc = true, linked = true, withKey = true, hasKey = true))
        assertEquals(listOf(KEY), Route.ways(viaPc = true, linked = false, withKey = true, hasKey = true))
        assertEquals(listOf(KEY), Route.ways(viaPc = false, linked = true, withKey = true, hasKey = true))
    }

    /** The PC needs no other switch: the key's switch being off doesn't stop it. */
    @Test
    fun pcWithoutTheMasterSwitch() {
        assertEquals(listOf(PC), Route.ways(viaPc = true, linked = true, withKey = false, hasKey = true))
    }

    @Test
    fun keyNeedsItsSwitch() {
        assertEquals(emptyList<Way>(), Route.ways(viaPc = false, linked = true, withKey = false, hasKey = true))
        assertEquals(emptyList<Way>(), Route.ways(viaPc = false, linked = true, withKey = true, hasKey = false))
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
        assertEquals(PcAnswer.Failed(), PcReplies.read("judge", 503, """{"why":"busy"}"""))
        assertEquals(PcAnswer.Failed(), PcReplies.read("judge", 200, """{"verdict":"maybe","line":"x"}"""))
        assertEquals(PcAnswer.Failed(), PcReplies.read("why", 200, """{"text":"  "}"""))
        assertEquals(PcAnswer.Failed(), PcReplies.read("hint", 200, "not json"))
        assertEquals(PcAnswer.Failed(), PcReplies.read("why", 504, ""))
    }

    @Test
    fun aRefusalKeepsThePcsWords() {
        assertEquals(PcAnswer.Failed("Say \"it\" so"), PcReplies.read("why", 503, """{"error": "Say \"it\" so"}"""))
    }
}
