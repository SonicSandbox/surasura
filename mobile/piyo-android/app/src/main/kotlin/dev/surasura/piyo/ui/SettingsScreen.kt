package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R

class SettingsState(
    val tutorOn: Boolean,
    val soundOn: Boolean,
    /** The PC this phone is linked to. */
    val pc: String?,
    /** Rounds not yet shared, on a phone without a PC; null when none are kept. */
    val toShare: Int?,
    val busy: Boolean,
    val onTutor: () -> Unit = {},
    val onSound: () -> Unit = {},
    val onLink: () -> Unit = {},
    val onUnlink: () -> Unit = {},
    val onOpen: () -> Unit = {},
    val onShare: () -> Unit = {},
    val onBack: () -> Unit = {},
) {
    /** Sync sends the results and brings the packs while linked: sharing the file is for a phone without a PC. */
    val shares: Boolean get() = pc == null && toShare != null
}

/** Settings: the tutor, sound, the PC, and pack files. */
@Composable
fun SettingsScreen(state: SettingsState) {
    Column(Modifier.fillMaxSize()) {
        BackRow(stringResource(R.string.tab_today), state.onBack)
        Text(stringResource(R.string.settings), color = PiyoTokens.ink, fontSize = 32.sp, lineHeight = 38.sp, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(horizontal = 20.dp).padding(bottom = 16.dp))
        Column(Modifier.verticalScroll(rememberScrollState())) {
            val on = stringResource(R.string.tutor_on)
            val off = stringResource(R.string.tutor_off)
            Line(stringResource(R.string.tutor_title), if (state.tutorOn) on else off, state.tutorOn, state.onTutor)
            Line(stringResource(R.string.settings_sound), if (state.soundOn) on else off, state.soundOn, state.onSound, Role.Switch)
            if (state.pc == null) Line(stringResource(R.string.link_pc), stringResource(R.string.settings_not_linked), false, state.onLink)
            else {
                Line(stringResource(R.string.link_pc), stringResource(R.string.linked_to, state.pc), true, null)
                Line(stringResource(R.string.unlink), "", false, state.onUnlink)
            }
            Line(stringResource(R.string.open_pack_file), "", false, state.onOpen.takeIf { !state.busy })
            if (state.shares) Line(stringResource(R.string.share_results), state.toShare!!.let {
                if (it > 0) pluralStringResource(R.plurals.to_share, it, it) else stringResource(R.string.all_shared)
            }, false, state.onShare.takeIf { (state.toShare ?: 0) > 0 }, detail = stringResource(R.string.share_results_help))
        }
    }
}

@Composable
private fun Line(name: String, value: String, lit: Boolean, onClick: (() -> Unit)?, role: Role = Role.Button, detail: String? = null) {
    Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
    Column(Modifier.fillMaxWidth().clickable(enabled = onClick != null, role = role) { onClick?.invoke() }.padding(horizontal = 20.dp, vertical = 18.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(name, color = PiyoTokens.ink, fontSize = 18.sp, lineHeight = 24.sp, modifier = Modifier.weight(1f))
            val colour: Color = if (lit) PiyoTokens.ok else PiyoTokens.inkDim
            Text(value, color = colour, fontSize = 15.sp, lineHeight = 21.sp)
        }
        detail?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp, modifier = Modifier.padding(top = 4.dp)) }
    }
}
