"""embeddings de fragmentos con pgvector

Revision ID: 0013
Revises: 0012

Requiere permisos para crear la extension (superusuario o propietario con CREATE en la base). En la imagen
pgvector/pgvector la extension ya esta instalada en el servidor.
"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("document_chunks", sa.Column("embedding", Vector(384), nullable=True))
    op.execute("CREATE INDEX ix_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_embedding")
    op.drop_column("document_chunks", "embedding")
