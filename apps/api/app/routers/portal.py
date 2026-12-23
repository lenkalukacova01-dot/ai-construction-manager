"""Portál investora: správa v aplikácii a verejný pohľad cez odkaz.

Do portálu sa dostane iba to, čo človek vybral. Čo smie odkaz zobraziť, rozhodujú funkcie portal.view a portal.file."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection
from pydantic import BaseModel, EmailStr, Field

from .. import storage
from ..config import get_settings
from ..deps import anon_db, user_db
from ..images import clean_signature
from ..protocol_pdf import build_change_pdf
from ..schemas import StrictModel
from .changes import _change
from .exports_lists import _head
from .outbound import PHONE
from .passport import _public_image

router = APIRouter(tags=["Portál investora"])
TOKEN = Path(..., pattern=r"^[0-9a-f]{64}$")


class SettingsIn(StrictModel):
    message: str | None = Field(None, max_length=2000)
    contact_name: str | None = Field(None, max_length=200)
    contact_phone: str | None = Field(None, pattern=PHONE)
    contact_email: EmailStr | None = None
    show_activities: bool = True
    version: int = Field(0, ge=0)


class PortalSettings(BaseModel):
    message: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None
    show_activities: bool = True
    version: int = 0


class Photo(BaseModel):
    id: UUID  # položka portálu, pri ponuke fotka z denníka
    caption: str | None
    taken_on: date
    url: str | None


class Document(BaseModel):
    id: UUID
    document_id: UUID
    title: str
    category: str
    version_no: int
    current_version_no: int


class DocumentChoice(BaseModel):
    id: UUID
    title: str
    category: str


class PortalChange(BaseModel):
    item_id: UUID
    change_id: UUID
    code: str
    title: str
    total_net: Decimal
    currency: str
    days_extension: int
    added_at: datetime
    response: Literal["approved", "rejected"] | None
    response_name: str | None
    response_note: str | None
    responded_at: datetime | None
    can_respond: bool


class ChangeChoice(BaseModel):
    id: UUID
    code: str
    title: str


class PortalLink(BaseModel):
    id: UUID
    label: str
    can_sign: bool
    expires_at: datetime
    active: bool
    access_count: int
    last_accessed_at: datetime | None


class Portal(BaseModel):
    settings: PortalSettings
    photos: list[Photo]
    documents: list[Document]
    changes: list[PortalChange]
    links: list[PortalLink]
    more_photos: list[Photo]  # posledné fotky z denníka, ktoré v portáli nie sú
    more_documents: list[DocumentChoice]
    more_changes: list[ChangeChoice]
    activities: int
    can_sign_links: bool


class PhotosIn(StrictModel):
    photo_ids: list[UUID] = Field(min_length=1, max_length=60)


class DocumentIn(StrictModel):
    document_id: UUID


class ChangeRef(StrictModel):
    change_id: UUID


class LinkIn(StrictModel):
    label: str = Field(min_length=2, max_length=120)
    can_sign: bool = False
    valid_days: int = Field(365, ge=1, le=730)


class NewLink(BaseModel):
    id: UUID
    token: str


async def _rows(conn: AsyncConnection, q: str, params: list) -> list[dict]:
    return await (await conn.execute(q, params)).fetchall()


async def _guard(conn: AsyncConnection, project_id: UUID) -> dict:
    row = await (
        await conn.execute(
            "SELECT core.has_project_permission(id, 'diary.share') AS ok, core.has_project_permission(id, 'change.read') AND"
            " (core.has_project_permission(id, 'change.write') OR core.has_project_permission(id, 'change.approve')) AS sign"
            " FROM projects.projects WHERE id = %s AND record_status = 'active'",
            [project_id],
        )
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    if not row["ok"]:
        raise HTTPException(403, "Portál tejto stavby nemáte oprávnenie spravovať.")
    return row


def _photos(rows: list[dict]) -> list[Photo]:
    ready = bool(get_settings().s3_bucket)
    return [
        Photo(
            id=r["id"],
            caption=r["caption"],
            taken_on=r["entry_date"],
            url=storage.presign_view(r["storage_key"], r["mime_type"]) if ready else None,
        )
        for r in rows
    ]


@router.get("/projects/{project_id}/portal", response_model=Portal, summary="Portál investora: obsah, odkazy a čo sa dá pridať")
async def get_portal(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Portal:
    may = await _guard(conn, project_id)
    p = [project_id]
    s = await (
        await conn.execute(
            "SELECT message, contact_name, contact_phone, contact_email, show_activities, version FROM portal.settings"
            " WHERE project_id = %s",
            p,
        )
    ).fetchone()
    photo = "ph.caption, e.entry_date, ph.storage_key, ph.mime_type FROM diary.photos ph JOIN diary.entries e ON e.id = ph.entry_id"
    shown = await _rows(
        conn,
        f"SELECT i.id, {photo} JOIN portal.items i ON i.photo_id = ph.id WHERE i.project_id = %s"
        " ORDER BY e.entry_date DESC, ph.created_at DESC",
        p,
    )
    more = await _rows(
        conn,
        f"SELECT ph.id, {photo} WHERE ph.project_id = %s AND ph.status = 'ready' AND NOT EXISTS (SELECT 1 FROM portal.items i"
        " WHERE i.photo_id = ph.id) ORDER BY e.entry_date DESC, ph.created_at DESC LIMIT 60",
        p,
    )
    docs = await _rows(
        conn,
        "SELECT i.id, d.id AS document_id, d.title, d.category::text AS category, v.version_no, d.current_version_no FROM portal.items i"
        " JOIN documents.document_versions v ON v.id = i.version_id JOIN documents.documents d ON d.id = v.document_id"
        " WHERE i.project_id = %s AND d.record_status = 'active' ORDER BY d.category, d.title",
        p,
    )
    more_docs = await _rows(
        conn,
        "SELECT d.id, d.title, d.category::text AS category FROM documents.documents d JOIN documents.document_versions v"
        " ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready' WHERE d.project_id = %s"
        " AND d.record_status = 'active' AND d.category NOT IN ('invoice', 'correspondence') AND NOT EXISTS (SELECT 1 FROM portal.items i"
        " JOIN documents.document_versions x ON x.id = i.version_id WHERE x.document_id = d.id) ORDER BY d.category, d.title",
        p,
    )
    changes = [PortalChange(**r["c"]) for r in await _rows(conn, "SELECT c FROM portal.changes(%s) c", p)]
    listed = [c.change_id for c in changes if c.response != "rejected"]
    more_changes = await _rows(
        conn,
        "SELECT id, 'ZL-' || lpad(number::text, 2, '0') AS code, title FROM changes.change_orders WHERE project_id = %s"
        " AND status = 'approved' AND NOT id = ANY(%s) ORDER BY number DESC",
        [project_id, listed],
    )
    links = await _rows(
        conn,
        "SELECT id, label, can_sign, expires_at, revoked_at IS NULL AND expires_at > now() AS active, access_count, last_accessed_at"
        " FROM portal.links WHERE project_id = %s AND supplier_id IS NULL ORDER BY created_at DESC LIMIT 50",
        p,
    )
    n = await (await conn.execute("SELECT count(*)::int AS n FROM schedule.activities WHERE project_id = %s", p)).fetchone()
    return Portal(
        settings=PortalSettings(**(s or {})),
        photos=_photos(shown),
        documents=[Document(**r) for r in docs],
        changes=changes,
        links=[PortalLink(**r) for r in links],
        more_photos=_photos(more),
        more_documents=[DocumentChoice(**r) for r in more_docs],
        more_changes=[ChangeChoice(**r) for r in more_changes] if may["sign"] else [],
        activities=n["n"],
        can_sign_links=may["sign"],
    )


@router.put("/projects/{project_id}/portal", status_code=204, summary="Správa, kontakt a podrobnosť harmonogramu v portáli")
async def save_settings(project_id: UUID, body: SettingsIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute(
        "SELECT portal.save_settings(%s, %s, %s, %s, %s, %s, %s)",
        [project_id, body.message, body.contact_name, body.contact_phone, body.contact_email, body.show_activities, body.version],
    )
    return Response(status_code=204)


@router.post("/projects/{project_id}/portal/photos", status_code=204, summary="Pridať fotky z denníka")
async def add_photos(project_id: UUID, body: PhotosIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT portal.add_photos(%s, %s)", [project_id, body.photo_ids])
    return Response(status_code=204)


@router.post("/projects/{project_id}/portal/documents", status_code=204, summary="Pridať dokument alebo ho nahradiť aktuálnou verziou")
async def add_document(project_id: UUID, body: DocumentIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT portal.add_document(%s, %s)", [project_id, body.document_id])
    return Response(status_code=204)


@router.post("/projects/{project_id}/portal/changes", status_code=204, summary="Dať zmenový list investorovi na podpis")
async def add_change(project_id: UUID, body: ChangeRef, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _guard(conn, project_id)
    await conn.execute("SELECT outbound.check_target('change_order', %s)", [body.change_id])
    co = await _change(conn, body.change_id)
    if co.project_id != project_id:
        raise HTTPException(422, "Zmenový list patrí k inej stavbe.")
    h = await _head(conn, project_id)
    pdf = await run_in_threadpool(build_change_pdf, co, h["org"], h["project"], h["client_name"], h["logo"])
    await conn.execute(
        "SELECT portal.add_change(%s, %s, %s, %s, %s)",
        [project_id, co.id, f"Zmenový list {co.code}: {co.title}"[:200], f"zmenovy-list-{co.code}.pdf", pdf],
    )
    return Response(status_code=204)


@router.delete("/portal-items/{item_id}", status_code=204, summary="Odobrať fotku, dokument alebo zmenový list z portálu")
async def remove_item(item_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT portal.remove_item(%s)", [item_id])
    return Response(status_code=204)


@router.post("/projects/{project_id}/portal/links", response_model=NewLink, status_code=201, summary="Nový odkaz na portál")
async def create_link(project_id: UUID, body: LinkIn, conn: AsyncConnection = Depends(user_db)) -> NewLink:
    row = await (
        await conn.execute("SELECT * FROM portal.create_link(%s, %s, %s, %s)", [project_id, body.label, body.can_sign, body.valid_days])
    ).fetchone()
    return NewLink(id=row["link_id"], token=row["token"])


@router.post("/portal-links/{link_id}/revoke", status_code=204, summary="Zrušiť odkaz")
async def revoke_link(link_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT portal.revoke_link(%s)", [link_id])
    return Response(status_code=204)


# ------------------------------------------------------------ verejný pohľad (bez prihlásenia)
class PublicActivity(BaseModel):
    id: UUID
    name: str
    start_date: date
    end_date: date
    progress_pct: int
    is_milestone: bool
    done: bool


class PublicPhase(BaseModel):
    id: UUID | None
    name: str
    start_date: date
    end_date: date
    progress_pct: int
    activities: list[PublicActivity]


class PublicPhoto(BaseModel):
    id: UUID
    caption: str | None
    taken_on: date


class PublicDoc(BaseModel):
    id: UUID
    title: str
    category: str
    version_no: int
    uploaded_at: datetime
    size_bytes: int


class PublicChange(BaseModel):
    id: UUID
    code: str
    title: str
    total_net: Decimal
    currency: str
    days_extension: int
    response: str | None
    response_name: str | None
    responded_at: datetime | None
    can_respond: bool


class PublicPortal(BaseModel):
    organization: str
    name: str
    address: str | None
    message: str | None
    contact_name: str | None
    contact_phone: str | None
    contact_email: str | None
    can_sign: bool
    expires_at: datetime
    start_date: date | None
    end_date: date | None
    progress_pct: int | None
    phases: list[PublicPhase]
    photos: list[PublicPhoto]
    documents: list[PublicDoc]
    changes: list[PublicChange]


class ChangeAnswer(StrictModel):
    response: Literal["approved", "rejected"]
    name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(None, max_length=1000)
    signature: str | None = Field(None, max_length=700_000, description="Vlastnoručný podpis: PNG v base64")


async def _file(conn: AsyncConnection, token: str, item_id: UUID) -> dict:
    row = await (await conn.execute("SELECT * FROM portal.file(%s, %s)", [token, item_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Súbor v portáli nie je.")
    return row


@router.get("/public/portals/{token}", response_model=PublicPortal, summary="Portál investora cez odkaz")
async def public_portal(token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> PublicPortal:
    row = await (await conn.execute("SELECT portal.view(%s) AS j", [token])).fetchone()
    return PublicPortal(**row["j"])


@router.get("/public/portals/{token}/files/{item_id}", summary="Zmenšená fotka, PDF zmenového listu alebo krátkodobý odkaz na dokument")
async def public_file(
    item_id: UUID, token: str = TOKEN, size: str = Query("full", pattern="^(thumb|full)$"), conn: AsyncConnection = Depends(anon_db)
):
    f = await _file(conn, token, item_id)
    if f["kind"] == "change":
        return Response(
            bytes(f["content"]),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{f["file_name"]}"'},
        )
    storage.ensure_configured()
    if f["kind"] == "document":
        return {"url": storage.presign_download(f["storage_key"], f["file_name"], f["mime_type"])}
    body = await run_in_threadpool(_public_image, f["storage_key"], 480 if size == "thumb" else 1800)
    return Response(body, media_type="image/jpeg")


@router.post("/public/portals/{token}/changes/{item_id}/answer", status_code=204, summary="Investor zmenu podpíše alebo zamietne")
async def answer_change(item_id: UUID, body: ChangeAnswer, token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> Response:
    # Platnosť odkazu sa overí skôr, než sa začne spracúvať obrázok od neprihláseného človeka.
    await _file(conn, token, item_id)
    image = await run_in_threadpool(clean_signature, body.signature) if body.signature and body.response == "approved" else None
    await conn.execute("SELECT portal.answer(%s, %s, %s, %s, %s, %s)", [token, item_id, body.response, body.name, body.note, image])
    return Response(status_code=204)
