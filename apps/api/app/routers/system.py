"""Kontrola nasadenia: čo je na serveri nastavené a funkčné (databáza, verzia schémy, úložisko, e-mail, OCR, DWG, AI).

Používa sa po nasadení alebo presune na iný server (Vercel → Oracle Cloud, Supabase → vlastná databáza …).
Vyžaduje kľúč plánovaných úloh; nevracia žiadne tajné hodnoty, iba áno/nie a zrozumiteľné správy."""
import asyncio

from fastapi import APIRouter, Header
from pydantic import BaseModel

from .. import ai_providers, drawing, mailer, ocr, push, storage
from ..config import get_settings
from ..db import service_transaction
from .notifications import _check_secret

router = APIRouter(tags=["Systém"])

EXPECTED_SCHEMA = "20261219004000"     # posledná migrácia, ktorú tento kód potrebuje


class Check(BaseModel):
    name: str
    ok: bool
    required: bool
    message: str


class Readiness(BaseModel):
    ready: bool
    environment: str
    checks: list[Check]


async def _db() -> list[Check]:
    try:
        async with service_transaction() as conn:
            await conn.execute("SELECT 1")
    except Exception as e:  # noqa: BLE001 – kontrola musí vrátiť výsledok aj pri chybe
        return [Check(name="databáza", ok=False, required=True, message=f"nepodarilo sa pripojiť ({type(e).__name__})"),
                Check(name="verzia schémy", ok=False, required=True, message="neznáma")]
    try:
        async with service_transaction() as conn:
            row = await (await conn.execute("SELECT max(version) AS v FROM core.schema_version")).fetchone()
        v = row["v"] if row else None
    except Exception:  # noqa: BLE001
        v = None
    return [Check(name="databáza", ok=True, required=True, message="pripojenie funguje"),
            Check(name="verzia schémy", ok=v is not None and v >= EXPECTED_SCHEMA, required=True,
                  message=f"{v or 'chýba – použite všetky migrácie'} (potrebná {EXPECTED_SCHEMA})")]


def _storage() -> Check:
    try:
        storage.ensure_configured()
        storage._client().head_bucket(Bucket=storage._bucket())
        return Check(name="úložisko dokumentov (S3)", ok=True, required=True, message="vedro je dostupné")
    except Exception as e:  # noqa: BLE001
        detail = getattr(e, "detail", None) or type(e).__name__
        return Check(name="úložisko dokumentov (S3)", ok=False, required=True, message=str(detail)[:200])


@router.get("/api/health/ready", response_model=Readiness, summary="Kontrola nasadenia (vyžaduje kľúč plánovaných úloh)")
async def ready(authorization: str | None = Header(None)) -> Readiness:
    _check_secret(authorization)
    s = get_settings()
    checks = await _db()
    checks.append(await asyncio.to_thread(_storage))
    auth_ok = bool(s.supabase_jwks_url or s.supabase_jwt_secret)
    checks.append(Check(name="overenie prihlásenia (JWT)", ok=auth_ok, required=True,
                        message="JWKS" if s.supabase_jwks_url else "zdieľaný kľúč" if s.supabase_jwt_secret else
                        "nastavte ACM_SUPABASE_JWKS_URL alebo ACM_SUPABASE_JWT_SECRET"))
    checks.append(Check(name="adresa aplikácie", ok=s.public_app_url.startswith("https://") or s.env != "production",
                        required=True, message=s.public_app_url))
    checks.append(Check(name="e-mail (SMTP)", ok=mailer.configured(), required=False,
                        message="nastavené" if mailer.configured() else "nenastavené – upozornenia čakajú vo fronte"))
    checks.append(Check(name="push notifikácie (VAPID)", ok=push.configured(), required=False,
                        message="nastavené" if push.configured() else "nenastavené – upozornenia iba v aplikácii a e-mailom"))
    tess = await asyncio.to_thread(ocr.tesseract_available)
    checks.append(Check(name="OCR na serveri (Tesseract)", ok=tess, required=False,
                        message=f"jazyky {s.ocr_languages}" if tess else "nenainštalovaný – skeny iba cez AI s obrázkami"))
    conv = drawing.converter()
    checks.append(Check(name="prevod DWG", ok=conv is not None, required=False,
                        message="nastavený" if conv else "nenastavený – z DWG sa číta iba verzia"))
    ai = [p.label for c, p in ai_providers.PROVIDERS.items() if c != "mock" and ai_providers.is_configured(c)]
    checks.append(Check(name="AI poskytovatelia", ok=bool(ai), required=False,
                        message=", ".join(ai) if ai else "žiadny kľúč – AI beží v skúšobnom režime"))
    return Readiness(ready=all(c.ok for c in checks if c.required), environment=s.env, checks=checks)
