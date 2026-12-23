"""PDF vydanej faktúry s pečiatkou firmy a vlastnoručným podpisom."""
import base64
import io
from decimal import Decimal

from . import pay_by_square
from .diary_pdf import _Pdf
from .images import draw_fit
from .project_report import draw_logo
from .schemas_finance import InvoiceDetail, InvoiceStatus, VatMode

VAT_NOTE = {VatMode.reverse_charge: "Prenesenie daňovej povinnosti.", VatMode.exempt: "Dodanie je oslobodené od dane."}
MARKS_H = 46.0


def _n(v: Decimal, places: int = 2, keep: int = 2) -> str:
    """Slovenský zápis čísla: 1 234,50. Za desatinnou čiarkou zostane aspoň `keep` miest, ďalšie nuly sa vynechajú."""
    head, tail = f"{v:,.{places}f}".replace(",", "\u00a0").split(".")
    tail = tail.rstrip("0").ljust(keep, "0")
    return f"{head},{tail}" if tail else head


def _party(pdf: _Pdf, x: float, y: float, w: float, title: str, name: str, lines: list[str]) -> float:
    pdf.set_xy(x, y)
    pdf.set_text_color(110)
    pdf.set_font("DejaVu", "", 8)
    pdf.cell(w, 5, title)
    pdf.set_text_color(0)
    pdf.set_xy(x, y + 5)
    pdf.set_font("DejaVu", "B", 10)
    pdf.multi_cell(w, 5, name, align="L", new_x="LEFT", new_y="NEXT")
    pdf.set_font("DejaVu", "", 9)
    for line in filter(None, lines):
        pdf.multi_cell(w, 4.6, line, align="L", new_x="LEFT", new_y="NEXT")
    return pdf.get_y()


def build_invoice_pdf(inv: InvoiceDetail, org: dict, logo: bytes | None) -> bytes:
    cur = inv.currency
    title = f"Faktúra {inv.number}" if inv.number else "Faktúra – návrh"
    pdf = _Pdf(title, org["name"])
    pdf.alias_nb_pages()
    pdf.add_page()
    draw_logo(pdf, logo, max_w=50, max_h=20)
    pdf.set_font("DejaVu", "B", 17)
    pdf.multi_cell(0, 9, title, new_x="LMARGIN", new_y="NEXT")
    if inv.status != InvoiceStatus.approved:
        pdf.set_font("DejaVu", "B", 10)
        pdf.set_text_color(185, 28, 28)
        pdf.multi_cell(0, 6, f"STORNOVANÁ – {inv.cancel_reason or ''}" if inv.status == InvoiceStatus.cancelled
                       else "NÁVRH – nie je daňovým dokladom", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)
    pdf.ln(4)

    y, half = pdf.get_y(), pdf.epw / 2 - 4
    town = " ".join(filter(None, [org.get("postal_code"), org.get("city")]))
    bottom = max(
        _party(pdf, pdf.l_margin, y, half, "Dodávateľ", org["name"], [
            org.get("street"), town, f"IČO: {org['ico']}", org.get("dic") and f"DIČ: {org['dic']}",
            org.get("ic_dph") and f"IČ DPH: {org['ic_dph']}", " · ".join(filter(None, [org.get("email"), org.get("phone")]))]),
        _party(pdf, pdf.l_margin + half + 8, y, half, "Odberateľ", inv.partner_name, [
            inv.partner_address, inv.partner_ico and f"IČO: {inv.partner_ico}", inv.partner_dic and f"DIČ: {inv.partner_dic}",
            inv.partner_ic_dph and f"IČ DPH: {inv.partner_ic_dph}"]))
    pdf.set_y(bottom + 4)

    iban = org.get("bank_iban")
    facts = [("Dátum vystavenia", inv.issue_date.strftime("%d.%m.%Y")), ("Dátum dodania", inv.tax_point_date.strftime("%d.%m.%Y")),
             ("Dátum splatnosti", inv.due_date.strftime("%d.%m.%Y")), ("Variabilný symbol", inv.variable_symbol),
             ("IBAN", iban and " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))), ("SWIFT", org.get("bank_swift")),
             ("Stavba", " ".join(filter(None, [inv.project_number, inv.project_name])))]
    for label, value in facts:
        if value:
            pdf.set_font("DejaVu", "", 9)
            pdf.cell(42, 5, label + ":")
            pdf.set_font("DejaVu", "B", 9)
            pdf.multi_cell(0, 5, value, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    pdf.set_font("DejaVu", "", 8.5)
    pdf.set_draw_color(200)
    with pdf.table(col_widths=(74, 26, 28, 16, 36), text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"),
                   borders_layout="HORIZONTAL_LINES", line_height=5.5, padding=(0.6, 1)) as table:
        head = table.row()
        for h in ("Popis", "Množstvo", "Cena za MJ", "DPH", f"Bez DPH ({cur})"):
            head.cell(h)
        for ln in inv.lines:
            row = table.row()
            for c in (ln.description, f"{_n(ln.quantity, 4, 0)} {ln.unit}", _n(ln.unit_price, 4), f"{ln.vat_rate.normalize():f} %",
                      _n(ln.net_amount)):
                row.cell(c)
    pdf.ln(4)

    # Rekapitulácia, súčet a podpis zostanú spolu na jednej strane.
    if pdf.get_y() + 5 * (len(inv.vat_summary) + 2) + 22 + MARKS_H > pdf.h - pdf.b_margin:
        pdf.add_page()

    def total_row(cells: tuple[str, str, str], bold: bool = False) -> None:
        pdf.set_x(pdf.w - pdf.r_margin - 100)
        pdf.set_font("DejaVu", "B" if bold else "", 9)
        pdf.cell(32, 5, cells[0])
        pdf.cell(34, 5, cells[1], align="R")
        pdf.cell(34, 5, cells[2], align="R", new_x="LMARGIN", new_y="NEXT")

    total_row(("Sadzba DPH", f"Základ ({cur})", f"DPH ({cur})"), bold=True)
    for v in inv.vat_summary:
        total_row((f"{v.vat_rate.normalize():f} %", _n(v.net), _n(v.vat)))
    total_row(("Spolu", _n(inv.total_net), _n(inv.total_vat)), bold=True)
    pdf.ln(2)
    pdf.set_font("DejaVu", "B", 13)
    pdf.cell(0, 8, f"K úhrade: {_n(inv.total_gross)} {cur}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 9)
    if inv.vat_mode in VAT_NOTE:
        pdf.multi_cell(0, 5, VAT_NOTE[inv.vat_mode], new_x="LMARGIN", new_y="NEXT")

    remaining = inv.total_gross - inv.paid_amount
    if iban and inv.status == InvoiceStatus.approved and remaining > 0:
        y = pdf.get_y() + 3
        code = pay_by_square.encode(amount=remaining, currency=cur, iban=iban, swift=org.get("bank_swift"), due=inv.due_date,
                                    variable_symbol=inv.variable_symbol, note=f"Faktúra {inv.number}", beneficiary=org["name"])
        pdf.image(io.BytesIO(pay_by_square.qr_png(code)), x=pdf.l_margin, y=y, w=32, h=32)
        pdf.set_xy(pdf.l_margin, y + 33)
        pdf.set_font("DejaVu", "", 7.5)
        pdf.cell(60, 4, "PAY by square: zaplaťte cez aplikáciu banky")
        pdf.set_y(y - 3)
        qr_bottom = y + 38
    else:
        qr_bottom = 0

    if inv.marks:
        x, y = pdf.w - pdf.r_margin - 88, pdf.get_y() + 3
        stamp, sig = (base64.b64decode(v) if v else None for v in (inv.marks.stamp, inv.marks.signature))
        draw_fit(pdf, stamp, x, y, 50, 30)
        draw_fit(pdf, sig, x + (42 if stamp else 16), y + (9 if stamp else 5), 46 if stamp else 54, 21)
        pdf.line(x, y + 32, x + 88, y + 32)
        pdf.set_xy(x, y + 33)
        pdf.set_font("DejaVu", "", 8)
        label = "Pečiatka a podpis" if stamp and sig else "Pečiatka" if stamp else "Podpis"
        name = f": {inv.marks.created_by_name}" if sig and inv.marks.created_by_name else ""
        pdf.multi_cell(88, 4.5, label + name, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(pdf.get_y(), qr_bottom))
    if inv.note:
        pdf.ln(4)
        pdf.set_font("DejaVu", "", 9)
        pdf.multi_cell(0, 5, inv.note, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
