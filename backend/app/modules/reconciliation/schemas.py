from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel


class MatchStatus(StrEnum):
    CONCILIADO = "CONCILIADO"
    DIFERENCIA_MONTO = "DIFERENCIA_MONTO"
    SOLO_NOTIFICACIONES = "SOLO_NOTIFICACIONES"
    SOLO_PAGOS = "SOLO_PAGOS"


class PaidMark(StrEnum):
    SI = "SI"
    OK = "OK"
    SIN_MARCA = "SIN_MARCA"
    OTRO = "OTRO"


class Flag(StrEnum):
    MULTIPLES_NOTIFICACIONES = "MULTIPLES_NOTIFICACIONES"
    MULTIPLES_PAGOS = "MULTIPLES_PAGOS"
    POSIBLE_DUPLICADO = "POSIBLE_DUPLICADO"
    MONTO_INVALIDO = "MONTO_INVALIDO"
    PAGO_MARCADO_SIN_RESPALDO = "PAGO_MARCADO_SIN_RESPALDO"


class NotificationRow(BaseModel):
    row: int
    claim_id: str
    company: str | None
    folder: str | None
    court: str | None
    rol: str | None
    amount: Decimal | None
    amount_raw: str | None
    sent_on: date | None
    sent_on_raw: str | None
    paid_mark: PaidMark
    paid_raw: str | None


class PaymentRow(BaseModel):
    row: int
    claim_id: str
    payee: str | None
    rut: str | None
    paid_on: date | None
    paid_on_raw: str | None
    check_amount: Decimal | None
    check_amount_raw: str | None
    taxable_amount: Decimal | None
    document_number: str | None
    concept: str
    description_raw: str | None


class SkippedRow(BaseModel):
    source: str
    row: int
    reason: str


class ClaimResult(BaseModel):
    claim_id: str
    status: MatchStatus
    notifications_total: Decimal
    payments_total: Decimal
    difference: Decimal
    notification_count: int
    payment_count: int
    paid_marks: list[PaidMark]
    concepts: list[str]
    folders: list[str]
    rols: list[str]
    courts: list[str]
    flags: list[Flag]
    notifications: list[NotificationRow]
    payments: list[PaymentRow]


class Summary(BaseModel):
    claims_total: int
    conciliado: int
    diferencia_monto: int
    solo_notificaciones: int
    solo_notificaciones_marcadas: int
    solo_notificaciones_sin_marca: int
    solo_pagos: int
    with_flags: int
    notifications_amount: Decimal
    payments_amount: Decimal
    taxable_amount: Decimal
    net_difference: Decimal
    notification_rows: int
    payment_rows: int
    skipped_rows: int


class SourceInfo(BaseModel):
    filename: str
    sha256: str
    sheet: str
    header_row: int


class ReconciliationResult(BaseModel):
    tolerance: Decimal
    notifications_source: SourceInfo
    payments_source: SourceInfo
    summary: Summary
    claims: list[ClaimResult]
    skipped: list[SkippedRow]
