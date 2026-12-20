package dev.surasura.piyo.tutor

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File

/** Whether the online tutor is on, and with which model. Off unless the learner turns it on. */
data class Tutor(val on: Boolean, val model: TutorModel)

class TutorSettings(private val file: File) {
    @Serializable
    private data class Saved(val on: Boolean = false, val model: String? = null)

    private val json = Json { ignoreUnknownKeys = true }

    fun load(): Tutor {
        val saved = runCatching { json.decodeFromString(Saved.serializer(), file.readText()) }.getOrNull()
            ?: return Tutor(false, TutorModel.DEFAULT)
        return Tutor(saved.on, TutorModel.entries.firstOrNull { it.id == saved.model } ?: TutorModel.DEFAULT)
    }

    fun save(tutor: Tutor) = writeSafely(file, json.encodeToString(Saved.serializer(), Saved(tutor.on, tutor.model.id)))
}

/** A pasted key without its spaces and line breaks; null when nothing like a key is left. */
fun cleanKey(pasted: String): String? = pasted.filterNot(Char::isWhitespace).takeIf { it.length >= 20 }
