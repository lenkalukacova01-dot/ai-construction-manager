"""Mesačná evidencia pracovného času z dochádzkového panela (PDF a XLSX): príchod, odchod, prestávky, stavby, hodiny a neprítomnosti."""

import io
from decimal import Decimal
from zoneinfo import ZoneInfo

from .project_report import FONTS, num

ISSUE = {
    "missing_out": "chýba odchod",
    "missing_in": "chýba príchod",
    "duplicate_in": "dvojitý príchod",
    "locked": "hodiny už schválené, treba skontrolovať",
    "closed_month": "mesiac je uzavretý",
    "over_limit": "viac ako 24 h za deň",
}
LEAVE = {
    "vacation": "Dovolenka",
    "doctor": "Lekárske vyšetrenie",
    "unpaid": "Neplatené voľno",
    "paid_leave": "Platené voľno",
    "sick": "PN",
    "obstacle": "Prekážka v práci",
    "other": "Iná neprítomnosť",
}
HEAD = ["Pracovník", "Dátum", "Príchod", "Odchod", "Prestávka (min)", "Odpracované (h)", "Stavby", "Poznámka"]
NOTE = "Hodiny sú vypočítané zo záznamov tabletu podľa nastavenia firmy (zaokrúhľovanie, prestávky). Smeny na doplnenie nie sú v súčte."


def _hours(minutes: int) -> Decimal:
    return (Decimal(minutes) / 60).quantize(Decimal("0.01"))


def _safe(v: str) -> str:
    """Meno alebo názov, ktorý by Excel vykonal ako vzorec."""
    return "'" + v if v[:1] in "=+-@\t\r" else v


def build(head: dict, month: str, shifts: list[dict], parts: list[dict], absences: list[dict], project_id) -> dict:
    tz = ZoneInfo(head["timezone"])
    by_shift: dict = {}
    for p in parts:
        by_shift.setdefault(p["id"], []).append(p)

    def clock(v, day) -> str:
        if v is None:
            return "—"
        local = v.astimezone(tz)
        return local.strftime("%H:%M") + (" (+1)" if local.date() > day else "")

    rows, people, projects = [], {}, {}
    for s in sorted(shifts, key=lambda x: (x["employee_name"] or "", x["work_date"], x["started_at"] or x["ended_at"])):
        ps = by_shift.get(s["id"], [])
        counted = s["status"] == "closed" or s["issue"] in ("locked", "closed_month", "over_limit")
        minutes = sum(p["minutes"] for p in ps if project_id is None or p["project_id"] == project_id) if counted else 0
        note = [ISSUE[s["issue"]]] if s["issue"] else ["prebieha"] if s["status"] == "open" else []
        if s["corrected"]:
            note.append("opravené")
        rows.append(
            [
                s["employee_name"],
                s["work_date"].strftime("%d.%m.%Y"),
                clock(s["started_at"], s["work_date"]),
                clock(s["ended_at"], s["work_date"]),
                s["break_minutes"],
                _hours(minutes),
                s["projects"],
                ", ".join(note),
            ]
        )
        t = people.setdefault(s["employee_id"], [s["employee_name"], set(), 0, 0])
        if counted:
            t[1].add(s["work_date"])
            t[2] += minutes
            for p in ps:
                if project_id is None or p["project_id"] == project_id:
                    projects[p["name"] or "—"] = projects.get(p["name"] or "—", 0) + p["minutes"]
        else:
            t[3] += 1
    return {
        "organization": head["organization"],
        "project": head["project"],
        "month": f"{month[5:]}/{month[:4]}",
        "rows": rows,
        "generated": head["generated_at"].astimezone(tz).strftime("%d.%m.%Y %H:%M"),
        "people": [[n, len(d), _hours(m), x] for n, d, m, x in people.values()],
        "projects": [[k, _hours(v)] for k, v in sorted(projects.items())],
        "absences": [
            [
                a["employee_name"],
                LEAVE.get(a["leave_type"], a["leave_type"]),
                a["date_from"].strftime("%d.%m.%Y"),
                a["date_to"].strftime("%d.%m.%Y"),
                a["days"],
            ]
            for a in absences
        ],
    }


def _tables(r: dict):
    yield "Súhrn pracovníkov", ["Pracovník", "Odpracované dni", "Odpracované (h)", "Smeny na doplnenie"], r["people"], (4, 2, 2, 2)
    yield "Hodiny podľa stavieb", ["Stavba", "Odpracované (h)"], r["projects"], (4, 2)
    yield "Smeny", HEAD, r["rows"], (4, 2.2, 1.7, 2, 1.9, 2.2, 4.5, 4)
    if r["absences"]:
        yield "Schválené neprítomnosti", ["Pracovník", "Druh", "Od", "Do", "Prac. dni"], r["absences"], (4, 3, 2, 2, 1.5)


def to_xlsx(r: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    for title, header, rows, widths in _tables(r):
        ws = wb.create_sheet(title)
        ws.append([_safe(f"{r['organization']}: evidencia pracovného času {r['month']}" + (f", {r['project']}" if r["project"] else ""))])
        ws["A1"].font = Font(bold=True, size=13)
        ws.append([])
        ws.append(header)
        for c in ws[3]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="E2E8F0")
        for row in rows:
            ws.append([float(v) if isinstance(v, Decimal) else _safe(v) if isinstance(v, str) else v for v in row])
            for c in ws[ws.max_row]:
                if isinstance(c.value, float):
                    c.number_format = "0.00"
        ws.freeze_panes = "A4"
        for i, w in enumerate(widths):
            ws.column_dimensions["ABCDEFGH"[i]].width = max(12, w * 7)
        ws.append([])
        ws.append([NOTE])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(r: dict) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    class Pdf(FPDF):
        def footer(self):
            self.set_y(-12)
            self.set_font("DejaVu", "", 7)
            self.set_text_color(120)
            self.cell(0, 5, f"Vytvorené {r['generated']} · strana {self.page_no()}/{{nb}}", align="R")

    pdf = Pdf(format="A4", orientation="L")
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 15)
    pdf.multi_cell(0, 8, f"Evidencia pracovného času {r['month']}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 9)
    pdf.multi_cell(0, 5, r["organization"] + (f" · {r['project']}" if r["project"] else ""), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(100)
    pdf.multi_cell(0, 5, NOTE, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    for title, header, rows, widths in _tables(r):
        if pdf.get_y() > pdf.h - 50:
            pdf.add_page()
        pdf.ln(5)
        pdf.set_font("DejaVu", "B", 11)
        pdf.cell(0, 7, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("DejaVu", "", 8)
        if not rows:
            pdf.cell(0, 6, "Bez záznamov.", new_x="LMARGIN", new_y="NEXT")
            continue
        with pdf.table(
            headings_style=FontFace(emphasis="BOLD", fill_color=(226, 232, 240)),
            line_height=5,
            borders_layout="SINGLE_TOP_LINE",
            text_align="LEFT",
            col_widths=widths,
            width=min(273, sum(widths) * 13),
        ) as t:
            for row in [header, *rows]:
                line = t.row()
                for v in row:
                    line.cell(num(v) if isinstance(v, Decimal) else str(v))
    if len(r["people"]) == 1:  # výkaz jedného pracovníka sa zvyčajne podpisuje
        pdf.ln(16)
        pdf.cell(130, 5, "Podpis pracovníka: ______________________")
        pdf.cell(0, 5, "Podpis zamestnávateľa: ______________________")
    return bytes(pdf.output())
