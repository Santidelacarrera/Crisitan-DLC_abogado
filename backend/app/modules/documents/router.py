from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.modules.audit import service as audit
from app.modules.cases.models import LegalCase
from app.modules.cases.router import get_case, visible_cases
from app.modules.documents import antivirus, embeddings, service, text as doctext
from app.modules.documents.models import Document, DocumentChunk, DocumentExtraction, DocumentVersion
from app.modules.documents.storage import storage
from app.modules.erasure.service import EraseIn, Erased, erase_documents, matches_confirmation, remove_files
from app.modules.identity.deps import require
from app.modules.identity.models import User

router = APIRouter()


class ValueIn(BaseModel):
    value: str = Field(min_length=1, max_length=500)


class CaseRef(BaseModel):
    case_id: int


def _visible(user: User):
    in_visible_case = Document.case_id.in_(select(LegalCase.id).where(visible_cases(user)))
    cond = Document.organization_id == user.organization_id
    can_triage = {"documents:upload", "documents:approve"} & user.permission_codes
    return cond & (or_(in_visible_case, Document.case_id.is_(None)) if can_triage else in_visible_case)


def _get_document(db: Session, user: User, document_id: int) -> Document:
    doc = db.scalar(select(Document).where(Document.id == document_id, _visible(user)))
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return doc


def _doc_out(doc: Document) -> dict:
    return {
        "id": doc.id, "filename": doc.filename, "mime": doc.mime, "size": doc.size, "status": doc.status,
        "status_detail": doc.status_detail, "page_count": doc.page_count, "case_id": doc.case_id,
        "suggested_case_id": doc.suggested_case_id, "uploaded_by_id": doc.uploaded_by_id,
        "created_at": doc.created_at,
    }


def _extraction_out(e: DocumentExtraction) -> dict:
    return {
        "id": e.id, "field": e.field, "value": e.value, "confidence": e.confidence, "page": e.page,
        "snippet": e.snippet, "status": e.status, "method": e.method,
        "confirmed_by_id": e.confirmed_by_id, "confirmed_at": e.confirmed_at,
    }


async def _read_upload(file: UploadFile) -> tuple[bytes, str, str]:
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "empty_file")
    try:
        mime = doctext.detect_mime(data)
    except doctext.UnsupportedFile as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc))
    return data, mime, service.sha256(data)


def _scan_or_reject(db: Session, user: User, data: bytes, digest: str) -> None:
    if not antivirus.enabled():
        return
    try:
        signature = antivirus.scan(data)
    except antivirus.ScannerUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "scanner_unavailable")
    if signature:
        audit.record(db, "document.rejected_malware", org_id=user.organization_id, actor_id=user.id,
                     detail={"sha256": digest, "signature": signature})
        db.commit()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "malware_detected")


def _safe_name(file: UploadFile) -> str:
    # Nombre solo informativo: la ruta de almacenamiento nunca deriva de el.
    return (file.filename or "documento").replace("\\", "/").split("/")[-1][:255]


def _reject_duplicate(db: Session, user: User, digest: str) -> None:
    existing = db.scalar(select(DocumentVersion.document_id).where(
        DocumentVersion.organization_id == user.organization_id, DocumentVersion.sha256 == digest))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, {"error": "duplicate", "document_id": existing})


@router.post("/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(
    background: BackgroundTasks, file: UploadFile = File(...),
    user: User = Depends(require("documents:upload")), db: Session = Depends(get_db),
):
    data, mime, digest = await _read_upload(file)
    _reject_duplicate(db, user, digest)
    _scan_or_reject(db, user, data, digest)
    key = f"{user.organization_id}/{digest}"
    storage.put(key, data)
    name = _safe_name(file)
    doc = Document(organization_id=user.organization_id, filename=name, mime=mime, size=len(data),
                   sha256=digest, storage_key=key, uploaded_by_id=user.id)
    db.add(doc)
    try:
        db.flush()
        db.add(DocumentVersion(organization_id=user.organization_id, document_id=doc.id, number=1,
                               filename=name, mime=mime, size=len(data), sha256=digest, storage_key=key,
                               uploaded_by_id=user.id))
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"error": "duplicate"})
    audit.record(db, "document.uploaded", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id, detail={"sha256": digest, "mime": mime})
    db.commit()
    if settings.process_inline:
        background.add_task(service.process_document, doc.id)
    return _doc_out(doc)


@router.post("/documents/{document_id}/versions", status_code=status.HTTP_201_CREATED)
async def add_version(
    document_id: int, background: BackgroundTasks, file: UploadFile = File(...),
    user: User = Depends(require("documents:upload")), db: Session = Depends(get_db),
):
    """Reemplaza el contenido vigente conservando las versiones anteriores.

    Los datos extraidos y confirmados pertenecian al texto anterior, asi que se descartan y el documento
    vuelve a revision; si estaba aprobado deja de ser buscable hasta que el abogado lo apruebe otra vez.
    """
    doc = _get_document(db, user, document_id)
    if doc.status == "approved" and "documents:approve" not in user.permission_codes:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
    data, mime, digest = await _read_upload(file)
    _reject_duplicate(db, user, digest)
    _scan_or_reject(db, user, data, digest)
    number = (db.scalar(select(func.max(DocumentVersion.number)).where(DocumentVersion.document_id == doc.id)) or 0) + 1
    key = f"{user.organization_id}/{digest}"
    storage.put(key, data)
    name = _safe_name(file)
    discarded = db.scalar(select(func.count()).select_from(DocumentExtraction).where(
        DocumentExtraction.document_id == doc.id, DocumentExtraction.status == "confirmed"))
    was_approved = doc.status == "approved"
    db.add(DocumentVersion(organization_id=user.organization_id, document_id=doc.id, number=number,
                           filename=name, mime=mime, size=len(data), sha256=digest, storage_key=key,
                           uploaded_by_id=user.id))
    doc.filename, doc.mime, doc.size, doc.sha256, doc.storage_key = name, mime, len(data), digest, key
    doc.status, doc.status_detail, doc.page_count = "uploaded", None, None
    doc.approved_by_id = doc.approved_at = None
    doc.suggested_case_id = None
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"error": "duplicate"})
    audit.record(db, "document.version_added", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id,
                 detail={"version": number, "was_approved": was_approved, "confirmed_extractions_discarded": discarded})
    db.commit()
    if settings.process_inline:
        background.add_task(service.process_document, doc.id)
    return {**_doc_out(doc), "version": number}


@router.post("/documents/{document_id}/retry")
def retry_processing(
    document_id: int, background: BackgroundTasks,
    user: User = Depends(require("documents:upload")), db: Session = Depends(get_db),
):
    doc = _get_document(db, user, document_id)
    if doc.status != "failed":
        raise HTTPException(status.HTTP_409_CONFLICT, "not_failed")
    doc.status, doc.status_detail, doc.attempts, doc.retry_at = "uploaded", None, 0, None
    audit.record(db, "document.retry_requested", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id)
    db.commit()
    if settings.process_inline:
        background.add_task(service.process_document, doc.id)
    return _doc_out(doc)


@router.get("/documents/{document_id}/versions")
def list_versions(document_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    doc = _get_document(db, user, document_id)
    rows = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                      .order_by(DocumentVersion.number.desc()))
    return [{"number": v.number, "filename": v.filename, "mime": v.mime, "size": v.size,
             "sha256": v.sha256, "uploaded_by_id": v.uploaded_by_id, "created_at": v.created_at} for v in rows]


@router.get("/documents")
def list_documents(
    status_filter: str | None = None, case_id: int | None = None, limit: int = 50, offset: int = 0,
    user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
):
    stmt = select(Document).where(_visible(user))
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if case_id:
        stmt = stmt.where(Document.case_id == case_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Document.id.desc()).limit(min(limit, 200)).offset(offset))
    return {"total": total, "items": [_doc_out(d) for d in rows]}


@router.get("/documents/{document_id}")
def read_document(document_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    doc = _get_document(db, user, document_id)
    extractions = db.scalars(select(DocumentExtraction).where(DocumentExtraction.document_id == doc.id)
                             .order_by(DocumentExtraction.id))
    version = db.scalar(select(func.max(DocumentVersion.number)).where(DocumentVersion.document_id == doc.id))
    return {**_doc_out(doc), "version": version, "extractions": [_extraction_out(e) for e in extractions]}


@router.get("/documents/{document_id}/file")
def download_document(
    document_id: int, version: int | None = None,
    user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
):
    doc = _get_document(db, user, document_id)
    key = doc.storage_key
    if version is not None:
        chosen = db.scalar(select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id, DocumentVersion.number == version))
        if chosen is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
        key = chosen.storage_key
    audit.record(db, "document.downloaded", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id, detail={"version": version})
    db.commit()
    return Response(storage.get(key), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="document-{doc.id}"',
                             "X-Content-Type-Options": "nosniff"})


def _get_extraction(db: Session, user: User, document_id: int, extraction_id: int) -> DocumentExtraction:
    doc = _get_document(db, user, document_id)
    e = db.get(DocumentExtraction, extraction_id)
    if e is None or e.document_id != doc.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return e


@router.patch("/documents/{document_id}/extractions/{extraction_id}")
def edit_extraction(
    document_id: int, extraction_id: int, body: ValueIn,
    user: User = Depends(require("documents:upload")), db: Session = Depends(get_db),
):
    e = _get_extraction(db, user, document_id, extraction_id)
    if e.status == "confirmed" and "documents:approve" not in user.permission_codes:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
    old = e.value
    e.value, e.method, e.status = body.value, "manual", "proposed"
    e.confirmed_by_id = e.confirmed_at = None
    audit.record(db, "extraction.edited", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=document_id, detail={"field": e.field, "from": old, "to": body.value})
    db.commit()
    return _extraction_out(e)


def _resolve(db: Session, user: User, document_id: int, extraction_id: int, outcome: str) -> dict:
    e = _get_extraction(db, user, document_id, extraction_id)
    e.status = outcome
    e.confirmed_by_id, e.confirmed_at = user.id, datetime.now(timezone.utc)
    audit.record(db, f"extraction.{outcome}", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=document_id, detail={"field": e.field, "value": e.value})
    db.commit()
    return _extraction_out(e)


@router.post("/documents/{document_id}/extractions/{extraction_id}/confirm")
def confirm_extraction(document_id: int, extraction_id: int,
                       user: User = Depends(require("documents:approve")), db: Session = Depends(get_db)):
    return _resolve(db, user, document_id, extraction_id, "confirmed")


@router.post("/documents/{document_id}/extractions/{extraction_id}/reject")
def reject_extraction(document_id: int, extraction_id: int,
                      user: User = Depends(require("documents:approve")), db: Session = Depends(get_db)):
    return _resolve(db, user, document_id, extraction_id, "rejected")


@router.post("/documents/{document_id}/suggest-case")
def suggest_case(document_id: int, body: CaseRef,
                 user: User = Depends(require("documents:upload")), db: Session = Depends(get_db)):
    doc = _get_document(db, user, document_id)
    case = get_case(db, user, body.case_id)
    doc.suggested_case_id = case.id
    audit.record(db, "document.case_suggested", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id, detail={"case_id": case.id})
    db.commit()
    return _doc_out(doc)


@router.post("/documents/{document_id}/approve")
def approve_document(document_id: int, body: CaseRef,
                     user: User = Depends(require("documents:approve")), db: Session = Depends(get_db)):
    doc = _get_document(db, user, document_id)
    if doc.status not in ("needs_review", "needs_ocr"):
        raise HTTPException(status.HTTP_409_CONFLICT, "not_reviewable")
    pending = db.scalar(select(func.count()).select_from(DocumentExtraction).where(
        DocumentExtraction.document_id == doc.id, DocumentExtraction.status == "ambiguous"))
    if pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "unresolved_ambiguity")
    case = get_case(db, user, body.case_id)
    doc.case_id, doc.status = case.id, "approved"
    doc.approved_by_id, doc.approved_at = user.id, datetime.now(timezone.utc)
    audit.record(db, "document.approved", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=doc.id, detail={"case_id": case.id})
    db.commit()
    return _doc_out(doc)


@router.get("/search")
def search_documents(q: str, limit: int = 10, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    # Solo documentos aprobados y de expedientes visibles: el filtro de permisos va antes del ranking.
    limit = min(limit, 50)
    rerank = embeddings.rerank_enabled()
    query = func.websearch_to_tsquery("spanish", q)
    rank = func.ts_rank(DocumentChunk.tsv, query)
    headline = func.ts_headline("spanish", DocumentChunk.text, query, text("'MaxFragments=1, MaxWords=35, MinWords=10, StartSel=«, StopSel=»'"))
    stmt = (
        select(DocumentChunk.document_id, DocumentChunk.page, headline, rank, DocumentChunk.text)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(_visible(user), Document.status == "approved", DocumentChunk.tsv.op("@@")(query))
        .order_by(rank.desc()).limit(limit * 3 if rerank else limit)
    )
    results = [{"document_id": d, "page": p, "snippet": s, "score": float(r), "_text": t} for d, p, s, r, t in db.execute(stmt)]
    if embeddings.enabled():
        for item in results:
            item["match"] = "texto"
        results += _semantic_extras(db, user, q, limit, {r["document_id"] for r in results})
    if rerank:
        reranked = embeddings.rerank_hits(q, results)
        results = (results if reranked is None else reranked)[:limit]
    for item in results:
        item.pop("_text", None)
    return results


def _semantic_extras(db: Session, user: User, q: str, limit: int, already: set[int]) -> list[dict]:
    """Documentos parecidos por significado que la busqueda textual no encontro. Son aproximados, nunca evidencia exacta:
    van despues de las coincidencias textuales, marcados y con su similitud."""
    try:
        vector = embeddings.embed([q])[0]
    except Exception:
        return []  # sin modelo, la busqueda sigue siendo textual
    distance = DocumentChunk.embedding.cosine_distance(vector)
    stmt = (
        select(DocumentChunk.document_id, DocumentChunk.page, DocumentChunk.text, (1 - distance).label("similarity"))
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(_visible(user), Document.status == "approved", DocumentChunk.embedding.is_not(None),
               (1 - distance) >= settings.semantic_min_similarity)
        .order_by(distance).limit(min(limit, 50) * 3)
    )
    extras: list[dict] = []
    for document_id, page, chunk_text, similarity in db.execute(stmt):
        if document_id in already:
            continue
        already.add(document_id)
        extras.append({"document_id": document_id, "page": page, "snippet": chunk_text[:220], "_text": chunk_text,
                       "score": float(similarity), "match": "semantica", "similarity": round(float(similarity), 2)})
    return extras[:max(0, min(limit, 50))]


@router.post("/documents/{document_id}/erase")
def erase_document(document_id: int, body: EraseIn, user: User = Depends(require("data:erase")),
                   db: Session = Depends(get_db)):
    """Supresion definitiva del documento, sus versiones, texto y datos extraidos. No se puede deshacer."""
    doc = _get_document(db, user, document_id)
    if not matches_confirmation(doc.filename, body.confirm):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "confirmation_mismatch")
    out = Erased()
    erase_documents(db, user.organization_id, [doc], out)
    audit.record(db, "document.erased", org_id=user.organization_id, actor_id=user.id,
                 entity="document", entity_id=document_id, detail=out.counts())
    db.commit()
    remove_files(out.storage_keys)
    return {"erased": out.counts()}
