"""Etapa 24: report stavby do XLSX a PDF. Iba výpis údajov z aplikácie – nič sa nedopočítava ani neodhaduje.

Vstup je slovník z `routers/reports.py`; obsahuje iba časti, ktoré používateľ smie vidieť.
"""
import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

FONTS = Path(__file__).parent / "fonts"
TZ = ZoneInfo("Europe/Bratislava")
NOTE = ("Report je výpis údajov evidovaných v aplikácii ku dňu vytvorenia. Obsahuje iba časti, na ktoré má autor reportu oprávnenie. "
        "Nie je účtovným dokladom ani posudkom; prognózy sú orientačné.")

ACTIVITY = {"new": "nová", "ready": "pripravená", "waiting_material": "čaká na materiál", "in_progress": "prebieha",
            "paused": "pozastavená",
            "review": "na kontrole", "done": "hotová", "cancelled": "zrušená"}
ISSUE = {"open": "otvorený", "resolved": "odstránený – čaká na overenie", "verified": "overený", "cancelled": "zrušený"}
SEVERITY = {"low": "nízka", "medium": "stredná", "high": "vysoká", "critical": "kritická"}
INVOICE = {"draft": "návrh", "approved": "schválená", "cancelled": "stornovaná"}
DIRECTION = {"issued": "vystavená", "received": "prijatá"}
PROJECT = {"preparation": "príprava", "offer": "ponuka", "approved": "schválená", "contracted": "zazmluvnená", "ready": "pripravená",
           "in_progress": "realizácia", "suspended": "pozastavená", "completed": "dokončená", "handed_over": "odovzdaná",
           "warranty": "záruka", "closed": "uzavretá", "cancelled": "zrušená"}


def money(v, cur: str = "EUR") -> str:
    if v is None:
        return "—"
    q = Decimal(v).quantize(Decimal("0.01"))
    sign = "−" if q < 0 else ""
    whole, frac = f"{abs(q):.2f}".split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return f"{sign}{' '.join(groups)},{frac} {'€' if cur == 'EUR' else cur}"


def num(v, digits: int = 2) -> str:
    if v is None:
        return "—"
    s = f"{Decimal(v):.{digits}f}".replace(".", ",")
    return s.rstrip("0").rstrip(",") if "," in s else s


def d(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, str):
        v = date.fromisoformat(v[:10])
    return v.strftime("%d.%m.%Y")


def _dt(v: datetime) -> str:
    return v.astimezone(TZ).strftime("%d.%m.%Y %H:%M")


def sections(r: dict) -> list[tuple[str, list[tuple[str, str]], list[str], list[list]]]:
    """Spoločný obsah pre XLSX aj PDF: (názov, kľúčové údaje, hlavička tabuľky, riadky). Hodnoty sú už naformátované texty
    alebo čísla (Decimal/int) pre XLSX."""
    p, cur = r["project"], r["project"]["currency"]
    out = []
    kv = [("Číslo stavby", p["project_number"]), ("Názov", p["name"]), ("Stav", PROJECT.get(p["status"], p["status"])),
          ("Objednávateľ", p.get("client_name") or "—"), ("Adresa", p.get("site_address") or "—"),
          ("Začiatok – koniec (zmluvne)", f"{d(p.get('start_date'))} – {d(p.get('end_date'))}")]
    if "economics" in r:
        kv.append(("Zmluvná cena", money(p.get("contract_value"), cur)))
    kv += [("Report vytvoril", r["generated_by"] or "—"), ("Vytvorené", _dt(r["generated_at"]))]
    if r["hidden"]:
        kv.append(("Nezahrnuté (bez oprávnenia)", ", ".join(r["hidden"])))
    out.append(("Prehľad", kv, [], []))

    if (e := r.get("economics")) is not None:
        kv = [("Plánované náklady (schválený rozpočet)", money(e["planned_cost"], cur)), ("Skutočné náklady", money(e["actual_cost"], cur)),
              ("Čerpanie rozpočtu", f"{num(e['budget_consumption_pct'], 1)} %" if e["budget_consumption_pct"] is not None else "—"),
              ("Náklady mimo rozpočtu", money(e["unbudgeted_cost"], cur)),
              ("Plánovaná marža", money(e["planned_margin"], cur)),
              ("Prognóza nákladov (orientačná)", money(e["forecast_cost"], cur)),
              ("Prognóza marže (orientačná)", money(e["forecast_margin"], cur))]
        if e["approved_budget_id"] is None:
            kv.append(("Upozornenie", "Stavba nemá schválený rozpočet – plán nákladov nie je k dispozícii."))
        rows = [[i["code"], i["name"] or "", i["planned_cost"], i["actual_cost"], i["variance"],
                 i["consumption_pct"] if i["consumption_pct"] is not None else "", "áno" if i["in_budget"] else "nie"]
                for i in sorted(e["items"], key=lambda i: i["variance"])]
        out.append(("Ekonomika", kv, ["Kód", "Položka", "Plán", "Skutočnosť", "Rozdiel", "Čerpanie %", "V rozpočte"], rows))

    if (s := r.get("schedule")) is not None:
        acts = s["activities"]
        crit = set(map(str, s["critical_path"]))
        kv = [("Postup (vážený)", f"{num(s['progress_pct'], 1)} %" if s["progress_pct"] is not None else "—"),
              ("Plánovaný začiatok – koniec", f"{d(s['project_start'])} – {d(s['project_finish'])}"),
              ("Činnosti", str(len(acts))), ("Hotové", str(sum(a["status"] == "done" for a in acts))),
              ("Po termíne", str(s["overdue"])), ("Konflikty závislostí", str(s["conflicts"]))]
        rows = [[a["code"] or "", a["name"], d(a["start_date"]), d(a["end_date"]), a["progress_pct"],
                 ACTIVITY.get(a["status"], a["status"]),
                 "áno" if str(a["id"]) in crit else "", a["responsible_name"] or ""] for a in acts]
        out.append(("Harmonogram", kv, ["Kód", "Činnosť", "Začiatok", "Koniec", "Hotovo %", "Stav", "Kritická", "Zodpovedá"], rows))

    if (q := r.get("quality")) is not None:
        kv = [("Otvorené nedostatky", str(q["open_issues"])), ("Po termíne", str(q["overdue_issues"])),
              ("Kritické otvorené", str(q["critical_issues"])), ("Kontroly", str(len(q["inspections"])))]
        rows = [[i["title"], SEVERITY.get(i["severity"], i["severity"]), i["location"] or "",
                 i["responsible_name"] or i["responsible_supplier_name"] or "",
                 d(i["due_date"]), ISSUE.get(i["status"], i["status"]) + (" (po termíne)" if i["overdue"] else "")]
                for i in q["issues"] if i["status"] in ("open", "resolved")]
        out.append(("Nedostatky", kv, ["Nedostatok", "Závažnosť", "Miesto", "Zodpovedá", "Termín", "Stav"], rows))

    if (inv := r.get("invoices")) is not None:
        live = [i for i in inv if i["status"] == "approved"]
        today = r["generated_at"].astimezone(TZ).date()
        def tot(direction, key):
            return sum((Decimal(i[key]) for i in live if i["direction"] == direction), Decimal(0))
        kv = [("Vystavené faktúry (schválené)", money(tot("issued", "total_gross"), cur)),
              ("Neuhradené vystavené", money(tot("issued", "remaining"), cur)),
              ("Prijaté faktúry (schválené)", money(tot("received", "total_gross"), cur)),
              ("Neuhradené prijaté", money(tot("received", "remaining"), cur)),
              ("Po splatnosti", str(sum(1 for i in live if Decimal(i["remaining"]) > 0 and i["due_date"] < today))),
              ("Návrhy (neschválené)", str(sum(i["status"] == "draft" for i in inv)))]
        rows = [[DIRECTION.get(i["direction"], i["direction"]), i["number"] or "", i["partner_name"], d(i["issue_date"]), d(i["due_date"]),
                 i["total_gross"], i["remaining"], INVOICE.get(i["status"], i["status"])] for i in inv]
        out.append(("Faktúry", kv, ["Druh", "Číslo", "Partner", "Vystavená", "Splatnosť", "Spolu s DPH", "Zostáva", "Stav"], rows))

    if (di := r.get("diary")) is not None:
        kv = [("Obdobie", f"{d(r['diary_from'])} – {d(r['generated_at'].date())}"), ("Záznamy", str(len(di))),
              ("Podpísané", str(sum(e["status"] == "signed" for e in di))), ("Nepodpísané", str(sum(e["status"] != "signed" for e in di))),
              ("Pracovníci spolu (súčet za dni)", str(sum(e["workers_count"] or 0 for e in di)))]
        rows = [[d(e["entry_date"]), e["workers_count"] if e["workers_count"] is not None else "", e["work_description"][:300],
                 "podpísaný" if e["status"] == "signed" else "rozpracovaný", e["author_name"] or ""] for e in di]
        out.append(("Denník (30 dní)", kv, ["Dátum", "Pracovníci", "Práce", "Stav", "Zapísal"], rows))
    return out


def to_xlsx(r: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    bold, head = Font(bold=True), PatternFill("solid", fgColor="E2E8F0")
    for title, kv, header, rows in sections(r):
        ws = wb.create_sheet(title[:31])
        ws.append([f"{r['project']['project_number']} – {r['project']['name']}: {title}"])
        ws["A1"].font = Font(bold=True, size=13)
        ws.append([])
        for k, v in kv:
            ws.append([k, v])
            ws.cell(ws.max_row, 1).font = bold
        if header:
            ws.append([])
            ws.append(header)
            for c in ws[ws.max_row]:
                c.font, c.fill = bold, head
            first = ws.max_row + 1
            for row in rows:
                ws.append([float(v) if isinstance(v, Decimal) else v for v in row])
            for row in ws.iter_rows(min_row=first, max_row=ws.max_row):
                for c in row:
                    if isinstance(c.value, float):
                        c.number_format = "#,##0.00"
            ws.freeze_panes = ws.cell(first, 1)
        ws.append([])
        ws.append([NOTE])
        ws.cell(ws.max_row, 1).alignment = Alignment(wrap_text=False)
        ws.cell(ws.max_row, 1).font = Font(italic=True, color="64748B")
        ws.column_dimensions["A"].width = 34
        for col in "BCDEFGH":
            ws.column_dimensions[col].width = 18
        if header and len(header) > 1:
            ws.column_dimensions["B"].width = 42
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def draw_logo(pdf, logo: bytes | None, max_w: float, max_h: float) -> None:
    """Logo firmy vpravo hore na prvej strane (ak je nahraté). Chybný obrázok export nezhodí."""
    if not logo:
        return
    from PIL import Image

    try:
        with Image.open(io.BytesIO(logo)) as im:
            w, h = im.size
        scale = min(max_w / w, max_h / h)
        pdf.image(io.BytesIO(logo), x=pdf.w - pdf.r_margin - w * scale, y=pdf.t_margin, w=w * scale, h=h * scale)
        pdf.set_y(max(pdf.get_y(), pdf.t_margin + h * scale + 2))   # nadpis pod logom, aby sa neprekrývali
    except Exception:  # noqa: BLE001
        return


def to_pdf(r: dict) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    title = f"{r['project']['project_number']} – {r['project']['name']}"

    class Pdf(FPDF):
        def header(self):
            self.set_font("DejaVu", "", 8)
            self.set_text_color(110)
            self.cell(0, 5, f"Report stavby · {title}", new_x="LMARGIN", new_y="NEXT")
            self.ln(1)
            self.set_text_color(0)

        def footer(self):
            self.set_y(-12)
            self.set_font("DejaVu", "", 7)
            self.set_text_color(120)
            self.cell(0, 5, f"Vytvorené {_dt(r['generated_at'])} · strana {self.page_no()}/{{nb}}", align="R")

    pdf = Pdf(format="A4", orientation="L")
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()
    draw_logo(pdf, r.get("logo"), max_w=55, max_h=18)
    pdf.set_font("DejaVu", "B", 16)
    pdf.cell(0, 9, f"Report stavby: {title}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 8)
    pdf.set_text_color(100)
    pdf.multi_cell(0, 4, NOTE, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    cur = r["project"]["currency"]
    for name, kv, header, rows in sections(r):
        if pdf.get_y() > pdf.h - 60:     # nadpis časti nezostane sám na konci strany
            pdf.add_page()
        else:
            pdf.ln(4)
        pdf.set_font("DejaVu", "B", 12)
        pdf.cell(0, 7, name, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("DejaVu", "", 9)
        with pdf.table(col_widths=(95, 178), first_row_as_headings=False, borders_layout="HORIZONTAL_LINES",
                       line_height=5.5, text_align="LEFT") as t:
            for k, v in kv:
                row = t.row()
                row.cell(k, style=FontFace(emphasis="BOLD"))
                row.cell(str(v))
        if header:
            pdf.ln(2)
            if not rows:
                pdf.set_font("DejaVu", "", 9)
                pdf.cell(0, 6, "Bez záznamov.", new_x="LMARGIN", new_y="NEXT")
                continue
            pdf.set_font("DejaVu", "", 7.5)
            money_cols = {"Plán", "Skutočnosť", "Rozdiel", "Spolu s DPH", "Zostáva"}
            wide = {"Položka", "Činnosť", "Nedostatok", "Partner", "Práce"}
            widths = tuple(3 if h in wide else 1 for h in header)
            with pdf.table(headings_style=FontFace(emphasis="BOLD", fill_color=(226, 232, 240)), line_height=4.6,
                           borders_layout="SINGLE_TOP_LINE", text_align="LEFT", col_widths=widths) as t:
                hr = t.row()
                for h in header:
                    hr.cell(h)
                for data in rows[:400]:
                    row = t.row()
                    for h, v in zip(header, data, strict=True):
                        if isinstance(v, Decimal):
                            v = money(v, cur) if h in money_cols else num(v, 1)
                        row.cell(str(v))
            if len(rows) > 400:
                pdf.set_font("DejaVu", "", 8)
                pdf.cell(0, 6, f"… a ďalších {len(rows) - 400} riadkov (úplný zoznam je v XLSX).", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
