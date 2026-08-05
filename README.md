# Entso-E Day-Ahead Market Data Service

Fetches day-ahead electricity prices for Spain (ES), Portugal (PT), and Belgium (BE) from the
[ENTSO-E Transparency Platform](https://transparency.entsoe.eu/) for the previous calendar
month, validates them, and stores them in PostgreSQL. Built with FastAPI, Pydantic, SQLAlchemy
(async) and Alembic.

See [ARCHITECTURE.md](ARCHITECTURE.md) for design decisions and rationale.

## Key features

- **Three markets, one code path.** Adding a market is a two-line registry change, not a code
  change (`src/domain/markets.py` + `src/adapters/entsoe/constants.py`).
- **Local-timezone timestamps.** Stored as UTC, reconstructed into each market's own civil
  timezone on read - per the business case's explicit requirement.
- **Correct handling of ENTSO-E's `curveType=A03` responses.** The API omits a `<Point>`
  whenever its price repeats the previous one; the parser forward-fills those gaps so every
  quarter-hour of a day is represented, including DST transition days (23h/25h).
- **Partial success per country.** One country's fetch failure never blocks the others.
- **Idempotent storage.** `(country_code, timestamp)` composite key with `INSERT ... ON CONFLICT
  DO UPDATE` - re-running a fetch is always safe.

## Quick start (Docker)

```bash
cp .env.example .env               # fill in ENTSOE_API_KEY
docker compose up -d               # starts Postgres + the API, runs migrations on boot
```

Trigger a fetch (previous calendar month, all three countries):

```bash
curl -X POST http://localhost:8000/prices/fetch
```

Read stored prices (optionally filtered):

```bash
curl "http://localhost:8000/prices?country_code=PT"
```

Interactive API docs: http://localhost:8000/docs

## Run locally without Docker

```bash
uv sync
docker compose up -d db             # just the database
uv run alembic upgrade head
uv run uvicorn src.main:app --reload
```

## Run the fetch as a CLI script

Same use-case as `POST /prices/fetch`, no running API needed:

```bash
uv run python -m scripts.run_fetch
```

## Tests

```bash
docker compose up -d db
docker compose exec db psql -U postgres -c "CREATE DATABASE entsoe_test;"  # once
uv run pytest
uv run ruff check .
uv run mypy .
```

Integration tests need a reachable Postgres and use a separate `entsoe_test` database; the
ENTSO-E client tests mock HTTP with `respx`. No test makes a real network call.
