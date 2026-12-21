package dev.surasura.piyo.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.sync.JobDay
import dev.surasura.piyo.sync.JobView
import dev.surasura.piyo.sync.Preview

/** What Prepare packs shows, and what the learner can do there. */
class PrepareState(
    val days: Int,
    val today: Boolean,
    val preview: Preview?,
    val job: JobView?,
    val problem: String?,
    val onDays: (Int) -> Unit,
    val onToday: (Boolean) -> Unit,
    val onPrepare: () -> Unit,
    val onRetry: (String) -> Unit,
    /** Leaves a finished job's days for the form, to prepare other days. */
    val onMore: () -> Unit = {},
    /** The days from today on that already have a pack (YYYY-MM-DD): new days come after them. */
    val done: List<String> = emptyList(),
    val onSync: () -> Unit,
    val onClose: () -> Unit,
)

/** Prepare packs: how many days ahead, from tomorrow or today, what each day holds; then each day's state. */
@Composable
fun PrepareScreen(state: PrepareState) {
    Overlay {
        Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Text(stringResource(R.string.prepare_title), color = PiyoTokens.ink, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
            val job = state.job
            if (job != null && (job.running || job.days.any { it.state == "failed" })) {
                job.days.forEach { DayState(it, state.onRetry) }
                if (!job.running) PiyoButton(stringResource(R.string.prepare_new), state.onMore, Modifier.fillMaxWidth())
            } else {
                if (job != null) {
                    Text(stringResource(R.string.prepare_all_done), color = PiyoTokens.ok, fontSize = 15.sp, lineHeight = 22.sp)
                    PiyoButton(stringResource(R.string.sync), state.onSync, Modifier.fillMaxWidth(), main = true)
                }
                Text(stringResource(R.string.prepare_help), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
                if (state.done.isNotEmpty()) {
                    Text(stringResource(R.string.prepare_ready), color = PiyoTokens.inkDim, fontSize = 14.sp)
                    state.done.forEach { date ->
                        Text("✓ " + shownDay(date), color = PiyoTokens.ok, fontSize = 15.sp)
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(1, 3, 5, 7).forEach { n ->
                        PiyoButton(n.toString(), { state.onDays(n) }, Modifier.weight(1f), main = state.days == n)
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PiyoButton("−", { state.onDays(state.days - 1) }, Modifier.width(56.dp), enabled = state.days > 1)
                    Text(pluralStringResource(R.plurals.prepare_days, state.days, state.days), color = PiyoTokens.ink,
                        fontSize = 17.sp, modifier = Modifier.weight(1f))
                    PiyoButton("+", { state.onDays(state.days + 1) }, Modifier.width(56.dp), enabled = state.days < 14)
                }
                if (state.done.isEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PiyoButton(stringResource(R.string.prepare_tomorrow), { state.onToday(false) }, Modifier.weight(1f), main = !state.today)
                    PiyoButton(stringResource(R.string.prepare_today), { state.onToday(true) }, Modifier.weight(1f), main = state.today)
                }
                val preview = state.preview
                if (preview == null && state.problem == null) {
                    Text(stringResource(R.string.prepare_reading), color = PiyoTokens.inkDim, fontSize = 14.sp)
                }
                preview?.days?.forEach { day ->
                    Text(
                        stringResource(R.string.prepare_row, shownDay(day.date),
                            pluralStringResource(R.plurals.prepare_new, day.new, day.new)) +
                            (if (day.reviews > 0) " · " + pluralStringResource(R.plurals.prepare_reviews, day.reviews, day.reviews) else ""),
                        color = PiyoTokens.ink, fontSize = 15.sp,
                    )
                }
                if (preview != null) {
                    Text(pluralStringResource(R.plurals.prepare_minutes, preview.minutes, preview.minutes), color = PiyoTokens.inkDim, fontSize = 14.sp)
                    PiyoButton(pluralStringResource(if (state.done.isEmpty()) R.plurals.prepare_go else R.plurals.prepare_more,
                        state.days, state.days), state.onPrepare,
                        Modifier.fillMaxWidth(), enabled = preview.days.any { it.new > 0 }, main = true)
                }
            }
            state.problem?.let { Text(it, color = PiyoTokens.warn, fontSize = 14.sp, lineHeight = 20.sp) }
            PiyoButton(stringResource(R.string.done), state.onClose, Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun DayState(day: JobDay, onRetry: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(shownDay(day.date), color = PiyoTokens.ink, fontSize = 16.sp, modifier = Modifier.weight(1f))
            StateWord(stringResource(when (day.state) {
                "waiting" -> R.string.prepare_waiting
                "writing" -> R.string.prepare_writing
                "voices" -> R.string.prepare_voices
                "done" -> R.string.prepare_done
                else -> R.string.prepare_failed
            }), when (day.state) {
                "done" -> PiyoTokens.ok
                "failed" -> PiyoTokens.warn
                else -> PiyoTokens.inkDim
            })
        }
        if (day.state == "failed") {
            day.why?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp) }
            PiyoButton(stringResource(R.string.prepare_retry), { onRetry(day.date) }, Modifier.fillMaxWidth())
        }
    }
}
