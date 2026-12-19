# World Heritage API — FastAPI backend

Python rewrite of the Rails backend (HUID-2 / Stage 1). It serves the same API
as Rails — same paths, parameters, JSON and status codes — from the same
`world_heritages` table. Rails stays in this repo until Stage 3 so both can be
compared.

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

The baseline migration creates exactly the table in `db/schema.rb` (checked
with `pg_dump -s`). Alembic keeps its state in `alembic_version`; Rails'
`schema_migrations` is untouched, so the Rails app can still be deployed.

## Run

```bash
uv run uvicorn app.main:app --reload --port 8000
```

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

The suite ports `spec/requests/**` and `spec/tasks/import_word_heritages_spec.rb`.

## Layout

```
app/
  main.py               app factory: middleware (session, rate limit, gzip) + routers
  routers/internal.py   /api/v1/world_heritages        (HTTP only)
  routers/public.py     /public/api/v1/heritages       (HTTP only)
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
