"""Etapa 23: čítanie IFC modelu (BIM) – prvky, podlažia, typy, materiály a výkaz množstiev z IFC.

Množstvá sa berú iba z množstiev uložených v modeli (Qto_*). Nič sa nedopočítava ani neodhaduje:
ak prvok množstvo nemá, ostane prázdne a výkaz to uvedie.
"""
from __future__ import annotations

import math
import re

MAX_ELEMENTS = 50_000
SKIP_CLASSES = ("IfcFeatureElement", "IfcVirtualElement", "IfcSpatialElement", "IfcSpatialStructureElement")
LENGTH_KEYS = ("Length", "NetLength", "GrossLength")
AREA_KEYS = ("NetArea", "NetSideArea", "NetFootprintArea", "NetSurfaceArea", "GrossArea", "GrossSideArea",
             "GrossFootprintArea", "GrossSurfaceArea", "OuterSurfaceArea", "CrossSectionArea")
VOLUME_KEYS = ("NetVolume", "GrossVolume")
GUID_RE = re.compile(r"^[0-9A-Za-z_$]{22}$")


class IfcError(ValueError):
    """Súbor nie je čitateľný IFC model (správa je pre používateľa)."""


def _clip(v, n: int) -> str | None:
    if v is None:
        return None
    s = " ".join(str(v).split())
    return s[:n] or None


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if not math.isfinite(v) or v < 0 or v > 1e9:
        return None
    return float(v)


def _first(q: dict, keys: tuple[str, ...]) -> float | None:
    for k in keys:
        if k in q and (v := _num(q[k])) is not None:
            return v
    return None


def _storey(el, util) -> str | None:
    """Podlažie prvku: priamy kontajner, alebo kontajner celku, ktorého je prvok súčasťou."""
    cur = el
    for _ in range(20):
        if cur is None:
            return None
        c = util.get_container(cur)
        if c is not None:
            for _ in range(20):
                if c is None or c.is_a("IfcBuildingStorey"):
                    break
                c = util.get_aggregate(c)
            return _clip(c.Name or c.LongName, 120) if c is not None else None
        cur = util.get_aggregate(cur)
    return None


def parse(data: bytes) -> dict:
    """Prečíta IFC a vráti {schema, project, storeys[], elements[], truncated}. Pri chybe vyhodí IfcError."""
    import ifcopenshell
    import ifcopenshell.util.element as util
    import ifcopenshell.util.unit as uunit

    head = data[:2048].lstrip()
    if not head.startswith(b"ISO-10303-21"):
        raise IfcError("Súbor nie je IFC model (chýba hlavička ISO-10303-21). IFC XML ani IFC ZIP zatiaľ nepodporujeme.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    try:
        f = ifcopenshell.file.from_string(text)
        schema = str(f.schema)
    except Exception as e:  # noqa: BLE001 – knižnica hádže rôzne výnimky pri poškodenom súbore
        raise IfcError("IFC model sa nepodarilo prečítať – súbor je poškodený alebo neúplný.") from e
    if schema not in ("IFC2X3", "IFC4", "IFC4X3", "IFC4X3_ADD2"):
        raise IfcError(f"Verziu IFC {schema[:20]} zatiaľ nepodporujeme (podporujeme IFC2X3 a IFC4).")

    scale = {}
    for key, ut in (("l", "LENGTHUNIT"), ("a", "AREAUNIT"), ("v", "VOLUMEUNIT")):
        try:
            scale[key] = float(uunit.calculate_unit_scale(f, ut))
        except Exception:  # noqa: BLE001
            scale[key] = 1.0
    projects = f.by_type("IfcProject")
    project = _clip(projects[0].Name or projects[0].LongName, 200) if projects else None

    storeys = []
    for s in f.by_type("IfcBuildingStorey"):
        elev = getattr(s, "Elevation", None)
        ok = isinstance(elev, (int, float)) and math.isfinite(elev)
        storeys.append({"name": _clip(s.Name or s.LongName, 120) or "(bez názvu)",
                        "elevation": round(float(elev) * scale["l"], 3) if ok else None})
    storeys.sort(key=lambda s: (s["elevation"] is None, s["elevation"] or 0, s["name"]))

    elements, seen, truncated = [], set(), False
    for el in f.by_type("IfcElement"):
        if any(el.is_a(c) for c in SKIP_CLASSES):
            continue
        gid = el.GlobalId
        if not isinstance(gid, str) or not GUID_RE.match(gid) or gid in seen:
            continue
        if len(elements) >= MAX_ELEMENTS:
            truncated = True
            break
        seen.add(gid)
        storey = _storey(el, util)
        t = util.get_type(el)
        try:
            mats = [m.Name for m in util.get_materials(el) if getattr(m, "Name", None)]
        except Exception:  # noqa: BLE001
            mats = []
        qraw = {}
        try:
            for props in util.get_psets(el, qtos_only=True).values():
                for k, v in props.items():
                    if k != "id" and (n := _num(v)) is not None:
                        qraw.setdefault(k, n)
                        if len(qraw) >= 30:
                            break
        except Exception:  # noqa: BLE001
            qraw = {}
        length, area, volume = _first(qraw, LENGTH_KEYS), _first(qraw, AREA_KEYS), _first(qraw, VOLUME_KEYS)
        elements.append({
            "global_id": gid,
            "ifc_class": el.is_a()[:60],
            "name": _clip(el.Name, 200),
            "type_name": _clip(t.Name, 200) if t is not None else None,
            "storey": storey,
            "material": _clip(", ".join(dict.fromkeys(mats)), 300),
            "length_m": round(length * scale["l"], 4) if length is not None else None,
            "area_m2": round(area * scale["a"], 4) if area is not None else None,
            "volume_m3": round(volume * scale["v"], 4) if volume is not None else None,
            "quantities": {k: round(v, 6) for k, v in list(qraw.items())[:30]},
        })
    return {"schema": schema, "project": project, "storeys": storeys[:500], "elements": elements, "truncated": truncated}
