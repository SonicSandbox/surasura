package dev.surasura.piyo.tutor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class RepliesTest {
    @Test fun readsAVerdict() = assertEquals(Verdict("close", "En kana fel."),
        Replies.verdict("""{"verdict":"close","line":"En kana fel."}"""))

    @Test fun refusesAnUnknownVerdict() = assertNull(Replies.verdict("""{"verdict":"maybe","line":"?"}"""))

    @Test fun refusesSomethingElse() {
        assertNull(Replies.verdict("Sure! It's close."))
        assertNull(Replies.hint("""{"verdict":"close"}"""))
    }

    @Test fun readsAHint() = assertEquals("Den som leder ett barnhem.", Replies.hint("""{"hint":" Den som leder ett barnhem. "}"""))

    @Test fun anEmptyHintIsNoHint() = assertNull(Replies.hint("""{"hint":"  "}"""))
}
