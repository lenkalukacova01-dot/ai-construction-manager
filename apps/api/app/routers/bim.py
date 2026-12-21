"""Etapa 23: BIM / IFC model – spracovanie modelu, prvky, prepojenie s rozpočtom (5D) a harmonogramom (4D)."""
import asyncio
import json
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, model_validator

from .. import bim, storage
from ..deps import user_db
from ..schemas import StrictModel

router = APIRouter(tags=["BIM model"])

MAX_IFC_BYTES = 100 * 1024 * 1024
IFC_MIME = {"application/x-step", "application/ifc", "model/ifc", "application/octet-stream", "text/plain"}
Basis = Literal["length", "area", "volume", "count"]
REPORT_NOTE = ("Porovnanie je informatívne. Množstvá z modelu sú iba tie, ktoré uložil projektant do IFC (Qto); nič sa "
               "nedopočítava. Rozpočet ani harmonogram sa prepojením nemenia. Rozdiely overte pred objednávkou či fakturáciou.")
UNIT_BASIS = {"m": "length", "bm": "length", "mb": "length", "m2": "area", "m3": "volume",
              "ks": "count", "kus": "count", "kusov": "count", "pc": "count", "pcs": "count"}


def basis_for(unit: str) -> str | None:
    u = unit.lower().replace("²", "2").replace("³", "3").replace(" ", "").rstrip(".")
    return UNIT_BASIS.get(u)


def _is_ifc(v: dict) -> bool:
    return v["file_name"].lower().endswith(".ifc") and v["mime_type"] in IFC_MIME


# ------------------------------------------------------------ modely
class ModelOut(BaseModel):
    id: UUID
    project_id: UUID
    document_id: UUID
    document_title: str
    version_id: UUID
    version_no: int
    file_name: str
    ifc_schema: str
    ifc_project: str | None
    element_count: int
    truncated: bool
    link_count: int
    created_at: datetime
    created_by_name: str | None


MODEL_SQL = (
    "SELECT m.id, m.project_id, m.document_id, d.title AS document_title, m.version_id, m.version_no, v.file_name, m.ifc_schema,"
    " m.ifc_project, m.element_count, m.truncated, m.created_at,"
    " (SELECT count(*) FROM bim.element_links l WHERE l.model_id = m.id) AS link_count,"
    " core.colleague_name(m.organization_id, m.created_by) AS created_by_name"
    " FROM bim.models m JOIN documents.documents d ON d.id = m.document_id"
    " JOIN documents.document_versions v ON v.id = m.version_id")


@router.get("/projects/{project_id}/bim-models", response_model=list[ModelOut], summary="BIM modely stavby")
async def list_models(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[ModelOut]:
    rows = await (await conn.execute(MODEL_SQL + " WHERE m.project_id = %s ORDER BY d.title, m.version_no DESC", [project_id])).fetchall()
    return [ModelOut(**r) for r in rows]


@router.get("/documents/{document_id}/bim-models", response_model=list[ModelOut], summary="BIM modely verzií dokumentu")
async def document_models(document_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[ModelOut]:
    rows = await (await conn.execute(MODEL_SQL + " WHERE m.document_id = %s ORDER BY m.version_no DESC", [document_id])).fetchall()
    return [ModelOut(**r) for r in rows]


async def _model(conn: AsyncConnection, model_id: UUID) -> dict:
    row = await (await conn.execute(
        MODEL_SQL.replace("SELECT m.id,", "SELECT m.organization_id, m.storeys, v.storage_key, v.mime_type,"
                          " core.has_project_permission(m.project_id, 'document.write') AS can_manage,"
                          " core.has_project_permission(m.project_id, 'budget.read') AS can_budget,"
                          " core.has_project_permission(m.project_id, 'schedule.read') AS can_schedule, m.id,")
        + " WHERE m.id = %s", [model_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Model neexistuje alebo k nemu nemáte prístup.")
    return row


@router.post("/document-versions/{version_id}/bim", status_code=201, response_model=ModelOut, summary="Spracovať IFC model")
async def process(version_id: UUID, conn: AsyncConnection = Depends(user_db)):
    v = await (await conn.execute(
        "SELECT v.id, v.organization_id, v.project_id, v.document_id, v.storage_key, v.file_name, v.mime_type, v.size_bytes,"
        " v.status::text AS status, core.has_project_permission(v.project_id, 'document.write') AS can_manage"
        " FROM documents.document_versions v WHERE v.id = %s", [version_id])).fetchone()
    if v is None:
        raise HTTPException(404, "Dokument neexistuje alebo k nemu nemáte prístup.")
    if not v["can_manage"]:
        raise HTTPException(403, "Spracovať model smie iba ten, kto smie zapisovať dokumenty stavby.")
    if v["status"] != "ready":
        raise HTTPException(409, "Táto verzia dokumentu ešte nie je nahratá.")
    if not _is_ifc(v):
        raise HTTPException(422, "Spracovať možno iba IFC model (súbor .ifc).")
    if v["size_bytes"] > MAX_IFC_BYTES:
        raise HTTPException(422, "IFC model je príliš veľký (najviac 100 MB).")
    if await (await conn.execute("SELECT 1 FROM bim.models WHERE version_id = %s", [version_id])).fetchone():
        raise HTTPException(409, "Táto verzia modelu už je spracovaná.")
    storage.ensure_configured()
    data = await asyncio.to_thread(storage.read_bytes, v["storage_key"], MAX_IFC_BYTES)
    try:
        parsed = await asyncio.to_thread(bim.parse, data)
    except bim.IfcError as e:
        raise HTTPException(422, str(e)) from None
    del data
    els = parsed["elements"]
    m = await (await conn.execute(
        "INSERT INTO bim.models (organization_id, project_id, document_id, version_id, version_no, ifc_schema, ifc_project, storeys,"
        " element_count, truncated, created_by) VALUES (%s, %s, %s, %s, 1, %s, %s, %s, %s, %s, auth.uid()) RETURNING id",
        [v["organization_id"], v["project_id"], v["document_id"], version_id, parsed["schema"], parsed["project"],
         json.dumps(parsed["storeys"]), len(els), parsed["truncated"]])).fetchone()
    for i in range(0, len(els), 2000):
        await conn.execute(
            "INSERT INTO bim.elements (organization_id, project_id, model_id, global_id, ifc_class, name, type_name, storey, material,"
            " length_m, area_m2, volume_m3, quantities)"
            " SELECT %s, %s, %s, x.global_id, x.ifc_class, x.name, x.type_name, x.storey, x.material, x.length_m, x.area_m2,"
            " x.volume_m3, coalesce(x.quantities, '{}') FROM jsonb_to_recordset(%s::jsonb) AS x(global_id text, ifc_class text,"
            " name text, type_name text, storey text, material text, length_m numeric, area_m2 numeric, volume_m3 numeric,"
            " quantities jsonb)",
            [v["organization_id"], v["project_id"], m["id"], json.dumps(els[i:i + 2000])])
    row = await (await conn.execute(MODEL_SQL + " WHERE m.id = %s", [m["id"]])).fetchone()
    return JSONResponse(json.loads(ModelOut(**row).model_dump_json()), status_code=201)


@router.delete("/bim-models/{model_id}", status_code=204, summary="Odstrániť spracovaný model (súbor ostáva)")
async def delete_model(model_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    m = await _model(conn, model_id)
    if not m["can_manage"]:
        raise HTTPException(403, "Odstrániť model smie iba ten, kto smie zapisovať dokumenty stavby.")
    await conn.execute("DELETE FROM bim.models WHERE id = %s", [model_id])


# ------------------------------------------------------------ prehľad
class Group(BaseModel):
    key: str
    count: int
    length_m: float
    area_m2: float
    volume_m3: float
    linked: int


class Summary(BaseModel):
    model: ModelOut
    storeys: list[dict]
    by_storey: list[Group]
    by_class: list[Group]
    without_quantities: int
    previous_model_id: UUID | None
    can_manage: bool
    can_budget: bool
    can_schedule: bool


def _groups(rows: list[dict]) -> list[Group]:
    return [Group(key=r["key"] or "(nezaradené)", count=r["n"], length_m=float(r["l"] or 0), area_m2=float(r["a"] or 0),
                  volume_m3=float(r["v"] or 0), linked=r["linked"]) for r in rows]


@router.get("/bim-models/{model_id}", response_model=Summary, summary="Prehľad modelu podľa podlaží a typov prvkov")
async def summary(model_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Summary:
    m = await _model(conn, model_id)
    agg = (" count(*)::int AS n, sum(e.length_m) AS l, sum(e.area_m2) AS a, sum(e.volume_m3) AS v,"
           " count(*) FILTER (WHERE EXISTS (SELECT 1 FROM bim.element_links k WHERE k.element_id = e.id))::int AS linked"
           " FROM bim.elements e WHERE e.model_id = %s")
    by_storey = await (await conn.execute(f"SELECT e.storey AS key, {agg} GROUP BY 1 ORDER BY 1 NULLS LAST", [model_id])).fetchall()
    by_class = await (await conn.execute(f"SELECT e.ifc_class AS key, {agg} GROUP BY 1 ORDER BY 2 DESC, 1", [model_id])).fetchall()
    missing = await (await conn.execute(
        "SELECT count(*)::int AS n FROM bim.elements WHERE model_id = %s AND length_m IS NULL AND area_m2 IS NULL AND volume_m3 IS NULL",
        [model_id])).fetchone()
    prev = await (await conn.execute(
        "SELECT id FROM bim.models WHERE document_id = %s AND version_no < %s ORDER BY version_no DESC LIMIT 1",
        [m["document_id"], m["version_no"]])).fetchone()
    order = {s["name"]: i for i, s in enumerate(m["storeys"])}
    storey_groups = sorted(_groups(by_storey), key=lambda g: order.get(g.key, 10_000))
    return Summary(model=ModelOut(**m), storeys=m["storeys"], by_storey=storey_groups, by_class=_groups(by_class),
                   without_quantities=missing["n"], previous_model_id=prev["id"] if prev else None,
                   can_manage=m["can_manage"], can_budget=m["can_budget"], can_schedule=m["can_schedule"])


class LinkOut(BaseModel):
    id: UUID
    kind: Literal["budget", "activity"]
    target_id: UUID
    code: str | None
    name: str | None
    unit: str | None
    basis: str | None


class ElementOut(BaseModel):
    id: UUID
    global_id: str
    ifc_class: str
    name: str | None
    type_name: str | None
    storey: str | None
    material: str | None
    length_m: float | None
    area_m2: float | None
    volume_m3: float | None
    quantities: dict
    links: list[LinkOut]


class ElementPage(BaseModel):
    total: int
    items: list[ElementOut]


@router.get("/bim-models/{model_id}/elements", response_model=ElementPage, summary="Prvky modelu s filtrom")
async def elements(model_id: UUID, storey: str | None = Query(None, max_length=120), no_storey: bool = False,
                   ifc_class: str | None = Query(None, max_length=64),
                   q: str | None = Query(None, max_length=100), linked: bool | None = None,
                   global_ids: str | None = Query(None, max_length=23 * 200, description="GlobalId oddelené čiarkou"),
                   limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0, le=50000),
                   conn: AsyncConnection = Depends(user_db)) -> ElementPage:
    await _model(conn, model_id)
    where, args = ["e.model_id = %s"], [model_id]
    if no_storey or storey == "":
        where.append("e.storey IS NULL")
    elif storey is not None:
        where.append("e.storey = %s")
        args.append(storey)
    if ifc_class:
        where.append("e.ifc_class = %s")
        args.append(ifc_class)
    if q:
        where.append("(e.name ILIKE %s OR e.type_name ILIKE %s OR e.material ILIKE %s OR e.global_id = %s)")
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args += [like, like, like, q]
    if linked is not None:
        where.append(("" if linked else "NOT ") + "EXISTS (SELECT 1 FROM bim.element_links k WHERE k.element_id = e.id)")
    if global_ids:
        where.append("e.global_id = ANY(%s)")
        args.append([g for g in global_ids.split(",") if g][:200])
    w = " AND ".join(where)
    total = (await (await conn.execute(f"SELECT count(*)::int AS n FROM bim.elements e WHERE {w}", args)).fetchone())["n"]
    rows = await (await conn.execute(
        "SELECT e.*, coalesce((SELECT jsonb_agg(jsonb_build_object('id', l.id,"
        " 'kind', CASE WHEN l.budget_item_id IS NULL THEN 'activity' ELSE 'budget' END,"
        " 'target_id', coalesce(l.budget_item_id, l.activity_id), 'code', coalesce(b.code, a.code), 'name', coalesce(b.name, a.name),"
        " 'unit', b.unit, 'basis', l.basis) ORDER BY l.created_at)"
        " FROM bim.element_links l LEFT JOIN budgets.budget_items b ON b.id = l.budget_item_id"
        " LEFT JOIN schedule.activities a ON a.id = l.activity_id WHERE l.element_id = e.id), '[]') AS links"
        f" FROM bim.elements e WHERE {w} ORDER BY e.storey NULLS LAST, e.ifc_class, e.name NULLS LAST, e.global_id"
        " LIMIT %s OFFSET %s", [*args, limit, offset])).fetchall()
    return ElementPage(total=total, items=[ElementOut(**r) for r in rows])


# ------------------------------------------------------------ prepojenia
class LinkIn(StrictModel):
    element_ids: list[UUID] = Field(..., min_length=1, max_length=2000)
    budget_item_id: UUID | None = None
    activity_id: UUID | None = None
    basis: Basis | None = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.budget_item_id is None) == (self.activity_id is None):
            raise ValueError("Zvoľte buď položku rozpočtu, alebo činnosť harmonogramu.")
        if self.activity_id is not None and self.basis is not None:
            raise ValueError("Pri činnosti harmonogramu sa základ množstva nezadáva.")
        return self


class LinkResult(BaseModel):
    created: int
    already: int
    basis: str | None


@router.post("/bim-models/{model_id}/links", response_model=LinkResult, summary="Prepojiť prvky s rozpočtom alebo harmonogramom")
async def link(model_id: UUID, body: LinkIn, conn: AsyncConnection = Depends(user_db)):
    m = await _model(conn, model_id)
    if not m["can_manage"]:
        raise HTTPException(403, "Prepájať prvky smie iba ten, kto smie zapisovať dokumenty stavby.")
    basis = None
    if body.budget_item_id is not None:
        item = await (await conn.execute("SELECT unit FROM budgets.budget_items WHERE id = %s AND project_id = %s",
                                         [body.budget_item_id, m["project_id"]])).fetchone()
        if item is None:
            raise HTTPException(404, "Položka rozpočtu neexistuje alebo k nej nemáte prístup.")
        basis = body.basis or basis_for(item["unit"])
        if basis is None:
            raise HTTPException(422, f"Jednotku položky „{item['unit']}“ neviem priradiť k množstvu z modelu. Zvoľte základ "
                                     "(dĺžka, plocha, objem alebo kusy).")
    ids = list(dict.fromkeys(body.element_ids))
    found = await (await conn.execute("SELECT count(*)::int AS n FROM bim.elements WHERE model_id = %s AND id = ANY(%s)",
                                      [model_id, ids])).fetchone()
    if found["n"] != len(ids):
        raise HTTPException(422, "Niektoré prvky nepatria k tomuto modelu.")
    target_col = "budget_item_id" if body.budget_item_id else "activity_id"
    cur = await conn.execute(
        f"INSERT INTO bim.element_links (organization_id, project_id, model_id, element_id, {target_col}, basis, created_by)"
        " SELECT %s, %s, %s, x, %s, %s, auth.uid() FROM unnest(%s::uuid[]) AS x"
        f" WHERE NOT EXISTS (SELECT 1 FROM bim.element_links l WHERE l.element_id = x AND l.{target_col} = %s)",
        [m["organization_id"], m["project_id"], model_id, body.budget_item_id or body.activity_id, basis, ids,
         body.budget_item_id or body.activity_id])
    return LinkResult(created=cur.rowcount, already=len(ids) - cur.rowcount, basis=basis)


@router.delete("/bim-links/{link_id}", status_code=204, summary="Zrušiť prepojenie prvku")
async def unlink(link_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    row = await (await conn.execute(
        "SELECT core.has_project_permission(project_id, 'document.write') AS ok FROM bim.element_links WHERE id = %s",
        [link_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Prepojenie neexistuje alebo k nemu nemáte prístup.")
    if not row["ok"]:
        raise HTTPException(403, "Rušiť prepojenia smie iba ten, kto smie zapisovať dokumenty stavby.")
    await conn.execute("DELETE FROM bim.element_links WHERE id = %s", [link_id])


class CarryIn(StrictModel):
    from_model_id: UUID


class CarryResult(BaseModel):
    copied: int
    already: int
    missing_elements: int


@router.post("/bim-models/{model_id}/carry-links", response_model=CarryResult,
             summary="Preniesť prepojenia z predchádzajúcej verzie modelu (podľa GlobalId)")
async def carry(model_id: UUID, body: CarryIn, conn: AsyncConnection = Depends(user_db)):
    m = await _model(conn, model_id)
    src = await _model(conn, body.from_model_id)
    if not m["can_manage"]:
        raise HTTPException(403, "Prenášať prepojenia smie iba ten, kto smie zapisovať dokumenty stavby.")
    if src["project_id"] != m["project_id"] or src["id"] == m["id"]:
        raise HTTPException(422, "Prepojenia možno preniesť iba z iného modelu tej istej stavby.")
    total = (await (await conn.execute("SELECT count(*)::int AS n FROM bim.element_links WHERE model_id = %s",
                                       [src["id"]])).fetchone())["n"]
    missing = (await (await conn.execute(
        "SELECT count(*)::int AS n FROM bim.element_links l JOIN bim.elements se ON se.id = l.element_id"
        " WHERE l.model_id = %s AND NOT EXISTS (SELECT 1 FROM bim.elements ne WHERE ne.model_id = %s AND ne.global_id = se.global_id)",
        [src["id"], model_id])).fetchone())["n"]
    cur = await conn.execute(
        "INSERT INTO bim.element_links (organization_id, project_id, model_id, element_id, budget_item_id, activity_id, basis, created_by)"
        " SELECT %s, %s, %s, ne.id, l.budget_item_id, l.activity_id, l.basis, auth.uid()"
        " FROM bim.element_links l JOIN bim.elements se ON se.id = l.element_id"
        " JOIN bim.elements ne ON ne.model_id = %s AND ne.global_id = se.global_id"
        " WHERE l.model_id = %s AND NOT EXISTS (SELECT 1 FROM bim.element_links x WHERE x.element_id = ne.id"
        "   AND x.budget_item_id IS NOT DISTINCT FROM l.budget_item_id AND x.activity_id IS NOT DISTINCT FROM l.activity_id)",
        [m["organization_id"], m["project_id"], model_id, model_id, src["id"]])
    return CarryResult(copied=cur.rowcount, already=total - missing - cur.rowcount, missing_elements=missing)


class Target(BaseModel):
    id: UUID
    code: str | None
    name: str
    unit: str | None
    quantity: float | None
    group: str | None
    basis: str | None


@router.get("/bim-models/{model_id}/link-targets", response_model=list[Target], summary="Položky rozpočtu alebo činnosti na prepojenie")
async def link_targets(model_id: UUID, kind: Literal["budget", "activity"], q: str | None = Query(None, max_length=100),
                       conn: AsyncConnection = Depends(user_db)) -> list[Target]:
    m = await _model(conn, model_id)
    like = "%" + (q or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    if kind == "budget":
        # Platný (schválený) rozpočet; ak ešte nie je, najnovší návrh.
        rows = await (await conn.execute(
            "WITH bu AS (SELECT id, name, status::text AS status FROM budgets.budgets WHERE project_id = %s"
            "  ORDER BY (status::text = 'approved') DESC, version_no DESC LIMIT 1)"
            " SELECT i.id, i.code, i.name, i.unit, i.quantity, bu.name || CASE WHEN bu.status = 'approved' THEN ' (schválený)'"
            "  ELSE ' (návrh)' END AS \"group\" FROM budgets.budget_items i JOIN bu ON bu.id = i.budget_id"
            " WHERE i.code ILIKE %s OR i.name ILIKE %s ORDER BY i.position, i.code LIMIT 100",
            [m["project_id"], like, like])).fetchall()
        return [Target(**r, basis=basis_for(r["unit"])) for r in rows]
    rows = await (await conn.execute(
        "SELECT a.id, a.code, a.name, NULL AS unit, NULL::numeric AS quantity,"
        " to_char(a.start_date, 'DD.MM.YYYY') || ' – ' || to_char(a.end_date, 'DD.MM.YYYY') AS \"group\""
        " FROM schedule.activities a WHERE a.project_id = %s AND (a.code ILIKE %s OR a.name ILIKE %s)"
        " ORDER BY a.start_date, a.code LIMIT 100", [m["project_id"], like, like])).fetchall()
    return [Target(**r, basis=None) for r in rows]


# ------------------------------------------------------------ 5D a 4D
class BudgetRow(BaseModel):
    budget_item_id: UUID
    code: str
    name: str
    unit: str
    budget_name: str
    budget_status: str
    budget_quantity: float
    model_quantity: float
    elements: int
    elements_without_quantity: int
    bases: list[str]
    difference: float
    difference_pct: float | None
    state: Literal["ok", "model_more", "model_less", "incomplete", "mixed"]


class BudgetReport(BaseModel):
    model_id: UUID
    rows: list[BudgetRow]
    elements_total: int
    elements_linked: int
    tolerance_pct: float
    note: str = REPORT_NOTE


def _qty(row: dict, basis: str) -> float | None:
    if basis == "count":
        return 1.0
    v = row[{"length": "length_m", "area": "area_m2", "volume": "volume_m3"}[basis]]
    return float(v) if v is not None else None


@router.get("/bim-models/{model_id}/budget-report", response_model=BudgetReport, summary="5D: množstvá z modelu oproti rozpočtu")
async def budget_report(model_id: UUID, tolerance_pct: float = Query(5.0, ge=0, le=50),
                        conn: AsyncConnection = Depends(user_db)) -> BudgetReport:
    m = await _model(conn, model_id)
    if not m["can_budget"]:
        raise HTTPException(403, "Na porovnanie s rozpočtom potrebujete právo čítať rozpočet stavby.")
    rows = await (await conn.execute(
        "SELECT b.id AS budget_item_id, b.code, b.name, b.unit, b.quantity, bu.name AS budget_name, bu.status::text AS budget_status,"
        " l.basis, e.length_m, e.area_m2, e.volume_m3 FROM bim.element_links l JOIN bim.elements e ON e.id = l.element_id"
        " JOIN budgets.budget_items b ON b.id = l.budget_item_id JOIN budgets.budgets bu ON bu.id = b.budget_id"
        " WHERE l.model_id = %s ORDER BY b.position, b.code", [model_id])).fetchall()
    items: dict[UUID, dict] = {}
    for r in rows:
        it = items.setdefault(r["budget_item_id"], {**{k: r[k] for k in ("budget_item_id", "code", "name", "unit", "budget_name",
                                                                         "budget_status")},
                                                    "budget_quantity": float(r["quantity"]), "model_quantity": 0.0, "elements": 0,
                                                    "elements_without_quantity": 0, "bases": []})
        it["elements"] += 1
        if r["basis"] not in it["bases"]:
            it["bases"].append(r["basis"])
        q = _qty(r, r["basis"])
        if q is None:
            it["elements_without_quantity"] += 1
        else:
            it["model_quantity"] += q
    out = []
    for it in items.values():
        mq, bq = round(it["model_quantity"], 4), it["budget_quantity"]
        diff = round(mq - bq, 4)
        pct = round(diff / bq * 100, 1) if bq else None
        if len(it["bases"]) > 1:
            state = "mixed"
        elif it["elements_without_quantity"]:
            state = "incomplete"
        elif pct is not None and abs(pct) <= tolerance_pct:
            state = "ok"
        else:
            state = "model_more" if diff > 0 else "model_less"
        out.append(BudgetRow(**{**it, "model_quantity": mq}, difference=diff, difference_pct=pct, state=state))
    counts = await (await conn.execute(
        "SELECT count(*)::int AS total, count(*) FILTER (WHERE EXISTS (SELECT 1 FROM bim.element_links l WHERE l.element_id = e.id"
        " AND l.budget_item_id IS NOT NULL))::int AS linked FROM bim.elements e WHERE e.model_id = %s", [model_id])).fetchone()
    return BudgetReport(model_id=model_id, rows=out, elements_total=counts["total"], elements_linked=counts["linked"],
                        tolerance_pct=tolerance_pct)


class ScheduleRow(BaseModel):
    activity_id: UUID
    code: str | None
    name: str
    start_date: date
    end_date: date
    progress_pct: float
    status: str
    global_ids: list[str]


class ScheduleData(BaseModel):
    model_id: UUID
    activities: list[ScheduleRow]


@router.get("/bim-models/{model_id}/schedule", response_model=ScheduleData, summary="4D: prvky podľa činností harmonogramu")
async def schedule_data(model_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ScheduleData:
    m = await _model(conn, model_id)
    if not m["can_schedule"]:
        raise HTTPException(403, "Na 4D pohľad potrebujete právo vidieť harmonogram stavby.")
    rows = await (await conn.execute(
        "SELECT a.id AS activity_id, a.code, a.name, a.start_date, a.end_date, a.progress_pct, a.status::text AS status,"
        " array_agg(e.global_id ORDER BY e.global_id) AS global_ids FROM bim.element_links l"
        " JOIN bim.elements e ON e.id = l.element_id JOIN schedule.activities a ON a.id = l.activity_id"
        " WHERE l.model_id = %s GROUP BY a.id ORDER BY a.start_date, a.code", [model_id])).fetchall()
    return ScheduleData(model_id=model_id, activities=[ScheduleRow(**r) for r in rows])


class FileUrl(BaseModel):
    url: str
    file_name: str
    size_bytes: int


@router.get("/bim-models/{model_id}/file", response_model=FileUrl, summary="Krátkodobá adresa IFC súboru pre 3D prehliadač")
async def file_url(model_id: UUID, conn: AsyncConnection = Depends(user_db)) -> FileUrl:
    m = await _model(conn, model_id)
    size = (await (await conn.execute("SELECT size_bytes FROM documents.document_versions WHERE id = %s",
                                      [m["version_id"]])).fetchone())["size_bytes"]
    storage.ensure_configured()
    url = await asyncio.to_thread(storage.presign_view, m["storage_key"], "application/octet-stream")
    return FileUrl(url=url, file_name=m["file_name"], size_bytes=size)


class IndexRow(BaseModel):
    g: str
    s: str | None
    c: str
    n: str | None
    b: bool
    a: bool


@router.get("/bim-models/{model_id}/element-index", response_model=list[IndexRow],
            summary="Kompaktný zoznam prvkov pre 3D prehliadač (podlažie, typ, prepojenia)")
async def element_index(model_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[IndexRow]:
    await _model(conn, model_id)
    rows = await (await conn.execute(
        "SELECT e.global_id AS g, e.storey AS s, e.ifc_class AS c, e.name AS n,"
        " EXISTS (SELECT 1 FROM bim.element_links l WHERE l.element_id = e.id AND l.budget_item_id IS NOT NULL) AS b,"
        " EXISTS (SELECT 1 FROM bim.element_links l WHERE l.element_id = e.id AND l.activity_id IS NOT NULL) AS a"
        " FROM bim.elements e WHERE e.model_id = %s", [model_id])).fetchall()
    return [IndexRow(**r) for r in rows]
