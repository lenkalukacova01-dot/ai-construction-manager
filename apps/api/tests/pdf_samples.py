"""Vzorové PDF pre testy AI čítania (fpdf2 s písmom DejaVu kvôli diakritike)."""
from pathlib import Path

from fpdf import FPDF

FONTS = Path(__file__).resolve().parents[1] / "app" / "fonts"

def make_pdf(pages: list[list[str]]) -> bytes:
    pdf = FPDF()
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.set_font("DejaVu", size=11)
    for lines in pages:
        pdf.add_page()
        for line in lines:
            pdf.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())

def scan_pdf() -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_fill_color(40, 40, 40)
    pdf.rect(20, 20, 120, 15, style="F")
    pdf.rect(20, 45, 90, 8, style="F")
    return bytes(pdf.output())

TECH = [["TECHNICKÁ SPRÁVA – STATICKÝ VÝPOČET",
         "Nosná konštrukcia: železobetónový skelet, stropné dosky hrúbky 220 mm.",
         "Betón C30/37, stupeň vplyvu prostredia XC1, výstuž B500B.",
         "Úžitkové zaťaženie stropov 3,0 kN/m2.",
         "Zastavaná plocha: 512,40 m2",
         "Požiarna odolnosť stropov REI 60.",
         "±0,000 = 215,350 m n. m."],
        ["Základy", "Základové pásy z betónu C25/30 XC2, výstuž B500B."]]

LINES = ["Betón C25/30 XC2 8 m3 112,50 23 % 900,00", "Čerpanie betónu 2 hod 50,00 23 % 100,00"]


def invoice(own_ico, sup_ico, sup_iban, number="2026-0457", order_ref=None, net="1 000,00", lines=None):
    items = lines
    lines = ["FAKTÚRA - DAŇOVÝ DOKLAD", f"Číslo faktúry: {number}",
             "Dodávateľ: Betón Plus s.r.o.",
             f"IČO: {sup_ico}  DIČ: 2021987654  IČ DPH: SK2021987654",
             f"IBAN: {' '.join(sup_iban[i:i+4] for i in range(0, len(sup_iban), 4))}",
             f"Odberateľ: Stavby s.r.o.  IČO: {own_ico}  DIČ: 2020123456",
             "Dátum vystavenia: 05.12.2026", "Dátum dodania: 04.12.2026", "Dátum splatnosti: 19.12.2026",
             "Variabilný symbol: 20260457"]
    if order_ref:
        lines.append(f"Číslo objednávky: {order_ref}")
    lines += ["Popis Množstvo MJ Cena/MJ DPH Spolu", *(LINES if items is None else items)]
    lines += [f"Základ dane: {net} EUR", "DPH spolu: 230,00 EUR", "Celkom k úhrade: 1 230,00 EUR"]
    return make_pdf([lines])

def iban_sk(bban: str) -> str:
    num = "".join(str(int(c, 36)) for c in bban + "SK00")
    return f"SK{98 - int(num) % 97:02d}{bban}"
