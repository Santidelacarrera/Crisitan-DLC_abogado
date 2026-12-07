from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, utcnow


class WhatsAppMessage(Base):
    """Historial del canal: cada mensaje entrante y cada respuesta, con el texto cifrado (FILE_KEY)."""

    __tablename__ = "whatsapp_messages"
    __table_args__ = (Index("ix_whatsapp_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    kind: Mapped[str] = mapped_column(String(12))  # text | audio | other
    wamid: Mapped[str | None] = mapped_column(String(128), unique=True)
    body_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
