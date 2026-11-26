from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.audit import service as audit
from app.modules.calendar.models import CalendarEvent, Notification, Task
from app.modules.cases.models import LegalCase
from app.modules.cases.router import get_case, visible_cases
from app.modules.documents.models import Document, DocumentExtraction
from app.modules.identity.deps import require
from app.modules.identity.models import User

router = APIRouter()

EVENT_KINDS = "^(audiencia|comparecencia|reunion|alegato|vencimiento|recordatorio|interno)$"


class EventIn(BaseModel):
    kind: str = Field(pattern=EVENT_KINDS)
    title: str = Field(min_length=2, max_length=200)
    starts_at: datetime
    ends_at: datetime | None = None
    all_day: bool = False
    case_id: int | None = None
    description: str | None = None
    remind_minutes_before: int | None = Field(default=None, ge=0, le=60 * 24 * 30)


class EventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    description: str | None = None
    remind_minutes_before: int | None = Field(default=None, ge=0, le=60 * 24 * 30)


class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    due_at: datetime | None = None
    case_id: int | None = None
    assignee_id: int | None = None


def _visible_events(user: User):
    visible_case = CalendarEvent.case_id.in_(select(LegalCase.id).where(visible_cases(user)))
    return (CalendarEvent.organization_id == user.organization_id) & or_(
        CalendarEvent.case_id.is_(None), visible_case)


def _event_out(e: CalendarEvent) -> dict:
    return {"id": e.id, "kind": e.kind, "title": e.title, "description": e.description,
            "starts_at": e.starts_at, "ends_at": e.ends_at, "all_day": e.all_day, "case_id": e.case_id,
            "status": e.status, "source_document_id": e.source_document_id,
            "confirmed_by_id": e.confirmed_by_id}


def _get_event(db: Session, user: User, event_id: int) -> CalendarEvent:
    event = db.scalar(select(CalendarEvent).where(CalendarEvent.id == event_id, _visible_events(user)))
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return event


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@router.post("/events", status_code=status.HTTP_201_CREATED)
def create_event(body: EventIn, user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    if body.case_id is not None:
        get_case(db, user, body.case_id)
    is_lawyer = "cases:approve" in user.permission_codes
    # Los plazos los revisa el abogado: lo que registra otra persona queda como sugerido.
    pending = body.kind == "vencimiento" and not is_lawyer
    data = body.model_dump()
    data["starts_at"] = _aware(body.starts_at)
    event = CalendarEvent(
        organization_id=user.organization_id, created_by_id=user.id,
        status="suggested" if pending else "confirmed",
        confirmed_by_id=None if pending else user.id, **data)
    db.add(event)
    db.flush()
    audit.record(db, "event.created", org_id=user.organization_id, actor_id=user.id,
                 entity="event", entity_id=event.id, detail={"kind": event.kind, "status": event.status})
    db.commit()
    return _event_out(event)


@router.get("/events")
def list_events(
    start: datetime | None = None, end: datetime | None = None, case_id: int | None = None,
    include_suggested: bool = False,
    user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
):
    stmt = select(CalendarEvent).where(_visible_events(user))
    if start:
        stmt = stmt.where(CalendarEvent.starts_at >= _aware(start))
    if end:
        stmt = stmt.where(CalendarEvent.starts_at < _aware(end))
    if case_id:
        stmt = stmt.where(CalendarEvent.case_id == case_id)
    if not include_suggested:
        stmt = stmt.where(CalendarEvent.status == "confirmed")
    return [_event_out(e) for e in db.scalars(stmt.order_by(CalendarEvent.starts_at).limit(500))]


@router.patch("/events/{event_id}")
def update_event(event_id: int, body: EventPatch,
                 user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    event = _get_event(db, user, event_id)
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(event, field, _aware(value) if isinstance(value, datetime) else value)
    if event.kind == "vencimiento" and "cases:approve" not in user.permission_codes:
        event.status, event.confirmed_by_id = "suggested", None
    audit.record(db, "event.updated", org_id=user.organization_id, actor_id=user.id,
                 entity="event", entity_id=event.id, detail={"fields": sorted(changes)})
    db.commit()
    return _event_out(event)


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    event = _get_event(db, user, event_id)
    audit.record(db, "event.deleted", org_id=user.organization_id, actor_id=user.id,
                 entity="event", entity_id=event.id, detail={"title": event.title, "kind": event.kind})
    db.delete(event)
    db.commit()


@router.post("/events/{event_id}/confirm")
def confirm_event(event_id: int, user: User = Depends(require("cases:approve")), db: Session = Depends(get_db)):
    event = _get_event(db, user, event_id)
    event.status, event.confirmed_by_id = "confirmed", user.id
    audit.record(db, "event.confirmed", org_id=user.organization_id, actor_id=user.id,
                 entity="event", entity_id=event.id)
    db.commit()
    return _event_out(event)


@router.post("/documents/{document_id}/suggest-events")
def suggest_events_from_document(document_id: int, user: User = Depends(require("calendar:write")),
                                 db: Session = Depends(get_db)):
    doc = db.scalar(select(Document).where(
        Document.id == document_id, Document.organization_id == user.organization_id))
    if doc is None or (doc.case_id is not None and db.scalar(
            select(LegalCase.id).where(LegalCase.id == doc.case_id, visible_cases(user))) is None):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    # Solo desde datos ya confirmados por el abogado; el computo de plazos nunca es automatico.
    dates = db.scalars(select(DocumentExtraction).where(
        DocumentExtraction.document_id == doc.id, DocumentExtraction.field == "fecha_audiencia",
        DocumentExtraction.status == "confirmed")).all()
    created = []
    for ext in dates:
        day = date.fromisoformat(ext.value)
        # Medianoche en Chile, no en UTC: 00:00 UTC es la noche anterior en Santiago y la audiencia aparecia un dia antes.
        start = datetime.combine(day, time.min, tzinfo=ZoneInfo("America/Santiago"))
        exists = db.scalar(select(CalendarEvent.id).where(
            CalendarEvent.source_document_id == doc.id, CalendarEvent.starts_at == start))
        if exists:
            continue
        event = CalendarEvent(
            organization_id=user.organization_id, case_id=doc.case_id, kind="audiencia",
            title=f"Audiencia (documento {doc.filename})", starts_at=start, all_day=True,
            status="suggested", source_document_id=doc.id, created_by_id=user.id)
        db.add(event)
        db.flush()
        created.append(_event_out(event))
    audit.record(db, "event.suggested_from_document", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id, detail={"count": len(created)})
    db.commit()
    return created


def _visible_tasks(user: User):
    visible_case = Task.case_id.in_(select(LegalCase.id).where(visible_cases(user)))
    return (Task.organization_id == user.organization_id) & or_(Task.case_id.is_(None), visible_case)


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(body: TaskIn, user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    if body.case_id is not None:
        get_case(db, user, body.case_id)
    if body.assignee_id is not None:
        assignee = db.get(User, body.assignee_id)
        if assignee is None or assignee.organization_id != user.organization_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_user")
    task = Task(organization_id=user.organization_id, created_by_id=user.id, **body.model_dump())
    db.add(task)
    db.flush()
    audit.record(db, "task.created", org_id=user.organization_id, actor_id=user.id,
                 entity="task", entity_id=task.id)
    db.commit()
    return {"id": task.id, "title": task.title}


@router.get("/tasks")
def list_tasks(pending: bool = True, mine: bool = False,
               user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    stmt = select(Task).where(_visible_tasks(user))
    if pending:
        stmt = stmt.where(Task.done.is_(False))
    if mine:
        stmt = stmt.where(Task.assignee_id == user.id)
    rows = db.scalars(stmt.order_by(Task.due_at.asc().nulls_last(), Task.id))
    return [{"id": t.id, "title": t.title, "due_at": t.due_at, "case_id": t.case_id,
             "assignee_id": t.assignee_id, "done": t.done} for t in rows]


@router.post("/tasks/{task_id}/complete")
def complete_task(task_id: int, user: User = Depends(require("calendar:write")), db: Session = Depends(get_db)):
    task = db.scalar(select(Task).where(Task.id == task_id, _visible_tasks(user)))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    task.done = True
    audit.record(db, "task.completed", org_id=user.organization_id, actor_id=user.id,
                 entity="task", entity_id=task.id)
    db.commit()
    return {"id": task.id, "done": True}


@router.get("/notifications")
def list_notifications(unread: bool = True, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread:
        stmt = stmt.where(Notification.read.is_(False))
    return [{"id": n.id, "kind": n.kind, "message": n.message, "entity": n.entity,
             "entity_id": n.entity_id, "created_at": n.created_at}
            for n in db.scalars(stmt.order_by(Notification.id.desc()).limit(100))]


@router.post("/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(notification_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    n.read = True
    db.commit()
