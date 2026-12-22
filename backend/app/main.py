from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.ratelimit import RateLimitMiddleware
from app.routers import internal, pages, public
from app.vite import ViteAssets

TEMPLATES_DIR = Path(__file__).parent / "templates"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="World Heritage API", version="1.0.0")

    # Added inner -> outer: session, then rate limiting, then gzip.
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="lax")
    app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit, enabled=settings.rate_limit_enabled)
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    app.include_router(internal.router)
    app.include_router(public.router)
    app.include_router(pages.router)

    app.state.templates = Jinja2Templates(directory=TEMPLATES_DIR)
    app.state.vite = ViteAssets(settings.public_dir, settings.vite_dev_server_url)
    # public/: favicon, robots.txt, error pages and the Vite build (/vite/...).
    # Mounted last so it only answers paths no route matched.
    app.mount("/", StaticFiles(directory=settings.public_dir, check_dir=False), name="public")
    return app


app = create_app()
