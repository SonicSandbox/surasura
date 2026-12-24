package dev.surasura.piyo.ui

import android.os.Build
import android.view.HapticFeedbackConstants
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.interaction.InteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.surasura.piyo.audio.Effect
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

/** What a moment sounds and feels like. The screens call it; the app's own sound switch decides what is heard. */
class Feel(val play: (Effect, Int) -> Unit = { _, _ -> }, val tick: () -> Unit = {}, val confirm: () -> Unit = {}) {
    fun play(effect: Effect) = play(effect, 0)
}

val LocalFeel = staticCompositionLocalOf { Feel() }

/** The phone's own light buzzes, and [play] for the sounds. */
@Composable
fun rememberFeel(play: (Effect, Int) -> Unit): Feel {
    val view = LocalView.current
    return remember(view) {
        Feel(play, { view.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY) }, {
            view.performHapticFeedback(if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.CONFIRM
                else HapticFeedbackConstants.VIRTUAL_KEY)
        })
    }
}

/** Gives a little under the finger. */
@Composable
fun Modifier.gives(touch: InteractionSource): Modifier {
    val pressed by touch.collectIsPressedAsState()
    val scale = animateFloatAsState(if (pressed && motionOn()) 0.96f else 1f, spring(0.5f, Spring.StiffnessMedium), label = "press")
    return graphicsLayer { scaleX = scale.value; scaleY = scale.value }
}

/** Seconds since this appeared, for a slow endless movement; stays 0 without motion. Read it only while drawing. */
@Composable
fun ticking(): State<Float> {
    val seconds = remember { mutableFloatStateOf(0f) }
    val motion = motionOn()
    LaunchedEffect(motion) {
        if (!motion) return@LaunchedEffect
        val start = withFrameNanos { it }
        while (true) withFrameNanos { seconds.floatValue = (it - start) / 1e9f }
    }
    return seconds
}

/** How Piyo stands: [lift] in its own heights, [squash] 1 at rest, [wing] degrees, [shut] eyes. */
@Stable
class ChickPose(private val scope: CoroutineScope, private val motion: Boolean) {
    val lift = Animatable(0f)
    val squash = Animatable(1f)
    val wing = Animatable(0f)
    val shut = Animatable(0f)
    /** Grows with every tap: feathers fly. */
    var feathers by mutableIntStateOf(0)
        private set

    /** Hops on the spot [times] times, squashing as it lands. */
    suspend fun hop(times: Int = 1) {
        if (!motion) return
        repeat(times) {
            squash.animateTo(0.82f, tween(80))
            scope.launch { wing.animateTo(-38f, tween(110)); wing.animateTo(0f, spring(0.3f, Spring.StiffnessMedium)) }
            scope.launch { squash.animateTo(1.12f, tween(110)) }
            lift.animateTo(0.42f, tween(190, easing = LinearOutSlowInEasing))
            lift.animateTo(0f, tween(150, easing = FastOutSlowInEasing))
            land()
        }
    }

    /** The give of a landing. */
    suspend fun land() {
        if (!motion) return
        squash.animateTo(0.8f, tween(60))
        scope.launch { squash.animateTo(1f, spring(0.35f, Spring.StiffnessMediumLow)) }
        delay(120)
    }

    fun tapped(feel: Feel) {
        feel.tick()
        feel.play(Effect.Chirp, Random.nextInt(-3, 4))
        feathers++
        scope.launch { hop() }
    }

    internal suspend fun blinkNowAndThen() {
        if (!motion) return
        while (true) {
            delay(Random.nextLong(1800, 5200))
            repeat(if (Random.nextInt(5) == 0) 2 else 1) {
                shut.animateTo(1f, tween(60))
                shut.animateTo(0f, tween(90))
            }
        }
    }
}

@Composable
fun rememberChick(): ChickPose {
    val scope = rememberCoroutineScope()
    val motion = motionOn()
    return remember(motion) { ChickPose(scope, motion) }
}

/** Piyo, alive: breathing, blinking, and doing what [pose] says. [faceLeft] turns it around. Its canvas has room to hop. */
@Composable
fun Chick(pose: ChickPose, size: Dp, modifier: Modifier = Modifier, faceLeft: Boolean = false) {
    val time = ticking()
    LaunchedEffect(pose) { pose.blinkNowAndThen() }
    androidx.compose.foundation.layout.Box(modifier.size(size)) {
        Canvas(Modifier.fillMaxSize()) {
            val breath = 1f + 0.022f * sin(time.value * 2 * PI.toFloat() / 2.6f)
            translate(top = -pose.lift.value * this.size.height) {
                val tall = pose.squash.value * breath
                scale((if (faceLeft) -1 else 1) * (2f - tall), tall, pivot = Offset(this.size.width / 2, this.size.height * 0.87f)) {
                    drawChick(pose.wing.value, pose.shut.value)
                }
            }
        }
        Burst(pose.feathers, colours = listOf(PiyoTokens.piyo, PiyoTokens.piyoPale), count = 7, reach = 0.7f)
    }
}

/** The launcher's chick, drawn so its wing and eye can move: 60 units across, its body in the middle. */
private fun DrawScope.drawChick(wing: Float, shut: Float) {
    val u = size.minDimension / 60f
    fun at(x: Float, y: Float) = Offset((x - 24) * u, (y - 24) * u)
    drawPath(Path().apply { moveTo(at(74f, 51f)); lineTo(at(84f, 55f)); lineTo(at(74f, 59f)); close() }, PiyoTokens.warn)
    drawCircle(PiyoTokens.piyo, 22 * u, at(54f, 54f))
    rotate(wing, at(57f, 60f)) {
        drawPath(Path().apply {
            moveTo(at(37f, 58f))
            cubicTo(at(43f, 66f), at(51f, 68f), at(58f, 66f))
            cubicTo(at(52f, 63f), at(48f, 58f), at(47f, 52f))
            close()
        }, PiyoTokens.piyoDeep)
    }
    val eye = at(61f, 49f)
    val open = (1f - shut).coerceAtLeast(0.12f)
    drawOval(PiyoTokens.bg, Offset(eye.x - 3 * u, eye.y - 3 * u * open), Size(6 * u, 6 * u * open))
    if (shut < 0.3f) drawCircle(PiyoTokens.ink, 0.9f * u, Offset(eye.x + 1f * u, eye.y - 1.1f * u))
}

private fun Path.moveTo(o: Offset) = moveTo(o.x, o.y)
private fun Path.lineTo(o: Offset) = lineTo(o.x, o.y)
private fun Path.cubicTo(a: Offset, b: Offset, c: Offset) = cubicTo(a.x, a.y, b.x, b.y, c.x, c.y)

/** Surasura's own colours, for sparks and confetti. */
val SPARKS: List<Color> get() = PiyoTokens.irisStops.map { it.second } + PiyoTokens.piyo

/** Sparks flying out from the middle each time [go] grows; [reach] in this area's own widths. Draws outside itself. */
@Composable
fun Burst(go: Int, modifier: Modifier = Modifier, colours: List<Color> = SPARKS, count: Int = 18, reach: Float = 1f) {
    val motion = motionOn()
    val t = remember { Animatable(1f) }
    LaunchedEffect(go) {
        if (go == 0 || !motion) return@LaunchedEffect
        t.snapTo(0f)
        t.animateTo(1f, tween(750, easing = LinearOutSlowInEasing))
    }
    Canvas(modifier.fillMaxSize()) {
        val now = t.value
        if (now >= 1f) return@Canvas
        val random = Random(go)
        repeat(count) { i ->
            val angle = (i + random.nextFloat() * 0.7f) / count * 2 * PI.toFloat()
            val far = size.minDimension * reach * (0.55f + random.nextFloat() * 0.45f) * now
            val at = center + Offset(cos(angle) * far, sin(angle) * far + size.minDimension * 0.25f * now * now)
            drawCircle(colours[i % colours.size].copy(alpha = 1f - now), (2.5f + 3f * random.nextFloat()).dp.toPx() * (1f - now * 0.6f), at)
        }
    }
}

/** Confetti over the whole screen, once. */
@Composable
fun Confetti() {
    val motion = motionOn()
    val t = remember { Animatable(0f) }
    LaunchedEffect(Unit) { if (motion) t.animateTo(1f, tween(2600, easing = LinearEasing)) }
    if (!motion) return
    val pieces = remember {
        val random = Random(7)
        List(70) { FloatArray(6) { random.nextFloat() } }
    }
    Canvas(Modifier.fillMaxSize()) {
        val now = t.value
        if (now <= 0f || now >= 1f) return@Canvas
        val colours = SPARKS
        pieces.forEachIndexed { i, p ->
            val fall = (now * (1.1f + p[1] * 0.7f) - p[2] * 0.35f)
            if (fall < 0f) return@forEachIndexed
            val x = p[0] * size.width + sin((now * 9 + p[3] * 6)) * 18.dp.toPx()
            val y = fall * size.height * 1.1f - 20.dp.toPx()
            rotate(now * 720 * (p[4] - 0.5f) * 2, Offset(x, y)) {
                val w = (6 + 5 * p[5]).dp.toPx()
                drawRect(colours[i % colours.size].copy(alpha = (2f - 2f * now).coerceAtMost(1f)), Offset(x - w / 2, y - w / 4), Size(w, w / 2))
            }
        }
    }
}
