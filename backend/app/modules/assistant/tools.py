import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.assistant import analysis, memory, public_search
from app.modules.audit import service as audit
from app.modules.calendar import router as calendar_api
from app.modules.calendar.models import CalendarEvent, Task
from app.modules.cases import router as cases_api
from app.modules.cases.models import CaseMovement, CaseParty, LegalCase
from app.modules.clients.models import Client, Counterparty
from app.modules.documents import embeddings
from app.modules.documents import router as documents_api
from app.modules.documents.models import Document, DocumentChunk, DocumentExtraction
from app.modules.identity.models import User
from app.modules.judicial.models import JudicialMovement


class ToolDenied(Exception):
    pass


class NoArgs(BaseModel):
    pass


class CountCasesArgs(BaseModel):
    materia: str | None = None
    admin_state: str | None = None


class EventsArgs(BaseModel):
    start: datetime
    end: datetime
    kind: str | None = None


class SearchArgs(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    case_id: int | None = Field(default=None, description="Limita la busqueda a este expediente")
    document_id: int | None = Field(default=None, description="Limita la busqueda a este documento")


class CaseArgs(BaseModel):
    case_id: int


class FindCasesArgs(BaseModel):
    query: str = Field(min_length=2, max_length=200, description="Nombre, caratula, rol/rit/ruc, cliente o contraparte")


class ListDocumentsArgs(BaseModel):
    case_id: int | None = None
    query: str | None = Field(default=None, max_length=120, description="Parte del nombre del archivo")


class ReadDocumentArgs(BaseModel):
    document_id: int
    page_from: int = Field(default=1, ge=1)
    page_to: int | None = Field(default=None, ge=1)


class NumbersArgs(BaseModel):
    document_id: int
    contains: str | None = Field(default=None, max_length=60, description="Solo cifras cuyo contexto contenga esta palabra")


class StructuredArgs(BaseModel):
    document_ids: list[int] = Field(min_length=1, max_length=5)
    fields: list[str] = Field(default_factory=list, max_length=20, description="Solo estos campos extraidos (vacio: todos)")


class PublicSearchArgs(BaseModel):
    query: str = Field(min_length=3, max_length=200, description="Norma, institucion o criterio juridico en terminos generales, sin nombres ni datos del caso")

class CompareArgs(BaseModel):
    document_a: int
    document_b: int


class CalcArgs(BaseModel):
    expression: str = Field(min_length=1, max_length=200, description="Ej: (1250000 + 340000) * 0.19")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    permission: str
    args: type[BaseModel]
    run: Callable[[Session, User, BaseModel], dict]


def _count_cases(db: Session, user: User, a: CountCasesArgs) -> dict:
    stmt = select(func.count()).select_from(LegalCase).where(cases_api.visible_cases(user))
    if a.materia:
        stmt = stmt.where(LegalCase.materia == a.materia)
    if a.admin_state:
        stmt = stmt.where(LegalCase.admin_state == a.admin_state)
    return {"count": db.scalar(stmt), "sources": [{"type": "cases_query"}]}


def _list_events(db: Session, user: User, a: EventsArgs) -> dict:
    events = calendar_api.list_events(start=a.start, end=a.end, case_id=None, include_suggested=False,
                                      user=user, db=db)
    if a.kind:
        events = [e for e in events if e["kind"] == a.kind]
    return {"events": events, "sources": [{"type": "event", "id": e["id"]} for e in events]}


def _pending_tasks(db: Session, user: User, _: NoArgs) -> dict:
    tasks = calendar_api.list_tasks(pending=True, mine=False, user=user, db=db)
    return {"tasks": tasks, "sources": [{"type": "task", "id": t["id"]} for t in tasks]}


READ_CHARS = 6000
STOPWORDS = {"el", "la", "los", "las", "de", "del", "y", "e", "en", "un", "una", "con", "por", "para", "al", "que", "caso", "causa",
             "expediente", "documento", "sobre", "the"}
VALIDATION = {"approved": "validado (aprobado por el abogado)"}


def _validation(doc: Document) -> str:
    return VALIDATION.get(doc.status, f"PENDIENTE DE VALIDACION (estado: {doc.status}); el contenido no esta confirmado por el abogado")


def _case_names(db: Session, ids: set[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {i: n for i, n in db.execute(select(LegalCase.id, LegalCase.name).where(LegalCase.id.in_(wanted)))}


def _label(doc: Document, case_names: dict[int, str]) -> dict:
    label = {"document_id": doc.id, "filename": doc.filename, "case_id": doc.case_id,
             "case_name": case_names.get(doc.case_id) if doc.case_id else "sin expediente asignado",
             "status": doc.status, "validation": _validation(doc), "pages": doc.page_count}
    if not doc.case_id and doc.suggested_case_id:
        label["suggested_case_id"] = doc.suggested_case_id
    return label


def _in_case(case_id: int):
    # Un documento recien subido aun no tiene expediente: cuenta como del expediente si se le sugirio ese.
    return (Document.case_id == case_id) | (Document.case_id.is_(None) & (Document.suggested_case_id == case_id))


def _words(query: str) -> list[str]:
    return [w for w in re.findall(r"\w+", query.lower()) if w not in STOPWORDS and len(w) >= 2]


def _find_cases(db: Session, user: User, a: FindCasesArgs) -> dict:
    words = _words(a.query)
    if not words:
        return {"cases": [], "sources": [], "hint": "Indica un nombre, rol o cliente."}
    parties = select(CaseParty.case_id).join(Counterparty, Counterparty.id == CaseParty.counterparty_id)

    def field_match(word: str):
        like = f"%{word}%"
        return or_(LegalCase.name.ilike(like), LegalCase.caratula.ilike(like), LegalCase.description.ilike(like),
                   LegalCase.rol == word.upper(), LegalCase.rit == word.upper(), LegalCase.ruc == word.upper(),
                   LegalCase.client_id.in_(select(Client.id).where(Client.name.ilike(like))),
                   LegalCase.id.in_(parties.where(Counterparty.name.ilike(like))))

    base = select(LegalCase).where(cases_api.visible_cases(user))
    rows = db.scalars(base.where(and_(*[field_match(w) for w in words])).order_by(LegalCase.id.desc()).limit(8)).all()
    partial = False
    if not rows and len(words) > 1:
        # Ninguna causa cumple todas las palabras: se ordenan por cuantas cumplen, y se avisa.
        score = sum(case((field_match(w), 1), else_=0) for w in words)
        rows = db.scalars(base.where(or_(*[field_match(w) for w in words])).order_by(score.desc(), LegalCase.id.desc()).limit(8)).all()
        partial = bool(rows)
    clients = {c.id: c.name for c in db.scalars(select(Client).where(Client.id.in_({r.client_id for r in rows})))}
    doc_counts = dict(db.execute(select(Document.case_id, func.count()).where(Document.case_id.in_([r.id for r in rows]))
                                 .group_by(Document.case_id)).all()) if rows else {}
    result = {"cases": [{"case_id": r.id, "name": r.name, "caratula": r.caratula, "client": clients.get(r.client_id),
                         "materia": r.materia, "rol": r.rol, "rit": r.rit, "ruc": r.ruc, "admin_state": r.admin_state,
                         "documents": doc_counts.get(r.id, 0)} for r in rows],
              "sources": [{"type": "case", "id": r.id} for r in rows]}
    if 0 < len(rows) <= 3:
        # Con pocos candidatos, el modelo ve los documentos de cada uno y elige por nombre ("version 2", "anexo")
        # en vez de adivinar ids o leer el primero.
        for item in result["cases"]:
            docs = db.scalars(select(Document).where(documents_api._visible(user), _in_case(item["case_id"]))
                              .order_by(Document.id).limit(15)).all()
            item["document_list"] = [{"document_id": d.id, "filename": d.filename, "validation": _validation(d)} for d in docs]
    unassigned = _unassigned_matches(db, user, words)
    if unassigned:
        result["unassigned_documents"] = unassigned
        result["sources"] += [{"type": "document", "id": d["document_id"]} for d in unassigned]
        result["unassigned_note"] = ("Documentos recien subidos SIN expediente asignado que mencionan esas palabras: pueden ser los que "
                                     "busca el usuario. Si los usas, aclara que aun no estan asignados ni validados.")
    if partial:
        result["note"] = "Ninguna causa coincide con todas las palabras; estas coinciden con alguna. Confirma con el usuario cual es."
    if len(rows) > 1:
        result["note"] = (result.get("note", "") + " Hay varias causas posibles: no mezcles sus datos; pregunta cual es si no es evidente.").strip()
    if not rows:
        result["hint"] = "Sin resultados: prueba con otra palabra (parte del nombre, cliente, contraparte o rol)."
    return result


def _unassigned_matches(db: Session, user: User, words: list[str]) -> list[dict]:
    tsquery = func.websearch_to_tsquery("spanish", " or ".join(words))
    by_text = select(DocumentChunk.document_id).where(DocumentChunk.tsv.op("@@")(tsquery))
    by_name = [Document.filename.ilike(f"%{w}%") for w in words]
    docs = db.scalars(select(Document).where(documents_api._visible(user), Document.case_id.is_(None),
                                             or_(Document.id.in_(by_text), *by_name)).order_by(Document.id.desc()).limit(5)).all()
    return [_label(d, {}) for d in docs]


def _list_documents(db: Session, user: User, a: ListDocumentsArgs) -> dict:
    stmt = select(Document).where(documents_api._visible(user))
    if a.case_id is not None:
        stmt = stmt.where(_in_case(a.case_id))
    if a.query:
        stmt = stmt.where(Document.filename.ilike(f"%{a.query}%"))
    docs = db.scalars(stmt.order_by(Document.id.desc()).limit(40)).all()
    names = _case_names(db, {d.case_id for d in docs})
    return {"documents": [_label(d, names) for d in docs], "sources": [{"type": "document", "id": d.id} for d in docs]}


def _read_document(db: Session, user: User, a: ReadDocumentArgs) -> dict:
    doc = documents_api._get_document(db, user, a.document_id)
    pages: dict[int, list[str]] = {}
    for page, chunk in db.execute(select(DocumentChunk.page, DocumentChunk.text).where(DocumentChunk.document_id == doc.id)
                                  .order_by(DocumentChunk.page, DocumentChunk.id)):
        pages.setdefault(page, []).append(chunk)
    last = a.page_to or max(pages, default=0)
    out, used, next_page = [], 0, None
    for number in sorted(p for p in pages if a.page_from <= p <= last):
        body = "\n".join(pages[number])
        if used and used + len(body) > READ_CHARS:
            next_page = number
            break
        out.append({"page": number, "text": body[:READ_CHARS]})
        used += len(body)
        if used >= READ_CHARS:
            next_page = number + 1 if number + 1 in pages and number + 1 <= last else None
            break
    names = _case_names(db, {doc.case_id})
    extractions = [{"field": e.field, "value": e.value, "status": e.status, "page": e.page, "method": e.method}
                   for e in db.scalars(select(DocumentExtraction).where(DocumentExtraction.document_id == doc.id))]
    result = {**_label(doc, names), "total_pages_with_text": len(pages), "pages": out, "extracted_fields": extractions,
              "sources": [{"type": "document", "id": doc.id, "page": p["page"]} for p in out]}
    if not pages:
        result["note"] = "El documento no tiene texto extraido todavia (en proceso o necesita OCR)."
    if next_page:
        result["next_page"] = next_page
        result["note"] = f"Contenido parcial: continua con read_document(page_from={next_page}) para leer el resto."
    return result


def _numbers(db: Session, user: User, a: NumbersArgs) -> dict:
    doc = documents_api._get_document(db, user, a.document_id)
    pages: dict[int, str] = {}
    for page, chunk in db.execute(select(DocumentChunk.page, DocumentChunk.text).where(DocumentChunk.document_id == doc.id)
                                  .order_by(DocumentChunk.page, DocumentChunk.id)):
        pages[page] = (pages.get(page, "") + "\n" + chunk).strip()
    found = analysis.extract_numbers(pages, a.contains)
    names = _case_names(db, {doc.case_id})
    return {**_label(doc, names), **found, "sources": [{"type": "document", "id": doc.id}],
            "note": "Cada cifra trae pagina y contexto: citalas tal cual y usa calculate para sumar o comparar."}


def _structured(db: Session, user: User, a: StructuredArgs) -> dict:
    """Vista estructurada de varios documentos para comparar o tabular: campos extraidos con su estado de validacion y
    cifras/fechas con pagina. No hace extraccion nueva: lo extraido por IA sigue siendo propuesta hasta que el abogado lo confirma."""
    wanted = set(a.fields)
    out, sources = [], []
    for document_id in dict.fromkeys(a.document_ids):
        doc = documents_api._get_document(db, user, document_id)
        pages: dict[int, str] = {}
        for page, chunk in db.execute(select(DocumentChunk.page, DocumentChunk.text).where(DocumentChunk.document_id == doc.id)
                                      .order_by(DocumentChunk.page, DocumentChunk.id)):
            pages[page] = (pages.get(page, "") + "\n" + chunk).strip()
        fields = [{"field": e.field, "value": e.value, "page": e.page, "method": e.method,
                   "status": "confirmado" if e.status == "confirmed" else f"propuesta ({e.status})"}
                  for e in db.scalars(select(DocumentExtraction).where(DocumentExtraction.document_id == doc.id))
                  if not wanted or e.field in wanted]
        numbers = analysis.extract_numbers(pages, limit=40)
        out.append({**_label(doc, _case_names(db, {doc.case_id})), "fields": fields,
                    "figures": [{k: f[k] for k in ("page", "text", "kind", "context")} for f in numbers["figures"]],
                    "dates": numbers["dates"], "figures_truncated": numbers["truncated"]})
        sources.append({"type": "document", "id": doc.id})
    return {"documents": out, "sources": sources,
            "note": "Los campos con estado 'propuesta' no estan confirmados por el abogado: dilo si los usas."}


def _public_search(db: Session, user: User, a: PublicSearchArgs) -> dict:
    try:
        public_search.check_query(db, a.query)
    except public_search.PublicSearchRefused as exc:
        audit.record(db, "assistant.public_search_refused", org_id=user.organization_id, actor_id=user.id, detail={"chars": len(a.query)})
        return {"error": str(exc), "sources": []}
    try:
        results = public_search.search(a.query)
    except Exception as exc:
        return {"error": f"Fuente externa no disponible ({type(exc).__name__}).", "sources": []}
    audit.record(db, "assistant.public_search", org_id=user.organization_id, actor_id=user.id,
                 detail={"query": a.query, "results": len(results)})
    return {"origin": "fuente publica externa: no es documento del expediente ni esta verificada por el abogado",
            "results": results, "sources": [{"type": "web", "url": r["url"]} for r in results],
            "note": "Cita el enlace de cada dato y ponlo en el bloque 'Segun fuentes publicas externas:'."}

def _document_pages(db: Session, doc_id: int) -> dict[int, str]:
    pages: dict[int, str] = {}
    for page, chunk in db.execute(select(DocumentChunk.page, DocumentChunk.text).where(DocumentChunk.document_id == doc_id)
                                  .order_by(DocumentChunk.page, DocumentChunk.id)):
        pages[page] = (pages.get(page, "") + chr(10) + chunk).strip()
    return pages


def _compare(db: Session, user: User, a: CompareArgs) -> dict:
    docs = [documents_api._get_document(db, user, i) for i in (a.document_a, a.document_b)]
    names = _case_names(db, {d.case_id for d in docs})
    figures = [analysis.extract_numbers(_document_pages(db, d.id), limit=500)["figures"] for d in docs]
    return {"a": _label(docs[0], names), "b": _label(docs[1], names), **analysis.compare_figures(*figures),
            "sources": [{"type": "document", "id": d.id} for d in docs],
            "note": "Se emparejan cifras por las palabras que las anteceden; lo que no empareja aparece en only_in_a/only_in_b. Confirma con read_document antes de afirmar un cambio."}


def _calculate(db: Session, user: User, a: CalcArgs) -> dict:
    try:
        value = analysis.calculate(a.expression)
    except analysis.CalcError as exc:
        return {"error": str(exc), "sources": []}
    return {"expression": a.expression, "result": format(value.normalize(), "f"), "sources": []}


CANDIDATES = 25
RRF_K = 60  # constante habitual de Reciprocal Rank Fusion: suaviza el peso del primer puesto de cada lista


def _search(db: Session, user: User, a: SearchArgs) -> dict:
    scope = documents_api._visible(user)
    if a.case_id is not None:
        scope = scope & _in_case(a.case_id)
    if a.document_id is not None:
        scope = scope & (Document.id == a.document_id)

    def text_hits(q: str) -> list[dict]:
        tsquery = func.websearch_to_tsquery("spanish", q)
        rank = func.ts_rank(DocumentChunk.tsv, tsquery)
        headline = func.ts_headline("spanish", DocumentChunk.text, tsquery,
                                    text("'MaxFragments=2, MaxWords=60, MinWords=15, StartSel=«, StopSel=»'"))
        rows = db.execute(select(Document, DocumentChunk.id, DocumentChunk.page, DocumentChunk.section, headline, rank, DocumentChunk.text)
                          .join(DocumentChunk, DocumentChunk.document_id == Document.id)
                          .where(scope, DocumentChunk.tsv.op("@@")(tsquery)).order_by(rank.desc()).limit(CANDIDATES)).all()
        names = _case_names(db, {d.case_id for d, *_ in rows})
        return [{**_label(d, names), "page": p, "section": sec, "snippet": s, "match": "texto", "_id": cid, "_text": t}
                for d, cid, p, sec, s, r, t in rows]

    lexical = text_hits(a.query)
    note = None
    if not lexical:
        words = [w for w in _words(a.query) if len(w) >= 4]
        if len(words) > 1 and (lexical := text_hits(" or ".join(words))):
            note = "Coincidencias parciales: ningun documento contiene todas las palabras; contienen alguna de ellas."
    semantic = _semantic(db, scope, a.query) if embeddings.enabled() else []

    # Fusion por rangos (RRF): las puntuaciones de texto y de vector no son comparables, sus posiciones si.
    # Un fragmento que aparece en ambas listas sube; uno solo semantico conserva su marca de aproximado.
    fused: dict[int, dict] = {}
    for candidates in (lexical, semantic):
        for position, hit in enumerate(candidates, start=1):
            entry = fused.setdefault(hit["_id"], hit)
            entry["fusion"] = entry.get("fusion", 0.0) + 1 / (RRF_K + position)
    hits = sorted(fused.values(), key=lambda h: h["fusion"], reverse=True)
    if embeddings.rerank_enabled():
        reranked = embeddings.rerank_hits(a.query, hits)
        if reranked is not None:
            hits = reranked
    hits = hits[:8]
    for hit in hits:
        hit["fusion"] = round(hit.pop("fusion"), 4)
        hit.pop("_text", None)
        hit.pop("_id", None)
    if any(h["match"] == "semantica" for h in hits):
        extra = ("Las coincidencias marcadas como semantica son aproximadas por significado y pueden no responder la pregunta: "
                 "comprueba que el fragmento realmente lo respalde antes de usarlas.")
        note = f"{note} {extra}" if note else extra
    result: dict = {"hits": hits, "sources": [{"type": "document", "id": h["document_id"], "page": h["page"]} for h in hits]}
    if any(h["validation"].startswith("PENDIENTE") for h in hits):
        extra = "Hay resultados de documentos PENDIENTES DE VALIDACION: indicalo en la respuesta."
        note = f"{note} {extra}" if note else extra
    if note:
        result["note"] = note
    if not hits:
        result["hint"] = ("Sin resultados. La busqueda es por palabras: reintenta con 1 o 2 palabras clave, sinonimos o terminos relacionados, "
                          "o usa list_documents/read_document para leer el documento directamente.")
    return result


def _semantic(db: Session, scope, q: str) -> list[dict]:
    try:
        vector = embeddings.embed([q])[0]
    except Exception:
        return []
    distance = DocumentChunk.embedding.cosine_distance(vector)
    rows = db.execute(select(Document, DocumentChunk.id, DocumentChunk.page, DocumentChunk.section, DocumentChunk.text,
                             (1 - distance).label("sim"))
                      .join(DocumentChunk, DocumentChunk.document_id == Document.id)
                      .where(scope, DocumentChunk.embedding.is_not(None), (1 - distance) >= settings.semantic_min_similarity)
                      .order_by(distance).limit(CANDIDATES)).all()
    names = _case_names(db, {d.case_id for d, *_ in rows})
    return [{**_label(d, names), "page": p, "section": sec, "snippet": t[:300], "match": "semantica",
             "similarity": round(float(s), 2), "_id": cid, "_text": t} for d, cid, p, sec, t, s in rows]


def _overview(db: Session, user: User, a: CaseArgs) -> dict:
    case = cases_api.get_case(db, user, a.case_id)
    client = db.get(Client, case.client_id)
    parties = db.execute(select(CaseParty.role, Counterparty.name).join(Counterparty, Counterparty.id == CaseParty.counterparty_id)
                         .where(CaseParty.case_id == case.id)).all()
    docs = db.scalars(select(Document).where(Document.case_id == case.id, documents_api._visible(user)).order_by(Document.id.desc()).limit(30)).all()
    names = {case.id: case.name}
    events = db.scalars(select(CalendarEvent).where(CalendarEvent.case_id == case.id, CalendarEvent.status == "confirmed")
                        .order_by(CalendarEvent.starts_at.desc()).limit(10)).all()
    tasks = db.scalars(select(Task).where(Task.case_id == case.id, Task.done.is_(False)).limit(10)).all()
    movements = db.scalars(select(CaseMovement).where(CaseMovement.case_id == case.id).order_by(CaseMovement.occurred_on.desc()).limit(10)).all()
    return {
        "case": {"case_id": case.id, "name": case.name, "caratula": case.caratula, "materia": case.materia, "rol": case.rol,
                 "rit": case.rit, "ruc": case.ruc, "admin_state": case.admin_state, "procedural_state": case.procedural_state,
                 "description": case.description, "client": client.name if client else None},
        "parties": [{"role": r, "name": n} for r, n in parties],
        "documents": [_label(d, names) for d in docs],
        "events": [{"kind": e.kind, "title": e.title, "starts_at": e.starts_at.isoformat()} for e in events],
        "pending_tasks": [{"title": t.title, "due_at": t.due_at.isoformat() if t.due_at else None} for t in tasks],
        "recent_movements": [{"date": m.occurred_on.isoformat(), "text": m.description} for m in movements],
        "sources": [{"type": "case", "id": case.id}] + [{"type": "document", "id": d.id} for d in docs],
    }


def _chronology(db: Session, user: User, a: CaseArgs) -> dict:
    case = cases_api.get_case(db, user, a.case_id)
    items, sources = [], []
    for m in db.scalars(select(CaseMovement).where(CaseMovement.case_id == case.id)):
        items.append({"date": m.occurred_on.isoformat(), "text": m.description, "origin": "interno"})
        sources.append({"type": "case_movement", "id": m.id})
    for m in db.scalars(select(JudicialMovement).where(JudicialMovement.case_id == case.id)):
        items.append({"date": m.occurred_on.isoformat(), "text": m.description,
                      "origin": "fuente externa manual (no oficial)"})
        sources.append({"type": "judicial_movement", "id": m.id})
    for d in db.scalars(select(Document).where(Document.case_id == case.id, Document.status == "approved")):
        items.append({"date": d.approved_at.date().isoformat(), "text": f"Documento aprobado: {d.filename}",
                      "origin": "documento"})
        sources.append({"type": "document", "id": d.id})
    items.sort(key=lambda i: i["date"])
    return {"case": {"id": case.id, "name": case.name}, "items": items, "sources": sources}


def _recall(db: Session, user: User, a: CaseArgs) -> dict:
    episodes = memory.recall(db, user, a.case_id)
    return {"case_id": a.case_id, "notice": memory.NOTICE,
            "episodes": [{"saved_at": e.updated_at.isoformat(), "method": e.method, "summary": e.summary} for e in episodes],
            "sources": [{"type": "assistant_episode", "id": e.id} for e in episodes]}


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("find_cases", "PRIMER PASO cuando la pregunta nombra un expediente, cliente, contraparte o rol: devuelve los expedientes que coinciden con su case_id, cliente y cantidad de documentos. Usa el case_id para acotar las demas herramientas", "cases:read", FindCasesArgs, _find_cases),
    Tool("case_overview", "Ficha completa de UN expediente: datos, cliente, partes, documentos (con su estado de validacion), eventos, tareas y ultimas actuaciones", "cases:read", CaseArgs, _overview),
    Tool("list_documents", "Lista documentos (aprobados y pendientes de validacion) con nombre, expediente, estado y paginas; filtra por expediente o nombre de archivo. Sin filtro muestra tambien los documentos recien subidos que aun no tienen expediente asignado", "cases:read", ListDocumentsArgs, _list_documents),
    Tool("read_document", "Lee el texto de un documento por paginas (hasta ~6000 caracteres por llamada; si hay mas, indica next_page) y sus campos extraidos. Usala para analizar un documento completo, no solo un fragmento", "cases:read", ReadDocumentArgs, _read_document),
    Tool("extract_numbers", "Extrae TODAS las cifras de un documento (montos, porcentajes, cantidades con unidad) y sus fechas, cada una con pagina y contexto. Usala para preguntas de valores, totales o cantidades", "cases:read", NumbersArgs, _numbers),
    Tool("extract_structured_data", "Datos estructurados de 1 a 5 documentos a la vez (campos extraidos con su estado, cifras y fechas con pagina). Usala para comparar documentos, armar listados o tablas de datos", "cases:read", StructuredArgs, _structured),
    Tool("search_public_legal_sources", "Busca en fuentes juridicas publicas de Chile (BCN/LeyChile, Poder Judicial, Tribunal Constitucional, Contraloria, Diario Oficial): leyes, articulos, jurisprudencia o criterios. La consulta sale a un buscador externo: escribela en terminos generales, SIN nombres, RUT, roles ni hechos del caso", "cases:read", PublicSearchArgs, _public_search),

    Tool("compare_documents", "Compara las cifras de dos documentos (por ejemplo dos versiones de un contrato): cuales cambiaron, cuales solo estan en uno. Usala para preguntas de diferencias entre versiones", "cases:read", CompareArgs, _compare),
    Tool("calculate", "Calculadora exacta (+ - * / % ** y parentesis). Usala SIEMPRE para sumar, restar, promediar o comparar cifras en vez de calcular de memoria", "cases:read", CalcArgs, _calculate),
    Tool("search_documents", "Busca palabras en el texto de los documentos (aprobados y pendientes de validacion). Puede acotarse con case_id o document_id: HAZLO siempre que la pregunta se refiera a un expediente o documento concreto. Compara palabras, no sinonimos: usa 1 a 3 palabras clave y reintenta con otras si no hay resultados", "cases:read", SearchArgs, _search),
    Tool("recall_previous_work", "Resumenes guardados de conversaciones anteriores del usuario sobre UN expediente (memoria entre sesiones). Usala cuando la pregunta retome trabajo previo ('lo que vimos', 'la vez pasada', 'como quedo'). Son resumenes de IA no confirmados: verifica en los documentos antes de afirmar un dato", "cases:read", CaseArgs, _recall),
    Tool("case_chronology", "Cronologia de un expediente con su origen", "cases:read", CaseArgs, _chronology),
    Tool("count_cases", "Cuenta expedientes visibles por materia o estado", "cases:read", CountCasesArgs, _count_cases),
    Tool("list_events", "Eventos confirmados en un rango de fechas", "cases:read", EventsArgs, _list_events),
    Tool("pending_tasks", "Tareas pendientes", "cases:read", NoArgs, _pending_tasks),
]}


def available_tools(user: User) -> list[Tool]:
    return [t for t in TOOLS.values() if t.permission in user.permission_codes
            and (t.name != "search_public_legal_sources" or public_search.enabled())]


def run_tool(db: Session, user: User, name: str, raw_args: dict) -> dict:
    tool = TOOLS.get(name)
    if tool is None or tool not in available_tools(user):
        raise ToolDenied(name)
    return tool.run(db, user, tool.args.model_validate(raw_args))


def describe_focus(db: Session, user: User, case_ids: list[int], document_ids: list[int]) -> str | None:
    """Memoria de trabajo entre turnos: los expedientes y documentos de la respuesta anterior, releidos con los permisos
    actuales del usuario. El navegador solo envia ids; nombres y estado los pone el servidor, asi no se inyecta texto."""
    cases = db.scalars(select(LegalCase).where(cases_api.visible_cases(user), LegalCase.id.in_(case_ids))).all() if case_ids else []
    docs = db.scalars(select(Document).where(documents_api._visible(user), Document.id.in_(document_ids))).all() if document_ids else []
    if not cases and not docs:
        return None
    names = _case_names(db, {d.case_id for d in docs})
    parts = [f"expediente {c.name} (case_id={c.id})" for c in cases]
    parts += [f"documento {d.filename} (document_id={d.id}, expediente: {names.get(d.case_id, 'sin asignar')}, {_validation(d)})"
              for d in docs]
    return ("MEMORIA DE LA CONVERSACION (verificada por el sistema): en el turno anterior se trabajo con " + "; ".join(parts) +
            ". Si la pregunta usa referencias como 'ese documento', 'el contrato' o 'y cuanto...', se refiere a estos: usa sus ids "
            "directamente. Si la pregunta es sobre otro tema, ignora esta memoria.")
