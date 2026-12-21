"""Extract text from an uploaded document, one entry per page (page numbers power
citations).

PDFs: primary extraction uses pypdf. Pages that come back empty — i.e. scanned or
image-only pages, common for exam papers — are rendered to an image with PyMuPDF
and run through RapidOCR.

Images (a photo of notes, a screenshot): OCR'd directly as a single page.

The OCR engine and heavy imports are loaded lazily, so text-based PDFs pay no OCR
cost.
"""
import os
from pypdf import PdfReader
from PIL import Image, ImageOps
from ..config import settings

# A page with fewer than this many characters of extracted text is treated as
# scanned and sent to OCR.
_MIN_CHARS = 20
# Raw image uploads we OCR directly (no PDF text layer to try first).
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
_ocr_engine = None  # lazy RapidOCR singleton


def _get_ocr():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        import cv2
        cv2.setNumThreads(1)
        _ocr_engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    return _ocr_engine


def _ocr_decoded(img) -> str:
    """Run OCR on a decoded image (numpy array); join detected lines into text."""
    result, _ = _get_ocr()(img)
    return " ".join(line[1] for line in result) if result else ""


def _ocr_image_file(path: str) -> str:
    """OCR a raw image file (jpg/png/...). Reads bytes then decodes so non-ASCII
    paths work; returns "" if the file isn't a decodable image."""
    import numpy as np

    with Image.open(path) as image:
        if image.width * image.height > settings.max_pixels or image.format not in ("JPEG", "PNG", "WEBP"):
            raise ValueError("Unsupported image")
        # Apply the EXIF rotation so OCR reads a phone photo upright.
        upright = ImageOps.exif_transpose(image)
        return _ocr_decoded(np.asarray(upright.convert("RGB"))[:, :, ::-1].copy())


def _ocr_pages(path: str, page_numbers):
    """OCR the given 1-based PDF page numbers. Returns {page_no: text}."""
    import fitz  # PyMuPDF
    import cv2
    import numpy as np

    out = {}
    total = 0
    doc = fitz.open(path)
    try:
        for pno in page_numbers:
            page = doc[pno - 1]
            check_pixels(page.rect, 200)
            # Cap the OCR working set even for a 20 MP source. The detector
            # downsamples large inputs internally. Keep normal pages at 200 dpi.
            dpi = min(200, max(1, int(2500 * 72 / max(page.rect.width, page.rect.height))))
            pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB)
            img = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, 3)
            out[pno] = _ocr_decoded(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
            total += len(out[pno])
            if total > settings.max_text_chars:
                raise ValueError("OCR text limit exceeded")
            del img, pix
    finally:
        doc.close()
    return out


def check_pixels(rect, dpi):
    if (rect.width * dpi / 72 + 1) * (rect.height * dpi / 72 + 1) > settings.max_pixels:
        raise ValueError("Page too large")


def extract_pages(path: str):
    # Raw image upload (e.g. a photo of notes) -> OCR directly as a single page.
    if os.path.splitext(path)[1].lower() in _IMAGE_EXTS:
        if settings.max_ocr_pages < 1:
            raise ValueError('OCR disabled')
        return [{"page": 1, "text": _ocr_image_file(path)}], 0

    reader = PdfReader(path)
    if len(reader.pages) > settings.max_pages or reader.is_encrypted:
        raise ValueError("Unsupported PDF")
    pages, total = [], 0
    for i, pg in enumerate(reader.pages):
        text = pg.extract_text() or ""
        total += len(text)
        if total > settings.max_text_chars:
            raise ValueError("Text limit exceeded")
        pages.append({"page": i + 1, "text": text})

    # Pages with no real text layer -> OCR fallback (scanned documents). OCR is
    # expensive, so bound how many pages we render+recognize per document.
    needs_ocr = [p["page"] for p in pages if len(p["text"].strip()) < _MIN_CHARS]
    skipped = max(0, len(needs_ocr) - settings.max_ocr_pages)
    needs_ocr = needs_ocr[:settings.max_ocr_pages]
    if needs_ocr:
        ocr_text = _ocr_pages(path, needs_ocr)
        for p in pages:
            recovered = ocr_text.get(p["page"], "")
            if recovered.strip():
                p["text"] = recovered
    return pages, skipped
