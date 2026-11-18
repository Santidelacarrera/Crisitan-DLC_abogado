from fastapi import Request

from app.core.config import settings


def client_ip(request: Request) -> str | None:
    """IP del cliente. Con TRUSTED_PROXY_HOPS=N se toma la N-esima entrada desde la derecha de X-Forwarded-For
    (la que agrego nuestro proxy de confianza); las entradas anteriores las controla el cliente y se ignoran."""
    hops = settings.trusted_proxy_hops
    if hops > 0:
        forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(forwarded) >= hops:
            return forwarded[-hops]
    return request.client.host if request.client else None
