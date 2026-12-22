package dev.surasura.piyo.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.geometry.lerp
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp as mix
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.audio.Effect
import dev.surasura.piyo.play.Offer
import dev.surasura.piyo.play.Sky
import dev.surasura.piyo.play.Star
import dev.surasura.piyo.play.Stone
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.floor
import kotlin.math.sin
import kotlin.random.Random

/** The day's new words as a constellation: a star lights when its word was right first time, brighter for each kind of round. */
@Composable
fun SkyScreen(day: String?, stars: List<Star>, stones: List<Stone>, onRound: (String) -> Unit, onBack: () -> Unit,
              /** The bonus round that waits under the sky once the day's own are done. */ offer: Offer? = null, onBonus: () -> Unit = {},
              /** How many of the words come back tomorrow. */ comingBack: Int = 0) {
    val feel = LocalFeel.current
    val lit = stars.count { it.lit }
    var picked by remember(day, stars.size) { mutableStateOf<Int?>(null) }
    val next = stones.firstOrNull { it.state == Stone.State.NEXT }
    Column(Modifier.fillMaxSize()) {
        BackRow(stringResource(R.string.tab_today), onBack)
        Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(DayNames.long(day), color = PiyoTokens.inkDim, fontSize = 15.sp)
            Text(pluralStringResource(R.plurals.sky_lit, stars.size, countUp(lit), stars.size), color = PiyoTokens.ink, fontSize = 32.sp,
                lineHeight = 38.sp, fontWeight = FontWeight.Bold)
            Text(stringResource(if (stars.all { it.level == Star.FULL }) R.string.sky_full else if (lit == stars.size) R.string.sky_all else R.string.sky_help), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 21.sp)
            if (comingBack > 0) Text(pluralStringResource(R.plurals.sky_back_tomorrow, comingBack, comingBack), color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 21.sp)
        }
        SkyField(stars, picked, { i ->
            picked = i
            feel.tick()
            feel.play(Effect.Bell, SKY_NOTES[i % SKY_NOTES.size])
        }, Modifier.weight(1f))
        Legend(stars.any { it.extra.isNotEmpty() })
        StarCard(picked?.let { stars.getOrNull(it) })
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp)) {
            if (next != null) PiyoButton(startLabel(next), { feel.play(Effect.Pop); onRound(next.roundId) },
                Modifier.fillMaxWidth(), main = true)
            else if (offer != null) PiyoButton(offerLabel(offer), { feel.tick(); feel.play(Effect.Pop); onBonus() }, Modifier.fillMaxWidth(), main = true,
                ring = PiyoTokens.warn, detail = pluralStringResource(R.plurals.bonus_minutes, offer.minutes, offer.minutes))
            else PiyoButton(stringResource(R.string.sky_back), onBack, Modifier.fillMaxWidth())
        }
    }
}

private val SKY_NOTES = listOf(-5, 2, -3, 4, 0, 7, -8, 9)

@Composable
private fun SkyField(stars: List<Star>, picked: Int?, onPick: (Int) -> Unit, modifier: Modifier) {
    val motion = motionOn()
    val feel = LocalFeel.current
    val time = ticking()
    val order = remember(stars) { stars.indices.filter { stars[it].lit } }
    val turn = remember(stars) { order.withIndex().associate { (at, star) -> star to at } }
    val lit = remember { Animatable(if (motion) 0f else 1f) }           // the share of the lit stars that have come on
    val shower = remember { Animatable(1f) }
    val swell = remember { Animatable(1f) }
    LaunchedEffect(Unit) {
        val bells = Sky.bells(order.size)
        val long = (220L * order.size).coerceIn(500, 2600)
        if (motion && order.isNotEmpty()) {
            delay(250)
            launch { lit.animateTo(1f, tween(long.toInt(), easing = LinearEasing)) }
            bells.forEach { note ->
                feel.play(Effect.Bell, note)
                delay(long / bells.size)
            }
        } else lit.snapTo(1f)
        if (stars.isNotEmpty() && order.size == stars.size) {
            feel.play(Effect.Chord)
            feel.confirm()
            if (motion) {
                shower.snapTo(0f)
                shower.animateTo(1f, tween(2600, easing = LinearEasing))
            }
        }
    }
    LaunchedEffect(picked) {
        if (picked == null || !motion) return@LaunchedEffect
        swell.snapTo(1.9f)
        swell.animateTo(1f, spring(0.35f, Spring.StiffnessMediumLow))
    }
    val words = stars.filter { it.named }.joinToString("、") { it.word }
    BoxWithConstraints(modifier.fillMaxWidth().padding(vertical = 8.dp).semantics { contentDescription = words }) {
        // names need room under each row of stars; without it (many words, large text) a tap shows them
        val rows = (stars.size + 2) / 3
        val names = stars.size <= Sky.NAMED_MOST && maxHeight - 50.dp >= (if (rows > 4) 46.dp else 56.dp) * rows * LocalDensity.current.fontScale.coerceAtLeast(1f)
        val side = if (names) 44.dp else 18.dp
        val top = 16.dp
        val foot = if (names) 34.dp else 14.dp
        val wide = maxWidth - side * 2
        val high = maxHeight - top - foot
        val density = LocalDensity.current
        val reach = with(density) { (if (names) 64.dp else 30.dp).toPx() }
        val room = with(density) { Size(wide.toPx(), high.toPx()) }
        val corner = with(density) { Offset(side.toPx(), top.toPx()) }
        Canvas(Modifier.fillMaxSize().pointerInput(stars) {
            detectTapGestures { at -> Sky.at(stars, at.x - corner.x, at.y - corner.y, room.width, room.height, reach)?.let(onPick) }
        }) {
            fun place(i: Int) = Offset(corner.x + stars[i].x * room.width, corner.y + stars[i].y * room.height)
            dust(time.value)
            val come = lit.value * order.size
            fun on(i: Int): Float = turn[i]?.let { (come - it).coerceIn(0f, 1f) } ?: 0f
            for ((a, b) in Sky.lines(stars)) {
                val drawn = on(b)
                if (drawn <= 0f) continue
                val from = place(a)
                val to = place(b)
                drawLine(across(from.x / size.width).copy(alpha = 0.75f), from, lerp(from, to, drawn), (if (names) 1.8f else 1.3f).dp.toPx(), StrokeCap.Round)
            }
            stars.forEachIndexed { i, star -> star(star, place(i), on(i), if (i == picked) swell.value else 1f, time.value + i * 1.7f, names) }
            picked?.takeIf { it < stars.size }?.let { drawCircle(PiyoTokens.accent, (if (names) 24 else 17).dp.toPx(), place(it), style = Stroke(1.8.dp.toPx())) }
            // Now and then a shooting star of its own; many when every word is lit.
            if (time.value > 0f) shooting(floor(time.value / 8f).toInt(), (time.value % 8f - 5f) / 0.8f)
            if (shower.value < 1f) repeat(11) { shooting(100 + it, (shower.value * 3.4f - it * 0.22f) / 0.8f) }
        }
        if (names) stars.forEach { star ->
            if (star.named) Text(
                star.word, color = if (star.lit) PiyoTokens.ink else PiyoTokens.inkDim, fontSize = if (stars.size > 12) 14.sp else 16.sp,
                fontWeight = if (star.lit) FontWeight.SemiBold else FontWeight.Normal, textAlign = TextAlign.Center,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.graphicsLayer { alpha = if (star.lit) on(turn, stars.indexOf(star), lit.value * order.size) else 1f }
                    .layout { measurable, limits ->
                        val label = measurable.measure(limits.copy(minWidth = 0, minHeight = 0, maxWidth = 118.dp.roundToPx()))
                        val x = (corner.x + star.x * room.width - label.width / 2).coerceIn(4f, (limits.maxWidth - label.width - 4f).coerceAtLeast(4f))
                        val y = corner.y + star.y * room.height + 13.dp.toPx()
                        layout(label.width, label.height) { label.place(x.toInt(), y.toInt()) }
                    }
                    // the lines pass behind a name, not through it
                    .background(PiyoTokens.bg.copy(alpha = 0.85f), BUTTON_SHAPE).padding(horizontal = 3.dp),
            )
        }
    }
}

private fun on(turn: Map<Int, Int>, star: Int, come: Float): Float = turn[star]?.let { (come - it).coerceIn(0f, 1f) } ?: 0f

/** Surasura's iris at [t] of the way across. */
private fun across(t: Float) = PiyoTokens.irisStops.let { s ->
    val (a, b) = if (t < s[1].first) s[0] to s[1] else s[1] to s[2]
    mix(a.second, b.second, ((t - a.first) / (b.first - a.first)).coerceIn(0f, 1f))
}

private fun DrawScope.star(star: Star, at: Offset, on: Float, swell: Float, time: Float, large: Boolean) {
    val size = if (large) 1.35f else 1f
    if (on < 1f) drawCircle(PiyoTokens.inkFaint.copy(alpha = 1f - on), 3.6f.dp.toPx() * size, at, style = Stroke(1.3.dp.toPx()))
    if (on <= 0f) return
    val shine = 0.82f + 0.18f * sin(time * 1.9f)
    val pop = swell * (if (on < 1f) on * (1.6f - 0.6f * on) else 1f)
    val core = (1.9f + 1.5f * star.level).dp.toPx() * size * pop
    val glow = core * (2.1f + 0.5f * star.level) * shine
    // warm where a bonus round helped, through and through where it was only that
    val halo = if (star.extra.isEmpty()) PiyoTokens.accent else PiyoTokens.warn
    drawCircle(Brush.radialGradient(listOf(halo.copy(alpha = 0.55f), halo.copy(alpha = 0f)), at, glow), glow, at)
    drawCircle(if (star.kinds.isEmpty()) PiyoTokens.warn else PiyoTokens.ink, core, at)
}

private fun DrawScope.dust(time: Float) {
    val random = Random(5)
    repeat(70) { i ->
        val at = Offset(random.nextFloat() * size.width, random.nextFloat() * size.height)
        drawCircle(PiyoTokens.inkFaint.copy(alpha = 0.35f + 0.2f * sin(time * 0.9f + i)), (0.5f + 0.5f * random.nextFloat()).dp.toPx(), at)
    }
}

/** Shooting star [n], [t] 0 to 1 of its way. */
private fun DrawScope.shooting(n: Int, t: Float) {
    if (t <= 0f || t >= 1f) return
    val random = Random(n * 31 + 7)
    val from = Offset(size.width * (0.25f + 0.85f * random.nextFloat()), size.height * 0.5f * random.nextFloat())
    val way = Offset(-size.width * 0.55f, size.height * (0.2f + 0.16f * random.nextFloat()))
    val head = from + way * t
    val tail = from + way * (t - 0.22f).coerceAtLeast(0f)
    val fade = (1f - t) * 0.95f
    drawLine(Brush.linearGradient(listOf(PiyoTokens.ink.copy(alpha = 0f), PiyoTokens.ink.copy(alpha = fade)), tail, head), tail, head, 2.dp.toPx(), StrokeCap.Round)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Legend(bonus: Boolean) {
    FlowRow(Modifier.padding(horizontal = 20.dp), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
        (1..3).forEach { n -> Key(pluralStringResource(R.plurals.sky_rounds, n, n), n) }
        Key(stringResource(R.string.sky_not_yet), 0)
        if (bonus) Key(stringResource(R.string.sky_bonus), 2, PiyoTokens.warn)
    }
}

@Composable
private fun Key(name: String, level: Int, colour: Color = PiyoTokens.ink) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Canvas(Modifier.size(16.dp)) {
            if (level == 0) drawCircle(PiyoTokens.inkFaint, 4.dp.toPx(), style = Stroke(1.3.dp.toPx()))
            else drawCircle(colour, (1.6f + 1.5f * level).dp.toPx())
        }
        Spacer(Modifier.size(5.dp))
        Text(name, color = PiyoTokens.inkDim, fontSize = 13.sp)
    }
}

/** The word of the star tapped, its reading and where it was right; its place is kept so the sky never jumps. */
@Composable
private fun StarCard(star: Star?) {
    AnimatedContent(star, Modifier.fillMaxWidth().heightIn(min = 92.dp).padding(horizontal = 20.dp, vertical = 8.dp), transitionSpec = {
        (slideInVertically(tween(260)) { it / 2 } + fadeIn(tween(200))) togetherWith fadeOut(tween(90))
    }, contentKey = { it?.word }, label = "star") { shown ->
        if (shown == null) return@AnimatedContent
        if (!shown.named) {
            Well { Text(stringResource(R.string.sky_hidden), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 21.sp) }
            return@AnimatedContent
        }
        Well {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(shown.word, color = PiyoTokens.ink, fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.Bold, modifier = Modifier.widthIn(max = 190.dp))
                Spacer(Modifier.size(14.dp))
                Column {
                    shown.reading?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 15.sp) }
                    val kinds = shown.kinds.map { kindName(it) }
                    if (kinds.isNotEmpty() || shown.extra.isEmpty()) Text(
                        if (kinds.isEmpty()) stringResource(R.string.sky_not_right) else stringResource(R.string.sky_right_in, kinds.joinToString(", ")),
                        color = PiyoTokens.ink, fontSize = 15.sp, lineHeight = 20.sp)
                    val bonus = shown.extra.map { kindName(it) }
                    if (bonus.isNotEmpty()) Text(stringResource(R.string.sky_bonus_in, bonus.joinToString(", ")), color = PiyoTokens.warn,
                        fontSize = 15.sp, lineHeight = 20.sp)
                }
            }
        }
    }
}
