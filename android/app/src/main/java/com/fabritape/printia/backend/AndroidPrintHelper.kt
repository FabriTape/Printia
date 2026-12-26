package com.fabritape.printia.backend

import android.content.Context
import android.net.Uri
import android.os.Bundle
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.print.PageRange
import android.print.PrintAttributes
import android.print.PrintDocumentAdapter
import android.print.PrintDocumentInfo
import android.print.PrintManager
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream

object AndroidPrintHelper {

    fun printFileOrUri(
        context: Context,
        jobName: String,
        pdfFile: File? = null,
        pdfUri: Uri? = null,
        duplex: Boolean = false
    ) {
        val printManager = context.getSystemService(Context.PRINT_SERVICE) as PrintManager
        val attrsBuilder = PrintAttributes.Builder()
            .setMediaSize(PrintAttributes.MediaSize.ISO_A4)
            .setColorMode(PrintAttributes.COLOR_MODE_COLOR)
        if (duplex) {
            attrsBuilder.setDuplexMode(PrintAttributes.DUPLEX_MODE_LONG_EDGE)
        }

        val adapter = object : PrintDocumentAdapter() {
            override fun onLayout(
                oldAttributes: PrintAttributes?,
                newAttributes: PrintAttributes?,
                cancellationSignal: CancellationSignal?,
                callback: LayoutResultCallback,
                extras: Bundle?
            ) {
                if (cancellationSignal?.isCanceled == true) {
                    callback.onLayoutCancelled()
                    return
                }
                val info = PrintDocumentInfo.Builder(jobName)
                    .setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT)
                    .setPageCount(PrintDocumentInfo.PAGE_COUNT_UNKNOWN)
                    .build()
                callback.onLayoutFinished(info, true)
            }

            override fun onWrite(
                pages: Array<out PageRange>?,
                destination: ParcelFileDescriptor,
                cancellationSignal: CancellationSignal?,
                callback: WriteResultCallback
            ) {
                try {
                    val inputStream = when {
                        pdfFile != null -> FileInputStream(pdfFile)
                        pdfUri != null -> context.contentResolver.openInputStream(pdfUri)
                        else -> null
                    } ?: run {
                        callback.onWriteFailed("No se encontró el archivo a imprimir.")
                        return
                    }

                    inputStream.use { inp ->
                        FileOutputStream(destination.fileDescriptor).use { out ->
                            inp.copyTo(out)
                        }
                    }
                    callback.onWriteFinished(arrayOf(PageRange.ALL_PAGES))
                } catch (e: Exception) {
                    callback.onWriteFailed(e.message ?: "Error al escribir documento")
                }
            }
        }

        printManager.print(jobName, adapter, attrsBuilder.build())
    }
}
