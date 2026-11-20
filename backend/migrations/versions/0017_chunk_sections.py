"""seccion del escrito en cada fragmento

Revision ID: 0017
Revises: 0016

Los fragmentos existentes quedan sin seccion hasta reprocesar el documento.
"""
import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("section", sa.String(90), nullable=True))


def downgrade() -> None:
    op.drop_column("document_chunks", "section")
