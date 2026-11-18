"""codigos de respaldo de MFA

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mfa_backup_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_mfa_backup_codes_user_id", "mfa_backup_codes", ["user_id"])
    op.execute("ALTER TABLE mfa_backup_codes ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON mfa_backup_codes "
        "USING (EXISTS (SELECT 1 FROM users p WHERE p.id = mfa_backup_codes.user_id)) "
        "WITH CHECK (EXISTS (SELECT 1 FROM users p WHERE p.id = mfa_backup_codes.user_id))"
    )
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'orbit_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON mfa_backup_codes TO orbit_app;
                GRANT USAGE, SELECT ON SEQUENCE mfa_backup_codes_id_seq TO orbit_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant ON mfa_backup_codes")
    op.drop_table("mfa_backup_codes")
