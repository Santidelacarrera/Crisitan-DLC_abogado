import hashlib
from collections import Counter

from datetime import timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import system_session, utcnow
from app.modules.cases.models import LegalCase
from app.modules.documents import ocr, text as doctext
from app.modules.documents.extractors import extract_candidates
from app.modules.documents.models import Document, DocumentChunk, DocumentExtraction
from app.modules.documents.storage import storage

SINGLE_VALUE_FIELDS = {"rol", "rit", "ruc", "fecha_documento", "fecha_audiencia", "tribunal"}
CHUNK_CHARS = 1200


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def process_document(document_id: int) -> None:
    with system_session() as db:
        doc = db.get(Document, document_id)
        try:
            _process(db, doc)
        except Exception as exc:  # el estado debe reflejar el fallo, no ocultarlo
            db.rollback()
            _register_failure(db.get(Document, document_id), exc)
        db.commit()


def _register_failure(doc: Document, exc: Exception) -> None:
    """Espera creciente entre reintentos (30 s, 60 s, 120 s...) y falla definitivo al agotarlos."""
    doc.attempts += 1
    reason = type(exc).__name__
    if doc.attempts < settings.max_processing_attempts:
        delay = settings.retry_base_seconds * 2 ** (doc.attempts - 1)
        doc.status, doc.retry_at = "uploaded", utcnow() + timedelta(seconds=delay)
        doc.status_detail = f"reintento {doc.attempts}/{settings.max_processing_attempts - 1} en {delay} s: {reason}"[:300]
    else:
        doc.status, doc.retry_at = "failed", None
        doc.status_detail = f"fallo definitivo tras {doc.attempts} intentos: {reason}"[:300]


def _process(db: Session, doc: Document) -> None:
    doc.status, doc.status_detail, doc.retry_at = "processing", None, None
    # Reprocesar (recuperacion o motor OCR nuevo) parte de cero para no duplicar datos.
    db.execute(delete(DocumentExtraction).where(DocumentExtraction.document_id == doc.id))
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    data = storage.get(doc.storage_key)
    pages, needs_ocr = doctext.extract_pages(data, doc.mime)
    doc.page_count = len(pages)
    ocr_result: ocr.OcrResult | None = None
    ocr_pages: set[int] = set()
    if needs_ocr and ocr.available():
        ocr_result = ocr.fill_missing_pages(data, doc.mime, pages)
        pages, ocr_pages = ocr_result.pages, ocr_result.from_ocr
        needs_ocr = False
        if not any(p.strip() for p in pages):
            # El motor corrio pero no reconocio nada: no hay texto que extraer ni indexar.
            doc.status = "needs_ocr"
            doc.status_detail = _ocr_detail(ocr_result)
            return
    if needs_ocr:
        # Sin motor OCR no se inventa texto: el documento queda marcado a la espera.
        doc.status, doc.status_detail = "needs_ocr", "ocr_engine_unavailable"
        if not any(pages):
            return
    else:
        doc.status = "needs_review"
        if ocr_result:
            doc.status_detail = _ocr_detail(ocr_result)

    candidates = extract_candidates(pages)
    by_field = Counter(c.field for c in candidates if c.field in SINGLE_VALUE_FIELDS)
    for c in candidates:
        ambiguous = by_field[c.field] > 1
        from_ocr = c.page in ocr_pages
        db.add(DocumentExtraction(
            organization_id=doc.organization_id, document_id=doc.id, field=c.field, value=c.value,
            confidence=round(c.confidence * (_ocr_factor(ocr_result.confidence.get(c.page)) if from_ocr else 1), 3),
            page=c.page, snippet=c.snippet,
            status="ambiguous" if ambiguous else "proposed", method="ocr" if from_ocr else "rule",
        ))
    doc.suggested_case_id = _suggest_case(db, doc, candidates)
    _store_chunks(db, doc, pages)


def _ocr_factor(page_confidence: float | None) -> float:
    """Cuanto se descuenta la confianza de un dato leido por OCR segun la calidad medida de esa pagina."""
    if page_confidence is None or page_confidence >= 80:
        return 0.8
    return 0.6 if page_confidence >= ocr.LOW_QUALITY_CONFIDENCE else 0.4


def _ocr_detail(result: ocr.OcrResult) -> str:
    parts = ["ocr_applied: revisar el texto reconocido" if any(p.strip() for p in result.pages) else "ocr_sin_resultado"]
    if result.rotated:
        parts.append("orientacion corregida en paginas " + ", ".join(f"{p} ({deg} grados)" for p, deg in sorted(result.rotated.items())))
    if result.unreadable:
        parts.append(f"sin texto legible en paginas {result.unreadable}: conviene volver a escanear")
    if result.low_quality:
        parts.append(f"calidad baja en paginas {result.low_quality}: lectura poco fiable, conviene un mejor escaneo")
    return "; ".join(parts)[:300]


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


def recover_pending() -> int:
    """Reprocesa lo que quedo atascado (caida del proceso) y lo que esperaba un motor OCR ahora disponible."""
    cutoff = utcnow() - timedelta(minutes=settings.stuck_minutes)
    with system_session() as db:
        stuck = db.scalars(select(Document.id).where(
            Document.status.in_(("uploaded", "processing")), Document.updated_at < cutoff,
            or_(Document.retry_at.is_(None), Document.retry_at <= utcnow()))).all()
        waiting_ocr = db.scalars(select(Document.id).where(Document.status == "needs_ocr")).all() if ocr.available() else []
    for document_id in [*stuck, *waiting_ocr]:
        process_document(document_id)
    return len(stuck) + len(waiting_ocr)


def claim_next() -> int | None:
    """Toma un documento pendiente sin que otro worker lo tome a la vez (FOR UPDATE SKIP LOCKED)."""
    with system_session() as db:
        doc = db.scalar(select(Document).where(
            Document.status == "uploaded", or_(Document.retry_at.is_(None), Document.retry_at <= utcnow()))
            .order_by(Document.id).limit(1).with_for_update(skip_locked=True))
        if doc is None:
            return None
        doc.status = "processing"
        db.commit()
        return doc.id


def process_queue(limit: int = 50) -> int:
    done = 0
    while done < limit and (document_id := claim_next()) is not None:
        process_document(document_id)
        done += 1
    return done
