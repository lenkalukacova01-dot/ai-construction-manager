# ruff: noqa: E501 – dlhé riadky SQL
"""Vozový park a mechanizácia: vozidlá, GPS, jazdy, palivo, servis a náklady.

Oprávnenia, audit, výpočty jázd a premietnutie nákladov do stavieb vynucuje databáza (schéma fleet)."""
import csv
import io
import json
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection, sql
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from .. import gps, storage
from ..config import get_settings as app_settings
from ..deps import anon_db, user_db
from ..schemas_fleet import (
    ActiveIn,
    AllocateIn,
    AssignIn,
    CostIn,
    DeviceIn,
    DeviceUpdate,
    FaultIn,
    FaultUpdate,
    FleetFileStart,
    FuelIn,
    GatewayIn,
    MaintenanceDone,
    MaintenanceIn,
    MaintenanceUpdate,
    ReasonIn,
    SettingsUpdate,
    TripIn,
    TripUpdate,
    VehicleIn,
    VehicleUpdate,
    WorkLogIn,
)
from ..schemas_hr import DownloadLink, FileUploadTicket
from ..sqlutil import versioned_update

router = APIRouter(tags=["Vozový park"])
Row = dict[str, Any]
INGEST_MAX_BYTES = 1024 * 1024
CSV_MAX_BYTES = 4 * 1024 * 1024

VEHICLE_COLS = ("code", "name", "category", "manufacturer", "model", "year", "plate", "serial_number", "vin", "fuel_type", "tank_liters",
                "avg_consumption_km", "avg_consumption_hour", "odometer_km", "engine_hours", "ownership", "responsible_employee_id",
                "location_text", "tech_state", "purchase_price", "purchase_date", "note", "tracking_enabled", "track_outside_hours")
NAME = "(SELECT x.last_name || ' ' || x.first_name FROM workforce.employees x WHERE x.id = {})"
VEHICLE_SELECT = f"""
SELECT v.id, v.organization_id, v.code, v.name, v.category, v.manufacturer, v.model, v.year, v.plate, v.serial_number, v.vin, v.fuel_type,
       v.tank_liters, v.avg_consumption_km, v.avg_consumption_hour, v.odometer_km, v.engine_hours, v.ownership, v.responsible_employee_id,
       {NAME.format('v.responsible_employee_id')} AS responsible_name, v.driver_employee_id, {NAME.format('v.driver_employee_id')} AS driver_name,
       v.project_id, p.project_number, p.name AS project_name, v.location_text, v.tech_state, v.purchase_date, v.currency, v.note,
       v.tracking_enabled, v.track_outside_hours, v.is_active, v.version
FROM fleet.vehicles v LEFT JOIN projects.projects p ON p.id = v.project_id
"""
TRIP_SELECT = f"""
SELECT t.id, t.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, v.plate, t.source,
       CASE WHEN t.status = 'open' AND t.ended_at < now() - make_interval(mins => s.offline_minutes) THEN 'closed' ELSE t.status END AS status,
       t.started_at, t.ended_at, t.start_lat, t.start_lng, t.end_lat, t.end_lng, t.start_place, t.end_place, t.distance_km, t.gps_km,
       t.odometer_start, t.odometer_end, t.odometer_end - t.odometer_start AS odometer_km, t.reported_km, t.corrected_km, t.max_speed_kmh,
       t.avg_speed_kmh, extract(epoch FROM t.ended_at - t.started_at)::int AS duration_seconds, t.signal_gap, t.driver_employee_id,
       {NAME.format('t.driver_employee_id')} AS driver_name, t.project_id, p.project_number, p.name AS project_name, t.purpose, t.is_private,
       t.edited, t.version,
       EXISTS (SELECT 1 FROM unnest(ARRAY[t.gps_km, t.odometer_end - t.odometer_start, t.reported_km]) x
               HAVING max(x) - min(x) >= 1 AND (max(x) - min(x)) * 100 > max(x) * s.km_tolerance_pct) AS km_mismatch
FROM fleet.trips t LEFT JOIN fleet.vehicles v ON v.id = t.vehicle_id LEFT JOIN projects.projects p ON p.id = t.project_id
LEFT JOIN fleet.settings s ON s.organization_id = t.organization_id
"""


async def _all(conn: AsyncConnection, q: Any, params: Any = None) -> list[Row]:
    return await (await conn.execute(q, params)).fetchall()


async def _one(conn: AsyncConnection, q: Any, params: Any = None) -> Row | None:
    return await (await conn.execute(q, params)).fetchone()


async def _perms(conn: AsyncConnection, org_id: UUID) -> set[str]:
    row = await _one(conn, "SELECT core.is_member(%s) AS m, core.my_permissions(%s) AS p", [org_id, org_id])
    if not row["m"]:
        raise HTTPException(403, "Nie ste členom tejto firmy.")
    return set(row["p"])


async def _need(conn: AsyncConnection, org_id: UUID, *codes: str) -> set[str]:
    perms = await _perms(conn, org_id)
    if codes and not perms & set(codes):
        raise HTTPException(403, "Na túto časť vozového parku nemáte oprávnenie.")
    return perms


FLEET_READ = ("fleet.read.all", "fleet.read.assigned", "fleet.own")


async def _vehicle(conn: AsyncConnection, vehicle_id: UUID) -> Row:
    row = await _one(conn, VEHICLE_SELECT + " WHERE v.id = %s", [vehicle_id])
    if row is None:
        raise HTTPException(404, "Vozidlo neexistuje alebo k nemu nemáte prístup.")
    return row


def _json(model: Any, **kw: Any) -> Jsonb:
    return Jsonb(model.model_dump(mode="json", **kw))


def _period(date_from: date | None, date_to: date | None, default_days: int = 30) -> tuple[date, date]:
    to = date_to or date.today()
    frm = date_from or to - timedelta(days=default_days - 1)
    if frm > to or (to - frm).days > 1100:
        raise HTTPException(422, "Neplatné obdobie (najviac 3 roky).")
    return frm, to


# ------------------------------------------------------------ príjem GPS
@router.post("/gps/ingest", summary="Príjem polôh z GPS zariadenia, telematiky (webhook) alebo mosta MQTT/TCP")
async def ingest(request: Request, authorization: str | None = Header(None), x_device_token: str | None = Header(None),
                 conn: AsyncConnection = Depends(anon_db)) -> Row:
    token = (x_device_token or (authorization or "").removeprefix("Bearer ")).strip()
    if not token.startswith("gps_"):
        raise HTTPException(401, "Chýba token zariadenia (Authorization: Bearer gps_…).")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > INGEST_MAX_BYTES:
            raise HTTPException(413, "Dávka je väčšia ako 1 MB.")
    try:
        points = gps.normalize(json.loads(body))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise HTTPException(422, "Telo požiadavky nie je platný JSON.") from None
    except gps.GpsFormatError as e:
        raise HTTPException(422, str(e)) from None
    row = await _one(conn, "SELECT fleet.ingest(%s, %s) AS r", [gps.token_hash(token), Jsonb(points)])
    return row["r"]


@router.post("/fleet/devices/{device_id}/import", summary="Import histórie polôh z CSV")
async def import_csv(device_id: UUID, file: UploadFile = File(...), conn: AsyncConnection = Depends(user_db)) -> Row:
    content = await file.read(CSV_MAX_BYTES + 1)
    if len(content) > CSV_MAX_BYTES:
        raise HTTPException(422, "CSV môže mať najviac 4 MB.")
    dev = await _one(conn, "SELECT d.id, coalesce(s.timezone, 'Europe/Bratislava') AS tz FROM fleet.devices d"
                           " LEFT JOIN fleet.settings s ON s.organization_id = d.organization_id WHERE d.id = %s", [device_id])
    if dev is None:
        raise HTTPException(404, "Zariadenie neexistuje.")
    try:
        points = await run_in_threadpool(gps.parse_csv, content, dev["tz"])
    except gps.GpsFormatError as e:
        raise HTTPException(422, str(e)) from None
    row = await _one(conn, "SELECT fleet.import_positions(%s, %s) AS r", [device_id, Jsonb(points)])
    return row["r"]


# ------------------------------------------------------------ nastavenia, brány, zariadenia
@router.get("/organizations/{org_id}/fleet/settings", summary="Pravidlá vozového parku a GPS sledovania")
async def get_settings(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _one(conn, "SELECT s.*, EXISTS (SELECT 1 FROM fleet.notice_acks a WHERE a.organization_id = s.organization_id"
                            " AND a.user_id = auth.uid() AND a.notice_version = s.notice_version) AS acknowledged"
                            " FROM fleet.get_settings(%s) s", [org_id])


@router.patch("/organizations/{org_id}/fleet/settings", summary="Zmeniť pravidlá GPS sledovania (GDPR) a hranice upozornení")
async def update_settings(org_id: UUID, body: SettingsUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    await get_settings(org_id, conn)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if not changes:
        raise HTTPException(422, "Neboli zadané žiadne zmeny.")
    sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in changes)
    cur = await conn.execute(sql.SQL("UPDATE fleet.settings SET {} WHERE organization_id = %s AND version = %s").format(sets),
                             [*changes.values(), org_id, body.version])
    if cur.rowcount != 1:
        await _need(conn, org_id, "fleet.settings.manage")
        raise HTTPException(409, "Nastavenia medzitým zmenil iný používateľ. Načítajte ich znova.")
    return await get_settings(org_id, conn)


@router.post("/organizations/{org_id}/fleet/notice-ack", status_code=204, summary="Vodič potvrdí informáciu o spracúvaní polohy")
async def ack_notice(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT fleet.ack_notice(%s)", [org_id])


GATEWAY_SELECT = "SELECT id, name, kind, token_hint, is_active, last_seen_at, version, created_at FROM fleet.gateways"
DEVICE_SELECT = """
SELECT d.id, d.external_id, d.name, d.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, d.fuel_source, d.token_hint, d.is_active,
       d.last_seen_at, d.last_recorded_at, d.accepted_count, d.duplicate_count, d.rejected_count, d.suppressed_count, d.version
FROM fleet.devices d LEFT JOIN fleet.vehicles v ON v.id = d.vehicle_id
"""


@router.get("/organizations/{org_id}/fleet/gateways", summary="Prepojenia s telematikou")
async def list_gateways(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id, "fleet.manage")
    return await _all(conn, GATEWAY_SELECT + " WHERE organization_id = %s ORDER BY name", [org_id])


@router.post("/organizations/{org_id}/fleet/gateways", status_code=201, summary="Nové prepojenie (token sa zobrazí iba raz)")
async def create_gateway(org_id: UUID, body: GatewayIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _one(conn, "SELECT * FROM fleet.create_gateway(%s, %s, %s)", [org_id, body.name, body.kind])


@router.patch("/fleet/gateways/{gateway_id}", summary="Zapnúť alebo vypnúť prepojenie")
async def update_gateway(gateway_id: UUID, body: ActiveIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await versioned_update(conn, ("fleet", "gateways"), gateway_id, body.version, {"is_active": body.is_active}, {"is_active"})
    return await _one(conn, GATEWAY_SELECT + " WHERE id = %s", [gateway_id])


@router.get("/organizations/{org_id}/fleet/devices", summary="GPS zariadenia a ich stav")
async def list_devices(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id, "fleet.manage")
    return {"devices": await _all(conn, DEVICE_SELECT + " WHERE d.organization_id = %s ORDER BY d.external_id", [org_id]),
            "rejections": await _all(conn, "SELECT external_id, reason, count(*)::int AS count, max(received_at) AS last_at FROM fleet.gps_rejections"
                                           " WHERE organization_id = %s AND received_at > now() - interval '7 days'"
                                           " GROUP BY external_id, reason ORDER BY max(received_at) DESC LIMIT 50", [org_id])}


@router.post("/organizations/{org_id}/fleet/devices", status_code=201, summary="Nové GPS zariadenie")
async def create_device(org_id: UUID, body: DeviceIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id, "fleet.manage")
    new_id = uuid4()
    await conn.execute("INSERT INTO fleet.devices (id, organization_id, external_id, name, vehicle_id, fuel_source) VALUES (%s, %s, %s, %s, %s, %s)",
                       [new_id, org_id, body.external_id, body.name, body.vehicle_id, body.fuel_source])
    return await _one(conn, DEVICE_SELECT + " WHERE d.id = %s", [new_id])


@router.patch("/fleet/devices/{device_id}", summary="Upraviť zariadenie alebo jeho priradenie k vozidlu")
async def update_device(device_id: UUID, body: DeviceUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    await versioned_update(conn, ("fleet", "devices"), device_id, body.version, body.model_dump(exclude_unset=True, exclude={"version"}),
                           {"external_id", "name", "vehicle_id", "fuel_source", "is_active"})
    return await _one(conn, DEVICE_SELECT + " WHERE d.id = %s", [device_id])


@router.post("/fleet/devices/{device_id}/token", summary="Vytvoriť nový token zariadenia (starý prestane platiť)")
async def rotate_token(device_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    return await _one(conn, "SELECT fleet.rotate_device_token(%s) AS token", [device_id])


# ------------------------------------------------------------ vozidlá
@router.get("/organizations/{org_id}/fleet/vehicles", summary="Vozidlá a stroje")
async def list_vehicles(org_id: UUID, conn: AsyncConnection = Depends(user_db), q: str | None = Query(None, max_length=100), category: str | None = None,
                        project_id: UUID | None = None, include_inactive: bool = False, own: bool = False) -> list[Row]:
    await _need(conn, org_id, *FLEET_READ)
    where, params = ["v.organization_id = %s"], [org_id]
    if not include_inactive:
        where.append("v.is_active")
    if category:
        where.append("v.category = %s")
        params.append(category)
    if project_id:
        where.append("v.project_id = %s")
        params.append(project_id)
    if own:
        where.append("workforce.is_own_employee(v.driver_employee_id)")
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(v.code ILIKE %s OR v.name ILIKE %s OR v.plate ILIKE %s OR v.serial_number ILIKE %s)")
        params += [like] * 4
    return await _all(conn, VEHICLE_SELECT + f" WHERE {' AND '.join(where)} ORDER BY v.code", params)


@router.post("/organizations/{org_id}/fleet/vehicles", status_code=201, summary="Nové vozidlo alebo stroj")
async def create_vehicle(org_id: UUID, body: VehicleIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id, "fleet.manage")
    new_id, data = uuid4(), body.model_dump()
    query = sql.SQL("INSERT INTO fleet.vehicles (id, organization_id, {}) VALUES (%s, %s, {})").format(
        sql.SQL(", ").join(map(sql.Identifier, VEHICLE_COLS)), sql.SQL(", ").join([sql.SQL("%s")] * len(VEHICLE_COLS)))
    await conn.execute(query, [new_id, org_id, *(data[c] for c in VEHICLE_COLS)])
    return await _vehicle(conn, new_id)


@router.get("/fleet/vehicles/{vehicle_id}", summary="Karta vozidla")
async def vehicle_detail(vehicle_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    v = await _vehicle(conn, vehicle_id)
    flags = await _one(conn, "SELECT fleet.purchase_price(%(v)s) AS purchase_price, fleet.can_locate(%(v)s) AS can_locate, fleet.can_cost(%(v)s) AS can_cost,"
                             " fleet.is_own(%(v)s) AS is_own, core.has_permission(%(o)s, 'fleet.manage') AS can_manage",
                       {"v": vehicle_id, "o": v["organization_id"]})
    history = await _all(conn, f"SELECT a.id, a.project_id, p.project_number, p.name AS project_name, {NAME.format('a.driver_employee_id')} AS driver_name,"
                               " a.valid_from, a.valid_to, a.note FROM fleet.assignments a LEFT JOIN projects.projects p ON p.id = a.project_id"
                               " WHERE a.vehicle_id = %s ORDER BY a.valid_from DESC LIMIT 50", [vehicle_id])
    files = await _all(conn, "SELECT id, kind, title, file_name, mime_type, size_bytes, fuel_record_id, fault_id, created_at FROM fleet.files"
                             " WHERE vehicle_id = %s AND status = 'ready' AND record_status = 'active' ORDER BY created_at DESC", [vehicle_id])
    return {**v, **flags, "assignments": history, "files": files}


@router.patch("/fleet/vehicles/{vehicle_id}", summary="Upraviť alebo vyradiť vozidlo")
async def update_vehicle(vehicle_id: UUID, body: VehicleUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    await _vehicle(conn, vehicle_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if any(changes.get(c, 0) is None for c in ("code", "name", "category", "fuel_type", "odometer_km", "engine_hours", "ownership", "tech_state",
                                               "tracking_enabled", "track_outside_hours", "is_active")):
        raise HTTPException(422, "Povinné údaje vozidla nemôžu byť prázdne.")
    await versioned_update(conn, ("fleet", "vehicles"), vehicle_id, body.version, changes, {*VEHICLE_COLS, "is_active"})
    return await _vehicle(conn, vehicle_id)


@router.post("/fleet/vehicles/{vehicle_id}/assign", summary="Prideliť vozidlo stavbe a vodičovi (vedie sa história)")
async def assign(vehicle_id: UUID, body: AssignIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await conn.execute("SELECT fleet.assign(%s, %s, %s, %s)", [vehicle_id, body.project_id, body.driver_employee_id, body.note])
    return await _vehicle(conn, vehicle_id)


# ------------------------------------------------------------ mapa a história
@router.get("/organizations/{org_id}/fleet/live", summary="Živá poloha vozidiel (zobrazenie sa zapíše do auditu)")
async def live(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id, "fleet.location.read.all", "fleet.location.read.assigned", "fleet.own")
    return await _all(conn, f"SELECT l.*, v.code, v.name, v.plate, v.category, v.project_id, p.project_number, p.name AS project_name,"
                            f" v.driver_employee_id, {NAME.format('v.driver_employee_id')} AS driver_name"
                            " FROM fleet.live(%s) l JOIN fleet.vehicles v ON v.id = l.vehicle_id LEFT JOIN projects.projects p ON p.id = v.project_id"
                            " ORDER BY v.code", [org_id])


@router.get("/fleet/vehicles/{vehicle_id}/history", summary="História polohy za obdobie")
async def history(vehicle_id: UUID, date_from: datetime, date_to: datetime, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    if date_from.tzinfo is None or date_to.tzinfo is None:
        raise HTTPException(422, "Čas musí obsahovať časové pásmo.")
    return await _all(conn, "SELECT * FROM fleet.history(%s, %s, %s)", [vehicle_id, date_from, date_to])


# ------------------------------------------------------------ jazdy
@router.get("/organizations/{org_id}/fleet/trips", summary="Kniha jázd")
async def list_trips(org_id: UUID, conn: AsyncConnection = Depends(user_db), vehicle_id: UUID | None = None, project_id: UUID | None = None,
                     driver_id: UUID | None = None, date_from: date | None = None, date_to: date | None = None, own: bool = False,
                     limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)) -> list[Row]:
    frm, to = _period(date_from, date_to)
    where, params = ["t.organization_id = %s", "t.status <> 'cancelled'", "t.started_at >= %s::date::timestamp AT TIME ZONE coalesce(s.timezone, 'UTC')",
                     "t.started_at < (%s::date + 1)::timestamp AT TIME ZONE coalesce(s.timezone, 'UTC')"], [org_id, frm, to]
    for col, val in (("t.vehicle_id", vehicle_id), ("t.project_id", project_id), ("t.driver_employee_id", driver_id)):
        if val:
            where.append(f"{col} = %s")
            params.append(val)
    if own:
        where.append("workforce.is_own_employee(t.driver_employee_id)")
    return await _all(conn, TRIP_SELECT + f" WHERE {' AND '.join(where)} ORDER BY t.started_at DESC LIMIT %s OFFSET %s", [*params, limit, offset])


async def _trip(conn: AsyncConnection, trip_id: UUID) -> Row:
    row = await _one(conn, TRIP_SELECT + " WHERE t.id = %s", [trip_id])
    if row is None:
        raise HTTPException(404, "Jazda neexistuje alebo k nej nemáte prístup.")
    return row


@router.get("/fleet/trips/{trip_id}", summary="Detail jazdy s trasou a históriou opráv")
async def trip_detail(trip_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Row:
    t = await _trip(conn, trip_id)
    t["route"] = await _all(conn, "SELECT * FROM fleet.history(NULL, NULL, NULL, %s)", [trip_id])
    t["corrections"] = await _all(conn, "SELECT c.reason, c.changes, c.created_at, core.colleague_name(c.organization_id, c.created_by) AS author"
                                        " FROM fleet.trip_corrections c WHERE c.trip_id = %s ORDER BY c.created_at", [trip_id])
    return t


@router.post("/fleet/vehicles/{vehicle_id}/trips", status_code=201, summary="Ručne zapísaná jazda")
async def create_trip(vehicle_id: UUID, body: TripIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    row = await _one(conn, "SELECT fleet.create_trip(%s, %s) AS id", [vehicle_id, _json(body)])
    return await _trip(conn, row["id"])


@router.patch("/fleet/trips/{trip_id}", summary="Doplniť alebo opraviť jazdu (oprava vyžaduje dôvod)")
async def update_trip(trip_id: UUID, body: TripUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version", "reason"})
    # Čísla ako JSON čísla, aby sa dali porovnať so stavom v databáze.
    for k in ("reported_km", "corrected_km"):
        if changes.get(k) is not None:
            changes[k] = float(changes[k])
    await conn.execute("SELECT fleet.edit_trip(%s, %s, %s, %s)", [trip_id, body.version, Jsonb(changes), body.reason])
    row = await _one(conn, TRIP_SELECT + " WHERE t.id = %s", [trip_id])
    return row or {"id": trip_id}


async def _km_rows(conn: AsyncConnection, org_id: UUID, group: str, frm: date, to: date, vehicle_id: UUID | None, project_id: UUID | None) -> list[Row]:
    trunc = {"day": "day", "week": "week", "month": "month"}[group]
    where, params = "", [trunc, org_id, frm, to]
    for col, val in (("t.vehicle_id", vehicle_id), ("t.project_id", project_id)):
        if val:
            where += f" AND {col} = %s"
            params.append(val)
    return await _all(conn, """
        SELECT date_trunc(%s, t.started_at AT TIME ZONE s.timezone)::date AS period, t.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name,
               count(*)::int AS trips, sum(t.distance_km) AS km, sum(t.gps_km) AS gps_km, sum(t.odometer_end - t.odometer_start) AS odometer_km,
               sum(t.reported_km) AS reported_km, sum(t.distance_km) FILTER (WHERE t.is_private) AS private_km,
               sum(extract(epoch FROM t.ended_at - t.started_at))::int AS duration_seconds, max(t.max_speed_kmh) AS max_speed_kmh
        FROM fleet.trips t JOIN fleet.settings s ON s.organization_id = t.organization_id LEFT JOIN fleet.vehicles v ON v.id = t.vehicle_id
        WHERE t.organization_id = %s AND t.status <> 'cancelled' AND (t.started_at AT TIME ZONE s.timezone)::date BETWEEN %s AND %s""" + where +
        " GROUP BY 1, 2, 3, 4 ORDER BY 1 DESC, 3", params)


@router.get("/organizations/{org_id}/fleet/km-report", summary="Kilometre po dňoch, týždňoch alebo mesiacoch")
async def km_report(org_id: UUID, group: Literal["day", "week", "month"] = "month", date_from: date | None = None, date_to: date | None = None,
                    vehicle_id: UUID | None = None, project_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id, *FLEET_READ)
    frm, to = _period(date_from, date_to)
    return await _km_rows(conn, org_id, group, frm, to, vehicle_id, project_id)


def _csv(header: list[str], rows: list[list[Any]], name: str) -> Response:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        # Text začínajúci na =+-@ by tabuľkový program vyhodnotil ako vzorec.
        w.writerow(["" if c is None else str(c).replace(".", ",") if isinstance(c, Decimal) else
                    "'" + c if isinstance(c, str) and c[:1] in "=+-@" else c for c in r])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/organizations/{org_id}/fleet/km-report.csv", summary="Export kilometrov do CSV")
async def km_report_csv(org_id: UUID, group: Literal["day", "week", "month"] = "month", date_from: date | None = None, date_to: date | None = None,
                        vehicle_id: UUID | None = None, project_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _need(conn, org_id, *FLEET_READ)
    frm, to = _period(date_from, date_to)
    rows = await _km_rows(conn, org_id, group, frm, to, vehicle_id, project_id)
    return _csv(["Obdobie od", "Vozidlo", "Názov", "Jazdy", "Km", "Km GPS", "Km tachometer", "Km hlásené", "Súkromné km"],
                [[r["period"].isoformat(), r["vehicle_code"], r["vehicle_name"], r["trips"], r["km"], r["gps_km"], r["odometer_km"], r["reported_km"],
                  r["private_km"]] for r in rows], f"kilometre-{frm}-{to}")


# ------------------------------------------------------------ palivo
@router.get("/organizations/{org_id}/fleet/fuel", summary="Tankovania")
async def list_fuel(org_id: UUID, conn: AsyncConnection = Depends(user_db), vehicle_id: UUID | None = None, date_from: date | None = None,
                    date_to: date | None = None, own: bool = False, limit: int = Query(200, ge=1, le=1000)) -> list[Row]:
    frm, to = _period(date_from, date_to, 365)
    return await _all(conn, f"""
        SELECT f.id, f.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, f.fueled_at, f.station, f.fuel_type, f.liters, f.price_per_liter, f.total_net,
               v.currency, f.odometer_km, f.engine_hours, f.full_tank, f.document_number, f.on_invoice, f.project_id, p.project_number, f.note, f.status, f.cancel_reason,
               {NAME.format('f.driver_employee_id')} AS driver_name, c.km, c.hours, c.liters_100km, c.liters_hour, co.id AS cost_id,
               e.liters AS sensor_liters, (SELECT x.id FROM fleet.files x WHERE x.fuel_record_id = f.id AND x.status = 'ready' AND x.record_status = 'active' LIMIT 1) AS receipt_file_id
        FROM fleet.fuel_records f LEFT JOIN fleet.vehicles v ON v.id = f.vehicle_id LEFT JOIN projects.projects p ON p.id = f.project_id
        LEFT JOIN LATERAL fleet.fuel_consumption(f.vehicle_id) c ON c.fuel_record_id = f.id
        LEFT JOIN fleet.costs co ON co.fuel_record_id = f.id LEFT JOIN fleet.fuel_events e ON e.fuel_record_id = f.id
        WHERE f.organization_id = %s AND f.fueled_at::date BETWEEN %s AND %s AND (%s::uuid IS NULL OR f.vehicle_id = %s)
          AND (NOT %s OR workforce.is_own_employee(f.driver_employee_id))
        ORDER BY f.fueled_at DESC LIMIT %s""", [org_id, frm, to, vehicle_id, vehicle_id, own, limit])


@router.post("/fleet/vehicles/{vehicle_id}/fuel", status_code=201, summary="Zapísať tankovanie (vytvorí náklad vozidla)")
async def add_fuel(vehicle_id: UUID, body: FuelIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    # project_id sa pošle iba ak ho používateľ zadal; inak sa použije stavba pridelená v čase tankovania.
    data = body.model_dump(mode="json")
    if "project_id" not in body.model_fields_set:
        data.pop("project_id")
    row = await _one(conn, "SELECT fleet.add_fuel(%s, %s) AS id", [vehicle_id, Jsonb(data)])
    alerts = await _all(conn, "SELECT kind, message FROM fleet.alerts WHERE fuel_record_id = %s ORDER BY created_at", [row["id"]])
    return {"id": row["id"], "alerts": alerts}


@router.get("/fleet/vehicles/{vehicle_id}/fuel-level", summary="Hladina paliva zo senzora a zistené zmeny")
async def fuel_level(vehicle_id: UUID, days: int = Query(14, ge=1, le=90), conn: AsyncConnection = Depends(user_db)) -> Row:
    await _vehicle(conn, vehicle_id)
    readings = await _all(conn, "SELECT recorded_at, liters FROM (SELECT recorded_at, liters, row_number() OVER (ORDER BY recorded_at) AS n, count(*) OVER () AS c"
                                " FROM fleet.fuel_readings WHERE vehicle_id = %s AND recorded_at > now() - make_interval(days => %s)) x"
                                " WHERE n %% greatest(1, c / 400) = 0 OR n = c ORDER BY recorded_at", [vehicle_id, days])
    events = await _all(conn, "SELECT id, kind, started_at, ended_at, liters, level_after, fuel_record_id FROM fleet.fuel_events WHERE vehicle_id = %s"
                              " AND ended_at > now() - make_interval(days => %s) ORDER BY ended_at DESC", [vehicle_id, days])
    return {"readings": readings, "events": events}


# ------------------------------------------------------------ náklady a ekonomika
COST_SELECT = """
SELECT c.id, c.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, c.kind, c.cost_date, c.amount, c.currency, c.supplier_name, c.document_number,
       c.description, c.on_invoice, c.status, c.cancel_reason, c.fuel_record_id, c.maintenance_id, c.version,
       coalesce((SELECT jsonb_agg(jsonb_build_object('project_id', a.project_id, 'project_number', p.project_number, 'project_name', p.name,
                 'amount', a.amount::text, 'budget_code', a.budget_code) ORDER BY p.project_number)
                 FROM fleet.cost_allocations a LEFT JOIN projects.projects p ON p.id = a.project_id WHERE a.cost_id = c.id AND a.record_status = 'active'), '[]') AS allocations
FROM fleet.costs c LEFT JOIN fleet.vehicles v ON v.id = c.vehicle_id
"""


@router.get("/organizations/{org_id}/fleet/costs", summary="Náklady vozidiel")
async def list_costs(org_id: UUID, conn: AsyncConnection = Depends(user_db), vehicle_id: UUID | None = None, date_from: date | None = None,
                     date_to: date | None = None, unallocated: bool = False, limit: int = Query(300, ge=1, le=2000)) -> list[Row]:
    frm, to = _period(date_from, date_to, 365)
    return await _all(conn, COST_SELECT + " WHERE c.organization_id = %s AND c.cost_date BETWEEN %s AND %s AND (%s::uuid IS NULL OR c.vehicle_id = %s)"
                      " AND (NOT %s OR (c.status = 'active' AND NOT EXISTS (SELECT 1 FROM fleet.cost_allocations a WHERE a.cost_id = c.id AND a.record_status = 'active')))"
                      " ORDER BY c.cost_date DESC, c.created_at DESC LIMIT %s", [org_id, frm, to, vehicle_id, vehicle_id, unallocated, limit])


async def _cost(conn: AsyncConnection, cost_id: UUID) -> Row:
    row = await _one(conn, COST_SELECT + " WHERE c.id = %s", [cost_id])
    if row is None:
        raise HTTPException(404, "Náklad neexistuje alebo k nemu nemáte prístup.")
    return row


@router.post("/fleet/vehicles/{vehicle_id}/costs", status_code=201, summary="Zapísať náklad vozidla")
async def add_cost(vehicle_id: UUID, body: CostIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    row = await _one(conn, "SELECT fleet.add_cost(%s, %s) AS id", [vehicle_id, _json(body)])
    return await _cost(conn, row["id"])


@router.put("/fleet/costs/{cost_id}/allocations", summary="Rozdeliť náklad na stavby")
async def allocate(cost_id: UUID, body: AllocateIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await conn.execute("SELECT fleet.allocate_cost(%s, %s, %s)", [cost_id, body.version, Jsonb([i.model_dump(mode="json") for i in body.items])])
    return await _cost(conn, cost_id)


def split_amount(amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Rozdelí sumu podľa váh na centy presne (zvyšok po zaokrúhlení dostane najväčší podiel)."""
    total = sum(weights)
    if total <= 0:
        return [Decimal(0)] * len(weights)
    parts = [(amount * w / total).quantize(Decimal("0.01"), ROUND_HALF_UP) for w in weights]
    parts[max(range(len(weights)), key=lambda i: weights[i])] += amount - sum(parts)
    return parts


@router.get("/fleet/costs/{cost_id}/allocation-proposal", summary="Návrh rozdelenia nákladu podľa kilometrov alebo motohodín")
async def allocation_proposal(cost_id: UUID, basis: Literal["km", "hours"] = "km", date_from: date | None = None, date_to: date | None = None,
                              conn: AsyncConnection = Depends(user_db)) -> Row:
    c = await _cost(conn, cost_id)
    frm = date_from or c["cost_date"].replace(day=1)
    to = date_to or ((frm.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
    if basis == "km":
        rows = await _all(conn, "SELECT t.project_id, p.project_number, p.name AS project_name, sum(t.distance_km) AS weight FROM fleet.trips t"
                                " LEFT JOIN projects.projects p ON p.id = t.project_id JOIN fleet.settings s ON s.organization_id = t.organization_id"
                                " WHERE t.vehicle_id = %s AND t.status <> 'cancelled'"
                                " AND (t.started_at AT TIME ZONE s.timezone)::date BETWEEN %s AND %s GROUP BY 1, 2, 3 ORDER BY 2", [c["vehicle_id"], frm, to])
    else:
        rows = await _all(conn, "SELECT w.project_id, p.project_number, p.name AS project_name, sum(w.hours) AS weight FROM fleet.work_logs w"
                                " LEFT JOIN projects.projects p ON p.id = w.project_id WHERE w.vehicle_id = %s AND w.record_status = 'active'"
                                " AND w.work_date BETWEEN %s AND %s GROUP BY 1, 2, 3 ORDER BY 2", [c["vehicle_id"], frm, to])
    # Jazdy bez stavby ostanú nerozdelené (réžia firmy).
    parts = split_amount(c["amount"], [r["weight"] for r in rows]) if rows else []
    items = [{**r, "amount": a} for r, a in zip(rows, parts, strict=True) if r["project_id"] and a > 0]
    return {"basis": basis, "date_from": frm, "date_to": to, "items": items,
            "unassigned": c["amount"] - sum((i["amount"] for i in items), Decimal(0))}


@router.post("/fleet/costs/{cost_id}/cancel", summary="Zrušiť náklad (archivuje aj náklad stavby)")
async def cancel_cost(cost_id: UUID, body: ReasonIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    await conn.execute("SELECT fleet.cancel_cost(%s, %s)", [cost_id, body.reason])
    return await _cost(conn, cost_id)


def _div(a: Decimal | None, b: Decimal | None, q: str = "0.01") -> Decimal | None:
    return (Decimal(a) / Decimal(b)).quantize(Decimal(q), ROUND_HALF_UP) if a is not None and b else None


def workdays(frm: date, to: date, days: list[int]) -> int:
    return sum((frm + timedelta(days=i)).isoweekday() in days for i in range((to - frm).days + 1))


@router.get("/organizations/{org_id}/fleet/economics", summary="Ekonomika vozidiel a strojov za obdobie")
async def economics(org_id: UUID, date_from: date | None = None, date_to: date | None = None, vehicle_id: UUID | None = None,
                    conn: AsyncConnection = Depends(user_db)) -> Row:
    await _need(conn, org_id, "fleet.costs.read.all")
    frm, to = _period(date_from, date_to)
    st = await get_settings(org_id, conn)
    p = {"o": org_id, "f": frm, "t": to, "v": vehicle_id, "tz": st["timezone"]}
    rows = await _all(conn, """
        SELECT v.id AS vehicle_id, v.code, v.name, v.category, v.currency, coalesce(c.total, 0) AS total, coalesce(c.fuel, 0) AS fuel, coalesce(c.service, 0) AS service,
               coalesce(c.repair, 0) AS repair, coalesce(c.tires, 0) AS tires, coalesce(c.fees, 0) AS fees, coalesce(c.other, 0) AS other, coalesce(f.liters, 0) AS liters,
               coalesce(t.km, 0) AS km, coalesce(w.hours, d.engine_hours, 0) AS hours, coalesce(w.idle, 0) + round(coalesce(d.idle_seconds, 0) / 3600.0, 2) AS idle_hours,
               (SELECT count(*) FROM (SELECT (x.started_at AT TIME ZONE %(tz)s)::date AS day FROM fleet.trips x WHERE x.vehicle_id = v.id AND x.status <> 'cancelled'
                                        AND (x.started_at AT TIME ZONE %(tz)s)::date BETWEEN %(f)s AND %(t)s
                                      UNION SELECT y.work_date FROM fleet.work_logs y WHERE y.vehicle_id = v.id AND y.record_status = 'active' AND y.work_date BETWEEN %(f)s AND %(t)s) u
                WHERE extract(isodow FROM u.day) = ANY (%(wd)s))::int AS days_used
        FROM fleet.vehicles v
        LEFT JOIN LATERAL (SELECT sum(amount) AS total, sum(amount) FILTER (WHERE kind = 'fuel') AS fuel, sum(amount) FILTER (WHERE kind IN ('service', 'inspection')) AS service,
             sum(amount) FILTER (WHERE kind = 'repair') AS repair, sum(amount) FILTER (WHERE kind = 'tires') AS tires,
             sum(amount) FILTER (WHERE kind IN ('insurance', 'leasing', 'rental', 'toll')) AS fees, sum(amount) FILTER (WHERE kind = 'other') AS other
           FROM fleet.costs WHERE vehicle_id = v.id AND status = 'active' AND cost_date BETWEEN %(f)s AND %(t)s) c ON true
        LEFT JOIN LATERAL (SELECT sum(liters) AS liters FROM fleet.fuel_records WHERE vehicle_id = v.id AND status = 'active'
             AND (fueled_at AT TIME ZONE %(tz)s)::date BETWEEN %(f)s AND %(t)s) f ON true
        LEFT JOIN LATERAL (SELECT sum(distance_km) AS km FROM fleet.trips WHERE vehicle_id = v.id AND status <> 'cancelled'
             AND (started_at AT TIME ZONE %(tz)s)::date BETWEEN %(f)s AND %(t)s) t ON true
        LEFT JOIN LATERAL (SELECT sum(hours) AS hours, sum(idle_hours) AS idle FROM fleet.work_logs WHERE vehicle_id = v.id AND record_status = 'active'
             AND work_date BETWEEN %(f)s AND %(t)s) w ON true
        LEFT JOIN LATERAL (SELECT sum(engine_hours) AS engine_hours, sum(idle_seconds) AS idle_seconds FROM fleet.daily_stats WHERE vehicle_id = v.id
             AND day BETWEEN %(f)s AND %(t)s) d ON true
        WHERE v.organization_id = %(o)s AND (v.is_active OR c.total IS NOT NULL) AND (%(v)s::uuid IS NULL OR v.id = %(v)s) ORDER BY v.code""",
        {**p, "wd": st["work_days"]})
    available = workdays(frm, min(to, date.today()), st["work_days"]) if frm <= date.today() else 0
    for r in rows:
        r["cost_per_km"], r["cost_per_hour"] = _div(r["total"], r["km"]), _div(r["total"], r["hours"])
        r["fuel_per_km"] = _div(r["fuel"], r["km"], "0.001")
        r["utilization_pct"] = _div(Decimal(r["days_used"] * 100), Decimal(available), "0.1") if available else None
    months = await _all(conn, "SELECT date_trunc('month', cost_date)::date AS month, currency, sum(amount) AS total, sum(amount) FILTER (WHERE kind = 'fuel') AS fuel"
                              " FROM fleet.costs WHERE organization_id = %(o)s AND status = 'active' AND cost_date BETWEEN %(f)s AND %(t)s"
                              " AND (%(v)s::uuid IS NULL OR vehicle_id = %(v)s) GROUP BY 1, 2 ORDER BY 1", p)
    return {"date_from": frm, "date_to": to, "available_days": available, "vehicles": rows, "months": months}


# ------------------------------------------------------------ servis, poruchy, práca strojov
MAINT_SELECT = """
SELECT m.id, m.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, m.kind, m.title, m.status, m.due_date, m.due_km, m.due_hours, m.interval_months,
       m.interval_km, m.interval_hours, m.done_date, m.done_km, m.done_hours, m.supplier_name, m.document_number,
       CASE WHEN fleet.can_cost(m.vehicle_id) THEN m.cost_net END AS cost_net, v.currency, m.project_id, m.fault_id, m.note, m.version,
       fleet.due_state(m.status, m.due_date, m.due_km, m.due_hours, v.odometer_km, v.engine_hours, coalesce(s.warn_days, 30), coalesce(s.warn_km, 1000),
                       coalesce(s.warn_hours, 25)) AS due_state
FROM fleet.maintenance m JOIN fleet.vehicles v ON v.id = m.vehicle_id LEFT JOIN fleet.settings s ON s.organization_id = m.organization_id
"""


@router.get("/organizations/{org_id}/fleet/maintenance", summary="Servisný kalendár")
async def list_maintenance(org_id: UUID, conn: AsyncConnection = Depends(user_db), vehicle_id: UUID | None = None,
                           status: Literal["planned", "done", "cancelled"] | None = None) -> list[Row]:
    await _need(conn, org_id, *FLEET_READ)
    return await _all(conn, MAINT_SELECT + " WHERE m.organization_id = %s AND (%s::uuid IS NULL OR m.vehicle_id = %s) AND (%s::text IS NULL OR m.status = %s)"
                      " ORDER BY m.status = 'planned' DESC, m.due_date NULLS LAST, m.done_date DESC LIMIT 500", [org_id, vehicle_id, vehicle_id, status, status])


async def _maint(conn: AsyncConnection, mid: UUID) -> Row:
    row = await _one(conn, MAINT_SELECT + " WHERE m.id = %s", [mid])
    if row is None:
        raise HTTPException(404, "Servisný záznam neexistuje alebo k nemu nemáte prístup.")
    return row


@router.post("/fleet/vehicles/{vehicle_id}/maintenance", status_code=201, summary="Naplánovať servis, kontrolu alebo koniec zmluvy")
async def create_maintenance(vehicle_id: UUID, body: MaintenanceIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    v = await _vehicle(conn, vehicle_id)
    new_id = uuid4()
    await conn.execute("INSERT INTO fleet.maintenance (id, organization_id, vehicle_id, kind, title, due_date, due_km, due_hours, interval_months, interval_km,"
                       " interval_hours, fault_id, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                       [new_id, v["organization_id"], vehicle_id, body.kind, body.title, body.due_date, body.due_km, body.due_hours, body.interval_months,
                        body.interval_km, body.interval_hours, body.fault_id, body.note])
    if body.fault_id:
        await conn.execute("UPDATE fleet.faults SET status = 'in_service' WHERE id = %s AND status = 'open'", [body.fault_id])
    return await _maint(conn, new_id)


@router.patch("/fleet/maintenance/{mid}", summary="Zmeniť termín alebo zrušiť plánovaný servis")
async def update_maintenance(mid: UUID, body: MaintenanceUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    await versioned_update(conn, ("fleet", "maintenance"), mid, body.version, body.model_dump(exclude_unset=True, exclude={"version"}),
                           {"title", "status", "due_date", "due_km", "due_hours", "note"})
    return await _maint(conn, mid)


@router.post("/fleet/maintenance/{mid}/complete", summary="Dokončiť servis (zapíše náklad a naplánuje ďalší)")
async def complete_maintenance(mid: UUID, body: MaintenanceDone, conn: AsyncConnection = Depends(user_db)) -> Row:
    row = await _one(conn, "SELECT fleet.complete_maintenance(%s, %s, %s) AS next_id", [mid, body.version, _json(body, exclude={"version"})])
    return {**await _maint(conn, mid), "next_id": row["next_id"]}


FAULT_SELECT = """
SELECT f.id, f.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, f.title, f.description, f.severity, f.status, f.resolution, f.resolved_at, f.created_at,
       core.colleague_name(f.organization_id, f.created_by) AS reported_by, f.version,
       coalesce((SELECT array_agg(x.id) FROM fleet.files x WHERE x.fault_id = f.id AND x.status = 'ready' AND x.record_status = 'active'), '{}') AS file_ids
FROM fleet.faults f JOIN fleet.vehicles v ON v.id = f.vehicle_id
"""


@router.get("/organizations/{org_id}/fleet/faults", summary="Nahlásené poruchy")
async def list_faults(org_id: UUID, conn: AsyncConnection = Depends(user_db), vehicle_id: UUID | None = None, open_only: bool = False) -> list[Row]:
    return await _all(conn, FAULT_SELECT + " WHERE f.organization_id = %s AND (%s::uuid IS NULL OR f.vehicle_id = %s) AND (NOT %s OR f.status <> 'resolved')"
                      " ORDER BY f.status = 'resolved', f.created_at DESC LIMIT 200", [org_id, vehicle_id, vehicle_id, open_only])


@router.post("/fleet/vehicles/{vehicle_id}/faults", status_code=201, summary="Nahlásiť poruchu")
async def report_fault(vehicle_id: UUID, body: FaultIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    row = await _one(conn, "SELECT fleet.report_fault(%s, %s, %s, %s) AS id", [vehicle_id, body.title, body.description, body.severity])
    return await _one(conn, FAULT_SELECT + " WHERE f.id = %s", [row["id"]])


@router.patch("/fleet/faults/{fault_id}", summary="Zmeniť stav poruchy")
async def update_fault(fault_id: UUID, body: FaultUpdate, conn: AsyncConnection = Depends(user_db)) -> Row:
    changes: Row = {"status": body.status, "resolution": body.resolution, "resolved_at": datetime.now().astimezone() if body.status == "resolved" else None}
    await versioned_update(conn, ("fleet", "faults"), fault_id, body.version, changes, {"status", "resolution", "resolved_at"})
    return await _one(conn, FAULT_SELECT + " WHERE f.id = %s", [fault_id])


WORK_SELECT = f"""
SELECT w.id, w.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, w.project_id, p.project_number, p.name AS project_name, w.work_date, w.hours, w.idle_hours,
       {NAME.format('w.operator_employee_id')} AS operator_name, w.description, w.record_status::text AS record_status, w.version
FROM fleet.work_logs w LEFT JOIN fleet.vehicles v ON v.id = w.vehicle_id LEFT JOIN projects.projects p ON p.id = w.project_id
"""


@router.get("/organizations/{org_id}/fleet/work-logs", summary="Práca strojov na stavbách")
async def list_work(org_id: UUID, conn: AsyncConnection = Depends(user_db), vehicle_id: UUID | None = None, project_id: UUID | None = None) -> list[Row]:
    return await _all(conn, WORK_SELECT + " WHERE w.organization_id = %s AND w.record_status = 'active' AND (%s::uuid IS NULL OR w.vehicle_id = %s)"
                      " AND (%s::uuid IS NULL OR w.project_id = %s) ORDER BY w.work_date DESC LIMIT 300", [org_id, vehicle_id, vehicle_id, project_id, project_id])


@router.post("/fleet/vehicles/{vehicle_id}/work-logs", status_code=201, summary="Zapísať motohodiny na stavbe")
async def add_work(vehicle_id: UUID, body: WorkLogIn, conn: AsyncConnection = Depends(user_db)) -> Row:
    v = await _vehicle(conn, vehicle_id)
    if body.work_date > date.today():
        raise HTTPException(422, "Dátum práce nemôže byť v budúcnosti.")
    new_id = uuid4()
    await conn.execute("INSERT INTO fleet.work_logs (id, organization_id, vehicle_id, project_id, work_date, hours, idle_hours, operator_employee_id, description)"
                       " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                       [new_id, v["organization_id"], vehicle_id, body.project_id, body.work_date, body.hours, body.idle_hours, body.operator_employee_id, body.description])
    return await _one(conn, WORK_SELECT + " WHERE w.id = %s", [new_id])


@router.post("/fleet/work-logs/{log_id}/archive", status_code=204, summary="Zrušiť zápis motohodín")
async def archive_work(log_id: UUID, body: ActiveIn, conn: AsyncConnection = Depends(user_db)) -> None:
    await versioned_update(conn, ("fleet", "work_logs"), log_id, body.version, {"record_status": "active" if body.is_active else "archived"}, {"record_status"})


# ------------------------------------------------------------ upozornenia
@router.get("/organizations/{org_id}/fleet/alerts", summary="Údaje na preverenie (kilometre, palivo, výpadky GPS)")
async def list_alerts(org_id: UUID, status: Literal["open", "resolved"] = "open", conn: AsyncConnection = Depends(user_db)) -> list[Row]:
    await _need(conn, org_id, "fleet.read.all")
    return await _all(conn, "SELECT a.id, a.vehicle_id, v.code AS vehicle_code, v.name AS vehicle_name, a.kind, a.message, a.trip_id, a.fuel_record_id, a.status,"
                            " a.resolution, a.created_at, a.resolved_at, core.colleague_name(a.organization_id, a.resolved_by) AS resolved_by"
                            " FROM fleet.alerts a JOIN fleet.vehicles v ON v.id = a.vehicle_id WHERE a.organization_id = %s AND a.status = %s"
                            " ORDER BY a.created_at DESC LIMIT 200", [org_id, status])


@router.post("/fleet/alerts/{alert_id}/resolve", status_code=204, summary="Uzavrieť preverené upozornenie")
async def resolve_alert(alert_id: UUID, body: ReasonIn, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT fleet.resolve_alert(%s, %s)", [alert_id, body.reason])


# ------------------------------------------------------------ súbory
@router.post("/fleet/vehicles/{vehicle_id}/files", response_model=FileUploadTicket, status_code=201, summary="Začať nahrávanie fotky, dokumentu alebo bločku")
async def start_file(vehicle_id: UUID, body: FleetFileStart, conn: AsyncConnection = Depends(user_db)) -> FileUploadTicket:
    storage.ensure_configured()
    name = body.file_name.replace("\\", "_").replace("/", "_").strip() or "subor"
    row = await _one(conn, "SELECT * FROM fleet.begin_upload(%s, %s, %s, %s, %s, %s, %s)",
                     [vehicle_id, body.kind, body.ref_id, body.title, name, body.mime_type, body.size_bytes])
    t = storage.presign_upload(row["storage_key"], body.mime_type, body.size_bytes)
    return FileUploadTicket(file_id=row["file_id"], upload_url=t["url"], method=t["method"], headers=t["headers"], expires_in=app_settings().s3_url_ttl_seconds)


async def _file(conn: AsyncConnection, file_id: UUID) -> Row:
    row = await _one(conn, "SELECT * FROM fleet.files WHERE id = %s", [file_id])
    if row is None:
        raise HTTPException(404, "Súbor neexistuje alebo k nemu nemáte prístup.")
    return row


@router.post("/fleet/files/{file_id}/complete", summary="Dokončiť nahrávanie (overí súbor v úložisku)")
async def finish_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Any:
    storage.ensure_configured()
    f = await _file(conn, file_id)
    obj = await run_in_threadpool(storage.stat_object, f["storage_key"])
    if obj is None:
        raise HTTPException(409, "Súbor sa v úložisku zatiaľ nenachádza. Nahrajte ho a skúste to znova.")
    ok = obj["size"] == f["size_bytes"]
    await conn.execute("SELECT fleet.finish_upload(%s, %s)", [file_id, ok])
    return {"id": file_id, "status": "ready"} if ok else JSONResponse(status_code=422, content={
        "detail": "Nahratý súbor nezodpovedá ohlásenej veľkosti. Nahrajte ho znova."})


@router.get("/fleet/files/{file_id}/download", response_model=DownloadLink, summary="Krátkodobý odkaz na súbor")
async def download_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DownloadLink:
    storage.ensure_configured()
    f = await _file(conn, file_id)
    if f["status"] != "ready" or f["record_status"] != "active":
        raise HTTPException(409, "Súbor nie je dostupný.")
    url = storage.presign_view(f["storage_key"], f["mime_type"]) if f["mime_type"].startswith("image/") else \
        storage.presign_download(f["storage_key"], f["file_name"], f["mime_type"])
    return DownloadLink(url=url, expires_in=app_settings().s3_url_ttl_seconds)


@router.post("/fleet/files/{file_id}/archive", status_code=204, summary="Odstrániť súbor z karty")
async def archive_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT fleet.archive_file(%s)", [file_id])


# ------------------------------------------------------------ dashboard
@router.get("/organizations/{org_id}/fleet/dashboard", summary="Dashboard vozového parku")
async def fleet_dashboard(org_id: UUID, date_from: date | None = None, date_to: date | None = None, project_id: UUID | None = None, category: str | None = None,
                          conn: AsyncConnection = Depends(user_db)) -> Row:
    perms = await _need(conn, org_id, "fleet.read.all", "fleet.read.assigned")
    frm, to = _period(date_from, date_to)
    vehicles = await list_vehicles(org_id, conn, q=None, category=category, project_id=project_id)
    ids = [v["id"] for v in vehicles]
    states = {"moving": 0, "idle": 0, "off": 0, "offline": 0}
    if perms & {"fleet.location.read.all", "fleet.location.read.assigned"}:
        # Iba počty stavov, žiadna poloha.
        for r in await _all(conn, "SELECT vehicle_id, state FROM fleet.live(%s)", [org_id]):
            if r["vehicle_id"] in ids:
                states[r["state"]] += 1
    km = await _one(conn, """
        SELECT coalesce(sum(t.distance_km) FILTER (WHERE x.d = x.today), 0) AS day, coalesce(sum(t.distance_km) FILTER (WHERE x.d >= date_trunc('week', x.today)), 0) AS week,
               coalesce(sum(t.distance_km) FILTER (WHERE x.d >= date_trunc('month', x.today)), 0) AS month, coalesce(sum(t.distance_km) FILTER (WHERE x.d BETWEEN %s AND %s), 0) AS period
        FROM fleet.trips t JOIN fleet.settings s ON s.organization_id = t.organization_id,
        LATERAL (SELECT (t.started_at AT TIME ZONE s.timezone)::date AS d, (now() AT TIME ZONE s.timezone)::date AS today) x
        WHERE t.organization_id = %s AND t.status <> 'cancelled' AND t.vehicle_id = ANY (%s)""", [frm, to, org_id, ids])
    due = [m for m in await list_maintenance(org_id, conn, vehicle_id=None, status="planned") if m["due_state"] in ("overdue", "soon") and m["vehicle_id"] in ids]
    out: Row = {"date_from": frm, "date_to": to, "vehicle_count": len(ids), "states": states, "km": km, "maintenance_due": due[:10],
                "maintenance_overdue": sum(m["due_state"] == "overdue" for m in due), "open_faults": len(await list_faults(org_id, conn, vehicle_id=None, open_only=True)),
                "open_alerts": None, "costs": None}
    if "fleet.read.all" in perms:
        out["open_alerts"] = (await _one(conn, "SELECT count(*)::int AS n FROM fleet.alerts WHERE organization_id = %s AND status = 'open'", [org_id]))["n"]
    if "fleet.costs.read.all" in perms:
        eco = await economics(org_id, frm, to, None, conn)
        rows = [r for r in eco["vehicles"] if r["vehicle_id"] in ids]
        tot = {k: sum((r[k] for r in rows), Decimal(0)) for k in ("total", "fuel", "service", "repair", "km", "liters", "hours")}
        used = sum(r["days_used"] for r in rows)
        out["costs"] = {**tot, "service": tot["service"] + tot["repair"], "currency": rows[0]["currency"] if rows else "EUR",
                        "cost_per_km": _div(tot["total"], tot["km"]),
                        "utilization_pct": _div(Decimal(used * 100), Decimal(eco["available_days"] * len(rows)), "0.1") if rows and eco["available_days"] else None}
    return out
