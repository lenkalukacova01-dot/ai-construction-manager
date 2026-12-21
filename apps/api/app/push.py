"""Push notifikácie podľa štandardu Web Push (RFC 8030/8291/8292) – zadarmo, bez platenej služby tretej strany.

Server podpíše požiadavku kľúčom VAPID (ACM_VAPID_PRIVATE_KEY) a obsah zašifruje pre konkrétne zariadenie,
takže push služba prehliadača (Google, Mozilla, Apple, Microsoft) obsah neprečíta. Kľúče sa vytvoria príkazom:

    uv run python -m app.push

Adresy odberov sú obmedzené na známe push služby (core.push_endpoint_ok v databáze aj tu), aby sa server nedal
zneužiť na volanie ľubovoľných adries."""
import asyncio
import json
import re
import time
from urllib.parse import urlsplit

import httpx

from .config import get_settings

ENDPOINT = re.compile(
    r"^https://(fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|"
    r"[a-z0-9.-]+\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9.-]+\.push\.apple\.com|"
    r"[a-z0-9.-]+\.notify\.windows\.com)/[A-Za-z0-9_:/.~%=+-]+$")
TTL = 24 * 3600

# V testoch sa sem dosadí httpx.MockTransport; v prevádzke None (skutočná sieť).
_transport: httpx.AsyncBaseTransport | None = None


def endpoint_ok(url: str) -> bool:
    return len(url) <= 1000 and bool(ENDPOINT.match(url))


def configured() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key and s.vapid_subject)


def _vapid():
    from py_vapid import Vapid02

    return Vapid02.from_string(private_key=get_settings().vapid_private_key)


def vapid_headers(endpoint: str) -> dict[str, str]:
    p = urlsplit(endpoint)
    claims = {"aud": f"{p.scheme}://{p.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": get_settings().vapid_subject}
    return _vapid().sign(claims)


def encrypt(sub: dict, payload: bytes) -> bytes:
    from pywebpush import WebPusher

    return WebPusher({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}).encode(
        payload, content_encoding="aes128gcm")["body"]


def payload(title: str, body: str | None, link: str | None, tag: str | None) -> bytes:
    return json.dumps({"title": title[:120], "body": (body or "")[:180], "url": link or "/notifications", "tag": tag or "acm"},
                      ensure_ascii=False).encode()


async def send(client: httpx.AsyncClient, sub: dict, data: bytes) -> str:
    """Vráti 'ok', 'gone' (odber už neplatí – zmazať) alebo 'error'."""
    if not endpoint_ok(sub["endpoint"]):
        return "gone"
    try:
        body = await asyncio.to_thread(encrypt, sub, data)
        headers = {"TTL": str(TTL), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                   "Urgency": "normal", **vapid_headers(sub["endpoint"])}
        r = await client.post(sub["endpoint"], content=body, headers=headers)
    except (httpx.HTTPError, ValueError):
        return "error"
    if r.status_code in (200, 201, 202):
        return "ok"
    if r.status_code in (404, 410):
        return "gone"
    return "error"


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10, transport=_transport, follow_redirects=False)


async def deliver_pending(limit: int = 50) -> tuple[int, int]:
    """Odošle čakajúce push správy. Vráti (počet odoslaných správ, počet neúspešných)."""
    if not configured():
        return 0, 0
    from .db import service_transaction

    async with service_transaction() as conn:
        rows = await (await conn.execute("SELECT * FROM core.claim_push(%s)", [limit])).fetchall()
    if not rows:
        return 0, 0
    sent = failed = 0
    async with client() as c:
        for r in rows:
            data = payload(r["title"], r["body"], r["link_path"], r["kind"])
            subs = r["subscriptions"] or []
            results = await asyncio.gather(*(send(c, s, data) for s in subs))
            ok = [s["id"] for s, res in zip(subs, results, strict=True) if res == "ok"]
            gone = [s["id"] for s, res in zip(subs, results, strict=True) if res == "gone"]
            err = any(res == "error" for res in results) and not ok
            async with service_transaction() as conn:
                await conn.execute("SELECT core.finish_push(%s, %s::uuid[], %s::uuid[], %s)", [r["id"], ok, gone, err])
            sent += bool(ok)
            failed += err
    return sent, failed


def generate_keys() -> tuple[str, str]:
    """Nový pár kľúčov VAPID (base64url): verejný pre prehliadač, súkromný iba do premennej prostredia servera."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid02

    v = Vapid02()
    v.generate_keys()
    raw_priv = v.private_key.private_numbers().private_value.to_bytes(32, "big")
    raw_pub = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return b64(raw_pub), b64(raw_priv)


if __name__ == "__main__":
    pub, priv = generate_keys()
    print("Nastavte na serveri (nikdy nedávajte do repozitára):")
    print(f"ACM_VAPID_PUBLIC_KEY={pub}")
    print(f"ACM_VAPID_PRIVATE_KEY={priv}")
    print("ACM_VAPID_SUBJECT=mailto:spravca@vasa-firma.sk")
