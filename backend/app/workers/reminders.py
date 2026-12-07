import logging
import time

from app.core.config import settings
from app.core.db import system_session
from app.core.mail import get_mailer
from app.modules.assistant import memory
from app.modules.calendar.service import generate_reminders, send_email_digests
from app.modules.documents.service import embed_pending, process_queue, recover_pending
from app.modules.whatsapp import service as whatsapp

QUEUE_POLL_SECONDS = 3
HOUSEKEEPING_SECONDS = 60
log = logging.getLogger("orbit.worker")


def housekeeping() -> None:
    with system_session() as db:
        created = generate_reminders(db)
    if created:
        log.info("notifications_created=%d", created)
    mailer = get_mailer()
    if settings.notify_email and mailer is not None:
        with system_session() as db:
            sent = send_email_digests(db, mailer)
        if sent:
            log.info("email_digests_sent=%d", sent)
    filled = embed_pending()
    if filled:
        log.info("embeddings_filled=%d", filled)
    with system_session() as db:
        purged = memory.purge_expired(db)
    if purged:
        log.info("assistant_episodes_purged=%d", purged)
    with system_session() as db:
        purged = whatsapp.purge_expired(db)
    if purged:
        log.info("whatsapp_messages_purged=%d", purged)
    recovered = recover_pending()
    if recovered:
        log.info("documents_reprocessed=%d", recovered)


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    last_housekeeping = 0.0
    while True:
        try:
            processed = process_queue()
            if processed:
                log.info("documents_processed=%d", processed)
            if time.monotonic() - last_housekeeping >= HOUSEKEEPING_SECONDS:
                housekeeping()
                last_housekeeping = time.monotonic()
        except Exception:
            log.exception("worker_cycle_failed")
        time.sleep(QUEUE_POLL_SECONDS)


if __name__ == "__main__":
    run_forever()
