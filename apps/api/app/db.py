import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .config import get_settings

_pool: AsyncConnectionPool | None = None


async def open_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        s = get_settings()
        _pool = AsyncConnectionPool(
            s.database_url, min_size=s.db_pool_min, max_size=s.db_pool_max, open=False,
            # Pri Supabase pooleri v transakčnom režime (port 6543) treba vypnúť pripravené príkazy.
            kwargs={"row_factory": dict_row, "autocommit": False,
                    **({"prepare_threshold": None} if s.db_disable_prepare else {})},
        )
        await _pool.open(wait=True)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@dataclass(frozen=True)
class RequestMeta:
    request_id: str = ""
    client_ip: str = ""
    user_agent: str = ""


@asynccontextmanager
async def user_transaction(claims: dict, meta: RequestMeta) -> AsyncIterator[AsyncConnection]:
    """Transakcia v mene prihláseného používateľa.

    Pripojenie sa prepne na rolu `authenticated` a nastaví JWT nároky, takže
    všetky dotazy podliehajú Row Level Security rovnako ako v Supabase.
    """
    pool = await open_pool()
    async with pool.connection() as conn:
        async with conn.transaction():
            await conn.execute("SET LOCAL ROLE authenticated")
            await conn.execute(
                "SELECT set_config('request.jwt.claims', %s, true), set_config('app.request_id', %s, true),"
                " set_config('app.client_ip', %s, true), set_config('app.user_agent', %s, true)",
                (json.dumps(claims), meta.request_id, meta.client_ip, meta.user_agent[:500]),
            )
            yield conn


@asynccontextmanager
async def anon_transaction(meta: RequestMeta) -> AsyncIterator[AsyncConnection]:
    """Transakcia bez prihlásenia (rola `anon`), napr. pre zdieľací odkaz. Vidí iba to, čo dovolia funkcie pre anon."""
    pool = await open_pool()
    async with pool.connection() as conn:
        async with conn.transaction():
            await conn.execute("SET LOCAL ROLE anon")
            await conn.execute(
                "SELECT set_config('request.jwt.claims', '{}', true), set_config('app.request_id', %s, true),"
                " set_config('app.client_ip', %s, true), set_config('app.user_agent', %s, true)",
                (meta.request_id, meta.client_ip, meta.user_agent[:500]),
            )
            yield conn


@asynccontextmanager
async def service_transaction() -> AsyncIterator[AsyncConnection]:
    """Transakcia pre plánované úlohy (rola `service_role`). Smie iba to, na čo má rola výslovne udelené EXECUTE."""
    pool = await open_pool()
    async with pool.connection() as conn:
        async with conn.transaction():
            await conn.execute("SET LOCAL ROLE service_role")
            await conn.execute("SELECT set_config('request.jwt.claims', '{}', true)")
            yield conn
