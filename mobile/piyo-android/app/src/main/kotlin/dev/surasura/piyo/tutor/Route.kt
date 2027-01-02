package dev.surasura.piyo.tutor

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** Where a tutor question can go: the learner's own PC over the link, or Anthropic's API on their key. */
enum class Way { PC, KEY }

object Route {
    /** The ways to try, in order: the PC first while it is chosen and linked, then the key while chosen and kept. */
    fun ways(viaPc: Boolean, linked: Boolean, withKey: Boolean, hasKey: Boolean): List<Way> = buildList {
        if (viaPc && linked) add(Way.PC)
        if (withKey && hasKey) add(Way.KEY)
    }
}

/** What the PC said to a tutor question (docs/sync.md, `/v0/tutor`). */
sealed interface PcAnswer {
    data class Text(val text: String) : PcAnswer
    data class Judged(val verdict: Verdict) : PcAnswer
    data class Hint(val hint: String) : PcAnswer
    /** The PC didn't answer the connection: try the next way without a word. */
    data object Unreachable : PcAnswer
    /** The PC answered but couldn't help: say so, with its own words for [why], then try the next way. */
    data class Failed(val why: String? = null) : PcAnswer
}

object PcReplies {
    @Serializable
    private data class Body(val text: String? = null, val verdict: String? = null, val line: String? = null,
                            val hint: String? = null)

    private val json = Json { ignoreUnknownKeys = true }

    @Serializable
    private data class Refusal(val error: String? = null)

    /** The words the PC refused with, when it gave any. */
    fun error(body: String): String? =
        runCatching { json.decodeFromString(Refusal.serializer(), body) }.getOrNull()?.error?.trim()?.take(200)?.ifEmpty { null }

    /** The answer to a [helper] question from the PC's [status] and [body]. */
    fun read(helper: String, status: Int, body: String): PcAnswer {
        if (status != 200) return PcAnswer.Failed(error(body))
        val b = runCatching { json.decodeFromString(Body.serializer(), body) }.getOrNull() ?: return PcAnswer.Failed()
        return when (helper) {
            Helpers.JUDGE -> {
                val line = b.line?.trim().orEmpty()
                if (b.verdict in Replies.VERDICTS && line.isNotEmpty()) PcAnswer.Judged(Verdict(b.verdict!!, line))
                else PcAnswer.Failed()
            }
            Helpers.HINT -> b.hint?.trim()?.takeIf { it.isNotEmpty() }?.let { PcAnswer.Hint(it) } ?: PcAnswer.Failed()
            else -> b.text?.trim()?.takeIf { it.isNotEmpty() }?.let { PcAnswer.Text(it) } ?: PcAnswer.Failed()
        }
    }
}
