import hmac
import json
import logging
import re
import time
import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status
from starlette.datastructures import MutableHeaders
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.net import client_ip

REQUESTS = Counter("orbit_http_requests_total", "Peticiones HTTP", ["method", "route", "status"])
LATENCY = Histogram("orbit_http_request_seconds", "Latencia HTTP", ["route"])
DOCS_PENDING = Gauge("orbit_documents_pending", "Documentos esperando procesamiento")
DOCS_FAILED = Gauge("orbit_documents_failed", "Documentos que agotaron los reintentos")
DOCS_OLDEST_PENDING = Gauge("orbit_documents_oldest_pending_seconds", "Antiguedad del documento pendiente mas viejo")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
access_log = logging.getLogger("orbit.access")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
                   "logger": record.name, "msg": record.getMessage()}
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


API_PREFIX = "/api/v1"


def _route_template(request: Request) -> str:
    """Plantilla de la ruta (con {id}), no la ruta real: mantiene baja la cardinalidad de las metricas."""
    route = getattr(request.scope.get("route"), "path", None)
    if route is None:
        return "no_route"
    # Los routers se incluyen con prefijo y la ruta del scope llega sin el.
    if request.url.path.startswith(API_PREFIX) and not route.startswith(API_PREFIX):
        return API_PREFIX + route
    return route


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class ObservabilityMiddleware:
    """Identificador de peticion, metricas, log de acceso y cabeceras de seguridad en una sola pasada.

    ASGI puro: BaseHTTPMiddleware agrega saltos de hilos y copias por peticion y es notablemente mas lento.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"x-request-id"), "")
        request_id = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in SECURITY_HEADERS.items():
                    if name not in headers:
                        headers[name] = value
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - started
            request = Request(scope)
            route = _route_template(request)
            REQUESTS.labels(scope["method"], route, str(status_code)).inc()
            LATENCY.labels(route).observe(elapsed)
            # Solo la ruta, nunca la query string ni cuerpos: pueden contener datos de expedientes o tokens.
            access_log.info("request", extra={"fields": {
                "request_id": request_id, "method": scope["method"], "route": route, "path": scope["path"],
                "status": status_code, "ms": round(elapsed * 1000, 1), "ip": client_ip(request)}})


router = APIRouter()


@router.get("/api/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    token = settings.metrics_token
    if not token:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)
    _refresh_queue_gauges()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _refresh_queue_gauges() -> None:
    # Si el worker se detiene, esta antiguedad crece y dispara la alerta; si la base falla, no se rompe el endpoint.
    from app.core.db import system_session, utcnow
    from app.modules.documents.models import Document

    try:
        with system_session() as db:
            count, oldest = db.execute(
                select(func.count(), func.min(Document.updated_at)).where(
                    Document.status.in_(("uploaded", "processing")))).one()
            failed = db.scalar(select(func.count()).select_from(Document).where(Document.status == "failed"))
    except Exception:
        return
    DOCS_PENDING.set(count)
    DOCS_FAILED.set(failed)
    DOCS_OLDEST_PENDING.set((utcnow() - oldest).total_seconds() if oldest else 0)
