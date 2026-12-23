"""PIN kódy pre pracovníkov: predvyplnená SMS alebo e-mail a zoznam na vytlačenie. Správu odosiela vlastník sám."""

import io
import re
import unicodedata
from urllib.parse import quote

from fastapi import HTTPException

from .project_report import FONTS

NOTE = "Dôverné. Zoznam po odovzdaní PIN kódov skartujte alebo zmažte."


def phone_e164(value: str) -> str:
    """Číslo v medzinárodnom tvare; bez predvoľby sa berie ako slovenské."""
    v = re.sub(r"[ ()/-]", "", value)
    if v.startswith("00"):
        v = "+" + v[2:]
    elif v.startswith("0"):
        v = "+421" + v[1:]
    elif re.fullmatch(r"9\d{8}", v):
        v = "+421" + v
    if not re.fullmatch(r"\+[1-9]\d{7,14}", v):
        raise HTTPException(422, "Telefónne číslo nie je správne. Napíšte ho napr. ako 0905 123 456.")
    return v


def _ascii(value: str) -> str:
    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()


def sms(organization: str, phone: str, pin: str) -> dict:
    """Bez diakritiky, aby sa správa zmestila do jednej SMS (160 znakov)."""
    import segno

    number = phone_e164(phone)
    text = (
        f"{_ascii(organization)[:40].strip()}: Vas PIN do dochadzky na tablete je {pin}."
        " Zadavajte ho pri prichode a odchode. Nikomu ho nehovorte."
    )
    return {
        "to": number,
        "text": text,
        "link": f"sms:{number}?&body={quote(text)}",  # „?&“ rozumie Android aj iPhone
        "qr": segno.make(f"SMSTO:{number}:{text}", error="m", micro=False).svg_data_uri(scale=4, border=2),
    }


def email(organization: str, address: str, name: str, pin: str) -> dict:
    text = (
        f"Dobrý deň, {name},\n\nváš PIN do dochádzkového panela na tablete je {pin}.\n"
        "Zadávajte ho pri príchode a odchode. Nikomu ho nehovorte. Zmeniť si ho môžete priamo na tablete.\n\n"
        f"{organization}"
    )
    subject = "PIN do dochádzkového panela"
    link = f"mailto:{quote(address, safe='@')}?subject={quote(subject)}&body={quote(text.replace(chr(10), chr(13) + chr(10)))}"
    return {"to": address, "text": text, "link": link, "qr": None}


HEAD = ["Pracovník", "Pozícia", "PIN"]


def _rows(rows: list[dict]) -> list[list[str]]:
    return [[r["employee_name"], r["position"] or "", r["pin"] or "nemá"] for r in rows]


def to_xlsx(organization: str, rows: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .attendance_report import _safe

    wb = Workbook()
    ws = wb.active
    ws.title = "PIN kódy"
    ws.append([_safe(f"{organization}: PIN kódy do dochádzky")])
    ws.append([NOTE])
    ws.append(HEAD)
    ws["A1"].font = Font(bold=True, size=13)
    for c in ws[3]:
        c.font = Font(bold=True)
    for row in _rows(rows):
        ws.append([_safe(v) for v in row])  # PIN je text, aby Excel nezahodil úvodnú nulu
        ws.cell(ws.max_row, 3).number_format = "@"
    ws.freeze_panes = "A4"
    for col, width in zip("ABC", (32, 28, 12), strict=True):
        ws.column_dimensions[col].width = width
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(organization: str, rows: list[dict]) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    pdf = FPDF(format="A4")
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 15)
    pdf.multi_cell(0, 8, "PIN kódy do dochádzky", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 9)
    pdf.multi_cell(0, 5, f"{organization}\n{NOTE}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("DejaVu", "", 11)
    with pdf.table(
        headings_style=FontFace(emphasis="BOLD", fill_color=(226, 232, 240)), line_height=8, text_align="LEFT", col_widths=(5, 4, 2)
    ) as t:  # mriežka, aby sa dali riadky rozstrihať
        for row in [HEAD, *_rows(rows)]:
            line = t.row()
            for v in row:
                line.cell(v)
    return bytes(pdf.output())
