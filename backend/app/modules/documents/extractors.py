import re
from dataclasses import dataclass
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}

ID_PATTERN = r"([A-Z]{1,2}-\d{1,6}-\d{4})"
ROL_RE = re.compile(rf"\bROL\s*(?:N[°ºo.]*\s*)?:?\s*{ID_PATTERN}", re.IGNORECASE)
RIT_RE = re.compile(rf"\bRIT\s*(?:N[°ºo.]*\s*)?:?\s*{ID_PATTERN}", re.IGNORECASE)
RUC_RE = re.compile(r"\bRUC\s*(?:N[°ºo.]*\s*)?:?\s*(\d{7,10}-[\dKk])", re.IGNORECASE)
DATE_RE = re.compile(
    r"(\d{1,2})\s+de\s+(" + "|".join(MONTHS) + r")\s+(?:de\s+|del\s+)?(\d{4})", re.IGNORECASE
)
COURT_RE = re.compile(
    r"((?:\d{1,2}[°ºo.]*\s*)?(?:Juzgado|Tribunal|Corte)\s[^\n,.;]{3,90})", re.IGNORECASE
)


@dataclass
class Candidate:
    field: str
    value: str
    confidence: float
    page: int
    snippet: str


def _snippet(text: str, start: int, end: int) -> str:
    return " ".join(text[max(0, start - 60): end + 60].split())[:600]


def _find_dates(text: str, page: int, is_first_page: bool) -> list[Candidate]:
    found = []
    for m in DATE_RE.finditer(text):
        try:
            iso = date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
        except ValueError:
            continue
        context = text[max(0, m.start() - 80): m.end() + 20].lower()
        if "audiencia" in context:
            field, confidence = "fecha_audiencia", 0.75
        elif is_first_page and m.start() < 600:
            field, confidence = "fecha_documento", 0.6
        else:
            field, confidence = "fecha_mencionada", 0.4
        found.append(Candidate(field, iso, confidence, page, _snippet(text, m.start(), m.end())))
    return found


def extract_candidates(pages: list[str]) -> list[Candidate]:
    out: list[Candidate] = []
    court_found = False
    for index, text in enumerate(pages, start=1):
        for field, rx, conf in (("rol", ROL_RE, 0.92), ("rit", RIT_RE, 0.92), ("ruc", RUC_RE, 0.92)):
            for m in rx.finditer(text):
                value = m.group(1).upper()
                out.append(Candidate(field, value, conf, index, _snippet(text, m.start(), m.end())))
        out.extend(_find_dates(text, index, index == 1))
        if not court_found and (m := COURT_RE.search(text)):
            out.append(Candidate("tribunal", " ".join(m.group(1).split()), 0.6, index,
                                 _snippet(text, m.start(), m.end())))
            court_found = True
    return _dedupe(out)


def _dedupe(items: list[Candidate]) -> list[Candidate]:
    seen, result = set(), []
    for c in items:
        key = (c.field, c.value)
        if key not in seen:
            seen.add(key)
            result.append(c)
    return result
