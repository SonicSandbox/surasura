package dev.surasura.piyo.sync

import dev.surasura.piyo.tutor.Ask
import dev.surasura.piyo.tutor.PcAnswer
import org.junit.Assert.assertEquals
import org.junit.Test
import java.net.ServerSocket

class TutorOverLinkTest {
    @Test
    fun aPcThatDoesNotAnswerIsUnreachable() {
        val port = ServerSocket(0).use { it.localPort }          // free now, so nothing listens there
        val answer = SyncClient("127.0.0.1", port, "BLG6TR3AE3SZMOMN")
            .tutor("token", "why", "ja", "claude-sonnet-5-5", Ask("system", "context", "why?"))
        assertEquals(PcAnswer.Unreachable, answer)
    }
}
