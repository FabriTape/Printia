<div align="center">
  <img src="Printia_logo.jpeg" alt="Printia Logo" width="320" />

  # Printia
  **PRINT, SCAN & TOOLS. NOTHING ELSE.**

  [![License: MIT](https://img.shields.io/badge/Licencia-MIT-131F3A.svg)](LICENSE)
  [![Platform: Linux](https://img.shields.io/badge/Plataforma-Linux%20(SANE%20%2B%20CUPS)-1CA0A0.svg)](#instalación-y-requisitos)
  [![Python: 3.9+](https://img.shields.io/badge/Python-3.9%2B-2A67C2.svg)](#instalación-y-requisitos)
  [![Ko-fi](https://img.shields.io/badge/Apoyar%20en%20Ko--fi-FabriTape-F4BE22?logo=ko-fi&logoColor=131F3A)](https://ko-fi.com/fabritape)
</div>

---

**Printia** es una aplicación **open source** de escritorio en Linux para escanear, imprimir documentos y mantener impresoras sin fricción.

Nace con una regla simple: que usar tu impresora o escáner no requiera crear una cuenta en la nube, aceptar telemetría oculta ni instalar suites propietarias de cientos de megabytes.

- **Sin inicio de sesión** — abrís el programa y trabajás.
- **Sin telemetría ni rastreo** — cero conexiones externas; tus documentos y ajustes quedan únicamente en tu equipo (`~/.config/printia/`).
- **Sin vueltas** — controles claros, perfiles desplegables por tamaño de hoja y ayudas contextuales solo cuando vos las pedís.
- **Eficiente en RAM y velocidad** — interfaz nativa liviana (< 45 MB RSS en reposo) y conexión persistente directa con el hardware.

---

## Funcionalidades Implementadas (v0.2.0)

Printia integra sus tres módulos principales bajo el sistema de diseño liviano [*"Lienzo & Paleta Pastel"*](DESIGN.md):

### 1. Interfaz *"Lienzo & Paleta Pastel"*, Perfiles y Tutoriales en Dos Niveles
- **Diseño limpio de bajo consumo (< 45 MB RAM)**: superficies claras (`#F8FAFC` / `#FFFFFF`), acentos pasteles inspirados en la paleta del logo oficial y tipografía adaptada a pantallas HiDPI sobre `tkinter.ttk`.
- **Selector desplegable de perfiles por tamaño de hoja**: incluye 11 perfiles de fábrica protegidos (*A4 Color*, *A4 Factura Gris 150 DPI*, *A4 Blanco y Negro*, *Oficio/Legal*, *Carta/Letter*, *A5 Recibo*, *B5 Libro*, *A6 / DNI*, *Foto 10 × 15 cm*, *Foto 13 × 18 cm* y *Cama completa*) más guardado atómico de perfiles personalizados en `~/.config/printia/profiles.json`.
- **Tutoriales en dos niveles no intrusivos**:
  - *Recorrido inicial de Printia*: ventana flotante secundaria en la primera ejecución (o desde `Tutorial inicial`) que guía por las 5 zonas clave resaltando cada tarjeta en azul (`#245DC1`) sin deformar la ventana principal.
  - *Ayudas contextuales (`?`)*: botones puntuales en cada sección que resaltan en azul la tarjeta consultada y explican sus opciones bajo demanda.

### 2. Módulo Escanear (`libsane` Persistente)
- **Conexión persistente a `python3-sane`**: descubre y abre el escáner una sola vez, manteniéndolo abierto entre páginas para eliminar tiempos muertos de reconexión.
- **Arquitectura *thread-safe***: hilo *worker* dedicado exclusivamente a SANE con comunicación asíncrona hacia la interfaz, tolerancia a índices dinámicos `airscan:e0/e1/...` y reintento automático ante cortes USB/eSCL.
- **Flujo multipágina y control real de hardware**: exportación a **PDF Multipágina** (`img2pdf` sin pérdidas), **PDF de 1 página**, **PNG** y **JPG**; selección de modo, DPI (`75`–`1200`), área física o personalizada en milímetros, brillo/contraste reales del dispositivo y registro técnico colapsable (oculto por defecto).
- **Mesa de vista previa pastel (`#EEF2F6`)**: miniatura asíncrona en segundo plano, rotación exacta en `±90°` y descarte rápido de la última página.

### 3. Módulo Imprimir (Integración Directa con CUPS)
- **Envío directo sin visores pesados**: soporte para `python3-cups` con respaldo automático en herramientas estándar POSIX (`lp`, `lpstat`).
- **Control completo de impresión**: selector de impresoras CUPS con estado en vivo, número de copias, rango de páginas (`Todas` o intervalos como `1-3, 5`), simple o doble faz (borde largo/corto), múltiples páginas por hoja (`1`, `2` o `4`), calidad (*Borrador ahorro de tinta*, *Normal*, *Alta*) y ajuste automático a la hoja.

### 4. Módulo Herramientas (Rescate CUPS, Mantenimiento y PDF)
- **Cola de impresión y rescate CUPS en un clic**: visualización de trabajos activos, cancelación individual y botón **Destrabar impresora** que purga trabajos bloqueados y reactiva la cola (`enable` + `accept`).
- **Hoja de mantenimiento CMYK**: generación inmediata de patrón A4 de prueba y alineación de inyectores CMYK + Negro para guardar o enviar directo a la impresora.
- **Modo DNI en hoja A4 y unión de documentos**: composición centrada de frente y dorso (desde archivos o tomando las últimas 2 páginas escaneadas) en una única página A4 lista para imprimir, además de unión de múltiples imágenes y PDFs en un solo documento.

---

## Instalación y Requisitos

En distribuciones basadas en **Debian / Ubuntu / Linux Mint**:

```bash
sudo apt update
sudo apt install -y python3-tk python3-pil python3-sane python3-img2pdf python3-cups python3-pypdf
```

> `python3-img2pdf`, `python3-cups` y `python3-pypdf` (o `qpdf`) cuentan con respaldos automáticos, pero se recomiendan para ensamblar documentos PDF con consumo mínimo de memoria RAM y comunicación directa con CUPS.

### Ejecución

```bash
git clone https://github.com/FabriTape/Printia.git
cd Printia
python3 printia.py
```

*(Por compatibilidad hacia atrás, ejecutar `python3 hp_scan_gui.py` también inicia `PrintiaApp`.)*

---

## Estructura del Proyecto

- [`printia.py`](printia.py) — Punto de entrada principal de escritorio (`PrintiaApp`).
- [`hp_scan_gui.py`](hp_scan_gui.py) — Lanzador compatible hacia atrás (`HPScanGUI = PrintiaApp`).
- `printia/app.py` — Ventana principal e integración de las vistas Escanear, Imprimir y Herramientas.
- `printia/theme.py` — Paleta *"Lienzo & Paleta Pastel"*, estilos `ttk` HiDPI y tarjetas `HighlightCard`.
- `printia/tutorials.py` — Recorrido inicial flotante de 5 pasos y ayudas contextuales `?` con resalto azul.
- `printia/settings.py` y `printia/profiles.py` — Persistencia local XDG y selector desplegable de perfiles.
- `printia/sane_worker.py` — Hilo persistente dedicado a `libsane`.
- `printia/cups_backend.py` — Servicio de impresión, consulta de colas y rescate CUPS.
- `printia/doc_tools.py` — Empaquetado PDF multipágina, Modo DNI A4, unión de documentos y hoja CMYK.

---

## Transparencia sobre IA y Apoyo al Proyecto

Este programa fue **desarrollado con asistencia de Inteligencia Artificial**, combinando diseño de producto, pruebas sobre hardware real y generación/arquitectura asistida por IA para crear una herramienta libre, rápida y útil para toda la comunidad.

Si **Printia** te ahorra tiempo o te gusta su filosofía y querés apoyar el trabajo para ayudar a **pagar la licencia de las herramientas de IA** con las que se construye y mantiene el proyecto, podés invitar un cafecito acá:

👉 **[https://ko-fi.com/fabritape](https://ko-fi.com/fabritape)**

¡Toda colaboración, estrella en el repositorio, reporte de *issues* o *pull request* suma muchísimo!

---

## Licencia y Autoría

Distribuido bajo la **Licencia MIT**. Consultá el archivo [`LICENSE`](LICENSE) para más detalles.

**© 2026 FabriTape** — Citar a **FabriTape (2026)** al reutilizar o redistribuir este software.
