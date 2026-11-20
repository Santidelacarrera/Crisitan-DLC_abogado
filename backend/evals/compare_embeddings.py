"""Compara modelos de embeddings locales sobre el corpus de evaluacion, sin base de datos.

    python -m evals.compare_embeddings [modelo ...]

Por cada modelo: aciertos top-1/top-3 en preguntas con el vocabulario del documento y en parafrasis, y si existe un umbral que
separe la peor respuesta correcta de la mejor coincidencia de una pregunta sin evidencia ("margen" > 0 = separable).
"""
import sys
import time

from fastembed import TextEmbedding

from evals.corpus import DOCUMENTS
from evals.questions import RETRIEVAL, RETRIEVAL_HARD, RETRIEVAL_NO_EVIDENCE

DEFAULT_MODELS = [
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
    "intfloat/multilingual-e5-large",
]
# e5 se entreno con prefijos: sin ellos rinde peor.
PREFIXES = {"intfloat/multilingual-e5-large": ("query: ", "passage: ")}


def _cos(a, b) -> float:
    return float(sum(x * y for x, y in zip(a, b)) / ((sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5)))


def evaluate(model_name: str, cache_dir: str | None = None) -> dict:
    query_prefix, passage_prefix = PREFIXES.get(model_name, ("", ""))
    model = TextEmbedding(model_name, cache_dir=cache_dir)
    passages = [(key, text) for key, (_, pages) in DOCUMENTS.items() for text in pages]
    started = time.perf_counter()
    vectors = list(model.embed([passage_prefix + t for _, t in passages]))

    def ranking(query: str) -> list[tuple[str, float]]:
        q = next(iter(model.embed([query_prefix + query])))
        best: dict[str, float] = {}
        for (key, _), v in zip(passages, vectors):
            best[key] = max(best.get(key, -1.0), _cos(q, v))
        return sorted(best.items(), key=lambda kv: kv[1], reverse=True)

    def score(questions):
        ranks, correct_sims = [], []
        for query, acceptable in questions:
            ranked = ranking(query)
            position = next((i for i, (k, _) in enumerate(ranked, 1) if k in acceptable), None)
            ranks.append(position)
            correct_sims.append(next(s for k, s in ranked if k in acceptable))
        return ranks, correct_sims

    main, main_sims = score(RETRIEVAL)
    hard, hard_sims = score(RETRIEVAL_HARD)
    noise = max(ranking(q)[0][1] for q in RETRIEVAL_NO_EVIDENCE)
    return {
        "model": model_name,
        "main_top1": sum(r == 1 for r in main), "main_top3": sum(bool(r) and r <= 3 for r in main), "main_n": len(main),
        "hard_top1": sum(r == 1 for r in hard), "hard_top3": sum(bool(r) and r <= 3 for r in hard), "hard_n": len(hard),
        "worst_correct": round(min(main_sims + hard_sims), 3), "best_no_evidence": round(noise, 3),
        "margin": round(min(main_sims + hard_sims) - noise, 3), "seconds": round(time.perf_counter() - started, 1),
    }


if __name__ == "__main__":
    for name in sys.argv[1:] or DEFAULT_MODELS:
        print(evaluate(name, cache_dir=".models"), flush=True)
