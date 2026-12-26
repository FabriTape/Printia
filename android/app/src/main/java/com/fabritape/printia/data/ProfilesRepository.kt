package com.fabritape.printia.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

data class PrintiaProfile(
    val id: String,
    val name: String,
    val builtin: Boolean,
    val colorMode: String,
    val dpi: Int,
    val paperSize: String,
    val outputFormat: String
)

object ProfilesRepository {
    private const val PREFS_NAME = "printia_local_prefs"
    private const val KEY_PROFILES = "custom_profiles_json"
    private const val KEY_FIRST_RUN = "first_run_completed"
    private const val KEY_SELECTED_PROFILE = "selected_profile_id"
    private const val KEY_LAST_SCANNER_URL = "last_scanner_url"

    val factoryProfiles: List<PrintiaProfile> = listOf(
        PrintiaProfile("a4_std", "A4 (210 x 297 mm) — Documento estándar (Color, 300 DPI)", true, "Color", 300, "A4", "PDF Multipágina"),
        PrintiaProfile("a4_gris", "A4 (210 x 297 mm) — Factura o trámite (Grises, 150 DPI)", true, "Escala de grises", 150, "A4", "PDF Multipágina"),
        PrintiaProfile("a4_bn", "A4 (210 x 297 mm) — Texto blanco y negro (Lineart, 300 DPI)", true, "Blanco y negro", 300, "A4", "PDF Multipágina"),
        PrintiaProfile("legal_doc", "Oficio / Legal (216 x 356 mm) — Contrato (Gris, 300 DPI)", true, "Escala de grises", 300, "Oficio", "PDF Multipágina"),
        PrintiaProfile("letter_doc", "Carta / Letter (216 x 279 mm) — Estándar (Color, 300 DPI)", true, "Color", 300, "Carta", "PDF Multipágina"),
        PrintiaProfile("a5_recibo", "A5 (148 x 210 mm) — Media hoja / Recibo (Gris, 300 DPI)", true, "Escala de grises", 300, "A5", "PDF (1 página)"),
        PrintiaProfile("b5_libro", "B5 (176 x 250 mm) — Cuaderno o libro (Gris, 300 DPI)", true, "Escala de grises", 300, "B5", "PDF Multipágina"),
        PrintiaProfile("a6_dni", "A6 (105 x 148 mm) — DNI / Credencial (Color, 300 DPI)", true, "Color", 300, "A6 / DNI", "PDF Multipágina"),
        PrintiaProfile("foto_10x15", "Foto 10 x 15 cm (4x6\") — Alta definición (Color, 600 DPI, PNG)", true, "Color", 600, "10x15 cm", "PNG"),
        PrintiaProfile("foto_13x18", "Foto 13 x 18 cm (5x7\") — Alta definición (Color, 600 DPI, PNG)", true, "Color", 600, "13x18 cm", "PNG"),
        PrintiaProfile("cama_completa", "Cama completa — Área máxima del cristal (Color, 300 DPI)", true, "Color", 300, "Completo", "PDF Multipágina")
    )

    fun loadAllProfiles(context: Context): List<PrintiaProfile> {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val raw = prefs.getString(KEY_PROFILES, null) ?: return factoryProfiles
        val custom = mutableListOf<PrintiaProfile>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                custom.add(
                    PrintiaProfile(
                        id = obj.getString("id"),
                        name = obj.getString("name"),
                        builtin = false,
                        colorMode = obj.optString("colorMode", "Color"),
                        dpi = obj.optInt("dpi", 300),
                        paperSize = obj.optString("paperSize", "A4"),
                        outputFormat = obj.optString("outputFormat", "PDF Multipágina")
                    )
                )
            }
        } catch (_: Exception) {
        }
        return factoryProfiles + custom
    }

    fun addCustomProfile(
        context: Context,
        name: String,
        colorMode: String,
        dpi: Int,
        paperSize: String,
        outputFormat: String
    ): PrintiaProfile {
        val existingCustom = loadAllProfiles(context).filter { !it.builtin }.toMutableList()
        val created = PrintiaProfile(
            id = "custom_${System.currentTimeMillis()}",
            name = "${name.trim()} ($paperSize, $dpi DPI)",
            builtin = false,
            colorMode = colorMode,
            dpi = dpi,
            paperSize = paperSize,
            outputFormat = outputFormat
        )
        existingCustom.add(created)
        saveCustomList(context, existingCustom)
        return created
    }

    fun deleteCustomProfile(context: Context, profileId: String): Boolean {
        val current = loadAllProfiles(context)
        val target = current.firstOrNull { it.id == profileId } ?: return false
        if (target.builtin) return false
        val remaining = current.filter { !it.builtin && it.id != profileId }
        saveCustomList(context, remaining)
        return true
    }

    private fun saveCustomList(context: Context, list: List<PrintiaProfile>) {
        val arr = JSONArray()
        for (p in list) {
            arr.put(
                JSONObject().apply {
                    put("id", p.id)
                    put("name", p.name)
                    put("colorMode", p.colorMode)
                    put("dpi", p.dpi)
                    put("paperSize", p.paperSize)
                    put("outputFormat", p.outputFormat)
                }
            )
        }
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_PROFILES, arr.toString())
            .apply()
    }

    fun isFirstRunCompleted(context: Context): Boolean =
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getBoolean(KEY_FIRST_RUN, false)

    fun setFirstRunCompleted(context: Context) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putBoolean(KEY_FIRST_RUN, true)
            .apply()
    }

    fun getSelectedProfileId(context: Context): String =
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_SELECTED_PROFILE, "a4_std") ?: "a4_std"

    fun setSelectedProfileId(context: Context, id: String) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_SELECTED_PROFILE, id)
            .apply()
    }

    fun getLastScannerUrl(context: Context): String =
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_LAST_SCANNER_URL, "") ?: ""

    fun setLastScannerUrl(context: Context, url: String) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_LAST_SCANNER_URL, url)
            .apply()
    }
}
