import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError

from app.core import observability
from app.modules.documents import embeddings

from app.modules.assistant.router import router as assistant_router
from app.modules.whatsapp.router import router as whatsapp_router
from app.modules.calendar.router import router as calendar_router
from app.modules.cases.router import router as cases_router
from app.modules.clients.router import router as clients_router
from app.modules.documents.router import router as documents_router
from app.modules.judicial.router import router as judicial_router
from app.modules.identity.router import router as identity_router
from app.modules.reconciliation.router import router as reconciliation_router

observability.configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if embeddings.enabled():
        embeddings.warm_up()
    yield


app = FastAPI(title="ORBIT LEGAL", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.add_middleware(observability.ObservabilityMiddleware)
app.include_router(observability.router)


@app.exception_handler(DataError)
def invalid_value(request: Request, exc: DataError) -> JSONResponse:
    # PostgreSQL rechaza el dato (id fuera de rango, limite negativo, byte NUL): es un error del cliente, no del servidor.
    # Se registra con traza por si alguna vez lo origina el propio codigo.
    logging.getLogger("orbit.api").warning("invalid_value route=%s", request.url.path, exc_info=exc)
    return JSONResponse({"detail": "invalid_value"}, status_code=422)


app.include_router(identity_router, prefix=observability.API_PREFIX)
app.include_router(clients_router, prefix="/api/v1")
app.include_router(cases_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(calendar_router, prefix="/api/v1")
app.include_router(judicial_router, prefix="/api/v1")
app.include_router(assistant_router, prefix="/api/v1")
app.include_router(whatsapp_router, prefix="/api/v1")
app.include_router(reconciliation_router, prefix="/api/v1")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
