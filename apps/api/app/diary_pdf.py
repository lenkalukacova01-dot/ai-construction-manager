"""Export stavebného denníka do PDF (fpdf2, písmo DejaVu kvôli slovenskej diakritike)."""
import base64
import binascii
import io
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fpdf import FPDF

from .images import draw_fit
from .project_report import draw_logo

FONTS = Path(__file__).parent / "fonts"
TZ = ZoneInfo("Europe/Bratislava")
WEATHER = {"sunny": "Jasno", "cloudy": "Oblačno", "rain": "Dážď", "storm": "Búrka", "snow": "Sneh", "fog": "Hmla",
           "wind": "Veterno", "frost": "Mráz"}
MAX_PHOTOS_PER_ENTRY = 12


def _d(v: str | None) -> str:
    return date.fromisoformat(v[:10]).strftime("%d.%m.%Y") if v else ""


def _dt(v: str | None) -> str:
    if not v:
        return ""
    return datetime.fromisoformat(v).astimezone(TZ).strftime("%d.%m.%Y %H:%M")


def _num(v: str | None) -> str:
    return "" if v is None else str(v).replace(".", ",").removesuffix(",0")


def _thumbnail(data: bytes) -> bytes | None:
    """Zmenší fotku na max. 1200 px a uloží ako JPEG; poškodený súbor sa preskočí."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1200, 1200))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=78)
            return out.getvalue()
    except Exception:  # noqa: BLE001 – neplatný obrázok nesmie zhodiť celý export
        return None


class _Pdf(FPDF):
    def __init__(self, title: str, footer_note: str):
        super().__init__(format="A4")
        self.title_text = title
        self.footer_note = footer_note
        self.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
        self.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
        self.set_auto_page_break(True, margin=18)
        self.set_margins(15, 15, 15)

    def header(self):
        self.set_font("DejaVu", "", 8)
        self.set_text_color(110)
        self.cell(0, 5, self.title_text, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_text_color(0)

    def footer(self):
        self.set_y(-12)
        self.set_font("DejaVu", "", 8)
        self.set_text_color(110)
        self.cell(0, 5, f"{self.footer_note}   Strana {self.page_no()}/{{nb}}", align="C")


def build_pdf(data: dict, load_photo) -> bytes:
    """`data` je výstup diary._export_json; `load_photo(storage_key) -> bytes | None` načíta fotku z úložiska."""
    p = data["project"] or {}
    title = f"Stavebný denník – {p.get('project_number', '')} {p.get('name', '')}"
    generated = datetime.now(TZ).strftime("%d.%m.%Y %H:%M")
    note = f"Vygenerované {generated}"
    if data.get("shared_label"):
        note += f" · zdieľané pre: {data['shared_label']}"
    pdf = _Pdf(title, note)
    pdf.alias_nb_pages()
    pdf.add_page()
    if p.get("logo"):
        try:
            draw_logo(pdf, base64.b64decode(p["logo"]), max_w=50, max_h=20)
        except (binascii.Error, ValueError):
            pass

    pdf.set_font("DejaVu", "B", 18)
    pdf.multi_cell(0, 9, "Stavebný denník", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "B", 12)
    pdf.multi_cell(0, 7, f"{p.get('project_number', '')} · {p.get('name', '')}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 10)
    rows = [("Zhotoviteľ", f"{p.get('organization_name') or ''} (IČO {p.get('organization_ico') or ''})"),
            ("Objednávateľ", p.get("client_name") or "—"), ("Miesto stavby", p.get("site_address") or "—"),
            ("Obdobie", f"{_d(data.get('date_from')) or 'od začiatku'} – {_d(data.get('date_to')) or 'doteraz'}"),
            ("Rozsah", "iba podpísané záznamy" if data.get("signed_only") else "všetky záznamy vrátane nepodpísaných")]
    for k, v in rows:
        pdf.set_font("DejaVu", "B", 10)
        pdf.cell(38, 6, k + ":")
        pdf.set_font("DejaVu", "", 10)
        pdf.multi_cell(0, 6, v, new_x="LMARGIN", new_y="NEXT")
    entries = data.get("entries") or []
    pdf.ln(3)
    if not entries:
        pdf.multi_cell(0, 6, "V zvolenom období nie sú žiadne záznamy.", new_x="LMARGIN", new_y="NEXT")

    for e in entries:
        pdf.ln(4)
        if pdf.get_y() > 240:
            pdf.add_page()
        pdf.set_fill_color(235, 240, 248)
        pdf.set_font("DejaVu", "B", 12)
        state = "podpísané" if e["status"] == "signed" else "NEPODPÍSANÝ NÁVRH"
        pdf.cell(0, 8, f"  {_d(e['entry_date'])}   ({state})", fill=True, new_x="LMARGIN", new_y="NEXT")
        meta = [WEATHER.get(e.get("weather") or "", ""),
                f"{_num(e.get('temperature_min'))} až {_num(e.get('temperature_max'))} °C"
                if e.get("temperature_min") is not None or e.get("temperature_max") is not None else "",
                f"pracovníkov: {e['workers_count']}" if e.get("workers_count") is not None else ""]
        meta_s = " · ".join(m for m in meta if m)
        if meta_s:
            pdf.set_font("DejaVu", "", 9)
            pdf.multi_cell(0, 6, meta_s, new_x="LMARGIN", new_y="NEXT")
        for label, key in (("Vykonané práce", "work_description"), ("Materiál a dodávky", "materials"),
                           ("Mechanizmy", "machinery"), ("Kontroly a zápisy dozoru", "inspections"),
                           ("Udalosti, prekážky, úrazy", "events")):
            if e.get(key):
                pdf.set_font("DejaVu", "B", 9)
                pdf.multi_cell(0, 5, label, new_x="LMARGIN", new_y="NEXT")
                pdf.set_font("DejaVu", "", 10)
                pdf.multi_cell(0, 5, e[key], new_x="LMARGIN", new_y="NEXT")
                pdf.ln(1)
        pdf.set_font("DejaVu", "", 8)
        pdf.set_text_color(90)
        sig = f"Zapísal(a): {e.get('author_name') or '—'}"
        if e["status"] == "signed":
            sig += f"   ·   Podpísal(a): {e.get('signed_by_name') or '—'} dňa {_dt(e.get('signed_at'))}"
        pdf.multi_cell(0, 5, sig, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)
        if e.get("signature"):
            if pdf.get_y() + 20 > pdf.h - pdf.b_margin:
                pdf.add_page()
            y = pdf.get_y() + 1
            pdf.set_y(y + draw_fit(pdf, base64.b64decode(e["signature"]), pdf.l_margin, y, 55, 18) + 1)
        for c in e.get("corrections") or []:
            pdf.set_font("DejaVu", "", 8)
            pdf.multi_cell(0, 5, f"Opravené po podpise ({c.get('author_name') or '—'}, {_dt(c.get('created_at'))}). Dôvod: {c['reason']}",
                           new_x="LMARGIN", new_y="NEXT")
        for a in e.get("addenda") or []:
            pdf.set_font("DejaVu", "B", 9)
            pdf.multi_cell(0, 5, f"Doplnok ({a.get('author_name') or '—'}, {_dt(a.get('created_at'))}):", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("DejaVu", "", 9)
            pdf.multi_cell(0, 5, a["text"], new_x="LMARGIN", new_y="NEXT")
        photos = (e.get("photos") or [])[:MAX_PHOTOS_PER_ENTRY]
        if photos:
            _photos(pdf, photos, load_photo)
        extra = len(e.get("photos") or []) - len(photos)
        if extra > 0:
            pdf.set_font("DejaVu", "", 8)
            pdf.multi_cell(0, 5, f"Ďalších {extra} fotiek je v aplikácii.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _photos(pdf: _Pdf, photos: list[dict], load_photo) -> None:
    w, h, gap = 58.0, 44.0, 3.0
    x0 = pdf.l_margin
    col = 0
    pdf.ln(2)
    for ph in photos:
        img = load_photo(ph["storage_key"])
        thumb = _thumbnail(img) if img else None
        if col == 0 and pdf.get_y() + h + 10 > pdf.h - pdf.b_margin:
            pdf.add_page()
        y = pdf.get_y()
        x = x0 + col * (w + gap)
        if thumb:
            pdf.image(io.BytesIO(thumb), x=x, y=y, w=w, h=h, keep_aspect_ratio=True)
        else:
            pdf.rect(x, y, w, h)
            pdf.set_xy(x, y + h / 2 - 3)
            pdf.set_font("DejaVu", "", 8)
            pdf.cell(w, 6, "fotku sa nepodarilo načítať", align="C")
        cap = (ph.get("caption") or "") + (" (pridané po podpise)" if ph.get("after_signing") else "")
        pdf.set_xy(x, y + h + 0.5)
        pdf.set_font("DejaVu", "", 7)
        pdf.cell(w, 4, cap[:60])
        col += 1
        if col == 3:
            col = 0
            pdf.set_xy(x0, y + h + 6)
        else:
            pdf.set_xy(x0, y)
    if col:
        pdf.set_xy(x0, pdf.get_y() + h + 6)
