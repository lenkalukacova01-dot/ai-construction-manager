"""E-mailové upozornenia: nastavenia používateľa a plánovaná úloha, ktorá odošle frontu.

Frontu plnia triggre v databáze (žiadosti o neprítomnosť, objednávky) a funkcia pre končiace doklady.
Príjemcovia sa určujú rovnakými funkciami oprávnení ako v aplikácii."""
import hmac
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from psycopg import AsyncConnection

from .. import mailer, push
from ..config import get_settings
from ..db import service_transaction
from ..deps import user_db
from ..schemas import StrictModel
from .panel import delete_expired_photos
from .workforce import _org_member

router = APIRouter(tags=["Upozornenia"])


class NotificationPrefs(StrictModel):
    email_leave: bool = True
    email_hr_expiry: bool = True
    email_purchase: bool = True
    email_quality: bool = True
    email_chat: bool = True
    email_tasks: bool = True
    email_finance: bool = True
    email_sites: bool = True
    daily_digest: bool = True
    push_enabled: bool = True


class RunResult(StrictModel):
    queued_expiry: int
    sent: int
    failed: int
    push_sent: int = 0
    push_failed: int = 0


@router.get("/organizations/{org_id}/notification-prefs", response_model=NotificationPrefs, summary="Moje e-mailové upozornenia")
async def get_prefs(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> NotificationPrefs:
    await _org_member(conn, org_id)
    row = await (await conn.execute(
        "SELECT email_leave, email_hr_expiry, email_purchase, email_quality, email_chat,"
        " email_tasks, email_finance, email_sites, daily_digest, push_enabled FROM core.notification_prefs"
        " WHERE organization_id = %s AND user_id = auth.uid()", [org_id])).fetchone()
    return NotificationPrefs(**row) if row else NotificationPrefs()


@router.put("/organizations/{org_id}/notification-prefs", response_model=NotificationPrefs, summary="Zmeniť moje upozornenia")
async def put_prefs(org_id: UUID, body: NotificationPrefs, conn: AsyncConnection = Depends(user_db)) -> NotificationPrefs:
    await _org_member(conn, org_id)
    await conn.execute(
        "INSERT INTO core.notification_prefs (organization_id, user_id, email_leave, email_hr_expiry, email_purchase,"
        " email_quality, email_chat, email_tasks, email_finance, email_sites, daily_digest, push_enabled)"
        " VALUES (%s, auth.uid(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (organization_id, user_id) DO UPDATE SET"
        " email_leave = EXCLUDED.email_leave, email_hr_expiry = EXCLUDED.email_hr_expiry,"
        " email_purchase = EXCLUDED.email_purchase, email_quality = EXCLUDED.email_quality, email_chat = EXCLUDED.email_chat,"
        " email_tasks = EXCLUDED.email_tasks, email_finance = EXCLUDED.email_finance, email_sites = EXCLUDED.email_sites,"
        " daily_digest = EXCLUDED.daily_digest, push_enabled = EXCLUDED.push_enabled, updated_at = now()",
        [org_id, body.email_leave, body.email_hr_expiry, body.email_purchase, body.email_quality, body.email_chat,
         body.email_tasks, body.email_finance, body.email_sites, body.daily_digest, body.push_enabled])
    return await get_prefs(org_id, conn)


def _check_secret(authorization: str | None) -> None:
    secret = get_settings().cron_secret
    if not secret:
        raise HTTPException(503, "Plánovaná úloha nie je nastavená (chýba ACM_CRON_SECRET).")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), secret.encode()):
        raise HTTPException(401, "Neplatný kľúč plánovanej úlohy.")


async def run_notifications(batch: int = 100) -> RunResult:
    """Zaradí pripomenutia končiacich dokladov (aj do aplikácie), upratá staré upozornenia a odošle čakajúce e-maily."""
    async with service_transaction() as conn:
        queued = (await (await conn.execute("SELECT workforce.queue_expiry_emails() AS n")).fetchone())["n"]
        await conn.execute("SELECT fleet.run_daily()")       # servis, výpadky GPS, lehoty uchovávania polôh
        await conn.execute("SELECT stock.run_daily()")       # minimálne zásoby, zmeškané inventúry, nepotvrdené výdaje
        await conn.execute("SELECT passport.run_daily()")    # pas budovy: revízie a končiace záruky
        await conn.execute("SELECT attendance.run_daily()")  # dochádzkový panel: smeny bez odchodu
        await conn.execute("SELECT outbound.run_daily()")   # termíny úloh, faktúry, denník, hodiny
        await conn.execute("SELECT outbound.run_alerts()")  # dodávky, nedostatky, harmonogram, rozpočet, dlho čakajúce schválenia
        await conn.execute("SELECT outbound.make_digest()")   # vždy posledné: spojí dnešné e-maily do jedného
        await conn.execute("SELECT core.run_retention()")   # lehoty uchovávania (GDPR) vrátane starých upozornení
    await delete_expired_photos()        # fotografie z tabletov po lehote uchovávania
    push_sent, push_failed = await push.deliver_pending(500)   # push nezávisí od e-mailu
    if not mailer.configured():
        raise HTTPException(503, "Odosielanie e-mailov nie je nastavené (ACM_SMTP_HOST, ACM_SMTP_FROM, ACM_SMTP_PASSWORD)."
            " E-maily čakajú vo fronte.")
    sent, failed = await mailer.deliver_pending(batch)
    return RunResult(queued_expiry=queued, sent=sent, failed=failed, push_sent=push_sent, push_failed=push_failed)


@router.get("/internal/notifications/run", response_model=RunResult, summary="Plánovaná úloha: odoslať upozornenia (cron)")
@router.post("/internal/notifications/run", response_model=RunResult, include_in_schema=False)
async def run(authorization: str | None = Header(None)) -> RunResult:
    _check_secret(authorization)
    return await run_notifications()
