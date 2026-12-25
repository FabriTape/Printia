---
name: printia-linux-print-scan
description: >-
  Arquitectura técnica de Printia en Linux: hilos persistentes thread-safe para libsane
  (python3-sane) y CUPS (python3-cups / lp / ipptool), almacenamiento local XDG sin telemetría
  para perfiles personalizados, tutoriales contextuales livianos y renderizado UI de bajo RAM.
---

# Arquitectura Printia: Escaneo SANE, Impresión CUPS, Perfiles y Bajo RAM

Usar esta skill al desarrollar módulos funcionales de **Printia** (escaneo, impresión, fotocopia, perfiles de usuario, onboarding o mantenimiento de impresoras).

## 1. Reglas Innegociables del Proyecto

1. **Cero telemetría, cero cuentas, cero red externa**: Ningún módulo debe abrir conexiones HTTP/HTTPS hacia internet ni cargar analíticas o recursos remotos. Solo comunicación local USB / LAN (IPP, eSCL/AirScan, Socket/JetDirect, SANE, CUPS).
2. **Presupuesto estricto de RAM (< 50 MB en reposo)**:
   - Prohibido incorporar Electron, PyWebView, QtWebEngine o frameworks basados en Chromium.
   - En Tkinter/ttk, evitar crear cientos de widgets anidados; para bordes redondeados suaves usar imágenes 9-slice pre-generadas una sola vez en memoria con Pillow (~15 KB en caché) o primitivas `tk.Canvas` reutilizables.
3. **Interfaz 100% libre de bloqueos (Non-blocking UI)**:
   - `libsane` **no es thread-safe**: toda llamada (`sane.init`, `get_devices`, `open`, `start`, `snap`, `cancel`, `close`, `exit`) debe vivir en **un único hilo worker dedicado** consumiendo de `sane_cmd_queue`, manteniendo la conexión abierta entre páginas.
   - Las consultas e impresiones **CUPS** (`cups.Connection()` de `python3-cups` o subprocesos `lp`/`lpstat`/`cancel`) deben ejecutarse en un worker asíncrono y reportar estado al hilo principal vía `msg_queue`.

## 2. Almacenamiento Local XDG (Perfiles y Configuración)

Respetar `XDG_CONFIG_HOME` (`~/.config/printia/`):

- `~/.config/printia/settings.json`:
  ```json
  {
    "schema_version": 1,
    "first_run_completed": false,
    "last_scanner_uri": "",
    "last_printer_name": "",
    "default_output_dir": "~/Documentos"
  }
  ```
- `~/.config/printia/profiles.json`:
  Lista de perfiles personalizados (`scan`, `print`, `copy`) con escritura atómica (`tempfile` + `os.replace`) para evitar corrupción ante cortes de energía:
  ```json
  {
    "schema_version": 1,
    "profiles": [
      {
        "id": "dni-gris-300",
        "name": "DNI / Trámite (Gris 300 DPI)",
        "kind": "scan",
        "color_tag": "teal",
        "options": {
          "mode": "gray",
          "dpi": 300,
          "size": "a5",
          "format": "PDF Multipágina",
          "resize": 100,
          "use_bc": true,
          "brightness": 5,
          "contrast": 15
        }
      }
    ]
  }
  ```

## 3. Integración con Impresión y Herramientas CUPS

Priorizar `python3-cups` (`import cups`) con fallback limpio a comandos POSIX estándar (`lp`, `lpstat`, `cancel`):

- **Listar impresoras y estados**: `conn.getPrinters()` → obtener `printer-state` (3=idle, 4=printing, 5=stopped), `printer-state-reasons` (ej. `media-empty`, `toner-low`) y `device-uri`.
- **Imprimir documento con opciones CUPS**:
  `conn.printFile(printer_name, filepath, title, options)` donde `options` mapea directo a IPP/CUPS:
  - Copias: `{"copies": "2"}`
  - Doble faz: `{"sides": "two-sided-long-edge"}` (o `"two-sided-short-edge"`, `"one-sided"`)
  - Rango de páginas: `{"page-ranges": "1-3,5"}`
  - Ahorro de papel (N-up): `{"number-up": "2"}` o `"4"`
  - Calidad / Borrador: `{"print-quality": "3"}` (3=draft, 4=normal, 5=high)
  - Escala a hoja: `{"fit-to-page": "True"}`
- **Gestión de cola y rescate**:
  - Ver trabajos: `conn.getJobs(which_jobs="not-completed", my_jobs=False)`
  - Cancelar trabajo / Purgar cola: `conn.cancelJob(job_id)` / `conn.cancelAllJobs(printer_name)`
  - Reanudar impresora pausada: `conn.enablePrinter(printer_name)` y `conn.acceptJobs(printer_name)`

## 4. Sistema de Tutoriales en Dos Niveles y Barra de Perfiles (0 MB extra en reposo)

0. **Sobriedad Visual y Desplegable de Perfiles**:
   - Usar iconos/emojis **únicamente** en las 3 pestañas principales (`📄 Escanear`, `🖨️ Imprimir`, `🛠️ Herramientas`). Cero emojis en botones internos, perfiles o títulos de ayuda.
   - Presentar los perfiles en un `ttk.Combobox` (desplegable) con una lista amplia de perfiles de fábrica basados en tamaños de hoja (*A4 Color*, *A4 Factura Gris*, *A4 B&N*, *Oficio/Legal*, *Carta/Letter*, *A5 Recibo*, *B5 Libro*, *A6/DNI*, *Foto 10×15*, *Foto 13×18*, *Cama completa*) + los perfiles personalizados del usuario (protegiendo los de fábrica contra borrado accidental).
1. **Tutorial Principal en Segunda Ventana (`tk.Toplevel` + Resalto Sincronizado)**:
   - Se activa si `first_run_completed == false` (o desde el botón `Tutorial inicial` de la cabecera).
   - Abre una segunda ventana flotante compacta titulada `"Recorrido inicial de Printia"` (`tk.Toplevel(root)`, `transient(root)`) de modo que **nunca empuje ni deforme el layout** de la ventana principal.
   - Secuencia de pasos: 1) Dispositivo, 2) Perfiles desplegables, 3) Módulos principales, 4) Vista previa, 5) Parámetros y botones de ayuda (`?`) como cierre natural hacia las ayudas secundarias.
   - Al avanzar entre pasos (`Anterior`, `Siguiente`, `Saltar`), resalta el contenedor real en la ventana principal cambiando su borde a `2–3 px` color acento (`#245DC1`) y su fondo a `#F4F8FF`. Al cerrar la ventana del tutorial, restaura los estilos originales.
2. **Ayudas Secundarias Contextuales (`?`) con Resalto Azul**:
   - Cada sección secundaria incluye un botón compacto `?`.
   - Al abrir cualquier ayuda `?`, **resalta en azul (`#245DC1` / `#F4F8FF`) la tarjeta de esa sección** mientras la ventana/cuadro de ayuda permanece abierto, limpiando el resalto al cerrarse.
   - El título del diálogo muestra directamente el nombre del tema (ej.: `"Perfiles personalizados"`, `"Parámetros de escaneo"`), **sin** anteponer `"Micro-tutorial:"` ni emojis, y destruye el `Toplevel` al cerrarse (`destroy()`).
