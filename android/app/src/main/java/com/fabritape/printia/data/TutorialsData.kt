package com.fabritape.printia.data

data class TourStep(
    val zone: String,
    val title: String,
    val body: String
)

data class HelpTopic(
    val zone: String,
    val title: String,
    val body: String
)

object TutorialsData {
    val tourSteps: List<TourStep> = listOf(
        TourStep(
            zone = "device",
            title = "1. Dispositivo y escaneo en red o cámara",
            body = "Detectá tu escáner Wi-Fi compatible con eSCL / AirScan en la red local o usá la cámara y galería del teléfono para digitalizar hojas sin depender de la nube."
        ),
        TourStep(
            zone = "profiles",
            title = "2. Lista desplegable de perfiles",
            body = "Elegí un tamaño de hoja listo para usar (A4, Oficio, Carta, A5, B5, A6/DNI o Fotos). Con 'Guardar actual' podés almacenar tus propios ajustes locales."
        ),
        TourStep(
            zone = "tabs",
            title = "3. Módulos principales",
            body = "Alterná desde la barra superior entre Escanear (eSCL o cámara a PDF), Imprimir (servicio nativo de Android) y Herramientas (Modo DNI A4, unir PDFs y hoja CMYK)."
        ),
        TourStep(
            zone = "preview",
            title = "4. Vista previa y rotación",
            body = "Cada hoja capturada aparece sobre la mesa de vista previa para revisar el encuadre, rotarla -90° o +90°, o descartar la última página antes de guardar el PDF."
        ),
        TourStep(
            zone = "params",
            title = "5. Parámetros y botones de ayuda (?)",
            body = "Ajustá color, DPI y tamaño cuando necesites control fino. Cuando tengas dudas sobre una sección secundaria, pulsá su botón '?' para resaltarla en azul y ver la explicación puntual."
        )
    )

    val helpTopics: Map<String, HelpTopic> = mapOf(
        "perfiles" to HelpTopic(
            zone = "profiles",
            title = "Perfiles personalizados",
            body = "La lista desplegable reúne perfiles de fábrica calibrados por tamaño de papel (A4, Oficio/Legal, Carta, A5, B5, A6/DNI y fotografías) junto con tus perfiles guardados localmente en el dispositivo. Los perfiles de fábrica están protegidos contra borrado accidental."
        ),
        "parametros" to HelpTopic(
            zone = "params",
            title = "Parámetros de escaneo",
            body = "150 DPI agiliza facturas y recibos livianos; 300 DPI es el estándar recomendado para documentos y DNI; 600 DPI preserva detalle en fotografías."
        ),
        "multipagina" to HelpTopic(
            zone = "actions",
            title = "Archivo de salida y cola multipágina",
            body = "En modo 'PDF Multipágina' podés sumar varias hojas (desde tu escáner eSCL Wi-Fi o desde cámara/galería) y generar un único PDF sin marcas de agua ni servidores externos."
        ),
        "impresion_android" to HelpTopic(
            zone = "print_cfg",
            title = "Impresión directa en Android",
            body = "Elegí cualquier PDF o imagen de tu teléfono y envialo al servicio nativo de impresión de Android (Mopria / IPP / Wi-Fi Direct / USB), donde podés definir copias, doble faz y rango de páginas."
        ),
        "herramientas_doc" to HelpTopic(
            zone = "doc_tools",
            title = "Modo DNI y herramientas PDF",
            body = "Modo DNI toma frente y dorso (o las últimas 2 páginas escaneadas) y los centra en una hoja A4 lista para imprimir. También podés unir varios PDFs/imágenes o generar la hoja CMYK de mantenimiento."
        )
    )
}
