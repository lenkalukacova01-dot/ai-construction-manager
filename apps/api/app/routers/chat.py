"""Etapa 21: chat medzi používateľmi – konverzácie 1:1 a skupiny, správy, prílohy, výkres so značkami, prečítanie."""
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from .. import storage
from ..config import get_settings
from ..deps import user_db
from ..schemas import StrictModel
from .workforce import _org_member

router = APIRouter(tags=["Chat"])

MAGIC = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "application/pdf": b"%PDF-"}
MAX_ATTACHMENT = 25 * 1024 * 1024


class Colleague(BaseModel):
    user_id: UUID
    full_name: str


class ConversationItem(BaseModel):
    id: UUID
    kind: str
    title: str
    project_id: UUID | None
    project_number: str | None
    member_count: int
    last_message_at: datetime | None
    last_message: str | None
    last_sender_name: str | None
    unread: int
    muted: bool


class Member(BaseModel):
    user_id: UUID
    name: str
    role: str
    last_read_at: datetime


class ConversationDetail(ConversationItem):
    members: list[Member]
    is_admin: bool


class MarkupRef(BaseModel):
    version_id: UUID
    page: int | None
    project_id: UUID | None
    document_id: UUID | None
    title: str | None
    version_no: int | None
    accessible: bool


class Message(BaseModel):
    id: UUID
    conversation_id: UUID
    sender_id: UUID | None
    sender_name: str | None
    kind: str
    body: str | None
    markup: MarkupRef | None
    attachment_name: str | None
    attachment_mime: str | None
    attachment_size: int | None
    attachment_url: str | None
    pending: bool
    edited_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
    mine: bool


# ------------------------------------------------------------ konverzácie
LIST_SQL = """
SELECT c.id, c.kind, c.project_id, p.project_number, c.last_message_at, me.muted,
  CASE WHEN c.kind = 'group' THEN c.title ELSE coalesce((SELECT core.colleague_name(c.organization_id, o.user_id) FROM chat.members o
       WHERE o.conversation_id = c.id AND o.user_id <> auth.uid() LIMIT 1), 'Konverzácia') END AS title,
  (SELECT count(*) FROM chat.members x WHERE x.conversation_id = c.id AND x.left_at IS NULL) AS member_count,
  (SELECT count(*) FROM chat.messages m WHERE m.conversation_id = c.id AND m.created_at > me.last_read_at AND m.kind = 'text'
     AND m.sender_id IS DISTINCT FROM auth.uid() AND m.deleted_at IS NULL AND m.attachment_status <> 'pending') AS unread,
  lm.body AS last_message, lm.sender_name AS last_sender_name
FROM chat.conversations c
JOIN chat.members me ON me.conversation_id = c.id AND me.user_id = auth.uid() AND me.left_at IS NULL
LEFT JOIN projects.projects p ON p.id = c.project_id
LEFT JOIN LATERAL (
  SELECT CASE WHEN m.deleted_at IS NOT NULL THEN 'Správa bola odstránená' WHEN m.body IS NOT NULL THEN left(m.body, 120)
              WHEN m.markup_version_id IS NOT NULL THEN 'Výkres so značkami' WHEN m.attachment_key IS NOT NULL THEN 'Príloha' END AS body,
         core.colleague_name(m.organization_id, m.sender_id) AS sender_name
  FROM chat.messages m WHERE m.conversation_id = c.id AND m.attachment_status <> 'pending'
  ORDER BY m.created_at DESC LIMIT 1) lm ON true
"""


@router.get("/organizations/{org_id}/chat/colleagues", response_model=list[Colleague], summary="Kolegovia, ktorým môžem písať")
async def colleagues(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Colleague]:
    await _org_member(conn, org_id)
    rows = await (await conn.execute("SELECT * FROM chat.colleagues(%s)", [org_id])).fetchall()
    return [Colleague(**r) for r in rows]


@router.get("/organizations/{org_id}/chat/conversations", response_model=list[ConversationItem], summary="Moje konverzácie")
async def conversations(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[ConversationItem]:
    await _org_member(conn, org_id)
    rows = await (await conn.execute(LIST_SQL + " WHERE c.organization_id = %s ORDER BY coalesce(c.last_message_at, c.created_at) DESC"
                                     " LIMIT 200", [org_id])).fetchall()
    return [ConversationItem(**r) for r in rows]


@router.get("/organizations/{org_id}/chat/unread", summary="Počet neprečítaných správ")
async def unread(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> dict:
    await _org_member(conn, org_id)
    row = await (await conn.execute(
        "SELECT count(*) AS n, count(DISTINCT m.conversation_id) AS conversations FROM chat.messages m"
        " JOIN chat.members me ON me.conversation_id = m.conversation_id AND me.user_id = auth.uid() AND me.left_at IS NULL"
        " WHERE m.organization_id = %s AND m.created_at > me.last_read_at AND m.kind = 'text' AND m.deleted_at IS NULL"
        " AND m.sender_id IS DISTINCT FROM auth.uid() AND m.attachment_status <> 'pending'", [org_id])).fetchone()
    return {"messages": row["n"], "conversations": row["conversations"]}


class DirectIn(StrictModel):
    user_id: UUID


class GroupIn(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    user_ids: list[UUID] = Field(min_length=1, max_length=100)
    project_id: UUID | None = None


@router.post("/organizations/{org_id}/chat/direct", response_model=ConversationDetail, summary="Otvoriť konverzáciu s kolegom")
async def start_direct(org_id: UUID, body: DirectIn, conn: AsyncConnection = Depends(user_db)) -> ConversationDetail:
    row = await (await conn.execute("SELECT chat.start_direct(%s, %s) AS id", [org_id, body.user_id])).fetchone()
    return await _detail(conn, row["id"])


@router.post("/organizations/{org_id}/chat/groups", response_model=ConversationDetail, status_code=201, summary="Nová skupina")
async def create_group(org_id: UUID, body: GroupIn, conn: AsyncConnection = Depends(user_db)) -> ConversationDetail:
    row = await (await conn.execute("SELECT chat.create_group(%s, %s, %s, %s) AS id",
                                    [org_id, body.title, body.user_ids, body.project_id])).fetchone()
    return await _detail(conn, row["id"])


async def _detail(conn: AsyncConnection, conv_id: UUID) -> ConversationDetail:
    r = await (await conn.execute(LIST_SQL + " WHERE c.id = %s", [conv_id])).fetchone()
    if r is None:
        raise HTTPException(404, "Konverzácia neexistuje alebo v nej nie ste.")
    members = await (await conn.execute(
        "SELECT m.user_id, coalesce(core.colleague_name(m.organization_id, m.user_id), 'Bývalý kolega') AS name, m.role, m.last_read_at"
        " FROM chat.members m WHERE m.conversation_id = %s AND m.left_at IS NULL ORDER BY m.joined_at", [conv_id])).fetchall()
    me = await (await conn.execute("SELECT auth.uid() AS id")).fetchone()
    return ConversationDetail(**r, members=[Member(**m) for m in members],
                              is_admin=any(m["user_id"] == me["id"] and m["role"] == "admin" for m in members))


@router.get("/chat/conversations/{conv_id}", response_model=ConversationDetail, summary="Detail konverzácie")
async def detail(conv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ConversationDetail:
    return await _detail(conn, conv_id)


class MembersIn(StrictModel):
    user_ids: list[UUID] = Field(min_length=1, max_length=100)


@router.post("/chat/conversations/{conv_id}/members", response_model=ConversationDetail, summary="Pridať ľudí do skupiny")
async def add_members(conv_id: UUID, body: MembersIn, conn: AsyncConnection = Depends(user_db)) -> ConversationDetail:
    await conn.execute("SELECT chat.add_members(%s, %s)", [conv_id, body.user_ids])
    return await _detail(conn, conv_id)


@router.post("/chat/conversations/{conv_id}/leave", status_code=204, summary="Opustiť konverzáciu")
async def leave(conv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT chat.leave(%s)", [conv_id])
    return Response(status_code=204)


class MuteIn(StrictModel):
    muted: bool


@router.post("/chat/conversations/{conv_id}/mute", status_code=204, summary="Stlmiť e-mailové upozornenia konverzácie")
async def mute(conv_id: UUID, body: MuteIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT chat.set_muted(%s, %s)", [conv_id, body.muted])
    return Response(status_code=204)


@router.post("/chat/conversations/{conv_id}/read", status_code=204, summary="Označiť konverzáciu ako prečítanú")
async def mark_read(conv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT chat.mark_read(%s)", [conv_id])
    return Response(status_code=204)


# ------------------------------------------------------------ správy
MSG_SQL = """
SELECT m.id, m.conversation_id, m.sender_id, core.colleague_name(m.organization_id, m.sender_id) AS sender_name, m.kind, m.body,
       m.markup_version_id, m.markup_page, v.project_id AS mk_project, v.document_id AS mk_document, v.version_no AS mk_version_no,
       d.title AS mk_title, m.attachment_key, m.attachment_name, m.attachment_mime, m.attachment_size, m.attachment_status,
       m.edited_at, m.deleted_at, m.created_at, (m.sender_id = auth.uid()) AS mine
FROM chat.messages m
LEFT JOIN documents.document_versions v ON v.id = m.markup_version_id
LEFT JOIN documents.documents d ON d.id = v.document_id
"""


def _message(r: dict) -> Message:
    markup = None
    if r["markup_version_id"]:
        ok = r["mk_document"] is not None                  # RLS: výkres vidí iba ten, kto má k nemu prístup
        markup = MarkupRef(version_id=r["markup_version_id"], page=r["markup_page"], accessible=ok,
                           project_id=r["mk_project"] if ok else None, document_id=r["mk_document"] if ok else None,
                           title=r["mk_title"] if ok else None, version_no=r["mk_version_no"] if ok else None)
    url = None
    if r["attachment_status"] == "ready" and get_settings().s3_bucket:
        url = storage.presign_view(r["attachment_key"], r["attachment_mime"])
    return Message(id=r["id"], conversation_id=r["conversation_id"], sender_id=r["sender_id"], sender_name=r["sender_name"],
                   kind=r["kind"], body=r["body"], markup=markup, attachment_name=r["attachment_name"],
                   attachment_mime=r["attachment_mime"],
                   attachment_size=r["attachment_size"], attachment_url=url, pending=r["attachment_status"] == "pending",
                   edited_at=r["edited_at"], deleted_at=r["deleted_at"], created_at=r["created_at"], mine=bool(r["mine"]))


async def _require(conn: AsyncConnection, conv_id: UUID) -> None:
    row = await (await conn.execute("SELECT chat.is_member(%s) AS ok", [conv_id])).fetchone()
    if not row["ok"]:
        raise HTTPException(404, "Konverzácia neexistuje alebo v nej nie ste.")


@router.get("/chat/conversations/{conv_id}/messages", response_model=list[Message], summary="Správy (najnovšie, alebo staršie/novšie ako)")
async def messages(conv_id: UUID, before: datetime | None = None, after: datetime | None = None,
                   limit: int = Query(50, ge=1, le=200), conn: AsyncConnection = Depends(user_db)) -> list[Message]:
    await _require(conn, conv_id)
    where, vals = ["m.conversation_id = %s"], [conv_id]
    if before:
        where.append("m.created_at < %s")
        vals.append(before)
    if after:
        where.append("(m.created_at > %s OR m.edited_at > %s OR m.deleted_at > %s)")
        vals += [after, after, after]
    order = "ASC" if after else "DESC"
    rows = await (await conn.execute(MSG_SQL + f" WHERE {' AND '.join(where)} ORDER BY m.created_at {order} LIMIT %s",  # noqa: S608
                                     [*vals, limit])).fetchall()
    out = [_message(r) for r in rows]
    return out if after else out[::-1]


async def _one(conn: AsyncConnection, msg_id: UUID) -> Message:
    r = await (await conn.execute(MSG_SQL + " WHERE m.id = %s", [msg_id])).fetchone()
    if r is None:
        raise HTTPException(404, "Správa neexistuje.")
    return _message(r)


class MessageIn(StrictModel):
    body: str | None = Field(None, max_length=4000)
    markup_version_id: UUID | None = None
    markup_page: int | None = Field(None, ge=1, le=2000)


@router.post("/chat/conversations/{conv_id}/messages", response_model=Message, status_code=201, summary="Poslať správu")
async def send(conv_id: UUID, body: MessageIn, conn: AsyncConnection = Depends(user_db)) -> Message:
    mid = uuid4()
    await conn.execute("SELECT chat.send_message(%s, %s, %s, %s, %s, NULL, NULL, NULL, NULL)",
                       [mid, conv_id, body.body, body.markup_version_id, body.markup_page])
    return await _one(conn, mid)


class AttachmentIn(StrictModel):
    file_name: str = Field(min_length=1, max_length=200)
    mime_type: Literal["image/jpeg", "image/png", "application/pdf"]
    size_bytes: int = Field(ge=1, le=MAX_ATTACHMENT)
    body: str | None = Field(None, max_length=4000)


class AttachmentTicket(BaseModel):
    message_id: UUID
    upload_url: str
    method: str
    headers: dict[str, str]


@router.post("/chat/conversations/{conv_id}/attachments", response_model=AttachmentTicket, status_code=201,
             summary="Začať posielanie prílohy (fotka alebo PDF)")
async def start_attachment(conv_id: UUID, body: AttachmentIn, conn: AsyncConnection = Depends(user_db)) -> AttachmentTicket:
    storage.ensure_configured()
    c = await (await conn.execute("SELECT organization_id FROM chat.conversations WHERE id = %s", [conv_id])).fetchone()
    if c is None:
        raise HTTPException(404, "Konverzácia neexistuje alebo v nej nie ste.")
    mid = uuid4()
    ext = {"image/jpeg": "jpg", "image/png": "png", "application/pdf": "pdf"}[body.mime_type]
    key = f"org/{c['organization_id']}/chat/{conv_id}/{mid}/{uuid4()}.{ext}"
    name = body.file_name.replace("/", "_").replace("\\", "_").strip()
    await conn.execute("SELECT chat.send_message(%s, %s, %s, NULL, NULL, %s, %s, %s, %s)",
                       [mid, conv_id, body.body, key, name, body.mime_type, body.size_bytes])
    t = storage.presign_upload(key, body.mime_type, body.size_bytes)
    return AttachmentTicket(message_id=mid, upload_url=t["url"], method=t["method"], headers=t["headers"])


@router.post("/chat/messages/{msg_id}/attachment/complete", response_model=Message, summary="Dokončiť prílohu (overí súbor)")
async def complete_attachment(msg_id: UUID, conn: AsyncConnection = Depends(user_db)):
    storage.ensure_configured()
    r = await (await conn.execute("SELECT attachment_key, attachment_mime, attachment_size, attachment_status,"
                                  " sender_id = auth.uid() AS mine FROM chat.messages WHERE id = %s", [msg_id])).fetchone()
    if r is None or not r["mine"]:
        raise HTTPException(404, "Správa neexistuje.")
    if r["attachment_status"] != "pending":
        raise HTTPException(409, "Príloha sa práve nenahráva.")
    obj = storage.stat_object(r["attachment_key"])
    if obj is None:
        raise HTTPException(409, "Príloha sa v úložisku zatiaľ nenachádza. Nahrajte ju a skúste to znova.")
    head = storage.read_bytes(r["attachment_key"], 16, first=16)
    if obj["size"] != r["attachment_size"] or not head.startswith(MAGIC[r["attachment_mime"]]):
        await conn.execute("SELECT chat.finish_attachment(%s, false)", [msg_id])
        return JSONResponse(status_code=422, content={"detail": "Nahratý súbor nie je platný JPEG, PNG alebo PDF ohlásenej veľkosti."})
    await conn.execute("SELECT chat.finish_attachment(%s, true)", [msg_id])
    return await _one(conn, msg_id)


class EditIn(StrictModel):
    body: str | None = Field(None, max_length=4000)


@router.patch("/chat/messages/{msg_id}", response_model=Message, summary="Upraviť vlastnú správu")
async def edit(msg_id: UUID, body: EditIn, conn: AsyncConnection = Depends(user_db)) -> Message:
    await conn.execute("SELECT chat.edit_message(%s, %s)", [msg_id, body.body])
    return await _one(conn, msg_id)


@router.delete("/chat/messages/{msg_id}", response_model=Message, summary="Zmazať vlastnú správu")
async def delete(msg_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Message:
    await conn.execute("SELECT chat.delete_message(%s)", [msg_id])
    return await _one(conn, msg_id)
