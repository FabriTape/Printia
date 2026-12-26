#!/usr/bin/env python3
"""Comprehensive QA & Visual Verification Test Suite for Printia.

Verifies:
1. Emoji & Copy Discipline (emojis ONLY on the 3 main module tab buttons).
2. Profiles Dropdown (Combobox) & atomic XDG persistence (11+ factory profiles).
3. 2nd-Window Main Tutorial ("Recorrido inicial de Printia", 5 exact steps + blue highlight).
4. Contextual '?' Help dialogs & synchronized blue HighlightCard highlighting.
5. Hardware/PDF Backends (doc_tools, CupsService) & lightweight RAM footprint (< 65 MB RSS).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


ALLOWED_EMOJI_TAB_LABELS = frozenset(
    {
        "📄 Escanear",
        "🖨️ Imprimir",
        "🛠️ Herramientas",
    }
)

# Typographic / geometric non-emoji symbols explicitly permitted in clean Spanish UI copy
ALLOWED_NON_EMOJI_SYMBOLS = frozenset(
    "×—–°…“”‘’«»¿¡áéíóúÁÉÍÓÚñÑüÜ●○•▸▾▼▲◀▶→←✕✓"
)


def contains_emoji(text: str) -> bool:
    """Return True if *text* contains any emoji or pictographic dingbat."""
    if not text:
        return False
    # Variation Selector-16 (emoji presentation) or enclosing keycap
    if "\ufe0f" in text or "\u20e3" in text:
        return True
    for ch in text:
        if ch in ALLOWED_NON_EMOJI_SYMBOLS:
            continue
        cp = ord(ch)
        if (
            0x1F000 <= cp <= 0x1FAFF  # Supplemental Symbols, Emoticons, Pictographs, Transport
            or 0x2600 <= cp <= 0x26FF  # Misc Symbols (☀️, ⚠️, ⚙️, ⚡, etc.)
            or 0x2700 <= cp <= 0x27BF  # Dingbats (✅, ❌, ✨, ❓, ✏️, etc.)
            or 0x2300 <= cp <= 0x23FF  # Misc Technical emojis (⌚, ⌛, ⏰, etc.)
            or cp in (0x2B50, 0x2B55, 0x2139, 0x3030, 0x303D, 0x3297, 0x3299)
        ):
            return True
    return False


def ensure_display_env() -> bool:
    """Ensure DISPLAY is set if an X11 socket exists on the system."""
    if os.environ.get("DISPLAY"):
        return True
    x11_dir = Path("/tmp/.X11-unix")
    if x11_dir.is_dir():
        sockets = sorted(x11_dir.glob("X*"))
        for sock in sockets:
            num = sock.name[1:]
            if num.isdigit():
                os.environ["DISPLAY"] = f":{num}"
                return True
    return False


def get_current_rss_mb() -> float:
    """Read current VmRSS in MiB from /proc/self/status (fallback to ru_maxrss)."""
    status_path = Path("/proc/self/status")
    if status_path.is_file():
        for line in status_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return int(parts[1]) / 1024.0
    # Linux ru_maxrss is in KiB
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def walk_widgets(root: tk.Misc) -> list[tk.Misc]:
    """Return *root* and all descendant Tk widgets breadth-first."""
    result: list[tk.Misc] = []
    queue: list[tk.Misc] = [root]
    while queue:
        w = queue.pop(0)
        result.append(w)
        try:
            children = w.winfo_children()
        except tk.TclError:
            children = []
        queue.extend(children)
    return result


def extract_widget_strings(widget: tk.Misc) -> list[tuple[str, str]]:
    """Extract user-visible text strings from a Tk/ttk widget as (source_desc, text)."""
    found: list[tuple[str, str]] = []
    wclass = widget.winfo_class()

    if isinstance(widget, (tk.Tk, tk.Toplevel)):
        try:
            found.append((f"{wclass}.title", str(widget.title())))
        except tk.TclError:
            pass

    # Standard text option
    try:
        txt = widget.cget("text")
        if txt is not None and str(txt) != "":
            found.append((f"{wclass}[text]", str(txt)))
    except tk.TclError:
        pass

    # Combobox values
    if isinstance(widget, ttk.Combobox):
        try:
            vals = widget.cget("values")
            if isinstance(vals, (list, tuple)):
                for v in vals:
                    found.append(("Combobox[values]", str(v)))
            elif vals:
                found.append(("Combobox[values]", str(vals)))
        except tk.TclError:
            pass

    # Treeview column headings
    if isinstance(widget, ttk.Treeview):
        try:
            cols = list(widget["columns"]) if widget["columns"] else []
            for col in ["#0", *cols]:
                heading_info = widget.heading(col)
                htxt = heading_info.get("text", "") if isinstance(heading_info, dict) else ""
                if htxt:
                    found.append((f"Treeview.heading[{col}]", str(htxt)))
        except tk.TclError:
            pass

    # Multiline tk.Text contents
    if isinstance(widget, tk.Text):
        try:
            content = widget.get("1.0", "end-1c").strip()
            if content:
                found.append(("Text[content]", content))
        except tk.TclError:
            pass

    return found


def find_button_by_text(root: tk.Misc, label: str) -> tk.Misc | None:
    """Find a Button / TButton inside *root* matching *label* exactly."""
    for w in walk_widgets(root):
        if isinstance(w, (tk.Button, ttk.Button)):
            try:
                if str(w.cget("text")).strip() == label:
                    return w
            except tk.TclError:
                continue
    return None


def get_open_toplevels(root: tk.Misc) -> list[tk.Toplevel]:
    """Return all active tk.Toplevel children of *root*."""
    res: list[tk.Toplevel] = []
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel):
            try:
                if w.winfo_exists():
                    res.append(w)
            except tk.TclError:
                pass
    return res


def pump_tk(root: tk.Misc, duration_s: float = 0.05) -> None:
    """Pump the Tkinter event loop cleanly for *duration_s* seconds."""
    deadline = time.monotonic() + duration_s
    while True:
        root.update_idletasks()
        root.update()
        if time.monotonic() >= deadline:
            break
        time.sleep(0.01)


def shutdown_app_cleanly(app: tk.Tk) -> None:
    """Shut down background SANE/worker threads, timers, and destroy *app*."""
    try:
        if app.winfo_exists():
            if hasattr(app, "_on_close"):
                app._on_close()
                return
            app.destroy()
    except tk.TclError:
        pass


def get_tutorial_controller(app: tk.Tk):
    """Locate TutorialController instance on PrintiaApp."""
    for attr in ("tutorial", "tutorials", "tutorial_ctrl", "_tutorial"):
        ctrl = getattr(app, attr, None)
        if ctrl is not None and hasattr(ctrl, "open_tour") and hasattr(ctrl, "open_help"):
            return ctrl
    raise AssertionError("PrintiaApp does not expose a TutorialController instance")


def get_registered_zones(app: tk.Tk) -> dict[str, tk.Widget]:
    """Locate the registered HighlightCard zones dictionary."""
    ctrl = get_tutorial_controller(app)
    for attr in ("zones", "_zones"):
        zones = getattr(ctrl, attr, None)
        if isinstance(zones, dict) and zones:
            return zones
    for attr in ("zones", "_zones"):
        zones = getattr(app, attr, None)
        if isinstance(zones, dict) and zones:
            return zones
    raise AssertionError("Could not locate registered HighlightCard zones dict")


class IsolatedConfigTestCase(unittest.TestCase):
    """Base test case isolating PRINTIA_CONFIG_DIR to a temporary directory."""

    def setUp(self) -> None:
        self._tmp_cfg = tempfile.TemporaryDirectory(prefix="printia_test_cfg_")
        self._prev_cfg = os.environ.get("PRINTIA_CONFIG_DIR")
        self._prev_skip_tour = os.environ.get("PRINTIA_SKIP_AUTO_TOUR")
        os.environ["PRINTIA_CONFIG_DIR"] = self._tmp_cfg.name

    def tearDown(self) -> None:
        if self._prev_cfg is None:
            os.environ.pop("PRINTIA_CONFIG_DIR", None)
        else:
            os.environ["PRINTIA_CONFIG_DIR"] = self._prev_cfg

        if self._prev_skip_tour is None:
            os.environ.pop("PRINTIA_SKIP_AUTO_TOUR", None)
        else:
            os.environ["PRINTIA_SKIP_AUTO_TOUR"] = self._prev_skip_tour

        self._tmp_cfg.cleanup()


class TestProfilesAndSettings(IsolatedConfigTestCase):
    """Requirement 2: Profiles Dropdown, 11+ Factory Profiles, and Atomic XDG Persistence."""

    def test_settings_store_isolation_and_atomic_persistence(self) -> None:
        from printia.settings import SettingsStore, get_config_dir

        cfg_dir = get_config_dir()
        self.assertEqual(Path(cfg_dir).resolve(), Path(self._tmp_cfg.name).resolve())

        store = SettingsStore()
        self.assertFalse(store.first_run_completed)
        store.mark_first_run_completed()
        self.assertTrue(store.first_run_completed)

        settings_file = Path(cfg_dir) / "settings.json"
        self.assertTrue(settings_file.is_file(), "settings.json was not written")
        data = json.loads(settings_file.read_text(encoding="utf-8"))
        self.assertTrue(data.get("first_run_completed"))

        # Ensure no leftover temporary files from atomic write
        leftovers = [p for p in Path(cfg_dir).iterdir() if p.name != "settings.json"]
        self.assertEqual(leftovers, [], f"Leftover temp files after atomic save: {leftovers}")

        reloaded = SettingsStore()
        self.assertTrue(reloaded.first_run_completed)

    def test_factory_profiles_completeness_and_custom_crud(self) -> None:
        from printia.profiles import FACTORY_PROFILES, ProfileStore
        from printia.settings import get_config_dir

        self.assertGreaterEqual(
            len(FACTORY_PROFILES),
            11,
            f"Expected at least 11 built-in paper-size profiles, got {len(FACTORY_PROFILES)}",
        )

        names_joined = " | ".join(p["name"] for p in FACTORY_PROFILES)
        sizes_set = {str(p.get("options", {}).get("size", "")).lower() for p in FACTORY_PROFILES}
        modes_set = {str(p.get("options", {}).get("mode", "")).lower() for p in FACTORY_PROFILES}
        dpis_set = {int(p.get("options", {}).get("dpi", 0)) for p in FACTORY_PROFILES}

        # Check all 11 required paper-size presets are represented
        self.assertIn("a4", sizes_set)
        self.assertIn("color", modes_set)
        self.assertIn("gray", modes_set)
        self.assertIn(150, dpis_set)
        self.assertIn("lineart", modes_set)
        self.assertTrue("legal" in sizes_set or "Oficio" in names_joined)
        self.assertTrue("letter" in sizes_set or "Carta" in names_joined)
        self.assertIn("a5", sizes_set)
        self.assertIn("b5", sizes_set)
        self.assertTrue("a6" in sizes_set or "DNI" in names_joined)
        self.assertTrue("4x6" in sizes_set or "10" in names_joined)
        self.assertTrue("5x7" in sizes_set or "13" in names_joined)
        self.assertTrue(
            any("completo" in s or "cama" in s for s in sizes_set)
            or "Cama completa" in names_joined
        )

        # Zero emojis in any factory profile name
        for prof in FACTORY_PROFILES:
            self.assertTrue(prof.get("builtin", True))
            self.assertFalse(
                contains_emoji(prof["name"]),
                f"Factory profile contains prohibited emoji: {prof['name']!r}",
            )

        store = ProfileStore()
        initial_count = len(store.list_all())
        self.assertGreaterEqual(initial_count, 11)

        # Attempt to delete a factory profile -> must be blocked cleanly
        first_factory_id = FACTORY_PROFILES[0]["id"]
        with self.assertRaises(ValueError):
            store.delete_custom(first_factory_id)
        self.assertEqual(len(store.list_all()), initial_count)

        # Add a custom profile -> persists atomically to profiles.json
        custom = store.add_custom(
            "Recibo Estudio 200 DPI",
            {
                "mode": "gray",
                "dpi": 200,
                "size": "a5",
                "format": "PDF (1 página)",
                "resize": 100,
                "sides": "two-sided-long-edge",
                "number_up": 2,
                "print_quality": 3,
            },
        )
        self.assertFalse(custom.get("builtin", False))
        self.assertEqual(len(store.list_all()), initial_count + 1)

        profiles_path = Path(get_config_dir()) / "profiles.json"
        self.assertTrue(profiles_path.is_file(), "profiles.json must exist after add_custom")
        raw = json.loads(profiles_path.read_text(encoding="utf-8"))
        self.assertIn("profiles", raw)
        self.assertEqual(len(raw["profiles"]), 1)
        self.assertEqual(raw["profiles"][0]["name"], "Recibo Estudio 200 DPI")

        # No leftover temporary files
        tmp_leftovers = [
            p.name
            for p in Path(get_config_dir()).iterdir()
            if p.name not in ("profiles.json", "settings.json")
        ]
        self.assertEqual(tmp_leftovers, [], f"Atomic write left temp files: {tmp_leftovers}")

        # Reload store from disk and verify persistence
        store2 = ProfileStore()
        self.assertIsNotNone(store2.get_by_id(custom["id"]))
        self.assertEqual(len(store2.list_all()), initial_count + 1)

        # Delete custom profile -> succeeds cleanly
        deleted = store2.delete_custom(custom["id"])
        self.assertTrue(deleted)
        self.assertIsNone(store2.get_by_id(custom["id"]))
        self.assertEqual(len(store2.list_all()), initial_count)


class TestBackendsUnit(IsolatedConfigTestCase):
    """Requirement 5 (Part A): PDF/Image Document Tools & CUPS Backend Safety."""

    def test_doc_tools_pdf_generators(self) -> None:
        from printia.doc_tools import (
            compose_id_card_a4,
            generate_cmyk_maintenance_pdf,
            merge_documents_to_pdf,
            save_multipage_pdf,
        )

        with tempfile.TemporaryDirectory(prefix="printia_docs_") as tmp:
            tmp_dir = Path(tmp)
            front_img = tmp_dir / "dni_front.png"
            back_img = tmp_dir / "dni_back.jpg"

            im1 = Image.new("RGB", (640, 400), "#E3F6F5")
            d1 = ImageDraw.Draw(im1)
            d1.rectangle((20, 20, 620, 380), outline="#148585", width=4)
            im1.save(front_img, format="PNG")
            im1.close()

            im2 = Image.new("RGB", (640, 400), "#E6F0FD")
            d2 = ImageDraw.Draw(im2)
            d2.rectangle((20, 20, 620, 380), outline="#245DC1", width=4)
            im2.save(back_img, format="JPEG", quality=90)
            im2.close()

            # 1. save_multipage_pdf
            multi_pdf = tmp_dir / "multipage.pdf"
            out1 = save_multipage_pdf([str(front_img), str(back_img)], str(multi_pdf), dpi=300.0)
            self.assertTrue(Path(out1).is_file())
            self.assertTrue(multi_pdf.read_bytes().startswith(b"%PDF-"))
            self.assertGreater(multi_pdf.stat().st_size, 500)

            # 2. compose_id_card_a4
            dni_pdf = tmp_dir / "dni_a4.pdf"
            out2 = compose_id_card_a4(str(front_img), str(back_img), str(dni_pdf), dpi=300)
            self.assertTrue(Path(out2).is_file())
            self.assertTrue(dni_pdf.read_bytes().startswith(b"%PDF-"))
            self.assertGreater(dni_pdf.stat().st_size, 1000)

            # 3. generate_cmyk_maintenance_pdf
            cmyk_pdf = tmp_dir / "cmyk_test.pdf"
            out3 = generate_cmyk_maintenance_pdf(str(cmyk_pdf), dpi=150)
            self.assertTrue(Path(out3).is_file())
            self.assertTrue(cmyk_pdf.read_bytes().startswith(b"%PDF-"))
            self.assertGreater(cmyk_pdf.stat().st_size, 1000)

            # 4. merge_documents_to_pdf (pure images path)
            merged_pdf = tmp_dir / "merged_imgs.pdf"
            out4 = merge_documents_to_pdf([str(front_img), str(back_img)], str(merged_pdf))
            self.assertTrue(Path(out4).is_file())
            self.assertTrue(merged_pdf.read_bytes().startswith(b"%PDF-"))

    def test_cups_service_read_queries_do_not_crash(self) -> None:
        from printia.cups_backend import CupsService

        svc = CupsService()
        printers = svc.list_printers()
        self.assertIsInstance(printers, list)
        for p in printers:
            self.assertIn("name", p)
            self.assertIn("state_label", p)

        jobs = svc.list_jobs()
        self.assertIsInstance(jobs, list)
        for j in jobs:
            self.assertIn("id", j)
            self.assertIn("state_label", j)


class TestPrintiaGUIAndVisuals(IsolatedConfigTestCase):
    """GUI & Visual Verification across Requirements 1, 2, 3, 4, and 5."""

    @classmethod
    def setUpClass(cls) -> None:
        if not ensure_display_env():
            raise unittest.SkipTest(
                "No X11 DISPLAY available; run with DISPLAY=:0 or xvfb-run."
            )

    def _create_app(self, skip_auto_tour: bool = True):
        if skip_auto_tour:
            os.environ["PRINTIA_SKIP_AUTO_TOUR"] = "1"
        else:
            os.environ.pop("PRINTIA_SKIP_AUTO_TOUR", None)
        from printia.app import PrintiaApp

        app = PrintiaApp()
        pump_tk(app, 0.08)
        self.addCleanup(shutdown_app_cleanly, app)
        return app

    def test_1_emoji_and_copy_discipline_everywhere(self) -> None:
        """Emojis ONLY appear on the 3 main module tab buttons; zero emojis elsewhere."""
        from printia.profiles import FACTORY_PROFILES
        from printia.tutorials import HELP_TOPICS, TOUR_STEPS

        # Static copy check first
        for prof in FACTORY_PROFILES:
            self.assertFalse(contains_emoji(prof["name"]), f"Emoji in profile: {prof['name']!r}")

        for step in TOUR_STEPS:
            self.assertFalse(contains_emoji(step["title"]), f"Emoji in tour title: {step['title']!r}")
            self.assertFalse(contains_emoji(step["body"]), f"Emoji in tour body: {step['body']!r}")

        for key, topic in HELP_TOPICS.items():
            self.assertFalse(contains_emoji(topic["title"]), f"Emoji in help[{key}] title: {topic['title']!r}")
            self.assertFalse(contains_emoji(topic["body"]), f"Emoji in help[{key}] body: {topic['body']!r}")
            self.assertNotIn("micro-tutorial", topic["title"].lower())

        app = self._create_app(skip_auto_tour=True)

        seen_allowed_tabs: set[str] = set()
        violations: list[str] = []

        def inspect_tree(root_widget: tk.Misc, context: str, allow_main_tabs: bool) -> None:
            for w in walk_widgets(root_widget):
                for src, text in extract_widget_strings(w):
                    stripped = text.strip()
                    if allow_main_tabs and stripped in ALLOWED_EMOJI_TAB_LABELS:
                        seen_allowed_tabs.add(stripped)
                        continue
                    if contains_emoji(stripped):
                        violations.append(f"{context} -> {src}: {stripped!r}")

        # Inspect across all 3 tabs
        for tab_label in ("📄 Escanear", "🖨️ Imprimir", "🛠️ Herramientas"):
            btn = find_button_by_text(app, tab_label)
            self.assertIsNotNone(btn, f"Main module tab button {tab_label!r} not found")
            btn.invoke()  # type: ignore[union-attr]
            pump_tk(app, 0.05)
            inspect_tree(app, f"MainWindow[{tab_label}]", allow_main_tabs=True)

        self.assertEqual(
            seen_allowed_tabs,
            set(ALLOWED_EMOJI_TAB_LABELS),
            f"Missing expected tab labels: { set(ALLOWED_EMOJI_TAB_LABELS) - seen_allowed_tabs }",
        )

        # Inspect live Tour window across all 5 steps
        tutorial = get_tutorial_controller(app)
        tour_win = tutorial.open_tour(0)
        pump_tk(app, 0.05)
        self.assertIsInstance(tour_win, tk.Toplevel)
        for step_idx in range(5):
            if step_idx > 0:
                next_btn = find_button_by_text(tour_win, "Siguiente")
                self.assertIsNotNone(next_btn, f"'Siguiente' button missing on tour step {step_idx}")
                next_btn.invoke()  # type: ignore[union-attr]
                pump_tk(app, 0.04)
            inspect_tree(tour_win, f"TourWindow[step={step_idx + 1}]", allow_main_tabs=False)
        tutorial.close_tour()
        pump_tk(app, 0.03)

        # Inspect all 6 '?' Help Toplevel windows
        for topic_key in (
            "parametros",
            "perfiles",
            "multipagina",
            "impresion_cups",
            "cola_cups",
            "herramientas_doc",
        ):
            help_win = tutorial.open_help(topic_key)
            pump_tk(app, 0.04)
            self.assertIsInstance(help_win, tk.Toplevel)
            inspect_tree(help_win, f"HelpWindow[{topic_key}]", allow_main_tabs=False)
            tutorial.close_help()
            pump_tk(app, 0.02)

        self.assertEqual(
            violations,
            [],
            "Prohibited emojis found outside the 3 main tab buttons:\n" + "\n".join(violations),
        )

    def test_2_profiles_combobox_updates_scan_and_print_state(self) -> None:
        """ProfilesBar Combobox lists 11+ presets and updates Scan/Print UI controls."""
        app = self._create_app(skip_auto_tour=True)
        zones = get_registered_zones(app)
        self.assertIn("profiles", zones)
        profiles_card = zones["profiles"]

        combos = [w for w in walk_widgets(profiles_card) if isinstance(w, ttk.Combobox)]
        self.assertEqual(len(combos), 1, "ProfilesBar must contain exactly one ttk.Combobox")
        combo = combos[0]
        self.assertEqual(str(combo.cget("state")), "readonly")

        values = list(combo.cget("values"))
        self.assertGreaterEqual(len(values), 11, f"Expected >=11 profiles in Combobox, got {len(values)}")

        # Select Foto 10x15 (600 DPI, PNG) via Combobox event and verify UI updates
        foto_idx = next(
            (i for i, v in enumerate(values) if "foto" in v.lower() and "10" in v and "15" in v),
            None,
        )
        self.assertIsNotNone(foto_idx, f"Foto 10x15 profile not found in Combobox: {values}")
        combo.current(foto_idx)
        combo.event_generate("<<ComboboxSelected>>")
        pump_tk(app, 0.05)

        # Verify scan parameters reflect 600 DPI and PNG across app widgets/vars
        params_card = zones["params"]
        actions_card = zones["actions"]
        param_values = [
            str(w.get())
            for w in walk_widgets(params_card) + walk_widgets(actions_card)
            if isinstance(w, (ttk.Combobox, ttk.Entry, ttk.Spinbox))
        ]
        self.assertIn("600", param_values, f"Expected DPI 600 after selecting Foto 10x15, got {param_values}")
        self.assertIn("PNG", param_values, f"Expected PNG format after selecting Foto 10x15, got {param_values}")

        # Select A4 Gris 150 DPI and verify UI updates to 150 DPI
        gris_idx = next(
            (i for i, v in enumerate(values) if "150" in v),
            None,
        )
        self.assertIsNotNone(gris_idx, f"A4 Gris 150 DPI profile not found in Combobox: {values}")
        combo.current(gris_idx)
        combo.event_generate("<<ComboboxSelected>>")
        pump_tk(app, 0.05)

        param_values_gris = [
            str(w.get())
            for w in walk_widgets(params_card) + walk_widgets(actions_card)
            if isinstance(w, (ttk.Combobox, ttk.Entry, ttk.Spinbox))
        ]
        self.assertIn("150", param_values_gris, f"Expected DPI 150 after selecting A4 Gris, got {param_values_gris}")

    def test_3_main_tutorial_auto_open_exact_title_steps_and_highlights(self) -> None:
        """First-run Tour auto-opens as 'Recorrido inicial de Printia' with exact 5 steps & highlights."""
        from printia.settings import SettingsStore
        from printia.tutorials import TOUR_STEPS

        # Verify TOUR_STEPS structure and exact 5-step sequence
        self.assertEqual(len(TOUR_STEPS), 5)
        expected_zones = ["device", "profiles", "tabs", "preview", "params"]
        self.assertEqual([s["zone"] for s in TOUR_STEPS], expected_zones)
        self.assertIn("?", TOUR_STEPS[4]["title"], "Step 5 title must reference '?' help buttons")

        # Launch with first_run_completed == False and NO skip env var -> must auto-open!
        app = self._create_app(skip_auto_tour=False)
        pump_tk(app, 0.38)  # wait past after(250, open_tour)

        toplevels = get_open_toplevels(app)
        self.assertEqual(
            len(toplevels),
            1,
            f"Expected auto-opened Tour Toplevel on first run, found {len(toplevels)}",
        )
        tour_win = toplevels[0]
        self.assertEqual(tour_win.title(), "Recorrido inicial de Printia")
        self.assertNotIn("Ventana auxiliar", tour_win.title())

        zones = get_registered_zones(app)
        for zname in expected_zones:
            self.assertIn(zname, zones, f"Expected registered zone {zname!r}")

        # Walk through all 5 steps and verify blue highlight exclusivity
        for idx, zname in enumerate(expected_zones):
            if idx > 0:
                next_btn = find_button_by_text(tour_win, "Siguiente")
                self.assertIsNotNone(next_btn, f"Missing 'Siguiente' button before step {idx + 1}")
                next_btn.invoke()  # type: ignore[union-attr]
                pump_tk(app, 0.05)

            active_card = zones[zname]
            self.assertTrue(
                getattr(active_card, "highlighted", False),
                f"Step {idx + 1}: zone {zname!r} should have .highlighted == True",
            )
            self.assertEqual(
                str(active_card.cget("highlightbackground")).upper(),
                "#245DC1",
                f"Step {idx + 1}: zone {zname!r} highlightbackground must be #245DC1",
            )
            self.assertGreaterEqual(
                int(active_card.cget("highlightthickness")),
                2,
                f"Step {idx + 1}: zone {zname!r} highlightthickness must be >= 2",
            )

            for other_name, other_card in zones.items():
                if other_name != zname:
                    self.assertFalse(
                        getattr(other_card, "highlighted", False),
                        f"Step {idx + 1}: non-active zone {other_name!r} must have .highlighted == False",
                    )

        # Step 5 must show 'Finalizar' and mark first_run_completed == True on close
        finish_btn = find_button_by_text(tour_win, "Finalizar")
        self.assertIsNotNone(finish_btn, "Step 5 of 5 must expose 'Finalizar' button")
        finish_btn.invoke()  # type: ignore[union-attr]
        pump_tk(app, 0.05)

        self.assertFalse(tour_win.winfo_exists(), "Tour Toplevel should be destroyed after Finalizar")
        for zname, card in zones.items():
            self.assertFalse(
                getattr(card, "highlighted", False),
                f"Zone {zname!r} remained highlighted after closing tour",
            )

        reloaded_settings = SettingsStore()
        self.assertTrue(
            reloaded_settings.first_run_completed,
            "Closing first-run tour must persist first_run_completed == True",
        )

    def test_4_contextual_help_windows_and_blue_highlight_restoration(self) -> None:
        """All 6 '?' help topics open clean direct titles and highlight their HighlightCard in blue."""
        app = self._create_app(skip_auto_tour=True)
        tutorial = get_tutorial_controller(app)
        zones = get_registered_zones(app)

        expected_topic_zones = {
            "parametros": "params",
            "perfiles": "profiles",
            "multipagina": "actions",
            "impresion_cups": "print_cfg",
            "cola_cups": "cups_rescue",
            "herramientas_doc": "doc_tools",
        }

        for topic_key, target_zone in expected_topic_zones.items():
            self.assertIn(target_zone, zones, f"Zone {target_zone!r} not registered on app")
            win = tutorial.open_help(topic_key)
            pump_tk(app, 0.05)

            self.assertIsInstance(win, tk.Toplevel)
            self.assertTrue(win.winfo_exists())

            title = win.title()
            self.assertTrue(len(title.strip()) > 3, f"Empty title for help topic {topic_key}")
            self.assertNotIn("micro-tutorial", title.lower(), f"Forbidden prefix in {title!r}")
            self.assertNotIn("ventana auxiliar", title.lower(), f"Forbidden suffix in {title!r}")
            self.assertFalse(contains_emoji(title), f"Forbidden emoji in help title {title!r}")

            target_card = zones[target_zone]
            self.assertTrue(
                getattr(target_card, "highlighted", False),
                f"Help {topic_key!r} did not highlight zone {target_zone!r}",
            )
            self.assertEqual(str(target_card.cget("highlightbackground")).upper(), "#245DC1")
            self.assertGreaterEqual(int(target_card.cget("highlightthickness")), 2)

            for other_zone, other_card in zones.items():
                if other_zone != target_zone:
                    self.assertFalse(
                        getattr(other_card, "highlighted", False),
                        f"Help {topic_key!r} left unrelated zone {other_zone!r} highlighted",
                    )

            # Close via Cerrar button if present, else close_help()
            close_btn = find_button_by_text(win, "Cerrar")
            if close_btn is not None:
                close_btn.invoke()  # type: ignore[union-attr]
            else:
                tutorial.close_help()
            pump_tk(app, 0.04)

            self.assertFalse(win.winfo_exists(), f"Help Toplevel for {topic_key!r} was not destroyed")
            self.assertFalse(
                getattr(target_card, "highlighted", False),
                f"Zone {target_zone!r} highlight was not cleared when closing {topic_key!r}",
            )

        # Verify pausing & restoring Tour highlight when '?' help opens mid-tour
        tour_win = tutorial.open_tour(0)  # step 0 -> 'device'
        pump_tk(app, 0.04)
        self.assertTrue(zones["device"].highlighted)

        help_win = tutorial.open_help("perfiles")  # -> 'profiles'
        pump_tk(app, 0.04)
        self.assertFalse(zones["device"].highlighted, "Tour highlight should pause while '?' help is open")
        self.assertTrue(zones["profiles"].highlighted, "Help target 'profiles' must be highlighted")

        tutorial.close_help()
        pump_tk(app, 0.04)
        self.assertFalse(zones["profiles"].highlighted)
        self.assertTrue(
            zones["device"].highlighted,
            "Closing '?' help while Tour is open must restore Tour step highlight",
        )
        tutorial.close_tour()
        pump_tk(app, 0.03)
        self.assertFalse(tour_win.winfo_exists())

    def test_5_ram_footprint_under_65mb_rss(self) -> None:
        """Running PrintiaApp across all 3 tabs stays lightweight (< 65 MB RSS)."""
        probe = (
            "import pathlib, sys\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from printia.app import PrintiaApp\n"
            "app = PrintiaApp()\n"
            "app.update()\n"
            "for tab in ('scan', 'print', 'tools', 'scan'):\n"
            "    app.switch_tab(tab)\n"
            "    app.update()\n"
            "rss = 0.0\n"
            "for ln in pathlib.Path('/proc/self/status').read_text().splitlines():\n"
            "    if ln.startswith('VmRSS:'):\n"
            "        rss = int(ln.split()[1]) / 1024.0\n"
            "print(f'{rss:.2f}')\n"
            "app._on_close()\n"
        )
        env = dict(os.environ)
        env["PRINTIA_SKIP_AUTO_TOUR"] = "1"
        res = subprocess.run(
            [sys.executable, "-c", probe],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(
            res.returncode,
            0,
            f"RSS probe subprocess failed: {res.stderr}",
        )
        rss_mb = float(res.stdout.strip().splitlines()[-1])
        self.assertLess(
            rss_mb,
            65.0,
            f"PrintiaApp exceeded 65 MB RSS memory budget: {rss_mb:.2f} MB",
        )


if __name__ == "__main__":
    if not ensure_display_env() and shutil.which("xvfb-run") and os.environ.get("PRINTIA_UNDER_XVFB") != "1":
        env = dict(os.environ, PRINTIA_UNDER_XVFB="1")
        raise SystemExit(
            subprocess.call(["xvfb-run", "-a", sys.executable, *sys.argv], env=env)
        )
    unittest.main(verbosity=2)
