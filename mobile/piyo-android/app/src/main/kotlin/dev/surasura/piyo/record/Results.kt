package dev.surasura.piyo.record

import dev.surasura.piyo.play.AttemptResult
import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/** The results file (docs/formats.md): every round finished on this phone, each once. */
@OptIn(ExperimentalSerializationApi::class)
@Serializable
data class ResultsFile(
    @EncodeDefault(EncodeDefault.Mode.ALWAYS) val format: String = FORMAT,
    @SerialName("device_id") val deviceId: String,
    val written: String,
    @EncodeDefault(EncodeDefault.Mode.ALWAYS) val rounds: List<PhoneRound> = emptyList(),
) {
    companion object {
        const val FORMAT = "piyo-results/0"
    }
}

@Serializable
data class PhoneRound(
    val id: String,
    @SerialName("pack_id") val packId: String,
    @SerialName("from_round") val fromRound: String,
    val language: String,
    val kind: String,
    val started: String,
    val ended: String,
    val results: List<ResultJson>,
    /** A scene round's lines said out loud, with their tries: no results, nothing graded. Left out when empty. */
    val spoken: List<SpokenJson> = emptyList(),
    /** A replay or an unfinished play kept only for what the tutor and the learner wrote: no results, no scores. */
    val practice: Boolean = false,
    /** What the online tutor said, per item; provisional until the PC checks it again. Left out when empty. */
    val ai: List<AiNoteJson> = emptyList(),
    /** A scene's typed chat after its last line; the PC checks every line. Left out when empty. */
    val chat: List<ChatLineJson> = emptyList(),
)

@Serializable
data class SpokenJson(val word: String, val tries: Int)

/** One answer from the tutor: [helper] is why, judge or hint; [verdict] (judge only) is also_right, close or wrong. */
@Serializable
data class AiNoteJson(
    val word: String,
    val helper: String,
    val model: String,
    val asked: String,
    val reply: String,
    val verdict: String? = null,
    /** "pc" when the learner's own PC answered and Piyo checked it there; absent for the learner's key. */
    val via: String? = null,
)

/** One line of a scene's chat: [who] is learner or character; [correction] is the tutor's, under a learner line. */
@Serializable
data class ChatLineJson(val who: String, val text: String, val correction: String? = null, val via: String? = null)

/** `surasura_save_round`'s fields, and [by], [answer] and [at], which only the phone has; the labels only when the item has them. */
@OptIn(ExperimentalSerializationApi::class)
@Serializable
data class ResultJson(
    val word: String,
    @EncodeDefault(EncodeDefault.Mode.ALWAYS) val ok: Boolean,
    @EncodeDefault(EncodeDefault.Mode.ALWAYS) val attempt: Int,
    val pattern: String? = null,
    val rule: String? = null,
    val review: String? = null,
    /** What the learner answered, on a miss: the PC shows it with the miss. */
    val note: String? = null,
    /** Who judged it, when not the accepted forms: tutor or self. */
    val by: String? = null,
    /** What was typed, for an answer the tutor or the learner judged. */
    val answer: String? = null,
    /** When it was answered, in the phone's own time like the round's [PhoneRound.ended]. */
    val at: String? = null,
) {
    companion object {
        const val NOTE_CHARS = 200

        fun of(result: AttemptResult) = ResultJson(result.word, result.ok, result.attempt, result.labels.pattern,
            result.labels.rule, result.labels.review, result.missed?.trim()?.take(NOTE_CHARS)?.ifEmpty { null },
            result.by.takeIf { it != AttemptResult.MATCH }, result.answer?.trim()?.take(NOTE_CHARS)?.ifEmpty { null },
            result.at)
    }
}

/**
 * The results file in the app's storage. A pack round counts once: its first finished play. The file is written
 * whole to a temporary file, synced, then renamed over the old one, so a crash never leaves half a file.
 */
class ResultsStore(private val file: File, private val deviceId: () -> String) {
    private val json = Json { prettyPrint = true; explicitNulls = false; ignoreUnknownKeys = true }

    @Synchronized
    fun load(): ResultsFile? {
        if (!file.isFile) return null
        return json.decodeFromString(ResultsFile.serializer(), file.readText())
    }

    /** Whether a round of [packId] was already finished here (so another play is practice only). */
    fun played(packId: String, fromRound: String): Boolean =
        load()?.rounds?.any { !it.practice && it.packId == packId && it.fromRound == fromRound } == true

    /** The rounds of [packId] already finished here; a practice entry never counts. */
    fun playedRounds(packId: String?): Set<String> =
        load()?.rounds.orEmpty().filter { !it.practice && it.packId == packId }.map { it.fromRound }.toSet()

    /** Keeps [round] unless its pack round is already kept. -> true when it was added. */
    @Synchronized
    fun add(round: PhoneRound, now: String): Boolean {
        val old = load()
        if (!round.practice && old?.rounds?.any { !it.practice && it.packId == round.packId && it.fromRound == round.fromRound } == true) return false
        val next = ResultsFile(deviceId = old?.deviceId ?: deviceId(), written = now, rounds = (old?.rounds ?: emptyList()) + round)
        write(json.encodeToString(ResultsFile.serializer(), next))
        return true
    }

    private fun write(text: String) {
        file.parentFile?.mkdirs()
        val tmp = File(file.path + ".tmp")
        FileOutputStream(tmp).use { out ->
            out.write(text.toByteArray(Charsets.UTF_8))
            out.flush()
            out.fd.sync()
        }
        try {
            Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
        } catch (e: IOException) {
            tmp.delete()
            throw e
        }
    }
}
