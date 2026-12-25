---
name: pdf-processing
description: >-
  Guía y procedimientos para manipular, ensamblar, rotar, comprimir, imponer (N-up / folleto)
  y aplicar OCR local a archivos PDF en Python y Linux con mínimo consumo de memoria RAM.
  Importada y adaptada de anthropics/skills (pdf) para Printia.
---

# Procesamiento Eficiente de PDFs (Low-RAM)

Usar esta skill al implementar o mantener exportación de escaneos, herramientas PDF, imposición de páginas para impresión o reconocimiento de texto (OCR) offline en **Printia**.

## Principios de Bajo Consumo de RAM en Printia

1. **Empaquetado sin recodificar (`img2pdf`)**:
   - Para convertir lotes de imágenes escaneadas (JPEG/PNG) en PDF multipágina, priorizar siempre `img2pdf.convert(lista_rutas)` escribiendo directo a disco. Evita cargar todas las páginas descomprimidas simultáneamente en objetos `PIL.Image`.
   - Mantener Pillow (`save_all=True, append_images=...`) únicamente como respaldo cuando `python3-img2pdf` no esté disponible, cerrando explícitamente cada descriptor (`im.close()`) en bloques `finally`.

2. **Operaciones estructurales sin rasterizar (`pypdf` / `qpdf`)**:
   - Para **unir**, **dividir**, **reordenar** o **rotar** PDFs ya creados, operar sobre el árbol de objetos PDF (`pypdf.PdfReader` / `PdfWriter` o `qpdf`) en lugar de convertir páginas a imagen.

## Recetas Rápidas en Python

### Unir y reordenar páginas (`pypdf`)
```python
from pypdf import PdfReader, PdfWriter

def merge_pdfs(input_paths: list[str], output_path: str) -> None:
    writer = PdfWriter()
    for path in input_paths:
        reader = PdfReader(path)
        for page in reader.pages:
            writer.add_page(page)
    with open(output_path, "wb") as f:
        writer.write(f)
```

### Dividir o extraer rangos de páginas
```python
from pypdf import PdfReader, PdfWriter

def extract_pages(input_path: str, indices_zero_based: list[int], output_path: str) -> None:
    reader = PdfReader(input_path)
    writer = PdfWriter()
    for idx in indices_zero_based:
        if 0 <= idx < len(reader.pages):
            writer.add_page(reader.pages[idx])
    with open(output_path, "wb") as f:
        writer.write(f)
```

### Rotación sin pérdida
```python
from pypdf import PdfReader, PdfWriter

def rotate_pdf_page(input_path: str, page_idx: int, degrees_cw: int, output_path: str) -> None:
    reader = PdfReader(input_path)
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if i == page_idx:
            page.rotate(degrees_cw)  # Múltiplos de 90
        writer.add_page(page)
    with open(output_path, "wb") as f:
        writer.write(f)
```

## Herramientas CLI Livianas de Sistema (Linux)

- **`qpdf`** (operaciones instantáneas en C++):
  - Unir: `qpdf --empty --pages a.pdf b.pdf -- unido.pdf`
  - Extraer rango: `qpdf entrada.pdf --pages . 1-5 -- salida.pdf`
  - Rotar: `qpdf entrada.pdf salida.pdf --rotate=+90:1`
- **`pdftotext` / `pdfimages` (`poppler-utils`)**:
  - Extraer texto: `pdftotext -layout documento.pdf salida.txt`
  - Extraer imágenes originales sin pérdida: `pdfimages -all documento.pdf prefijo`
- **OCR 100% Offline (Opcional si el usuario instaló Tesseract)**:
  - `ocrmypdf -l spa+eng --skip-text escaneo.pdf escaneo_buscable.pdf`
  - O página por página con `tesseract pagina_001.png salida -l spa pdf` en un hilo worker dedicado.

## Verificación
- Comprobar siempre que los archivos temporales en `tempfile.mkdtemp(prefix="printia_")` se eliminen al cerrar o limpiar la cola.
- Verificar uso de memoria procesando lotes de 20+ páginas A4 a 300 DPI sin superar ~80 MB RSS.
