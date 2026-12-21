"""Isolate native decoders in a short-lived process with a wall-clock deadline."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from ..config import settings
from ..rag.loader import check_pixels, extract_pages


def decode(data, extension, page=None, snippet=""):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ("source" + extension)
        path.write_bytes(data)
        output = Path(directory) / "result"
        subprocess.run([sys.executable, "-m", "app.services.decode", str(path)],
                       input=json.dumps([page, snippet]).encode(), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=20 if page else 600)
        return output.read_bytes() if page else json.loads(output.read_bytes())


def validate(data, extension):
    """Probe external uploads in the sandboxed child before reserving storage."""
    try:
        decode(data, extension, -1)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("Invalid source") from None


def inspect_source(path):
    if path.suffix == ".pdf":
        import fitz
        with fitz.open(path) as pdf:
            if not pdf.is_pdf or pdf.needs_pass or not 1 <= pdf.page_count <= settings.max_pages:
                raise ValueError
    else:
        from PIL import Image
        with Image.open(path) as source:
            # JPEG has no animation flag (Pillow 12), so read it with a default.
            if source.width * source.height > settings.max_pixels or getattr(source, "is_animated", False):
                raise ValueError
            if source.format != {".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".png": "PNG"}[path.suffix]:
                raise ValueError
            source.verify()


def render(path, number, snippet):
    import fitz

    if path.suffix != ".pdf":
        from io import BytesIO
        from PIL import Image, ImageOps
        with Image.open(path) as source:
            if (number != 1 or source.width * source.height > settings.max_pixels
                    or source.format not in ("JPEG", "PNG", "WEBP")):
                raise ValueError("Image rejected")
            # Phone photos store their rotation in EXIF. Show them upright.
            image = ImageOps.exif_transpose(source)
            image.thumbnail((2000, 2000))
            result = BytesIO()
            image.convert("RGB").save(result, "PNG")
            return result.getvalue()
    with fitz.open(path) as pdf:
        if not pdf.is_pdf or pdf.page_count > settings.max_pages:
            raise ValueError("PDF rejected")
        if not 1 <= number <= min(pdf.page_count, settings.max_pages):
            raise ValueError("Page out of range")
        page = pdf[number - 1]
        check_pixels(page.rect, 130)
        words = snippet.split()
        if words and pdf.is_pdf:
            rects = page.search_for(" ".join(words[:10])) or page.search_for(" ".join(words[:5]))
            for rect in rects[:20]:
                page.add_highlight_annot(rect)
        return page.get_pixmap(dpi=130).tobytes("png")


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource
        # Limit a hostile decoder independent of the parent and container.
        resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
        resource.setrlimit(resource.RLIMIT_FSIZE, (96 * 1024**2, 96 * 1024**2))
    source = Path(sys.argv[1])
    page, snippet = json.loads(sys.stdin.buffer.read())
    output = source.parent / "result"
    if page == -1:
        inspect_source(source)
        output.write_bytes(b"ok")
    elif page:
        output.write_bytes(render(source, page, snippet))
    else:
        pages, skipped = extract_pages(str(source))
        if sum(len(p["text"]) for p in pages) > settings.max_text_chars:
            raise ValueError("Text limit exceeded")
        output.write_bytes(json.dumps([pages, skipped]).encode())
