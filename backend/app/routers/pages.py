"""HTML pages (HomeController / ApiDocsController and the application layout).

Each page is the navbar plus `<div id="app" data-railsData=...>`, which the
Vue entrypoint mounts on. The attribute name is kept from the Rails version
so the entrypoints did not need to change.
"""

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.locale import current_locale

router = APIRouter(include_in_schema=False)

# Where the data comes from; CC BY-SA requires naming the source, the licence and that we changed it.
DATASET_URL = "https://data.unesco.org/explore/dataset/whc001/"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
FOOTER_TEXT = {
    "en": {
        "source": "Data source:",
        "dataset": "UNESCO World Heritage List",
        "license": "licensed under",
        "changes": "Adapted by this site, including the Traditional Chinese texts. Not endorsed by UNESCO.",
    },
    "fr": {
        "source": "Source des données :",
        "dataset": "Liste du patrimoine mondial de l’UNESCO",
        "license": "sous licence",
        "changes": "Adaptées par ce site, dont les textes en chinois traditionnel. Sans approbation de l’UNESCO.",
    },
    "zh-TW": {
        "source": "資料來源：",
        "dataset": "聯合國教科文組織《世界遺產名錄》",
        "license": "授權條款",
        "changes": "本站曾改作資料內容，包括繁體中文譯文；不代表 UNESCO 認可。",
    },
}

# config/locales/*.yml in the Rails app (navbar only).
NAVBAR_TEXT = {
    "en": {"home": "Home", "api_document": "API Document"},
    "fr": {"home": "Home", "api_document": "API Document"},
    "zh-TW": {"home": "首頁", "api_document": "API 文件"},
}


def templates(request: Request) -> Jinja2Templates:
    return request.app.state.templates


def _render(request: Request, template: str, locale: str) -> HTMLResponse:
    return templates(request).TemplateResponse(
        request,
        template,
        {
            "vite": request.app.state.vite,
            "t": NAVBAR_TEXT[locale],
            "footer": {**FOOTER_TEXT[locale], "dataset_url": DATASET_URL, "license_url": LICENSE_URL},
            "rails_data": json.dumps({"locale_params": locale}, separators=(",", ":")),
        },
    )


@router.get("/", response_class=HTMLResponse)
@router.get("/home/index", response_class=HTMLResponse)
async def home(request: Request, locale: str = Depends(current_locale)) -> HTMLResponse:
    return _render(request, "home.html", locale)


@router.get("/api_docs/index", response_class=HTMLResponse)
async def api_docs(request: Request, locale: str = Depends(current_locale)) -> HTMLResponse:
    return _render(request, "api_docs.html", locale)
