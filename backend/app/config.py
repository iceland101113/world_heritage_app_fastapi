from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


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
    # Static files served at / (favicon, robots.txt, ...) and the Vite build
    # output in <public_dir>/vite (`yarn build`).
    public_dir: Path = REPO_ROOT / "public"
    # Set during development (e.g. http://localhost:3036) to load JS/CSS from
    # the Vite dev server instead of the built manifest.
    vite_dev_server_url: str | None = None


def async_database_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
