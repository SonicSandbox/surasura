package dev.surasura.piyo.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.sync.DayRow
import dev.surasura.piyo.sync.DayState
import dev.surasura.piyo.sync.Days
import dev.surasura.piyo.sync.JobView
import kotlinx.coroutines.delay

/** What the screens about days show, and what the learner can do there. */
class DaysState(
    val rows: List<DayRow>,
    /** Anki's day now, YYYY-MM-DD. */
    val today: String,
    /** Rounds done and in all in today's pack. */
    val todayDone: Pair<Int, Int>?,
    val linked: Boolean,
    /** The PC is being asked. */
    val asking: Boolean,
    /** Why the days couldn't be checked, in the PC's words. */
    val why: String?,
    /** The PC's Surasura is too old to say. */
    val oldPc: Boolean,
    val job: JobView?,
    val onDay: (String) -> Unit = {},
    val onRedo: (List<String>) -> Unit = {},
    val onPlay: (DayRow) -> Unit = {},
    val onAdd: () -> Unit = {},
    val onMaking: () -> Unit = {},
    val onLink: () -> Unit = {},
    val onBack: () -> Unit = {},
)

/** Days: every day that has a pack, and which of them no longer match Anki's order. */
@Composable
fun DaysScreen(state: DaysState) {
    val changed = Days.changed(state.rows)
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 14.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.days_title), color = PiyoTokens.ink, fontSize = 32.sp, lineHeight = 38.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            if (state.linked && state.job?.running != true) PiyoButton(stringResource(R.string.days_add), state.onAdd, Modifier.width(128.dp))
        }
        LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(bottom = 20.dp)) {
            item {
                Column(Modifier.padding(horizontal = 20.dp).padding(bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    val job = state.job
                    if (job != null) JobPanel(job, state.onMaking)
                    if (changed.isNotEmpty() && !state.oldPc && job?.running != true) ChangedPanel(changed.size) { state.onRedo(changed.take(Days.MOST).map { it.date }) }
                    when {
                        !state.linked -> {
                            Text(stringResource(R.string.days_unlinked), color = PiyoTokens.inkDim, fontSize = 16.sp, lineHeight = 24.sp)
                            PiyoButton(stringResource(R.string.link_pc), state.onLink, Modifier.fillMaxWidth(), main = true)
                        }
                        state.asking -> Text(stringResource(R.string.days_asking), color = PiyoTokens.inkDim, fontSize = 15.sp)
                        state.oldPc -> Text(stringResource(R.string.days_old_pc), color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 22.sp)
                        state.why != null -> Text(state.why, color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 22.sp)
                        state.rows.isEmpty() -> Text(stringResource(R.string.days_none), color = PiyoTokens.inkDim, fontSize = 16.sp, lineHeight = 24.sp)
                    }
                }
            }
            itemsIndexed(state.rows, key = { _, row -> row.date }) { i, row -> DayLine(row, state, i) }
        }
    }
}

/** A panel that waits for a decision. */
@Composable
fun WarnPanel(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().clip(SLAB_SHAPE).background(PiyoTokens.warn.copy(alpha = 0.08f)).border(1.dp, PiyoTokens.warn.copy(alpha = 0.4f), SLAB_SHAPE)
        .padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
}

@Composable
private fun ChangedPanel(count: Int, onRedo: () -> Unit) {
    WarnPanel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(countUp(count).toString(), color = PiyoTokens.warn, fontSize = 64.sp, lineHeight = 66.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.width(16.dp))
            Text(pluralStringResource(R.plurals.days_changed, count), color = PiyoTokens.ink, fontSize = 20.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold)
        }
        Text(stringResource(R.string.days_changed_why), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        val now = count.coerceAtMost(Days.MOST)
        PiyoButton(pluralStringResource(R.plurals.days_redo, now, now), onRedo, Modifier.fillMaxWidth(), main = true, detail = pluralStringResource(R.plurals.days_about, Days.minutes(now), Days.minutes(now)))
    }
}

@Composable
fun minutes(n: Int): String = pluralStringResource(R.plurals.days_minutes, n, n)

@Composable
private fun JobPanel(job: JobView, onMaking: () -> Unit) {
    val ready = job.days.count { it.state == "done" }
    val failed = job.days.count { it.state == "failed" }
    val touch = remember { MutableInteractionSource() }
    Row(Modifier.fillMaxWidth().gives(touch).clip(SLAB_SHAPE).background(PiyoTokens.slab).border(1.dp, PiyoTokens.lineHi, SLAB_SHAPE)
        .clickable(touch, null, role = Role.Button, onClick = onMaking).padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
        ProgressRing(ready, job.days.size, 44.dp)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(
                if (job.running) pluralStringResource(R.plurals.days_making, job.days.size, job.days.size)
                else if (failed > 0) pluralStringResource(R.plurals.days_failed, failed, failed)
                else stringResource(R.string.making_all_ready),
                color = if (failed > 0 && !job.running) PiyoTokens.warn else PiyoTokens.ink, fontSize = 17.sp, lineHeight = 23.sp, fontWeight = FontWeight.SemiBold,
            )
            Text(pluralStringResource(R.plurals.making_ready, job.days.size, ready, job.days.size), color = PiyoTokens.inkDim, fontSize = 14.sp)
        }
    }
}

@Composable
private fun DayLine(row: DayRow, state: DaysState, index: Int) {
    val motion = motionOn()
    val come = remember { Animatable(if (motion) 0f else 1f) }
    LaunchedEffect(Unit) {
        if (!motion) return@LaunchedEffect
        delay(45L * index.coerceAtMost(8))
        come.animateTo(1f, spring(0.8f, Spring.StiffnessMediumLow))
    }
    val (text, colour) = stateOf(row, state)
    Column(Modifier.graphicsLayer { alpha = come.value.coerceIn(0f, 1f); translationY = (1f - come.value) * 24.dp.toPx() }
        .clickable(role = Role.Button) { state.onDay(row.date) }) {
        Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
        Row(Modifier.padding(horizontal = 20.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(DayNames.number(row.date), color = if (changes(row)) PiyoTokens.warn else PiyoTokens.ink, fontSize = 38.sp, lineHeight = 42.sp,
                fontWeight = FontWeight.Bold, modifier = Modifier.widthIn(min = 72.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Row {
                    Text(stringResource(R.string.days_line, DayNames.weekdayShort(row.date)), color = PiyoTokens.ink, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                    Text(text, color = colour, fontSize = 15.sp)
                }
                if (row.words.isNotEmpty()) Text(row.words.joinToString("、"), color = PiyoTokens.inkDim, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

private fun changes(row: DayRow) = row.state is DayState.Moved || row.state is DayState.Added

/** A day's state in words, and the colour that goes with them. */
@Composable
private fun stateOf(row: DayRow, state: DaysState): Pair<String, Color> = when (val s = row.state) {
    is DayState.Moved -> pluralStringResource(R.plurals.day_moved, s.of, s.count, s.of) to PiyoTokens.warn
    is DayState.Added -> pluralStringResource(R.plurals.day_added, s.count, s.count) to PiyoTokens.warn
    DayState.OnPc -> stringResource(R.string.day_on_pc) to PiyoTokens.accent
    DayState.Matches, DayState.NotChecked -> {
        val done = state.todayDone
        if (row.date == state.today && done != null) pluralStringResource(R.plurals.day_today, done.second, done.first, done.second) to PiyoTokens.ok
        else if (s == DayState.Matches) stringResource(R.string.day_matches) to PiyoTokens.ok
        else stringResource(R.string.day_not_checked) to PiyoTokens.inkDim
    }
}

/** One day: the words that left it, those that come instead, those that stay; made again from here, or played as it is. */
@Composable
fun DayScreen(row: DayRow, state: DaysState) {
    Column(Modifier.fillMaxSize()) {
        BackRow(stringResource(R.string.days_title), state.onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(20.dp)) {
            val (text, colour) = stateOf(row, state)
            BigNumber(DayNames.number(row.date), DayNames.weekday(row.date), text, colour)
            val check = row.check
            if (check == null || row.state == DayState.OnPc) Words(R.string.day_words, row.words, Kind.STAY)
            else {
                Words(R.string.day_gone, check.moved, Kind.GONE)
                Words(R.string.day_new, check.new, Kind.NEW)
                Words(if (check.moved.isEmpty() && check.new.isEmpty()) R.string.day_words else R.string.day_stay, check.stay, Kind.STAY)
            }
            Spacer(Modifier.height(4.dp))
        }
        Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.job?.running == true) PiyoButton(stringResource(R.string.day_making), state.onMaking, Modifier.fillMaxWidth())
            else if (state.linked && !state.oldPc) PiyoButton(stringResource(R.string.day_redo), { state.onRedo(listOf(row.date)) }, Modifier.fillMaxWidth(), main = true,
                detail = pluralStringResource(R.plurals.days_about, Days.minutes(1), Days.minutes(1)))
            if (row.here) PiyoButton(stringResource(R.string.day_play), { state.onPlay(row) }, Modifier.fillMaxWidth())
        }
    }
}

/** A huge number with a line or two beside its foot. */
@Composable
fun BigNumber(number: String, title: String, detail: String, colour: Color = PiyoTokens.inkDim) {
    val motion = motionOn()
    val come = remember(number) { Animatable(if (motion) 0.7f else 1f) }
    LaunchedEffect(number) { come.animateTo(1f, spring(0.5f, Spring.StiffnessMediumLow)) }
    Row(verticalAlignment = Alignment.Bottom) {
        Text(number, color = PiyoTokens.ink, fontSize = 112.sp, lineHeight = 112.sp, fontWeight = FontWeight.Bold,
            modifier = Modifier.graphicsLayer { scaleX = come.value; scaleY = come.value })
        Spacer(Modifier.width(16.dp))
        Column(Modifier.padding(bottom = 16.dp)) {
            Text(title, color = PiyoTokens.ink, fontSize = 24.sp, lineHeight = 30.sp, fontWeight = FontWeight.SemiBold)
            Text(detail, color = colour, fontSize = 16.sp, lineHeight = 22.sp)
        }
    }
}

private enum class Kind { GONE, NEW, STAY }

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Words(title: Int, words: List<String>, kind: Kind) {
    if (words.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(stringResource(title), color = if (kind == Kind.NEW) PiyoTokens.accent else PiyoTokens.inkDim, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            words.forEachIndexed { i, word -> Chip(word, kind, i) }
        }
    }
}

/** A word: one that leaves the day slides off to its faded place, one that comes in pops up. */
@Composable
private fun Chip(word: String, kind: Kind, index: Int) {
    val motion = motionOn() && kind != Kind.STAY
    val t = remember { Animatable(if (motion) 0f else 1f) }
    LaunchedEffect(Unit) {
        if (!motion) return@LaunchedEffect
        delay((if (kind == Kind.GONE) 200L else 450L) + 45L * index.coerceAtMost(14))
        if (kind == Kind.GONE) t.animateTo(1f, tween(380)) else t.animateTo(1f, spring(0.45f, Spring.StiffnessMedium))
    }
    val colour = when (kind) { Kind.GONE -> PiyoTokens.line; Kind.NEW -> PiyoTokens.accent; Kind.STAY -> PiyoTokens.lineHi }
    Text(word, color = if (kind == Kind.GONE) PiyoTokens.inkFaint else PiyoTokens.ink, fontSize = 17.sp, lineHeight = 24.sp,
        textDecoration = if (kind == Kind.GONE) TextDecoration.LineThrough else null,
        modifier = Modifier.graphicsLayer {
            if (kind == Kind.NEW) { scaleX = t.value; scaleY = t.value; alpha = t.value.coerceIn(0f, 1f) }
            if (kind == Kind.GONE) { translationX = kotlin.math.sin(t.value * Math.PI).toFloat() * 14.dp.toPx() }
        }.clip(BUTTON_SHAPE).background(if (kind == Kind.GONE) PiyoTokens.bg else PiyoTokens.raised).border(1.dp, colour, BUTTON_SHAPE)
            .padding(horizontal = 12.dp, vertical = 7.dp))
}

/** The way back, named by where it leads. */
@Composable
fun BackRow(to: String, onBack: () -> Unit) {
    Row(Modifier.padding(start = 8.dp, top = 6.dp, bottom = 4.dp).clip(BUTTON_SHAPE).clickable(role = Role.Button, onClick = onBack).padding(end = 14.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(44.dp), contentAlignment = Alignment.Center) { PiyoIcon(Icon.Back, PiyoTokens.inkDim, 22.dp) }
        Text(to, color = PiyoTokens.inkDim, fontSize = 16.sp)
    }
}
