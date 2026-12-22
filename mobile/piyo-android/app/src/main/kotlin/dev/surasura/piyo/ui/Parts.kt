package dev.surasura.piyo.ui

import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R

val SLAB_SHAPE = RoundedCornerShape(10.dp)
val BUTTON_SHAPE = RoundedCornerShape(8.dp)

/** The app's bar: frame ground, a line under it. */
@Composable
fun Bar(content: @Composable RowScope.() -> Unit) {
    Column(Modifier.fillMaxWidth().background(PiyoTokens.frame)) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            content = content,
        )
        Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
    }
}

/** A card or panel: solid slab, a line around it. */
@Composable
fun Slab(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier
            .fillMaxWidth()
            .background(PiyoTokens.slab, SLAB_SHAPE)
            .border(1.dp, PiyoTokens.line, SLAB_SHAPE)
            .padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
        content = content,
    )
}

/** A set-in area: a hint, a typed line. */
@Composable
fun Well(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier
            .fillMaxWidth()
            .background(PiyoTokens.cut, BUTTON_SHAPE)
            .border(1.dp, PiyoTokens.line, BUTTON_SHAPE)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
        content = content,
    )
}

/**
 * A button: raised ground. [main] marks the one clear action with the iris vein under it; [ring] a status colour
 * (always with a word in [text]).
 */
@Composable
fun PiyoButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    main: Boolean = false,
    ring: Color? = null,
    textAlign: TextAlign = TextAlign.Center,
    /** A second, quieter line under [text]. */
    detail: String? = null,
) {
    val touch = remember { MutableInteractionSource() }
    Column(
        modifier
            .gives(touch)
            .clip(BUTTON_SHAPE)
            .background(if (enabled) PiyoTokens.raised else PiyoTokens.cut)
            .border(1.dp, ring ?: PiyoTokens.lineHi, BUTTON_SHAPE)
            .clickable(touch, LocalIndication.current, enabled = enabled, role = Role.Button, onClick = onClick),
    ) {
        Text(
            text,
            color = if (enabled || ring != null) PiyoTokens.ink else PiyoTokens.inkFaint,
            fontSize = 17.sp,
            fontWeight = if (main) FontWeight.SemiBold else FontWeight.Normal,
            textAlign = textAlign,
            lineHeight = 24.sp,
            modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = if (detail == null) 14.dp else 10.dp,
                bottom = if (detail == null) 14.dp else 0.dp),
        )
        detail?.let {
            Text(it, color = PiyoTokens.inkDim, fontSize = 14.sp, textAlign = textAlign,
                modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 10.dp))
        }
        if (main && enabled) Box(Modifier.fillMaxWidth().height(2.dp).background(PiyoTokens.iris))
    }
}

/** A state shown as a word, its colour only beside it. */
@Composable
fun StateWord(text: String, colour: Color) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(8.dp).background(colour, CircleShape))
        Spacer(Modifier.size(6.dp))
        Text(text, color = colour, fontSize = 14.sp)
    }
}

/** A ? that opens one short line in place. */
@Composable
fun HelpLine(line: String, content: @Composable RowScope.() -> Unit) {
    var open by rememberSaveable(line) { mutableStateOf(false) }
    val name = stringResource(R.string.action_help)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, content = content)
            Box(
                Modifier
                    .size(32.dp)
                    .clip(CircleShape)
                    .background(PiyoTokens.raised)
                    .border(1.dp, if (open) PiyoTokens.accent else PiyoTokens.lineHi, CircleShape)
                    .clickable { open = !open }
                    .semantics {
                        contentDescription = name
                        role = Role.Button
                    },
                contentAlignment = Alignment.Center,
            ) {
                Text("?", color = PiyoTokens.ink, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            }
        }
        if (open) Text(line, color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
    }
}

/** A kind's own name. */
@Composable
fun kindName(kind: String): String = stringResource(KindNames.of(kind))

object KindNames {
    fun of(kind: String): Int = when (kind) {
        "quiz" -> R.string.kind_quiz
        "recognize" -> R.string.kind_recognize
        "cloze" -> R.string.kind_cloze
        "review" -> R.string.kind_review
        "dictation" -> R.string.kind_dictation
        "reading" -> R.string.kind_reading
        "scene" -> R.string.kind_scene
        "produce" -> R.string.kind_produce
        "write" -> R.string.kind_write
        "story" -> R.string.kind_story
        "chat" -> R.string.kind_chat
        "workout" -> R.string.kind_workout
        "listening" -> R.string.kind_listening
        "recall" -> R.string.kind_recall
        "choose" -> R.string.kind_choose
        else -> R.string.kind_passage
    }
}
