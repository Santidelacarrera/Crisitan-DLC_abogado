"""Rehace los fragmentos de los documentos procesados antes de la migracion 0017 para que tengan seccion.

    PYTHONPATH=. python scripts/rechunk_sections.py [--dry-run]

Usa el texto ya extraido (los fragmentos actuales, en orden): no vuelve a leer el archivo, a hacer OCR ni a extraer datos.
Con EMBEDDINGS_ENABLED recalcula los vectores; si no, quedan vacios y el worker los rellena al activarlo.
Es idempotente: un documento sin encabezados reconocibles queda sin seccion y se vuelve a revisar en cada ejecucion.
"""
import sys

from sqlalchemy import delete, select

import app.main  # noqa: F401  registra todos los modelos: Document depende de organizations, cases, users
from app.core.db import system_session
from app.modules.documents.models import Document, DocumentChunk
from app.modules.documents.service import _store_chunks


def rechunk(dry_run: bool = False) -> int:
    done = 0
    with system_session() as db:
        pending = db.scalars(select(DocumentChunk.document_id).where(DocumentChunk.section.is_(None)).distinct()).all()
        for document_id in pending:
            rows = db.execute(select(DocumentChunk.page, DocumentChunk.text).where(DocumentChunk.document_id == document_id)
                              .order_by(DocumentChunk.page, DocumentChunk.id)).all()
            if any(text for _, text in rows if text) and not dry_run:
                pages = [""] * max(page for page, _ in rows)
                for page, text in rows:
                    pages[page - 1] = f"{pages[page - 1]}\n{text}".strip()
                db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
                _store_chunks(db, db.get(Document, document_id), pages)
                db.commit()
            done += 1
    return done


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    print(f"{'revisarian' if dry else 'rehechos'}: {rechunk(dry)} documentos")
