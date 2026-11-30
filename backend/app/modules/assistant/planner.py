import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

CHILE = ZoneInfo("America/Santiago")


@dataclass
class Plan:
    tool: str
    args: dict


def _day_range(offset_days: int, span_days: int = 1) -> tuple[datetime, datetime]:
    today = datetime.now(CHILE).date()
    start = datetime.combine(today + timedelta(days=offset_days), time.min, tzinfo=CHILE)
    return start, start + timedelta(days=span_days)


def plan(message: str) -> Plan | None:
    """Enrutador por reglas: elige una herramienta tipada, nunca genera SQL.
    Un cliente LLM con function-calling puede reemplazar esta funcion sin tocar las herramientas."""
    text = message.lower()

    if m := re.search(r"cronolog\w*.*?(?:causa|expediente)\s*(?:n[°º]?\s*)?(\d+)", text):
        return Plan("case_chronology", {"case_id": int(m.group(1))})

    # "busca audiencia de conciliacion" es una busqueda en documentos; solo es agenda si habla de fechas.
    if re.match(r"\s*(busca|buscar|encuentra)", text) and not re.search(r"\b(hoy|ma\u00f1ana|manana|semana|pr[o\u00f3]xim\w*)\b", text):
        if m := re.search(r"(?:busca|buscar|encuentra)\w*\s+(?:el\s+documento\s+(?:donde\s+)?(?:se\s+)?(?:menciona\s+)?)?(.{2,})", text):
            return Plan("search_documents", {"query": m.group(1).strip(" ?.")})

    if re.search(r"(audiencia|reuni[oó]n|vencimiento|qu[eé] tengo|agenda)", text):
        return Plan("list_events", events_args(text))

    if re.search(r"tareas?\b", text):
        return Plan("pending_tasks", {})

    if m := re.search(r"(?:busca|buscar|encuentra)\w*\s+(?:el\s+documento\s+(?:donde\s+)?(?:se\s+)?(?:menciona\s+)?)?(.{2,})", text):
        return Plan("search_documents", {"query": m.group(1).strip(" ?.")})

    if re.search(r"cu[aá]nt[ao]s.*(causas|expedientes)", text):
        return Plan("count_cases", count_args(text))
    return None


def events_args(text: str) -> dict:
    kind = next((k for k, w in (("audiencia", "audiencia"), ("vencimiento", "vencimiento"), ("reunion", "reuni")) if w in text), None)
    if "mañana" in text or "manana" in text:
        start, end = _day_range(1)
    elif "hoy" in text:
        start, end = _day_range(0)
    elif "semana" in text:
        start, end = _day_range(0, 7)
    else:
        start, end = _day_range(0, 30)
    args = {"start": start.isoformat(), "end": end.isoformat()}
    if kind:
        args["kind"] = kind
    return args


def count_args(text: str) -> dict:
    args = {}
    for materia in ("civil", "familia", "comercial", "laboral", "penal"):
        if materia in text:
            args["materia"] = materia
    if "activ" in text:
        args["admin_state"] = "active"
    return args
