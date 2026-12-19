from collections.abc import AsyncIterator

from fastapi import Depends, Request
from psycopg import AsyncConnection

from .auth import Principal, current_principal
from .db import RequestMeta, anon_transaction, user_transaction


async def user_db(request: Request, principal: Principal = Depends(current_principal)) -> AsyncIterator[AsyncConnection]:
    meta = RequestMeta(
        request_id=getattr(request.state, "request_id", ""),
        client_ip=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", ""),
    )
    async with user_transaction(principal.claims, meta) as conn:
        yield conn


async def anon_db(request: Request) -> AsyncIterator[AsyncConnection]:
    meta = RequestMeta(
        request_id=getattr(request.state, "request_id", ""),
        client_ip=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", ""),
    )
    async with anon_transaction(meta) as conn:
        yield conn
