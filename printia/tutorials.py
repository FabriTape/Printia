"""Sistema de tutoriales en dos niveles para Printia (0 MB extra en reposo).

Incluye:
1. Recorrido inicial de 5 pasos en ventana flotante ('Recorrido inicial de Printia')
   con resalto azul sincronizado sobre las tarjetas reales de la interfaz.
2. Ayudas contextuales bajo demanda ('?') con titulos directos y resalto azul
   temporal de la seccion consultada.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from printia.theme import PALETTE, HighlightCard, resolve_ui_font_family

TOUR_WINDOW_TITLE = "Recorrido inicial de Printia"

TOUR_STEPS: list[dict[str, str]] = [
    {
        "zone": "device",
        "title": "1. Dispositivo y conexión persistente",
        "body": (
            "Seleccioná tu escáner o multifunción y pulsá 'Conectar'. Printia "
            "mantiene abierta la sesión local con el equipo para escanear varias "
            "hojas seguidas sin esperas de reconexión entre páginas."
        ),
    },
    {
        "zone": "profiles",
        "title": "2. Lista desplegable de perfiles",
        "body": (
            "Elegí un tamaño de hoja o tarea lista para usar (A4, Oficio/Legal, "
            "Carta, A5, B5, A6/DNI, Fotos o Cama completa). Con 'Guardar actual' "
            "podés registrar tus propias combinaciones de escaneo e impresión."
        ),
    },
    {
        "zone": "tabs",
        "title": "3. Módulos principales",
        "body": (
            "Alterná desde la barra superior entre Escanear (captura SANE), "
            "Imprimir (envío directo a CUPS con copias, rangos y doble faz) y "
            "Herramientas (rescate de cola CUPS, hoja CMYK y modo DNI en A4)."
        ),
    },
    {
        "zone": "preview",
        "title": "4. Vista previa y rotación",
        "body": (
            "Cada hoja capturada aparece sobre la mesa de vista previa para que "
            "verifiques el encuadre al instante, gires la página -90° o +90°, o "
            "descartes la última toma antes de generar el documento final."
        ),
    },
    {
        "zone": "params",
        "title": "5. Parámetros y botones de ayuda (?)",
        "body": (
            "Ajustá modo de color, resolución DPI, tamaño y brillo cuando "
            "necesites control fino. Si en cualquier momento tenés dudas sobre "
            "una sección secundaria, pulsá su botón '?' para resaltarla en azul "
            "y ver su explicación puntual."
        ),
    },
]

HELP_TOPICS: dict[str, dict[str, str]] = {
    "perfiles": {
        "zone": "profiles",
        "title": "Perfiles personalizados",
        "body": (
            "La lista desplegable reúne perfiles de fábrica calibrados por tamaño "
            "de papel real (A4, Oficio/Legal, Carta, A5, B5, A6/DNI y fotografías) "
            "junto con tus perfiles propios.\n\n"
            "Ajustá los controles de escaneo o impresión a tu gusto y pulsá "
            "'Guardar actual' para crear un perfil reutilizable en tu equipo. "
            "Con 'Eliminar' podés borrar perfiles personalizados; los perfiles "
            "de fábrica permanecen protegidos."
        ),
    },
    "parametros": {
        "zone": "params",
        "title": "Parámetros de escaneo",
        "body": (
            "Configurá cómo captura la hoja el sensor del escáner:\n\n"
            "- Color / Escala de grises / Blanco y negro: usá Escala de grises o "
            "Lineart en facturas y textos para obtener archivos livianos y nítidos.\n"
            "- Resolución (DPI): 150 DPI agiliza trámites y recibos, 300 DPI es el "
            "estándar recomendado para documentos y DNI, y 600 DPI preserva detalle "
            "en fotografías.\n"
            "- Tamaño, escala y brillo/contraste: recortan el área exacta del cristal "
            "y mejoran originales claros o con fondo agrisado."
        ),
    },
    "multipagina": {
        "zone": "actions",
        "title": "Archivo de salida y cola multipágina",
        "body": (
            "Elegí 'PDF Multipágina' cuando quieras escanear varias carillas en un "
            "mismo documento: pulsá el botón de escaneo por cada hoja para sumarlas "
            "a la cola y finalizá con 'Guardar PDF'.\n\n"
            "Si seleccionás 'PDF (1 página)', 'PNG' o 'JPG', cada captura se guarda "
            "directamente en la carpeta elegida. El registro técnico permanece "
            "oculto por defecto y puede desplegarse solo si necesitás diagnosticar "
            "la comunicación con SANE."
        ),
    },
    "impresion_cups": {
        "zone": "print_cfg",
        "title": "Impresión directa con CUPS",
        "body": (
            "Enviá archivos PDF, PNG o JPG directamente al sistema de impresión "
            "local CUPS sin abrir visores externos:\n\n"
            "- Elegí impresora, cantidad de copias y páginas específicas (por "
            "ejemplo '1-3, 5') o el documento completo.\n"
            "- Activá doble faz por borde largo o corto si tu impresora lo admite, "
            "agrupá 2 o 4 páginas por hoja para ahorrar papel y seleccioná calidad "
            "Borrador para reducir el consumo de tinta."
        ),
    },
    "cola_cups": {
        "zone": "cups_rescue",
        "title": "Cola de impresión y rescate CUPS",
        "body": (
            "Consultá en tiempo real los trabajos pendientes o activos en tus "
            "impresoras locales.\n\n"
            "- 'Cancelar seleccionado' retira un documento puntual de la fila.\n"
            "- 'Destrabar impresora' purga trabajos bloqueados tras un atasco o "
            "corte de papel y reactiva automáticamente la cola en CUPS.\n"
            "- 'Generar hoja de mantenimiento CMYK' crea un patrón liviano en A4 "
            "para verificar inyectores y alineación de color."
        ),
    },
    "herramientas_doc": {
        "zone": "doc_tools",
        "title": "Modo DNI y herramientas PDF",
        "body": (
            "Resolvé tareas habituales de oficina sin salir de Printia ni subir "
            "documentos privados a servicios web:\n\n"
            "- Modo DNI en hoja A4: toma las imágenes de frente y dorso (o las "
            "últimas dos capturas del escáner) y las centra prolijamente en una "
            "única página A4 lista para imprimir o enviar.\n"
            "- Unir documentos: combina varias imágenes o archivos PDF sueltos "
            "en un solo PDF ordenado."
        ),
    },
}


class TutorialController:
    """Coordina el recorrido inicial y las ayudas '?' con resalto azul unico."""

    def __init__(
        self,
        root: tk.Misc,
        zones: dict[str, HighlightCard] | None = None,
        on_finish_first_run: Callable[[], object] | None = None,
        on_ensure_zone_visible: Callable[[str], object] | None = None,
    ) -> None:
        self.root: tk.Misc = root
        self.zones: dict[str, HighlightCard] = dict(zones) if zones else {}
        self.on_finish_first_run: Callable[[], object] | None = on_finish_first_run
        self.on_ensure_zone_visible: Callable[[str], object] | None = (
            on_ensure_zone_visible
        )

        self.tour_window: tk.Toplevel | None = None
        self.help_window: tk.Toplevel | None = None

        self.current_step_index: int = 0
        self.current_tour_zone: str | None = None
        self.current_help_topic: str | None = None
        self.current_help_zone: str | None = None

        self.tour_title_label: tk.Label | None = None
        self.tour_badge_label: tk.Label | None = None
        self.tour_body_label: tk.Label | None = None
        self.tour_skip_btn: ttk.Button | None = None
        self.tour_prev_btn: ttk.Button | None = None
        self.tour_next_btn: ttk.Button | None = None
        self.help_close_btn: ttk.Button | None = None

    def register_zone(self, name: str, card: HighlightCard) -> None:
        """Registra una tarjeta HighlightCard para resalto sincronizado."""
        self.zones[name] = card

    def open_tour(self, start_index: int = 0) -> tk.Toplevel:
        """Abre la ventana flotante 'Recorrido inicial de Printia' en el paso indicado."""
        if self.help_window is not None:
            self._destroy_help_window_only()

        clamped_index = max(0, min(int(start_index), len(TOUR_STEPS) - 1))
        self.current_step_index = clamped_index

        if self.tour_window is not None and self._window_alive(self.tour_window):
            self.tour_window.title(TOUR_WINDOW_TITLE)
            self._render_tour_step()
            self.tour_window.deiconify()
            self.tour_window.lift()
            return self.tour_window

        ui_family = resolve_ui_font_family(self.root)
        win = tk.Toplevel(self.root)
        win.title(TOUR_WINDOW_TITLE)
        win.transient(self.root.winfo_toplevel())
        win.configure(bg=PALETTE["bg_wood"])
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close_tour)
        win.bind("<Escape>", lambda _event: self.close_tour())

        outer = tk.Frame(
            win,
            bg=PALETTE["bg_wood"],
            padx=12,
            pady=12,
        )
        outer.pack(fill=tk.BOTH, expand=True)

        card = tk.Frame(
            outer,
            bg=PALETTE["bg_card"],
            highlightbackground=PALETTE["border_wood"],
            highlightcolor=PALETTE["border_wood"],
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        card.pack(fill=tk.BOTH, expand=True)

        top_row = tk.Frame(card, bg=PALETTE["bg_card"])
        top_row.pack(fill=tk.X, pady=(0, 8))

        self.tour_title_label = tk.Label(
            top_row,
            text="",
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=(ui_family, 11, "bold"),
            anchor="w",
            justify=tk.LEFT,
            wraplength=290,
        )
        self.tour_title_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.tour_badge_label = tk.Label(
            top_row,
            text="",
            bg=PALETTE["print_bg"],
            fg=PALETTE["print_fg"],
            font=(ui_family, 9, "bold"),
            padx=8,
            pady=2,
            highlightthickness=1,
            highlightbackground=PALETTE["print_border"],
        )
        self.tour_badge_label.pack(side=tk.RIGHT, anchor="ne", padx=(8, 0))

        self.tour_body_label = tk.Label(
            card,
            text="",
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=(ui_family, 10),
            anchor="w",
            justify=tk.LEFT,
            wraplength=360,
        )
        self.tour_body_label.pack(fill=tk.BOTH, expand=True, pady=(2, 14))

        nav_row = tk.Frame(card, bg=PALETTE["bg_card"])
        nav_row.pack(fill=tk.X)

        self.tour_skip_btn = ttk.Button(
            nav_row,
            text="Saltar",
            style="Soft.TButton",
            command=self.close_tour,
        )
        self.tour_skip_btn.pack(side=tk.LEFT)

        self.tour_next_btn = ttk.Button(
            nav_row,
            text="Siguiente",
            style="PrimaryPrint.TButton",
            command=self.next_step,
        )
        self.tour_next_btn.pack(side=tk.RIGHT)

        self.tour_prev_btn = ttk.Button(
            nav_row,
            text="Anterior",
            style="Soft.TButton",
            command=self.prev_step,
        )
        self.tour_prev_btn.pack(side=tk.RIGHT, padx=(0, 8))

        self.tour_window = win
        self._render_tour_step()
        self._position_side_window(win, width=410)
        return win

    def go_to_step(self, index: int) -> None:
        """Salta a un paso especifico (0..4) del recorrido inicial."""
        if not TOUR_STEPS:
            return
        self.current_step_index = max(0, min(int(index), len(TOUR_STEPS) - 1))
        if self.help_window is not None:
            self._destroy_help_window_only()
        self._render_tour_step()

    def next_step(self) -> None:
        """Avanza al siguiente paso o finaliza al completar el paso 5."""
        if self.current_step_index + 1 >= len(TOUR_STEPS):
            self.close_tour()
            return
        self.go_to_step(self.current_step_index + 1)

    def prev_step(self) -> None:
        """Retrocede al paso anterior del recorrido inicial."""
        if self.current_step_index <= 0:
            return
        self.go_to_step(self.current_step_index - 1)

    def close_tour(self) -> None:
        """Cierra el recorrido inicial, limpia resaltos y registra primera ejecucion."""
        was_open = self.tour_window is not None
        win = self.tour_window
        self.tour_window = None
        self.current_tour_zone = None

        self.tour_title_label = None
        self.tour_badge_label = None
        self.tour_body_label = None
        self.tour_skip_btn = None
        self.tour_prev_btn = None
        self.tour_next_btn = None

        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass

        if (
            self.help_window is not None
            and self._window_alive(self.help_window)
            and self.current_help_zone is not None
        ):
            self._highlight_only(self.current_help_zone)
        else:
            self._clear_all_highlights()

        if was_open and self.on_finish_first_run is not None:
            self.on_finish_first_run()

    def open_help(self, topic_key: str) -> tk.Toplevel:
        """Abre una ventana compacta de ayuda '?' y resalta en azul su seccion."""
        if topic_key not in HELP_TOPICS:
            raise KeyError(f"Tema de ayuda desconocido: {topic_key}")

        topic = HELP_TOPICS[topic_key]
        if self.help_window is not None:
            self._destroy_help_window_only()

        ui_family = resolve_ui_font_family(self.root)
        win = tk.Toplevel(self.root)
        win.title(topic["title"])
        win.transient(self.root.winfo_toplevel())
        win.configure(bg=PALETTE["bg_wood"])
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close_help)
        win.bind("<Escape>", lambda _event: self.close_help())

        outer = tk.Frame(
            win,
            bg=PALETTE["bg_wood"],
            padx=12,
            pady=12,
        )
        outer.pack(fill=tk.BOTH, expand=True)

        card = tk.Frame(
            outer,
            bg=PALETTE["bg_card"],
            highlightbackground=PALETTE["border_wood"],
            highlightcolor=PALETTE["border_wood"],
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        card.pack(fill=tk.BOTH, expand=True)

        header_label = tk.Label(
            card,
            text=topic["title"],
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_primary"],
            font=(ui_family, 11, "bold"),
            anchor="w",
            justify=tk.LEFT,
            wraplength=360,
        )
        header_label.pack(fill=tk.X, pady=(0, 8))

        body_label = tk.Label(
            card,
            text=topic["body"],
            bg=PALETTE["bg_card"],
            fg=PALETTE["text_secondary"],
            font=(ui_family, 10),
            anchor="w",
            justify=tk.LEFT,
            wraplength=360,
        )
        body_label.pack(fill=tk.BOTH, expand=True, pady=(0, 14))

        footer = tk.Frame(card, bg=PALETTE["bg_card"])
        footer.pack(fill=tk.X)

        self.help_close_btn = ttk.Button(
            footer,
            text="Cerrar",
            style="PrimaryPrint.TButton",
            command=self.close_help,
        )
        self.help_close_btn.pack(side=tk.RIGHT)

        self.help_window = win
        self.current_help_topic = topic_key
        self.current_help_zone = topic["zone"]

        # Pausa cualquier resalto del tour y resalta en azul solo esta seccion
        self._highlight_only(self.current_help_zone)
        self._position_side_window(win, width=410)
        return win

    def close_help(self) -> None:
        """Cierra la ayuda '?' y restaura el resalto del recorrido si sigue abierto."""
        self._destroy_help_window_only()

        if (
            self.tour_window is not None
            and self._window_alive(self.tour_window)
            and self.current_tour_zone is not None
        ):
            self._highlight_only(self.current_tour_zone)
        else:
            self._clear_all_highlights()

    def _destroy_help_window_only(self) -> None:
        win = self.help_window
        self.help_window = None
        self.current_help_topic = None
        self.current_help_zone = None
        self.help_close_btn = None
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass

    def _render_tour_step(self) -> None:
        step = TOUR_STEPS[self.current_step_index]
        total = len(TOUR_STEPS)
        is_first = self.current_step_index == 0
        is_last = self.current_step_index == total - 1

        if self.tour_title_label is not None:
            self.tour_title_label.configure(text=step["title"])
        if self.tour_badge_label is not None:
            self.tour_badge_label.configure(
                text=f"{self.current_step_index + 1} / {total}"
            )
        if self.tour_body_label is not None:
            self.tour_body_label.configure(text=step["body"])
        if self.tour_prev_btn is not None:
            self.tour_prev_btn.configure(
                state=tk.DISABLED if is_first else tk.NORMAL
            )
        if self.tour_next_btn is not None:
            self.tour_next_btn.configure(
                text="Finalizar" if is_last else "Siguiente"
            )

        self.current_tour_zone = step["zone"]
        self._highlight_only(self.current_tour_zone)

    def _highlight_only(self, zone_name: str | None) -> None:
        if zone_name and self.on_ensure_zone_visible is not None:
            self.on_ensure_zone_visible(zone_name)

        for name, card in self.zones.items():
            try:
                card.set_highlighted(name == zone_name)
            except tk.TclError:
                pass

    def _clear_all_highlights(self) -> None:
        for card in self.zones.values():
            try:
                card.set_highlighted(False)
            except tk.TclError:
                pass

    @staticmethod
    def _window_alive(win: tk.Toplevel | None) -> bool:
        if win is None:
            return False
        try:
            return bool(win.winfo_exists())
        except tk.TclError:
            return False

    def _position_side_window(self, win: tk.Toplevel, width: int = 410) -> None:
        """Posiciona el Toplevel al costado de la ventana principal sin tapar la tarjeta."""
        try:
            self.root.update_idletasks()
            win.update_idletasks()

            req_h = max(220, win.winfo_reqheight())
            win_w = max(width, win.winfo_reqwidth())

            top = self.root.winfo_toplevel()
            rx = top.winfo_rootx()
            ry = top.winfo_rooty()
            rw = max(top.winfo_width(), 920)
            rh = max(top.winfo_height(), 660)
            sw = top.winfo_screenwidth()
            sh = top.winfo_screenheight()

            margin = 14
            if rx + rw + margin + win_w <= sw:
                pos_x = rx + rw + margin
                pos_y = max(20, min(ry + 48, sh - req_h - 20))
            elif rx - margin - win_w >= 0:
                pos_x = rx - margin - win_w
                pos_y = max(20, min(ry + 48, sh - req_h - 20))
            else:
                pos_x = max(16, min(rx + rw - win_w - 20, sw - win_w - 16))
                pos_y = max(16, min(ry + rh - req_h - 24, sh - req_h - 16))

            win.geometry(f"{win_w}x{req_h}+{pos_x}+{pos_y}")
        except tk.TclError:
            pass


__all__ = [
    "HELP_TOPICS",
    "TOUR_STEPS",
    "TOUR_WINDOW_TITLE",
    "TutorialController",
]
