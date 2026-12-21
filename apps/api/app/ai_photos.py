"""Etapa 22: príprava fotky pre AI a spracovanie odpovede modelu (čisté funkcie, bez databázy)."""
import base64
import io
import re
from dataclasses import dataclass

MAX_EDGE = 1600
MAX_FINDINGS = 15
CONFIDENCE_CAP = 0.6          # fotka je iba podnet na kontrolu, nikdy nie dôkaz
CATEGORIES = {"safety", "quality", "progress", "material", "other"}
SEVERITIES = {"low", "medium", "high", "critical"}

# Vety, ktoré AI nesmie tvrdiť (statická bezpečnosť, zákonná zhoda, identita osôb).
FORBIDDEN = re.compile(
    r"(staticky\s+(bezpečn|v\s+poriadku|vyhovuj)|nosnosť\s+je\s+(dostatočn|v\s+poriadku)|spĺňa\s+(normu|stn|predpis|zákon)"
    r"|je\s+v\s+súlade\s+s\s+(normou|stn|predpismi|zákonom)|bezpečná\s+konštrukcia)", re.IGNORECASE)


def prepare_image(data: bytes) -> str:
    """Zmenší fotku, odstráni metadáta (EXIF vrátane GPS) a vráti JPEG v base64 na odoslanie modelu."""
    from PIL import Image, ImageOps

    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")      # otočenie podľa EXIF, potom sa EXIF zahodí
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)               # nový súbor bez metadát
    return base64.b64encode(buf.getvalue()).decode()


SYSTEM = (
    "Si asistent kontroly kvality a BOZP na stavbe. Dostaneš jednu fotku zo stavebného denníka. "
    "Popíš iba to, čo je na fotke skutočne viditeľné. Navrhni možné nedostatky kvality (napr. trhliny, vlhkosť, korózia, "
    "nedostatočné krytie výstuže, poškodenie, neporiadok s materiálom) a BOZP (napr. chýbajúca prilba alebo reflexná vesta, "
    "nezabezpečený okraj alebo otvor, chýbajúce zábradlie, nestabilné lešenie, nezabezpečený výkop, nebezpečne uložený materiál). "
    "Pravidlá: Nikdy netvrď, že konštrukcia je staticky bezpečná ani že spĺňa normy alebo zákony – to posudzuje iba odborník. "
    "Neidentifikuj osoby a neuvádzaj mená, tváre ani iné osobné znaky; o ľuďoch píš iba vo vzťahu k ochranným pomôckam. "
    "Ak si nie si istý, uveď nízku istotu. Nevymýšľaj veci, ktoré na fotke nie sú. Píš po slovensky.\n"
    "Odpovedz iba JSON objektom: {\"summary\": \"čo je na fotke (1–2 vety)\", \"items\": [{\"category\": "
    "\"safety|quality|progress|material|other\", \"label\": \"krátky názov\", \"description\": \"čo presne vidíš a prečo je to "
    "podozrivé\", \"severity\": \"low|medium|high|critical alebo null\", \"region\": {\"x1\":0-1,\"y1\":0-1,\"x2\":0-1,\"y2\":0-1} "
    "alebo null, \"confidence\": 0-1}]}"
)


def messages(image_b64: str, caption: str | None, project: str) -> list[dict]:
    text = f"Stavba: {project}." + (f" Popis fotky od používateľa: {caption}" if caption else "")
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": [{"type": "text", "text": text},
                                     {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}]},
    ]


@dataclass
class PhotoFinding:
    category: str
    label: str
    description: str | None
    severity: str | None
    region: dict | None
    confidence: float


def _region(r) -> dict | None:
    if not isinstance(r, dict):
        return None
    try:
        vals = {k: float(r[k]) for k in ("x1", "y1", "x2", "y2")}
    except (KeyError, TypeError, ValueError):
        return None
    if not all(0 <= v <= 1 for v in vals.values()):
        return None
    x1, x2 = sorted((vals["x1"], vals["x2"]))
    y1, y2 = sorted((vals["y1"], vals["y2"]))
    if x2 - x1 < 0.01 or y2 - y1 < 0.01:
        return None
    return {"x1": round(x1, 4), "y1": round(y1, 4), "x2": round(x2, 4), "y2": round(y2, 4)}


def _clean(s, limit: int) -> str | None:
    if not isinstance(s, str):
        return None
    s = " ".join(s.split())
    return s[:limit] or None


def parse(data: dict) -> tuple[str | None, list[PhotoFinding], int]:
    """Odpoveď modelu → (zhrnutie, návrhy, počet vyradených tvrdení). Neplatné položky sa zahodia, istota sa obmedzí."""
    summary = _clean(data.get("summary"), 2000)
    dropped = 0
    if summary and FORBIDDEN.search(summary):
        summary, dropped = None, 1
    out: list[PhotoFinding] = []
    items = data.get("items") if isinstance(data.get("items"), list) else []
    for it in items[: MAX_FINDINGS * 2]:
        if not isinstance(it, dict):
            continue
        label = _clean(it.get("label"), 200)
        cat = it.get("category") if it.get("category") in CATEGORIES else "other"
        desc = _clean(it.get("description"), 2000)
        if not label:
            continue
        if FORBIDDEN.search(label) or (desc and FORBIDDEN.search(desc)):
            dropped += 1
            continue
        sev = it.get("severity") if it.get("severity") in SEVERITIES and cat in ("safety", "quality") else None
        try:
            conf = float(it.get("confidence"))
        except (TypeError, ValueError):
            conf = 0.3
        conf = round(min(max(conf, 0.0), 1.0) * CONFIDENCE_CAP, 2)
        out.append(PhotoFinding(cat, label, desc, sev, _region(it.get("region")), conf))
        if len(out) >= MAX_FINDINGS:
            break
    order = {"safety": 0, "quality": 1, "material": 2, "progress": 3, "other": 4}
    sev_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, None: 4}
    out.sort(key=lambda f: (order[f.category], sev_rank[f.severity], -f.confidence))
    return summary, out, dropped
