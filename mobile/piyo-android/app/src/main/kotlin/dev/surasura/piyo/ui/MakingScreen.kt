package dev.surasura.piyo.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.audio.Effect
import dev.surasura.piyo.sync.Days
import dev.surasura.piyo.sync.JobDay
import dev.surasura.piyo.sync.JobView
import dev.surasura.piyo.sync.Preview
import kotlinx.coroutines.delay

/** What the question before making days again shows: the days asked for, and all that changed. */
class RedoState(
    val dates: List<String>,
    /** Every day to make when they are made together; the same as [dates] when no other day changed. */
    val together: List<String>,
    /** Today's pack is among them and has rounds played. */
    val playedToday: Boolean,
    /** Yes was said and the PC is being asked. */
    val sending: Boolean,
    val problem: String?,
    val onYes: (List<String>) -> Unit = {},
    val onNo: () -> Unit = {},
)

/** The question before any day is made again, as a sheet from below. */
@Composable
fun RedoSheet(state: RedoState) {
    val motion = motionOn()
    val feel = LocalFeel.current
    val up = remember { Animatable(if (motion) 0f else 1f) }
    LaunchedEffect(Unit) { up.animateTo(1f, spring(0.82f, Spring.StiffnessMediumLow)) }
    val yes = { dates: List<String> ->
        feel.confirm()
        feel.play(Effect.Go)
        state.onYes(dates)
    }
    Box(Modifier.fillMaxSize().graphicsLayer { alpha = up.value.coerceIn(0f, 1f) }.background(PiyoTokens.bg.copy(alpha = 0.72f))
        .pointerInput(Unit) { detectTapGestures { if (!state.sending) state.onNo() } })
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomCenter) {
        val shape = RoundedCornerShape(topStart = 26.dp, topEnd = 26.dp)
        Column(Modifier.graphicsLayer { translationY = (1f - up.value) * size.height }.fillMaxWidth().clip(shape).background(PiyoTokens.frame)
            .border(1.dp, PiyoTokens.lineHi, shape).pointerInput(Unit) { detectTapGestures { } }.verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val one = state.dates.singleOrNull()
            Text(if (one != null) stringResource(R.string.redo_one, DayNames.weekday(one) + " " + DayNames.number(one))
                else pluralStringResource(R.plurals.redo_many, state.dates.size, state.dates.size),
                color = PiyoTokens.ink, fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold)
            Promise(if (state.dates.size == 1) R.string.redo_new else R.string.redo_new_days)
            Promise(R.string.redo_old_stays)
            Promise(if (state.playedToday) R.string.redo_played_today else R.string.redo_played)
            val others = state.together - state.dates.toSet()
            if (others.isNotEmpty()) WarnPanel {
                Text(pluralStringResource(R.plurals.redo_others, others.size, others.size), color = PiyoTokens.warn, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                Text(stringResource(R.string.redo_others_why), color = PiyoTokens.ink, fontSize = 15.sp, lineHeight = 22.sp)
            }
            state.problem?.let { Text(it, color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 22.sp) }
            val all = state.together
            PiyoButton(
                if (state.sending) stringResource(R.string.redo_sending)
                else if (others.isNotEmpty()) pluralStringResource(R.plurals.redo_all, all.size, all.size)
                else if (all.size == 1) stringResource(R.string.redo_yes)
                else pluralStringResource(R.plurals.days_redo, all.size, all.size),
                { yes(all) }, Modifier.fillMaxWidth(), enabled = !state.sending, main = true, detail = pluralStringResource(R.plurals.redo_cost, Days.minutes(all.size), Days.minutes(all.size)),
            )
            if (others.isNotEmpty()) PiyoButton(
                if (one != null) stringResource(R.string.redo_only, DayNames.weekday(one)) else pluralStringResource(R.plurals.redo_only_these, state.dates.size, state.dates.size),
                { yes(state.dates) }, Modifier.fillMaxWidth(), enabled = !state.sending)
            Text(stringResource(R.string.cancel), color = PiyoTokens.inkDim, fontSize = 16.sp, textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().clip(BUTTON_SHAPE).clickable(enabled = !state.sending, role = Role.Button, onClick = state.onNo).padding(12.dp))
        }
    }
}

@Composable
private fun Promise(text: Int) {
    Row {
        Box(Modifier.padding(top = 2.dp)) { PiyoIcon(Icon.Tick, PiyoTokens.ok, 20.dp) }
        Spacer(Modifier.width(12.dp))
        Text(stringResource(text), color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 23.sp)
    }
}

class MakingState(
    val job: JobView?,
    /** The days whose old pack is still there. */
    val again: Set<String>,
    val problem: String?,
    val onRetry: (String) -> Unit = {},
    /** Leaves the days that failed as they are, and says no more about them. */
    val onLeave: () -> Unit = {},
    val onBack: () -> Unit = {},
)

/** Days being made on the PC: a ring with a part a day, and each day's state in words. */
@Composable
fun MakingScreen(state: MakingState) {
    val feel = LocalFeel.current
    val chick = rememberChick()
    val days = state.job?.days.orEmpty()
    val ready = days.count { it.state == "done" }
    var seen by remember { mutableIntStateOf(ready) }
    var burst by remember { mutableIntStateOf(0) }
    LaunchedEffect(ready) {
        val more = ready > seen
        seen = ready
        if (!more) return@LaunchedEffect
        burst++
        feel.confirm()
        feel.play(if (ready == days.size) Effect.Chord else Effect.Bell)
        chick.hop(if (ready == days.size) 3 else 1)
    }
    Column(Modifier.fillMaxSize()) {
        BackRow(stringResource(R.string.days_title), state.onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Ring(days, chick, burst)
            Spacer(Modifier.height(18.dp))
            Text(if (days.isNotEmpty() && ready == days.size) stringResource(R.string.making_all_ready)
                else pluralStringResource(R.plurals.making_ready, days.size, ready, days.size),
                color = PiyoTokens.ink, fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
            val left = Days.minutesLeft(state.job)
            if (left > 0) Text(pluralStringResource(R.plurals.making_left, left, left), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp, textAlign = TextAlign.Center)
            state.problem?.let { Text(it, color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 22.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 8.dp)) }
            Spacer(Modifier.height(16.dp))
            days.forEach { MakingLine(it, it.date in state.again, state.onRetry) }
        }
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.job?.running == false && ready < days.size) PiyoButton(stringResource(R.string.making_leave), state.onLeave, Modifier.fillMaxWidth())
            PiyoButton(stringResource(R.string.making_back), state.onBack, Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun Ring(days: List<JobDay>, chick: ChickPose, burst: Int) {
    val motion = motionOn()
    val time = ticking()
    val feel = LocalFeel.current
    val grow = remember { Animatable(if (motion) 0.15f else 1f) }
    LaunchedEffect(Unit) { grow.animateTo(1f, spring(0.6f, Spring.StiffnessLow)) }
    val now = days.firstOrNull { it.state == "writing" || it.state == "voices" } ?: days.firstOrNull { it.state == "waiting" }
    val filled = days.map { day -> animateFloatAsState(Days.share(day.state), tween(if (motion) 900 else 0, easing = FastOutSlowInEasing), label = day.date) }
    Box(Modifier.size(290.dp).graphicsLayer { scaleX = grow.value; scaleY = grow.value; transformOrigin = TransformOrigin(0.5f, 1f) }, contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize().padding(16.dp)) {
            if (days.isEmpty()) return@Canvas
            val thick = 14.dp.toPx()
            val part = 360f / days.size
            val gap = if (days.size == 1) 0f else (part * 0.22f).coerceAtMost(16f)
            val iris = Brush.linearGradient(*PiyoTokens.irisStops, start = Offset(0f, size.height), end = Offset(size.width, 0f))
            fun arc(brush: Brush?, from: Float, sweep: Float, faint: Float = 1f) {
                val stroke = Stroke(thick, cap = StrokeCap.Round)
                if (brush == null) drawArc(PiyoTokens.line, from, sweep, false, style = stroke)
                else drawArc(brush, from, sweep, false, alpha = faint, style = stroke)
            }
            days.forEachIndexed { i, day ->
                val from = -90f + part * i + gap / 2
                val sweep = part - gap
                arc(null, from, sweep)
                if (day.state == "failed") drawArc(PiyoTokens.warn, from, sweep, false, alpha = 0.7f, style = Stroke(thick, cap = StrokeCap.Round))
                val full = filled[i].value
                if (full > 0f) arc(iris, from, sweep * full)
                if (day == now && time.value > 0f) {
                    val at = from + sweep * ((time.value * 0.45f) % 1f)
                    drawArc(PiyoTokens.ink, at, (sweep * 0.06f).coerceAtLeast(1f), false, alpha = 0.35f, style = Stroke(thick, cap = StrokeCap.Round))
                }
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Chick(chick, 92.dp, Modifier.clickable(remember { MutableInteractionSource() }, null) { chick.tapped(feel) })
            if (now != null) {
                Text(DayNames.number(now.date), color = PiyoTokens.ink, fontSize = 54.sp, lineHeight = 58.sp, fontWeight = FontWeight.Bold)
                Text(stateName(now, false), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 20.sp, textAlign = TextAlign.Center, modifier = Modifier.widthIn(max = 180.dp))
            }
        }
        Burst(burst, count = 34, reach = 0.72f)
    }
}

@Composable
private fun stateName(day: JobDay, again: Boolean): String = stringResource(when (day.state) {
    "waiting" -> if (again) R.string.making_waiting_again else R.string.prepare_waiting
    "writing" -> R.string.making_writing
    "voices" -> R.string.making_voices
    "done" -> R.string.making_done
    else -> if (again) R.string.making_failed_again else R.string.making_failed
})

@Composable
private fun MakingLine(day: JobDay, again: Boolean, onRetry: (String) -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
        Row(Modifier.padding(vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
            val colour = when (day.state) { "done" -> PiyoTokens.ok; "failed" -> PiyoTokens.warn; "waiting" -> PiyoTokens.inkFaint; else -> PiyoTokens.ink }
            Text(DayNames.number(day.date), color = colour, fontSize = 28.sp, fontWeight = FontWeight.Bold, modifier = Modifier.widthIn(min = 60.dp))
            Column(Modifier.weight(1f).padding(end = 10.dp)) {
                Text(stateName(day, again), color = if (day.state == "waiting") PiyoTokens.inkDim else PiyoTokens.ink, fontSize = 16.sp, lineHeight = 22.sp)
                if (day.state == "failed") day.why?.let { Text(it, color = PiyoTokens.warn, fontSize = 14.sp, lineHeight = 20.sp) }
            }
            if (day.state == "done") PiyoIcon(Icon.Tick, PiyoTokens.ok, 22.dp)
            if (day.state == "failed") PiyoButton(stringResource(R.string.try_again_plain), { onRetry(day.date) }, Modifier.width(120.dp))
        }
    }
}

class AddDaysState(
    val days: Int,
    val today: Boolean,
    /** Whether the first new day may be today: no day has a pack yet. */
    val mayStartToday: Boolean,
    val preview: Preview?,
    val problem: String?,
    val sending: Boolean,
    val onDays: (Int) -> Unit = {},
    val onToday: (Boolean) -> Unit = {},
    val onMake: () -> Unit = {},
    val onBack: () -> Unit = {},
)

/** How many more days to make, after the last one made; far ahead gets a warning, never a stop. */
@Composable
fun AddDaysScreen(state: AddDaysState) {
    val feel = LocalFeel.current
    val far = Days.far(state.days)
    var was by remember { mutableStateOf(far) }
    LaunchedEffect(far) {
        if (far && !was) feel.play(Effect.Low)
        was = far
    }
    val dates = state.preview?.days.orEmpty()
    Column(Modifier.fillMaxSize()) {
        BackRow(stringResource(R.string.days_title), state.onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
            BigNumber(state.days.toString(), pluralStringResource(R.plurals.add_more, state.days),
                if (dates.isEmpty()) stringResource(R.string.prepare_reading)
                else if (dates.size == 1) DayNames.short(dates[0].date)
                else stringResource(R.string.add_range, DayNames.short(dates.first().date), DayNames.short(dates.last().date)))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PiyoButton("−", { state.onDays(state.days - 1) }, Modifier.weight(1f), enabled = state.days > 1)
                listOf(1, 3, 5, 7).forEach { n -> PiyoButton(n.toString(), { feel.tick(); state.onDays(n) }, Modifier.weight(1f), main = state.days == n) }
                PiyoButton("+", { state.onDays(state.days + 1) }, Modifier.weight(1f), enabled = state.days < 14)
            }
            if (state.mayStartToday) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PiyoButton(stringResource(R.string.prepare_today), { state.onToday(true) }, Modifier.weight(1f), main = state.today)
                PiyoButton(stringResource(R.string.prepare_tomorrow), { state.onToday(false) }, Modifier.weight(1f), main = !state.today)
            }
            DayBars(state)
            val quiet = !motionOn()
            AnimatedVisibility(far, enter = if (quiet) fadeIn(tween(0)) else fadeIn() + expandVertically(spring(0.7f, Spring.StiffnessMediumLow)),
                exit = if (quiet) fadeOut(tween(0)) else fadeOut() + shrinkVertically()) {
                WarnPanel {
                    Text(stringResource(R.string.add_far), color = PiyoTokens.warn, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                    Text(stringResource(R.string.add_far_why), color = PiyoTokens.ink, fontSize = 15.sp, lineHeight = 22.sp)
                }
            }
            state.problem?.let { Text(it, color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 22.sp) }
            if (state.preview?.anything == false) Text(stringResource(R.string.add_nothing), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        }
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val preview = state.preview
            PiyoButton(if (state.sending) stringResource(R.string.redo_sending) else pluralStringResource(R.plurals.add_make, state.days, state.days),
                { feel.confirm(); feel.play(Effect.Go); state.onMake() }, Modifier.fillMaxWidth(), enabled = preview?.anything == true && !state.sending, main = true,
                detail = preview?.let { p ->
                    val new = p.days.sumOf { it.new }
                    stringResource(R.string.add_cost, pluralStringResource(R.plurals.prepare_new, new, new), minutes(p.minutes))
                } ?: stringResource(R.string.prepare_reading))
            if (far) PiyoButton(pluralStringResource(R.plurals.add_near, Days.NEAR, Days.NEAR), { state.onDays(Days.NEAR) }, Modifier.fillMaxWidth())
        }
    }
}

/** A bar a day with its new words: green the nearest days, orange those far ahead, which tip up when they come. */
@Composable
private fun DayBars(state: AddDaysState) {
    val motion = motionOn()
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(if (state.days > 9) 3.dp else 7.dp), verticalAlignment = Alignment.Bottom) {
        repeat(state.days) { i ->
            val day = state.preview?.days?.getOrNull(i)
            val rise = remember { Animatable(if (motion) 0f else 1f) }
            LaunchedEffect(Unit) {
                if (!motion) return@LaunchedEffect
                delay(40L * i)
                rise.animateTo(1f, spring(0.5f, Spring.StiffnessMediumLow))
            }
            Column(Modifier.weight(1f).widthIn(max = 72.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.graphicsLayer {
                    transformOrigin = TransformOrigin(0.5f, 1f)
                    scaleY = rise.value
                    if (i >= Days.NEAR) rotationZ = (1f - rise.value) * 24f
                }.fillMaxWidth().height(76.dp).clip(RoundedCornerShape(8.dp)).background(if (i < Days.NEAR) PiyoTokens.ok else PiyoTokens.warn),
                    contentAlignment = Alignment.Center) {
                    if (day != null && state.days <= 9) Text(day.new.toString(), color = PiyoTokens.bg, fontSize = 18.sp, fontWeight = FontWeight.Bold, maxLines = 1)
                }
                Spacer(Modifier.height(5.dp))
                Text(day?.let { DayNames.number(it.date) } ?: " ", color = PiyoTokens.inkDim, fontSize = 13.sp, maxLines = 1)
            }
        }
    }
}
