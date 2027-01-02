package dev.surasura.piyo.ui

import androidx.compose.ui.geometry.Offset
import kotlin.math.PI
import kotlin.math.sin

/** Where the day's stones lie: left and right by turns, [apart] below one another. */
object PathShape {
    fun spots(count: Int, width: Float, apart: Float): List<Offset> = List(count) { i ->
        val side = if (i % 2 == 0) 0.25f else 0.745f
        Offset(width * (side + 0.012f * (i % 3 - 1)), apart * (i + 0.5f))
    }

    /** Piyo on its way from [a] to [b], [t] 0 to 1, over an arc [high] at the middle. */
    fun flight(a: Offset, b: Offset, t: Float, high: Float): Offset =
        Offset(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t - high * sin(PI.toFloat() * t))
}
