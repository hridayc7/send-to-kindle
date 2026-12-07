package com.hridayc.simpleink.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.hridayc.simpleink.data.PipelineStage
import kotlin.math.hypot

/**
 * 60fps editorial 3:4 book cover canvas with a gliding fountain-pen ink sketching animation,
 * mirroring the iOS Share Sheet CoverDrawingCanvasView.
 */
@Composable
fun CoverDrawingCanvas(
    stage: PipelineStage,
    modifier: Modifier = Modifier,
) {
    val isDark = isSystemInDarkTheme()
    val paperColor = if (isDark) Color(0xFF252423) else Color(0xFFF9F7F3)
    val inkColor = if (isDark) Color(0xFFE6E6E6) else Color(0xFF1C1C1E)

    val stageCaption = when (stage) {
        PipelineStage.INGESTING -> "Reading source…"
        PipelineStage.FORMATTING -> "Typesetting…"
        PipelineStage.SKETCHING -> "Drawing cover…"
        PipelineStage.DELIVERING -> "Binding book…"
    }

    val infiniteTransition = rememberInfiniteTransition(label = "cover_sketch")
    val cycleSeconds by infiniteTransition.animateFloat(
        initialValue = 0f,
        targetValue = 6.2f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 6200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "sketch_cycle",
    )

    val drawFraction = (cycleSeconds / 4.6f).coerceIn(0f, 1f)
    val fadeAlpha = if (cycleSeconds > 5.5f) {
        (1f - (cycleSeconds - 5.5f) / 0.7f).coerceIn(0f, 1f)
    } else {
        1f
    }
    val isPenActive = cycleSeconds < 4.6f

    Surface(
        shape = RoundedCornerShape(12.dp),
        color = paperColor,
        border = BorderStroke(0.75.dp, MaterialTheme.colorScheme.outline),
        shadowElevation = 4.dp,
        modifier = modifier.aspectRatio(3f / 4f),
    ) {
        Box(modifier = Modifier.fillMaxSize()) {
            // Subtle book spine crease on the left
            Row(modifier = Modifier.fillMaxSize()) {
                Box(
                    modifier = Modifier
                        .width(9.dp)
                        .fillMaxHeight()
                        .background(inkColor.copy(alpha = 0.06f)),
                )
                Box(
                    modifier = Modifier
                        .width(0.75.dp)
                        .fillMaxHeight()
                        .background(inkColor.copy(alpha = 0.10f)),
                )
            }

            // Animated fountain-pen strokes & gliding nib tip
            Canvas(modifier = Modifier.fillMaxSize()) {
                val padX = 16.dp.toPx()
                val topPad = 24.dp.toPx()
                val bottomPad = 34.dp.toPx()
                val left = padX + 4.dp.toPx()
                val width = (size.width - padX * 2f - 4.dp.toPx()).coerceAtLeast(10f)
                val height = (size.height - topPad - bottomPad).coerceAtLeast(10f)

                val scaledProgress = drawFraction * SKETCH_STROKES.size
                var penTip: Offset? = null

                SKETCH_STROKES.forEachIndexed { index, rawPoints ->
                    val localT = (scaledProgress - index).coerceIn(0f, 1f)
                    if (localT <= 0f) return@forEachIndexed

                    val mapped = rawPoints.map { (nx, ny) ->
                        Offset(left + nx * width, topPad + ny * height)
                    }
                    val (partialPath, tip) = buildPartialPolyline(mapped, localT)
                    val strokeWidth = when {
                        index == 0 -> 1.0.dp.toPx()
                        index >= 7 -> 1.1.dp.toPx()
                        else -> 1.55.dp.toPx()
                    }
                    val opacity = (if (index == 0) 0.35f else 0.85f) * fadeAlpha

                    drawPath(
                        path = partialPath,
                        color = inkColor.copy(alpha = opacity),
                        style = Stroke(
                            width = strokeWidth,
                            cap = StrokeCap.Round,
                            join = StrokeJoin.Round,
                        ),
                    )
                    if (localT < 1f) {
                        penTip = tip
                    }
                }

                if (isPenActive && penTip != null) {
                    val tip = penTip!!
                    drawCircle(
                        color = inkColor.copy(alpha = 0.14f * fadeAlpha),
                        radius = 7.dp.toPx(),
                        center = tip,
                    )
                    drawCircle(
                        color = inkColor.copy(alpha = 0.95f * fadeAlpha),
                        radius = 2.6.dp.toPx(),
                        center = tip,
                    )
                    val nibPath = Path().apply {
                        moveTo(tip.x, tip.y)
                        lineTo(tip.x + 11.dp.toPx(), tip.y - 16.dp.toPx())
                        lineTo(tip.x + 16.dp.toPx(), tip.y - 11.dp.toPx())
                        close()
                    }
                    drawPath(
                        path = nibPath,
                        color = inkColor.copy(alpha = 0.88f * fadeAlpha),
                    )
                }
            }

            // Top micro masthead + bottom stage pill
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(vertical = 9.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = "SIMPLEINK EDITION",
                    fontSize = 7.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    fontFamily = FontFamily.Serif,
                    letterSpacing = 1.4.sp,
                    color = inkColor.copy(alpha = 0.42f),
                )

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .clip(CircleShape)
                        .background(inkColor.copy(alpha = 0.08f))
                        .padding(horizontal = 9.dp, vertical = 4.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Edit,
                        contentDescription = null,
                        tint = inkColor.copy(alpha = 0.70f),
                        modifier = Modifier.size(10.dp),
                    )
                    Spacer(modifier = Modifier.width(4.dp))
                    Text(
                        text = stageCaption,
                        fontSize = 10.sp,
                        fontWeight = FontWeight.Medium,
                        color = inkColor.copy(alpha = 0.72f),
                    )
                }
            }
        }
    }
}

private val SKETCH_STROKES: List<List<Pair<Float, Float>>> = listOf(
    // 1. Inner editorial frame
    listOf(0.04f to 0.04f, 0.96f to 0.04f, 0.96f to 0.96f, 0.04f to 0.96f, 0.04f to 0.04f),
    // 2. Left open page
    listOf(0.14f to 0.68f, 0.25f to 0.61f, 0.38f to 0.60f, 0.50f to 0.66f),
    // 3. Right open page
    listOf(0.50f to 0.66f, 0.62f to 0.60f, 0.75f to 0.61f, 0.86f to 0.68f),
    // 4. Book base
    listOf(0.14f to 0.68f, 0.14f to 0.75f, 0.50f to 0.74f, 0.86f to 0.75f, 0.86f to 0.68f),
    // 5. Center spine
    listOf(0.50f to 0.66f, 0.50f to 0.74f),
    // 6. Sun medallion above book
    listOf(
        0.36f to 0.44f, 0.38f to 0.34f, 0.45f to 0.28f, 0.55f to 0.28f,
        0.62f to 0.34f, 0.64f to 0.44f, 0.58f to 0.52f, 0.42f to 0.52f, 0.36f to 0.44f,
    ),
    // 7. Fountain-pen quill rising from center
    listOf(
        0.50f to 0.64f, 0.54f to 0.52f, 0.63f to 0.38f, 0.74f to 0.23f,
        0.64f to 0.26f, 0.54f to 0.39f, 0.50f to 0.64f,
    ),
    // 8-11. Horizon ink rays
    listOf(0.18f to 0.46f, 0.29f to 0.46f),
    listOf(0.22f to 0.52f, 0.32f to 0.52f),
    listOf(0.71f to 0.46f, 0.82f to 0.46f),
    listOf(0.68f to 0.52f, 0.78f to 0.52f),
    // 12-13. Bottom title rule lines
    listOf(0.20f to 0.83f, 0.80f to 0.83f),
    listOf(0.30f to 0.89f, 0.70f to 0.89f),
)

private fun buildPartialPolyline(points: List<Offset>, progress: Float): Pair<Path, Offset> {
    val path = Path()
    val first = points.firstOrNull() ?: return path to Offset.Zero
    path.moveTo(first.x, first.y)
    if (points.size <= 1) return path to first

    val lengths = FloatArray(points.size - 1)
    var total = 0f
    for (i in 0 until points.size - 1) {
        val len = hypot(points[i + 1].x - points[i].x, points[i + 1].y - points[i].y)
        lengths[i] = len
        total += len
    }

    var remaining = total * progress.coerceIn(0f, 1f)
    var tip = first
    for (i in 0 until points.size - 1) {
        val seg = lengths[i]
        val p0 = points[i]
        val p1 = points[i + 1]
        if (remaining >= seg) {
            path.lineTo(p1.x, p1.y)
            tip = p1
            remaining -= seg
        } else if (seg > 0f) {
            val ratio = remaining / seg
            val interp = Offset(
                x = p0.x + (p1.x - p0.x) * ratio,
                y = p0.y + (p1.y - p0.y) * ratio,
            )
            path.lineTo(interp.x, interp.y)
            tip = interp
            break
        }
    }
    return path to tip
}
