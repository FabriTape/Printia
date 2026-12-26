"""Almacenamiento local XDG sin telemetría para la configuración de Printia."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any

SCHEMA_VERSION = 1
DEFAULT_SELECTED_PROFILE_ID = "a4_std"


def get_config_dir() -> Path:
    """Devuelve el directorio de configuración local respetando XDG y pruebas aisladas.

    Prioriza ``PRINTIA_CONFIG_DIR`` si está definida en el entorno; en caso contrario
    utiliza ``$XDG_CONFIG_HOME/printia`` o ``~/.config/printia``.
    """
    env_override = os.environ.get("PRINTIA_CONFIG_DIR", "").strip()
    if env_override:
        return Path(env_override).expanduser()

    xdg_home = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base_dir = Path(xdg_home).expanduser() if xdg_home else (Path.home() / ".config")
    return base_dir / "printia"


def get_default_output_dir() -> str:
    """Devuelve ``~/Documentos`` si existe, o ``~`` como carpeta de salida inicial."""
    home = Path.home()
    docs_dir = home / "Documentos"
    if docs_dir.exists():
        return str(docs_dir)
    return str(home)


def atomic_write_json(target_path: Path, payload: Any) -> Path:
    """Escribe un archivo JSON de forma atómica usando archivo temporal y os.replace."""
    target_dir = target_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target_dir),
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            json.dump(payload, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.write("\n")
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise

    return target_path


class SettingsStore:
    """Persistencia local atómica de preferencias de usuario en ``settings.json``."""

    def __init__(
        self,
        config_dir: Path | str | None = None,
        auto_load: bool = True,
    ) -> None:
        self.config_dir: Path = (
            Path(config_dir).expanduser() if config_dir is not None else get_config_dir()
        )
        self.schema_version: int = SCHEMA_VERSION
        self.first_run_completed: bool = False
        self.last_scanner_uri: str = ""
        self.last_printer_name: str = ""
        self.default_output_dir: str = get_default_output_dir()
        self.selected_profile_id: str = DEFAULT_SELECTED_PROFILE_ID
        self._extra: dict[str, Any] = {}

        if auto_load:
            self.load()

    @property
    def path(self) -> Path:
        """Ruta absoluta al archivo ``settings.json``."""
        return self.config_dir / "settings.json"

    def _reset_defaults(self) -> None:
        self.schema_version = SCHEMA_VERSION
        self.first_run_completed = False
        self.last_scanner_uri = ""
        self.last_printer_name = ""
        self.default_output_dir = get_default_output_dir()
        self.selected_profile_id = DEFAULT_SELECTED_PROFILE_ID
        self._extra = {}

    def to_dict(self) -> dict[str, Any]:
        """Serializa las preferencias actuales a un diccionario listo para JSON."""
        data: dict[str, Any] = dict(self._extra)
        data.update(
            {
                "schema_version": int(self.schema_version),
                "first_run_completed": bool(self.first_run_completed),
                "last_scanner_uri": str(self.last_scanner_uri),
                "last_printer_name": str(self.last_printer_name),
                "default_output_dir": str(self.default_output_dir),
                "selected_profile_id": str(self.selected_profile_id),
            }
        )
        return data

    def load(self) -> "SettingsStore":
        """Carga ``settings.json`` desde disco, aplicando valores por defecto seguros."""
        self._reset_defaults()
        if not self.path.is_file():
            return self

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return self

        if not isinstance(raw, dict):
            return self

        known_keys = {
            "schema_version",
            "first_run_completed",
            "last_scanner_uri",
            "last_printer_name",
            "default_output_dir",
            "selected_profile_id",
        }
        self._extra = {k: v for k, v in raw.items() if k not in known_keys}

        try:
            self.schema_version = int(raw.get("schema_version", SCHEMA_VERSION))
        except (TypeError, ValueError):
            self.schema_version = SCHEMA_VERSION

        self.first_run_completed = bool(raw.get("first_run_completed", False))
        self.last_scanner_uri = str(raw.get("last_scanner_uri", "") or "")
        self.last_printer_name = str(raw.get("last_printer_name", "") or "")

        loaded_dir = raw.get("default_output_dir")
        if isinstance(loaded_dir, str) and loaded_dir.strip():
            self.default_output_dir = str(Path(loaded_dir.strip()).expanduser())

        loaded_profile = raw.get("selected_profile_id")
        if isinstance(loaded_profile, str) and loaded_profile.strip():
            self.selected_profile_id = loaded_profile.strip()

        return self

    def save(self) -> Path:
        """Guarda ``settings.json`` de forma atómica en el directorio XDG."""
        return atomic_write_json(self.path, self.to_dict())

    def mark_first_run_completed(self) -> None:
        """Marca el recorrido inicial como completado y persiste el cambio en disco."""
        self.first_run_completed = True
        self.save()

    def update(self, save: bool = True, **fields: Any) -> "SettingsStore":
        """Actualiza uno o varios campos de configuración y opcionalmente guarda."""
        for key, value in fields.items():
            if hasattr(self, key) and not key.startswith("_"):
                setattr(self, key, value)
            else:
                self._extra[key] = value
        if save:
            self.save()
        return self


__all__ = [
    "DEFAULT_SELECTED_PROFILE_ID",
    "SCHEMA_VERSION",
    "SettingsStore",
    "atomic_write_json",
    "get_config_dir",
    "get_default_output_dir",
]
