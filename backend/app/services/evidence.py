"""Resolve stored v1 evidence for publication, replay and history."""
import json

from ..schemas import MessageOut


def validate_sources(db, kb_id, messages):
    """Check all references for a history page in batches, including old indexes."""
    from ..models import Chunk, Document
    from sqlalchemy import tuple_

    def key(item):
        return (item.get("doc_id"), item.get("index_version"), item.get("chunk_index"))

    keys = list({key(item) for cites, links, _ in messages for item in cites + links
                 if item.get("source_version") and all(type(i) is int for i in key(item))})
    known = {}
    for start in range(0, len(keys), 250):
        rows = (db.query(Chunk.doc_id, Chunk.index_version, Chunk.chunk_index, Document.source_version,
                         Chunk.page, Chunk.source_file, Document.active_index)
                .join(Document, Document.id == Chunk.doc_id)
                .filter(Document.kb_id == kb_id, Chunk.kb_id == kb_id,
                        tuple_(Chunk.doc_id, Chunk.index_version, Chunk.chunk_index)
                        .in_(keys[start:start + 250])))
        known.update((row[:3], row[3:6]) for row in rows if row[1] == row[6])
    for cites, links, verification in messages:
        for item in cites + links:
            item["available"] = bool(item.get("source_version") and item.get("page")
                                     and known.get(key(item)) == (item["source_version"],
                                                                  item["page"], item.get("source_file")))
        if verification and verification.get("verdict") == "pass":
            if (verification.get("unsupported") != [] or not any(c.get("used") for c in cites)
                    or any(not c["available"] for c in cites if c.get("used", True))
                    or (verification.get("revised") and not verification.get("rechecked"))):
                verification["verdict"] = "unavailable"


def history_message(message):
    evidence = json.loads(message.evidence or "{}")
    links = evidence.get("exam_links", []) if evidence.get("version") == 1 else []
    return MessageOut(id=message.id, role=message.role, content=message.content,
                      citations=json.loads(message.citations or "[]"), exam_links=links,
                      verification=json.loads(message.verification or "null"),
                      created_at=message.created_at)
