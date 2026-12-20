package dev.surasura.piyo.tutor

import dev.surasura.piyo.R

/**
 * The models the online tutor can use, with their published prices in dollars per million tokens (2026-12-20).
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
    OPUS("claude-opus-5-5", "Opus 5.5", 4.0, 20.0, 0.20, null),
    SONNET("claude-sonnet-5-5", "Sonnet 5.5", 2.0, 10.0, 0.10, R.string.tutor_warning_sonnet),
    HAIKU("claude-haiku-5-5", "Haiku 5.5", 0.10, 0.50, 0.01, R.string.tutor_warning_haiku);

    val cacheWritePerM: Double get() = inPerM * 1.25

    companion object {
        val DEFAULT = SONNET
    }
}
