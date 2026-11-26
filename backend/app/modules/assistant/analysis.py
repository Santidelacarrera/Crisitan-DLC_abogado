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
        result = _eval(tree.body)
    except (SyntaxError, DivisionByZero, InvalidOperation, RecursionError) as exc:
        raise CalcError("expresion invalida") from exc
    # 0**-1 o un desborde dan Infinity sin excepcion: no es una cifra que se pueda citar.
    if not result.is_finite():
        raise CalcError("el resultado no es un numero finito")
    return result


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


_QUOTE = re.compile(r"[«\"“]([^«»\"“”]{15,300})[»\"”]")
_MARKUP = re.compile(r"[\*_`#>]")


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", _MARKUP.sub(" ", text).lower()).split())


def _figures(text: str) -> list[tuple[str, float, int]]:
    masked = _DATE.sub(lambda m: " " * len(m.group(0)), text)
    out = []
    for m in _NUMBER.finditer(masked):
        value = parse_number(m.group(2))
        if value is not None:
            decimals = len(re.split(r"[.,]", m.group(2))[-1]) if re.search(r"[.,]\d{1,2}$", m.group(2)) else 0
            shown = (m.group(1) or "").strip() + m.group(2) + ("%" if (m.group(3) or "").strip() == "%" else "")
            out.append((shown, value, decimals))
    return out


def verify_answer(answer: str, evidence: list[str]) -> list[dict]:
    """Cifras y citas textuales de la respuesta que no aparecen en lo devuelto por las herramientas ni en la pregunta.
    Una cifra pequena sin unidad (numeracion, 'dos partes') no se revisa. Heuristica: marca para revisar, no prueba."""
    haystack = "\n".join(evidence)
    known = [v for _, v, _ in _figures(haystack)]
    flagged: list[dict] = []
    for raw, value, decimals in _figures(answer):
        if abs(value) < 100 and float(value).is_integer() and "%" not in raw and "$" not in raw:
            continue
        tolerance = 0.5 * 10 ** -decimals
        if not any(abs(value - k) <= tolerance for k in known):
            flagged.append({"kind": "figure", "text": raw})
    norm_haystack = _norm(haystack)
    for quote in _QUOTE.findall(answer):
        if _norm(quote) not in norm_haystack:
            flagged.append({"kind": "quote", "text": quote.strip()[:120]})
    return flagged


_DIGIT_GROUP_SPACE = re.compile(r"(?<=\d)[\u00a0\u202f\u2009\u2007](?=\d{3}(?!\d))")
_ODD_SPACE = re.compile(r"[\u00a0\u202f\u2009\u2007]")


def normalize_spaces(text: str) -> str:
    """Los modelos separan miles con espacios Unicode ('260 416,67'): se lleva al formato chileno ('260.416,67') para que
    la cifra se lea bien y el verificador la reconozca; el resto de esos espacios pasa a ser un espacio normal."""
    return _ODD_SPACE.sub(" ", _DIGIT_GROUP_SPACE.sub(".", text))

def _label(figure: dict) -> str:
    before = re.split(r"[.;\d]", figure["context"].split(figure["text"], 1)[0])[-1]
    return " ".join(re.findall(r"[^\W\d]+", before.lower())[-5:])


def compare_figures(a: list[dict], b: list[dict], limit: int = 15) -> dict:
    """Cifras de dos documentos emparejadas por las palabras que las anteceden ('valor total del contrato')."""
    index_a = {_label(f): f for f in reversed(a) if _label(f)}
    index_b = {_label(f): f for f in reversed(b) if _label(f)}
    brief = lambda f: {"value": f["value"], "text": f["text"], "page": f["page"]}
    changed = [{"label": k, "a": brief(index_a[k]), "b": brief(index_b[k])}
               for k in index_a if k in index_b and index_a[k]["value"] != index_b[k]["value"]]
    same = sum(1 for k in index_a if k in index_b and index_a[k]["value"] == index_b[k]["value"])
    only_a = [{"label": k, **brief(index_a[k])} for k in index_a if k not in index_b]
    only_b = [{"label": k, **brief(index_b[k])} for k in index_b if k not in index_a]
    return {"changed": changed[:limit], "unchanged_count": same, "only_in_a": only_a[:limit], "only_in_b": only_b[:limit]}
