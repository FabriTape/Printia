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

**Printia** es una aplicación **open source** para el escaneo, la impresión de documentos y la gestión práctica de impresoras en escritorio.

Nace con una regla simple: que usar tu impresora o escáner no requiera crear una cuenta en la nube, aceptar telemetría oculta ni instalar suites propietarias de cientos de megabytes.

- **Sin inicio de sesión** — abrís el programa y trabajás.
- **Sin telemetría ni rastreo** — cero conexiones externas; tus documentos quedan únicamente en tu equipo.
- **Sin vueltas** — controles claros, perfiles rápidos de un clic y ayudas solo cuando vos las pedís.
- **Eficiente en RAM y velocidad** — interfaz nativa liviana y conexión persistente directa con el hardware.

---

## Estado Actual del Proyecto

Actualmente Printia cuenta con su **módulo núcleo de escaneo de alto rendimiento** ([`hp_scan_gui.py`](hp_scan_gui.py)), construido sobre `python3-sane` (`libsane`) en lugar de invocar subprocesos lentos en cada página:

- **Conexión persistente a `libsane`**: descubre y abre el escáner una sola vez, manteniéndolo listo entre hojas para eliminar tiempos muertos de reconexión.
- **Arquitectura *thread-safe***: hilo *worker* dedicado exclusivamente a SANE con comunicación asíncrona hacia la interfaz gráfica (la ventana nunca se congela y permite cancelación en tiempo real).
- **Tolerancia a fallos y cambios de índice**: normalización automática de URIs dinámicos `airscan:e0/e1/...` (eSCL/USB) y reintento automático con reapertura de sesión ante cortes momentáneos.
- **Flujo multipágina y formatos flexibles**: exportación a **PDF Multipágina** (usando `img2pdf` sin pérdidas y con mínimo uso de RAM), **PDF de 1 página**, **PNG** y **JPG**, con numeración correlativa automática sin sobrescribir archivos.
- **Control real del hardware**: lectura dinámica de restricciones del escáner para DPI (`75` a `1200`), modos (`Color`, `Escala de grises`, `Lineart`), tamaños estándar (`A4`, `Letter`, `Legal`, `A5`, fotos) o área personalizada en milímetros, y rangos reales de brillo/contraste.
- **Vista previa inmediata**: miniatura generada en segundo plano, rotación exacta sin pérdidas en `±90°` y descarte rápido de páginas en cola.

---

## Hoja de Ruta (Próximas Funcionalidades)

El desarrollo de Printia avanza hacia una suite integral dividida en **Imprimir**, **Escanear** y **Herramientas**, bajo el sistema estético liviano [*"Lienzo & Paleta Pastel"*](DESIGN.md):

- [ ] **Rediseño visual *"Lienzo & Paleta Pastel"***: fondo blanco limpio, tarjetas de bordes suaves y acentos pasteles inspirados en el logo oficial, manteniendo un consumo mínimo de memoria RAM (< 45 MB).
- [ ] **Perfiles personalizados (1-Click Presets)**: guardado local en JSON (`~/.config/printia/profiles.json`) de tus combinaciones frecuentes de escaneo e impresión (ej. *DNI 300 DPI Gris*, *Factura liviana*, *Foto 600 DPI*, *Borrador doble faz*).
- [ ] **Tutoriales en dos niveles (no intrusivos)**:
  - *Tour de bienvenida* breve al abrir la app por primera vez con las funciones principales (y opción de saltar al instante).
  - *Micro-tutoriales contextuales (`?`)* en las herramientas secundarias, que solo se abren mediante un botón cuando el usuario los necesita.
- [ ] **Módulo de Impresión Directa (CUPS)**: selección de rangos, copias, doble faz, múltiples páginas por hoja (*N-up* / folleto) y modo ahorro de tinta sin depender de visores pesados.
- [ ] **Modo Fotocopiadora y Modo DNI/Credencial**: escaneo directo a impresora en un clic y asistente para acomodar frente y dorso en una misma página.
- [ ] **Caja de Herramientas de Impresora y PDF**: destrabar/purgar colas CUPS bloqueadas en un clic, consulta de estado e insumos (tinta/tóner), página de mantenimiento de cabezales, reordenamiento de páginas, unión/división de PDFs y OCR local opcional (*offline*).

---

## Instalación y Requisitos

En distribuciones basadas en **Debian / Ubuntu / Linux Mint**:

```bash
sudo apt update
sudo apt install -y python3-tk python3-pil python3-sane python3-img2pdf
```

> `python3-img2pdf` es opcional pero muy recomendado para ensamblar documentos PDF largos de forma instantánea y con consumo mínimo de memoria RAM.

### Ejecución

```bash
git clone https://github.com/FabriTape/Printia.git
cd Printia
python3 hp_scan_gui.py
```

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
