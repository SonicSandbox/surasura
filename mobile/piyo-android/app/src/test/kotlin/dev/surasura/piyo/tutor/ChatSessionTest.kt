package dev.surasura.piyo.tutor

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatSessionTest {
    @Test fun tenLearnerLinesThenNoMore() {
        val chat = ChatSession()
        repeat(10) { assertTrue(chat.learner("line $it")); chat.character("ok", null) }
        assertFalse(chat.canSend())
        assertFalse(chat.learner("one more"))
        assertEquals(10, chat.learnerLines)
    }

    @Test fun theTenthReplyIsTheGoodbye() {
        val chat = ChatSession()
        repeat(9) { chat.learner("line $it"); chat.character("ok", null) }
        assertFalse(chat.last)
        chat.learner("the tenth")
        assertTrue(chat.last)
    }

    @Test fun blankLinesAreNotSent() {
        val chat = ChatSession()
        assertFalse(chat.learner("  \n "))
        assertEquals(0, chat.lines.size)
    }

    @Test fun aCorrectionIsSplitFromTheLine() {
        assertEquals("いいね！" to "好ましいよ", ChatSession.split("いいね！\n訂正: 好ましいよ", "訂正:"))
        assertEquals("好啊！" to "我也喜欢", ChatSession.split("好啊！\n更正：我也喜欢", "更正:"))
        val plain = ChatSession.split("いいね！", "訂正:")
        assertEquals("いいね！", plain.first)
        assertNull(plain.second)
    }

    @Test fun linesKeepWhoSaidThem() {
        val chat = ChatSession()
        chat.learner("真面目なところが好ましいだよ")
        chat.character("いいね！", "好ましいよ")
        assertEquals(listOf("learner", "character"), chat.lines.map { it.who })
        assertEquals("好ましいよ", chat.lines[1].correction)
    }
}
