package dev.surasura.piyo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.intl.LocaleList
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.AppViewModel
import dev.surasura.piyo.R
import dev.surasura.piyo.tutor.Helpers
import dev.surasura.piyo.tutor.TutorModel
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.play.Badge
import dev.surasura.piyo.play.Cheer
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import dev.surasura.piyo.play.Answer
import dev.surasura.piyo.play.RoundPlay
import dev.surasura.piyo.play.SecondHint

/** A round: one item at a time in one slab, one clear action under it. */
@Composable
fun RoundScreen(now: AppViewModel.Playing, language: String, view: RoundPlay.View, kept: Boolean?, cheering: Cheering,
                onChoose: (Int) -> Unit, onType: (String) -> Unit, onSaid: () -> Unit, onTryAgain: () -> Unit, onNext: () -> Unit,
                onPlay: (String?) -> Unit, onClose: () -> Unit, onFree: (String) -> Unit, onMark: (Boolean) -> Unit,
                tutor: TutorHelp? = null, /** Another bonus round, right after this one. */ onAgain: () -> Unit = {}) {
    Buzz(cheering.cheer, cheering.count)
    CompositionLocalProvider(LocalCheering provides cheering) {
        RoundBody(now, language, view, kept, Actions(onChoose, onType, onSaid, onTryAgain, onNext, onPlay, onClose, onFree, onMark, onAgain), tutor)
    }
}

/** The tutor on the round screen: null when it is off or has no key. */
class TutorHelp(val model: TutorModel, val help: Help?, val onWhy: () -> Unit, val onJudge: () -> Unit, val onHint: () -> Unit,
                val onChat: () -> Unit)

/** The answer's cheer and the round's badges, as the view model keeps them. */
data class Cheering(val cheer: Cheer?, val count: Int, val badges: List<Badge>)

private val LocalCheering = compositionLocalOf { Cheering(null, 0, emptyList()) }

private class Actions(val onChoose: (Int) -> Unit, val onType: (String) -> Unit, val onSaid: () -> Unit, val onTryAgain: () -> Unit,
                      val onNext: () -> Unit, val onPlay: (String?) -> Unit, val onClose: () -> Unit,
                      val onFree: (String) -> Unit, val onMark: (Boolean) -> Unit, val onAgain: () -> Unit)

@Composable
private fun RoundBody(now: AppViewModel.Playing, language: String, view: RoundPlay.View, kept: Boolean?, actions: Actions,
                      tutor: TutorHelp?) {
    val round = now.play.round
    val onClose = actions.onClose
    val onPlay = actions.onPlay
    val motion = motionOn()
    val cheering = LocalCheering.current
    Box(Modifier.fillMaxSize().background(PiyoTokens.bg).imePadding()) {
    Column(Modifier.fillMaxSize()) {
        Bar {
            val close = stringResource(R.string.close_round)
            Box(
                Modifier
                    .size(40.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button) { onClose() }
                    .semantics { contentDescription = close },
                contentAlignment = Alignment.Center,
            ) { Text("✕", color = PiyoTokens.ink, fontSize = 18.sp) }
            Spacer(Modifier.size(8.dp))
            Text(round.title, color = PiyoTokens.ink, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f), maxLines = 1)
            if (!view.finished) StreakFlame(view.streak)
            Spacer(Modifier.size(12.dp))
            val bonus = now.bonus
            if (bonus != null) BonusStars(bonus.won, bonus.words)
            else Text(
                stringResource(R.string.progress, view.index + 1, round.items.size),
                color = PiyoTokens.inkDim, fontSize = 14.sp,
            )
        }
        if (!view.finished) RoundLine(view.index + if (view.step == RoundPlay.Step.SHOWN && !view.awaitingMark) 1 else 0, round.items.size)
        if (view.finished && now.bonus != null) return@Column BonusEnd(now.bonus, actions.onAgain, onClose)
        if (view.finished) {
            RoundEnd(view, round.items.size, round.kind == "scene", kept, LocalCheering.current.badges, onClose)
            return@Column
        }
        // A round with a text (a reading round's story) opens on it; the questions follow, and it can be read again.
        var reading by rememberSaveable(round.roundId) { mutableStateOf(round.text != null) }
        val story = round.text
        if (reading && story != null) {
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Slab { Text(story, color = PiyoTokens.ink, fontSize = 22.sp, lineHeight = 36.sp) }
                round.textAudio?.let { PiyoButton(stringResource(R.string.replay), { onPlay(it) }, Modifier.fillMaxWidth()) }
            }
            PiyoButton(stringResource(R.string.start_questions), { reading = false },
                Modifier.fillMaxWidth().background(PiyoTokens.frame).padding(16.dp), main = true)
            return@Column
        }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            if (story != null) PiyoButton(stringResource(R.string.read_story), { reading = true })
            if (now.practiceOnly) StateWord(stringResource(when {
                now.bonus?.takeIf { !view.finished }?.task?.filler == true -> R.string.bonus_filler
                now.bonus != null -> R.string.bonus_practice
                else -> R.string.practice_only
            }), PiyoTokens.inkDim)
            val who = round.speaker?.let { it.name ?: it.role }
            when {
                who != null && round.purpose != null -> stringResource(R.string.speaker_purpose, who, round.purpose)
                else -> who ?: round.purpose
            }?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp) }
            // One content per item (so a typed answer starts empty on each), sliding in from the side.
            AnimatedContent(
                targetState = view,
                contentKey = { it.index },
                transitionSpec = {
                    if (motion) (slideInHorizontally { it / 3 } + fadeIn()) togetherWith (slideOutHorizontally { -it / 3 } + fadeOut())
                    else fadeIn(androidx.compose.animation.core.snap()) togetherWith fadeOut(androidx.compose.animation.core.snap())
                },
                label = "item",
            ) { shown ->
                Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    when (val item = round.items[shown.index]) {
                        is Item.Choice -> ChoiceItem(item, shown, actions.onChoose, onPlay)
                        is Item.Cloze -> TypedItem(item, shown, language, actions.onType, onPlay)
                        is Item.Dictation -> TypedItem(item, shown, language, actions.onType, onPlay)
                        is Item.Scene -> SceneItem(item, shown, who, actions.onSaid, onPlay)
                        is Item.Free -> FreeItem(item, shown, language, actions.onFree, onPlay)
                    }
                }
            }
            tutor?.let { t ->
                val item = round.items[view.index]
                val helpers = Helpers.shown(item, view.step, view.rightInTheEnd, view.lastTyped, ready = true,
                    awaitingMark = view.awaitingMark)
                val help = t.help?.takeIf { it.index == view.index }
                HelperButtons(helpers, help?.busy == true, t.onWhy, t.onJudge, t.onHint)
                help?.let { HelpCard(it, t.model) }
            }
            val item = round.items[view.index]
            if (item is Item.Free && FreeJudge.selfMark(view.awaitingMark, tutor?.help?.takeIf { it.index == view.index })) {
                Text(stringResource(R.string.self_mark), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    PiyoButton(stringResource(R.string.self_had_it), { actions.onMark(true) }, Modifier.weight(1f), main = true)
                    PiyoButton(stringResource(R.string.self_not_yet), { actions.onMark(false) }, Modifier.weight(1f))
                }
            }
        }
        if (view.step == RoundPlay.Step.SHOWN && !view.awaitingMark) {
            if (tutor != null && round.items[view.index] is Item.Scene && view.index == round.items.lastIndex) {
                PiyoButton(stringResource(R.string.chat_start, round.speaker?.name ?: round.speaker?.role ?: ""),
                    tutor.onChat, Modifier.fillMaxWidth().background(PiyoTokens.frame).padding(start = 16.dp, end = 16.dp, top = 16.dp))
            }
            Row(Modifier.fillMaxWidth().background(PiyoTokens.frame).padding(16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                if (round.items[view.index] is Item.Scene) {
                    PiyoButton(stringResource(R.string.try_again), actions.onTryAgain, Modifier.weight(1f))
                }
                PiyoButton(stringResource(if (view.index == round.items.lastIndex) R.string.finish else R.string.next), actions.onNext,
                    Modifier.weight(1f), main = true)
            }
        }
    }
    if (!view.finished) StreakWow(cheering.cheer, cheering.count)
    }
}

/** The answer's badge (a spring pop), and on a retry the word to try again. */
@Composable
private fun Verdict(play: RoundPlay.View) {
    if (play.step == RoundPlay.Step.ASKING) return
    val cheering = LocalCheering.current
    val cheer = cheering.cheer ?: if (play.step == RoundPlay.Step.SHOWN && play.rightInTheEnd) Cheer.Right else Cheer.Miss
    Row(verticalAlignment = Alignment.CenterVertically) {
        CheerBadge(cheer, cheering.count, if (cheer == Cheer.Miss) 0 else play.streak)
        if (play.step == RoundPlay.Step.RETRY) {
            Spacer(Modifier.size(12.dp))
            Text(stringResource(R.string.try_again), color = PiyoTokens.warn, fontSize = 15.sp)
        }
    }
}

/** Shakes once on a miss, swells once on a right answer. */
@Composable
private fun Modifier.onAnswer(): Modifier {
    val cheering = LocalCheering.current
    return shake(cheering.count, cheering.cheer == Cheer.Miss).swell(cheering.count, cheering.cheer != null && cheering.cheer != Cheer.Miss)
}

@Composable
private fun HintWell(item: Item, play: RoundPlay.View) {
    if (play.step == RoundPlay.Step.SHOWN) return
    item.hint?.let { hint ->
        Well {
            Text(stringResource(R.string.hint), color = PiyoTokens.accent, fontSize = 13.sp)
            Text(hint, color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 24.sp)
        }
    }
    if (play.step != RoundPlay.Step.RETRY) return
    val shape = when (item) {
        is Item.Cloze -> SecondHint.shape(item.accepted, item.parts)
        is Item.Dictation -> SecondHint.shape(item.accepted, item.parts)
        else -> ""
    }
    if (shape.isNotEmpty()) {
        Well {
            Text(stringResource(R.string.second_hint), color = PiyoTokens.accent, fontSize = 13.sp)
            Text(shape, color = PiyoTokens.ink, fontSize = 20.sp, lineHeight = 28.sp)
        }
    }
}

@Composable
private fun Translation(item: Item, play: RoundPlay.View) {
    if (play.step == RoundPlay.Step.SHOWN) {
        item.translation?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp) }
    }
}

@Composable
private fun ChoiceItem(item: Item.Choice, play: RoundPlay.View, onChoose: (Int) -> Unit, onPlay: (String?) -> Unit) {
    val missed = play.chosen.filter { it != item.answer }.toSet()
    val greyed = if (play.step == RoundPlay.Step.RETRY) SecondHint.greyed(item, play.chosen) else null
    Slab(Modifier.onAnswer()) {
        Text(item.prompt, color = PiyoTokens.ink, fontSize = 22.sp, lineHeight = 34.sp)
        if (item.promptAudio != null) PiyoButton(stringResource(R.string.replay), { onPlay(item.promptAudio) })
    }
    Verdict(play)
    HintWell(item, play)
    val shown = play.step == RoundPlay.Step.SHOWN
    item.choices.forEachIndexed { index, choice ->
        val right = shown && index == item.answer
        val wrong = index in missed
        if (index == greyed) {
            PiyoButton(choice, {}, Modifier.fillMaxWidth(), enabled = false)
            return@forEachIndexed
        }
        PiyoButton(
            text = when {
                right -> "✓ $choice"
                wrong -> "✕ $choice"
                else -> choice
            },
            onClick = { onChoose(index) },
            modifier = Modifier.fillMaxWidth(),
            enabled = !shown && !wrong,
            ring = when {
                right -> PiyoTokens.ok
                wrong -> PiyoTokens.warn
                else -> null
            },
            textAlign = TextAlign.Start,
        )
    }
    if (shown) {
        item.explanation?.let { Text(it, color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 24.sp) }
        Translation(item, play)
        if (item.exampleAudio != null) PiyoButton(stringResource(R.string.replay), { onPlay(item.exampleAudio) })
    }
}

@Composable
private fun TypedItem(item: Item, play: RoundPlay.View, language: String, onType: (String) -> Unit, onPlay: (String?) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    val shown = play.step == RoundPlay.Step.SHOWN
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    when (item) {
        is Item.Cloze -> Slab(Modifier.onAnswer()) {
            if (item.line == Item.BLANK) Text(stringResource(R.string.bonus_recall), color = PiyoTokens.inkDim, fontSize = 16.sp)
            Text(
                buildAnnotatedString {
                    append(item.before)
                    if (shown) withStyle(SpanStyle(color = PiyoTokens.accent, fontWeight = FontWeight.SemiBold)) { append(item.answer) }
                    else withStyle(SpanStyle(color = PiyoTokens.accent)) { append("＿＿＿") }
                    append(item.after)
                },
                color = PiyoTokens.ink, fontSize = 22.sp, lineHeight = 34.sp,
            )
            if (shown && item.audio != null) PiyoButton(stringResource(R.string.replay), { onPlay(item.audio) })
        }
        is Item.Dictation -> Slab(Modifier.onAnswer()) {
            PiyoButton(stringResource(R.string.replay), { onPlay(item.audio) }, Modifier.fillMaxWidth())
            if (shown) {
                Text(item.text, color = PiyoTokens.ink, fontSize = 22.sp, lineHeight = 34.sp)
                val typed = play.lastTyped
                if (!play.rightInTheEnd && typed != null) {
                    Text(stringResource(R.string.your_answer), color = PiyoTokens.accent, fontSize = 13.sp)
                    Text(diffText(item.text, typed), fontSize = 20.sp, lineHeight = 30.sp)
                }
            }
        }
        is Item.Choice, is Item.Scene, is Item.Free -> Unit
    }
    Verdict(play)
    HintWell(item, play)
    if (!shown) {
        val check = { if (Answer.normalise(text).isNotEmpty()) onType(text) }
        Box(
            Modifier
                .onAnswer()
                .fillMaxWidth()
                .background(PiyoTokens.cut, BUTTON_SHAPE)
                .border(1.dp, PiyoTokens.lineHi, BUTTON_SHAPE)
                .padding(16.dp),
        ) {
            if (text.isEmpty()) {
                Text(
                    stringResource(if (item is Item.Dictation) R.string.type_heard else R.string.type_answer),
                    color = PiyoTokens.inkFaint, fontSize = 20.sp,
                )
            }
            BasicTextField(
                value = text,
                onValueChange = { text = it },
                textStyle = TextStyle(color = PiyoTokens.ink, fontSize = 20.sp, lineHeight = 30.sp),
                cursorBrush = SolidColor(PiyoTokens.accent),
                // The keyboard is asked for the pack's language (the labels never are).
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done, hintLocales = LocaleList(language)),
                // Only ✓ Check sends an answer: a Japanese keyboard's ⏎ also confirms a conversion, and must never
                // spend a try. ⏎ here just closes the keyboard.
                keyboardActions = KeyboardActions(onDone = { keyboard?.hide() }),
                modifier = Modifier.fillMaxWidth().focusRequester(focus),
            )
        }
        PiyoButton(stringResource(R.string.check), check, Modifier.fillMaxWidth(), enabled = Answer.normalise(text).isNotEmpty(), main = true)
        LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    }
    Translation(item, play)
}

/** A free answer: the task, a field for several lines, ✓ Check; then the model answer, while it is judged. */
@Composable
private fun FreeItem(item: Item.Free, play: RoundPlay.View, language: String, onFree: (String) -> Unit, onPlay: (String?) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    val shown = play.step == RoundPlay.Step.SHOWN
    Slab { Text(item.prompt, color = PiyoTokens.ink, fontSize = 20.sp, lineHeight = 30.sp) }
    if (!shown) {
        item.hint?.let { hint ->
            Well {
                Text(stringResource(R.string.hint), color = PiyoTokens.accent, fontSize = 13.sp)
                Text(hint, color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 24.sp)
            }
        }
        Box(
            Modifier
                .fillMaxWidth()
                .background(PiyoTokens.cut, BUTTON_SHAPE)
                .border(1.dp, PiyoTokens.lineHi, BUTTON_SHAPE)
                .padding(16.dp),
        ) {
            if (text.isEmpty()) Text(stringResource(R.string.type_answer), color = PiyoTokens.inkFaint, fontSize = 20.sp)
            BasicTextField(
                value = text,
                onValueChange = { text = it },
                textStyle = TextStyle(color = PiyoTokens.ink, fontSize = 20.sp, lineHeight = 30.sp),
                cursorBrush = SolidColor(PiyoTokens.accent),
                keyboardOptions = KeyboardOptions(hintLocales = LocaleList(language)),
                minLines = 2,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        PiyoButton(stringResource(R.string.check), { if (text.isNotBlank()) onFree(text.trim()) }, Modifier.fillMaxWidth(),
            enabled = text.isNotBlank(), main = true)
    } else {
        if (!play.awaitingMark) Verdict(play)
        Text(play.lastTyped ?: "", color = PiyoTokens.ink, fontSize = 18.sp, lineHeight = 28.sp)
        Well {
            Text(stringResource(R.string.example_answer), color = PiyoTokens.accent, fontSize = 13.sp)
            Text(item.example, color = PiyoTokens.ink, fontSize = 18.sp, lineHeight = 28.sp)
        }
        item.audio?.let { PiyoButton(stringResource(R.string.replay), { onPlay(it) }) }
        Translation(item, play)
    }
}

/**
 * A character's line, heard first: its text waits behind a ? (listen before reading). The learner answers out loud
 * and says so; then the example replies, each to play, and the translation. Nothing is recorded.
 */
@Composable
private fun SceneItem(item: Item.Scene, play: RoundPlay.View, who: String?, onSaid: () -> Unit, onPlay: (String?) -> Unit) {
    val shown = play.step == RoundPlay.Step.SHOWN
    var lineOpen by rememberSaveable { mutableStateOf(false) }
    Slab {
        who?.let { Text(it, color = PiyoTokens.accent, fontSize = 14.sp) }
        if (shown || lineOpen) {
            Text(item.line, color = PiyoTokens.ink, fontSize = 22.sp, lineHeight = 34.sp)
        } else {
            val show = stringResource(R.string.show_line)
            PiyoButton("?", { lineOpen = true }, Modifier.semantics { contentDescription = show })
        }
        PiyoButton(stringResource(R.string.replay), { onPlay(item.audio) }, Modifier.fillMaxWidth())
    }
    item.prompt?.let { Text(it, color = PiyoTokens.ink, fontSize = 18.sp, lineHeight = 26.sp) }
    if (!shown) {
        val hint = item.hint
        if (play.tries > 0 && hint != null) {
            Well {
                Text(stringResource(R.string.hint), color = PiyoTokens.accent, fontSize = 13.sp)
                Text(hint, color = PiyoTokens.ink, fontSize = 16.sp, lineHeight = 24.sp)
            }
        }
        Text(stringResource(R.string.say_it), color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp)
        PiyoButton(stringResource(R.string.said_it), onSaid, Modifier.fillMaxWidth(), main = true)
    } else {
        Text(stringResource(R.string.scene_replies), color = PiyoTokens.inkDim, fontSize = 14.sp)
        item.replies.forEach { reply ->
            PiyoButton("▶ " + reply.text, { onPlay(reply.audio) }, Modifier.fillMaxWidth(), textAlign = TextAlign.Start)
        }
        Translation(item, play)
    }
}

/** The line against what they typed: the same in ink, what they missed lit, what they added struck through. */
private fun diffText(line: String, typed: String) = buildAnnotatedString {
    for (piece in Answer.diff(line, typed)) {
        when (piece.kind) {
            Answer.Kind.SAME -> withStyle(SpanStyle(color = PiyoTokens.ink)) { append(piece.text) }
            Answer.Kind.MISSED -> withStyle(SpanStyle(color = PiyoTokens.accent, textDecoration = TextDecoration.Underline)) { append(piece.text) }
            Answer.Kind.EXTRA -> withStyle(SpanStyle(color = PiyoTokens.inkFaint, textDecoration = TextDecoration.LineThrough)) { append(piece.text) }
        }
    }
}

@Composable
private fun RoundEnd(play: RoundPlay.View, items: Int, scene: Boolean, kept: Boolean?, badges: List<Badge>, onClose: () -> Unit) {
    Box(Modifier.fillMaxSize()) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            HoppingChick(180.dp)
            Slab {
                Text(stringResource(R.string.round_end), color = PiyoTokens.ink, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                IrisSweep()
                Text(
                    if (scene) stringResource(R.string.scenes_said, countUp(play.said), items)
                    else stringResource(R.string.first_try, countUp(play.firstTry), items),
                    color = PiyoTokens.ink, fontSize = 17.sp,
                )
                if (badges.isNotEmpty()) {
                    Text(stringResource(R.string.badges_earned), color = PiyoTokens.inkDim, fontSize = 14.sp)
                    badges.forEachIndexed { i, badge -> EarnedBadge(badge, 450L + 250L * i) }
                }
                when (kept) {
                    true -> StateWord(stringResource(R.string.saved_for_pc), PiyoTokens.ok)
                    false -> StateWord(stringResource(R.string.practice_not_saved), PiyoTokens.inkDim)
                    null -> Unit
                }
                Spacer(Modifier.height(4.dp))
                PiyoButton(stringResource(R.string.back_home), onClose, Modifier.fillMaxWidth(), main = true)
            }
        }
        if (Badge.Perfect in badges || Badge.SharpEars in badges) Confetti()
    }
}
