from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=settings.db_pool_size,
                       max_overflow=settings.db_max_overflow)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(session: Session, transaction, connection) -> None:
    # Las politicas RLS leen estas variables; set_config(..., true) las limita a la transaccion actual,
    # asi una conexion reutilizada del pool nunca hereda la organizacion de otra peticion.
    org = session.info.get("org_id")
    connection.execute(
        text("select set_config('app.org_id', :org, true), set_config('app.system', :system, true)"),
        {"org": "" if org is None else str(org), "system": "on" if session.info.get("system") else "off"},
    )


def bind_org(db: Session, org_id: int) -> None:
    db.info["org_id"] = org_id
    # Si aun no hay transaccion, el evento after_begin ya aplica la organizacion en la primera consulta;
    # solo hace falta una consulta extra cuando la transaccion ya empezo.
    if db.in_transaction():
        db.execute(text("select set_config('app.org_id', :org, true)"), {"org": str(org_id)})


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def system_db() -> Iterator[Session]:
    """Contexto sin organizacion fija, solo para inicio de sesion, registro y recuperacion de contrasena."""
    with SessionLocal(info={"system": True}) as db:
        yield db


@contextmanager
def system_session() -> Iterator[Session]:
    """Para procesos sin usuario (worker, tareas en segundo plano) que recorren varias organizaciones."""
    with SessionLocal(info={"system": True}) as db:
        yield db
