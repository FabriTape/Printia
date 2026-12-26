"""Integración local con CUPS (``python3-cups`` primario + fallback POSIX CLI).

Provee descubrimiento de impresoras, impresión directa con opciones IPP
(copias, rangos de página, doble faz, N-up, calidad/borrador, ajuste a hoja),
inspección de cola activa, cancelación de trabajos y rescate de impresoras
detenidas o trabadas. Cero conexiones externas a internet y cero telemetría.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any

try:
    import cups
    HAS_CUPS = True
except ImportError:
    cups = None  # type: ignore[assignment]
    HAS_CUPS = False

# Etiquetas legibles en español para estados de impresora IPP (3, 4, 5).
PRINTER_STATE_LABELS: dict[int, str] = {
    3: "Lista",
    4: "Imprimiendo",
    5: "Pausada / Detenida",
}

# Etiquetas legibles en español para estados de trabajo IPP (3..9).
JOB_STATE_LABELS: dict[int, str] = {
    3: "Pendiente",
    4: "Retenido",
    5: "Imprimiendo",
    6: "Detenido",
    7: "Cancelado",
    8: "Abortado",
    9: "Completado",
}

VALID_SIDES = {
    "one-sided": "one-sided",
    "two-sided-long-edge": "two-sided-long-edge",
    "two-sided-short-edge": "two-sided-short-edge",
    # Alias amigables desde UI en español si se pasan directamente:
    "simple faz": "one-sided",
    "doble faz (borde largo)": "two-sided-long-edge",
    "doble faz (borde corto)": "two-sided-short-edge",
}

PAGE_RANGE_RE = re.compile(r"^\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*$")
LP_JOB_ID_RE = re.compile(r"(?:request id is [^\s]+-|-)(\d+)\b")


def _find_cups_binary(name: str) -> str | None:
    """Localiza un binario CLI de CUPS incluyendo ``/usr/sbin`` y ``/sbin``."""
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/usr/sbin", "/sbin", "/usr/bin", "/bin"):
        candidate = os.path.join(prefix, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _run_cups_cli(args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    """Ejecuta un comando local de CUPS con ``LC_ALL=C`` para salida determinista."""
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        check=False,
    )


def _normalize_ipp_options(options: dict[str, Any] | None) -> dict[str, str]:
    """Valida y traduce el diccionario de opciones de Printia a claves IPP/CUPS."""
    if not options:
        return {}

    ipp: dict[str, str] = {}

    # 1. Copias.
    raw_copies = options.get("copies")
    if raw_copies is not None and str(raw_copies).strip() != "":
        copies_int = max(1, int(str(raw_copies).strip()))
        ipp["copies"] = str(copies_int)

    # 2. Rango de páginas (omitido si está vacío o es "todas"/"all").
    raw_ranges = options.get("page_ranges", options.get("page-ranges"))
    if raw_ranges is not None:
        cleaned = re.sub(r"\s+", "", str(raw_ranges))
        if cleaned and cleaned.lower() not in ("all", "todas", "todo", "*"):
            if not PAGE_RANGE_RE.match(cleaned):
                raise ValueError(
                    f"Rango de páginas inválido ('{raw_ranges}'). Ejemplo válido: 1-3,5"
                )
            ipp["page-ranges"] = cleaned

    # 3. Simple / Doble faz.
    raw_sides = options.get("sides")
    if raw_sides is not None and str(raw_sides).strip():
        key = str(raw_sides).strip()
        mapped = VALID_SIDES.get(key.lower(), key)
        ipp["sides"] = mapped

    # 4. Páginas por hoja (N-up: 1, 2, 4).
    raw_nup = options.get("number_up", options.get("number-up"))
    if raw_nup is not None and str(raw_nup).strip() != "":
        nup_int = int(str(raw_nup).strip())
        if nup_int in (1, 2, 4, 6, 9, 16):
            ipp["number-up"] = str(nup_int)

    # 5. Calidad de impresión (3=Borrador, 4=Normal, 5=Alta).
    raw_quality = options.get("print_quality", options.get("print-quality"))
    if raw_quality is not None and str(raw_quality).strip() != "":
        q_str = str(raw_quality).strip().lower()
        quality_aliases = {
            "draft": 3,
            "borrador": 3,
            "borrador (ahorro de tinta)": 3,
            "normal": 4,
            "high": 5,
            "alta": 5,
        }
        q_int = quality_aliases.get(q_str) if q_str in quality_aliases else int(q_str)
        if q_int in (3, 4, 5):
            ipp["print-quality"] = str(q_int)

    # 6. Ajustar a la hoja.
    raw_fit = options.get("fit_to_page", options.get("fit-to-page"))
    if raw_fit is not None:
        if isinstance(raw_fit, bool):
            if raw_fit:
                ipp["fit-to-page"] = "True"
        elif str(raw_fit).strip().lower() in ("1", "true", "yes", "si", "sí"):
            ipp["fit-to-page"] = "True"

    # Preserva opciones IPP adicionales explícitas (p. ej. "media").
    known_keys = {
        "copies",
        "page_ranges",
        "page-ranges",
        "sides",
        "number_up",
        "number-up",
        "print_quality",
        "print-quality",
        "fit_to_page",
        "fit-to-page",
    }
    for k, v in options.items():
        if k not in known_keys and v is not None and str(v).strip() != "":
            ipp[str(k)] = str(v)

    return ipp


def _extract_printer_from_uri(uri: str) -> str:
    """Extrae el nombre de cola desde un URI ``ipp://.../printers/<cola>``."""
    if not uri:
        return ""
    cleaned = uri.rstrip("/")
    if "/printers/" in cleaned:
        return cleaned.split("/printers/", 1)[1].split("/", 1)[0]
    if "/classes/" in cleaned:
        return cleaned.split("/classes/", 1)[1].split("/", 1)[0]
    return cleaned.rsplit("/", 1)[-1]


class CupsService:
    """Servicio de impresión, cola y rescate sobre CUPS local."""

    def list_printers(self) -> list[dict[str, Any]]:
        """Lista las impresoras configuradas en CUPS con estado legible en español.

        Returns:
            Lista de diccionarios con claves:
            ``name``, ``state``, ``state_label``, ``reasons``, ``uri``,
            ``is_default``, ``accepting``. Devuelve ``[]`` sin fallar si el
            demonio local ``cupsd`` no está activo o no hay colas configuradas.
        """
        if HAS_CUPS:
            try:
                conn = cups.Connection()
                raw_printers = conn.getPrinters()
                try:
                    default_name = conn.getDefault() or ""
                except Exception:
                    default_name = ""

                result: list[dict[str, Any]] = []
                reject_flag = getattr(cups, "CUPS_PRINTER_REJECTING", 0)
                default_flag = getattr(cups, "CUPS_PRINTER_DEFAULT", 0)

                for name, info in raw_printers.items():
                    state = int(info.get("printer-state", 3) or 3)
                    state_label = PRINTER_STATE_LABELS.get(state, "Pausada / Detenida")

                    raw_reasons = info.get("printer-state-reasons", [])
                    if isinstance(raw_reasons, str):
                        reasons = [raw_reasons] if raw_reasons != "none" else []
                    elif isinstance(raw_reasons, (list, tuple)):
                        reasons = [str(r) for r in raw_reasons if str(r) and str(r) != "none"]
                    else:
                        reasons = []

                    ptype = int(info.get("printer-type", 0) or 0)
                    if "printer-is-accepting-jobs" in info:
                        accepting = bool(info["printer-is-accepting-jobs"])
                    else:
                        accepting = not bool(ptype & reject_flag)

                    is_default = (name == default_name) or bool(ptype & default_flag)
                    uri = str(info.get("device-uri", "") or "")

                    result.append({
                        "name": str(name),
                        "state": state,
                        "state_label": state_label,
                        "reasons": reasons,
                        "uri": uri,
                        "is_default": is_default,
                        "accepting": accepting,
                    })

                result.sort(key=lambda p: (not p["is_default"], p["name"].lower()))
                return result
            except Exception:
                pass

        return self._list_printers_cli()

    def _list_printers_cli(self) -> list[dict[str, Any]]:
        """Fallback mediante ``lpstat`` cuando ``python3-cups`` no está disponible."""
        lpstat_bin = _find_cups_binary("lpstat")
        if not lpstat_bin:
            return []

        try:
            proc_p = _run_cups_cli([lpstat_bin, "-p", "-d"])
        except Exception:
            return []

        if proc_p.returncode != 0 and not proc_p.stdout.strip():
            return []

        uris: dict[str, str] = {}
        accepting_map: dict[str, bool] = {}

        try:
            proc_v = _run_cups_cli([lpstat_bin, "-v"])
            for line in proc_v.stdout.splitlines():
                m = re.match(r"^device for ([^:]+):\s*(.+)$", line.strip())
                if m:
                    uris[m.group(1).strip()] = m.group(2).strip()
        except Exception:
            pass

        try:
            proc_a = _run_cups_cli([lpstat_bin, "-a"])
            for line in proc_a.stdout.splitlines():
                s = line.strip()
                m_no = re.match(r"^([^\s]+)\s+not accepting requests\b", s)
                m_yes = re.match(r"^([^\s]+)\s+accepting requests\b", s)
                if m_no:
                    accepting_map[m_no.group(1)] = False
                elif m_yes:
                    accepting_map[m_yes.group(1)] = True
        except Exception:
            pass

        default_name = ""
        printers_by_name: dict[str, dict[str, Any]] = {}
        current_printer: str | None = None

        for raw_line in proc_p.stdout.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            m_def = re.match(r"^system default destination:\s*(.+)$", stripped)
            if m_def:
                default_name = m_def.group(1).strip()
                current_printer = None
                continue

            m_prn = re.match(r"^printer\s+([^\s]+)\s+(.+)$", stripped)
            if m_prn:
                pname = m_prn.group(1)
                rest = m_prn.group(2).lower()
                if "disabled" in rest or "paused" in rest or "stopped" in rest:
                    state = 5
                elif "now printing" in rest or "printing" in rest:
                    state = 4
                else:
                    state = 3
                printers_by_name[pname] = {
                    "name": pname,
                    "state": state,
                    "state_label": PRINTER_STATE_LABELS[state],
                    "reasons": [],
                    "uri": uris.get(pname, ""),
                    "is_default": False,
                    "accepting": accepting_map.get(pname, True),
                }
                current_printer = pname
            elif current_printer and raw_line.startswith(("\t", " ")):
                printers_by_name[current_printer]["reasons"].append(stripped)

        for pname, pdata in printers_by_name.items():
            pdata["is_default"] = pname == default_name

        result = list(printers_by_name.values())
        result.sort(key=lambda p: (not p["is_default"], p["name"].lower()))
        return result

    def print_file(
        self,
        printer: str,
        filepath: str,
        title: str = "Printia",
        options: dict[str, Any] | None = None,
    ) -> int:
        """Envía ``filepath`` a la impresora CUPS ``printer`` y devuelve el Job ID."""
        clean_printer = (printer or "").strip()
        if not clean_printer:
            raise ValueError("Debe seleccionar una impresora CUPS.")
        if not filepath or not os.path.isfile(filepath):
            raise FileNotFoundError(f"No se encontró el archivo a imprimir: {filepath}")

        clean_title = (title or "Printia").strip() or "Printia"
        ipp_options = _normalize_ipp_options(options)
        cups_err: Exception | None = None

        if HAS_CUPS:
            try:
                conn = cups.Connection()
                job_id = conn.printFile(clean_printer, filepath, clean_title, ipp_options)
                return int(job_id)
            except Exception as err:
                cups_err = err

        lp_bin = _find_cups_binary("lp")
        if not lp_bin:
            detail = str(cups_err) if cups_err else "No se encontró python3-cups ni el comando lp."
            raise RuntimeError(f"No se pudo imprimir en '{clean_printer}': {detail}")

        cmd = [lp_bin, "-d", clean_printer, "-t", clean_title]
        for key, val in ipp_options.items():
            if key == "copies":
                cmd.extend(["-n", val])
            else:
                cmd.extend(["-o", f"{key}={val}"])
        cmd.extend(["--", filepath])

        proc = _run_cups_cli(cmd, timeout=20.0)
        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or proc.stdout.strip() or str(cups_err or "Error CUPS")
            raise RuntimeError(f"Error al enviar trabajo a '{clean_printer}': {err_msg}")

        m = LP_JOB_ID_RE.search(proc.stdout)
        if m:
            return int(m.group(1))
        m_num = re.search(r"\b(\d+)\b", proc.stdout)
        return int(m_num.group(1)) if m_num else 0

    def list_jobs(self, printer: str | None = None) -> list[dict[str, Any]]:
        """Lista los trabajos pendientes o activos en CUPS.

        Args:
            printer: Si se especifica, filtra solo los trabajos de esa impresora.

        Returns:
            Lista de diccionarios con ``id``, ``printer``, ``title``, ``user``,
            ``state_label``, ``size_kb``. Devuelve ``[]`` si ``cupsd`` no responde.
        """
        filter_printer = (printer or "").strip()

        if HAS_CUPS:
            try:
                conn = cups.Connection()
                raw_jobs = conn.getJobs(
                    which_jobs="not-completed",
                    my_jobs=False,
                    requested_attributes=[
                        "job-id",
                        "job-name",
                        "job-originating-user-name",
                        "job-state",
                        "job-k-octets",
                        "job-printer-uri",
                        "printer-uri",
                    ],
                )
                jobs: list[dict[str, Any]] = []
                for job_id, attrs in raw_jobs.items():
                    jid = int(attrs.get("job-id", job_id) or job_id)
                    p_uri = str(
                        attrs.get("job-printer-uri") or attrs.get("printer-uri") or ""
                    )
                    job_printer = _extract_printer_from_uri(p_uri)
                    if filter_printer and job_printer and job_printer != filter_printer:
                        continue
                    jstate = int(attrs.get("job-state", 3) or 3)
                    state_label = JOB_STATE_LABELS.get(jstate, "Pendiente")
                    size_kb = int(attrs.get("job-k-octets", 0) or 0)
                    jobs.append({
                        "id": jid,
                        "printer": job_printer or filter_printer,
                        "title": str(attrs.get("job-name") or f"Trabajo #{jid}"),
                        "user": str(attrs.get("job-originating-user-name") or ""),
                        "state_label": state_label,
                        "size_kb": size_kb,
                    })
                jobs.sort(key=lambda j: j["id"])
                return jobs
            except Exception:
                pass

        return self._list_jobs_cli(filter_printer or None)

    def _list_jobs_cli(self, printer: str | None = None) -> list[dict[str, Any]]:
        """Fallback mediante ``lpstat -W not-completed -o``."""
        lpstat_bin = _find_cups_binary("lpstat")
        if not lpstat_bin:
            return []

        cmd = [lpstat_bin, "-W", "not-completed", "-o"]
        if printer:
            cmd.append(printer)

        try:
            proc = _run_cups_cli(cmd)
        except Exception:
            return []

        if proc.returncode != 0 and not proc.stdout.strip():
            return []

        active_ids: set[str] = set()
        try:
            proc_p = _run_cups_cli([lpstat_bin, "-p"])
            for line in proc_p.stdout.splitlines():
                m_act = re.search(r"now printing\s+([^\s.]+)", line)
                if m_act:
                    active_ids.add(m_act.group(1).rstrip("."))
        except Exception:
            pass

        jobs: list[dict[str, Any]] = []
        for line in proc.stdout.splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            queue_and_id = parts[0]
            m = re.match(r"^(.+)-(\d+)$", queue_and_id)
            if not m:
                continue
            j_printer = m.group(1)
            if printer and j_printer != printer:
                continue
            jid = int(m.group(2))
            user = parts[1]
            try:
                size_bytes = int(parts[2])
                size_kb = max(1, int(round(size_bytes / 1024.0))) if size_bytes > 0 else 0
            except ValueError:
                size_kb = 0
            state_label = "Imprimiendo" if queue_and_id in active_ids else "Pendiente"
            jobs.append({
                "id": jid,
                "printer": j_printer,
                "title": f"Trabajo #{jid}",
                "user": user,
                "state_label": state_label,
                "size_kb": size_kb,
            })

        jobs.sort(key=lambda j: j["id"])
        return jobs

    def cancel_job(self, job_id: int) -> None:
        """Cancela el trabajo CUPS identificado por ``job_id``."""
        jid = int(job_id)
        if jid <= 0:
            raise ValueError(f"Identificador de trabajo inválido: {job_id}")

        cups_err: Exception | None = None
        if HAS_CUPS:
            try:
                conn = cups.Connection()
                conn.cancelJob(jid, purge_job=False)
                return
            except Exception as err:
                cups_err = err

        cancel_bin = _find_cups_binary("cancel")
        if not cancel_bin:
            detail = str(cups_err) if cups_err else "No se encontró el comando cancel."
            raise RuntimeError(f"No se pudo cancelar el trabajo #{jid}: {detail}")

        proc = _run_cups_cli([cancel_bin, str(jid)])
        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or proc.stdout.strip() or str(cups_err or "Error CUPS")
            raise RuntimeError(f"No se pudo cancelar el trabajo #{jid}: {err_msg}")

    def rescue_printer(self, printer: str) -> str:
        """Purga trabajos trabados, rehabilita la cola y vuelve a aceptar trabajos."""
        clean_printer = (printer or "").strip()
        if not clean_printer:
            raise ValueError("Debe seleccionar una impresora para destrabar.")

        pending_before = self.list_jobs(printer=clean_printer)
        n_jobs = len(pending_before)

        cancelled_ok = False
        enabled_ok = False
        accepted_ok = False
        errors: list[str] = []

        if HAS_CUPS:
            try:
                conn = cups.Connection()
                try:
                    conn.cancelAllJobs(name=clean_printer, my_jobs=False, purge_jobs=True)
                    cancelled_ok = True
                except Exception:
                    try:
                        conn.cancelAllJobs(name=clean_printer, my_jobs=True, purge_jobs=False)
                        cancelled_ok = True
                    except Exception:
                        for job in pending_before:
                            try:
                                conn.cancelJob(int(job["id"]), purge_job=False)
                            except Exception:
                                pass
                        cancelled_ok = n_jobs == 0

                try:
                    conn.enablePrinter(clean_printer)
                    enabled_ok = True
                except Exception as err:
                    errors.append(f"enablePrinter: {err}")

                try:
                    conn.acceptJobs(clean_printer)
                    accepted_ok = True
                except Exception as err:
                    errors.append(f"acceptJobs: {err}")
            except Exception as err:
                errors.append(str(err))

        # Respaldo CLI para cualquier paso que haya fallado o si falta python3-cups.
        if not cancelled_ok:
            cancel_bin = _find_cups_binary("cancel")
            if cancel_bin:
                proc = _run_cups_cli([cancel_bin, "-a", clean_printer])
                if proc.returncode == 0:
                    cancelled_ok = True
                elif proc.stderr.strip():
                    errors.append(proc.stderr.strip())

        if not enabled_ok:
            enable_bin = _find_cups_binary("cupsenable")
            if enable_bin:
                proc = _run_cups_cli([enable_bin, clean_printer])
                if proc.returncode == 0:
                    enabled_ok = True
                elif proc.stderr.strip():
                    errors.append(proc.stderr.strip())

        if not accepted_ok:
            accept_bin = _find_cups_binary("cupsaccept")
            if accept_bin:
                proc = _run_cups_cli([accept_bin, clean_printer])
                if proc.returncode == 0:
                    accepted_ok = True
                elif proc.stderr.strip():
                    errors.append(proc.stderr.strip())

        if not (cancelled_ok or enabled_ok or accepted_ok):
            detail = "; ".join(dict.fromkeys(errors)) or "Servicio CUPS no disponible."
            raise RuntimeError(
                f"No se pudo destrabar la impresora '{clean_printer}': {detail}"
            )

        jobs_msg = (
            f"{n_jobs} trabajo(s) cancelado(s)"
            if n_jobs > 0
            else "sin trabajos pendientes en cola"
        )
        if enabled_ok and accepted_ok:
            return (
                f"Impresora '{clean_printer}' destrabada: {jobs_msg}, "
                "cola habilitada y aceptando nuevos trabajos."
            )
        return (
            f"Cola de '{clean_printer}' limpiada ({jobs_msg}). "
            "Si la impresora sigue pausada, puede requerir permisos de administrador (lpadmin)."
        )
