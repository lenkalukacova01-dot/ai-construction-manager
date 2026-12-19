from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Konfigurácia z premenných prostredia (prefix ACM_). Tajomstvá nikdy nie sú v kóde."""

    model_config = SettingsConfigDict(env_prefix="ACM_", env_file=".env", extra="ignore")

    env: str = "development"
    database_url: str = "postgresql://postgres@localhost:5432/acm_dev"
    db_pool_min: int = 1
    db_pool_max: int = 10
    db_disable_prepare: bool = False

    # Overenie JWT zo Supabase Auth: buď zdieľaný HS256 kľúč (staršie projekty),
    # alebo JWKS URL s asymetrickými kľúčmi (odporúčané).
    supabase_jwt_secret: str | None = None
    supabase_jwks_url: str | None = None
    jwt_audience: str = "authenticated"
    jwt_issuer: str | None = None

    cors_origins: list[str] = ["http://localhost:3000"]
    public_app_url: str = "http://localhost:3000"

    # Úložisko dokumentov: ľubovoľné S3-kompatibilné (AWS S3, Supabase Storage cez S3 protokol, MinIO).
    # Bez nastavenia sú endpointy dokumentov nedostupné (503), nič sa neukladá inde.
    s3_bucket: str | None = None
    s3_region: str = "eu-central-1"
    s3_endpoint_url: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_force_path_style: bool = False
    s3_url_ttl_seconds: int = 300
    document_max_bytes: int = 100 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
