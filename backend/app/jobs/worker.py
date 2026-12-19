"""Drain Azure Storage Queue messages, one at a time, within one job execution."""
import json
import logging
import re
import signal
import threading
import time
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
    """Handle at most one message. Returns whether one was received."""
    from ..cost import allowed
    if not allowed("ingest"):
        return False
    client = queue()
    msg = next(iter(client.receive_messages(messages_per_page=1, visibility_timeout=120)), None)
    if msg and not draining.is_set():
        handle(Receipt(client, msg))
    return bool(msg)


# Each execution pays a cold start (image pull and model load), so later messages
# reuse it. Stop early enough that a started document finishes before the 900 s watchdog.
DRAIN_SECONDS = 300
DRAIN_LIMIT = 25


def drain(deadline=DRAIN_SECONDS, limit=DRAIN_LIMIT, clock=time.monotonic):
    start, handled = clock(), 0
    while handled < limit and clock() - start < deadline and not draining.is_set():
        if not once():
            break
        handled += 1
    return handled


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: draining.set())
    watchdog = threading.Timer(900, _exit, args=(1,))
    watchdog.daemon = True
    watchdog.start()
    try:
        drain()
    except Exception:
        logging.error("Delivery deferred")
        raise SystemExit(1) from None
