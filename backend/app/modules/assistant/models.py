from sqlalchemy import ForeignKey, Index, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps


class AssistantFeedback(Timestamps, Base):
    """Valoracion explicita de una respuesta: alimenta el banco de evaluacion, no el prompt (ver docs/AI_RAG.md)."""

    __tablename__ = "assistant_feedback"
    __table_args__ = (Index("ix_feedback_org_created", "organization_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    rating: Mapped[int] = mapped_column(SmallInteger)  # 1 util, -1 incorrecta
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(String(1000))
    mode: Mapped[str] = mapped_column(String(10))
    sources: Mapped[list] = mapped_column(JSONB, default=list)


class AssistantEpisode(Timestamps, Base):
    """Memoria entre sesiones: resumen de lo trabajado por un usuario sobre un expediente. Es privado de su autor y no es
    informacion confirmada; caduca segun ASSISTANT_EPISODE_RETENTION_DAYS."""

    __tablename__ = "assistant_episodes"
    __table_args__ = (Index("ix_episodes_user_case", "user_id", "case_id", "updated_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    case_id: Mapped[int] = mapped_column(ForeignKey("legal_cases.id", ondelete="CASCADE"))
    summary: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(12))  # llm | extractivo
