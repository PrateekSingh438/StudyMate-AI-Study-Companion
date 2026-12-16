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
                       timeout=20 if page else 240)
        return output.read_bytes() if page else json.loads(output.read_bytes())


def render(path, number, snippet):
    import fitz

    with fitz.open(path) as pdf:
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
    source = Path(sys.argv[1])
    page, snippet = json.loads(sys.stdin.buffer.read())
    output = source.parent / "result"
    if page:
        output.write_bytes(render(source, page, snippet))
    else:
        pages, skipped = extract_pages(str(source))
        if sum(len(p["text"]) for p in pages) > settings.max_text_chars:
            raise ValueError("Text limit exceeded")
        output.write_bytes(json.dumps([pages, skipped]).encode())
