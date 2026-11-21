from urllib.parse import urlparse

import httpx
from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.assistant import guard
from app.modules.cases.models import LegalCase
from app.modules.clients.models import Client, Counterparty

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
TIMEOUT_SECONDS = 10


class PublicSearchRefused(Exception):
    pass


def enabled() -> bool:
    return settings.public_search_enabled and bool(settings.public_search_api_key)


def check_query(db: Session, query: str) -> None:
    """La consulta sale a un tercero: no puede llevar datos personales ni identificar a clientes, contrapartes o causas del estudio.
    Se compara contra los nombres completos registrados; un apellido suelto no se detecta."""
    if guard.Pseudonymizer().mask(query) != query:
        raise PublicSearchRefused("La consulta contiene RUT, correo o telefono: reformulala en terminos generales.")
    lowered = literal(query.lower())
    for column, label in ((Client.name, "cliente"), (Counterparty.name, "contraparte"), (LegalCase.name, "expediente"),
                          (LegalCase.caratula, "expediente")):
        if db.scalar(select(column).where(column.is_not(None), func.length(column) >= 5,
                                          lowered.contains(func.lower(column))).limit(1)):
            raise PublicSearchRefused(f"La consulta menciona un {label} del estudio: quita nombres y busca solo la norma o el "
                                      "criterio juridico.")
    roles = db.scalar(select(LegalCase.id).where(or_(*[lowered.contains(func.lower(c)) for c in (LegalCase.rol, LegalCase.rit,
                                                                                                    LegalCase.ruc)])).limit(1))
    if roles:
        raise PublicSearchRefused("La consulta contiene el rol/RIT/RUC de una causa del estudio: quitalo.")


def _allowed(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower()
    return next((d for d in settings.public_search_domains if host == d or host.endswith("." + d)), None)


def search(query: str, transport: httpx.BaseTransport | None = None) -> list[dict]:
    """Brave Search API restringida a fuentes juridicas publicas. Lo que vuelva de otro dominio se descarta."""
    sites = " OR ".join(f"site:{d}" for d in settings.public_search_domains)
    with httpx.Client(transport=transport, timeout=TIMEOUT_SECONDS) as http:
        response = http.get(BRAVE_URL, params={"q": f"{query} ({sites})", "count": 8, "country": "cl", "search_lang": "es"},
                            headers={"X-Subscription-Token": settings.public_search_api_key or "", "Accept": "application/json"})
        response.raise_for_status()
    results = []
    for item in response.json().get("web", {}).get("results", []):
        domain = _allowed(item.get("url", ""))
        if domain:
            results.append({"title": item.get("title", "")[:200], "url": item["url"], "domain": domain,
                            "snippet": item.get("description", "")[:500]})
    return results[:5]
