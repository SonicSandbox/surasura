package dev.surasura.piyo.play

import dev.surasura.piyo.pack.Item

/**
 * The second hint, shown after a miss and worked out on the phone: for a typed answer its shape (first character,
 * one ＿ per remaining character, its length), for a choice one wrong choice greyed out.
 */
object SecondHint {
    private const val GAP = "＿"

    /** The shape of the answer, from its kana-only form when there is one, else its shortest form. */
    fun shape(accepted: List<String>, parts: List<List<String>>): String {
        val fromParts = if (parts.isEmpty()) emptyList() else listOf(parts.joinToString("") { forms ->
            forms.firstOrNull { isKana(Answer.normalise(it)) } ?: forms.first()
        })
        val candidates = (accepted + fromParts).map(Answer::normalise).filter { it.isNotEmpty() }
        val form = candidates.filter(::isKana).minByOrNull(::length) ?: candidates.minByOrNull(::length) ?: return ""
        val n = length(form)
        if (n == 1) return "$GAP (1)"
        val first = String(Character.toChars(form.codePointAt(0)))
        return first + GAP.repeat(n - 1) + " ($n)"
    }

    /** A wrong choice not yet tried, to grey out; null unless another wrong one would still be left (greying the
     * last one would leave only the answer). */
    fun greyed(item: Item.Choice, chosen: List<Int>): Int? =
        item.choices.indices.filter { it != item.answer && it !in chosen }.takeIf { it.size >= 2 }?.first()

    private fun length(text: String) = text.codePointCount(0, text.length)

    /** Hiragana (katakana is hiragana once normalised) and the long-vowel mark. */
    private fun isKana(text: String) = text.isNotEmpty() && text.codePoints().allMatch { it in 0x3041..0x309F || it == 0x30FC }
}
