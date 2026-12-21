package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.pack.Pack
import dev.surasura.piyo.pack.Round

/** Home: the current pack's rounds, or nothing yet; opening a pack and sharing results at the foot. */
@Composable
fun HomeScreen(
    pack: Pack?,
    played: Set<String>,
    toShare: Int,
    keptRounds: Int,
    busy: Boolean,
    soundOn: Boolean,
    onSound: () -> Unit,
    tutorOn: Boolean,
    onTutor: () -> Unit,
    link: LinkState,
    onOpen: () -> Unit,
    onShare: () -> Unit,
    onRound: (Round) -> Unit,
    /** Packs prepared for the days ahead; one can be opened early. */
    coming: List<Pack> = emptyList(),
    onComing: (String) -> Unit = {},
    /** A coming day is open in place of today's pack: a row leads back. */
    awayFromToday: Boolean = false,
    onBackToToday: () -> Unit = {},
) {
    Column(Modifier.fillMaxSize().background(PiyoTokens.bg)) {
        Bar {
            Box(Modifier.size(10.dp).background(PiyoTokens.piyo, CircleShape))
            Spacer(Modifier.size(10.dp))
            Text(stringResource(R.string.app_name), color = PiyoTokens.ink, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.weight(1f))
            Text(stringResource(R.string.state_offline), color = PiyoTokens.inkDim, fontSize = 13.sp)
            Spacer(Modifier.size(12.dp))
            if (!HomeButtons.files(link.pc != null)) {
                val openName = stringResource(R.string.open_pack_file)
                Text(
                    "⋯",
                    color = PiyoTokens.inkDim,
                    fontSize = 18.sp,
                    modifier = Modifier.clip(BUTTON_SHAPE)
                        .clickable(role = Role.Button, enabled = !busy, onClick = onOpen)
                        .semantics { contentDescription = openName }
                        .padding(8.dp),
                )
            }
            Text(
                stringResource(R.string.tutor_button),
                color = if (tutorOn) PiyoTokens.accent else PiyoTokens.inkDim,
                fontSize = 14.sp,
                modifier = Modifier.clip(BUTTON_SHAPE).clickable(role = Role.Button, onClick = onTutor).padding(8.dp),
            )
            Spacer(Modifier.size(4.dp))
            val soundName = stringResource(if (soundOn) R.string.sound_on else R.string.sound_off)
            Box(
                Modifier
                    .size(40.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Switch, onClick = onSound)
                    .semantics { contentDescription = soundName },
                contentAlignment = Alignment.Center,
            ) { Text(if (soundOn) "🔊" else "🔇", fontSize = 18.sp) }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (pack == null && coming.isEmpty()) {
                Box(Modifier.fillMaxSize().padding(20.dp), contentAlignment = Alignment.Center) {
                    Slab {
                        HelpLine(stringResource(R.string.home_empty_help)) {
                            Text(stringResource(R.string.home_empty), color = PiyoTokens.ink, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            } else {
                LazyColumn(
                    Modifier.fillMaxSize(),
                    contentPadding = androidx.compose.foundation.layout.PaddingValues(20.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    if (awayFromToday) item {
                        Text(
                            stringResource(R.string.back_to_today),
                            color = PiyoTokens.accent,
                            fontSize = 16.sp,
                            modifier = Modifier
                                .clickable(role = androidx.compose.ui.semantics.Role.Button, onClick = onBackToToday)
                                .padding(vertical = 6.dp),
                        )
                    }
                    if (pack != null) item {
                        val done = pack.rounds.count { it.roundId in played }
                        Row(Modifier.padding(bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                pack.title ?: pack.id,
                                color = PiyoTokens.ink,
                                fontSize = 22.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.weight(1f),
                            )
                            Text(stringResource(R.string.pack_progress, done, pack.rounds.size), color = PiyoTokens.inkDim, fontSize = 14.sp)
                            Spacer(Modifier.size(10.dp))
                            ProgressRing(done, pack.rounds.size)
                        }
                    }
                    if (pack != null) itemsIndexed(pack.rounds, key = { _, round -> round.roundId }) { i, round ->
                        ComeIn(i) { RoundRow(round, done = round.roundId in played, onClick = { onRound(round) }) }
                    }
                    if (coming.isNotEmpty()) item {
                        Text(stringResource(R.string.home_coming), color = PiyoTokens.inkDim, fontSize = 14.sp,
                            modifier = Modifier.padding(top = 14.dp))
                    }
                    items(coming, key = { "coming-" + it.id }) { later ->
                        ComingRow(later) { onComing(later.id) }
                    }
                }
            }
        }
        Column(Modifier.fillMaxWidth().background(PiyoTokens.frame)) {
            Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                val files = HomeButtons.files(link.pc != null)
                if (files && pack != null && keptRounds > 0) {
                    HelpLine(stringResource(R.string.share_results_help)) {
                        if (toShare > 0) {
                            StateWord(pluralStringResource(R.plurals.to_share, toShare, toShare), PiyoTokens.warn)
                        } else {
                            StateWord(stringResource(R.string.all_shared), PiyoTokens.inkDim)
                        }
                    }
                }
                LinkRow(link)
                if (files) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PiyoButton(stringResource(R.string.open_pack), onOpen, Modifier.weight(1f), enabled = !busy, main = pack == null)
                    if (pack != null) {
                        PiyoButton(stringResource(R.string.share_results), onShare, Modifier.weight(1f), enabled = toShare > 0, main = toShare > 0)
                    }
                }
            }
        }
    }
}

/** The link to the PC as the home screen shows it, and what its buttons do. */
object HomeButtons {
    /** Open pack and Share results: only without a link, since Sync fetches packs and sends results. */
    fun files(linked: Boolean): Boolean = !linked
}

class LinkState(
    val pc: String?,
    val syncing: Boolean,
    val sent: Int?,
    val newPack: String?,
    val onLink: () -> Unit,
    val onSync: () -> Unit,
    val onUnlink: () -> Unit,
    val onPrepare: () -> Unit = {},
    val onLive: () -> Unit = {},
)

/** Linked: who to, what the last Sync did, and Sync. Not linked: Link to PC. */
@Composable
private fun LinkRow(link: LinkState) {
    val pc = link.pc
    if (pc == null) {
        PiyoButton(stringResource(R.string.link_pc), link.onLink, Modifier.fillMaxWidth())
        return
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            StateWord(stringResource(R.string.linked_to, pc), PiyoTokens.ok)
            val note = when {
                link.syncing -> stringResource(R.string.syncing)
                link.newPack != null -> stringResource(R.string.sync_new_pack, link.newPack)
                link.sent != null && link.sent > 0 -> stringResource(R.string.sync_sent, link.sent)
                link.sent != null -> stringResource(R.string.sync_nothing)
                else -> null
            }
            note?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 13.sp) }
        }
        Text(
            stringResource(R.string.unlink),
            color = PiyoTokens.inkDim,
            fontSize = 14.sp,
            modifier = Modifier.clip(BUTTON_SHAPE).clickable(role = Role.Button, onClick = link.onUnlink).padding(10.dp),
        )
    }
    PiyoButton(stringResource(R.string.live_button), link.onLive, Modifier.fillMaxWidth())
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        PiyoButton(stringResource(R.string.prepare_button), link.onPrepare, Modifier.weight(1f))
        PiyoButton(stringResource(R.string.sync), link.onSync, Modifier.weight(1f), enabled = !link.syncing, main = true)
    }
}

/** "Tue 22 Dec" for a pack's date; the date as written when it can't be read. */
fun shownDay(date: String?): String = runCatching {
    java.time.LocalDate.parse(date).format(java.time.format.DateTimeFormatter.ofPattern("EEE d MMM", java.util.Locale.ENGLISH))
}.getOrDefault(date ?: "")

/** A pack for a later day: its day and size; opens it early. */
@Composable
private fun ComingRow(pack: Pack, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(SLAB_SHAPE)
            .border(1.dp, PiyoTokens.line, SLAB_SHAPE)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(shownDay(pack.date), color = PiyoTokens.ink, fontSize = 16.sp, modifier = Modifier.weight(1f))
        Text(pluralStringResource(R.plurals.rounds, pack.rounds.size, pack.rounds.size), color = PiyoTokens.inkDim, fontSize = 14.sp)
    }
}

/** A row fading and rising in, one after the other. */
@Composable
private fun ComeIn(index: Int, content: @Composable () -> Unit) {
    val motion = motionOn()
    val shown = remember { androidx.compose.animation.core.MutableTransitionState(!motion).apply { targetState = true } }
    androidx.compose.animation.AnimatedVisibility(
        shown,
        enter = androidx.compose.animation.fadeIn(androidx.compose.animation.core.tween(260, delayMillis = 70 * index)) +
            androidx.compose.animation.slideInVertically(androidx.compose.animation.core.tween(260, delayMillis = 70 * index)) { it / 3 },
    ) { content() }
}

@Composable
private fun RoundRow(round: Round, done: Boolean, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(SLAB_SHAPE)
            .background(PiyoTokens.slab)
            .border(1.dp, PiyoTokens.line, SLAB_SHAPE)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 18.dp, vertical = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(kindName(round.kind), color = PiyoTokens.accent, fontSize = 13.sp)
            Text(round.title, color = PiyoTokens.ink, fontSize = 17.sp, lineHeight = 24.sp)
        }
        Spacer(Modifier.size(12.dp))
        if (done) StateWord(stringResource(R.string.round_done), PiyoTokens.ok)
        else StateWord(stringResource(R.string.round_new), PiyoTokens.inkDim)
    }
}
