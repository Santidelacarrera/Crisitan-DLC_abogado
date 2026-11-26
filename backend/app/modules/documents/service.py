import hashlib
import logging
import re
from collections import Counter

from datetime import timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import system_session, utcnow
from app.modules.audit import service as audit
from app.modules.cases.models import LegalCase
from app.modules.documents import embeddings, llm_extract, ocr, text as doctext
from app.modules.documents.extractors import extract_candidates
from app.modules.documents.models import Document, DocumentChunk, DocumentExtraction
from app.modules.documents.storage import storage

log = logging.getLogger("orbit.documents")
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
    candidates += _llm_candidates(db, doc, pages, candidates)
    by_field = Counter(c.field for c in candidates if c.field in SINGLE_VALUE_FIELDS)
    for c in candidates:
        ambiguous = by_field[c.field] > 1
        from_ocr = c.page in ocr_pages
        db.add(DocumentExtraction(
            organization_id=doc.organization_id, document_id=doc.id, field=c.field, value=c.value,
            confidence=round(c.confidence * (_ocr_factor(ocr_result.confidence.get(c.page)) if from_ocr else 1), 3),
            page=c.page, snippet=c.snippet,
            status="ambiguous" if ambiguous else "proposed",
            method="llm" if c.confidence == llm_extract.LLM_CONFIDENCE and c.field in llm_extract.ALLOWED_FIELDS else ("ocr" if from_ocr else "rule"),
        ))
    doc.suggested_case_id = _suggest_case(db, doc, candidates)
    _store_chunks(db, doc, pages)


def _llm_candidates(db: Session, doc: Document, pages: list[str], existing) -> list:
    """Propuestas del LLM con cita verificada. Un fallo del proveedor no detiene el procesamiento del documento."""
    if not llm_extract.enabled():
        return []
    try:
        found = llm_extract.extract(pages)
    except Exception as exc:
        log.warning("llm_extraction_failed document=%s reason=%s", doc.id, type(exc).__name__)
        note = "extraccion_llm_fallida"
        doc.status_detail = f"{doc.status_detail}; {note}" if doc.status_detail else note
        return []
    # Las reglas mandan: el LLM solo agrega campos que ellas no cubren (partes, cuantia, tipo de resolucion, materia).
    taken = {(c.field, c.value.lower()) for c in existing}
    found = [c for c in found if (c.field, c.value.lower()) not in taken]
    audit.record(db, "document.llm_extraction", org_id=doc.organization_id, actor_id=None, entity="document",
                 entity_id=doc.id, detail={"proposed": len(found)})
    return found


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
    if result.skipped:
        parts.append(f"{len(result.skipped)} paginas sin OCR por superar OCR_MAX_PAGES (desde la {result.skipped[0]}): dividir el documento")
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


def split_chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Fragmentos de hasta `size` caracteres cortados en parrafo, oracion o espacio: un corte a mitad de palabra
    rompe la busqueda por palabras y el vector de ese fragmento. Sin solapamiento: read_document los concatena."""
    pieces, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for separator in ("\n", ". ", " "):
                cut = text.rfind(separator, start + size // 2, end)
                if cut != -1:
                    end = cut + len(separator)
                    break
        if piece := text[start:end].strip():
            pieces.append(piece)
        start = end
    return pieces


# Encabezados habituales de escritos y resoluciones chilenas; una linea corta en mayusculas tambien cuenta.
_HEADING = re.compile(
    r"^(?:en\s+lo\s+principal|(?:primer|segundo|tercer|cuarto|quinto)\s+otros[ií]|otros[ií]|vistos?|considerando|"
    r"se\s+resuelve|resuelvo|por\s+tanto|cl[aá]usula\s+\w+|(?:primero|segundo|tercero|cuarto|quinto|sexto|s[eé]ptimo|"
    r"octavo|noveno|d[eé]cimo)\s*[:.]|anexo\s+\w+|[IVXL]{1,5}\.\s+\S|\d{1,2}\.\s+[A-ZÁÉÍÓÚÑ])", re.IGNORECASE)


def _heading(line: str) -> str | None:
    line = line.strip()
    if not 3 <= len(line) <= 90:
        return None
    letters = [c for c in line if c.isalpha()]
    if _HEADING.match(line) or (len(letters) >= 4 and all(c.isupper() for c in letters)):
        return line.rstrip(":.").strip()
    return None


def section_chunks(pages: list[str]) -> list[tuple[int, str, str | None]]:
    """(pagina, fragmento, seccion). Un fragmento no cruza un encabezado, asi su cita dice en que parte del escrito esta;
    la seccion sigue vigente en las paginas siguientes hasta el proximo encabezado."""
    out: list[tuple[int, str, str | None]] = []
    section: str | None = None
    for number, text in enumerate(pages, start=1):
        block: list[str] = []

        def flush() -> None:
            out.extend((number, piece, section) for piece in split_chunks("\n".join(block)))
            block.clear()

        for line in text.splitlines():
            if (title := _heading(line)) is not None:
                flush()
                section = title
            block.append(line)
        flush()
    return out


def _store_chunks(db: Session, doc: Document, pages: list[str]) -> None:
    chunks = [DocumentChunk(organization_id=doc.organization_id, document_id=doc.id, page=number, text=piece, section=section)
              for number, piece, section in section_chunks(pages)]
    if embeddings.enabled() and chunks:
        try:
            for chunk, vector in zip(chunks, embeddings.embed([c.text for c in chunks])):
                chunk.embedding = vector
        except Exception:
            # Un fallo del modelo no debe perder el documento: los fragmentos quedan sin vector y el worker los rellena.
            log.exception("embedding_failed_for_document_%s", doc.id)
    db.add_all(chunks)


def embed_pending(batch: int = 64) -> int:
    """Rellena los vectores que faltan (documentos procesados antes de activar embeddings o tras un fallo del modelo)."""
    if not embeddings.enabled():
        return 0
    done = 0
    while True:
        with system_session() as db:
            rows = db.scalars(select(DocumentChunk).where(DocumentChunk.embedding.is_(None))
                              .order_by(DocumentChunk.id).limit(batch)).all()
            if not rows:
                return done
            for chunk, vector in zip(rows, embeddings.embed([r.text for r in rows])):
                chunk.embedding = vector
            db.commit()
            done += len(rows)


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
