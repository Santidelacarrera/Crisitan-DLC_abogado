import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.calendar import router as calendar_api
from app.modules.cases import router as cases_api
from app.modules.cases.models import CaseMovement, LegalCase
from app.modules.documents import router as documents_api
from app.modules.documents.models import Document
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


class CaseArgs(BaseModel):
    case_id: int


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


def _search(db: Session, user: User, a: SearchArgs) -> dict:
    hits = documents_api.search_documents(q=a.query, limit=5, user=user, db=db)
    broadened = False
    if not hits:
        words = [w for w in re.findall(r"\w+", a.query) if len(w) >= 4]
        if len(words) > 1:
            # Sin coincidencia exacta de todas las palabras, se acepta cualquiera de ellas, ordenado por relevancia.
            hits = documents_api.search_documents(q=" or ".join(words), limit=5, user=user, db=db)
            broadened = bool(hits)
    result = {"hits": hits, "sources": [{"type": "document", "id": h["document_id"], "page": h["page"]} for h in hits]}
    if any(h.get("match") == "semantica" for h in hits):
        result["note"] = ("Las coincidencias marcadas como semantica son aproximadas por significado y pueden no responder la pregunta: "
                          "comprueba que el fragmento realmente lo respalde antes de usarlas.")
    if broadened:
        result["note"] = "Coincidencias parciales: ningun documento contiene todas las palabras; contienen alguna de ellas."
    if not hits:
        # Un resultado vacio con instrucciones hace que el modelo reformule en lugar de rendirse a la primera.
        result["hint"] = ("Sin resultados. La busqueda es literal y exige todas las palabras: reintenta con 1 o 2 palabras "
                          "clave, sinonimos o terminos relacionados (ej. 'arriendo' en vez de 'arrendatario').")
    return result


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


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("count_cases", "Cuenta expedientes visibles por materia o estado", "cases:read", CountCasesArgs, _count_cases),
    Tool("list_events", "Eventos confirmados en un rango de fechas", "cases:read", EventsArgs, _list_events),
    Tool("pending_tasks", "Tareas pendientes", "cases:read", NoArgs, _pending_tasks),
    Tool("search_documents", "Busqueda textual en documentos aprobados. Compara palabras (no entiende sinonimos ni parafrasis) y exige que aparezcan todas: usa 1 a 3 palabras clave sustantivas, y si no hay resultados reintenta con otras palabras, sinonimos o terminos mas generales antes de concluir que no hay evidencia", "cases:read", SearchArgs, _search),
    Tool("case_chronology", "Cronologia de un expediente con su origen", "cases:read", CaseArgs, _chronology),
]}


def available_tools(user: User) -> list[Tool]:
    return [t for t in TOOLS.values() if t.permission in user.permission_codes]


def run_tool(db: Session, user: User, name: str, raw_args: dict) -> dict:
    tool = TOOLS.get(name)
    if tool is None or tool.permission not in user.permission_codes:
        raise ToolDenied(name)
    return tool.run(db, user, tool.args.model_validate(raw_args))
