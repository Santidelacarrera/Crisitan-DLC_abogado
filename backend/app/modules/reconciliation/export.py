import csv
from datetime import date
from decimal import Decimal
from io import BytesIO, StringIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from app.modules.reconciliation.schemas import ReconciliationResult

# Excel y LibreOffice interpretan como formula un texto que empieza asi (inyeccion de formulas).
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

CLAIM_HEADERS = ["Siniestro", "Estado", "Total notificaciones", "Total pagos", "Diferencia", "N notificaciones",
                 "N pagos", "Marcas de pago", "Conceptos", "Carpetas", "ROL", "Juzgados", "Alertas"]
NOTIFICATION_HEADERS = ["Siniestro", "Fila", "CIA", "Carpeta", "Juzgado", "ROL", "Monto", "Monto original",
                        "Fecha envio", "Fecha original", "Marca de pago", "Pago original"]
PAYMENT_HEADERS = ["Siniestro", "Fila", "Nombre", "RUT", "Fecha pago", "Fecha original", "Monto cheque",
                   "Monto cheque original", "Monto afecto", "N documento", "Concepto", "Descripcion original"]
SKIPPED_HEADERS = ["Archivo", "Fila", "Motivo"]
SOURCE_LABELS = {"notifications": "Notificaciones", "payments": "Pagos"}


def _joined(values: list) -> str:
    return ", ".join(str(getattr(v, "value", v)) for v in values)


def _claim_rows(result: ReconciliationResult) -> list[list[Any]]:
    return [[c.claim_id, c.status.value, c.notifications_total, c.payments_total, c.difference,
             c.notification_count, c.payment_count, _joined(c.paid_marks), _joined(c.concepts),
             _joined(c.folders), _joined(c.rols), _joined(c.courts), _joined(c.flags)] for c in result.claims]


def _notification_rows(result: ReconciliationResult) -> list[list[Any]]:
    return [[n.claim_id, n.row, n.company, n.folder, n.court, n.rol, n.amount, n.amount_raw, n.sent_on,
             n.sent_on_raw, n.paid_mark.value, n.paid_raw] for c in result.claims for n in c.notifications]


def _payment_rows(result: ReconciliationResult) -> list[list[Any]]:
    return [[p.claim_id, p.row, p.payee, p.rut, p.paid_on, p.paid_on_raw, p.check_amount, p.check_amount_raw,
             p.taxable_amount, p.document_number, p.concept, p.description_raw]
            for c in result.claims for p in c.payments]


def _summary_rows(result: ReconciliationResult) -> list[list[Any]]:
    s = result.summary
    return [
        ["Indicador", "Valor"],
        ["Tolerancia (CLP)", result.tolerance],
        ["Archivo de notificaciones", result.notifications_source.filename],
        ["SHA-256 notificaciones", result.notifications_source.sha256],
        ["Archivo de pagos", result.payments_source.filename],
        ["SHA-256 pagos", result.payments_source.sha256],
        ["Siniestros", s.claims_total],
        ["Conciliados", s.conciliado],
        ["Con diferencia de monto", s.diferencia_monto],
        ["Solo en notificaciones", s.solo_notificaciones],
        ["Solo en notificaciones con marca de pago", s.solo_notificaciones_marcadas],
        ["Solo en notificaciones sin marca", s.solo_notificaciones_sin_marca],
        ["Solo en pagos", s.solo_pagos],
        ["Siniestros con alertas", s.with_flags],
        ["Suma notificaciones", s.notifications_amount],
        ["Suma pagos", s.payments_amount],
        ["Suma monto afecto (informativa)", s.taxable_amount],
        ["Diferencia neta (pagos - notificaciones)", s.net_difference],
        ["Filas de notificaciones", s.notification_rows],
        ["Filas de pagos", s.payment_rows],
        ["Filas omitidas", s.skipped_rows],
    ]


def _skipped_rows(result: ReconciliationResult) -> list[list[Any]]:
    return [[SOURCE_LABELS.get(s.source, s.source), s.row, s.reason] for s in result.skipped]


def _xlsx_cell(sheet, value: Any) -> Any:
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        if value.startswith(_FORMULA_PREFIXES):
            cell = WriteOnlyCell(sheet, value=value)
            # Forzar tipo texto: asignar un str que empieza con "=" lo convierte en formula.
            cell.data_type = "s"
            return cell
    return value


def build_xlsx(result: ReconciliationResult) -> bytes:
    workbook = Workbook(write_only=True)
    sheets = [
        ("Resumen", None, _summary_rows(result)),
        ("Conciliacion", CLAIM_HEADERS, _claim_rows(result)),
        ("Notificaciones", NOTIFICATION_HEADERS, _notification_rows(result)),
        ("Pagos", PAYMENT_HEADERS, _payment_rows(result)),
        ("Filas omitidas", SKIPPED_HEADERS, _skipped_rows(result)),
    ]
    for title, headers, rows in sheets:
        sheet = workbook.create_sheet(title)
        if headers:
            sheet.append(headers)
        for row in rows:
            sheet.append([_xlsx_cell(sheet, v) for v in row])
    out = BytesIO()
    workbook.save(out)
    return out.getvalue()


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (Decimal, date, int)):
        return str(value)
    text = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def build_csv(result: ReconciliationResult) -> bytes:
    out = StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow(CLAIM_HEADERS)
    for row in _claim_rows(result):
        writer.writerow([_csv_value(v) for v in row])
    # BOM para que Excel detecte UTF-8 y respete tildes.
    return out.getvalue().encode("utf-8-sig")
