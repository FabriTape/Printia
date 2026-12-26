package com.fabritape.printia.backend

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL

data class DiscoveredScanner(
    val name: String,
    val baseUrl: String
)

object EsclScannerClient {

    /**
     * Descubre escáneres compatibles con eSCL / AirScan (`_uscan._tcp.` y `_uscans._tcp.`)
     * en la red local mediante Android NsdManager sin enviar tráfico fuera de la LAN.
     */
    suspend fun discoverLocalScanners(context: Context, timeoutMs: Long = 3500L): List<DiscoveredScanner> =
        withContext(Dispatchers.IO) {
            val nsd = context.getSystemService(Context.NSD_SERVICE) as NsdManager
            val found = linkedMapOf<String, DiscoveredScanner>()
            val listeners = mutableListOf<NsdManager.DiscoveryListener>()

            fun startDiscovery(serviceType: String) {
                val listener = object : NsdManager.DiscoveryListener {
                    override fun onDiscoveryStarted(regType: String) {}
                    override fun onServiceFound(serviceInfo: NsdServiceInfo) {
                        @Suppress("DEPRECATION")
                        nsd.resolveService(serviceInfo, object : NsdManager.ResolveListener {
                            override fun onResolveFailed(si: NsdServiceInfo, errorCode: Int) {}
                            override fun onServiceResolved(resolved: NsdServiceInfo) {
                                @Suppress("DEPRECATION")
                                val host = resolved.host?.hostAddress ?: return
                                val port = resolved.port
                                val rs = resolved.attributes["rs"]?.toString(Charsets.UTF_8)?.trim('/') ?: "eSCL"
                                val scheme = if (serviceType.contains("_uscans")) "https" else "http"
                                val url = "$scheme://$host:$port/$rs".trimEnd('/')
                                synchronized(found) {
                                    found[url] = DiscoveredScanner(resolved.serviceName, url)
                                }
                            }
                        })
                    }

                    override fun onServiceLost(serviceInfo: NsdServiceInfo) {}
                    override fun onDiscoveryStopped(serviceType: String) {}
                    override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {}
                    override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
                }
                listeners.add(listener)
                try {
                    nsd.discoverServices(serviceType, NsdManager.PROTOCOL_DNS_SD, listener)
                } catch (_: Exception) {
                }
            }

            startDiscovery("_uscan._tcp.")
            startDiscovery("_uscans._tcp.")
            delay(timeoutMs)

            for (listener in listeners) {
                try {
                    nsd.stopServiceDiscovery(listener)
                } catch (_: Exception) {
                }
            }
            synchronized(found) { found.values.toList() }
        }

    /**
     * Ejecuta un escaneo eSCL directo contra un escáner en red local (`http://IP:8080/eSCL` o similar)
     * y guarda la imagen JPEG resultante en `outputFile`.
     */
    suspend fun scanPageEscl(
        baseUrl: String,
        dpi: Int,
        colorMode: String,
        paperSize: String,
        outputFile: File
    ): Result<File> = withContext(Dispatchers.IO) {
        runCatching {
            val cleanBase = baseUrl.trim().trimEnd('/')
            val normalizedBase = if (cleanBase.endsWith("/eSCL", ignoreCase = true)) {
                cleanBase
            } else {
                "$cleanBase/eSCL"
            }

            val esclColor = when {
                colorMode.contains("gris", ignoreCase = true) -> "Grayscale8"
                colorMode.contains("blanco", ignoreCase = true) ||
                    colorMode.contains("lineart", ignoreCase = true) -> "BlackAndWhite1"
                else -> "RGB24"
            }

            // Dimensiones en unidades eSCL (1/300 de pulgada)
            val (widthMm, heightMm) = when (paperSize) {
                "Oficio" -> 215.9 to 355.6
                "Carta" -> 215.9 to 279.4
                "A5" -> 148.0 to 210.0
                "B5" -> 176.0 to 250.0
                "A6 / DNI" -> 105.0 to 148.0
                "10x15 cm" -> 101.6 to 152.4
                "13x18 cm" -> 127.0 to 177.8
                else -> 210.0 to 297.0
            }
            val w300 = ((widthMm / 25.4) * 300.0).toInt().coerceAtLeast(300)
            val h300 = ((heightMm / 25.4) * 300.0).toInt().coerceAtLeast(300)

            val xmlPayload = """
                <?xml version="1.0" encoding="UTF-8"?>
                <scan:ScanSettings xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm" xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03">
                  <pwg:Version>2.0</pwg:Version>
                  <pwg:ScanRegions>
                    <pwg:ScanRegion>
                      <pwg:Height>$h300</pwg:Height>
                      <pwg:ContentRegionUnits>escl:ThreeHundredthsOfInches</pwg:ContentRegionUnits>
                      <pwg:Width>$w300</pwg:Width>
                      <pwg:XOffset>0</pwg:XOffset>
                      <pwg:YOffset>0</pwg:YOffset>
                    </pwg:ScanRegion>
                  </pwg:ScanRegions>
                  <pwg:InputSource>Platen</pwg:InputSource>
                  <scan:ColorMode>$esclColor</scan:ColorMode>
                  <scan:XResolution>$dpi</scan:XResolution>
                  <scan:YResolution>$dpi</scan:YResolution>
                  <pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat>
                </scan:ScanSettings>
            """.trimIndent()

            val postConn = (URL("$normalizedBase/ScanJobs").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 8000
                readTimeout = 20000
                doOutput = true
                setRequestProperty("Content-Type", "text/xml; charset=utf-8")
                outputStream.use { it.write(xmlPayload.toByteArray(Charsets.UTF_8)) }
            }

            val code = postConn.responseCode
            val jobLocation = postConn.getHeaderField("Location")
            postConn.disconnect()

            if (code !in 200..299 || jobLocation.isNullOrBlank()) {
                error("El escáner respondió HTTP $code al iniciar el trabajo eSCL.")
            }

            val nextDocUrl = if (jobLocation.startsWith("http", ignoreCase = true)) {
                "${jobLocation.trimEnd('/')}/NextDocument"
            } else {
                val rootHost = URL(normalizedBase).let { "${it.protocol}://${it.authority}" }
                "$rootHost/${jobLocation.trimStart('/')}/NextDocument"
            }

            val getConn = (URL(nextDocUrl).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 10000
                readTimeout = 45000
            }
            val docCode = getConn.responseCode
            if (docCode !in 200..299) {
                getConn.disconnect()
                error("No se pudo descargar el documento escaneado (HTTP $docCode).")
            }

            val buffer = ByteArrayOutputStream()
            getConn.inputStream.use { input ->
                input.copyTo(buffer)
            }
            getConn.disconnect()

            FileOutputStream(outputFile).use { fos ->
                fos.write(buffer.toByteArray())
            }
            outputFile
        }
    }
}
