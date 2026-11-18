from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.modules.calendar.models import CalendarEvent, Notification, Task
from app.modules.cases.models import LegalCase


def _notify(db: Session, org_id: int, user_id: int, kind: str, message: str, entity: str, entity_id: int) -> bool:
    exists = db.scalar(select(Notification.id).where(
        Notification.user_id == user_id, Notification.kind == kind,
        Notification.entity == entity, Notification.entity_id == entity_id))
    if exists:
        return False
    db.add(Notification(organization_id=org_id, user_id=user_id, kind=kind, message=message[:400],
                        entity=entity, entity_id=entity_id))
    return True


def generate_reminders(db: Session) -> int:
    """Pensada para correr periodicamente desde un worker; es idempotente por (usuario, tipo, entidad)."""
    now, created = utcnow(), 0
    events = db.scalars(select(CalendarEvent).where(
        CalendarEvent.status == "confirmed", CalendarEvent.remind_minutes_before.is_not(None),
        CalendarEvent.starts_at > now))
    for e in events:
        if e.starts_at - timedelta(minutes=e.remind_minutes_before) > now:
            continue
        recipients = {e.created_by_id}
        if e.case_id and (case := db.get(LegalCase, e.case_id)) and case.responsible_user_id:
            recipients.add(case.responsible_user_id)
        for uid in recipients:
            created += _notify(db, e.organization_id, uid, "event_reminder", f"Proximo: {e.title}", "event", e.id)

    overdue = db.scalars(select(Task).where(Task.done.is_(False), Task.due_at.is_not(None), Task.due_at < now))
    for t in overdue:
        created += _notify(db, t.organization_id, t.assignee_id or t.created_by_id, "task_overdue",
                           f"Tarea vencida: {t.title}", "task", t.id)
    db.commit()
    return created
