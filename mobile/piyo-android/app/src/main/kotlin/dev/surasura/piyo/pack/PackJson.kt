package dev.surasura.piyo.pack

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** pack.json as written (docs/formats.md); [PackReader] checks it and turns it into a [Pack]. */
@Serializable
internal data class PackJson(
    val format: String? = null,
    val id: String? = null,
    val language: String? = null,
    val title: String? = null,
    val made: String? = null,
    val date: String? = null,
    val learner: LearnerJson? = null,
    val rounds: List<RoundJson> = emptyList(),
)

@Serializable
internal data class LearnerJson(@SerialName("explain_in") val explainIn: String? = null, val level: String? = null)

@Serializable
internal data class SpeakerJson(val role: String? = null, val name: String? = null)

@Serializable
internal data class RoundJson(
    @SerialName("round_id") val roundId: String? = null,
    val kind: String? = null,
    val title: String? = null,
    val speaker: SpeakerJson? = null,
    val purpose: String? = null,
    val text: String? = null,
    @SerialName("text_audio") val textAudio: String? = null,
    val items: List<ItemJson> = emptyList(),
)

@Serializable
internal data class ItemJson(
    val type: String? = null,
    val word: String? = null,
    val hint: String? = null,
    val translation: String? = null,
    val pattern: String? = null,
    val rule: String? = null,
    val review: String? = null,
    val prompt: String? = null,
    val example: String? = null,
    @SerialName("prompt_audio") val promptAudio: String? = null,
    val choices: List<String>? = null,
    val answer: Int? = null,
    val explanation: String? = null,
    @SerialName("example_audio") val exampleAudio: String? = null,
    val line: String? = null,
    val accepted: List<String>? = null,
    val parts: List<List<String>>? = null,
    val audio: String? = null,
    val text: String? = null,
    val replies: List<ReplyJson>? = null,
)

@Serializable
internal data class ReplyJson(val text: String? = null, val audio: String? = null)
