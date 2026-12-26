"""Etapa 20: značenie vo výkresoch – vykreslenie strán, značky, fotky, prenos do revízie, nedostatok/úloha a zdieľanie."""
import asyncio
import io
import json
import re
from datetime import date, datetime
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Path, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import markup_export, storage
from ..config import get_settings
from ..deps import ANON_DB, USER_DB
from ..schemas import StrictModel
from ..schemas_quality import Severity

router = APIRouter(tags=["Značenie výkresov"])

MAX_DRAWING_BYTES = 80 * 1024 * 1024
MAX_EDGE = 2400
MAGIC = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
Kind = Literal["arrow", "cloud", "rect", "text", "pin", "freehand"]


# ------------------------------------------------------------ vykreslenie strán
def _page_count(data: bytes, mime: str) -> int:
    if mime in MAGIC:
        return 1
    import pypdfium2

    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as e:
        raise HTTPException(422, "Výkres nie je platné PDF.") from e
    try:
        return len(pdf)
    finally:
        pdf.close()


def _render(data: bytes, mime: str, page: int) -> bytes:
    from PIL import Image

    if mime in MAGIC:
        if page != 1:
            raise HTTPException(404, "Obrázok má iba jednu stranu.")
        img = Image.open(io.BytesIO(data))
    else:
        import pypdfium2

        try:
            pdf = pypdfium2.PdfDocument(data)
        except pypdfium2.PdfiumError as e:
            raise HTTPException(422, "Výkres nie je platné PDF.") from e
        try:
            if page > len(pdf):
                raise HTTPException(404, "Strana výkresu neexistuje.")
            p = pdf[page - 1]
            w, h = p.get_size()
            scale = min(4.0, MAX_EDGE / max(w, h, 1))
            img = p.render(scale=scale).to_pil()
        finally:
            pdf.close()
    img = img.convert("RGB")
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _is_drawing(mime: str, name: str) -> bool:
    return mime == "application/pdf" or mime in MAGIC or (mime == "application/octet-stream" and name.lower().endswith(".pdf"))


async def _version(conn: AsyncConnection, version_id: UUID) -> dict:
    v = await (await conn.execute(
        "SELECT v.id, v.organization_id, v.project_id, v.document_id, v.version_no, v.storage_key, v.file_name, v.mime_type,"
        " v.size_bytes, v.status::text AS status, d.title,"
        " core.has_project_permission(v.project_id, 'document.write') AS can_manage,"
        " core.has_project_permission(v.project_id, 'document.share') AS can_share"
        " FROM documents.document_versions v JOIN documents.documents d ON d.id = v.document_id WHERE v.id = %s", [version_id])).fetchone()
    if v is None:
        raise HTTPException(404, "Výkres neexistuje alebo k nemu nemáte prístup.")
    if v["status"] != "ready":
        raise HTTPException(409, "Táto verzia výkresu ešte nie je nahratá.")
    if not _is_drawing(v["mime_type"], v["file_name"]):
        raise HTTPException(422, "Značiť možno iba PDF výkresy a obrázky (JPEG, PNG).")
    if v["size_bytes"] > MAX_DRAWING_BYTES:
        raise HTTPException(422, "Výkres je na zobrazenie príliš veľký (najviac 80 MB).")
    return v


async def _bytes(v: dict) -> bytes:
    storage.ensure_configured()
    return await asyncio.to_thread(storage.read_bytes, v["storage_key"], MAX_DRAWING_BYTES)


def _mime(v: dict) -> str:
    return v["mime_type"] if v["mime_type"] in MAGIC else "application/pdf"


class Pages(BaseModel):
    version_id: UUID
    document_id: UUID
    title: str
    version_no: int
    page_count: int
    can_manage: bool
    can_share: bool


@router.get("/document-versions/{version_id}/pages", response_model=Pages, summary="Počet strán výkresu")
async def pages(version_id: UUID, conn: AsyncConnection = USER_DB) -> Pages:
    v = await _version(conn, version_id)
    n = await asyncio.to_thread(_page_count, await _bytes(v), _mime(v))
    return Pages(version_id=v["id"], document_id=v["document_id"], title=v["title"], version_no=v["version_no"], page_count=n,
                 can_manage=v["can_manage"], can_share=v["can_share"])


def _png(data: bytes) -> Response:
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/document-versions/{version_id}/pages/{page}", summary="Strana výkresu ako obrázok PNG")
async def page_image(version_id: UUID, page: int = Path(..., ge=1, le=2000), conn: AsyncConnection = USER_DB):
    v = await _version(conn, version_id)
    return _png(await asyncio.to_thread(_render, await _bytes(v), _mime(v), page))


# ------------------------------------------------------------ značky
class MarkupIn(StrictModel):
    page: int = Field(1, ge=1, le=2000)
    kind: Kind
    geometry: dict
    color: str = Field("#dc2626", pattern="^#[0-9a-f]{6}$")
    text: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _geo(self):
        self.geometry = clean_geometry(self.kind, self.geometry)
        if self.kind in ("text", "pin") and not (self.text or "").strip() and self.kind == "text":
            raise ValueError("Textová značka musí obsahovať text.")
        if self.text is not None:
            self.text = self.text.strip() or None
        return self


def _coord(v) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ValueError("Súradnice musia byť čísla.")
    f = float(v)
    if not 0 <= f <= 1:
        raise ValueError("Súradnice musia byť v rozsahu 0 až 1.")
    return round(f, 5)


def clean_geometry(kind: str, g: dict) -> dict:
    """Pomerné súradnice (0–1) podľa druhu značky; nič navyše sa neuloží."""
    if kind in ("arrow", "cloud", "rect"):
        out = {k: _coord(g.get(k)) for k in ("x1", "y1", "x2", "y2")}
        if kind != "arrow" and (out["x1"] == out["x2"] or out["y1"] == out["y2"]):
            raise ValueError("Oblasť značky nemôže mať nulovú veľkosť.")
        return out
    if kind in ("text", "pin"):
        out = {"x": _coord(g.get("x")), "y": _coord(g.get("y"))}
        if kind == "text" and g.get("size") is not None:
            size = g.get("size")
            if not isinstance(size, int) or not 8 <= size <= 72:
                raise ValueError("Veľkosť písma musí byť 8 až 72.")
            out["size"] = size
        return out
    pts = g.get("points")
    if not isinstance(pts, list) or not 2 <= len(pts) <= 500:
        raise ValueError("Čiara musí mať 2 až 500 bodov.")
    out_pts = []
    for p in pts:
        if not isinstance(p, list) or len(p) != 2:
            raise ValueError("Bod čiary má tvar [x, y].")
        out_pts.append([_coord(p[0]), _coord(p[1])])
    return {"points": out_pts}


class MarkupUpdate(StrictModel):
    geometry: dict | None = None
    color: str | None = Field(None, pattern="^#[0-9a-f]{6}$")
    text: str | None = Field(None, max_length=2000)
    status: Literal["open", "resolved"] | None = None
    version: int


class Markup(BaseModel):
    id: UUID
    version_id: UUID
    page: int
    kind: str
    geometry: dict
    color: str
    text: str | None
    status: str
    photo_url: str | None
    issue_id: UUID | None
    issue_status: str | None
    task_id: UUID | None
    task_status: str | None
    carried_from: UUID | None
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    version: int
    can_edit: bool


MARKUP_SELECT = """
SELECT m.id, m.version_id, m.page, m.kind, m.geometry, m.color, m.text, m.status, m.photo_key, m.photo_mime, m.photo_status,
       m.issue_id, i.status::text AS issue_status, m.task_id, t.status::text AS task_status, m.carried_from,
       core.colleague_name(m.organization_id, m.created_by) AS created_by_name, m.created_at, m.updated_at, m.version,
       (m.created_by = auth.uid() OR core.has_project_permission(m.project_id, 'document.write')) AS can_edit
FROM documents.markups m
LEFT JOIN quality.issues i ON i.id = m.issue_id
LEFT JOIN tasks.tasks t ON t.id = m.task_id
"""


def _markup(r: dict) -> Markup:
    url = None
    if r["photo_status"] == "ready" and get_settings().s3_bucket:
        url = storage.presign_view(r["photo_key"], r["photo_mime"])
    return Markup(**{k: v for k, v in r.items() if k not in ("photo_key", "photo_mime", "photo_status")}, photo_url=url)


async def _one(conn: AsyncConnection, markup_id: UUID) -> Markup:
    r = await (await conn.execute(MARKUP_SELECT + " WHERE m.id = %s", [markup_id])).fetchone()
    if r is None:
        raise HTTPException(404, "Značka neexistuje alebo k nej nemáte prístup.")
    return _markup(r)


@router.get("/document-versions/{version_id}/markups", response_model=list[Markup], summary="Značky vo verzii výkresu")
async def list_markups(version_id: UUID, conn: AsyncConnection = USER_DB) -> list[Markup]:
    await _version(conn, version_id)
    rows = await (await conn.execute(MARKUP_SELECT + " WHERE m.version_id = %s ORDER BY m.page, m.created_at", [version_id])).fetchall()
    return [_markup(r) for r in rows]


@router.post("/document-versions/{version_id}/markups", response_model=Markup, status_code=201, summary="Nová značka")
async def create_markup(version_id: UUID, body: MarkupIn, conn: AsyncConnection = USER_DB) -> Markup:
    v = await _version(conn, version_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO documents.markups (id, organization_id, project_id, document_id, version_id, page, kind, geometry, color, text)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)",
        [new_id, v["organization_id"], v["project_id"], v["document_id"], version_id, body.page, body.kind, json.dumps(body.geometry),
         body.color, body.text])
    return await _one(conn, new_id)


async def _editable(conn: AsyncConnection, markup_id: UUID) -> dict:
    r = await (await conn.execute("SELECT id, kind, version, organization_id, project_id, document_id, version_id, page, text,"
                                  " issue_id, task_id, photo_status FROM documents.markups WHERE id = %s", [markup_id])).fetchone()
    if r is None:
        raise HTTPException(404, "Značka neexistuje alebo k nej nemáte prístup.")
    return r


@router.patch("/markups/{markup_id}", response_model=Markup, summary="Upraviť značku alebo ju označiť za vyriešenú")
async def update_markup(markup_id: UUID, body: MarkupUpdate, conn: AsyncConnection = USER_DB) -> Markup:
    m = await _editable(conn, markup_id)
    if body.version != m["version"]:
        raise HTTPException(409, "Značku medzitým zmenil niekto iný. Načítajte výkres znova.")
    sets, vals = [], []
    if body.geometry is not None:
        try:
            geo = clean_geometry(m["kind"], body.geometry)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        sets.append("geometry = %s::jsonb")
        vals.append(json.dumps(geo))
    for col in ("color", "status"):
        if getattr(body, col) is not None:
            sets.append(f"{col} = %s")
            vals.append(getattr(body, col))
    if "text" in body.model_fields_set:
        txt = (body.text or "").strip() or None
        if m["kind"] == "text" and not txt:
            raise HTTPException(422, "Textová značka musí obsahovať text.")
        sets.append("text = %s")
        vals.append(txt)
    if not sets:
        return await _one(conn, markup_id)
    cur = await conn.execute(f"UPDATE documents.markups SET {', '.join(sets)} WHERE id = %s AND version = %s",  # noqa: S608
                             [*vals, markup_id, body.version])
    if cur.rowcount != 1:
        raise HTTPException(403, "Upraviť značku môže jej autor alebo ten, kto spravuje dokumentáciu stavby.")
    return await _one(conn, markup_id)


@router.delete("/markups/{markup_id}", status_code=204, summary="Zmazať značku")
async def delete_markup(markup_id: UUID, conn: AsyncConnection = USER_DB) -> Response:
    await _editable(conn, markup_id)
    cur = await conn.execute("DELETE FROM documents.markups WHERE id = %s", [markup_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Zmazať značku môže jej autor alebo ten, kto spravuje dokumentáciu stavby.")
    return Response(status_code=204)


# ------------------------------------------------------------ fotka pri značke
class PhotoStart(StrictModel):
    mime_type: Literal["image/jpeg", "image/png"]
    size_bytes: int = Field(ge=1, le=15 * 1024 * 1024)


class PhotoTicket(BaseModel):
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in: int


@router.post("/markups/{markup_id}/photo", response_model=PhotoTicket, status_code=201, summary="Začať nahrávanie fotky k značke")
async def start_photo(markup_id: UUID, body: PhotoStart, conn: AsyncConnection = USER_DB) -> PhotoTicket:
    storage.ensure_configured()
    m = await _editable(conn, markup_id)
    ext = "jpg" if body.mime_type == "image/jpeg" else "png"
    key = f"org/{m['organization_id']}/projects/{m['project_id']}/markups/{markup_id}/{uuid4()}.{ext}"
    cur = await conn.execute("UPDATE documents.markups SET photo_key = %s, photo_mime = %s, photo_size = %s, photo_status = 'pending'"
                             " WHERE id = %s", [key, body.mime_type, body.size_bytes, markup_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Fotku môže pridať autor značky alebo ten, kto spravuje dokumentáciu stavby.")
    t = storage.presign_upload(key, body.mime_type, body.size_bytes)
    return PhotoTicket(upload_url=t["url"], method=t["method"], headers=t["headers"], expires_in=get_settings().s3_url_ttl_seconds)


@router.post("/markups/{markup_id}/photo/complete", response_model=Markup, summary="Dokončiť nahrávanie fotky (overí súbor)")
async def complete_photo(markup_id: UUID, conn: AsyncConnection = USER_DB):
    storage.ensure_configured()
    r = await (await conn.execute("SELECT photo_key, photo_mime, photo_size, photo_status FROM documents.markups WHERE id = %s",
                                  [markup_id])).fetchone()
    if r is None:
        raise HTTPException(404, "Značka neexistuje alebo k nej nemáte prístup.")
    if r["photo_status"] != "pending":
        raise HTTPException(409, "Žiadna fotka sa práve nenahráva.")
    obj = storage.stat_object(r["photo_key"])
    if obj is None:
        raise HTTPException(409, "Fotka sa v úložisku zatiaľ nenachádza. Nahrajte ju a skúste to znova.")
    head = storage.read_bytes(r["photo_key"], 16, first=16)
    if obj["size"] != r["photo_size"] or not head.startswith(MAGIC[r["photo_mime"]]):
        await conn.execute("UPDATE documents.markups SET photo_key = NULL, photo_mime = NULL, photo_size = NULL, photo_status = 'none'"
                           " WHERE id = %s", [markup_id])
        return JSONResponse(status_code=422, content={"detail": "Nahratý súbor nie je platný obrázok JPEG alebo PNG ohlásenej veľkosti."})
    await conn.execute("UPDATE documents.markups SET photo_status = 'ready' WHERE id = %s", [markup_id])
    return await _one(conn, markup_id)


# ------------------------------------------------------------ prenos do novej revízie
class CarryIn(StrictModel):
    from_version_id: UUID
    include_resolved: bool = False


@router.post("/document-versions/{version_id}/markups/carry", summary="Preniesť značky zo staršej verzie do tejto")
async def carry(version_id: UUID, body: CarryIn, conn: AsyncConnection = USER_DB):
    v = await _version(conn, version_id)
    src = await (await conn.execute("SELECT id, document_id, version_no FROM documents.document_versions WHERE id = %s",
                                    [body.from_version_id])).fetchone()
    if src is None or src["document_id"] != v["document_id"] or src["id"] == version_id:
        raise HTTPException(422, "Značky možno preniesť iba z inej verzie toho istého výkresu.")
    pages_new = await asyncio.to_thread(_page_count, await _bytes(v), _mime(v))
    rows = await (await conn.execute(
        "SELECT m.id, m.page, m.kind, m.geometry, m.color, m.text FROM documents.markups m WHERE m.version_id = %s"
        " AND (%s OR m.status = 'open') AND NOT EXISTS"
        " (SELECT 1 FROM documents.markups x WHERE x.version_id = %s AND x.carried_from = m.id)"
        " ORDER BY m.created_at", [body.from_version_id, body.include_resolved, version_id])).fetchall()
    copied = skipped = 0
    for r in rows:
        if r["page"] > pages_new:
            skipped += 1
            continue
        await conn.execute(
            "INSERT INTO documents.markups (organization_id, project_id, document_id, version_id, page, kind, geometry, color, text,"
            " carried_from) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)",
            [v["organization_id"], v["project_id"], v["document_id"], version_id, r["page"], r["kind"], json.dumps(r["geometry"]),
             r["color"], r["text"], r["id"]])
        copied += 1
    return {"copied": copied, "skipped": skipped, "from_version_no": src["version_no"]}


# ------------------------------------------------------------ nedostatok a úloha zo značky
class IssueFromMarkup(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    category: Literal["quality", "safety"] = "quality"
    severity: Severity = Severity.medium
    responsible_user_id: UUID | None = None
    due_date: date | None = None


class TaskFromMarkup(StrictModel):
    title: str = Field(min_length=3, max_length=200)
    assignee_id: UUID | None = None
    due_date: date | None = None
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


def _where(m: dict, v: dict) -> str:
    return f"Výkres „{v['title']}“, verzia {v['version_no']}, strana {m['page']}"


@router.post("/markups/{markup_id}/issue", response_model=Markup, status_code=201, summary="Zapísať nedostatok zo značky")
async def issue_from_markup(markup_id: UUID, body: IssueFromMarkup, conn: AsyncConnection = USER_DB) -> Markup:
    from ..schemas_quality import IssueIn
    from .quality import create_issue

    m = await _editable(conn, markup_id)
    if m["issue_id"]:
        raise HTTPException(409, "Zo značky už nedostatok vznikol.")
    v = await _version(conn, m["version_id"])
    issue = await create_issue(m["project_id"], IssueIn(
        category=body.category, title=body.title, description=m["text"], location=_where(m, v)[:200], severity=body.severity,
        responsible_user_id=body.responsible_user_id, due_date=body.due_date), conn)
    cur = await conn.execute("UPDATE documents.markups SET issue_id = %s WHERE id = %s", [issue.id, markup_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Prepojiť značku môže jej autor alebo ten, kto spravuje dokumentáciu stavby.")
    return await _one(conn, markup_id)


@router.post("/markups/{markup_id}/task", response_model=Markup, status_code=201, summary="Zadať úlohu zo značky")
async def task_from_markup(markup_id: UUID, body: TaskFromMarkup, conn: AsyncConnection = USER_DB) -> Markup:
    from ..schemas_diary import TaskCreate
    from .diary import create_task

    m = await _editable(conn, markup_id)
    if m["task_id"]:
        raise HTTPException(409, "Zo značky už úloha vznikla.")
    v = await _version(conn, m["version_id"])
    desc = (_where(m, v) + (f"\n\n{m['text']}" if m["text"] else ""))[:4000]
    task = await create_task(m["project_id"], TaskCreate(title=body.title, description=desc, assignee_id=body.assignee_id,
                                                         due_date=body.due_date, priority=body.priority), conn)
    cur = await conn.execute("UPDATE documents.markups SET task_id = %s WHERE id = %s", [task.id, markup_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Prepojiť značku môže jej autor alebo ten, kto spravuje dokumentáciu stavby.")
    return await _one(conn, markup_id)


# ------------------------------------------------------------ zdieľanie
class ShareIn(StrictModel):
    page: int | None = Field(None, ge=1, le=2000)
    label: str = Field(min_length=2, max_length=120)
    valid_days: int = Field(7, ge=1, le=30)
    message: str | None = Field(None, max_length=1000)
    emails: list[str] = Field(default_factory=list, max_length=20)
    user_ids: list[UUID] = Field(default_factory=list, max_length=20)

    @field_validator("emails")
    @classmethod
    def _emails(cls, v: list[str]) -> list[str]:
        import re

        out = []
        for e in v:
            e = e.strip().lower()
            if not e:
                continue
            if len(e) > 254 or not re.fullmatch(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[^@\s<>,;\"]+", e):
                raise ValueError(f"Neplatná e-mailová adresa: {e[:60]}")
            out.append(e)
        return out


class Share(BaseModel):
    id: UUID
    version_id: UUID
    version_no: int
    page: int | None
    label: str
    message: str | None
    recipients: list[str]
    expires_at: datetime
    revoked_at: datetime | None
    access_count: int
    last_accessed_at: datetime | None
    created_at: datetime
    created_by_name: str | None
    active: bool


class ShareCreated(Share):
    token: str
    path: str
    emailed: int
    skipped: int


SHARE_SELECT = """
SELECT s.id, s.version_id, v.version_no, s.page, s.label, s.message, s.recipients, s.expires_at, s.revoked_at, s.access_count,
       s.last_accessed_at, s.created_at, core.colleague_name(s.organization_id, s.created_by) AS created_by_name,
       (s.revoked_at IS NULL AND s.expires_at > now()) AS active
FROM documents.markup_shares s JOIN documents.document_versions v ON v.id = s.version_id
"""


@router.post("/document-versions/{version_id}/markup-shares", response_model=ShareCreated, status_code=201,
             summary="Zdieľať výkres so značkami (odkaz, e-mail, kolegovia)")
async def create_share(version_id: UUID, body: ShareIn, conn: AsyncConnection = USER_DB) -> ShareCreated:
    await _version(conn, version_id)
    row = await (await conn.execute("SELECT * FROM documents.create_markup_share(%s, %s, %s, %s, %s, %s, %s)",
                                    [version_id, body.page, body.label, body.valid_days, body.message, body.emails,
                                     body.user_ids])).fetchone()
    s = await (await conn.execute(SHARE_SELECT + " WHERE s.id = %s", [row["share_id"]])).fetchone()
    return ShareCreated(**s, token=row["token"], path=f"/share/markup/{row['token']}", emailed=row["emailed"], skipped=row["skipped"])


@router.get("/documents/{doc_id}/markup-shares", response_model=list[Share], summary="Zdieľacie odkazy výkresu")
async def list_shares(doc_id: UUID, conn: AsyncConnection = USER_DB) -> list[Share]:
    d = await (await conn.execute("SELECT id FROM documents.documents WHERE id = %s", [doc_id])).fetchone()
    if d is None:
        raise HTTPException(404, "Dokument neexistuje alebo k nemu nemáte prístup.")
    rows = await (await conn.execute(SHARE_SELECT + " WHERE s.document_id = %s ORDER BY s.created_at DESC LIMIT 50", [doc_id])).fetchall()
    return [Share(**r) for r in rows]


@router.post("/markup-shares/{share_id}/revoke", response_model=Share, summary="Zrušiť zdieľací odkaz výkresu")
async def revoke_share(share_id: UUID, conn: AsyncConnection = USER_DB) -> Share:
    await conn.execute("SELECT documents.revoke_markup_share(%s)", [share_id])
    s = await (await conn.execute(SHARE_SELECT + " WHERE s.id = %s", [share_id])).fetchone()
    return Share(**s)


# ------------------------------------------------------------ súbor s nákresom
FORMATS = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}
Format = Literal["pdf", "jpg", "png"]
PAGE = Query(None, ge=1, le=2000)


def _file(data: bytes, mime: str, name: str) -> StreamingResponse:
    """Posiela sa po častiach, veľký výkres by inak prekročil limit jednej odpovede servera."""
    step = 256 * 1024
    return StreamingResponse((data[i:i + step] for i in range(0, len(data), step)), media_type=mime, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


def _export_name(title: str, version_no: int, page: int | None, ext: str) -> str:
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title).strip()[:100] or "Výkres"
    return f"{base} v{version_no}" + (f" strana {page}" if page else "") + f".{ext}"


async def _export(blob: bytes, mime: str, markups: list[dict], fmt: str, page: int | None, resolved: bool, title: str,
                  version_no: int) -> StreamingResponse:
    count = await asyncio.to_thread(_page_count, blob, mime)
    if fmt != "pdf":
        page = page or 1
    data = await asyncio.to_thread(markup_export.export, blob, mime in MAGIC, count, markups, fmt, page, resolved,
                                   f"{title}, verzia {version_no}")
    return _file(data, FORMATS[fmt], _export_name(title, version_no, page if count > 1 else None, fmt))


@router.get("/document-versions/{version_id}/export", summary="Výkres s nákresom ako PDF, JPG alebo PNG; original = súbor bez nákresu")
async def export_drawing(version_id: UUID, format: Format | Literal["original"] = "pdf", page: int | None = PAGE, resolved: bool = True,
                         conn: AsyncConnection = USER_DB) -> StreamingResponse:
    v = await _version(conn, version_id)
    blob = await _bytes(v)
    if format == "original":
        return _file(blob, _mime(v), v["file_name"])
    rows = await (await conn.execute(MARKUP_SELECT + " WHERE m.version_id = %s ORDER BY m.page, m.created_at", [version_id])).fetchall()
    return await _export(blob, _mime(v), rows, format, page, resolved, v["title"], v["version_no"])


# ------------------------------------------------------------ verejný pohľad cez odkaz
TOKEN = Path(..., pattern=r"^[0-9a-f]{64}$")


async def _shared(conn: AsyncConnection, token: str) -> dict:
    row = await (await conn.execute("SELECT sharing.markups(%s)::text AS j", [token])).fetchone()
    return json.loads(row["j"])


@router.get("/public/markup-shares/{token}", summary="Výkres so značkami cez zdieľací odkaz")
async def public_share(token: str = TOKEN, conn: AsyncConnection = ANON_DB):
    data = await _shared(conn, token)
    key, mime = data.pop("storage_key"), data["mime_type"]
    storage.ensure_configured()
    blob = await asyncio.to_thread(storage.read_bytes, key, MAX_DRAWING_BYTES)
    data["page_count"] = await asyncio.to_thread(_page_count, blob, mime if mime in MAGIC else "application/pdf")
    for m in data["markups"]:
        pk = m.pop("photo_key")
        mm = m.pop("photo_mime")
        m["photo_url"] = storage.presign_view(pk, mm) if pk else None
    return data


@router.get("/public/markup-shares/{token}/pages/{page}", summary="Strana zdieľaného výkresu (PNG)")
async def public_page(token: str = TOKEN, page: int = Path(..., ge=1, le=2000), conn: AsyncConnection = ANON_DB):
    data = await _shared(conn, token)
    if data["page"] and page != data["page"]:
        raise HTTPException(404, "Táto strana nie je zdieľaná.")
    storage.ensure_configured()
    blob = await asyncio.to_thread(storage.read_bytes, data["storage_key"], MAX_DRAWING_BYTES)
    mime = data["mime_type"] if data["mime_type"] in MAGIC else "application/pdf"
    return Response(content=await asyncio.to_thread(_render, blob, mime, page), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})


@router.get("/public/markup-shares/{token}/export", summary="Zdieľaný výkres s nákresom ako PDF, JPG alebo PNG")
async def public_export(token: str = TOKEN, format: Format = "pdf", page: int | None = PAGE,
                        conn: AsyncConnection = ANON_DB) -> StreamingResponse:
    data = await _shared(conn, token)
    if data["page"]:
        if page not in (None, data["page"]):
            raise HTTPException(404, "Táto strana nie je zdieľaná.")
        page = data["page"]
    storage.ensure_configured()
    blob = await asyncio.to_thread(storage.read_bytes, data["storage_key"], MAX_DRAWING_BYTES)
    mime = data["mime_type"] if data["mime_type"] in MAGIC else "application/pdf"
    return await _export(blob, mime, data["markups"], format, page, True, data["document"], data["version_no"])
