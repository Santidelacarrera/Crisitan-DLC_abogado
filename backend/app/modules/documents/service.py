import hashlib
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.cases.models import LegalCase
from app.modules.documents import text as doctext
from app.modules.documents.extractors import extract_candidates
from app.modules.documents.models import Document, DocumentChunk, DocumentExtraction
from app.modules.documents.storage import storage

SINGLE_VALUE_FIELDS = {"rol", "rit", "ruc", "fecha_documento", "fecha_audiencia", "tribunal"}
CHUNK_CHARS = 1200


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def process_document(document_id: int) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        try:
            _process(db, doc)
        except Exception as exc:  # el estado debe reflejar el fallo, no ocultarlo
            db.rollback()
            doc = db.get(Document, document_id)
            doc.status = "failed"
            doc.status_detail = f"{type(exc).__name__}"[:300]
        db.commit()


def _process(db: Session, doc: Document) -> None:
    doc.status = "processing"
    data = storage.get(doc.storage_key)
    pages, needs_ocr = doctext.extract_pages(data, doc.mime)
    doc.page_count = len(pages)
    if needs_ocr:
        # El motor OCR aun no esta integrado: no se inventa texto, el documento queda marcado.
        doc.status = "needs_ocr"
        doc.status_detail = "ocr_not_implemented"
        if not any(pages):
            return
    else:
        doc.status = "needs_review"

    candidates = extract_candidates(pages)
    by_field = Counter(c.field for c in candidates if c.field in SINGLE_VALUE_FIELDS)
    for c in candidates:
        ambiguous = by_field[c.field] > 1
        db.add(DocumentExtraction(
            organization_id=doc.organization_id, document_id=doc.id, field=c.field, value=c.value,
            confidence=c.confidence, page=c.page, snippet=c.snippet,
            status="ambiguous" if ambiguous else "proposed",
        ))
    doc.suggested_case_id = _suggest_case(db, doc, candidates)
    _store_chunks(db, doc, pages)


def _suggest_case(db: Session, doc: Document, candidates) -> int | None:
    ids = {c.value for c in candidates if c.field in ("rol", "rit", "ruc")}
    if not ids:
        return None
    matches = db.scalars(
        select(LegalCase.id).where(
            LegalCase.organization_id == doc.organization_id,
            LegalCase.is_restricted.is_(False),
            (LegalCase.rol.in_(ids)) | (LegalCase.rit.in_(ids)) | (LegalCase.ruc.in_(ids)),
        )
    ).all()
    # Mas de un expediente posible es ambiguedad: no se sugiere ninguno.
    return matches[0] if len(set(matches)) == 1 else None


def _store_chunks(db: Session, doc: Document, pages: list[str]) -> None:
    for number, text in enumerate(pages, start=1):
        for start in range(0, len(text), CHUNK_CHARS):
            piece = text[start: start + CHUNK_CHARS].strip()
            if piece:
                db.add(DocumentChunk(organization_id=doc.organization_id, document_id=doc.id,
                                     page=number, text=piece))
