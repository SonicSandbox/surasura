package dev.surasura.piyo.pack

import kotlinx.serialization.Serializable

/** A pack as the phone plays it: read and checked by [PackReader] (docs/formats.md). */
data class Pack(
    val id: String,
    val language: String,
    val title: String?,
    val made: String,
    val rounds: List<Round>,
    /** Who the pack was made for, as far as the online tutor needs it; null in packs made without it. */
    val learner: Learner? = null,
    /** The day the pack is for (YYYY-MM-DD), when it was prepared for one; null for a pack made by hand. */
    val date: String? = null,
)

/** The explain-in language (a language code) and the level in the learner's own Surasura terms. */
data class Learner(val explainIn: String?, val level: String?)

data class Speaker(val role: String, val name: String?)

data class Round(
    val roundId: String,
    val kind: String,
    val title: String,
    val speaker: Speaker?,
    val purpose: String?,
    val items: List<Item>,
    /** A story or passage read before the items (a reading round's), and its audio. */
    val text: String? = null,
    val textAudio: String? = null,
)

/** What every item carries back into its results. */
@Serializable
data class Labels(val pattern: String? = null, val rule: String? = null, val review: String? = null)

sealed interface Item {
    val word: String
    val hint: String?
    val translation: String?
    val labels: Labels

    data class Choice(
        override val word: String,
        val prompt: String,
        val promptAudio: String?,
        val choices: List<String>,
        val answer: Int,
        val explanation: String?,
        val exampleAudio: String?,
        override val hint: String?,
        override val translation: String?,
        override val labels: Labels,
    ) : Item

    data class Cloze(
        override val word: String,
        /** The line with the blank written `{}`, once. */
        val line: String,
        val accepted: List<String>,
        /** The blank's words, each as its forms (written, reading): any mix passes (docs/formats.md, Grading). */
        val parts: List<List<String>>,
        val audio: String?,
        override val hint: String?,
        override val translation: String?,
        override val labels: Labels,
    ) : Item {
        /** The blank as the line writes it: the first accepted form, else each part's first form. */
        val answer: String get() = accepted.firstOrNull() ?: parts.joinToString("") { it.first() }
        val before: String get() = line.substringBefore(BLANK)
        val after: String get() = line.substringAfter(BLANK)
    }

    data class Dictation(
        override val word: String,
        val audio: String,
        val text: String,
        val accepted: List<String>,
        val parts: List<List<String>>,
        override val hint: String?,
        override val translation: String?,
        override val labels: Labels,
    ) : Item

    /**
     * A character's line, answered out loud: the learner says their reply, then hears how the character's people
     * would say it. Nothing is recorded or graded; [prompt] says what to answer, [hint] helps when tried again.
     */
    data class Scene(
        override val word: String,
        val line: String,
        val audio: String,
        val prompt: String?,
        val replies: List<Reply>,
        override val hint: String?,
        override val translation: String?,
        override val labels: Labels,
    ) : Item

    /** A word heard and seen in its line, nothing to answer: only in the rounds the phone makes itself, never in a pack. */
    data class Look(
        override val word: String,
        val text: String,
        val audio: String?,
        val reading: String?,
        override val hint: String?,
        override val translation: String?,
        override val labels: Labels,
    ) : Item

    data class Reply(val text: String, val audio: String)

    /**
     * A typed answer with no one right form (a translation, a sentence with the word): the tutor judges it, or, when
     * no tutor answers, the learner marks it against [example].
     */
    data class Free(
        override val word: String,
        val prompt: String,
        val example: String,
        val audio: String?,
        override val hint: String?,
        override val translation: String?,
        override val labels: Labels,
    ) : Item

    companion object {
        const val BLANK = "{}"
    }
}

/** The kinds the phone plays (Piyo's own names on the PC). */
val PLAYABLE_KINDS = setOf("quiz", "recognize", "cloze", "review", "dictation", "reading", "passage", "scene", "produce", "write")
