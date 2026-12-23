"""PDF schválenej objednávky pre dodávateľa."""

from .diary_pdf import _Pdf
from .invoice_pdf import _n, _party
from .project_report import draw_logo
from .schemas_procurement import OrderDetail, PoStatus


def build_order_pdf(o: OrderDetail, org: dict, supplier: dict, logo: bytes | None) -> bytes:
    title = f"Objednávka {o.number}" if o.number else "Objednávka – návrh"
    pdf = _Pdf(title, org["name"])
    pdf.alias_nb_pages()
    pdf.add_page()
    draw_logo(pdf, logo, max_w=50, max_h=20)
    pdf.set_font("DejaVu", "B", 17)
    pdf.multi_cell(0, 9, title, new_x="LMARGIN", new_y="NEXT")
    if o.status in (PoStatus.draft, PoStatus.submitted, PoStatus.cancelled):
        pdf.set_font("DejaVu", "B", 10)
        pdf.set_text_color(185, 28, 28)
        pdf.multi_cell(
            0,
            6,
            f"STORNOVANÁ – {o.cancel_reason or ''}" if o.status == PoStatus.cancelled else "NÁVRH – zatiaľ neschválená",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_text_color(0)
    pdf.ln(4)
    y, half = pdf.get_y(), pdf.epw / 2 - 4
    town = " ".join(filter(None, [org.get("postal_code"), org.get("city")]))
    bottom = max(
        _party(
            pdf,
            pdf.l_margin,
            y,
            half,
            "Objednávateľ",
            org["name"],
            [
                org.get("street"),
                town,
                f"IČO: {org['ico']}",
                org.get("dic") and f"DIČ: {org['dic']}",
                org.get("ic_dph") and f"IČ DPH: {org['ic_dph']}",
                " · ".join(filter(None, [org.get("email"), org.get("phone")])),
            ],
        ),
        _party(
            pdf,
            pdf.l_margin + half + 8,
            y,
            half,
            "Dodávateľ",
            supplier["name"],
            [
                supplier.get("address"),
                supplier.get("ico") and f"IČO: {supplier['ico']}",
                supplier.get("dic") and f"DIČ: {supplier['dic']}",
                supplier.get("ic_dph") and f"IČ DPH: {supplier['ic_dph']}",
                supplier.get("contact_person"),
                " · ".join(filter(None, [supplier.get("email"), supplier.get("phone")])),
            ],
        ),
    )
    pdf.set_y(bottom + 4)
    for label, value in (
        ("Predmet", o.title),
        ("Schválená", o.approved_at and o.approved_at.strftime("%d.%m.%Y")),
        ("Termín dodania", o.delivery_date and o.delivery_date.strftime("%d.%m.%Y")),
        ("Miesto dodania", o.delivery_address),
        ("Stavba", " ".join(filter(None, [o.project_number, o.project_name]))),
        ("Objednal", o.submitted_by_name),
    ):
        if value:
            pdf.set_font("DejaVu", "", 9)
            pdf.cell(42, 5, label + ":")
            pdf.set_font("DejaVu", "B", 9)
            pdf.multi_cell(0, 5, value, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("DejaVu", "", 8.5)
    pdf.set_draw_color(200)
    with pdf.table(
        col_widths=(74, 26, 28, 16, 36),
        text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"),
        borders_layout="HORIZONTAL_LINES",
        line_height=5.5,
        padding=(0.6, 1),
    ) as table:
        for cells in [
            ("Popis", "Množstvo", "Cena za MJ", "DPH", f"Bez DPH ({o.currency})"),
            *(
                (
                    ln.description,
                    f"{_n(ln.quantity, 4, 0)} {ln.unit}",
                    _n(ln.unit_price, 4),
                    f"{ln.vat_rate.normalize():f} %",
                    _n(ln.net_amount),
                )
                for ln in o.lines
            ),
        ]:
            row = table.row()
            for c in cells:
                row.cell(c)
    pdf.ln(4)
    if pdf.get_y() + 30 > pdf.h - pdf.b_margin:
        pdf.add_page()
    pdf.set_font("DejaVu", "", 9)
    pdf.cell(
        0,
        5,
        f"Spolu bez DPH: {_n(o.total_net)} {o.currency} · DPH: {_n(o.total_vat)} {o.currency}",
        align="R",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_font("DejaVu", "B", 13)
    pdf.cell(0, 8, f"Spolu s DPH: {_n(o.total_gross)} {o.currency}", align="R", new_x="LMARGIN", new_y="NEXT")
    if o.note:
        pdf.ln(3)
        pdf.set_font("DejaVu", "", 9)
        pdf.multi_cell(0, 5, f"Poznámka: {o.note}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("DejaVu", "", 8.5)
    pdf.set_text_color(90)
    pdf.multi_cell(
        0, 4.5, f"Na dodacom liste a faktúre uveďte číslo objednávky{' ' + o.number if o.number else ''}.", new_x="LMARGIN", new_y="NEXT"
    )
    return bytes(pdf.output())
