"""Receive at most one Azure Storage Queue message per invocation."""
import json
import logging
import re
import signal
import threading
from os import _exit

from ..database import SessionLocal
from ..models import Outbox
from ..services.ingest_service import execute, draining
from ..storage.azure import queue


class Receipt:
    def __init__(self, client, msg):
        self.client, self.id = client, msg.id
        self.content, self.token = msg.content, msg.pop_receipt

    def renew(self, seconds=120):
        updated = self.client.update_message(self.id, self.token, visibility_timeout=seconds)
        self.token = updated.pop_receipt

    def ack(self):
        self.client.delete_message(self.id, self.token)


def handle(receipt):
    try:
        msg = json.loads(receipt.content)
        if (not isinstance(msg, dict) or set(msg) != {"job", "generation"}
                or not re.fullmatch("[a-f0-9]{32}", msg["job"])
                or type(msg["generation"]) is not int or not 0 < msg["generation"] < 2**31):
            raise ValueError
    except (TypeError, ValueError, RecursionError):
        logging.warning("Discarding malformed notification")
        receipt.ack()
        return
    with SessionLocal.begin() as db:
        row = db.query(Outbox).filter_by(id=msg["job"], sequence=msg["generation"]).first()
        job = (row.doc_id, row.generation, row.id) if row else None
    delay = execute(*job, receipt=receipt) if job else 0
    if delay == 0:
        receipt.ack()
    elif delay:
        receipt.renew(delay)


def once():
    from ..cost import allowed
    if not allowed("ingest"):
        return
    client = queue()
    msg = next(iter(client.receive_messages(messages_per_page=1, visibility_timeout=120)), None)
    if msg and not draining.is_set():
        handle(Receipt(client, msg))


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: draining.set())
    watchdog = threading.Timer(900, _exit, args=(1,))
    watchdog.daemon = True
    watchdog.start()
    try:
        once()
    except Exception:
        logging.error("Delivery deferred")
        raise SystemExit(1) from None
