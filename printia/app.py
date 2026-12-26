"""Aplicación principal de escritorio Printia (Escanear, Imprimir y Herramientas).

Integra en una única ventana liviana (< 45 MB RAM) el sistema visual
"Lienzo & Paleta Pastel", perfiles desplegables por tamaño de hoja,
tutoriales en dos niveles con resalto sincronizado, escaneo SANE persistente,
impresión directa vía CUPS y herramientas de mantenimiento y PDF.
"""

from __future__ import annotations

import base64
from collections import deque
import glob
import inspect
import io
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from PIL import Image, ImageChops

try:
    from printia import __version__ as APP_VERSION
except Exception:
    APP_VERSION = "0.2.0"

from printia.cups_backend import CupsService
from printia.doc_tools import (
    compose_id_card_a4,
    generate_cmyk_maintenance_pdf,
    merge_documents_to_pdf,
    save_multipage_pdf as export_multipage_pdf,
)
from printia.profiles import ProfileStore, ProfilesBar
from printia.sane_worker import (
    DEFAULT_DEVICES,
    FORMATS,
    HAS_SANE,
    MODES,
    PAPER_SIZES,
    RESOLUTIONS,
    SaneController,
    _normalize_device_uri,
)
from printia.settings import SettingsStore
from printia.theme import (
    PALETTE,
    HighlightCard,
    apply_printia_theme,
    create_help_button,
    resolve_mono_font_family,
    resolve_ui_font_family,
)
from printia.tutorials import TutorialController

RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
TRANSPOSE_ROTATE_90 = getattr(Image, "Transpose", Image).ROTATE_90
TRANSPOSE_ROTATE_270 = getattr(Image, "Transpose", Image).ROTATE_270

# Mapas de traducción UI <-> claves lógicas de SANE y CUPS.
MODE_LABEL_TO_KEY = {label: key for label, key in MODES}
MODE_KEY_TO_LABEL = {key: label for label, key in MODES}

SIDES_LABEL_TO_KEY = {
    "Simple faz": "one-sided",
    "Doble faz (borde largo)": "two-sided-long-edge",
    "Doble faz (borde corto)": "two-sided-short-edge",
}
SIDES_KEY_TO_LABEL = {v: k for k, v in SIDES_LABEL_TO_KEY.items()}

QUALITY_LABEL_TO_KEY = {
    "Borrador (ahorro de tinta)": 3,
    "Normal": 4,
    "Alta": 5,
}
QUALITY_KEY_TO_LABEL = {v: k for k, v in QUALITY_LABEL_TO_KEY.items()}

CHANGELOG_ENTRIES: list[tuple[str, list[str]]] = [
    (
        "v0.2.0 (2026-12-25) - Primera version publica",
        [
            "Interfaz nativa liviana 'Lienzo y Paleta Pastel' (< 45 MB RAM).",
            "Modulo Escanear con conexion SANE persistente, multipagina PDF, rotacion y zoom.",
            "Modulo Imprimir directo con CUPS, vista previa paginada (PDF, imagenes, texto y Office) y zoom.",
            "Modulo Herramientas: cola y rescate CUPS, hoja de mantenimiento CMYK, Modo DNI A4 y union de PDFs.",
            "Selector desplegable con 11 perfiles de fabrica y guardado atomico de perfiles personalizados.",
            "Tutorial inicial flotante de 5 pasos y ayudas contextuales (?) con resalto azul sincronizado.",
            "Ventana 'Acerca de' con version, creditos y registro de actualizaciones.",
        ],
    ),
    (
        "v0.1.0 - Prototipo inicial",
        [
            "Primera interfaz Tkinter sobre python3-sane con conexion persistente y exportacion PDF multipagina.",
        ],
    ),
]

ZONE_TO_TAB = {
    "device": "scan",
    "params": "scan",
    "actions": "scan",
    "preview": "scan",
    "print_cfg": "print",
    "cups_rescue": "tools",
    "doc_tools": "tools",
    "profiles": None,
    "tabs": None,
}

IMAGE_PRINT_EXTS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"})
TEXT_PRINT_EXTS = frozenset(
    {".txt", ".md", ".csv", ".log", ".ini", ".cfg", ".json", ".xml", ".py", ".sh", ".tex"}
)
OFFICE_PRINT_EXTS = frozenset(
    {".docx", ".doc", ".odt", ".rtf", ".xlsx", ".xls", ".ods", ".pptx", ".ppt", ".odp"}
)


def _find_libreoffice_bin() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _convert_office_to_pdf(filepath: str, out_dir: str) -> str:
    """Convierte un documento Office (.docx, .odt, etc.) a PDF temporal usando LibreOffice."""
    lo_bin = _find_libreoffice_bin()
    if not lo_bin:
        raise RuntimeError(
            "Para imprimir o previsualizar documentos Office (.docx, .odt, .xlsx, .pptx) "
            "necesitás tener LibreOffice instalado (sudo apt install -y libreoffice-writer) "
            "o exportarlo previamente a PDF."
        )
    os.makedirs(out_dir, exist_ok=True)
    cmd = [
        lo_bin,
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--convert-to",
        "pdf",
        "--outdir",
        out_dir,
        filepath,
    ]
    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=60,
        check=False,
    )
    expected = Path(out_dir) / (Path(filepath).stem + ".pdf")
    if res.returncode != 0 or not expected.is_file():
        detail = (res.stderr or res.stdout or "").strip()
        raise RuntimeError(
            f"LibreOffice no pudo convertir el documento a PDF. {detail}".strip()
        )
    return str(expected)


def _get_pdf_page_count(pdf_path: str) -> int | None:
    """Devuelve la cantidad de páginas de un PDF usando pypdf o pdfinfo."""
    try:
        from pypdf import PdfReader

        return len(PdfReader(pdf_path).pages)
    except Exception:
        pass
    pdfinfo_bin = shutil.which("pdfinfo")
    if pdfinfo_bin:
        try:
            res = subprocess.run(
                [pdfinfo_bin, pdf_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=10,
                check=False,
            )
            if res.returncode == 0:
                m = re.search(r"^Pages:\s+(\d+)", res.stdout, re.MULTILINE)
                if m:
                    return int(m.group(1))
        except Exception:
            pass
    return None


def _render_pdf_page_png(
    pdf_path: str, page: int, out_prefix: str, max_px: int = 320
) -> str | None:
    """Renderiza una página de PDF a PNG liviano usando pdftoppm o Ghostscript."""
    pdftoppm_bin = shutil.which("pdftoppm")
    if pdftoppm_bin:
        try:
            res = subprocess.run(
                [
                    pdftoppm_bin,
                    "-png",
                    "-singlefile",
                    "-f",
                    str(page),
                    "-l",
                    str(page),
                    "-scale-to",
                    str(max_px),
                    pdf_path,
                    out_prefix,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
                check=False,
            )
            out_png = f"{out_prefix}.png"
            if res.returncode == 0 and os.path.isfile(out_png):
                return out_png
        except Exception:
            pass

    gs_bin = shutil.which("gs")
    if gs_bin:
        out_png = f"{out_prefix}.png"
        try:
            res = subprocess.run(
                [
                    gs_bin,
                    "-q",
                    "-dNOPAUSE",
                    "-dBATCH",
                    "-sDEVICE=png16m",
                    "-r72",
                    f"-dFirstPage={page}",
                    f"-dLastPage={page}",
                    f"-sOutputFile={out_png}",
                    pdf_path,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=25,
                check=False,
            )
            if res.returncode == 0 and os.path.isfile(out_png):
                return out_png
        except Exception:
            pass

    return None


def _pil_to_photoimage(img: Image.Image) -> tk.PhotoImage:
    """Convierte un PIL.Image pequeño a tk.PhotoImage vía PNG en memoria sin retener buffers."""
    buf = io.BytesIO()
    try:
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    finally:
        buf.close()
    return tk.PhotoImage(data=b64)


def _extract_transparent_emblem(logo_path: Path) -> Image.Image:
    """Recorta el emblema superior de Printia_logo.jpeg y quita el fondo blanco a RGBA."""
    with Image.open(logo_path) as src:
        rgb = src.convert("RGB")
    try:
        w, h = rgb.size
        band = rgb.crop((0, int(h * 0.08), w, int(h * 0.68)))
        bg = Image.new("RGB", band.size, (255, 255, 255))
        diff = ImageChops.difference(band, bg)
        bbox = diff.point(lambda p: 255 if p > 18 else 0).getbbox()
        emblem = band.crop(bbox).convert("RGBA") if bbox else band.convert("RGBA")
        band.close()
        bg.close()
        diff.close()
    finally:
        rgb.close()

    # Escala a tamaño de trabajo liviano (~256px) antes del flood-fill para rapidez y poca RAM.
    emblem.thumbnail((256, 256), RESAMPLE_LANCZOS)
    ew, eh = emblem.size
    padded = Image.new("RGBA", (ew + 4, eh + 4), (255, 255, 255, 255))
    padded.paste(emblem, (2, 2))
    emblem.close()

    pw, ph = padded.size
    px = padded.load()

    def _is_white(r: int, g: int, b: int) -> bool:
        return min(r, g, b) > 226 and (max(r, g, b) - min(r, g, b)) < 24

    visited = bytearray(pw * ph)
    q: deque[tuple[int, int]] = deque([(0, 0)])
    visited[0] = 1
    while q:
        x, y = q.popleft()
        r, g, b, _a = px[x, y]
        px[x, y] = (r, g, b, 0)
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < pw and 0 <= ny < ph:
                idx = ny * pw + nx
                if not visited[idx]:
                    nr, ng, nb, _na = px[nx, ny]
                    if _is_white(nr, ng, nb):
                        visited[idx] = 1
                        q.append((nx, ny))

    # Agujero de la paleta (zona inferior derecha)
    seeds = [
        (x, y)
        for y in range(int(ph * 0.68), int(ph * 0.86))
        for x in range(int(pw * 0.54), int(pw * 0.72))
        if px[x, y][3] > 0 and min(px[x, y][:3]) > 240
    ]
    if seeds:
        sx, sy = seeds[len(seeds) // 2]
        hq: deque[tuple[int, int]] = deque([(sx, sy)])
        seen_h = {(sx, sy)}
        hole: list[tuple[int, int]] = []
        while hq:
            x, y = hq.popleft()
            hole.append((x, y))
            if len(hole) > 2000:
                hole.clear()
                break
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < pw and 0 <= ny < ph and (nx, ny) not in seen_h:
                    nr, ng, nb, na = px[nx, ny]
                    if na > 0 and _is_white(nr, ng, nb):
                        seen_h.add((nx, ny))
                        hq.append((nx, ny))
        for x, y in hole:
            r, g, b, _a = px[x, y]
            px[x, y] = (r, g, b, 0)

    alpha_bbox = padded.split()[3].getbbox()
    trimmed = padded.crop(alpha_bbox) if alpha_bbox else padded
    tw, th = trimmed.size
    side = int(max(tw, th) * 1.06)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(trimmed, ((side - tw) // 2, (side - th) // 2), trimmed)
    if trimmed is not padded:
        trimmed.close()
    padded.close()
    return square


def _query_x11_workarea(root: tk.Misc) -> tuple[int, int, int, int]:
    """Obtiene el área útil de pantalla (x, y, w, h) descontando la barra de tareas."""
    sw = max(800, root.winfo_screenwidth())
    sh = max(600, root.winfo_screenheight())
    xprop_bin = shutil.which("xprop")
    if xprop_bin:
        try:
            res = subprocess.run(
                [xprop_bin, "-root", "_NET_WORKAREA"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.5,
                check=False,
            )
            if res.returncode == 0 and "=" in res.stdout:
                vals = [int(n) for n in re.findall(r"\d+", res.stdout.split("=", 1)[1])]
                if len(vals) >= 4 and vals[2] >= 640 and vals[3] >= 480:
                    return vals[0], vals[1], vals[2], vals[3]
        except Exception:
            pass
    # Respaldo conservador descontando barra de tareas (~48 px)
    return 0, 0, sw, max(540, sh - 48)


class ZoomViewerWindow(tk.Toplevel):
    """Visor flotante liviano con zoom y arrastre para inspeccionar escaneos o documentos."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        image_path: str | None = None,
        pdf_path: str | None = None,
        pdf_page: int = 1,
        text_content: str | None = None,
        temp_dir: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.title(title)
        self.configure(bg=PALETTE["bg_canvas"])
        self.transient(parent)

        wx, wy, ww, wh = _query_x11_workarea(parent)
        vw = min(920, max(620, int(ww * 0.78)))
        vh = min(680, max(480, int(wh * 0.84)))
        vx = wx + max(0, (ww - vw) // 2)
        vy = wy + max(0, (wh - vh - 24) // 2)
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.minsize(520, 400)

        self._image_path = image_path
        self._pdf_path = pdf_path
        self._pdf_page = pdf_page
        self._text_content = text_content
        self._temp_dir = temp_dir or tempfile.gettempdir()
        self._rendered_png: str | None = None
        self._zoom: float = 1.0
        self._photo: tk.PhotoImage | None = None
        self._text_size: int = 11

        # Barra superior de controles de zoom
        bar = tk.Frame(
            self,
            bg=PALETTE["bg_card"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
            padx=10,
            pady=6,
        )
        bar.pack(fill="x", padx=10, pady=(10, 6))

        ttk.Button(
            bar, text="-", style="Soft.TButton", width=3, command=lambda: self._step_zoom(-0.25)
        ).pack(side="left", padx=(0, 4))

        self.zoom_var = tk.StringVar(value="100%")
        ttk.Button(
            bar, textvariable=self.zoom_var, style="Soft.TButton", width=7, command=self._reset_zoom
        ).pack(side="left", padx=(0, 4))

        ttk.Button(
            bar, text="+", style="Soft.TButton", width=3, command=lambda: self._step_zoom(0.25)
        ).pack(side="left", padx=(0, 10))

        self.hint_var = tk.StringVar(
            value="Usá +/- o Ctrl+Rueda para acercar; arrastrá con el mouse para desplazarte."
            if text_content is None
            else "Usá +/- para cambiar el tamaño de letra."
        )
        tk.Label(
            bar,
            textvariable=self.hint_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        ttk.Button(bar, text="Cerrar", style="Soft.TButton", command=self._close).pack(side="right")

        # Área principal
        body = tk.Frame(
            self,
            bg=PALETTE["bg_preview"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        if text_content is not None:
            self._text_widget = tk.Text(
                body,
                wrap="word",
                bg=PALETTE["bg_card"],
                fg=PALETTE["text_primary"],
                relief="flat",
                padx=14,
                pady=12,
                font=(resolve_mono_font_family(self), self._text_size),
            )
            ys = ttk.Scrollbar(body, orient="vertical", command=self._text_widget.yview)
            self._text_widget.configure(yscrollcommand=ys.set)
            self._text_widget.insert("1.0", text_content)
            self._text_widget.configure(state="disabled")
            self._text_widget.pack(side="left", fill="both", expand=True)
            ys.pack(side="right", fill="y")
            self._canvas = None
        else:
            self._text_widget = None
            self._canvas = tk.Canvas(
                body,
                bg=PALETTE["bg_preview"],
                highlightthickness=0,
                bd=0,
            )
            ys = ttk.Scrollbar(body, orient="vertical", command=self._canvas.yview)
            xs = ttk.Scrollbar(body, orient="horizontal", command=self._canvas.xview)
            self._canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
            ys.pack(side="right", fill="y")
            xs.pack(side="bottom", fill="x")
            self._canvas.pack(side="left", fill="both", expand=True)

            self._canvas.bind("<ButtonPress-1>", lambda e: self._canvas.scan_mark(e.x, e.y))
            self._canvas.bind("<B1-Motion>", lambda e: self._canvas.scan_dragto(e.x, e.y, gain=1))
            self._canvas.bind("<MouseWheel>", self._on_wheel)
            self._canvas.bind("<Button-4>", lambda _e: self._step_zoom(0.2))
            self._canvas.bind("<Button-5>", lambda _e: self._step_zoom(-0.2))
            self._canvas.bind("<Configure>", lambda _e: self._schedule_render())

        self.bind("<Escape>", lambda _e: self._close())
        self.bind("<plus>", lambda _e: self._step_zoom(0.25))
        self.bind("<KP_Add>", lambda _e: self._step_zoom(0.25))
        self.bind("<minus>", lambda _e: self._step_zoom(-0.25))
        self.bind("<KP_Subtract>", lambda _e: self._step_zoom(-0.25))
        self.bind("<0>", lambda _e: self._reset_zoom())
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._render_after_id: str | None = None
        if self._canvas is not None:
            self._prepare_source_and_render()

    def _prepare_source_and_render(self) -> None:
        if self._image_path and os.path.isfile(self._image_path):
            self._schedule_render()
        elif self._pdf_path and os.path.isfile(self._pdf_path):
            self.hint_var.set("Renderizando página en alta definición...")
            threading.Thread(target=self._worker_render_pdf, daemon=True).start()

    def _worker_render_pdf(self) -> None:
        out_prefix = os.path.join(
            self._temp_dir, f"zoom_pdf_{os.getpid()}_{id(self)}_{self._pdf_page}"
        )
        png = _render_pdf_page_png(self._pdf_path or "", self._pdf_page, out_prefix, max_px=1500)
        if png and os.path.isfile(png):
            self._rendered_png = png
            self._image_path = png
            if self.winfo_exists():
                self.after(0, self._on_pdf_rendered)

    def _on_pdf_rendered(self) -> None:
        if not self.winfo_exists():
            return
        self.hint_var.set("Usá +/- o la rueda para acercar; arrastrá con el mouse para desplazarte.")
        self._render_image()

    def _on_wheel(self, event: Any) -> None:
        delta = 0.2 if getattr(event, "delta", 0) > 0 else -0.2
        self._step_zoom(delta)

    def _step_zoom(self, delta: float) -> None:
        if self._text_widget is not None:
            self._text_size = max(8, min(22, self._text_size + (2 if delta > 0 else -2)))
            self._text_widget.configure(font=(resolve_mono_font_family(self), self._text_size))
            self.zoom_var.set(f"{int(round(self._text_size / 11 * 100))}%")
            return
        self._zoom = max(0.5, min(4.0, round(self._zoom + delta, 2)))
        self.zoom_var.set(f"{int(round(self._zoom * 100))}%")
        self._render_image()

    def _reset_zoom(self) -> None:
        if self._text_widget is not None:
            self._text_size = 11
            self._text_widget.configure(font=(resolve_mono_font_family(self), self._text_size))
            self.zoom_var.set("100%")
            return
        self._zoom = 1.0
        self.zoom_var.set("100%")
        self._render_image()

    def _schedule_render(self) -> None:
        if self._render_after_id is not None:
            try:
                self.after_cancel(self._render_after_id)
            except Exception:
                pass
        self._render_after_id = self.after(60, self._render_image)

    def _render_image(self) -> None:
        self._render_after_id = None
        if self._canvas is None or not self.winfo_exists():
            return
        if not self._image_path or not os.path.isfile(self._image_path):
            return
        cw = max(self._canvas.winfo_width(), 500)
        ch = max(self._canvas.winfo_height(), 380)
        resized = None
        try:
            with Image.open(self._image_path) as im:
                ow, oh = im.size
                fit_scale = min((cw - 24) / max(1, ow), (ch - 24) / max(1, oh))
                scale = max(0.05, fit_scale * self._zoom)
                tw = max(1, min(3200, int(ow * scale)))
                th = max(1, min(3200, int(oh * scale)))
                resized = im.resize((tw, th), RESAMPLE_BILINEAR)
            self._photo = _pil_to_photoimage(resized)
            self._canvas.delete("all")
            px = max(cw // 2, tw // 2 + 12)
            py = max(ch // 2, th // 2 + 12)
            self._canvas.create_image(px, py, image=self._photo, anchor="center")
            self._canvas.configure(scrollregion=(0, 0, max(cw, tw + 24), max(ch, th + 24)))
        except Exception:
            pass
        finally:
            if resized is not None:
                resized.close()

    def _close(self) -> None:
        if self._render_after_id is not None:
            try:
                self.after_cancel(self._render_after_id)
            except Exception:
                pass
        self._photo = None
        if self._rendered_png and os.path.isfile(self._rendered_png):
            try:
                os.remove(self._rendered_png)
            except OSError:
                pass
        if self.winfo_exists():
            self.destroy()


class PrintiaApp(tk.Tk):
    """Ventana principal de Printia con vistas de Escaneo, Impresión y Herramientas."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Printia")
        wx, wy, ww, wh = _query_x11_workarea(self)
        # Reserva margen superior/inferior para barra de título (~32px) y panel del sistema.
        win_w = min(1040, max(840, ww - 20))
        win_h = min(700, max(540, wh - 42))
        pos_x = wx + max(0, (ww - win_w) // 2)
        pos_y = wy + max(0, (wh - win_h - 32) // 2)
        self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        self.minsize(min(840, max(640, ww - 20)), min(540, max(460, wh - 42)))

        self.style = apply_printia_theme(self)
        self._ui_font = resolve_ui_font_family(self)
        self._mono_font = resolve_mono_font_family(self)

        # Icono de ventana y miniatura de marca (cerrando el JPEG original de inmediato).
        self._icon_photo: tk.PhotoImage | None = None
        self._badge_photo: tk.PhotoImage | None = None
        self._load_brand_icons()

        # Almacenamiento XDG local sin telemetría.
        self.settings = SettingsStore()
        self.settings.load()
        self.profile_store = ProfileStore(config_dir=self.settings.config_dir)

        # Estado de interfaz, colas y temporales.
        self.current_tab = "scan"
        self.busy = False
        self.print_busy = False
        self.tools_busy = False
        self.cancel_requested = False
        self.connected_uri: str | None = None
        self.temp_dir = tempfile.mkdtemp(prefix="printia_scan_")
        self.multipage_files: list[str] = []
        self.last_preview_file: str | None = None
        self.last_output_file: str | None = None
        self.preview_photo: tk.PhotoImage | None = None
        self.print_preview_photo: tk.PhotoImage | None = None
        self._scan_zoom: float = 1.0
        self._print_zoom: float = 1.0
        self._print_text_font_size: int = 8
        self._print_preview_source: str | None = None
        self._print_preview_pdf: str | None = None
        self._print_preview_page: int = 1
        self._print_preview_total_pages: int = 1
        self._zoom_viewer: ZoomViewerWindow | None = None
        self._about_window: tk.Toplevel | None = None
        self._tour_after_id: str | None = None
        self.log_visible = False

        # Servicios y comunicación thread-safe hacia el hilo principal.
        self.msg_queue: queue.Queue[tuple[Any, ...]] = queue.Queue()
        self.sane = SaneController(self.msg_queue)
        self.cups_service = CupsService()
        self._printers_cache: list[dict[str, Any]] = []

        # Controlador de tutoriales en dos niveles.
        self.tutorial = TutorialController(
            self,
            on_finish_first_run=self.settings.mark_first_run_completed,
            on_ensure_zone_visible=self._ensure_zone_visible,
        )

        # Construcción de interfaz y registro de zonas resaltables.
        self._applying_profile = False
        self._build_shell()
        self._apply_initial_profile()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if HAS_SANE:
            self.sane.start()
        else:
            self._append_log(
                "Aviso: paquete 'python3-sane' no instalado. "
                "Instalalo con: sudo apt install -y python3-sane"
            )
            self.status_var.set("Falta python3-sane")

        self._poll_after_id: str | None = self.after(80, self._poll_queue)

        # Carga asíncrona inicial de impresoras CUPS sin bloquear el arranque.
        self.refresh_printers_async()

        # Recorrido inicial automático en primera ejecución.
        if (
            not self.settings.first_run_completed
            and os.environ.get("PRINTIA_SKIP_AUTO_TOUR") != "1"
        ):
            self._tour_after_id = self.after(250, self.tutorial.open_tour)

    # =========================================================================
    # Carga liviana de ícono (< 45 MB RAM)
    # =========================================================================

    def _load_brand_icons(self) -> None:
        """Carga el emblema transparente (printia_icon.png o Printia_logo.jpeg) sin cortar ni fondo blanco."""
        repo_dir = Path(__file__).resolve().parent.parent
        icon_path = repo_dir / "printia_icon.png"
        logo_path = repo_dir / "Printia_logo.jpeg"
        if not icon_path.is_file() and not logo_path.is_file():
            return
        emblem_rgba = None
        icon64 = None
        badge44 = None
        try:
            if icon_path.is_file():
                with Image.open(icon_path) as src:
                    emblem_rgba = src.convert("RGBA")
            else:
                emblem_rgba = _extract_transparent_emblem(logo_path)
            icon64 = emblem_rgba.resize((64, 64), RESAMPLE_LANCZOS)
            badge44 = emblem_rgba.resize((44, 44), RESAMPLE_LANCZOS)
            self._icon_photo = _pil_to_photoimage(icon64)
            self._badge_photo = _pil_to_photoimage(badge44)
            self.iconphoto(True, self._icon_photo)
        except Exception:
            pass
        finally:
            if emblem_rgba is not None:
                emblem_rgba.close()
            if icon64 is not None:
                icon64.close()
            if badge44 is not None:
                badge44.close()

    # =========================================================================
    # Estructura superior, pestañas, perfiles y contenedor de vistas
    # =========================================================================

    def _build_shell(self) -> None:
        """Construye la barra superior, la barra de perfiles y las tres vistas principales."""
        self._build_topbar()
        self._build_profiles_bar()

        self.views_container = tk.Frame(self, bg=PALETTE["bg_canvas"])
        self.views_container.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.view_frames: dict[str, tk.Frame] = {
            "scan": tk.Frame(self.views_container, bg=PALETTE["bg_canvas"]),
            "print": tk.Frame(self.views_container, bg=PALETTE["bg_canvas"]),
            "tools": tk.Frame(self.views_container, bg=PALETTE["bg_canvas"]),
        }

        self._build_scan_view(self.view_frames["scan"])
        self._build_print_view(self.view_frames["print"])
        self._build_tools_view(self.view_frames["tools"])

        self.switch_tab("scan")
        self._update_buttons()

    def _build_topbar(self) -> None:
        """Construye la cabecera con marca, pestañas de módulos y botón de tutorial."""
        topbar = tk.Frame(
            self,
            bg=PALETTE["bg_card"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
            padx=14,
            pady=6,
        )
        topbar.pack(fill="x", padx=14, pady=(10, 6))

        # Marca izquierda
        brand = tk.Frame(topbar, bg=PALETTE["bg_card"])
        brand.pack(side="left")

        if self._badge_photo is not None:
            badge_lbl = tk.Label(
                brand,
                image=self._badge_photo,
                bg=PALETTE["bg_card"],
                bd=0,
                width=46,
                height=46,
            )
            badge_lbl.pack(side="left", padx=(0, 8), pady=1)

        brand_text = tk.Frame(brand, bg=PALETTE["bg_card"])
        brand_text.pack(side="left")
        tk.Label(
            brand_text,
            text="Printia",
            bg=PALETTE["bg_card"],
            fg="#131F3A",
            font=(self._ui_font, 14, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text="PRINT, SCAN & TOOLS. NOTHING ELSE.",
            bg=PALETTE["bg_card"],
            fg="#C29528",
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).pack(anchor="w")

        # Botones derechos: Tutorial inicial y Acerca de
        right_box = tk.Frame(topbar, bg=PALETTE["bg_card"])
        right_box.pack(side="right")
        self.about_btn = ttk.Button(
            right_box,
            text="Acerca de",
            style="Soft.TButton",
            command=self.open_about_dialog,
        )
        self.about_btn.pack(side="right", padx=(6, 0))

        self.tour_btn = ttk.Button(
            right_box,
            text="Tutorial inicial",
            style="Soft.TButton",
            command=lambda: self.tutorial.open_tour(0),
        )
        self.tour_btn.pack(side="right")

        # Centro: los 3 botones de módulo (ÚNICO lugar con emojis en toda la UI)
        self.tabs_card = HighlightCard(
            topbar,
            title=None,
            base_bg=PALETTE["bg_card"],
            base_border=PALETTE["border_subtle"],
            padding=(6, 4),
        )
        self.tabs_card.pack(side="left", padx=20)
        self.tutorial.register_zone("tabs", self.tabs_card)

        self.tab_buttons: dict[str, ttk.Button] = {}
        tab_specs = [
            ("scan", "📄 Escanear"),
            ("print", "🖨️ Imprimir"),
            ("tools", "🛠️ Herramientas"),
        ]
        for idx, (key, label) in enumerate(tab_specs):
            btn = ttk.Button(
                self.tabs_card.body,
                text=label,
                style="Soft.TButton",
                command=lambda k=key: self.switch_tab(k),
            )
            btn.pack(side="left", padx=(0 if idx == 0 else 6, 0))
            self.tab_buttons[key] = btn

    def _build_profiles_bar(self) -> None:
        """Instancia y registra la barra desplegable de perfiles como zone='profiles'."""
        sig = inspect.signature(ProfilesBar.__init__)
        params = sig.parameters
        kwargs: dict[str, Any] = {}

        if "store" in params:
            kwargs["store"] = self.profile_store
        elif "profile_store" in params:
            kwargs["profile_store"] = self.profile_store

        if "on_apply_cb" in params:
            kwargs["on_apply_cb"] = self._on_profile_selected
        elif "on_apply" in params:
            kwargs["on_apply"] = self._on_profile_selected

        if "collect_options_cb" in params:
            kwargs["collect_options_cb"] = self._collect_current_profile_options
        elif "collect_options" in params:
            kwargs["collect_options"] = self._collect_current_profile_options

        if "on_help_cb" in params:
            kwargs["on_help_cb"] = self.tutorial.open_help
        elif "on_help" in params:
            kwargs["on_help"] = self.tutorial.open_help

        if "selected_id" in params:
            kwargs["selected_id"] = self.settings.selected_profile_id
        elif "initial_profile_id" in params:
            kwargs["initial_profile_id"] = self.settings.selected_profile_id

        if "settings" in params:
            kwargs["settings"] = self.settings

        self.profiles_bar = ProfilesBar(self, **kwargs)
        self.profiles_bar.pack(fill="x", padx=14, pady=(0, 8))
        self.tutorial.register_zone("profiles", self.profiles_bar)

    def switch_tab(self, tab_key: str) -> None:
        """Activa la vista solicitada ('scan', 'print' o 'tools') y actualiza estilos."""
        if tab_key not in self.view_frames:
            return
        self.current_tab = tab_key
        for key, frame in self.view_frames.items():
            if key == tab_key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

        active_styles = {
            "scan": "PrimaryScan.TButton",
            "print": "PrimaryPrint.TButton",
            "tools": "PrimaryTools.TButton",
        }
        for key, btn in self.tab_buttons.items():
            btn.configure(style=active_styles[key] if key == tab_key else "Soft.TButton")

        if tab_key == "tools":
            self.refresh_jobs_async()
        elif tab_key == "print":
            self._update_print_summary()

    def open_about_dialog(self) -> tk.Toplevel:
        """Abre la ventana 'Acerca de Printia' con logo grande, version, creditos y changelog."""
        if self._about_window is not None and self._about_window.winfo_exists():
            self._about_window.lift()
            self._about_window.focus_force()
            return self._about_window

        dlg = tk.Toplevel(self)
        dlg.title("Acerca de Printia")
        dlg.configure(bg=PALETTE["bg_canvas"])
        dlg.transient(self)
        dlg.resizable(False, False)
        self._about_window = dlg

        card = tk.Frame(
            dlg,
            bg=PALETTE["bg_card"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
            padx=20,
            pady=16,
        )
        card.pack(fill="both", expand=True, padx=12, pady=12)

        # Logo grande (cargado bajo demanda y liberado al cerrar la ventana)
        logo_photo: tk.PhotoImage | None = None
        logo_path = Path(__file__).resolve().parent.parent / "Printia_logo.jpeg"
        if logo_path.is_file():
            resized = None
            try:
                with Image.open(logo_path) as src:
                    resized = src.convert("RGB").resize((200, 200), RESAMPLE_LANCZOS)
                logo_photo = _pil_to_photoimage(resized)
            except Exception:
                logo_photo = None
            finally:
                if resized is not None:
                    resized.close()

        if logo_photo is not None:
            dlg._about_logo_photo = logo_photo  # type: ignore[attr-defined]
            tk.Label(card, image=logo_photo, bg=PALETTE["bg_card"], bd=0).pack(pady=(0, 8))

        tk.Label(
            card,
            text=f"Printia  v{APP_VERSION}",
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=(self._ui_font, 15, "bold"),
        ).pack()

        tk.Label(
            card,
            text="PRINT, SCAN & TOOLS. NOTHING ELSE.",
            bg=PALETTE["bg_card"],
            fg="#C29528",
            font=(self._ui_font, 9, "bold"),
        ).pack(pady=(2, 8))

        tk.Label(
            card,
            text=(
                "Software open source creado con Gemini por FabriTape (2026).\n"
                "Sin inicio de sesion, sin telemetria y de bajo consumo de RAM.\n"
                "Licencia MIT  |  Apoyo: https://ko-fi.com/fabritape"
            ),
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=(self._ui_font, 9),
            justify="center",
        ).pack(pady=(0, 10))

        tk.Label(
            card,
            text="Registro de actualizaciones",
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=(self._ui_font, 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        log_box = tk.Frame(
            card,
            bg=PALETTE["bg_canvas"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        log_box.pack(fill="both", expand=True, pady=(0, 12))

        changelog_txt = tk.Text(
            log_box,
            width=58,
            height=9,
            wrap="word",
            bg=PALETTE["bg_canvas"],
            fg=PALETTE["text_primary"],
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            font=(self._ui_font, 9),
        )
        ys = ttk.Scrollbar(log_box, orient="vertical", command=changelog_txt.yview)
        changelog_txt.configure(yscrollcommand=ys.set)
        for idx, (heading, items) in enumerate(CHANGELOG_ENTRIES):
            if idx > 0:
                changelog_txt.insert("end", "\n")
            changelog_txt.insert("end", f"{heading}\n")
            for item in items:
                changelog_txt.insert("end", f"  - {item}\n")
        changelog_txt.configure(state="disabled")
        changelog_txt.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")

        def _close_about(_event: Any = None) -> None:
            if hasattr(dlg, "_about_logo_photo"):
                dlg._about_logo_photo = None  # type: ignore[attr-defined]
            if dlg.winfo_exists():
                dlg.destroy()
            self._about_window = None

        btn_row = tk.Frame(card, bg=PALETTE["bg_card"])
        btn_row.pack(fill="x")

        ttk.Button(
            btn_row,
            text="Apoyar en Ko-fi",
            style="Soft.TButton",
            command=lambda: self._open_with_desktop("https://ko-fi.com/fabritape"),
        ).pack(side="left")

        ttk.Button(
            btn_row,
            text="Cerrar",
            style="PrimaryDark.TButton",
            command=_close_about,
        ).pack(side="right")

        dlg.bind("<Escape>", _close_about)
        dlg.protocol("WM_DELETE_WINDOW", _close_about)

        dlg.update_idletasks()
        wx, wy, ww, wh = _query_x11_workarea(self)
        dw = max(dlg.winfo_reqwidth(), 480)
        dh = max(dlg.winfo_reqheight(), 460)
        x = wx + max(0, (ww - dw) // 2)
        y = wy + max(0, (wh - dh - 24) // 2)
        dlg.geometry(f"+{x}+{y}")
        return dlg

    def _ensure_zone_visible(self, zone: str) -> None:
        """Cambia automáticamente de pestaña si un paso del tutorial apunta a otra vista."""
        target_tab = ZONE_TO_TAB.get(zone)
        if target_tab is not None and self.current_tab != target_tab:
            self.switch_tab(target_tab)
        self.update_idletasks()

    # =========================================================================
    # Integración con perfiles de tamaño de hoja e impresión
    # =========================================================================

    def _apply_initial_profile(self) -> None:
        """Aplica el perfil guardado en settings al iniciar."""
        pid = getattr(self.settings, "selected_profile_id", "a4_std") or "a4_std"
        prof = self.profile_store.get_by_id(pid)
        if prof is None:
            all_profiles = self.profile_store.list_all()
            prof = all_profiles[0] if all_profiles else None
        if prof is not None:
            if hasattr(self.profiles_bar, "select_profile"):
                try:
                    self.profiles_bar.select_profile(prof["id"])
                except Exception:
                    pass
            elif hasattr(self.profiles_bar, "set_selected_id"):
                try:
                    self.profiles_bar.set_selected_id(prof["id"])
                except Exception:
                    pass
            self._on_profile_selected(prof, persist=False)

    def _on_profile_selected(self, profile: dict[str, Any], persist: bool = True) -> None:
        """Aplica las opciones de escaneo e impresión del perfil seleccionado."""
        if not profile or self._applying_profile:
            return
        self._applying_profile = True
        try:
            opts = profile.get("options", profile)

            # Controles de escaneo
            mode_key = str(opts.get("mode", "color")).lower()
            if mode_key in MODE_KEY_TO_LABEL:
                self.mode_var.set(MODE_KEY_TO_LABEL[mode_key])
            elif opts.get("mode") in MODE_LABEL_TO_KEY:
                self.mode_var.set(str(opts["mode"]))

            if "dpi" in opts:
                self.dpi_var.set(str(opts["dpi"]))

            if "size" in opts and str(opts["size"]) in PAPER_SIZES:
                self.size_var.set(str(opts["size"]))
                self._toggle_custom_area()

            if "format" in opts and str(opts["format"]) in FORMATS:
                self.format_var.set(str(opts["format"]))
                self._toggle_multipage_ui()

            if "resize" in opts:
                self.resize_var.set(str(opts["resize"]))

            if "use_bc" in opts:
                self.use_bc_var.set(bool(opts["use_bc"]))
            if "brightness" in opts and opts["brightness"] is not None:
                self.bright_var.set(str(opts["brightness"]))
            if "contrast" in opts and opts["contrast"] is not None:
                self.contrast_var.set(str(opts["contrast"]))
            self._toggle_bc()

            # Controles de impresión
            sides_key = str(opts.get("sides", "one-sided"))
            if sides_key in SIDES_KEY_TO_LABEL:
                self.sides_var.set(SIDES_KEY_TO_LABEL[sides_key])

            if "number_up" in opts and str(opts["number_up"]) in ("1", "2", "4"):
                self.nup_var.set(str(opts["number_up"]))

            if "print_quality" in opts:
                try:
                    q_val = int(opts["print_quality"])
                    if q_val in QUALITY_KEY_TO_LABEL:
                        self.quality_var.set(QUALITY_KEY_TO_LABEL[q_val])
                except (TypeError, ValueError):
                    pass

            if "fit_to_page" in opts:
                self.fit_to_page_var.set(bool(opts["fit_to_page"]))

            self._update_print_summary()

            pid = profile.get("id")
            if persist and pid:
                self.settings.selected_profile_id = str(pid)
                self.settings.save()
        finally:
            self._applying_profile = False

    def _collect_current_profile_options(self) -> dict[str, Any]:
        """Recolecta los valores actuales de Escaneo e Impresión para guardar un perfil."""
        try:
            dpi = int(self.dpi_var.get())
        except ValueError:
            dpi = 300
        try:
            resize = max(10, min(400, int(self.resize_var.get().strip())))
        except ValueError:
            resize = 100
        try:
            brightness = int(float(self.bright_var.get().strip() or "0"))
        except ValueError:
            brightness = 0
        try:
            contrast = int(float(self.contrast_var.get().strip() or "0"))
        except ValueError:
            contrast = 0

        return {
            "mode": MODE_LABEL_TO_KEY.get(self.mode_var.get(), "color"),
            "dpi": dpi,
            "size": self.size_var.get(),
            "format": self.format_var.get(),
            "resize": resize,
            "use_bc": bool(self.use_bc_var.get()),
            "brightness": brightness,
            "contrast": contrast,
            "sides": SIDES_LABEL_TO_KEY.get(self.sides_var.get(), "one-sided"),
            "number_up": int(self.nup_var.get() or "1"),
            "print_quality": QUALITY_LABEL_TO_KEY.get(self.quality_var.get(), 4),
            "fit_to_page": bool(self.fit_to_page_var.get()),
        }

    # =========================================================================
    # VISTA 1: Escanear (SANE persistente)
    # =========================================================================

    def _build_scan_view(self, parent: tk.Frame) -> None:
        """Construye la vista de escaneo con columna izquierda desplazable y vista previa a la derecha."""
        left_host = tk.Frame(parent, bg=PALETTE["bg_canvas"])
        left_host.pack(side="left", fill="both", expand=True, padx=(0, 10))

        self.scan_left_canvas = tk.Canvas(
            left_host,
            bg=PALETTE["bg_canvas"],
            highlightthickness=0,
            bd=0,
        )
        self.scan_left_scroll = ttk.Scrollbar(
            left_host,
            orient="vertical",
            command=self.scan_left_canvas.yview,
        )
        self.scan_left_canvas.configure(yscrollcommand=self.scan_left_scroll.set)
        self.scan_left_canvas.pack(side="left", fill="both", expand=True)

        left_col = tk.Frame(self.scan_left_canvas, bg=PALETTE["bg_canvas"])
        self._scan_left_inner = left_col
        self._scan_left_window = self.scan_left_canvas.create_window(
            (0, 0), window=left_col, anchor="nw"
        )

        left_col.bind("<Configure>", lambda _e: self._sync_scan_left_scroll())
        self.scan_left_canvas.bind("<Configure>", self._on_scan_left_canvas_configure)

        # Rueda del mouse sobre la columna izquierda (sin interferir con el scroll interno del log)
        left_host.bind("<Enter>", lambda _e: self._bind_scan_left_wheel(True))
        left_host.bind("<Leave>", lambda _e: self._bind_scan_left_wheel(False))

        right_col = tk.Frame(parent, bg=PALETTE["bg_canvas"], width=320)
        right_col.pack(side="right", fill="y")
        right_col.pack_propagate(False)

        # --- Tarjeta Derecha: Vista previa ---
        self.preview_card = HighlightCard(right_col, title="Vista previa", padding=(12, 10))
        self.preview_card.pack(fill="both", expand=True)
        self.tutorial.register_zone("preview", self.preview_card)
        self._build_scan_preview_panel(self.preview_card.body)

        # --- Tarjeta 1: Dispositivo ---
        self.device_card = HighlightCard(left_col, title="Dispositivo", padding=(12, 8))
        self.device_card.pack(fill="x", pady=(0, 8))
        self.tutorial.register_zone("device", self.device_card)

        self.conn_pill = tk.Label(
            self.device_card.header_right,
            text="Desconectado",
            bg=PALETTE["bg_preview"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9, "bold"),
            padx=8,
            pady=2,
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        self.conn_pill.pack(side="right")

        dev_body = self.device_card.body
        dev_row = tk.Frame(dev_body, bg=PALETTE["bg_card"])
        dev_row.pack(fill="x")

        initial_uri = self.settings.last_scanner_uri or DEFAULT_DEVICES[0]
        initial_devices = list(DEFAULT_DEVICES)
        if initial_uri and initial_uri not in initial_devices:
            initial_devices.insert(0, initial_uri)

        self.device_var = tk.StringVar(value=initial_uri)
        self.device_combo = ttk.Combobox(
            dev_row,
            textvariable=self.device_var,
            values=initial_devices,
        )
        self.device_combo.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_changed)

        self.connect_btn = ttk.Button(
            dev_row,
            text="Conectar",
            style="Soft.TButton",
            command=self.toggle_connection,
            width=12,
        )
        self.connect_btn.pack(side="left", padx=(0, 6))

        self.detect_btn = ttk.Button(
            dev_row,
            text="Detectar",
            style="Soft.TButton",
            command=self.detect_devices,
        )
        self.detect_btn.pack(side="right")

        self.conn_label_var = tk.StringVar(
            value="Sesión bajo demanda: se conecta al escanear y queda abierta entre hojas"
        )
        tk.Label(
            dev_body,
            textvariable=self.conn_label_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
            anchor="w",
        ).pack(fill="x", pady=(5, 0))

        # --- Tarjeta 2: Parámetros de escaneo ---
        self.params_card = HighlightCard(
            left_col, title="Parámetros de escaneo", padding=(12, 8)
        )
        self.params_card.pack(fill="x", pady=(0, 8))
        self.tutorial.register_zone("params", self.params_card)

        create_help_button(
            self.params_card.header_right,
            command=lambda: self.tutorial.open_help("parametros"),
        ).pack(side="right")

        cfg = self.params_card.body
        cfg.columnconfigure(1, weight=1)
        cfg.columnconfigure(3, weight=1)
        pad = {"padx": 6, "pady": 3}

        ttk.Label(cfg, text="Color:").grid(row=0, column=0, sticky="w", **pad)
        self.mode_var = tk.StringVar(value="Color")
        ttk.Combobox(
            cfg,
            textvariable=self.mode_var,
            values=list(MODE_LABEL_TO_KEY.keys()),
            state="readonly",
        ).grid(row=0, column=1, sticky="ew", **pad)

        ttk.Label(cfg, text="DPI:").grid(row=0, column=2, sticky="w", **pad)
        self.dpi_var = tk.StringVar(value="300")
        ttk.Combobox(
            cfg,
            textvariable=self.dpi_var,
            values=RESOLUTIONS,
            state="readonly",
        ).grid(row=0, column=3, sticky="ew", **pad)

        ttk.Label(cfg, text="Tamaño de hoja:").grid(row=1, column=0, sticky="w", **pad)
        self.size_var = tk.StringVar(value="a4")
        size_cb = ttk.Combobox(
            cfg,
            textvariable=self.size_var,
            values=PAPER_SIZES,
            state="readonly",
        )
        size_cb.grid(row=1, column=1, sticky="ew", **pad)
        size_cb.bind("<<ComboboxSelected>>", self._toggle_custom_area)

        ttk.Label(cfg, text="Escala (%):").grid(row=1, column=2, sticky="w", **pad)
        self.resize_var = tk.StringVar(value="100")
        ttk.Spinbox(
            cfg,
            from_=10,
            to=400,
            textvariable=self.resize_var,
            width=7,
        ).grid(row=1, column=3, sticky="w", **pad)

        # Coordenadas personalizadas en mm (ocultas por defecto)
        self.area_frame = tk.Frame(cfg, bg=PALETTE["bg_card"])
        self.area_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.tlx_var = tk.StringVar(value="0")
        self.tly_var = tk.StringVar(value="0")
        self.brx_var = tk.StringVar(value="210")
        self.bry_var = tk.StringVar(value="297")

        for idx, (lbl, var) in enumerate(
            [
                ("X ini (mm):", self.tlx_var),
                ("Y ini (mm):", self.tly_var),
                ("X fin (mm):", self.brx_var),
                ("Y fin (mm):", self.bry_var),
            ]
        ):
            ttk.Label(self.area_frame, text=lbl).grid(
                row=0, column=idx * 2, sticky="w", padx=(4, 2)
            )
            ttk.Entry(self.area_frame, textvariable=var, width=6).grid(
                row=0, column=idx * 2 + 1, padx=(0, 8)
            )
        self.area_frame.grid_remove()

        # Brillo y contraste + rango SANE
        bc_row = tk.Frame(cfg, bg=PALETTE["bg_card"])
        bc_row.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        self.use_bc_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bc_row,
            text="Ajustar brillo y contraste",
            variable=self.use_bc_var,
            command=self._toggle_bc,
        ).pack(side="left", padx=(6, 8))

        ttk.Label(bc_row, text="Brillo:").pack(side="left")
        self.bright_var = tk.StringVar(value="0")
        self.bright_entry = ttk.Entry(
            bc_row, textvariable=self.bright_var, width=5, state="disabled"
        )
        self.bright_entry.pack(side="left", padx=(3, 8))

        ttk.Label(bc_row, text="Contraste:").pack(side="left")
        self.contrast_var = tk.StringVar(value="0")
        self.contrast_entry = ttk.Entry(
            bc_row, textvariable=self.contrast_var, width=5, state="disabled"
        )
        self.contrast_entry.pack(side="left", padx=(3, 8))

        self.bc_range_var = tk.StringVar(value="")
        tk.Label(
            bc_row,
            textvariable=self.bc_range_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
        ).pack(side="left")

        # --- Tarjeta 3: Archivo de salida y acciones ---
        self.actions_card = HighlightCard(
            left_col, title="Archivo de salida", padding=(12, 8)
        )
        self.actions_card.pack(fill="x", pady=(0, 4))
        self.tutorial.register_zone("actions", self.actions_card)

        create_help_button(
            self.actions_card.header_right,
            command=lambda: self.tutorial.open_help("multipagina"),
        ).pack(side="right")

        out_body = self.actions_card.body
        out_grid = tk.Frame(out_body, bg=PALETTE["bg_card"])
        out_grid.pack(fill="x")
        out_grid.columnconfigure(1, weight=1)

        ttk.Label(out_grid, text="Formato:").grid(row=0, column=0, sticky="w", **pad)
        self.format_var = tk.StringVar(value="PDF Multipágina")
        fmt_cb = ttk.Combobox(
            out_grid,
            textvariable=self.format_var,
            values=FORMATS,
            state="readonly",
        )
        fmt_cb.grid(row=0, column=1, sticky="ew", **pad)
        fmt_cb.bind("<<ComboboxSelected>>", self._toggle_multipage_ui)

        self.open_after_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            out_grid, text="Abrir al terminar", variable=self.open_after_var
        ).grid(row=0, column=2, sticky="w", **pad)

        ttk.Label(out_grid, text="Carpeta:").grid(row=1, column=0, sticky="w", **pad)
        default_dir = os.path.expanduser(self.settings.default_output_dir or "~/Documentos")
        if not os.path.isdir(default_dir):
            default_dir = os.path.expanduser("~")
        self.dir_var = tk.StringVar(value=default_dir)
        ttk.Entry(out_grid, textvariable=self.dir_var).grid(
            row=1, column=1, sticky="ew", **pad
        )
        ttk.Button(
            out_grid, text="Elegir...", style="Soft.TButton", command=self.choose_dir
        ).grid(row=1, column=2, sticky="ew", **pad)

        ttk.Label(out_grid, text="Nombre base:").grid(row=2, column=0, sticky="w", **pad)
        self.name_var = tk.StringVar(value="escaneo")
        ttk.Entry(out_grid, textvariable=self.name_var).grid(
            row=2, column=1, sticky="ew", **pad
        )
        ttk.Button(
            out_grid,
            text="Abrir carpeta",
            style="Soft.TButton",
            command=self.open_output_dir,
        ).grid(row=2, column=2, sticky="ew", **pad)

        # Fila de botones de acción de escaneo
        act_row = tk.Frame(out_body, bg=PALETTE["bg_card"])
        act_row.pack(fill="x", pady=(8, 6))

        self.scan_btn = ttk.Button(
            act_row,
            text="Escanear página",
            style="PrimaryScan.TButton",
            command=self.start_scan,
        )
        self.scan_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.save_pdf_btn = ttk.Button(
            act_row,
            text="Guardar PDF (0 págs)",
            style="PrimaryDark.TButton",
            command=self.save_multipage_pdf,
            state="disabled",
        )
        self.save_pdf_btn.pack(side="left", padx=(0, 6))

        self.clear_pdf_btn = ttk.Button(
            act_row,
            text="Limpiar cola",
            style="Soft.TButton",
            command=self.clear_multipage,
            state="disabled",
        )
        self.clear_pdf_btn.pack(side="left", padx=(0, 6))

        self.cancel_btn = ttk.Button(
            act_row,
            text="Cancelar",
            style="Alert.TButton",
            command=self.cancel_scan,
            state="disabled",
        )
        self.cancel_btn.pack(side="left")

        # Barra de progreso + estado + botón colapsable de registro técnico
        prog_row = tk.Frame(out_body, bg=PALETTE["bg_card"])
        prog_row.pack(fill="x", pady=(2, 4))

        self.progress = ttk.Progressbar(
            prog_row, mode="determinate", maximum=100, style="Horizontal.TProgressbar"
        )
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.status_var = tk.StringVar(value="Listo")
        tk.Label(
            prog_row,
            textvariable=self.status_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9, "bold"),
            width=20,
            anchor="e",
        ).pack(side="left", padx=(0, 8))

        self.log_toggle_btn = ttk.Button(
            prog_row,
            text="Mostrar registro técnico",
            style="Soft.TButton",
            command=self.toggle_log_panel,
        )
        self.log_toggle_btn.pack(side="right")

        # Contenedor de registro técnico SANE (oculto por defecto)
        self.log_container = tk.Frame(
            out_body,
            bg=PALETTE["bg_canvas"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        self.log_text = tk.Text(
            self.log_container,
            height=6,
            wrap="word",
            state="disabled",
            bg=PALETTE["bg_canvas"],
            fg=PALETTE["text_primary"],
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            font=(self._mono_font, 9),
        )
        log_scroll = ttk.Scrollbar(
            self.log_container, orient="vertical", command=self.log_text.yview
        )
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

    def _build_scan_preview_panel(self, parent: tk.Frame) -> None:
        """Construye la mesa de vista previa piedra pastel (#EEF2F6) con zoom, rotación y descarte."""
        self.preview_info_var = tk.StringVar(value="Sin vista previa")
        tk.Label(
            parent,
            textvariable=self.preview_info_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
            anchor="center",
        ).pack(fill="x", pady=(0, 4))

        self.preview_box = tk.Frame(
            parent,
            bg=PALETTE["bg_preview"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        self.preview_box.pack(fill="both", expand=True, pady=(0, 6))
        self.preview_box.pack_propagate(False)

        self.preview_canvas = tk.Canvas(
            self.preview_box,
            bg=PALETTE["bg_preview"],
            highlightthickness=0,
            bd=0,
        )
        self.preview_canvas.pack(fill="both", expand=True)
        self.preview_canvas.bind("<ButtonPress-1>", lambda e: self.preview_canvas.scan_mark(e.x, e.y))
        self.preview_canvas.bind("<B1-Motion>", lambda e: self.preview_canvas.scan_dragto(e.x, e.y, gain=1))
        self.preview_canvas.bind("<Double-Button-1>", lambda _e: self.open_scan_zoom_viewer())
        self.preview_canvas.bind("<Control-MouseWheel>", self._on_scan_wheel_zoom)
        self.preview_canvas.bind("<Control-Button-4>", lambda _e: self._step_scan_zoom(0.25))
        self.preview_canvas.bind("<Control-Button-5>", lambda _e: self._step_scan_zoom(-0.25))

        self.preview_label = tk.Label(
            self.preview_canvas,
            text="Escaneá una hoja para\nver la vista previa en papel",
            bg=PALETTE["bg_preview"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 10),
            justify="center",
        )
        self.preview_label.place(relx=0.5, rely=0.5, anchor="center")

        # Controles de zoom de vista previa escaneada
        scan_zoom_row = tk.Frame(parent, bg=PALETTE["bg_card"])
        scan_zoom_row.pack(fill="x", pady=(0, 6))

        self.scan_zoom_out_btn = ttk.Button(
            scan_zoom_row,
            text="-",
            style="Soft.TButton",
            width=3,
            command=lambda: self._step_scan_zoom(-0.25),
            state="disabled",
        )
        self.scan_zoom_out_btn.pack(side="left", padx=(0, 3))

        self.scan_zoom_var = tk.StringVar(value="100%")
        self.scan_zoom_reset_btn = ttk.Button(
            scan_zoom_row,
            textvariable=self.scan_zoom_var,
            style="Soft.TButton",
            width=6,
            command=self._reset_scan_zoom,
            state="disabled",
        )
        self.scan_zoom_reset_btn.pack(side="left", padx=(0, 3))

        self.scan_zoom_in_btn = ttk.Button(
            scan_zoom_row,
            text="+",
            style="Soft.TButton",
            width=3,
            command=lambda: self._step_scan_zoom(0.25),
            state="disabled",
        )
        self.scan_zoom_in_btn.pack(side="left", padx=(0, 6))

        self.scan_zoom_win_btn = ttk.Button(
            scan_zoom_row,
            text="Ampliar",
            style="Soft.TButton",
            command=self.open_scan_zoom_viewer,
            state="disabled",
        )
        self.scan_zoom_win_btn.pack(side="right", fill="x", expand=True)

        rot_row = tk.Frame(parent, bg=PALETTE["bg_card"])
        rot_row.pack(fill="x", pady=(0, 6))

        self.rot_left_btn = ttk.Button(
            rot_row,
            text="Rotar -90°",
            style="Soft.TButton",
            command=lambda: self.rotate_last(90),
            state="disabled",
        )
        self.rot_left_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.rot_right_btn = ttk.Button(
            rot_row,
            text="Rotar +90°",
            style="Soft.TButton",
            command=lambda: self.rotate_last(-90),
            state="disabled",
        )
        self.rot_right_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))

        self.discard_last_btn = ttk.Button(
            parent,
            text="Descartar última página",
            style="Alert.TButton",
            command=self.discard_last_page,
            state="disabled",
        )
        self.discard_last_btn.pack(fill="x")

    def _on_scan_left_canvas_configure(self, event: Any) -> None:
        """Ajusta el ancho del contenido interno al ancho visible del canvas izquierdo."""
        self.scan_left_canvas.itemconfigure(self._scan_left_window, width=event.width)
        self._sync_scan_left_scroll()

    def _sync_scan_left_scroll(self) -> None:
        """Actualiza el área desplazable y muestra la barra vertical solo cuando hace falta."""
        if not hasattr(self, "scan_left_canvas") or not self.scan_left_canvas.winfo_exists():
            return
        bbox = self.scan_left_canvas.bbox("all")
        if not bbox:
            return
        self.scan_left_canvas.configure(scrollregion=bbox)
        content_h = bbox[3] - bbox[1]
        view_h = self.scan_left_canvas.winfo_height()
        if view_h <= 1:
            return
        mapped = self.scan_left_scroll.winfo_ismapped()
        if content_h > view_h + 2 and not mapped:
            self.scan_left_scroll.pack(side="right", fill="y", padx=(4, 0))
        elif content_h <= view_h - 2 and mapped:
            self.scan_left_scroll.pack_forget()
            self.scan_left_canvas.yview_moveto(0.0)

    def _bind_scan_left_wheel(self, active: bool) -> None:
        """Activa o desactiva el desplazamiento con rueda sobre la columna izquierda."""
        if active:
            self.bind_all("<MouseWheel>", self._on_scan_left_wheel, add="+")
            self.bind_all("<Button-4>", self._on_scan_left_wheel, add="+")
            self.bind_all("<Button-5>", self._on_scan_left_wheel, add="+")
        else:
            self.unbind_all("<MouseWheel>")
            self.unbind_all("<Button-4>")
            self.unbind_all("<Button-5>")

    def _on_scan_left_wheel(self, event: Any) -> None:
        """Desplaza la columna izquierda de Escanear salvo cuando el cursor está sobre el log."""
        if self.current_tab != "scan":
            return
        if getattr(event, "widget", None) is self.log_text:
            return
        bbox = self.scan_left_canvas.bbox("all")
        if not bbox or (bbox[3] - bbox[1]) <= self.scan_left_canvas.winfo_height() + 2:
            return
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            self.scan_left_canvas.yview_scroll(-2, "units")
        elif getattr(event, "num", None) == 5 or getattr(event, "delta", 0) < 0:
            self.scan_left_canvas.yview_scroll(2, "units")

    def toggle_log_panel(self) -> None:
        """Muestra u oculta el acordeón del registro técnico SANE y desplaza para hacerlo visible."""
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.log_container.pack(fill="x", pady=(6, 0))
            self.log_toggle_btn.configure(text="Ocultar registro técnico")
            self.update_idletasks()
            self._sync_scan_left_scroll()
            self.scan_left_canvas.yview_moveto(1.0)
        else:
            self.log_container.pack_forget()
            self.log_toggle_btn.configure(text="Mostrar registro técnico")
            self.update_idletasks()
            self._sync_scan_left_scroll()
            self.scan_left_canvas.yview_moveto(0.0)

    # =========================================================================
    # VISTA 2: Imprimir (CUPS directo)
    # =========================================================================

    def _build_print_view(self, parent: tk.Frame) -> None:
        """Construye la vista de impresión directa CUPS con tarjeta de resumen lateral."""
        left_col = tk.Frame(parent, bg=PALETTE["bg_canvas"])
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 10))

        right_col = tk.Frame(parent, bg=PALETTE["bg_canvas"], width=320)
        right_col.pack(side="right", fill="y")
        right_col.pack_propagate(False)

        # --- Tarjeta Principal: Impresión directa (CUPS) ---
        self.print_card = HighlightCard(
            left_col, title="Impresión directa (CUPS)", padding=(14, 12)
        )
        self.print_card.pack(fill="both", expand=True)
        self.tutorial.register_zone("print_cfg", self.print_card)

        create_help_button(
            self.print_card.header_right,
            command=lambda: self.tutorial.open_help("impresion_cups"),
        ).pack(side="right", padx=(8, 0))

        self.printer_state_pill = tk.Label(
            self.print_card.header_right,
            text="Consultando CUPS...",
            bg=PALETTE["bg_preview"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9, "bold"),
            padx=8,
            pady=2,
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        self.printer_state_pill.pack(side="right")

        pbody = self.print_card.body
        pad = {"padx": 6, "pady": 5}

        form = tk.Frame(pbody, bg=PALETTE["bg_card"])
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        # 1. Selector de archivo (PDF / PNG / JPG)
        ttk.Label(form, text="Documento:").grid(row=0, column=0, sticky="w", **pad)
        file_row = tk.Frame(form, bg=PALETTE["bg_card"])
        file_row.grid(row=0, column=1, sticky="ew", **pad)

        self.print_file_var = tk.StringVar(value="")
        file_entry = ttk.Entry(file_row, textvariable=self.print_file_var)
        file_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        file_entry.bind("<FocusOut>", lambda _e: self._on_print_file_changed())

        ttk.Button(
            file_row,
            text="Elegir archivo...",
            style="Soft.TButton",
            command=self.choose_print_file,
        ).pack(side="left", padx=(0, 6))

        ttk.Button(
            file_row,
            text="Último escaneo",
            style="Soft.TButton",
            command=self.use_last_scan_for_print,
        ).pack(side="left")

        # 2. Selector de impresora CUPS
        ttk.Label(form, text="Impresora:").grid(row=1, column=0, sticky="w", **pad)
        prn_row = tk.Frame(form, bg=PALETTE["bg_card"])
        prn_row.grid(row=1, column=1, sticky="ew", **pad)

        self.printer_var = tk.StringVar(value=self.settings.last_printer_name or "")
        self.printer_combo = ttk.Combobox(prn_row, textvariable=self.printer_var)
        self.printer_combo.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.printer_combo.bind("<<ComboboxSelected>>", self._on_printer_selected)

        ttk.Button(
            prn_row,
            text="Actualizar",
            style="Soft.TButton",
            command=self.refresh_printers_async,
        ).pack(side="left")

        # 3. Copias y Páginas
        ttk.Label(form, text="Copias:").grid(row=2, column=0, sticky="w", **pad)
        copies_row = tk.Frame(form, bg=PALETTE["bg_card"])
        copies_row.grid(row=2, column=1, sticky="ew", **pad)

        self.copies_var = tk.StringVar(value="1")
        copies_spin = ttk.Spinbox(
            copies_row,
            from_=1,
            to=99,
            textvariable=self.copies_var,
            width=6,
            command=self._update_print_summary,
        )
        copies_spin.pack(side="left", padx=(0, 18))

        ttk.Label(copies_row, text="Páginas:").pack(side="left", padx=(0, 6))
        self.pages_mode_var = tk.StringVar(value="Todas")
        pages_mode_cb = ttk.Combobox(
            copies_row,
            textvariable=self.pages_mode_var,
            values=["Todas", "Rango personalizado"],
            state="readonly",
            width=19,
        )
        pages_mode_cb.pack(side="left", padx=(0, 6))
        pages_mode_cb.bind(
            "<<ComboboxSelected>>", lambda _e: self._toggle_page_range_entry()
        )

        self.page_range_var = tk.StringVar(value="1-3, 5")
        self.page_range_entry = ttk.Entry(
            copies_row,
            textvariable=self.page_range_var,
            width=12,
            state="disabled",
        )
        self.page_range_entry.pack(side="left")

        # 4. Faz (Simple / Doble faz)
        ttk.Label(form, text="Faz:").grid(row=3, column=0, sticky="w", **pad)
        self.sides_var = tk.StringVar(value="Simple faz")
        sides_cb = ttk.Combobox(
            form,
            textvariable=self.sides_var,
            values=list(SIDES_LABEL_TO_KEY.keys()),
            state="readonly",
        )
        sides_cb.grid(row=3, column=1, sticky="ew", **pad)
        sides_cb.bind("<<ComboboxSelected>>", lambda _e: self._update_print_summary())

        # 5. Páginas por hoja (N-up) y Calidad
        ttk.Label(form, text="Páginas por hoja:").grid(row=4, column=0, sticky="w", **pad)
        nup_row = tk.Frame(form, bg=PALETTE["bg_card"])
        nup_row.grid(row=4, column=1, sticky="ew", **pad)

        self.nup_var = tk.StringVar(value="1")
        nup_cb = ttk.Combobox(
            nup_row,
            textvariable=self.nup_var,
            values=["1", "2", "4"],
            state="readonly",
            width=6,
        )
        nup_cb.pack(side="left", padx=(0, 18))
        nup_cb.bind("<<ComboboxSelected>>", lambda _e: self._update_print_summary())

        ttk.Label(nup_row, text="Calidad:").pack(side="left", padx=(0, 6))
        self.quality_var = tk.StringVar(value="Normal")
        qual_cb = ttk.Combobox(
            nup_row,
            textvariable=self.quality_var,
            values=list(QUALITY_LABEL_TO_KEY.keys()),
            state="readonly",
        )
        qual_cb.pack(side="left", fill="x", expand=True)
        qual_cb.bind("<<ComboboxSelected>>", lambda _e: self._update_print_summary())

        # 6. Ajustar a la hoja
        self.fit_to_page_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            form,
            text="Ajustar a la hoja",
            variable=self.fit_to_page_var,
            command=self._update_print_summary,
        ).grid(row=5, column=1, sticky="w", **pad)

        # Barra de envío a CUPS
        send_bar = tk.Frame(pbody, bg=PALETTE["bg_card"])
        send_bar.pack(fill="x", pady=(16, 6))

        self.print_submit_btn = ttk.Button(
            send_bar,
            text="Imprimir documento",
            style="PrimaryPrint.TButton",
            command=self.start_print_job,
        )
        self.print_submit_btn.pack(side="left", ipadx=12)

        self.print_status_var = tk.StringVar(value="Listo para imprimir")
        tk.Label(
            send_bar,
            textvariable=self.print_status_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9, "bold"),
            anchor="w",
        ).pack(side="left", padx=(14, 0))

        # --- Tarjeta Derecha: Vista previa y resumen del documento ---
        self.print_summary_card = HighlightCard(
            right_col, title="Vista previa del documento", padding=(12, 10)
        )
        self.print_summary_card.pack(fill="both", expand=True)

        sbody = self.print_summary_card.body
        self.print_preview_info_var = tk.StringVar(value="Sin documento seleccionado")
        tk.Label(
            sbody,
            textvariable=self.print_preview_info_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
            anchor="center",
        ).pack(fill="x", pady=(0, 6))

        self.print_preview_box = tk.Frame(
            sbody,
            bg=PALETTE["bg_preview"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        self.print_preview_box.pack(fill="both", expand=True, pady=(0, 6))
        self.print_preview_box.pack_propagate(False)

        self.print_preview_canvas = tk.Canvas(
            self.print_preview_box,
            bg=PALETTE["bg_preview"],
            highlightthickness=0,
            bd=0,
        )
        self.print_preview_canvas.pack(fill="both", expand=True)
        self.print_preview_canvas.bind(
            "<ButtonPress-1>", lambda e: self.print_preview_canvas.scan_mark(e.x, e.y)
        )
        self.print_preview_canvas.bind(
            "<B1-Motion>", lambda e: self.print_preview_canvas.scan_dragto(e.x, e.y, gain=1)
        )
        self.print_preview_canvas.bind(
            "<Double-Button-1>", lambda _e: self.open_print_zoom_viewer()
        )
        self.print_preview_canvas.bind("<Control-MouseWheel>", self._on_print_wheel_zoom)
        self.print_preview_canvas.bind("<Control-Button-4>", lambda _e: self._step_print_zoom(0.25))
        self.print_preview_canvas.bind("<Control-Button-5>", lambda _e: self._step_print_zoom(-0.25))

        self.print_preview_label = tk.Label(
            self.print_preview_canvas,
            text="Seleccioná un PDF, imagen, texto o DOCX\npara ver su vista previa antes de imprimir",
            bg=PALETTE["bg_preview"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 10),
            justify="center",
            wraplength=260,
        )
        self.print_preview_label.place(relx=0.5, rely=0.5, anchor="center")

        # Controles de zoom de vista previa de impresión
        print_zoom_row = tk.Frame(sbody, bg=PALETTE["bg_card"])
        print_zoom_row.pack(fill="x", pady=(0, 6))

        self.print_zoom_out_btn = ttk.Button(
            print_zoom_row,
            text="-",
            style="Soft.TButton",
            width=3,
            command=lambda: self._step_print_zoom(-0.25),
            state="disabled",
        )
        self.print_zoom_out_btn.pack(side="left", padx=(0, 3))

        self.print_zoom_var = tk.StringVar(value="100%")
        self.print_zoom_reset_btn = ttk.Button(
            print_zoom_row,
            textvariable=self.print_zoom_var,
            style="Soft.TButton",
            width=6,
            command=self._reset_print_zoom,
            state="disabled",
        )
        self.print_zoom_reset_btn.pack(side="left", padx=(0, 3))

        self.print_zoom_in_btn = ttk.Button(
            print_zoom_row,
            text="+",
            style="Soft.TButton",
            width=3,
            command=lambda: self._step_print_zoom(0.25),
            state="disabled",
        )
        self.print_zoom_in_btn.pack(side="left", padx=(0, 6))

        self.print_zoom_win_btn = ttk.Button(
            print_zoom_row,
            text="Ampliar",
            style="Soft.TButton",
            command=self.open_print_zoom_viewer,
            state="disabled",
        )
        self.print_zoom_win_btn.pack(side="right", fill="x", expand=True)

        # Navegación de páginas para PDFs y documentos Office multipágina
        nav_row = tk.Frame(sbody, bg=PALETTE["bg_card"])
        nav_row.pack(fill="x", pady=(0, 8))

        self.print_prev_page_btn = ttk.Button(
            nav_row,
            text="Anterior",
            style="Soft.TButton",
            command=lambda: self._step_print_preview_page(-1),
            state="disabled",
            width=9,
        )
        self.print_prev_page_btn.pack(side="left")

        self.print_page_label_var = tk.StringVar(value="Pág. - / -")
        tk.Label(
            nav_row,
            textvariable=self.print_page_label_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9, "bold"),
            anchor="center",
        ).pack(side="left", fill="x", expand=True)

        self.print_next_page_btn = ttk.Button(
            nav_row,
            text="Siguiente",
            style="Soft.TButton",
            command=lambda: self._step_print_preview_page(1),
            state="disabled",
            width=9,
        )
        self.print_next_page_btn.pack(side="right")

        self.print_summary_var = tk.StringVar(value="")
        tk.Label(
            sbody,
            textvariable=self.print_summary_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=("Sans", 9),
            justify="left",
            anchor="w",
        ).pack(fill="x")
        self._update_print_summary()

    def _toggle_page_range_entry(self) -> None:
        """Habilita o deshabilita el campo de rango de páginas."""
        is_range = self.pages_mode_var.get() != "Todas"
        self.page_range_entry.configure(state="normal" if is_range else "disabled")
        self._update_print_summary()

    def choose_print_file(self) -> None:
        """Abre el diálogo para elegir PDF, imágenes, texto plano o documentos Office."""
        initial = self.dir_var.get() if os.path.isdir(self.dir_var.get()) else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            initialdir=initial,
            title="Seleccionar documento para imprimir",
            filetypes=[
                (
                    "Todos los imprimibles",
                    "*.pdf *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp "
                    "*.txt *.md *.csv *.log *.docx *.doc *.odt *.rtf *.xlsx *.ods *.pptx *.odp "
                    "*.PDF *.PNG *.JPG *.JPEG *.TXT *.DOCX *.ODT",
                ),
                ("Archivos PDF", "*.pdf *.PDF"),
                ("Documentos Office (DOCX, ODT, etc.)", "*.docx *.doc *.odt *.rtf *.xlsx *.ods *.pptx *.odp"),
                ("Archivos de texto (TXT, MD, CSV)", "*.txt *.md *.csv *.log *.ini *.cfg *.json *.py"),
                ("Imágenes", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp *.PNG *.JPG *.JPEG"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if path:
            self.print_file_var.set(path)
            self._on_print_file_changed()

    def use_last_scan_for_print(self) -> None:
        """Carga en el módulo de impresión el último archivo exportado o página escaneada."""
        candidate = None
        if self.last_output_file and os.path.isfile(self.last_output_file):
            candidate = self.last_output_file
        elif self.multipage_files and os.path.isfile(self.multipage_files[-1]):
            candidate = self.multipage_files[-1]
        elif self.last_preview_file and os.path.isfile(self.last_preview_file):
            candidate = self.last_preview_file

        if candidate:
            self.print_file_var.set(candidate)
            self._on_print_file_changed()
            self.print_status_var.set(f"Cargado: {os.path.basename(candidate)}")
        else:
            messagebox.showinfo(
                "Sin escaneos recientes",
                "Todavía no hay una hoja escaneada o PDF guardado en esta sesión.",
            )

    def _update_print_page_nav(self) -> None:
        """Actualiza los controles de paginación de la vista previa de impresión."""
        total = max(1, self._print_preview_total_pages)
        page = max(1, min(self._print_preview_page, total))
        self._print_preview_page = page
        if self._print_preview_pdf and total >= 1:
            self.print_page_label_var.set(f"Pág. {page} / {total}")
            self.print_prev_page_btn.configure(
                state="normal" if page > 1 else "disabled"
            )
            self.print_next_page_btn.configure(
                state="normal" if page < total else "disabled"
            )
        else:
            self.print_page_label_var.set("Pág. - / -")
            self.print_prev_page_btn.configure(state="disabled")
            self.print_next_page_btn.configure(state="disabled")

    def _set_print_zoom_controls_enabled(self, enabled: bool) -> None:
        st = "normal" if enabled else "disabled"
        for btn in (
            self.print_zoom_out_btn,
            self.print_zoom_reset_btn,
            self.print_zoom_in_btn,
            self.print_zoom_win_btn,
        ):
            btn.configure(state=st)

    def _on_print_wheel_zoom(self, event: Any) -> None:
        self._step_print_zoom(0.25 if getattr(event, "delta", 0) > 0 else -0.25)

    def _step_print_zoom(self, delta: float) -> None:
        path = self.print_file_var.get().strip()
        if not path or not os.path.isfile(path):
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in TEXT_PRINT_EXTS:
            self._print_text_font_size = max(7, min(16, self._print_text_font_size + (1 if delta > 0 else -1)))
            self.print_zoom_var.set(f"{int(round(self._print_text_font_size / 8 * 100))}%")
            self.print_preview_label.configure(font=(self._mono_font, self._print_text_font_size))
            return
        new_zoom = max(1.0, min(3.0, round(self._print_zoom + delta, 2)))
        if new_zoom == self._print_zoom:
            return
        self._print_zoom = new_zoom
        self.print_zoom_var.set(f"{int(round(self._print_zoom * 100))}%")
        self._reload_print_preview_at_zoom()

    def _reset_print_zoom(self) -> None:
        self._print_zoom = 1.0
        self._print_text_font_size = 8
        self.print_zoom_var.set("100%")
        path = self.print_file_var.get().strip()
        if path and os.path.isfile(path) and os.path.splitext(path)[1].lower() in TEXT_PRINT_EXTS:
            self.print_preview_label.configure(font=(self._mono_font, self._print_text_font_size))
            return
        self._reload_print_preview_at_zoom()

    def _reload_print_preview_at_zoom(self) -> None:
        path = self.print_file_var.get().strip()
        if not path or not os.path.isfile(path):
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in IMAGE_PRINT_EXTS:
            threading.Thread(
                target=self._worker_print_preview_image,
                args=(path, self._print_zoom),
                daemon=True,
            ).start()
        elif self._print_preview_pdf and os.path.isfile(self._print_preview_pdf):
            threading.Thread(
                target=self._worker_print_preview_pdf,
                args=(path, self._print_preview_pdf, self._print_preview_page, self._print_zoom),
                daemon=True,
            ).start()

    def open_print_zoom_viewer(self) -> None:
        """Abre una ventana ampliada con zoom libre para el documento a imprimir."""
        path = self.print_file_var.get().strip()
        if not path or not os.path.isfile(path):
            return
        if self._zoom_viewer is not None and self._zoom_viewer.winfo_exists():
            self._zoom_viewer._close()
        ext = os.path.splitext(path)[1].lower()
        title = f"Vista previa - {os.path.basename(path)}"
        if ext in IMAGE_PRINT_EXTS:
            self._zoom_viewer = ZoomViewerWindow(self, title=title, image_path=path, temp_dir=self.temp_dir)
        elif self._print_preview_pdf and os.path.isfile(self._print_preview_pdf):
            self._zoom_viewer = ZoomViewerWindow(
                self,
                title=f"{title} (Pág. {self._print_preview_page})",
                pdf_path=self._print_preview_pdf,
                pdf_page=self._print_preview_page,
                temp_dir=self.temp_dir,
            )
        elif ext in TEXT_PRINT_EXTS:
            try:
                content = Path(path).read_text(encoding="utf-8", errors="replace")[:120000]
            except OSError:
                content = ""
            self._zoom_viewer = ZoomViewerWindow(self, title=title, text_content=content)

    def _step_print_preview_page(self, delta: int) -> None:
        """Avanza o retrocede la página renderizada en la vista previa de impresión."""
        if not self._print_preview_pdf or not os.path.isfile(self._print_preview_pdf):
            return
        new_page = max(1, min(self._print_preview_total_pages, self._print_preview_page + delta))
        if new_page == self._print_preview_page:
            return
        self._print_preview_page = new_page
        self._update_print_page_nav()
        self.print_preview_info_var.set(f"Renderizando página {new_page}...")
        threading.Thread(
            target=self._worker_print_preview_pdf,
            args=(
                self._print_preview_source or self._print_preview_pdf,
                self._print_preview_pdf,
                new_page,
                self._print_zoom,
            ),
            daemon=True,
        ).start()

    def _on_print_file_changed(self) -> None:
        """Actualiza la vista previa visual o textual del documento elegido para imprimir."""
        path = self.print_file_var.get().strip()
        self._update_print_summary()
        self._print_preview_source = path or None
        self._print_preview_pdf = None
        self._print_preview_page = 1
        self._print_preview_total_pages = 1
        self._print_zoom = 1.0
        self._print_text_font_size = 8
        self.print_zoom_var.set("100%")
        self._update_print_page_nav()
        self.print_preview_canvas.delete("all")
        self.print_preview_label.place(relx=0.5, rely=0.5, anchor="center")

        if not path or not os.path.isfile(path):
            self.print_preview_photo = None
            self._set_print_zoom_controls_enabled(False)
            self.print_preview_info_var.set("Sin documento seleccionado")
            self.print_preview_label.configure(
                image="",
                text="Seleccioná un PDF, imagen, texto o DOCX\npara ver su vista previa antes de imprimir",
                justify="center",
                anchor="center",
                font=("Sans", 10),
            )
            return

        ext = os.path.splitext(path)[1].lower()
        name = os.path.basename(path)
        size_kb = max(1, os.path.getsize(path) // 1024)

        if ext in IMAGE_PRINT_EXTS:
            self.print_preview_info_var.set(f"{name} ({size_kb} KB)")
            threading.Thread(
                target=self._worker_print_preview_image, args=(path,), daemon=True
            ).start()
        elif ext == ".pdf":
            self._print_preview_pdf = path
            self.print_preview_info_var.set(f"Generando vista previa de {name}...")
            self.print_preview_photo = None
            self.print_preview_label.configure(
                image="",
                text=f"Cargando vista previa PDF...\n\n{name}\n({size_kb} KB)",
                justify="center",
                anchor="center",
                font=("Sans", 10),
            )
            threading.Thread(
                target=self._worker_print_preview_pdf,
                args=(path, path, 1),
                daemon=True,
            ).start()
        elif ext in TEXT_PRINT_EXTS:
            self._show_text_print_preview(path, size_kb)
        elif ext in OFFICE_PRINT_EXTS:
            self.print_preview_info_var.set(f"Convirtiendo {name} para vista previa...")
            self.print_preview_photo = None
            self.print_preview_label.configure(
                image="",
                text=f"Preparando documento Office...\n\n{name}\n({size_kb} KB)",
                justify="center",
                anchor="center",
                font=("Sans", 10),
            )
            threading.Thread(
                target=self._worker_print_preview_office, args=(path,), daemon=True
            ).start()
        else:
            self.print_preview_photo = None
            self.print_preview_info_var.set(f"{name} ({size_kb} KB)")
            self.print_preview_label.configure(
                image="",
                text=f"Archivo listo para CUPS\n\n{name}\nTamaño: {size_kb} KB",
                justify="center",
                anchor="center",
                font=("Sans", 10),
            )

    def _show_text_print_preview(self, path: str, size_kb: int) -> None:
        """Muestra un extracto limpio de las primeras líneas de un archivo de texto plano."""
        name = os.path.basename(path)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                raw = fh.read(3000)
            lines = raw.splitlines()
            preview_lines = [ln[:38] + ("..." if len(ln) > 38 else "") for ln in lines[:18]]
            snippet = "\n".join(preview_lines) if preview_lines else "(Archivo vacío)"
            if len(lines) > 18 or len(raw) >= 3000:
                snippet += "\n..."
            self.print_preview_photo = None
            self._set_print_zoom_controls_enabled(True)
            self.print_preview_info_var.set(f"{name} ({size_kb} KB - texto plano)")
            self.print_preview_label.configure(
                image="",
                text=snippet,
                justify="left",
                anchor="nw",
                font=(self._mono_font, 8),
            )
        except Exception as err:
            self.print_preview_photo = None
            self.print_preview_info_var.set(f"{name} ({size_kb} KB)")
            self.print_preview_label.configure(
                image="",
                text=f"No se pudo leer vista previa:\n{err}",
                justify="center",
                anchor="center",
                font=("Sans", 9),
            )

    def _worker_print_preview_image(self, path: str, zoom: float = 1.0) -> None:
        """Genera en segundo plano la miniatura para una imagen seleccionada en Imprimir."""
        thumb = None
        try:
            max_w = int(260 * max(1.0, zoom))
            max_h = int(320 * max(1.0, zoom))
            with Image.open(path) as im:
                orig_size = im.size
                thumb = im.copy()
            thumb.thumbnail((max_w, max_h), RESAMPLE_BILINEAR)
            buf = io.BytesIO()
            try:
                thumb.save(buf, format="PNG")
                b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            finally:
                buf.close()
            caption = f"{os.path.basename(path)} ({orig_size[0]} x {orig_size[1]} px)"
            self.msg_queue.put(("print_preview_ready", path, None, b64, caption, 1, 1))
        except Exception as err:
            self.msg_queue.put(("print_preview_fallback", path, f"No se pudo previsualizar imagen: {err}"))
        finally:
            if thumb is not None:
                thumb.close()

    def _worker_print_preview_pdf(
        self, source_path: str, pdf_path: str, page: int, zoom: float = 1.0
    ) -> None:
        """Renderiza una página de PDF en segundo plano vía pdftoppm o Ghostscript."""
        total = _get_pdf_page_count(pdf_path) or 1
        page = max(1, min(page, total))
        z = max(1.0, zoom)
        out_prefix = os.path.join(self.temp_dir, f"print_prev_{os.getpid()}_{page}_{int(z*100)}")
        png_path = _render_pdf_page_png(pdf_path, page, out_prefix, max_px=int(340 * z))
        if not png_path:
            size_kb = max(1, os.path.getsize(pdf_path) // 1024)
            msg = (
                f"Documento PDF listo\n\n{os.path.basename(source_path)}\n"
                f"Tamaño: {size_kb} KB  |  Páginas: {total}\n\n"
                f"(Instalá 'poppler-utils' para ver miniaturas PDF)"
            )
            self.msg_queue.put(("print_preview_fallback", source_path, msg))
            return

        thumb = None
        try:
            with Image.open(png_path) as im:
                thumb = im.copy()
            thumb.thumbnail((int(260 * z), int(320 * z)), RESAMPLE_BILINEAR)
            buf = io.BytesIO()
            try:
                thumb.save(buf, format="PNG")
                b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            finally:
                buf.close()
            size_kb = max(1, os.path.getsize(source_path) // 1024)
            caption = f"{os.path.basename(source_path)} ({size_kb} KB)"
            self.msg_queue.put(("print_preview_ready", source_path, pdf_path, b64, caption, page, total))
        except Exception as err:
            self.msg_queue.put(("print_preview_fallback", source_path, f"Error de vista previa: {err}"))
        finally:
            if thumb is not None:
                thumb.close()
            try:
                os.remove(png_path)
            except OSError:
                pass

    def _worker_print_preview_office(self, source_path: str) -> None:
        """Convierte un documento Office a PDF temporal y renderiza su primera página."""
        conv_dir = os.path.join(self.temp_dir, "office_preview")
        try:
            pdf_path = _convert_office_to_pdf(source_path, conv_dir)
        except Exception as err:
            size_kb = max(1, os.path.getsize(source_path) // 1024)
            msg = f"{os.path.basename(source_path)} ({size_kb} KB)\n\n{err}"
            self.msg_queue.put(("print_preview_fallback", source_path, msg))
            return
        self._worker_print_preview_pdf(source_path, pdf_path, 1)

    def _update_print_summary(self) -> None:
        """Refresca el resumen textual de los ajustes activos de impresión."""
        if not hasattr(self, "print_summary_var"):
            return
        prn = self.printer_var.get().strip() or "(sin impresora seleccionada)"
        pages = (
            "Todas"
            if self.pages_mode_var.get() == "Todas"
            else (self.page_range_var.get().strip() or "Todas")
        )
        fit = "Sí" if self.fit_to_page_var.get() else "No"
        lines = [
            f"Impresora: {prn}",
            f"Copias: {self.copies_var.get()}   |   Páginas: {pages}",
            f"Faz: {self.sides_var.get()}",
            f"Páginas por hoja: {self.nup_var.get()}   |   Ajustar: {fit}",
            f"Calidad: {self.quality_var.get()}",
        ]
        self.print_summary_var.set("\n".join(lines))

    def refresh_printers_async(self) -> None:
        """Consulta las impresoras de CUPS en segundo plano."""
        threading.Thread(target=self._worker_list_printers, daemon=True).start()

    def _worker_list_printers(self) -> None:
        try:
            printers = self.cups_service.list_printers()
            self.msg_queue.put(("printers_loaded", printers, None))
        except Exception as err:
            self.msg_queue.put(("printers_loaded", [], str(err)))

    def _on_printers_loaded(
        self, printers: list[dict[str, Any]], err: str | None
    ) -> None:
        """Actualiza los selectores de impresora en Imprimir y Herramientas."""
        self._printers_cache = printers
        names = [p["name"] for p in printers if p.get("name")]

        self.printer_combo["values"] = names
        self.rescue_printer_combo["values"] = names

        current = self.printer_var.get().strip()
        if names and current not in names:
            defaults = [p["name"] for p in printers if p.get("is_default")]
            chosen = defaults[0] if defaults else names[0]
            self.printer_var.set(chosen)

        if names and self.rescue_printer_var.get().strip() not in names:
            self.rescue_printer_var.set(self.printer_var.get().strip() or names[0])

        self._on_printer_selected()
        if err and not names:
            self.printer_state_pill.configure(
                text="CUPS sin impresoras",
                bg=PALETTE["bg_preview"],
                fg=PALETTE["text_secondary"],
                highlightbackground=PALETTE["border_subtle"],
            )

    def _on_printer_selected(self, _event: Any = None) -> None:
        """Actualiza la píldora de estado según la impresora CUPS elegida."""
        selected = self.printer_var.get().strip()
        if selected and hasattr(self, "rescue_printer_var"):
            if not self.rescue_printer_var.get().strip():
                self.rescue_printer_var.set(selected)
        info = next(
            (p for p in self._printers_cache if p.get("name") == selected), None
        )
        if info is None:
            if selected:
                self.printer_state_pill.configure(
                    text="Seleccionada",
                    bg=PALETTE["bg_preview"],
                    fg=PALETTE["text_secondary"],
                    highlightbackground=PALETTE["border_subtle"],
                )
            else:
                self.printer_state_pill.configure(
                    text="Sin impresoras",
                    bg=PALETTE["bg_preview"],
                    fg=PALETTE["text_secondary"],
                    highlightbackground=PALETTE["border_subtle"],
                )
        else:
            state = info.get("state", 3)
            label = info.get("state_label", "Lista")
            if state == 5:
                self.printer_state_pill.configure(
                    text=label,
                    bg=PALETTE["alert_bg"],
                    fg=PALETTE["alert_fg"],
                    highlightbackground=PALETTE["alert_border"],
                )
            else:
                self.printer_state_pill.configure(
                    text=label,
                    bg=PALETTE["ok_bg"],
                    fg=PALETTE["ok_fg"],
                    highlightbackground=PALETTE["ok_border"],
                )
        self._update_print_summary()

    def start_print_job(self) -> None:
        """Valida los parámetros y envía el documento a CUPS en un hilo secundario."""
        if self.print_busy:
            return
        filepath = self.print_file_var.get().strip()
        if not filepath or not os.path.isfile(filepath):
            messagebox.showwarning(
                "Documento requerido",
                "Seleccioná un archivo PDF, imagen, texto o documento Office existente para imprimir.",
            )
            return

        printer = self.printer_var.get().strip()
        if not printer:
            messagebox.showwarning(
                "Impresora requerida",
                "Seleccioná una impresora CUPS o pulsá 'Actualizar'.",
            )
            return

        try:
            copies = max(1, min(99, int(self.copies_var.get().strip())))
        except ValueError:
            copies = 1

        page_ranges = ""
        if self.pages_mode_var.get() != "Todas":
            page_ranges = self.page_range_var.get().strip().replace(" ", "")
            if page_ranges and not re.match(r"^\d+(-\d+)?(,\d+(-\d+)?)*$", page_ranges):
                messagebox.showwarning(
                    "Rango inválido",
                    "Ingresá un rango válido de páginas (por ejemplo: 1-3, 5).",
                )
                return

        options = {
            "copies": copies,
            "page_ranges": page_ranges,
            "sides": SIDES_LABEL_TO_KEY.get(self.sides_var.get(), "one-sided"),
            "number_up": int(self.nup_var.get() or "1"),
            "print_quality": QUALITY_LABEL_TO_KEY.get(self.quality_var.get(), 4),
            "fit_to_page": bool(self.fit_to_page_var.get()),
        }

        self.settings.last_printer_name = printer
        self.settings.save()

        self.print_busy = True
        self.print_submit_btn.configure(state="disabled")
        self.print_status_var.set("Enviando documento a CUPS...")

        title = f"Printia - {os.path.basename(filepath)}"
        threading.Thread(
            target=self._worker_print_file,
            args=(printer, filepath, title, options),
            daemon=True,
        ).start()

    def _worker_print_file(
        self, printer: str, filepath: str, title: str, options: dict[str, Any]
    ) -> None:
        temp_converted_pdf: str | None = None
        try:
            target_path = filepath
            ext = os.path.splitext(filepath)[1].lower()
            if ext in OFFICE_PRINT_EXTS:
                if (
                    self._print_preview_source == filepath
                    and self._print_preview_pdf
                    and os.path.isfile(self._print_preview_pdf)
                ):
                    target_path = self._print_preview_pdf
                else:
                    conv_dir = os.path.join(self.temp_dir, "office_print")
                    temp_converted_pdf = _convert_office_to_pdf(filepath, conv_dir)
                    target_path = temp_converted_pdf

            job_id = self.cups_service.print_file(
                printer=printer, filepath=target_path, title=title, options=options
            )
            self.msg_queue.put(("print_done", True, job_id, printer, None))
        except Exception as err:
            self.msg_queue.put(("print_done", False, 0, printer, str(err)))
        finally:
            if temp_converted_pdf and os.path.isfile(temp_converted_pdf):
                try:
                    os.remove(temp_converted_pdf)
                except OSError:
                    pass

    def _on_print_done(
        self, ok: bool, job_id: int, printer: str, err: str | None
    ) -> None:
        self.print_busy = False
        self.print_submit_btn.configure(state="normal")
        if ok:
            msg = (
                f"Trabajo enviado a {printer} (ID {job_id})"
                if job_id
                else f"Trabajo enviado a {printer}"
            )
            self.print_status_var.set(msg)
            self._append_log(f">> CUPS: {msg}")
            self.refresh_jobs_async()
        else:
            self.print_status_var.set("No se pudo enviar el trabajo")
            self._append_log(f">> Error CUPS: {err}")
            messagebox.showerror(
                "Error de impresión CUPS",
                f"No se pudo imprimir en '{printer}'.\n{err}",
            )

    # =========================================================================
    # VISTA 3: Herramientas (Cola y rescate CUPS + Modo DNI y PDF)
    # =========================================================================

    def _build_tools_view(self, parent: tk.Frame) -> None:
        """Construye las dos tarjetas principales de Herramientas en dos columnas."""
        parent.columnconfigure(0, weight=3)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(0, weight=1)

        # --- Columna Izquierda: Cola de impresión y rescate CUPS ---
        self.cups_rescue_card = HighlightCard(
            parent, title="Cola de impresión y rescate CUPS", padding=(12, 10)
        )
        self.cups_rescue_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.tutorial.register_zone("cups_rescue", self.cups_rescue_card)

        create_help_button(
            self.cups_rescue_card.header_right,
            command=lambda: self.tutorial.open_help("cola_cups"),
        ).pack(side="right")

        cbody = self.cups_rescue_card.body

        top_bar = tk.Frame(cbody, bg=PALETTE["bg_card"])
        top_bar.pack(fill="x", pady=(0, 8))

        ttk.Label(top_bar, text="Impresora:").pack(side="left", padx=(0, 6))
        self.rescue_printer_var = tk.StringVar(
            value=self.settings.last_printer_name or ""
        )
        self.rescue_printer_combo = ttk.Combobox(
            top_bar, textvariable=self.rescue_printer_var
        )
        self.rescue_printer_combo.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ttk.Button(
            top_bar,
            text="Actualizar cola",
            style="Soft.TButton",
            command=self.refresh_jobs_async,
        ).pack(side="left")

        # Tabla Treeview HiDPI de trabajos activos
        tree_box = tk.Frame(cbody, bg=PALETTE["bg_card"])
        tree_box.pack(fill="both", expand=True, pady=(0, 8))

        cols = ("id", "printer", "title", "state", "size")
        self.jobs_tree = ttk.Treeview(
            tree_box, columns=cols, show="headings", height=6, selectmode="browse"
        )
        self.jobs_tree.heading("id", text="ID")
        self.jobs_tree.heading("printer", text="Impresora")
        self.jobs_tree.heading("title", text="Documento")
        self.jobs_tree.heading("state", text="Estado")
        self.jobs_tree.heading("size", text="KB")

        self.jobs_tree.column("id", width=54, anchor="center", stretch=False)
        self.jobs_tree.column("printer", width=130, anchor="w")
        self.jobs_tree.column("title", width=170, anchor="w")
        self.jobs_tree.column("state", width=105, anchor="center", stretch=False)
        self.jobs_tree.column("size", width=58, anchor="e", stretch=False)

        tree_scroll = ttk.Scrollbar(
            tree_box, orient="vertical", command=self.jobs_tree.yview
        )
        self.jobs_tree.configure(yscrollcommand=tree_scroll.set)
        self.jobs_tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")

        # Acciones sobre cola y rescate
        q_actions = tk.Frame(cbody, bg=PALETTE["bg_card"])
        q_actions.pack(fill="x", pady=(0, 6))

        self.cancel_job_btn = ttk.Button(
            q_actions,
            text="Cancelar seleccionado",
            style="Soft.TButton",
            command=self.cancel_selected_job,
        )
        self.cancel_job_btn.pack(side="left", padx=(0, 6))

        self.rescue_btn = ttk.Button(
            q_actions,
            text="Destrabar impresora",
            style="Alert.TButton",
            command=self.rescue_selected_printer,
        )
        self.rescue_btn.pack(side="left")

        maint_row = tk.Frame(cbody, bg=PALETTE["bg_card"])
        maint_row.pack(fill="x", pady=(2, 4))

        self.cmyk_btn = ttk.Button(
            maint_row,
            text="Generar hoja de mantenimiento CMYK",
            style="PrimaryTools.TButton",
            command=self.create_cmyk_sheet,
        )
        self.cmyk_btn.pack(side="left", fill="x", expand=True)

        self.tools_cups_status_var = tk.StringVar(
            value="Cola lista. Usá 'Destrabar impresora' si un trabajo bloquea CUPS."
        )
        tk.Label(
            cbody,
            textvariable=self.tools_cups_status_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
            anchor="w",
            wraplength=480,
            justify="left",
        ).pack(fill="x", pady=(4, 0))

        # --- Columna Derecha: Modo DNI y herramientas PDF ---
        self.doc_tools_card = HighlightCard(
            parent, title="Modo DNI y herramientas PDF", padding=(12, 10)
        )
        self.doc_tools_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.tutorial.register_zone("doc_tools", self.doc_tools_card)

        create_help_button(
            self.doc_tools_card.header_right,
            command=lambda: self.tutorial.open_help("herramientas_doc"),
        ).pack(side="right")

        dbody = self.doc_tools_card.body

        # Sub-bloque 1: Modo DNI en hoja A4
        tk.Label(
            dbody,
            text="Modo DNI o credencial en hoja A4",
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=("Sans", 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        dni_grid = tk.Frame(dbody, bg=PALETTE["bg_card"])
        dni_grid.pack(fill="x")
        dni_grid.columnconfigure(1, weight=1)

        ttk.Label(dni_grid, text="Frente:").grid(
            row=0, column=0, sticky="w", padx=(0, 6), pady=3
        )
        self.dni_front_var = tk.StringVar(value="")
        ttk.Entry(dni_grid, textvariable=self.dni_front_var).grid(
            row=0, column=1, sticky="ew", pady=3
        )
        ttk.Button(
            dni_grid,
            text="Elegir...",
            style="Soft.TButton",
            command=lambda: self._choose_image_into(self.dni_front_var, "Elegir frente del DNI"),
        ).grid(row=0, column=2, padx=(6, 0), pady=3)

        ttk.Label(dni_grid, text="Dorso:").grid(
            row=1, column=0, sticky="w", padx=(0, 6), pady=3
        )
        self.dni_back_var = tk.StringVar(value="")
        ttk.Entry(dni_grid, textvariable=self.dni_back_var).grid(
            row=1, column=1, sticky="ew", pady=3
        )
        ttk.Button(
            dni_grid,
            text="Elegir...",
            style="Soft.TButton",
            command=lambda: self._choose_image_into(self.dni_back_var, "Elegir dorso del DNI"),
        ).grid(row=1, column=2, padx=(6, 0), pady=3)

        dni_btns = tk.Frame(dbody, bg=PALETTE["bg_card"])
        dni_btns.pack(fill="x", pady=(6, 10))

        ttk.Button(
            dni_btns,
            text="Tomar últimas 2 escaneadas",
            style="Soft.TButton",
            command=self.fill_dni_from_scanned,
        ).pack(side="left", padx=(0, 6))

        self.dni_create_btn = ttk.Button(
            dni_btns,
            text="Crear PDF DNI en hoja A4",
            style="PrimaryTools.TButton",
            command=self.create_dni_pdf,
        )
        self.dni_create_btn.pack(side="left", fill="x", expand=True)

        ttk.Separator(dbody, orient="horizontal").pack(fill="x", pady=(4, 10))

        # Sub-bloque 2: Unir imágenes o PDFs
        tk.Label(
            dbody,
            text="Unir documentos en un único PDF",
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=("Sans", 10, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        merge_list_box = tk.Frame(
            dbody,
            bg=PALETTE["bg_canvas"],
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
        )
        merge_list_box.pack(fill="both", expand=True, pady=(0, 6))

        self.merge_files: list[str] = []
        self.merge_listbox = tk.Listbox(
            merge_list_box,
            height=4,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            selectbackground=PALETTE["print_bg"],
            selectforeground=PALETTE["text_primary"],
            relief="flat",
            bd=0,
            highlightthickness=0,
        )
        merge_scroll = ttk.Scrollbar(
            merge_list_box, orient="vertical", command=self.merge_listbox.yview
        )
        self.merge_listbox.configure(yscrollcommand=merge_scroll.set)
        self.merge_listbox.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        merge_scroll.pack(side="right", fill="y")

        merge_top_btns = tk.Frame(dbody, bg=PALETTE["bg_card"])
        merge_top_btns.pack(fill="x", pady=(0, 6))

        ttk.Button(
            merge_top_btns,
            text="Agregar archivos...",
            style="Soft.TButton",
            command=self.add_files_to_merge,
        ).pack(side="left", padx=(0, 6))

        ttk.Button(
            merge_top_btns,
            text="Limpiar lista",
            style="Soft.TButton",
            command=self.clear_merge_list,
        ).pack(side="left")

        self.merge_btn = ttk.Button(
            dbody,
            text="Unir imágenes o PDFs en un PDF",
            style="PrimaryTools.TButton",
            command=self.run_merge_documents,
        )
        self.merge_btn.pack(fill="x", pady=(0, 6))

        self.tools_doc_status_var = tk.StringVar(
            value="Los PDFs generados se guardan en la carpeta de salida activa."
        )
        tk.Label(
            dbody,
            textvariable=self.tools_doc_status_var,
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=("Sans", 9),
            anchor="w",
            wraplength=360,
            justify="left",
        ).pack(fill="x")

    # --- Acciones de Cola y Rescate CUPS ---

    def refresh_jobs_async(self) -> None:
        """Consulta en segundo plano los trabajos activos en CUPS."""
        threading.Thread(target=self._worker_list_jobs, daemon=True).start()

    def _worker_list_jobs(self) -> None:
        try:
            jobs = self.cups_service.list_jobs()
            self.msg_queue.put(("jobs_loaded", jobs, None))
        except Exception as err:
            self.msg_queue.put(("jobs_loaded", [], str(err)))

    def _on_jobs_loaded(
        self, jobs: list[dict[str, Any]], err: str | None
    ) -> None:
        for item in self.jobs_tree.get_children():
            self.jobs_tree.delete(item)
        for job in jobs:
            jid = job.get("id", "")
            self.jobs_tree.insert(
                "",
                "end",
                iid=str(jid),
                values=(
                    jid,
                    job.get("printer", ""),
                    job.get("title", ""),
                    job.get("state_label", ""),
                    job.get("size_kb", 0),
                ),
            )
        if err:
            self.tools_cups_status_var.set(f"No se pudo consultar la cola CUPS: {err}")
        else:
            self.tools_cups_status_var.set(
                f"Trabajos activos en cola: {len(jobs)}"
                if jobs
                else "No hay trabajos pendientes en la cola de impresión."
            )

    def cancel_selected_job(self) -> None:
        """Cancela el trabajo seleccionado en el Treeview de CUPS."""
        sel = self.jobs_tree.selection()
        if not sel:
            messagebox.showinfo(
                "Seleccionar trabajo",
                "Elegí primero un trabajo activo en la tabla para cancelarlo.",
            )
            return
        try:
            job_id = int(sel[0])
        except ValueError:
            values = self.jobs_tree.item(sel[0], "values")
            job_id = int(values[0])

        self.tools_cups_status_var.set(f"Cancelando trabajo {job_id}...")
        threading.Thread(
            target=self._worker_cancel_job, args=(job_id,), daemon=True
        ).start()

    def _worker_cancel_job(self, job_id: int) -> None:
        try:
            self.cups_service.cancel_job(job_id)
            self.msg_queue.put(("job_cancelled", True, job_id, None))
        except Exception as err:
            self.msg_queue.put(("job_cancelled", False, job_id, str(err)))

    def rescue_selected_printer(self) -> None:
        """Purga trabajos trabados y reactiva la impresora seleccionada."""
        printer = self.rescue_printer_var.get().strip() or self.printer_var.get().strip()
        if not printer:
            messagebox.showwarning(
                "Impresora requerida",
                "Seleccioná o escribí el nombre de la impresora CUPS a destrabar.",
            )
            return
        self.tools_cups_status_var.set(f"Destrabando '{printer}'...")
        threading.Thread(
            target=self._worker_rescue_printer, args=(printer,), daemon=True
        ).start()

    def _worker_rescue_printer(self, printer: str) -> None:
        try:
            summary = self.cups_service.rescue_printer(printer)
            self.msg_queue.put(("printer_rescued", True, summary))
        except Exception as err:
            self.msg_queue.put(("printer_rescued", False, str(err)))

    def create_cmyk_sheet(self) -> None:
        """Genera la hoja A4 de mantenimiento CMYK en segundo plano."""
        if self.tools_busy:
            return
        folder = self.dir_var.get().strip() or os.path.expanduser("~")
        out_pdf = self._next_filename(folder, "mantenimiento_cmyk", "pdf")
        self.tools_busy = True
        self.cmyk_btn.configure(state="disabled")
        self.tools_cups_status_var.set("Generando hoja de mantenimiento CMYK...")
        threading.Thread(
            target=self._worker_cmyk_sheet, args=(out_pdf,), daemon=True
        ).start()

    def _worker_cmyk_sheet(self, out_pdf: str) -> None:
        try:
            generate_cmyk_maintenance_pdf(out_pdf)
            self.msg_queue.put(("tool_pdf_done", "cmyk", True, out_pdf, None))
        except Exception as err:
            self.msg_queue.put(("tool_pdf_done", "cmyk", False, out_pdf, str(err)))

    # --- Acciones de Modo DNI y Herramientas PDF ---

    def _choose_image_into(self, target_var: tk.StringVar, title: str) -> None:
        initial = self.dir_var.get() if os.path.isdir(self.dir_var.get()) else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            initialdir=initial,
            title=title,
            filetypes=[
                ("Imágenes", "*.png *.jpg *.jpeg *.PNG *.JPG *.JPEG"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if path:
            target_var.set(path)

    def fill_dni_from_scanned(self) -> None:
        """Completa Frente y Dorso con las últimas 2 páginas escaneadas en cola."""
        if len(self.multipage_files) < 2:
            messagebox.showinfo(
                "Se necesitan 2 páginas",
                "Escaneá primero el frente y el dorso en la cola multipágina (al menos 2 hojas) "
                "o elegí los archivos manualmente.",
            )
            return
        front, back = self.multipage_files[-2], self.multipage_files[-1]
        self.dni_front_var.set(front)
        self.dni_back_var.set(back)
        self.tools_doc_status_var.set(
            f"Cargadas las últimas 2 páginas escaneadas ({os.path.basename(front)} y {os.path.basename(back)})."
        )

    def create_dni_pdf(self) -> None:
        """Compone frente y dorso centrados en una hoja A4 lista para imprimir."""
        if self.tools_busy:
            return
        front = self.dni_front_var.get().strip()
        back = self.dni_back_var.get().strip()
        if (not front or not back) and len(self.multipage_files) >= 2:
            front, back = self.multipage_files[-2], self.multipage_files[-1]
            self.dni_front_var.set(front)
            self.dni_back_var.set(back)

        if not front or not os.path.isfile(front) or not back or not os.path.isfile(back):
            messagebox.showwarning(
                "Faltan imágenes",
                "Seleccioná las imágenes de Frente y Dorso (o escaneá 2 páginas en la cola).",
            )
            return

        folder = self.dir_var.get().strip() or os.path.expanduser("~")
        out_pdf = self._next_filename(folder, "dni_a4", "pdf")
        self.tools_busy = True
        self.dni_create_btn.configure(state="disabled")
        self.tools_doc_status_var.set("Generando PDF DNI en hoja A4...")
        threading.Thread(
            target=self._worker_dni_pdf, args=(front, back, out_pdf), daemon=True
        ).start()

    def _worker_dni_pdf(self, front: str, back: str, out_pdf: str) -> None:
        try:
            compose_id_card_a4(front, back, out_pdf)
            self.msg_queue.put(("tool_pdf_done", "dni", True, out_pdf, None))
        except Exception as err:
            self.msg_queue.put(("tool_pdf_done", "dni", False, out_pdf, str(err)))

    def add_files_to_merge(self) -> None:
        """Permite elegir múltiples imágenes o PDFs para unir."""
        initial = self.dir_var.get() if os.path.isdir(self.dir_var.get()) else os.path.expanduser("~")
        paths = filedialog.askopenfilenames(
            initialdir=initial,
            title="Seleccionar imágenes o PDFs para unir",
            filetypes=[
                ("PDF e imágenes", "*.pdf *.png *.jpg *.jpeg *.PDF *.PNG *.JPG *.JPEG"),
                ("Todos los archivos", "*.*"),
            ],
        )
        for p in paths:
            if p and os.path.isfile(p):
                self.merge_files.append(p)
                self.merge_listbox.insert("end", os.path.basename(p))
        if paths:
            self.tools_doc_status_var.set(
                f"{len(self.merge_files)} archivo(s) listos para unir."
            )

    def clear_merge_list(self) -> None:
        self.merge_files.clear()
        self.merge_listbox.delete(0, "end")
        self.tools_doc_status_var.set("Lista de unión vaciada.")

    def run_merge_documents(self) -> None:
        """Une los archivos de la lista (o abre el selector si está vacía) en un PDF."""
        if self.tools_busy:
            return
        if not self.merge_files:
            self.add_files_to_merge()
        if len(self.merge_files) < 1:
            return

        folder = self.dir_var.get().strip() or os.path.expanduser("~")
        out_pdf = self._next_filename(folder, "documento_unido", "pdf")
        inputs = list(self.merge_files)

        self.tools_busy = True
        self.merge_btn.configure(state="disabled")
        self.tools_doc_status_var.set("Uniendo documentos en PDF...")
        threading.Thread(
            target=self._worker_merge_docs, args=(inputs, out_pdf), daemon=True
        ).start()

    def _worker_merge_docs(self, inputs: list[str], out_pdf: str) -> None:
        try:
            merge_documents_to_pdf(inputs, out_pdf)
            self.msg_queue.put(("tool_pdf_done", "merge", True, out_pdf, None))
        except Exception as err:
            self.msg_queue.put(("tool_pdf_done", "merge", False, out_pdf, str(err)))

    def _on_tool_pdf_done(
        self, kind: str, ok: bool, out_pdf: str, err: str | None
    ) -> None:
        self.tools_busy = False
        self.cmyk_btn.configure(state="normal")
        self.dni_create_btn.configure(state="normal")
        self.merge_btn.configure(state="normal")

        if ok:
            self.last_output_file = out_pdf
            self.print_file_var.set(out_pdf)
            self._on_print_file_changed()
            if kind == "cmyk":
                self.tools_cups_status_var.set(
                    f"Hoja CMYK guardada en {out_pdf} (cargada también en la pestaña Imprimir)."
                )
            else:
                self.tools_doc_status_var.set(f"PDF creado: {out_pdf}")
            if self.open_after_var.get():
                self._open_with_desktop(out_pdf)
        else:
            if kind == "cmyk":
                self.tools_cups_status_var.set(f"Error generando hoja CMYK: {err}")
            else:
                self.tools_doc_status_var.set(f"Error creando PDF: {err}")
            messagebox.showerror("Error en herramienta PDF", str(err))

    # =========================================================================
    # Bucle de mensajes thread-safe (hilo principal)
    # =========================================================================

    def _poll_queue(self) -> None:
        """Despacha eventos provenientes de SANE, CUPS y miniaturas cada 80 ms."""
        try:
            for _ in range(50):
                msg = self.msg_queue.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self._append_log(msg[1])
                elif kind == "status":
                    self.status_var.set(msg[1])
                elif kind == "conn_state":
                    self._on_conn_state(*msg[1:])
                elif kind == "devices":
                    self._on_devices_detected(msg[1])
                elif kind == "connect_done":
                    self._set_busy(False, status="Conectado" if msg[1] else "Listo")
                elif kind == "disconnect_done":
                    self._set_busy(False, status="Listo")
                elif kind == "scan_done":
                    self._on_scan_done(*msg[1:])
                elif kind == "pdf_done":
                    self._on_pdf_done(*msg[1:])
                elif kind == "preview_ready":
                    self._apply_preview(*msg[1:])
                elif kind == "rotate_done":
                    self._on_rotate_done(*msg[1:])
                elif kind == "printers_loaded":
                    self._on_printers_loaded(*msg[1:])
                elif kind == "print_preview_ready":
                    source_path, pdf_path, b64, caption, page, total = msg[1:7]
                    if source_path == self.print_file_var.get().strip():
                        self._print_preview_source = source_path
                        self._print_preview_pdf = pdf_path
                        self._print_preview_page = page
                        self._print_preview_total_pages = total
                        self.print_preview_photo = tk.PhotoImage(data=b64)
                        self.print_preview_info_var.set(caption)
                        self.print_preview_label.place_forget()
                        self.print_preview_canvas.delete("all")
                        cw = max(self.print_preview_canvas.winfo_width(), 270)
                        ch = max(self.print_preview_canvas.winfo_height(), 300)
                        pw = self.print_preview_photo.width()
                        ph = self.print_preview_photo.height()
                        cx = max(cw // 2, pw // 2 + 8)
                        cy = max(ch // 2, ph // 2 + 8)
                        self.print_preview_canvas.create_image(
                            cx, cy, image=self.print_preview_photo, anchor="center"
                        )
                        self.print_preview_canvas.configure(
                            scrollregion=(0, 0, max(cw, pw + 16), max(ch, ph + 16))
                        )
                        self._set_print_zoom_controls_enabled(True)
                        self._update_print_page_nav()
                elif kind == "print_preview_fallback":
                    source_path, text_msg = msg[1], msg[2]
                    if source_path == self.print_file_var.get().strip():
                        self.print_preview_photo = None
                        self.print_preview_info_var.set(os.path.basename(source_path))
                        self.print_preview_label.configure(
                            image="",
                            text=text_msg,
                            justify="center",
                            anchor="center",
                            font=("Sans", 9),
                        )
                        self._update_print_page_nav()
                elif kind == "print_done":
                    self._on_print_done(*msg[1:])
                elif kind == "jobs_loaded":
                    self._on_jobs_loaded(*msg[1:])
                elif kind == "job_cancelled":
                    ok, jid, err = msg[1], msg[2], msg[3]
                    if ok:
                        self.tools_cups_status_var.set(f"Trabajo {jid} cancelado.")
                        self.refresh_jobs_async()
                    else:
                        self.tools_cups_status_var.set(
                            f"No se pudo cancelar el trabajo {jid}: {err}"
                        )
                elif kind == "printer_rescued":
                    ok, info = msg[1], msg[2]
                    self.tools_cups_status_var.set(
                        info if ok else f"No se pudo destrabar la impresora: {info}"
                    )
                    self.refresh_printers_async()
                    self.refresh_jobs_async()
                elif kind == "tool_pdf_done":
                    self._on_tool_pdf_done(*msg[1:])
        except queue.Empty:
            pass
        if self.winfo_exists():
            self._poll_after_id = self.after(80, self._poll_queue)

    def _append_log(self, text: str) -> None:
        """Agrega una línea al registro técnico SANE/CUPS acotado a 400 líneas."""
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        if int(self.log_text.index("end-1c").split(".")[0]) > 400:
            self.log_text.delete("1.0", "100.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # =========================================================================
    # Acciones de escaneo SANE, vista previa y multipágina
    # =========================================================================

    def _on_device_changed(self, _event: Any = None) -> None:
        selected = self.device_var.get().strip()
        if (
            self.connected_uri
            and not self.busy
            and _normalize_device_uri(selected) != _normalize_device_uri(self.connected_uri)
        ):
            self._set_busy(True, status="Desconectando...", indeterminate=True)
            self.sane.disconnect()

    def _on_conn_state(self, uri: str | None, bc_info: str) -> None:
        """Actualiza la píldora verde salvia y el estado de conexión SANE."""
        self.connected_uri = uri
        if uri:
            self.conn_pill.configure(
                text="Conectado (sesión persistente)",
                bg=PALETTE["ok_bg"],
                fg=PALETTE["ok_fg"],
                highlightbackground=PALETTE["ok_border"],
            )
            self.conn_label_var.set(f"Activo: {uri}")
            self.connect_btn.configure(text="Desconectar")
            self.bc_range_var.set(bc_info)
            if self.device_var.get().strip() != uri:
                self.device_var.set(uri)
            self.settings.last_scanner_uri = uri
            self.settings.save()
        else:
            self.conn_pill.configure(
                text="Desconectado",
                bg=PALETTE["bg_preview"],
                fg=PALETTE["text_secondary"],
                highlightbackground=PALETTE["border_subtle"],
            )
            self.conn_label_var.set(
                "Sesión bajo demanda: se conecta al escanear y queda abierta entre hojas"
            )
            self.connect_btn.configure(text="Conectar")
            self.bc_range_var.set("")
        self._update_buttons()

    def toggle_connection(self) -> None:
        if not HAS_SANE or self.busy:
            return
        if self.connected_uri:
            self._set_busy(True, status="Desconectando...", indeterminate=True)
            self.sane.disconnect()
        else:
            uri = self.device_var.get().strip()
            if not uri:
                messagebox.showwarning(
                    "Falta dispositivo", "Seleccioná o escribí el URI del escáner."
                )
                return
            self._set_busy(True, status="Conectando...", indeterminate=True)
            self.sane.connect(uri)

    def detect_devices(self) -> None:
        if not HAS_SANE or self.busy:
            return
        self._set_busy(True, status="Buscando escáneres...", indeterminate=True)
        self._append_log(">> Buscando dispositivos en SANE...")
        self.sane.detect()

    def _on_devices_detected(self, found: list[str]) -> None:
        self._set_busy(False, status="Listo")
        if found:
            self.device_combo["values"] = found
            current = self.device_var.get().strip()
            if current not in found:
                usb_first = [u for u in found if "(USB)" in u]
                self.device_var.set(usb_first[0] if usb_first else found[0])
            self._append_log(f">> Encontrados {len(found)} escáner(es).")
        else:
            self._append_log(">> No se detectaron escáneres nuevos.")

    def _collect_scan_params(self, out_file: str, fmt: str) -> dict[str, Any]:
        try:
            dpi = int(self.dpi_var.get())
        except ValueError:
            dpi = 300

        try:
            resize = max(10, min(400, int(self.resize_var.get().strip())))
        except ValueError:
            resize = 100

        area = (0.0, 0.0, 210.0, 297.0)
        if self.size_var.get() == "Personalizado (mm)":
            try:
                area = (
                    float(self.tlx_var.get()),
                    float(self.tly_var.get()),
                    float(self.brx_var.get()),
                    float(self.bry_var.get()),
                )
            except ValueError as exc:
                raise ValueError(
                    "Las coordenadas personalizadas en mm deben ser numéricas."
                ) from exc

        brightness = None
        contrast = None
        if self.use_bc_var.get():
            if self.bright_var.get().strip():
                try:
                    brightness = float(self.bright_var.get().strip())
                except ValueError as exc:
                    raise ValueError("El valor de Brillo debe ser numérico.") from exc
            if self.contrast_var.get().strip():
                try:
                    contrast = float(self.contrast_var.get().strip())
                except ValueError as exc:
                    raise ValueError("El valor de Contraste debe ser numérico.") from exc

        return {
            "device": self.device_var.get().strip(),
            "mode": MODE_LABEL_TO_KEY.get(self.mode_var.get(), "color"),
            "dpi": dpi,
            "size": self.size_var.get(),
            "area": area,
            "resize": resize,
            "use_bc": self.use_bc_var.get(),
            "brightness": brightness,
            "contrast": contrast,
            "out_file": out_file,
            "fmt": fmt,
        }

    def start_scan(self) -> None:
        if not HAS_SANE or self.busy:
            return
        if not self.device_var.get().strip():
            messagebox.showwarning(
                "Falta dispositivo", "Seleccioná o escribí el URI del escáner."
            )
            return

        fmt = self.format_var.get()
        folder = self.dir_var.get().strip() or os.path.expanduser("~")
        base = self.name_var.get().strip() or "escaneo"

        if fmt == "PDF Multipágina":
            page_idx = len(self.multipage_files) + 1
            out_file = os.path.join(self.temp_dir, f"page_{page_idx:03d}.png")
        else:
            ext = {"PNG": "png", "JPG": "jpg", "PDF (1 página)": "pdf"}[fmt]
            out_file = self._next_filename(folder, base, ext)

        try:
            params = self._collect_scan_params(out_file, fmt)
        except ValueError as err:
            messagebox.showwarning("Parámetro inválido", str(err))
            return

        self.settings.default_output_dir = folder
        self.settings.save()

        self.cancel_requested = False
        self._set_busy(True, status="Iniciando escaneo...", indeterminate=True)
        self.sane.scan(params)

    def _on_scan_done(
        self, ok: bool, out_file: str, fmt: str, last_err: str
    ) -> None:
        self._set_busy(False, status="Listo")
        if self.cancel_requested:
            self._append_log(">> Escaneo cancelado por el usuario.")
            if os.path.exists(out_file):
                try:
                    os.remove(out_file)
                except OSError:
                    pass
            return

        if ok:
            if fmt == "PDF Multipágina":
                self.multipage_files.append(out_file)
                self._update_buttons()
                n = len(self.multipage_files)
                self._append_log(f">> Página {n} lista. Cambiá la hoja o guardá el PDF.")
                self.status_var.set(f"{n} pág(s) en cola")
                self._request_preview(out_file, caption=f"Página {n}")
            else:
                self.last_output_file = out_file
                self._append_log(f">> Guardado en: {out_file}")
                if fmt in ("PNG", "JPG"):
                    self._request_preview(out_file)
                if self.open_after_var.get():
                    self._open_with_desktop(out_file)
        else:
            self._append_log(f">> Error de escaneo: {last_err}")
            messagebox.showerror(
                "Error de escaneo",
                f"Falló el escaneo SANE.\nVerificá el cable o pulsá 'Detectar'.\n{last_err}",
            )

    def cancel_scan(self) -> None:
        self.cancel_requested = True
        self.status_var.set("Cancelando...")
        self.sane.cancel()

    # --- Miniatura, rotación y descarte ---

    def _on_scan_wheel_zoom(self, event: Any) -> None:
        self._step_scan_zoom(0.25 if getattr(event, "delta", 0) > 0 else -0.25)

    def _step_scan_zoom(self, delta: float) -> None:
        if not self.last_preview_file or not os.path.isfile(self.last_preview_file):
            return
        new_zoom = max(1.0, min(3.0, round(self._scan_zoom + delta, 2)))
        if new_zoom == self._scan_zoom:
            return
        self._scan_zoom = new_zoom
        self.scan_zoom_var.set(f"{int(round(self._scan_zoom * 100))}%")
        threading.Thread(
            target=self._worker_preview,
            args=(self.last_preview_file, None, self._scan_zoom),
            daemon=True,
        ).start()

    def _reset_scan_zoom(self) -> None:
        self._scan_zoom = 1.0
        self.scan_zoom_var.set("100%")
        if self.last_preview_file and os.path.isfile(self.last_preview_file):
            threading.Thread(
                target=self._worker_preview,
                args=(self.last_preview_file, None, 1.0),
                daemon=True,
            ).start()

    def open_scan_zoom_viewer(self) -> None:
        """Abre una ventana ampliada con zoom libre para la última página escaneada."""
        if not self.last_preview_file or not os.path.isfile(self.last_preview_file):
            return
        if self._zoom_viewer is not None and self._zoom_viewer.winfo_exists():
            self._zoom_viewer._close()
        self._zoom_viewer = ZoomViewerWindow(
            self,
            title=f"Vista previa escaneada - {os.path.basename(self.last_preview_file)}",
            image_path=self.last_preview_file,
            temp_dir=self.temp_dir,
        )

    def _request_preview(self, path: str, caption: str | None = None) -> None:
        if not path or not os.path.isfile(path):
            self._clear_preview()
            return
        self.last_preview_file = path
        self._scan_zoom = 1.0
        self.scan_zoom_var.set("100%")
        self.preview_info_var.set(caption or os.path.basename(path))
        threading.Thread(
            target=self._worker_preview, args=(path, caption, 1.0), daemon=True
        ).start()

    def _worker_preview(
        self, path: str, caption: str | None, zoom: float = 1.0
    ) -> None:
        thumb = None
        try:
            z = max(1.0, zoom)
            with Image.open(path) as im:
                orig_size = im.size
                thumb = im.copy()
            thumb.thumbnail((int(276 * z), int(380 * z)), RESAMPLE_BILINEAR)
            buf = io.BytesIO()
            try:
                thumb.save(buf, format="PNG")
                b64_data = base64.b64encode(buf.getvalue()).decode("ascii")
            finally:
                buf.close()
            label = caption or os.path.basename(path)
            info = f"{label} ({orig_size[0]} x {orig_size[1]} px)"
            self.msg_queue.put(("preview_ready", path, b64_data, info))
        except Exception as err:
            self.msg_queue.put(("log", f">> No se pudo generar vista previa: {err}"))
        finally:
            if thumb is not None:
                thumb.close()

    def _apply_preview(self, path: str, b64_data: str, info: str) -> None:
        if path != self.last_preview_file:
            return
        try:
            photo = tk.PhotoImage(data=b64_data)
            self.preview_photo = photo
            self.preview_label.place_forget()
            self.preview_canvas.delete("all")
            cw = max(self.preview_canvas.winfo_width(), 276)
            ch = max(self.preview_canvas.winfo_height(), 320)
            pw = photo.width()
            ph = photo.height()
            cx = max(cw // 2, pw // 2 + 8)
            cy = max(ch // 2, ph // 2 + 8)
            self.preview_canvas.create_image(cx, cy, image=photo, anchor="center")
            self.preview_canvas.configure(
                scrollregion=(0, 0, max(cw, pw + 16), max(ch, ph + 16))
            )
            self.preview_info_var.set(info)
        except Exception as err:
            self._append_log(f">> Error mostrando miniatura: {err}")
        self._update_buttons()

    def _clear_preview(self) -> None:
        self.last_preview_file = None
        self.preview_photo = None
        self._scan_zoom = 1.0
        self.scan_zoom_var.set("100%")
        self.preview_canvas.delete("all")
        self.preview_label.configure(
            image="", text="Escaneá una hoja para\nver la vista previa en papel"
        )
        self.preview_label.place(relx=0.5, rely=0.5, anchor="center")
        self.preview_info_var.set("Sin vista previa")
        self._update_buttons()

    def rotate_last(self, angle: int) -> None:
        if self.busy or not self.last_preview_file or not os.path.isfile(self.last_preview_file):
            return
        path = self.last_preview_file
        self._set_busy(True, status="Rotando imagen...", indeterminate=True)
        threading.Thread(
            target=self._worker_rotate, args=(path, angle), daemon=True
        ).start()

    def _worker_rotate(self, path: str, angle: int) -> None:
        rotated = None
        try:
            op = TRANSPOSE_ROTATE_90 if angle > 0 else TRANSPOSE_ROTATE_270
            with Image.open(path) as im:
                rotated = im.transpose(op)
                ext = os.path.splitext(path)[1].lower()
                if ext in (".jpg", ".jpeg"):
                    rgb = rotated.convert("RGB") if rotated.mode != "RGB" else rotated
                    try:
                        rgb.save(path, format="JPEG", quality=95)
                    finally:
                        if rgb is not rotated:
                            rgb.close()
                else:
                    rotated.save(path)
            self.msg_queue.put(("rotate_done", True, path, None))
        except Exception as err:
            self.msg_queue.put(("rotate_done", False, path, str(err)))
        finally:
            if rotated is not None:
                rotated.close()

    def _on_rotate_done(self, ok: bool, path: str, err: str | None) -> None:
        self._set_busy(False, status="Listo")
        if ok:
            self._append_log(f">> Imagen rotada: {os.path.basename(path)}")
            caption = (
                f"Página {len(self.multipage_files)}"
                if (self.multipage_files and path == self.multipage_files[-1])
                else os.path.basename(path)
            )
            self._request_preview(path, caption=caption)
        else:
            self._append_log(f">> Error al rotar: {err}")
            messagebox.showerror("Error al rotar", str(err))

    def discard_last_page(self) -> None:
        if self.busy or not self.multipage_files:
            return
        removed = self.multipage_files.pop()
        if os.path.exists(removed):
            try:
                os.remove(removed)
            except OSError:
                pass
        self._append_log(
            f">> Última página descartada. Quedan {len(self.multipage_files)} en cola."
        )
        if self.multipage_files:
            self._request_preview(
                self.multipage_files[-1], caption=f"Página {len(self.multipage_files)}"
            )
            self.status_var.set(f"{len(self.multipage_files)} pág(s) en cola")
        else:
            self._clear_preview()
            self.status_var.set("Listo")
        self._update_buttons()

    # --- Exportación multipágina y utilidades ---

    def _next_filename(self, folder: str, base: str, ext: str) -> str:
        os.makedirs(folder, exist_ok=True)
        existing = glob.glob(os.path.join(folder, f"{base}_*.{ext}"))
        max_num = 0
        pattern = re.compile(rf"^{re.escape(base)}_(\d+)\.{re.escape(ext)}$")
        for f in existing:
            m = pattern.match(os.path.basename(f))
            if m:
                max_num = max(max_num, int(m.group(1)))
        return os.path.join(folder, f"{base}_{max_num + 1:03d}.{ext}")

    def save_multipage_pdf(self) -> None:
        if not self.multipage_files or self.busy:
            return
        folder = self.dir_var.get().strip() or os.path.expanduser("~")
        base = self.name_var.get().strip() or "escaneo"
        pdf_path = self._next_filename(folder, base, "pdf")
        try:
            dpi = float(self.dpi_var.get())
        except ValueError:
            dpi = 300.0
        files_copy = list(self.multipage_files)

        self._set_busy(True, status="Generando PDF...", indeterminate=True)
        threading.Thread(
            target=self._worker_save_pdf, args=(files_copy, pdf_path, dpi), daemon=True
        ).start()

    def _worker_save_pdf(
        self, files: list[str], pdf_path: str, dpi: float
    ) -> None:
        try:
            export_multipage_pdf(files, pdf_path, dpi=dpi)
            self.msg_queue.put(("pdf_done", True, pdf_path, len(files)))
        except Exception as err:
            self.msg_queue.put(("pdf_done", False, pdf_path, str(err)))

    def _on_pdf_done(self, ok: bool, pdf_path: str, info: Any) -> None:
        self._set_busy(False, status="Listo")
        if ok:
            self.last_output_file = pdf_path
            self._append_log(f">> PDF guardado ({info} págs): {pdf_path}")
            self.clear_multipage(silent=True)
            if self.open_after_var.get():
                self._open_with_desktop(pdf_path)
            else:
                messagebox.showinfo("PDF guardado", f"Archivo creado:\n{pdf_path}")
        else:
            self._append_log(f">> Error al crear PDF: {info}")
            messagebox.showerror("Error al crear PDF", str(info))

    def clear_multipage(self, silent: bool = False) -> None:
        for f in self.multipage_files:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except OSError:
                    pass
        self.multipage_files.clear()
        self._clear_preview()
        if not silent:
            self._append_log(">> Cola multipágina vaciada.")

    def _toggle_custom_area(self, _event: Any = None) -> None:
        if self.size_var.get() == "Personalizado (mm)":
            self.area_frame.grid()
        else:
            self.area_frame.grid_remove()
        self.after_idle(self._sync_scan_left_scroll)

    def _toggle_bc(self) -> None:
        state = "normal" if self.use_bc_var.get() else "disabled"
        self.bright_entry.configure(state=state)
        self.contrast_entry.configure(state=state)

    def _toggle_multipage_ui(self, _event: Any = None) -> None:
        is_multi = self.format_var.get() == "PDF Multipágina"
        if is_multi:
            self.scan_btn.configure(text="Escanear página")
            if not self.save_pdf_btn.winfo_ismapped():
                self.cancel_btn.pack_forget()
                self.save_pdf_btn.pack(side="left", padx=(0, 6))
                self.clear_pdf_btn.pack(side="left", padx=(0, 6))
                self.cancel_btn.pack(side="left")
        else:
            self.scan_btn.configure(text="Escanear y guardar")
            self.save_pdf_btn.pack_forget()
            self.clear_pdf_btn.pack_forget()
        self._update_buttons()

    def _set_busy(
        self, busy: bool, status: str = "Listo", indeterminate: bool = False
    ) -> None:
        self.busy = busy
        self.status_var.set(status)
        if busy and indeterminate:
            self.progress.configure(mode="indeterminate", value=0)
            self.progress.start(15)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
        self._update_buttons()

    def _update_buttons(self) -> None:
        count = len(self.multipage_files)
        sane_ok = HAS_SANE and not self.busy
        can_rotate = (
            not self.busy
            and self.last_preview_file is not None
            and os.path.isfile(self.last_preview_file)
            and os.path.splitext(self.last_preview_file)[1].lower()
            in (".png", ".jpg", ".jpeg")
        )
        self.scan_btn.configure(state="normal" if sane_ok else "disabled")
        self.connect_btn.configure(state="normal" if sane_ok else "disabled")
        self.detect_btn.configure(state="normal" if sane_ok else "disabled")
        self.cancel_btn.configure(
            state="normal" if (self.busy and HAS_SANE) else "disabled"
        )
        self.save_pdf_btn.configure(
            text=f"Guardar PDF ({count} págs)",
            state="normal" if (count > 0 and not self.busy) else "disabled",
        )
        self.clear_pdf_btn.configure(
            state="normal" if (count > 0 and not self.busy) else "disabled"
        )
        self.rot_left_btn.configure(state="normal" if can_rotate else "disabled")
        self.rot_right_btn.configure(state="normal" if can_rotate else "disabled")
        for zbtn in (
            self.scan_zoom_out_btn,
            self.scan_zoom_reset_btn,
            self.scan_zoom_in_btn,
            self.scan_zoom_win_btn,
        ):
            zbtn.configure(state="normal" if can_rotate else "disabled")
        self.discard_last_btn.configure(
            state="normal" if (count > 0 and not self.busy) else "disabled"
        )

    def choose_dir(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.dir_var.get())
        if folder:
            self.dir_var.set(folder)
            self.settings.default_output_dir = folder
            self.settings.save()

    def open_output_dir(self) -> None:
        path = self.dir_var.get()
        if os.path.isdir(path):
            self._open_with_desktop(path)

    @staticmethod
    def _open_with_desktop(target: str) -> None:
        try:
            subprocess.Popen(
                ["xdg-open", target],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    def _cancel_timers(self) -> None:
        """Cancela temporizadores Tk pendientes para evitar avisos al cerrar."""
        for attr in ("_poll_after_id", "_tour_after_id"):
            aid = getattr(self, attr, None)
            if aid is not None:
                try:
                    self.after_cancel(aid)
                except Exception:
                    pass
                setattr(self, attr, None)

    def destroy(self) -> None:
        self._cancel_timers()
        super().destroy()

    def _on_close(self) -> None:
        """Cierra tutoriales, hilo SANE y directorios temporales sin dejar fugas."""
        self.cancel_requested = True
        self._cancel_timers()
        try:
            if self._zoom_viewer is not None and self._zoom_viewer.winfo_exists():
                self._zoom_viewer._close()
        except Exception:
            pass
        try:
            if self._about_window is not None and self._about_window.winfo_exists():
                self._about_window.destroy()
            self._about_window = None
        except Exception:
            pass
        try:
            self.tutorial.close_help()
            self.tutorial.close_tour()
        except Exception:
            pass
        try:
            self.sane.cancel()
            self.sane.shutdown()
        except Exception:
            pass
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.destroy()


def main() -> None:
    """Inicia el bucle principal de escritorio de Printia."""
    app = PrintiaApp()
    app.mainloop()


if __name__ == "__main__":
    main()
