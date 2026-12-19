from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import Settings, get_settings

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    email: str | None
    claims: dict


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def decode_token(token: str, settings: Settings) -> dict:
    options = {"require": ["sub", "exp", "aud"]}
    common = {"audience": settings.jwt_audience, "options": options, "leeway": 10}
    if settings.jwt_issuer:
        common["issuer"] = settings.jwt_issuer
    if settings.supabase_jwks_url:
        key = _jwks_client(settings.supabase_jwks_url).get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256", "ES256"], **common)
    if settings.supabase_jwt_secret:
        return jwt.decode(token, settings.supabase_jwt_secret, algorithms=["HS256"], **common)
    raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Overovanie prihlásenia nie je nakonfigurované.")


def current_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Prihláste sa, prosím.",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = decode_token(creds.credentials, settings)
        user_id = UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Prihlásenie je neplatné alebo vypršalo. Prihláste sa znova.",
                            headers={"WWW-Authenticate": "Bearer"}) from None
    if claims.get("role") not in (None, "authenticated"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tento typ prístupu nie je povolený.")
    return Principal(user_id=user_id, email=claims.get("email"), claims=claims)
