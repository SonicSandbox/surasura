package dev.surasura.piyo.play

import java.text.Normalizer

/** Typed answers, checked with no dictionary: against the forms the PC accepts (docs/formats.md, Grading). */
object Answer {
    /** NFKC, Latin letters lowercased, spaces and punctuation dropped. */
    fun normalise(text: String): String {
        val nfkc = Normalizer.normalize(text, Normalizer.Form.NFKC)
        val out = StringBuilder(nfkc.length)
        var i = 0
        while (i < nfkc.length) {
            val cp = nfkc.codePointAt(i)
            i += Character.charCount(cp)
            if (Character.isWhitespace(cp) || Character.isSpaceChar(cp) || isPunctuation(cp)) continue
            out.appendCodePoint(if (cp < 0x250) Character.toLowerCase(cp) else cp)
        }
        return out.toString()
    }

    fun matches(typed: String, accepted: List<String>): Boolean {
        val mine = normalise(typed)
        return mine.isNotEmpty() && accepted.any { normalise(it) == mine }
    }

    private fun isPunctuation(cp: Int): Boolean = when (Character.getType(cp).toByte()) {
        Character.CONNECTOR_PUNCTUATION, Character.DASH_PUNCTUATION, Character.START_PUNCTUATION,
        Character.END_PUNCTUATION, Character.INITIAL_QUOTE_PUNCTUATION, Character.FINAL_QUOTE_PUNCTUATION,
        Character.OTHER_PUNCTUATION -> true
        else -> false
    }

    /** One piece of a dictation's line, compared with what the learner typed. */
    data class Piece(val text: String, val kind: Kind)
    enum class Kind { SAME, MISSED, EXTRA }

    /**
     * The line against what was typed, character by character (a longest common subsequence): SAME where they agree,
     * MISSED for the line's characters the learner left out or got wrong, EXTRA for theirs that aren't in the line.
     * Spaces and punctuation are compared too, as written.
     */
    fun diff(line: String, typed: String): List<Piece> {
        val a = line.codePoints().toArray()
        val b = typed.codePoints().toArray()
        val lcs = Array(a.size + 1) { IntArray(b.size + 1) }
        for (i in a.indices.reversed()) for (j in b.indices.reversed()) {
            lcs[i][j] = if (a[i] == b[j]) lcs[i + 1][j + 1] + 1 else maxOf(lcs[i + 1][j], lcs[i][j + 1])
        }
        val pieces = mutableListOf<Piece>()
        fun add(cp: Int, kind: Kind) {
            val s = String(Character.toChars(cp))
            val last = pieces.lastOrNull()
            if (last?.kind == kind) pieces[pieces.lastIndex] = Piece(last.text + s, kind) else pieces += Piece(s, kind)
        }
        var i = 0
        var j = 0
        while (i < a.size || j < b.size) {
            when {
                i < a.size && j < b.size && a[i] == b[j] -> { add(a[i], Kind.SAME); i++; j++ }
                j < b.size && (i == a.size || lcs[i][j + 1] >= lcs[i + 1][j]) -> { add(b[j], Kind.EXTRA); j++ }
                else -> { add(a[i], Kind.MISSED); i++ }
            }
        }
        return pieces
    }
}
