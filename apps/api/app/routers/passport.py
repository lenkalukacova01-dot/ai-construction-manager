# ruff: noqa: E501 – dlhé SQL dotazy
"""QR pas budovy: zariadenia a miesta s výrobcom, zárukou, revíziami, návodmi a fotkami zakrytých rozvodov.

Prístup v aplikácii riadi RLS podľa oprávnení passport.*. Neprihlásený návštevník po naskenovaní kódu dostane iba to,
čo vráti databázová funkcia passport.public_view / public_file (zverejnený pas a súbory označené ako verejné)."""
import io
import json
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection

from .. import labels, storage
from ..config import get_settings
from ..deps import anon_db, user_db
from ..schemas_passport import (
    AssetDetail,
    AssetIn,
    AssetSummary,
    AssetUpdate,
    BuildingRow,
    Code,
    DiaryPhoto,
    DiaryPhotosIn,
    DueRow,
    FileStart,
    FileUpdate,
    Passport,
    PassportFile,
    PassportIn,
    PassportLabelsIn,
    PassportOverview,
    ProjectPassport,
    PublishIn,
    Revision,
    RevisionIn,
    UploadTicket,
)
from ..sqlutil import versioned_update
from .workforce import _org_member

router = APIRouter(tags=["QR pas budovy"])

MAX_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 60_000_000
PASSPORT_COLS = ("building_name", "address", "handover_date", "intro", "contact_name", "contact_phone", "contact_email")
ASSET_COLS = ("kind", "name", "location", "manufacturer", "model", "serial_number", "installed_on", "warranty_until", "warranty_note",
              "first_revision_due", "instructions", "internal_note")
TOKEN = Path(..., pattern=r"^[0-9a-f]{24}$")


async def _all(conn: AsyncConnection, q: str, params: Any = None) -> list[dict]:
    return await (await conn.execute(q, params)).fetchall()


async def _one(conn: AsyncConnection, q: str, params: Any = None) -> dict | None:
    return await (await conn.execute(q, params)).fetchone()


def _url(token: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/pas/{token}"


def _code(row: dict) -> Code:
    url = _url(row["token"])
    return Code(url=url, qr=labels.qr_uri(url), scan_count=row["scan_count"], last_scan_at=row["last_scan_at"])


async def _perms(conn: AsyncConnection, project_id: UUID) -> dict:
    return await _one(conn, "SELECT core.has_project_permission(%(p)s, 'passport.read') AS read, core.has_project_permission(%(p)s, 'passport.write') AS write,"
                            " core.has_project_permission(%(p)s, 'passport.publish') AS publish, core.has_project_permission(%(p)s, 'diary.read') AS diary",
                      {"p": project_id})


async def _project(conn: AsyncConnection, project_id: UUID, need: str = "read") -> tuple[dict, dict]:
    row = await _one(conn, "SELECT id, organization_id FROM projects.projects WHERE id = %s", [project_id])
    if row is None:
        raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    perms = await _perms(conn, project_id)
    if not perms[need]:
        raise HTTPException(403, "Na pas tejto budovy nemáte oprávnenie.")
    return row, perms


async def _asset(conn: AsyncConnection, asset_id: UUID) -> dict:
    row = await _one(conn, "SELECT a.*, a.record_status = 'archived' AS archived, passport.next_due(a.id) AS next_due, s.building_name, s.is_published,"
                           " c.token, c.scan_count, c.last_scan_at FROM passport.assets a JOIN passport.passports s ON s.project_id = a.project_id"
                           " JOIN passport.codes c ON c.asset_id = a.id WHERE a.id = %s", [asset_id])
    if row is None:
        raise HTTPException(404, "Zariadenie neexistuje alebo k nemu nemáte prístup.")
    return row


async def _files(conn: AsyncConnection, where: str, params: list) -> list[PassportFile]:
    rows = await _all(conn, "SELECT id, category, caption, is_public, file_name, mime_type, size_bytes, revision_id, diary_photo_id IS NOT NULL AS from_diary,"
                            " version, passport.file_key(id) AS key FROM passport.files WHERE status = 'ready' AND " + where + " ORDER BY created_at, id", params)
    configured = bool(get_settings().s3_bucket)
    return [PassportFile(**{k: v for k, v in r.items() if k != "key"},
                         url=storage.presign_view(r["key"], r["mime_type"]) if configured else None) for r in rows]


async def _detail(conn: AsyncConnection, asset_id: UUID) -> AssetDetail:
    a = await _asset(conn, asset_id)
    perms = await _perms(conn, a["project_id"])
    revisions = await _all(conn, "SELECT id, title, performed_on, performed_by, result, next_due, note FROM passport.revisions WHERE asset_id = %s"
                                 " ORDER BY performed_on DESC, created_at DESC", [asset_id])
    return AssetDetail(**{k: a[k] for k in AssetDetail.model_fields if k in a}, code=_code(a), revisions=[Revision(**r) for r in revisions],
                       files=await _files(conn, "asset_id = %s", [asset_id]), can_write=perms["write"], can_publish=perms["publish"],
                       can_use_diary=perms["write"] and perms["diary"])


# ------------------------------------------------------------ pas budovy
@router.get("/organizations/{org_id}/passports", response_model=PassportOverview, summary="Pasy budov a blížiace sa termíny")
async def overview(org_id: UUID, days: int = Query(60, ge=1, le=365), conn: AsyncConnection = Depends(user_db)) -> PassportOverview:
    await _org_member(conn, org_id)
    buildings = await _all(conn, "SELECT s.project_id, p.project_number, s.building_name, s.is_published,"
                                 " (SELECT count(*) FROM passport.assets a WHERE a.project_id = s.project_id AND a.record_status = 'active')::int AS assets,"
                                 " (SELECT coalesce(sum(c.scan_count), 0) FROM passport.codes c WHERE c.project_id = s.project_id)::int AS scans"
                                 " FROM passport.passports s JOIN projects.projects p ON p.id = s.project_id"
                                 " WHERE s.organization_id = %s AND p.record_status = 'active' ORDER BY s.building_name", [org_id])
    due = await _all(conn, "SELECT a.id AS asset_id, a.name AS asset_name, a.location, a.project_id, s.building_name, d.kind, d.due, d.due < current_date AS overdue"
                           " FROM passport.assets a JOIN passport.passports s ON s.project_id = a.project_id JOIN projects.projects p ON p.id = a.project_id"
                           " CROSS JOIN LATERAL (VALUES ('revision', passport.next_due(a.id)), ('warranty', a.warranty_until)) AS d (kind, due)"
                           " WHERE a.organization_id = %s AND a.record_status = 'active' AND p.record_status = 'active' AND d.due <= current_date + %s"
                           " AND (d.kind = 'revision' OR d.due >= current_date) ORDER BY d.due, a.name LIMIT 200", [org_id, days])
    return PassportOverview(buildings=[BuildingRow(**r) for r in buildings], due=[DueRow(**r) for r in due])


@router.get("/projects/{project_id}/passport", response_model=ProjectPassport, summary="Pas budovy a zoznam zariadení")
async def get_passport(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ProjectPassport:
    _, perms = await _project(conn, project_id)
    s = await _one(conn, "SELECT s.*, c.token, c.scan_count, c.last_scan_at FROM passport.passports s"
                         " JOIN passport.codes c ON c.project_id = s.project_id AND c.asset_id IS NULL WHERE s.project_id = %s", [project_id])
    assets = await _all(conn, "SELECT a.id, a.kind, a.name, a.location, a.manufacturer, a.model, a.warranty_until, passport.next_due(a.id) AS next_due,"
                              " a.record_status = 'archived' AS archived, c.scan_count,"
                              " (SELECT count(*) FROM passport.files f WHERE f.asset_id = a.id AND f.status = 'ready')::int AS files_total,"
                              " (SELECT count(*) FROM passport.files f WHERE f.asset_id = a.id AND f.status = 'ready' AND f.is_public)::int AS files_public,"
                              " (SELECT count(*) FROM passport.revisions r WHERE r.asset_id = a.id)::int AS revisions_total"
                              " FROM passport.assets a JOIN passport.codes c ON c.asset_id = a.id WHERE a.project_id = %s"
                              " ORDER BY a.record_status, a.location NULLS LAST, a.name", [project_id])
    return ProjectPassport(passport=Passport(**{k: v for k, v in s.items() if k in Passport.model_fields}, code=_code(s)) if s else None,
                           assets=[AssetSummary(**r) for r in assets], can_write=perms["write"], can_publish=perms["publish"])


@router.put("/projects/{project_id}/passport", response_model=ProjectPassport, summary="Založiť alebo upraviť pas budovy")
async def save_passport(project_id: UUID, body: PassportIn, conn: AsyncConnection = Depends(user_db)) -> ProjectPassport:
    project, _ = await _project(conn, project_id, "write")
    values = body.model_dump(include=set(PASSPORT_COLS))
    existing = await _one(conn, "SELECT id FROM passport.passports WHERE project_id = %s", [project_id])
    if existing is None:
        await conn.execute(f"INSERT INTO passport.passports (organization_id, project_id, {', '.join(PASSPORT_COLS)})"
                           f" VALUES (%s, %s, {', '.join(['%s'] * len(PASSPORT_COLS))})",
                           [project["organization_id"], project_id, *(values[c] for c in PASSPORT_COLS)])
    elif body.version is None:
        raise HTTPException(409, "Pas budovy už existuje. Načítajte stránku znova.")
    else:
        await versioned_update(conn, ("passport", "passports"), existing["id"], body.version, values, set(PASSPORT_COLS))
    return await get_passport(project_id, conn)


@router.post("/projects/{project_id}/passport/publish", response_model=ProjectPassport, summary="Zverejniť alebo skryť pas za QR kódmi")
async def publish(project_id: UUID, body: PublishIn, conn: AsyncConnection = Depends(user_db)) -> ProjectPassport:
    await conn.execute("SELECT passport.set_published(%s, %s, %s)", [project_id, body.published, body.version])
    return await get_passport(project_id, conn)


@router.post("/projects/{project_id}/passport/code/renew", response_model=ProjectPassport, summary="Vymeniť QR kód budovy")
async def renew_building_code(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ProjectPassport:
    await _project(conn, project_id)
    await conn.execute("SELECT passport.renew_code(%s, NULL)", [project_id])
    return await get_passport(project_id, conn)


@router.post("/projects/{project_id}/passport/labels/pdf", summary="PDF so štítkami s QR kódom")
async def labels_pdf(project_id: UUID, body: PassportLabelsIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _project(conn, project_id)
    layout = labels.Layout(body.printer, body.width, body.height, body.margin_top, body.margin_left, body.gap_x, body.gap_y, body.skip, body.border)
    if 0 in layout.grid:
        raise HTTPException(422, "Štítok sa s týmito rozmermi a okrajmi na stranu A4 nezmestí.")
    rows = await _all(conn, "SELECT c.token, coalesce(a.name, 'Pas budovy') AS name, s.building_name AS code, a.location AS place"
                            " FROM passport.codes c JOIN passport.passports s ON s.project_id = c.project_id LEFT JOIN passport.assets a ON a.id = c.asset_id"
                            " WHERE c.project_id = %s AND ((c.asset_id IS NULL AND %s) OR (a.id = ANY (%s) AND a.record_status = 'active'))"
                            " ORDER BY c.asset_id IS NOT NULL, a.location NULLS LAST, a.name", [project_id, body.building, body.asset_ids])
    if not rows:
        raise HTTPException(422, "Vyberte aspoň jeden štítok.")
    items = [{**r, "url": _url(r["token"])} for r in rows for _ in range(body.copies)]
    pdf = await run_in_threadpool(labels.labels_pdf, items, layout)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="qr-pas-budovy.pdf"'})


# ------------------------------------------------------------ zariadenia a miesta
@router.post("/projects/{project_id}/passport/assets", response_model=AssetDetail, status_code=201, summary="Pridať zariadenie alebo miesto")
async def create_asset(project_id: UUID, body: AssetIn, conn: AsyncConnection = Depends(user_db)) -> AssetDetail:
    project, _ = await _project(conn, project_id, "write")
    if await _one(conn, "SELECT 1 FROM passport.passports WHERE project_id = %s", [project_id]) is None:
        raise HTTPException(409, "Najprv založte pas budovy.")
    new_id, values = uuid4(), body.model_dump()
    await conn.execute(f"INSERT INTO passport.assets (id, organization_id, project_id, {', '.join(ASSET_COLS)})"
                       f" VALUES (%s, %s, %s, {', '.join(['%s'] * len(ASSET_COLS))})",
                       [new_id, project["organization_id"], project_id, *(values[c] for c in ASSET_COLS)])
    return await _detail(conn, new_id)


@router.get("/passport-assets/{asset_id}", response_model=AssetDetail, summary="Karta zariadenia")
async def get_asset(asset_id: UUID, conn: AsyncConnection = Depends(user_db)) -> AssetDetail:
    return await _detail(conn, asset_id)


@router.get("/passport-codes/{token}", summary="Zariadenie podľa QR kódu (pre prihláseného člena firmy)")
async def resolve_code(token: str = TOKEN, conn: AsyncConnection = Depends(user_db)) -> dict:
    row = await _one(conn, "SELECT organization_id, project_id, asset_id FROM passport.codes WHERE token = %s", [token])
    if row is None:
        raise HTTPException(404, "QR kód nepatrí do žiadneho pasu budovy, ku ktorému máte prístup.")
    return row


@router.patch("/passport-assets/{asset_id}", response_model=AssetDetail, summary="Upraviť zariadenie, vyradiť ho alebo obnoviť")
async def update_asset(asset_id: UUID, body: AssetUpdate, conn: AsyncConnection = Depends(user_db)) -> AssetDetail:
    a = await _asset(conn, asset_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version", "archived"})
    for key in ("kind", "name"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Názov a druh sú povinné.")
    merged = {**a, **changes}
    if merged["installed_on"] and merged["warranty_until"] and merged["warranty_until"] < merged["installed_on"]:
        raise HTTPException(422, "Záruka nemôže končiť pred uvedením do prevádzky.")
    if body.archived is not None:
        changes["record_status"] = "archived" if body.archived else "active"
    await versioned_update(conn, ("passport", "assets"), asset_id, body.version, changes, {*ASSET_COLS, "record_status"})
    return await _detail(conn, asset_id)


@router.post("/passport-assets/{asset_id}/code/renew", response_model=AssetDetail, summary="Vymeniť QR kód zariadenia")
async def renew_asset_code(asset_id: UUID, conn: AsyncConnection = Depends(user_db)) -> AssetDetail:
    a = await _asset(conn, asset_id)
    await conn.execute("SELECT passport.renew_code(%s, %s)", [a["project_id"], asset_id])
    return await _detail(conn, asset_id)


# ------------------------------------------------------------ revízie
@router.post("/passport-assets/{asset_id}/revisions", response_model=AssetDetail, status_code=201, summary="Zapísať revíziu alebo servis")
async def add_revision(asset_id: UUID, body: RevisionIn, conn: AsyncConnection = Depends(user_db)) -> AssetDetail:
    a = await _asset(conn, asset_id)
    if a["archived"]:
        raise HTTPException(409, "Zariadenie je vyradené z pasu.")
    today = (await _one(conn, "SELECT (now() AT TIME ZONE 'Europe/Bratislava')::date AS d"))["d"]
    if body.performed_on > today:
        raise HTTPException(422, "Dátum vykonania nemôže byť v budúcnosti. Plánovaný termín zapíšte ako ďalší termín.")
    await conn.execute("INSERT INTO passport.revisions (organization_id, project_id, asset_id, title, performed_on, performed_by, result, next_due, note)"
                       " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                       [a["organization_id"], a["project_id"], asset_id, body.title, body.performed_on, body.performed_by, body.result,
                        body.next_due, body.note])
    return await _detail(conn, asset_id)


@router.delete("/passport-revisions/{revision_id}", status_code=204, summary="Odstrániť chybne zapísanú revíziu")
async def delete_revision(revision_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    if await _one(conn, "SELECT 1 FROM passport.revisions WHERE id = %s", [revision_id]) is None:
        raise HTTPException(404, "Revízia neexistuje alebo k nej nemáte prístup.")
    cur = await conn.execute("DELETE FROM passport.revisions WHERE id = %s", [revision_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Revíziu nemáte oprávnenie odstrániť.")
    return Response(status_code=204)


# ------------------------------------------------------------ súbory
@router.post("/passport-assets/{asset_id}/files", response_model=UploadTicket, status_code=201, summary="Začať nahrávanie fotky alebo dokumentu")
async def start_upload(asset_id: UUID, body: FileStart, conn: AsyncConnection = Depends(user_db)) -> UploadTicket:
    storage.ensure_configured()
    if body.size_bytes > MAX_BYTES:
        raise HTTPException(422, "Súbor je väčší ako povolených 25 MB.")
    row = await _one(conn, "SELECT * FROM passport.begin_upload(%s, %s, %s, %s, %s, %s, %s, %s)",
                     [asset_id, body.revision_id, body.category, body.caption, body.is_public, body.file_name, body.mime_type, body.size_bytes])
    t = storage.presign_upload(row["storage_key"], body.mime_type, body.size_bytes)
    return UploadTicket(file_id=row["file_id"], upload_url=t["url"], method=t["method"], headers=t["headers"],
                        expires_in=get_settings().s3_url_ttl_seconds)


def _content_ok(mime: str, head: bytes) -> bool:
    if mime == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return head.startswith({"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "application/pdf": b"%PDF-"}[mime])


@router.post("/passport-files/{file_id}/complete", summary="Dokončiť nahrávanie")
async def complete_upload(file_id: UUID, conn: AsyncConnection = Depends(user_db)):
    storage.ensure_configured()
    f = await _one(conn, "SELECT storage_key, mime_type, size_bytes, status FROM passport.files WHERE id = %s", [file_id])
    if f is None:
        raise HTTPException(404, "Súbor neexistuje alebo k nemu nemáte prístup.")
    if f["status"] != "pending":
        raise HTTPException(409, "Nahrávanie tohto súboru už bolo ukončené.")
    obj = storage.stat_object(f["storage_key"])
    if obj is None:
        raise HTTPException(409, "Súbor sa v úložisku zatiaľ nenachádza. Nahrajte ho a skúste to znova.")
    ok = obj["size"] == f["size_bytes"] and _content_ok(f["mime_type"], storage.read_bytes(f["storage_key"], 16, first=16))
    await conn.execute("SELECT passport.finish_upload(%s, %s)", [file_id, ok])
    if not ok:   # odpoveď (nie výnimka), aby sa označenie neúspešného nahrávania uložilo
        return JSONResponse(status_code=422, content={"detail": "Nahratý súbor nie je platná fotka alebo PDF ohlásenej veľkosti."})
    return {"ok": True}


@router.patch("/passport-files/{file_id}", response_model=PassportFile, summary="Popis, druh a viditeľnosť súboru")
async def update_file(file_id: UUID, body: FileUpdate, conn: AsyncConnection = Depends(user_db)) -> PassportFile:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True, exclude={"version"}).items() if v is not None or k == "caption"}
    await versioned_update(conn, ("passport", "files"), file_id, body.version, changes, {"category", "caption", "is_public"})
    return (await _files(conn, "id = %s", [file_id]))[0]


@router.delete("/passport-files/{file_id}", status_code=204, summary="Odobrať súbor z pasu (fotka v denníku ostáva)")
async def delete_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    if await _one(conn, "SELECT 1 FROM passport.files WHERE id = %s", [file_id]) is None:
        raise HTTPException(404, "Súbor neexistuje alebo k nemu nemáte prístup.")
    cur = await conn.execute("DELETE FROM passport.files WHERE id = %s", [file_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Súbor nemáte oprávnenie odobrať.")
    return Response(status_code=204)


@router.get("/passport-assets/{asset_id}/diary-photos", response_model=list[DiaryPhoto], summary="Fotky z denníka stavby, ktoré v pase ešte nie sú")
async def diary_photos(asset_id: UUID, q: str | None = Query(None, max_length=100), conn: AsyncConnection = Depends(user_db)) -> list[DiaryPhoto]:
    a = await _asset(conn, asset_id)
    like = "%" + (q or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = await _all(conn, "SELECT ph.id, e.entry_date, ph.caption, ph.file_name, ph.storage_key, ph.mime_type FROM diary.photos ph"
                            " JOIN diary.entries e ON e.id = ph.entry_id WHERE ph.project_id = %s AND ph.status = 'ready'"
                            " AND NOT EXISTS (SELECT 1 FROM passport.files f WHERE f.asset_id = %s AND f.diary_photo_id = ph.id)"
                            " AND (coalesce(ph.caption, '') ILIKE %s OR coalesce(e.work_description, '') ILIKE %s)"
                            " ORDER BY e.entry_date DESC, ph.created_at DESC LIMIT 60", [a["project_id"], asset_id, like, like])
    configured = bool(get_settings().s3_bucket)
    return [DiaryPhoto(**{k: r[k] for k in ("id", "entry_date", "caption", "file_name")},
                       url=storage.presign_view(r["storage_key"], r["mime_type"]) if configured else None) for r in rows]


@router.post("/passport-assets/{asset_id}/diary-photos", response_model=AssetDetail, summary="Prevziať fotky z denníka do pasu")
async def add_diary_photos(asset_id: UUID, body: DiaryPhotosIn, conn: AsyncConnection = Depends(user_db)) -> AssetDetail:
    await conn.execute("SELECT passport.add_diary_photos(%s, %s, %s, %s)", [asset_id, body.photo_ids, body.category, body.is_public])
    return await _detail(conn, asset_id)


# ------------------------------------------------------------ verejný pohľad po naskenovaní (bez prihlásenia)
@router.get("/public/passports/{token}", summary="Pas zariadenia alebo budovy po naskenovaní QR kódu")
async def public_passport(token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> dict:
    return json.loads((await _one(conn, "SELECT passport.public_view(%s)::text AS j", [token]))["j"])


def _public_image(key: str, box: int) -> bytes:
    """Zmenšená kópia bez metadát: pôvodná fotka z telefónu môže niesť polohu a údaje o zariadení."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(storage.read_bytes(key, MAX_BYTES))) as src:
            if src.width * src.height > MAX_PIXELS:
                raise HTTPException(422, "Fotka je príliš veľká.")
            src.draft("RGB", (box, box))
            im = ImageOps.exif_transpose(src).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise HTTPException(422, "Fotku sa nepodarilo zobraziť.") from e
    im.thumbnail((box, box), Image.Resampling.LANCZOS)
    clean = Image.new("RGB", im.size)
    clean.paste(im)
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=82)
    return out.getvalue()


@router.get("/public/passports/{token}/files/{file_id}", summary="Verejná fotka (zmenšená) alebo krátkodobý odkaz na PDF")
async def public_file(file_id: UUID, token: str = TOKEN, size: str = Query("full", pattern="^(thumb|full)$"),
                      conn: AsyncConnection = Depends(anon_db)):
    f = await _one(conn, "SELECT * FROM passport.public_file(%s, %s)", [token, file_id])
    if f is None:
        raise HTTPException(404, "Súbor nie je dostupný.")
    storage.ensure_configured()
    if not f["mime_type"].startswith("image/"):
        return {"url": storage.presign_view(f["storage_key"], f["mime_type"])}
    body = await run_in_threadpool(_public_image, f["storage_key"], 480 if size == "thumb" else 1800)
    return Response(body, media_type="image/jpeg")
