"""AI čítanie PDF: text po stranách, OCR skenov cez model s obrázkami, pravidlové vyťaženie a overenie zdrojov.

Zásady (bod 7 a 19 zadania):
  * každý údaj nesie stranu, doslovný úryvok a mieru spoľahlivosti,
  * údaj z jazykového modelu, ktorého úryvok sa v texte strany nenájde, je označený ako neoverený a má zníženú spoľahlivosť,
  * nič sa nepotvrdzuje automaticky – všetko je návrh, ktorý potvrdí alebo zamietne človek,
  * AI nikdy nepotvrdzuje statickú bezpečnosť ani zákonnú zhodu konštrukcie."""
import base64
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from .validators import iban_ok, ico_checksum_ok, normalize_iban

MAX_PAGES = 80                 # ďalšie strany sa nečítajú (uvedie sa v správe)
MAX_TEXT_FOR_MODEL = 40_000    # znakov textu poslaných modelu
VISION_PAGES = 3               # koľko strán skenu sa pošle modelu ako obrázok
MIN_TEXT_CHARS = 40            # menej textu na dokument = pravdepodobne sken
MAX_FINDINGS = 80


# ------------------------------------------------------------ PDF
@dataclass
class PdfText:
    pages: list[str]
    page_count: int
    truncated: bool

    @property
    def chars(self) -> int:
        return sum(len(p) for p in self.pages)

    @property
    def has_text(self) -> bool:
        return self.chars >= MIN_TEXT_CHARS


class PdfError(Exception):
    pass


def extract_text(data: bytes) -> PdfText:
    """Text každej strany (pypdf). Poškodené alebo zašifrované PDF → PdfError so zrozumiteľnou správou."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise PdfError("PDF je chránené heslom, nedá sa prečítať.")
            except PdfError:
                raise
            except Exception as e:  # noqa: BLE001 – pypdf hádže rôzne chyby pri neznámom šifrovaní
                raise PdfError("PDF je chránené heslom, nedá sa prečítať.") from e
        total = len(reader.pages)
        pages = []
        for page in reader.pages[:MAX_PAGES]:
            try:
                pages.append(_clean(page.extract_text() or ""))
            except Exception:  # noqa: BLE001 – jedna poškodená strana nesmie zhodiť celý dokument
                pages.append("")
    except PdfError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as e:
        raise PdfError("Súbor nie je platné PDF alebo je poškodený.") from e
    return PdfText(pages=pages, page_count=total, truncated=total > MAX_PAGES)


def render_pages(data: bytes, count: int = VISION_PAGES, scale: float = 1.6) -> list[str]:
    """Prvé strany ako JPEG v base64 (pre OCR modelom s podporou obrázkov)."""
    import pypdfium2

    out = []
    pdf = pypdfium2.PdfDocument(data)
    try:
        for i in range(min(count, len(pdf))):
            img = pdf[i].render(scale=scale).to_pil().convert("RGB")
            img.thumbnail((1700, 1700))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80)
            out.append(base64.b64encode(buf.getvalue()).decode())
    finally:
        pdf.close()
    return out


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\x00", "")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def norm(text: str) -> str:
    """Porovnávacia podoba textu: bez diakritiky, malé písmená, jedna medzera."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------ nálezy
@dataclass
class Finding:
    category: str            # strojový kľúč, napr. invoice.number, param.concrete, profession
    label: str               # slovenský názov
    value: str
    page: int | None
    excerpt: str | None
    confidence: float
    source_verified: bool
    origin: str = "rules"    # rules | ai

    def as_row(self) -> dict:
        return {"category": self.category[:60], "label": self.label[:200], "value": self.value[:2000], "page": self.page,
                "excerpt": (self.excerpt or None) and self.excerpt[:600], "confidence": round(max(0.0, min(1.0, self.confidence)), 2),
                "source_verified": self.source_verified}


@dataclass
class Extraction:
    findings: list[Finding] = field(default_factory=list)
    summary: str | None = None
    extra: dict = field(default_factory=dict)


def _excerpt(page_text: str, start: int, end: int, pad: int = 50) -> str:
    a, b = max(0, start - pad), min(len(page_text), end + pad)
    return ("…" if a else "") + page_text[a:b].replace("\n", " ").strip() + ("…" if b < len(page_text) else "")


# ------------------------------------------------------------ projektová dokumentácia
PROFESSIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "statika": ("Statika", ("statick", "vystuz", "nosnik", "zakladov", "stropn", "zatazen", "b500", "betonars", "kn/m", "pruvlak",
                            "zelezobeton")),
    "architektura": ("Architektúra (ARCH)", ("architekton", "podorys", "pohlad", "rez ", "skladba podlah", "vyplne otvorov",
                                             "zastavana plocha", "uzitkova plocha")),
    "zti": ("Zdravotechnika (ZTI)", ("zdravotechni", "kanalizac", "vodovod", "splaskov", "dazdov", "zariadovacie predmety", "tuv")),
    "vykurovanie": ("Vykurovanie (ÚK)", ("vykurovan", "kotol", "radiator", "tepeln cerpad", "podlahove kurenie", "vykurovacia")),
    "vzt": ("Vzduchotechnika (VZT)", ("vzduchotechni", "rekuperac", "vetran", "klimatizac", "m3/h")),
    "elektro": ("Elektroinštalácia (ELI)", ("elektroinstal", "rozvadzac", "bleskozvod", "uzemnen", "istic", "silnopr", "osvetlen")),
    "poziarna": ("Požiarna bezpečnosť (PBS)", ("poziarn", "unikov", "poziarny usek", "rei ", "hasiac", "poziarna odolnost")),
    "plyn": ("Plynoinštalácia", ("plynoinstal", "plynomer", "zemny plyn", "plynovod")),
    "energetika": ("Tepelná ochrana a energetika", ("tepelnotechni", "energetick", "tepelna ochrana", "w/(m2k)", "w/m2k",
                                                    "potreba tepla", "sucinitel prechodu")),
    "komunikacie": ("Komunikácie a spevnené plochy", ("komunikac", "vozovk", "spevnen", "obrubnik", "parkovac")),
    "geologia": ("Geológia", ("geologick", "inzinierskogeolog", "vrt ", "hladina podzemnej vody", "zemin")),
}

NUM = r"(\d{1,3}(?:[ \u00a0]\d{3})+(?:[,.]\d+)?|\d+(?:[,.]\d+)?)"


@dataclass(frozen=True)
class ParamRule:
    key: str
    label: str
    pattern: str
    fmt: str            # formát hodnoty zo skupín regexu
    confidence: float
    flags: int = re.IGNORECASE


PARAM_RULES: list[ParamRule] = [
    ParamRule("param.concrete", "Trieda betónu", r"\bC\s?(\d{2})\s?/\s?(\d{2})\b", "C{0}/{1}", 0.85, 0),
    ParamRule("param.steel", "Betonárska oceľ", r"\bB\s?500\s?([AB])\b", "B500{0}", 0.85, 0),
    ParamRule("param.exposure", "Stupeň vplyvu prostredia", r"\b(X(?:C|D|S|F|A)[1-4])\b", "{0}", 0.75, 0),
    ParamRule("param.fire", "Požiarna odolnosť", r"\b((?:REI|REW|EI|EW|RE|R)\s?\d{2,3}(?:\s?/\s?D[123])?)\b", "{0}", 0.7, 0),
    ParamRule("param.u_value", "Súčiniteľ prechodu tepla U", r"\bU\s*=\s*" + NUM + r"\s*W\s*/\s*\(?m(?:2|²)\s*\.?\s*K\)?",
              "{0} W/(m²K)", 0.8),
    ParamRule("param.load", "Zaťaženie", NUM + r"\s*kN\s*/\s*m(?:2|²)\b", "{0} kN/m²", 0.6),
    ParamRule("param.thickness", "Hrúbka", r"hr[uú]b(?:ka|ky|ke|kou)\s*(?:\w+\s){0,3}?" + NUM + r"\s*mm\b", "{0} mm", 0.65),
    ParamRule("param.built_area", "Zastavaná plocha", r"zastavan[áa] ploch[ay]\s*[:=-]?\s*" + NUM + r"\s*m(?:2|²)", "{0} m²", 0.85),
    ParamRule("param.floor_area", "Úžitková / podlahová plocha", r"(?:[úu][žz]itkov[áa]|podlahov[áa]) ploch[ay]\s*[:=-]?\s*" + NUM
              + r"\s*m(?:2|²)", "{0} m²", 0.8),
    ParamRule("param.volume", "Obostavaný priestor", r"obostavan[ýy] priestor\s*[:=-]?\s*" + NUM + r"\s*m(?:3|³)", "{0} m³", 0.8),
    ParamRule("param.datum", "Výšková úroveň ±0,000", r"[±+]\s?0[,.]000\s*=\s*" + NUM + r"\s*m\s*n\.?\s*m", "{0} m n. m.", 0.8),
    ParamRule("param.floors", "Počet podlaží", r"(\d{1,2})\s*(?:nadzemn[ée]|nadzemných)\s*podla[žz]", "{0} nadzemné podlažia", 0.7),
    ParamRule("param.snow", "Snehová oblasť", r"snehov(?:á|ej|ou) oblas(?:ť|ti)\s*(\d|I{1,3}V?|V)", "snehová oblasť {0}", 0.7),
]


def classify_profession(pages: list[str]) -> tuple[str, str, float, list[dict]]:
    """(kód, názov, spoľahlivosť, poradie) podľa výskytu odborných slov. Pri nejasnosti nízka spoľahlivosť."""
    text = norm(" ".join(pages))
    scores = {}
    for code, (_label, words) in PROFESSIONS.items():
        scores[code] = sum(min(text.count(w), 15) for w in words)
    total = sum(scores.values())
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if total == 0:
        return "unknown", "Neurčená", 0.0, []
    code, best = ranked[0]
    share = best / total
    conf = round(min(0.9, share * (0.6 + min(best, 20) / 50)), 2)
    order = [{"code": c, "label": PROFESSIONS[c][0], "score": s} for c, s in ranked if s > 0][:4]
    return code, PROFESSIONS[code][0], conf, order


def extract_technical(pdf: PdfText) -> Extraction:
    ex = Extraction()
    code, label, conf, order = classify_profession(pdf.pages)
    ex.extra["profession"] = {"code": code, "label": label, "confidence": conf, "candidates": order}
    if code != "unknown":
        ex.findings.append(Finding("profession", "Profesia (odbor) dokumentu", label, None, None, conf, True))
    for rule in PARAM_RULES:
        seen: dict[str, Finding] = {}
        for pno, text in enumerate(pdf.pages, start=1):
            for m in re.finditer(rule.pattern, text, rule.flags):
                groups = [g.replace("\u00a0", " ").strip() for g in m.groups()] or [m.group(0)]
                value = rule.fmt.format(*groups).replace("  ", " ")
                if rule.key in ("param.exposure", "param.fire", "param.concrete", "param.steel"):
                    value = re.sub(r"\s+", "", value) if rule.key != "param.fire" else re.sub(r"\s+", " ", value)
                if value in seen:
                    continue
                seen[value] = Finding(rule.key, rule.label, value, pno, _excerpt(text, m.start(), m.end()), rule.confidence, True)
        ex.findings.extend(list(seen.values())[:8])
    ex.findings = ex.findings[:MAX_FINDINGS]
    params = sum(1 for f in ex.findings if f.category.startswith("param."))
    ex.summary = (f"Dokument pravdepodobne patrí k profesii {label} (spoľahlivosť {round(conf * 100)} %). "
                  f"Nájdených technických parametrov: {params}." if code != "unknown"
                  else f"Profesiu sa nepodarilo určiť. Nájdených technických parametrov: {params}.")
    return ex


# ------------------------------------------------------------ faktúry
DATE_RE = r"(\d{1,2})\s?\.\s?(\d{1,2})\s?\.\s?(\d{4})"
AMOUNT_RE = r"(-?\d{1,3}(?:[ \u00a0.]\d{3})*(?:,\d{2})|-?\d+(?:[.,]\d{2}))"

INVOICE_FIELDS: dict[str, str] = {
    "invoice.supplier_name": "Dodávateľ",
    "invoice.supplier_ico": "IČO dodávateľa",
    "invoice.supplier_dic": "DIČ dodávateľa",
    "invoice.supplier_ic_dph": "IČ DPH dodávateľa",
    "invoice.iban": "IBAN dodávateľa",
    "invoice.number": "Číslo faktúry",
    "invoice.variable_symbol": "Variabilný symbol",
    "invoice.issue_date": "Dátum vystavenia",
    "invoice.tax_point_date": "Dátum dodania (DUZP)",
    "invoice.due_date": "Dátum splatnosti",
    "invoice.total_net": "Základ dane (bez DPH)",
    "invoice.total_vat": "DPH spolu",
    "invoice.total_gross": "Celkom k úhrade",
    "invoice.order_ref": "Číslo objednávky na faktúre",
    "invoice.line": "Riadok faktúry",
}

DATE_LABELS = {
    "invoice.issue_date": r"d[áa]tum vystavenia|vystaven[áa]|d[áa]tum vyhotovenia",
    "invoice.due_date": r"d[áa]tum splatnosti|splatnos[ťt]|splatn[áa] d[ňn]a",
    "invoice.tax_point_date": r"d[áa]tum dodania|d[áa]tum zdaniteľn[ée]ho plnenia|d[áa]tum zdanitelneho plnenia|duzp|dodanie",
}

AMOUNT_LABELS = {
    "invoice.total_gross": r"(?:celkom|spolu|suma)\s*k\s*[úu]hrade|celkov[áa] suma s dph|spolu s dph|k [úu]hrade",
    "invoice.total_net": r"z[áa]klad dane(?: spolu)?|spolu bez dph|suma bez dph|celkom bez dph",
    "invoice.total_vat": r"(?:dph|da[ňn] z pridanej hodnoty)\s*(?:spolu|celkom)|spolu dph|suma dph",
}


def parse_amount(s: str) -> Decimal | None:
    s = s.replace("\u00a0", " ").strip()
    if "," in s:
        s = s.replace(" ", "").replace(".", "").replace(",", ".")
    else:
        s = s.replace(" ", "")
        if s.count(".") > 1:
            head, _, tail = s.rpartition(".")
            s = head.replace(".", "") + "." + tail
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def parse_date(d: str, m: str, y: str) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _first(pages: list[str], pattern: str, flags: int = re.IGNORECASE):
    for pno, text in enumerate(pages, start=1):
        m = re.search(pattern, text, flags)
        if m:
            return pno, text, m
    return None

UNITS = r"ks|kpl|m3|m³|m2|m²|bm|mb|m|t|kg|hod|h|bal|l|km|deň|dni|sada"
LINE_RE = (r"^(?P<desc>[^\n]{3,200}?)\s+(?P<qty>\d+(?:[,.]\d+)?)\s*(?P<unit>" + UNITS + r")\.?\s+(?P<price>" + AMOUNT_RE[1:-1]
           + r")\s*(?:€|EUR)?\s+(?:(?P<rate>0|5|19|23)\s*%\s+)?(?P<net>" + AMOUNT_RE[1:-1] + r")\s*(?:€|EUR)?\s*$")
NOT_A_LINE = re.compile(r"z[áa]klad|dph|celkom|spolu|k [úu]hrade|zaokr|z[áa]loha|uhraden", re.IGNORECASE)


def line_value(desc: str, qty: Decimal, unit: str, price: Decimal, rate: int | None, net: Decimal) -> str:
    """Riadok faktúry ako kompaktný JSON (jedna hodnota návrhu, ktorú človek potvrdí alebo zamietne)."""
    return json.dumps({"description": desc[:500], "quantity": f"{qty.normalize():f}", "unit": unit[:20], "unit_price": f"{price:.2f}",
                       "vat_rate": rate, "net": f"{net:.2f}"}, ensure_ascii=False)


def parse_line_value(value: str) -> dict | None:
    """Overí tvar riadku (z pravidiel aj z modelu). Neplatný riadok → None."""
    try:
        d = json.loads(value)
        desc = str(d["description"]).strip()
        qty, price, net = Decimal(str(d["quantity"])), Decimal(str(d["unit_price"])), Decimal(str(d["net"]))
        rate = d.get("vat_rate")
        rate = None if rate in (None, "") else int(Decimal(str(rate)))
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return None
    if not desc or qty == 0 or price < 0 or rate not in (None, 0, 5, 19, 23):
        return None
    return {"description": desc[:500], "quantity": qty, "unit": (str(d.get("unit") or "ks").strip() or "ks")[:20],
            "unit_price": price, "vat_rate": rate, "net": net.quantize(Decimal("0.01"))}


def extract_lines(pages: list[str]) -> list[Finding]:
    out: list[Finding] = []
    for pno, text in enumerate(pages, start=1):
        for m in re.finditer(LINE_RE, text, re.MULTILINE | re.IGNORECASE):
            desc = m.group("desc").strip(" .:-")
            if NOT_A_LINE.search(desc) or not re.search(r"[A-Za-zÁ-ž]{2}", desc):
                continue
            qty = Decimal(m.group("qty").replace(",", "."))
            price, net = parse_amount(m.group("price")), parse_amount(m.group("net"))
            if price is None or net is None:
                continue
            ok = abs((qty * price).quantize(Decimal("0.01")) - net) <= Decimal("0.01")
            rate = int(m.group("rate")) if m.group("rate") else None
            out.append(Finding("invoice.line", f"Riadok {len(out) + 1}", line_value(desc, qty, m.group("unit"), price, rate, net), pno,
                               m.group(0).strip()[:600], 0.8 if ok else 0.35, True))
            if len(out) >= 50:
                return out
    return out


def extract_invoice(pdf: PdfText, own: dict) -> Extraction:
    """Pravidlové vyťaženie hlavičky faktúry. `own` = údaje vlastnej firmy (ico, dic, ic_dph, iban), aby sa nepomýlila
    s dodávateľom. Neistý údaj má nízku spoľahlivosť; nič sa nedopočítava ani nevymýšľa."""
    ex = Extraction()
    pages = pdf.pages
    own_ico, own_dic = own.get("ico"), own.get("dic")
    own_icdph = (own.get("ic_dph") or "").replace(" ", "")
    own_iban = normalize_iban(own.get("iban") or "") if own.get("iban") else None

    def add(key: str, value: str, pno: int, text: str, m: re.Match, conf: float) -> None:
        if any(f.category == key for f in ex.findings):
            return
        ex.findings.append(Finding(key, INVOICE_FIELDS[key], value, pno, _excerpt(text, m.start(), m.end()), conf, True))

    # IČO – dodávateľ je prvé platné IČO, ktoré nie je naše
    customer_found = False
    for pno, text in enumerate(pages, start=1):
        for m in re.finditer(r"I[ČC]O\s*:?\s*(\d{2}\s?\d{3}\s?\d{3})\b", text):
            ico = m.group(1).replace(" ", "")
            if ico == own_ico:
                customer_found = True
                continue
            add("invoice.supplier_ico", ico, pno, text, m, 0.85 if ico_checksum_ok(ico) else 0.4)
    ex.extra["customer_ico_found"] = customer_found
    for pno, text in enumerate(pages, start=1):
        for m in re.finditer(r"(?<![A-Z])DI[ČC]\s*:?\s*(\d{10})\b", text):
            if m.group(1) != own_dic:
                add("invoice.supplier_dic", m.group(1), pno, text, m, 0.8)
        for m in re.finditer(r"I[ČC]\s*DPH\s*:?\s*([A-Z]{2}\s?\d{8,12})\b", text):
            v = m.group(1).replace(" ", "")
            if v != own_icdph:
                add("invoice.supplier_ic_dph", v, pno, text, m, 0.8)
        for m in re.finditer(r"\b([A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,4})?)\b", text):
            iban = normalize_iban(m.group(1))
            if iban != own_iban and iban_ok(iban):
                add("invoice.iban", iban, pno, text, m, 0.85)

    hit = _first(pages, r"(?:[čc][íi]slo fakt[úu]ry|fakt[úu]ra\s*(?:-\s*da[ňn]ov[ýy] doklad)?\s*(?:[čc]\.|[čc][íi]slo))\s*:?\s*"
                        r"([A-Z0-9/\-]*\d[A-Z0-9/\-]*)")
    if hit and len(hit[2].group(1)) <= 40:
        add("invoice.number", hit[2].group(1), hit[0], hit[1], hit[2], 0.75)
    hit = _first(pages, r"(?:variabiln[ýy] symbol|\bVS)\s*:?\s*(\d{1,10})\b")
    if hit:
        add("invoice.variable_symbol", hit[2].group(1), hit[0], hit[1], hit[2], 0.8)
    hit = _first(pages, r"(?:[čc][íi]slo objedn[áa]vky|objedn[áa]vka\s*[čc]\.|va[šs]a objedn[áa]vka)\s*:?\s*([A-Z0-9/\-]*\d[A-Z0-9/\-]*)")
    if hit and len(hit[2].group(1)) <= 40:
        add("invoice.order_ref", hit[2].group(1), hit[0], hit[1], hit[2], 0.6)

    for key, label_re in DATE_LABELS.items():
        hit = _first(pages, r"(?:" + label_re + r")\s*:?\s*" + DATE_RE)
        if hit:
            d = parse_date(*hit[2].groups()[-3:])
            if d:
                add(key, d.isoformat(), hit[0], hit[1], hit[2], 0.8)

    for key, label_re in AMOUNT_LABELS.items():
        hit = None
        # posledný výskyt (súčtové riadky bývajú na konci)
        for pno, text in enumerate(pages, start=1):
            for m in re.finditer(r"(?:" + label_re + r")[^\d\n-]{0,25}" + AMOUNT_RE, text, re.IGNORECASE):
                hit = (pno, text, m)
        if hit:
            amt = parse_amount(hit[2].group(1))
            if amt is not None:
                add(key, f"{amt:.2f}", hit[0], hit[1], hit[2], 0.7)

    # názov dodávateľa: text za "Dodávateľ:" (na tom istom alebo nasledujúcom riadku)
    hit = _first(pages, r"Dod[áa]vate[ľl]\s*:?[ \t]*(?:\n\s*)?([^\n]{2,120})")
    if hit:
        name = re.split(r"\s{2,}|\bOdberate[ľl]\b|I[ČC]O", hit[2].group(1))[0].strip(" :,-")
        if len(name) >= 2:
            add("invoice.supplier_name", name[:200], hit[0], hit[1], hit[2], 0.55)

    ex.findings.sort(key=lambda f: list(INVOICE_FIELDS).index(f.category) if f.category in INVOICE_FIELDS else 99)
    found = len(ex.findings)
    lines = extract_lines(pages)
    ex.findings.extend(lines)
    ex.summary = (f"Z faktúry sa vyťažilo {found} z {len(INVOICE_FIELDS) - 1} údajov hlavičky a {len(lines)} riadkov. "
                  "Pred vytvorením faktúry v systéme ich skontrolujte a potvrďte.")
    return ex


# ------------------------------------------------------------ jazykový model
TECH_PROMPT = """Si technický asistent stavebnej firmy. Z textu projektovej dokumentácie urč profesiu (napr. statika, ARCH, ZTI,
ÚK, VZT, ELI, PBS) a vypíš technické parametre (triedy betónu a ocele, rozmery, plochy, zaťaženia, požiarne odolnosti,
U-hodnoty, materiály, skladby). Pravidlá:
- uvádzaj iba to, čo je v texte; nič nedopočítavaj ani nedomýšľaj,
- ku každej položke uveď číslo strany a DOSLOVNÝ úryvok z textu (5 až 25 slov), z ktorého hodnota pochádza,
- spoľahlivosť 0 až 1 podľa toho, aký jednoznačný je zdroj,
- nikdy netvrď, že konštrukcia je staticky bezpečná alebo v súlade so zákonom či normou.
Odpovedz IBA platným JSON v tvare:
{"summary": "2-3 vety po slovensky", "profession": "názov profesie", "profession_confidence": 0.0,
 "items": [{"key": "param.xxx", "label": "názov parametra", "value": "hodnota s jednotkou", "page": 1,
            "excerpt": "doslovný úryvok", "confidence": 0.0}]}"""

INVOICE_PROMPT = """Si účtovný asistent. Z faktúry vyťaž údaje hlavičky. Pravidlá:
- uvádzaj iba údaje, ktoré na faktúre sú; ak údaj chýba, vynechaj ho, nič nedopočítavaj ani neodhaduj,
- dodávateľ je ten, kto faktúru vystavil (nie odberateľ),
- dátumy vo formáte RRRR-MM-DD, sumy ako číslo s bodkou a dvoma desatinnými miestami,
- ku každej položke uveď stranu a DOSLOVNÝ úryvok z dokumentu.
- každý riadok faktúry (položku) uveď ako kľúč "invoice.line" s hodnotou objektom
  {"description": "...", "quantity": 1, "unit": "ks", "unit_price": 0.00, "vat_rate": 23, "net": 0.00}.
Povolené kľúče: """ + ", ".join(INVOICE_FIELDS) + """.
Odpovedz IBA platným JSON v tvare:
{"summary": "1-2 vety po slovensky", "items": [{"key": "invoice.number", "value": "...", "page": 1, "excerpt": "...",
 "confidence": 0.0}]}"""


def model_messages(kind: str, pdf: PdfText | None, images: list[str] | None) -> list[dict]:
    system = TECH_PROMPT if kind == "technical" else INVOICE_PROMPT
    if images:
        content: list[dict] = [{"type": "text", "text": "Dokument je sken. Prečítaj text z obrázkov strán (strana 1, 2, …)."}]
        content += [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in images]
        return [{"role": "system", "content": system}, {"role": "user", "content": content}]
    assert pdf is not None
    parts, used = [], 0
    for pno, text in enumerate(pdf.pages, start=1):
        if used >= MAX_TEXT_FOR_MODEL:
            break
        chunk = text[: MAX_TEXT_FOR_MODEL - used]
        parts.append(f"=== STRANA {pno} ===\n{chunk}")
        used += len(chunk)
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def parse_model_json(text: str) -> dict:
    """Vytiahne JSON objekt z odpovede (aj keď ho model obalí do ```json ... ```)."""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.DOTALL)
    if m:
        t = m.group(1)
    else:
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b <= a:
            raise ValueError("odpoveď neobsahuje JSON")
        t = t[a: b + 1]
    data = json.loads(t)
    if not isinstance(data, dict):
        raise ValueError("odpoveď nie je JSON objekt")
    return data


def _verify(excerpt: str | None, value: str, page: int | None, pages: list[str] | None) -> bool:
    """Úryvok musí byť doslova (bez ohľadu na diakritiku a medzery) v texte uvedenej strany."""
    if not excerpt or not pages:
        return False
    ne = norm(excerpt.strip(" .…\"'"))
    if len(ne) < 4:
        return False
    candidates = [pages[page - 1]] if page and 1 <= page <= len(pages) else []
    return any(ne in norm(p) for p in candidates)


def model_findings(kind: str, data: dict, pdf: PdfText | None, vision: bool) -> Extraction:
    ex = Extraction(summary=str(data.get("summary") or "")[:1500] or None)
    pages = pdf.pages if pdf else None
    items = data.get("items") if isinstance(data.get("items"), list) else []
    if kind == "technical" and data.get("profession"):
        conf = _num(data.get("profession_confidence"), 0.5)
        ex.findings.append(Finding("profession", "Profesia (odbor) dokumentu", str(data["profession"])[:200], None, None,
                                   min(conf, 0.5 if vision else 0.85), False, "ai"))
    for it in items[:MAX_FINDINGS]:
        if not isinstance(it, dict):
            continue
        key = str(it.get("key") or "").strip()[:60]
        raw = it.get("value")
        value = json.dumps(raw, ensure_ascii=False) if isinstance(raw, dict) else str(raw or "").strip()
        if not key or not value:
            continue
        if kind == "invoice":
            if key not in INVOICE_FIELDS:
                continue
            label = INVOICE_FIELDS[key]
            if key == "invoice.line":
                ln = parse_line_value(value)
                value = (line_value(ln["description"], ln["quantity"], ln["unit"], ln["unit_price"], ln["vat_rate"], ln["net"])
                         if ln else None)
                if value is not None:
                    label = f"Riadok {sum(1 for f in ex.findings if f.category == 'invoice.line') + 1}"
            else:
                value = _normalize_invoice_value(key, value)
            if value is None:
                continue
        else:
            if not key.startswith("param."):
                key = "param." + re.sub(r"[^a-z0-9_]", "_", key.lower())[:50]
            label = str(it.get("label") or key)[:200]
        page = it.get("page") if isinstance(it.get("page"), int) and it.get("page") > 0 else None
        excerpt = str(it.get("excerpt") or "").strip()[:600] or None
        conf = _num(it.get("confidence"), 0.5)
        verified = False if vision else _verify(excerpt, value, page, pages)
        if not verified:
            # zdroj sa nedá overiť v texte → údaj je iba orientačný
            conf = min(conf, 0.5 if vision else 0.3)
        ex.findings.append(Finding(key, label, value, page, excerpt, conf, verified, "ai"))
    return ex


def _num(v, default: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, f))


def _normalize_invoice_value(key: str, value: str) -> str | None:
    if key.endswith("_date"):
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
        if m:
            return value if parse_date(m.group(3), m.group(2), m.group(1)) else None
        m = re.search(DATE_RE, value)
        d = parse_date(*m.groups()) if m else None
        return d.isoformat() if d else None
    if key.startswith("invoice.total_"):
        amt = parse_amount(re.sub(r"[^\d,.\- ]", "", value))
        return f"{amt:.2f}" if amt is not None else None
    if key == "invoice.iban":
        return normalize_iban(value)
    if key in ("invoice.supplier_ico", "invoice.supplier_dic", "invoice.variable_symbol"):
        digits = re.sub(r"\D", "", value)
        return digits or None
    if key == "invoice.supplier_ic_dph":
        return value.replace(" ", "").upper()
    return value[:200]


def merge(rules: Extraction, ai: Extraction) -> Extraction:
    """Spojí pravidlové a modelové nálezy. Zhoda oboch zvýši spoľahlivosť; rozpor sa ponechá ako dva návrhy."""
    out = Extraction(summary=ai.summary or rules.summary, extra=dict(rules.extra))
    by_key: dict[tuple[str, str], Finding] = {}
    for f in rules.findings:
        by_key[(f.category, norm(f.value))] = f
        out.findings.append(f)
    for f in ai.findings:
        same = by_key.get((f.category, norm(f.value)))
        if same:
            same.confidence = min(0.95, max(same.confidence, f.confidence) + 0.1)
            continue
        if f.category == "profession" and any(x.category == "profession" for x in out.findings):
            # rozdielny názor na profesiu – ponechá sa ako ďalší návrh
            pass
        out.findings.append(f)
    out.findings = out.findings[:MAX_FINDINGS]
    return out
