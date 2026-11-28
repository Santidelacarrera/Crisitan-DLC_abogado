from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.core.db import system_session
from app.main import app
from app.modules.calendar.service import generate_reminders
from tests.conftest import PASSWORD, bootstrap, login
from tests.test_documents import RESOLUCION, make_pdf, new_case, upload


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


@pytest.fixture
def secretary(lawyer):
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    return sec


def iso(days=0, hours=0):
    return (datetime.now(timezone.utc) + timedelta(days=days, hours=hours)).isoformat()


def test_event_crud_and_range_filter(lawyer):
    lawyer.post("/api/v1/events", json={"kind": "reunion", "title": "Reunion cliente", "starts_at": iso(1)})
    lawyer.post("/api/v1/events", json={"kind": "reunion", "title": "Lejana", "starts_at": iso(40)})
    near = lawyer.get("/api/v1/events", params={"start": iso(), "end": iso(7)}).json()
    assert [e["title"] for e in near] == ["Reunion cliente"]
    assert lawyer.delete(f"/api/v1/events/{near[0]['id']}").status_code == 204
    assert lawyer.get("/api/v1/events").json()[0]["title"] == "Lejana"


def test_secretary_deadline_needs_lawyer_confirmation(lawyer, secretary):
    r = secretary.post("/api/v1/events", json={"kind": "vencimiento", "title": "Plazo contestacion", "starts_at": iso(5)})
    assert r.json()["status"] == "suggested"
    assert lawyer.get("/api/v1/events").json() == []
    assert secretary.post(f"/api/v1/events/{r.json()['id']}/confirm").status_code == 403
    assert lawyer.post(f"/api/v1/events/{r.json()['id']}/confirm").json()["status"] == "confirmed"
    assert len(lawyer.get("/api/v1/events").json()) == 1


def test_events_from_document_only_use_confirmed_dates(lawyer):
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    assert lawyer.post(f"/api/v1/documents/{doc_id}/suggest-events").json() == []
    ext = next(e for e in lawyer.get(f"/api/v1/documents/{doc_id}").json()["extractions"] if e["field"] == "fecha_audiencia")
    lawyer.post(f"/api/v1/documents/{doc_id}/extractions/{ext['id']}/confirm")
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    created = lawyer.post(f"/api/v1/documents/{doc_id}/suggest-events").json()
    assert len(created) == 1 and created[0]["status"] == "suggested" and created[0]["case_id"] == case_id
    starts = datetime.fromisoformat(created[0]["starts_at"]).astimezone(ZoneInfo("America/Santiago"))
    assert (starts.hour, starts.minute) == (0, 0) and starts.date().isoformat() == ext["value"]
    assert lawyer.post(f"/api/v1/documents/{doc_id}/suggest-events").json() == []


def test_restricted_case_events_hidden(lawyer, secretary):
    case_id = new_case(lawyer, is_restricted=True)
    lawyer.post("/api/v1/events", json={"kind": "audiencia", "title": "Audiencia reservada", "starts_at": iso(2), "case_id": case_id})
    assert secretary.get("/api/v1/events").json() == []
    assert secretary.post("/api/v1/events", json={"kind": "reunion", "title": "Intruso", "starts_at": iso(1), "case_id": case_id}).status_code == 404


def test_reminders_are_idempotent(lawyer):
    lawyer.post("/api/v1/events", json={"kind": "audiencia", "title": "Audiencia manana", "starts_at": iso(hours=2), "remind_minutes_before": 180})
    lawyer.post("/api/v1/events", json={"kind": "audiencia", "title": "Audiencia lejana", "starts_at": iso(10), "remind_minutes_before": 60})
    lawyer.post("/api/v1/tasks", json={"title": "Tarea atrasada", "due_at": iso(-1)})
    with system_session() as db:
        assert generate_reminders(db) == 2
        assert generate_reminders(db) == 0
    kinds = sorted(n["kind"] for n in lawyer.get("/api/v1/notifications").json())
    assert kinds == ["event_reminder", "task_overdue"]


def test_tasks_and_dashboard_use_real_data(lawyer):
    lawyer.post("/api/v1/tasks", json={"title": "Preparar escrito"})
    t = lawyer.post("/api/v1/tasks", json={"title": "Revisar poder"}).json()
    lawyer.post(f"/api/v1/tasks/{t['id']}/complete")
    lawyer.post("/api/v1/events", json={"kind": "audiencia", "title": "Audiencia", "starts_at": iso(2)})
    d = lawyer.get("/api/v1/dashboard").json()
    assert d["pending_tasks"] == 1 and d["upcoming_hearings_7d"] == 1 and d["upcoming_deadlines_7d"] == 0


def test_datetimes_without_timezone_are_rejected(lawyer):
    # Sin zona, "10:00" seria ambiguo (Chile o UTC): la API exige el desfase en vez de adivinar.
    r = lawyer.post("/api/v1/events", json={"kind": "reunion", "title": "Sin zona", "starts_at": "2026-12-01T10:00:00"})
    assert r.status_code == 422
    assert lawyer.get("/api/v1/events?start=2026-12-01T00:00:00").status_code == 422
    assert lawyer.post("/api/v1/tasks", json={"title": "Sin zona", "due_at": "2026-12-01T10:00:00"}).status_code == 422
