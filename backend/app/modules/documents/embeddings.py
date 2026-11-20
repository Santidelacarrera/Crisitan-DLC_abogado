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


_reranker = None


def rerank_enabled() -> bool:
    return settings.reranker_enabled


def _load_reranker():
    global _reranker
    with _lock:
        if _reranker is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            _reranker = TextCrossEncoder(settings.reranker_model, cache_dir=settings.embeddings_cache_dir or None)
    return _reranker


def rerank_scores(query: str, texts: Sequence[str]) -> list[float]:
    """Relevancia pregunta-fragmento con un cross-encoder local: lee ambos textos juntos, a diferencia del vector."""
    return [float(s) for s in _load_reranker().rerank(query, list(texts))]


def rerank_hits(query: str, hits: list[dict], text_key: str = "_text") -> list[dict] | None:
    """Reordena candidatos (textuales y semanticos) por relevancia; con RERANKER_MIN_SCORE descarta los que no lo superan.
    Devuelve None si el modelo falla: quien llama conserva su orden original."""
    if not hits:
        return hits
    try:
        scores = rerank_scores(query, [h[text_key] for h in hits])
    except Exception:
        log.exception("reranker_failed")
        return None
    for hit, score in zip(hits, scores):
        hit["relevance"] = round(score, 3)
    floor = settings.reranker_min_score
    kept = hits if floor is None else [h for h in hits if h["relevance"] >= floor]
    return sorted(kept, key=lambda h: h["relevance"], reverse=True)
