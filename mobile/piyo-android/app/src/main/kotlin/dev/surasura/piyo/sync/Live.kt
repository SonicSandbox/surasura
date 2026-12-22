package dev.surasura.piyo.sync

import kotlinx.serialization.Serializable
import java.io.File

/** One line of a live round from the PC (docs/sync.md, `/v0/live`): its text, and its voice when it has one. */
@Serializable
data class LiveMessage(val text: String, val audio: String? = null)

/** The PC's answer to a live turn; [ended] when the PC has closed and saved the round. */
@Serializable
data class LiveTurn(val session: String, val messages: List<LiveMessage> = emptyList(), val ended: Boolean = false)

/** Practice live through the PC: what the form offers, and how each kind is played. */
object Live {
    /** Which of [lines] is being read aloud: the last one saying [text]. */
    fun playing(lines: List<dev.surasura.piyo.record.ChatLineJson>, text: String?): Int? =
        text?.let { t -> lines.indexOfLast { it.text == t }.takeIf { it >= 0 } }

    enum class Way {
        /** Made right away as a one-round pack (it needs voices), then played like any pack. */
        NOW,
        /** Talked, turn by turn, with the learner's own Claude Code on the PC. */
        TALK,
    }

    /** The kinds the PC makes right away as a pack. */
    val MADE_NOW = setOf("dictation", "listening", "passage", "reading")

    /** The form's kinds, in its order ("story" is sent as reading). */
    val KINDS = listOf("story", "chat", "quiz", "produce", "recognize", "cloze", "write", "workout", "review",
        "dictation", "listening", "passage")

    val SOURCES = listOf("known", "today", "struggling", "soon", "top", "mix")

    val ROLES = listOf("friend", "coworker", "boss", "customer", "senpai", "kohai", "shopkeeper", "teacher", "child")

    /** The kind as the PC names it. */
    fun sent(kind: String): String = if (kind == "story") "reading" else kind

    fun wayOf(kind: String): Way = if (sent(kind) in MADE_NOW) Way.NOW else Way.TALK

    /** A chat takes a role; the other kinds don't. */
    fun hasRole(kind: String): Boolean = kind == "chat"
}

/** The message the PC never answered: put back in the field, and sent again as the same one ([id]). */
data class Unsent(val text: String, val id: String) {
    companion object {
        /** What sending [text] is: [last] again when the learner left it as it was, else a new message. */
        fun of(text: String, last: Unsent?, newId: () -> String): Unsent = last?.takeIf { it.text == text } ?: Unsent(text, newId())
    }
}

/** The fetched voices of live rounds under [root], a folder for each round, so closing one never touches the next. */
class LiveVoices(private val root: File) {
    private var rounds = 0

    /** A new round's folder; the first one clears what an earlier run of the app left. */
    fun open(): File {
        if (rounds == 0) root.deleteRecursively()
        rounds++
        return File(root, "$rounds").apply { mkdirs() }
    }

    fun close(round: File) {
        round.deleteRecursively()
    }
}
