package dev.surasura.piyo.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.ContentTransform
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.surasura.piyo.R

/** The app outside a round: [content] of the [place], and the tabs under the three that have one. */
@Composable
fun Shell(place: Place, /** Days that no longer match, on the Days tab. */ changed: Int, /** A round made now waits on the Live tab. */ waiting: Boolean,
          onPlace: (Place) -> Unit, content: @Composable (Place) -> Unit) {
    val motion = motionOn()
    Column(Modifier.fillMaxSize().background(PiyoTokens.bg)) {
        AnimatedContent(place, Modifier.weight(1f).fillMaxWidth(), transitionSpec = {
            if (motion) travel(initialState, targetState) else EnterTransition.None togetherWith ExitTransition.None
        }, label = "place") { shown -> Box(Modifier.fillMaxSize()) { content(shown) } }
        if (place.tab != null) {
            Box(Modifier.fillMaxWidth().height(1.dp).background(PiyoTokens.line))
            Row(Modifier.fillMaxWidth().background(PiyoTokens.frame)) {
                Tab(Icon.Today, R.string.tab_today, place == Place.Today, null, Modifier.weight(1f)) { onPlace(Place.Today) }
                Tab(Icon.Days, R.string.tab_days, place == Place.Days, changed.takeIf { it > 0 }?.toString(), Modifier.weight(1f)) { onPlace(Place.Days) }
                Tab(Icon.Live, R.string.tab_live, place == Place.Live, if (waiting) "1" else null, Modifier.weight(1f)) { onPlace(Place.Live) }
            }
        }
    }
}

private fun travel(from: Place, to: Place): ContentTransform {
    if (from == Place.Sky || to == Place.Sky) return fadeIn(tween(420)) togetherWith fadeOut(tween(240))
    val way = to.depth.compareTo(from.depth)
    if (way == 0) return fadeIn(tween(180)) togetherWith fadeOut(tween(100))
    return (slideInHorizontally(tween(280)) { way * it / 5 } + fadeIn(tween(220))) togetherWith (slideOutHorizontally(tween(280)) { -way * it / 8 } + fadeOut(tween(140)))
}

@Composable
private fun Tab(icon: Icon, name: Int, chosen: Boolean, badge: String?, modifier: Modifier, onClick: () -> Unit) {
    val motion = motionOn()
    val pop = remember { Animatable(1f) }
    LaunchedEffect(chosen) {
        if (!chosen || !motion) return@LaunchedEffect
        pop.snapTo(0.75f)
        pop.animateTo(1f, spring(0.35f, Spring.StiffnessMedium))
    }
    val colour = if (chosen) PiyoTokens.ink else PiyoTokens.inkDim
    Column(modifier.selectable(chosen, role = Role.Tab, onClick = onClick).padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box {
            Box(Modifier.graphicsLayer { scaleX = pop.value; scaleY = pop.value }) { PiyoIcon(icon, colour) }
            if (badge != null) Box(Modifier.align(Alignment.TopEnd).offset(x = 12.dp, y = (-5).dp).sizeIn(minWidth = 18.dp, minHeight = 18.dp)
                .background(PiyoTokens.warn, CircleShape).padding(horizontal = 5.dp), contentAlignment = Alignment.Center) {
                Text(badge, color = PiyoTokens.bg, fontSize = 11.sp, lineHeight = 14.sp, fontWeight = FontWeight.Bold)
            }
        }
        Text(stringResource(name), color = colour, fontSize = 13.sp, fontWeight = if (chosen) FontWeight.SemiBold else FontWeight.Normal)
    }
}
