"""Výkres s nákresom ako súbor: PDF (pôvodný výkres ostáva vektorový, značky sú nad ním), JPG alebo PNG.

Tvary zodpovedajú komponentu web/src/components/markup-shapes.tsx, aby súbor vyzeral rovnako ako obrazovka."""
import io
import logging
import math
from pathlib import Path

from fastapi import HTTPException
from fpdf import FPDF
from PIL import Image

log = logging.getLogger("acm.markups")
FONTS = Path(__file__).parent / "fonts"
VIEW_EDGE = 2400        # hrana obrázka na obrazovke; z nej sa odvodzuje hrúbka čiar
VIEW_SCALE = 4.0
IMAGE_EDGE = 3600       # hrana exportovaného obrázka
IMAGE_PAGE_EDGE = 1190  # strana A3 v bodoch pre výkres, ktorý je obrázok
NAVY = "#0f172a"
KIND = {"arrow": "Šípka", "cloud": "Oblak", "rect": "Obdĺžnik", "text": "Text", "pin": "Špendlík", "freehand": "Voľná čiara"}


def _pdf(w: float, h: float) -> FPDF:
    pdf = FPDF(unit="pt", format=(w, h))
    pdf.set_margin(0)
    pdf.set_auto_page_break(False)
    pdf.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
    return pdf


def _bytes(pdf: FPDF) -> bytes:
    return bytes(pdf.output())


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


# ------------------------------------------------------------ značky
def _cloud(path, x1: float, y1: float, x2: float, y2: float, r: float) -> None:
    left, top, right, bottom = min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)
    corners = [(left, top), (right, top), (right, bottom), (left, bottom), (left, top)]
    path.move_to(left, top)
    for (ax, ay), (bx, by) in zip(corners, corners[1:], strict=False):
        length = math.hypot(bx - ax, by - ay)
        n = max(1, round(length / (r * 2)))
        rad = length / n / 2
        for i in range(1, n + 1):
            path.arc_to(rad, rad, 0, False, True, ax + (bx - ax) * i / n, ay + (by - ay) * i / n)
    path.close()


def _shape(pdf: FPDF, m: dict, number: int, w: float, h: float) -> None:
    """Jedna značka na stranu w × h bodov."""
    k = max(w, h) / min(VIEW_EDGE, max(w, h) * VIEW_SCALE)      # koľko bodov má jeden obrazovkový pixel
    unit = max(w, h) / 1000
    px = 4 * k
    sw = max(2 * k, 3 * unit)
    g, kind, color = m["geometry"], m["kind"], m["color"]
    alpha = 0.45 if m["status"] == "resolved" else 1

    def draw(build, fill=None, stroke=color, width=sw) -> None:
        with pdf.new_path() as p:
            st = p.style
            st.fill_color, st.stroke_color, st.stroke_width = fill, stroke, width
            st.stroke_cap_style = st.stroke_join_style = "round"
            st.fill_opacity = st.stroke_opacity = alpha
            p.auto_close = False
            build(p)

    if "x1" in g:
        x1, y1, x2, y2 = g["x1"] * w, g["y1"] * h, g["x2"] * w, g["y2"] * h
        anchor = (min(x1, x2), min(y1, y2))
        if kind == "arrow":
            a, hl = math.atan2(y2 - y1, x2 - x1), max(14 * unit, sw * 4)
            anchor = (x1, y1)

            def line(p):
                p.move_to(x1, y1)
                p.line_to(x2, y2)

            def head(p):
                p.move_to(x2, y2)
                p.line_to(x2 - hl * math.cos(a - math.pi / 7), y2 - hl * math.sin(a - math.pi / 7))
                p.line_to(x2 - hl * math.cos(a + math.pi / 7), y2 - hl * math.sin(a + math.pi / 7))
                p.close()

            draw(line)
            draw(head, fill=color, width=sw / 2)
        elif kind == "cloud":
            draw(lambda p: _cloud(p, x1, y1, x2, y2, max(10 * unit, 6 * k)))
        else:
            draw(lambda p: p.rectangle(*anchor, abs(x2 - x1), abs(y2 - y1)))
    elif "points" in g:
        pts = [(x * w, y * h) for x, y in g["points"]]
        anchor = pts[0]

        def poly(p):
            p.move_to(*pts[0])
            for pt in pts[1:]:
                p.line_to(*pt)

        draw(poly)
    else:
        x, y = g["x"] * w, g["y"] * h
        if kind == "pin":
            r = 11 * unit + px

            def drop(p):
                p.move_to(x, y)
                p.line_to(x - r * 0.7, y - r * 1.4)
                p.arc_to(r, r, 0, True, True, x + r * 0.7, y - r * 1.4)
                p.close()

            draw(drop, fill=color, stroke="#ffffff", width=sw / 2)
            draw(lambda p: p.circle(x, y - r * 2, r * 0.38), fill="#ffffff", stroke=None)
            anchor = (x + r, y - r * 2.6)
        else:
            fs = (g.get("size") or 16) * unit * 1.4
            anchor = (x - (10 * unit + px) - 4 * unit, y + fs / 2)
            pdf.set_font("DejaVu", "B", fs)
            for i, row in enumerate((m["text"] or "").split("\n")):
                base = y + fs * 0.8 + i * fs * 1.2
                for mode, col in (("STROKE", "#ffffff"), ("FILL", color)):      # biely obrys pod textom, aby bol čitateľný nad čiarami
                    with pdf.local_context(text_mode=mode, line_width=fs / 6, fill_opacity=alpha, stroke_opacity=alpha):
                        pdf.set_draw_color(*_rgb(col))
                        pdf.set_text_color(*_rgb(col))
                        pdf.text(x, base, row)

    draw(lambda p: p.circle(*anchor, 10 * unit + px), fill=NAVY, stroke=None)
    fs = 11 * unit + px
    pdf.set_font("DejaVu", "B", fs)
    label = str(number)
    with pdf.local_context(fill_opacity=alpha):
        pdf.set_text_color(255, 255, 255)
        pdf.text(anchor[0] - pdf.get_string_width(label) / 2, anchor[1] + fs * 0.36, label)


def _overlay(w: float, h: float, marks: list[tuple[int, dict]]) -> bytes:
    pdf = _pdf(w, h)
    pdf.add_page()
    for number, m in marks:
        _shape(pdf, m, number, w, h)
    return _bytes(pdf)


# ------------------------------------------------------------ zoznam značiek
def _note(m: dict) -> str:
    return KIND[m["kind"]] + (" (vyriešená)" if m["status"] == "resolved" else "") + (f": {m['text']}" if m["text"] else "")


def _legend_rows(pdf: FPDF, marks: list[tuple[int, dict]], x: float, width: float, fs: float) -> None:
    for number, m in marks:
        if pdf.auto_page_break and pdf.will_page_break(fs * 3):
            pdf.add_page()
        y = pdf.get_y()
        r = fs * 0.85
        pdf.set_fill_color(*_rgb(NAVY))
        pdf.circle(x + r, y + r, r, style="F")
        pdf.set_font("DejaVu", "B", fs * 0.8)
        pdf.set_text_color(255, 255, 255)
        s = str(number)
        pdf.text(x + r - pdf.get_string_width(s) / 2, y + r + fs * 0.29, s)
        pdf.set_fill_color(*_rgb(m["color"]))
        pdf.rect(x + 2.4 * fs, y + fs * 0.35, fs, fs, style="F")
        pdf.set_font("DejaVu", "", fs)
        pdf.set_text_color(*_rgb(NAVY))
        pdf.set_xy(x + 4 * fs, y + fs * 0.05)
        pdf.multi_cell(width - 4 * fs, fs * 1.5, _note(m), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_y(max(pdf.get_y(), y + 2 * r) + fs * 0.5)


def _legend_pages(title: str, by_page: dict[int, list[tuple[int, dict]]], many: bool) -> bytes:
    """Strany A4 so zoznamom značiek, pridajú sa na koniec PDF."""
    pdf = _pdf(595.28, 841.89)
    pdf.set_margin(42)
    pdf.set_auto_page_break(True, 42)
    pdf.add_page()
    pdf.set_text_color(*_rgb(NAVY))
    pdf.set_font("DejaVu", "B", 15)
    pdf.multi_cell(0, 20, "Zoznam značiek", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 10)
    pdf.multi_cell(0, 15, title, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    for page in sorted(by_page):
        if many:
            pdf.set_text_color(*_rgb(NAVY))
            pdf.set_font("DejaVu", "B", 11)
            pdf.cell(0, 20, f"Strana {page}", new_x="LMARGIN", new_y="NEXT")
        _legend_rows(pdf, by_page[page], pdf.l_margin, pdf.epw, 10)
    return _bytes(pdf)


def _legend_strip(marks: list[tuple[int, dict]], width: float) -> bytes:
    """Pás so zoznamom značiek pod obrázkom, široký ako výkres."""
    fs = width / 75
    height = 1.0
    data = b""
    for _ in range(2):              # prvý prechod iba zmeria výšku
        pdf = _pdf(width, height)
        pdf.set_margin(fs)
        pdf.set_auto_page_break(False)
        pdf.add_page()
        _legend_rows(pdf, marks, fs, width - 2 * fs, fs)
        height = pdf.get_y() + fs / 2
        data = _bytes(pdf)
    return data


# ------------------------------------------------------------ výkres
def _raster(data: bytes, page: int, edge: int, max_scale: float = 1e9) -> Image.Image:
    import pypdfium2

    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as e:
        raise HTTPException(422, "Výkres nie je platné PDF.") from e
    try:
        if page > len(pdf):
            raise HTTPException(404, "Strana výkresu neexistuje.")
        w, h = pdf[page - 1].get_size()
        return pdf[page - 1].render(scale=min(max_scale, edge / max(w, h, 1))).to_pil().convert("RGB")
    finally:
        pdf.close()


def _size(img: Image.Image) -> tuple[float, float]:
    s = IMAGE_PAGE_EDGE / max(img.size)
    return max(img.width * s, 3), max(img.height * s, 3)


def _image_page(img: Image.Image, marks: list[tuple[int, dict]]) -> bytes:
    w, h = _size(img)
    pdf = _pdf(w, h)
    pdf.add_page()
    pdf.image(img, 0, 0, w, h)
    for number, m in marks:
        _shape(pdf, m, number, w, h)
    return _bytes(pdf)


def _placement(page) -> tuple[float, float, tuple[float, ...]]:
    """Rozmer strany tak, ako sa zobrazuje, a umiestnenie značiek do jej vlastných súradníc (orez a otočenie strany)."""
    media, crop = page.mediabox, page.cropbox
    x0, y0 = max(media.left, crop.left), max(media.bottom, crop.bottom)
    x1, y1 = min(media.right, crop.right), min(media.top, crop.top)
    if x1 <= x0 or y1 <= y0:
        x0, y0, x1, y1 = media.left, media.bottom, media.right, media.top
    x0, y0, w, h = float(x0), float(y0), float(x1 - x0), float(y1 - y0)
    match page.rotation % 360:
        case 90:
            return h, w, (0, 1, -1, 0, x0 + w, y0)
        case 180:
            return w, h, (-1, 0, 0, -1, x0 + w, y0 + h)
        case 270:
            return h, w, (0, -1, 1, 0, x0, y0 + h)
    return w, h, (1, 0, 0, 1, x0, y0)


def _vector(data: bytes, pages: list[int], by_page: dict[int, list[tuple[int, dict]]], legend: bytes | None) -> bytes:
    from pypdf import PdfReader, PdfWriter, Transformation

    src = PdfReader(io.BytesIO(data))
    if src.is_encrypted:
        src.decrypt("")
    out = PdfWriter()
    for n in pages:
        page = out.add_page(src.pages[n - 1])
        if by_page.get(n):
            w, h, matrix = _placement(page)
            over = PdfReader(io.BytesIO(_overlay(w, h, by_page[n]))).pages[0]
            page.merge_transformed_page(over, Transformation(matrix))
    if legend:
        out.append(io.BytesIO(legend))
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def _flat(data: bytes, pages: list[int], by_page: dict[int, list[tuple[int, dict]]], legend: bytes | None) -> bytes:
    """Záloha pre PDF, ktoré sa nedá upraviť: strany sa vložia ako obrázky."""
    from pypdf import PdfWriter

    out = PdfWriter()
    for n in pages:
        out.append(io.BytesIO(_image_page(_raster(data, n, IMAGE_EDGE), by_page.get(n, []))))
    if legend:
        out.append(io.BytesIO(legend))
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def export(data: bytes, is_image: bool, page_count: int, markups: list[dict], fmt: str, page: int | None, resolved: bool,
           title: str) -> bytes:
    """fmt: pdf | jpg | png. Obrázok je vždy jedna strana. Poradové číslo značky je rovnaké ako v aplikácii."""
    if page is not None and page > page_count:
        raise HTTPException(404, "Strana výkresu neexistuje.")
    by_page: dict[int, list[tuple[int, dict]]] = {}
    counter: dict[int, int] = {}
    for m in markups:
        n = counter[m["page"]] = counter.get(m["page"], 0) + 1
        if m["page"] <= page_count and page in (None, m["page"]) and (resolved or m["status"] == "open"):
            by_page.setdefault(m["page"], []).append((n, m))
    if fmt != "pdf":
        page = page or 1
        marks = by_page.get(page, [])
        if is_image:
            one = _image_page(Image.open(io.BytesIO(data)).convert("RGB"), marks)
        else:
            one = _make(data, [page], {page: marks}, None)
        img = _raster(one, 1, IMAGE_EDGE)
        if marks:
            strip = _raster(_legend_strip(marks, 1000), 1, 10**9, img.width / 1000)
            full = Image.new("RGB", (img.width, img.height + strip.height), "white")
            full.paste(img, (0, 0))
            full.paste(strip, (0, img.height))
            img = full
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88) if fmt == "jpg" else img.save(buf, format="PNG")
        return buf.getvalue()
    legend = _legend_pages(title, by_page, page_count > 1) if by_page else None
    if is_image:
        from pypdf import PdfWriter

        out = PdfWriter()
        out.append(io.BytesIO(_image_page(Image.open(io.BytesIO(data)).convert("RGB"), by_page.get(1, []))))
        if legend:
            out.append(io.BytesIO(legend))
        buf = io.BytesIO()
        out.write(buf)
        return buf.getvalue()
    return _make(data, [page] if page else list(range(1, page_count + 1)), by_page, legend)


def _make(data: bytes, pages: list[int], by_page: dict[int, list[tuple[int, dict]]], legend: bytes | None) -> bytes:
    try:
        return _vector(data, pages, by_page, legend)
    except HTTPException:
        raise
    except Exception:
        # pypdf je prísnejší než prehliadač; nezvyčajný výkres sa radšej vloží ako obrázok, než by sa nestiahol vôbec
        log.warning("Výkres sa nedá doplniť vektorovo, použije sa obrázok.", exc_info=True)
        if len(pages) > 60:
            raise HTTPException(422, "Celý výkres sa nedá stiahnuť naraz. Stiahnite ho po stranách.") from None
        return _flat(data, pages, by_page, legend)
