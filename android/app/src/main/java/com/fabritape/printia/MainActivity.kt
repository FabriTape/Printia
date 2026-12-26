package com.fabritape.printia

import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.core.content.FileProvider
import com.fabritape.printia.backend.AndroidPrintHelper
import com.fabritape.printia.backend.DiscoveredScanner
import com.fabritape.printia.backend.EsclScannerClient
import com.fabritape.printia.backend.PdfTools
import com.fabritape.printia.data.HelpTopic
import com.fabritape.printia.data.PrintiaProfile
import com.fabritape.printia.data.ProfilesRepository
import com.fabritape.printia.data.TutorialsData
import com.fabritape.printia.ui.theme.HelpCircleButton
import com.fabritape.printia.ui.theme.HighlightCard
import com.fabritape.printia.ui.theme.PrintiaPalette
import com.fabritape.printia.ui.theme.PrintiaTheme
import kotlinx.coroutines.launch
import java.io.File

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            PrintiaTheme {
                PrintiaMainScreen()
            }
        }
    }
}

private enum class MainTab(val label: String) {
    SCAN("📄 Escanear"),
    PRINT("🖨️ Imprimir"),
    TOOLS("🛠️ Herramientas")
}

@Composable
fun PrintiaMainScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var activeTab by remember { mutableStateOf(MainTab.SCAN) }
    var busyMessage by remember { mutableStateOf<String?>(null) }
    var statusText by remember { mutableStateOf("Listo") }

    // Perfiles
    var profiles by remember { mutableStateOf(ProfilesRepository.loadAllProfiles(context)) }
    var selectedProfile by remember {
        val savedId = ProfilesRepository.getSelectedProfileId(context)
        mutableStateOf(profiles.firstOrNull { it.id == savedId } ?: profiles.first())
    }
    var showSaveProfileDialog by remember { mutableStateOf(false) }

    // Parámetros de escaneo
    var scannerUrl by remember { mutableStateOf(ProfilesRepository.getLastScannerUrl(context)) }
    var discoveredScanners by remember { mutableStateOf<List<DiscoveredScanner>>(emptyList()) }
    var colorMode by remember { mutableStateOf(selectedProfile.colorMode) }
    var dpi by remember { mutableIntStateOf(selectedProfile.dpi) }
    var paperSize by remember { mutableStateOf(selectedProfile.paperSize) }
    var outputFormat by remember { mutableStateOf(selectedProfile.outputFormat) }

    // Cola multipágina y vista previa
    val scanQueue = remember { mutableStateListOf<File>() }
    var previewVersion by remember { mutableIntStateOf(0) }
    var lastSavedPdf by remember { mutableStateOf<File?>(null) }

    // Impresión
    var printSourceUri by remember { mutableStateOf<Uri?>(null) }
    var printSourceName by remember { mutableStateOf("Sin documento seleccionado") }
    var printDuplex by remember { mutableStateOf(false) }

    // Herramientas: DNI & Merge
    var idFrontFile by remember { mutableStateOf<File?>(null) }
    var idBackFile by remember { mutableStateOf<File?>(null) }
    val mergeUris = remember { mutableStateListOf<Uri>() }

    // Tutoriales y diálogos
    var showTour by remember { mutableStateOf(!ProfilesRepository.isFirstRunCompleted(context)) }
    var tourStepIdx by remember { mutableIntStateOf(0) }
    var activeHelp by remember { mutableStateOf<HelpTopic?>(null) }
    var showAbout by remember { mutableStateOf(false) }

    val highlightedZone: String? = when {
        activeHelp != null -> activeHelp?.zone
        showTour -> TutorialsData.tourSteps.getOrNull(tourStepIdx)?.zone
        else -> null
    }

    LaunchedEffect(highlightedZone) {
        when (highlightedZone) {
            "device", "preview", "params", "actions" -> activeTab = MainTab.SCAN
            "print_cfg" -> activeTab = MainTab.PRINT
            "doc_tools" -> activeTab = MainTab.TOOLS
        }
    }

    fun applyProfile(p: PrintiaProfile) {
        selectedProfile = p
        colorMode = p.colorMode
        dpi = p.dpi
        paperSize = p.paperSize
        outputFormat = p.outputFormat
        ProfilesRepository.setSelectedProfileId(context, p.id)
        statusText = "Perfil aplicado: ${p.paperSize}, ${p.dpi} DPI"
    }

    fun shareOrOpenFile(file: File, mime: String) {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, mime)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        runCatching { context.startActivity(Intent.createChooser(intent, "Abrir con")) }
    }

    // Launchers de archivos / galería / cámara
    var pendingCameraFile by remember { mutableStateOf<File?>(null) }
    val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val file = pendingCameraFile
        if (ok && file != null && file.exists()) {
            scanQueue.add(file)
            previewVersion++
            statusText = "${scanQueue.size} pág(s) en cola"
        }
    }

    val pickScanImageLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            scope.launch {
                val dest = File(context.cacheDir, "scan_${System.currentTimeMillis()}.jpg")
                PdfTools.copyUriToFile(context, uri, dest)
                scanQueue.add(dest)
                previewVersion++
                statusText = "${scanQueue.size} pág(s) en cola"
            }
        }
    }

    val pickPrintDocLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            printSourceUri = uri
            printSourceName = uri.lastPathSegment ?: "Documento seleccionado"
            statusText = "Listo para imprimir"
        }
    }

    val pickIdFrontLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            scope.launch {
                val f = File(context.cacheDir, "dni_front.jpg")
                PdfTools.copyUriToFile(context, uri, f)
                idFrontFile = f
            }
        }
    }

    val pickIdBackLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            scope.launch {
                val f = File(context.cacheDir, "dni_back.jpg")
                PdfTools.copyUriToFile(context, uri, f)
                idBackFile = f
            }
        }
    }

    val pickMergeLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) {
            mergeUris.addAll(uris)
            statusText = "${mergeUris.size} archivo(s) listos para unir"
        }
    }

    Scaffold(
        containerColor = PrintiaPalette.BgCanvas
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .verticalScroll(rememberScrollState())
                .padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            // Cabecera superior + 3 pestañas principales
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = PrintiaPalette.BgCard,
                border = BorderStroke(1.dp, PrintiaPalette.BorderSubtle)
            ) {
                Column(
                    modifier = Modifier.padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column {
                            Text(
                                text = "Printia",
                                fontSize = 20.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = PrintiaPalette.TextPrimary
                            )
                            Text(
                                text = "PRINT, SCAN & TOOLS. NOTHING ELSE.",
                                fontSize = 10.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = PrintiaPalette.TextGold
                            )
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            OutlinedButton(
                                onClick = {
                                    tourStepIdx = 0
                                    showTour = true
                                },
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Tutorial inicial", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            OutlinedButton(
                                onClick = { showAbout = true },
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Acerca de", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                        }
                    }

                    // 3 Pestañas principales (único lugar con emojis)
                    val tabsHighlighted = highlightedZone == "tabs"
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(if (tabsHighlighted) PrintiaPalette.BgHighlight else PrintiaPalette.BgCanvas)
                            .border(
                                width = if (tabsHighlighted) 2.5.dp else 1.dp,
                                color = if (tabsHighlighted) PrintiaPalette.BorderHighlight else PrintiaPalette.BorderSubtle,
                                shape = RoundedCornerShape(10.dp)
                            )
                            .padding(4.dp),
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        MainTab.entries.forEach { tab ->
                            val selected = activeTab == tab
                            val (bg, border, fg) = when {
                                !selected -> Triple(PrintiaPalette.BgCard, PrintiaPalette.BorderSubtle, PrintiaPalette.TextSecondary)
                                tab == MainTab.SCAN -> Triple(PrintiaPalette.ScanBg, PrintiaPalette.ScanBorder, PrintiaPalette.ScanFg)
                                tab == MainTab.PRINT -> Triple(PrintiaPalette.PrintBg, PrintiaPalette.PrintBorder, PrintiaPalette.PrintFg)
                                else -> Triple(PrintiaPalette.ToolsBg, PrintiaPalette.ToolsBorder, PrintiaPalette.ToolsFg)
                            }
                            Surface(
                                modifier = Modifier
                                    .weight(1f)
                                    .clickable { activeTab = tab },
                                shape = RoundedCornerShape(8.dp),
                                color = bg,
                                border = BorderStroke(1.dp, border)
                            ) {
                                Box(
                                    modifier = Modifier.padding(vertical = 8.dp),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text(
                                        text = tab.label,
                                        fontSize = 12.sp,
                                        fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                                        color = fg,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // Barra desplegable de Perfiles por tamaño de hoja
            HighlightCard(
                highlighted = highlightedZone == "profiles",
                baseBg = PrintiaPalette.BgWood,
                baseBorder = PrintiaPalette.BorderWood
            ) {
                var expanded by remember { mutableStateOf(false) }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Text(
                        text = "Perfil de hoja y ajustes",
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                        color = PrintiaPalette.TextPrimary
                    )
                    HelpCircleButton(onClick = { activeHelp = TutorialsData.helpTopics["perfiles"] })
                }

                Box(modifier = Modifier.fillMaxWidth()) {
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { expanded = true },
                        shape = RoundedCornerShape(8.dp),
                        color = PrintiaPalette.BgCard,
                        border = BorderStroke(1.dp, PrintiaPalette.BorderWood)
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = selectedProfile.name,
                                fontSize = 12.sp,
                                color = PrintiaPalette.TextPrimary,
                                modifier = Modifier.weight(1f),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text("▼", fontSize = 11.sp, color = PrintiaPalette.TextSecondary)
                        }
                    }

                    DropdownMenu(
                        expanded = expanded,
                        onDismissRequest = { expanded = false },
                        modifier = Modifier.background(PrintiaPalette.BgCard)
                    ) {
                        profiles.forEach { p ->
                            DropdownMenuItem(
                                text = {
                                    Text(
                                        text = p.name,
                                        fontSize = 12.sp,
                                        fontWeight = if (p.id == selectedProfile.id) FontWeight.Bold else FontWeight.Normal,
                                        color = PrintiaPalette.TextPrimary
                                    )
                                },
                                onClick = {
                                    expanded = false
                                    applyProfile(p)
                                }
                            )
                        }
                    }
                }

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = { showSaveProfileDialog = true },
                        shape = RoundedCornerShape(8.dp),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp)
                    ) {
                        Text("Guardar actual", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                    }
                    OutlinedButton(
                        onClick = {
                            if (selectedProfile.builtin) {
                                activeHelp = TutorialsData.helpTopics["perfiles"]
                            } else if (ProfilesRepository.deleteCustomProfile(context, selectedProfile.id)) {
                                profiles = ProfilesRepository.loadAllProfiles(context)
                                applyProfile(profiles.first())
                                statusText = "Perfil eliminado"
                            }
                        },
                        shape = RoundedCornerShape(8.dp),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp)
                    ) {
                        Text(
                            "Eliminar",
                            fontSize = 12.sp,
                            color = if (selectedProfile.builtin) PrintiaPalette.TextSecondary else PrintiaPalette.AlertFg
                        )
                    }
                }
            }

            if (busyMessage != null) {
                LinearProgressIndicator(
                    modifier = Modifier.fillMaxWidth(),
                    color = PrintiaPalette.ScanFg,
                    trackColor = PrintiaPalette.ScanBg
                )
            }

            // Contenido del módulo activo
            when (activeTab) {
                MainTab.SCAN -> {
                    // Tarjeta Dispositivo eSCL / Cámara
                    HighlightCard(
                        title = "Dispositivo (eSCL Wi-Fi o Cámara)",
                        highlighted = highlightedZone == "device",
                        headerRight = {
                            Surface(
                                shape = RoundedCornerShape(50),
                                color = if (scannerUrl.isNotBlank()) PrintiaPalette.OkBg else PrintiaPalette.BgPreview,
                                border = BorderStroke(
                                    1.dp,
                                    if (scannerUrl.isNotBlank()) PrintiaPalette.OkBorder else PrintiaPalette.BorderSubtle
                                )
                            ) {
                                Text(
                                    text = if (scannerUrl.isNotBlank()) "eSCL listo" else "Sin IP eSCL",
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = if (scannerUrl.isNotBlank()) PrintiaPalette.OkFg else PrintiaPalette.TextSecondary,
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                                )
                            }
                        }
                    ) {
                        OutlinedTextField(
                            value = scannerUrl,
                            onValueChange = {
                                scannerUrl = it
                                ProfilesRepository.setLastScannerUrl(context, it)
                            },
                            label = { Text("URL eSCL / AirScan (ej. http://192.168.1.10:8080/eSCL)", fontSize = 11.sp) },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth()
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = {
                                    scope.launch {
                                        busyMessage = "Buscando escáneres eSCL en red local..."
                                        discoveredScanners = EsclScannerClient.discoverLocalScanners(context)
                                        if (discoveredScanners.isNotEmpty()) {
                                            scannerUrl = discoveredScanners.first().baseUrl
                                            ProfilesRepository.setLastScannerUrl(context, scannerUrl)
                                            statusText = "Encontrado: ${discoveredScanners.first().name}"
                                        } else {
                                            statusText = "No se detectaron escáneres eSCL; podés usar Cámara o ingresar IP."
                                        }
                                        busyMessage = null
                                    }
                                },
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Detectar en Wi-Fi", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            if (discoveredScanners.size > 1) {
                                Text(
                                    text = "${discoveredScanners.size} encontrados",
                                    fontSize = 11.sp,
                                    color = PrintiaPalette.ScanFg,
                                    modifier = Modifier.align(Alignment.CenterVertically)
                                )
                            }
                        }
                    }

                    // Tarjeta Parámetros de escaneo
                    HighlightCard(
                        title = "Parámetros de escaneo",
                        highlighted = highlightedZone == "params",
                        headerRight = {
                            HelpCircleButton(onClick = { activeHelp = TutorialsData.helpTopics["parametros"] })
                        }
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            ParamDropdown(
                                label = "Color",
                                value = colorMode,
                                options = listOf("Color", "Escala de grises", "Blanco y negro"),
                                modifier = Modifier.weight(1f),
                                onSelect = { colorMode = it }
                            )
                            ParamDropdown(
                                label = "DPI",
                                value = "$dpi DPI",
                                options = listOf("150 DPI", "200 DPI", "300 DPI", "600 DPI"),
                                modifier = Modifier.weight(1f),
                                onSelect = { dpi = it.substringBefore(" ").toIntOrNull() ?: 300 }
                            )
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            ParamDropdown(
                                label = "Hoja",
                                value = paperSize,
                                options = listOf("A4", "Oficio", "Carta", "A5", "B5", "A6 / DNI", "10x15 cm", "13x18 cm", "Completo"),
                                modifier = Modifier.weight(1f),
                                onSelect = { paperSize = it }
                            )
                            ParamDropdown(
                                label = "Formato",
                                value = outputFormat,
                                options = listOf("PDF Multipágina", "PDF (1 página)", "PNG", "JPG"),
                                modifier = Modifier.weight(1f),
                                onSelect = { outputFormat = it }
                            )
                        }
                    }

                    // Tarjeta Acciones de escaneo y guardado
                    HighlightCard(
                        title = "Archivo de salida",
                        highlighted = highlightedZone == "actions",
                        headerRight = {
                            HelpCircleButton(onClick = { activeHelp = TutorialsData.helpTopics["multipagina"] })
                        }
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Button(
                                onClick = {
                                    if (scannerUrl.isBlank()) {
                                        statusText = "Ingresá una URL eSCL o usá Cámara / Galería."
                                        return@Button
                                    }
                                    scope.launch {
                                        busyMessage = "Escaneando página vía eSCL..."
                                        val outFile = File(context.cacheDir, "escl_${System.currentTimeMillis()}.jpg")
                                        val res = EsclScannerClient.scanPageEscl(scannerUrl, dpi, colorMode, paperSize, outFile)
                                        busyMessage = null
                                        res.onSuccess {
                                            scanQueue.add(it)
                                            previewVersion++
                                            statusText = "Página ${scanQueue.size} agregada a la cola"
                                        }.onFailure { err ->
                                            statusText = err.message ?: "Error al escanear por red"
                                        }
                                    }
                                },
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(10.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = PrintiaPalette.ScanBg,
                                    contentColor = PrintiaPalette.ScanFg
                                ),
                                border = BorderStroke(1.dp, PrintiaPalette.ScanBorder)
                            ) {
                                Text("Escanear Wi-Fi", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            }

                            OutlinedButton(
                                onClick = {
                                    val camFile = File(context.cacheDir, "cam_${System.currentTimeMillis()}.jpg")
                                    pendingCameraFile = camFile
                                    val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", camFile)
                                    cameraLauncher.launch(uri)
                                },
                                shape = RoundedCornerShape(10.dp)
                            ) {
                                Text("Cámara", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }

                            OutlinedButton(
                                onClick = { pickScanImageLauncher.launch("image/*") },
                                shape = RoundedCornerShape(10.dp)
                            ) {
                                Text("Galería", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                        }

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Button(
                                onClick = {
                                    if (scanQueue.isEmpty()) return@Button
                                    scope.launch {
                                        busyMessage = "Generando PDF..."
                                        val outDir = File(context.filesDir, "Printia").apply { mkdirs() }
                                        val pdf = File(outDir, "escaneo_${System.currentTimeMillis()}.pdf")
                                        PdfTools.saveImagesAsPdf(scanQueue.toList(), pdf)
                                        lastSavedPdf = pdf
                                        busyMessage = null
                                        statusText = "PDF guardado: ${pdf.name}"
                                        shareOrOpenFile(pdf, "application/pdf")
                                    }
                                },
                                enabled = scanQueue.isNotEmpty(),
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(10.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = PrintiaPalette.TextPrimary,
                                    contentColor = Color.White
                                )
                            ) {
                                Text("Guardar PDF (${scanQueue.size} págs)", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            }

                            OutlinedButton(
                                onClick = {
                                    scanQueue.clear()
                                    previewVersion++
                                    statusText = "Cola limpiada"
                                },
                                enabled = scanQueue.isNotEmpty(),
                                shape = RoundedCornerShape(10.dp),
                                border = BorderStroke(1.dp, PrintiaPalette.AlertBorder)
                            ) {
                                Text("Limpiar", fontSize = 12.sp, color = PrintiaPalette.AlertFg)
                            }
                        }
                    }

                    // Tarjeta Vista previa
                    HighlightCard(
                        title = "Vista previa",
                        highlighted = highlightedZone == "preview",
                        headerRight = {
                            Text(
                                text = if (scanQueue.isEmpty()) "Sin páginas" else "Página ${scanQueue.size}",
                                fontSize = 11.sp,
                                color = PrintiaPalette.TextSecondary
                            )
                        }
                    ) {
                        val lastImg = scanQueue.lastOrNull()
                        val bmp = remember(lastImg, previewVersion) {
                            lastImg?.let {
                                val opts = BitmapFactory.Options().apply { inSampleSize = 2 }
                                BitmapFactory.decodeFile(it.absolutePath, opts)?.asImageBitmap()
                            }
                        }
                        Box(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(220.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .background(PrintiaPalette.BgPreview)
                                .border(1.dp, PrintiaPalette.BorderSubtle, RoundedCornerShape(10.dp)),
                            contentAlignment = Alignment.Center
                        ) {
                            if (bmp != null) {
                                Image(
                                    bitmap = bmp,
                                    contentDescription = "Vista previa",
                                    modifier = Modifier
                                        .fillMaxSize()
                                        .padding(10.dp),
                                    contentScale = ContentScale.Fit
                                )
                            } else {
                                Text(
                                    text = "Escaneá una hoja o capturala con cámara\npara ver la vista previa en papel",
                                    fontSize = 12.sp,
                                    color = PrintiaPalette.TextSecondary
                                )
                            }
                        }

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            OutlinedButton(
                                onClick = {
                                    val target = scanQueue.lastOrNull() ?: return@OutlinedButton
                                    scope.launch {
                                        PdfTools.rotateImageFile(target, -90f)
                                        previewVersion++
                                    }
                                },
                                enabled = scanQueue.isNotEmpty(),
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Rotar -90°", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            OutlinedButton(
                                onClick = {
                                    val target = scanQueue.lastOrNull() ?: return@OutlinedButton
                                    scope.launch {
                                        PdfTools.rotateImageFile(target, 90f)
                                        previewVersion++
                                    }
                                },
                                enabled = scanQueue.isNotEmpty(),
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Rotar +90°", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            OutlinedButton(
                                onClick = {
                                    if (scanQueue.isNotEmpty()) {
                                        scanQueue.removeAt(scanQueue.lastIndex)
                                        previewVersion++
                                        statusText = "Última página descartada"
                                    }
                                },
                                enabled = scanQueue.isNotEmpty(),
                                shape = RoundedCornerShape(8.dp),
                                border = BorderStroke(1.dp, PrintiaPalette.AlertBorder)
                            ) {
                                Text("Descartar", fontSize = 12.sp, color = PrintiaPalette.AlertFg)
                            }
                        }
                    }
                }

                MainTab.PRINT -> {
                    HighlightCard(
                        title = "Impresión directa en Android",
                        highlighted = highlightedZone == "print_cfg",
                        headerRight = {
                            HelpCircleButton(onClick = { activeHelp = TutorialsData.helpTopics["impresion_android"] })
                        }
                    ) {
                        Text(
                            text = "Documento: $printSourceName",
                            fontSize = 12.sp,
                            color = PrintiaPalette.TextPrimary
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = { pickPrintDocLauncher.launch(arrayOf("application/pdf", "image/*")) },
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Elegir PDF o imagen", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            if (lastSavedPdf != null) {
                                OutlinedButton(
                                    onClick = {
                                        printSourceUri = null
                                        printSourceName = lastSavedPdf!!.name
                                    },
                                    shape = RoundedCornerShape(8.dp)
                                ) {
                                    Text("Usar último escaneo", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                                }
                            }
                        }

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text("Sugerir doble faz (si la impresora lo admite)", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            Switch(checked = printDuplex, onCheckedChange = { printDuplex = it })
                        }

                        Button(
                            onClick = {
                                val pdfFile = if (printSourceUri == null) lastSavedPdf else null
                                if (pdfFile == null && printSourceUri == null) {
                                    statusText = "Elegí primero un documento para imprimir."
                                    return@Button
                                }
                                AndroidPrintHelper.printFileOrUri(
                                    context = context,
                                    jobName = "Printia_${System.currentTimeMillis()}",
                                    pdfFile = pdfFile,
                                    pdfUri = printSourceUri,
                                    duplex = printDuplex
                                )
                            },
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(10.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = PrintiaPalette.PrintBg,
                                contentColor = PrintiaPalette.PrintFg
                            ),
                            border = BorderStroke(1.dp, PrintiaPalette.PrintBorder)
                        ) {
                            Text("Imprimir documento", fontSize = 13.sp, fontWeight = FontWeight.Bold)
                        }
                    }
                }

                MainTab.TOOLS -> {
                    HighlightCard(
                        title = "Modo DNI y herramientas PDF",
                        highlighted = highlightedZone == "doc_tools",
                        headerRight = {
                            HelpCircleButton(onClick = { activeHelp = TutorialsData.helpTopics["herramientas_doc"] })
                        }
                    ) {
                        Text(
                            text = "Modo DNI o credencial en hoja A4",
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                            color = PrintiaPalette.TextPrimary
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = { pickIdFrontLauncher.launch("image/*") },
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text(
                                    if (idFrontFile != null) "Frente listo" else "Elegir frente",
                                    fontSize = 12.sp,
                                    color = PrintiaPalette.TextPrimary
                                )
                            }
                            OutlinedButton(
                                onClick = { pickIdBackLauncher.launch("image/*") },
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text(
                                    if (idBackFile != null) "Dorso listo" else "Elegir dorso",
                                    fontSize = 12.sp,
                                    color = PrintiaPalette.TextPrimary
                                )
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = {
                                    if (scanQueue.size >= 2) {
                                        idFrontFile = scanQueue[scanQueue.size - 2]
                                        idBackFile = scanQueue[scanQueue.size - 1]
                                        statusText = "Tomadas últimas 2 hojas escaneadas"
                                    } else {
                                        statusText = "Escaneá al menos 2 páginas primero"
                                    }
                                },
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Tomar últimas 2", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            Button(
                                onClick = {
                                    val f = idFrontFile
                                    val b = idBackFile
                                    if (f == null || b == null) {
                                        statusText = "Elegí frente y dorso para armar la hoja A4."
                                        return@Button
                                    }
                                    scope.launch {
                                        busyMessage = "Generando PDF DNI en A4..."
                                        val outDir = File(context.filesDir, "Printia").apply { mkdirs() }
                                        val pdf = File(outDir, "dni_a4_${System.currentTimeMillis()}.pdf")
                                        PdfTools.composeIdCardA4Pdf(f, b, pdf)
                                        lastSavedPdf = pdf
                                        busyMessage = null
                                        statusText = "PDF DNI A4 creado"
                                        shareOrOpenFile(pdf, "application/pdf")
                                    }
                                },
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = PrintiaPalette.ToolsBg,
                                    contentColor = PrintiaPalette.ToolsFg
                                ),
                                border = BorderStroke(1.dp, PrintiaPalette.ToolsBorder)
                            ) {
                                Text("Crear PDF DNI A4", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            }
                        }

                        Spacer(modifier = Modifier.height(6.dp))
                        Text(
                            text = "Unir imágenes o PDFs (${mergeUris.size} seleccionados)",
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                            color = PrintiaPalette.TextPrimary
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = { pickMergeLauncher.launch(arrayOf("application/pdf", "image/*")) },
                                shape = RoundedCornerShape(8.dp)
                            ) {
                                Text("Agregar archivos", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                            }
                            Button(
                                onClick = {
                                    if (mergeUris.isEmpty()) return@Button
                                    scope.launch {
                                        busyMessage = "Uniendo archivos..."
                                        val outDir = File(context.filesDir, "Printia").apply { mkdirs() }
                                        val pdf = File(outDir, "unido_${System.currentTimeMillis()}.pdf")
                                        PdfTools.mergeUrisToPdf(context, mergeUris.toList(), pdf)
                                        lastSavedPdf = pdf
                                        busyMessage = null
                                        statusText = "PDF unido listo: ${pdf.name}"
                                        shareOrOpenFile(pdf, "application/pdf")
                                    }
                                },
                                enabled = mergeUris.isNotEmpty(),
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = PrintiaPalette.TextPrimary,
                                    contentColor = Color.White
                                )
                            ) {
                                Text("Unir en PDF", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            }
                        }

                        Spacer(modifier = Modifier.height(6.dp))
                        OutlinedButton(
                            onClick = {
                                scope.launch {
                                    busyMessage = "Generando hoja CMYK..."
                                    val outDir = File(context.filesDir, "Printia").apply { mkdirs() }
                                    val pdf = File(outDir, "mantenimiento_cmyk.pdf")
                                    PdfTools.generateCmykMaintenancePdf(pdf)
                                    lastSavedPdf = pdf
                                    busyMessage = null
                                    statusText = "Hoja CMYK lista"
                                    AndroidPrintHelper.printFileOrUri(context, "Printia CMYK", pdfFile = pdf)
                                }
                            },
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(8.dp)
                        ) {
                            Text("Imprimir hoja de mantenimiento CMYK", fontSize = 12.sp, color = PrintiaPalette.TextPrimary)
                        }
                    }
                }
            }

            // Barra de estado inferior
            Text(
                text = "Estado: $statusText",
                fontSize = 11.sp,
                color = PrintiaPalette.TextSecondary,
                modifier = Modifier.padding(horizontal = 4.dp)
            )
        }
    }

    // Ventana flotante del Recorrido inicial de Printia (5 pasos con resalto azul)
    if (showTour) {
        val step = TutorialsData.tourSteps[tourStepIdx]
        Dialog(onDismissRequest = {
            showTour = false
            ProfilesRepository.setFirstRunCompleted(context)
        }) {
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = PrintiaPalette.BgCard,
                border = BorderStroke(2.dp, PrintiaPalette.TextPrimary)
            ) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = "Recorrido inicial de Printia",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                            color = PrintiaPalette.TextPrimary
                        )
                        Surface(
                            shape = RoundedCornerShape(6.dp),
                            color = PrintiaPalette.PrintBg
                        ) {
                            Text(
                                text = "${tourStepIdx + 1} / ${TutorialsData.tourSteps.size}",
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold,
                                color = PrintiaPalette.PrintFg,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                            )
                        }
                    }
                    Text(
                        text = step.title,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        color = PrintiaPalette.TextPrimary
                    )
                    Text(
                        text = step.body,
                        fontSize = 12.sp,
                        color = PrintiaPalette.TextSecondary,
                        lineHeight = 18.sp
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        TextButton(onClick = {
                            showTour = false
                            ProfilesRepository.setFirstRunCompleted(context)
                        }) {
                            Text("Saltar", color = PrintiaPalette.TextSecondary)
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            OutlinedButton(
                                onClick = { if (tourStepIdx > 0) tourStepIdx-- },
                                enabled = tourStepIdx > 0
                            ) {
                                Text("Anterior", fontSize = 12.sp)
                            }
                            Button(
                                onClick = {
                                    if (tourStepIdx + 1 >= TutorialsData.tourSteps.size) {
                                        showTour = false
                                        ProfilesRepository.setFirstRunCompleted(context)
                                    } else {
                                        tourStepIdx++
                                    }
                                },
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = PrintiaPalette.PrintFg,
                                    contentColor = Color.White
                                )
                            ) {
                                Text(
                                    if (tourStepIdx + 1 >= TutorialsData.tourSteps.size) "Finalizar" else "Siguiente",
                                    fontSize = 12.sp
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    // Ventana de Ayuda Contextual '?' (título directo, resalta la sección en azul)
    activeHelp?.let { topic ->
        AlertDialog(
            onDismissRequest = { activeHelp = null },
            containerColor = PrintiaPalette.BgCard,
            title = {
                Text(
                    text = topic.title,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Bold,
                    color = PrintiaPalette.TextPrimary
                )
            },
            text = {
                Text(
                    text = topic.body,
                    fontSize = 13.sp,
                    color = PrintiaPalette.TextSecondary,
                    lineHeight = 19.sp
                )
            },
            confirmButton = {
                Button(
                    onClick = { activeHelp = null },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = PrintiaPalette.TextPrimary,
                        contentColor = Color.White
                    )
                ) {
                    Text("Cerrar")
                }
            }
        )
    }

    // Diálogo guardar perfil personalizado
    if (showSaveProfileDialog) {
        var newName by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showSaveProfileDialog = false },
            containerColor = PrintiaPalette.BgCard,
            title = { Text("Guardar perfil personalizado", fontSize = 15.sp, fontWeight = FontWeight.Bold) },
            text = {
                OutlinedTextField(
                    value = newName,
                    onValueChange = { newName = it },
                    label = { Text("Nombre del perfil", fontSize = 12.sp) },
                    singleLine = true
                )
            },
            confirmButton = {
                Button(onClick = {
                    if (newName.isNotBlank()) {
                        val created = ProfilesRepository.addCustomProfile(
                            context, newName, colorMode, dpi, paperSize, outputFormat
                        )
                        profiles = ProfilesRepository.loadAllProfiles(context)
                        applyProfile(created)
                        showSaveProfileDialog = false
                    }
                }) {
                    Text("Guardar perfil")
                }
            },
            dismissButton = {
                TextButton(onClick = { showSaveProfileDialog = false }) { Text("Cancelar") }
            }
        )
    }

    // Diálogo Acerca de Printia
    if (showAbout) {
        AlertDialog(
            onDismissRequest = { showAbout = false },
            containerColor = PrintiaPalette.BgCard,
            title = { Text("Acerca de Printia", fontSize = 16.sp, fontWeight = FontWeight.Bold) },
            text = {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Image(
                        painter = painterResource(id = R.drawable.printia_logo),
                        contentDescription = "Logo Printia",
                        modifier = Modifier
                            .size(120.dp)
                            .clip(RoundedCornerShape(12.dp)),
                        contentScale = ContentScale.Fit
                    )
                    Text(
                        text = "Software open source creado con Gemini por FabriTape (2026).\nSin inicio de sesión, sin telemetría y de bajo consumo.\nLicencia MIT · Apoyo: https://ko-fi.com/fabritape",
                        fontSize = 12.sp,
                        color = PrintiaPalette.TextSecondary
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    runCatching {
                        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://ko-fi.com/fabritape")))
                    }
                }) {
                    Text("Apoyar en Ko-fi", color = PrintiaPalette.PrintFg, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(onClick = { showAbout = false }) { Text("Cerrar") }
            }
        )
    }
}

@Composable
private fun ParamDropdown(
    label: String,
    value: String,
    options: List<String>,
    modifier: Modifier = Modifier,
    onSelect: (String) -> Unit
) {
    var expanded by remember { mutableStateOf(false) }
    Column(modifier = modifier) {
        Text(text = label, fontSize = 11.sp, color = PrintiaPalette.TextSecondary)
        Spacer(modifier = Modifier.height(3.dp))
        Box {
            Surface(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { expanded = true },
                shape = RoundedCornerShape(8.dp),
                color = PrintiaPalette.BgCanvas,
                border = BorderStroke(1.dp, PrintiaPalette.BorderSubtle)
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = value,
                        fontSize = 12.sp,
                        color = PrintiaPalette.TextPrimary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f)
                    )
                    Text("▼", fontSize = 10.sp, color = PrintiaPalette.TextSecondary)
                }
            }
            DropdownMenu(
                expanded = expanded,
                onDismissRequest = { expanded = false },
                modifier = Modifier.background(PrintiaPalette.BgCard)
            ) {
                options.forEach { opt ->
                    DropdownMenuItem(
                        text = { Text(opt, fontSize = 12.sp, color = PrintiaPalette.TextPrimary) },
                        onClick = {
                            expanded = false
                            onSelect(opt)
                        }
                    )
                }
            }
        }
    }
}
