"""Replay the latest deletion journal against an isolated restore before enabling writers."""
import argparse
import json
from pathlib import Path

from ..database import SessionLocal
from ..models import Document, KnowledgeBase, Tombstone, User
from ..services.purge import purge_account, purge_course, purge_document


def replay(db, tokens):
    for token in set(tokens):
        if not isinstance(token, str) or len(token) not in (32, 64):
            raise ValueError("Invalid receipt")
        for model, column, purge in ((User, User.storage_id, purge_account),
                                     (KnowledgeBase, KnowledgeBase.storage_id, purge_course),
                                     (Document, Document.source_version, purge_document)):
            item = db.query(model).filter(column == token).with_for_update().first()
            if item:
                purge(db, item)
                db.flush()
        if not db.get(Tombstone, token):
            db.add(Tombstone(token=token))
            db.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("--isolated-restore", action="store_true")
    args = parser.parse_args()
    with SessionLocal.begin() as session:
        if args.isolated_restore:
            replay(session, json.loads(args.journal.read_text()))
        else:
            with args.journal.open("x") as file:
                json.dump([row.token for row in session.query(Tombstone)], file)
