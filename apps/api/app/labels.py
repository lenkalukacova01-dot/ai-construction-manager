# ruff: noqa: E501 – rozloženie dokladu
"""QR etikety a skladové doklady v PDF. QR nesie iba adresu aplikácie a náhodný token, žiadne údaje o položke."""
import io
from dataclasses import dataclass
from typing import Any

import segno
from fpdf import FPDF

from .diary_pdf import FONTS

A4 = (210.0, 297.0)
MM_PT = 0.3528      # výška písma 1 pt v milimetroch


@dataclass(frozen=True)
class Layout:
    """Rozmery v milimetroch. `thermal` = jedna etiketa na stranu s rozmerom etikety."""
    printer: str
    width: float
    height: float
    margin_top: float = 0
    margin_left: float = 0
    gap_x: float = 0
    gap_y: float = 0
    skip: int = 0
    border: bool = False

    @property
    def grid(self) -> tuple[int, int]:
        if self.printer == "thermal":
            return 1, 1
        cols = int((A4[0] - self.margin_left + self.gap_x + 0.01) // (self.width + self.gap_x))
        rows = int((A4[1] - self.margin_top + self.gap_y + 0.01) // (self.height + self.gap_y))
        return max(cols, 0), max(rows, 0)

    def pages(self, count: int) -> int:
        cols, rows = self.grid
        per_page = cols * rows
        if not per_page or not count:
            return 0
        skip = 0 if self.printer == "thermal" else self.skip % per_page
        return -(-(count + skip) // per_page)


def qr_uri(url: str) -> str:
    """QR kód ako malý SVG obrázok na zobrazenie v aplikácii."""
    return segno.make(url, error="m", micro=False).svg_data_uri(scale=4, border=2)


def _pdf(size: Any) -> FPDF:
    pdf = FPDF(unit="mm", format=size)
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0, 0)
    return pdf


def draw_qr(pdf: FPDF, url: str, x: float, y: float, size: float) -> None:
    """QR kreslí vektorovo (ostré aj na termotlačiarni) s povinným bielym okrajom 4 moduly."""
    matrix = [bytes(row) for row in segno.make(url, error="m", micro=False).matrix]
    step = size / (len(matrix) + 8)
    pdf.set_fill_color(0)
    for r, row in enumerate(matrix):
        c = 0
        while c < len(row):
            if not row[c]:
                c += 1
                continue
            start = c
            while c < len(row) and row[c]:
                c += 1
            pdf.rect(x + (start + 4) * step, y + (r + 4) * step, (c - start) * step, step, style="F")


def _wrap(pdf: FPDF, text: str, width: float, lines: int) -> list[str]:
    out: list[str] = []
    line = ""
    words = text.split()
    while words:
        word = words.pop(0)
        test = f"{line} {word}".strip()
        if pdf.get_string_width(test) <= width:
            line = test
            continue
        if not line:                       # slovo dlhšie ako riadok
            cut = len(word)
            while cut > 1 and pdf.get_string_width(word[:cut]) > width:
                cut -= 1
            line, rest = word[:cut], word[cut:]
            if rest:
                words.insert(0, rest)
        else:
            words.insert(0, word)
        out.append(line)
        line = ""
    if line:
        out.append(line)
    if len(out) > lines:
        last = out[lines - 1]
        while last and pdf.get_string_width(last + "…") > width:
            last = last[:-1]
        out = [*out[: lines - 1], last.rstrip() + "…"]
    return out


def _label(pdf: FPDF, item: dict, x: float, y: float, w: float, h: float) -> None:
    pad = min(2.0, h * 0.06)
    portrait = h > w * 1.15
    qr = min(w - 2 * pad, h * 0.62) if portrait else min(h - 2 * pad, w * 0.5)
    draw_qr(pdf, item["url"], x + (w - qr) / 2 if portrait else x + pad, y + pad, qr)
    tx, ty = (x + pad, y + pad + qr) if portrait else (x + pad + qr + 0.5, y + pad)
    tw, th = (w - 2 * pad, h - 2 * pad - qr) if portrait else (w - 2 * pad - qr - 0.5, h - 2 * pad)
    # Písmo podľa výšky textovej časti; riadky: názov (najviac 2 až 3), kód, umiestnenie, jednotka.
    size = max(4.0, min(11.0, th / 6.2 / MM_PT, tw / 9 / MM_PT * 1.6))
    line_h = size * MM_PT * 1.2
    room = max(int(th // line_h), 1)
    tail = [("B", item["code"])]
    if item.get("place"):
        tail.append(("", item["place"]))
    if item.get("unit"):
        tail.append(("", f"MJ: {item['unit']}"))
    tail = tail[: max(room - 1, 1)]
    pdf.set_font("DejaVu", "B", size)
    rows = [("B", t) for t in _wrap(pdf, item["name"], tw, max(1, min(3, room - len(tail))))]
    for style, text in [*rows, *tail]:
        pdf.set_font("DejaVu", style, size)
        pdf.set_xy(tx, ty)
        pdf.cell(tw, line_h, _wrap(pdf, text, tw, 1)[0] if text else "")
        ty += line_h


def labels_pdf(items: list[dict], layout: Layout) -> bytes:
    """`items`: url, name, code, place, unit. Poradie etikiet je poradie zoznamu."""
    thermal = layout.printer == "thermal"
    pdf = _pdf((layout.width, layout.height) if thermal else "A4")
    pdf.set_title("QR etikety")
    cols, rows = layout.grid
    per_page = cols * rows
    slot = 0 if thermal else layout.skip % per_page
    page = -1
    for item in items:
        if slot // per_page != page:
            pdf.add_page()
            page = slot // per_page
        r, c = divmod(slot % per_page, cols)
        x = 0 if thermal else layout.margin_left + c * (layout.width + layout.gap_x)
        y = 0 if thermal else layout.margin_top + r * (layout.height + layout.gap_y)
        if layout.border:
            pdf.set_draw_color(190)
            pdf.set_line_width(0.1)
            pdf.rect(x, y, layout.width, layout.height)
        _label(pdf, item, x, y, layout.width, layout.height)
        slot += 1
    return bytes(pdf.output())


KIND = {"receipt": "Príjemka", "issue": "Výdajka", "transfer": "Presunka", "return": "Vratka", "writeoff": "Odpisový doklad",
        "complaint": "Reklamačný doklad", "adjustment": "Inventúrny doklad"}


def _num(v: Any, places: int | None = None) -> str:
    text = f"{v:,.{places}f}" if places is not None else f"{v.normalize():,f}"
    return text.replace(",", "\u00a0").replace(".", ",")


def document_pdf(org: dict, rows: list[dict]) -> bytes:
    """Doklad k pohybu; presun má dva riadky (výdaj a príjem)."""
    m = rows[0]
    pdf = _pdf("A4")
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 15)
    pdf.cell(0, 9, f"{KIND[m['kind']]} {m['doc_no'] or ''}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 9)
    pdf.cell(0, 5, f"{org['name']}" + (f", IČO {org['ico']}" if org.get("ico") else ""), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    to = rows[1] if len(rows) > 1 else None

    def place(r: dict) -> str:
        return " / ".join(x for x in (r["warehouse_name"], r["location_code"]) if x)

    info = [("Dátum", m["movement_date"].strftime("%d.%m.%Y")), ("Sklad / pozícia", place(m)), ("Do skladu / pozície", place(to) if to else None),
            ("Stavba", m["project"]), ("Dodávateľ", m["supplier_name"]), ("Číslo dokladu", m["document_number"]), ("Prevzal", m["person_name"]),
            ("Vozidlo", m["vehicle_code"]), ("Dôvod", m["reason"]), ("Poznámka", m["note"]), ("Zapísal", m["author_name"])]
    for label, value in info:
        if value:
            pdf.set_font("DejaVu", "", 9)
            pdf.cell(42, 6, label)
            pdf.set_font("DejaVu", "B", 9)
            pdf.multi_cell(0, 6, str(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    widths = (30, 66, 26, 26, 32)
    for i, head in enumerate(("Kód", "Názov", "Množstvo", "Cena/MJ", f"Spolu {m['currency']}")):
        pdf.set_font("DejaVu", "B", 9)
        pdf.cell(widths[i], 7, head, border="B", align="R" if i > 1 else "L")
    pdf.ln()
    pdf.set_font("DejaVu", "", 9)
    cells = (m["material_code"], _wrap(pdf, m["material_name"], 64, 1)[0], f"{_num(abs(m['quantity']))} {m['unit']}", _num(m["unit_cost"], 4), _num(abs(m["amount"]), 2))
    for i, text in enumerate(cells):
        pdf.cell(widths[i], 8, text, border="B", align="R" if i > 1 else "L")
    pdf.ln(30)
    for i, who in enumerate(("Vydal / zapísal", "Prevzal")):
        pdf.set_x(20 + i * 95)
        pdf.cell(75, 6, who, border="T", align="C")
    if m["confirmed_at"]:
        pdf.ln(12)
        pdf.set_x(15)
        pdf.cell(0, 6, f"Prevzatie potvrdené v aplikácii: {m['confirmed_by_name']}, {m['confirmed_local']}")
    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()
