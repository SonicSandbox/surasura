package dev.surasura.piyo.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.play.Cheer
import dev.surasura.piyo.play.Cheers
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin

/**
 * A streak's big moment over the whole round: the number slams in with rays, sparks and Piyo, bigger from
 * [Cheers.BIG] on, and is gone by itself. It takes no touches, so the round goes on under it. The badge says the same
 * in words, so it is hidden from a screen reader; without motion there is only the badge.
 */
@Composable
fun StreakWow(cheer: Cheer?, count: Int) {
    if (cheer !is Cheer.Streak || !motionOn()) return
    key(count) {
        var over by remember { mutableStateOf(false) }
        if (!over) Wow(cheer.count) { over = true }
    }
}

@Composable
private fun Wow(streak: Int, onOver: () -> Unit) {
    val big = streak >= Cheers.BIG
    val time = remember { Animatable(0f) }                  // 0 to 1 over its whole life
    val slam = remember { Animatable(3.2f) }
    var sparks by remember { mutableStateOf(0) }
    val chick = rememberChick()
    LaunchedEffect(Unit) {
        launch { slam.animateTo(1f, spring(0.45f, Spring.StiffnessMedium)) }
        launch { chick.hop(if (big) 3 else 2) }
        launch { kotlinx.coroutines.delay(110); sparks = streak }
        time.animateTo(1f, tween(Cheers.wowMs(streak).toInt(), easing = LinearEasing))
        onOver()
    }
    fun shown() = (time.value / 0.06f).coerceAtMost(1f) * ((1f - time.value) / 0.18f).coerceIn(0f, 1f)
    Box(Modifier.fillMaxSize().clearAndSetSemantics {}.graphicsLayer { alpha = shown() }, contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            drawRect(PiyoTokens.bg.copy(alpha = 0.86f))
            val far = hypot(size.width, size.height) / 2
            rotate(time.value * 50f) {
                repeat(RAYS) { i ->
                    val from = i * 2 * PI.toFloat() / RAYS
                    val to = from + PI.toFloat() / RAYS
                    val ray = Path().apply {
                        moveTo(center.x, center.y)
                        lineTo(center.x + cos(from) * far, center.y + sin(from) * far)
                        lineTo(center.x + cos(to) * far, center.y + sin(to) * far)
                        close()
                    }
                    val colour = if (big && i % 2 == 0) PiyoTokens.warn else SPARKS[i % SPARKS.size]
                    drawPath(ray, Brush.radialGradient(listOf(colour.copy(alpha = if (big) 0.42f else 0.26f), colour.copy(alpha = 0f)), center, far * 0.85f))
                }
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Chick(chick, if (big) 120.dp else 96.dp)
            Box(contentAlignment = Alignment.Center) {
                Text(streak.toString(), style = TextStyle(brush = PiyoTokens.iris), fontSize = if (big) 150.sp else 120.sp, fontWeight = FontWeight.Black,
                    modifier = Modifier.graphicsLayer { scaleX = slam.value; scaleY = slam.value })
                Box(Modifier.size(220.dp)) { Burst(sparks, count = if (big) 44 else 26, reach = if (big) 1.1f else 0.8f) }
            }
            Text(stringResource(R.string.wow_in_a_row), color = PiyoTokens.ink, fontSize = 30.sp, fontWeight = FontWeight.Bold)
            Text(stringResource(when {
                streak >= 12 -> R.string.wow_unstoppable
                streak >= 8 -> R.string.wow_amazing
                big -> R.string.wow_on_fire
                else -> R.string.wow_nice
            }), color = PiyoTokens.warn, fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
        }
        if (big) Confetti()
    }
}

private const val RAYS = 14

/** The run of right answers so far, beside the round's name: it grows with each, and is gone after a miss. */
@Composable
fun StreakFlame(streak: Int) {
    if (streak < 2) return
    val motion = motionOn()
    val pop = remember { Animatable(1f) }
    LaunchedEffect(streak) {
        if (!motion) return@LaunchedEffect
        pop.snapTo(1.9f)
        pop.animateTo(1f, spring(0.35f, Spring.StiffnessMediumLow))
    }
    Text(stringResource(R.string.streak_flame, streak), color = PiyoTokens.warn, fontSize = (15 + streak.coerceAtMost(8)).sp, fontWeight = FontWeight.Bold,
        modifier = Modifier.graphicsLayer { scaleX = pop.value; scaleY = pop.value })
}

/** How far the round has come, filling up with every answer. */
@Composable
fun RoundLine(done: Int, of: Int) {
    val to = if (of == 0) 0f else done.toFloat() / of
    val filled = animateFloatAsState(to, if (motionOn()) spring(0.6f, Spring.StiffnessLow) else tween(0), label = "line")
    Canvas(Modifier.fillMaxWidth().height(5.dp)) {
        drawRect(PiyoTokens.cut)
        val x = size.width * filled.value.coerceIn(0f, 1f)
        if (x <= 0f) return@Canvas
        drawRect(PiyoTokens.iris, size = Size(x, size.height))
        val glow = 14.dp.toPx()
        drawCircle(Brush.radialGradient(listOf(PiyoTokens.ink.copy(alpha = 0.8f), PiyoTokens.ink.copy(alpha = 0f)), Offset(x, center.y), glow), glow, Offset(x, center.y))
    }
}
