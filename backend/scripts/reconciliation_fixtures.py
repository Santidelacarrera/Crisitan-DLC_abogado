"""Genera las planillas ficticias que usa la prueba E2E de conciliacion (frontend/e2e/fixtures)."""
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook


def save(path: Path, sheet: str, rows: list[list]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for row in rows:
        ws.append(row)
    wb.save(path)


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    save(target / "gastos-notificaciones.xlsx", "Hoja1", [
        ["GASTOS NOTIFICACIONES 2025 (FICTICIO)"],
        [],
        ["CIA", "CARPETA", "SINIESTRO", "JUZGADO", "ROL", "MONTO", "FECHA ENVIO", "PAGO"],
        ["HDI", "F-001", 91000001.0, "1 Juzgado Civil de Prueba", "C-101-2025", 30000, date(2025, 3, 1), "SI"],
        ["HDI", "F-002", 91000002.0, "2 Juzgado Civil de Prueba", "C-102-2025", 45000, date(2025, 3, 2), "OK"],
        ["HDI", "F-002", 91000002.0, "2 Juzgado Civil de Prueba", "C-102-2025", 15000, date(2025, 3, 9), "OK"],
        ["HDI", "F-003", 91000003.0, "3 Juzgado Civil de Prueba", "C-103-2025", 20000, date(2025, 3, 3), "SI"],
        ["HDI", "F-004", 91000004.0, "4 Juzgado Civil de Prueba", "C-104-2025", 25000, date(2025, 3, 4), None],
        [],
        [None, None, "TOTAL", None, None, 135000],
    ])
    save(target / "pagos-recuperos.xlsx", "Export", [
        ["NOMBRE", "RUT", "NUMERO SINIESTRO", "FECHA DE PAGO", "MONTO DEL CHEQUE", "MONTO AFECTO",
         "NUMERO DOCUMENTO", "DESCRIPT"],
        ["Persona Ficticia Uno", "11.111.111-1", "91000001", date(2025, 4, 1), 30000, 25210, "5001", "REEMBOLSO"],
        ["Persona Ficticia Dos", "22.222.222-2", "91000002", date(2025, 4, 2), 40000, 33613, "5002",
         "REMBOLSO  recupero"],
        ["Persona Ficticia Dos", "22.222.222-2", "91000002", date(2025, 4, 3), 10000, 8403, "5003",
         "Honorarios Recupero"],
        ["Persona Ficticia Tres", "33.333.333-3", "91000005", date(2025, 4, 5), 50000, 42017, "5004",
         "INDEMNIZACIÓN DEFENSA"],
    ])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
