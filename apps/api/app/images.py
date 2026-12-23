"""Nakreslený podpis a pečiatka firmy: overenie obrázka, priehľadné pozadie, orezanie a vloženie do PDF.
Výsledkom je vždy nové PNG z pixelov, takže nemôže obsahovať skript ani metadáta."""
import base64
import binascii
import io

from fastapi import HTTPException

SIGNATURE_BOX = (900, 360)
STAMP_BOX = (800, 500)
STAMP_MAX_UPLOAD = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
MIN_INK_PIXELS = 120           # menej znamená prázdne pole alebo náhodný dotyk


def _paper_to_alpha(im):
    """Obrázku bez priehľadnosti (sken alebo fotka na papieri) spraví z papiera priehľadné pozadie."""
    from PIL import ImageChops, ImageStat

    if im.getchannel("A").getextrema()[0] < 250:
        return im
    r, g, b, _ = im.split()
    darkest = ImageChops.darker(ImageChops.darker(r, g), b)
    paper = ImageStat.Stat(darkest).median[0]      # väčšinu skenu tvorí papier
    if paper < 120:                       # tmavý alebo plnofarebný obrázok nemá papierové pozadie
        return im
    hi, lo = paper * 0.9, paper * 0.6
    im.putalpha(darkest.point([255 if v <= lo else 0 if v >= hi else round(255 * (hi - v) / (hi - lo)) for v in range(256)]))
    return im


def _clean(raw: bytes, formats: tuple[str, ...], box: tuple[int, int], limit: int, bad: str, empty: str) -> bytes:
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(raw)) as src:
            if src.format not in formats or src.width * src.height > MAX_PIXELS:
                raise HTTPException(422, bad)
            im = ImageOps.exif_transpose(src).convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise HTTPException(422, bad) from e
    im.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
    im = _paper_to_alpha(im)
    ink = im.getchannel("A").point(lambda v: 255 if v > 60 else 0)
    bbox = ink.getbbox()
    if bbox is None or ink.histogram()[255] < MIN_INK_PIXELS or max(bbox[2] - bbox[0], bbox[3] - bbox[1]) < 20:
        raise HTTPException(422, empty)
    im = im.crop(bbox)
    im.thumbnail(box, Image.Resampling.LANCZOS)
    for colors in (None, 256, 64):
        out = io.BytesIO()
        (im if colors is None else im.quantize(colors)).save(out, format="PNG", optimize=True)
        if out.tell() <= limit:
            return out.getvalue()
    raise HTTPException(422, "Obrázok je príliš zložitý. Použite jednoduchší.")


def clean_signature(data: str) -> bytes:
    """Podpis z kresliacej plochy (PNG v base64, aj ako data URL)."""
    bad = "Podpis sa nepodarilo načítať. Podpíšte sa znova."
    try:
        raw = base64.b64decode(data.removeprefix("data:image/png;base64,"), validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(422, bad) from e
    return _clean(raw, ("PNG",), SIGNATURE_BOX, 190_000, bad, "Podpis je prázdny. Podpíšte sa do vyznačeného poľa.")


def clean_stamp(raw: bytes) -> bytes:
    return _clean(raw, ("PNG", "JPEG", "WEBP"), STAMP_BOX, 380_000,
                  "Pečiatku nahrajte ako obrázok PNG, JPG alebo WebP.",
                  "Na obrázku nie je vidieť pečiatku. Odfoťte ju na bielom papieri pri dobrom svetle.")


def b64(image: bytes | None) -> str | None:
    return base64.b64encode(image).decode() if image else None


def draw_fit(pdf, image: bytes | None, x: float, y: float, max_w: float, max_h: float) -> float:
    """Vloží obrázok do rámca so zachovaným pomerom strán; vráti použitú výšku. Chybný obrázok export nezhodí."""
    from PIL import Image

    if not image:
        return 0
    try:
        with Image.open(io.BytesIO(image)) as im:
            w, h = im.size
        scale = min(max_w / w, max_h / h)
        pdf.image(io.BytesIO(image), x=x, y=y, w=w * scale, h=h * scale)
        return h * scale
    except Exception:  # noqa: BLE001
        return 0


def clean_panel_photo(data: str) -> bytes:
    """Snímka z kamery tabletu: nové JPEG z pixelov (bez metadát), najviac 1280 px a 2 MB."""
    from PIL import Image, UnidentifiedImageError

    bad = "Fotografiu sa nepodarilo načítať."
    try:
        raw = base64.b64decode(data.removeprefix("data:image/jpeg;base64,"), validate=True)
        with Image.open(io.BytesIO(raw)) as src:
            if src.format != "JPEG" or src.width * src.height > MAX_PIXELS or min(src.size) < 100:
                raise HTTPException(422, bad)
            im = src.convert("RGB")
    except (binascii.Error, UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise HTTPException(422, bad) from e
    im.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
    for quality in (82, 65, 45):
        out = io.BytesIO()
        im.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= 2_097_152:
            return out.getvalue()
    raise HTTPException(422, bad)
