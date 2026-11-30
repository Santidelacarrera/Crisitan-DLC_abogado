"""Modo sin LLM para preguntas escritas de cualquier forma: elige la accion comparando el significado de la pregunta con
ejemplos (modelo local de embeddings; sin el, por palabras en comun) y resuelve la causa y el documento con los datos que
el usuario puede ver. No razona ni redacta: elige una herramienta tipada o pide precisar."""
import re
import unicodedata
from functools import lru_cache

from sqlalchemy.orm import Session

from app.modules.assistant import planner
from app.modules.assistant.planner import Plan
from app.modules.assistant.tools import STOPWORDS, ToolDenied, run_tool
from app.modules.documents import embeddings
from app.modules.identity.models import User

INTENTS: dict[str, list[str]] = {
    "case_overview": [
        "resumen de la causa", "como va el juicio", "en que esta el caso", "estado del expediente", "dame la ficha de la causa",
        "que sabemos de este caso", "informacion del juicio", "muestrame el caso del cliente", "quienes son las partes del juicio",
        "datos del expediente", "como esta la demanda del cliente",
    ],
    "list_documents": [
        "que documentos tiene la causa", "muestrame los escritos del caso", "archivos del expediente", "lista de documentos",
        "que papeles hay en el juicio", "documentos subidos del cliente", "que escritos se han presentado",
        "que papeles tenemos de", "que archivos hay de",
    ],
    "read_document": [
        "lee el contrato", "que dice la demanda", "muestrame el texto del documento", "abre el escrito", "contenido de la sentencia",
        "que dice el documento", "lee la resolucion", "que establece el contrato", "de que trata el documento",
    ],
    "extract_numbers": [
        "cuanto se debe", "montos del contrato", "cuanta plata dice el documento", "cifras y valores del documento",
        "que fechas aparecen en el documento", "cuanto cobra", "cual es el monto de la demanda", "valor de la indemnizacion",
        "cuanto hay que pagar", "precio y cuotas del contrato",
    ],
    "case_chronology": [
        "cronologia de la causa", "historial del juicio", "que ha pasado en el caso", "movimientos del expediente",
        "actuaciones de la causa", "linea de tiempo del caso",
    ],
    "list_events": [
        "que audiencias tengo", "agenda de la semana", "cuando es la proxima audiencia", "que tengo agendado",
        "reuniones de manana", "proximos vencimientos", "compromisos de hoy", "tengo algo manana", "tengo algo hoy",
        "que hay en la agenda",
    ],
    "pending_tasks": ["que tareas tengo pendientes", "que falta hacer", "pendientes del estudio", "tareas por hacer"],
    "count_cases": ["cuantas causas tenemos", "numero de expedientes activos", "cuantos juicios hay", "total de casos laborales"],
    "search_documents": [
        "donde se menciona", "en que documento aparece", "busca la palabra", "encuentra donde dice", "algun documento habla de",
        "hay algo sobre la clausula", "documentos que mencionan", "donde dice algo de", "que dicen los documentos sobre",
        "busca lo relacionado con",
    ],
    # Lo que este modo no hace: se reconoce para responder eso en vez de elegir una herramienta parecida.
    "unsupported": [
        "redacta un escrito", "escribe una demanda", "prepara un recurso", "hola", "gracias", "que opinas del caso",
        "que estrategia me recomiendas", "analiza los riesgos", "traduce el documento", "envia un correo",
    ],
}
UNSUPPORTED = ("Sin la IA externa solo puedo buscar y mostrar informacion: el resumen de una causa, sus documentos, el texto "
               "de un documento, sus montos y fechas, la cronologia, la agenda y las tareas. Redactar, opinar o analizar requiere "
               "la IA externa.")
NEEDS_CASE = {"case_overview", "case_chronology"}
NEEDS_DOCUMENT = {"read_document", "extract_numbers"}
MIN_SIMILARITY = 0.5  # coseno con mpnet multilingue: debajo de esto la pregunta no se parece a ningun ejemplo.
MIN_OVERLAP = 0.5  # sin embeddings: fraccion de palabras de un ejemplo que aparecen en la pregunta.


def normalize(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", normalize(text)) if w not in STOPWORDS and len(w) >= 2]


def _stem(word: str) -> str:
    return word[:5]


# Palabras de los ejemplos: describen la accion, no la causa ni el documento.
GENERIC = {w for examples in INTENTS.values() for e in examples for w in _tokens(e)} | {
    "dime", "quiero", "saber", "necesito", "puedes", "favor", "cual", "cuales", "esta", "este", "esa", "ese", "sobre", "tiene",
    "hay", "mi", "me", "su", "sus", "lo", "le", "se", "es", "son", "como", "donde", "cuando", "que", "papa", "nuestro", "nuestra",
    "juicio", "juicios", "causas", "casos", "expedientes", "documentos", "cliente", "clientes", "senor", "senora", "sr", "sra",
    "deben", "debe", "debemos", "segun", "paso", "pasa", "importante", "importantes", "leeme", "dice", "dicen", "algo", "anos",
    "tenemos", "tengo", "tiene", "mostrar", "ver", "todo", "todos", "toda", "todas", "ultimo", "ultima", "nuevo", "nueva",
    "porfa", "hola", "gracias", "ahora", "hoy", "manana", "semana", "mes", "relacionado", "tema", "asunto",
}
DOCUMENT_WORDS = {"contrato", "demanda", "sentencia", "resolucion", "escrito", "anexo", "carta", "poder", "acta", "informe",
                  "liquidacion", "finiquito", "contestacion", "recurso", "boleta", "factura", "mandato", "escritura", "version"}


@lru_cache(maxsize=1)
def _example_vectors() -> list[tuple[str, list[float]]]:
    pairs = [(tool, e) for tool, examples in INTENTS.items() for e in examples]
    return [(tool, v) for (tool, _), v in zip(pairs, embeddings.embed([e for _, e in pairs]))]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0


def intent(message: str) -> str | None:
    if re.match(r"\s*(donde|en que documento|en cual documento)\b", normalize(message)):
        return "search_documents"
    if embeddings.enabled():
        vector = embeddings.embed([normalize(message)])[0]
        tool, score = max(((t, _cosine(vector, v)) for t, v in _example_vectors()), key=lambda p: p[1])
        return tool if score >= MIN_SIMILARITY else None
    words = {_stem(w) for w in _tokens(message)}
    best, best_score = None, (0.0, 0)
    for tool, examples in INTENTS.items():
        for e in examples:
            stems = {_stem(w) for w in _tokens(e)}
            shared = len(stems & words)
            # A igual proporcion gana el ejemplo con mas palabras en comun ("cuanta plata dice" sobre "dice").
            score = (shared / len(stems) if stems else 0.0, shared)
            if score > best_score:
                best, best_score = tool, score
    return best if best_score[0] >= MIN_OVERLAP else None


def _entity_words(message: str) -> list[str]:
    """Lo que puede nombrar una causa: nombres, rol (C-1234-2023) o RUC; sin las palabras que describen la accion."""
    text = normalize(message)
    roles = re.findall(r"\b[a-z]{1,2}-\d{1,6}-\d{4}\b", text)
    for rol in roles:
        text = text.replace(rol, " ")
    return roles + [w for w in _tokens(text) if w not in GENERIC and w not in DOCUMENT_WORDS and not w.isdigit()]


def _find_case(db: Session, user: User, words: list[str]) -> tuple[dict | None, str | None]:
    if not words:
        return None, None
    found = run_tool(db, user, "find_cases", {"query": " ".join(words)})["cases"]
    if len(found) == 1:
        return found[0], None
    if len(found) > 1:
        options = "\n".join(f"- {c['name']}" + (f" (rol {c['rol']})" if c.get("rol") else "") + (f", cliente {c['client']}" if c.get("client") else "")
                            for c in found[:6])
        return None, f"Encontre varias causas posibles:\n{options}\nIndica cual (por ejemplo con el nombre completo o el rol)."
    return None, None


def _find_document(db: Session, user: User, message: str, case_id: int | None, focus_documents: list[int]) -> tuple[int | None, str | None]:
    docs = run_tool(db, user, "list_documents", {"case_id": case_id} if case_id else {})["documents"]
    wanted = {_stem(w) for w in _tokens(message) if len(w) >= 3} - {_stem(w) for w in GENERIC - DOCUMENT_WORDS}
    scored = sorted(((len(wanted & {_stem(w) for w in _tokens(d["filename"])}), d) for d in docs), key=lambda p: -p[0])
    if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]["document_id"], None
    in_focus = [d for d in docs if d["document_id"] in focus_documents]
    if len(in_focus) == 1 or (not docs and focus_documents):
        return (in_focus[0]["document_id"] if in_focus else focus_documents[0]), None
    if len(docs) == 1:
        return docs[0]["document_id"], None
    if not docs:
        return None, "No encontre documentos " + ("en esa causa." if case_id else "a los que tengas acceso.")
    options = "\n".join(f"- {d['filename']} ({d['case_name']})" for d in docs[:10])
    return None, f"Indica cual documento:\n{options}"


def plan(db: Session, user: User, message: str, focus_cases: list[int] = (), focus_documents: list[int] = ()) -> Plan | str | None:
    """Una herramienta con sus argumentos, una pregunta para precisar (str) o None si no se entiende la consulta."""
    tool = intent(message)
    if tool is None:
        return None
    text = normalize(message)
    if tool == "unsupported":
        return UNSUPPORTED
    if tool == "list_events":
        return Plan(tool, planner.events_args(text))
    if tool == "pending_tasks":
        return Plan(tool, {})
    if tool == "count_cases":
        return Plan(tool, planner.count_args(text))
    try:
        words = _entity_words(message)
        case, question = _find_case(db, user, words)
        if question:
            return question
        case_id = case["case_id"] if case else (focus_cases[0] if focus_cases else None)
        if tool in NEEDS_CASE:
            return Plan(tool, {"case_id": case_id}) if case_id else "Indica de que causa (nombre del cliente, de la contraparte o rol)."
        if tool == "list_documents":
            return Plan(tool, {"case_id": case_id} if case_id else {})
        if tool in NEEDS_DOCUMENT:
            document_id, question = _find_document(db, user, message, case_id, list(focus_documents))
            return Plan(tool, {"document_id": document_id}) if document_id else question
        # Las palabras que nombraron la causa ya acotan la busqueda; buscarlas tambien en el texto la restringiria de mas.
        named = set(_tokens(" ".join(str(case.get(k) or "") for k in ("name", "caratula", "client")))) if case else set()
        query = " ".join(w for w in _tokens(message) if w not in GENERIC and w not in named) or " ".join(words)
        if len(query) < 2:
            return "Indica que palabras buscar en los documentos."
        return Plan("search_documents", {"query": query[:200], **({"case_id": case_id} if case_id else {})})
    except ToolDenied:
        return "No tienes permiso para esa consulta."
