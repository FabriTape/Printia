"""Herramientas livianas de ensamblado PDF, modo DNI A4 y mantenimiento CMYK.

Diseñadas bajo el presupuesto estricto de memoria RAM de **Printia**:
- Empaqueta imágenes directamente a PDF sin recodificar vía ``img2pdf`` cuando
  está disponible, con respaldo seguro en Pillow cerrando cada ``PIL.Image`` en
  bloques ``finally``.
- Compone frente y dorso de DNI / credencial centrados en una hoja A4 blanca
  (210 × 297 mm) con borde sutil ``#CBD5E1``.
- Une lotes mixtos de imágenes (``.png``, ``.jpg``, ``.jpeg``) y documentos
  ``.pdf`` preservando el orden exacto de páginas.
- Genera una hoja A4 liviana de prueba de inyectores y alineación CMYK + Negro.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
from typing import Any

# Detección en 0 KB de RAM sin importar img2pdf/pikepdf hasta exportar un PDF.
HAS_IMG2PDF: bool = importlib.util.find_spec("img2pdf") is not None


def _load_img2pdf() -> Any:
    """Importa ``img2pdf`` bajo demanda para mantener el arranque < 35 MB RSS."""
    if not HAS_IMG2PDF:
        return None
    try:
        import img2pdf
        return img2pdf
    except ImportError:
        return None

from PIL import Image, ImageDraw, ImageFont

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS

A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
SUPPORTED_MERGE_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf"}


def _ensure_parent_dir(filepath: str) -> None:
    """Crea el directorio padre de ``filepath`` si aún no existe."""
    parent = os.path.dirname(os.path.abspath(filepath))
    if parent:
        os.makedirs(parent, exist_ok=True)


def _to_rgb_white_bg(im: Image.Image) -> Image.Image:
    """Convierte cualquier imagen a ``RGB`` aplanando transparencia sobre blanco."""
    if im.mode == "RGB":
        return im.copy()
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        try:
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            return bg
        finally:
            rgba.close()
    return im.convert("RGB")


def _save_canvas_as_a4_pdf(canvas: Image.Image, output_pdf_path: str, dpi: float) -> str:
    """Guarda un lienzo ``PIL.Image`` RGB como PDF A4 exacto liberando buffers."""
    _ensure_parent_dir(output_pdf_path)

    mod_img2pdf = _load_img2pdf()
    if mod_img2pdf is not None:
        buf = io.BytesIO()
        try:
            canvas.save(buf, format="PNG", dpi=(dpi, dpi))
            layout_fun = mod_img2pdf.get_layout_fun(
                (mod_img2pdf.mm_to_pt(A4_WIDTH_MM), mod_img2pdf.mm_to_pt(A4_HEIGHT_MM))
            )
            pdf_bytes = mod_img2pdf.convert(buf.getvalue(), layout_fun=layout_fun)
            with open(output_pdf_path, "wb") as f:
                f.write(pdf_bytes)
            return output_pdf_path
        except Exception:
            pass
        finally:
            buf.close()

    canvas.save(output_pdf_path, format="PDF", resolution=float(dpi))
    return output_pdf_path


def save_multipage_pdf(
    image_files: list[str],
    pdf_path: str,
    dpi: float = 300.0,
) -> str:
    """Empaqueta una lista de imágenes en un PDF multipágina con mínimo uso de RAM.

    Usa ``img2pdf.convert(image_files)`` como vía primaria sin recodificar en
    memoria, y cae de forma transparente a Pillow cerrando todos los handles en
    un bloque ``finally``.
    """
    if not image_files:
        raise ValueError("No hay imágenes para guardar en el archivo PDF.")
    for path in image_files:
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(f"No se encontró la imagen: {path}")

    _ensure_parent_dir(pdf_path)

    mod_img2pdf = _load_img2pdf()
    if mod_img2pdf is not None:
        try:
            pdf_bytes = mod_img2pdf.convert(list(image_files))
            with open(pdf_path, "wb") as f:
                f.write(pdf_bytes)
            return pdf_path
        except Exception:
            # Si alguna imagen tiene canal alfa RGBA no aceptado directo por img2pdf,
            # continúa al respaldo con cierre garantizado de descriptores.
            pass

    rgb_pages: list[Image.Image] = []
    try:
        for path in image_files:
            with Image.open(path) as src:
                rgb_pages.append(_to_rgb_white_bg(src))
        rgb_pages[0].save(
            pdf_path,
            format="PDF",
            resolution=float(dpi),
            save_all=True,
            append_images=rgb_pages[1:],
        )
    finally:
        for page in rgb_pages:
            try:
                page.close()
            except Exception:
                pass

    return pdf_path


def _prepare_card_image(path: str, dpi: int) -> Image.Image:
    """Carga una cara de documento y ajusta su tamaño dentro de ~95 × 115 mm."""
    max_w_px = max(1, int(round(95.0 / 25.4 * dpi)))
    max_h_px = max(1, int(round(115.0 / 25.4 * dpi)))

    with Image.open(path) as src:
        rgb = _to_rgb_white_bg(src)

    try:
        w, h = rgb.size
        if w > max_w_px or h > max_h_px:
            scale = min(max_w_px / float(w), max_h_px / float(h))
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            resized = rgb.resize((new_w, new_h), RESAMPLE_LANCZOS)
            rgb.close()
            return resized
        return rgb
    except Exception:
        rgb.close()
        raise


def compose_id_card_a4(
    front_path: str,
    back_path: str,
    output_pdf_path: str,
    dpi: int = 300,
) -> str:
    """Compone frente y dorso (DNI / credencial) centrados en una hoja A4 blanca.

    Coloca ``front_path`` arriba y ``back_path`` abajo sobre un lienzo blanco de
    210 × 297 mm a ``dpi`` (ancho máximo de tarjeta ~95 mm preservando relación
    de aspecto, con marco sutil ``#CBD5E1``), guarda en ``output_pdf_path`` y
    cierra todas las imágenes en ``finally``.
    """
    if not front_path or not os.path.isfile(front_path):
        raise FileNotFoundError(f"No se encontró la imagen del frente: {front_path}")
    if not back_path or not os.path.isfile(back_path):
        raise FileNotFoundError(f"No se encontró la imagen del dorso: {back_path}")

    dpi_val = max(72, int(dpi))
    a4_w = int(round(A4_WIDTH_MM / 25.4 * dpi_val))
    a4_h = int(round(A4_HEIGHT_MM / 25.4 * dpi_val))
    gap_px = int(round(22.0 / 25.4 * dpi_val))
    margin_px = int(round(15.0 / 25.4 * dpi_val))
    border_w = max(1, int(round(dpi_val / 150.0)))

    front_im: Image.Image | None = None
    back_im: Image.Image | None = None
    canvas: Image.Image | None = None

    try:
        front_im = _prepare_card_image(front_path, dpi_val)
        back_im = _prepare_card_image(back_path, dpi_val)

        canvas = Image.new("RGB", (a4_w, a4_h), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)

        total_h = front_im.height + gap_px + back_im.height
        if total_h + 2 * margin_px > a4_h:
            gap_px = max(border_w * 4, a4_h - 2 * margin_px - front_im.height - back_im.height)
            total_h = front_im.height + gap_px + back_im.height

        front_x = (a4_w - front_im.width) // 2
        front_y = max(margin_px, (a4_h - total_h) // 2)

        back_x = (a4_w - back_im.width) // 2
        back_y = front_y + front_im.height + gap_px

        canvas.paste(front_im, (front_x, front_y))
        canvas.paste(back_im, (back_x, back_y))

        # Marco sutil #CBD5E1 alrededor de cada cara.
        for x, y, w, h in (
            (front_x, front_y, front_im.width, front_im.height),
            (back_x, back_y, back_im.width, back_im.height),
        ):
            draw.rectangle(
                [x - border_w, y - border_w, x + w + border_w - 1, y + h + border_w - 1],
                outline="#CBD5E1",
                width=border_w,
            )

        return _save_canvas_as_a4_pdf(canvas, output_pdf_path, float(dpi_val))
    finally:
        for handle in (front_im, back_im, canvas):
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass


def _merge_pdf_files(pdf_paths: list[str], output_pdf_path: str) -> None:
    """Une una lista de archivos PDF sin rasterizar páginas."""
    # 1. pypdf (primario en Python puro).
    try:
        from pypdf import PdfReader, PdfWriter  # type: ignore[import-not-found]
    except ImportError:
        PdfReader = None
        PdfWriter = None

    if PdfReader is not None and PdfWriter is not None:
        writer = PdfWriter()
        try:
            for path in pdf_paths:
                reader = PdfReader(path)
                for page in reader.pages:
                    writer.add_page(page)
            with open(output_pdf_path, "wb") as f:
                writer.write(f)
        finally:
            if hasattr(writer, "close"):
                try:
                    writer.close()
                except Exception:
                    pass
        return

    # 2. qpdf CLI (C++ nativo instantáneo).
    qpdf_bin = shutil.which("qpdf")
    if qpdf_bin:
        cmd = [qpdf_bin, "--empty", "--pages", *pdf_paths, "--", output_pdf_path]
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60.0,
            check=False,
        )
        # qpdf usa código 0 (éxito) o 3 (éxito con advertencias menores de estructura PDF).
        if proc.returncode in (0, 3) and os.path.isfile(output_pdf_path):
            return
        err_msg = proc.stderr.strip() or proc.stdout.strip() or f"Código {proc.returncode}"
        raise RuntimeError(f"Error al unir archivos PDF con qpdf: {err_msg}")

    # 3. pikepdf (binding oficial de libqpdf instalado habitualmente en Debian/Ubuntu).
    try:
        import pikepdf  # type: ignore[import-not-found]
    except ImportError:
        pikepdf = None

    if pikepdf is not None:
        with contextlib.ExitStack() as stack:
            dst = stack.enter_context(pikepdf.Pdf.new())
            for path in pdf_paths:
                src = stack.enter_context(pikepdf.Pdf.open(path))
                dst.pages.extend(src.pages)
            dst.save(output_pdf_path)
        return

    # 4. Falta pypdf y qpdf: error claro y accionable en español.
    raise RuntimeError(
        "Para unir documentos PDF se requiere tener instalado 'python3-pypdf' o 'qpdf'. "
        "Instalalos en Debian/Ubuntu ejecutando: sudo apt install -y python3-pypdf qpdf"
    )


def merge_documents_to_pdf(input_paths: list[str], output_pdf_path: str) -> str:
    """Une una combinación de imágenes (``.png``/``.jpg``/``.jpeg``) y ``.pdf`` en un único PDF."""
    if not input_paths:
        raise ValueError("Debe proporcionar al menos un archivo para unir en PDF.")

    exts: list[str] = []
    for path in input_paths:
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(f"No se encontró el archivo de entrada: {path}")
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUPPORTED_MERGE_EXTENSIONS:
            raise ValueError(
                f"Formato no soportado ('{os.path.basename(path)}'). "
                "Use archivos PNG, JPG, JPEG o PDF."
            )
        exts.append(ext)

    _ensure_parent_dir(output_pdf_path)

    # Ruta rápida: si todos los archivos son imágenes, usa save_multipage_pdf directo.
    if ".pdf" not in exts:
        return save_multipage_pdf(list(input_paths), output_pdf_path)

    tmp_dir = tempfile.mkdtemp(prefix="printia_merge_")
    try:
        staged_pdfs: list[str] = []
        for idx, (path, ext) in enumerate(zip(input_paths, exts)):
            if ext == ".pdf":
                staged_pdfs.append(path)
            else:
                tmp_pdf = os.path.join(tmp_dir, f"img_{idx:04d}.pdf")
                save_multipage_pdf([path], tmp_pdf)
                staged_pdfs.append(tmp_pdf)

        _merge_pdf_files(staged_pdfs, output_pdf_path)
        return output_pdf_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _blend_on_white(rgb: tuple[int, int, int], alpha_fraction: float) -> tuple[int, int, int]:
    """Mezcla un color sólido sobre blanco según ``alpha_fraction`` (0.0..1.0)."""
    f = max(0.0, min(1.0, alpha_fraction))
    return (
        int(round(255 * (1.0 - f) + rgb[0] * f)),
        int(round(255 * (1.0 - f) + rgb[1] * f)),
        int(round(255 * (1.0 - f) + rgb[2] * f)),
    )


def generate_cmyk_maintenance_pdf(output_pdf_path: str, dpi: int = 150) -> str:
    """Genera un PDF A4 liviano de 1 página para prueba de inyectores y alineación CMYK + Negro."""
    dpi_val = max(72, int(dpi))
    w = int(round(A4_WIDTH_MM / 25.4 * dpi_val))
    h = int(round(A4_HEIGHT_MM / 25.4 * dpi_val))
    margin = int(round(14.0 / 25.4 * dpi_val))
    line_w = max(1, int(round(dpi_val / 120.0)))

    canvas: Image.Image | None = None
    try:
        canvas = Image.new("RGB", (w, h), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.load_default()

        # Marcas de registro y escuadras de alineación en las 4 esquinas.
        arm = int(round(8.0 / 25.4 * dpi_val))
        corners = [
            (margin, margin, 1, 1),
            (w - margin, margin, -1, 1),
            (margin, h - margin, 1, -1),
            (w - margin, h - margin, -1, -1),
        ]
        for cx, cy, dx, dy in corners:
            draw.line([(cx, cy), (cx + dx * arm, cy)], fill=(19, 31, 58), width=line_w)
            draw.line([(cx, cy), (cx, cy + dy * arm)], fill=(19, 31, 58), width=line_w)
            r = max(3, arm // 3)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(19, 31, 58), width=1)

        inner_left = margin + int(round(8.0 / 25.4 * dpi_val))
        inner_right = w - margin - int(round(8.0 / 25.4 * dpi_val))
        inner_w = inner_right - inner_left

        # Cabecera técnica limpia (sin emojis).
        y = margin + int(round(6.0 / 25.4 * dpi_val))
        draw.text(
            (inner_left, y),
            "PRINTIA - HOJA DE MANTENIMIENTO, INYECTORES Y ALINEACION CMYK + K",
            fill=(19, 31, 58),
            font=font,
        )
        y += int(round(6.0 / 25.4 * dpi_val))
        draw.line([(inner_left, y), (inner_right, y)], fill=(203, 213, 225), width=line_w)
        y += int(round(8.0 / 25.4 * dpi_val))

        # 1. Bloques primarios CMYK + escalas de densidad (100%, 75%, 50%, 25%, 10%).
        channels: list[tuple[str, tuple[int, int, int]]] = [
            ("CYAN (C)", (0, 174, 239)),
            ("MAGENTA (M)", (236, 0, 140)),
            ("YELLOW (Y)", (255, 242, 0)),
            ("BLACK (K)", (0, 0, 0)),
        ]
        steps = [1.0, 0.75, 0.50, 0.25, 0.10]
        bar_h = int(round(20.0 / 25.4 * dpi_val))
        row_gap = int(round(7.0 / 25.4 * dpi_val))
        step_w = inner_w // len(steps)

        for label, base_rgb in channels:
            draw.text((inner_left, y), label, fill=(19, 31, 58), font=font)
            y += int(round(4.5 / 25.4 * dpi_val))
            for idx, pct in enumerate(steps):
                x0 = inner_left + idx * step_w
                x1 = inner_right if idx == len(steps) - 1 else (x0 + step_w - 2)
                fill_rgb = _blend_on_white(base_rgb, pct)
                draw.rectangle([x0, y, x1, y + bar_h], fill=fill_rgb, outline=(203, 213, 225), width=1)
            y += bar_h + row_gap

        # 2. Escalera diagonal de verificación de inyectores individuales.
        y += int(round(4.0 / 25.4 * dpi_val))
        draw.text(
            (inner_left, y),
            "PATRON ESCALONADO DE INYECTORES (VERIFICAR CONTINUIDAD SIN CORTES)",
            fill=(19, 31, 58),
            font=font,
        )
        y += int(round(6.0 / 25.4 * dpi_val))

        nozzle_box_h = int(round(42.0 / 25.4 * dpi_val))
        col_gap = int(round(4.0 / 25.4 * dpi_val))
        col_w = (inner_w - 3 * col_gap) // 4
        n_rungs = 16
        rung_step_y = max(2, (nozzle_box_h - 8) // n_rungs)

        for c_idx, (_label, base_rgb) in enumerate(channels):
            bx0 = inner_left + c_idx * (col_w + col_gap)
            bx1 = bx0 + col_w
            draw.rectangle([bx0, y, bx1, y + nozzle_box_h], outline=(203, 213, 225), width=1)
            seg_w = max(4, (col_w - 12) // 4)
            for r_idx in range(n_rungs):
                sx0 = bx0 + 6 + (r_idx % 4) * seg_w
                sx1 = min(bx1 - 4, sx0 + seg_w - 2)
                sy = y + 4 + r_idx * rung_step_y
                draw.line([(sx0, sy), (sx1, sy)], fill=base_rgb, width=max(1, line_w))

        y += nozzle_box_h + int(round(10.0 / 25.4 * dpi_val))

        # 3. Parches secundarios de mezcla RGB + gris compuesto.
        draw.text(
            (inner_left, y),
            "MEZCLA SECUNDARIA (R / G / B / GRIS NEUTRO)",
            fill=(19, 31, 58),
            font=font,
        )
        y += int(round(5.0 / 25.4 * dpi_val))
        mix_colors = [
            ("M+Y (ROJO)", (229, 37, 33)),
            ("C+Y (VERDE)", (0, 166, 81)),
            ("C+M (AZUL)", (46, 49, 146)),
            ("GRIS MEDIO", (128, 128, 128)),
        ]
        patch_h = int(round(18.0 / 25.4 * dpi_val))
        for m_idx, (m_lbl, m_rgb) in enumerate(mix_colors):
            px0 = inner_left + m_idx * (col_w + col_gap)
            px1 = px0 + col_w
            draw.rectangle([px0, y, px1, y + patch_h], fill=m_rgb, outline=(203, 213, 225), width=1)
            draw.text((px0 + 2, y + patch_h + 2), m_lbl, fill=(90, 107, 130), font=font)

        y += patch_h + int(round(12.0 / 25.4 * dpi_val))

        # 4. Regla vernier de alineación bidireccional vertical y horizontal.
        draw.text(
            (inner_left, y),
            "REGLA DE ALINEACION BIDIRECCIONAL Y PARALELISMO",
            fill=(19, 31, 58),
            font=font,
        )
        y += int(round(6.0 / 25.4 * dpi_val))
        ruler_h = int(round(18.0 / 25.4 * dpi_val))
        draw.rectangle([inner_left, y, inner_right, y + ruler_h], outline=(203, 213, 225), width=1)

        n_ticks = 40
        tick_dx = inner_w / float(n_ticks)
        mid_y = y + ruler_h // 2
        draw.line([(inner_left, mid_y), (inner_right, mid_y)], fill=(0, 0, 0), width=1)
        for t_idx in range(1, n_ticks):
            tx = int(round(inner_left + t_idx * tick_dx))
            tick_len = (ruler_h // 2 - 2) if (t_idx % 5 == 0) else (ruler_h // 4)
            color = (0, 0, 0) if (t_idx % 2 == 0) else (0, 174, 239)
            draw.line([(tx, mid_y - tick_len), (tx, mid_y + tick_len)], fill=color, width=1)

        return _save_canvas_as_a4_pdf(canvas, output_pdf_path, float(dpi_val))
    finally:
        if canvas is not None:
            try:
                canvas.close()
            except Exception:
                pass
