"""Recover missed notifications and deletions without importing model runners."""
import logging

from .dispatch import repair
from ..services.purge import drain_cleanup


def run():
    drain_cleanup()
    repair()
    from ..services.chat_runs import expire_abandoned
    expire_abandoned()


if __name__ == "__main__":
    try:
        run()
    except Exception:
        logging.error("Reconciliation deferred")
        raise SystemExit(1) from None
