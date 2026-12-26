"""Perfiles de tamaño de hoja y tareas frecuentes con barra desplegable para Printia."""

from __future__ import annotations

import copy
import inspect
import json
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable
import unicodedata

from printia.settings import (
    DEFAULT_SELECTED_PROFILE_ID,
    SCHEMA_VERSION,
    SettingsStore,
    atomic_write_json,
    get_config_dir,
)

_FALLBACK_PALETTE: dict[str, str] = {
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


class _FallbackHighlightCard(tk.Frame):
    """Respaldo liviano compatible con ``printia.theme.HighlightCard``."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str | None = None,
        base_bg: str = "#FFFFFF",
        base_border: str = "#E2E8F0",
        padding: tuple[int, int] = (12, 10),
        **kwargs: Any,
    ) -> None:
        super().__init__(
            parent,
            bg=base_bg,
            highlightbackground=base_border,
            highlightcolor=base_border,
            highlightthickness=1,
            bd=0,
            **kwargs,
        )
        self._base_bg = base_bg
        self._base_border = base_border
        self.highlighted: bool = False

        pad_x, pad_y = padding
        self.header = tk.Frame(self, bg=base_bg)
        self.header_right = tk.Frame(self.header, bg=base_bg)
        self._title_label: tk.Label | None = None
        if title:
            self.header.pack(fill="x", padx=pad_x, pady=(pad_y, 4))
            self._title_label = tk.Label(
                self.header,
                text=title,
                bg=base_bg,
                fg=_FALLBACK_PALETTE["text_primary"],
                font=("Sans", 11, "bold"),
                anchor="w",
            )
            self._title_label.pack(side="left")
            self.header_right.pack(side="right")

        self.body = tk.Frame(self, bg=base_bg)
        top_pad = 0 if title else pad_y
        self.body.pack(fill="both", expand=True, padx=pad_x, pady=(top_pad, pad_y))

    def set_highlighted(self, active: bool) -> None:
        """Activa o desactiva el resalto azul sincronizado con tutoriales y ayudas."""
        self.highlighted = bool(active)
        surface = _FALLBACK_PALETTE["bg_highlight"] if active else self._base_bg
        border = _FALLBACK_PALETTE["border_highlight"] if active else self._base_border
        thickness = 3 if active else 1

        self.configure(
            bg=surface,
            highlightbackground=border,
            highlightcolor=border,
            highlightthickness=thickness,
        )
        for frame in (self.header, self.header_right, self.body):
            frame.configure(bg=surface)
        if self._title_label is not None:
            self._title_label.configure(bg=surface)


def _fallback_create_help_button(
    parent: tk.Misc,
    command: Callable[[], Any] | None = None,
) -> tk.Button:
    """Crea un botón compacto '?' en tono ámbar pastel sin emojis."""
    return tk.Button(
        parent,
        text="?",
        command=command,
        bg=_FALLBACK_PALETTE["tools_bg"],
        fg=_FALLBACK_PALETTE["tools_fg"],
        activebackground=_FALLBACK_PALETTE["tools_border"],
        activeforeground=_FALLBACK_PALETTE["tools_fg"],
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=_FALLBACK_PALETTE["tools_border"],
        highlightcolor=_FALLBACK_PALETTE["tools_border"],
        font=("Sans", 9, "bold"),
        padx=7,
        pady=2,
        cursor="hand2",
    )


try:
    from printia.theme import (
        HighlightCard,
        PALETTE,
        create_help_button,
        resolve_ui_font_family,
    )
except ImportError:
    PALETTE = _FALLBACK_PALETTE
    HighlightCard = _FallbackHighlightCard
    create_help_button = _fallback_create_help_button

    def resolve_ui_font_family(_root: tk.Misc | None = None) -> str:
        return "Sans"


PROTECTED_PROFILE_MSG = "Los perfiles de fábrica están protegidos."

DEFAULT_PROFILE_OPTIONS: dict[str, Any] = {
    "mode": "color",
    "dpi": 300,
    "size": "a4",
    "format": "PDF Multipágina",
    "resize": 100,
    "use_bc": False,
    "brightness": 0,
    "contrast": 0,
    "sides": "one-sided",
    "number_up": 1,
    "print_quality": 4,
}


def _make_options(**overrides: Any) -> dict[str, Any]:
    opts = dict(DEFAULT_PROFILE_OPTIONS)
    opts.update(overrides)
    return opts


FACTORY_PROFILES: list[dict[str, Any]] = [
    {
        "id": "a4_std",
        "name": "A4 (210 × 297 mm) — Documento estándar (Color, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="color",
            dpi=300,
            size="a4",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "a4_gris",
        "name": "A4 (210 × 297 mm) — Factura o trámite (Escala de grises, 150 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="gray",
            dpi=150,
            size="a4",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "a4_bn",
        "name": "A4 (210 × 297 mm) — Texto blanco y negro liviano (Lineart, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="lineart",
            dpi=300,
            size="a4",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "legal_doc",
        "name": "Oficio / Legal (216 × 356 mm) — Contrato o expediente (Gris, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="gray",
            dpi=300,
            size="legal",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "letter_doc",
        "name": "Carta / Letter (216 × 279 mm) — Documento estándar (Color, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="color",
            dpi=300,
            size="letter",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "a5_recibo",
        "name": "A5 (148 × 210 mm) — Media hoja / Recibo / Receta (Gris, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="gray",
            dpi=300,
            size="a5",
            format="PDF (1 página)",
        ),
    },
    {
        "id": "b5_libro",
        "name": "B5 (176 × 250 mm) — Cuaderno o página de libro (Gris, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="gray",
            dpi=300,
            size="b5",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "a6_dni",
        "name": "A6 (105 × 148 mm) — DNI / Credencial / Tarjeta (Color, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="color",
            dpi=300,
            size="a6",
            format="PDF Multipágina",
        ),
    },
    {
        "id": "foto_10x15",
        "name": 'Foto 10 × 15 cm (4×6") — Alta definición (Color, 600 DPI, PNG)',
        "builtin": True,
        "options": _make_options(
            mode="color",
            dpi=600,
            size="4x6",
            format="PNG",
        ),
    },
    {
        "id": "foto_13x18",
        "name": 'Foto 13 × 18 cm (5×7") — Alta definición (Color, 600 DPI, PNG)',
        "builtin": True,
        "options": _make_options(
            mode="color",
            dpi=600,
            size="5x7",
            format="PNG",
        ),
    },
    {
        "id": "cama_completa",
        "name": "Cama completa — Área máxima del cristal (Color, 300 DPI)",
        "builtin": True,
        "options": _make_options(
            mode="color",
            dpi=300,
            size="Completo (cama entera)",
            format="PDF Multipágina",
        ),
    },
]

_FACTORY_IDS = {p["id"] for p in FACTORY_PROFILES}
_FACTORY_NAMES = {p["name"] for p in FACTORY_PROFILES}


def _normalize_options(raw_options: dict[str, Any] | None) -> dict[str, Any]:
    """Combina opciones parciales con ``DEFAULT_PROFILE_OPTIONS`` normalizando tipos."""
    merged = dict(DEFAULT_PROFILE_OPTIONS)
    if isinstance(raw_options, dict):
        merged.update(raw_options)

    mode = str(merged.get("mode", "color")).strip().lower()
    if mode not in ("color", "gray", "lineart"):
        mode = "color"
    merged["mode"] = mode

    try:
        merged["dpi"] = int(merged.get("dpi", 300))
    except (TypeError, ValueError):
        merged["dpi"] = 300

    merged["size"] = str(merged.get("size", "a4") or "a4")
    merged["format"] = str(merged.get("format", "PDF Multipágina") or "PDF Multipágina")

    try:
        merged["resize"] = int(merged.get("resize", 100))
    except (TypeError, ValueError):
        merged["resize"] = 100

    merged["use_bc"] = bool(merged.get("use_bc", False))

    try:
        merged["brightness"] = int(float(merged.get("brightness", 0)))
    except (TypeError, ValueError):
        merged["brightness"] = 0

    try:
        merged["contrast"] = int(float(merged.get("contrast", 0)))
    except (TypeError, ValueError):
        merged["contrast"] = 0

    sides = str(merged.get("sides", "one-sided") or "one-sided")
    if sides not in ("one-sided", "two-sided-long-edge", "two-sided-short-edge"):
        sides = "one-sided"
    merged["sides"] = sides

    try:
        num_up = int(merged.get("number_up", 1))
    except (TypeError, ValueError):
        num_up = 1
    merged["number_up"] = num_up if num_up in (1, 2, 4) else 1

    try:
        pq = int(merged.get("print_quality", 4))
    except (TypeError, ValueError):
        pq = 4
    merged["print_quality"] = pq if pq in (3, 4, 5) else 4

    return merged


def _slugify_id(name: str) -> str:
    """Genera un identificador ASCII limpio a partir del nombre del perfil."""
    normalized = unicodedata.normalize("NFKD", name)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")
    return f"custom_{slug or 'perfil'}"


class ProfileStore:
    """Gestor de perfiles de fábrica y perfiles personalizados en ``profiles.json``."""

    def __init__(self, config_dir: Path | str | None = None) -> None:
        self.config_dir: Path = (
            Path(config_dir).expanduser() if config_dir is not None else get_config_dir()
        )
        self._custom_profiles: list[dict[str, Any]] = []
        self.load()

    @property
    def path(self) -> Path:
        """Ruta absoluta al archivo ``profiles.json``."""
        return self.config_dir / "profiles.json"

    def load(self) -> list[dict[str, Any]]:
        """Carga los perfiles personalizados desde ``profiles.json`` si existe."""
        self._custom_profiles = []
        if not self.path.is_file():
            return self.list_all()

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return self.list_all()

        items: Any
        if isinstance(raw, dict):
            items = raw.get("profiles", [])
        elif isinstance(raw, list):
            items = raw
        else:
            items = []

        if not isinstance(items, list):
            return self.list_all()

        seen_ids = set(_FACTORY_IDS)
        for entry in items:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            raw_id = str(entry.get("id", "")).strip() or _slugify_id(name)
            pid = raw_id if raw_id not in seen_ids else f"custom_{raw_id}"
            counter = 2
            while pid in seen_ids:
                pid = f"{raw_id}_{counter}"
                counter += 1
            seen_ids.add(pid)

            raw_opts = entry.get("options")
            if not isinstance(raw_opts, dict):
                raw_opts = {
                    k: entry[k]
                    for k in DEFAULT_PROFILE_OPTIONS
                    if k in entry
                }

            self._custom_profiles.append(
                {
                    "id": pid,
                    "name": name,
                    "builtin": False,
                    "options": _normalize_options(raw_opts),
                }
            )

        return self.list_all()

    def save(self) -> Path:
        """Guarda los perfiles personalizados de manera atómica en ``profiles.json``."""
        payload = {
            "schema_version": SCHEMA_VERSION,
            "profiles": self._custom_profiles,
        }
        return atomic_write_json(self.path, payload)

    def list_all(self) -> list[dict[str, Any]]:
        """Devuelve la lista completa de perfiles (fábrica seguidos de personalizados)."""
        return copy.deepcopy(FACTORY_PROFILES) + copy.deepcopy(self._custom_profiles)

    def list_custom(self) -> list[dict[str, Any]]:
        """Devuelve únicamente los perfiles creados por el usuario."""
        return copy.deepcopy(self._custom_profiles)

    def get_by_id(self, pid: str) -> dict[str, Any] | None:
        """Busca un perfil por su ``id``."""
        if not pid:
            return None
        for profile in self.list_all():
            if profile["id"] == pid:
                return profile
        return None

    def get_by_name(self, name: str) -> dict[str, Any] | None:
        """Busca un perfil por su nombre visible en la lista desplegable."""
        if not name:
            return None
        all_profiles = self.list_all()
        for profile in all_profiles:
            if profile["name"] == name:
                return profile
        stripped = name.strip()
        for profile in all_profiles:
            if profile["name"].strip() == stripped:
                return profile
        return None

    def add_custom(self, name: str, options: dict[str, Any]) -> dict[str, Any]:
        """Crea y persiste un nuevo perfil personalizado con escritura atómica."""
        clean_name = re.sub(r"\s+", " ", (name or "").strip())
        if not clean_name:
            raise ValueError("El nombre del perfil no puede estar vacío.")
        if clean_name in _FACTORY_NAMES:
            raise ValueError(
                "Ya existe un perfil de fábrica con ese nombre. Elegí un nombre distinto."
            )

        existing_names = {p["name"] for p in self._custom_profiles}
        final_name = clean_name
        if final_name in existing_names:
            suffix = 2
            while f"{clean_name} ({suffix})" in existing_names or (
                f"{clean_name} ({suffix})" in _FACTORY_NAMES
            ):
                suffix += 1
            final_name = f"{clean_name} ({suffix})"

        base_id = _slugify_id(final_name)
        existing_ids = _FACTORY_IDS | {p["id"] for p in self._custom_profiles}
        pid = base_id
        counter = 2
        while pid in existing_ids:
            pid = f"{base_id}_{counter}"
            counter += 1

        profile: dict[str, Any] = {
            "id": pid,
            "name": final_name,
            "builtin": False,
            "options": _normalize_options(options),
        }
        self._custom_profiles.append(profile)
        self.save()
        return copy.deepcopy(profile)

    def delete_custom(self, profile_id: str) -> bool:
        """Elimina un perfil personalizado por ``id``.

        Nunca elimina perfiles de fábrica; si se intenta, lanza ``ValueError``.
        """
        if profile_id in _FACTORY_IDS:
            raise ValueError(PROTECTED_PROFILE_MSG)

        for idx, profile in enumerate(self._custom_profiles):
            if profile["id"] == profile_id:
                if profile.get("builtin", False):
                    raise ValueError(PROTECTED_PROFILE_MSG)
                del self._custom_profiles[idx]
                self.save()
                return True

        return False


def _create_styled_button(
    parent: tk.Misc,
    text: str,
    command: Callable[[], Any],
    style_name: str = "Soft.TButton",
) -> ttk.Button:
    """Crea un ``ttk.Button`` aplicando el estilo solicitado si está disponible."""
    try:
        return ttk.Button(parent, text=text, style=style_name, command=command)
    except tk.TclError:
        return ttk.Button(parent, text=text, command=command)


class ProfilesBar(HighlightCard):
    """Barra superior de selección, guardado y borrado de perfiles rápidos.

    Hereda de ``HighlightCard`` para integrarse directamente como ``zone="profiles"``
    en el recorrido inicial y en la ayuda contextual con resalto azul.
    """

    def __init__(
        self,
        parent: tk.Misc,
        store: ProfileStore | None = None,
        on_apply_cb: Callable[[dict[str, Any]], None] | None = None,
        collect_options_cb: Callable[[], dict[str, Any]] | None = None,
        on_help_cb: Callable[[str], None] | None = None,
        initial_profile_id: str | None = None,
        settings: SettingsStore | None = None,
        **kwargs: Any,
    ) -> None:
        # Compatibilidad con alias opcionales de callbacks o store.
        if store is None and "profile_store" in kwargs:
            store = kwargs.pop("profile_store")
        if on_apply_cb is None and "on_apply" in kwargs:
            on_apply_cb = kwargs.pop("on_apply")
        if collect_options_cb is None and "collect_options" in kwargs:
            collect_options_cb = kwargs.pop("collect_options")
        if on_help_cb is None and "on_help" in kwargs:
            on_help_cb = kwargs.pop("on_help")

        wood_bg = PALETTE.get("bg_wood", "#F7F1E8")
        wood_border = PALETTE.get("border_wood", "#E3D2BE")

        self._init_highlight_card(
            parent,
            base_bg=wood_bg,
            base_border=wood_border,
            padding=(12, 8),
            **kwargs,
        )

        self.store: ProfileStore = store if store is not None else ProfileStore()
        self.settings: SettingsStore | None = settings
        self.on_apply_cb = on_apply_cb
        self.collect_options_cb = collect_options_cb
        self.on_help_cb = on_help_cb

        self._wood_bg = wood_bg
        self._highlight_bg = PALETTE.get("bg_highlight", "#F4F8FF")
        self._profiles_cache: list[dict[str, Any]] = []
        self._active_dialog: tk.Toplevel | None = None

        self._ui_family = resolve_ui_font_family(parent)
        container = getattr(self, "body", self)
        self.label = tk.Label(
            container,
            text="Perfil:",
            bg=wood_bg,
            fg=PALETTE.get("text_primary", "#131F3A"),
            font=(self._ui_family, 10, "bold"),
        )
        self.label.pack(side="left", padx=(0, 8))

        self.profile_var = tk.StringVar()
        self.combo = ttk.Combobox(
            container,
            textvariable=self.profile_var,
            state="readonly",
            width=56,
        )
        self.combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.combo.bind("<<ComboboxSelected>>", self._on_combo_selected)

        self.save_btn = _create_styled_button(
            container,
            text="Guardar actual",
            command=self.prompt_save_current,
            style_name="Soft.TButton",
        )
        self.save_btn.pack(side="left", padx=(0, 6))

        self.delete_btn = _create_styled_button(
            container,
            text="Eliminar",
            command=self.delete_selected_profile,
            style_name="Soft.TButton",
        )
        self.delete_btn.pack(side="left", padx=(0, 6))

        self.help_btn = create_help_button(container, command=self._on_help_clicked)
        self.help_btn.pack(side="left", padx=(2, 0))

        start_id = (
            initial_profile_id
            or (self.settings.selected_profile_id if self.settings is not None else None)
            or DEFAULT_SELECTED_PROFILE_ID
        )
        self.refresh_profiles(select_id=start_id)

    def _init_highlight_card(
        self,
        parent: tk.Misc,
        base_bg: str,
        base_border: str,
        padding: tuple[int, int],
        **kwargs: Any,
    ) -> None:
        """Inicializa la superclase ``HighlightCard`` tolerando variaciones de firma."""
        sig = inspect.signature(HighlightCard.__init__)
        params = sig.parameters
        accepts_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        call_kwargs: dict[str, Any] = {}
        for key, value in (
            ("title", None),
            ("base_bg", base_bg),
            ("base_border", base_border),
            ("padding", padding),
        ):
            if key in params or accepts_var_kw:
                call_kwargs[key] = value
        call_kwargs.update(kwargs)
        super().__init__(parent, **call_kwargs)

    def set_highlighted(self, active: bool) -> None:
        """Sincroniza el color de superficie de la etiqueta con el resalto azul."""
        super().set_highlighted(active)
        if hasattr(self, "label") and self.label.winfo_exists():
            self.label.configure(
                bg=self._highlight_bg if active else self._wood_bg
            )

    def refresh_profiles(self, select_id: str | None = None) -> None:
        """Actualiza los valores del desplegable conservando o eligiendo ``select_id``."""
        current_id = select_id or self.get_selected_profile_id()
        self._profiles_cache = self.store.list_all()
        names = [p["name"] for p in self._profiles_cache]
        self.combo["values"] = names

        target = None
        if current_id:
            for profile in self._profiles_cache:
                if profile["id"] == current_id:
                    target = profile
                    break
        if target is None and self._profiles_cache:
            target = self._profiles_cache[0]

        if target is not None:
            self.profile_var.set(target["name"])

    def get_selected_profile(self) -> dict[str, Any] | None:
        """Devuelve el diccionario completo del perfil seleccionado actualmente."""
        selected_name = self.profile_var.get()
        for profile in self._profiles_cache:
            if profile["name"] == selected_name:
                return copy.deepcopy(profile)
        return self.store.get_by_name(selected_name)

    def get_selected_profile_id(self) -> str:
        """Devuelve el ``id`` del perfil activo (o ``a4_std`` por omisión)."""
        profile = self.get_selected_profile()
        if profile is not None:
            return str(profile["id"])
        return DEFAULT_SELECTED_PROFILE_ID

    def select_profile(
        self,
        profile_id: str,
        apply: bool = False,
    ) -> dict[str, Any] | None:
        """Selecciona un perfil por ``id`` (o nombre) y opcionalmente lo aplica."""
        self._profiles_cache = self.store.list_all()
        self.combo["values"] = [p["name"] for p in self._profiles_cache]

        matched = None
        for profile in self._profiles_cache:
            if profile["id"] == profile_id or profile["name"] == profile_id:
                matched = profile
                break

        if matched is None:
            return None

        self.profile_var.set(matched["name"])
        self._persist_selected_id(matched["id"])
        result = copy.deepcopy(matched)
        if apply and self.on_apply_cb is not None:
            self.on_apply_cb(result)
        return result

    def _persist_selected_id(self, profile_id: str) -> None:
        if self.settings is not None:
            self.settings.selected_profile_id = profile_id
            try:
                self.settings.save()
            except OSError:
                pass

    def _on_combo_selected(self, _event: Any = None) -> None:
        profile = self.get_selected_profile()
        if profile is None:
            return
        self._persist_selected_id(profile["id"])
        if self.on_apply_cb is not None:
            self.on_apply_cb(profile)

    def _on_help_clicked(self) -> None:
        if self.on_help_cb is not None:
            self.on_help_cb("perfiles")

    def _close_active_dialog(self) -> None:
        if self._active_dialog is not None and self._active_dialog.winfo_exists():
            self._active_dialog.destroy()
        self._active_dialog = None

    def save_custom_profile(
        self,
        name: str,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Guarda un perfil personalizado usando ``options`` o ``collect_options_cb``."""
        collected = options
        if collected is None:
            collected = (
                self.collect_options_cb()
                if self.collect_options_cb is not None
                else dict(DEFAULT_PROFILE_OPTIONS)
            )
        created = self.store.add_custom(name, collected)
        self.refresh_profiles(select_id=created["id"])
        self._persist_selected_id(created["id"])
        if self.on_apply_cb is not None:
            self.on_apply_cb(created)
        return created

    def prompt_save_current(self) -> tk.Toplevel:
        """Abre un diálogo limpio sin emojis para nombrar y guardar el perfil actual."""
        self._close_active_dialog()

        root = self.winfo_toplevel()
        bg_card = PALETTE.get("bg_card", "#FFFFFF")
        text_primary = PALETTE.get("text_primary", "#131F3A")
        text_secondary = PALETTE.get("text_secondary", "#5A6B82")
        alert_fg = PALETTE.get("alert_fg", "#D44D42")

        dlg = tk.Toplevel(root)
        dlg.title("Guardar perfil personalizado")
        dlg.configure(bg=bg_card)
        dlg.transient(root)
        dlg.resizable(False, False)
        self._active_dialog = dlg

        frame = tk.Frame(dlg, bg=bg_card, padx=18, pady=16)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text="Guardar configuración actual como perfil",
            bg=bg_card,
            fg=text_primary,
            font=(self._ui_family, 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        tk.Label(
            frame,
            text="Escribí un nombre descriptivo para reutilizar estos ajustes de hoja, escaneo e impresión:",
            bg=bg_card,
            fg=text_secondary,
            font=(self._ui_family, 9),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(0, 10))

        name_var = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=name_var, width=42)
        entry.pack(fill="x", pady=(0, 6))

        error_label = tk.Label(
            frame,
            text="",
            bg=bg_card,
            fg=alert_fg,
            font=(self._ui_family, 9),
            anchor="w",
        )
        error_label.pack(fill="x", pady=(0, 8))

        btn_row = tk.Frame(frame, bg=bg_card)
        btn_row.pack(fill="x")

        def _confirm(_event: Any = None) -> None:
            raw_name = name_var.get().strip()
            if not raw_name:
                error_label.configure(text="Ingresá un nombre para el perfil.")
                return
            try:
                self.save_custom_profile(raw_name)
            except ValueError as exc:
                error_label.configure(text=str(exc))
                return
            self._close_active_dialog()

        cancel_btn = _create_styled_button(
            btn_row,
            text="Cancelar",
            command=self._close_active_dialog,
            style_name="Soft.TButton",
        )
        cancel_btn.pack(side="right", padx=(6, 0))

        confirm_btn = _create_styled_button(
            btn_row,
            text="Guardar perfil",
            command=_confirm,
            style_name="PrimaryTools.TButton",
        )
        confirm_btn.pack(side="right")

        dlg.bind("<Return>", _confirm)
        dlg.bind("<Escape>", lambda _e: self._close_active_dialog())
        self._position_dialog(dlg, root)
        entry.focus_set()
        return dlg

    def delete_selected_profile(self) -> bool:
        """Elimina el perfil personalizado seleccionado o informa si es de fábrica."""
        profile = self.get_selected_profile()
        if profile is None:
            return False

        if profile.get("builtin", False):
            self._show_protected_info_dialog()
            return False

        deleted = self.store.delete_custom(profile["id"])
        if deleted:
            self.refresh_profiles(select_id=DEFAULT_SELECTED_PROFILE_ID)
            fallback = self.get_selected_profile()
            if fallback is not None:
                self._persist_selected_id(fallback["id"])
                if self.on_apply_cb is not None:
                    self.on_apply_cb(fallback)
        return deleted

    def _show_protected_info_dialog(self) -> tk.Toplevel:
        """Muestra un aviso limpio sin emojis cuando se intenta borrar un perfil de fábrica."""
        self._close_active_dialog()

        root = self.winfo_toplevel()
        bg_card = PALETTE.get("bg_card", "#FFFFFF")
        text_primary = PALETTE.get("text_primary", "#131F3A")
        text_secondary = PALETTE.get("text_secondary", "#5A6B82")

        dlg = tk.Toplevel(root)
        dlg.title("Perfil de fábrica protegido")
        dlg.configure(bg=bg_card)
        dlg.transient(root)
        dlg.resizable(False, False)
        self._active_dialog = dlg

        frame = tk.Frame(dlg, bg=bg_card, padx=18, pady=16)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text=PROTECTED_PROFILE_MSG,
            bg=bg_card,
            fg=text_primary,
            font=(self._ui_family, 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        tk.Label(
            frame,
            text=(
                "Los perfiles incluidos con Printia no se pueden eliminar para garantizar "
                "que siempre tengas tamaños de hoja estándar disponibles. Podés crear "
                "tus propios perfiles con 'Guardar actual' y eliminarlos cuando quieras."
            ),
            bg=bg_card,
            fg=text_secondary,
            font=(self._ui_family, 9),
            anchor="w",
            justify="left",
            wraplength=360,
        ).pack(fill="x", pady=(0, 12))

        btn_row = tk.Frame(frame, bg=bg_card)
        btn_row.pack(fill="x")

        ok_btn = _create_styled_button(
            btn_row,
            text="Entendido",
            command=self._close_active_dialog,
            style_name="Soft.TButton",
        )
        ok_btn.pack(side="right")

        dlg.bind("<Return>", lambda _e: self._close_active_dialog())
        dlg.bind("<Escape>", lambda _e: self._close_active_dialog())
        self._position_dialog(dlg, root)
        ok_btn.focus_set()
        return dlg

    @staticmethod
    def _position_dialog(dlg: tk.Toplevel, root: tk.Misc) -> None:
        """Ubica el diálogo centrado respecto de la ventana principal."""
        try:
            dlg.update_idletasks()
            rx = root.winfo_rootx()
            ry = root.winfo_rooty()
            rw = max(root.winfo_width(), 400)
            rh = max(root.winfo_height(), 300)
            dw = max(dlg.winfo_reqwidth(), 380)
            dh = max(dlg.winfo_reqheight(), 160)
            x = max(rx + (rw - dw) // 2, 40)
            y = max(ry + (rh - dh) // 2, 40)
            dlg.geometry(f"+{x}+{y}")
        except tk.TclError:
            pass


__all__ = [
    "DEFAULT_PROFILE_OPTIONS",
    "FACTORY_PROFILES",
    "PROTECTED_PROFILE_MSG",
    "ProfileStore",
    "ProfilesBar",
]
