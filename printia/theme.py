"""Sistema visual 'Lienzo & Paleta Pastel' para Printia (Tkinter / ttk).

Implementa la paleta cromatica extraida del logo oficial, estilos ttk sobre el
motor 'clam' con calculo dinamico de altura de filas para pantallas HiDPI,
tarjetas resaltables de bajo consumo de RAM y botones de ayuda contextual.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable

PALETTE: dict[str, str] = {
    "bg_canvas": "#F8FAFC",
    "bg_card": "#FFFFFF",
    "bg_preview": "#EEF2F6",
    "bg_wood": "#F7F1E8",
    "bg_highlight": "#F4F8FF",
    "border_subtle": "#E2E8F0",
    "border_wood": "#E3D2BE",
    "border_highlight": "#245DC1",
    "text_primary": "#131F3A",
    "text_secondary": "#5A6B82",
    "scan_bg": "#E3F6F5",
    "scan_border": "#9FE0DD",
    "scan_fg": "#148585",
    "print_bg": "#E6F0FD",
    "print_border": "#A9C8F7",
    "print_fg": "#245DC1",
    "tools_bg": "#FEF6DF",
    "tools_border": "#F2D488",
    "tools_fg": "#B78112",
    "alert_bg": "#FDECE9",
    "alert_border": "#F4B6AD",
    "alert_fg": "#D44D42",
    "ok_bg": "#E6F7ED",
    "ok_border": "#A3DFBE",
    "ok_fg": "#238649",
}

_PREFERRED_UI_FAMILIES: tuple[str, ...] = (
    "Inter",
    "Cantarell",
    "Noto Sans",
    "DejaVu Sans",
    "Liberation Sans",
)

_PREFERRED_MONO_FAMILIES: tuple[str, ...] = (
    "JetBrains Mono",
    "DejaVu Sans Mono",
    "Liberation Mono",
    "Monospace",
)


def resolve_ui_font_family(root: tk.Misc | None = None) -> str:
    """Selecciona la familia tipografica sans-serif disponible en el sistema."""
    try:
        available = {name.lower(): name for name in tkfont.families(root)}
        for candidate in _PREFERRED_UI_FAMILIES:
            found = available.get(candidate.lower())
            if found:
                return found
    except tk.TclError:
        pass
    return "Sans"


def resolve_mono_font_family(root: tk.Misc | None = None) -> str:
    """Selecciona la familia tipografica monoespaciada para registros tecnicos."""
    try:
        available = {name.lower(): name for name in tkfont.families(root)}
        for candidate in _PREFERRED_MONO_FAMILIES:
            found = available.get(candidate.lower())
            if found:
                return found
    except tk.TclError:
        pass
    return "Monospace"


def apply_printia_theme(root: tk.Misc) -> ttk.Style:
    """Configura el tema visual 'Lienzo & Paleta Pastel' sobre el motor clam."""
    try:
        root.configure(bg=PALETTE["bg_canvas"])
    except tk.TclError:
        pass

    ui_family = resolve_ui_font_family(root)
    font_regular = (ui_family, 10)
    font_bold = (ui_family, 10, "bold")
    font_section = (ui_family, 11, "bold")
    font_small = (ui_family, 9)

    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    # Regla estricta HiDPI: calcular rowheight dinamicamente desde linespace + 12
    metrics_font = tkfont.Font(root=root, family=ui_family, size=10)
    setattr(root, "_printia_ui_font", metrics_font)
    row_height = int(metrics_font.metrics("linespace")) + 12

    # Configurar colores de listas desplegables nativas en X11/Linux
    try:
        root.option_add("*TCombobox*Listbox.background", PALETTE["bg_card"])
        root.option_add("*TCombobox*Listbox.foreground", PALETTE["text_primary"])
        root.option_add("*TCombobox*Listbox.selectBackground", PALETTE["print_bg"])
        root.option_add("*TCombobox*Listbox.selectForeground", PALETTE["print_fg"])
        root.option_add("*TCombobox*Listbox.font", str(metrics_font))
    except tk.TclError:
        pass

    # Contenedores y etiquetas base
    style.configure(
        ".",
        background=PALETTE["bg_canvas"],
        foreground=PALETTE["text_primary"],
        font=font_regular,
    )
    style.configure("TFrame", background=PALETTE["bg_canvas"])
    style.configure("Canvas.TFrame", background=PALETTE["bg_canvas"])
    style.configure("Card.TFrame", background=PALETTE["bg_card"])
    style.configure("Wood.TFrame", background=PALETTE["bg_wood"])
    style.configure("Preview.TFrame", background=PALETTE["bg_preview"])

    style.configure(
        "TLabel",
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        font=font_regular,
    )
    style.configure(
        "Canvas.TLabel",
        background=PALETTE["bg_canvas"],
        foreground=PALETTE["text_primary"],
        font=font_regular,
    )
    style.configure(
        "Muted.TLabel",
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_secondary"],
        font=font_small,
    )
    style.configure(
        "Section.TLabel",
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        font=font_section,
    )
    style.configure(
        "TSeparator",
        background=PALETTE["border_subtle"],
    )

    # Botones por modulo pastel y acciones
    style.configure(
        "PrimaryScan.TButton",
        background=PALETTE["scan_bg"],
        foreground=PALETTE["scan_fg"],
        bordercolor=PALETTE["scan_border"],
        lightcolor=PALETTE["scan_bg"],
        darkcolor=PALETTE["scan_border"],
        focuscolor=PALETTE["scan_border"],
        relief="solid",
        borderwidth=1,
        font=font_bold,
        padding=(12, 7),
    )
    style.map(
        "PrimaryScan.TButton",
        background=[
            ("disabled", PALETTE["bg_preview"]),
            ("pressed", PALETTE["scan_border"]),
            ("active", "#CEEFEE"),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("pressed", PALETTE["text_primary"]),
            ("active", PALETTE["scan_fg"]),
        ],
        bordercolor=[
            ("disabled", PALETTE["border_subtle"]),
            ("focus", PALETTE["scan_fg"]),
        ],
    )

    style.configure(
        "PrimaryPrint.TButton",
        background=PALETTE["print_bg"],
        foreground=PALETTE["print_fg"],
        bordercolor=PALETTE["print_border"],
        lightcolor=PALETTE["print_bg"],
        darkcolor=PALETTE["print_border"],
        focuscolor=PALETTE["print_border"],
        relief="solid",
        borderwidth=1,
        font=font_bold,
        padding=(12, 7),
    )
    style.map(
        "PrimaryPrint.TButton",
        background=[
            ("disabled", PALETTE["bg_preview"]),
            ("pressed", PALETTE["print_border"]),
            ("active", "#D4E5FC"),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("pressed", PALETTE["text_primary"]),
            ("active", PALETTE["print_fg"]),
        ],
        bordercolor=[
            ("disabled", PALETTE["border_subtle"]),
            ("focus", PALETTE["print_fg"]),
        ],
    )

    style.configure(
        "PrimaryTools.TButton",
        background=PALETTE["tools_bg"],
        foreground=PALETTE["tools_fg"],
        bordercolor=PALETTE["tools_border"],
        lightcolor=PALETTE["tools_bg"],
        darkcolor=PALETTE["tools_border"],
        focuscolor=PALETTE["tools_border"],
        relief="solid",
        borderwidth=1,
        font=font_bold,
        padding=(12, 7),
    )
    style.map(
        "PrimaryTools.TButton",
        background=[
            ("disabled", PALETTE["bg_preview"]),
            ("pressed", PALETTE["tools_border"]),
            ("active", "#FCECC2"),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("pressed", PALETTE["text_primary"]),
            ("active", PALETTE["tools_fg"]),
        ],
        bordercolor=[
            ("disabled", PALETTE["border_subtle"]),
            ("focus", PALETTE["tools_fg"]),
        ],
    )

    style.configure(
        "PrimaryDark.TButton",
        background=PALETTE["text_primary"],
        foreground="#FFFFFF",
        bordercolor=PALETTE["text_primary"],
        lightcolor=PALETTE["text_primary"],
        darkcolor=PALETTE["text_primary"],
        focuscolor=PALETTE["border_highlight"],
        relief="solid",
        borderwidth=1,
        font=font_bold,
        padding=(12, 7),
    )
    style.map(
        "PrimaryDark.TButton",
        background=[
            ("disabled", PALETTE["bg_preview"]),
            ("pressed", "#0D1528"),
            ("active", "#1F3158"),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("pressed", "#FFFFFF"),
            ("active", "#FFFFFF"),
        ],
        bordercolor=[
            ("disabled", PALETTE["border_subtle"]),
            ("focus", PALETTE["border_highlight"]),
        ],
    )

    style.configure(
        "Soft.TButton",
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["bg_card"],
        darkcolor=PALETTE["border_subtle"],
        focuscolor=PALETTE["border_highlight"],
        relief="solid",
        borderwidth=1,
        font=font_regular,
        padding=(10, 6),
    )
    style.map(
        "Soft.TButton",
        background=[
            ("disabled", PALETTE["bg_canvas"]),
            ("pressed", PALETTE["bg_preview"]),
            ("active", PALETTE["bg_highlight"]),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("active", PALETTE["text_primary"]),
        ],
        bordercolor=[
            ("disabled", PALETTE["border_subtle"]),
            ("active", PALETTE["print_border"]),
            ("focus", PALETTE["border_highlight"]),
        ],
    )

    style.configure(
        "Alert.TButton",
        background=PALETTE["alert_bg"],
        foreground=PALETTE["alert_fg"],
        bordercolor=PALETTE["alert_border"],
        lightcolor=PALETTE["alert_bg"],
        darkcolor=PALETTE["alert_border"],
        focuscolor=PALETTE["alert_border"],
        relief="solid",
        borderwidth=1,
        font=font_bold,
        padding=(10, 6),
    )
    style.map(
        "Alert.TButton",
        background=[
            ("disabled", PALETTE["bg_preview"]),
            ("pressed", PALETTE["alert_border"]),
            ("active", "#FADAD5"),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("pressed", PALETTE["text_primary"]),
            ("active", PALETTE["alert_fg"]),
        ],
        bordercolor=[
            ("disabled", PALETTE["border_subtle"]),
            ("focus", PALETTE["alert_fg"]),
        ],
    )

    # Entradas, listas desplegables, spinbox y casillas
    style.configure(
        "TCombobox",
        fieldbackground=PALETTE["bg_card"],
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["bg_card"],
        darkcolor=PALETTE["border_subtle"],
        arrowcolor=PALETTE["text_primary"],
        arrowsize=13,
        padding=(8, 5),
    )
    style.map(
        "TCombobox",
        fieldbackground=[
            ("disabled", PALETTE["bg_canvas"]),
            ("readonly", PALETTE["bg_card"]),
        ],
        background=[
            ("disabled", PALETTE["bg_canvas"]),
            ("active", PALETTE["bg_highlight"]),
            ("readonly", PALETTE["bg_card"]),
        ],
        foreground=[
            ("disabled", PALETTE["text_secondary"]),
            ("readonly", PALETTE["text_primary"]),
        ],
        selectbackground=[("readonly", PALETTE["bg_card"])],
        selectforeground=[("readonly", PALETTE["text_primary"])],
        bordercolor=[
            ("focus", PALETTE["border_highlight"]),
            ("active", PALETTE["print_border"]),
        ],
    )

    style.configure(
        "TEntry",
        fieldbackground=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["bg_card"],
        darkcolor=PALETTE["border_subtle"],
        insertcolor=PALETTE["text_primary"],
        padding=(8, 5),
    )
    style.map(
        "TEntry",
        fieldbackground=[("disabled", PALETTE["bg_canvas"])],
        foreground=[("disabled", PALETTE["text_secondary"])],
        bordercolor=[("focus", PALETTE["border_highlight"])],
    )

    style.configure(
        "TSpinbox",
        fieldbackground=PALETTE["bg_card"],
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["bg_card"],
        darkcolor=PALETTE["border_subtle"],
        arrowcolor=PALETTE["text_primary"],
        arrowsize=12,
        padding=(8, 5),
    )
    style.map(
        "TSpinbox",
        fieldbackground=[("disabled", PALETTE["bg_canvas"])],
        foreground=[("disabled", PALETTE["text_secondary"])],
        bordercolor=[("focus", PALETTE["border_highlight"])],
    )

    style.configure(
        "TCheckbutton",
        background=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        indicatorcolor=PALETTE["bg_card"],
        indicatorbackground=PALETTE["bg_card"],
        indicatorforeground=PALETTE["print_fg"],
        indicatorrelief="solid",
        focuscolor=PALETTE["bg_card"],
        font=font_regular,
        padding=(4, 3),
    )
    style.map(
        "TCheckbutton",
        background=[
            ("active", PALETTE["bg_card"]),
            ("disabled", PALETTE["bg_card"]),
        ],
        foreground=[("disabled", PALETTE["text_secondary"])],
        indicatorcolor=[
            ("selected", PALETTE["print_fg"]),
            ("disabled", PALETTE["bg_canvas"]),
        ],
        indicatorbackground=[
            ("selected", PALETTE["print_bg"]),
            ("disabled", PALETTE["bg_canvas"]),
        ],
    )

    style.configure(
        "Horizontal.TProgressbar",
        troughcolor=PALETTE["bg_preview"],
        background=PALETTE["scan_fg"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["scan_fg"],
        darkcolor=PALETTE["scan_fg"],
        thickness=10,
    )

    # Tablas / colas de impresion CUPS con rowheight dinamico HiDPI
    style.configure(
        "Treeview",
        background=PALETTE["bg_card"],
        fieldbackground=PALETTE["bg_card"],
        foreground=PALETTE["text_primary"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["bg_card"],
        darkcolor=PALETTE["border_subtle"],
        rowheight=row_height,
        font=font_regular,
    )
    style.configure(
        "Treeview.Heading",
        background=PALETTE["bg_canvas"],
        foreground=PALETTE["text_primary"],
        bordercolor=PALETTE["border_subtle"],
        lightcolor=PALETTE["bg_canvas"],
        darkcolor=PALETTE["border_subtle"],
        relief="flat",
        font=font_bold,
        padding=(8, 6),
    )
    style.map(
        "Treeview",
        background=[("selected", PALETTE["print_bg"])],
        foreground=[("selected", PALETTE["print_fg"])],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", PALETTE["bg_highlight"])],
    )

    return style


class HighlightCard(tk.Frame):
    """Tarjeta liviana con borde fino y soporte de resalto sincronizado."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str | None = None,
        base_bg: str = PALETTE["bg_card"],
        base_border: str = PALETTE["border_subtle"],
        padding: tuple[int, int] = (12, 10),
        **kwargs,
    ) -> None:
        self.base_bg: str = base_bg
        self.base_border: str = base_border
        self.highlighted: bool = False
        self._padding: tuple[int, int] = padding

        pad_x, pad_y = padding
        super().__init__(
            parent,
            bg=base_bg,
            highlightbackground=base_border,
            highlightcolor=base_border,
            highlightthickness=1,
            bd=0,
            padx=pad_x,
            pady=pad_y,
            **kwargs,
        )

        ui_family = resolve_ui_font_family(parent)

        self.header = tk.Frame(self, bg=base_bg, bd=0, highlightthickness=0)
        self.header_right = tk.Frame(
            self.header,
            bg=base_bg,
            bd=0,
            highlightthickness=0,
        )
        self.title_label: tk.Label | None = None

        if title is not None:
            self.header.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))
            self.title_label = tk.Label(
                self.header,
                text=title,
                bg=base_bg,
                fg=PALETTE["text_primary"],
                font=(ui_family, 11, "bold"),
                anchor="w",
            )
            self.title_label.pack(side=tk.LEFT, anchor="w")
            self.header_right.pack(side=tk.RIGHT, anchor="e")

        self.body = tk.Frame(self, bg=base_bg, bd=0, highlightthickness=0)
        self.body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

    def set_highlighted(self, active: bool) -> None:
        """Activa o desactiva el resalto azul (#245DC1 / #F4F8FF) de la tarjeta."""
        self.highlighted = bool(active)
        if self.highlighted:
            border_color = PALETTE["border_highlight"]
            thickness = 3
            surface_bg = PALETTE["bg_highlight"]
        else:
            border_color = self.base_border
            thickness = 1
            surface_bg = self.base_bg

        self.configure(
            bg=surface_bg,
            highlightbackground=border_color,
            highlightcolor=border_color,
            highlightthickness=thickness,
        )
        self.header.configure(bg=surface_bg)
        self.header_right.configure(bg=surface_bg)
        self.body.configure(bg=surface_bg)
        if self.title_label is not None:
            self.title_label.configure(bg=surface_bg)

        self._tint_matching_children(self, surface_bg)

    def _tint_matching_children(self, container: tk.Misc, target_bg: str) -> None:
        """Sincroniza fondos de sub-contenedores y etiquetas que usan la superficie base."""
        replaceable = {
            self.base_bg.lower(),
            PALETTE["bg_highlight"].lower(),
        }
        for child in container.winfo_children():
            if isinstance(child, HighlightCard):
                continue
            if isinstance(child, (tk.Frame, tk.Label, tk.Checkbutton, tk.Radiobutton)):
                try:
                    current_bg = str(child.cget("bg")).lower()
                    if current_bg in replaceable:
                        child.configure(bg=target_bg)
                        if isinstance(child, (tk.Checkbutton, tk.Radiobutton)):
                            child.configure(activebackground=target_bg)
                except tk.TclError:
                    pass
            if isinstance(child, tk.Frame):
                self._tint_matching_children(child, target_bg)


def create_help_button(
    parent: tk.Misc,
    command: Callable[[], object] | None = None,
) -> tk.Button:
    """Crea un boton compacto '?' en tono ambar pastel sin emojis."""
    ui_family = resolve_ui_font_family(parent)
    return tk.Button(
        parent,
        text="?",
        command=command,
        bg=PALETTE["tools_bg"],
        fg=PALETTE["tools_fg"],
        activebackground=PALETTE["tools_border"],
        activeforeground=PALETTE["tools_fg"],
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        highlightbackground=PALETTE["tools_border"],
        highlightcolor=PALETTE["tools_border"],
        font=(ui_family, 9, "bold"),
        padx=6,
        pady=1,
        cursor="hand2",
    )


__all__ = [
    "PALETTE",
    "HighlightCard",
    "apply_printia_theme",
    "create_help_button",
    "resolve_mono_font_family",
    "resolve_ui_font_family",
]
