"""Testy bežia proti skutočnému PostgreSQL: každé spustenie vytvorí čistú databázu,
aplikuje lokálnu náhradu Supabase objektov a všetky migrácie."""
import os
import time
import uuid
from pathlib import Path

import jwt
import psycopg
import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[3]
ADMIN_DSN = os.environ.get("ACM_TEST_ADMIN_DSN", "postgresql://postgres@localhost:5432/postgres")
TEST_DB = f"acm_test_{uuid.uuid4().hex[:8]}"
TEST_DSN = ADMIN_DSN.rsplit("/", 1)[0] + "/" + TEST_DB
JWT_SECRET = "test-secret-not-for-production-0123456789abcdef"

os.environ["ACM_DATABASE_URL"] = TEST_DSN
os.environ["ACM_SUPABASE_JWT_SECRET"] = JWT_SECRET
os.environ.pop("ACM_SUPABASE_JWKS_URL", None)
# Úložisko dokumentov v testoch emuluje moto (žiadne sieťové volania).
os.environ.update({"ACM_S3_BUCKET": "acm-test", "ACM_S3_REGION": "eu-central-1", "ACM_S3_ACCESS_KEY_ID": "test",
                   "ACM_S3_SECRET_ACCESS_KEY": "test"})
os.environ.pop("ACM_S3_ENDPOINT_URL", None)


def _apply_sql(dsn: str, path: Path) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{TEST_DB}"')
    _apply_sql(TEST_DSN, ROOT / "supabase/tests/00_local_supabase_stub.sql")
    for f in sorted((ROOT / "supabase/migrations").glob("*.sql")):
        _apply_sql(TEST_DSN, f)
    yield TEST_DSN
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')


def make_user(email: str, name: str = "") -> uuid.UUID:
    """Vytvorí účet v auth.users (ako by to urobil Supabase Auth)."""
    with psycopg.connect(TEST_DSN, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO auth.users (email, email_confirmed_at, raw_user_meta_data) VALUES (%s, now(), %s) RETURNING id",
            (email, psycopg.types.json.Jsonb({"full_name": name})),
        ).fetchone()
    return row[0]


def token_for(user_id: uuid.UUID, email: str, **extra) -> str:
    now = int(time.time())
    claims = {"sub": str(user_id), "email": email, "aud": "authenticated", "role": "authenticated",
              "iat": now, "exp": now + 600, **extra}
    return jwt.encode(claims, JWT_SECRET, algorithm="HS256")


class Actor:
    def __init__(self, email: str, name: str = ""):
        self.email = email
        self.id = make_user(email, name)
        self.headers = {"Authorization": f"Bearer {token_for(self.id, email)}"}


def ico(seed: int) -> str:
    """Vygeneruje IČO s platnou kontrolnou číslicou."""
    base = f"{seed:07d}"[-7:]
    total = sum(int(d) * w for d, w in zip(base, range(8, 1, -1), strict=True))
    r = total % 11
    check = 1 if r == 0 else 0 if r == 1 else 11 - r
    return base + str(check)


@pytest.fixture(scope="session", autouse=True)
def s3():
    import boto3
    from moto import mock_aws

    with mock_aws():
        boto3.client("s3", region_name="eu-central-1").create_bucket(
            Bucket="acm-test", CreateBucketConfiguration={"LocationConstraint": "eu-central-1"})
        yield boto3.client("s3", region_name="eu-central-1")


@pytest.fixture(scope="session")
async def client(database):
    from app.db import close_pool
    from app.main import create_app

    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await close_pool()


def signature_png(size=(600, 240), strokes=True, background=(0, 0, 0, 0)) -> str:
    """Nakreslený podpis ako z kresliacej plochy vo webe (PNG v base64)."""
    import base64
    import io

    from PIL import Image, ImageDraw

    im = Image.new("RGBA", size, background)
    if strokes:
        d = ImageDraw.Draw(im)
        d.line([(60, 180), (120, 50), (180, 190), (240, 80), (320, 170), (420, 90), (540, 130)], fill=(15, 35, 95, 255), width=6)
    out = io.BytesIO()
    im.save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6]}@example.sk"
