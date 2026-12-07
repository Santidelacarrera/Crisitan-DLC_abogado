import httpx

from app.core.config import settings

# Limite de Meta para el cuerpo de un mensaje de texto.
MAX_TEXT = 4096


class WhatsAppError(Exception):
    pass


class WhatsAppClient:
    """Envio por la Cloud API oficial de Meta. Las pasarelas no oficiales quedan descartadas (docs/ASISTENTE_WHATSAPP_VOZ.md)."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            base_url=settings.whatsapp_api_base, timeout=20, transport=transport,
            headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
        )

    def send_text(self, to: str, body: str) -> list[str]:
        ids = []
        for part in split_text(body):
            response = self._http.post(f"/{settings.whatsapp_phone_number_id}/messages", json={
                "messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
                "type": "text", "text": {"preview_url": False, "body": part},
            })
            if response.status_code >= 400:
                # El cuerpo de error de Meta no incluye el mensaje enviado; el codigo basta para diagnosticar.
                raise WhatsAppError(f"http_{response.status_code}")
            ids += [m["id"] for m in response.json().get("messages", [])]
        return ids


def split_text(body: str, limit: int = MAX_TEXT) -> list[str]:
    parts: list[str] = []
    while len(body) > limit:
        cut = body.rfind("\n", 0, limit)
        cut = cut if cut > limit // 2 else limit
        parts.append(body[:cut])
        body = body[cut:].lstrip("\n")
    return parts + [body] if body else parts


def get_client() -> WhatsAppClient | None:
    return WhatsAppClient() if settings.whatsapp_enabled else None
