# Contributing to Printia

Thank you for your interest in contributing to **Printia**! Every bug report, translation, hardware compatibility test, and pull request helps make Linux printing and scanning simpler and lighter for everyone.

## Core Principles

Before opening a pull request, please keep Printia's design philosophy in mind:

- **No login, no telemetry, no external network calls:** Printia operates 100% locally (`~/.config/printia/`).
- **Low RAM footprint (< 45 MB RSS at idle):** Always close `PIL.Image` handles promptly and avoid heavy frameworks or embedded browsers.
- **Clean visual discipline:** Follow the *"Canvas & Pastel Palette"* guidelines in [`DESIGN.md`](DESIGN.md). Emojis are restricted strictly to the three main module tab buttons (`📄 Escanear`, `🖨️ Imprimir`, `🛠️ Herramientas`).
- **Thread-safe hardware access:** All `libsane` operations must run inside the dedicated worker thread in `printia/sane_worker.py`, and CUPS/preview tasks must run asynchronously without blocking the Tkinter main loop.

## Local Development Setup

On Debian / Ubuntu / Linux Mint:

```bash
sudo apt update
sudo apt install -y python3-tk python3-pil python3-sane python3-img2pdf python3-cups python3-pypdf poppler-utils
git clone https://github.com/FabriTape/Printia.git
cd Printia
python3 printia.py
```

## Running the Test Suite

Always run syntax checks and the automated test suite before submitting changes:

```bash
python3 -m py_compile printia.py hp_scan_gui.py printia/*.py
python3 -m unittest discover -s tests -v
```

If running in a headless environment (without an X11 display), wrap the test command with `xvfb-run -a`.

## How to Submit a Pull Request

1. Fork the repository and create a feature or fix branch from `main` (e.g., `fix/cups-queue-refresh` or `feat/english-i18n`).
2. Keep commits focused and descriptive (Conventional Commits style such as `feat:`, `fix:`, `docs:` is encouraged).
3. Ensure all 9+ tests in `tests/test_printia.py` pass without warnings and that the RAM footprint check remains green.
4. Open a Pull Request using the provided template and explain what changed and how you tested it (including scanner/printer model if hardware-related).

## Code of Conduct

Participation in this project is governed by our [Code of Conduct](CODE_OF_CONDUCT.md).
