from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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
            url = "postgresql+asyncpg://" + url[len(prefix) :]
            break
    # libpq's `sslmode` (Fly Postgres URLs end in `?sslmode=disable`) is not an
    # asyncpg connect() argument; asyncpg takes the same values as `ssl`.
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    if any(key == "sslmode" for key, _ in query):
        query = [("ssl" if key == "sslmode" else key, value) for key, value in query]
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
