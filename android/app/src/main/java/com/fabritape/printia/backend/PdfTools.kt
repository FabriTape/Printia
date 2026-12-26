package com.fabritape.printia.backend

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.pdf.PdfDocument
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream

object PdfTools {

    private const val A4_WIDTH_PT = 595
    private const val A4_HEIGHT_PT = 842

    suspend fun copyUriToFile(context: Context, uri: Uri, destFile: File): File = withContext(Dispatchers.IO) {
        context.contentResolver.openInputStream(uri)?.use { input ->
            FileOutputStream(destFile).use { out ->
                input.copyTo(out)
            }
        } ?: error("No se pudo leer el archivo seleccionado.")
        destFile
    }

    suspend fun rotateImageFile(file: File, degrees: Float): File = withContext(Dispatchers.IO) {
        val opts = BitmapFactory.Options().apply { inPreferredConfig = Bitmap.Config.ARGB_8888 }
        val src = BitmapFactory.decodeFile(file.absolutePath, opts)
            ?: error("No se pudo abrir la imagen para rotar.")
        val matrix = Matrix().apply { postRotate(degrees) }
        val rotated = Bitmap.createBitmap(src, 0, 0, src.width, src.height, matrix, true)
        if (rotated !== src) src.recycle()
        FileOutputStream(file).use { out ->
            rotated.compress(Bitmap.CompressFormat.JPEG, 93, out)
        }
        rotated.recycle()
        file
    }

    suspend fun saveImagesAsPdf(imageFiles: List<File>, outputPdf: File): File = withContext(Dispatchers.IO) {
        require(imageFiles.isNotEmpty()) { "No hay páginas en la cola para generar el PDF." }
        val doc = PdfDocument()
        try {
            imageFiles.forEachIndexed { idx, imgFile ->
                val bmp = decodeScaledBitmap(imgFile, 1800)
                try {
                    val pageInfo = PdfDocument.PageInfo.Builder(A4_WIDTH_PT, A4_HEIGHT_PT, idx + 1).create()
                    val page = doc.startPage(pageInfo)
                    page.canvas.drawColor(Color.WHITE)
                    drawBitmapFit(page.canvas, bmp, 20f)
                    doc.finishPage(page)
                } finally {
                    bmp.recycle()
                }
            }
            FileOutputStream(outputPdf).use { out -> doc.writeTo(out) }
            outputPdf
        } finally {
            doc.close()
        }
    }

    suspend fun composeIdCardA4Pdf(frontFile: File, backFile: File, outputPdf: File): File = withContext(Dispatchers.IO) {
        val doc = PdfDocument()
        val front = decodeScaledBitmap(frontFile, 1400)
        val back = decodeScaledBitmap(backFile, 1400)
        try {
            val pageInfo = PdfDocument.PageInfo.Builder(A4_WIDTH_PT, A4_HEIGHT_PT, 1).create()
            val page = doc.startPage(pageInfo)
            val canvas = page.canvas
            canvas.drawColor(Color.WHITE)

            val cardWidthPt = 270f
            val cardHeightPt = 175f
            val left = (A4_WIDTH_PT - cardWidthPt) / 2f
            val topFront = 185f
            val topBack = topFront + cardHeightPt + 48f

            val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.parseColor("#CBD5E1")
                style = Paint.Style.STROKE
                strokeWidth = 1.2f
            }

            drawBitmapInBox(canvas, front, RectF(left, topFront, left + cardWidthPt, topFront + cardHeightPt))
            canvas.drawRect(left, topFront, left + cardWidthPt, topFront + cardHeightPt, borderPaint)

            drawBitmapInBox(canvas, back, RectF(left, topBack, left + cardWidthPt, topBack + cardHeightPt))
            canvas.drawRect(left, topBack, left + cardWidthPt, topBack + cardHeightPt, borderPaint)

            doc.finishPage(page)
            FileOutputStream(outputPdf).use { out -> doc.writeTo(out) }
            outputPdf
        } finally {
            front.recycle()
            back.recycle()
            doc.close()
        }
    }

    suspend fun mergeUrisToPdf(context: Context, uris: List<Uri>, outputPdf: File): File = withContext(Dispatchers.IO) {
        require(uris.isNotEmpty()) { "Agregá al menos un archivo para unir." }
        val doc = PdfDocument()
        var pageNum = 1
        try {
            for (uri in uris) {
                val mime = context.contentResolver.getType(uri) ?: ""
                val isPdf = mime.contains("pdf", ignoreCase = true) ||
                    uri.toString().lowercase().endsWith(".pdf")

                if (isPdf) {
                    val pfd = context.contentResolver.openFileDescriptor(uri, "r") ?: continue
                    pfd.use { fd ->
                        PdfRenderer(fd).use { renderer ->
                            for (i in 0 until renderer.pageCount) {
                                renderer.openPage(i).use { srcPage ->
                                    val w = (srcPage.width * 2).coerceIn(595, 1600)
                                    val h = (srcPage.height * 2).coerceIn(842, 2200)
                                    val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                                    bmp.eraseColor(Color.WHITE)
                                    srcPage.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_PRINT)
                                    try {
                                        val info = PdfDocument.PageInfo.Builder(A4_WIDTH_PT, A4_HEIGHT_PT, pageNum++).create()
                                        val outPage = doc.startPage(info)
                                        outPage.canvas.drawColor(Color.WHITE)
                                        drawBitmapFit(outPage.canvas, bmp, 8f)
                                        doc.finishPage(outPage)
                                    } finally {
                                        bmp.recycle()
                                    }
                                }
                            }
                        }
                    }
                } else {
                    val temp = File.createTempFile("merge_img_", ".jpg", context.cacheDir)
                    try {
                        copyUriToFile(context, uri, temp)
                        val bmp = decodeScaledBitmap(temp, 1600)
                        try {
                            val info = PdfDocument.PageInfo.Builder(A4_WIDTH_PT, A4_HEIGHT_PT, pageNum++).create()
                            val outPage = doc.startPage(info)
                            outPage.canvas.drawColor(Color.WHITE)
                            drawBitmapFit(outPage.canvas, bmp, 20f)
                            doc.finishPage(outPage)
                        } finally {
                            bmp.recycle()
                        }
                    } finally {
                        temp.delete()
                    }
                }
            }
            FileOutputStream(outputPdf).use { out -> doc.writeTo(out) }
            outputPdf
        } finally {
            doc.close()
        }
    }

    suspend fun generateCmykMaintenancePdf(outputPdf: File): File = withContext(Dispatchers.IO) {
        val doc = PdfDocument()
        try {
            val pageInfo = PdfDocument.PageInfo.Builder(A4_WIDTH_PT, A4_HEIGHT_PT, 1).create()
            val page = doc.startPage(pageInfo)
            val canvas = page.canvas
            canvas.drawColor(Color.WHITE)

            val titlePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.parseColor("#131F3A")
                textSize = 18f
                isFakeBoldText = true
            }
            val subPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.parseColor("#5A6B82")
                textSize = 11f
            }
            canvas.drawText("Printia — Hoja de mantenimiento de cabezales (CMYK)", 48f, 64f, titlePaint)
            canvas.drawText("Patrón liviano para verificación de inyectores y alineación sin desperdiciar tinta", 48f, 84f, subPaint)

            val swatches = listOf(
                Color.CYAN to "Cian (C)",
                Color.MAGENTA to "Magenta (M)",
                Color.YELLOW to "Amarillo (Y)",
                Color.BLACK to "Negro (K)"
            )
            val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG)
            swatches.forEachIndexed { i, (col, label) ->
                val y = 130f + i * 115f
                fillPaint.color = col
                canvas.drawRect(48f, y, 260f, y + 60f, fillPaint)
                fillPaint.alpha = 110
                canvas.drawRect(275f, y, 420f, y + 60f, fillPaint)
                fillPaint.alpha = 255
                canvas.drawText(label, 440f, y + 36f, titlePaint.apply { textSize = 13f })
            }

            // Líneas finas de alineación
            val linePaint = Paint().apply {
                color = Color.BLACK
                strokeWidth = 1f
            }
            for (x in 48..540 step 24) {
                canvas.drawLine(x.toFloat(), 620f, x.toFloat(), 700f, linePaint)
            }
            canvas.drawText("Printia · FabriTape (2026) · MIT License", 48f, 790f, subPaint)

            doc.finishPage(page)
            FileOutputStream(outputPdf).use { out -> doc.writeTo(out) }
            outputPdf
        } finally {
            doc.close()
        }
    }

    private fun decodeScaledBitmap(file: File, maxDim: Int): Bitmap {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        var sample = 1
        while (bounds.outWidth / sample > maxDim || bounds.outHeight / sample > maxDim) {
            sample *= 2
        }
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        return BitmapFactory.decodeFile(file.absolutePath, opts)
            ?: error("No se pudo decodificar la imagen.")
    }

    private fun drawBitmapFit(canvas: Canvas, bmp: Bitmap, margin: Float) {
        val box = RectF(margin, margin, canvas.width - margin, canvas.height - margin)
        drawBitmapInBox(canvas, bmp, box)
    }

    private fun drawBitmapInBox(canvas: Canvas, bmp: Bitmap, box: RectF) {
        val scale = minOf(box.width() / bmp.width.toFloat(), box.height() / bmp.height.toFloat())
        val w = bmp.width * scale
        val h = bmp.height * scale
        val left = box.left + (box.width() - w) / 2f
        val top = box.top + (box.height() - h) / 2f
        canvas.drawBitmap(bmp, null, RectF(left, top, left + w, top + h), Paint(Paint.FILTER_BITMAP_FLAG))
    }
}
