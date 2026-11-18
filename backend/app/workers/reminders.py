import logging
import time

from app.core.db import SessionLocal
from app.modules.calendar.service import generate_reminders

INTERVAL_SECONDS = 60
log = logging.getLogger("orbit.worker")


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    while True:
        try:
            with SessionLocal() as db:
                created = generate_reminders(db)
            if created:
                log.info("notifications_created=%d", created)
        except Exception:
            log.exception("reminder_cycle_failed")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    run_forever()
