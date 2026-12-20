package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.tutor.Tutor
import dev.surasura.piyo.tutor.TutorModel

/** What the tutor's settings show, and what the learner can do there. */
class TutorState(
    val tutor: Tutor,
    val hasKey: Boolean,
    val status: String?,
    val testing: Boolean,
    val monthDollars: Double,
    val onOn: (Boolean) -> Unit,
    val onSaveKey: (String) -> Unit,
    val onTestKey: () -> Unit,
    val onRemoveKey: () -> Unit,
    val onModel: (TutorModel) -> Unit,
    /** Whether a PC is linked: the PC setting is shown only then. */
    val linked: Boolean = false,
    val onViaPc: (Boolean) -> Unit = {},
    val onClose: () -> Unit,
)

/** The online tutor's settings: off by default, on the learner's own Anthropic key. */
@Composable
fun TutorScreen(state: TutorState) {
    var pasted by remember { mutableStateOf("") }
    val keyField = remember { FocusRequester() }
    Overlay {
        Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.tutor_title), color = PiyoTokens.ink, fontSize = 20.sp,
                    fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                PiyoButton(stringResource(if (state.tutor.on) R.string.tutor_on else R.string.tutor_off),
                    {
                        val on = !state.tutor.on
                        state.onOn(on)
                        if (on && !state.hasKey && !(state.tutor.viaPc && state.linked)) runCatching { keyField.requestFocus() }
                    }, Modifier.width(110.dp), main = state.tutor.on,
                    ring = if (state.tutor.on) PiyoTokens.ok else null)
            }
            Text(stringResource(R.string.tutor_key_help), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
            if (state.hasKey) {
                StateWord(stringResource(R.string.tutor_key_kept), PiyoTokens.ok)
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PiyoButton(stringResource(R.string.tutor_test_key), state.onTestKey, Modifier.weight(1f), enabled = !state.testing)
                    PiyoButton(stringResource(R.string.tutor_remove_key), state.onRemoveKey, Modifier.weight(1f))
                }
            } else {
                Box(
                    Modifier
                        .fillMaxWidth()
                        .background(PiyoTokens.cut, BUTTON_SHAPE)
                        .border(1.dp, PiyoTokens.lineHi, BUTTON_SHAPE)
                        .padding(16.dp),
                ) {
                    if (pasted.isEmpty()) Text(stringResource(R.string.tutor_key_field), color = PiyoTokens.inkFaint, fontSize = 17.sp)
                    BasicTextField(
                        value = pasted,
                        onValueChange = { pasted = it },
                        textStyle = TextStyle(color = PiyoTokens.ink, fontSize = 17.sp),
                        cursorBrush = SolidColor(PiyoTokens.accent),
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Password),
                        modifier = Modifier.fillMaxWidth().focusRequester(keyField),
                    )
                }
                PiyoButton(stringResource(R.string.tutor_save_key), { state.onSaveKey(pasted); pasted = "" },
                    Modifier.fillMaxWidth(), enabled = pasted.isNotBlank(), main = true)
            }
            state.status?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp) }
            if (state.linked) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(stringResource(R.string.tutor_via_pc), color = PiyoTokens.ink, fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    PiyoButton(stringResource(if (state.tutor.viaPc) R.string.tutor_on else R.string.tutor_off),
                        { state.onViaPc(!state.tutor.viaPc) }, Modifier.width(110.dp), main = state.tutor.viaPc,
                        ring = if (state.tutor.viaPc) PiyoTokens.ok else null)
                }
                Text(stringResource(R.string.tutor_via_pc_line), color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp)
            }
            Text(stringResource(R.string.tutor_model), color = PiyoTokens.ink, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            TutorModel.entries.forEach { model -> ModelRow(model, model == state.tutor.model) { state.onModel(model) } }
            Text(stringResource(R.string.tutor_month, String.format(java.util.Locale.US, "%.2f", state.monthDollars)), color = PiyoTokens.inkDim, fontSize = 14.sp)
            Text(stringResource(R.string.tutor_sends), color = PiyoTokens.inkFaint, fontSize = 13.sp, lineHeight = 19.sp)
            PiyoButton(stringResource(R.string.done), state.onClose, Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun ModelRow(model: TutorModel, chosen: Boolean, onPick: () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .border(1.dp, if (chosen) PiyoTokens.accent else PiyoTokens.line, BUTTON_SHAPE)
            .clickable(role = Role.RadioButton, onClick = onPick)
            .padding(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(10.dp).background(if (chosen) PiyoTokens.accent else PiyoTokens.line, androidx.compose.foundation.shape.CircleShape))
            Spacer(Modifier.size(10.dp))
            Text(model.shown, color = PiyoTokens.ink, fontSize = 16.sp)
        }
        model.warning?.let { Text(stringResource(it), color = PiyoTokens.warn, fontSize = 13.sp, lineHeight = 19.sp) }
    }
}
