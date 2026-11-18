from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import utcnow
from app.modules.calendar.models import CalendarEvent, Notification, Task
from app.modules.cases.models import LegalCase
from app.modules.identity.models import User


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


def send_email_digests(db: Session, mailer) -> int:
    """Un correo por usuario con la cantidad de notificaciones sin leer. No incluye titulos ni datos de
    expedientes: el correo viaja por canales que el estudio no controla."""
    now = utcnow()
    since = now - timedelta(days=1)
    rows = db.execute(
        select(Notification.user_id, func.count())
        .join(User, User.id == Notification.user_id)
        .where(Notification.emailed_at.is_(None), Notification.read.is_(False), Notification.created_at > since,
               User.is_active.is_(True), User.email_notifications.is_(True))
        .group_by(Notification.user_id)).all()
    sent = 0
    for user_id, count in rows:
        user = db.get(User, user_id)
        try:
            mailer.send(user.email, "ORBIT LEGAL: tienes notificaciones nuevas",
                        f"Tienes {count} notificacion(es) sin leer. Ingresa a {settings.app_url}/notifications para verlas.")
        except Exception:
            # Sin marcar: se reintenta en el siguiente ciclo.
            continue
        for n in db.scalars(select(Notification).where(
                Notification.user_id == user_id, Notification.emailed_at.is_(None))):
            n.emailed_at = now
        sent += 1
    db.commit()
    return sent
