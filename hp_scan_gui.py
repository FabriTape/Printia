#!/usr/bin/env python3
"""Interfaz gráfica liviana (Tkinter) con conexión persistente vía ``python3-sane``.

A diferencia de invocar ``hp-scan`` como subproceso en cada hoja (lo que obliga
a redescubrir todos los backends SANE y reabrir la sesión en cada página), esta
aplicación habla directamente con ``libsane`` a través de ``python3-sane``:

- **Conexión persistente:** Abre el escáner una sola vez (manualmente con
  *Conectar* o automáticamente al escanear la primera hoja) y mantiene el
  dispositivo abierto entre páginas para eliminar el tiempo muerto de
  descubrimiento y reconexión.
- **Hilo worker dedicado de SANE:** Todas las operaciones sobre ``libsane``
  (``init``, ``get_devices``, ``open``, ``start``/``snap``, ``close``, ``exit``) se
  serializan en un único hilo dedicado, ya que SANE no es *thread-safe*.
- **Interfaz *thread-safe*:** La GUI nunca se toca desde hilos secundarios; toda
  comunicación vuelve al hilo principal mediante ``self.msg_queue``.
- **Soporte completo de flujo de trabajo:** PDF multipágina desde cama plana,
  PDF de 1 página, PNG, JPG, vista previa en miniatura, rotación en ±90°,
  descarte de última página, lectura de rangos reales de brillo/contraste y
  reintento automático con reconexión ante fallos en cada solicitud de escaneo.

Dependencias en Debian:
    - Obligatorias: ``python3-tk``, ``python3-pil``, ``python3-sane``
    - Opcional (recomendada para PDFs largos con mínimo uso de RAM):
      ``python3-img2pdf``
"""

import io
import os
import re
import glob
import time
import queue
import base64
import shutil
import tempfile
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    import sane
    HAS_SANE = True
except ImportError:
    sane = None
    HAS_SANE = False

try:
    import img2pdf
    HAS_IMG2PDF = True
except ImportError:
    HAS_IMG2PDF = False

from PIL import Image

# Compatibilidad con versiones nuevas (Pillow >= 9.1) y antiguas de Pillow.
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
TRANSPOSE_ROTATE_90 = getattr(Image, "Transpose", Image).ROTATE_90
TRANSPOSE_ROTATE_270 = getattr(Image, "Transpose", Image).ROTATE_270

# Normalización de índices dinámicos de sane-airscan (e0, e1, e2...).
AIRSCAN_ID_RE = re.compile(r"^airscan:[^:]+:")

# Parámetros de reintento automático aplicados a CADA solicitud de escaneo.
MAX_SCAN_ATTEMPTS = 2       # 1 intento inicial + 1 reintento automático con reconexión.
RETRY_DELAY_SECONDS = 1.2   # Pausa entre intentos para estabilizar USB/eSCL.

# Dispositivos iniciales pre-cargados (pueden actualizarse con "Detectar").
DEFAULT_DEVICES = [
    "airscan:e0:HP Deskjet 3540 series [A79308] (USB)",
    "hpaio:/net/deskjet_3540_series?ip=192.168.1.10&queue=false",
    "airscan:e2:HP Deskjet 3540 series [A79308]",
]

# Dimensiones estándar en milímetros (ancho, alto) para recortar el área SANE.
PAPER_DIMENSIONS_MM = {
    "a4": (210.0, 297.0),
    "letter": (215.9, 279.4),
    "legal": (215.9, 355.6),
    "a5": (148.0, 210.0),
    "a6": (105.0, 148.0),
    "b5": (176.0, 250.0),
    "4x6": (101.6, 152.4),
    "5x7": (127.0, 177.8),
    "3x5": (76.2, 127.0),
    "photo": (101.6, 152.4),
}

PAPER_SIZES = list(PAPER_DIMENSIONS_MM.keys()) + ["Completo (cama entera)", "Personalizado (mm)"]
RESOLUTIONS = ["75", "150", "200", "300", "600", "1200"]

# Pares (etiqueta en UI, clave lógica de modo de color).
MODES = [
    ("Color", "color"),
    ("Escala de grises", "gray"),
    ("Blanco y negro (Lineart)", "lineart"),
]

FORMATS = ["PDF Multipágina", "PDF (1 página)", "PNG", "JPG"]


def _normalize_device_uri(uri):
    """Normaliza un URI de ``airscan:`` removiendo su índice dinámico.

    Args:
        uri: Cadena con el URI del dispositivo reportado por SANE.

    Returns:
        URI normalizado preservando el sufijo ``(USB)`` si está presente.
    """
    return AIRSCAN_ID_RE.sub("airscan:", uri.strip())


def _get_sane_option(dev, name):
    """Obtiene el objeto ``Option`` de ``python3-sane`` tolerando guiones/guiones bajos.

    Args:
        dev: Dispositivo SANE abierto (``sane.SaneDev``).
        name: Nombre de la opción (p. ej. ``"br-x"`` o ``"br_x"``).

    Returns:
        Objeto ``Option`` si existe y está disponible, o ``None``.
    """
    opt_map = getattr(dev, "opt", None)
    if not isinstance(opt_map, dict):
        return None
    for key in (name, name.replace("-", "_"), name.replace("_", "-")):
        if key in opt_map:
            return opt_map[key]
    return None


def _clamp_to_constraint(value, constraint):
    """Ajusta un valor numérico a la restricción SANE (lista o tupla ``(min, max, step)``).

    Args:
        value: Valor numérico deseado (``int`` o ``float``).
        constraint: Restricción expuesta por ``opt.constraint``.

    Returns:
        Valor ajustado dentro del rango o conjunto permitido por el escáner.
    """
    if isinstance(constraint, (list, tuple)) and constraint:
        # Tupla de rango SANE: (min, max, quant) con 3 elementos numéricos.
        if (
            isinstance(constraint, tuple)
            and len(constraint) == 3
            and all(isinstance(x, (int, float)) for x in constraint)
        ):
            lo, hi, step = constraint
            clamped = max(lo, min(hi, value))
            if step and step > 0:
                clamped = lo + round((clamped - lo) / step) * step
                clamped = max(lo, min(hi, clamped))
            if all(isinstance(x, int) for x in constraint):
                return int(round(clamped))
            return float(clamped)
        # Lista discreta de valores permitidos: elige el más cercano.
        if all(isinstance(x, (int, float)) for x in constraint):
            return min(constraint, key=lambda x: abs(x - value))
    return value


def _resolve_mode_value(dev, logical_mode):
    """Traduce ``color``/``gray``/``lineart`` al texto exacto que espera el backend SANE.

    Args:
        dev: Dispositivo SANE abierto.
        logical_mode: Clave lógica (``"color"``, ``"gray"`` o ``"lineart"``).

    Returns:
        Cadena aceptada por el atributo ``dev.mode``.
    """
    keywords = {
        "color": ("color", "rgb"),
        "gray": ("gray", "grey", "escala"),
        "lineart": ("lineart", "monochrome", "binary", "black", "threshold", "halftone"),
    }
    defaults = {"color": "Color", "gray": "Gray", "lineart": "Lineart"}

    opt = _get_sane_option(dev, "mode")
    if opt is not None and isinstance(opt.constraint, (list, tuple)):
        keys = keywords.get(logical_mode, (logical_mode,))
        for choice in opt.constraint:
            low = str(choice).lower()
            if any(k in low for k in keys):
                return choice
    return defaults.get(logical_mode, logical_mode)


def _format_option_range(opt):
    """Devuelve una cadena legible con el rango de una opción SANE (p. ej. ``-100..100``).

    Args:
        opt: Objeto ``Option`` de ``python3-sane`` o ``None``.

    Returns:
        Cadena con el rango o ``None`` si la opción no es soportada/editable.
    """
    if opt is None:
        return None
    try:
        if hasattr(opt, "is_active") and not opt.is_active():
            return None
        if hasattr(opt, "is_settable") and not opt.is_settable():
            return None
    except Exception:
        pass
    c = getattr(opt, "constraint", None)
    if isinstance(c, tuple) and len(c) == 3 and all(isinstance(x, (int, float)) for x in c):
        return f"{c[0]}..{c[1]}"
    if isinstance(c, (list, tuple)) and c:
        return f"{c[0]}..{c[-1]}"
    return "activo"


class HPScanGUI(tk.Tk):
    """Ventana principal para escaneo persistente mediante ``python3-sane``.

    Mantiene un único hilo worker dedicado a ``libsane`` para conservar el
    dispositivo abierto entre páginas, y una cola de mensajes segura hacia el
    hilo principal de Tkinter.
    """

    def __init__(self):
        """Inicializa la interfaz, el directorio temporal y el worker de SANE."""
        super().__init__()
        self.title("HP-Scan GUI (SANE Persistente)")
        self.geometry("980x710")
        self.minsize(900, 650)

        # Estado de interfaz y cola multipágina.
        self.busy = False
        self.cancel_requested = False
        self.connected_uri = None
        self.temp_dir = tempfile.mkdtemp(prefix="hpscan_sane_")
        self.multipage_files = []
        self.last_preview_file = None
        self.preview_photo = None  # Referencia viva para evitar recolección por GC de Tk.

        # Colas de comunicación: UI -> Worker SANE y Workers -> UI.
        self.msg_queue = queue.Queue()
        self.sane_cmd_queue = queue.Queue()

        # Estado interno manipulado por el worker dedicado de SANE.
        self._sane_dev = None
        self._sane_uri = None
        self._sane_initialized = False

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if HAS_SANE:
            self._sane_thread = threading.Thread(target=self._sane_worker_loop, daemon=True)
            self._sane_thread.start()
        else:
            self._sane_thread = None
            self._append_log(
                ">> Falta el paquete 'python3-sane'. Instalalo en Debian con:\n"
                "   sudo apt install -y python3-sane"
            )
            self.status_var.set("Falta python3-sane")

        self.after(80, self._poll_queue)

    # =========================================================================
    # Construcción de la interfaz gráfica
    # =========================================================================

    def _build_ui(self):
        """Construye y distribuye todos los paneles y controles de la ventana."""
        pad = {"padx": 8, "pady": 4}
        root_frame = ttk.Frame(self, padding=10)
        root_frame.pack(fill="both", expand=True)

        # Panel izquierdo: controles, progreso y registro.
        main = ttk.Frame(root_frame)
        main.pack(side="left", fill="both", expand=True, padx=(0, 10))

        # Panel derecho: vista previa en miniatura, rotación y descarte.
        side = ttk.LabelFrame(root_frame, text="Vista previa", padding=8, width=300)
        side.pack(side="right", fill="y")
        side.pack_propagate(False)
        self._build_preview_panel(side)

        # --- 1. Dispositivo y conexión persistente ---
        dev_frame = ttk.LabelFrame(main, text="Dispositivo (conexión persistente)", padding=8)
        dev_frame.pack(fill="x", pady=(0, 8))

        top_dev = ttk.Frame(dev_frame)
        top_dev.pack(fill="x")

        self.device_var = tk.StringVar(value=DEFAULT_DEVICES[0])
        self.device_combo = ttk.Combobox(
            top_dev, textvariable=self.device_var, values=DEFAULT_DEVICES
        )
        self.device_combo.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_changed)

        self.connect_btn = ttk.Button(
            top_dev, text="Conectar", command=self.toggle_connection, width=12
        )
        self.connect_btn.pack(side="left", padx=(0, 6))

        self.detect_btn = ttk.Button(top_dev, text="Detectar", command=self.detect_devices)
        self.detect_btn.pack(side="right")

        conn_bar = ttk.Frame(dev_frame)
        conn_bar.pack(fill="x", pady=(6, 0))
        self.conn_dot = tk.Label(conn_bar, text="●", fg="#888888", font=("Sans", 10))
        self.conn_dot.pack(side="left")
        self.conn_label_var = tk.StringVar(
            value="Desconectado (se conecta al escanear y queda abierto entre hojas)"
        )
        ttk.Label(conn_bar, textvariable=self.conn_label_var).pack(side="left", padx=(4, 0))

        # --- 2. Parámetros de escaneo ---
        cfg_frame = ttk.LabelFrame(main, text="Parámetros de escaneo", padding=8)
        cfg_frame.pack(fill="x", pady=(0, 8))
        cfg_frame.columnconfigure(1, weight=1)
        cfg_frame.columnconfigure(3, weight=1)

        ttk.Label(cfg_frame, text="Color:").grid(row=0, column=0, sticky="w", **pad)
        self.mode_label_map = {label: val for label, val in MODES}
        self.mode_var = tk.StringVar(value="Color")
        ttk.Combobox(
            cfg_frame, textvariable=self.mode_var,
            values=list(self.mode_label_map.keys()), state="readonly"
        ).grid(row=0, column=1, sticky="ew", **pad)

        ttk.Label(cfg_frame, text="Definición (DPI):").grid(row=0, column=2, sticky="w", **pad)
        self.dpi_var = tk.StringVar(value="300")
        ttk.Combobox(
            cfg_frame, textvariable=self.dpi_var, values=RESOLUTIONS, state="readonly"
        ).grid(row=0, column=3, sticky="ew", **pad)

        ttk.Label(cfg_frame, text="Tamaño:").grid(row=1, column=0, sticky="w", **pad)
        self.size_var = tk.StringVar(value="a4")
        size_cb = ttk.Combobox(
            cfg_frame, textvariable=self.size_var, values=PAPER_SIZES, state="readonly"
        )
        size_cb.grid(row=1, column=1, sticky="ew", **pad)
        size_cb.bind("<<ComboboxSelected>>", self._toggle_custom_area)

        ttk.Label(cfg_frame, text="Escala (%):").grid(row=1, column=2, sticky="w", **pad)
        self.resize_var = tk.StringVar(value="100")
        ttk.Spinbox(
            cfg_frame, from_=10, to=400, textvariable=self.resize_var, width=7
        ).grid(row=1, column=3, sticky="w", **pad)

        # Área personalizada en mm (oculta por defecto).
        self.area_frame = ttk.Frame(cfg_frame)
        self.area_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.tlx_var = tk.StringVar(value="0")
        self.tly_var = tk.StringVar(value="0")
        self.brx_var = tk.StringVar(value="210")
        self.bry_var = tk.StringVar(value="297")

        for idx, (lbl, var) in enumerate([
            ("X ini (mm):", self.tlx_var), ("Y ini (mm):", self.tly_var),
            ("X fin (mm):", self.brx_var), ("Y fin (mm):", self.bry_var),
        ]):
            ttk.Label(self.area_frame, text=lbl).grid(row=0, column=idx * 2, sticky="w", padx=(4, 2))
            ttk.Entry(self.area_frame, textvariable=var, width=6).grid(
                row=0, column=idx * 2 + 1, padx=(0, 8)
            )
        self.area_frame.grid_remove()

        # Brillo / Contraste + etiqueta de rango detectado al conectar.
        extra_frame = ttk.Frame(cfg_frame)
        extra_frame.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(6, 0))

        self.use_bc_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            extra_frame, text="Brillo/Contraste:", variable=self.use_bc_var, command=self._toggle_bc
        ).pack(side="left", padx=(8, 6))

        ttk.Label(extra_frame, text="B:").pack(side="left")
        self.bright_var = tk.StringVar(value="0")
        self.bright_entry = ttk.Entry(
            extra_frame, textvariable=self.bright_var, width=5, state="disabled"
        )
        self.bright_entry.pack(side="left", padx=(2, 8))

        ttk.Label(extra_frame, text="C:").pack(side="left")
        self.contrast_var = tk.StringVar(value="0")
        self.contrast_entry = ttk.Entry(
            extra_frame, textvariable=self.contrast_var, width=5, state="disabled"
        )
        self.contrast_entry.pack(side="left", padx=(2, 10))

        self.bc_range_var = tk.StringVar(value="")
        ttk.Label(extra_frame, textvariable=self.bc_range_var, foreground="#555555").pack(side="left")

        # --- 3. Archivo de salida ---
        out_frame = ttk.LabelFrame(main, text="Archivo de salida", padding=8)
        out_frame.pack(fill="x", pady=(0, 8))
        out_frame.columnconfigure(1, weight=1)

        ttk.Label(out_frame, text="Formato:").grid(row=0, column=0, sticky="w", **pad)
        self.format_var = tk.StringVar(value="PDF Multipágina")
        fmt_cb = ttk.Combobox(
            out_frame, textvariable=self.format_var, values=FORMATS, state="readonly"
        )
        fmt_cb.grid(row=0, column=1, sticky="ew", **pad)
        fmt_cb.bind("<<ComboboxSelected>>", self._toggle_multipage_ui)

        self.open_after_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            out_frame, text="Abrir al terminar", variable=self.open_after_var
        ).grid(row=0, column=2, sticky="w", **pad)

        ttk.Label(out_frame, text="Carpeta:").grid(row=1, column=0, sticky="w", **pad)
        default_dir = os.path.expanduser("~/Documentos")
        self.dir_var = tk.StringVar(
            value=default_dir if os.path.isdir(default_dir) else os.path.expanduser("~")
        )
        ttk.Entry(out_frame, textvariable=self.dir_var).grid(row=1, column=1, sticky="ew", **pad)
        ttk.Button(out_frame, text="Elegir...", command=self.choose_dir).grid(
            row=1, column=2, sticky="ew", **pad
        )

        ttk.Label(out_frame, text="Nombre base:").grid(row=2, column=0, sticky="w", **pad)
        self.name_var = tk.StringVar(value="escaneo")
        ttk.Entry(out_frame, textvariable=self.name_var).grid(row=2, column=1, sticky="ew", **pad)
        ttk.Button(out_frame, text="Abrir carpeta", command=self.open_output_dir).grid(
            row=2, column=2, sticky="ew", **pad
        )

        # --- 4. Acciones y progreso ---
        act_frame = ttk.Frame(main)
        act_frame.pack(fill="x", pady=(0, 6))

        self.scan_btn = ttk.Button(
            act_frame, text="Escanear página (agregar al PDF)", command=self.start_scan
        )
        self.scan_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.cancel_btn = ttk.Button(
            act_frame, text="Cancelar", command=self.cancel_scan, state="disabled"
        )
        self.cancel_btn.pack(side="left", padx=(0, 6))

        self.save_pdf_btn = ttk.Button(
            act_frame, text="Guardar PDF (0 págs)", command=self.save_multipage_pdf, state="disabled"
        )
        self.save_pdf_btn.pack(side="left", padx=(0, 6))

        self.clear_pdf_btn = ttk.Button(
            act_frame, text="Limpiar cola", command=self.clear_multipage, state="disabled"
        )
        self.clear_pdf_btn.pack(side="left")

        prog_frame = ttk.Frame(main)
        prog_frame.pack(fill="x", pady=(0, 8))
        self.progress = ttk.Progressbar(prog_frame, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.status_var = tk.StringVar(value="Listo")
        ttk.Label(prog_frame, textvariable=self.status_var, width=22, anchor="e").pack(side="right")

        # --- 5. Registro de actividad ---
        log_frame = ttk.LabelFrame(main, text="Registro de SANE", padding=6)
        log_frame.pack(fill="both", expand=True)

        self.log_text = tk.Text(
            log_frame, height=11, wrap="word", state="disabled", font=("Monospace", 9)
        )
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self._update_buttons()

    def _build_preview_panel(self, parent):
        """Construye el panel lateral de vista previa, rotación y descarte.

        Args:
            parent: Contenedor ``ttk.LabelFrame`` del panel derecho.
        """
        self.preview_info_var = tk.StringVar(value="Sin vista previa")
        ttk.Label(parent, textvariable=self.preview_info_var, anchor="center").pack(
            fill="x", pady=(0, 6)
        )

        preview_box = tk.Frame(parent, bg="#222222", width=276, height=400, relief="sunken", bd=1)
        preview_box.pack(fill="both", expand=True, pady=(0, 8))
        preview_box.pack_propagate(False)

        self.preview_label = tk.Label(
            preview_box,
            text="Escaneá una hoja para\nver la miniatura acá",
            bg="#222222",
            fg="#cccccc",
            justify="center",
        )
        self.preview_label.pack(fill="both", expand=True)

        rot_frame = ttk.Frame(parent)
        rot_frame.pack(fill="x", pady=(0, 6))
        self.rot_left_btn = ttk.Button(
            rot_frame, text="↺ Rotar -90°", command=lambda: self.rotate_last(90), state="disabled"
        )
        self.rot_left_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.rot_right_btn = ttk.Button(
            rot_frame, text="↻ Rotar +90°", command=lambda: self.rotate_last(-90), state="disabled"
        )
        self.rot_right_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))

        self.discard_last_btn = ttk.Button(
            parent, text="Descartar última página", command=self.discard_last_page, state="disabled"
        )
        self.discard_last_btn.pack(fill="x")

    # =========================================================================
    # Bucle de mensajes seguro entre hilos (hilo principal)
    # =========================================================================

    def _poll_queue(self):
        """Procesa mensajes pendientes de ``self.msg_queue`` cada 80 ms en el hilo principal."""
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
        except queue.Empty:
            pass
        self.after(80, self._poll_queue)

    def _append_log(self, text):
        """Inserta texto en el cuadro de registro acotando el historial a 400 líneas."""
        self.log_text.config(state="normal")
        self.log_text.insert("end", text + "\n")
        if int(self.log_text.index("end-1c").split(".")[0]) > 400:
            self.log_text.delete("1.0", "100.0")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    # =========================================================================
    # Hilo worker dedicado de SANE (todas las llamadas a libsane ocurren aquí)
    # =========================================================================

    def _sane_worker_loop(self):
        """Bucle principal del hilo dedicado de SANE.

        Inicializa ``sane`` una sola vez y despacha comandos en serie
        (``detect``, ``connect``, ``disconnect``, ``scan``, ``shutdown``) para
        garantizar acceso monohilo a ``libsane`` y mantener el dispositivo
        abierto entre páginas.
        """
        try:
            ver = sane.init()
            self._sane_initialized = True
            self.msg_queue.put(("log", f">> SANE inicializado (ver. {ver[1]}.{ver[2]}.{ver[3]})."))
        except Exception as e:
            self.msg_queue.put(("log", f">> Error inicializando SANE: {e}"))
            return

        try:
            while True:
                cmd = self.sane_cmd_queue.get()
                action = cmd[0]
                if action == "shutdown":
                    break
                elif action == "detect":
                    self._sane_do_detect()
                elif action == "connect":
                    ok = self._sane_ensure_connected(cmd[1])
                    self.msg_queue.put(("connect_done", ok))
                elif action == "disconnect":
                    self._sane_close_device()
                    self.msg_queue.put(("disconnect_done",))
                elif action == "scan":
                    self._sane_do_scan(cmd[1])
        finally:
            self._sane_close_device(silent=True)
            if self._sane_initialized:
                try:
                    sane.exit()
                except Exception:
                    pass
                self._sane_initialized = False

    def _sane_close_device(self, silent=False):
        """Cierra la conexión activa con el escáner si existe."""
        if self._sane_dev is not None:
            try:
                self._sane_dev.close()
            except Exception:
                pass
            old_uri = self._sane_uri
            self._sane_dev = None
            self._sane_uri = None
            if not silent:
                self.msg_queue.put(("log", f">> Conexión cerrada: {old_uri}"))
                self.msg_queue.put(("conn_state", None, ""))

    def _sane_find_matching_uri(self, target_uri):
        """Busca el URI actual equivalente en ``sane.get_devices()``.

        Se invoca como respaldo cuando un índice dinámico de ``airscan:``
        (``e0``/``e1``/``e2``) cambió desde la última detección.

        Args:
            target_uri: URI seleccionado en el combobox.

        Returns:
            URI real encontrado en SANE o ``None`` si no aparece.
        """
        devices = [d[0] for d in sane.get_devices() if not d[0].startswith("v4l:")]
        if target_uri in devices:
            return target_uri
        norm_target = _normalize_device_uri(target_uri)
        for uri in devices:
            if _normalize_device_uri(uri) == norm_target:
                return uri
        want_usb = "(USB)" in target_uri
        for uri in devices:
            if ("(USB)" in uri) == want_usb and (target_uri in uri or uri in target_uri):
                return uri
        return None

    def _sane_ensure_connected(self, target_uri, force_reopen=False):
        """Asegura que exista una sesión SANE abierta para ``target_uri``.

        Si el mismo dispositivo ya está abierto y ``force_reopen`` es ``False``,
        reutiliza la conexión existente en ~0 ms sin redescubrir dispositivos.

        Args:
            target_uri: URI del escáner deseado.
            force_reopen: Si es ``True``, cierra y reabre la conexión (útil en
                reintentos tras error de sesión).

        Returns:
            ``True`` si el dispositivo quedó abierto y listo, ``False`` si falló.
        """
        same_device = (
            self._sane_dev is not None
            and self._sane_uri is not None
            and (
                self._sane_uri == target_uri
                or _normalize_device_uri(self._sane_uri) == _normalize_device_uri(target_uri)
            )
        )
        if same_device and not force_reopen:
            return True

        if self._sane_dev is not None:
            self._sane_close_device(silent=True)

        t0 = time.monotonic()
        self.msg_queue.put(("status", "Conectando escáner..."))
        self.msg_queue.put(("log", f">> Abriendo conexión persistente con: {target_uri}"))

        opened_uri = target_uri
        try:
            self._sane_dev = sane.open(target_uri)
        except Exception as first_err:
            # Si falló abrir directo (p. ej. cambió e0 -> e1 en airscan), busca el URI actual.
            self.msg_queue.put((
                "log",
                f">> No abrió directo ({first_err}); buscando URI actual en SANE..."
            ))
            try:
                resolved = self._sane_find_matching_uri(target_uri)
                if not resolved:
                    self.msg_queue.put(("log", ">> No se encontró el escáner. Tocá 'Detectar'."))
                    self.msg_queue.put(("conn_state", None, ""))
                    return False
                opened_uri = resolved
                self._sane_dev = sane.open(opened_uri)
            except Exception as second_err:
                self.msg_queue.put(("log", f">> Error abriendo escáner: {second_err}"))
                self.msg_queue.put(("conn_state", None, ""))
                return False

        self._sane_uri = opened_uri
        elapsed = time.monotonic() - t0
        bc_info = self._inspect_bc_ranges(self._sane_dev)
        self.msg_queue.put((
            "log",
            f">> Conectado en {elapsed:.1f} s ({opened_uri}). "
            "La conexión queda abierta para las próximas páginas."
        ))
        self.msg_queue.put(("conn_state", opened_uri, bc_info))
        return True

    @staticmethod
    def _inspect_bc_ranges(dev):
        """Lee los rangos reales de brillo y contraste del escáner conectado."""
        b_rng = _format_option_range(_get_sane_option(dev, "brightness"))
        c_rng = _format_option_range(_get_sane_option(dev, "contrast"))
        parts = []
        if b_rng:
            parts.append(f"B:{b_rng}")
        if c_rng:
            parts.append(f"C:{c_rng}")
        return f"({', '.join(parts)})" if parts else "(B/C no reportado)"

    def _sane_do_detect(self):
        """Ejecuta ``sane.get_devices()`` excluyendo webcams ``v4l:``."""
        t0 = time.monotonic()
        try:
            raw = sane.get_devices()
            found = [d[0] for d in raw if not d[0].startswith("v4l:")]
            elapsed = time.monotonic() - t0
            self.msg_queue.put(("log", f">> Detección completada en {elapsed:.1f} s."))
            self.msg_queue.put(("devices", found))
        except Exception as e:
            self.msg_queue.put(("log", f">> Error detectando dispositivos: {e}"))
            self.msg_queue.put(("devices", []))

    def _apply_sane_options(self, dev, params):
        """Configura modo, resolución, área y brillo/contraste sobre el dispositivo abierto.

        Ajusta automáticamente los valores a los límites reales reportados por
        el escáner para evitar errores ``SANE: Invalid argument``.

        Args:
            dev: Dispositivo SANE abierto.
            params: Diccionario con los parámetros capturados de la UI.
        """
        # 1. Modo de color.
        mode_val = _resolve_mode_value(dev, params["mode"])
        try:
            dev.mode = mode_val
        except Exception as e:
            self.msg_queue.put(("log", f">> Aviso: no se pudo fijar modo '{mode_val}': {e}"))

        # 2. Resolución (DPI).
        dpi_opt = _get_sane_option(dev, "resolution")
        dpi_val = _clamp_to_constraint(
            params["dpi"], dpi_opt.constraint if dpi_opt is not None else None
        )
        try:
            dev.resolution = int(dpi_val)
        except Exception as e:
            self.msg_queue.put(("log", f">> Aviso: no se pudo fijar DPI {dpi_val}: {e}"))

        # 3. Área de escaneo en mm (acotada a la cama física del escáner).
        tlx_opt = _get_sane_option(dev, "tl_x")
        tly_opt = _get_sane_option(dev, "tl_y")
        brx_opt = _get_sane_option(dev, "br_x")
        bry_opt = _get_sane_option(dev, "br_y")

        if all(o is not None for o in (tlx_opt, tly_opt, brx_opt, bry_opt)):
            size = params["size"]
            if size == "Completo (cama entera)":
                tlx = tlx_opt.constraint[0] if isinstance(tlx_opt.constraint, tuple) else 0.0
                tly = tly_opt.constraint[0] if isinstance(tly_opt.constraint, tuple) else 0.0
                brx = brx_opt.constraint[1] if isinstance(brx_opt.constraint, tuple) else 215.9
                bry = bry_opt.constraint[1] if isinstance(bry_opt.constraint, tuple) else 297.0
            elif size == "Personalizado (mm)":
                tlx, tly, brx, bry = params["area"]
            else:
                w_mm, h_mm = PAPER_DIMENSIONS_MM.get(size, (210.0, 297.0))
                tlx, tly, brx, bry = 0.0, 0.0, w_mm, h_mm

            tlx = _clamp_to_constraint(tlx, tlx_opt.constraint)
            tly = _clamp_to_constraint(tly, tly_opt.constraint)
            brx = _clamp_to_constraint(brx, brx_opt.constraint)
            bry = _clamp_to_constraint(bry, bry_opt.constraint)

            try:
                dev.tl_x = tlx
                dev.tl_y = tly
                dev.br_x = brx
                dev.br_y = bry
            except Exception as e:
                self.msg_queue.put(("log", f">> Aviso ajustando área ({tlx},{tly},{brx},{bry}): {e}"))

        # 4. Brillo y contraste opcionales.
        if params["use_bc"]:
            for opt_name, key in (("brightness", "brightness"), ("contrast", "contrast")):
                raw_val = params[key]
                opt = _get_sane_option(dev, opt_name)
                if raw_val is not None and opt is not None:
                    val = _clamp_to_constraint(raw_val, opt.constraint)
                    try:
                        setattr(dev, opt_name, val)
                    except Exception as e:
                        self.msg_queue.put(("log", f">> Aviso fijando {opt_name}={val}: {e}"))

        parts = [f"modo={mode_val}", f"dpi={int(dpi_val)}"]
        if all(o is not None for o in (tlx_opt, tly_opt, brx_opt, bry_opt)):
            parts.append(f"área={tlx:.1f},{tly:.1f}..{brx:.1f},{bry:.1f}mm")
        if params["use_bc"]:
            parts.append(f"B={params['brightness']}, C={params['contrast']}")
        return ", ".join(parts)

    def _save_scanned_image(self, img, params):
        """Aplica escala opcional y guarda el objeto ``PIL.Image`` en el formato pedido.

        Args:
            img: Imagen devuelta por ``dev.snap()``.
            params: Diccionario con ruta de salida, formato, DPI y escala.
        """
        out_file = params["out_file"]
        fmt = params["fmt"]
        dpi = params["dpi"]
        resize_pct = params["resize"]

        work = img
        try:
            if resize_pct != 100:
                new_w = max(1, int(round(work.width * resize_pct / 100.0)))
                new_h = max(1, int(round(work.height * resize_pct / 100.0)))
                resized = work.resize((new_w, new_h), RESAMPLE_LANCZOS)
                if work is not img:
                    work.close()
                work = resized

            if fmt in ("PDF Multipágina", "PNG"):
                work.save(out_file, format="PNG", dpi=(dpi, dpi))
            elif fmt == "JPG":
                rgb = work.convert("RGB") if work.mode != "RGB" else work
                try:
                    rgb.save(out_file, format="JPEG", quality=95, dpi=(dpi, dpi))
                finally:
                    if rgb is not work:
                        rgb.close()
            elif fmt == "PDF (1 página)":
                rgb = work.convert("RGB") if work.mode != "RGB" else work
                try:
                    rgb.save(out_file, format="PDF", resolution=float(dpi))
                finally:
                    if rgb is not work:
                        rgb.close()
        finally:
            if work is not img:
                work.close()
            img.close()

    def _sleep_cancelable(self, seconds):
        """Espera ``seconds`` segundos verificando cancelaciones cada 100 ms."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.cancel_requested:
                break
            time.sleep(0.1)

    def _sane_do_scan(self, params):
        """Ejecuta el escaneo reutilizando la conexión abierta, con reintento automático.

        En el intento 1 reutiliza la conexión persistente (si ya estaba abierta).
        Si ocurre cualquier error no cancelado por el usuario, cierra y reabre
        la sesión en el intento 2 para recuperarse de cortes USB o sesiones
        eSCL caducadas.

        Args:
            params: Diccionario con dispositivo, opciones de escaneo y destino.
        """
        out_file = params["out_file"]
        fmt = params["fmt"]
        target_uri = params["device"]
        ok = False
        last_err = ""

        for attempt in range(1, MAX_SCAN_ATTEMPTS + 1):
            if self.cancel_requested:
                break

            force_reopen = attempt > 1
            if attempt > 1:
                if os.path.exists(out_file):
                    try:
                        os.remove(out_file)
                    except OSError:
                        pass
                self.msg_queue.put((
                    "log",
                    f">> Falló el intento {attempt - 1}/{MAX_SCAN_ATTEMPTS} ({last_err}); "
                    f"reconectando y reintentando ({attempt}/{MAX_SCAN_ATTEMPTS})...",
                ))
                self.msg_queue.put(("status", f"Reintentando ({attempt}/{MAX_SCAN_ATTEMPTS})..."))
                self._sleep_cancelable(RETRY_DELAY_SECONDS)
                if self.cancel_requested:
                    break

            if not self._sane_ensure_connected(target_uri, force_reopen=force_reopen):
                last_err = "No se pudo abrir el dispositivo"
                continue

            if self.cancel_requested:
                break

            try:
                t_scan = time.monotonic()
                self.msg_queue.put(("status", "Escaneando hoja..."))
                applied_summary = self._apply_sane_options(self._sane_dev, params)
                self.msg_queue.put(("log", f">> Parámetros aplicados: {applied_summary}"))
                # En python3-sane, start() debe llamarse antes de snap();
                # llamar snap() directo sin start() devuelve "Invalid argument".
                self._sane_dev.start()
                img = self._sane_dev.snap()
                scan_secs = time.monotonic() - t_scan

                if self.cancel_requested:
                    img.close()
                    break

                self.msg_queue.put(("status", "Guardando imagen..."))
                w, h = img.size
                self._save_scanned_image(img, params)
                self.msg_queue.put((
                    "log",
                    f">> Escaneado en {scan_secs:.1f} s ({w}×{h} px, conexión reutilizada)."
                ))
                ok = os.path.isfile(out_file)
                if ok:
                    break
            except Exception as e:
                last_err = str(e)
                self.msg_queue.put(("log", f">> Error SANE en intento {attempt}: {last_err}"))
                # Si el dispositivo quedó en estado inconsistente, se cerrará al reintentar.

        self.msg_queue.put(("scan_done", ok, out_file, fmt, last_err))

    # =========================================================================
    # Acciones disparadas desde la interfaz (hilo principal)
    # =========================================================================

    def _on_device_changed(self, _event=None):
        """Cierra la conexión abierta si el usuario selecciona otro escáner distinto."""
        selected = self.device_var.get().strip()
        if (
            self.connected_uri
            and not self.busy
            and _normalize_device_uri(selected) != _normalize_device_uri(self.connected_uri)
        ):
            self._set_busy(True, status="Desconectando...", indeterminate=True)
            self.sane_cmd_queue.put(("disconnect",))

    def _on_conn_state(self, uri, bc_info):
        """Actualiza el indicador visual de conexión y el botón Conectar/Desconectar."""
        self.connected_uri = uri
        if uri:
            self.conn_dot.config(fg="#2e9e44")
            self.conn_label_var.set(f"Conectado: {uri}")
            self.connect_btn.config(text="Desconectar")
            self.bc_range_var.set(bc_info)
            if self.device_var.get().strip() != uri:
                self.device_var.set(uri)
        else:
            self.conn_dot.config(fg="#888888")
            self.conn_label_var.set(
                "Desconectado (se conecta al escanear y queda abierto entre hojas)"
            )
            self.connect_btn.config(text="Conectar")
            self.bc_range_var.set("")
        self._update_buttons()

    def toggle_connection(self):
        """Abre o cierra manualmente la conexión persistente con el escáner."""
        if not HAS_SANE or self.busy:
            return
        if self.connected_uri:
            self._set_busy(True, status="Desconectando...", indeterminate=True)
            self.sane_cmd_queue.put(("disconnect",))
        else:
            uri = self.device_var.get().strip()
            if not uri:
                messagebox.showwarning("Falta dispositivo", "Seleccioná o escribí el URI del escáner.")
                return
            self._set_busy(True, status="Conectando...", indeterminate=True)
            self.sane_cmd_queue.put(("connect", uri))

    def detect_devices(self):
        """Solicita al worker de SANE listar todos los escáneres disponibles."""
        if not HAS_SANE or self.busy:
            return
        self._set_busy(True, status="Buscando escáneres...", indeterminate=True)
        self._append_log(">> Buscando dispositivos en SANE...")
        self.sane_cmd_queue.put(("detect",))

    def _on_devices_detected(self, found):
        """Actualiza el combobox de dispositivos tras ``sane.get_devices()``."""
        self._set_busy(False, status="Listo")
        if found:
            self.device_combo["values"] = found
            # Preserva la selección actual si sigue existiendo; si no, prioriza USB.
            current = self.device_var.get().strip()
            if current not in found:
                usb_first = [u for u in found if "(USB)" in u]
                self.device_var.set(usb_first[0] if usb_first else found[0])
            self._append_log(f">> Encontrados {len(found)} escáner(es).")
        else:
            self._append_log(">> No se detectaron escáneres nuevos.")

    def _collect_scan_params(self, out_file, fmt):
        """Lee y valida todos los parámetros actuales de la UI antes de escanear."""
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
            except ValueError:
                raise ValueError("Las coordenadas personalizadas en mm deben ser numéricas.")

        brightness = None
        contrast = None
        if self.use_bc_var.get():
            if self.bright_var.get().strip():
                try:
                    brightness = float(self.bright_var.get().strip())
                except ValueError:
                    raise ValueError("El valor de Brillo debe ser numérico.")
            if self.contrast_var.get().strip():
                try:
                    contrast = float(self.contrast_var.get().strip())
                except ValueError:
                    raise ValueError("El valor de Contraste debe ser numérico.")

        return {
            "device": self.device_var.get().strip(),
            "mode": self.mode_label_map[self.mode_var.get()],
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

    def start_scan(self):
        """Encola una solicitud de escaneo en el worker persistente de SANE."""
        if not HAS_SANE or self.busy:
            return
        if not self.device_var.get().strip():
            messagebox.showwarning("Falta dispositivo", "Seleccioná o escribí el URI del escáner.")
            return

        fmt = self.format_var.get()
        folder = self.dir_var.get().strip()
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

        self.cancel_requested = False
        self._set_busy(True, status="Iniciando escaneo...", indeterminate=True)
        self.sane_cmd_queue.put(("scan", params))

    def _on_scan_done(self, ok, out_file, fmt, last_err):
        """Callback en hilo principal al finalizar el escaneo."""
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
                self._append_log(f">> Guardado en: {out_file}")
                if fmt in ("PNG", "JPG"):
                    self._request_preview(out_file)
                if self.open_after_var.get():
                    subprocess.Popen(
                        ["xdg-open", out_file],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
        else:
            self._append_log(f">> Error de escaneo: {last_err}")
            messagebox.showerror("Error de escaneo", f"Falló el escaneo SANE.\n{last_err}")

    def cancel_scan(self):
        """Solicita cancelar el escaneo en curso invocando ``sane_cancel``."""
        self.cancel_requested = True
        self.status_var.set("Cancelando...")
        dev = self._sane_dev
        if dev is not None:
            try:
                dev.cancel()
            except Exception:
                pass

    # =========================================================================
    # Vista previa en miniatura, rotación y descarte
    # =========================================================================

    def _request_preview(self, path, caption=None):
        """Lanza la generación en segundo plano de una miniatura para ``path``."""
        if not path or not os.path.isfile(path):
            self._clear_preview()
            return
        self.last_preview_file = path
        self.preview_info_var.set(caption or os.path.basename(path))
        threading.Thread(target=self._worker_preview, args=(path, caption), daemon=True).start()

    def _worker_preview(self, path, caption):
        """Hilo worker: genera miniatura PNG en base64 para ``tk.PhotoImage`` nativo."""
        try:
            with Image.open(path) as im:
                orig_size = im.size
                thumb = im.copy()
            thumb.thumbnail((268, 390), RESAMPLE_BILINEAR)
            buf = io.BytesIO()
            thumb.save(buf, format="PNG")
            thumb.close()
            b64_data = base64.b64encode(buf.getvalue()).decode("ascii")
            label = caption or os.path.basename(path)
            info = f"{label} ({orig_size[0]}×{orig_size[1]} px)"
            self.msg_queue.put(("preview_ready", path, b64_data, info))
        except Exception as e:
            self.msg_queue.put(("log", f">> No se pudo generar vista previa: {e}"))

    def _apply_preview(self, path, b64_data, info):
        """Renderiza la miniatura si corresponde al archivo activo."""
        if path != self.last_preview_file:
            return
        try:
            photo = tk.PhotoImage(data=b64_data)
            self.preview_photo = photo
            self.preview_label.config(image=photo, text="")
            self.preview_info_var.set(info)
        except Exception as e:
            self._append_log(f">> Error mostrando miniatura: {e}")
        self._update_buttons()

    def _clear_preview(self):
        """Limpia la miniatura actual."""
        self.last_preview_file = None
        self.preview_photo = None
        self.preview_label.config(image="", text="Escaneá una hoja para\nver la miniatura acá")
        self.preview_info_var.set("Sin vista previa")
        self._update_buttons()

    def rotate_last(self, angle):
        """Inicia la rotación exacta en ±90° del archivo en vista previa."""
        if self.busy or not self.last_preview_file or not os.path.isfile(self.last_preview_file):
            return
        path = self.last_preview_file
        self._set_busy(True, status="Rotando imagen...", indeterminate=True)
        threading.Thread(target=self._worker_rotate, args=(path, angle), daemon=True).start()

    def _worker_rotate(self, path, angle):
        """Hilo worker: transpone la imagen ±90° y la sobrescribe en disco."""
        try:
            op = TRANSPOSE_ROTATE_90 if angle > 0 else TRANSPOSE_ROTATE_270
            with Image.open(path) as im:
                rotated = im.transpose(op)
                ext = os.path.splitext(path)[1].lower()
                if ext in (".jpg", ".jpeg"):
                    if rotated.mode != "RGB":
                        rotated = rotated.convert("RGB")
                    rotated.save(path, format="JPEG", quality=95)
                else:
                    rotated.save(path)
                rotated.close()
            self.msg_queue.put(("rotate_done", True, path, None))
        except Exception as e:
            self.msg_queue.put(("rotate_done", False, path, str(e)))

    def _on_rotate_done(self, ok, path, err):
        """Callback en hilo principal al terminar la rotación."""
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

    def discard_last_page(self):
        """Descarta la última página de la cola multipágina y retrocede la vista previa."""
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

    # =========================================================================
    # Armado de PDF multipágina y utilidades
    # =========================================================================

    def _next_filename(self, folder, base, ext):
        """Calcula el siguiente nombre correlativo ``<base>_NNN.<ext>`` sin sobrescribir."""
        os.makedirs(folder, exist_ok=True)
        existing = glob.glob(os.path.join(folder, f"{base}_*.{ext}"))
        max_num = 0
        pattern = re.compile(rf"^{re.escape(base)}_(\d+)\.{re.escape(ext)}$")
        for f in existing:
            m = pattern.match(os.path.basename(f))
            if m:
                max_num = max(max_num, int(m.group(1)))
        return os.path.join(folder, f"{base}_{max_num + 1:03d}.{ext}")

    def save_multipage_pdf(self):
        """Inicia la exportación en segundo plano de la cola multipágina a un PDF."""
        if not self.multipage_files or self.busy:
            return
        folder = self.dir_var.get().strip()
        base = self.name_var.get().strip() or "escaneo"
        pdf_path = self._next_filename(folder, base, "pdf")
        dpi = float(self.dpi_var.get())
        files_copy = list(self.multipage_files)

        self._set_busy(True, status="Generando PDF...", indeterminate=True)
        threading.Thread(
            target=self._worker_save_pdf, args=(files_copy, pdf_path, dpi), daemon=True
        ).start()

    def _worker_save_pdf(self, files, pdf_path, dpi):
        """Hilo worker: empaqueta las imágenes en un PDF (``img2pdf`` o respaldo Pillow)."""
        try:
            saved_with_img2pdf = False
            if HAS_IMG2PDF:
                try:
                    with open(pdf_path, "wb") as f:
                        f.write(img2pdf.convert(files))
                    saved_with_img2pdf = True
                except Exception:
                    saved_with_img2pdf = False

            if not saved_with_img2pdf:
                images = []
                try:
                    for p in files:
                        with Image.open(p) as im:
                            images.append(im.convert("RGB") if im.mode != "RGB" else im.copy())
                    images[0].save(
                        pdf_path,
                        "PDF",
                        resolution=dpi,
                        save_all=True,
                        append_images=images[1:],
                    )
                finally:
                    for im in images:
                        im.close()

            self.msg_queue.put(("pdf_done", True, pdf_path, len(files)))
        except Exception as e:
            self.msg_queue.put(("pdf_done", False, pdf_path, str(e)))

    def _on_pdf_done(self, ok, pdf_path, info):
        """Callback en hilo principal al concluir la generación del PDF."""
        self._set_busy(False, status="Listo")
        if ok:
            self._append_log(f">> PDF guardado ({info} págs): {pdf_path}")
            self.clear_multipage(silent=True)
            if self.open_after_var.get():
                subprocess.Popen(
                    ["xdg-open", pdf_path],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                messagebox.showinfo("PDF guardado", f"Archivo creado:\n{pdf_path}")
        else:
            self._append_log(f">> Error al crear PDF: {info}")
            messagebox.showerror("Error al crear PDF", str(info))

    def clear_multipage(self, silent=False):
        """Elimina los archivos temporales de la cola multipágina y limpia la vista previa."""
        for f in self.multipage_files:
            if os.path.exists(f):
                os.remove(f)
        self.multipage_files.clear()
        self._clear_preview()
        if not silent:
            self._append_log(">> Cola multipágina vaciada.")

    def _toggle_custom_area(self, _event=None):
        """Muestra u oculta las coordenadas personalizadas en mm."""
        if self.size_var.get() == "Personalizado (mm)":
            self.area_frame.grid()
        else:
            self.area_frame.grid_remove()

    def _toggle_bc(self):
        """Habilita o deshabilita las entradas de brillo y contraste."""
        state = "normal" if self.use_bc_var.get() else "disabled"
        self.bright_entry.config(state=state)
        self.contrast_entry.config(state=state)

    def _toggle_multipage_ui(self, _event=None):
        """Adapta los botones según el formato sea multipágina o archivo único."""
        is_multi = self.format_var.get() == "PDF Multipágina"
        if is_multi:
            self.scan_btn.config(text="Escanear página (agregar al PDF)")
            self.save_pdf_btn.pack(side="left", padx=(0, 6))
            self.clear_pdf_btn.pack(side="left")
        else:
            self.scan_btn.config(text="Escanear y guardar archivo")
            self.save_pdf_btn.pack_forget()
            self.clear_pdf_btn.pack_forget()
        self._update_buttons()

    def _set_busy(self, busy, status="Listo", indeterminate=False):
        """Actualiza el indicador de actividad y la barra de progreso."""
        self.busy = busy
        self.status_var.set(status)
        if busy and indeterminate:
            self.progress.config(mode="indeterminate", value=0)
            self.progress.start(15)
        else:
            self.progress.stop()
            self.progress.config(mode="determinate", value=0)
        self._update_buttons()

    def _update_buttons(self):
        """Sincroniza el estado de todos los botones con el estado actual."""
        count = len(self.multipage_files)
        sane_ok = HAS_SANE and not self.busy
        can_rotate = (
            not self.busy
            and self.last_preview_file is not None
            and os.path.isfile(self.last_preview_file)
            and os.path.splitext(self.last_preview_file)[1].lower() in (".png", ".jpg", ".jpeg")
        )
        self.scan_btn.config(state="normal" if sane_ok else "disabled")
        self.connect_btn.config(state="normal" if sane_ok else "disabled")
        self.detect_btn.config(state="normal" if sane_ok else "disabled")
        self.cancel_btn.config(state="normal" if (self.busy and HAS_SANE) else "disabled")
        self.save_pdf_btn.config(
            text=f"Guardar PDF ({count} págs)",
            state="normal" if (count > 0 and not self.busy) else "disabled",
        )
        self.clear_pdf_btn.config(state="normal" if (count > 0 and not self.busy) else "disabled")
        self.rot_left_btn.config(state="normal" if can_rotate else "disabled")
        self.rot_right_btn.config(state="normal" if can_rotate else "disabled")
        self.discard_last_btn.config(state="normal" if (count > 0 and not self.busy) else "disabled")

    def choose_dir(self):
        """Abre el selector de carpeta destino."""
        folder = filedialog.askdirectory(initialdir=self.dir_var.get())
        if folder:
            self.dir_var.set(folder)

    def open_output_dir(self):
        """Abre la carpeta de salida en el gestor de archivos del sistema."""
        path = self.dir_var.get()
        if os.path.isdir(path):
            subprocess.Popen(
                ["xdg-open", path],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def _on_close(self):
        """Cancela operaciones, cierra la sesión SANE de forma ordenada y borra temporales."""
        self.cancel_requested = True
        dev = self._sane_dev
        if dev is not None:
            try:
                dev.cancel()
            except Exception:
                pass
        if self._sane_thread is not None and self._sane_thread.is_alive():
            self.sane_cmd_queue.put(("shutdown",))
            self._sane_thread.join(timeout=2.0)
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.destroy()


if __name__ == "__main__":
    app = HPScanGUI()
    app.mainloop()
