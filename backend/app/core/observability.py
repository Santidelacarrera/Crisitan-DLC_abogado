import hmac
import json
import logging
import re
import time
import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.net import client_ip

REQUESTS = Counter("orbit_http_requests_total", "Peticiones HTTP", ["method", "route", "status"])
LATENCY = Histogram("orbit_http_request_seconds", "Latencia HTTP", ["route"])
DOCS_PENDING = Gauge("orbit_documents_pending", "Documentos esperando procesamiento")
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


async def observe(request: Request, call_next):
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        elapsed = time.perf_counter() - started
        route = _route_template(request)
        REQUESTS.labels(request.method, route, str(status_code)).inc()
        LATENCY.labels(route).observe(elapsed)
        # Solo la ruta, nunca la query string ni cuerpos: pueden contener datos de expedientes o tokens.
        access_log.info("request", extra={"fields": {
            "request_id": request_id, "method": request.method, "route": route, "path": request.url.path,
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
    except Exception:
        return
    DOCS_PENDING.set(count)
    DOCS_OLDEST_PENDING.set((utcnow() - oldest).total_seconds() if oldest else 0)
