"""Motor persistente y thread-safe de escaneo sobre ``libsane`` (``python3-sane``).

Extraído y preservado de ``hp_scan_gui.py`` para **Printia**:
- Mantiene un único hilo daemon dedicado a todas las llamadas de ``libsane``
  (``init``, ``get_devices``, ``open``, ``start``, ``snap``, ``close``, ``exit``),
  ya que SANE no es *thread-safe*.
- Conserva la conexión abierta entre páginas para eliminar el tiempo muerto de
  redescubrimiento USB / eSCL (AirScan) / HPLIP.
- Comunica eventos estructurados al hilo principal mediante ``msg_queue`` sin
  tocar jamás widgets de Tkinter ni abrir conexiones externas a internet.
- Cierra de inmediato todos los descriptores ``PIL.Image`` tras guardar cada
  página para mantener el consumo de RAM al mínimo.
"""

from __future__ import annotations

import importlib.util
import os
import queue
import re
import threading
import time
from typing import Any

try:
    import sane
    HAS_SANE = True
except ImportError:
    sane = None  # type: ignore[assignment]
    HAS_SANE = False

# Detección liviana sin cargar img2pdf/pikepdf (~20 MB) en el arranque en reposo.
HAS_IMG2PDF: bool = importlib.util.find_spec("img2pdf") is not None

from PIL import Image

# Compatibilidad con versiones nuevas (Pillow >= 9.1) y antiguas de Pillow.
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
TRANSPOSE_ROTATE_90 = getattr(Image, "Transpose", Image).ROTATE_90
TRANSPOSE_ROTATE_270 = getattr(Image, "Transpose", Image).ROTATE_270

# Normalización de índices dinámicos de sane-airscan (e0, e1, e2...).
AIRSCAN_ID_RE = re.compile(r"^airscan:[^:]+:")

# Parámetros de reintento automático aplicados a cada solicitud de escaneo.
MAX_SCAN_ATTEMPTS = 2       # 1 intento inicial + 1 reintento automático con reconexión.
RETRY_DELAY_SECONDS = 1.2   # Pausa entre intentos para estabilizar USB/eSCL.

# Dispositivos iniciales pre-cargados (pueden actualizarse con "Detectar").
DEFAULT_DEVICES = [
    "airscan:e0:HP Deskjet 3540 series [A79308] (USB)",
    "hpaio:/net/deskjet_3540_series?ip=192.168.1.10&queue=false",
    "airscan:e2:HP Deskjet 3540 series [A79308]",
]

# Dimensiones estándar en milímetros (ancho, alto) para recortar el área SANE.
PAPER_DIMENSIONS_MM: dict[str, tuple[float, float]] = {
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

PAPER_SIZES: list[str] = list(PAPER_DIMENSIONS_MM.keys()) + [
    "Completo (cama entera)",
    "Personalizado (mm)",
]
RESOLUTIONS: list[str] = ["75", "150", "200", "300", "600", "1200"]

# Pares (etiqueta en UI, clave lógica de modo de color).
MODES: list[tuple[str, str]] = [
    ("Color", "color"),
    ("Escala de grises", "gray"),
    ("Blanco y negro (Lineart)", "lineart"),
]

FORMATS: list[str] = ["PDF Multipágina", "PDF (1 página)", "PNG", "JPG"]


def _normalize_device_uri(uri: str) -> str:
    """Normaliza un URI de ``airscan:`` removiendo su índice dinámico.

    Args:
        uri: Cadena con el URI del dispositivo reportado por SANE.

    Returns:
        URI normalizado preservando el sufijo ``(USB)`` si está presente.
    """
    return AIRSCAN_ID_RE.sub("airscan:", (uri or "").strip())


def _get_sane_option(dev: Any, name: str) -> Any:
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


def _clamp_to_constraint(value: int | float, constraint: Any) -> int | float:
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


def _resolve_mode_value(dev: Any, logical_mode: str) -> str:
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
                return str(choice)
    return defaults.get(logical_mode, logical_mode)


def _format_option_range(opt: Any) -> str | None:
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


class SaneController:
    """Controlador persistente y thread-safe de ``libsane`` sobre un único hilo worker.

    Publica eventos estructurados en ``msg_queue``:
        - ``("log", texto)``
        - ``("status", texto)``
        - ``("conn_state", uri_o_none, bc_info)``
        - ``("devices", lista_uris)``
        - ``("connect_done", ok_bool)``
        - ``("disconnect_done",)``
        - ``("scan_done", ok_bool, out_file, fmt, last_err)``
    """

    def __init__(self, msg_queue: queue.Queue, auto_start: bool = False) -> None:
        self.msg_queue: queue.Queue = msg_queue
        self.cmd_queue: queue.Queue = queue.Queue()
        self.sane_cmd_queue: queue.Queue = self.cmd_queue

        self._lock = threading.Lock()
        self._busy: bool = False
        self.cancel_requested: bool = False

        self._sane_dev: Any = None
        self._sane_uri: str | None = None
        self._sane_initialized: bool = False
        self._thread: threading.Thread | None = None

        if auto_start:
            self.start()

    @property
    def is_busy(self) -> bool:
        """Indica si el worker de SANE está procesando una operación."""
        return self._busy

    @property
    def connected_uri(self) -> str | None:
        """Devuelve el URI actualmente abierto en SANE, o ``None`` si está desconectado."""
        return self._sane_uri

    def start(self) -> bool:
        """Inicia el hilo daemon dedicado de SANE si aún no está en ejecución."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            if not HAS_SANE:
                self.msg_queue.put((
                    "log",
                    ">> Falta el paquete 'python3-sane'. Instalalo en Debian/Ubuntu con:\n"
                    "   sudo apt install -y python3-sane",
                ))
                self.msg_queue.put(("status", "Falta python3-sane"))
                return False
            self._thread = threading.Thread(
                target=self._worker_loop,
                name="PrintiaSaneWorker",
                daemon=True,
            )
            self._thread.start()
            return True

    def detect(self) -> bool:
        """Encola la detección de escáneres SANE disponibles."""
        if not HAS_SANE or self._busy:
            return False
        if not self.start():
            return False
        self._busy = True
        self.cmd_queue.put(("detect",))
        return True

    def connect(self, uri: str) -> bool:
        """Encola la apertura persistente del escáner indicado por ``uri``."""
        clean_uri = (uri or "").strip()
        if not HAS_SANE or self._busy or not clean_uri:
            return False
        if not self.start():
            return False
        self._busy = True
        self.cmd_queue.put(("connect", clean_uri))
        return True

    def disconnect(self) -> bool:
        """Encola el cierre de la conexión SANE activa."""
        if not HAS_SANE or self._busy:
            return False
        if not self.start():
            return False
        self._busy = True
        self.cmd_queue.put(("disconnect",))
        return True

    def scan(self, params: dict[str, Any]) -> bool:
        """Encola una solicitud de escaneo con ``params`` reutilizando la sesión abierta."""
        if not HAS_SANE or self._busy:
            return False
        target_uri = str(params.get("device", "")).strip()
        out_file = str(params.get("out_file", "")).strip()
        if not target_uri or not out_file:
            return False
        if not self.start():
            return False
        self.cancel_requested = False
        self._busy = True
        self.cmd_queue.put(("scan", dict(params)))
        return True

    def cancel(self) -> None:
        """Solicita cancelar el escaneo en curso invocando ``sane_cancel``."""
        self.cancel_requested = True
        dev = self._sane_dev
        if dev is not None:
            try:
                dev.cancel()
            except Exception:
                pass

    def shutdown(self, timeout: float = 2.0) -> None:
        """Cancela operaciones activas y detiene ordenadamente el hilo worker de SANE."""
        self.cancel()
        thread = self._thread
        if thread is not None and thread.is_alive():
            self.cmd_queue.put(("shutdown",))
            thread.join(timeout=timeout)
        self._busy = False

    # =========================================================================
    # Lógica interna del hilo dedicado de SANE (monohilo estricto)
    # =========================================================================

    def _worker_loop(self) -> None:
        """Bucle principal del hilo dedicado de SANE."""
        try:
            ver = sane.init()
            self._sane_initialized = True
            self.msg_queue.put(("log", f">> SANE inicializado (ver. {ver[1]}.{ver[2]}.{ver[3]})."))
        except Exception as e:
            self._busy = False
            self.msg_queue.put(("log", f">> Error inicializando SANE: {e}"))
            return

        try:
            while True:
                cmd = self.cmd_queue.get()
                action = cmd[0]
                if action == "shutdown":
                    self._busy = False
                    break
                elif action == "detect":
                    found = self._sane_do_detect()
                    self._busy = False
                    self.msg_queue.put(("devices", found))
                elif action == "connect":
                    ok = self._sane_ensure_connected(cmd[1])
                    self._busy = False
                    self.msg_queue.put(("connect_done", ok))
                elif action == "disconnect":
                    self._sane_close_device()
                    self._busy = False
                    self.msg_queue.put(("disconnect_done",))
                elif action == "scan":
                    ok, out_file, fmt, last_err = self._sane_do_scan(cmd[1])
                    self._busy = False
                    self.msg_queue.put(("scan_done", ok, out_file, fmt, last_err))
        finally:
            self._busy = False
            self._sane_close_device(silent=True)
            if self._sane_initialized:
                try:
                    sane.exit()
                except Exception:
                    pass
                self._sane_initialized = False

    def _sane_close_device(self, silent: bool = False) -> None:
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

    def _sane_find_matching_uri(self, target_uri: str) -> str | None:
        """Busca el URI actual equivalente en ``sane.get_devices()``."""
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

    def _sane_ensure_connected(self, target_uri: str, force_reopen: bool = False) -> bool:
        """Asegura que exista una sesión SANE abierta para ``target_uri``."""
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
            self.msg_queue.put((
                "log",
                f">> No abrió directo ({first_err}); buscando URI actual en SANE...",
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
            "La conexión queda abierta para las próximas páginas.",
        ))
        self.msg_queue.put(("conn_state", opened_uri, bc_info))
        return True

    @staticmethod
    def _inspect_bc_ranges(dev: Any) -> str:
        """Lee los rangos reales de brillo y contraste del escáner conectado."""
        b_rng = _format_option_range(_get_sane_option(dev, "brightness"))
        c_rng = _format_option_range(_get_sane_option(dev, "contrast"))
        parts = []
        if b_rng:
            parts.append(f"B:{b_rng}")
        if c_rng:
            parts.append(f"C:{c_rng}")
        return f"({', '.join(parts)})" if parts else "(B/C no reportado)"

    def _sane_do_detect(self) -> list[str]:
        """Ejecuta ``sane.get_devices()`` excluyendo webcams ``v4l:``."""
        t0 = time.monotonic()
        try:
            raw = sane.get_devices()
            found = [d[0] for d in raw if not d[0].startswith("v4l:")]
            elapsed = time.monotonic() - t0
            self.msg_queue.put(("log", f">> Detección completada en {elapsed:.1f} s."))
            return found
        except Exception as e:
            self.msg_queue.put(("log", f">> Error detectando dispositivos: {e}"))
            return []

    def _apply_sane_options(self, dev: Any, params: dict[str, Any]) -> str:
        """Configura modo, resolución, área y brillo/contraste sobre el dispositivo abierto."""
        logical_mode = str(params.get("mode", "color"))
        dpi_req = int(params.get("dpi", 300))
        size = str(params.get("size", "a4"))
        use_bc = bool(params.get("use_bc", False))

        # 1. Modo de color.
        mode_val = _resolve_mode_value(dev, logical_mode)
        try:
            dev.mode = mode_val
        except Exception as e:
            self.msg_queue.put(("log", f">> Aviso: no se pudo fijar modo '{mode_val}': {e}"))

        # 2. Resolución (DPI).
        dpi_opt = _get_sane_option(dev, "resolution")
        dpi_val = _clamp_to_constraint(
            dpi_req, dpi_opt.constraint if dpi_opt is not None else None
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

        tlx = tly = 0.0
        brx, bry = 210.0, 297.0
        has_area_opts = all(o is not None for o in (tlx_opt, tly_opt, brx_opt, bry_opt))

        if has_area_opts:
            if size == "Completo (cama entera)":
                tlx = tlx_opt.constraint[0] if isinstance(tlx_opt.constraint, tuple) else 0.0
                tly = tly_opt.constraint[0] if isinstance(tly_opt.constraint, tuple) else 0.0
                brx = brx_opt.constraint[1] if isinstance(brx_opt.constraint, tuple) else 215.9
                bry = bry_opt.constraint[1] if isinstance(bry_opt.constraint, tuple) else 297.0
            elif size == "Personalizado (mm)":
                tlx, tly, brx, bry = params.get("area", (0.0, 0.0, 210.0, 297.0))
            else:
                w_mm, h_mm = PAPER_DIMENSIONS_MM.get(size.lower(), (210.0, 297.0))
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
        if use_bc:
            for opt_name, key in (("brightness", "brightness"), ("contrast", "contrast")):
                raw_val = params.get(key)
                opt = _get_sane_option(dev, opt_name)
                if raw_val is not None and opt is not None:
                    val = _clamp_to_constraint(raw_val, opt.constraint)
                    try:
                        setattr(dev, opt_name, val)
                    except Exception as e:
                        self.msg_queue.put(("log", f">> Aviso fijando {opt_name}={val}: {e}"))

        parts = [f"modo={mode_val}", f"dpi={int(dpi_val)}"]
        if has_area_opts:
            parts.append(f"área={tlx:.1f},{tly:.1f}..{brx:.1f},{bry:.1f}mm")
        if use_bc:
            parts.append(f"B={params.get('brightness')}, C={params.get('contrast')}")
        return ", ".join(parts)

    def _save_scanned_image(self, img: Image.Image, params: dict[str, Any]) -> None:
        """Aplica escala opcional, guarda ``img`` en disco y cierra todos los handles Pillow."""
        out_file = str(params["out_file"])
        fmt = str(params.get("fmt", params.get("format", "PNG")))
        dpi = int(params.get("dpi", 300))
        resize_pct = int(params.get("resize", 100))

        out_dir = os.path.dirname(os.path.abspath(out_file))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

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
            else:
                work.save(out_file, format="PNG", dpi=(dpi, dpi))
        finally:
            if work is not img:
                try:
                    work.close()
                except Exception:
                    pass
            try:
                img.close()
            except Exception:
                pass

    def _sleep_cancelable(self, seconds: float) -> None:
        """Espera ``seconds`` segundos verificando cancelaciones cada 100 ms."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.cancel_requested:
                break
            time.sleep(0.1)

    def _sane_do_scan(self, params: dict[str, Any]) -> tuple[bool, str, str, str]:
        """Ejecuta el escaneo reutilizando la conexión abierta, con reintento automático."""
        out_file = str(params["out_file"])
        fmt = str(params.get("fmt", params.get("format", "PNG")))
        target_uri = str(params["device"]).strip()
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

            img: Image.Image | None = None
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
                    img = None
                    break

                self.msg_queue.put(("status", "Guardando imagen..."))
                w, h = img.size
                self._save_scanned_image(img, params)
                img = None  # _save_scanned_image garantiza el cierre en finally.
                self.msg_queue.put((
                    "log",
                    f">> Escaneado en {scan_secs:.1f} s ({w}×{h} px, conexión reutilizada).",
                ))
                ok = os.path.isfile(out_file)
                if ok:
                    break
            except Exception as e:
                if img is not None:
                    try:
                        img.close()
                    except Exception:
                        pass
                last_err = str(e)
                self.msg_queue.put(("log", f">> Error SANE en intento {attempt}: {last_err}"))

        return ok, out_file, fmt, last_err
