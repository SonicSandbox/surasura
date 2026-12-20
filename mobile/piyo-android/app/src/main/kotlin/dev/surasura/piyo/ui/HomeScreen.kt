package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.clickable
import dev.surasura.piyo.R

/** Home before any pack: the app's bar, then one slab saying there is nothing to play yet. */
@Composable
fun HomeScreen() {
    Column(
        Modifier
            .fillMaxSize()
            .background(PiyoTokens.bg)
            .systemBarsPadding(),
    ) {
        TopBar()
        Box(Modifier.fillMaxSize().padding(20.dp), contentAlignment = Alignment.Center) {
            EmptySlab()
        }
    }
}

@Composable
private fun TopBar() {
    Column(Modifier.fillMaxWidth().background(PiyoTokens.frame)) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(Modifier.size(10.dp).background(PiyoTokens.piyo, CircleShape))
            Spacer(Modifier.size(10.dp))
            Text(
                stringResource(R.string.app_name),
                color = PiyoTokens.ink,
                fontSize = 18.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.weight(1f))
            Text(stringResource(R.string.state_offline), color = PiyoTokens.inkDim, fontSize = 13.sp)
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
    }
}

@Composable
private fun EmptySlab() {
    var helpOpen by rememberSaveable { mutableStateOf(false) }
    val helpName = stringResource(R.string.action_help)
    Column(
        Modifier
            .fillMaxWidth()
            .background(PiyoTokens.slab, RoundedCornerShape(10.dp))
            .border(1.dp, PiyoTokens.line, RoundedCornerShape(10.dp))
            .padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(R.string.home_empty),
                color = PiyoTokens.ink,
                fontSize = 20.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            Box(
                Modifier
                    .size(32.dp)
                    .background(PiyoTokens.raised, CircleShape)
                    .border(1.dp, if (helpOpen) PiyoTokens.accent else PiyoTokens.lineHi, CircleShape)
                    .clickable { helpOpen = !helpOpen }
                    .semantics {
                        contentDescription = helpName
                        role = Role.Button
                    },
                contentAlignment = Alignment.Center,
            ) {
                Text("?", color = PiyoTokens.ink, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            }
        }
        if (helpOpen) {
            Text(stringResource(R.string.home_empty_help), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        }
    }
}
