"""Výkresy DXF a DWG: texty, vrstvy, bloky, atribúty rohovej pečiatky a prehľad výkresu.

DWG je uzavretý binárny formát. Prečíta sa prevodom na DXF samostatným programom nastaveným v ACM_DWG_CONVERTER:
  * dwg2dxf z LibreDWG (slobodný softvér pod GPL; spúšťa sa ako samostatný program, nie je súčasťou aplikácie),
  * ODAFileConverter od Open Design Alliance (bezplatný na stiahnutie).
Program sa spúšťa bez shellu, v dočasnom priečinku, s časovým limitom a limitom veľkosti výstupu.

Prehľad výkresu (mierka, číslo a názov výkresu, miestnosti s plochami, počty blokov – napr. okná a dvere) sa zostaví
VÝHRADNE z textov a blokov uložených vo výkrese. Plochy sú tak, ako sú napísané vo výkrese; nič sa nemeria ani nedomýšľa."""
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .config import get_settings

MAX_DXF_OUT = 300 * 1024 * 1024
TEXT_ENTITIES = ("TEXT", "MTEXT", "ATTRIB", "DIMENSION")
MTEXT_CODES = re.compile(r"\\[ACcFfHhLlOoQqTtWwKkpx][^;\\]*;|\\[LlOoKk]|[{}]")
INSUNITS = {1: "palce", 2: "stopy", 4: "mm", 5: "cm", 6: "m", 14: "dm"}

DWG_VERSIONS = {
    "AC1009": "AutoCAD R11/R12", "AC1012": "AutoCAD R13", "AC1014": "AutoCAD R14", "AC1015": "AutoCAD 2000",
    "AC1018": "AutoCAD 2004", "AC1021": "AutoCAD 2007", "AC1024": "AutoCAD 2010", "AC1027": "AutoCAD 2013",
    "AC1032": "AutoCAD 2018",
}

NUMBER_TAGS = ("CISLO_VYKRESU", "CISLOVYKRESU", "C_VYKRESU", "CIS_VYKRESU", "CISLO_VYK", "DRAWING_NO", "DRAWING_NUMBER",
               "DWG_NO", "DWGNO", "CISLO", "NUMBER")
TITLE_TAGS = ("NAZOV_VYKRESU", "NAZOVVYKRESU", "NAZOV_VYK", "NAZOV", "OBSAH", "TITLE", "DRAWING_TITLE")
SCALE_TAGS = ("MIERKA", "SCALE", "M")
SCALE_RE = re.compile(r"(?:\bM\s*|mierka\s*[:=]?\s*|scale\s*[:=]?\s*)1\s*:\s*(\d{1,5})\b", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?:č\.|čís\.|číslo)\s*(?:výkresu|výkr\.)\s*[:.]?\s*([A-Z0-9][A-Z0-9./_-]{1,29})", re.IGNORECASE)
AREA = r"(\d{1,5}(?:[.,]\d{1,3})?)\s*m(?:2|²|\^2)"
ROOM_INLINE = re.compile(r"^\s*(?:(\d{1,2}[.,]\d{2,3}|[A-Z]?\d{2,4})\s+)?([^\d\n]{3,60}?)[\s,:;–-]*" + AREA + r"\s*$", re.IGNORECASE)
AREA_ONLY = re.compile(r"^\s*(?:[Ss]\s*=\s*|[Pp]locha\s*[:=]?\s*)?" + AREA + r"\s*$")
ROOM_NO = re.compile(r"^\s*(\d{1,2}[.,]\d{2,3}|[A-Z]?\d{2,4})\s*$")
MAX_ROOMS = 300
MAX_BLOCKS = 40
MAX_ATTRS = 60


class DwgError(Exception):
    pass


@dataclass
class Dxf:
    texts: list[str] = field(default_factory=list)
    layers: set[str] = field(default_factory=set)
    blocks: Counter = field(default_factory=Counter)
    attributes: dict[str, str] = field(default_factory=dict)
    units: str | None = None
    dimensions: int = 0


# ------------------------------------------------------------ čítanie textového DXF
def parse_dxf(text: str) -> Dxf:
    lines = text.splitlines()
    out = Dxf()
    section = block = entity = None
    buf: list[str] = []
    tag = insert_name = None
    header_var = None

    def close() -> None:
        if entity in TEXT_ENTITIES and buf and not (section == "BLOCKS" and (block or "").startswith("*")):
            t = "".join(buf)
            if entity == "MTEXT":
                t = MTEXT_CODES.sub("", t.replace("\\P", "\n"))
            t = t.strip()
            if t and t != "<>":
                out.texts.append(t)
                if entity == "ATTRIB" and tag and len(out.attributes) < MAX_ATTRS:
                    out.attributes.setdefault(tag.upper(), t)
        if entity == "INSERT" and section == "ENTITIES" and insert_name and not insert_name.startswith("*"):
            out.blocks[insert_name] += 1
        if entity == "DIMENSION" and section == "ENTITIES":
            out.dimensions += 1

    for i in range(0, len(lines) - 1, 2):
        code, value = lines[i].strip(), lines[i + 1].rstrip()
        if code == "0":
            close()
            entity, buf, tag, insert_name = value.strip(), [], None, None
            if entity == "ENDSEC":
                section = None
            elif entity == "ENDBLK":
                block = None
            continue
        if entity == "SECTION" and code == "2":
            section = value.strip()
            continue
        if section == "HEADER":
            if code == "9":
                header_var = value.strip()
            elif code == "70" and header_var == "$INSUNITS":
                try:
                    out.units = INSUNITS.get(int(value.strip()))
                except ValueError:
                    pass
            continue
        if entity == "BLOCK" and code == "2":
            block = value.strip()
        elif code in ("1", "3") and entity in TEXT_ENTITIES:
            buf.append(value)
        elif code == "2" and entity == "ATTRIB":
            tag = value.strip()
        elif code == "2" and entity == "INSERT":
            insert_name = value.strip()
        elif code == "8" and value.strip():
            out.layers.add(value.strip())
        elif code == "2" and entity == "LAYER" and value.strip():
            out.layers.add(value.strip())
    close()
    return out


# ------------------------------------------------------------ prehľad výkresu
def _area(v: str) -> Decimal | None:
    try:
        d = Decimal(v.replace(",", "."))
    except InvalidOperation:
        return None
    return d if 0 < d < 100_000 else None


def _rooms(texts: list[str]) -> list[dict]:
    lines = [ln.strip() for t in texts for ln in t.split("\n") if ln.strip()]
    rooms: list[dict] = []
    for i, ln in enumerate(lines):
        m = ROOM_INLINE.match(ln)
        if m and m.group(2).strip(" .:-–").strip():
            name = m.group(2).strip(" .:-–")
            if not re.search(r"[A-Za-zÁ-ž]{3}", name):
                continue
            area = _area(m.group(3))
            if area is not None:
                rooms.append({"number": m.group(1), "name": name, "area_m2": float(area), "text": ln[:120]})
        elif AREA_ONLY.match(ln) and i > 0:
            area = _area(AREA_ONLY.match(ln).group(1))
            prev = lines[i - 1]
            number = None
            if ROOM_NO.match(prev):
                continue
            if i > 1 and ROOM_NO.match(lines[i - 2]):
                number = ROOM_NO.match(lines[i - 2]).group(1)
            if area is not None and re.search(r"[A-Za-zÁ-ž]{3}", prev) and not AREA_ONLY.match(prev) and len(prev) <= 60:
                rooms.append({"number": number, "name": prev.strip(" .:-–"), "area_m2": float(area),
                              "text": f"{prev} {ln}"[:120]})
        if len(rooms) >= MAX_ROOMS:
            break
    return rooms


def _pick(attrs: dict[str, str], tags: tuple[str, ...]) -> str | None:
    for t in tags:
        if attrs.get(t):
            return attrs[t][:200]
    return None


def summarize(d: Dxf, source: str) -> dict:
    scales = []
    for t in [*d.texts, *(v for v in d.attributes.values())]:
        for m in SCALE_RE.finditer(t):
            s = f"1:{m.group(1)}"
            if s not in scales:
                scales.append(s)
    scale_attr = _pick(d.attributes, SCALE_TAGS)
    if scale_attr and re.fullmatch(r"\s*1\s*:\s*\d{1,5}\s*", scale_attr):
        s = scale_attr.replace(" ", "")
        if s not in scales:
            scales.insert(0, s)
    number = _pick(d.attributes, NUMBER_TAGS)
    if not number:
        for t in d.texts:
            m = NUMBER_RE.search(t)
            if m:
                number = m.group(1)
                break
    rooms = _rooms(d.texts)
    total = sum((Decimal(str(r["area_m2"])) for r in rooms), Decimal(0))
    return {
        "source": source,
        "units": d.units,
        "scales": scales[:10],
        "drawing_number": number,
        "title": _pick(d.attributes, TITLE_TAGS),
        "attributes": dict(list(d.attributes.items())[:MAX_ATTRS]),
        "rooms": rooms,
        "rooms_area_total_m2": float(total) if rooms else None,
        "blocks": [{"name": n[:120], "count": c} for n, c in d.blocks.most_common(MAX_BLOCKS)],
        "layers": sorted(d.layers)[:500],
        "text_count": len(d.texts),
        "dimension_count": d.dimensions,
        "note": "Prehľad je zostavený iba z textov a blokov uložených vo výkrese. Plochy sú tak, ako sú napísané vo výkrese; "
                "výkres sa nemeria a nič sa nedopočítava okrem súčtu uvedených plôch.",
    }


def summary_text(s: dict) -> str:
    """Prehľad výkresu ako text – uloží sa medzi časti, aby sa dal vyhľadať a citovať."""
    out = []
    if s.get("title"):
        out.append(f"Názov výkresu: {s['title']}")
    if s.get("drawing_number"):
        out.append(f"Číslo výkresu: {s['drawing_number']}")
    if s.get("scales"):
        out.append("Mierka: " + ", ".join(s["scales"]))
    if s.get("units"):
        out.append(f"Jednotky výkresu: {s['units']}")
    if s.get("rooms"):
        out.append("Miestnosti a plochy podľa textov vo výkrese:")
        out += [f"  {(r['number'] + ' ') if r['number'] else ''}{r['name']}: {str(r['area_m2']).replace('.', ',')} m²"
                for r in s["rooms"]]
        out.append(f"Súčet uvedených plôch: {str(s['rooms_area_total_m2']).replace('.', ',')} m²")
    if s.get("blocks"):
        out.append("Počty vložených blokov (napr. okná, dvere, zariadenie):")
        out += [f"  {b['name']}: {b['count']} ks" for b in s["blocks"]]
    if s.get("attributes"):
        out.append("Údaje z pečiatky výkresu: " + "; ".join(f"{k} = {v}" for k, v in s["attributes"].items()))
    return "\n".join(out)


# ------------------------------------------------------------ DWG
def dwg_version(data: bytes) -> str:
    ver = data[:6].decode("ascii", "replace")
    return DWG_VERSIONS.get(ver, f"neznáma verzia {ver!r}")


def converter() -> str | None:
    path = get_settings().dwg_converter
    if not path:
        return None
    return shutil.which(path) or (path if os.path.isfile(path) and os.access(path, os.X_OK) else None)


def convert_dwg(data: bytes) -> bytes:
    """DWG → textový DXF externým programom. Vyhodí DwgError so zrozumiteľnou správou."""
    exe = converter()
    if exe is None:
        raise DwgError("Prevod DWG nie je na serveri nastavený.")
    timeout = get_settings().dwg_timeout_seconds
    with tempfile.TemporaryDirectory(prefix="acm-dwg-") as tmp:
        src_dir, out_dir = Path(tmp, "in"), Path(tmp, "out")
        src_dir.mkdir()
        out_dir.mkdir()
        src = src_dir / "vykres.dwg"
        src.write_bytes(data)
        if "odafileconverter" in Path(exe).name.lower():
            args = [exe, str(src_dir), str(out_dir), "ACAD2018", "DXF", "0", "1", "*.DWG"]
        else:
            args = [exe, "-y", "-o", str(out_dir / "vykres.dxf"), str(src)]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "LANG": "C.UTF-8"}
        try:
            subprocess.run(args, capture_output=True, timeout=timeout, check=False, cwd=tmp, env=env)  # noqa: S603 – program z konfigurácie, bez shellu
        except subprocess.TimeoutExpired as e:
            raise DwgError("Prevod výkresu DWG trval príliš dlho.") from e
        except OSError as e:
            raise DwgError("Program na prevod DWG sa nepodarilo spustiť.") from e
        outs = sorted(out_dir.glob("*.dxf")) + sorted(out_dir.glob("*.DXF"))
        if not outs or outs[0].stat().st_size == 0:
            raise DwgError("Výkres DWG sa nepodarilo previesť (poškodený súbor alebo nepodporovaná verzia).")
        if outs[0].stat().st_size > MAX_DXF_OUT:
            raise DwgError("Prevedený výkres je príliš veľký na spracovanie.")
        return outs[0].read_bytes()
