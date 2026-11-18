import hashlib
import re
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.audit import service as audit
from app.modules.calendar.models import Notification
from app.modules.cases.models import CaseMovement
from app.modules.cases.router import get_case
from app.modules.identity.deps import require
from app.modules.identity.models import User
from app.modules.judicial.models import JudicialMovement, JudicialQuery, JudicialSnapshot
from app.modules.judicial.providers import PROVIDER_STATUS

router = APIRouter(prefix="/judicial")


class MovementIn(BaseModel):
    occurred_on: date
    description: str = Field(min_length=2)


class ImportIn(BaseModel):
    observed_at: datetime
    state: str | None = Field(default=None, max_length=80)
    caratula: str | None = Field(default=None, max_length=300)
    source_ref: str | None = Field(default=None, max_length=300)
    movements: list[MovementIn] = Field(max_length=500)


def _fingerprint(day: date, description: str) -> str:
    normalized = re.sub(r"\s+", " ", description).strip().lower()
    return hashlib.sha256(f"{day.isoformat()}|{normalized}".encode()).hexdigest()


@router.get("/providers")
def providers(user: User = Depends(require("judicial:query"))):
    return PROVIDER_STATUS


@router.post("/cases/{case_id}/imports", status_code=status.HTTP_201_CREATED)
def import_observation(
    case_id: int, body: ImportIn,
    user: User = Depends(require("judicial:query")), db: Session = Depends(get_db),
):
    case = get_case(db, user, case_id)
    observed = body.observed_at if body.observed_at.tzinfo else body.observed_at.replace(tzinfo=timezone.utc)
    identifier = case.rol or case.rit or case.ruc
    query = JudicialQuery(organization_id=user.organization_id, case_id=case.id, user_id=user.id,
                          provider="manual_import", identifier=identifier, status="ok")
    db.add(query)
    db.flush()

    previous = db.scalar(select(JudicialSnapshot).where(JudicialSnapshot.case_id == case.id)
                         .order_by(JudicialSnapshot.observed_at.desc(), JudicialSnapshot.id.desc()))
    snapshot = JudicialSnapshot(
        organization_id=user.organization_id, case_id=case.id, query_id=query.id,
        provider="manual_import", source_kind="manual", source_ref=body.source_ref,
        observed_at=observed, state=body.state, caratula=body.caratula,
        payload=body.model_dump(mode="json"))
    db.add(snapshot)
    db.flush()

    known = set(db.scalars(select(JudicialMovement.fingerprint).where(JudicialMovement.case_id == case.id)))
    new_items = []
    for m in body.movements:
        fp = _fingerprint(m.occurred_on, m.description)
        if fp in known:
            continue
        known.add(fp)
        db.add(JudicialMovement(organization_id=user.organization_id, case_id=case.id,
                                first_snapshot_id=snapshot.id, occurred_on=m.occurred_on,
                                description=m.description, fingerprint=fp, source_kind="manual"))
        new_items.append(m)

    state_changed = previous is not None and previous.state != body.state
    if new_items or state_changed:
        target = case.responsible_user_id or user.id
        db.add(Notification(
            organization_id=user.organization_id, user_id=target, kind="judicial_news", entity="case",
            entity_id=case.id, message=f"Novedades en {case.name}: {len(new_items)} movimientos nuevos"
            + (", cambio de estado" if state_changed else "")))
    audit.record(db, "judicial.imported", org_id=user.organization_id, actor_id=user.id,
                 entity="case", entity_id=case.id,
                 detail={"new_movements": len(new_items), "state_changed": state_changed})
    db.commit()
    return {
        "query_id": query.id, "snapshot_id": snapshot.id, "source_kind": "manual", "official": False,
        "new_movements": [{"occurred_on": m.occurred_on, "description": m.description} for m in new_items],
        "state_changed": state_changed, "previous_state": previous.state if previous else None,
        "first_observation": previous is None,
    }


@router.get("/cases/{case_id}/movements")
def external_movements(case_id: int, user: User = Depends(require("judicial:query")), db: Session = Depends(get_db)):
    get_case(db, user, case_id)
    rows = db.scalars(select(JudicialMovement).where(JudicialMovement.case_id == case_id)
                      .order_by(JudicialMovement.occurred_on.desc(), JudicialMovement.id.desc()))
    return [{"occurred_on": m.occurred_on, "description": m.description, "source_kind": m.source_kind}
            for m in rows]


@router.get("/cases/{case_id}/comparison")
def compare_with_internal(case_id: int, user: User = Depends(require("judicial:query")), db: Session = Depends(get_db)):
    case = get_case(db, user, case_id)
    snap = db.scalar(select(JudicialSnapshot).where(JudicialSnapshot.case_id == case.id)
                     .order_by(JudicialSnapshot.observed_at.desc(), JudicialSnapshot.id.desc()))
    if snap is None:
        return {"has_external_data": False}
    external = {_fingerprint(m.occurred_on, m.description): m for m in db.scalars(
        select(JudicialMovement).where(JudicialMovement.case_id == case.id))}
    internal = {_fingerprint(m.occurred_on, m.description) for m in db.scalars(
        select(CaseMovement).where(CaseMovement.case_id == case.id))}
    return {
        "has_external_data": True, "source_kind": snap.source_kind, "observed_at": snap.observed_at,
        "state": {"internal": case.procedural_state, "external": snap.state,
                  "differs": snap.state is not None and snap.state != case.procedural_state},
        "caratula": {"internal": case.caratula, "external": snap.caratula,
                     "differs": snap.caratula is not None and snap.caratula != case.caratula},
        "movements_missing_internally": [
            {"occurred_on": m.occurred_on, "description": m.description}
            for fp, m in external.items() if fp not in internal],
    }


@router.get("/queries")
def query_history(limit: int = 50, user: User = Depends(require("judicial:query")), db: Session = Depends(get_db)):
    rows = db.scalars(select(JudicialQuery).where(JudicialQuery.organization_id == user.organization_id)
                      .order_by(JudicialQuery.id.desc()).limit(min(limit, 200)))
    return [{"id": q.id, "case_id": q.case_id, "provider": q.provider, "identifier": q.identifier,
             "status": q.status, "user_id": q.user_id, "created_at": q.created_at} for q in rows]
