"""Dochádzkový panel na tablete. Tablet nemá používateľa ani JWT: preukazuje sa vlastným tokenom a databáza mu cez funkcie
attendance.panel_* dovolí iba dochádzku. Chybný PIN je bežná odpoveď (nie výnimka), aby sa počet pokusov vždy uložil."""

import asyncio
import base64
import hashlib
import json
import re
import secrets
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from psycopg.types.json import Jsonb

from .. import storage
from ..db import service_transaction
from ..images import clean_panel_photo
from ..schemas_panel import PairIn, PairOut, PanelActionIn, PanelEventIn, PanelLogoIn, PanelMyIn, PanelPhotoIn, StateIn

router = APIRouter(tags=["Dochádzkový panel – tablet"])

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # bez znakov, ktoré sa na papieri pletú


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def code_hash(code: str) -> str:
    return digest("pair:" + re.sub(r"[^A-Z0-9]", "", code.upper()))


def _token(authorization: str | None) -> str:
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not re.fullmatch(r"acmp_[A-Za-z0-9_-]{43}", token):
        raise HTTPException(401, "Tablet nie je spárovaný. Požiadajte vedúceho o párovací kód.")
    return digest(token)


async def _call(sql: str, params: list) -> Any:
    async with service_transaction() as conn:
        return (await (await conn.execute(sql, params)).fetchone())["r"]


def _decrypt_pin(private_pem: str, pin_enc: str, event_id: UUID) -> str | None:
    """PIN zadaný bez signálu. Je viazaný na číslo záznamu, takže sa nedá použiť pri inom."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        key = serialization.load_pem_private_key(private_pem.encode(), None)
        raw = key.decrypt(base64.b64decode(pin_enc, validate=True), padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None))
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("event_id") != str(event_id) or not re.fullmatch(r"\d{4,6}", str(data.get("pin"))):
        return None
    return str(data["pin"])


@router.post("/panel/pair", response_model=PairOut, summary="Spárovať tablet jednorazovým kódom")
async def pair(body: PairIn) -> PairOut:
    token = "acmp_" + secrets.token_urlsafe(32)
    await _call("SELECT attendance.panel_pair(%s, %s) AS r", [code_hash(body.code), digest(token)])
    return PairOut(token=token)


@router.post("/panel/state", summary="Stavba, zoznam pracovníkov a nastavenie tabletu")
async def state(body: StateIn, authorization: str | None = Header(None)) -> dict:
    return await _call("SELECT attendance.panel_state(%s, %s) AS r", [_token(authorization), body.pending])


@router.post("/panel/logo", summary="Logo firmy; obrázok iba vtedy, keď ho tablet ešte nemá")
async def logo(body: PanelLogoIn, authorization: str | None = Header(None)) -> dict:
    return await _call("SELECT attendance.panel_logo(%s, %s) AS r", [_token(authorization), body.known])


@router.post("/panel/events", summary="Príchod, odchod, prestávka alebo presun")
async def event(body: PanelEventIn, authorization: str | None = Header(None)) -> dict:
    token = _token(authorization)
    data = body.model_dump(mode="json", exclude_none=True, exclude={"pin_enc"})
    if body.offline:
        data.pop("pin", None)
        if body.pin_enc:
            key = await _call("SELECT attendance.panel_key(%s) AS r", [token])
            pin = await asyncio.to_thread(_decrypt_pin, key, body.pin_enc, body.id) if key else None
            if pin:
                data["pin"] = pin
    return await _call("SELECT attendance.panel_event(%s, %s) AS r", [token, Jsonb(data)])


@router.post("/panel/photos", status_code=204, summary="Fotografia k zapísanej udalosti")
async def photo(body: PanelPhotoIn, authorization: str | None = Header(None)) -> None:
    token = _token(authorization)
    key = await _call("SELECT attendance.panel_photo_key(%s, %s) AS r", [token, body.event_id])
    if key is None:  # už je uložená alebo sa neočakáva
        return
    image = await asyncio.to_thread(clean_panel_photo, body.image)
    await asyncio.to_thread(storage.put_bytes, key, image, "image/jpeg")
    await _call("SELECT attendance.panel_photo_done(%s, %s, %s)::text AS r", [token, body.event_id, len(image)])


@router.post("/panel/my", summary="Moja dochádzka a žiadosti (po zadaní PIN)")
async def my(body: PanelMyIn, authorization: str | None = Header(None)) -> dict:
    return await _call(
        "SELECT attendance.panel_my(%s, %s, %s, %s::date) AS r",
        [_token(authorization), body.employee_id, body.pin, body.month + "-01" if body.month else None],
    )


@router.post("/panel/actions", summary="Žiadosť o voľno alebo preloženie, jej stiahnutie, doplnenie a zmena PIN")
async def action(body: PanelActionIn, authorization: str | None = Header(None)) -> dict:
    data = body.model_dump(mode="json", exclude_none=True, exclude={"pin", "employee_id"})
    return await _call(
        "SELECT attendance.panel_action(%s, %s, %s, %s) AS r", [_token(authorization), body.employee_id, body.pin, Jsonb(data)]
    )


async def delete_files(rows: list[dict]) -> list[UUID]:
    """Zmaže súbory fotografií z úložiska, najviac 10 naraz. Vráti udalosti, ktorých súbor už v úložisku nie je."""
    limit = asyncio.Semaphore(10)

    async def one(row: dict) -> bool:
        async with limit:
            return await asyncio.to_thread(storage.delete_object, row["storage_key"])

    ok = await asyncio.gather(*(one(r) for r in rows))
    return [r["event_id"] for r, gone in zip(rows, ok, strict=True) if gone]


async def delete_expired_photos(limit: int = 500) -> int:
    """Zmaže fotografie po lehote uchovávania. Zlyhané zmazanie sa zopakuje pri ďalšom spustení."""
    async with service_transaction() as conn:
        rows = await (await conn.execute("SELECT * FROM attendance.expired_photos(%s)", [limit])).fetchall()
    done = await delete_files(rows)
    if done:
        async with service_transaction() as conn:
            await conn.execute("SELECT attendance.photos_deleted(%s)", [done])
    return len(done)
