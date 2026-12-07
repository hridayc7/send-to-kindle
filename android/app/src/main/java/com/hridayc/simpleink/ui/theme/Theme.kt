package com.hridayc.simpleink.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

object SimpleInkColors {
    // Light (matches iOS Standard grouped palette)
    val LightBg = Color(0xFFF5F5F7)
    val LightSurface = Color(0xFFFFFFFF)
    val LightFill = Color(0xFFF2F2F7)
    val LightLabel = Color(0xFF1D1D1F)
    val LightSecondary = Color(0xFF6E6E73)
    val LightHairline = Color(0x14000000)

    // Dark (matches iOS true-black elevated dark palette)
    val DarkBg = Color(0xFF000000)
    val DarkSurface = Color(0xFF1C1C1E)
    val DarkFill = Color(0xFF2C2C2E)
    val DarkLabel = Color(0xFFF5F5F7)
    val DarkSecondary = Color(0xFF98989D)
    val DarkHairline = Color(0x1AFFFFFF)

    val AccentGreen = Color(0xFF30D158)
    val DestructiveRed = Color(0xFFFF3B30)
}

private val LightColorScheme = lightColorScheme(
    primary = Color(0xFF111111),
    onPrimary = Color(0xFFFFFFFF),
    secondary = Color(0xFF4A4A4F),
    onSecondary = Color(0xFFFFFFFF),
    background = SimpleInkColors.LightBg,
    onBackground = SimpleInkColors.LightLabel,
    surface = SimpleInkColors.LightSurface,
    onSurface = SimpleInkColors.LightLabel,
    surfaceVariant = SimpleInkColors.LightFill,
    onSurfaceVariant = SimpleInkColors.LightSecondary,
    outline = SimpleInkColors.LightHairline,
    outlineVariant = SimpleInkColors.LightHairline,
    error = SimpleInkColors.DestructiveRed,
    onError = Color.White,
)

private val DarkColorScheme = darkColorScheme(
    primary = Color(0xFFFFFFFF),
    onPrimary = Color(0xFF000000),
    secondary = Color(0xFFB0B0B6),
    onSecondary = Color(0xFF000000),
    background = SimpleInkColors.DarkBg,
    onBackground = SimpleInkColors.DarkLabel,
    surface = SimpleInkColors.DarkSurface,
    onSurface = SimpleInkColors.DarkLabel,
    surfaceVariant = SimpleInkColors.DarkFill,
    onSurfaceVariant = SimpleInkColors.DarkSecondary,
    outline = SimpleInkColors.DarkHairline,
    outlineVariant = SimpleInkColors.DarkHairline,
    error = Color(0xFFFF453A),
    onError = Color.Black,
)

private val SimpleInkTypography = Typography(
    headlineLarge = TextStyle(
        fontSize = 32.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = (-0.8).sp,
        lineHeight = 38.sp,
    ),
    headlineMedium = TextStyle(
        fontSize = 24.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = (-0.5).sp,
        lineHeight = 30.sp,
    ),
    titleLarge = TextStyle(
        fontSize = 20.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = (-0.3).sp,
        lineHeight = 26.sp,
    ),
    titleMedium = TextStyle(
        fontSize = 16.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = (-0.2).sp,
        lineHeight = 22.sp,
    ),
    bodyLarge = TextStyle(
        fontSize = 15.sp,
        fontWeight = FontWeight.Normal,
        lineHeight = 22.sp,
    ),
    bodyMedium = TextStyle(
        fontSize = 14.sp,
        fontWeight = FontWeight.Normal,
        lineHeight = 20.sp,
    ),
    labelMedium = TextStyle(
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = 0.1.sp,
    ),
)

@Composable
fun SimpleInkTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    val scheme = if (darkTheme) DarkColorScheme else LightColorScheme
    MaterialTheme(
        colorScheme = scheme,
        typography = SimpleInkTypography,
        content = content,
    )
}
