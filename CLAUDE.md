# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

World Heritage information sharing website: Python **FastAPI** backend (`backend/`) + Vue 3 frontend (Vite bundler). Features interactive maps, UNESCO heritage data, multilingual support (en/zh-TW/fr), and a rate-limited public REST API.

The backend was rewritten from Rails to FastAPI (HUID-2) and production runs this version. FastAPI serves the API **and** the pages. There is no Ruby / Rails code in this repo; the original Rails app lives in https://github.com/iceland101113/world_heritage_app (kept for rollback). `app/` holds only the Vue frontend (`app/frontend`).

- Live site: https://world-heritage-app.fly.dev/
- Public API: https://world-heritage-app.fly.dev/public/api/v1/heritages
- API Docs: https://world-heritage-app.fly.dev/api_docs/index

## Tech Stack

- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2 (async, asyncpg), Alembic, Jinja2, uv
- **Frontend**: Vue 3.3.4, Vite 5, Pinia, Element Plus, Leaflet maps, Bootstrap 5
- **Database**: PostgreSQL (existing `world_heritages` table, originally created by the Rails version)
- **Package manager**: Yarn (frontend), uv (backend)
- **Testing**: pytest (backend), Vitest (frontend)

## Development Commands

### Start Local Dev Server

```bash
uvx honcho start -f Procfile.dev   # Vite dev server (:3036) + FastAPI (:8000); open http://localhost:8000
# Or separately:
yarn dev                                                                       # Vite dev server
cd backend && VITE_DEV_SERVER_URL=http://localhost:3036 uv run uvicorn app.main:app --reload   # FastAPI
```

Without `VITE_DEV_SERVER_URL`, FastAPI serves the built assets from `public/vite` (run `yarn build` first).

### Install Dependencies

```bash
yarn install
cd backend && uv sync
```

### Database

```bash
cd backend
uv run alembic upgrade head                                          # new, empty database
uv run python -m app.release                                         # database created by Rails, and what Fly's release_command runs: stamp baseline if needed + upgrade
uv run python -m app.cli import-heritages ../world_heritages_list_v2.csv   # new database only: DELETES all records, then imports the 2021 data
uv run python -m app.cli update-heritages                            # dry run of updating to data/unesco (keeps ids); --apply writes
```

### Running Tests

```bash
# Backend (pytest, needs local Postgres)
cd backend && uv run pytest
uv run pytest tests/test_pages.py   # Single file

# Frontend (Vitest)
yarn test            # Run all frontend tests
yarn coverage        # With coverage report
```

### Build

```bash
yarn build           # Production Vite build -> public/vite (+ .vite/manifest.json)
```

## Architecture

### Backend (`backend/app/`)

- `main.py` — app factory: session / rate-limit / gzip middleware, routers, Jinja2 templates, `public/` static files
- `routers/internal.py` — `/api/v1/world_heritages` (used by the Vue app; cached per locale, ETag/304)
- `routers/public.py` — `/public/api/v1/heritages` (pagination `page`/`per_page`, filters `category`, `date_inscribed`, `states_name_en`, `region_en`)
- `routers/pages.py` + `templates/` — the `/` (also `/home/index`) and `/api_docs/index` pages: navbar + `<div id="app" data-railsData='{"locale_params": ...}'>`
- `updater.py` + `data/unesco/` — updates records from UNESCO's dataset, matched by `id_no` (not `unique_number`); Commons photo choices live there too (`photos.csv` -> `app/frontend/data/photos.json`); see `backend/README.md`
- `vite.py` — emits `<script>`/`<link>` tags from the Vite manifest, or for the Vite dev server
- `services/` — HTTP-free query and statistics layer (shared with the planned MCP server)
- `locale.py` — `?locale=` remembered in the session cookie, default `en`
- Rate limiting: 1000 requests / 5 min per IP

The public API response format must stay backwards compatible (see `backend/README.md`).

### Frontend Structure

Entry points are in `app/frontend/entrypoints/` (`application.js` on every page: Bootstrap + SCSS; `home.js`; `api_docs.js`). `vite.config.ts` is a plain multi-entry build with `base: '/vite/'`.

- **State**: `app/frontend/store/main.js` — holds heritages, countries, regions fetched from the internal API
- **i18n**: Locale files at `app/frontend/locales/` (en, zh-TW, fr); the page passes the locale in the `data-railsData` attribute
- **Styles**: `app/frontend/stylesheets/application.scss` (Bootstrap), imported by `application.js`
- **Maps**: Leaflet with `leaflet.markercluster` for clustering heritage sites

### Internationalization

FastAPI resolves the locale (`app/locale.py`) and passes it to the page; the navbar text is in `routers/pages.py`. Vue components use `vue-i18n`. The `WorldHeritage` model has separate columns per language (e.g., `name_en`, `name_fr`, `name_zh`); zh-TW maps to `_zh`.

### API Documentation

FastAPI generates OpenAPI at `/docs`. The user-facing API document page is the Vue app at `/api_docs/index`.

## CI/CD

GitHub Actions:
- `ci.yml` (push to main, PRs): pytest (`uv sync --locked`, Postgres service), Vitest coverage + `yarn build`, and a Docker image build.
- `cd.yml`: after CI succeeds on a push to `main`, `flyctl deploy --remote-only`. Skipped while the `FLY_API_TOKEN` secret is not set; can also be run manually.

Deployment is via Fly.io (`fly.toml`, app `world-heritage-app`) using the multi-stage `Dockerfile` (Node 20 `vite build` → `python:3.12-slim` + uv, `uvicorn` on :8080, one worker). The release command `python -m app.release` stamps the Alembic baseline on the Rails-created database the first time (only when `world_heritages` exists and `alembic_version` does not), then runs `alembic upgrade head`; it never touches `world_heritages` data. Roll back by `fly deploy` from the original Rails repo.

## Environment Variables

- `DATABASE_URL` (`postgres://`, `postgresql://` or `postgresql+asyncpg://`; a libpq `sslmode=` query parameter, as in Fly Postgres URLs, is passed to asyncpg as `ssl=`)
- `SESSION_SECRET` — signs the locale session cookie
- `VITE_DEV_SERVER_URL` — development only, e.g. `http://localhost:3036`
- `PUBLIC_DIR` — optional, defaults to `<repo>/public`

## Applying patches from Multica (ship-patch skill)

When Mika delivers work as a `.patch` attached to a Multica issue (instead of a PR), apply it with the project skill in `.claude/skills/ship-patch/`. In Claude Code, from the repo root:

```
/ship-patch ~/Downloads/huid5-stage3-deploy.patch HUID-5 feature/fastapi-deploy
```

(the branch is optional; paste the issue comment that came with the patch too if you have it). It runs to the end without asking for confirmation, and only stops if tests fail or cannot run, or the patch contains something unexpected. The skill checks the working tree is clean and the patch applies to the latest `origin/main`, creates the branch, applies the patch, runs pytest / Vitest for the parts it touches, commits with your own Git identity, pushes, and opens the PR with `gh` in the PR #2 format (`.claude/skills/ship-patch/pr-template.md`). Without `gh` it prints a GitHub link that opens the new-PR form with the title and description filled in. Any failure before the commit leaves the repo as it was; `.claude/skills/ship-patch/scripts/ship-patch.sh abort` undoes an unpushed run. Paste the PR link back on the issue afterwards.
