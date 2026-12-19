"""Public API: /public/api/v1/heritages (rate limited, backwards compatible)."""

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.locale import current_locale
from app.responses import RailsJSONResponse, not_found
from app.services import heritages

router = APIRouter(prefix="/public/api/v1/heritages", tags=["public"])

# Parameters are read as strings and cast the way Rails does, so malformed
# values behave like they did on Rails instead of returning 422.


@router.get("", summary="List heritages (paginated, filterable)")
async def index(
    page: str | None = Query(None, description="page number (default 1)"),
    per_page: str | None = Query(None, description="results per page (default 25, max 100)"),
    category: str | None = Query(None, description="Cultural, Natural or Mixed"),
    date_inscribed: str | None = Query(None, description="year inscribed"),
    states_name_en: str | None = Query(None, description="country name in English"),
    region_en: str | None = Query(None, description="region name in English"),
    _: str = Depends(current_locale),
    db: AsyncSession = Depends(get_db),
) -> Response:
    filters = heritages.HeritageFilters(
        category=category,
        date_inscribed=date_inscribed,
        states_name_en=states_name_en,
        region_en=region_en,
    )
    result = await heritages.paginate(db, filters, page=page, per_page=per_page)
    return RailsJSONResponse(
        {
            "total_pages": result.total_pages,
            "current_page": result.current_page,
            "data": [heritages.heritage_to_dict(h) for h in result.items],
        }
    )


@router.get("/{id}", summary="Show one heritage")
async def show(id: str, _: str = Depends(current_locale), db: AsyncSession = Depends(get_db)) -> Response:
    heritage = await heritages.get_heritage(db, id)
    if heritage is None:
        return not_found()
    return RailsJSONResponse(heritages.heritage_to_dict(heritage))
