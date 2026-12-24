package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.sync.LinkInfo

/** Typing the link string shown under Surasura's QR code. */
@Composable
fun LinkTyping(onLink: (String) -> Unit, onCancel: () -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    Overlay {
        Text(stringResource(R.string.link_title), color = PiyoTokens.ink, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        Text(stringResource(R.string.link_help), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        Box(
            Modifier
                .fillMaxWidth()
                .background(PiyoTokens.cut, BUTTON_SHAPE)
                .border(1.dp, PiyoTokens.lineHi, BUTTON_SHAPE)
                .padding(16.dp),
        ) {
            if (text.isEmpty()) Text(stringResource(R.string.link_field), color = PiyoTokens.inkFaint, fontSize = 17.sp)
            BasicTextField(
                value = text,
                onValueChange = { text = it },
                textStyle = TextStyle(color = PiyoTokens.ink, fontSize = 17.sp, lineHeight = 26.sp),
                cursorBrush = SolidColor(PiyoTokens.accent),
                keyboardOptions = KeyboardOptions(
                    capitalization = KeyboardCapitalization.Characters,
                    autoCorrectEnabled = false,
                    keyboardType = KeyboardType.Uri,
                    imeAction = ImeAction.Done,
                ),
                modifier = Modifier.fillMaxWidth().focusRequester(focus),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PiyoButton(stringResource(R.string.cancel), onCancel, Modifier.weight(1f))
            PiyoButton(stringResource(R.string.link_go), { onLink(text) }, Modifier.weight(1f), enabled = text.isNotBlank(), main = true)
        }
    }
}

/** Asked before any link: a link string can come from any page or app. */
@Composable
fun LinkAsk(info: LinkInfo, onYes: () -> Unit, onNo: () -> Unit) {
    Overlay {
        Text(stringResource(R.string.link_ask, info.host), color = PiyoTokens.ink, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        Text(stringResource(R.string.link_ask_detail), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PiyoButton(stringResource(R.string.cancel), onNo, Modifier.weight(1f))
            PiyoButton(stringResource(R.string.link_go), onYes, Modifier.weight(1f), main = true)
        }
    }
}

/** Over the screen, catching every tap so nothing under it is pressed. */
@Composable
fun Overlay(content: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit) {
    Box(
        Modifier
            .fillMaxSize()
            .background(PiyoTokens.bg.copy(alpha = 0.9f))
            .pointerInput(Unit) { detectTapGestures { } }
            .imePadding()
            .padding(20.dp),
        contentAlignment = Alignment.Center,
    ) { Slab(content = content) }
}
