package dev.surasura.piyo.ui

import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color

/**
 * Surasura's colours, each by its token name. The only place a colour value is written: everything else uses these.
 * (res/values/colors.xml repeats the few the window and the launcher icon need, with the same values.)
 */
object PiyoTokens {
    /** Ground. */
    val bg = Color(0xFF04060A)
    /** Header, tabs, footer. */
    val frame = Color(0xFF0C1017)
    /** A card or panel: solid, no gradients. */
    val slab = Color(0xFF0A0E15)
    /** Set-in areas: wells, inputs. */
    val cut = Color(0xFF05070C)
    /** Buttons. */
    val raised = Color(0xFF101621)
    val line = Color(0xFF161E2A)
    val lineHi = Color(0xFF243044)
    /** Text, secondary text, faint text. */
    val ink = Color(0xFFE6ECF5)
    val inkDim = Color(0xFF7D8AA2)
    val inkFaint = Color(0xFF56627A)
    /** A lit word, a ring on focus. */
    val accent = Color(0xFF62B6F2)
    /** Right. Always shown with a word. */
    val ok = Color(0xFF7FCF9F)
    /** Waits for a decision. Always shown with a word. */
    val warn = Color(0xFFE7BF72)
    /** Piyo green: a small accent only. */
    val piyo = Color(0xFF54C072)
    val piyoDeep = Color(0xFF127230)
    val piyoPale = Color(0xFFC9F5D2)

    /** The chosen thing's thin vein. */
    val irisStops = arrayOf(0f to Color(0xFF36C9CF), 0.45f to Color(0xFF4F9CF0), 1f to Color(0xFFA98BFF))
    val iris: Brush get() = Brush.horizontalGradient(colorStops = irisStops)
}
