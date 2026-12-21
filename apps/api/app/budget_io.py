"""Import a export položkového rozpočtu (CSV a XLSX).

Formát je rovnaký pre import aj export, takže exportovaný súbor sa dá upraviť a nahrať späť.
Stĺpce (hlavička v prvom riadku, poradie ľubovoľné):
  kod, oddiel, nazov, mj, mnozstvo, jednotkovy_naklad, jednotkova_cena, typ_nakladu, poznamka
CSV: oddeľovač ';' alebo ',', desatinná čiarka aj bodka, kódovanie UTF-8 (aj s BOM) alebo Windows-1250.
"""
import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .schemas_budget import CODE_PATTERN, CostType

MAX_ROWS = 5000
MAX_BYTES = 4 * 1024 * 1024  # Vercel Functions prijmú telo požiadavky najviac 4,5 MB
COLUMNS = ["kod", "oddiel", "nazov", "mj", "mnozstvo", "jednotkovy_naklad", "jednotkova_cena", "typ_nakladu", "poznamka"]
REQUIRED = {"kod", "nazov", "mj", "mnozstvo"}
HEADER_LABELS = {
    "kod": "Kód", "oddiel": "Oddiel", "nazov": "Názov", "mj": "MJ", "mnozstvo": "Množstvo",
    "jednotkovy_naklad": "Jednotkový náklad", "jednotkova_cena": "Jednotková cena", "typ_nakladu": "Typ nákladu",
    "poznamka": "Poznámka",
}
TYPE_ALIASES = {
    "material": CostType.material, "praca": CostType.labor, "labor": CostType.labor, "mzdy": CostType.labor,
    "subdodavka": CostType.subcontract, "subcontract": CostType.subcontract,
    "stroje": CostType.equipment, "mechanizmy": CostType.equipment, "equipment": CostType.equipment,
    "ine": CostType.other, "other": CostType.other, "": CostType.other,
}
TYPE_LABELS = {CostType.material: "materiál", CostType.labor: "práca", CostType.subcontract: "subdodávka",
               CostType.equipment: "stroje", CostType.other: "iné"}
_CODE_RE = re.compile(CODE_PATTERN)
_Q4 = Decimal("0.0001")


class ImportError_(Exception):
    def __init__(self, errors: list[tuple[int, str]]):
        super().__init__("Import obsahuje chyby.")
        self.errors = errors


@dataclass
class ParsedItem:
    row: int
    code: str
    section: str | None
    name: str
    unit: str
    quantity: Decimal
    unit_cost: Decimal
    unit_price: Decimal
    cost_type: CostType
    note: str | None


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


HEADER_ALIASES = {_norm(v): k for k, v in HEADER_LABELS.items()} | {k: k for k in COLUMNS}


def parse_decimal(raw: object, field: str) -> Decimal:
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return Decimal("0")
    if isinstance(raw, bool):
        raise ValueError(f"{field}: neplatné číslo")
    if isinstance(raw, int):
        value = Decimal(raw)
    elif isinstance(raw, float):
        # Excel ukladá čísla ako float; cez repr sa vyhneme binárnym artefaktom (0.1 -> 0.1000000000000000055...).
        value = Decimal(repr(raw))
    else:
        s = str(raw).strip().replace("\u00a0", "").replace(" ", "")
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
        else:
            s = s.replace(",", ".")
        try:
            value = Decimal(s)
        except InvalidOperation:
            raise ValueError(f"{field}: „{raw}“ nie je číslo") from None
    if not value.is_finite():
        raise ValueError(f"{field}: neplatné číslo")
    if value < 0:
        raise ValueError(f"{field}: nesmie byť záporné")
    if value != value.quantize(_Q4):
        raise ValueError(f"{field}: najviac 4 desatinné miesta")
    if value >= Decimal("1e14"):
        raise ValueError(f"{field}: príliš veľké číslo")
    return value.quantize(_Q4)


def _rows_from_csv(data: bytes) -> list[list[str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1250")
    first = text.splitlines()[0] if text else ""
    delimiter = ";" if first.count(";") >= first.count(",") else ","
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def _rows_from_xlsx(data: bytes) -> list[list[object]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - poškodený alebo iný súbor
        raise ImportError_([(0, "Súbor nie je platný XLSX.")]) from None
    ws = wb.worksheets[0]
    rows = [list(r) for r, _ in zip(ws.iter_rows(values_only=True), range(MAX_ROWS + 2), strict=False)]
    wb.close()
    return rows


def parse_items(data: bytes, filename: str) -> list[ParsedItem]:
    if len(data) > MAX_BYTES:
        raise ImportError_([(0, "Súbor je väčší ako 4 MB.")])
    is_xlsx = filename.lower().endswith(".xlsx") or data[:2] == b"PK"
    raw_rows = _rows_from_xlsx(data) if is_xlsx else _rows_from_csv(data)
    raw_rows = [r for r in raw_rows if any(c not in (None, "") and str(c).strip() for c in r)]
    if not raw_rows:
        raise ImportError_([(0, "Súbor je prázdny.")])
    header = [HEADER_ALIASES.get(_norm(str(c or ""))) for c in raw_rows[0]]
    missing = REQUIRED - set(header)
    if missing:
        raise ImportError_([(1, "Chýbajú stĺpce: " + ", ".join(HEADER_LABELS[m] for m in sorted(missing)))])
    if len(raw_rows) - 1 > MAX_ROWS:
        raise ImportError_([(0, f"Najviac {MAX_ROWS} položiek v jednom súbore.")])

    items: list[ParsedItem] = []
    errors: list[tuple[int, str]] = []
    seen: dict[str, int] = {}
    for idx, raw in enumerate(raw_rows[1:], start=2):
        rec = {h: raw[i] if i < len(raw) else None for i, h in enumerate(header) if h}

        def text(key: str, rec: dict = rec) -> str:
            v = rec.get(key)
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            s = "" if v is None else str(v).strip()
            # Apostrof pridaný pri exporte (ochrana pred vzorcami) sa pri importe odstráni.
            return s[1:] if len(s) > 1 and s[0] == "'" and s[1] in "=+-@" else s

        row_errors: list[str] = []
        code, name, unit = text("kod"), text("nazov"), text("mj")
        if not _CODE_RE.match(code):
            row_errors.append("kód je povinný (písmená, číslice, . _ / -, najviac 40 znakov)")
        elif code in seen:
            row_errors.append(f"kód {code} je duplicitný s riadkom {seen[code]}")
        if not 1 <= len(name) <= 500:
            row_errors.append("názov je povinný (najviac 500 znakov)")
        if not 1 <= len(unit) <= 20:
            row_errors.append("merná jednotka je povinná (najviac 20 znakov)")
        nums: dict[str, Decimal] = {}
        for key, label in (("mnozstvo", "množstvo"), ("jednotkovy_naklad", "jednotkový náklad"),
                           ("jednotkova_cena", "jednotková cena")):
            try:
                nums[key] = parse_decimal(rec.get(key), label)
            except ValueError as e:
                row_errors.append(str(e))
        ctype = TYPE_ALIASES.get(_norm(text("typ_nakladu")))
        if ctype is None:
            row_errors.append("typ nákladu musí byť materiál, práca, subdodávka, stroje alebo iné")
        section, note = text("oddiel") or None, text("poznamka") or None
        if section and len(section) > 200:
            row_errors.append("oddiel najviac 200 znakov")
        if note and len(note) > 2000:
            row_errors.append("poznámka najviac 2000 znakov")
        if row_errors:
            errors.append((idx, "; ".join(row_errors)))
            continue
        seen[code] = idx
        items.append(ParsedItem(idx, code, section, name, unit, nums["mnozstvo"], nums["jednotkovy_naklad"],
                                nums["jednotkova_cena"], ctype, note))
    if errors:
        raise ImportError_(errors)
    return items


def _fmt(d: Decimal) -> str:
    return format(Decimal(d).normalize(), "f").replace(".", ",")


def export_csv(items: list[dict]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(COLUMNS + ["celkovy_naklad", "celkova_cena"])
    for it in items:
        w.writerow([it["code"], _safe_cell(it["section"]) or "", _safe_cell(it["name"]), _safe_cell(it["unit"]),
                    _fmt(it["quantity"]), _fmt(it["unit_cost"]), _fmt(it["unit_price"]),
                    TYPE_LABELS[CostType(it["cost_type"])], _safe_cell(it["note"]) or "",
                    _fmt(it["total_cost"]), _fmt(it["total_price"])])
    # BOM, aby Excel správne zobrazil diakritiku.
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _safe_cell(v: str | None) -> str | None:
    # Ochrana pred vložením vzorca (CSV/XLSX injection).
    if v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


def export_xlsx(items: list[dict], title: str) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Rozpočet"
    ws.append(COLUMNS + ["celkovy_naklad", "celkova_cena"])
    for it in items:
        ws.append([_safe_cell(it["code"]), _safe_cell(it["section"]), _safe_cell(it["name"]), _safe_cell(it["unit"]),
                   it["quantity"], it["unit_cost"], it["unit_price"], TYPE_LABELS[CostType(it["cost_type"])],
                   _safe_cell(it["note"]), it["total_cost"], it["total_price"]])
    for col in "EFG":
        for cell in ws[col][1:]:
            cell.number_format = "#,##0.0000"
    for col in "JK":
        for cell in ws[col][1:]:
            cell.number_format = "#,##0.00"
    ws.freeze_panes = "A2"
    wb.properties.title = title[:200]
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
