import ast
import operator
import re
from decimal import Decimal, DivisionByZero, InvalidOperation

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Mod: operator.mod, ast.Pow: operator.pow}
_MAX_EXPONENT = 12


class CalcError(ValueError):
    pass


def calculate(expression: str) -> Decimal:
    """Aritmetica exacta (+ - * / % ** y parentesis) sin eval: el modelo no debe hacer cuentas de cabeza."""
    if len(expression) > 200:
        raise CalcError("expresion demasiado larga")
    try:
        tree = ast.parse(expression.replace(",", ".").replace("^", "**").strip(), mode="eval")
        return _eval(tree.body)
    except (SyntaxError, DivisionByZero, InvalidOperation, RecursionError) as exc:
        raise CalcError("expresion invalida") from exc


def _eval(node: ast.AST) -> Decimal:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _eval(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
            raise CalcError("exponente demasiado grande")
        return _OPS[type(node.op)](left, right)
    raise CalcError("solo se permiten numeros y operaciones aritmeticas")


MONTHS = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
_DATE = re.compile(rf"\b\d{{1,2}}\s+de\s+(?:{MONTHS})\s+(?:de\s+|del\s+)?\d{{4}}\b|\b\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}\b", re.I)
_NUMBER = re.compile(r"(?<![\w.,])(\$\s?)?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(\s?%|\s?[A-Za-zÀ-ÿ°²³/]{1,14})?")
_MONEY_UNITS = {"pesos", "clp", "uf", "utm", "usd", "dolares", "dolar", "euros", "eur"}


def parse_number(raw: str) -> float | None:
    """Formato chileno: punto de miles y coma decimal ('1.234.567,5'); un punto suelto es decimal ('3.5')."""
    text = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", text):
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def extract_numbers(pages: dict[int, str], contains: str | None = None, limit: int = 80) -> dict:
    """Todas las cifras de un texto con su pagina y contexto, para que el modelo cite en vez de recordar.
    Fechas aparte. `contains` filtra por una palabra en el contexto cercano."""
    needle = contains.lower() if contains else None
    figures, dates = [], []
    for page, text in sorted(pages.items()):
        for match in _DATE.finditer(text):
            dates.append({"page": page, "text": match.group(0)})
        masked = _DATE.sub(lambda m: " " * len(m.group(0)), text)
        for match in _NUMBER.finditer(masked):
            raw_value = match.group(2)
            value = parse_number(raw_value)
            if value is None:
                continue
            tail = (match.group(3) or "").strip()
            unit = tail if tail else None
            kind = "dinero" if match.group(1) or (unit and unit.lower() in _MONEY_UNITS) else "porcentaje" if unit == "%" else "numero"
            start, end = max(0, match.start() - 70), min(len(text), match.end() + 70)
            context = " ".join(text[start:end].split())
            if needle and needle not in context.lower():
                continue
            figures.append({"page": page, "value": value, "text": match.group(0).strip(), "unit": unit, "kind": kind,
                            "context": context})
    truncated = len(figures) > limit
    return {"figures": figures[:limit], "dates": dates[:40], "total_figures": len(figures), "truncated": truncated}
