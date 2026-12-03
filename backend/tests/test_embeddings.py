"""Embeddings y busqueda hibrida.

La mecanica (almacenamiento, permisos, orden, fallos) se prueba con un embebedor determinista que no descarga nada.
La calidad real se mide con el modelo local solo si EMBEDDINGS_TESTS=1 (la primera vez descarga ~1 GB a backend/.models):
    EMBEDDINGS_TESTS=1 pytest tests/test_embeddings.py -s
"""
import hashlib
import math
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.db import system_session
from app.main import app
from app.modules.documents import embeddings
from app.modules.documents.models import Document, DocumentChunk
from app.modules.documents.service import embed_pending
from evals.corpus import CASES, DOCUMENTS
from evals.questions import RETRIEVAL, RETRIEVAL_HARD, RETRIEVAL_NO_EVIDENCE
from tests.conftest import PASSWORD, bootstrap, limit_secretary_to_case_access, login
from tests.test_documents import make_pdf, new_case, upload


def fake_embed(texts):
    """Bolsa de palabras: solo capta palabras compartidas, no significado."""
    vectors = []
    for text in texts:
        vector = [0.0] * embeddings.DIMENSIONS
        for word in re.findall(r"\w{3,}", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % embeddings.DIMENSIONS] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        vectors.append([v / norm for v in vector])
    return vectors


@pytest.fixture
def fake_embeddings(monkeypatch):
    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(settings, "semantic_min_similarity", 0.1)
    monkeypatch.setattr(embeddings, "embed", fake_embed)


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def approve(c, case_id, text):
    doc_id = upload(c, make_pdf([text])).json()["id"]
    assert c.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id}).status_code == 200
    return doc_id


def search(c, q):
    return c.get("/api/v1/search", params={"q": q}).json()


def test_embeddings_are_stored_when_a_document_is_processed(lawyer, fake_embeddings):
    upload(lawyer, make_pdf(["Se ordena restituir el inmueble arrendado y pagar las rentas adeudadas."]))
    with system_session() as db:
        chunk = db.query(DocumentChunk).one()
        assert chunk.embedding is not None and len(chunk.embedding) == embeddings.DIMENSIONS


def test_search_is_unchanged_when_embeddings_are_disabled(lawyer):
    case_id = new_case(lawyer)
    approve(lawyer, case_id, "Se ordena restituir el inmueble arrendado.")
    hits = search(lawyer, "inmueble")
    assert hits and "match" not in hits[0]
    with system_session() as db:
        assert db.query(DocumentChunk).one().embedding is None


def test_text_matches_come_first_and_semantic_extras_are_labeled_and_approximate(lawyer, fake_embeddings):
    case_id = new_case(lawyer)
    exact = approve(lawyer, case_id, "Se ordena restituir el inmueble arrendado y pagar las rentas adeudadas.")
    related = approve(lawyer, case_id, "Escrito sobre el inmueble ubicado en la comuna de Providencia.")
    hits = search(lawyer, "restituir inmueble rentas")
    assert hits[0]["document_id"] == exact and hits[0]["match"] == "texto"
    extra = next(h for h in hits if h["document_id"] == related)
    assert extra["match"] == "semantica" and 0.1 <= extra["similarity"] <= 1 and "similarity" not in hits[0]
    assert [h["document_id"] for h in hits].count(exact) == 1


def test_a_document_found_by_text_is_not_repeated_as_semantic(lawyer, fake_embeddings):
    case_id = new_case(lawyer)
    doc_id = approve(lawyer, case_id, "Demanda de cobro de pesos por un pagare vencido.")
    assert [h["document_id"] for h in search(lawyer, "pagare vencido")] == [doc_id]


def test_semantic_results_respect_status_organization_and_restricted_cases(lawyer, fake_embeddings, monkeypatch):
    limit_secretary_to_case_access()
    monkeypatch.setattr(settings, "allow_org_signup", True)
    open_case = new_case(lawyer)
    secret_case = new_case(lawyer, is_restricted=True)
    pending = upload(lawyer, make_pdf(["Escrito pendiente sobre el inmueble sin aprobar."])).json()["id"]
    visible = approve(lawyer, open_case, "Informe sobre el inmueble arrendado por la demandada.")
    hidden = approve(lawyer, secret_case, "Acuerdo reservado sobre el inmueble de la familia.")

    lawyer.post("/api/v1/users", json={"email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    secretary = TestClient(app)
    login(secretary, "s@a.cl")
    ids_for_lawyer = {h["document_id"] for h in search(lawyer, "inmueble criptomonedas")}
    ids_for_secretary = {h["document_id"] for h in search(secretary, "inmueble criptomonedas")}
    assert visible in ids_for_lawyer and hidden in ids_for_lawyer and pending not in ids_for_lawyer
    assert visible in ids_for_secretary and hidden not in ids_for_secretary

    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    assert search(other, "inmueble criptomonedas") == []


def test_a_model_failure_does_not_lose_documents_or_break_search(lawyer, fake_embeddings, monkeypatch):
    def broken(texts):
        raise RuntimeError("modelo no disponible")

    monkeypatch.setattr(embeddings, "embed", broken)
    case_id = new_case(lawyer)
    doc_id = approve(lawyer, case_id, "Se ordena restituir el inmueble arrendado.")
    with system_session() as db:
        assert db.query(DocumentChunk).one().embedding is None
    hits = search(lawyer, "inmueble")
    assert [h["document_id"] for h in hits] == [doc_id] and hits[0]["match"] == "texto"


def test_worker_backfills_vectors_for_documents_processed_before_enabling(lawyer, monkeypatch):
    case_id = new_case(lawyer)
    approve(lawyer, case_id, "Se ordena restituir el inmueble arrendado.")
    approve(lawyer, case_id, "Demanda de divorcio por cese de convivencia prolongado.")
    assert embed_pending() == 0
    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(embeddings, "embed", fake_embed)
    assert embed_pending() == 2 and embed_pending() == 0
    with system_session() as db:
        assert db.query(DocumentChunk).filter(DocumentChunk.embedding.is_(None)).count() == 0


def test_assistant_marks_semantic_matches_as_approximate(lawyer, fake_embeddings):
    case_id = new_case(lawyer)
    # "del" es palabra vacia para la busqueda textual pero cuenta para el embebedor de prueba: el resultado es solo semantico.
    approve(lawyer, case_id, "Escrito del inmueble ubicado en la comuna de Providencia.")
    reply = lawyer.post("/api/v1/assistant/chat", json={"message": "busca del criptomonedas"}).json()
    assert "aproximado por significado" in reply["answer"]


def test_enabling_embeddings_without_the_dependency_fails_at_startup(monkeypatch):
    import builtins

    from app.core.config import Settings

    real_import = builtins.__import__

    def no_fastembed(name, *args, **kwargs):
        if name == "fastembed":
            raise ImportError("sin fastembed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_fastembed)
    with pytest.raises(Exception, match="EMBEDDINGS_ENABLED"):
        Settings(secret_key="x" * 40, file_key="MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=", embeddings_enabled=True)


REAL = os.environ.get("EMBEDDINGS_TESTS") == "1"
MODELS = str(Path(__file__).resolve().parents[1] / ".models")


def _measure_corpus(client):
    bootstrap(client)
    login(client)
    client_id = client.post("/api/v1/clients", json={"name": "Cliente ficticio"}).json()["id"]
    cases = {n: client.post("/api/v1/cases", json={"name": f"Caso {n}", "client_id": client_id, "is_restricted": r}).json()["id"]
             for n, r in CASES.items()}
    docs = {}
    for key, (case, pages) in DOCUMENTS.items():
        doc_id = upload(client, make_pdf(pages), f"{key}.pdf").json()["id"]
        client.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": cases[case]})
        docs[key] = doc_id

    def found(questions):
        results = []
        for query, acceptable in questions:
            hits = search(client, query)
            ranks = [i for i, h in enumerate(hits, 1) if h["document_id"] in {docs[k] for k in acceptable}]
            results.append((query, ranks[0] if ranks else None, hits))
        return results

    return found(RETRIEVAL), found(RETRIEVAL_HARD), {q: search(client, q) for q in RETRIEVAL_NO_EVIDENCE}


@pytest.mark.skipif(not REAL, reason="Define EMBEDDINGS_TESTS=1 (descarga ~1 GB la primera vez)")
def test_real_model_quality_on_the_evaluation_corpus(client, monkeypatch, capsys):
    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(settings, "embeddings_cache_dir", MODELS)
    main, hard, no_evidence = _measure_corpus(client)
    with capsys.disabled():
        print(f"\n[embeddings reales] umbral={settings.semantic_min_similarity}")
        print(f"  vocabulario del documento: top-3 {sum(1 for _, r, _ in main if r and r <= 3)}/{len(main)}")
        print(f"  parafrasis: {sum(1 for _, r, _ in hard if r)}/{len(hard)} -> " + ", ".join(f"{q!r}:{r}" for q, r, _ in hard))
        for q, hits in no_evidence.items():
            print(f"  sin evidencia {q!r}: {len(hits)} resultados " + str([(h['match'], h.get('similarity')) for h in hits]))
    assert sum(1 for _, r, _ in main if r and r <= 3) / len(main) >= 0.9
    assert sum(1 for _, r, _ in hard if r) >= 2
    for hits in no_evidence.values():
        assert all(h["match"] == "semantica" for h in hits), "sin evidencia nunca debe haber coincidencias textuales"


@pytest.mark.skipif(os.environ.get("RERANKER_TESTS") != "1", reason="Define RERANKER_TESTS=1 (descarga ~1,1 GB la primera vez)")
def test_real_reranker_quality_on_the_evaluation_corpus(client, monkeypatch, capsys):
    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(settings, "reranker_enabled", True)
    monkeypatch.setattr(settings, "embeddings_cache_dir", MODELS)
    main, hard, no_evidence = _measure_corpus(client)
    top1 = sum(1 for _, r, _ in main if r == 1)
    with capsys.disabled():
        print(f"\n[reranker real] {settings.reranker_model} umbral={settings.reranker_min_score}")
        print(f"  vocabulario del documento: top-1 {top1}/{len(main)}, top-3 {sum(1 for _, r, _ in main if r and r <= 3)}/{len(main)}")
        for q, r, hits in main + hard:
            print(f"  {q!r}: puesto {r}, relevancias {[h['relevance'] for h in hits][:4]}")
        print(f"  parafrasis: {sum(1 for _, r, _ in hard if r)}/{len(hard)}")
        for q, hits in no_evidence.items():
            print(f"  sin evidencia {q!r}: {len(hits)} resultados " + str([h['relevance'] for h in hits]))
    assert sum(1 for _, r, _ in main if r and r <= 3) / len(main) >= 0.9
    assert sum(1 for _, r, _ in hard if r) >= 2


def fake_rerank(query, texts):
    """Cuenta palabras de la pregunta presentes en el fragmento: suficiente para probar el orden y el umbral."""
    words = set(re.findall(r"\w{4,}", query.lower()))
    return [float(len(words & set(re.findall(r"\w{4,}", t.lower())))) for t in texts]


def test_reranker_reorders_candidates_filters_by_floor_and_survives_failures(lawyer, fake_embeddings, monkeypatch):
    monkeypatch.setattr(settings, "reranker_enabled", True)
    monkeypatch.setattr(embeddings, "rerank_scores", fake_rerank)
    case_id = new_case(lawyer)
    weak = approve(lawyer, case_id, "Inmueble inmueble inmueble inmueble ubicado en la comuna de Providencia.")
    strong = approve(lawyer, case_id, "Se ordena restituir el inmueble arrendado y pagar las rentas adeudadas.")
    hits = search(lawyer, "inmueble restituir rentas")
    assert [h["document_id"] for h in hits][:2] == [strong, weak] and hits[0]["relevance"] > hits[1]["relevance"]
    assert all("_text" not in h for h in hits)

    monkeypatch.setattr(settings, "reranker_min_score", 2.0)
    assert [h["document_id"] for h in search(lawyer, "inmueble restituir rentas")] == [strong]

    def broken(query, texts):
        raise RuntimeError("modelo no disponible")

    monkeypatch.setattr(embeddings, "rerank_scores", broken)
    assert {h["document_id"] for h in search(lawyer, "inmueble")} == {weak, strong}


def test_assistant_search_is_reranked_and_hides_internal_text(lawyer, fake_embeddings, monkeypatch):
    from app.core.db import system_session as session
    from app.modules.assistant.tools import run_tool
    from app.modules.identity.models import User

    monkeypatch.setattr(settings, "reranker_enabled", True)
    monkeypatch.setattr(embeddings, "rerank_scores", fake_rerank)
    case_id = new_case(lawyer)
    approve(lawyer, case_id, "Inmueble ubicado en la comuna de Providencia.")
    strong = approve(lawyer, case_id, "Se ordena restituir el inmueble arrendado y pagar las rentas adeudadas.")
    with session() as db:
        user = db.query(User).first()
        result = run_tool(db, user, "search_documents", {"query": "restituir inmueble rentas"})
    assert result["hits"][0]["document_id"] == strong and "relevance" in result["hits"][0]
    assert all("_text" not in h for h in result["hits"])


@pytest.mark.skipif(not REAL, reason="Define EMBEDDINGS_TESTS=1 (descarga ~1 GB la primera vez)")
def test_real_model_quality_of_the_assistant_search(client, monkeypatch, capsys):
    """La busqueda que usa el asistente (fusion por rangos), medida igual que la de la API."""
    from app.core.db import system_session as session
    from app.modules.assistant.tools import run_tool
    from app.modules.identity.models import User

    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(settings, "embeddings_cache_dir", MODELS)
    _measure_corpus(client)
    with session() as db:
        user = db.query(User).first()
        docs = {d.filename.removesuffix(".pdf"): d.id for d in db.query(Document)}

        def ranks(questions):
            out = []
            for query, acceptable in questions:
                hits = run_tool(db, user, "search_documents", {"query": query})["hits"]
                ids = list(dict.fromkeys(h["document_id"] for h in hits))
                out.append(next((i for i, d in enumerate(ids, 1) if d in {docs[k] for k in acceptable}), None))
            return out

        main, hard = ranks(RETRIEVAL), ranks(RETRIEVAL_HARD)
        noise = {q: len(run_tool(db, user, "search_documents", {"query": q})["hits"]) for q in RETRIEVAL_NO_EVIDENCE}
    with capsys.disabled():
        print(f"\n[asistente] principal top-1 {main.count(1)}/{len(main)}, top-3 {sum(1 for r in main if r and r <= 3)}/{len(main)}; "
              f"parafrasis top-1 {hard.count(1)}/{len(hard)}, top-3 {sum(1 for r in hard if r and r <= 3)}/{len(hard)}; sin evidencia {noise}")
    assert sum(1 for r in main if r and r <= 3) / len(main) >= 0.9
