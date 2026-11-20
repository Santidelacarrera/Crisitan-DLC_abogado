"""memoria episodica del asistente

Revision ID: 0018
Revises: 0017
"""
import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_episodes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("organization_id", sa.Integer, sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("case_id", sa.Integer, sa.ForeignKey("legal_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("method", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_episodes_user_case", "assistant_episodes", ["user_id", "case_id", "updated_at"])
    op.execute("ALTER TABLE assistant_episodes ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON assistant_episodes USING (organization_id = app_org() OR app_system()) "
               "WITH CHECK (organization_id = app_org() OR app_system())")


def downgrade() -> None:
    op.drop_table("assistant_episodes")
