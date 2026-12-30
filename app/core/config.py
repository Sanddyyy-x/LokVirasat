from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    direct_database_url: str | None = None
    app_env: str = "development"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    jwt_secret_key: str = "dev-insecure-secret-change-in-production-32chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # Optional Supabase Storage settings (legacy fallback)
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_public_bucket: str = "lokvirasat-public"
    supabase_private_bucket: str = "lokvirasat-private"

    # AskVirasat (server-side only; never expose to frontend)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"

    # Cloudflare R2 (S3-compatible) storage
    r2_endpoint_url: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_public_bucket: str = "lokvirasat-public"
    r2_private_bucket: str = "lokvirasat-private"
    r2_public_base_url: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()