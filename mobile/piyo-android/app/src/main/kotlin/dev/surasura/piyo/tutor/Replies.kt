package dev.surasura.piyo.tutor

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/** The tutor's verdict on an answer the grader called wrong: also_right, close or wrong, with one line why. */
data class Verdict(val verdict: String, val line: String)

/** Reads the tutor's structured replies; anything else is no reply. */
object Replies {
    val VERDICTS = setOf("also_right", "close", "wrong")

    @Serializable private data class VerdictJson(val verdict: String? = null, val line: String? = null)
    @Serializable private data class HintJson(val hint: String? = null)

    private val json = Json { ignoreUnknownKeys = true }

    fun verdict(text: String): Verdict? = runCatching { json.decodeFromString(VerdictJson.serializer(), text) }.getOrNull()
        ?.takeIf { it.verdict in VERDICTS && !it.line.isNullOrBlank() }
        ?.let { Verdict(it.verdict!!, it.line!!.trim()) }

    fun hint(text: String): String? = runCatching { json.decodeFromString(HintJson.serializer(), text) }.getOrNull()
        ?.hint?.trim()?.takeIf { it.isNotEmpty() }
}
