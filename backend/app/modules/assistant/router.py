from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.assistant import planner
from app.modules.assistant.llm import LlmClient, LlmError, chat_with_tools, get_llm
from app.modules.assistant.tools import ToolDenied, available_tools, run_tool
from app.modules.audit import service as audit
from app.modules.identity.deps import require
from app.modules.identity.models import User

router = APIRouter(prefix="/assistant")


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(min_length=2, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=8)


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
    llm: LlmClient | None = Depends(get_llm),
):
    notice = None
    if llm is not None:
        try:
            result = chat_with_tools(db, user, body.message, llm, [t.model_dump() for t in body.history])
            audit.record(db, "assistant.llm_chat", org_id=user.organization_id, actor_id=user.id,
                         detail={"tools": result["tools_used"],
                                 "documents": sorted({s["id"] for s in result["sources"] if s.get("type") == "document"}),
                                 "unverified": len(result["unverified"]), "revised": result["revised"],
                                 "injection_suspected": result["injection_suspected"], "pii_masked": result["pii_masked"]})
            db.commit()
            return {"mode": "llm", "tool": None, **result}
        except LlmError as exc:
            notice = f"llm_unavailable:{exc}"
    chosen = planner.plan(body.message)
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
            "sources": result["sources"]}
