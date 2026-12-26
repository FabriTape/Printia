package com.fabritape.printia.ui.theme

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

object PrintiaPalette {
    val BgCanvas = Color(0xFFF8FAFC)
    val BgCard = Color(0xFFFFFFFF)
    val BgPreview = Color(0xFFEEF2F6)
    val BgWood = Color(0xFFF7F1E8)
    val BgHighlight = Color(0xFFF4F8FF)

    val BorderSubtle = Color(0xFFE2E8F0)
    val BorderWood = Color(0xFFE3D2BE)
    val BorderHighlight = Color(0xFF245DC1)

    val TextPrimary = Color(0xFF131F3A)
    val TextSecondary = Color(0xFF5A6B82)
    val TextGold = Color(0xFFC29528)

    val ScanBg = Color(0xFFE3F6F5)
    val ScanBorder = Color(0xFF9FE0DD)
    val ScanFg = Color(0xFF148585)

    val PrintBg = Color(0xFFE6F0FD)
    val PrintBorder = Color(0xFFA9C8F7)
    val PrintFg = Color(0xFF245DC1)

    val ToolsBg = Color(0xFFFEF6DF)
    val ToolsBorder = Color(0xFFF2D488)
    val ToolsFg = Color(0xFFB78112)

    val AlertBg = Color(0xFFFDECE9)
    val AlertBorder = Color(0xFFF4B6AD)
    val AlertFg = Color(0xFFD44D42)

    val OkBg = Color(0xFFE6F7ED)
    val OkBorder = Color(0xFFA3DFBE)
    val OkFg = Color(0xFF238649)
}

private val PrintiaColorScheme = lightColorScheme(
    primary = PrintiaPalette.TextPrimary,
    onPrimary = Color.White,
    secondary = PrintiaPalette.ScanFg,
    background = PrintiaPalette.BgCanvas,
    surface = PrintiaPalette.BgCard,
    onBackground = PrintiaPalette.TextPrimary,
    onSurface = PrintiaPalette.TextPrimary,
    outline = PrintiaPalette.BorderSubtle
)

@Composable
fun PrintiaTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = PrintiaColorScheme,
        content = content
    )
}

@Composable
fun HighlightCard(
    modifier: Modifier = Modifier,
    title: String? = null,
    highlighted: Boolean = false,
    baseBg: Color = PrintiaPalette.BgCard,
    baseBorder: Color = PrintiaPalette.BorderSubtle,
    headerRight: (@Composable RowScope.() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit
) {
    val bgColor = if (highlighted) PrintiaPalette.BgHighlight else baseBg
    val borderStroke = if (highlighted) {
        BorderStroke(2.5.dp, PrintiaPalette.BorderHighlight)
    } else {
        BorderStroke(1.dp, baseBorder)
    }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(12.dp),
        color = bgColor,
        border = borderStroke
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            if (title != null || headerRight != null) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    if (title != null) {
                        Text(
                            text = title,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Bold,
                            color = PrintiaPalette.TextPrimary
                        )
                    }
                    if (headerRight != null) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            content = headerRight
                        )
                    }
                }
            }
            content()
        }
    }
}

@Composable
fun HelpCircleButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Box(
        modifier = modifier
            .size(26.dp)
            .clip(CircleShape)
            .background(PrintiaPalette.ToolsBg)
            .border(1.dp, PrintiaPalette.ToolsBorder, CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = "?",
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            color = PrintiaPalette.ToolsFg
        )
    }
}
