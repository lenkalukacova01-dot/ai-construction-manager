"""Etapa 31: push notifikácie na zariadenia (Web Push, zadarmo). Každý používateľ spravuje iba svoje zariadenia (RLS).

Súkromné kľúče odberu (p256dh, auth) sa po uložení nedajú prečítať cez API ani cez databázové práva používateľa –
číta ich iba serverová úloha, ktorá správy šifruje."""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, field_validator

from .. import push
from ..config import get_settings
from ..deps import user_db
from ..schemas import StrictModel

router = APIRouter(tags=["Push notifikácie"])


class PushConfig(BaseModel):
    enabled: bool
    public_key: str | None


class PushKeys(StrictModel):
    p256dh: str = Field(pattern=r"^[A-Za-z0-9_-]{80,100}$")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{16,32}$")


class PushSubscriptionIn(StrictModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys
    device_label: str | None = Field(None, max_length=120)

    @field_validator("endpoint")
    @classmethod
    def _known_service(cls, v: str) -> str:
        if not push.endpoint_ok(v):
            raise ValueError("Adresa odberu nepatrí podporovanej push službe prehliadača.")
        return v


class PushDevice(BaseModel):
    id: UUID
    device_label: str | None
    created_at: datetime
    last_success_at: datetime | None
    failures: int


class TestResult(BaseModel):
    devices: int


@router.get("/push/config", response_model=PushConfig, summary="Verejný kľúč pre push notifikácie")
async def config(conn: AsyncConnection = Depends(user_db)) -> PushConfig:
    ok = push.configured()
    return PushConfig(enabled=ok, public_key=get_settings().vapid_public_key if ok else None)


@router.get("/me/push-subscriptions", response_model=list[PushDevice], summary="Moje zariadenia s push notifikáciami")
async def list_devices(conn: AsyncConnection = Depends(user_db)) -> list[PushDevice]:
    rows = await (await conn.execute(
        "SELECT id, device_label, created_at, last_success_at, failures FROM core.push_subscriptions"
        " WHERE user_id = auth.uid() ORDER BY created_at DESC")).fetchall()
    return [PushDevice(**r) for r in rows]


@router.post("/me/push-subscriptions", response_model=PushDevice, status_code=201, summary="Zapnúť push na tomto zariadení")
async def subscribe(body: PushSubscriptionIn, conn: AsyncConnection = Depends(user_db)) -> PushDevice:
    if not push.configured():
        raise HTTPException(503, "Push notifikácie nie sú na serveri nastavené (chýbajú kľúče ACM_VAPID_*).")
    sid = (await (await conn.execute("SELECT core.save_push_subscription(%s, %s, %s, %s) AS id",
                                     [body.endpoint, body.keys.p256dh, body.keys.auth, body.device_label])).fetchone())["id"]
    row = await (await conn.execute("SELECT id, device_label, created_at, last_success_at, failures FROM core.push_subscriptions"
                                    " WHERE id = %s", [sid])).fetchone()
    return PushDevice(**row)


class Unsubscribe(StrictModel):
    endpoint: str = Field(max_length=1000)


@router.post("/me/push-subscriptions/remove", status_code=204, summary="Vypnúť push na tomto zariadení (podľa adresy odberu)")
async def unsubscribe_endpoint(body: Unsubscribe, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("DELETE FROM core.push_subscriptions WHERE endpoint = %s AND user_id = auth.uid()", [body.endpoint])


@router.delete("/me/push-subscriptions/{sub_id}", status_code=204, summary="Odobrať zariadenie")
async def remove_device(sub_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    cur = await conn.execute("DELETE FROM core.push_subscriptions WHERE id = %s AND user_id = auth.uid()", [sub_id])
    if cur.rowcount == 0:
        raise HTTPException(404, "Zariadenie sa nenašlo.")


@router.post("/me/push-subscriptions/test", response_model=TestResult, status_code=202,
             summary="Poslať skúšobnú notifikáciu na moje zariadenia")
async def test_push(conn: AsyncConnection = Depends(user_db)) -> TestResult:
    """Zaradí skúšobnú správu; odošle ju hneď po potvrdení transakcie spoločný odosielač (middleware)."""
    if not push.configured():
        raise HTTPException(503, "Push notifikácie nie sú na serveri nastavené (chýbajú kľúče ACM_VAPID_*).")
    devices = (await (await conn.execute("SELECT core.queue_test_push() AS n")).fetchone())["n"]
    return TestResult(devices=devices)
