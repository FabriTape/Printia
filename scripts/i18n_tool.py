#!/usr/bin/env python3
"""Herramienta i18n de Printia: extracción AST (0 tokens) y traducción incremental por hash.

Diseñada para traducir aplicaciones Python/Tkinter con el **mínimo consumo de tokens**
y la **máxima precisión terminológica**:

1. **Extracción AST sin IA (0 tokens)**: recorre `printia/*.py` con el módulo `ast`,
   extrae únicamente literales de texto orientados al usuario (widgets, títulos,
   mensajes, etiquetas), deduplicados y con claves estables.
2. **Caché incremental por SHA-256**: compara `locales/<lang>.cache.json` contra
   `locales/es.json` y exporta un lote TSV ultra-compacto **solo** con las cadenas
   nuevas o modificadas (0 tokens gastados en texto ya traducido).
3. **Glosario de dominio fijo**: genera un encabezado mínimo (<120 tokens) con
   equivalencias exactas de impresión/escaneo (CUPS/SANE) para evitar ambigüedades.
4. **Importación y validación automática**: reimporta el TSV traducido a
   `locales/<lang>.json`, validando que todos los placeholders (`{n}`, `{uri}`, `%s`)
   se hayan conservado intactos.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PRINTIA_DIR = ROOT_DIR / "printia"
LOCALES_DIR = ROOT_DIR / "locales"

# Glosario técnico compacto para máxima precisión con mínimo gasto de tokens.
DOMAIN_GLOSSARY = {
    "es->en": {
        "cola de impresión": "print queue",
        "destrabar impresora": "rescue printer",
        "doble faz": "duplex / two-sided",
        "borde largo": "long edge",
        "borde corto": "short edge",
        "cama plana / cama entera": "flatbed / full bed",
        "escala de grises": "grayscale",
        "Oficio": "Legal",
        "Carta": "Letter",
        "Borrador": "Draft",
        "hoja de mantenimiento": "maintenance test sheet",
        "páginas por hoja": "pages per sheet",
    }
}

# Claves/argumentos que suelen contener texto visible en Tkinter / Printia.
UI_KWARG_NAMES = {
    "text",
    "title",
    "label",
    "message",
    "detail",
    "caption",
    "status",
    "body",
}
UI_CALL_NAMES = {
    "showinfo",
    "showwarning",
    "showerror",
    "askyesno",
    "askokcancel",
    "askstring",
    "title",
    "set",
}
PLACEHOLDER_RE = re.compile(r"(\{[a-zA-Z0-9_]+\}|%[sdif])")
SPANISH_HINT_RE = re.compile(r"[áéíóúüñ¿¡]|(\b(el|la|los|las|de|del|para|con|sin|por|página|escanear|imprimir|impresora|guardar|perfil|archivo|carpeta|error|listo|conectado)\b)", re.IGNORECASE)


def _sha256_short(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _make_key(text: str, used_keys: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "str"
    candidate = slug
    idx = 2
    while candidate in used_keys:
        candidate = f"{slug}_{idx}"
        idx += 1
    used_keys.add(candidate)
    return candidate


def _is_ui_string(s: str) -> bool:
    s_clean = s.strip()
    if len(s_clean) < 2:
        return False
    if s_clean.startswith(("#", "http://", "https://", "/", "~/", ".", "airscan:", "hpaio:")):
        return False
    if re.fullmatch(r"[A-Za-z0-9_.\-:]+", s_clean) and not SPANISH_HINT_RE.search(s_clean):
        return False
    return bool(SPANISH_HINT_RE.search(s_clean) or " " in s_clean)


class _UIStringVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.found: list[str] = []

    def _record(self, node: ast.AST | None) -> None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value.strip()
            if _is_ui_string(val) and val not in self.found:
                self.found.append(val)

    def visit_Call(self, node: ast.Call) -> None:
        func_name = ""
        if isinstance(node.func, ast.Attribute):
            func_name = node.func.attr
        elif isinstance(node.func, ast.Name):
            func_name = node.func.id

        for kw in node.keywords:
            if kw.arg in UI_KWARG_NAMES:
                self._record(kw.value)

        if func_name in UI_CALL_NAMES:
            for arg in node.args[:2]:
                self._record(arg)

        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        for k, v in zip(node.keys, node.values):
            if isinstance(k, ast.Constant) and k.value in ("title", "body", "label", "name"):
                self._record(v)
        self.generic_visit(node)


def extract_strings(source_dir: Path = PRINTIA_DIR) -> dict[str, str]:
    """Extrae cadenas de UI desde los archivos Python usando AST (0 tokens)."""
    raw_strings: list[str] = []
    for py_file in sorted(source_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        visitor = _UIStringVisitor()
        visitor.visit(tree)
        for item in visitor.found:
            if item not in raw_strings:
                raw_strings.append(item)

    used_keys: set[str] = set()
    catalog: dict[str, str] = {}
    for text in raw_strings:
        catalog[_make_key(text, used_keys)] = text
    return catalog


def cmd_extract(_args: argparse.Namespace) -> int:
    LOCALES_DIR.mkdir(parents=True, exist_ok=True)
    es_path = LOCALES_DIR / "es.json"
    existing: dict[str, str] = {}
    if es_path.is_file():
        existing = json.loads(es_path.read_text(encoding="utf-8"))

    # Preserva claves existentes para estabilidad y añade nuevas sin duplicar textos.
    existing_values = set(existing.values())
    used_keys = set(existing.keys())
    extracted = extract_strings()

    merged = dict(existing)
    added = 0
    for _k, text in extracted.items():
        if text not in existing_values:
            merged[_make_key(text, used_keys)] = text
            existing_values.add(text)
            added += 1

    es_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Extraídas {len(merged)} cadenas totales en {es_path} (+{added} nuevas, 0 tokens usados).")
    return 0


def cmd_export_delta(args: argparse.Namespace) -> int:
    """Exporta SOLO las claves nuevas/modificadas en formato TSV compacto."""
    es_path = LOCALES_DIR / "es.json"
    if not es_path.is_file():
        print("Primero ejecutá 'extract' para generar locales/es.json.", file=sys.stderr)
        return 1

    es_data: dict[str, str] = json.loads(es_path.read_text(encoding="utf-8"))
    lang = args.lang
    cache_path = LOCALES_DIR / f"{lang}.cache.json"
    cache: dict[str, str] = (
        json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    )

    delta_lines = []
    for key, text in es_data.items():
        h = _sha256_short(text)
        if cache.get(key) != h:
            escaped = text.replace("\t", " ").replace("\n", "\\n")
            delta_lines.append(f"{key}\t{escaped}")

    out_path = Path(args.output or (LOCALES_DIR / f"delta_{lang}.tsv"))
    out_path.write_text("\n".join(delta_lines) + ("\n" if delta_lines else ""), encoding="utf-8")

    glossary_key = f"es->{lang}"
    if glossary_key in DOMAIN_GLOSSARY and delta_lines:
        print("Glosario compacto recomendado (copiar junto al TSV):")
        print("; ".join(f"{k}={v}" for k, v in DOMAIN_GLOSSARY[glossary_key].items()))

    print(f"Delta generado: {len(delta_lines)}/{len(es_data)} cadenas pendientes -> {out_path}")
    return 0


def cmd_import_delta(args: argparse.Namespace) -> int:
    """Importa el TSV traducido validando placeholders y actualizando el caché SHA-256."""
    es_data: dict[str, str] = json.loads((LOCALES_DIR / "es.json").read_text(encoding="utf-8"))
    lang = args.lang
    target_path = LOCALES_DIR / f"{lang}.json"
    cache_path = LOCALES_DIR / f"{lang}.cache.json"

    translated: dict[str, str] = (
        json.loads(target_path.read_text(encoding="utf-8")) if target_path.is_file() else {}
    )
    cache: dict[str, str] = (
        json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    )

    tsv_lines = Path(args.input).read_text(encoding="utf-8").splitlines()
    imported = 0
    for line_no, raw in enumerate(tsv_lines, start=1):
        if not raw.strip() or "\t" not in raw:
            continue
        key, val = raw.split("\t", 1)
        key = key.strip()
        val = val.replace("\\n", "\n").strip()
        if key not in es_data:
            continue

        src_ph = sorted(PLACEHOLDER_RE.findall(es_data[key]))
        dst_ph = sorted(PLACEHOLDER_RE.findall(val))
        if src_ph != dst_ph:
            print(
                f"AVISO línea {line_no} ({key}): placeholders distintos {src_ph} vs {dst_ph}",
                file=sys.stderr,
            )
            continue

        translated[key] = val
        cache[key] = _sha256_short(es_data[key])
        imported += 1

    target_path.write_text(
        json.dumps(translated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    cache_path.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Importadas {imported} traducciones válidas en {target_path} (caché actualizado).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Herramienta i18n de mínimo consumo de tokens para Printia")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("extract", help="Extrae cadenas de UI con AST (0 tokens)")

    p_exp = sub.add_parser("export-delta", help="Exporta solo cadenas nuevas/modificadas a TSV")
    p_exp.add_argument("--lang", default="en", help="Idioma destino (ej. en, pt)")
    p_exp.add_argument("--output", default="", help="Ruta de salida TSV")

    p_imp = sub.add_parser("import-delta", help="Importa TSV traducido validando placeholders")
    p_imp.add_argument("--lang", default="en", help="Idioma destino")
    p_imp.add_argument("--input", required=True, help="Archivo TSV traducido")

    args = parser.parse_args()
    if args.cmd == "extract":
        return cmd_extract(args)
    if args.cmd == "export-delta":
        return cmd_export_delta(args)
    if args.cmd == "import-delta":
        return cmd_import_delta(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
