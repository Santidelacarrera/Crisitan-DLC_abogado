"""canal WhatsApp: numero vinculado por usuario e historial cifrado de mensajes

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("whatsapp_number", sa.String(20), nullable=True))
    op.create_unique_constraint("uq_users_whatsapp_number", "users", ["whatsapp_number"])
    op.create_table(
        "whatsapp_messages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("organization_id", sa.Integer, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("wamid", sa.String(128), nullable=True, unique=True),
        sa.Column("body_enc", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_whatsapp_user_created", "whatsapp_messages", ["user_id", "created_at"])
    op.execute("ALTER TABLE whatsapp_messages ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON whatsapp_messages USING (organization_id = app_org() OR app_system()) "
               "WITH CHECK (organization_id = app_org() OR app_system())")


def downgrade() -> None:
    op.drop_table("whatsapp_messages")
    op.drop_constraint("uq_users_whatsapp_number", "users")
    op.drop_column("users", "whatsapp_number")
