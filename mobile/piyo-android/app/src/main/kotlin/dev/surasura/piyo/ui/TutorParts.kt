package dev.surasura.piyo.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.tutor.Helpers
import dev.surasura.piyo.tutor.TutorModel
import dev.surasura.piyo.tutor.TutorProblem

/** What a helper is saying, for the item it was asked on. */
data class Help(
    val index: Int,
    val helper: String,
    val text: String,
    val verdict: String?,
    val busy: Boolean,
    val problem: TutorProblem?,
    /** "pc" while the learner's PC is asked, and for its answer. */
    val via: String? = null,
    /** The PC was asked and couldn't answer; the key answers below. */
    val pcFailed: Boolean = false,
    /** Why it couldn't, in the PC's words. */
    val pcWhy: String? = null,
)

object FreeJudge {
    /** A free answer waits and no tutor is being asked (none answered, or none is on): the learner marks it. */
    fun selfMark(awaiting: Boolean, help: Help?): Boolean = awaiting && (help == null || !help.busy)
}

/**
 * Every word from the tutor carries this: the model's, unchecked until the PC checks it; or, from the learner's own
 * PC ([pc]), already checked there by Piyo.
 */
@Composable
fun AiMark(model: TutorModel, pc: Boolean = false) {
    if (pc) Text(stringResource(R.string.ai_mark_pc), color = PiyoTokens.ok, fontSize = 12.sp)
    else Text(stringResource(R.string.ai_mark, model.shown), color = PiyoTokens.warn, fontSize = 12.sp)
}

/** The PC couldn't answer, and [why] when it said. */
@Composable
fun PcFailed(why: String?) {
    Text(listOfNotNull(stringResource(R.string.tutor_pc_failed), why).joinToString("\n"), color = PiyoTokens.warn,
        fontSize = 14.sp, lineHeight = 20.sp)
}

@Composable
fun HelpCard(help: Help, model: TutorModel) {
    Well {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(when (help.helper) {
                Helpers.WHY -> R.string.tutor_why
                Helpers.JUDGE -> R.string.tutor_judge
                else -> R.string.tutor_new_hint
            }), color = PiyoTokens.accent, fontSize = 13.sp)
            AiMark(model, pc = help.via == "pc")
        }
        if (help.pcFailed) PcFailed(help.pcWhy)
        help.verdict?.let {
            Text(stringResource(when (it) {
                "also_right" -> R.string.verdict_also_right
                "close" -> R.string.verdict_close
                else -> R.string.verdict_wrong
            }), color = PiyoTokens.ink, fontSize = 17.sp)
        }
        when {
            help.text.isNotEmpty() -> Text(help.text, color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 24.sp)
            help.busy -> Text(stringResource(if (help.via == "pc") R.string.tutor_pc_thinking else R.string.tutor_thinking), color = PiyoTokens.inkDim, fontSize = 15.sp)
            help.helper == Helpers.HINT && help.problem == null ->
                Text(stringResource(R.string.tutor_no_new_hint), color = PiyoTokens.inkDim, fontSize = 15.sp)
        }
        help.problem?.let { Text(stringResource(it.text), color = PiyoTokens.warn, fontSize = 14.sp, lineHeight = 20.sp) }
    }
}

/** The helpers' buttons under an item. */
@Composable
fun HelperButtons(shown: Set<String>, busy: Boolean, onWhy: () -> Unit, onJudge: () -> Unit, onHint: () -> Unit) {
    if (shown.isEmpty()) return
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        if (Helpers.HINT in shown) PiyoButton(stringResource(R.string.tutor_new_hint), onHint, Modifier.weight(1f), enabled = !busy)
        if (Helpers.WHY in shown) PiyoButton(stringResource(R.string.tutor_why), onWhy, Modifier.weight(1f), enabled = !busy)
        if (Helpers.JUDGE in shown) PiyoButton(stringResource(R.string.tutor_judge), onJudge, Modifier.weight(1f), enabled = !busy)
    }
}
