"""Etapa 31: push notifikácie (Web Push). Odber zariadenia, šifrovanie obsahu, odoslanie po zmene aj cronom,
odstránenie neplatného odberu (410), ochrana pred ľubovoľnými adresami (SSRF), RLS a vypnutie v nastaveniach."""
import base64
import json
import os

import http_ece
import httpx
import psycopg
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app import push
from app.config import get_settings

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, register

pytestmark = pytest.mark.asyncio
SECRET = "cron-test-secret-1234567890"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Device:
    """Simulované zariadenie prehliadača: vlastný kľúč P-256 a auth, aby sa dal overiť zašifrovaný obsah."""

    def __init__(self, n: int, host: str = "fcm.googleapis.com"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.endpoint = f"https://{host}/fcm/send/test-{n}-{b64(os.urandom(6))}"

    def sub(self, label="Telefón"):
        pub = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        return {"endpoint": self.endpoint, "keys": {"p256dh": b64(pub), "auth": b64(self.auth)}, "device_label": label}

    def decrypt(self, body: bytes) -> dict:
        return json.loads(http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"))


def _sql(query: str, params: list):
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        cur = c.execute(query, params)
        return cur.fetchall() if cur.description else None


@pytest.fixture
def vapid(monkeypatch):
    pub, priv = push.generate_keys()
    s = get_settings()
    monkeypatch.setattr(s, "vapid_public_key", pub)
    monkeypatch.setattr(s, "vapid_private_key", priv)
    monkeypatch.setattr(s, "vapid_subject", "mailto:test@example.com")
    monkeypatch.setattr(s, "cron_secret", SECRET)
    sent: list[httpx.Request] = []
    status = {"code": 201}

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(status["code"])

    monkeypatch.setattr(push, "_transport", httpx.MockTransport(handler))
    return {"public": pub, "sent": sent, "status": status}


def _notify(oid, user_id, title, key):
    _sql("INSERT INTO core.inbox (organization_id, user_id, kind, title, body, link_path, dedup_key)"
         " VALUES (%s, %s, 'chat', %s, 'Text správy', '/chat', %s)", [oid, user_id, title, key])


async def test_push_subscribe_send_and_cleanup(client, vapid):
    u = Actor(unique_email("push-u"))
    oid = (await register(client, u, 8901301))["id"]
    other = Actor(unique_email("push-o"))

    cfg = (await client.get(f"{API}/push/config", headers=u.headers)).json()
    assert cfg == {"enabled": True, "public_key": vapid["public"]}
    assert (await client.get(f"{API}/push/config")).status_code == 401

    # Ľubovoľná adresa (SSRF) sa odmietne v API aj v databáze.
    bad = Device(1).sub()
    bad["endpoint"] = "https://169.254.169.254/latest/meta-data"
    assert (await client.post(f"{API}/me/push-subscriptions", headers=u.headers, json=bad)).status_code == 422
    with pytest.raises(psycopg.errors.CheckViolation):
        _sql("INSERT INTO core.push_subscriptions (user_id, endpoint, p256dh, auth_secret) VALUES (%s, %s, %s, %s)",
             [u.id, "http://localhost:5432/x", "a" * 87, "b" * 22])

    phone, laptop = Device(2), Device(3, "updates.push.services.mozilla.com")
    r = await client.post(f"{API}/me/push-subscriptions", headers=u.headers, json=phone.sub())
    assert r.status_code == 201, r.text
    phone_id = r.json()["id"]
    assert "p256dh" not in r.text and "auth" not in r.json()
    assert (await client.post(f"{API}/me/push-subscriptions", headers=u.headers, json=laptop.sub("Notebook"))).status_code == 201

    # RLS: iný používateľ nevidí ani nezmaže cudzie zariadenie; kľúče nečíta ani vlastník (práva na stĺpce).
    assert (await client.get(f"{API}/me/push-subscriptions", headers=other.headers)).json() == []
    assert (await client.delete(f"{API}/me/push-subscriptions/{phone_id}", headers=other.headers)).status_code == 404
    assert len((await client.get(f"{API}/me/push-subscriptions", headers=u.headers)).json()) == 2

    # Skúšobná notifikácia ide na obe zariadenia, zašifrovaná a podpísaná VAPID.
    r = await client.post(f"{API}/me/push-subscriptions/test", headers=u.headers)
    assert r.status_code == 202 and r.json() == {"devices": 2}
    assert all(d["last_success_at"] for d in (await client.get(f"{API}/me/push-subscriptions", headers=u.headers)).json())
    assert (await client.post(f"{API}/me/push-subscriptions/test", headers=u.headers)).status_code == 429   # najviac raz za 30 s
    req = next(x for x in vapid["sent"] if str(x.url) == phone.endpoint)
    assert req.headers["content-encoding"] == "aes128gcm" and req.headers["authorization"].startswith("vapid t=")
    assert phone.decrypt(req.content)["title"] == "Skúšobná notifikácia"
    vapid["sent"].clear()

    # Nové upozornenie v aplikácii -> fronta push -> odoslanie hneď po ďalšej zmene (middleware).
    _notify(oid, u.id, "Nová správa od Jána", f"t-{phone_id}-1")
    assert _sql("SELECT count(*) FROM core.push_outbox WHERE user_id = %s", [u.id])[0][0] == 1
    r = await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=u.headers,
                         json={"email_chat": True, "push_enabled": True})
    assert r.status_code == 200 and r.json()["push_enabled"] is True
    assert len(vapid["sent"]) == 2
    msg = laptop.decrypt(next(x for x in vapid["sent"] if str(x.url) == laptop.endpoint).content)
    assert msg == {"title": "Nová správa od Jána", "body": "Text správy", "url": "/chat", "tag": "chat"}
    assert _sql("SELECT count(*) FROM core.push_outbox WHERE user_id = %s", [u.id])[0][0] == 0

    # Zariadenie, ktoré push služba označí 410 (odhlásené), sa zmaže; cron vráti počty.
    vapid["sent"].clear()
    vapid["status"]["code"] = 410
    _notify(oid, u.id, "Schválenie objednávky", f"t-{phone_id}-2")
    r = await client.get(f"{API}/internal/notifications/run", headers={"Authorization": f"Bearer {SECRET}"})
    assert r.status_code in (200, 503)   # bez SMTP vráti 503 až po odoslaní push
    assert len(vapid["sent"]) == 2
    assert (await client.get(f"{API}/me/push-subscriptions", headers=u.headers)).json() == []
    assert _sql("SELECT count(*) FROM core.push_outbox WHERE user_id = %s", [u.id])[0][0] == 0


async def test_push_disabled_and_errors(client, vapid):
    u = Actor(unique_email("push-off"))
    oid = (await register(client, u, 8901302))["id"]
    d = Device(4)
    assert (await client.post(f"{API}/me/push-subscriptions", headers=u.headers, json=d.sub())).status_code == 201

    # Vypnuté v nastaveniach -> do fronty sa nič nezaradí.
    r = await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=u.headers, json={"push_enabled": False})
    assert r.json()["push_enabled"] is False
    _notify(oid, u.id, "Nič", "off-1")
    assert _sql("SELECT count(*) FROM core.push_outbox WHERE user_id = %s", [u.id])[0][0] == 0

    # Chyba služby (500) -> správa ostane vo fronte na ďalší pokus, odpoveď používateľovi sa nepokazí.
    await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=u.headers, json={"push_enabled": True})
    vapid["status"]["code"] = 500
    _notify(oid, u.id, "Pokus", "off-2")
    r = await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=u.headers, json={"push_enabled": True})
    assert r.status_code == 200
    row = _sql("SELECT status, attempts FROM core.push_outbox WHERE user_id = %s", [u.id])
    assert row == [("pending", 1)]

    # Odobratie podľa adresy (pri vypnutí v prehliadači) a frontu nevidí bežný používateľ.
    assert (await client.post(f"{API}/me/push-subscriptions/remove", headers=u.headers,
                              json={"endpoint": d.endpoint})).status_code == 204
    assert (await client.get(f"{API}/me/push-subscriptions", headers=u.headers)).json() == []
    assert (await client.post(f"{API}/me/push-subscriptions/test", headers=u.headers)).status_code == 409


async def test_push_not_configured(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "vapid_private_key", "")
    u = Actor(unique_email("push-nc"))
    await register(client, u, 8901303)
    assert (await client.get(f"{API}/push/config", headers=u.headers)).json() == {"enabled": False, "public_key": None}
    assert (await client.post(f"{API}/me/push-subscriptions", headers=u.headers, json=Device(5).sub())).status_code == 503
