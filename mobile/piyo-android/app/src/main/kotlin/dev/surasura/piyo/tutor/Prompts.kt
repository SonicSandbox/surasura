package dev.surasura.piyo.tutor

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round
import dev.surasura.piyo.record.ChatLineJson

/** One request: [system] and [context] come first and can be cached; [user] is what changes. */
data class Ask(val system: String, val context: String, val user: String)

/**
 * What the tutor is asked. Each request carries only the item (or the scene), what the learner wrote and who the
 * learner is (the explain-in language and the level from the pack): never Anki, the library or other rounds.
 */
object Prompts {
    fun why(pack: Pack, round: Round, item: Item, typed: String?): Ask = Ask(
        teacher(pack, "Explain in at most three sentences why the right answer is right and, if the learner's answer is " +
            "wrong, what is wrong with it."),
        exercise(round, item, readings = true),
        if (typed.isNullOrBlank()) "Why is the right answer right?" else "The learner answered: $typed\nWhy was that wrong?",
    )

    fun judge(pack: Pack, round: Round, item: Item, typed: String): Ask = Ask(
        teacher(pack, "The app's grader, which has no dictionary, called the learner's answer wrong. Decide whether it is " +
            "also right (a correct alternative in this line), close (a small slip, such as one wrong kana) or wrong. " +
            "Reply with JSON only: {\"verdict\": \"also_right\" | \"close\" | \"wrong\", \"line\": one short sentence " +
            "saying why}."),
        exercise(round, item, readings = true),
        "The learner answered: $typed",
    )

    /** A free answer (a translation, a sentence with the word): right, close or wrong, against the task itself. */
    fun judgeFree(pack: Pack, round: Round, item: Item.Free, typed: String): Ask = Ask(
        teacher(pack, "Judge the learner's free answer to this task. It has no one right form: the model answer is " +
            "one way to do it. Say also_right when it does what the task asks, in natural language (a faithful " +
            "translation, or a correct sentence that uses the word as asked); close for a small slip; wrong otherwise. " +
            "Reply with JSON only: {\"verdict\": \"also_right\" | \"close\" | \"wrong\", \"line\": one short " +
            "sentence saying why}."),
        exercise(round, item, readings = true),
        "The learner answered: $typed",
    )

    fun hint(pack: Pack, round: Round, item: Item): Ask = Ask(
        teacher(pack, "Write one new hint, one short sentence of at most 15 words, that helps the learner find the answer by its meaning. Never write " +
            "the answer, its reading or any of its kanji, and no ${language(pack)} at all. Reply with JSON only: " +
            "{\"hint\": the hint}."),
        exercise(round, item, readings = false),
        "The old hint didn't help. Give a new one.",
    )

    fun chat(pack: Pack, round: Round, lines: List<ChatLineJson>, last: Boolean): Ask {
        val name = round.speaker?.name ?: round.speaker?.role ?: "a friend"
        val role = round.speaker?.role ?: "friend"
        val system = "You are $name, the learner's $role, in a short practice chat in ${language(pack)}. Speak casual " +
            "${language(pack)}, one or two short sentences a time, with simple words, and stay in character. " +
            "No romaji, no translations. If the learner's last line has a real mistake, add a new line after yours " +
            "that starts with ${correctionMark(pack)} and gives the corrected line, nothing more; otherwise add nothing." +
            levelLine(pack)
        val context = buildString {
            append("The scene: ").append(round.title)
            round.purpose?.let { append(". The learner's aim: ").append(it) }
            append("\nThe scene so far, your lines:\n")
            round.items.filterIsInstance<Item.Scene>().forEach { append("- ").append(it.line).append('\n') }
            append("Words the learner is practising: ").append(round.items.joinToString("、") { it.word })
        }
        val user = buildString {
            append("The chat so far:\n")
            lines.forEach { append(if (it.who == "learner") "Learner: " else "$name: ").append(it.text).append('\n') }
            append(if (last) "Reply as $name, and say goodbye: this is the last line of the chat."
            else "Reply as $name.")
        }
        return Ask(system, context, user)
    }

    /** The mark that starts a correction line in a chat reply (split off by [ChatSession]). */
    fun correctionMark(pack: Pack): String = if (pack.language == "zh") "更正:" else "訂正:"

    private fun teacher(pack: Pack, task: String) =
        "You are a careful teacher of ${language(pack)}. Answer in ${explainIn(pack)}. $task " +
            "Never write romaji. Be sure of the grammar before you explain it; if unsure, say so." + levelLine(pack)

    private fun levelLine(pack: Pack) = pack.learner?.level?.let { " The learner's level: $it." } ?: ""

    private fun language(pack: Pack) = if (pack.language == "zh") "Chinese" else "Japanese"

    private fun explainIn(pack: Pack) = when (val code = pack.learner?.explainIn?.lowercase()) {
        null, "en" -> "English"
        "sv" -> "Swedish"
        "de" -> "German"
        "fr" -> "French"
        "es" -> "Spanish"
        "ja" -> "Japanese"
        "zh" -> "Chinese"
        else -> code
    }

    private fun exercise(round: Round, item: Item, readings: Boolean): String = buildString {
        append("Round: ").append(round.title).append('\n')
        when (item) {
            is Item.Choice -> {
                append("A choice. Prompt: ").append(item.prompt).append('\n')
                item.choices.forEachIndexed { i, c -> append("${i + 1}. ").append(c).append('\n') }
                append("Right answer: ").append(item.choices[item.answer]).append('\n')
                item.explanation?.let { append("Explanation: ").append(it).append('\n') }
            }
            is Item.Cloze -> {
                append("Fill in the blank ＿＿: ").append(item.before).append("＿＿").append(item.after).append('\n')
                append("Right answer: ").append(item.answer).append('\n')
                if (readings) forms(item.accepted, item.parts)?.let { append("Accepted forms: ").append(it).append('\n') }
            }
            is Item.Dictation -> {
                append("Dictation: the learner heard and typed this line: ").append(item.text).append('\n')
                if (readings) forms(item.accepted, item.parts)?.let { append("Accepted forms: ").append(it).append('\n') }
            }
            is Item.Scene -> {
                append("A character says: ").append(item.line).append('\n')
                item.prompt?.let { append("The learner should answer: ").append(it).append('\n') }
            }
            is Item.Look -> append("A line to look at: ").append(item.text).append('\n')
            is Item.Free -> {
                round.text?.let { append("The text the learner read: ").append(it).append('\n') }
                append("A free answer. Task: ").append(item.prompt).append('\n')
                append("A model answer: ").append(item.example).append('\n')
            }
        }
        item.hint?.let { append("The hint shown: ").append(it).append('\n') }
        item.translation?.let { append("Translation: ").append(it).append('\n') }
    }

    private fun forms(accepted: List<String>, parts: List<List<String>>): String? =
        (accepted + parts.map { it.joinToString(" / ") }).takeIf { it.isNotEmpty() }?.joinToString("; ")
}
