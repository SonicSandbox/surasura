package dev.surasura.piyo.ui

import android.os.Build
import android.provider.Settings
import android.view.HapticFeedbackConstants
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.animateIntAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.scaleIn
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.play.Badge
import dev.surasura.piyo.play.Cheer
import dev.surasura.piyo.play.Cheers
import kotlinx.coroutines.delay

/** Set to draw every screen as it stands at rest, or in motion, whatever the phone says. */
val LocalMotion = staticCompositionLocalOf<Boolean?> { null }

/** Off when the phone's animations are off: then everything is at once where it would have ended. */
@Composable
fun motionOn(): Boolean {
    LocalMotion.current?.let { return it }
    val resolver = LocalContext.current.contentResolver
    return remember { Settings.Global.getFloat(resolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f }
}

/** A light buzz for each answer: a confirm for right, a reject for a miss. No permission needed. */
@Composable
fun Buzz(cheer: Cheer?, count: Int) {
    val view = LocalView.current
    LaunchedEffect(count) {
        if (cheer == null) return@LaunchedEffect
        val right = cheer != Cheer.Miss
        val effect = when {
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.R ->
                if (right) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.REJECT
            right -> HapticFeedbackConstants.VIRTUAL_KEY
            else -> HapticFeedbackConstants.LONG_PRESS
        }
        view.performHapticFeedback(effect)
        if (cheer is Cheer.Streak) repeat(if (cheer.count >= Cheers.BIG) 4 else 2) {
            delay(110)
            view.performHapticFeedback(effect)
        }
    }
}

/** Shakes sideways once each time [count] changes while [on]: a miss. */
@Composable
fun Modifier.shake(count: Int, on: Boolean): Modifier {
    val x = remember { Animatable(0f) }
    val motion = motionOn()
    LaunchedEffect(count) {
        if (!on || !motion || count == 0) return@LaunchedEffect
        for (to in listOf(14f, -11f, 7f, -4f, 0f)) x.animateTo(to, tween(55))
    }
    return graphicsLayer { translationX = x.value }
}

/** Swells once each time [count] changes while [on]: a right answer. */
@Composable
fun Modifier.swell(count: Int, on: Boolean): Modifier {
    val by = remember { Animatable(1f) }
    val motion = motionOn()
    LaunchedEffect(count) {
        if (!on || !motion || count == 0) return@LaunchedEffect
        by.animateTo(1.045f, tween(90))
        by.animateTo(1f, spring(0.35f, Spring.StiffnessMediumLow))
    }
    return graphicsLayer { scaleX = by.value; scaleY = by.value }
}

/** The answer's badge: pops in with a spring. Right in `ok`, a miss in `warn`, a streak on the iris; always a word. */
@Composable
fun CheerBadge(cheer: Cheer, count: Int, /** Right first time: with praise, and sparks that grow with the run. */ streak: Int = 0) {
    val motion = motionOn()
    val (text, ring) = when (cheer) {
        Cheer.Right -> stringResource(if (streak > 0) PRAISE[count % PRAISE.size] else R.string.right) to SolidColor(PiyoTokens.ok)
        Cheer.Miss -> stringResource(R.string.not_quite) to SolidColor(PiyoTokens.warn)
        is Cheer.Streak -> stringResource(R.string.cheer_streak, cheer.count) to PiyoTokens.iris
    }
    val colour = when (cheer) {
        Cheer.Miss -> PiyoTokens.warn
        Cheer.Right -> PiyoTokens.ok
        is Cheer.Streak -> PiyoTokens.ink
    }
    val scale = remember(count) { Animatable(if (motion) 0.4f else 1f) }
    LaunchedEffect(count) {
        if (motion) scale.animateTo(1f, spring(dampingRatio = 0.42f, stiffness = Spring.StiffnessMediumLow))
    }
    Box(Modifier.graphicsLayer { scaleX = scale.value; scaleY = scale.value }) {
        Box(
            Modifier
                .clip(PILL)
                .background(PiyoTokens.raised)
                .border(2.dp, ring, PILL)
                .padding(horizontal = 20.dp, vertical = 10.dp),
        ) {
            Text(text, color = colour, fontSize = if (cheer == Cheer.Miss) 18.sp else 22.sp, fontWeight = FontWeight.Bold)
        }
        if (streak > 0) Burst(count, Modifier.matchParentSize(), count = 14 + 3 * streak.coerceAtMost(8), reach = 2.6f)
    }
}

private val PRAISE = listOf(R.string.right, R.string.praise_nice, R.string.praise_spot_on, R.string.praise_perfect, R.string.praise_got_it)

/** A finished round's badge, coming in after [delayMs]. */
@Composable
fun EarnedBadge(badge: Badge, delayMs: Long) {
    val motion = motionOn()
    var shown by remember { mutableStateOf(!motion) }
    LaunchedEffect(badge) {
        delay(delayMs)
        shown = true
    }
    val text = when (badge) {
        Badge.Perfect -> stringResource(R.string.badge_perfect)
        Badge.SharpEars -> stringResource(R.string.badge_sharp_ears)
        is Badge.Streak -> stringResource(R.string.badge_streak, badge.count)
        Badge.Comeback -> stringResource(R.string.badge_comeback)
    }
    AnimatedVisibility(shown, enter = scaleIn(spring(dampingRatio = 0.45f), initialScale = 0.5f) + fadeIn(tween(150))) {
        Box(
            Modifier
                .fillMaxWidth()
                .clip(PILL)
                .background(PiyoTokens.raised)
                .border(1.5.dp, PiyoTokens.iris, PILL)
                .padding(horizontal = 16.dp, vertical = 12.dp),
        ) {
            Text(text, color = PiyoTokens.ink, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
        }
    }
}

/** Piyo, hopping a few times when it appears. */
@Composable
fun HoppingChick(size: Dp, hops: Int = 3) {
    val chick = rememberChick()
    val feel = LocalFeel.current
    LaunchedEffect(Unit) { chick.hop(hops) }
    Chick(chick, size, Modifier.clickable(remember { MutableInteractionSource() }, null) { chick.tapped(feel) })
}

/** A number counting up to [to] when it appears. */
@Composable
fun countUp(to: Int): Int {
    val motion = motionOn()
    var target by remember { mutableStateOf(if (motion) 0 else to) }
    LaunchedEffect(to) { target = to }
    val value by animateIntAsState(target, tween(if (motion) 600 else 0), label = "count")
    return value
}

/** The iris drawn across, left to right, as the round ends. */
@Composable
fun IrisSweep() {
    val motion = motionOn()
    var go by remember { mutableStateOf(!motion) }
    LaunchedEffect(Unit) { go = true }
    val fraction by animateFloatAsState(if (go) 1f else 0f, tween(if (motion) 700 else 0, easing = FastOutSlowInEasing), label = "sweep")
    Box(Modifier.fillMaxWidth().height(3.dp), contentAlignment = Alignment.CenterStart) {
        Box(Modifier.fillMaxWidth(fraction).height(3.dp).background(PiyoTokens.iris))
    }
}

/** How far a pack has come, as a ring in Piyo green; its word goes beside it. */
@Composable
fun ProgressRing(done: Int, total: Int, size: Dp = 36.dp) {
    val motion = motionOn()
    var go by remember { mutableStateOf(!motion) }
    LaunchedEffect(Unit) { go = true }
    val target = if (total == 0) 0f else done.toFloat() / total
    val sweep by animateFloatAsState(if (go) target else 0f, tween(if (motion) 600 else 0), label = "ring")
    Canvas(Modifier.size(size)) {
        val stroke = 4.dp.toPx()
        val box = Size(this.size.width - stroke, this.size.height - stroke)
        val at = Offset(stroke / 2, stroke / 2)
        drawArc(PiyoTokens.line, 0f, 360f, false, at, box, style = Stroke(stroke))
        if (sweep > 0f) drawArc(PiyoTokens.piyo, -90f, 360f * sweep, false, at, box, style = Stroke(stroke, cap = StrokeCap.Round))
    }
}

private val PILL = RoundedCornerShape(50)

/** [content] rising in as it opens: a round from its stone. */
@Composable
fun RiseIn(content: @Composable () -> Unit) {
    val motion = motionOn()
    val up = remember { Animatable(if (motion) 0f else 1f) }
    LaunchedEffect(Unit) { up.animateTo(1f, spring(0.85f, Spring.StiffnessMediumLow)) }
    Box(Modifier.graphicsLayer {
        alpha = up.value.coerceIn(0f, 1f)
        translationY = (1f - up.value) * size.height * 0.12f
        val s = 0.94f + 0.06f * up.value
        scaleX = s
        scaleY = s
    }) { content() }
}
