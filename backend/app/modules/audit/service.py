from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    org_id: int | None,
    actor_id: int | None,
    entity: str | None = None,
    entity_id: int | str | None = None,
    detail: dict | None = None,
    ip: str | None = None,
) -> None:
    db.add(
        AuditLog(
            organization_id=org_id,
            actor_id=actor_id,
            action=action,
            entity=entity,
            entity_id=None if entity_id is None else str(entity_id),
            detail=detail,
            ip=ip,
        )
    )
