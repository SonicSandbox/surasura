package dev.surasura.piyo.tutor

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File

/**
 * The tutor's two ways, each with its own switch: [viaPc] asks the learner's own PC while linked (on unless turned
 * off; costs nothing), [withKey] asks Anthropic's API on their key (off unless turned on), with [model].
 */
data class Tutor(val viaPc: Boolean, val withKey: Boolean, val model: TutorModel)

class TutorSettings(private val file: File) {
    /** [on] is the single switch of the versions before the two: it meant the key, and the PC only along with it. */
    @Serializable
    private data class Saved(val viaPc: Boolean? = null, val withKey: Boolean? = null, val model: String? = null,
                             val on: Boolean? = null)

    private val json = Json { ignoreUnknownKeys = true }

    fun load(): Tutor {
        val saved = runCatching { json.decodeFromString(Saved.serializer(), file.readText()) }.getOrNull()
            ?: return Tutor(viaPc = true, withKey = false, TutorModel.DEFAULT)
        val older = saved.on != null && saved.withKey == null
        return Tutor(
            viaPc = saved.viaPc ?: !older,
            withKey = saved.withKey ?: (saved.on ?: false),
            model = TutorModel.entries.firstOrNull { it.id == saved.model } ?: TutorModel.DEFAULT,
        )
    }

    fun save(tutor: Tutor) =
        writeSafely(file, json.encodeToString(Saved.serializer(), Saved(tutor.viaPc, tutor.withKey, tutor.model.id)))
}

/** A pasted key without its spaces and line breaks; null when nothing like a key is left. */
fun cleanKey(pasted: String): String? = pasted.filterNot(Char::isWhitespace).takeIf { it.length >= 20 }
