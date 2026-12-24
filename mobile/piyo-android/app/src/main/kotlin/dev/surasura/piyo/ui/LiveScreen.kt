package dev.surasura.piyo.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.sync.JobView
import dev.surasura.piyo.sync.Live

/** What the live form shows, and what the learner can do there. */
class LiveState(
    val kind: String,
    val source: String,
    val words: Int,
    val role: String,
    /** A round being made now on the PC. */
    val job: JobView?,
    val problem: String?,
    val onKind: (String) -> Unit,
    val onSource: (String) -> Unit,
    val onWords: (Int) -> Unit,
    val onRole: (String) -> Unit,
    val onStart: () -> Unit,
    val linked: Boolean = true,
    /** A round made now is ready to open. */
    val ready: Boolean = false,
    val onOpen: () -> Unit = {},
    val onLink: () -> Unit = {},
)

/** Practise live on the PC: what kind, which words, how many (and who, for a chat); then Start. */
@Composable
fun LiveScreen(state: LiveState) {
    val job = state.job
    val day = job?.days?.firstOrNull()
    Column(Modifier.fillMaxSize().padding(horizontal = 20.dp)) {
        Text(stringResource(R.string.live_title), color = PiyoTokens.ink, fontSize = 32.sp, lineHeight = 38.sp, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(top = 14.dp, bottom = 14.dp))
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (!state.linked) {
                Text(stringResource(R.string.live_unlinked), color = PiyoTokens.inkDim, fontSize = 16.sp, lineHeight = 24.sp)
                PiyoButton(stringResource(R.string.link_pc), state.onLink, Modifier.fillMaxWidth(), main = true)
                return@Column
            }
            if (state.ready) Slab {
                Text(stringResource(R.string.live_ready), color = PiyoTokens.ok, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                PiyoButton(stringResource(R.string.live_open), state.onOpen, Modifier.fillMaxWidth(), main = true)
            }
            if (day != null && (job.running || day.state == "failed")) {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { HoppingChick(150.dp) }
                Text(stringResource(R.string.live_making), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
                StateWord(stringResource(when (day.state) {
                    "waiting" -> R.string.prepare_waiting
                    "writing" -> R.string.prepare_writing
                    "voices" -> R.string.prepare_voices
                    "done" -> R.string.prepare_done
                    else -> R.string.prepare_failed
                }), if (day.state == "failed") PiyoTokens.warn else PiyoTokens.inkDim)
                if (day.state == "failed") {
                    day.why?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp) }
                    PiyoButton(stringResource(R.string.live_again), state.onStart, Modifier.fillMaxWidth(), main = true)
                }
            } else {
                Heading(R.string.live_kind)
                Choices(Live.KINDS, state.kind, { kindName(it) }, state.onKind)
                Heading(R.string.live_source)
                Choices(Live.SOURCES, state.source, { sourceName(it) }, state.onSource)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PiyoButton("−", { state.onWords(state.words - 1) }, Modifier.width(56.dp), enabled = state.words > 1)
                    Text(androidx.compose.ui.res.pluralStringResource(R.plurals.live_words, state.words, state.words),
                        color = PiyoTokens.ink, fontSize = 17.sp, modifier = Modifier.weight(1f))
                    PiyoButton("+", { state.onWords(state.words + 1) }, Modifier.width(56.dp), enabled = state.words < 20)
                }
                if (Live.hasRole(state.kind)) {
                    Heading(R.string.live_role)
                    Choices(Live.ROLES, state.role, { it.replaceFirstChar(Char::uppercaseChar) }, state.onRole)
                }
                Text(stringResource(if (Live.wayOf(state.kind) == Live.Way.NOW) R.string.live_now_help else R.string.live_talk_help),
                    color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp)
            }
            state.problem?.let { Text(it, color = PiyoTokens.warn, fontSize = 14.sp, lineHeight = 20.sp) }
        }
        if (state.linked && job?.running != true && day?.state != "failed")
            PiyoButton(stringResource(R.string.live_start), state.onStart, Modifier.fillMaxWidth().padding(vertical = 12.dp), main = !state.ready)
    }
}

/** "Finish this round?" when Back is pressed in an open live round. */
@Composable
fun LiveAsk(onFinish: () -> Unit, onKeepGoing: () -> Unit) {
    Overlay {
        Text(stringResource(R.string.live_ask), color = PiyoTokens.ink, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        Text(stringResource(R.string.live_ask_detail), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PiyoButton(stringResource(R.string.live_keep_going), onKeepGoing, Modifier.weight(1f))
            PiyoButton(stringResource(R.string.live_finish), onFinish, Modifier.weight(1f), main = true)
        }
    }
}

@Composable
private fun Heading(text: Int) {
    Text(stringResource(text), color = PiyoTokens.inkDim, fontSize = 14.sp)
}

/** [options] three to a row, the [chosen] one marked. */
@Composable
private fun Choices(options: List<String>, chosen: String, name: @Composable (String) -> String, onPick: (String) -> Unit) {
    options.chunked(3).forEach { row ->
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            row.forEach { option -> PiyoButton(name(option), { onPick(option) }, Modifier.weight(1f), main = option == chosen) }
            repeat(3 - row.size) { Spacer(Modifier.weight(1f)) }
        }
    }
}

@Composable
private fun sourceName(source: String): String = stringResource(when (source) {
    "today" -> R.string.source_today
    "struggling" -> R.string.source_struggling
    "soon" -> R.string.source_soon
    "top" -> R.string.source_top
    "mix" -> R.string.source_mix
    else -> R.string.source_known
})
