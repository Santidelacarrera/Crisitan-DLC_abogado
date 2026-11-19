from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, utcnow


class Court(Timestamps, Base):
    __tablename__ = "courts"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str | None] = mapped_column(String(80))
    competence: Mapped[str | None] = mapped_column(String(80))


class LegalCase(Timestamps, Base):
    __tablename__ = "legal_cases"
    __table_args__ = (
        Index("ix_cases_org_state_materia", "organization_id", "admin_state", "materia"),
        Index("ix_cases_org_rol", "organization_id", "court_id", "rol"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    responsible_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    court_id: Mapped[int | None] = mapped_column(ForeignKey("courts.id"))
    materia: Mapped[str | None] = mapped_column(String(40), index=True)
    procedure_type: Mapped[str | None] = mapped_column(String(120))
    rol: Mapped[str | None] = mapped_column(String(40))
    rit: Mapped[str | None] = mapped_column(String(40))
    ruc: Mapped[str | None] = mapped_column(String(40))
    year: Mapped[int | None]
    caratula: Mapped[str | None] = mapped_column(String(300))
    external_id: Mapped[str | None] = mapped_column(String(80))
    source_kind: Mapped[str] = mapped_column(String(16), default="manual")
    procedural_state: Mapped[str | None] = mapped_column(String(40))
    admin_state: Mapped[str] = mapped_column(String(16), default="draft")
    strategic_state: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)
    is_restricted: Mapped[bool] = mapped_column(Boolean, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CaseAccess(Base):
    __tablename__ = "case_access"

    case_id: Mapped[int] = mapped_column(ForeignKey("legal_cases.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class CaseParty(Base):
    __tablename__ = "case_parties"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("legal_cases.id", ondelete="CASCADE"), index=True)
    counterparty_id: Mapped[int] = mapped_column(ForeignKey("counterparties.id"))
    role: Mapped[str] = mapped_column(String(40), default="demandado")


class CaseMovement(Base):
    __tablename__ = "case_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("legal_cases.id", ondelete="CASCADE"), index=True)
    occurred_on: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text)
    source_kind: Mapped[str] = mapped_column(String(16), default="manual")
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PrivateNote(Timestamps, Base):
    __tablename__ = "private_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("legal_cases.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
