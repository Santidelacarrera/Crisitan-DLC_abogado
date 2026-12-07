from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.cases.models import (
    CaseAccess, CaseMovement, CaseParty, Court, LegalCase, PrivateNote,
)
from app.modules.calendar.models import CalendarEvent, Task
from app.modules.clients.models import Client, Counterparty
from app.modules.documents.models import Document
from app.modules.erasure.service import EraseIn, Erased, erase_case, matches_confirmation, remove_files
from app.modules.identity.deps import require
from app.modules.identity.models import User

router = APIRouter()

ADMIN_STATES = "^(draft|active|suspended|closed|archived)$"
# Estos campos reflejan juicio del abogado o estado procesal confirmado; la secretaria no los toca.
LAWYER_ONLY_FIELDS = {"procedural_state", "strategic_state", "admin_state", "is_restricted", "responsible_user_id"}


class CaseFields(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    client_id: int | None = None
    court_id: int | None = None
    responsible_user_id: int | None = None
    materia: str | None = Field(default=None, max_length=40)
    procedure_type: str | None = Field(default=None, max_length=120)
    rol: str | None = Field(default=None, max_length=40)
    rit: str | None = Field(default=None, max_length=40)
    ruc: str | None = Field(default=None, max_length=40)
    year: int | None = Field(default=None, ge=1900, le=2100)
    caratula: str | None = Field(default=None, max_length=300)
    external_id: str | None = Field(default=None, max_length=80)
    procedural_state: str | None = Field(default=None, max_length=40)
    admin_state: str | None = Field(default=None, pattern=ADMIN_STATES)
    strategic_state: str | None = Field(default=None, max_length=40)
    description: str | None = None
    is_restricted: bool | None = None


class CaseCreate(CaseFields):
    name: str = Field(min_length=2, max_length=200)
    client_id: int


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    client_id: int
    court_id: int | None
    responsible_user_id: int | None
    materia: str | None
    procedure_type: str | None
    rol: str | None
    rit: str | None
    ruc: str | None
    year: int | None
    caratula: str | None
    source_kind: str
    procedural_state: str | None
    admin_state: str
    strategic_state: str | None
    description: str | None
    is_restricted: bool


class CourtIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    kind: str | None = None
    competence: str | None = None


class MovementIn(BaseModel):
    occurred_on: date
    description: str = Field(min_length=2)


class NoteIn(BaseModel):
    body: str = Field(min_length=1)


class PartyIn(BaseModel):
    counterparty_id: int
    role: str = Field(default="demandado", max_length=40)


def visible_cases(user: User):
    cond = LegalCase.organization_id == user.organization_id
    if "cases:approve" in user.permission_codes:
        return cond
    shared = exists().where(CaseAccess.case_id == LegalCase.id, CaseAccess.user_id == user.id)
    return cond & or_(
        LegalCase.is_restricted.is_(False), LegalCase.responsible_user_id == user.id, shared
    )


def get_case(db: Session, user: User, case_id: int) -> LegalCase:
    case = db.scalar(select(LegalCase).where(LegalCase.id == case_id, visible_cases(user)))
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return case


def _check_refs(db: Session, user: User, data: dict) -> None:
    org = user.organization_id
    if data.get("client_id") is not None:
        c = db.get(Client, data["client_id"])
        if c is None or c.organization_id != org:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_client")
    if data.get("court_id") is not None:
        c = db.get(Court, data["court_id"])
        if c is None or c.organization_id != org:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_court")
    if data.get("responsible_user_id") is not None:
        u = db.get(User, data["responsible_user_id"])
        if u is None or u.organization_id != org:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_user")


@router.get("/courts")
def list_courts(user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Court).where(Court.organization_id == user.organization_id).order_by(Court.name))
    return [{"id": c.id, "name": c.name, "kind": c.kind, "competence": c.competence} for c in rows]


@router.post("/courts", status_code=status.HTTP_201_CREATED)
def create_court(body: CourtIn, user: User = Depends(require("cases:write")), db: Session = Depends(get_db)):
    court = Court(organization_id=user.organization_id, **body.model_dump())
    db.add(court)
    db.flush()
    audit.record(db, "court.created", org_id=user.organization_id, actor_id=user.id,
                 entity="court", entity_id=court.id)
    db.commit()
    return {"id": court.id, "name": court.name}


@router.get("/cases")
def list_cases(
    q: str | None = None, materia: str | None = None, admin_state: str | None = None,
    client_id: int | None = None, sort: str = "-id", limit: int = 50, offset: int = 0,
    user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
):
    stmt = select(LegalCase).where(visible_cases(user))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(LegalCase.name.ilike(like), LegalCase.caratula.ilike(like),
                              LegalCase.rol == q, LegalCase.rit == q, LegalCase.ruc == q))
    if materia:
        stmt = stmt.where(LegalCase.materia == materia)
    if admin_state:
        stmt = stmt.where(LegalCase.admin_state == admin_state)
    if client_id:
        stmt = stmt.where(LegalCase.client_id == client_id)
    sortable = {"id": LegalCase.id, "name": LegalCase.name, "year": LegalCase.year,
                "created_at": LegalCase.created_at}
    column = sortable.get(sort.lstrip("-"), LegalCase.id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = stmt.order_by(column.desc() if sort.startswith("-") else column.asc())
    rows = db.scalars(stmt.limit(min(limit, 200)).offset(offset))
    return {"total": total, "items": [CaseOut.model_validate(c) for c in rows]}


@router.post("/cases", response_model=CaseOut, status_code=status.HTTP_201_CREATED)
def create_case(body: CaseCreate, user: User = Depends(require("cases:write")), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    is_lawyer = "cases:approve" in user.permission_codes
    if not is_lawyer:
        data = {k: v for k, v in data.items() if k not in LAWYER_ONLY_FIELDS}
    _check_refs(db, user, data)
    data.setdefault("admin_state", "draft")
    if not is_lawyer:
        data["admin_state"] = "draft"
    case = LegalCase(organization_id=user.organization_id, created_by_id=user.id, **data)
    db.add(case)
    db.flush()
    audit.record(db, "case.created", org_id=user.organization_id, actor_id=user.id,
                 entity="case", entity_id=case.id, detail={"admin_state": case.admin_state})
    db.commit()
    return case


@router.get("/cases/{case_id}", response_model=CaseOut)
def read_case(case_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    return get_case(db, user, case_id)


@router.patch("/cases/{case_id}", response_model=CaseOut)
def update_case(
    case_id: int, body: CaseFields,
    user: User = Depends(require("cases:write")), db: Session = Depends(get_db),
):
    case = get_case(db, user, case_id)
    data = body.model_dump(exclude_unset=True)
    if "cases:approve" not in user.permission_codes:
        if LAWYER_ONLY_FIELDS & data.keys() or case.admin_state != "draft":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
    _check_refs(db, user, data)
    changes = {}
    for field, value in data.items():
        old = getattr(case, field)
        if old != value:
            changes[field] = [old, value]
            setattr(case, field, value)
    if changes:
        audit.record(db, "case.updated", org_id=user.organization_id, actor_id=user.id,
                     entity="case", entity_id=case.id, detail={"changes": changes})
    db.commit()
    return case


@router.get("/cases/{case_id}/history")
def case_history(case_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    get_case(db, user, case_id)
    rows = db.scalars(
        select(AuditLog).where(
            AuditLog.organization_id == user.organization_id,
            AuditLog.entity == "case", AuditLog.entity_id == str(case_id),
        ).order_by(AuditLog.id.desc())
    )
    return [{"action": r.action, "actor_id": r.actor_id, "detail": r.detail, "created_at": r.created_at}
            for r in rows]


@router.post("/cases/{case_id}/parties", status_code=status.HTTP_201_CREATED)
def add_party(case_id: int, body: PartyIn, user: User = Depends(require("cases:write")), db: Session = Depends(get_db)):
    case = get_case(db, user, case_id)
    cp = db.get(Counterparty, body.counterparty_id)
    if cp is None or cp.organization_id != user.organization_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_counterparty")
    party = CaseParty(case_id=case.id, counterparty_id=cp.id, role=body.role)
    db.add(party)
    db.commit()
    return {"id": party.id}


@router.post("/cases/{case_id}/movements", status_code=status.HTTP_201_CREATED)
def add_movement(case_id: int, body: MovementIn, user: User = Depends(require("cases:write")), db: Session = Depends(get_db)):
    case = get_case(db, user, case_id)
    mv = CaseMovement(organization_id=user.organization_id, case_id=case.id,
                      created_by_id=user.id, **body.model_dump())
    db.add(mv)
    db.flush()
    audit.record(db, "case.movement_added", org_id=user.organization_id, actor_id=user.id,
                 entity="case", entity_id=case.id)
    db.commit()
    return {"id": mv.id}


@router.get("/cases/{case_id}/movements")
def list_movements(case_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    get_case(db, user, case_id)
    rows = db.scalars(select(CaseMovement).where(CaseMovement.case_id == case_id)
                      .order_by(CaseMovement.occurred_on.desc(), CaseMovement.id.desc()))
    return [{"id": m.id, "occurred_on": m.occurred_on, "description": m.description,
             "source_kind": m.source_kind} for m in rows]


@router.post("/cases/{case_id}/access", status_code=status.HTTP_204_NO_CONTENT)
def grant_access(case_id: int, user_id: int, user: User = Depends(require("cases:approve")), db: Session = Depends(get_db)):
    case = get_case(db, user, case_id)
    target = db.get(User, user_id)
    if target is None or target.organization_id != user.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    if db.get(CaseAccess, (case.id, target.id)) is None:
        db.add(CaseAccess(case_id=case.id, user_id=target.id))
    audit.record(db, "case.access_granted", org_id=user.organization_id, actor_id=user.id,
                 entity="case", entity_id=case.id, detail={"user_id": target.id})
    db.commit()


@router.post("/cases/{case_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(case_id: int, body: NoteIn, user: User = Depends(require("private_notes:write")), db: Session = Depends(get_db)):
    case = get_case(db, user, case_id)
    note = PrivateNote(organization_id=user.organization_id, case_id=case.id, owner_id=user.id, body=body.body)
    db.add(note)
    db.commit()
    return {"id": note.id}


@router.get("/cases/{case_id}/notes")
def list_notes(case_id: int, user: User = Depends(require("private_notes:write")), db: Session = Depends(get_db)):
    get_case(db, user, case_id)
    rows = db.scalars(select(PrivateNote).where(PrivateNote.case_id == case_id, PrivateNote.owner_id == user.id)
                      .order_by(PrivateNote.id.desc()))
    return [{"id": n.id, "body": n.body, "created_at": n.created_at} for n in rows]


@router.get("/dashboard")
def dashboard(user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    org = user.organization_id
    # Una consulta por tema en lugar de una por cifra: el panel se pide en cada carga de pagina.
    by_state: dict[str, int] = {}
    by_materia: dict[str, int] = {}
    for state, materia, count in db.execute(
            select(LegalCase.admin_state, LegalCase.materia, func.count())
            .where(visible_cases(user)).group_by(LegalCase.admin_state, LegalCase.materia)):
        by_state[state] = by_state.get(state, 0) + count
        if materia is not None:
            by_materia[materia] = by_materia.get(materia, 0) + count

    now = utcnow()
    upcoming = dict(db.execute(
        select(CalendarEvent.kind, func.count()).where(
            CalendarEvent.organization_id == org, CalendarEvent.kind.in_(("audiencia", "vencimiento")),
            CalendarEvent.status == "confirmed", CalendarEvent.starts_at >= now,
            CalendarEvent.starts_at < now + timedelta(days=7)).group_by(CalendarEvent.kind)).all())
    docs = dict(db.execute(select(Document.status, func.count()).where(
        Document.organization_id == org).group_by(Document.status)).all())
    pending_tasks = db.scalar(select(func.count()).select_from(Task).where(
        Task.organization_id == org, Task.done.is_(False)))
    recent = db.scalars(
        select(AuditLog).where(AuditLog.organization_id == org, AuditLog.entity == "case")
        .order_by(AuditLog.id.desc()).limit(10))
    return {
        "upcoming_hearings_7d": upcoming.get("audiencia", 0),
        "upcoming_deadlines_7d": upcoming.get("vencimiento", 0),
        "pending_tasks": pending_tasks,
        "documents_by_status": docs,
        "total_cases": sum(by_state.values()),
        "cases_by_admin_state": by_state,
        "cases_by_materia": by_materia,
        "recent_activity": [{"action": a.action, "entity_id": a.entity_id, "created_at": a.created_at}
                            for a in recent],
    }


@router.get("/cases/{case_id}/parties")
def list_parties(case_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    get_case(db, user, case_id)
    rows = db.execute(
        select(CaseParty.id, CaseParty.role, Counterparty.id, Counterparty.name, Counterparty.rut)
        .join(Counterparty, Counterparty.id == CaseParty.counterparty_id)
        .where(CaseParty.case_id == case_id).order_by(CaseParty.id))
    return [{"id": r[0], "role": r[1], "counterparty_id": r[2], "name": r[3], "rut": r[4]} for r in rows]


@router.get("/cases/{case_id}/access")
def list_access(case_id: int, user: User = Depends(require("cases:approve")), db: Session = Depends(get_db)):
    get_case(db, user, case_id)
    rows = db.execute(
        select(User.id, User.full_name, User.email)
        .join(CaseAccess, CaseAccess.user_id == User.id).where(CaseAccess.case_id == case_id).order_by(User.id))
    return [{"user_id": r[0], "full_name": r[1], "email": r[2]} for r in rows]


@router.delete("/cases/{case_id}/access/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access(case_id: int, user_id: int, user: User = Depends(require("cases:approve")), db: Session = Depends(get_db)):
    case = get_case(db, user, case_id)
    row = db.get(CaseAccess, (case.id, user_id))
    if row is not None:
        db.delete(row)
        audit.record(db, "case.access_revoked", org_id=user.organization_id, actor_id=user.id,
                     entity="case", entity_id=case.id, detail={"user_id": user_id})
        db.commit()


@router.post("/cases/{case_id}/erase")
def erase_case_data(case_id: int, body: EraseIn, user: User = Depends(require("data:erase")),
                    db: Session = Depends(get_db)):
    """Supresion definitiva del expediente con sus documentos, eventos, tareas y notas. No se puede deshacer."""
    case = get_case(db, user, case_id)
    if not matches_confirmation(case.name, body.confirm):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "confirmation_mismatch")
    out = Erased()
    erase_case(db, case, out)
    audit.record(db, "case.erased", org_id=user.organization_id, actor_id=user.id,
                 entity="case", entity_id=case_id, detail=out.counts())
    db.commit()
    remove_files(out.storage_keys)
    return {"erased": out.counts()}
