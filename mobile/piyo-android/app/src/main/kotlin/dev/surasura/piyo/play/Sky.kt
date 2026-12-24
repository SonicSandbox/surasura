package dev.surasura.piyo.play

import dev.surasura.piyo.pack.DayWords
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.record.Extra
import dev.surasura.piyo.record.Halfway
import dev.surasura.piyo.record.PhoneRound
import kotlin.math.ceil
import kotlin.math.hypot
import kotlin.math.roundToInt
import kotlin.math.sqrt
import kotlin.random.Random

/**
 * A new word of the day as a star. [kinds] are the kinds of round it was right first time in; [named] says whether its
 * word may show without giving a round's answer away. [x] and [y] are its place, 0 to 1 across the sky.
 */
data class Star(val word: String, val reading: String?, val hint: String?, val kinds: List<String>, val named: Boolean,
                val x: Float, val y: Float, /** The ways it was right first time in bonus rounds. */ val extra: List<String> = emptyList()) {
    val level: Int get() = (kinds + extra).distinct().size.coerceAtMost(FULL)
    val lit: Boolean get() = kinds.isNotEmpty() || extra.isNotEmpty()

    companion object {
        const val FULL = 3
    }
}

/** The day's words as a constellation. Pure: the same day and results are always the same sky. */
object Sky {
    /** Up to this many words the names stand under the stars; with more a tap shows them. */
    const val NAMED_MOST = 20
    /** Notes above the middle one, in semitones: a five-note scale over the two octaves a sound can be bent. */
    private val SCALE = listOf(-12, -10, -8, -5, -3, 0, 2, 4, 7, 9, 11, 12)
    private const val WIDE = 350f
    private const val HIGH = 440f

    /** [halfway]: rounds left before their end light their stars as far as they came. */
    fun of(pack: Pack, kept: List<PhoneRound>, halfway: List<Halfway> = emptyList(), extra: Extra = Extra()): List<Star> {
        val words = DayWords.of(pack)
        val done = kept.filter { !it.practice && it.packId == pack.id }.map { it.fromRound }.toSet()
        val kinds = kinds(pack, kept, halfway)
        val lights = extra.lights.filter { it.of == pack.id }.groupBy({ it.word }, { it.kind })
        val items = pack.rounds.flatMap { it.items }.filterIsInstance<Item.Cloze>().associateBy { it.word }
        return words.zip(places(words.size, pack.id.hashCode())) { word, (x, y) ->
            val item = items[word]
            Star(word, item?.takeIf { it.answer == word }?.let(::kana), item?.hint, kinds.getValue(word),
                kinds.getValue(word).isNotEmpty() || pack.rounds.none { r -> r.roundId !in done && r.items.any { it.word == word } }, x, y,
                lights[word].orEmpty().distinct())
        }
    }

    /**
     * The kinds of round each of the day's words was right first time in. A dictation asks for a whole line: the word
     * was right when it stands in what was typed, also with a slip elsewhere.
     */
    fun kinds(pack: Pack, kept: List<PhoneRound>, halfway: List<Halfway> = emptyList()): Map<String, List<String>> {
        val lines = pack.rounds.flatMap { it.items }.filterIsInstance<Item.Dictation>().associateBy { it.word }
        fun right(kind: String, word: String, ok: Boolean, attempt: Int, typed: String?) = attempt == 1 &&
            (ok || kind == "dictation" && typed != null && lines[word]?.let { Answer.holds(typed, word, it.parts) } == true)
        val plays = kept.filter { !it.practice && it.packId == pack.id }
        val begun = halfway.filter { !it.practice && it.packId == pack.id }
        return DayWords.of(pack).associateWith { word ->
            (plays.filter { p -> p.results.any { it.word == word && right(p.kind, word, it.ok, it.attempt, it.note) } }.map { it.kind } +
                begun.filter { h -> h.play.results.any { it.word == word && right(h.kind, word, it.ok, it.attempt, it.missed) } }.map { it.kind }).distinct()
        }
    }

    /** The word's reading: from its own parts, else the first accepted form in kana (later ones may be other words). */
    fun kana(item: Item.Cloze): String? {
        fun kana(form: String) = form.isNotEmpty() && form.all { it in 'ぁ'..'ヿ' }
        val own = item.parts.map { forms -> forms.firstOrNull(::kana) }
        return (own.takeIf { it.isNotEmpty() && null !in it }?.joinToString("") ?: item.accepted.firstOrNull(::kana))?.takeIf { it != item.word }
    }

    /** A place for each of [n] stars: a winding row after row, each moved a little inside its own cell. */
    private fun places(n: Int, seed: Int): List<Pair<Float, Float>> {
        if (n == 0) return emptyList()
        val random = Random(seed)
        val across = if (n <= 4) 2 else if (n <= NAMED_MOST) 3 else sqrt(n * WIDE / HIGH).roundToInt().coerceAtLeast(4)
        val rows = ceil(n / across.toFloat()).toInt()
        return (0 until n).map { i ->
            val row = i / across
            val inRow = if (row == rows - 1) n - row * across else across
            val step = i % across
            val column = if (row % 2 == 0) step else inRow - 1 - step
            val sway = if (n <= NAMED_MOST) 0.13f else 0.17f
            // neighbours a little above and below one another: their names don't meet, and the rows don't look like rows
            val lift = if (inRow < 2) 0f else if (column % 2 == (if (n <= NAMED_MOST) 0 else row % 2)) -0.13f else 0.13f
            fun moved() = (random.nextFloat() * 2 - 1) * sway
            val x = (column + 0.5f + moved()) / inRow
            val y = (row + 0.5f + lift + moved() * 0.8f) / rows
            x.coerceIn(0f, 1f) to y.coerceIn(0f, 1f)
        }
    }

    /** The lit stars that are joined: neighbours along the winding rows, in figures of a few stars when there are many. */
    fun lines(stars: List<Star>): List<Pair<Int, Int>> = (0 until stars.size - 1).filter { i ->
        stars[i].lit && stars[i + 1].lit && (stars.size <= NAMED_MOST || i % 7 != 6)
    }.map { it to it + 1 }

    /** The bells for [lit] stars lighting up, as semitones, the lowest first: at most one a note. */
    fun bells(lit: Int): List<Int> = if (lit >= SCALE.size) SCALE else SCALE.drop((SCALE.size - lit) / 2).take(lit)

    /** The star nearest to ([x], [y]) on a sky [width] by [height], within [reach]. */
    fun at(stars: List<Star>, x: Float, y: Float, width: Float, height: Float, reach: Float): Int? =
        stars.indices.minByOrNull { hypot(stars[it].x * width - x, stars[it].y * height - y) }
            ?.takeIf { hypot(stars[it].x * width - x, stars[it].y * height - y) <= reach }
}
