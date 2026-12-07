from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.assistant import memory, planner, understand
from app.modules.assistant.llm import LlmClient, LlmError, chat_with_tools, get_fallback_llm, get_llm
from app.modules.assistant.models import AssistantEpisode, AssistantFeedback
from app.modules.assistant.tools import ToolDenied, available_tools, describe_focus, run_tool
from app.modules.audit import service as audit
from app.modules.documents.models import Document
from app.modules.identity.deps import require
from app.modules.identity.models import User

router = APIRouter(prefix="/assistant")


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class Focus(BaseModel):
    case_ids: list[int] = Field(default_factory=list, max_length=5)
    document_ids: list[int] = Field(default_factory=list, max_length=5)


class ChatIn(BaseModel):
    message: str = Field(min_length=2, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=8)
    focus: Focus | None = None


class EpisodeIn(BaseModel):
    case_id: int
    history: list[Turn] = Field(min_length=1, max_length=16)


class FeedbackIn(BaseModel):
    rating: Literal[1, -1]
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=20000)
    comment: str | None = Field(default=None, max_length=1000)
    mode: Literal["llm", "rules"]
    sources: list[dict] = Field(default_factory=list, max_length=50)


def _focus_of(db: Session, sources: list[dict]) -> dict:
    document_ids = list(dict.fromkeys(s["id"] for s in sources if s.get("type") == "document"))
    # El expediente de un documento consultado tambien es foco: permite guardar la memoria en ese expediente.
    of_documents = db.scalars(select(Document.case_id).where(Document.id.in_(document_ids), Document.case_id.is_not(None))).all()
    case_ids = [s["id"] for s in sources if s.get("type") == "case"] + list(of_documents)
    return {"case_ids": list(dict.fromkeys(case_ids))[:5], "document_ids": document_ids[:5]}


def _answer(tool: str, result: dict) -> str:
    if tool == "count_cases":
        return f"Tienes {result['count']} expedientes que coinciden con tu consulta."
    if tool == "list_events":
        events = result["events"]
        if not events:
            return "No hay eventos confirmados en ese periodo."
        return "Eventos confirmados:\n" + "\n".join(
            f"- {e['starts_at']:%Y-%m-%d %H:%M} UTC | {e['kind']}: {e['title']}" for e in events)
    if tool == "pending_tasks":
        tasks = result["tasks"]
        return ("Tareas pendientes:\n" + "\n".join(f"- {t['title']}" for t in tasks)) if tasks else "No hay tareas pendientes."
    if tool == "search_documents":
        hits = result["hits"]
        if not hits:
            return "No encontre evidencia en los documentos a los que tienes acceso."
        header = (result["note"] + chr(10)) if result.get("note") else "Coincidencias en documentos:" + chr(10)
        lines = [f"- {h['filename']} (documento {h['document_id']}, expediente: {h['case_name']}), pagina {h['page']}: {h['snippet']}"
                 + ("" if h["validation"].startswith("validado") else " [PENDIENTE DE VALIDACION]")
                 + (f" [aproximado por significado, similitud {h['similarity']}]" if h["match"] == "semantica" else "") for h in hits]
        return header + chr(10).join(lines)
    if tool == "case_overview":
        c = result["case"]
        lines = [f"Causa {c['name']}" + (f" ({c['caratula']})" if c.get("caratula") else ""),
                 f"- Cliente: {c.get('client') or 'sin cliente'}; materia: {c.get('materia') or '-'}; rol: {c.get('rol') or '-'}; "
                 f"estado: {c.get('procedural_state') or c.get('admin_state') or '-'}"]
        if c.get("description"):
            lines.append(f"- Descripcion: {c['description']}")
        lines += [f"- Parte ({p['role']}): {p['name']}" for p in result["parties"]]
        if result["events"]:
            lines.append("Eventos:")
            lines += [f"- {e['starts_at'][:16].replace('T', ' ')} UTC | {e['kind']}: {e['title']}" for e in result["events"][:5]]
        if result["pending_tasks"]:
            lines.append("Tareas pendientes:")
            lines += [f"- {t['title']}" for t in result["pending_tasks"]]
        if result["recent_movements"]:
            lines.append("Ultimas actuaciones:")
            lines += [f"- {m['date']}: {m['text']}" for m in result["recent_movements"][:5]]
        lines.append(f"Documentos ({len(result['documents'])}):")
        lines += [f"- {d['filename']}" + ("" if d["validation"].startswith("validado") else " [PENDIENTE DE VALIDACION]")
                  for d in result["documents"][:15]]
        return "\n".join(lines)
    if tool == "list_documents":
        docs = result["documents"]
        if not docs:
            return "No hay documentos a los que tengas acceso con ese filtro."
        return "Documentos:\n" + "\n".join(
            f"- {d['filename']} ({d['case_name']}, {d['pages'] or '?'} paginas)"
            + ("" if d["validation"].startswith("validado") else " [PENDIENTE DE VALIDACION]") for d in docs)
    if tool == "read_document":
        head = f"{result['filename']} ({result['case_name']})" + (
            "" if result["validation"].startswith("validado") else " [PENDIENTE DE VALIDACION]")
        if not result["pages"]:
            return f"{head}: {result.get('note', 'sin texto')}"
        body = "\n".join(f"[Pagina {p['page']}]\n{p['text']}" for p in result["pages"])
        more = f"\n(Sigue en la pagina {result['next_page']}.)" if result.get("next_page") else ""
        return f"{head}\n{body}{more}"
    if tool == "extract_numbers":
        head = f"Cifras y fechas de {result['filename']}" + (
            "" if result["validation"].startswith("validado") else " [PENDIENTE DE VALIDACION]") + ":"
        lines = [f"- {f['text']} (pagina {f['page']}): ...{f['context']}..." for f in result["figures"][:25]]
        lines += [f"- Fecha {d['text']} (pagina {d['page']})" for d in result["dates"][:15]]
        if not lines:
            return f"No encontre cifras ni fechas en {result['filename']}."
        return head + "\n" + "\n".join(lines)
    if tool == "case_chronology":
        if not result["items"]:
            return f"El expediente {result['case']['name']} no tiene actuaciones registradas."
        return f"Cronologia de {result['case']['name']}:\n" + "\n".join(
            f"- {i['date']} ({i['origin']}): {i['text']}" for i in result["items"])
    return ""


@router.get("/tools")
def tools(user: User = Depends(require("cases:read"))):
    return [{"name": t.name, "description": t.description} for t in available_tools(user)]


@router.post("/chat")
def chat(
    body: ChatIn, user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
    llm: LlmClient | None = Depends(get_llm), fallback: LlmClient | None = Depends(get_fallback_llm),
):
    return respond(db, user, body.message, [t.model_dump() for t in body.history], body.focus, llm, fallback)


def respond(db: Session, user: User, message: str, history: list[dict], focus: Focus | None,
            llm: LlmClient | None, fallback: LlmClient | None) -> dict:
    """Una pregunta al asistente, con el LLM si esta disponible y por reglas si no. La usan la web y WhatsApp."""
    notice = None
    for client in (c for c in (llm, fallback) if c is not None):
        try:
            described = describe_focus(db, user, focus.case_ids, focus.document_ids) if focus else None
            result = chat_with_tools(db, user, message, client, history, described)
            audit.record(db, "assistant.llm_chat", org_id=user.organization_id, actor_id=user.id,
                         detail={"model": getattr(client, "model", None), "tools": result["tools_used"],
                                 "documents": sorted({s["id"] for s in result["sources"] if s.get("type") == "document"}),
                                 "unverified": len(result["unverified"]), "revised": result["revised"],
                                 "injection_suspected": result["injection_suspected"], "pii_masked": result["pii_masked"]})
            db.commit()
            return {"mode": "llm", "tool": None, "focus": _focus_of(db, result["sources"]), **result}
        except LlmError as exc:
            notice = f"llm_unavailable:{exc}"
    chosen = planner.plan(message) or understand.plan(
        db, user, message, focus.case_ids if focus else [], focus.document_ids if focus else [])
    if isinstance(chosen, str):
        return {"mode": "rules", "notice": notice, "tool": None, "sources": [], "answer": chosen}
    if chosen is None:
        names = ", ".join(t.description.lower() for t in available_tools(user))
        return {"mode": "rules", "notice": notice, "tool": None, "sources": [],
                "answer": f"No pude interpretar la consulta. Por ahora puedo: {names}."}
    try:
        result = run_tool(db, user, chosen.tool, chosen.args)
    except ToolDenied:
        return {"mode": "rules", "tool": chosen.tool, "sources": [],
                "answer": "No tienes permiso para esa consulta."}
    except ValidationError:
        return {"mode": "rules", "tool": chosen.tool, "sources": [],
                "answer": "No pude entender los parametros de la consulta."}
    audit.record(db, "assistant.tool_call", org_id=user.organization_id, actor_id=user.id,
                 detail={"tool": chosen.tool, "args": chosen.args})
    db.commit()
    return {"mode": "rules", "notice": notice, "tool": chosen.tool, "answer": _answer(chosen.tool, result),
            "sources": result["sources"], "focus": _focus_of(db, result["sources"])}


@router.post("/feedback", status_code=201)
def feedback(body: FeedbackIn, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    row = AssistantFeedback(organization_id=user.organization_id, user_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit.record(db, "assistant.feedback", org_id=user.organization_id, actor_id=user.id, entity="assistant_feedback",
                 entity_id=row.id, detail={"rating": body.rating})
    db.commit()
    return {"id": row.id}


@router.get("/feedback")
def list_feedback(rating: int | None = None, user: User = Depends(require("audit:read")), db: Session = Depends(get_db)):
    # Las preguntas y respuestas contienen datos de expedientes: solo quien puede leer la auditoria revisa el conjunto.
    stmt = select(AssistantFeedback).order_by(AssistantFeedback.id.desc()).limit(200)
    if rating is not None:
        stmt = stmt.where(AssistantFeedback.rating == rating)
    return [{"id": f.id, "rating": f.rating, "question": f.question, "answer": f.answer, "comment": f.comment, "mode": f.mode,
             "sources": f.sources, "user_id": f.user_id, "created_at": f.created_at} for f in db.scalars(stmt)]


def _episode_out(e: AssistantEpisode) -> dict:
    return {"id": e.id, "case_id": e.case_id, "summary": e.summary, "method": e.method, "notice": memory.NOTICE,
            "created_at": e.created_at, "updated_at": e.updated_at}


@router.post("/episodes", status_code=201)
def save_episode(body: EpisodeIn, user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
                 llm: LlmClient | None = Depends(get_llm)):
    # Lo pide el usuario con un boton: la IA no guarda memoria por su cuenta.
    try:
        episode = memory.save_episode(db, user, body.case_id, [t.model_dump() for t in body.history], llm)
    except LlmError:
        episode = memory.save_episode(db, user, body.case_id, [t.model_dump() for t in body.history], None)
    db.commit()
    return _episode_out(episode)


@router.get("/episodes")
def list_episodes(case_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    return [_episode_out(e) for e in memory.recall(db, user, case_id, limit=50)]


@router.delete("/episodes/{episode_id}", status_code=204)
def delete_episode(episode_id: int, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    episode = db.get(AssistantEpisode, episode_id)
    if episode is None or episode.user_id != user.id:
        raise HTTPException(404, "not_found")
    db.delete(episode)
    audit.record(db, "assistant.episode_deleted", org_id=user.organization_id, actor_id=user.id, entity="assistant_episode",
                 entity_id=episode_id, detail={"case_id": episode.case_id})
    db.commit()
