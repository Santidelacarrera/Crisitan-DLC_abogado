from collections import Counter
from decimal import Decimal

from app.modules.reconciliation.schemas import (
    ClaimResult, Flag, MatchStatus, NotificationRow, PaidMark, PaymentRow, ReconciliationResult, SkippedRow,
    SourceInfo, Summary,
)

STATUS_ORDER = {
    MatchStatus.DIFERENCIA_MONTO: 0,
    MatchStatus.SOLO_NOTIFICACIONES: 1,
    MatchStatus.SOLO_PAGOS: 2,
    MatchStatus.CONCILIADO: 3,
}


def _total(amounts: list[Decimal | None]) -> Decimal:
    return sum((a for a in amounts if a is not None), Decimal(0))


def _unique(values: list[str | None]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def _has_duplicates(keys: list[tuple]) -> bool:
    return any(count > 1 for count in Counter(keys).values())


def _flags(status: MatchStatus, notifications: list[NotificationRow], payments: list[PaymentRow]) -> list[Flag]:
    flags: set[Flag] = set()
    if len(notifications) > 1:
        flags.add(Flag.MULTIPLES_NOTIFICACIONES)
    if len(payments) > 1:
        flags.add(Flag.MULTIPLES_PAGOS)
    if _has_duplicates([(n.amount, n.sent_on, n.rol) for n in notifications if n.amount is not None]) or \
            _has_duplicates([(p.document_number, p.check_amount) for p in payments
                             if p.document_number and p.check_amount is not None]):
        flags.add(Flag.POSIBLE_DUPLICADO)
    if any(n.amount is None and n.amount_raw for n in notifications) or \
            any(p.check_amount is None and p.check_amount_raw for p in payments):
        flags.add(Flag.MONTO_INVALIDO)
    if status is MatchStatus.SOLO_NOTIFICACIONES and any(n.paid_mark in (PaidMark.SI, PaidMark.OK) for n in notifications):
        flags.add(Flag.PAGO_MARCADO_SIN_RESPALDO)
    return [f for f in Flag if f in flags]


def _claim(claim_id: str, notifications: list[NotificationRow], payments: list[PaymentRow],
           tolerance: Decimal) -> ClaimResult:
    notified = _total([n.amount for n in notifications])
    # Todos los conceptos de pago suman (regla del enunciado, pendiente de confirmar por el abogado).
    paid = _total([p.check_amount for p in payments])
    # Positiva: HDI pago mas de lo registrado como gasto de notificacion; negativa: pago menos.
    difference = paid - notified
    if notifications and payments:
        status = MatchStatus.CONCILIADO if abs(difference) <= tolerance else MatchStatus.DIFERENCIA_MONTO
    else:
        status = MatchStatus.SOLO_NOTIFICACIONES if notifications else MatchStatus.SOLO_PAGOS
    return ClaimResult(
        claim_id=claim_id, status=status, notifications_total=notified, payments_total=paid, difference=difference,
        notification_count=len(notifications), payment_count=len(payments),
        paid_marks=list(dict.fromkeys(n.paid_mark for n in notifications)),
        concepts=_unique([p.concept for p in payments]), folders=_unique([n.folder for n in notifications]),
        rols=_unique([n.rol for n in notifications]), courts=_unique([n.court for n in notifications]),
        flags=_flags(status, notifications, payments), notifications=notifications, payments=payments)


def reconcile(
    notifications: list[NotificationRow], payments: list[PaymentRow], tolerance: Decimal, skipped: list[SkippedRow],
    notifications_source: SourceInfo, payments_source: SourceInfo,
) -> ReconciliationResult:
    by_notifications: dict[str, list[NotificationRow]] = {}
    for row in notifications:
        by_notifications.setdefault(row.claim_id, []).append(row)
    by_payments: dict[str, list[PaymentRow]] = {}
    for payment in payments:
        by_payments.setdefault(payment.claim_id, []).append(payment)

    claims = [_claim(cid, by_notifications.get(cid, []), by_payments.get(cid, []), tolerance)
              for cid in by_notifications.keys() | by_payments.keys()]
    claims.sort(key=lambda c: (STATUS_ORDER[c.status], -abs(c.difference), c.claim_id))

    only_notified = [c for c in claims if c.status is MatchStatus.SOLO_NOTIFICACIONES]
    marked = sum(1 for c in only_notified if Flag.PAGO_MARCADO_SIN_RESPALDO in c.flags)
    notifications_amount = _total([n.amount for n in notifications])
    payments_amount = _total([p.check_amount for p in payments])
    summary = Summary(
        claims_total=len(claims),
        conciliado=sum(1 for c in claims if c.status is MatchStatus.CONCILIADO),
        diferencia_monto=sum(1 for c in claims if c.status is MatchStatus.DIFERENCIA_MONTO),
        solo_notificaciones=len(only_notified), solo_notificaciones_marcadas=marked,
        solo_notificaciones_sin_marca=len(only_notified) - marked,
        solo_pagos=sum(1 for c in claims if c.status is MatchStatus.SOLO_PAGOS),
        with_flags=sum(1 for c in claims if c.flags),
        notifications_amount=notifications_amount, payments_amount=payments_amount,
        taxable_amount=_total([p.taxable_amount for p in payments]),
        net_difference=payments_amount - notifications_amount,
        notification_rows=len(notifications), payment_rows=len(payments), skipped_rows=len(skipped))
    return ReconciliationResult(
        tolerance=tolerance, notifications_source=notifications_source, payments_source=payments_source,
        summary=summary, claims=claims, skipped=skipped)
