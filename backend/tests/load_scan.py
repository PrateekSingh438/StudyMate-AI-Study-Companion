"""Synthetic worst-case scan and preview inside a disposable offline worker."""
import io
import json
import os
from pathlib import Path
import tempfile
from time import monotonic

import fitz
from PIL import Image, ImageDraw, ImageFont

scratch = tempfile.TemporaryDirectory()
os.environ.update(STUDYMATE_ENV_FILE="", DATABASE_URL="sqlite:///"+scratch.name+"/scan.db",
                  GROQ_API_KEY="", HF_HUB_OFFLINE="1", PROCESS_ROLE="worker")
from app.database import SessionLocal, init_db
from app.models import Document, DocumentFile, KnowledgeBase, User
from app.services.decode import decode
from app.services.ingest_service import execute

init_db()
image = Image.new("RGB", (4000, 5000), "white")
ImageDraw.Draw(image).text((200, 2000), "StudyMate binary search tree", fill="black",
                           font=ImageFont.load_default(size=200))
source = io.BytesIO()
image.save(source, format="PNG")
image.close()
png = source.getvalue()
del source
with fitz.open() as pdf:
    ref = 0
    for n in range(200):
        page = pdf.new_page(width=1439, height=1799)
        ref = page.insert_image(page.rect, xref=ref, stream=png)
    scan = pdf.tobytes(deflate=True)
scan += b" "*(25*1024**2-len(scan))
assert len(scan) == 25*1024**2
for ext, raw in [(".png", png), (".pdf", scan)]:
    with SessionLocal.begin() as db:
        doc = Document(kb=KnowledgeBase(name="Synthetic", owner=User(
            email=ext[1:]+"@example.org", hashed_password="unused")), filename="scan"+ext)
        db.add(doc)
        db.flush()
        key = doc.id, doc.generation
        db.add(DocumentFile(doc_id=doc.id, kb_id=doc.kb_id, content=raw))
    start = monotonic()
    assert decode(raw, ext, 1).startswith(b"\x89PNG")
    preview = monotonic()-start
    result = execute(*key)
    with SessionLocal() as db:
        doc = db.get(Document, key[0])
        print(json.dumps(dict(ext=ext, seconds=monotonic()-start, preview=preview,
                              status=doc.status, skipped=doc.skipped_pages, chunks=doc.num_chunks,
                              peak=int(Path("/sys/fs/cgroup/memory.peak").read_text()),
                              cpu=Path("/sys/fs/cgroup/cpu.stat").read_text())))
        assert result == 0 and doc.status == "ready"
        assert doc.skipped_pages == (100 if ext == ".pdf" else 0)
