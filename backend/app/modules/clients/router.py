from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.rut import normalize_rut
from app.modules.audit import service as audit
from app.modules.calendar.models import CalendarEvent, Task
from app.modules.cases.models import CaseMovement, CaseParty, LegalCase
from app.modules.cases.router import visible_cases
from app.modules.clients.models import Client, Counterparty
from app.modules.documents.models import Document, DocumentExtraction
from app.modules.erasure.service import EraseIn, Erased, erase_client, matches_confirmation, remove_files
from app.modules.identity.deps import require
from app.modules.identity.models import User

router = APIRouter()


def _rut(value: str | None) -> str | None:
    if not value:
        return None
    return normalize_rut(value)


class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    rut: str | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    notes: str | None = None

    @field_validator("rut")
    @classmethod
    def check_rut(cls, v: str | None) -> str | None:
        return _rut(v)


class ClientPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = None
    notes: str | None = None
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    rut: str | None
    email: str | None
    phone: str | None
    address: str | None
    status: str
    notes: str | None


class CounterpartyIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    rut: str | None = None

    @field_validator("rut")
    @classmethod
    def check_rut(cls, v: str | None) -> str | None:
        return _rut(v)


class CounterpartyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    rut: str | None


def _get_client(db: Session, user: User, client_id: int) -> Client:
    client = db.get(Client, client_id)
    if client is None or client.organization_id != user.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return client


@router.get("/clients")
def list_clients(
    q: str | None = None, limit: int = 50, offset: int = 0,
    user: User = Depends(require("clients:read")), db: Session = Depends(get_db),
):
    stmt = select(Client).where(Client.organization_id == user.organization_id)
    if q:
        stmt = stmt.where(Client.name.ilike(f"%{q}%") | (Client.rut == q))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Client.name).limit(min(limit, 200)).offset(offset))
    return {"total": total, "items": [ClientOut.model_validate(c) for c in rows]}


@router.post("/clients", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(
    body: ClientIn, request: Request,
    user: User = Depends(require("clients:write")), db: Session = Depends(get_db),
):
    client = Client(organization_id=user.organization_id, **body.model_dump())
    db.add(client)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "rut_taken")
    audit.record(db, "client.created", org_id=user.organization_id, actor_id=user.id,
                 entity="client", entity_id=client.id)
    db.commit()
    return client


@router.get("/clients/{client_id}", response_model=ClientOut)
def get_client(client_id: int, user: User = Depends(require("clients:read")), db: Session = Depends(get_db)):
    return _get_client(db, user, client_id)


@router.patch("/clients/{client_id}", response_model=ClientOut)
def update_client(
    client_id: int, body: ClientPatch,
    user: User = Depends(require("clients:write")), db: Session = Depends(get_db),
):
    client = _get_client(db, user, client_id)
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(client, field, value)
    audit.record(db, "client.updated", org_id=user.organization_id, actor_id=user.id,
                 entity="client", entity_id=client.id, detail={"fields": sorted(changes)})
    db.commit()
    return client


@router.get("/counterparties", response_model=list[CounterpartyOut])
def list_counterparties(user: User = Depends(require("clients:read")), db: Session = Depends(get_db)):
    return db.scalars(
        select(Counterparty).where(Counterparty.organization_id == user.organization_id).order_by(Counterparty.name)
    ).all()


@router.post("/counterparties", response_model=CounterpartyOut, status_code=status.HTTP_201_CREATED)
def create_counterparty(
    body: CounterpartyIn,
    user: User = Depends(require("clients:write")), db: Session = Depends(get_db),
):
    cp = Counterparty(organization_id=user.organization_id, **body.model_dump())
    db.add(cp)
    db.flush()
    audit.record(db, "counterparty.created", org_id=user.organization_id, actor_id=user.id,
                 entity="counterparty", entity_id=cp.id)
    db.commit()
    return cp


INTERNAL_COLUMNS = {"organization_id", "storage_key"}
EXCLUDED_FROM_EXPORT = [
    "notas privadas del abogado (trabajo profesional protegido por el secreto profesional)",
    "memoria del asistente de IA",
    "registro de auditoria",
    "contenido de los archivos: se descargan aparte con GET /documents/{id}/file",
]


def _row(obj) -> dict:
    return {c.key: getattr(obj, c.key) for c in inspect(obj).mapper.column_attrs if c.key not in INTERNAL_COLUMNS}


@router.get("/clients/{client_id}/export")
def export_client(client_id: int, user: User = Depends(require("clients:export")), db: Session = Depends(get_db)):
    """Datos del cliente y de sus expedientes para atender una solicitud de acceso o portabilidad (Ley 21.719)."""
    client = _get_client(db, user, client_id)
    cases = db.scalars(select(LegalCase).where(LegalCase.client_id == client.id, visible_cases(user))
                       .order_by(LegalCase.id)).all()
    out = []
    for case in cases:
        documents = db.scalars(select(Document).where(Document.case_id == case.id).order_by(Document.id)).all()
        out.append({
            **_row(case),
            "parties": [_row(p) for p in db.scalars(select(CaseParty).where(CaseParty.case_id == case.id))],
            "movements": [_row(m) for m in db.scalars(select(CaseMovement).where(CaseMovement.case_id == case.id))],
            "events": [_row(e) for e in db.scalars(select(CalendarEvent).where(CalendarEvent.case_id == case.id))],
            "tasks": [_row(t) for t in db.scalars(select(Task).where(Task.case_id == case.id))],
            "documents": [{**_row(d), "extractions": [_row(e) for e in db.scalars(
                select(DocumentExtraction).where(DocumentExtraction.document_id == d.id))]} for d in documents],
        })
    audit.record(db, "client.exported", org_id=user.organization_id, actor_id=user.id,
                 entity="client", entity_id=client.id, detail={"cases": len(out)})
    db.commit()
    return jsonable_encoder({"client": _row(client), "cases": out, "excluded": EXCLUDED_FROM_EXPORT})


@router.post("/clients/{client_id}/erase")
def erase_client_data(client_id: int, body: EraseIn, user: User = Depends(require("data:erase")),
                      db: Session = Depends(get_db)):
    """Supresion definitiva del cliente con todos sus expedientes y documentos (Ley 21.719). No se puede deshacer."""
    client = _get_client(db, user, client_id)
    if not matches_confirmation(client.name, body.confirm):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "confirmation_mismatch")
    cases = db.scalars(select(LegalCase).where(LegalCase.client_id == client.id)).all()
    visible = set(db.scalars(select(LegalCase.id).where(LegalCase.client_id == client.id, visible_cases(user))))
    # Suprimir un expediente restringido que el usuario no puede ver seria actuar a ciegas sobre datos ajenos.
    if any(c.id not in visible for c in cases):
        raise HTTPException(status.HTTP_409_CONFLICT, "restricted_cases")
    out = Erased()
    erase_client(db, client, list(cases), out)
    audit.record(db, "client.erased", org_id=user.organization_id, actor_id=user.id,
                 entity="client", entity_id=client_id, detail=out.counts())
    db.commit()
    remove_files(out.storage_keys)
    return {"erased": out.counts()}
