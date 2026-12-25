#!/usr/bin/env python3
"""Lanzador compatible hacia atrás que inicia PrintiaApp.

Preserva el punto de entrada histórico ``python3 hp_scan_gui.py`` y el alias
``HPScanGUI = PrintiaApp``, además de reexportar las utilidades y constantes
del motor persistente ``printia.sane_worker``.
"""

from __future__ import annotations

from printia.app import PrintiaApp, main
from printia.sane_worker import (
    AIRSCAN_ID_RE,
    DEFAULT_DEVICES,
    FORMATS,
    HAS_IMG2PDF,
    HAS_SANE,
    MAX_SCAN_ATTEMPTS,
    MODES,
    PAPER_DIMENSIONS_MM,
    PAPER_SIZES,
    RESAMPLE_BILINEAR,
    RESAMPLE_LANCZOS,
    RESOLUTIONS,
    RETRY_DELAY_SECONDS,
    SaneController,
    TRANSPOSE_ROTATE_90,
    TRANSPOSE_ROTATE_270,
    _clamp_to_constraint,
    _format_option_range,
    _get_sane_option,
    _normalize_device_uri,
    _resolve_mode_value,
)

HPScanGUI = PrintiaApp

__all__ = [
    "AIRSCAN_ID_RE",
    "DEFAULT_DEVICES",
    "FORMATS",
    "HAS_IMG2PDF",
    "HAS_SANE",
    "HPScanGUI",
    "MAX_SCAN_ATTEMPTS",
    "MODES",
    "PAPER_DIMENSIONS_MM",
    "PAPER_SIZES",
    "PrintiaApp",
    "RESAMPLE_BILINEAR",
    "RESAMPLE_LANCZOS",
    "RESOLUTIONS",
    "RETRY_DELAY_SECONDS",
    "SaneController",
    "TRANSPOSE_ROTATE_90",
    "TRANSPOSE_ROTATE_270",
    "_clamp_to_constraint",
    "_format_option_range",
    "_get_sane_option",
    "_normalize_device_uri",
    "_resolve_mode_value",
    "main",
]

if __name__ == "__main__":
    main()
