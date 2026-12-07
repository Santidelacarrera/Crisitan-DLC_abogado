import difflib
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.modules.reconciliation.schemas import NotificationRow, PaidMark, PaymentRow, SkippedRow

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_DATA_ROWS = 20_000
HEADER_SCAN_ROWS = 50
# Defensa contra zip bombs: el xlsx comprimido pesa poco pero el XML descomprimido puede agotar la memoria.
MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024

NOTIFICATION_REQUIRED = ("SINIESTRO", "MONTO")
PAYMENT_REQUIRED = ("NUMERO SINIESTRO", "MONTO DEL CHEQUE")

NOTIFICATION_COLUMNS = {
    "claim": ("SINIESTRO",),
    "amount": ("MONTO",),
    "company": ("CIA", "COMPANIA", "EMPRESA"),
    "folder": ("CARPETA",),
    "court": ("JUZGADO", "TRIBUNAL"),
    "rol": ("ROL",),
    "sent_on": ("FECHA ENVIO", "FECHA"),
    "paid": ("PAGO",),
}
PAYMENT_COLUMNS = {
    "claim": ("NUMERO SINIESTRO",),
    "check": ("MONTO DEL CHEQUE",),
    "payee": ("NOMBRE", "BENEFICIARIO"),
    "rut": ("RUT",),
    "paid_on": ("FECHA DE PAGO", "FECHA PAGO", "FECHA"),
    "taxable": ("MONTO AFECTO",),
    "document": ("NUMERO DOCUMENTO", "N DOCUMENTO", "NUMERO DE DOCUMENTO", "DOCUMENTO"),
    "description": ("DESCRIPT", "DESCRIPCION"),
}

VOCABULARY = ("REEMBOLSO", "RECUPERO", "HONORARIO", "DEFENSA", "INDEMNIZACION", "NOTIFICACION", "GASTO", "COSTAS")
KNOWN_CONCEPTS = {
    "REEMBOLSO", "REEMBOLSO RECUPERO", "HONORARIO RECUPERO", "HONORARIO DEFENSA", "INDEMNIZACION DEFENSA",
}
NO_DESCRIPTION = "SIN DESCRIPCION"


class WorkbookError(Exception):
    def __init__(self, code: str, source: str, **extra: Any) -> None:
        super().__init__(code)
        self.code = code
        self.source = source
        self.extra = extra

    def detail(self) -> dict[str, Any]:
        return {"code": self.code, "source": self.source, **self.extra}


@dataclass
class Sheet:
    name: str
    header_row: int
    columns: dict[str, int]
    rows: list[tuple[int, tuple]]


@dataclass
class ParsedNotifications:
    rows: list[NotificationRow]
    skipped: list[SkippedRow]
    sheet: str
    header_row: int


@dataclass
class ParsedPayments:
    rows: list[PaymentRow]
    skipped: list[SkippedRow]
    sheet: str
    header_row: int


def _fold(text: str) -> str:
    stripped = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped.replace("\xa0", " ")).strip().upper()


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _cell(row: tuple, index: int | None) -> Any:
    if index is None or index >= len(row):
        return None
    return row[index]


def _text(value: Any) -> str | None:
    if _blank(value):
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _read_sheet(data: bytes, source: str, preferred: str, required: tuple[str, ...],
                optional: dict[str, tuple[str, ...]]) -> Sheet:
    if not data or len(data) > MAX_FILE_BYTES:
        raise WorkbookError("file_too_large" if data else "invalid_file", source)
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
                raise WorkbookError("invalid_file", source)
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except WorkbookError:
        raise
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError, OSError, EOFError, SyntaxError):
        raise WorkbookError("invalid_file", source) from None
    except Exception:
        # openpyxl propaga errores de XML y de estilos de tipos variados con archivos corruptos.
        raise WorkbookError("invalid_file", source) from None

    try:
        sheets = list(workbook.worksheets)
        sheets.sort(key=lambda ws: _fold(ws.title) != _fold(preferred))
        # Los archivos reales traen titulos y filas vacias antes del encabezado; la fila 0 no es confiable.
        best: tuple[int, list[str]] | None = None
        for ws in sheets:
            rows = enumerate(ws.iter_rows(values_only=True), start=1)
            for index, row in rows:
                if index > HEADER_SCAN_ROWS:
                    break
                folded = {_fold(str(v)): i for i, v in reversed(list(enumerate(row))) if not _blank(v)}
                missing = [name for name in required if name not in folded]
                found = len(required) - len(missing)
                if best is None or found > best[0]:
                    best = (found, missing)
                if missing:
                    continue
                columns = {key: next((folded[a] for a in aliases if a in folded), None)
                           for key, aliases in optional.items()}
                data_rows: list[tuple[int, tuple]] = []
                for row_number, values in rows:
                    if all(_blank(v) for v in values):
                        continue
                    data_rows.append((row_number, values))
                    if len(data_rows) > MAX_DATA_ROWS:
                        raise WorkbookError("too_many_rows", source, limit=MAX_DATA_ROWS)
                return Sheet(ws.title, index, columns, data_rows)
        raise WorkbookError("header_not_found", source, missing=best[1] if best else list(required))
    finally:
        workbook.close()


def normalize_claim_id(value: Any) -> str | None:
    text = _text(value)
    if text is None:
        return None
    text = re.sub(r"\.0+$", "", re.sub(r"\s+", "", text)).upper()
    # Excel pierde los ceros a la izquierda al guardar el siniestro como numero; el otro archivo puede tenerlo como texto.
    if text.isdigit():
        return text.lstrip("0") or "0"
    return text


def parse_amount(value: Any) -> tuple[Decimal | None, str | None]:
    if _blank(value):
        return None, None
    if isinstance(value, bool):
        return None, str(value)
    if isinstance(value, (int, float, Decimal)):
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return None, str(value)
        return (amount, None) if amount.is_finite() else (None, str(value))
    raw = str(value).strip()
    text = re.sub(r"CLP|\$|\s", "", raw.upper().replace("\xa0", ""))
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-")
    text = text.strip("()").lstrip("-")
    if not re.fullmatch(r"\d[\d.,]*", text):
        return None, raw
    dot, comma = text.rfind("."), text.rfind(",")
    decimal_at = max(dot, comma)
    if dot >= 0 and comma >= 0:
        pass
    elif text.count(".") + text.count(",") > 1 or len(text) - decimal_at - 1 == 3:
        decimal_at = -1
    integer = re.sub(r"[.,]", "", text[:decimal_at] if decimal_at >= 0 else text)
    fraction = text[decimal_at + 1:] if decimal_at >= 0 else ""
    if "." in fraction or "," in fraction:
        return None, raw
    try:
        amount = Decimal(f"{integer}.{fraction}" if fraction else integer)
    except InvalidOperation:
        return None, raw
    return (-amount if negative else amount), raw


_DATE_FORMATS = (
    (re.compile(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})"), (3, 2, 1)),
    (re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"), (1, 2, 3)),
)
_EXCEL_EPOCH = datetime(1899, 12, 30)


def parse_date(value: Any) -> tuple[date | None, str | None]:
    if _blank(value):
        return None, None
    if isinstance(value, datetime):
        return value.date(), None
    if isinstance(value, date):
        return value, None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 1 <= value < 2_958_466:
            return (_EXCEL_EPOCH + timedelta(days=float(value))).date(), None
        return None, str(value)
    raw = str(value).strip()
    for pattern, (y, m, d) in _DATE_FORMATS:
        match = pattern.fullmatch(raw)
        if match:
            try:
                return date(int(match[y]), int(match[m]), int(match[d])), raw
            except ValueError:
                break
    return None, raw


def parse_paid_mark(value: Any) -> tuple[PaidMark, str | None]:
    raw = _text(value)
    folded = _fold(raw) if raw else ""
    if folded in ("", "SIN MARCA"):
        return PaidMark.SIN_MARCA, raw
    if folded == "SI":
        return PaidMark.SI, raw
    if folded == "OK":
        return PaidMark.OK, raw
    return PaidMark.OTRO, raw


def _singular(word: str) -> list[str]:
    candidates = [word]
    if word.endswith("ES"):
        candidates.append(word[:-2])
    if word.endswith("S"):
        candidates.append(word[:-1])
    return candidates


def _fix_word(word: str) -> str:
    if len(word) < 4:
        return word
    for candidate in _singular(word):
        if candidate in VOCABULARY:
            return candidate
    for candidate in _singular(word):
        close = difflib.get_close_matches(candidate, VOCABULARY, n=1, cutoff=0.8)
        if close:
            return close[0]
    return word


def normalize_concept(value: Any) -> str:
    raw = _text(value)
    if raw is None:
        return NO_DESCRIPTION
    words = [_fix_word(w) for w in _fold(raw).split(" ")]
    text = " ".join(words)
    return text if text in KNOWN_CONCEPTS else text or NO_DESCRIPTION


def _skip_reason(claim: str | None, header_names: tuple[str, ...]) -> str | None:
    if claim is None:
        return "Sin numero de siniestro"
    folded = _fold(claim)
    if folded in header_names or "TOTAL" in folded:
        return "Fila de titulo o total"
    return None


def _optional_text(row: tuple, columns: dict[str, int | None], key: str) -> str | None:
    return _text(_cell(row, columns[key]))


def parse_notifications(data: bytes) -> ParsedNotifications:
    sheet = _read_sheet(data, "notifications", "Hoja1", NOTIFICATION_REQUIRED, NOTIFICATION_COLUMNS)
    cols = sheet.columns
    rows: list[NotificationRow] = []
    skipped: list[SkippedRow] = []
    for number, values in sheet.rows:
        claim = normalize_claim_id(_cell(values, cols["claim"]))
        reason = _skip_reason(claim, ("SINIESTRO",))
        if reason:
            skipped.append(SkippedRow(source="notifications", row=number, reason=reason))
            continue
        amount, amount_raw = parse_amount(_cell(values, cols["amount"]))
        sent_on, sent_raw = parse_date(_cell(values, cols["sent_on"]))
        mark, paid_raw = parse_paid_mark(_cell(values, cols["paid"]))
        rows.append(NotificationRow(
            row=number, claim_id=claim, company=_optional_text(values, cols, "company"),
            folder=_optional_text(values, cols, "folder"), court=_optional_text(values, cols, "court"),
            rol=_optional_text(values, cols, "rol"), amount=amount, amount_raw=amount_raw,
            sent_on=sent_on, sent_on_raw=sent_raw if sent_on is None else None, paid_mark=mark, paid_raw=paid_raw))
    return ParsedNotifications(rows, skipped, sheet.name, sheet.header_row)


def parse_payments(data: bytes) -> ParsedPayments:
    sheet = _read_sheet(data, "payments", "Export", PAYMENT_REQUIRED, PAYMENT_COLUMNS)
    cols = sheet.columns
    rows: list[PaymentRow] = []
    skipped: list[SkippedRow] = []
    for number, values in sheet.rows:
        claim = normalize_claim_id(_cell(values, cols["claim"]))
        reason = _skip_reason(claim, ("NUMERO SINIESTRO", "SINIESTRO"))
        if reason:
            skipped.append(SkippedRow(source="payments", row=number, reason=reason))
            continue
        check, check_raw = parse_amount(_cell(values, cols["check"]))
        taxable, _ = parse_amount(_cell(values, cols["taxable"]))
        paid_on, paid_raw = parse_date(_cell(values, cols["paid_on"]))
        description = _optional_text(values, cols, "description")
        rows.append(PaymentRow(
            row=number, claim_id=claim, payee=_optional_text(values, cols, "payee"),
            rut=_optional_text(values, cols, "rut"), paid_on=paid_on, paid_on_raw=paid_raw if paid_on is None else None,
            check_amount=check, check_amount_raw=check_raw, taxable_amount=taxable,
            document_number=_optional_text(values, cols, "document"), concept=normalize_concept(description),
            description_raw=description))
    return ParsedPayments(rows, skipped, sheet.name, sheet.header_row)
