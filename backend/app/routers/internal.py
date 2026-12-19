"""Internal API used by the Vue frontend: /api/v1/world_heritages."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.locale import current_locale
from app.responses import JSON_MEDIA_TYPE, RailsJSONResponse, not_found
from app.services import heritages
from app.services.index_cache import index_cache

router = APIRouter(prefix="/api/v1/world_heritages", tags=["internal"])


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    candidates = [c.strip() for c in if_none_match.split(",")]
    return "*" in candidates or any(c.removeprefix("W/") == etag for c in candidates)


def _accepts_gzip(request: Request) -> bool:
    return "gzip" in request.headers.get("accept-encoding", "").lower()


@router.get("", summary="List world heritages for the map (localised)")
async def index(
    request: Request,
    locale: str = Depends(current_locale),
    db: AsyncSession = Depends(get_db),
) -> Response:
    version, entry = await index_cache.get(db, locale)
    if entry is None:
        entry = await index_cache.build(db, locale, version)

    headers = {"ETag": entry.etag, "Cache-Control": "private, no-cache", "Vary": "Accept-Encoding"}
    if _etag_matches(request.headers.get("if-none-match"), entry.etag):
        return Response(status_code=304, headers=headers)
    if _accepts_gzip(request):
        return Response(entry.gzipped, media_type=JSON_MEDIA_TYPE, headers={**headers, "Content-Encoding": "gzip"})
    return Response(entry.body, media_type=JSON_MEDIA_TYPE, headers=headers)


@router.get("/{id}", summary="Show one world heritage (all columns)")
async def show(id: str, _: str = Depends(current_locale), db: AsyncSession = Depends(get_db)) -> Response:
    heritage = await heritages.get_heritage(db, id)
    if heritage is None:
        return not_found()
    return RailsJSONResponse(heritages.heritage_to_dict(heritage))
