from fastapi import Request

from app.services.heritages import DEFAULT_LOCALE, LOCALES


def current_locale(request: Request) -> str:
    """ApplicationController#set_locale.

    A supported `?locale=` is remembered in the session; otherwise the
    remembered locale is used, falling back to `en`.
    """
    requested = request.query_params.get("locale")
    if requested in LOCALES:
        request.session["locale"] = requested
    remembered = request.session.get("locale")
    return remembered if remembered in LOCALES else DEFAULT_LOCALE
