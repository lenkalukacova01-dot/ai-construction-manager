from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Konfigurácia z premenných prostredia (prefix ACM_). Tajomstvá nikdy nie sú v kóde."""

    model_config = SettingsConfigDict(env_prefix="ACM_", env_file=".env", extra="ignore")

    env: str = "development"
    database_url: str = "postgresql://postgres@localhost:5432/acm_dev"
    db_pool_min: int = 1
    db_pool_max: int = 10

    # Overenie JWT zo Supabase Auth: buď zdieľaný HS256 kľúč (staršie projekty),
    # alebo JWKS URL s asymetrickými kľúčmi (odporúčané).
    supabase_jwt_secret: str | None = None
    supabase_jwks_url: str | None = None
    jwt_audience: str = "authenticated"
    jwt_issuer: str | None = None

    cors_origins: list[str] = ["http://localhost:3000"]
    public_app_url: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
