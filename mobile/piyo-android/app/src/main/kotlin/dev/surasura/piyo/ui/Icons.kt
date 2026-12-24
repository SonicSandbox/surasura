package dev.surasura.piyo.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** The app's own line icons, 24 units across. */
enum class Icon(internal val path: String) {
    Back("M15 5 L8 12 L15 19"),
    Sync("M20 11 A8 8 0 0 0 5.6 7.4 L4 9 M4 4 V9 H9 M4 13 A8 8 0 0 0 18.4 16.6 L20 15 M20 20 V15 H15"),
    Settings("M4 8 H13 M19 8 H20 M4 16 H5 M11 16 H20 M16 5.5 A2.5 2.5 0 1 1 15.99 5.5 Z M8 13.5 A2.5 2.5 0 1 1 7.99 13.5 Z"),
    Today("M12 3.5 L14.6 9 L20.6 9.7 L16.1 13.8 L17.3 19.8 L12 16.8 L6.7 19.8 L7.9 13.8 L3.4 9.7 L9.4 9 Z"),
    Days("M5 6.5 H19 V19.5 H5 Z M5 10.5 H19 M9 4 V8 M15 4 V8"),
    Live("M4.5 5.5 H19.5 V16 H11 L7 19.5 V16 H4.5 Z"),
    Tick("M5 12.5 L10 17.5 L19 7"),
}

/** [icon] drawn in [colour]; [turn] degrees, read while drawing. */
@Composable
fun PiyoIcon(icon: Icon, colour: Color, size: Dp = 24.dp, stroke: Float = 1.8f, turn: () -> Float = { 0f }) {
    val path = remember(icon) { PathParser().parsePathString(icon.path).toPath() }
    Canvas(Modifier.size(size).graphicsLayer { rotationZ = turn() }) {
        scale(this.size.width / 24f, androidx.compose.ui.geometry.Offset.Zero) {
            drawPath(path, colour, style = Stroke(stroke, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}

/** An icon to tap, 48 dp across, read out as [name]. */
@Composable
fun IconButton(icon: Icon, name: String, onClick: () -> Unit, colour: Color = PiyoTokens.inkDim, enabled: Boolean = true,
               turn: () -> Float = { 0f }) {
    Box(
        Modifier.size(48.dp).clip(CircleShape).clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { contentDescription = name },
        contentAlignment = Alignment.Center,
    ) { PiyoIcon(icon, colour, turn = turn) }
}
