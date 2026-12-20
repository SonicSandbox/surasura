package dev.surasura.piyo.tutor

import dev.surasura.piyo.record.ChatLineJson

/** A typed chat with a scene's character after its last line: [limit] learner lines, the reply to the last says goodbye. */
class ChatSession(val limit: Int = 10) {
    private val _lines = mutableListOf<ChatLineJson>()
    val lines: List<ChatLineJson> get() = _lines.toList()
    val learnerLines: Int get() = _lines.count { it.who == LEARNER }

    fun canSend(): Boolean = learnerLines < limit

    /** The learner's line; false when blank or past the limit. */
    fun learner(text: String): Boolean {
        val line = text.trim()
        if (line.isEmpty() || !canSend()) return false
        _lines += ChatLineJson(LEARNER, line)
        return true
    }

    /** The character's reply; [via] "pc" when the learner's own PC wrote and checked it. */
    fun character(text: String, correction: String?, via: String? = null) {
        _lines += ChatLineJson(CHARACTER, text, correction, via)
    }

    /** The next reply is the goodbye: the learner has used every line. */
    val last: Boolean get() = !canSend()

    companion object {
        const val LEARNER = "learner"
        const val CHARACTER = "character"

        /** A reply as the character's line and the correction after [mark] on a line of its own (full-width colon too). */
        fun split(reply: String, mark: String): Pair<String, String?> {
            val bare = mark.trimEnd(':', '：')
            val at = Regex("""(?m)^\s*""" + Regex.escape(bare) + """\s*[:：]""").find(reply)
                ?: return reply.trim() to null
            val correction = reply.substring(at.range.last + 1).trim().ifEmpty { null }
            return reply.substring(0, at.range.first).trim() to correction
        }
    }
}
