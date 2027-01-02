package dev.surasura.piyo.tutor

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.File
import java.time.YearMonth

/** The tokens of one answer, as the API reports them. */
data class Spend(val inTokens: Long, val outTokens: Long, val cacheRead: Long, val cacheWrite: Long)

/** An estimate of what the tutor cost this calendar month (local time), from each answer's tokens. */
class Usage(private val file: File, private val clock: () -> YearMonth = { YearMonth.now() }) {
    @Serializable
    private data class Month(val month: String = "", val dollars: Double = 0.0)

    private val json = Json { ignoreUnknownKeys = true }

    private fun read(): Month = runCatching { json.decodeFromString(Month.serializer(), file.readText()) }.getOrNull()
        ?.takeIf { it.month == clock().toString() } ?: Month(clock().toString(), 0.0)

    @Synchronized
    fun add(model: TutorModel, spend: Spend) {
        val cost = (spend.inTokens * model.inPerM + spend.outTokens * model.outPerM +
            spend.cacheRead * model.cacheReadPerM + spend.cacheWrite * model.cacheWritePerM) / 1_000_000.0
        val now = read()
        writeSafely(file, json.encodeToString(Month.serializer(), now.copy(dollars = now.dollars + cost)))
    }

    @Synchronized
    fun thisMonthDollars(): Double = read().dollars
}
