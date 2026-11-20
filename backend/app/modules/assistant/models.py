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
