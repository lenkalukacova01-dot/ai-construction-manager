"""Správa dochádzkového panela v kancelárii: prehľad dňa, smeny a opravy, preloženia, tablety, PIN kódy, nastavenie a report."""

import asyncio
import secrets
from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from .. import attendance_report, pin_share, storage
from ..deps import user_db
from ..schemas_panel import (
    Absent,
    Assignment,
    Correction,
    CorrectionIn,
    Device,
    DeviceCreate,
    DeviceUpdate,
    Overview,
    PairingCode,
    PanelSettings,
    PanelSettingsIn,
    PhotoDeleteIn,
    PhotoDeleteOut,
    PhotoList,
    PhotoRow,
    PhotoView,
    PinOut,
    PinRow,
    PinShareIn,
    PinShareOut,
    PinsIssued,
    Present,
    ReviewEvent,
    Shift,
    ShiftDetail,
    ShiftEvent,
    SyncIssue,
    Transfer,
    TransferDecision,
    TransferIn,
)
from .panel import CODE_ALPHABET, code_hash, delete_files
from .workforce import _has, _org_member

router = APIRouter(tags=["Dochádzkový panel – kancelária"])

SHIFT = """
SELECT s.id, s.employee_id, attendance.employee_name(s.employee_id) AS employee_name, s.work_date, s.started_at, s.ended_at, s.status,
  s.issue,
       s.minutes, s.break_minutes, s.current_project_id AS project_id,
       coalesce((SELECT string_agg(p.name, ', ' ORDER BY p.name) FROM projects.projects p
         WHERE p.id = ANY (s.project_ids)), '—') AS projects,
       EXISTS (SELECT 1 FROM attendance.shift_entries l JOIN workforce.time_entries t ON t.id = l.time_entry_id
               WHERE l.shift_id = s.id AND t.status = 'approved') AS approved,
       EXISTS (SELECT 1 FROM attendance.corrections c WHERE c.employee_id = s.employee_id
               AND coalesce(c.new_time, c.old_time) BETWEEN s.first_at - interval '12 hours'
               AND coalesce(s.ended_at, s.first_at) + interval '12 hours') AS corrected,
       (core.has_project_permission(s.current_project_id, 'attendance.correct')
         AND NOT workforce.is_own_employee(s.employee_id)) AS can_correct
FROM attendance.shifts s
"""
EVENT = """
SELECT e.id, e.kind, e.occurred_at, coalesce(p.name, '—') AS project_name, q.name AS to_project_name, d.name AS device_name, e.source,
  e.is_offline,
       e.pin_status, e.status, e.review_reason, e.issue, e.photo_status, core.colleague_name(e.organization_id,
         e.created_by) AS author_name,
       e.employee_id, attendance.employee_name(e.employee_id) AS employee_name, e.project_id,
       (core.has_project_permission(e.project_id, 'attendance.correct') AND NOT workforce.is_own_employee(e.employee_id)) AS can_correct
FROM attendance.events e LEFT JOIN projects.projects p ON p.id = e.project_id LEFT JOIN projects.projects q ON q.id = e.to_project_id
LEFT JOIN attendance.devices d ON d.id = e.device_id
"""


async def _all(conn: AsyncConnection, sql: str, params) -> list[dict]:
    return await (await conn.execute(sql, params)).fetchall()


async def _one(conn: AsyncConnection, sql: str, params) -> dict:
    return await (await conn.execute(sql, params)).fetchone()


# ------------------------------------------------------------ prehľad
@router.get("/organizations/{org_id}/attendance/panel/today", response_model=Overview, summary="Kto je práve na stavbách")
async def today(org_id: UUID, project_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)) -> Overview:
    await _org_member(conn, org_id)
    p = {"o": org_id, "p": project_id}
    present = await _all(
        conn,
        """
        SELECT s.id AS shift_id, s.employee_id, attendance.employee_name(s.employee_id) AS employee_name, e.position,
          s.current_project_id AS project_id,
               coalesce(p.name, '—') AS project_name, s.started_at, s.on_break_since
        FROM attendance.shifts s LEFT JOIN projects.projects p ON p.id = s.current_project_id LEFT
        JOIN workforce.employees e ON e.id = s.employee_id
        WHERE s.organization_id = %(o)s AND s.ended_at IS NULL AND s.status = 'open' AND s.started_at > now() - interval '24 hours'
          AND (%(p)s::uuid IS NULL OR s.current_project_id = %(p)s) ORDER BY p.name, employee_name""",
        p,
    )
    counts = await _one(
        conn,
        """
        SELECT now() AS generated_at,
          (SELECT count(DISTINCT s.employee_id) FROM attendance.shifts s WHERE s.organization_id = %(o)s
            AND s.work_date = current_date AND s.ended_at IS NOT NULL
             AND (%(p)s::uuid IS NULL OR %(p)s = ANY (s.project_ids))
             AND NOT EXISTS (SELECT 1 FROM attendance.shifts x WHERE x.employee_id = s.employee_id AND x.status = 'open')) AS finished,
          (SELECT count(*) FROM attendance.shifts s WHERE s.organization_id = %(o)s AND s.status = 'attention'
             AND (%(p)s::uuid IS NULL OR %(p)s = ANY (s.project_ids))) AS attention,
          (SELECT count(*) FROM attendance.events e WHERE e.organization_id = %(o)s AND (e.status = 'review' OR (e.status = 'valid'
            AND e.issue IN ('no_shift', 'break_order')))
             AND (%(p)s::uuid IS NULL OR e.project_id = %(p)s)) AS review,
          (SELECT count(*) FROM attendance.sync_issues i WHERE i.organization_id = %(o)s AND i.resolved_at IS NULL) AS sync_issues,
          (SELECT count(*) FROM attendance.transfer_requests t WHERE t.organization_id = %(o)s AND t.status = 'pending'
             AND core.has_project_permission(t.to_project_id, 'attendance.approve')) AS transfers""",
        p,
    )
    absent = await _all(
        conn,
        """
        SELECT r.employee_id, attendance.employee_name(r.employee_id) AS employee_name, r.leave_type, r.date_to
          FROM workforce.leave_requests r
        WHERE r.organization_id = %(o)s AND r.status = 'approved' AND current_date BETWEEN r.date_from AND r.date_to
          AND (%(p)s::uuid IS NULL OR EXISTS (SELECT 1 FROM attendance.assignments a WHERE a.employee_id = r.employee_id
          AND a.project_id = %(p)s
               AND a.valid_from <= current_date AND (a.valid_to IS NULL OR a.valid_to >= current_date)))
        ORDER BY employee_name""",
        p,
    )
    missing = await _all(
        conn,
        """
        SELECT DISTINCT attendance.employee_name(a.employee_id) AS n FROM attendance.assignments a
          JOIN workforce.employees e ON e.id = a.employee_id AND e.is_active
        WHERE a.organization_id = %(o)s AND a.valid_from <= current_date AND (a.valid_to IS NULL OR a.valid_to >= current_date)
          AND (%(p)s::uuid IS NULL OR a.project_id = %(p)s) AND workforce.working_days(a.organization_id, current_date, current_date) = 1
          AND NOT EXISTS (SELECT 1 FROM attendance.shifts s WHERE s.employee_id = a.employee_id AND s.work_date = current_date)
          AND NOT EXISTS (SELECT 1 FROM workforce.leave_requests r WHERE r.employee_id = a.employee_id AND r.status = 'approved'
          AND current_date BETWEEN r.date_from AND r.date_to)
        ORDER BY 1""",
        p,
    )
    can_correct = await _has(conn, org_id, "attendance.correct.all") or await _has(conn, org_id, "attendance.correct.assigned")
    return Overview(
        **counts,
        present=[Present(**r) for r in present],
        absent=[Absent(**r) for r in absent],
        expected_missing=[r["n"] for r in missing],
        can_correct=can_correct,
    )


# ------------------------------------------------------------ smeny
async def _shifts(
    conn: AsyncConnection,
    org_id: UUID,
    d_from: date,
    d_to: date,
    project_id: UUID | None,
    employee_id: UUID | None,
    attention: bool = False,
) -> list[dict]:
    return await _all(
        conn,
        SHIFT
        + """ WHERE s.organization_id = %(o)s AND s.work_date BETWEEN %(f)s AND %(t)s
        AND (%(p)s::uuid IS NULL OR %(p)s = ANY (s.project_ids)) AND (%(e)s::uuid IS NULL OR s.employee_id = %(e)s)
        AND (NOT %(a)s OR s.status = 'attention') ORDER BY s.work_date DESC, employee_name, s.first_at LIMIT 5000""",
        {"o": org_id, "f": d_from, "t": d_to, "p": project_id, "e": employee_id, "a": attention},
    )


@router.get("/organizations/{org_id}/attendance/panel/shifts", response_model=list[Shift], summary="Smeny z tabletov")
async def list_shifts(
    org_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    project_id: UUID | None = None,
    employee_id: UUID | None = None,
    attention: bool = False,
    conn: AsyncConnection = Depends(user_db),
) -> list[Shift]:
    await _org_member(conn, org_id)
    end = date_to or date.today() + timedelta(days=1)
    start = date_from or end - timedelta(days=365 if attention else 14)
    return [Shift(**r) for r in await _shifts(conn, org_id, start, end, project_id, employee_id, attention)]


@router.get("/attendance/panel/shifts/{shift_id}", response_model=ShiftDetail, summary="Smena s udalosťami a opravami")
async def get_shift(shift_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ShiftDetail:
    row = await _one(conn, SHIFT + " WHERE s.id = %s", [shift_id])
    if row is None:
        raise HTTPException(404, "Smena neexistuje alebo k nej nemáte prístup.")
    # Zneplatnený záznam môže ležať mimo opravenej smeny, preto sa berie okolie až po susedné smeny.
    around = await _one(
        conn,
        """SELECT greatest(s.first_at - interval '12 hours',
                 (SELECT max(coalesce(x.ended_at, x.first_at)) + interval '1 second' FROM attendance.shifts x
                   WHERE x.employee_id = s.employee_id AND x.first_at < s.first_at)) AS f,
               least(coalesce(s.ended_at, s.first_at) + interval '16 hours',
                 (SELECT min(x.first_at) - interval '1 second' FROM attendance.shifts x
                   WHERE x.employee_id = s.employee_id AND x.first_at > s.first_at)) AS t
           FROM attendance.shifts s WHERE s.id = %s""",
        [shift_id],
    )
    span = {"e": row["employee_id"], "f": around["f"], "t": around["t"]}
    events = await _all(
        conn, EVENT + " WHERE e.employee_id = %(e)s AND e.occurred_at BETWEEN %(f)s AND %(t)s ORDER BY e.occurred_at, e.received_at", span
    )
    fixes = await _all(
        conn,
        """
        SELECT c.created_at, c.action, e.kind, c.old_time, c.new_time, c.reason, core.colleague_name(c.organization_id,
          c.created_by) AS author_name
        FROM attendance.corrections c JOIN attendance.events e ON e.id = c.event_id
        WHERE c.employee_id = %(e)s AND (c.old_time BETWEEN %(f)s AND %(t)s OR c.new_time BETWEEN %(f)s AND %(t)s)
          ORDER BY c.created_at""",
        span,
    )
    photos = await _one(
        conn,
        "SELECT (core.has_project_permission(%s, 'attendance.photos') OR workforce.is_own_employee(%s)) AS ok",
        [row["project_id"], row["employee_id"]],
    )
    return ShiftDetail(
        **row, events=[ShiftEvent(**r) for r in events], corrections=[Correction(**r) for r in fixes], can_see_photos=photos["ok"]
    )


@router.get("/organizations/{org_id}/attendance/panel/review", response_model=list[ReviewEvent], summary="Záznamy na kontrolu")
async def review(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[ReviewEvent]:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        EVENT
        + """ WHERE e.organization_id = %s AND (e.status = 'review' OR (e.status = 'valid' AND e.issue IN ('no_shift', 'break_order')))
        ORDER BY e.occurred_at DESC LIMIT 200""",
        [org_id],
    )
    return [ReviewEvent(**r) for r in rows]


@router.get(
    "/organizations/{org_id}/attendance/panel/sync-issues",
    response_model=list[SyncIssue],
    summary="Nezaradené záznamy z režimu bez signálu",
)
async def sync_issues(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[SyncIssue]:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        """SELECT i.id, i.message, coalesce(p.name, '—') AS project_name, coalesce(d.name, '—') AS device_name,
          i.payload ->> 'kind' AS kind,
        (i.payload ->> 'occurred_at')::timestamptz AS occurred_at, i.created_at FROM attendance.sync_issues i
        LEFT JOIN projects.projects p ON p.id = i.project_id LEFT JOIN attendance.devices d ON d.id = i.device_id
        WHERE i.organization_id = %s AND i.resolved_at IS NULL ORDER BY i.created_at DESC LIMIT 200""",
        [org_id],
    )
    return [SyncIssue(**r) for r in rows]


@router.post("/attendance/panel/sync-issues/{issue_id}/resolve", status_code=204, summary="Označiť nezaradený záznam za vybavený")
async def resolve_issue(issue_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT attendance.resolve_sync_issue(%s)", [issue_id])


@router.post("/attendance/panel/corrections", status_code=201, summary="Opraviť záznam (pôvodný ostáva uložený)")
async def correct(body: CorrectionIn, conn: AsyncConnection = Depends(user_db)) -> dict:
    row = await _one(conn, "SELECT attendance.correct(%s) AS id", [Jsonb(body.model_dump(mode="json", exclude_none=True))])
    return {"event_id": row["id"]}


@router.post("/attendance/panel/shifts/{shift_id}/recalculate", status_code=204, summary="Prepočítať hodiny zo smeny")
async def recalculate(shift_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT attendance.recalculate(%s)", [shift_id])


# ------------------------------------------------------------ fotografie
@router.get("/attendance/panel/photos/{event_id}", summary="Fotografia k udalosti (každé zobrazenie sa zapíše)")
async def photo(event_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    row = await _one(conn, "SELECT attendance.open_photo(%s) AS k", [event_id])
    return Response(await asyncio.to_thread(storage.read_bytes, row["k"], 2_097_152), media_type="image/jpeg")


@router.get("/attendance/panel/photos/{event_id}/views", response_model=list[PhotoView], summary="Kto si fotografiu zobrazil")
async def photo_views(event_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[PhotoView]:
    return [
        PhotoView(**r)
        for r in await _all(
            conn,
            """SELECT v.viewed_at, core.colleague_name(v.organization_id, v.viewed_by) AS viewer_name
        FROM attendance.photo_views v WHERE v.event_id = %s ORDER BY v.viewed_at DESC LIMIT 200""",
            [event_id],
        )
    ]


@router.get("/organizations/{org_id}/attendance/panel/photos", response_model=PhotoList, summary="Uložené fotografie z tabletov")
async def list_photos(
    org_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    project_id: UUID | None = None,
    employee_id: UUID | None = None,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    conn: AsyncConnection = Depends(user_db),
) -> PhotoList:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        "SELECT * FROM attendance.list_photos(%s, %s, %s, %s, %s, %s, %s)",
        [org_id, date_from, date_to, project_id, employee_id, limit, offset],
    )
    days = await _one(conn, "SELECT photo_retention_days AS n FROM attendance.get_settings(%s)", [org_id])
    return PhotoList(
        items=[PhotoRow(**r) for r in rows],
        total=rows[0]["total"] if rows else 0,
        total_bytes=rows[0]["total_bytes"] if rows else 0,
        retention_days=days["n"],
        can_delete=await _has(conn, org_id, "attendance.settings.manage"),
    )


@router.post(
    "/organizations/{org_id}/attendance/panel/photos/delete",
    response_model=PhotoDeleteOut,
    summary="Zmazať označené fotografie (záznamy dochádzky ostávajú)",
)
async def delete_photos(org_id: UUID, body: PhotoDeleteIn, conn: AsyncConnection = Depends(user_db)) -> PhotoDeleteOut:
    await _org_member(conn, org_id)
    rows = await _all(conn, "SELECT * FROM attendance.photos_to_delete(%s, %s)", [org_id, body.event_ids])
    done = await delete_files(rows)
    if done:
        await conn.execute("SELECT attendance.delete_photos(%s, %s)", [org_id, done])
    return PhotoDeleteOut(deleted=len(done), failed=len(rows) - len(done))


# ------------------------------------------------------------ preloženia
@router.get("/organizations/{org_id}/attendance/panel/transfers", response_model=list[Transfer], summary="Preloženia medzi stavbami")
async def list_transfers(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Transfer]:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        """
        SELECT t.id, t.employee_id, attendance.employee_name(t.employee_id) AS employee_name, f.name AS from_project_name,
          coalesce(p.name, '—') AS to_project_name,
               t.starts_on, t.ends_on, t.reason, t.status, t.rejection_reason, core.colleague_name(t.organization_id,
                 t.decided_by) AS decided_by_name, t.decided_at,
               t.created_at, t.created_by IS NULL AS from_tablet,
               (t.status = 'pending' AND core.has_project_permission(t.to_project_id, 'attendance.approve')
                 AND NOT workforce.is_own_employee(t.employee_id)) AS can_decide,
               (t.status = 'approved' AND core.has_project_permission(t.to_project_id, 'attendance.approve')) AS can_notify
        FROM attendance.transfer_requests t LEFT JOIN projects.projects p ON p.id = t.to_project_id LEFT
        JOIN projects.projects f ON f.id = t.from_project_id
        WHERE t.organization_id = %s ORDER BY (t.status = 'pending') DESC, t.created_at DESC LIMIT 200""",
        [org_id],
    )
    return [Transfer(**r) for r in rows]


@router.post(
    "/organizations/{org_id}/attendance/panel/transfers", status_code=201,
      summary="Preložiť pracovníka alebo o to požiadať cieľovú stavbu"
)
async def create_transfer(org_id: UUID, body: TransferIn, conn: AsyncConnection = Depends(user_db)) -> dict:
    await _org_member(conn, org_id)
    row = await _one(
        conn,
        "SELECT attendance.create_transfer(%s, %s, %s, %s, %s) AS id",
        [body.employee_id, body.to_project_id, body.starts_on, body.ends_on, body.reason],
    )
    status = await _one(conn, "SELECT status FROM attendance.transfer_requests WHERE id = %s", [row["id"]])
    return {"id": row["id"], "status": status["status"] if status else "pending"}


@router.post("/attendance/panel/transfers/{transfer_id}/decide", status_code=204, summary="Schváliť alebo zamietnuť preloženie")
async def decide_transfer(transfer_id: UUID, body: TransferDecision, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT attendance.decide_transfer(%s, %s, %s)", [transfer_id, body.approve, body.reason])


@router.get(
    "/organizations/{org_id}/attendance/panel/assignments", response_model=list[Assignment], summary="Kto je pridelený na ktorú stavbu"
)
async def assignments(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Assignment]:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        """SELECT a.employee_id, attendance.employee_name(a.employee_id) AS employee_name, a.project_id, coalesce(p.name,
          '—') AS project_name,
        a.valid_from, a.valid_to FROM attendance.assignments a LEFT JOIN projects.projects p ON p.id = a.project_id
        WHERE a.organization_id = %s AND (a.valid_to IS NULL OR a.valid_to >= current_date) ORDER BY employee_name, a.valid_from""",
        [org_id],
    )
    return [Assignment(**r) for r in rows]


# ------------------------------------------------------------ tablety a PIN kódy
def _new_code() -> str:
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return f"{code[:4]}-{code[4:]}"


def _key_pair() -> tuple[str, str]:
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo).decode()
    return public, key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()).decode()


@router.get("/organizations/{org_id}/attendance/panel/devices", response_model=list[Device], summary="Tablety na stavbách")
async def list_devices(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Device]:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        """SELECT d.id, d.name, d.project_id, coalesce(p.name, '—') AS project_name, d.is_active, d.paired_at, s.last_seen_at,
        coalesce(s.pending_events, 0) AS pending_events, core.has_project_permission(d.project_id, 'attendance.devices') AS can_manage
        FROM attendance.devices d LEFT JOIN projects.projects p ON p.id = d.project_id LEFT
        JOIN attendance.device_status s ON s.device_id = d.id
        WHERE d.organization_id = %s ORDER BY d.is_active DESC, d.name""",
        [org_id],
    )
    return [Device(**r) for r in rows]


@router.post(
    "/organizations/{org_id}/attendance/panel/devices",
    response_model=PairingCode,
    status_code=201,
    summary="Pridať tablet a získať párovací kód",
)
async def create_device(org_id: UUID, body: DeviceCreate, conn: AsyncConnection = Depends(user_db)) -> PairingCode:
    await _org_member(conn, org_id)
    code = _new_code()
    public, private = await asyncio.to_thread(_key_pair)
    row = await _one(
        conn, "SELECT attendance.create_device(%s, %s, %s, %s, %s) AS id", [body.project_id, body.name, public, private, code_hash(code)]
    )
    return PairingCode(device_id=row["id"], code=code)


@router.post("/attendance/panel/devices/{device_id}/code", response_model=PairingCode, summary="Nový párovací kód")
async def new_code(device_id: UUID, conn: AsyncConnection = Depends(user_db)) -> PairingCode:
    code = _new_code()
    await conn.execute("SELECT attendance.update_device(%s, %s)", [device_id, Jsonb({"code_hash": code_hash(code)})])
    return PairingCode(device_id=device_id, code=code)


@router.patch("/attendance/panel/devices/{device_id}", status_code=204, summary="Premenovať, presunúť alebo odpojiť tablet")
async def update_device(device_id: UUID, body: DeviceUpdate, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT attendance.update_device(%s, %s)", [device_id, Jsonb(body.model_dump(mode="json", exclude_none=True))])


@router.get("/organizations/{org_id}/attendance/panel/pins", response_model=list[PinRow], summary="Kto má PIN kód")
async def pins(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[PinRow]:
    await _org_member(conn, org_id)
    rows = await _all(
        conn,
        """SELECT e.id AS employee_id, e.last_name || ' ' || e.first_name AS employee_name, e.position, s.set_at, s.locked_until,
        coalesce(s.changed_by_employee, false) AS changed_by_employee, own.er AS can_reveal, s.shared_at, s.shared_via,
        CASE WHEN own.er THEN c.phone END AS phone, CASE WHEN own.er THEN c.email END AS email,
        (SELECT string_agg(p.name, ', ') FROM attendance.assignments a JOIN projects.projects p ON p.id = a.project_id
          WHERE a.employee_id = e.id AND a.valid_from <= current_date AND (a.valid_to IS NULL OR a.valid_to >= current_date)) AS projects
        FROM workforce.employees e CROSS JOIN (SELECT attendance.is_owner(%(o)s) AS er) own
        LEFT JOIN attendance.pin_status(%(o)s) s ON s.employee_id = e.id LEFT JOIN workforce.employee_cards c ON c.employee_id = e.id
        WHERE e.organization_id = %(o)s AND e.is_active AND attendance.can_manage_employee(e.id) ORDER BY e.last_name, e.first_name""",
        {"o": org_id},
    )
    return [PinRow(**r) for r in rows]


def _new_pin() -> str:
    while True:
        pin = f"{secrets.randbelow(10000):04d}"
        if len(set(pin)) > 2 and pin not in "01234567890" and pin not in "09876543210":
            return pin


@router.post("/employees/{employee_id}/attendance-pin", response_model=PinOut, summary="Vydať nový PIN")
async def issue_pin(employee_id: UUID, conn: AsyncConnection = Depends(user_db)) -> PinOut:
    pin = _new_pin()
    await conn.execute("SELECT attendance.set_pin(%s, %s)", [employee_id, pin])
    return PinOut(employee_id=employee_id, pin=pin)


@router.post("/organizations/{org_id}/attendance/panel/pins/issue-missing", response_model=PinsIssued, summary="Vydať chýbajúce PIN kódy")
async def issue_missing(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> PinsIssued:
    missing = [r.employee_id for r in await pins(org_id, conn) if r.set_at is None]
    for employee_id in missing:
        await conn.execute("SELECT attendance.set_pin(%s, %s)", [employee_id, _new_pin()])
    return PinsIssued(issued=len(missing))


@router.post("/organizations/{org_id}/attendance/panel/pins/reveal", response_model=list[PinOut], summary="Zobraziť PIN kódy (vlastník)")
async def reveal_pins(org_id: UUID, response: Response, conn: AsyncConnection = Depends(user_db)) -> list[PinOut]:
    await _org_member(conn, org_id)
    response.headers["Cache-Control"] = "no-store"
    return [PinOut(**r) for r in await _all(conn, "SELECT * FROM attendance.reveal_pins(%s, false)", [org_id]) if r["pin"]]


@router.post("/organizations/{org_id}/attendance/panel/pins/export", summary="Zoznam PIN kódov v PDF alebo Exceli (iba vlastník)")
async def export_pins(
    org_id: UUID, format: str = Query("pdf", pattern="^(pdf|xlsx)$"), conn: AsyncConnection = Depends(user_db)
) -> Response:
    await _org_member(conn, org_id)
    rows = await _all(conn, "SELECT * FROM attendance.reveal_pins(%s, true)", [org_id])
    name = (await _one(conn, "SELECT name FROM core.organizations WHERE id = %s", [org_id]))["name"]
    body = await asyncio.to_thread(pin_share.to_pdf if format == "pdf" else pin_share.to_xlsx, name, rows)
    mime = "application/pdf" if format == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="pin-kody.{format}"', "Cache-Control": "no-store"}
    )


@router.post("/employees/{employee_id}/attendance-pin/share", response_model=PinShareOut, summary="Pripraviť SMS alebo e-mail s PIN kódom")
async def share_pin(employee_id: UUID, body: PinShareIn, response: Response, conn: AsyncConnection = Depends(user_db)) -> PinShareOut:
    to = pin_share.phone_e164(body.to) if body.channel == "sms" else body.to
    card = await _one(conn, "SELECT phone, email FROM workforce.employee_cards WHERE employee_id = %s", [employee_id])
    changed = card is None or card["phone" if body.channel == "sms" else "email"] != body.to  # nový kontakt sa uloží do karty zamestnanca
    pin = (await _one(conn, "SELECT attendance.share_pin(%s, %s, %s, %s) AS pin", [employee_id, body.channel, to, changed]))["pin"]
    who = await _one(
        conn,
        "SELECT o.name AS org, e.first_name || ' ' || e.last_name AS name FROM workforce.employees e"
        " JOIN core.organizations o ON o.id = e.organization_id WHERE e.id = %s",
        [employee_id],
    )
    response.headers["Cache-Control"] = "no-store"
    message = pin_share.sms(who["org"], to, pin) if body.channel == "sms" else pin_share.email(who["org"], to, who["name"], pin)
    return PinShareOut(**message)


@router.post("/employees/{employee_id}/attendance-pin/reveal", response_model=PinOut, summary="Zobraziť PIN (iba vlastník, s auditom)")
async def reveal_pin(employee_id: UUID, response: Response, conn: AsyncConnection = Depends(user_db)) -> PinOut:
    row = await _one(conn, "SELECT attendance.reveal_pin(%s) AS pin", [employee_id])
    response.headers["Cache-Control"] = "no-store"
    return PinOut(employee_id=employee_id, pin=row["pin"])


# ------------------------------------------------------------ nastavenie
@router.get("/organizations/{org_id}/attendance/panel/settings", response_model=PanelSettings, summary="Nastavenie dochádzkového panela")
async def get_settings(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> PanelSettings:
    row = await _one(
        conn,
        """SELECT s.*, core.colleague_name(s.organization_id, s.photo_confirmed_by) AS photo_confirmed_by_name,
        core.has_permission(s.organization_id, 'attendance.settings.manage') AS can_manage FROM attendance.get_settings(%s) s""",
        [org_id],
    )
    return PanelSettings(**row)


@router.put(
    "/organizations/{org_id}/attendance/panel/settings", response_model=PanelSettings, summary="Uložiť nastavenie dochádzkového panela"
)
async def put_settings(org_id: UUID, body: PanelSettingsIn, conn: AsyncConnection = Depends(user_db)) -> PanelSettings:
    if body.photo_enabled:
        storage.ensure_configured()
    await conn.execute("SELECT attendance.save_settings(%s, %s)", [org_id, Jsonb(body.model_dump(mode="json"))])
    return await get_settings(org_id, conn)


# ------------------------------------------------------------ report
@router.get("/organizations/{org_id}/attendance/panel/report", summary="Evidencia pracovného času za mesiac (PDF alebo XLSX)")
async def report(
    org_id: UUID,
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    format: str = Query("pdf", pattern="^(pdf|xlsx)$"),
    project_id: UUID | None = None,
    employee_id: UUID | None = None,
    conn: AsyncConnection = Depends(user_db),
) -> Response:
    await _org_member(conn, org_id)
    first = date(int(month[:4]), int(month[5:]), 1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    head = await _one(
        conn,
        """SELECT o.name AS organization, now() AS generated_at, coalesce(s.timezone, 'Europe/Bratislava') AS timezone,
        (SELECT name FROM projects.projects WHERE id = %s) AS project FROM core.organizations o
        LEFT JOIN core.organization_settings s ON s.organization_id = o.id WHERE o.id = %s""",
        [project_id, org_id],
    )
    shifts = await _shifts(conn, org_id, first, last, project_id, employee_id)
    parts = await _all(
        conn,
        """SELECT s.id, p.name, (x.part ->> 'minutes')::integer AS minutes, (x.part ->> 'project_id')::uuid AS project_id
        FROM attendance.shifts s CROSS JOIN LATERAL jsonb_array_elements(s.parts) AS x (part) LEFT
        JOIN projects.projects p ON p.id = (x.part ->> 'project_id')::uuid
        WHERE s.organization_id = %s AND s.work_date BETWEEN %s AND %s""",
        [org_id, first, last],
    )
    absences = (
        await _all(
            conn,
            """SELECT attendance.employee_name(r.employee_id) AS employee_name, r.leave_type, r.date_from, r.date_to, r.days
              FROM workforce.leave_requests r
        WHERE r.organization_id = %(o)s AND r.status = 'approved' AND r.date_from <= %(l)s AND r.date_to >= %(f)s
          AND (%(e)s::uuid IS NULL OR r.employee_id = %(e)s)
        ORDER BY 1, 3""",
            {"o": org_id, "f": first, "l": last, "e": employee_id},
        )
        if project_id is None
        else []
    )
    data = attendance_report.build(head, month, shifts, parts, absences, project_id)
    render, mime = (
        (attendance_report.to_pdf, "application/pdf")
        if format == "pdf"
        else (attendance_report.to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    )
    return Response(
        await asyncio.to_thread(render, data),
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="evidencia-pracovneho-casu-{month}.{format}"'},
    )
