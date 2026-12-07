import csv
import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import text

from app.main import app
from app.modules.reconciliation import engine, export, parsing
from app.modules.reconciliation.schemas import Flag, MatchStatus, PaidMark, SourceInfo
from tests.conftest import PASSWORD, admin_engine, bootstrap, login

# Mismos encabezados y orden que las planillas reales (GASTOS NOTIFICACIONES / Export de HDI).
N_HEADER = ["CIA", "CARPETA", "SINIESTRO", "JUZGADO", "ROL", "MONTO", "FECHA ENVIO", "PAGO"]
P_HEADER = ["NOMBRE", "RUT", "NUMERO SINIESTRO", "FECHA DE PAGO", "MONTO DEL CHEQUE", "MONTO AFECTO",
            "NUMERO DOCUMENTO", "DESCRIPT"]


def workbook_bytes(rows: list[list], sheet: str = "Sheet1") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row, start=1):
            cell = ws.cell(r, c, value)
            if isinstance(value, str) and value.startswith("="):
                cell.data_type = "s"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def notif(claim, amount, rol="C-1-2025", sent=date(2026, 1, 5), paid=None, folder="F1", court="1 Civil"):
    return ["ASEGURADORA FICTICIA", folder, claim, court, rol, amount, sent, paid]


def pay(claim, amount, doc="100", desc="REEMBOLSO", taxable=None):
    return ["Beneficiario Ficticio", "11.111.111-1", claim, date(2026, 2, 1), amount, taxable, doc, desc]


def n_file(*rows, header=None, sheet="Hoja1"):
    return workbook_bytes([header or N_HEADER, *rows], sheet)


def p_file(*rows, header=None, sheet="Export"):
    return workbook_bytes([header or P_HEADER, *rows], sheet)


def run(n: bytes, p: bytes, tolerance=Decimal(0)):
    pn, pp = parsing.parse_notifications(n), parsing.parse_payments(p)
    src = SourceInfo(filename="x.xlsx", sha256="0" * 64, sheet="s", header_row=1)
    return engine.reconcile(pn.rows, pp.rows, tolerance, pn.skipped + pp.skipped, src, src)


def by_claim(result):
    return {c.claim_id: c for c in result.claims}


def test_header_after_title_and_blank_rows_and_blank_rows_in_middle():
    rows = [["Reporte ficticio"], [], [None, None], N_HEADER, notif(1001, 1000), [None] * 8, notif(1002, 2000)]
    parsed = parsing.parse_notifications(workbook_bytes(rows, "Hoja1"))
    assert parsed.header_row == 4 and [r.claim_id for r in parsed.rows] == ["1001", "1002"]
    assert [r.row for r in parsed.rows] == [5, 7]
    assert parsed.skipped == []


@pytest.mark.parametrize("value", [95058096.0, "95058096.0", " 95058096 ", "0095058096", 95058096])
def test_claim_ids_match_across_files(value):
    result = run(n_file(notif(value, 1000)), p_file(pay("95058096", 1000)))
    assert [c.claim_id for c in result.claims] == ["95058096"]
    assert result.claims[0].status is MatchStatus.CONCILIADO


def test_non_numeric_claim_id_uppercased():
    assert parsing.normalize_claim_id(" ab-12 ") == "AB-12"
    assert parsing.normalize_claim_id("000") == "0"


@pytest.mark.parametrize("raw,expected", [
    ("$ 1.234.567", Decimal(1234567)), ("1.234,50", Decimal("1234.50")), ("(1.000)", Decimal(-1000)),
    ("-1.000", Decimal(-1000)), ("1,234,567", Decimal(1234567)), ("1,234.50", Decimal("1234.50")),
    ("CLP 5.000", Decimal(5000)), (2500, Decimal(2500)), (1234.5, Decimal("1234.5")), ("12,5", Decimal("12.5")),
    ("1.234", Decimal(1234)),
])
def test_amount_parsing(raw, expected):
    assert parsing.parse_amount(raw)[0] == expected


@pytest.mark.parametrize("raw", ["abc", "12abc", "1.2.3,4,5x", True, float("nan")])
def test_invalid_amounts_are_none_with_raw(raw):
    amount, original = parsing.parse_amount(raw)
    assert amount is None and original is not None


def test_empty_amount_is_not_invalid():
    assert parsing.parse_amount(None) == (None, None) and parsing.parse_amount("  ") == (None, None)


def test_invalid_amount_flags_claim_and_does_not_sum():
    result = run(n_file(notif(1, "no es monto"), notif(1, 500)), p_file(pay(1, 500)))
    claim = result.claims[0]
    assert Flag.MONTO_INVALIDO in claim.flags and claim.notifications_total == 500
    assert claim.status is MatchStatus.CONCILIADO


def test_date_parsing_variants():
    assert parsing.parse_date(datetime(2026, 3, 4, 10))[0] == date(2026, 3, 4)
    assert parsing.parse_date(45000)[0] == date(2023, 3, 15)
    assert parsing.parse_date("04-03-2026")[0] == date(2026, 3, 4)
    assert parsing.parse_date("04/03/2026")[0] == date(2026, 3, 4)
    assert parsing.parse_date("2026-03-04")[0] == date(2026, 3, 4)
    assert parsing.parse_date("31/02/2026") == (None, "31/02/2026")
    assert parsing.parse_date("pronto") == (None, "pronto")


def test_unparsed_date_keeps_raw_in_row():
    parsed = parsing.parse_notifications(n_file(notif(1, 100, sent="pronto")))
    assert parsed.rows[0].sent_on is None and parsed.rows[0].sent_on_raw == "pronto"


@pytest.mark.parametrize("raw,mark", [
    ("SI", PaidMark.SI), ("Sí", PaidMark.SI), (" si ", PaidMark.SI), ("OK", PaidMark.OK), (None, PaidMark.SIN_MARCA),
    ("", PaidMark.SIN_MARCA), ("SIN MARCA", PaidMark.SIN_MARCA), ("pendiente", PaidMark.OTRO),
])
def test_paid_marks(raw, mark):
    assert parsing.parse_paid_mark(raw)[0] is mark


def test_other_paid_mark_keeps_original():
    assert parsing.parse_paid_mark("Pendiente") == (PaidMark.OTRO, "Pendiente")


@pytest.mark.parametrize("raw,concept", [
    ("REMBOLSO  recupero", "REEMBOLSO RECUPERO"), ("Honorarios Recupero", "HONORARIO RECUPERO"),
    ("INDEMNIZACIÓN DEFENSA", "INDEMNIZACION DEFENSA"), ("Honorario defensa", "HONORARIO DEFENSA"),
    ("reembolso", "REEMBOLSO"), ("Compra de materiales", "COMPRA DE MATERIALES"), (None, parsing.NO_DESCRIPTION),
])
def test_concept_normalization(raw, concept):
    assert parsing.normalize_concept(raw) == concept


def test_concept_keeps_raw_description():
    row = parsing.parse_payments(p_file(pay(1, 100, desc="Honorarios  Recupero"))).rows[0]
    assert row.concept == "HONORARIO RECUPERO" and row.description_raw == "Honorarios  Recupero"


def test_all_four_statuses_and_ordering():
    n = n_file(notif(1, 1000), notif(2, 2000), notif(3, 500, paid="SI"), notif(4, 700))
    p = p_file(pay(1, 1000), pay(2, 1500), pay(5, 900))
    result = run(n, p)
    statuses = {c.claim_id: c.status for c in result.claims}
    assert statuses == {"1": MatchStatus.CONCILIADO, "2": MatchStatus.DIFERENCIA_MONTO,
                        "3": MatchStatus.SOLO_NOTIFICACIONES, "4": MatchStatus.SOLO_NOTIFICACIONES,
                        "5": MatchStatus.SOLO_PAGOS}
    assert [c.claim_id for c in result.claims] == ["2", "4", "3", "5", "1"]
    only = by_claim(result)
    assert Flag.PAGO_MARCADO_SIN_RESPALDO in only["3"].flags and Flag.PAGO_MARCADO_SIN_RESPALDO not in only["4"].flags
    assert only["2"].difference == -500


def test_sorting_by_absolute_difference_within_status():
    n = n_file(notif(1, 100), notif(2, 100), notif(3, 100))
    p = p_file(pay(1, 150), pay(2, 10), pay(3, 100000))
    assert [c.claim_id for c in run(n, p).claims] == ["3", "2", "1"]


def test_tolerance_boundaries():
    n, p = n_file(notif(1, 1000)), p_file(pay(1, 1050))
    assert run(n, p).claims[0].status is MatchStatus.DIFERENCIA_MONTO
    assert run(n, p, Decimal(50)).claims[0].status is MatchStatus.CONCILIADO
    assert run(n, p, Decimal(49)).claims[0].status is MatchStatus.DIFERENCIA_MONTO
    assert run(n, p_file(pay(1, 950)), Decimal(50)).claims[0].status is MatchStatus.CONCILIADO


def test_multiple_notifications_and_payments_flags():
    n = n_file(notif(1, 400, rol="R1"), notif(1, 600, rol="R2"))
    p = p_file(pay(1, 300, doc="1"), pay(1, 700, doc="2"))
    claim = run(n, p).claims[0]
    assert claim.status is MatchStatus.CONCILIADO
    assert {Flag.MULTIPLES_NOTIFICACIONES, Flag.MULTIPLES_PAGOS} <= set(claim.flags)
    assert Flag.POSIBLE_DUPLICADO not in claim.flags
    assert claim.notification_count == 2 and claim.payment_count == 2


def test_possible_duplicates_notifications_and_payments():
    dup_n = run(n_file(notif(1, 400), notif(1, 400)), p_file(pay(1, 800))).claims[0]
    assert Flag.POSIBLE_DUPLICADO in dup_n.flags
    dup_p = run(n_file(notif(2, 800)), p_file(pay(2, 400, doc="77"), pay(2, 400, doc="77"))).claims[0]
    assert Flag.POSIBLE_DUPLICADO in dup_p.flags
    other_doc = run(n_file(notif(3, 800)), p_file(pay(3, 400, doc="1"), pay(3, 400, doc="2"))).claims[0]
    assert Flag.POSIBLE_DUPLICADO not in other_doc.flags


def test_skipped_rows_total_and_missing_claim():
    n = n_file(notif(1, 100), notif(None, 50), ["", "", "", "TOTAL", "", None, 150, ""], notif("SINIESTRO", 10))
    parsed = parsing.parse_notifications(n)
    assert [r.claim_id for r in parsed.rows] == ["1"]
    assert [(s.row, s.source) for s in parsed.skipped] == [(3, "notifications"), (4, "notifications"),
                                                           (5, "notifications")]
    result = run(n, p_file(pay(1, 100), pay(None, 5)))
    assert result.summary.skipped_rows == 4


def test_missing_required_column_reports_missing():
    with pytest.raises(parsing.WorkbookError) as exc:
        parsing.parse_notifications(workbook_bytes([["SINIESTRO", "OTRA"], [1, 2]], "Hoja1"))
    assert exc.value.code == "header_not_found" and exc.value.source == "notifications"
    assert exc.value.extra["missing"] == ["MONTO"]
    with pytest.raises(parsing.WorkbookError) as exc:
        parsing.parse_payments(workbook_bytes([["nada"]], "Export"))
    assert exc.value.extra["missing"] == ["NUMERO SINIESTRO", "MONTO DEL CHEQUE"]


def test_header_beyond_scan_limit_not_found():
    rows = [[None]] * 50 + [N_HEADER, notif(1, 1)]
    with pytest.raises(parsing.WorkbookError) as exc:
        parsing.parse_notifications(workbook_bytes(rows))
    assert exc.value.code == "header_not_found"


def test_headers_are_accent_and_case_insensitive():
    header = ["Siniestro", "  monto  "]
    parsed = parsing.parse_notifications(workbook_bytes([header, [1, 10]]))
    assert parsed.rows[0].amount == 10


@pytest.mark.parametrize("data", [b"esto no es un excel", b"", b"PK\x03\x04roto"])
def test_invalid_file(data):
    with pytest.raises(parsing.WorkbookError) as exc:
        parsing.parse_payments(data)
    assert exc.value.code == "invalid_file" and exc.value.source == "payments"


def test_sheet_fallback_and_preference():
    fallback = parsing.parse_notifications(n_file(notif(1, 5), sheet="Otra"))
    assert fallback.sheet == "Otra"
    wb = Workbook()
    wb.active.title = "Primera"
    wb.active.append(N_HEADER)
    wb.active.append(notif(1, 5))
    preferred = wb.create_sheet("Hoja1")
    for row in (N_HEADER, notif(2, 6)):
        preferred.append(row)
    out = io.BytesIO()
    wb.save(out)
    parsed = parsing.parse_notifications(out.getvalue())
    assert parsed.sheet == "Hoja1" and parsed.rows[0].claim_id == "2"


def test_too_many_rows(monkeypatch):
    monkeypatch.setattr(parsing, "MAX_DATA_ROWS", 3)
    parsing.parse_notifications(n_file(*[notif(i, 1) for i in range(1, 4)]))
    with pytest.raises(parsing.WorkbookError) as exc:
        parsing.parse_notifications(n_file(*[notif(i, 1) for i in range(1, 5)]))
    assert exc.value.code == "too_many_rows"


def test_kpi_sums():
    n = n_file(notif(1, 1000), notif(2, 2000, paid="OK"), notif(3, 300), notif(4, 50))
    p = p_file(pay(1, 1000, taxable=800), pay(3, 100, taxable=100), pay(9, 4000))
    s = run(n, p).summary
    assert (s.claims_total, s.conciliado, s.diferencia_monto, s.solo_notificaciones, s.solo_pagos) == (5, 1, 1, 2, 1)
    assert (s.solo_notificaciones_marcadas, s.solo_notificaciones_sin_marca) == (1, 1)
    assert s.notifications_amount == 3350 and s.payments_amount == 5100
    assert s.taxable_amount == 900 and s.net_difference == 1750
    assert (s.notification_rows, s.payment_rows, s.with_flags) == (4, 3, 1)


def test_amounts_serialized_as_text():
    result = run(n_file(notif(1, 125000)), p_file(pay(1, 125000)))
    assert result.model_dump(mode="json")["claims"][0]["notifications_total"] == "125000"


EVIL = ["=HYPERLINK(\"http://x\")", "+SUM(A1)", "-2+3", "@cmd"]


def evil_result():
    n = n_file(*[notif(f"S{i}", 100, folder=v, court=v) for i, v in enumerate(EVIL)])
    p = p_file(*[pay(f"S{i}", 100, desc=v) for i, v in enumerate(EVIL)])
    return run(n, p)


def test_xlsx_export_has_sheets_and_numbers_and_no_formulas():
    result = evil_result()
    wb = load_workbook(io.BytesIO(export.build_xlsx(result)))
    assert wb.sheetnames == ["Resumen", "Conciliacion", "Notificaciones", "Pagos", "Filas omitidas"]
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (ws.title, cell.coordinate, cell.value)
    ws = wb["Notificaciones"]
    values = {c.value for row in ws.iter_rows(min_row=2) for c in row}
    assert set(EVIL) <= values
    assert all(c.data_type == "s" for row in ws.iter_rows(min_row=2) for c in row if c.value in EVIL)
    conc = wb["Conciliacion"]
    assert conc["A1"].value == "Siniestro" and isinstance(conc["C2"].value, (int, float))
    assert isinstance(wb["Pagos"]["G2"].value, (int, float))


def test_csv_export_bom_delimiter_and_apostrophe():
    data = export.build_csv(evil_result())
    assert data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"))
    assert rows[0][0] == "Siniestro" and rows[0][2] == "Total notificaciones"
    cells = {c for r in rows[1:] for c in r}
    assert "'=HYPERLINK(\"http://x\")" in cells and "'@cmd" in cells
    assert not any(c.startswith(("=", "+", "@")) for c in cells)


def test_export_sanitizes_control_characters():
    result = run(n_file(notif(1, 1)), p_file(pay(1, 1)))
    result.claims[0].notifications[0].folder = "a\x00b"
    wb = load_workbook(io.BytesIO(export.build_xlsx(result)))
    assert wb["Notificaciones"]["D2"].value == "ab"


# --- API ---

@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def files(n=None, p=None):
    return {"notifications": ("notif.xlsx", n or n_file(notif(1, 1000), notif(2, 500)), "application/octet-stream"),
            "payments": ("pagos.xlsx", p or p_file(pay(1, 1000), pay(3, 20)), "application/octet-stream")}


def test_api_success_and_audit_without_contents(lawyer):
    r = lawyer.post("/api/v1/reconciliation/notification-expenses", files=files(), data={"tolerance": "10"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tolerance"] == "10" and body["summary"]["claims_total"] == 3
    assert body["notifications_source"]["filename"] == "notif.xlsx" and len(body["notifications_source"]["sha256"]) == 64
    with admin_engine.begin() as conn:
        rows = conn.execute(text("select action, entity, detail::text from audit_logs "
                                 "where action like 'reconciliation.%'")).all()
    assert len(rows) == 1 and rows[0][0] == "reconciliation.run" and rows[0][1] == "reconciliation"
    detail = rows[0][2]
    assert body["notifications_source"]["sha256"] in detail and "Beneficiario" not in detail
    assert "ASEGURADORA" not in detail and "notif.xlsx" not in detail


@pytest.mark.parametrize("fmt,ext,media", [
    ("xlsx", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ("csv", "csv", "text/csv"),
])
def test_api_export(lawyer, fmt, ext, media):
    r = lawyer.post(f"/api/v1/reconciliation/notification-expenses/export?format={fmt}", files=files())
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith(media)
    disposition = r.headers["content-disposition"]
    assert disposition.startswith("attachment;") and f"conciliacion-gastos-{date.today():%Y%m%d}.{ext}" in disposition
    if fmt == "xlsx":
        assert load_workbook(io.BytesIO(r.content)).sheetnames[1] == "Conciliacion"
    else:
        assert r.content.startswith(b"\xef\xbb\xbf")
    with admin_engine.begin() as conn:
        actions = [a for (a,) in conn.execute(text("select action from audit_logs where action like 'reconciliation.%'"))]
    assert actions == ["reconciliation.exported"]


def test_api_export_rejects_unknown_format(lawyer):
    r = lawyer.post("/api/v1/reconciliation/notification-expenses/export?format=pdf", files=files())
    assert r.status_code == 422


@pytest.mark.parametrize("value", ["-1", "abc", "NaN", "Infinity"])
def test_api_invalid_tolerance(lawyer, value):
    r = lawyer.post("/api/v1/reconciliation/notification-expenses", files=files(), data={"tolerance": value})
    assert r.status_code == 422 and r.json()["detail"] == {"code": "invalid_tolerance"}


def test_api_invalid_file_and_header_errors(lawyer):
    bad = files(n=b"no es excel")
    r = lawyer.post("/api/v1/reconciliation/notification-expenses", files=bad)
    assert r.status_code == 422 and r.json()["detail"] == {"code": "invalid_file", "source": "notifications"}
    r = lawyer.post("/api/v1/reconciliation/notification-expenses",
                    files=files(p=workbook_bytes([["NUMERO SINIESTRO"]], "Export")))
    assert r.json()["detail"] == {"code": "header_not_found", "source": "payments", "missing": ["MONTO DEL CHEQUE"]}


def test_api_file_too_large(lawyer, monkeypatch):
    monkeypatch.setattr(parsing, "MAX_FILE_BYTES", 100)
    r = lawyer.post("/api/v1/reconciliation/notification-expenses", files=files())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "file_too_large"


def test_api_too_many_rows(lawyer, monkeypatch):
    monkeypatch.setattr(parsing, "MAX_DATA_ROWS", 1)
    r = lawyer.post("/api/v1/reconciliation/notification-expenses", files=files())
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_rows"


def test_api_requires_authentication(client):
    assert client.post("/api/v1/reconciliation/notification-expenses", files=files()).status_code == 401
    assert client.post("/api/v1/reconciliation/notification-expenses/export", files=files()).status_code == 401


def test_api_requires_cases_read_permission(lawyer):
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    with admin_engine.begin() as conn:
        conn.execute(text(
            "DELETE FROM role_permissions rp USING roles r, permissions p "
            "WHERE rp.role_id = r.id AND rp.permission_id = p.id AND r.name = 'secretaria' AND p.code = 'cases:read'"))
    sec = TestClient(app)
    login(sec, "s@a.cl")
    r = sec.post("/api/v1/reconciliation/notification-expenses", files=files())
    assert r.status_code == 403


def test_real_layout_fills_optional_columns():
    n = workbook_bytes([["GASTOS NOTIFICACIONES 2025"], [], N_HEADER,
                        ["HDI", " F-77 ", 95058096.0, " 3 Juzgado Civil ", " C-10-2025 ", 15000, date(2025, 3, 1), "OK "]],
                       "Hoja1")
    p = p_file(pay("95 058 096", 15000, doc="9001", desc="REEMBOLSO", taxable=12605))
    claim = by_claim(run(n, p))["95058096"]
    note, payment = claim.notifications[0], claim.payments[0]
    assert (note.company, note.folder, note.court, note.rol) == ("HDI", "F-77", "3 Juzgado Civil", "C-10-2025")
    assert note.paid_mark is PaidMark.OK and note.sent_on == date(2025, 3, 1)
    assert (payment.payee, payment.rut, payment.document_number) == ("Beneficiario Ficticio", "11.111.111-1", "9001")
    assert payment.paid_on == date(2026, 2, 1) and payment.taxable_amount == 12605
    assert claim.status is MatchStatus.CONCILIADO
