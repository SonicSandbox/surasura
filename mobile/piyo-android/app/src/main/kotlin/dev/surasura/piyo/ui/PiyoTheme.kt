package dev.surasura.piyo.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable

/** Dark from launch: Material's slots filled from Surasura's tokens. */
@Composable
fun PiyoTheme(content: @Composable () -> Unit) {
    val colors = darkColorScheme(
        background = PiyoTokens.bg,
        onBackground = PiyoTokens.ink,
        surface = PiyoTokens.slab,
        onSurface = PiyoTokens.ink,
        surfaceVariant = PiyoTokens.raised,
        onSurfaceVariant = PiyoTokens.inkDim,
        primary = PiyoTokens.accent,
        onPrimary = PiyoTokens.bg,
        secondary = PiyoTokens.piyo,
        onSecondary = PiyoTokens.bg,
        outline = PiyoTokens.line,
        outlineVariant = PiyoTokens.lineHi,
    )
    MaterialTheme(colorScheme = colors, content = content)
}
