from fastapi import FastAPI
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.ratelimit import RateLimitMiddleware
from app.routers import internal, public


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="World Heritage API", version="1.0.0")

    # Added inner -> outer: session, then rate limiting, then gzip.
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="lax")
    app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit, enabled=settings.rate_limit_enabled)
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    app.include_router(internal.router)
    app.include_router(public.router)
    return app


app = create_app()
