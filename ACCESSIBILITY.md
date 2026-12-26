# Accessibility Statement for Printia

**Printia** aims to be a clear, comfortable, and accessible desktop tool for scanning, printing, and printer maintenance on Linux, including on older or low-resource hardware.

## Current Accessibility Practices

- **High-contrast readable surfaces:** Printia uses dark navy primary text (`#131F3A`) on clean white/off-white surfaces (`#FFFFFF` / `#F8FAFC`) and avoids low-contrast dark-on-dark placeholders.
- **HiDPI-aware sizing:** Font metrics and `Treeview` row heights are computed dynamically at runtime instead of using cramped hardcoded pixel heights.
- **Work-area-aware window layout:** Window dimensions adapt to the desktop work area (`_NET_WORKAREA`) so controls are not clipped behind taskbars or panels.
- **Keyboard shortcuts & non-blocking dialogs:**
  - Floating walkthrough (`Recorrido inicial`), contextual `?` help dialogs, the `About` window, and the zoom viewer can all be dismissed with `Esc`.
  - The zoom viewer supports `+`, `-`, and `0` keyboard controls for zooming images, PDFs, and plain-text previews.
- **Clear visual focus cues:** Active tutorial and contextual help sections highlight the corresponding card with a high-contrast 3 px blue border (`#245DC1`).
- **Screen-reader-friendly copy discipline:** Decorative emojis are omitted from body labels, dialogs, and buttons (used only on the 3 primary module tabs).

## Known Limitations

- **Tkinter / X11 screen reader support:** Because Printia is built on Python's standard `tkinter`/`ttk` to keep RAM usage under 45 MB, native AT-SPI screen reader integration on Linux is more limited than in GTK4 or Qt applications.
- **Language:** The desktop interface is currently available in Spanish only (English localization is planned).
- **Dark / high-contrast system themes:** Printia currently uses a fixed light pastel palette and does not yet ship a dedicated high-contrast or dark theme preset.

## Reporting Accessibility Barriers

If you encounter an accessibility barrier—such as keyboard navigation traps, clipped text at high DPI scaling, or contrast issues—please open an issue at [github.com/FabriTape/Printia/issues](https://github.com/FabriTape/Printia/issues) and describe your desktop environment, display scaling, and the problem encountered.
