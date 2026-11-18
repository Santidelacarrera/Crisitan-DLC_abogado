import logging
import threading
from collections.abc import Sequence

from app.core.config import settings

log = logging.getLogger("orbit.embeddings")
DIMENSIONS = 384  # paraphrase-multilingual-MiniLM-L12-v2; cambiar de modelo con otra dimension exige una migracion.

_model = None
_lock = threading.Lock()


def enabled() -> bool:
    return settings.embeddings_enabled


def _load():
    global _model
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding  # dependencia opcional: pip install ".[embeddings]"

            _model = TextEmbedding(settings.embeddings_model, cache_dir=settings.embeddings_cache_dir or None)
    return _model


def embed(texts: Sequence[str]) -> list[list[float]]:
    """Vectores del texto con un modelo local: ningun texto sale del servidor."""
    return [vector.tolist() for vector in _load().embed(list(texts))]


def warm_up() -> None:
    """Carga el modelo en segundo plano al arrancar para que la primera busqueda no espere decenas de segundos."""
    def run() -> None:
        try:
            embed(["calentamiento"])
            log.info("embeddings_model_ready")
        except Exception:
            log.exception("embeddings_model_failed")

    threading.Thread(target=run, daemon=True).start()
