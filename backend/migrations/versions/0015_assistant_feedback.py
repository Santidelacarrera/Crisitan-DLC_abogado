"""valoraciones explicitas de respuestas del asistente

Revision ID: 0015
Revises: 0014
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_feedback",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("organization_id", sa.Integer, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("rating", sa.SmallInteger, nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("comment", sa.String(1000)),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("sources", JSONB, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rating in (-1, 1)", name="ck_feedback_rating"),
    )
    op.create_index("ix_feedback_org_created", "assistant_feedback", ["organization_id", "created_at"])
    op.execute("ALTER TABLE assistant_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON assistant_feedback USING (organization_id = app_org() OR app_system()) "
               "WITH CHECK (organization_id = app_org() OR app_system())")


def downgrade() -> None:
    op.drop_table("assistant_feedback")
