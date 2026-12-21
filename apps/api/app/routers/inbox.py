"""Etapa 24: centrum upozornení v aplikácii (zvonček). Používateľ vidí a mení iba svoje upozornenia (RLS)."""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, model_validator

from ..deps import user_db
from ..schemas import StrictModel

router = APIRouter(tags=["Upozornenia v aplikácii"])


class InboxItem(BaseModel):
    id: UUID
    kind: str
    title: str
    body: str | None
    link_path: str | None
    read_at: datetime | None
    created_at: datetime


class Inbox(BaseModel):
    items: list[InboxItem]
    unread: int


class Unread(BaseModel):
    unread: int


async def _member(conn: AsyncConnection, org_id: UUID) -> None:
    if not (await (await conn.execute("SELECT core.is_member(%s) AS m", [org_id])).fetchone())["m"]:
        raise HTTPException(403, "Nie ste členom tejto firmy.")


async def _unread(conn: AsyncConnection, org_id: UUID) -> int:
    row = await (await conn.execute("SELECT count(*)::int AS n FROM core.inbox WHERE organization_id = %s AND user_id = auth.uid()"
                                    " AND read_at IS NULL", [org_id])).fetchone()
    return row["n"]


@router.get("/organizations/{org_id}/inbox", response_model=Inbox, summary="Moje upozornenia")
async def inbox(org_id: UUID, unread_only: bool = False, limit: int = Query(50, ge=1, le=200), before: datetime | None = None,
                conn: AsyncConnection = Depends(user_db)) -> Inbox:
    await _member(conn, org_id)
    rows = await (await conn.execute(
        "SELECT id, kind, title, body, link_path, read_at, created_at FROM core.inbox WHERE organization_id = %s AND user_id = auth.uid()"
        + (" AND read_at IS NULL" if unread_only else "") + (" AND created_at < %s" if before else "")
        + " ORDER BY created_at DESC LIMIT %s", [org_id, *([before] if before else []), limit])).fetchall()
    return Inbox(items=[InboxItem(**r) for r in rows], unread=await _unread(conn, org_id))


@router.get("/organizations/{org_id}/inbox/unread", response_model=Unread, summary="Počet neprečítaných upozornení")
async def unread(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Unread:
    await _member(conn, org_id)
    return Unread(unread=await _unread(conn, org_id))


class ReadIn(StrictModel):
    ids: list[UUID] = Field(default_factory=list, max_length=200)
    all: bool = False
    unread: bool = False

    @model_validator(mode="after")
    def some(self):
        if not self.all and not self.ids:
            raise ValueError("Zvoľte upozornenia alebo všetky.")
        return self


@router.post("/organizations/{org_id}/inbox/read", response_model=Unread, summary="Označiť ako prečítané (alebo neprečítané)")
async def mark_read(org_id: UUID, body: ReadIn, conn: AsyncConnection = Depends(user_db)) -> Unread:
    await _member(conn, org_id)
    value = "NULL" if body.unread else "now()"
    if body.all:
        await conn.execute(f"UPDATE core.inbox SET read_at = {value} WHERE organization_id = %s AND user_id = auth.uid()"
                           + (" AND read_at IS NULL" if not body.unread else ""), [org_id])
    else:
        await conn.execute(f"UPDATE core.inbox SET read_at = {value} WHERE organization_id = %s AND user_id = auth.uid() AND id = ANY(%s)",
                           [org_id, body.ids])
    return Unread(unread=await _unread(conn, org_id))


@router.delete("/inbox/{item_id}", status_code=204, summary="Odstrániť upozornenie")
async def delete_item(item_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    cur = await conn.execute("DELETE FROM core.inbox WHERE id = %s AND user_id = auth.uid()", [item_id])
    if cur.rowcount == 0:
        raise HTTPException(404, "Upozornenie neexistuje.")
