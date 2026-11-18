import logging
import time

from app.core.db import system_session
from app.modules.calendar.service import generate_reminders
from app.modules.documents.service import recover_pending

INTERVAL_SECONDS = 60
log = logging.getLogger("orbit.worker")


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    while True:
        try:
            with system_session() as db:
                created = generate_reminders(db)
            if created:
                log.info("notifications_created=%d", created)
            recovered = recover_pending()
            if recovered:
                log.info("documents_reprocessed=%d", recovered)
        except Exception:
            log.exception("reminder_cycle_failed")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    run_forever()
