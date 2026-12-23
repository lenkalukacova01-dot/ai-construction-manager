"""Etapa 30: kontrola nasadenia po presune na iný server – bez kľúča sa nespustí, tajné hodnoty nevracia."""
import pytest

from app import ocr
from app.config import get_settings

pytestmark = pytest.mark.asyncio
SECRET = "ready-test-secret-1234567890"


async def test_readiness(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "cron_secret", SECRET)
    assert (await client.get("/api/health")).json() == {"status": "ok"}
    assert (await client.get("/api/health/ready")).status_code == 401
    r = await client.get("/api/health/ready", headers={"Authorization": f"Bearer {SECRET}"})
    assert r.status_code == 200, r.text
    body = r.json()
    checks = {c["name"]: c for c in body["checks"]}
    assert checks["databáza"]["ok"] and checks["verzia schémy"]["ok"] and "20261219004300" in checks["verzia schémy"]["message"]
    assert checks["úložisko dokumentov (S3)"]["ok"]
    assert checks["OCR na serveri (Tesseract)"]["ok"] is ocr.tesseract_available()
    assert checks["prevod DWG"]["required"] is False and checks["e-mail (SMTP)"]["required"] is False
    assert body["ready"] is all(c["ok"] for c in body["checks"] if c["required"])
    text = r.text
    for secret in (get_settings().supabase_jwt_secret, get_settings().s3_secret_access_key, SECRET):
        if secret:
            assert secret not in text                                              # žiadne tajné hodnoty
    # Chýbajúce úložisko = nepripravené, so zrozumiteľnou správou.
    monkeypatch.setattr(get_settings(), "s3_bucket", None)
    body = (await client.get("/api/health/ready", headers={"Authorization": f"Bearer {SECRET}"})).json()
    assert body["ready"] is False and not {c["name"]: c for c in body["checks"]}["úložisko dokumentov (S3)"]["ok"]
