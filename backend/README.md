# World Heritage API — FastAPI backend

Python rewrite of the Rails backend (HUID-2). It serves the same API as Rails —
same paths, parameters, JSON and status codes — from the same `world_heritages`
table, and (since Stage 2) the two HTML pages that load the Vue frontend. Rails
stays in this repo until Stage 3 so both can be compared.

Stack: Python 3.12, FastAPI, SQLAlchemy 2 (async, asyncpg), Alembic,
Pydantic v2, [uv](https://docs.astral.sh/uv/).

## Setup

```bash
cd backend
uv sync
export DATABASE_URL=postgresql://localhost/world_heritage_development   # postgres://… also works
export SESSION_SECRET=change-me                                          # signs the locale session cookie
```

Database schema:

```bash
uv run alembic upgrade head   # new, empty database: creates world_heritages
uv run alembic stamp head     # database already created by Rails: record the baseline only
```

The baseline migration creates exactly the table the Rails app created (its
`db/schema.rb`, checked with `pg_dump -s`). Alembic keeps its state in `alembic_version`; Rails'
`schema_migrations` is untouched, so the Rails app can still be deployed.

## Run

```bash
# Development: JS/CSS come from the Vite dev server (`yarn dev` in the repo root)
VITE_DEV_SERVER_URL=http://localhost:3036 uv run uvicorn app.main:app --reload --port 8000

# Production-like: serve the `yarn build` output from ../public/vite
uv run uvicorn app.main:app --port 8000
```

`uvx honcho start -f Procfile.dev` in the repo root starts both.

## Pages

| Path | Notes |
|---|---|
| `/`, `/home/index` | Map + table (Vue `home` entrypoint) |
| `/api_docs/index` | API document (Vue `api_docs` entrypoint) |

`templates/layout.html` is the former `application.html.erb`: navbar with the
language menu, `Home` / `API Document` text per locale (`routers/pages.py`),
and `<div id="app" data-railsData='{"locale_params":"<locale>"}'>` for Vue.
The locale follows the same `?locale=` / session rules as the API.

`app/vite.py` writes the asset tags. With `VITE_DEV_SERVER_URL` set it points
at the dev server (`@vite/client` + the entrypoint source); otherwise it reads
`public/vite/.vite/manifest.json` and emits the entry's CSS, script and
`modulepreload` links. Everything else in `public/` (favicon, robots.txt, the
built assets under `/vite/`) is served by `StaticFiles` for any path no route
matches. Heritage photos come from S3, not from this app.

OpenAPI docs: http://localhost:8000/docs

| Endpoint | Notes |
|---|---|
| `GET /api/v1/world_heritages` | Map data for the frontend, localised by `?locale=` / session (`en`, `fr`, `zh-TW`). Cached per locale, `ETag` + `304`, gzip. |
| `GET /api/v1/world_heritages/{id}` | Full record; `404 {"error":"Not Found"}` |
| `GET /public/api/v1/heritages` | `page`, `per_page` (default 25, max 100), filters `category`, `date_inscribed`, `states_name_en`, `region_en` → `{total_pages, current_page, data}` |
| `GET /public/api/v1/heritages/{id}` | Full record; `404 {"error":"Not Found"}` |

All requests are rate limited to 1000 per IP per 5 minutes (429 `Retry later`),
like rack-attack.

## Import the UNESCO CSV

Replaces `bundle exec rake import_word_heritages:v2_run`:

```bash
uv run python -m app.cli import-heritages ../world_heritages_list_v2.csv
```

Deletes all records and inserts one per row, printing `w <n> finished` or
`w <n> failed for <error>`. Runs in one transaction, so the site never sees a
half-empty table. The running server picks up the new data on its next request.

## Tests

```bash
uv run pytest        # needs a local Postgres; uses DATABASE_URL or world_heritage_fastapi_test
```

The suite ports the Rails app's `spec/requests/**` and `spec/tasks/import_word_heritages_spec.rb`
(in the original Rails repo); the import fixture is `tests/fixtures/world_heritages_list_v2.csv`.

## Layout

```
app/
  main.py               app factory: middleware (session, rate limit, gzip) + routers
  routers/internal.py   /api/v1/world_heritages        (HTTP only)
  routers/public.py     /public/api/v1/heritages       (HTTP only)
  routers/pages.py      / and /api_docs/index (Jinja2, templates/)
  vite.py               <script>/<link> tags from the Vite manifest or dev server
  services/heritages.py queries + statistics (list, filter/paginate, count_by, summary)
  services/index_cache.py  per-locale cache for the map payload
  rails_compat.py       Ruby/Rails behaviour the API depends on (to_i, decimals, times)
  importer.py, cli.py   CSV import
  models.py, db.py, config.py, locale.py, ratelimit.py
alembic/                baseline migration
scripts/                compare_with_rails.py, benchmark.py, cold_start.py
```

The service layer is HTTP-free so the planned MCP server (official MCP Python
SDK, mounted at `/mcp`) can call the same functions as the REST routers.

## Compatibility notes

- Decimals are strings like Rails (`"151.2"`, `"34870000.0"`), times are
  `2024-08-07T15:11:57.963Z`, and record keys are in table column order.
- Parameters are cast the way Rails does: `page=abc` → page 1, `per_page=7abc` → 7,
  `date_inscribed=abc` → no results, `/heritages/12abc` → record 12.
- Deliberate differences, both cases where Rails returns 500:
  - `per_page=0` → the default page size.
  - `?locale=de` (or any other locale rails-i18n knows) is ignored. Only `en`, `fr` and `zh-TW` are accepted.
- The `ETag` value differs from Rails' (Rails hashes the body; we use the data version).

## Comparing with Rails

With Rails on :3000 and FastAPI on :8000 using the same database:

```bash
uv run python scripts/compare_with_rails.py
uv run python scripts/benchmark.py http://127.0.0.1:3000 --label rails
uv run python scripts/benchmark.py http://127.0.0.1:8000 --label fastapi
uv run python scripts/cold_start.py --port 8100 -- .venv/bin/uvicorn app.main:app --port 8100
```

## Deploy (Fly.io)

`Dockerfile` (repo root) builds the frontend with Node 20 (`yarn build`), installs
the locked Python dependencies with uv, and runs
`uvicorn app.main:app --host 0.0.0.0 --port 8080` (a single worker: the rate
limiter and the index cache live in the process). `fly.toml` keeps the app name
`world-heritage-app`.

Each deploy runs `python -m app.release` as the release command:

- `world_heritages` exists but `alembic_version` does not (the Rails-created
  production database, first deploy): stamp the baseline `0001`, then upgrade.
- Otherwise: `alembic upgrade head` (no-op when already at head; creates the
  table on an empty database).

It never reads or writes `world_heritages` rows. Running `alembic stamp head`
by hand beforehand is also fine.

Secrets: `DATABASE_URL` (already set for Rails; `postgres://` is converted to
`postgresql+asyncpg://`) and `SESSION_SECRET`
(`fly secrets set SESSION_SECRET=$(openssl rand -hex 32)`).
`RAILS_MASTER_KEY` / `SECRET_KEY_BASE` stay so the Rails repo can still be
deployed to roll back.

`.github/workflows/cd.yml` deploys `main` after CI passes, once the
`FLY_API_TOKEN` secret is set in this repo.
