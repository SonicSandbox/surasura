package dev.surasura.piyo.tutor

import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.play.Answer

/**
 * A new hint must not give the answer away: after the grader's own normalisation (so katakana, full-width letters and
 * spaces don't hide it) it may not hold the answer or any form the item accepts, written or read.
 */
object HintGuard {
    fun allowed(hint: String, item: Item): Boolean {
        val mine = Answer.normalise(hint)
        return forms(item).map(Answer::normalise).filter { it.isNotEmpty() }.none { mine.contains(it) }
    }

    private fun forms(item: Item): List<String> = listOf(item.word) + when (item) {
        is Item.Choice -> listOf(item.choices[item.answer])
        is Item.Cloze -> listOf(item.answer) + item.accepted + item.parts.flatten()
        is Item.Dictation -> listOf(item.text) + item.accepted + item.parts.flatten()
        is Item.Scene -> item.replies.map { it.text }
        is Item.Free -> listOf(item.example)
        is Item.Look -> listOf(item.text)
    }
}
