"""PDF protokol kontroly, zmenový list a harmonogram; harmonogram aj ako kalendár (iCal)."""

import io
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from .diary_pdf import MAX_PHOTOS_PER_ENTRY, TZ, _Pdf, _thumbnail
from .images import draw_fit
from .invoice_pdf import _n
from .project_report import SEVERITY, draw_logo
from .routers.changes import ChangeDetail
from .schemas_quality import InspectionDetail, IssueDetail
from .schemas_schedule import Schedule

INSPECTION = {
    "inspection_day": "Kontrolný deň",
    "material_entry": "Vstupná kontrola materiálu",
    "structure": "Kontrola konštrukcie",
    "covered_work": "Zakrývané práce",
    "safety": "Kontrola BOZP",
    "handover": "Odovzdanie / prevzatie",
    "other": "Iná kontrola",
}
RESULT = {"ok": "vyhovuje", "nok": "NEVYHOVUJE", "na": "netýka sa", None: "nevyhodnotené"}
REASON = {
    "client_request": "Požiadavka investora",
    "design_change": "Zmena projektu",
    "unforeseen_conditions": "Nepredvídané podmienky",
    "contractor_error": "Chyba zhotoviteľa",
    "legislation": "Zmena predpisov",
    "other": "Iné",
}
CHANGE_STATUS = {"draft": "NÁVRH – zatiaľ neodoslaný na schválenie", "submitted": "Čaká na interné schválenie", "cancelled": "ZRUŠENÝ"}


def _day(v: date | datetime | None) -> str | None:
    return (v.astimezone(TZ) if isinstance(v, datetime) else v).strftime("%d.%m.%Y") if v else None


def _start(title: str, org: str, logo: bytes | None, warning: str | None = None) -> _Pdf:
    pdf = _Pdf(title, org)
    pdf.alias_nb_pages()
    pdf.add_page()
    draw_logo(pdf, logo, max_w=50, max_h=20)
    pdf.set_font("DejaVu", "B", 16)
    pdf.multi_cell(pdf.epw - (54 if logo else 0), 8, title, align="L", new_x="LMARGIN", new_y="NEXT")
    if warning:
        pdf.set_font("DejaVu", "B", 10)
        pdf.set_text_color(185, 28, 28)
        pdf.multi_cell(0, 6, warning, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)
    pdf.set_y(max(pdf.get_y() + 4, 42 if logo else 0))
    return pdf


def _facts(pdf: _Pdf, rows: list[tuple[str, str | None]]) -> None:
    for label, value in rows:
        if value:
            pdf.set_font("DejaVu", "", 9)
            pdf.cell(45, 5, label + ":")
            pdf.set_font("DejaVu", "B", 9)
            pdf.multi_cell(0, 5, value, align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)


def _text(pdf: _Pdf, title: str, text: str | None) -> None:
    if text:
        pdf.set_font("DejaVu", "B", 10)
        pdf.cell(0, 6, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("DejaVu", "", 9)
        pdf.multi_cell(0, 5, text, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)


def _table(pdf: _Pdf, widths: tuple, align: tuple, rows: list[tuple]) -> None:
    pdf.set_font("DejaVu", "", 8.5)
    pdf.set_draw_color(200)
    with pdf.table(col_widths=widths, text_align=align, borders_layout="HORIZONTAL_LINES", line_height=5.5, padding=(0.6, 1)) as table:
        for cells in rows:
            row = table.row()
            for c in cells:
                row.cell(c)
    pdf.ln(4)


def _signatures(pdf: _Pdf, labels: list[str]) -> None:
    """Miesto na podpis. Nezačne sa na konci strany, aby podpis nezostal bez čiary."""
    rows = (len(labels) + 1) // 2
    if pdf.get_y() + 24 * rows > pdf.h - pdf.b_margin:
        pdf.add_page()
    half = pdf.epw / 2 - 5
    y = pdf.get_y()
    pdf.set_draw_color(120)
    pdf.set_font("DejaVu", "", 8.5)
    for n, label in enumerate(labels):
        x, top = pdf.l_margin + (n % 2) * (half + 10), y + (n // 2) * 24
        pdf.line(x, top + 14, x + half, top + 14)
        pdf.set_xy(x, top + 15)
        pdf.cell(half, 5, label)
    pdf.set_y(y + rows * 24)


def build_inspection_pdf(i: InspectionDetail, org: str, project: str, logo: bytes | None) -> bytes:
    draft = i.status == "draft"
    pdf = _start(f"Protokol: {i.title}", org, logo, "ROZPRACOVANÝ – kontrola nie je uzavretá" if draft else None)
    nok = sum(x.result == "nok" for x in i.items)
    _facts(
        pdf,
        [
            ("Druh", INSPECTION.get(i.kind.value, i.kind.value)),
            ("Stavba", project),
            ("Dátum kontroly", _day(i.inspection_date)),
            ("Miesto", i.location),
            ("Zúčastnení", i.participants),
            ("Výsledok", None if draft else ("s nedostatkami" if nok else "bez nedostatkov")),
            ("Uzavrel", i.completed_by_name and f"{i.completed_by_name}, {_day(i.completed_at)}"),
        ],
    )
    if i.items:
        rows = [
            (str(n), x.text + (f"\nPoznámka: {x.note}" if x.note else ""), RESULT[x.result.value if x.result else None])
            for n, x in enumerate(i.items, 1)
        ]
        _table(pdf, (10, 130, 40), ("RIGHT", "LEFT", "LEFT"), [("Č.", "Kontrolovaný bod", "Výsledok"), *rows])
    _text(pdf, "Poznámka", i.note)
    _signatures(pdf, ["Za zhotoviteľa", "Za objednávateľa / stavebný dozor"])
    return bytes(pdf.output())


def build_change_pdf(c: ChangeDetail, org: str, project: str, client: str | None, logo: bytes | None, consent: dict | None = None) -> bytes:
    """Zmenový list pre investora. Interné náklady sa doň nikdy nezapíšu. `consent` = podpísaný súhlas objednávateľa cez odkaz."""
    warning = CHANGE_STATUS.get(c.status)
    if c.status == "cancelled" and c.cancel_reason:
        warning = f"{warning}: {c.cancel_reason}"
    pdf = _start(f"Zmenový list {c.code}: {c.title}", org, logo, warning)
    days = f"{'predĺženie' if c.days_extension > 0 else 'skrátenie'} o {abs(c.days_extension)} dní" if c.days_extension else "bez zmeny"
    _facts(
        pdf,
        [
            ("Stavba", project),
            ("Objednávateľ", client),
            ("Zhotoviteľ", org),
            ("Dôvod zmeny", REASON.get(c.reason, c.reason)),
            ("Číslo objednávateľa", c.client_reference),
            ("Termín stavby", days),
            ("Interne schválený", _day(c.approved_at)),
        ],
    )
    _text(pdf, "Popis zmeny", c.description)
    if c.lines:
        rows = [(ln.description, f"{_n(ln.quantity, 4, 0)} {ln.unit}", _n(ln.unit_price, 4), _n(ln.net_amount)) for ln in c.lines]
        _table(
            pdf,
            (92, 30, 28, 30),
            ("LEFT", "RIGHT", "RIGHT", "RIGHT"),
            [("Položka", "Množstvo", "Cena za MJ", f"Bez DPH ({c.currency})"), *rows],
        )
    pdf.set_font("DejaVu", "B", 12)
    pdf.cell(0, 8, f"Zmena ceny spolu bez DPH: {_n(c.total_net)} {c.currency}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)
    if consent:
        _consent(pdf, consent)
        _signatures(pdf, ["Za zhotoviteľa (meno, dátum, podpis)"])
    else:
        _signatures(pdf, ["Za zhotoviteľa (meno, dátum, podpis)", "Za objednávateľa (meno, dátum, podpis)"])
    return bytes(pdf.output())


def _consent(pdf: _Pdf, consent: dict) -> None:
    if pdf.get_y() + 50 > pdf.h - pdf.b_margin:
        pdf.add_page()
    when = consent["responded_at"].astimezone(TZ).strftime("%d.%m.%Y %H:%M")
    _text(
        pdf,
        "Súhlas objednávateľa",
        f"{consent['response_name']} zmenový list schválil(a) {when} podpisom cez zaslaný odkaz."
        + (f"\nPoznámka: {consent['response_note']}" if consent["response_note"] else ""),
    )
    y = pdf.get_y()
    pdf.set_y(y + draw_fit(pdf, bytes(consent["signature"]), pdf.l_margin, y, 60, 22) + 8)


def build_issue_pdf(
    i: IssueDetail, photos: list[str], load_photo: Callable[[str], bytes | None], org: str, project: str, logo: bytes | None
) -> bytes:
    """Nedostatok pre subdodávateľa: čo treba opraviť, kde a dokedy, s fotkami."""
    pdf = _start(f"Nedostatok: {i.title}", org, logo)
    _facts(
        pdf,
        [
            ("Stavba", project),
            ("Druh", "BOZP" if i.category == "safety" else "Kvalita"),
            ("Závažnosť", SEVERITY.get(i.severity, i.severity)),
            ("Miesto", i.location),
            ("Zodpovedá", i.responsible_supplier_name or i.responsible_name),
            ("Odstrániť do", _day(i.due_date)),
            ("Zapísané", _day(i.created_at)),
        ],
    )
    _text(pdf, "Popis", i.description)
    _text(pdf, "Čo treba urobiť", i.corrective_action)
    if i.reopen_reason:
        _text(pdf, "Prečo oprava nebola prijatá", i.reopen_reason)
    n = 0
    for key in photos[:MAX_PHOTOS_PER_ENTRY]:
        raw = load_photo(key)
        img = _thumbnail(raw) if raw else None
        if img is None:
            continue
        if n % 2 == 0:
            if pdf.get_y() + 72 > pdf.h - pdf.b_margin:
                pdf.add_page()
            top = pdf.get_y()
        width = pdf.epw / 2 - 3
        pdf.image(io.BytesIO(img), x=pdf.l_margin + (n % 2) * (width + 6), y=top, w=width, h=68, keep_aspect_ratio=True)
        n += 1
        pdf.set_y(top + (72 if n % 2 == 0 else 0))
    return bytes(pdf.output())


WORK = {
    "regular": "bežná práca",
    "overtime": "nadčas",
    "night": "nočná práca",
    "weekend": "víkend",
    "holiday": "sviatok",
    "travel": "cesta",
}


def build_timesheet_pdf(name: str, month: str, rows: list[dict], org: str, logo: bytes | None) -> bytes:
    """Mesačný výkaz hodín pre pracovníka. Sadzby ani náklady v ňom nie sú."""
    pdf = _start(f"Výkaz hodín {month}: {name}", org, logo)
    done = [r for r in rows if r["status"] == "approved"]
    open_hours = sum((r["hours"] for r in rows if r["status"] != "approved"), Decimal(0))
    kinds = [(label, sum((r["hours"] for r in done if r["work_type"] == k), Decimal(0))) for k, label in WORK.items()]
    _facts(
        pdf,
        [
            ("Pracovník", name),
            ("Schválené hodiny spolu", f"{_n(sum((r['hours'] for r in done), Decimal(0)))} h"),
            *((label.capitalize(), f"{_n(h)} h") for label, h in kinds if h),
            ("Čaká na schválenie", f"{_n(open_hours)} h" if open_hours else None),
        ],
    )
    if rows:
        body = [
            (_day(r["work_date"]), r["project"], WORK[r["work_type"]], _n(r["hours"]), "áno" if r["status"] == "approved" else "čaká")
            for r in rows
        ]
        head = ("Dátum", "Stavba", "Druh", "Hodiny", "Schválené")
        _table(pdf, (24, 86, 30, 20, 20), ("LEFT", "LEFT", "LEFT", "RIGHT", "LEFT"), [head, *body])
    return bytes(pdf.output())


def _groups(s: Schedule) -> list[tuple[str | None, list]]:
    named = [(p.name, [a for a in s.activities if a.phase_id == p.id]) for p in s.phases]
    rest = [a for a in s.activities if a.phase_id is None]
    return [(n, acts) for n, acts in [*named, (None if not s.phases else "Bez etapy", rest)] if acts]


def _short(pdf: _Pdf, text: str, width: float) -> str:
    if pdf.get_string_width(text) <= width:
        return text
    while text and pdf.get_string_width(text + "…") > width:
        text = text[:-1]
    return text + "…"


def build_schedule_pdf(s: Schedule, org: str, project: str, logo: bytes | None) -> bytes:
    """Harmonogram na šírku: tabuľka činností a pruhy na časovej osi."""
    pdf = _Pdf(f"Harmonogram: {project}", org)
    pdf.alias_nb_pages()
    first, last = min(a.start_date for a in s.activities), max(a.end_date for a in s.activities)
    span = (last - first).days + 1
    name_w, date_w, pct_w, row_h = 78, 37, 12, 6

    def geometry() -> tuple[float, float]:
        left = pdf.l_margin + name_w + date_w + pct_w
        return left, pdf.w - pdf.r_margin - left

    def months() -> list[date]:
        out, d = [], first.replace(day=1)
        while d <= last:
            out.append(d)
            d = (d + timedelta(days=32)).replace(day=1)
        return out

    def head() -> None:
        left, width = geometry()
        y = pdf.get_y()
        pdf.set_font("DejaVu", "B", 8)
        for w, t in ((name_w, "Činnosť"), (date_w, "Termín"), (pct_w, "%")):
            pdf.cell(w, row_h, t)
        ms = months()
        step = max(1, -(-len(ms) // 16))
        for n, m in enumerate(ms):
            x = left + max(0, (m - first).days) / span * width
            pdf.set_draw_color(226, 232, 240)
            pdf.line(x, y, x, pdf.h - 18)
            if n % step == 0 and x < pdf.w - pdf.r_margin - 9:
                pdf.set_xy(x, y)
                pdf.set_font("DejaVu", "", 7)
                pdf.cell(12, row_h, f"{m:%m/%y}")
        pdf.set_xy(pdf.l_margin, y + row_h)

    def page() -> None:
        pdf.add_page(orientation="L")
        if pdf.page_no() == 1:
            draw_logo(pdf, logo, max_w=45, max_h=16)
            pdf.set_font("DejaVu", "B", 15)
            pdf.multi_cell(pdf.epw - 50, 8, f"Harmonogram: {project}", align="L", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("DejaVu", "", 9)
            facts = [f"{_day(first)} – {_day(last)}", f"stav k {_day(datetime.now(TZ))}"]
            if s.progress_pct is not None:
                facts.append(f"hotovo {_n(s.progress_pct, 1, 0)} %")
            if s.revised_end:
                facts.append(f"zmluvný termín {_day(s.revised_end)}")
            pdf.cell(0, 6, " · ".join(facts), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("DejaVu", "", 8)
            pdf.set_text_color(90)
            pdf.cell(0, 5, "Modrá: činnosť, tmavšia časť je hotová. Červená: kritická cesta. ◆ míľnik.", new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(0)
            pdf.set_y(max(pdf.get_y() + 2, 38 if logo else 0))
        head()

    def room() -> None:
        if pdf.get_y() + row_h > pdf.h - 18:
            page()

    page()
    pdf.set_auto_page_break(False)
    for phase, acts in _groups(s):
        if phase:
            if pdf.get_y() + 2 * row_h > pdf.h - 18:
                page()
            pdf.set_font("DejaVu", "B", 8.5)
            pdf.cell(name_w + date_w, row_h, _short(pdf, phase, name_w + date_w - 2), new_x="LMARGIN", new_y="NEXT")
        for a in acts:
            room()
            left, width = geometry()
            y = pdf.get_y()
            pdf.set_font("DejaVu", "", 8)
            pdf.cell(name_w, row_h, _short(pdf, " ".join(filter(None, [a.code, a.name])), name_w - 2))
            one_day = a.start_date == a.end_date
            pdf.cell(date_w, row_h, f"{a.start_date:%d.%m.%y}" + ("" if one_day else f" – {a.end_date:%d.%m.%y}"))
            pdf.cell(pct_w, row_h, f"{a.progress_pct:.0f}")
            x = left + (a.start_date - first).days / span * width
            w = max(((a.end_date - a.start_date).days + 1) / span * width, 0.8)
            if a.is_milestone:
                pdf.set_xy(x - 1.2, y)
                pdf.cell(4, row_h, "◆")
            else:
                light, dark = ((252, 165, 165), (220, 38, 38)) if a.critical else ((147, 197, 253), (37, 99, 235))
                pdf.set_fill_color(*light)
                pdf.rect(x, y + 1.3, w, row_h - 2.6, "F")
                if a.progress_pct:
                    pdf.set_fill_color(*dark)
                    pdf.rect(x, y + 1.3, w * float(a.progress_pct) / 100, row_h - 2.6, "F")
            pdf.set_xy(pdf.l_margin, y + row_h)
    return bytes(pdf.output())


def _ics(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Riadok iCal má najviac 75 bajtov; pokračovanie začína medzerou."""
    out, size = "", 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 74:
            out, size = out + "\r\n ", 1
        out, size = out + ch, size + n
    return out


def build_schedule_ics(s: Schedule, project: str) -> bytes:
    stamp = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AI Construction Manager//Harmonogram//SK", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_ics(project)}", "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    for a in s.activities:
        about = [project, a.team and f"Čata: {a.team}", a.responsible_name and f"Zodpovedá: {a.responsible_name}", a.description]
        lines += [
            "BEGIN:VEVENT",
            f"UID:{a.id}@ai-construction-manager",
            f"DTSTAMP:{stamp}",
            f"SEQUENCE:{a.version}",
            f"DTSTART;VALUE=DATE:{a.start_date:%Y%m%d}",
            f"DTEND;VALUE=DATE:{a.end_date + timedelta(days=1):%Y%m%d}",  # koniec je v iCal vždy deň po poslednom dni
            f"SUMMARY:{_ics(('◆ ' if a.is_milestone else '') + a.name)}",
            f"DESCRIPTION:{_ics(chr(10).join(x for x in about if x))}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    return ("\r\n".join(_fold(x) for x in [*lines, "END:VCALENDAR"]) + "\r\n").encode()
