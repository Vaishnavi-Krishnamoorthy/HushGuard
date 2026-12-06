package com.hushguard.android.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val HushGuardColors = darkColorScheme(
    primary = Color(0xFF72D7A5),
    onPrimary = Color(0xFF082115),
    secondary = Color(0xFF91B9FF),
    background = Color(0xFF090A0D),
    surface = Color(0xFF151820),
    surfaceVariant = Color(0xFF202530),
    error = Color(0xFFFF6B73),
    onBackground = Color(0xFFF2F4F7),
    onSurface = Color(0xFFF2F4F7),
    onSurfaceVariant = Color(0xFFB2BAC6),
)

@Composable
fun HushGuardTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = HushGuardColors, content = content)
}
