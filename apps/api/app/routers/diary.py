"""Stavebný denník (denné záznamy, podpis, doplnky) a úlohy na stavbe.
Oprávnenia, nemennosť podpísaných záznamov a pravidlá úloh vynucuje databáza."""
import json
from datetime import date
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection, sql
from psycopg.types.json import Jsonb

from .. import storage
from ..config import get_settings
from ..deps import USER_DB
from ..diary_pdf import build_pdf
from ..images import b64, clean_signature
from ..schemas_diary import (
    Addendum,
    AddendumCreate,
    Assignable,
    DiaryCorrection,
    DiaryCreate,
    DiaryEntry,
    DiaryEntryDetail,
    DiaryProject,
    DiaryUpdate,
    Photo,
    PhotoUploadStart,
    PhotoUploadTicket,
    Revision,
    Share,
    ShareCreate,
    ShareCreated,
    SignBody,
    Task,
    TaskCreate,
    TaskStatus,
    TaskUpdate,
)
from ..sqlutil import versioned_update

router = APIRouter(tags=["Stavebný denník a úlohy"])

DIARY_FIELDS = ("entry_date", "weather", "temperature_min", "temperature_max", "workers_count", "work_description",
                "materials", "machinery", "inspections", "events")
ENTRY_SELECT = """
SELECT e.id, e.project_id, e.entry_date, e.weather, e.temperature_min, e.temperature_max, e.workers_count,
       e.work_description, e.materials, e.machinery, e.inspections, e.events, e.status, e.signed_at,
       core.colleague_name(e.organization_id, e.signed_by) AS signed_by_name,
       core.colleague_name(e.organization_id, e.created_by) AS author_name,
       (SELECT count(*) FROM diary.addenda a WHERE a.entry_id = e.id)::int AS addenda_count, e.version,
       (e.status = 'draft' AND core.has_project_permission(e.project_id, 'diary.write')) AS can_edit,
       (e.status = 'draft' AND core.has_project_permission(e.project_id, 'diary.sign')) AS can_sign,
       (e.status = 'signed' AND core.has_project_permission(e.project_id, 'diary.write')) AS can_add_addendum,
       diary.correctable_until(e.id) AS correctable_until,
       coalesce(e.status = 'signed' AND now() <= diary.correctable_until(e.id)
                AND core.has_project_permission(e.project_id, 'diary.sign'), false) AS can_correct
FROM diary.entries e
"""
TASK_SELECT = """
SELECT t.id, t.project_id, p.project_number, p.name AS project_name, t.title, t.description, t.assignee_id,
       core.colleague_name(t.organization_id, t.assignee_id) AS assignee_name, t.due_date, t.priority, t.status,
       t.completed_at, coalesce(t.due_date < current_date AND t.status IN ('open', 'in_progress'), false) AS overdue,
       t.activity_id, t.version,
       core.has_project_permission(t.project_id, 'tasks.manage') AS can_manage
FROM tasks.tasks t LEFT JOIN projects.projects p ON p.id = t.project_id
"""
TASK_UPDATABLE = {"title", "description", "assignee_id", "due_date", "priority", "status", "activity_id"}


async def _project_org(conn: AsyncConnection, project_id: UUID) -> UUID:
    row = await (await conn.execute(
        "SELECT organization_id FROM projects.projects WHERE id = %s AND record_status = 'active'", [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    return row["organization_id"]


async def _entry(conn: AsyncConnection, entry_id: UUID) -> DiaryEntry:
    row = await (await conn.execute(ENTRY_SELECT + " WHERE e.id = %s", [entry_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Denný záznam neexistuje alebo k nemu nemáte prístup.")
    return DiaryEntry(**row)


async def _task(conn: AsyncConnection, task_id: UUID) -> Task:
    row = await (await conn.execute(TASK_SELECT + " WHERE t.id = %s", [task_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Úloha neexistuje alebo k nej nemáte prístup.")
    return Task(**row)


def _values(model, fields) -> dict:
    out = {}
    for k, v in model.model_dump(exclude_unset=True).items():
        if k in fields:
            out[k] = v.value if hasattr(v, "value") else v
    return out


# ------------------------------------------------------------ stavebný denník
@router.get("/organizations/{org_id}/diary/projects", response_model=list[DiaryProject],
            summary="Stavby, do ktorých denníka smiem zapisovať")
async def writable_projects(org_id: UUID, conn: AsyncConnection = USER_DB) -> list[DiaryProject]:
    rows = await (await conn.execute(
        "SELECT id, project_number, name FROM projects.projects WHERE organization_id = %s AND record_status = 'active'"
        " AND core.has_project_permission(id, 'diary.write') ORDER BY project_number DESC LIMIT 500", [org_id])).fetchall()
    return [DiaryProject(**r) for r in rows]


@router.get("/projects/{project_id}/diary", response_model=list[DiaryEntry], summary="Denné záznamy stavby")
async def list_entries(project_id: UUID, date_from: date | None = None, date_to: date | None = None,
                       limit: int = Query(100, ge=1, le=400), conn: AsyncConnection = USER_DB) -> list[DiaryEntry]:
    await _project_org(conn, project_id)
    ok = await (await conn.execute("SELECT core.has_project_permission(%s, 'diary.read') AS ok", [project_id])).fetchone()
    if not ok["ok"]:
        raise HTTPException(403, "Stavebný denník tejto stavby nemáte oprávnenie čítať.")
    where = [sql.SQL("e.project_id = %s")]
    params: list = [project_id]
    if date_from:
        where.append(sql.SQL("e.entry_date >= %s"))
        params.append(date_from)
    if date_to:
        where.append(sql.SQL("e.entry_date <= %s"))
        params.append(date_to)
    q = sql.SQL(ENTRY_SELECT + " WHERE {} ORDER BY e.entry_date DESC LIMIT %s").format(sql.SQL(" AND ").join(where))
    return [DiaryEntry(**r) for r in await (await conn.execute(q, [*params, limit])).fetchall()]


@router.get("/diary/{entry_id}", response_model=DiaryEntryDetail, summary="Denný záznam s doplnkami")
async def get_entry(entry_id: UUID, conn: AsyncConnection = USER_DB) -> DiaryEntryDetail:
    e = await _entry(conn, entry_id)
    rows = await (await conn.execute(
        "SELECT a.id, a.text, a.created_at, core.colleague_name(a.organization_id, a.created_by) AS author_name"
        " FROM diary.addenda a WHERE a.entry_id = %s ORDER BY a.created_at", [entry_id])).fetchall()
    sig = await (await conn.execute("SELECT image FROM diary.signatures WHERE entry_id = %s", [entry_id])).fetchone()
    revs = await (await conn.execute(
        "SELECT r.id, r.content, r.signature, r.signed_at, core.colleague_name(r.organization_id, r.signed_by) AS signed_by_name,"
        " r.reason, r.created_at, core.colleague_name(r.organization_id, r.created_by) AS created_by_name"
        " FROM diary.revisions r WHERE r.entry_id = %s ORDER BY r.created_at DESC", [entry_id])).fetchall()
    return DiaryEntryDetail(**e.model_dump(), addenda=[Addendum(**r) for r in rows], photos=await _photos(conn, entry_id),
                            revisions=[Revision(**{**r, "signature": b64(r["signature"])}) for r in revs],
                            signature=b64(sig["image"]) if sig else None)


@router.post("/projects/{project_id}/diary", response_model=DiaryEntry, status_code=201, summary="Nový denný záznam")
async def create_entry(project_id: UUID, body: DiaryCreate, conn: AsyncConnection = USER_DB) -> DiaryEntry:
    org = await _project_org(conn, project_id)
    vals = _values(body, DIARY_FIELDS)
    new_id = body.id or uuid4()
    # Telefón bez signálu nevie, či prvý pokus prešiel. Ten istý záznam sa preto pri opakovaní iba vráti.
    if body.id and await (await conn.execute(
            "SELECT 1 FROM diary.entries WHERE id = %s AND project_id = %s", [body.id, project_id])).fetchone():
        return await _entry(conn, body.id)
    cols = ["id", "organization_id", "project_id", *vals.keys()]
    q = sql.SQL("INSERT INTO diary.entries ({}) VALUES ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join(sql.Placeholder() * len(cols)))
    await conn.execute(q, [new_id, org, project_id, *vals.values()])
    return await _entry(conn, new_id)


@router.patch("/diary/{entry_id}", response_model=DiaryEntry, summary="Upraviť nepodpísaný záznam")
async def update_entry(entry_id: UUID, body: DiaryUpdate, conn: AsyncConnection = USER_DB) -> DiaryEntry:
    await _entry(conn, entry_id)
    changes = _values(body, DIARY_FIELDS)
    for required in ("entry_date", "work_description"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Dátum a popis prác sú povinné.")
    await versioned_update(conn, ("diary", "entries"), entry_id, body.version, changes, set(DIARY_FIELDS))
    return await _entry(conn, entry_id)


@router.delete("/diary/{entry_id}", status_code=204, summary="Zmazať nepodpísaný záznam")
async def delete_entry(entry_id: UUID, conn: AsyncConnection = USER_DB) -> Response:
    await _entry(conn, entry_id)
    cur = await conn.execute("DELETE FROM diary.entries WHERE id = %s", [entry_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Tento záznam nemáte oprávnenie zmazať.")
    return Response(status_code=204)


@router.post("/diary/{entry_id}/sign", response_model=DiaryEntry, summary="Podpísať vlastnou rukou a uzamknúť denný záznam")
async def sign_entry(entry_id: UUID, body: SignBody, conn: AsyncConnection = USER_DB) -> DiaryEntry:
    image = await run_in_threadpool(clean_signature, body.signature)
    await conn.execute("SELECT diary.sign_entry(%s, %s, %s)", [entry_id, body.version, image])
    return await _entry(conn, entry_id)


@router.post("/diary/{entry_id}/correct", response_model=DiaryEntry,
             summary="Opraviť podpísaný záznam do 7 dní od podpisu (s dôvodom a novým podpisom)")
async def correct_entry(entry_id: UUID, body: DiaryCorrection, conn: AsyncConnection = USER_DB) -> DiaryEntry:
    changes = body.model_dump(mode="json", exclude_unset=True, exclude={"version", "reason", "signature"})
    for required in ("entry_date", "work_description"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Dátum a popis prác sú povinné.")
    image = await run_in_threadpool(clean_signature, body.signature)
    await conn.execute("SELECT diary.correct_entry(%s, %s, %s, %s, %s)",
                       [entry_id, body.version, Jsonb(changes), body.reason, image])
    return await _entry(conn, entry_id)


@router.post("/diary/{entry_id}/addenda", response_model=Addendum, status_code=201, summary="Doplnok k podpísanému záznamu")
async def add_addendum(entry_id: UUID, body: AddendumCreate, conn: AsyncConnection = USER_DB) -> Addendum:
    row = await (await conn.execute("SELECT diary.add_addendum(%s, %s) AS id", [entry_id, body.text])).fetchone()
    a = await (await conn.execute(
        "SELECT a.id, a.text, a.created_at, core.colleague_name(a.organization_id, a.created_by) AS author_name"
        " FROM diary.addenda a WHERE a.id = %s", [row["id"]])).fetchone()
    return Addendum(**a)


# ------------------------------------------------------------ úlohy
@router.get("/projects/{project_id}/tasks", response_model=list[Task], summary="Úlohy stavby")
async def list_tasks(project_id: UUID, status: TaskStatus | None = None, include_closed: bool = False,
                     conn: AsyncConnection = USER_DB) -> list[Task]:
    await _project_org(conn, project_id)
    where = [sql.SQL("t.project_id = %s")]
    params: list = [project_id]
    if status:
        where.append(sql.SQL("t.status = %s"))
        params.append(status.value)
    elif not include_closed:
        where.append(sql.SQL("t.status IN ('open', 'in_progress')"))
    q = sql.SQL(TASK_SELECT + " WHERE {} ORDER BY t.status = 'done', t.due_date NULLS LAST, t.priority DESC, t.created_at"
                ).format(sql.SQL(" AND ").join(where))
    return [Task(**r) for r in await (await conn.execute(q, params)).fetchall()]


@router.get("/organizations/{org_id}/my-tasks", response_model=list[Task], summary="Moje otvorené úlohy")
async def my_tasks(org_id: UUID, conn: AsyncConnection = USER_DB) -> list[Task]:
    rows = await (await conn.execute(
        TASK_SELECT + " WHERE t.organization_id = %s AND t.assignee_id = auth.uid() AND t.status IN ('open', 'in_progress')"
        " ORDER BY t.due_date NULLS LAST, t.priority DESC", [org_id])).fetchall()
    return [Task(**r) for r in rows]


@router.get("/projects/{project_id}/tasks/assignable", response_model=list[Assignable], summary="Možní riešitelia")
async def assignable(project_id: UUID, conn: AsyncConnection = USER_DB) -> list[Assignable]:
    await _project_org(conn, project_id)
    rows = await (await conn.execute("SELECT * FROM tasks.assignable_users(%s)", [project_id])).fetchall()
    return [Assignable(**r) for r in rows]


@router.post("/projects/{project_id}/tasks", response_model=Task, status_code=201, summary="Zadať úlohu")
async def create_task(project_id: UUID, body: TaskCreate, conn: AsyncConnection = USER_DB) -> Task:
    org = await _project_org(conn, project_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO tasks.tasks (id, organization_id, project_id, title, description, assignee_id, due_date, priority, activity_id)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, org, project_id, body.title, body.description, body.assignee_id, body.due_date, body.priority.value,
         body.activity_id])
    return await _task(conn, new_id)


@router.patch("/tasks/{task_id}", response_model=Task, summary="Upraviť úlohu alebo zmeniť jej stav")
async def update_task(task_id: UUID, body: TaskUpdate, conn: AsyncConnection = USER_DB) -> Task:
    await _task(conn, task_id)
    changes = _values(body, TASK_UPDATABLE)
    for required in ("title", "priority", "status"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Názov, priorita a stav úlohy sú povinné.")
    await versioned_update(conn, ("tasks", "tasks"), task_id, body.version, changes, TASK_UPDATABLE)
    return await _task(conn, task_id)


@router.delete("/tasks/{task_id}", status_code=204, summary="Zmazať úlohu")
async def delete_task(task_id: UUID, conn: AsyncConnection = USER_DB) -> Response:
    await _task(conn, task_id)
    cur = await conn.execute("DELETE FROM tasks.tasks WHERE id = %s", [task_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Úlohu môže zmazať iba vedenie stavby.")
    return Response(status_code=204)


# ------------------------------------------------------------ fotky
PHOTO_SELECT = """
SELECT ph.id, ph.file_name, ph.caption, ph.created_at, ph.storage_key, ph.mime_type,
       core.colleague_name(ph.organization_id, ph.created_by) AS author_name,
       (e.signed_at IS NOT NULL AND ph.created_at > e.signed_at) AS after_signing
FROM diary.photos ph JOIN diary.entries e ON e.id = ph.entry_id
"""
MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",)}


async def _photos(conn: AsyncConnection, entry_id: UUID) -> list[Photo]:
    rows = await (await conn.execute(PHOTO_SELECT + " WHERE ph.entry_id = %s AND ph.status = 'ready' ORDER BY ph.created_at",
                                     [entry_id])).fetchall()
    if not rows:
        return []
    configured = bool(get_settings().s3_bucket)
    return [Photo(**{k: v for k, v in r.items() if k not in ("storage_key", "mime_type")},
                  url=storage.presign_view(r["storage_key"], r["mime_type"]) if configured else None) for r in rows]


@router.post("/diary/{entry_id}/photos/uploads", response_model=PhotoUploadTicket, status_code=201,
             summary="Začať nahrávanie fotky k dennému záznamu")
async def start_photo(entry_id: UUID, body: PhotoUploadStart, conn: AsyncConnection = USER_DB) -> PhotoUploadTicket:
    storage.ensure_configured()
    row = await (await conn.execute("SELECT * FROM diary.begin_photo(%s, %s, %s, %s, %s)",
                                    [entry_id, body.file_name, body.mime_type.value, body.size_bytes, body.caption])).fetchone()
    t = storage.presign_upload(row["storage_key"], body.mime_type.value, body.size_bytes)
    return PhotoUploadTicket(photo_id=row["photo_id"], upload_url=t["url"], method=t["method"], headers=t["headers"],
                             expires_in=get_settings().s3_url_ttl_seconds)


@router.post("/diary-photos/{photo_id}/complete", response_model=Photo, summary="Dokončiť nahrávanie fotky (overí súbor)")
async def complete_photo(photo_id: UUID, conn: AsyncConnection = USER_DB):
    storage.ensure_configured()
    ph = await (await conn.execute("SELECT id, entry_id, storage_key, mime_type, size_bytes, status FROM diary.photos WHERE id = %s",
                                   [photo_id])).fetchone()
    if ph is None:
        raise HTTPException(404, "Fotka neexistuje alebo k nej nemáte prístup.")
    if ph["status"] != "pending":
        raise HTTPException(409, "Nahrávanie tejto fotky už bolo ukončené.")
    obj = storage.stat_object(ph["storage_key"])
    if obj is None:
        raise HTTPException(409, "Fotka sa v úložisku zatiaľ nenachádza. Nahrajte ju a skúste to znova.")
    head = storage.read_bytes(ph["storage_key"], 16, first=16)
    if obj["size"] != ph["size_bytes"] or not head.startswith(MAGIC[ph["mime_type"]]):
        await conn.execute("SELECT diary.finish_photo(%s, false)", [photo_id])
        # Odpoveď (nie výnimka), aby sa označenie neúspešného nahrávania uložilo.
        return JSONResponse(status_code=422, content={
            "detail": "Nahratý súbor nie je platný obrázok JPEG alebo PNG ohlásenej veľkosti."})
    await conn.execute("SELECT diary.finish_photo(%s, true)", [photo_id])
    photos = await _photos(conn, ph["entry_id"])
    return next(p for p in photos if p.id == photo_id)


@router.delete("/diary-photos/{photo_id}", status_code=204, summary="Zmazať fotku nepodpísaného záznamu")
async def delete_photo(photo_id: UUID, conn: AsyncConnection = USER_DB) -> Response:
    exists = await (await conn.execute("SELECT 1 FROM diary.photos WHERE id = %s", [photo_id])).fetchone()
    if exists is None:
        raise HTTPException(404, "Fotka neexistuje alebo k nej nemáte prístup.")
    cur = await conn.execute("DELETE FROM diary.photos WHERE id = %s", [photo_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Túto fotku nemáte oprávnenie zmazať.")
    return Response(status_code=204)


# ------------------------------------------------------------ export do PDF
def _photo_loader():
    if not get_settings().s3_bucket:
        return lambda key: None

    def load(key: str) -> bytes | None:
        try:
            return storage.read_bytes(key, 16 * 1024 * 1024)
        except HTTPException:
            return None
    return load


async def pdf_response(data: dict, file_stub: str) -> Response:
    # Sťahovanie fotiek a skladanie PDF je blokujúce – beží mimo event loopu.
    body = await run_in_threadpool(build_pdf, data, _photo_loader())
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{file_stub}.pdf"'})


@router.get("/projects/{project_id}/diary/export.pdf", summary="Export stavebného denníka do PDF")
async def export_pdf(project_id: UUID, date_from: date | None = None, date_to: date | None = None, signed_only: bool = False,
                     conn: AsyncConnection = USER_DB) -> Response:
    await _project_org(conn, project_id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Dátum od musí byť pred dátumom do.")
    row = await (await conn.execute("SELECT diary.export_data(%s, %s, %s, %s)::text AS j",
                                    [project_id, date_from, date_to, signed_only])).fetchone()
    data = json.loads(row["j"])
    stub = "stavebny-dennik-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in data["project"]["project_number"])
    return await pdf_response(data, stub)


# ------------------------------------------------------------ zdieľanie
SHARE_SELECT = """
SELECT s.id, s.label, s.date_from, s.date_to, s.include_photos, s.expires_at, s.revoked_at, s.access_count,
       s.last_accessed_at, s.created_at, core.colleague_name(s.organization_id, s.created_by) AS created_by_name,
       (s.revoked_at IS NULL AND s.expires_at > now()) AS active
FROM diary.share_links s
"""


@router.get("/projects/{project_id}/diary/shares", response_model=list[Share], summary="Zdieľacie odkazy denníka")
async def list_shares(project_id: UUID, conn: AsyncConnection = USER_DB) -> list[Share]:
    await _project_org(conn, project_id)
    rows = await (await conn.execute(SHARE_SELECT + " WHERE s.project_id = %s ORDER BY s.created_at DESC", [project_id])).fetchall()
    return [Share(**r) for r in rows]


@router.post("/projects/{project_id}/diary/shares", response_model=ShareCreated, status_code=201,
             summary="Vytvoriť zdieľací odkaz (iba podpísané záznamy)")
async def create_share(project_id: UUID, body: ShareCreate, conn: AsyncConnection = USER_DB) -> ShareCreated:
    await _project_org(conn, project_id)
    if body.date_from and body.date_to and body.date_from > body.date_to:
        raise HTTPException(422, "Dátum od musí byť pred dátumom do.")
    row = await (await conn.execute("SELECT * FROM diary.create_share(%s, %s, %s, %s, %s, %s)",
                                    [project_id, body.label, body.date_from, body.date_to, body.include_photos,
                                     body.valid_days])).fetchone()
    s = await (await conn.execute(SHARE_SELECT + " WHERE s.id = %s", [row["share_id"]])).fetchone()
    return ShareCreated(**s, token=row["token"])


@router.post("/diary-shares/{share_id}/revoke", response_model=Share, summary="Zrušiť zdieľací odkaz")
async def revoke_share(share_id: UUID, conn: AsyncConnection = USER_DB) -> Share:
    await conn.execute("SELECT diary.revoke_share(%s)", [share_id])
    s = await (await conn.execute(SHARE_SELECT + " WHERE s.id = %s", [share_id])).fetchone()
    return Share(**s)
