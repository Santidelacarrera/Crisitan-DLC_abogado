"""versiones de documento

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime", sa.String(length=80), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", "number"),
        sa.UniqueConstraint("organization_id", "sha256"),
    )
    op.create_index("ix_document_versions_organization_id", "document_versions", ["organization_id"])
    op.create_index("ix_document_versions_document_id", "document_versions", ["document_id"])
    # Los documentos existentes pasan a tener una version 1 con su contenido actual.
    op.execute("""
        INSERT INTO document_versions
            (organization_id, document_id, number, filename, mime, size, sha256, storage_key, uploaded_by_id, created_at)
        SELECT organization_id, id, 1, filename, mime, size, sha256, storage_key, uploaded_by_id, created_at
        FROM documents
    """)
    op.execute("ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON document_versions "
        "USING (organization_id = app_org() OR app_system()) "
        "WITH CHECK (organization_id = app_org() OR app_system())"
    )
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'orbit_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON document_versions TO orbit_app;
                GRANT USAGE, SELECT ON SEQUENCE document_versions_id_seq TO orbit_app;
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant ON document_versions")
    op.drop_table("document_versions")
