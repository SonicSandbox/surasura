package dev.surasura.piyo.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.Canvas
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R
import dev.surasura.piyo.play.BonusPlay
import dev.surasura.piyo.play.Fate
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

/** A word and how it went. */
@Composable
private fun WordFate(word: String, fate: Fate) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(word, color = PiyoTokens.ink, fontSize = 20.sp, lineHeight = 28.sp, fontWeight = FontWeight.SemiBold)
        when (fate) {
            Fate.STAYED -> StateWord(stringResource(R.string.fate_stayed), PiyoTokens.ok)
            Fate.AGAIN -> StateWord(stringResource(R.string.fate_again), PiyoTokens.warn)
            Fate.TOMORROW -> StateWord(stringResource(R.string.fate_tomorrow), PiyoTokens.warn)
            Fate.OVER -> StateWord(stringResource(R.string.fate_over), PiyoTokens.inkDim)
        }
    }
}

/** The end of a round beside the day's own: how many words made it, and the way back. */
@Composable
fun BonusEnd(bonus: BonusPlay, onAgain: () -> Unit, onClose: () -> Unit) {
    val all = bonus.won == bonus.words
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically), horizontalAlignment = Alignment.CenterHorizontally) {
            HoppingChick(180.dp)
            Slab {
                Text(stringResource(R.string.round_end), color = PiyoTokens.ink, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                IrisSweep()
                Text(stringResource(R.string.first_try, countUp(bonus.play.firstTry), bonus.play.round.items.size), color = PiyoTokens.ink, fontSize = 17.sp)
                if (!bonus.carry) {
                    BonusStars(countUp(bonus.won), bonus.words)
                    Text(pluralStringResource(R.plurals.bonus_won, bonus.words, bonus.won, bonus.words), color = PiyoTokens.ink, fontSize = 17.sp,
                        lineHeight = 25.sp)
                }
                // by name: the words of the last days all of them, those of a bonus round only when they need another go
                val named = bonus.fates.filter { (_, fate) -> bonus.carry || fate != Fate.STAYED }
                if (named.isNotEmpty()) {
                    Text(stringResource(if (bonus.carry) R.string.fate_carried else R.string.fate_left), color = PiyoTokens.inkDim, fontSize = 14.sp)
                    named.forEach { (word, fate) -> WordFate(word, fate) }
                }
                Spacer(Modifier.height(4.dp))
                val again = !all && !bonus.carry
                if (again) PiyoButton(stringResource(R.string.bonus_again), onAgain, Modifier.fillMaxWidth(), main = true, ring = PiyoTokens.warn)
                PiyoButton(stringResource(if (bonus.carry) R.string.sky_back else R.string.today_see_sky), onClose, Modifier.fillMaxWidth(), main = !again)
            }
        }
        if (all) Confetti()
    }
}
