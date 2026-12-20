"""Text z dokumentácie pre vyhľadávanie: PDF, Word (DOCX/ODT), Excel (XLSX/ODS), CSV/TXT, ZIP a výkresy DXF.

Každá časť textu nesie miesto pôvodu (strana, hárok a riadky, súbor v ZIP …), aby sa dal citovať zdroj.
DWG je uzavretý binárny formát – prečíta sa iba verzia z hlavičky a používateľ dostane radu uložiť výkres ako DXF/PDF.
Ochrana: limity veľkosti, počtu súborov v ZIP, kompresného pomeru (zip bomba) a zákaz DTD/entít v XML."""
import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as SafeET

from . import ai_documents as ad

CHUNK = 1500                 # cieľová dĺžka časti textu (znaky)
MAX_CHUNK = 6000
MAX_CHARS = 2_000_000        # spolu z jedného súboru
MAX_ZIP_ENTRIES = 300
MAX_ZIP_TOTAL = 200 * 1024 * 1024
MAX_ENTRY = 30 * 1024 * 1024
MAX_RATIO = 200              # rozbalená / zbalená veľkosť
MAX_SHEET_ROWS = 20_000

DWG_VERSIONS = {
    "AC1009": "AutoCAD R11/R12", "AC1012": "AutoCAD R13", "AC1014": "AutoCAD R14", "AC1015": "AutoCAD 2000",
    "AC1018": "AutoCAD 2004", "AC1021": "AutoCAD 2007", "AC1024": "AutoCAD 2010", "AC1027": "AutoCAD 2013",
    "AC1032": "AutoCAD 2018",
}


@dataclass
class Part:
    location: str
    text: str
    page: int | None = None


@dataclass
class Extracted:
    format: str
    status: str = "ok"           # ok | no_text | unsupported | error
    parts: list[Part] = field(default_factory=list)
    message: str | None = None

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.parts)


# ------------------------------------------------------------ normalizácia
def _fold(c: str) -> str:
    base = unicodedata.normalize("NFKD", c)
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return (base[:1] or c).lower() if len(base) >= 1 else c.lower()


def normalize(text: str) -> str:
    """Malé písmená bez diakritiky, rovnaká dĺžka ako vstup (znak po znaku) – kvôli zvýrazneniu úryvku."""
    out = []
    for c in text:
        f = _fold(c)
        out.append(f if len(f) == 1 else c)
    return "".join(out)


TOKEN = re.compile(r"[a-z0-9]+")


def query_tokens(q: str) -> list[str]:
    return [t for t in TOKEN.findall(normalize(q)) if len(t) >= 2][:12]


# Opytovacie a spojovacie slová, ktoré pri hľadaní odpovede na otázku nepomáhajú.
STOPWORDS = frozenset("""
ake aka aky ako akou kde kedy kto co je su ma maju preco ktory ktora ktore ktorych ktorej pre na sa so zo od do po pri
alebo ci by bol bola bolo boli mame mate treba moze mozu kolko velky velka velke tam tu to ten tie tento tato toto ich jeho
""".split())


def question_tokens(q: str) -> list[str]:
    toks = [t for t in query_tokens(q) if t not in STOPWORDS and len(t) >= 3]
    return toks or query_tokens(q)


def tsquery(tokens: list[str]) -> str:
    """Bezpečný tsquery: iba [a-z0-9] a predpona (:*), všetky slová musia byť v časti."""
    return " & ".join(f"{t}:*" for t in tokens)


def snippet(content: str, norm: str, tokens: list[str], width: int = 260) -> str:
    pos = min((p for p in (norm.find(t) for t in tokens) if p >= 0), default=0)
    start = max(0, pos - width // 3)
    end = min(len(content), start + width)
    s = content[start:end].replace("\n", " ")
    return ("…" if start > 0 else "") + s.strip() + ("…" if end < len(content) else "")


# ------------------------------------------------------------ delenie na časti
def _clean(t: str) -> str:
    t = t.replace("\x00", "").replace("\r", "")
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _split(location: str, text: str, page: int | None = None) -> list[Part]:
    text = _clean(text)
    if not text:
        return []
    if len(text) <= CHUNK:
        return [Part(location, text, page)]
    parts, buf = [], ""
    for para in re.split(r"(?<=\n)", text):
        while len(para) > MAX_CHUNK:
            parts.append(para[:CHUNK])
            para = para[CHUNK:]
        if buf and len(buf) + len(para) > CHUNK:
            parts.append(buf)
            buf = ""
        buf += para
    if buf.strip():
        parts.append(buf)
    n = len(parts)
    return [Part(f"{location} ({i}/{n})" if n > 1 else location, _clean(p)[:MAX_CHUNK], page) for i, p in enumerate(parts, 1) if p.strip()]


# ------------------------------------------------------------ jednotlivé formáty
def _xml(data: bytes) -> Element:
    from defusedxml import DefusedXmlException

    try:
        return SafeET.fromstring(data)
    except DefusedXmlException as e:
        raise ValueError("XML s definíciou entít sa z bezpečnostných dôvodov nespracúva.") from e


def _pdf(data: bytes) -> Extracted:
    try:
        pdf = ad.extract_text(data)
    except ad.PdfError as e:
        return Extracted("pdf", "error", message=str(e))
    parts = [p for i, t in enumerate(pdf.pages, 1) for p in _split(f"strana {i}", t, i)]
    ex = Extracted("pdf", "ok" if pdf.has_text else "no_text", parts)
    if not pdf.has_text:
        ex.message = "PDF je sken bez textovej vrstvy – text sa nedá vyhľadávať. Na prečítanie použite AI čítanie PDF (OCR)."
    elif pdf.truncated:
        ex.message = f"Spracovaných bolo prvých {ad.MAX_PAGES} strán z {pdf.page_count}."
    return ex


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx(data: bytes) -> Extracted:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = _xml(_read_member(z, "word/document.xml"))
    blocks = []
    for el in root.iter():
        if el.tag == f"{W}p":
            txt = "".join((t.text or "") if t.tag == f"{W}t" else ("\t" if t.tag == f"{W}tab" else "") for t in el.iter())
            if txt.strip():
                blocks.append(txt)
    ex = Extracted("docx", parts=_split("text dokumentu", "\n".join(blocks)))
    return _finish(ex, "Dokument Word neobsahuje text.")


def _odf(data: bytes, fmt: str) -> Extracted:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = _xml(_read_member(z, "content.xml"))
    ns_text = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    lines = ["".join(el.itertext()) for el in root.iter() if el.tag in (f"{ns_text}p", f"{ns_text}h")]
    ex = Extracted(fmt, parts=_split("text dokumentu", "\n".join(x for x in lines if x.strip())))
    return _finish(ex, "Dokument neobsahuje text.")


def _xlsx(data: bytes) -> Extracted:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts: list[Part] = []
    try:
        for ws in wb.worksheets:
            buf, first, last = "", None, None
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), 1):
                if r_idx > MAX_SHEET_ROWS:
                    break
                cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if not cells:
                    continue
                line = " | ".join(cells) + "\n"
                if buf and len(buf) + len(line) > CHUNK:
                    parts.append(Part(f"hárok {ws.title}, riadky {first}–{last}", _clean(buf)[:MAX_CHUNK]))
                    buf, first = "", None
                first = first or r_idx
                last = r_idx
                buf += line
            if buf.strip():
                parts.append(Part(f"hárok {ws.title}, riadky {first}–{last}", _clean(buf)[:MAX_CHUNK]))
    finally:
        wb.close()
    return _finish(Extracted("xlsx", parts=parts), "Zošit neobsahuje žiadne hodnoty.")


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1250"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _csv(data: bytes) -> Extracted:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
        rows = csv.reader(io.StringIO(text), dialect)
        text = "\n".join(" | ".join(c.strip() for c in r if c.strip()) for r in rows)
    except csv.Error:
        pass
    return _finish(Extracted("csv", parts=_split("tabuľka", text)), "Súbor je prázdny.")


def _txt(data: bytes) -> Extracted:
    return _finish(Extracted("txt", parts=_split("text", _decode(data))), "Súbor je prázdny.")


MTEXT_CODES = re.compile(r"\\[ACcFfHhLlOoQqTtWwKkpx][^;\\]*;|\\[LlOoKk]|[{}]")


def _dxf(data: bytes) -> Extracted:
    if data.startswith(b"AutoCAD Binary DXF"):
        return Extracted("dxf", "unsupported", message="Binárny DXF sa nedá prečítať. Uložte výkres ako textový (ASCII) DXF alebo PDF.")
    lines = _decode(data).splitlines()
    texts: list[str] = []
    layers: set[str] = set()
    entity, buf = None, []
    for i in range(0, len(lines) - 1, 2):
        code, value = lines[i].strip(), lines[i + 1].rstrip()
        if code == "0":
            if entity in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF", "DIMENSION") and buf:
                t = "".join(buf)
                if entity == "MTEXT":
                    t = MTEXT_CODES.sub("", t.replace("\\P", "\n"))
                if t.strip() and t.strip() != "<>":
                    texts.append(t.strip())
            entity, buf = value.strip(), []
        elif code in ("1", "3") and entity in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF", "DIMENSION"):
            buf.append(value)
        elif code == "8" and value.strip():
            layers.add(value.strip())
        elif code == "2" and entity == "LAYER" and value.strip():
            layers.add(value.strip())
    parts = _split("texty vo výkrese", "\n".join(texts))
    if layers:
        parts += _split("vrstvy výkresu", ", ".join(sorted(layers)))
    return _finish(Extracted("dxf", parts=parts), "Vo výkrese sa nenašli texty ani vrstvy.")


def _dwg(data: bytes) -> Extracted:
    ver = data[:6].decode("ascii", "replace")
    label = DWG_VERSIONS.get(ver, f"neznáma verzia {ver!r}")
    return Extracted("dwg", "unsupported", [Part("výkres DWG", f"Výkres DWG ({label}).")],
                     message=f"DWG ({label}) je uzavretý formát – texty z neho prečítať nevieme. "
                             "Uložte výkres aj ako DXF alebo PDF, potom sa dá vyhľadávať v jeho textoch.")


def _read_member(z: zipfile.ZipFile, name: str) -> bytes:
    info = z.getinfo(name)
    _check_member(info)
    return z.read(info)


def _check_member(info: zipfile.ZipInfo) -> None:
    if info.file_size > MAX_ENTRY:
        raise ValueError(f"Súbor {info.filename} je po rozbalení príliš veľký.")
    if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO:
        raise ValueError("Archív má podozrivo vysoký kompresný pomer (možná zip bomba).")


def _zip(data: bytes) -> Extracted:
    ex = Extracted("zip")
    skipped: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"Archív má priveľa súborov ({len(infos)}, najviac {MAX_ZIP_ENTRIES}).")
        if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
            raise ValueError("Archív je po rozbalení príliš veľký.")
        for info in infos:
            name = info.filename
            if name.startswith("__MACOSX/") or name.rsplit("/", 1)[-1].startswith("."):
                continue
            kind = detect(name, "application/octet-stream")
            if kind in ("zip", None):
                skipped.append(name)
                continue
            _check_member(info)
            inner = _extract_kind(kind, z.read(info))
            if inner.status in ("ok", "unsupported"):
                ex.parts += [Part(f"{name} – {p.location}", p.text, p.page) for p in inner.parts]
            else:
                skipped.append(name)
            if ex.chars > MAX_CHARS:
                ex.message = "Archív je veľmi rozsiahly – spracovaná bola iba časť."
                break
    if skipped:
        note = f"Bez textu alebo nepodporované: {', '.join(skipped[:10])}{' …' if len(skipped) > 10 else ''}."
        ex.message = f"{ex.message} {note}" if ex.message else note
    return _finish(ex, "V archíve sa nenašiel žiadny čitateľný text.")


def _finish(ex: Extracted, empty: str) -> Extracted:
    if not ex.parts and ex.status == "ok":
        ex.status, ex.message = "no_text", ex.message or empty
    return ex


# ------------------------------------------------------------ vstup
EXT = {
    "pdf": "pdf", "docx": "docx", "odt": "odt", "xlsx": "xlsx", "xlsm": "xlsx", "csv": "csv", "txt": "txt",
    "zip": "zip", "dxf": "dxf", "dwg": "dwg", "ods": "ods",
}
MIME = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.oasis.opendocument.text": "odt",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/csv": "csv", "text/plain": "txt", "application/zip": "zip", "application/x-zip-compressed": "zip",
    "application/dxf": "dxf", "image/vnd.dxf": "dxf", "image/vnd.dwg": "dwg", "application/acad": "dwg",
}
OLD_OFFICE = {"doc", "xls", "ppt"}


def detect(file_name: str, mime: str) -> str | None:
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    return EXT.get(ext) or MIME.get(mime) or ("old_office" if ext in OLD_OFFICE else None)


def _extract_kind(kind: str, data: bytes) -> Extracted:
    handlers = {
        "pdf": _pdf, "docx": _docx, "odt": lambda d: _odf(d, "odt"), "ods": lambda d: _odf(d, "ods"), "xlsx": _xlsx,
        "csv": _csv, "txt": _txt, "zip": _zip, "dxf": _dxf, "dwg": _dwg,
    }
    if kind == "old_office":
        return Extracted("old_office", "unsupported",
                         message="Starý formát Office (.doc/.xls/.ppt) sa nečíta. Uložte súbor ako DOCX/XLSX alebo PDF.")
    if kind not in handlers:
        return Extracted(kind, "unsupported", message="Tento typ súboru sa nečíta.")
    try:
        return handlers[kind](data)
    except (zipfile.BadZipFile, KeyError) as e:
        return Extracted(kind, "error", message=f"Súbor je poškodený alebo nemá očakávaný obsah ({type(e).__name__}).")
    except ValueError as e:
        return Extracted(kind, "error", message=str(e))
    except Exception:  # noqa: BLE001 – nečitateľný súbor nesmie zhodiť server
        return Extracted(kind, "error", message="Súbor sa nepodarilo prečítať.")


def extract(data: bytes, file_name: str, mime: str) -> Extracted:
    kind = detect(file_name, mime)
    if kind is None:
        ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else "subor"
        return Extracted(re.sub(r"[^a-z0-9_]", "", ext)[:20] or "subor", "unsupported",
                         message="Z tohto typu súboru (napr. obrázok) sa text nečíta.")
    ex = _extract_kind(kind, data)
    total = 0
    kept = []
    for p in ex.parts:
        total += len(p.text)
        if total > MAX_CHARS:
            ex.message = ((ex.message + " ") if ex.message else "") + "Spracovaná bola iba časť textu (limit veľkosti)."
            break
        kept.append(p)
    ex.parts = kept
    return ex
