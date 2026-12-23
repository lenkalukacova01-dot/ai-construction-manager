"""Jednoduchý zošit Excelu: hárky s nadpisom, hlavičkou a riadkami. Sumy a dátumy sú skutočné čísla a dátumy."""

import io
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from .attendance_report import _safe

Sheet = tuple[str, str, Sequence[str], Sequence[Sequence]]  # názov hárka, nadpis, hlavička, riadky


def workbook(sheets: Sequence[Sheet]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    for name, title, header, rows in sheets:
        ws = wb.create_sheet(name[:31])
        ws.append([_safe(title)])
        ws["A1"].font = Font(bold=True, size=13)
        ws.append([])
        ws.append(list(header))
        for c in ws[3]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="E2E8F0")
        widths = [len(h) for h in header]
        for row in rows:
            ws.append([float(v) if isinstance(v, Decimal) else _safe(v) if isinstance(v, str) else v for v in row])
            for i, (c, v) in enumerate(zip(ws[ws.max_row], row, strict=False)):
                if isinstance(v, Decimal):
                    c.number_format = "#,##0.00"
                elif isinstance(v, date):
                    c.number_format = "DD.MM.YYYY"
                widths[i] = max(widths[i], 11 if isinstance(v, date | Decimal) else len(str(v or "")))
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = min(w + 3, 50)
        ws.freeze_panes = "A4"
        if rows:
            ws.auto_filter.ref = f"A3:{get_column_letter(len(header))}{ws.max_row}"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
