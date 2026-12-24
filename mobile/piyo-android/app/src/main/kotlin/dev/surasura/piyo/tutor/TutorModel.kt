package dev.surasura.piyo.tutor

import dev.surasura.piyo.R

/**
 * The models the online tutor can use, with their published prices in dollars per million tokens (2026-12-21).
 * Cache writes cost 1.25 times input. [warning] is shown under the model in the tutor's settings.
 */
enum class TutorModel(
    val id: String,
    val shown: String,
    val inPerM: Double,
    val outPerM: Double,
    val cacheReadPerM: Double,
    val warning: Int?,
) {
    OPUS("claude-opus-5-6", "Opus 5.6", 4.0, 20.0, 0.20, null),
    SONNET("claude-sonnet-5-6", "Sonnet 5.6", 2.0, 10.0, 0.10, R.string.tutor_warning_sonnet),
    HAIKU("claude-haiku-5-5", "Haiku 5.5", 0.10, 0.50, 0.01, R.string.tutor_warning_haiku);

    val cacheWritePerM: Double get() = inPerM * 1.25

    companion object {
        val DEFAULT = SONNET

        /** The choice saved as [id]; an older version of a model stands for the same model's current one. */
        fun saved(id: String?): TutorModel = entries.firstOrNull { id == it.id }
            ?: entries.firstOrNull { id?.startsWith("claude-${it.name.lowercase()}-") == true } ?: DEFAULT
    }
}
