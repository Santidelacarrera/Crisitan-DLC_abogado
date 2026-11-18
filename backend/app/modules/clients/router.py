from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.rut import normalize_rut
from app.modules.audit import service as audit
from app.modules.clients.models import Client, Counterparty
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
