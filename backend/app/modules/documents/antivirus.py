import socket
import struct

from app.core.config import settings

CHUNK = 64 * 1024
TIMEOUT_SECONDS = 30


class ScannerUnavailable(Exception):
    pass


def enabled() -> bool:
    return bool(settings.clamav_host)


def scan(data: bytes) -> str | None:
    """Envia el contenido a clamd (protocolo INSTREAM). Devuelve el nombre de la firma si esta infectado, None si esta limpio.

    Con ClamAV configurado, un escaner caido es un error (la carga se rechaza), no una carga sin revisar.
    """
    try:
        with socket.create_connection((settings.clamav_host, settings.clamav_port), timeout=TIMEOUT_SECONDS) as conn:
            conn.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), CHUNK):
                chunk = data[start:start + CHUNK]
                conn.sendall(struct.pack("!I", len(chunk)) + chunk)
            conn.sendall(struct.pack("!I", 0))
            reply = b""
            while not reply.endswith(b"\0") and (part := conn.recv(4096)):
                reply += part
    except OSError as exc:
        raise ScannerUnavailable(type(exc).__name__) from exc

    text = reply.rstrip(b"\0").decode("utf-8", errors="replace").strip()
    if text.endswith("OK"):
        return None
    if text.endswith("FOUND"):
        return text.removeprefix("stream:").removesuffix("FOUND").strip() or "desconocida"
    raise ScannerUnavailable(f"respuesta inesperada: {text[:80]}")
