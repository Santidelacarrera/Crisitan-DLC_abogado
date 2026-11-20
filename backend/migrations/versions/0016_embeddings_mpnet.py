"""embeddings de 768 dimensiones (paraphrase-multilingual-mpnet-base-v2)

Revision ID: 0016
Revises: 0015

En el corpus de evaluacion supera al MiniLM de 384 en todo (python -m evals.compare_embeddings; ver docs/AI_RAG.md).
Los vectores de otro modelo no son comparables: se descartan y el worker los recalcula (embed_pending).
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def _resize(dimensions: int) -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_embedding")
    op.execute(f"ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector({dimensions}) USING NULL")
    op.execute("CREATE INDEX ix_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops)")


def upgrade() -> None:
    _resize(768)


def downgrade() -> None:
    _resize(384)
