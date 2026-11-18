import re


def normalize_rut(raw: str) -> str:
    cleaned = re.sub(r"[.\s]", "", raw).upper()
    if not re.fullmatch(r"\d{1,8}-[\dK]", cleaned):
        raise ValueError("invalid_rut")
    body, dv = cleaned.split("-")
    total, factor = 0, 2
    for digit in reversed(body):
        total += int(digit) * factor
        factor = 2 if factor == 7 else factor + 1
    expected = 11 - total % 11
    expected_dv = "0" if expected == 11 else "K" if expected == 10 else str(expected)
    if dv != expected_dv:
        raise ValueError("invalid_rut")
    return f"{int(body)}-{dv}"
