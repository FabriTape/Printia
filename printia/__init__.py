"""Paquete principal de Printia: escaneo SANE, impresión CUPS y herramientas PDF."""

from __future__ import annotations

__version__ = "0.2.0"
__all__ = ["__version__", "PrintiaApp", "main"]


def __getattr__(name: str):
    if name in ("PrintiaApp", "main"):
        from printia.app import PrintiaApp, main

        return PrintiaApp if name == "PrintiaApp" else main
    raise AttributeError(f"module 'printia' has no attribute {name!r}")
