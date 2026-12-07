from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.db import get_db
from app.modules.audit import service as audit
from app.modules.documents.service import sha256
from app.modules.identity.deps import require
from app.modules.identity.models import User
from app.modules.reconciliation import engine, export, parsing
from app.modules.reconciliation.schemas import ReconciliationResult, SourceInfo

router = APIRouter(prefix="/reconciliation")

MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def _unprocessable(code: str, source: str | None = None, **extra) -> HTTPException:
    detail = {"code": code, **({"source": source} if source else {}), **extra}
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)


def _tolerance(raw: str) -> Decimal:
    try:
        value = Decimal(raw.strip())
    except InvalidOperation:
        raise _unprocessable("invalid_tolerance")
    if not value.is_finite() or value < 0:
        raise _unprocessable("invalid_tolerance")
    return value


async def _read(file: UploadFile, source: str) -> bytes:
    data = await file.read(parsing.MAX_FILE_BYTES + 1)
    if len(data) > parsing.MAX_FILE_BYTES:
        raise _unprocessable("file_too_large", source)
    if not data:
        raise _unprocessable("invalid_file", source)
    return data


def _source(file: UploadFile, data: bytes, sheet: str, header_row: int) -> SourceInfo:
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:255]
    return SourceInfo(filename=name, sha256=sha256(data), sheet=sheet, header_row=header_row)


async def _reconcile(notifications: UploadFile, payments: UploadFile, tolerance: str) -> ReconciliationResult:
    limit = _tolerance(tolerance)
    notified_data = await _read(notifications, "notifications")
    paid_data = await _read(payments, "payments")
    try:
        parsed_n = await run_in_threadpool(parsing.parse_notifications, notified_data)
        parsed_p = await run_in_threadpool(parsing.parse_payments, paid_data)
    except parsing.WorkbookError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.detail())
    return engine.reconcile(
        parsed_n.rows, parsed_p.rows, limit, parsed_n.skipped + parsed_p.skipped,
        _source(notifications, notified_data, parsed_n.sheet, parsed_n.header_row),
        _source(payments, paid_data, parsed_p.sheet, parsed_p.header_row))


def _audit(db: Session, user: User, action: str, result: ReconciliationResult, **extra) -> None:
    s = result.summary
    audit.record(db, action, org_id=user.organization_id, actor_id=user.id, entity="reconciliation", detail={
        "notifications_sha256": result.notifications_source.sha256, "payments_sha256": result.payments_source.sha256,
        "tolerance": str(result.tolerance), "claims": s.claims_total, "notification_rows": s.notification_rows,
        "payment_rows": s.payment_rows, "skipped_rows": s.skipped_rows, **extra})
    db.commit()


@router.post("/notification-expenses", response_model=ReconciliationResult)
async def reconcile_notification_expenses(
    notifications: UploadFile = File(...), payments: UploadFile = File(...), tolerance: str = Form("0"),
    user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
):
    result = await _reconcile(notifications, payments, tolerance)
    _audit(db, user, "reconciliation.run", result)
    return result


@router.post("/notification-expenses/export")
async def export_notification_expenses(
    notifications: UploadFile = File(...), payments: UploadFile = File(...), tolerance: str = Form("0"),
    format: Literal["xlsx", "csv"] = Query("xlsx"),
    user: User = Depends(require("cases:read")), db: Session = Depends(get_db),
):
    result = await _reconcile(notifications, payments, tolerance)
    builder = export.build_xlsx if format == "xlsx" else export.build_csv
    content = await run_in_threadpool(builder, result)
    _audit(db, user, "reconciliation.exported", result, format=format)
    filename = f"conciliacion-gastos-{date.today():%Y%m%d}.{format}"
    return Response(content, media_type=MEDIA_TYPES[format],
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
