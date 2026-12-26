<div align="center">
  <img src="Printia_logo.jpeg" alt="Printia Logo" width="320" />

  # Printia
  **PRINT, SCAN & TOOLS. NOTHING ELSE.**

  [![License: MIT](https://img.shields.io/badge/License-MIT-131F3A.svg)](LICENSE)
  [![Platform: Linux](https://img.shields.io/badge/Platform-Linux%20(SANE%20%2B%20CUPS)-1CA0A0.svg)](#installation--requirements)
  [![Python: 3.9+](https://img.shields.io/badge/Python-3.9%2B-2A67C2.svg)](#installation--requirements)
  [![Ko-fi](https://img.shields.io/badge/Support%20on%20Ko--fi-FabriTape-F4BE22?logo=ko-fi&logoColor=131F3A)](https://ko-fi.com/fabritape)
</div>

---

**Printia** is a lightweight, **open-source** Linux desktop application for scanning, printing documents, and maintaining printers without friction.

It starts from a simple rule: using your own printer or scanner should not require creating a cloud account, accepting hidden telemetry, or installing bloated proprietary suites taking hundreds of megabytes of RAM.

- **No login required** — open the app and get to work.
- **No telemetry or tracking** — zero external connections; your documents and settings stay strictly on your machine (`~/.config/printia/`).
- **No clutter** — clear controls, paper-size profile presets, and contextual help only when you ask for it.
- **Fast and low-RAM** — native lightweight UI (< 45 MB RSS at idle) with a persistent direct connection to your scanner hardware.

> **Language note:** The desktop UI is currently in Spanish. English localization is tracked as an open issue and contributions are welcome.

---

## Implemented Features (v0.2.0)

Printia brings its three core modules together under the lightweight [*"Canvas & Pastel Palette"*](DESIGN.md) design system:

### 1. Clean Pastel UI, Profiles, Two-Tier Tutorials & About Dialog
- **Low-memory native design (< 45 MB RAM)**: bright surfaces (`#F8FAFC` / `#FFFFFF`), pastel accents derived from the official logo, HiDPI-aware `tkinter.ttk` styling, and work-area-aware window sizing that respects desktop panels.
- **Paper-size profiles dropdown**: ships with 11 protected built-in presets (*A4 Color*, *A4 Grayscale 150 DPI*, *A4 Black & White*, *Legal*, *Letter*, *A5 Receipt*, *B5 Book*, *A6 / ID Card*, *4×6" Photo*, *5×7" Photo*, and *Full Bed*) plus atomic saving of custom user profiles in `~/.config/printia/profiles.json`.
- **Non-intrusive two-tier tutorials**:
  - *Initial walkthrough*: a secondary floating window on first run (or via the top bar) guiding through the 5 core areas while highlighting each card in blue (`#245DC1`).
  - *Contextual `?` help*: on-demand buttons on each section that highlight the relevant card and explain its options.
- **About dialog**: displays the full logo, current version, Gemini AI attribution, MIT license info, and a built-in update changelog.

### 2. Scan Module (Persistent `libsane`)
- **Persistent `python3-sane` session**: discovers and opens the scanner once, keeping the session alive between pages to eliminate reconnection delays.
- **Thread-safe worker architecture**: dedicated SANE daemon thread communicating asynchronously with the UI, dynamic `airscan:e0/e1/...` URI normalization, and automatic reconnect retries on USB/eSCL hiccups.
- **Multi-page workflow & real hardware controls**: export to **Multi-page PDF** (lossless `img2pdf`), **Single-page PDF**, **PNG**, and **JPG**; color mode, DPI (`75`–`1200`), standard or custom millimeter scan area, real device brightness/contrast ranges, and a collapsible technical log (hidden by default inside a scrollable left panel).
- **Interactive preview panel**: asynchronous background thumbnails, `±90°` rotation, quick last-page discard, inline zoom/pan, and a full floating zoom viewer.

### 3. Print Module (Direct CUPS Integration)
- **Direct printing without heavy viewers**: uses `python3-cups` with automatic fallback to standard POSIX CUPS tools (`lp`, `lpstat`).
- **Broad format support & live preview**: print and preview **PDFs** (paginated rendering via `pdftoppm`/`gs`), **images** (PNG/JPG/TIFF/WebP), **plain text** (`txt`, `md`, `csv`, `log`, source files), and **Office documents** (`docx`, `odt`, `xlsx`, `pptx` converted on the fly via headless LibreOffice), with inline zoom and a floating zoom viewer.
- **Complete print controls**: live CUPS printer selector and status pill, copies, page ranges (`1-3, 5`), single or duplex (long/short edge), pages per sheet (`1`, `2`, `4`), quality (*Draft ink-saver*, *Normal*, *High*), and fit-to-page.

### 4. Tools Module (CUPS Rescue, Maintenance & PDF Utilities)
- **Print queue & one-click CUPS rescue**: inspect active jobs, cancel individual jobs, or click **Rescue printer** to purge stuck jobs and re-enable/accept jobs on the queue.
- **CMYK maintenance sheet**: instantly generate an A4 CMYK + Black nozzle test and alignment pattern PDF ready to save or print.
- **ID Card A4 mode & PDF merger**: compose front and back card images centered on a single A4 page (from files or the last 2 scanned pages), and merge multiple images or PDFs into one document.

---

## Installation & Requirements

On **Debian / Ubuntu / Linux Mint** systems:

```bash
sudo apt update
sudo apt install -y python3-tk python3-pil python3-sane python3-img2pdf python3-cups python3-pypdf poppler-utils
```

- **Optional (for `.docx` / `.odt` / `.xlsx` / `.pptx` printing & preview):**
  ```bash
  sudo apt install -y libreoffice-writer
  ```

> `python3-img2pdf`, `python3-cups`, `python3-pypdf` (or `qpdf`), and `poppler-utils` (or `ghostscript`) have automatic fallbacks, but installing them is recommended for minimal RAM usage, PDF previews, and direct CUPS communication.

### Running Printia

```bash
git clone https://github.com/FabriTape/Printia.git
cd Printia
python3 printia.py
```

*(For backwards compatibility, running `python3 hp_scan_gui.py` also launches `PrintiaApp`.)*

### Android Alternative (`.apk`)

An **Android native build** (Kotlin + Jetpack Compose, ~6 MB APK) is available in `android/` and published under **[GitHub Releases](https://github.com/FabriTape/Printia/releases)** as a mobile alternative to Linux/Windows desktop:

- **Wi-Fi eSCL / AirScan scanning** (mDNS local discovery) + **Camera / Gallery to Multi-page PDF**.
- **Direct Android printing** via `PrintManager` (Mopria / IPP / Wi-Fi / USB).
- **Paper-size profiles dropdown**, **A4 ID card mode**, **PDF merger**, **CMYK maintenance sheet**, and the **two-tier tutorial & `?` blue-highlight system**.

### Low-Token Localization (`i18n`)

Printia includes a zero-token AST string extractor and SHA-256 incremental translator tool ([`scripts/i18n_tool.py`](scripts/i18n_tool.py)) alongside [`printia/i18n.py`](printia/i18n.py) and `locales/` (`es.json`, `en.json`). It extracts only user-facing strings without sending source code to an LLM, exporting compact TSV deltas only for new or changed strings.

---

## Project Structure

- [`printia.py`](printia.py) — Main desktop entrypoint (`PrintiaApp`).
- [`hp_scan_gui.py`](hp_scan_gui.py) — Backwards-compatible launcher (`HPScanGUI = PrintiaApp`).
- `printia/app.py` — Main window integrating Scan, Print, Tools, zoom viewer, and About dialog.
- `printia/theme.py` — *"Canvas & Pastel Palette"* theme, HiDPI `ttk` styles, and `HighlightCard`.
- `printia/tutorials.py` — Floating 5-step initial tour and contextual `?` help controller.
- `printia/settings.py` & `printia/profiles.py` — Local XDG persistence and paper-size profiles bar.
- `printia/sane_worker.py` — Dedicated persistent `libsane` worker thread.
- `printia/cups_backend.py` — CUPS printing, queue inspection, and printer rescue service.
- `printia/doc_tools.py` — Multi-page PDF packaging, A4 ID card composer, PDF merger, and CMYK test sheet.
- `tests/test_printia.py` — Automated UI, profiles, tutorials, backends, and RAM footprint test suite.

---

## AI Transparency & Supporting the Project

This project was **built with Artificial Intelligence assistance (Gemini)**, combining product design, real hardware testing, and AI-assisted architecture and code generation to deliver a fast, free, open-source utility for the community.

If **Printia** saves you time or aligns with your philosophy and you would like to help cover the **AI tool subscription costs** used to build and maintain it, you can support the project on Ko-fi:

👉 **[https://ko-fi.com/fabritape](https://ko-fi.com/fabritape)**

Stars, bug reports, translations, and pull requests are always welcome!

---

## License & Attribution

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for full details.

**© 2026 FabriTape** — Please credit **FabriTape (2026)** when reusing or redistributing this software.
