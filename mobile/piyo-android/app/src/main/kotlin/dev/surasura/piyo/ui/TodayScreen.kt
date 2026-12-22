package dev.surasura.piyo.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.audio.Effect
import dev.surasura.piyo.play.Carry
import dev.surasura.piyo.play.Star
import dev.surasura.piyo.play.Stone
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.roundToInt
import kotlin.math.sin

/** What Today shows, and what the learner can do there. */
class TodayState(
    /** The open pack's day or its title; null: there is no pack. */
    val day: String?,
    val stones: List<Stone>,
    val stars: List<Star>,
    /** The round just played, once: Piyo goes on from its stone ([CARRY]: from the earlier days' words). */
    val landed: String?,
    /** A coming day, or a round made now, is open in place of today's pack. */
    val away: Boolean,
    val linked: Boolean,
    val syncing: Boolean,
    /** What the last Sync did, for a little while. */
    val note: String?,
    /** The phone's packs have been read. */
    val loaded: Boolean = true,
    /** The PC has days the phone hasn't fetched. */
    val waiting: Boolean = false,
    /** Words of the last days that come back: a small stone before the day's own, outside their count. */
    val carry: Carry? = null,
    val onCarry: () -> Unit = {},
    val onLanded: () -> Unit = {},
    val onRound: (String) -> Unit = {},
    val onSky: () -> Unit = {},
    val onSync: () -> Unit = {},
    val onLink: () -> Unit = {},
    val onDays: () -> Unit = {},
    val onSettings: () -> Unit = {},
    val onToday: () -> Unit = {},
) {
    /** The words that come back are offered first: until one of the day's own rounds is begun. */
    val carryFirst: Boolean get() = carry != null && carry.left.isNotEmpty() && stones.none { it.state == Stone.State.DONE || it.begun != null }

    companion object {
        /** [landed] after the words of the last days. */
        const val CARRY = "carry"
    }
}

/** Today as a path: a stone a round, Piyo on the next one, and the day's sky at the end. */
@Composable
fun TodayScreen(state: TodayState) {
    Column(Modifier.fillMaxSize()) {
        TodayBar(state)
        if (!state.loaded) return@Column
        if (state.day == null) {
            NoPack(state)
            return@Column
        }
        val done = state.stones.count { it.state == Stone.State.DONE }
        Column(Modifier.padding(horizontal = 20.dp)) {
            if (state.away) Text(stringResource(R.string.back_to_today), color = PiyoTokens.accent, fontSize = 16.sp,
                modifier = Modifier.clip(BUTTON_SHAPE).clickable(role = Role.Button, onClick = state.onToday).padding(vertical = 8.dp))
            Text(state.note ?: DayNames.long(state.day), color = if (state.note != null) PiyoTokens.ok else PiyoTokens.inkDim, fontSize = 15.sp)
            Text(
                if (done == state.stones.size) stringResource(R.string.today_all_done)
                else pluralStringResource(R.plurals.today_done, state.stones.size, countUp(done), state.stones.size),
                color = PiyoTokens.ink, fontSize = 32.sp, lineHeight = 38.sp, fontWeight = FontWeight.Bold,
            )
        }
        // drawn anew when the day is another, or was made again
        key(state.stones.map { it.roundId }, state.carry != null) { DayRoad(state, Modifier.weight(1f)) }
        val next = state.stones.firstOrNull { it.state == Stone.State.NEXT }
        val feel = LocalFeel.current
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            when {
                next != null && state.carryFirst -> {
                    PiyoButton(stringResource(if (state.carry?.yesterday == true) R.string.carry_start else R.string.carry_start_earlier), {
                        feel.tick(); feel.play(Effect.Pop); state.onCarry()
                    }, Modifier.fillMaxWidth(), main = true, ring = PiyoTokens.warn)
                    Text(stringResource(R.string.carry_skip, stoneName(next)), color = PiyoTokens.accent, fontSize = 16.sp,
                        modifier = Modifier.clip(BUTTON_SHAPE).clickable(role = Role.Button) { feel.tick(); feel.play(Effect.Pop); state.onRound(next.roundId) }
                            .padding(horizontal = 16.dp, vertical = 12.dp))
                }
                next != null -> PiyoButton(startLabel(next), {
                    feel.tick(); feel.play(Effect.Pop); state.onRound(next.roundId)
                }, Modifier.fillMaxWidth(), main = true)
                state.stars.isNotEmpty() -> PiyoButton(stringResource(R.string.today_see_sky), state.onSky, Modifier.fillMaxWidth(), main = true)
            }
        }
    }
}

@Composable
private fun TodayBar(state: TodayState) {
    val chick = rememberChick()
    val feel = LocalFeel.current
    Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 8.dp, top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.clickable(remember { MutableInteractionSource() }, null) { chick.tapped(feel) }, verticalAlignment = Alignment.CenterVertically) {
            Chick(chick, 34.dp)
            Spacer(Modifier.width(6.dp))
            Text(stringResource(R.string.app_name), color = PiyoTokens.ink, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
        }
        Spacer(Modifier.weight(1f))
        val time = ticking()
        IconButton(Icon.Sync, stringResource(if (state.syncing) R.string.syncing else if (state.linked) R.string.sync else R.string.link_pc),
            if (state.linked) state.onSync else state.onLink, colour = if (state.syncing) PiyoTokens.accent else PiyoTokens.inkDim,
            enabled = !state.syncing, turn = { if (state.syncing) time.value * 300f else 0f })
        IconButton(Icon.Settings, stringResource(R.string.settings), state.onSettings)
    }
}

@Composable
private fun NoPack(state: TodayState) {
    Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally) {
        HoppingChick(170.dp, hops = 1)
        Text(stringResource(R.string.home_empty), color = PiyoTokens.ink, fontSize = 28.sp, fontWeight = FontWeight.Bold)
        Text(stringResource(if (state.linked) if (state.waiting) R.string.today_empty_waiting else R.string.today_empty_linked else R.string.today_empty_unlinked), color = PiyoTokens.inkDim,
            fontSize = 16.sp, lineHeight = 24.sp, textAlign = TextAlign.Center)
        if (state.linked && state.waiting) PiyoButton(stringResource(if (state.syncing) R.string.syncing else R.string.today_get_days), state.onSync,
            Modifier.fillMaxWidth(), enabled = !state.syncing, main = true)
        else if (state.linked) PiyoButton(stringResource(R.string.today_make_days), state.onDays, Modifier.fillMaxWidth(), main = true)
        else PiyoButton(stringResource(R.string.link_pc), state.onLink, Modifier.fillMaxWidth(), main = true)
    }
}

/** "Fill in", or "Fill in 2 of 5" when the day has several. */
@Composable
fun stoneName(stone: Stone): String =
    if (stone.parts == 1) kindName(stone.kind) else stringResource(R.string.stone_part, kindName(stone.kind), stone.part, stone.parts)

/** "Start Fill in", or "Continue Fill in" for a round left before its end. */
@Composable
fun startLabel(stone: Stone): String = stringResource(if (stone.begun != null) R.string.today_go_on else R.string.today_start, stoneName(stone))

/** How far a round left before its end came, around its stone. */
private fun DrawScope.begun(stone: Stone, wide: Dp) {
    val share = (stone.begun ?: return).toFloat() / stone.items.coerceAtLeast(1)
    val inset = wide.toPx() / 2
    drawArc(PiyoTokens.iris, -90f, 360f * share, false, Offset(inset, inset), Size(size.width - wide.toPx(), size.height - wide.toPx()),
        style = Stroke(wide.toPx(), cap = StrokeCap.Round))
}

private val STONE = 84.dp
private val NEXT_STONE = 112.dp
private val SKY_STONE = 118.dp

@Composable
private fun DayRoad(state: TodayState, modifier: Modifier) {
    val motion = motionOn()
    val feel = LocalFeel.current
    val chick = rememberChick()
    val stones = state.stones
    // Taken once: the screen goes on from the stone just played, even if it is drawn anew meanwhile.
    // (places on the road, where the words that come back, when there are any, are the first)
    val lead = if (state.carry != null) 1 else 0
    val landing = remember {
        if (state.landed == TodayState.CARRY) 0.takeIf { lead == 1 }
        else state.landed?.let { id -> stones.indexOfFirst { it.roundId == id && it.state == Stone.State.DONE } }?.takeIf { it >= 0 }?.plus(lead)
    }
    val sky = state.stars.isNotEmpty()
    val nextAt = stones.indexOfFirst { it.state == Stone.State.NEXT }
    val goal = if (state.carryFirst && landing == null) 0 else if (nextAt >= 0) nextAt + lead else if (sky) stones.size + lead else stones.lastIndex + lead
    var turned by remember { mutableStateOf(landing == null) }
    var burst by remember { mutableIntStateOf(0) }
    val road = remember { Animatable(if (landing == null) 1f else 0f) }
    val flight = remember { Animatable(if (landing == null) 1f else 0f) }
    val enter = remember { Animatable(if (motion && landing == null) 0f else 1f) }
    val scroll = rememberScrollState()

    LaunchedEffect(Unit) {
        state.onLanded()                                        // once, also when there was nothing to land on
        if (landing == null) {
            enter.animateTo(1f, tween(if (motion) 850 else 0, easing = LinearOutSlowInEasing))
            chick.land()
            return@LaunchedEffect
        }
        if (motion) delay(320)
        turned = true
        burst++
        feel.confirm()
        if (motion) delay(260)
        feel.play(Effect.Run)
        if (motion) {
            launch { road.animateTo(1f, tween(620, easing = FastOutSlowInEasing)) }
            delay(160)
            launch { chick.wing.animateTo(-42f, tween(120)); chick.wing.animateTo(12f, tween(140)); chick.wing.animateTo(-42f, tween(120)); chick.wing.animateTo(0f, tween(180)) }
            flight.animateTo(1f, tween(620, easing = FastOutSlowInEasing))
            chick.land()
        } else {
            road.snapTo(1f)
            flight.snapTo(1f)
        }
        if (nextAt >= 0 || landing < lead) feel.play(Effect.Chirp) else if (sky) state.onSky()
    }

    BoxWithConstraints(modifier.fillMaxWidth()) {
        val apart = 108.dp * LocalDensity.current.fontScale.coerceIn(1f, 1.4f)
        val count = lead + stones.size + if (sky) 1 else 0
        val width = maxWidth
        val view = maxHeight
        val spots = remember(count, width, apart) { PathShape.spots(count, width.value, apart.value) }
        val density = LocalDensity.current
        LaunchedEffect(goal, count) {
            val to = with(density) { (spots[goal].y.dp - view * 0.5f).toPx() }.roundToInt()
            if (landing != null && motion) scroll.animateScrollTo(to.coerceAtLeast(0), tween(900)) else scroll.scrollTo(to.coerceAtLeast(0))
        }
        Column(Modifier.fillMaxSize().verticalScroll(scroll)) {
            Box(Modifier.fillMaxWidth().height(apart * count + 24.dp)) {
                Road(spots, List(lead) { state.carry?.left?.isEmpty() == true } + stones.map { it.state == Stone.State.DONE }, landing, { road.value }, { enter.value })
                state.carry?.let { carry ->
                    Spot(spots[0], width, apart, { popped(enter.value, 0, count) }, label = { left -> CarryLabel(carry, left) },
                        onClick = { if (carry.left.isNotEmpty()) { feel.tick(); feel.play(Effect.Pop); state.onCarry() } }) { CarryStone(carry, goal == 0) }
                }
                stones.forEachIndexed { n, stone ->
                    val i = n + lead
                    val shown = if (i == landing && !turned) stone.copy(state = Stone.State.NEXT, right = null)
                        else if (n == nextAt && (goal < lead || landing != null && flight.value < 1f)) stone.copy(state = Stone.State.LATER) else stone
                    Spot(spots[i], width, apart, { popped(enter.value, i, count) }, label = { left -> StoneLabel(shown, left) },
                        onClick = { feel.tick(); feel.play(Effect.Pop); state.onRound(stone.roundId) }) {
                        RoundStone(shown, n + 1, if (i == landing) burst else 0)
                    }
                }
                if (sky) Spot(spots.last(), width, apart, { popped(enter.value, count - 1, count) }, label = { left -> SkyLabel(state.stars, left) },
                    onClick = { feel.tick(); state.onSky() }) { SkyStone(state.stars) }
                // Piyo: on the next stone, or on its way there.
                val from = landing?.let { spots[it] } ?: spots[goal]
                val onSkyStone = goal == stones.size + lead
                val size = if (onSkyStone) 52.dp else if (goal < lead) 48.dp else 70.dp
                // on the sky it sits at the rim, on the side away from the label above
                val rise = if (onSkyStone) SKY_STONE / 2 - 4.dp else 0.dp
                val aside = if (!onSkyStone) 0.dp else if (spots[goal].x < width.value / 2) (-34).dp else 34.dp
                Chick(chick, size, modifier = Modifier.offset {
                        val at = PathShape.flight(from, spots[goal], flight.value, 70f)
                        IntOffset((at.x.dp - size / 2 + aside * flight.value).roundToPx(), (at.y.dp - size / 2 - rise * flight.value).roundToPx())
                    }.graphicsLayer { val s = popped(enter.value, goal, count); scaleX = s; scaleY = s })
            }
        }
    }
}

/** How far a stone has popped up while the path comes in: one after the other, each a little past its size and back. */
private fun popped(enter: Float, i: Int, count: Int): Float {
    val t = ((enter * (count + 2) - i) / 2f).coerceIn(0f, 1f)
    return if (t >= 1f) 1f else (t + 0.35f * sin(t * PI.toFloat()) * t).coerceAtLeast(0f)
}

/** The road under the stones: lit behind a round played, with a glimmer travelling along it. */
@Composable
private fun Road(spots: List<Offset>, done: List<Boolean>, landing: Int?, fresh: () -> Float, enter: () -> Float) {
    val time = ticking()
    Canvas(Modifier.fillMaxSize()) {
        val points = spots.map { Offset(it.x.dp.toPx(), it.y.dp.toPx()) }
        val wide = Stroke(24.dp.toPx(), cap = StrokeCap.Round)
        val came = enter() * points.size
        points.zipWithNext().forEachIndexed { i, (a, b) ->
            val whole = Path().apply {
                moveTo(a.x, a.y)
                val bend = (b.y - a.y) * 0.62f
                cubicTo(a.x, a.y + bend, b.x, b.y - bend, b.x, b.y)
            }
            val measure = PathMeasure().apply { setPath(whole, false) }
            fun part(upTo: Float) = Path().also { measure.getSegment(0f, measure.length * upTo.coerceIn(0f, 1f), it, true) }
            val here = (came - i).coerceIn(0f, 1f)
            if (here <= 0f) return@forEachIndexed
            drawPath(part(here), PiyoTokens.line, style = wide)
            if (!done[i]) return@forEachIndexed
            val lit = if (i == landing) fresh() else here
            if (lit <= 0f) return@forEachIndexed
            val iris = Brush.linearGradient(*PiyoTokens.irisStops, start = a, end = b)
            drawPath(part(lit), iris, alpha = 0.18f, style = Stroke(40.dp.toPx(), cap = StrokeCap.Round))
            drawPath(part(lit), iris, style = wide)
            if (lit >= 1f && time.value > 0f) {
                val at = ((time.value * 0.32f + i * 0.37f) % 1.6f)
                if (at < 1f) drawCircle(Brush.radialGradient(listOf(PiyoTokens.ink.copy(alpha = 0.55f), PiyoTokens.ink.copy(alpha = 0f)),
                    measure.getPosition(measure.length * at), 16.dp.toPx()), 16.dp.toPx(), measure.getPosition(measure.length * at))
            }
        }
    }
}

/** One stone at its place, its label on the side with room; the whole row can be tapped. */
@Composable
private fun Spot(at: Offset, width: Dp, apart: Dp, scale: () -> Float, label: @Composable (Boolean) -> Unit, onClick: () -> Unit,
                 stone: @Composable () -> Unit) {
    val touch = remember { MutableInteractionSource() }
    val left = at.x > width.value / 2          // the stone is to the right, its label to the left
    val reach = 66.dp
    Box(Modifier.offset(y = at.y.dp - apart / 2).fillMaxWidth().height(apart).semantics(mergeDescendants = true) { }
        .clickable(touch, null, role = Role.Button, onClick = onClick)) {
        Box(Modifier.offset(x = at.x.dp - reach).size(reach * 2, apart).gives(touch).graphicsLayer { val s = scale(); scaleX = s; scaleY = s },
            contentAlignment = Alignment.Center) { stone() }
        Box(
            (if (left) Modifier.width(at.x.dp - reach - 14.dp).align(Alignment.CenterStart).offset(x = 14.dp)
            else Modifier.offset(x = at.x.dp + reach).width(width - at.x.dp - reach - 14.dp)).height(apart)
                .graphicsLayer { alpha = scale().coerceIn(0f, 1f) },
            contentAlignment = if (left) Alignment.CenterEnd else Alignment.CenterStart,
        ) { label(left) }
    }
}

@Composable
private fun RoundStone(stone: Stone, number: Int, burst: Int) {
    val time = ticking()
    when (stone.state) {
        Stone.State.DONE -> Box(Modifier.size(STONE), contentAlignment = Alignment.Center) {
            Box(Modifier.fillMaxSize().clip(CircleShape).background(PiyoTokens.ok), contentAlignment = Alignment.Center) {
                PiyoIcon(Icon.Tick, PiyoTokens.bg, 40.dp, stroke = 2.6f)
            }
            Burst(burst, reach = 1.25f, count = 22)
        }
        Stone.State.NEXT -> Box(Modifier.size(NEXT_STONE), contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize()) {
                val wave = (time.value / 2.4f) % 1f
                if (time.value > 0f) drawCircle(PiyoTokens.accent.copy(alpha = 0.45f * (1f - wave)), size.minDimension / 2 * (1f + 0.22f * wave),
                    style = Stroke(2.dp.toPx()))
            }
            Box(Modifier.fillMaxSize().clip(CircleShape).background(PiyoTokens.raised).border(if (stone.begun != null) 6.dp else 3.5.dp, if (stone.begun != null) PiyoTokens.lineHi else PiyoTokens.accent, CircleShape))
            Canvas(Modifier.fillMaxSize()) { begun(stone, 6.dp) }
        }
        Stone.State.LATER -> Box(Modifier.size(STONE).clip(CircleShape).background(PiyoTokens.slab).border(2.5.dp, PiyoTokens.lineHi, CircleShape),
            contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize()) { begun(stone, 5.dp) }
            Text(number.toString(), color = PiyoTokens.inkDim, fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
        }
    }
}

@Composable
private fun StoneLabel(stone: Stone, left: Boolean) {
    val next = stone.state == Stone.State.NEXT
    Column(verticalArrangement = Arrangement.spacedBy(2.dp), horizontalAlignment = if (left) Alignment.End else Alignment.Start) {
        Text(stoneName(stone), color = if (stone.state == Stone.State.LATER) PiyoTokens.inkDim else PiyoTokens.ink, fontSize = if (next) 22.sp else 19.sp,
            lineHeight = 25.sp, fontWeight = FontWeight.SemiBold, textAlign = if (left) TextAlign.End else TextAlign.Start, maxLines = 2)
        Text(
            if (stone.begun != null) pluralStringResource(R.plurals.stone_begun, stone.items, stone.begun, stone.items)
            else if (stone.state != Stone.State.DONE) stone.title
            else if (stone.right == null) stringResource(R.string.round_done)
            else pluralStringResource(R.plurals.stone_right, stone.items, stone.right, stone.items),
            color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 18.sp, textAlign = if (left) TextAlign.End else TextAlign.Start,
            maxLines = 2, overflow = TextOverflow.Ellipsis,
        )
    }
}

/** The words that come back, before the day's own rounds: smaller, and warm. */
@Composable
private fun CarryStone(carry: Carry, piyoIsHere: Boolean) {
    Box(Modifier.size(70.dp).clip(CircleShape).background(PiyoTokens.slab).border(2.5.dp, PiyoTokens.warn, CircleShape), contentAlignment = Alignment.Center) {
        if (!piyoIsHere) PiyoIcon(if (carry.left.isEmpty()) Icon.Tick else Icon.Today, PiyoTokens.warn, 32.dp, stroke = 2.2f)
    }
}

@Composable
private fun CarryLabel(carry: Carry, left: Boolean) {
    Column(horizontalAlignment = if (left) Alignment.End else Alignment.Start) {
        Text(stringResource(if (carry.yesterday) R.string.carry_yesterday else R.string.carry_earlier), color = PiyoTokens.ink, fontSize = 19.sp,
            fontWeight = FontWeight.SemiBold)
        Text(if (carry.left.isEmpty()) stringResource(R.string.round_done) else pluralStringResource(R.plurals.carry_words, carry.left.size, carry.left.size),
            color = PiyoTokens.inkDim, fontSize = 14.sp)
    }
}

/** The day's sky in small, at the road's end. */
@Composable
private fun SkyStone(stars: List<Star>) {
    val time = ticking()
    val all = stars.all { it.lit }
    Canvas(Modifier.requiredSize(SKY_STONE).clip(CircleShape).background(PiyoTokens.cut)
        .border(2.5.dp, if (all) PiyoTokens.iris else SolidColor(PiyoTokens.lineHi), CircleShape)) {
        val few = stars.take(24)
        fun at(star: Star) = Offset(size.width * (0.2f + 0.6f * star.x), size.height * (0.22f + 0.56f * star.y * stars.size / few.size.coerceAtLeast(1)).coerceAtMost(0.8f))
        few.zipWithNext().forEach { (a, b) ->
            if (a.lit && b.lit) drawLine(PiyoTokens.accent.copy(alpha = 0.6f), at(a), at(b), 1.2.dp.toPx())
        }
        few.forEachIndexed { i, star ->
            val shine = 0.8f + 0.2f * sin(time.value * 1.7f + i)
            if (star.lit) {
                drawCircle(PiyoTokens.accent.copy(alpha = 0.25f * shine), 6.5.dp.toPx(), at(star))
                drawCircle(if (star.kinds.isEmpty()) PiyoTokens.warn else PiyoTokens.ink, 2.6.dp.toPx(), at(star))
            } else drawCircle(PiyoTokens.inkFaint, 2.2.dp.toPx(), at(star), style = Stroke(1.dp.toPx()))
        }
    }
}

@Composable
private fun SkyLabel(stars: List<Star>, left: Boolean) {
    Column(horizontalAlignment = if (left) Alignment.End else Alignment.Start) {
        Text(stringResource(R.string.sky_yours), color = PiyoTokens.ink, fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
        Text(pluralStringResource(R.plurals.sky_lit, stars.size, stars.count { it.lit }, stars.size), color = PiyoTokens.inkDim, fontSize = 14.sp,
            textAlign = if (left) TextAlign.End else TextAlign.Start)
    }
}
