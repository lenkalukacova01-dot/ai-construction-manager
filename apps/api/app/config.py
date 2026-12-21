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
    hr_file_max_bytes: int = 25 * 1024 * 1024

    # E-mailové upozornenia cez SMTP (napr. Brevo, Mailgun, SES, Microsoft 365). Bez nastavenia zostávajú
    # e-maily vo fronte (stav "pending") a úloha vráti 503 – nič sa neodošle inou cestou.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None          # napr. "Stavby s.r.o. <noreply@firma.sk>"
    smtp_security: str = "starttls"      # starttls | ssl | none (none iba pre lokálny testovací server)
    smtp_timeout_seconds: int = 20
    # Tajný kľúč pre plánovanú úlohu (Vercel Cron posiela "Authorization: Bearer <CRON_SECRET>").
    cron_secret: str | None = None

    # AI poskytovatelia: kľúče iba tu (premenné prostredia), nikdy v databáze ani v kóde. Ktorý poskytovateľ
    # a model sa použije, si vyberá správca firmy v Nastavenia → AI; bez kľúča je poskytovateľ nedostupný.
    ai_openai_api_key: str | None = None
    ai_mistral_api_key: str | None = None
    ai_gemini_api_key: str | None = None
    ai_groq_api_key: str | None = None
    ai_openrouter_api_key: str | None = None
    ai_ollama_url: str | None = None       # napr. http://localhost:11434/v1 (lokálny model, údaje neopustia server)
    ai_timeout_seconds: int = 60
    ai_max_output_tokens: int = 1200

    # OCR naskenovaných PDF a obrázkov. Tesseract beží na serveri (údaje neopustia server); ak nie je
    # nainštalovaný (napr. Vercel), použije sa AI model s podporou obrázkov podľa Nastavenia → AI.
    ocr_tesseract_cmd: str = "tesseract"
    ocr_languages: str = "slk+ces+eng"
    ocr_max_pages: int = 40                # strán na jeden dokument pri OCR na serveri
    ocr_ai_max_pages: int = 10             # strán na jeden dokument pri OCR cez AI (každá strana = platená požiadavka)
    ocr_page_timeout_seconds: int = 120
    # Prevod DWG → DXF: cesta k programu dwg2dxf (LibreDWG, GPL – spúšťa sa ako samostatný program)
    # alebo ODAFileConverter (bezplatný od Open Design Alliance). Bez neho sa z DWG prečíta iba verzia.
    dwg_converter: str | None = None
    dwg_timeout_seconds: int = 120

    # Push notifikácie (Web Push, zadarmo). Kľúče: uv run python -m app.push. Súkromný kľúč iba v prostredí servera.
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str | None = None       # mailto:spravca@firma.sk alebo https://adresa-aplikacie


@lru_cache
def get_settings() -> Settings:
    return Settings()
