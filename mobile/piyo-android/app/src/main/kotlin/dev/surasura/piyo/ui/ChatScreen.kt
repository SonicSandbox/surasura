package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Text
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.record.ChatLineJson
import dev.surasura.piyo.tutor.ChatSession
import dev.surasura.piyo.tutor.TutorModel
import dev.surasura.piyo.tutor.TutorProblem

/** The chat as the screen shows it. */
class ChatState(
    val name: String,
    val language: String,
    /** The scene's last line, shown first so the learner knows what they answer (not saved). */
    val opening: String?,
    val lines: List<ChatLineJson>,
    /** The character's reply so far, while it comes in. */
    val coming: String?,
    val canSend: Boolean,
    val problem: TutorProblem?,
    val voice: Boolean?,
    val model: TutorModel,
    /** The PC is writing the reply (it comes whole). */
    val onPc: Boolean = false,
    /** The PC was asked for the last reply and couldn't answer. */
    val pcFailed: Boolean = false,
    /** Why it couldn't, in the PC's words. */
    val pcWhy: String? = null,
    /** A message that got no answer, put back in the field to send again. */
    val unsent: String? = null,
    /** The PC answers first, so its mark shows until another way answers. */
    val pcFirst: Boolean = false,
    val onSend: (String) -> Unit,
    val onSay: (String) -> Unit,
    val onLeave: () -> Unit,
    /** A reply line has a ▶ (live rounds: only lines the PC voiced). */
    val canPlay: (ChatLineJson) -> Boolean = { true },
    /** The bar's title in place of "Talking with <name>". */
    val title: String? = null,
    /** The leave button's word. */
    val leave: Int = R.string.done,
    /** A plain note under the lines (a live round's problem, or that it is saved). */
    val note: String? = null,
    /** The index in [lines] of the line being read aloud: it is marked and scrolled to the middle. */
    val playing: Int? = null,
)

/** Keep talking: typed lines, the character's replies read aloud, Send only by its button. */
@Composable
fun ChatScreen(state: ChatState) {
    var text by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(state.unsent) { state.unsent?.let { if (text.isBlank()) text = it } }
    val list = rememberLazyListState()
    val count = state.lines.size + (if (state.coming != null) 1 else 0)
    LaunchedEffect(count, state.coming) { if (count > 0 && state.playing == null) list.animateScrollToItem(count - 1) }
    LaunchedEffect(state.playing) {
        val index = (state.playing ?: return@LaunchedEffect) + (if (state.opening != null) 1 else 0)
        list.animateScrollToItem(index)
        val item = list.layoutInfo.visibleItemsInfo.firstOrNull { it.index == index } ?: return@LaunchedEffect
        val middle = (list.layoutInfo.viewportStartOffset + list.layoutInfo.viewportEndOffset) / 2
        list.animateScrollBy((item.offset + item.size / 2 - middle).toFloat())
    }
    Column(Modifier.fillMaxSize().background(PiyoTokens.bg).pointerInput(Unit) { detectTapGestures { } }.imePadding()) {
        Bar {
            Text(state.title ?: stringResource(R.string.chat_title, state.name), color = PiyoTokens.ink, fontSize = 18.sp,
                modifier = Modifier.weight(1f))
            val replies = state.lines.filter { it.who == ChatSession.CHARACTER }
            AiMark(state.model, pc = if (replies.isEmpty()) state.pcFirst else replies.all { it.via == "pc" })
        }
        if (state.voice == false) {
            Text(stringResource(R.string.chat_no_voice, stringResource(
                if (state.language == "zh") R.string.language_zh else R.string.language_ja)),
                color = PiyoTokens.warn, fontSize = 14.sp, lineHeight = 20.sp, modifier = Modifier.padding(16.dp))
        }
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = list,
            contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            state.opening?.let { item { ChatLine(ChatLineJson(ChatSession.CHARACTER, it), state) } }
            itemsIndexed(state.lines) { i, line -> ChatLine(line, state, now = i == state.playing) }
            state.coming?.let { coming ->
                item {
                    if (state.onPc) Text(stringResource(R.string.tutor_pc_thinking), color = PiyoTokens.inkDim, fontSize = 15.sp)
                    else ChatLine(ChatLineJson(ChatSession.CHARACTER, coming.ifEmpty { "…" }), state, playable = false)
                }
            }
            if (state.pcFailed) item { PcFailed(state.pcWhy) }
            state.problem?.let { item { Text(stringResource(it.text), color = PiyoTokens.warn, fontSize = 14.sp) } }
            state.note?.let { item { Text(it, color = PiyoTokens.inkDim, fontSize = 14.sp, lineHeight = 20.sp) } }
        }
        Column(Modifier.fillMaxWidth().background(PiyoTokens.frame).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.canSend) {
                Box(
                    Modifier
                        .fillMaxWidth()
                        .background(PiyoTokens.cut, BUTTON_SHAPE)
                        .border(1.dp, PiyoTokens.lineHi, BUTTON_SHAPE)
                        .padding(14.dp),
                ) {
                    if (text.isEmpty()) Text(stringResource(R.string.chat_field), color = PiyoTokens.inkFaint, fontSize = 17.sp)
                    BasicTextField(
                        value = text,
                        onValueChange = { text = it },
                        textStyle = TextStyle(color = PiyoTokens.ink, fontSize = 17.sp, lineHeight = 26.sp),
                        cursorBrush = SolidColor(PiyoTokens.accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.None),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    PiyoButton(stringResource(state.leave), state.onLeave, Modifier.weight(1f))
                    PiyoButton(stringResource(R.string.chat_send), { state.onSend(text); text = "" }, Modifier.weight(1f),
                        enabled = text.isNotBlank() && state.coming == null, main = true)
                }
            } else {
                PiyoButton(stringResource(state.leave), state.onLeave, Modifier.fillMaxWidth(), main = true)
            }
        }
    }
}

@Composable
private fun ChatLine(line: ChatLineJson, state: ChatState, playable: Boolean = true, now: Boolean = false) {
    val mine = line.who == ChatSession.LEARNER
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start,
        verticalAlignment = Alignment.Top) {
        if (!mine && playable && state.voice == true && state.canPlay(line)) {
            val play = stringResource(R.string.chat_play)
            Box(
                Modifier
                    .size(40.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button) { state.onSay(line.text) }
                    .semantics { contentDescription = play },
                contentAlignment = Alignment.Center,
            ) { Text("▶", color = PiyoTokens.accent, fontSize = 16.sp) }
        }
        Column(
            Modifier
                .background(if (mine) PiyoTokens.raised else PiyoTokens.slab, BUTTON_SHAPE)
                .border(if (now) 2.dp else 1.dp, if (now) PiyoTokens.accent else PiyoTokens.line, BUTTON_SHAPE)
                .padding(12.dp),
        ) {
            Text(line.text, color = PiyoTokens.ink, fontSize = 18.sp, lineHeight = 27.sp)
            line.correction?.let {
                Text(stringResource(R.string.chat_correction, it), color = PiyoTokens.warn, fontSize = 15.sp, lineHeight = 22.sp)
            }
        }
    }
}
