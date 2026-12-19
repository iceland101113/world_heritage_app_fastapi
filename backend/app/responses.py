from typing import Any

from fastapi.responses import Response

from app.rails_compat import dumps

JSON_MEDIA_TYPE = "application/json; charset=utf-8"


class RailsJSONResponse(Response):
    """JSON response serialised the way Rails' `render json:` does."""

    media_type = JSON_MEDIA_TYPE

    def render(self, content: Any) -> bytes:
        return dumps(content)


def not_found() -> RailsJSONResponse:
    return RailsJSONResponse({"error": "Not Found"}, status_code=404)
