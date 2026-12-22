package dev.surasura.piyo.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.pack.Item
import dev.surasura.piyo.play.BonusPlay
import dev.surasura.piyo.play.BonusTask
import dev.surasura.piyo.play.Offer

/** "Light the last 2 stars", or "Make 6 stars brighter" once every word is lit. */
@Composable
fun offerLabel(offer: Offer): String =
    if (offer.dark > 0) pluralStringResource(R.plurals.bonus_light, offer.dark, offer.dark)
    else pluralStringResource(R.plurals.bonus_brighter, offer.words, offer.words)

/** A star for each word of a round beside the day's own: the [won] ones lit, each with a pop. */
@Composable
fun BonusStars(won: Int, words: Int) {
    val said = pluralStringResource(R.plurals.sky_lit, words, won, words)
    Row(Modifier.semantics { contentDescription = said }, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        repeat(words) { i -> BonusStar(i < won) }
    }
}

@Composable
private fun BonusStar(lit: Boolean) {
    val motion = motionOn()
    val pop = remember { Animatable(1f) }
    LaunchedEffect(lit) {
        if (!lit || !motion) return@LaunchedEffect
        pop.snapTo(2.2f)
        pop.animateTo(1f, spring(0.35f, Spring.StiffnessMediumLow))
    }
    Canvas(Modifier.size(18.dp)) {
        if (lit) {
            val glow = 9.dp.toPx() * pop.value
            drawCircle(Brush.radialGradient(listOf(PiyoTokens.warn.copy(alpha = 0.6f), PiyoTokens.warn.copy(alpha = 0f)), center, glow), glow)
            drawCircle(PiyoTokens.warn, 4.5.dp.toPx() * pop.value)
        } else drawCircle(PiyoTokens.inkFaint, 4.dp.toPx(), style = Stroke(1.3.dp.toPx()))
    }
}

/** Where the word is on its way from heard to written; nothing for a word asked only once. */
@Composable
fun BonusSteps(task: BonusTask) {
    if (task.steps < 2) return
    val names = if (task.steps == 3) listOf(R.string.bonus_hear, R.string.bonus_choose, R.string.bonus_write)
        else listOf(R.string.bonus_hear, R.string.bonus_write)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        names.forEachIndexed { i, name ->
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Box(Modifier.fillMaxWidth().height(3.dp).background(if (i < task.step) PiyoTokens.warn else PiyoTokens.lineHi, BUTTON_SHAPE))
                Text(stringResource(name), color = if (i + 1 == task.step) PiyoTokens.ink else PiyoTokens.inkDim, fontSize = 13.sp)
            }
        }
    }
}

/** A word to hear and see before it is asked for: large, with its reading, its line and what it means. */
@Composable
fun LookItem(item: Item.Look, onPlay: (String?) -> Unit) {
    Slab {
        Text(item.word, color = PiyoTokens.ink, fontSize = 34.sp, lineHeight = 42.sp, fontWeight = FontWeight.Bold)
        item.reading?.let { Text(it, color = PiyoTokens.accent, fontSize = 18.sp) }
        item.hint?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 16.sp, lineHeight = 23.sp) }
    }
    Slab {
        Text(item.text, color = PiyoTokens.ink, fontSize = 22.sp, lineHeight = 34.sp)
        if (item.audio != null) PiyoButton(stringResource(R.string.replay), { onPlay(item.audio) }, Modifier.fillMaxWidth())
        item.translation?.let { Text(it, color = PiyoTokens.inkDim, fontSize = 15.sp, lineHeight = 22.sp) }
    }
}

/** The end of a round beside the day's own: how many words made it, and the way back. */
@Composable
fun BonusEnd(bonus: BonusPlay, onClose: () -> Unit) {
    val all = bonus.won == bonus.words
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically), horizontalAlignment = Alignment.CenterHorizontally) {
            HoppingChick(180.dp)
            Slab {
                Text(stringResource(R.string.round_end), color = PiyoTokens.ink, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                IrisSweep()
                BonusStars(countUp(bonus.won), bonus.words)
                Text(pluralStringResource(if (bonus.carry) R.plurals.carry_won else R.plurals.bonus_won, bonus.words, bonus.won, bonus.words),
                    color = PiyoTokens.ink, fontSize = 17.sp, lineHeight = 25.sp)
                if (!all) Text(stringResource(if (bonus.carry) R.string.carry_rest else R.string.bonus_rest), color = PiyoTokens.inkDim,
                    fontSize = 15.sp, lineHeight = 22.sp, textAlign = TextAlign.Start)
                Spacer(Modifier.height(4.dp))
                PiyoButton(stringResource(if (bonus.carry) R.string.sky_back else R.string.today_see_sky), onClose, Modifier.fillMaxWidth(), main = true)
            }
        }
        if (all) Confetti()
    }
}
