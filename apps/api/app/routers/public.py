"""Verejné (neprihlásené) koncové body. Prístup riadi výlučne databázová funkcia podľa tokenu."""
import json

from fastapi import APIRouter, Depends, Path
from psycopg import AsyncConnection

from ..deps import anon_db
from .diary import pdf_response

router = APIRouter(tags=["Verejné odkazy"])


@router.get("/public/diary-shares/{token}/pdf", summary="Stavebný denník cez zdieľací odkaz (PDF)")
async def shared_diary_pdf(token: str = Path(..., pattern=r"^[0-9a-f]{64}$"),
                           conn: AsyncConnection = Depends(anon_db)):
    row = await (await conn.execute("SELECT diary.shared_export(%s)::text AS j", [token])).fetchone()
    data = json.loads(row["j"])
    stub = "stavebny-dennik-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in data["project"]["project_number"])
    return await pdf_response(data, stub)
