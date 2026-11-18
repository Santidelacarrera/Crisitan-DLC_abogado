from fastapi import FastAPI, Request

from app.core import observability

from app.modules.assistant.router import router as assistant_router
from app.modules.calendar.router import router as calendar_router
from app.modules.cases.router import router as cases_router
from app.modules.clients.router import router as clients_router
from app.modules.documents.router import router as documents_router
from app.modules.judicial.router import router as judicial_router
from app.modules.identity.router import router as identity_router

observability.configure_logging()
app = FastAPI(title="ORBIT LEGAL", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.middleware("http")(observability.observe)
app.include_router(observability.router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(identity_router, prefix=observability.API_PREFIX)
app.include_router(clients_router, prefix="/api/v1")
app.include_router(cases_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(calendar_router, prefix="/api/v1")
app.include_router(judicial_router, prefix="/api/v1")
app.include_router(assistant_router, prefix="/api/v1")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
