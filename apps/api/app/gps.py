"""Prijímanie GPS údajov: prevod rôznych formátov na jeden vnútorný tvar.

Podporované: vlastný JSON (jedna poloha alebo dávka), Traccar (forward.type=json) a CSV export z telematiky.
MQTT a TCP protokoly prevádza samostatný most (tools/gps-bridge), ktorý posiela vlastný JSON.
Overenie súradníc, času, duplicít a oprávnenia robí databáza (fleet.ingest)."""
import csv
import hashlib
import io
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

MAX_POINTS = 1000
KNOT = 1.852

ALIASES: dict[str, tuple[str, ...]] = {
    "device_id": ("device_id", "deviceid", "imei", "uniqueid", "device", "zariadenie"),
    "recorded_at": ("recorded_at", "timestamp", "time", "datetime", "fixtime", "gps_time", "cas", "čas", "datum", "dátum",
                    "datum a cas", "dátum a čas"),
    "lat": ("lat", "latitude", "zemepisna sirka", "zemepisná šírka", "sirka", "šírka"),
    "lng": ("lng", "lon", "long", "longitude", "zemepisna dlzka", "zemepisná dĺžka", "dlzka", "dĺžka"),
    "speed_kmh": ("speed_kmh", "speed", "rychlost", "rýchlosť", "speed (km/h)", "rýchlosť (km/h)"),
    "heading": ("heading", "course", "bearing", "angle", "smer"),
    "ignition": ("ignition", "acc", "zapalovanie", "zapaľovanie"),
    "moving": ("moving", "motion", "pohyb"),
    "odometer_km": ("odometer_km", "odometer", "mileage", "tachometer", "km"),
    "engine_hours": ("engine_hours", "motohodiny", "mth"),
    "fuel_liters": ("fuel_liters", "fuel", "palivo", "palivo (l)"),
    "fuel_pct": ("fuel_pct", "fuel_level", "palivo (%)"),
}
_LOOKUP = {a: k for k, names in ALIASES.items() for a in names}


class GpsFormatError(ValueError):
    pass


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _time(v: Any, tz: ZoneInfo | None = None) -> str | None:
    """ISO 8601, unix sekundy alebo milisekundy, bežný slovenský zápis z CSV. Čas bez zóny je UTC (v CSV časové pásmo firmy)."""
    if v is None or v == "":
        return None
    try:
        if isinstance(v, int | float) or (isinstance(v, str) and v.strip().replace(".", "", 1).isdigit() and len(v.strip()) >= 10):
            n = float(v)
            return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, UTC).isoformat()
        s = str(v).strip()
        for fmt in (None, "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
            try:
                d = datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
                return (d if d.tzinfo else d.replace(tzinfo=tz or UTC)).astimezone(UTC).isoformat()
            except ValueError:
                continue
    except (ValueError, OverflowError, OSError):
        pass
    return None      # databáza bod odmietne s dôvodom "chýba čas"


def _num(v: Any) -> str | None:
    """Číslo ako text (presné desatinné hodnoty); nečíselná hodnota zostane, aby ju databáza odmietla s dôvodom."""
    if v is None or v == "" or isinstance(v, bool):
        return None
    s = str(v).strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if s.lower() in ("nan", "inf", "-inf", "infinity", "-infinity"):
        return "x"
    return s


def _bool(v: Any) -> bool | None:
    if isinstance(v, bool) or v is None:
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "on", "yes", "ano", "áno", "zap"):
        return True
    return False if s in ("0", "false", "off", "no", "nie", "vyp") else None


def _point(raw: dict[str, Any], tz: ZoneInfo | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in raw.items():
        name = _LOOKUP.get(str(key).strip().lower().lstrip("\ufeff"))
        if name and out.get(name) is None:
            out[name] = value
    p: dict[str, Any] = {k: _num(out.get(k)) for k in (
        "lat", "lng", "speed_kmh", "heading", "odometer_km", "engine_hours", "fuel_liters", "fuel_pct")}
    p["recorded_at"] = _time(out.get("recorded_at"), tz)
    p["ignition"], p["moving"] = _bool(out.get("ignition")), _bool(out.get("moving"))
    if out.get("device_id") not in (None, ""):
        p["device_id"] = str(out["device_id"]).strip()[:64]
    return {k: v for k, v in p.items() if v is not None}


def _traccar(msg: dict[str, Any]) -> dict[str, Any]:
    """Traccar: rýchlosť v uzloch, vzdialenosti v metroch, motohodiny v milisekundách."""
    pos, attrs = msg["position"], msg["position"].get("attributes") or {}
    odo = attrs.get("odometer", attrs.get("totalDistance"))
    hours = attrs.get("hours")
    valid = pos.get("valid", True)
    p = {"device_id": (msg.get("device") or {}).get("uniqueId"), "recorded_at": pos.get("fixTime") or pos.get("deviceTime"),
         "lat": pos.get("latitude") if valid else None, "lng": pos.get("longitude") if valid else None,
         "speed_kmh": round(float(pos.get("speed") or 0) * KNOT, 2), "heading": pos.get("course"),
         "ignition": attrs.get("ignition"), "moving": attrs.get("motion"),
         "odometer_km": round(float(odo) / 1000, 3) if odo is not None else None,
         "engine_hours": round(float(hours) / 3_600_000, 2) if hours is not None else None,
         "fuel_liters": attrs.get("fuel"), "fuel_pct": attrs.get("fuelLevel")}
    return _point(p)


def normalize(payload: Any) -> list[dict[str, Any]]:
    """Prevedie telo požiadavky na zoznam bodov. Vyhodí GpsFormatError, ak formát nepoznáme."""
    device = None
    if isinstance(payload, dict) and isinstance(payload.get("positions"), list):
        device, items = payload.get("device_id"), payload["positions"]
    elif isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = [payload]
    else:
        raise GpsFormatError("Očakáva sa JSON objekt s polohou alebo zoznam polôh.")
    if not 1 <= len(items) <= MAX_POINTS:
        raise GpsFormatError(f"Dávka musí obsahovať 1 až {MAX_POINTS} polôh.")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise GpsFormatError("Každá poloha musí byť JSON objekt.")
        try:
            p = _traccar(it) if isinstance(it.get("position"), dict) else _point(it)
        except (TypeError, ValueError, AttributeError) as e:
            raise GpsFormatError("Poloha má neplatný formát.") from e
        if device is not None:
            p.setdefault("device_id", str(device)[:64])
        out.append(p)
    return out


def parse_csv(content: bytes, tz_name: str) -> list[dict[str, Any]]:
    for enc in ("utf-8-sig", "cp1250"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise GpsFormatError("Súbor nie je v kódovaní UTF-8 ani Windows-1250.")
    first = text.split("\n", 1)[0]
    delim = max(";,\t", key=first.count)
    rows = csv.DictReader(io.StringIO(text), delimiter=delim)
    known = {_LOOKUP.get(str(h).strip().lower()) for h in rows.fieldnames or []}
    if not {"recorded_at", "lat", "lng"} <= known:
        raise GpsFormatError("CSV musí mať stĺpce čas, lat a lng (prípadne speed, odometer, ignition, fuel).")
    tz = ZoneInfo(tz_name)
    points = [_point({k: v for k, v in r.items() if k is not None}, tz) for r in rows]
    if not points:
        raise GpsFormatError("CSV neobsahuje žiadne riadky.")
    if len(points) > 50_000:
        raise GpsFormatError("CSV môže mať najviac 50 000 riadkov.")
    for p in points:
        p.pop("device_id", None)
    return points
