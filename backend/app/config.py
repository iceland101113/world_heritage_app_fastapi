from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Same database the Rails app uses. Accepts postgres://, postgresql:// or
    # postgresql+asyncpg:// (Fly and Heroku style URLs are converted).
    database_url: str = "postgresql+asyncpg://localhost/world_heritage_development"
    # Secret used to sign the session cookie that remembers the locale.
    session_secret: str = "dev-only-insecure-session-secret"
    # rack-attack equivalent: 1000 requests per IP per 5 minutes.
    rate_limit: str = "1000/5 minutes"
    rate_limit_enabled: bool = True
    # Server-side cache of GET /api/v1/world_heritages (off only for benchmarks).
    index_cache_enabled: bool = True


def async_database_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
