"""Verejné (neprihlásené) koncové body. Prístup riadi výlučne databázová funkcia podľa tokenu."""
import json
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Path, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from ..deps import anon_db
from ..images import clean_signature
from ..schemas import StrictModel
from .diary import pdf_response

router = APIRouter(tags=["Verejné odkazy"])


@router.get("/public/diary-shares/{token}/pdf", summary="Stavebný denník cez zdieľací odkaz (PDF)")
async def shared_diary_pdf(token: str = Path(..., pattern=r"^[0-9a-f]{64}$"),
                           conn: AsyncConnection = Depends(anon_db)):
    row = await (await conn.execute("SELECT diary.shared_export(%s)::text AS j", [token])).fetchone()
    data = json.loads(row["j"])
    stub = "stavebny-dennik-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in data["project"]["project_number"])
    return await pdf_response(data, stub)


# ------------------------------------------------------------ faktúra a objednávka poslaná odkazom
TOKEN = Path(..., pattern=r"^[0-9a-f]{64}$")


class PublicDocument(BaseModel):
    type: str
    title: str
    file_name: str
    organization: str
    expires_at: datetime
    cancelled: bool
    delivery_date: date | None
    can_respond: bool
    response: str | None
    response_date: date | None
    responded_at: datetime | None
    response_name: str | None


class DeliveryReply(StrictModel):
    delivery_date: date
    name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(None, max_length=1000)


class Answer(StrictModel):
    response: Literal["approved", "rejected", "done", "other_date"]
    due: date | None = None  # termín odstránenia pri nedostatku
    name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(None, max_length=1000)
    signature: str | None = Field(None, max_length=700_000, description="Vlastnoručný podpis: PNG v base64")


@router.get("/public/documents/{token}", response_model=PublicDocument, summary="Údaje o dokumente zo zdieľacieho odkazu")
async def shared_document(token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> PublicDocument:
    row = await (await conn.execute("SELECT outbound.open_document(%s) AS j", [token])).fetchone()
    return PublicDocument(**row["j"])


@router.get("/public/documents/{token}/pdf", summary="PDF zo zdieľacieho odkazu", response_class=Response)
async def shared_document_pdf(token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> Response:
    row = await (await conn.execute("SELECT * FROM outbound.document_file(%s)", [token])).fetchone()
    return Response(bytes(row["content"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{row["file_name"]}"'})


@router.post("/public/documents/{token}/respond", response_model=PublicDocument, summary="Dodávateľ potvrdí termín objednávky")
async def respond_document(body: DeliveryReply, token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> PublicDocument:
    row = await (await conn.execute("SELECT outbound.respond(%s, %s, %s, %s) AS j",
                                    [token, body.delivery_date, body.name, body.note])).fetchone()
    return PublicDocument(**row["j"])


@router.post("/public/documents/{token}/answer", response_model=PublicDocument,
             summary="Schválenie zmenového listu alebo odpoveď na nedostatok")
async def answer_document(body: Answer, token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> PublicDocument:
    # Platnosť odkazu sa overí skôr, než sa začne spracúvať obrázok od neprihláseného človeka.
    await conn.execute("SELECT outbound.open_document(%s)", [token])
    image = await run_in_threadpool(clean_signature, body.signature) if body.signature and body.response == "approved" else None
    row = await (await conn.execute("SELECT outbound.answer(%s, %s, %s, %s, %s, %s) AS j",
                                    [token, body.response, body.due, body.name, body.note, image])).fetchone()
    return PublicDocument(**row["j"])
