"""Evaluacion automatica de la recuperacion y del enrutador del asistente.

Mide, con un corpus ficticio, lo que el sistema hace hoy (busqueda textual + reglas). Los umbrales fijan un
piso para detectar regresiones; las preguntas "dificiles" documentan lo que NO resuelve. Ejecuta con
`pytest tests/test_evals.py -s` para ver el informe.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.assistant.planner import plan
from evals.corpus import CASES, DOCUMENTS
from evals.questions import RETRIEVAL, RETRIEVAL_HARD, RETRIEVAL_NO_EVIDENCE, ROUTING, ROUTING_HARD
from tests.conftest import PASSWORD, bootstrap, limit_secretary_to_case_access, login
from tests.test_documents import make_pdf, upload

MIN_RECALL_AT_3 = 0.9
MIN_MRR = 0.85
MIN_ROUTING_ACCURACY = 0.9


@pytest.fixture
def corpus(client):
    bootstrap(client)
    login(client)
    client_id = client.post("/api/v1/clients", json={"name": "Cliente ficticio"}).json()["id"]
    case_ids = {
        name: client.post("/api/v1/cases", json={"name": f"Caso {name}", "client_id": client_id,
                                                  "is_restricted": restricted}).json()["id"]
        for name, restricted in CASES.items()
    }
    doc_ids = {}
    for key, (case, pages) in DOCUMENTS.items():
        doc_id = upload(client, make_pdf(pages), f"{key}.pdf").json()["id"]
        assert client.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_ids[case]}).status_code == 200
        doc_ids[key] = doc_id
    return client, doc_ids


def rank_of(hits: list[dict], acceptable_ids: set[int]) -> int | None:
    seen: list[int] = []
    for h in hits:
        if h["document_id"] not in seen:
            seen.append(h["document_id"])
    for position, doc_id in enumerate(seen, start=1):
        if doc_id in acceptable_ids:
            return position
    return None


def evaluate(client, doc_ids, questions):
    results = []
    for query, acceptable in questions:
        hits = client.get("/api/v1/search", params={"q": query, "limit": 10}).json()
        results.append((query, rank_of(hits, {doc_ids[k] for k in acceptable})))
    return results


def test_retrieval_quality_and_known_limits(corpus, capsys):
    client, doc_ids = corpus
    main = evaluate(client, doc_ids, RETRIEVAL)
    hard = evaluate(client, doc_ids, RETRIEVAL_HARD)

    recall_at_1 = sum(1 for _, r in main if r == 1) / len(main)
    recall_at_3 = sum(1 for _, r in main if r is not None and r <= 3) / len(main)
    mrr = sum(1 / r for _, r in main if r) / len(main)
    hard_found = sum(1 for _, r in hard if r is not None)

    with capsys.disabled():
        print(f"\n[retrieval] preguntas={len(main)} recall@1={recall_at_1:.2f} recall@3={recall_at_3:.2f} MRR={mrr:.2f}")
        print(f"[retrieval] parafrasis/sinonimos resueltos: {hard_found}/{len(hard)} (brecha que cubririan los embeddings)")
        for query, r in main:
            if r != 1:
                print(f"  fallo/baja posicion: {query!r} -> {r}")

    assert recall_at_3 >= MIN_RECALL_AT_3 and mrr >= MIN_MRR
    for query in RETRIEVAL_NO_EVIDENCE:
        assert client.get("/api/v1/search", params={"q": query}).json() == [], query
    # Si la busqueda textual empezara a resolver estas, hay que promoverlas a RETRIEVAL para que cuenten.
    assert hard_found <= 1, "las preguntas dificiles ya se resuelven: muevelas a RETRIEVAL"


def test_search_never_returns_restricted_documents_to_unauthorized_users(corpus):
    limit_secretary_to_case_access()
    lawyer, doc_ids = corpus
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    secretary = TestClient(app)
    login(secretary, "s@a.cl")
    query = {"q": "transaccion extrajudicial confidencial"}
    assert [h["document_id"] for h in lawyer.get("/api/v1/search", params=query).json()] == [doc_ids["transaccion_reservada"]]
    assert secretary.get("/api/v1/search", params=query).json() == []
    visible = secretary.get("/api/v1/search", params={"q": "pagare"}).json()
    assert visible and visible[0]["document_id"] == doc_ids["demanda_cobro"]


def test_every_hit_cites_a_page_and_answers_say_when_there_is_no_evidence(corpus):
    client, doc_ids = corpus
    hits = client.get("/api/v1/search", params={"q": "audiencia de conciliacion"}).json()
    assert hits[0]["document_id"] == doc_ids["resolucion_conciliacion"] and hits[0]["page"] == 2
    reply = client.post("/api/v1/assistant/chat", json={"message": "busca criptomonedas blockchain"}).json()
    assert "No encontre evidencia" in reply["answer"] and reply["sources"] == []


def test_routing_accuracy_and_known_limits(capsys):
    def outcome(question):
        chosen = plan(question)
        return chosen.tool if chosen else None

    correct = [(q, t) for q, t in ROUTING if outcome(q) == t]
    hard_correct = [(q, t) for q, t in ROUTING_HARD if outcome(q) == t]
    accuracy = len(correct) / len(ROUTING)
    with capsys.disabled():
        print(f"\n[routing] precision={accuracy:.2f} ({len(correct)}/{len(ROUTING)}); "
              f"formulaciones naturales resueltas: {len(hard_correct)}/{len(ROUTING_HARD)} (las cubre understand.py o el modo LLM)")
        for q, t in ROUTING:
            if outcome(q) != t:
                print(f"  fallo: {q!r} -> {outcome(q)} (esperada {t})")
    assert accuracy >= MIN_ROUTING_ACCURACY
    assert len(hard_correct) <= 1, "las reglas fijas ya resuelven estas: muevelas a ROUTING"
    assert plan("hazme un cafe") is None


def test_analysis_bank_documents_survive_pdf_extraction_intact():
    """Si el PDF de prueba recorta texto, el banco mide contra datos que el modelo nunca vio."""
    import pymupdf

    from evals.analysis_bank import DOCUMENTS as BANK
    from tests.test_documents import make_pdf

    for _, filename, pages, _ in BANK:
        with pymupdf.open(stream=make_pdf(pages), filetype="pdf") as pdf:
            extracted = [p.get_text() for p in pdf]
        assert [" ".join(t.split()) for t in extracted] == [" ".join(t.split()) for t in pages], filename
