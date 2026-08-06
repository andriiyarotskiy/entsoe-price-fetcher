# Architecture

Design rationale for the ENTSO-E day-ahead price service. See [BUSINESS_CASE.md](BUSINESS_CASE.md)
for the original requirements and [README.md](README.md) for how to run it.

## Layout

```
src/
├── domain/              # no dependency on FastAPI/SQLAlchemy/httpx/ENTSO-E
│   ├── entities.py       # DayAheadPrice (Pydantic)
│   ├── markets.py         # Market value object + MARKETS registry, to_local()
│   └── ports.py          # EntsoEClientPort, PriceRepositoryPort (abc.ABC)
├── application/
│   └── fetch_day_ahead_prices.py   # the one use-case: orchestration only
├── adapters/
│   ├── entsoe/           # HTTP + XML concerns, isolated behind EntsoEClientPort
│   │   ├── client.py
│   │   ├── parser.py
│   │   └── constants.py  # EIC codes (ENTSO-E's own identifier scheme), resolution parsing
│   ├── db/                # Postgres concerns, isolated behind PriceRepositoryPort
│   │   ├── models.py
│   │   ├── repository.py
│   │   └── session.py
│   └── api/                 # FastAPI concerns
│       ├── dependencies.py   # wires concrete adapters to ports via Depends()
│       └── v1/
│           ├── routes.py
│           └── schemas.py
├── config.py                  # pydantic-settings
└── main.py                     # FastAPI app factory
scripts/run_sync.py             # CLI entrypoint, calls the same use-case as the API
alembic/                          # migrations
tests/{unit,integration,fixtures}/
```

The use-case depends only on the `abc.ABC` ports in `domain/ports.py`, never on `EntsoEClient` or
`PriceRepository` directly - those are swapped in at the FastAPI/CLI boundary
(`adapters/api/dependencies.py`, `scripts/run_sync.py`). This is the actual point of hexagonal
architecture here: the CLI script and the `POST /api/v1/prices/sync` endpoint are two thin adapters
around one piece of orchestration logic, not two implementations of it.

## Parsing ENTSO-E's XML: the `curveType=A03` gap

The ENTSO-E day-ahead endpoint (`documentType=A44`) always responds with `curveType=A03`
("Variable sized block") - confirmed empirically: requesting `curveType=A01` is rejected by the
server (`Input parameter does not exist`), so it can't be forced. Per ENTSO-E's own EDI spec, an
A03 response **omits a `<Point>` whenever its price is unchanged from the previous position** -
the value is still in force, just not repeated in the XML. A day is also not always 96 quarter-hour
positions: DST transition days are 92 (spring, -1h) or 100 (autumn, +1h).

`adapters/entsoe/parser.py` handles this explicitly rather than only iterating whatever `<Point>`
elements happen to be present:

1. Collect the physically present points into `{position: price}`.
2. Compute the period's total position count from `(timeInterval.end - timeInterval.start) /
   resolution` - dynamically, so DST days come out as 92/100, not a hardcoded 96.
3. For `curveType=A03`, forward-fill: walk every position from 1 to the total, carrying the last
   seen price into any position missing from the dict. A missing `position=1` (no prior price to
   carry forward) raises `ValueError` - that's a corrupted document, not a normal gap.
4. For any other `curveType`, skip forward-fill and log a warning instead - the fill semantics for
   A01/A02/A04/A05 aren't the same as A03's "value persists", so applying A03's rule to them would
   silently produce wrong prices.

The function is split into small single-purpose steps (`_parse_root`, `_is_day_ahead_series`,
`_parse_points`, `_count_positions`, `_forward_fill_gaps`, `_parse_time_series`) so document-shape
validation (root element, required fields, contract type) stays visually separate from the
forward-fill logic - each piece is independently testable and readable without holding the whole
XML-to-domain-objects pipeline in your head at once.

**This changed what "missing data" means downstream.** Before this fix, a real month of BE data
parsed to ~98% of its expected points; that shortfall was assumed to be a genuine ENTSO-E
publication gap and reported as a known-acceptable partial success (see below). It turned out to
be entirely the A03 same-price omission - after forward-filling, the same fixture parses to
exactly 100% of expected points (2880 for a 30-day, non-DST, PT15M month). A shortfall today means
an entire day's `<TimeSeries>` is absent from the response, not a within-day gap.

## SOLID, concretely

**Adding a market is a two-line change, not a code change.** `FetchDayAheadPricesUseCase.execute()`
iterates `domain/markets.py:MARKETS` - it never lists ES/PT/BE itself. Adding a new market (say
France) is: one entry in `MARKETS` (its timezone and currency) and one entry in
`adapters/entsoe/constants.py:EIC_CODES` (ENTSO-E's identifier for it). Nothing else changes -
not the use-case, not the parser, not the client, not the repository. `tests/unit/test_fetch_use_case.py`
proves this directly: it registers a temporary extra market via `monkeypatch` and asserts the
use-case picks it up with zero other changes. This is Open/Closed in the literal sense: the set of
markets is open for extension, the orchestration code is closed for modification.

**Two registries, one owner each, not one fact duplicated four ways.** `domain/markets.py` owns
*that a market exists* (its timezone, its currency) - that's genuine domain knowledge, true
regardless of which upstream API supplies the data. `adapters/entsoe/constants.py:EIC_CODES` owns
*how ENTSO-E specifically addresses it* - that's an integration detail of one adapter, correctly
kept out of the domain. A market registered without a matching EIC code fails loudly with a named
error (`EntsoEClient.fetch_day_ahead_prices`) and is caught at test time too
(`tests/unit/test_constants.py` asserts the two registries stay in sync).

**`abc.ABC` + `@abstractmethod` for both ports, not `typing.Protocol`.** Both are structurally
equivalent for this codebase's actual runtime behavior (nothing does `isinstance` checks against
either port), but ABC was chosen deliberately: it fails loudly and immediately
(`TypeError: Can't instantiate abstract class ... without an implementation for abstract method
...`) the moment a concrete class - or a test fake - doesn't fully implement the port, rather than
only being caught structurally wherever something happens to type-check it. `EntsoEClient` and
`PriceRepository` inherit from their ports explicitly; `tests/unit/test_fetch_use_case.py`'s fakes
do too, and are real, if-you-remove-a-method-this-breaks proof the interfaces are honored, not
just structurally similar. This also keeps Interface Segregation honest: each port stays small
(1-2 methods, one clear responsibility) rather than growing into a do-everything interface,
since a fake or adapter has to implement every method a `class X(Port):` declares.

**Currency lives on the market, not as a global constraint.** Currency is a field on `Market` and
validated per-market (`DayAheadPrice`'s `model_validator` checks the price's currency against
*that country's* registered currency) - so adding a non-Eurozone market (Poland/PLN, Sweden/SEK -
real ENTSO-E markets) needs no change beyond the registry entry, while an unexpected currency for
a known market still fails as the data-integrity problem it would be.

## Key design decisions

**Timestamps: UTC storage, per-market local timezone reconstructed on read.** Postgres
`TIMESTAMPTZ` stores a UTC instant only - it never remembers which timezone a row "belongs to".
Spain and Belgium share CET/CEST; Portugal is on WET/WEST, one hour behind, year-round (EU DST
transitions land at the same UTC instant everywhere, so the offset is constant). The "previous
calendar month" window is therefore computed **per market, in that market's own civil
timezone** (`compute_previous_month_range` in `fetch_day_ahead_prices.py`, reading `Market.timezone`),
then converted to UTC only for the ENTSO-E query parameters. On the way out, `domain/markets.py:to_local()`
is the one explicit, unit-tested place a UTC instant is converted back to a market's local wall
clock (via `country_code` → `Market.timezone`) - `GET /api/v1/prices` uses it so API responses show each
row in its own market's local time, per the business case's explicit requirement (each market's
local TZ, timestamps timezone-aware).

**Composite primary key `(country_code, timestamp)`, not a surrogate id.** Nothing references
these rows by id; the composite key gives the same idempotency guarantee via
`INSERT ... ON CONFLICT DO UPDATE` and doubles as the natural index for the `GET /api/v1/prices` filter.

**No `price >= 0` constraint.** EU day-ahead prices legitimately go negative during high
renewable output (confirmed in the real data pulled during development). `currency` is checked
against that market's registered currency instead (see "SOLID, concretely" above) - since ES/PT/BE
are all Eurozone, anything other than `EUR` for them would signal a real parsing/API problem, not
normal data.

**No Celery/Redis/APScheduler.** This fetches a bounded amount of data (3 countries × 1 month)
on demand, not a high-frequency production pipeline. `POST /api/v1/prices/sync` and
`scripts/run_sync.py` both call the same use-case with no arguments. A production scheduler
(cron, APScheduler, Celery beat) is one line pointed at either of those - deliberately not built
here; see "Out of scope" below.

**Partial success, per country.** Each of the three countries is fetched, validated, and
persisted independently. One country's failure never blocks the other two, and the result is a
per-country status (`{"ES": "ok", "PT": "failed: ...", "BE": "ok"}`), not one blanket
success/failure. Within a country: every point must pass Pydantic validation and be persisted in
one transaction, or none of it is - there's no partial write for a single country's batch. A
shortfall against the expected point count (below) is still reported as `"ok"` with detail, not
`"failed"`, since a whole missing day is real but shouldn't discard the days that *did* come
through.

**Expected-point-count check, not a hardcoded `24 × days`.** Two reasons a fixed count would be
wrong: a month can contain a DST transition (23- or 25-hour day), and ENTSO-E's resolution for
these markets is currently 15 minutes (`PT15M`), not hourly - confirmed against the live API, not
assumed. The expected count is `range duration / resolution`; `resolution` is stored per row so a
future resolution change needs no schema migration. Since the parser now forward-fills
`curveType=A03` within-day gaps (see above), this check now catches genuinely missing days, not
the same-price omissions that used to dominate the shortfall.

## What the real API research turned up

Fetching real data during development (against the provided key) surfaced a few things worth
calling out explicitly:

- **Resolution is 15 minutes**, not hourly, for all three markets today. Hardcoding "24 values a
  day" would have been wrong from the start.
- **Spain's `documentType=A44` response mixes in intraday auction results** alongside day-ahead
  prices, distinguished only by `contract_MarketAgreement.type` (`A01` = day-ahead/daily,
  `A07` = intraday auction, with an extra `classificationSequence_AttributeInstanceComponent.position`
  field marking the auction round). Without filtering, Spain's numbers would have been
  overcounted with unrelated intraday prices. Fixed by passing
  `contract_MarketAgreement.Type=A01` as an explicit query parameter (verified server-side), with
  a defensive check in the parser in case a stray non-A01 series ever slips through.
  See `tests/fixtures/es_mixed_contract_types_2026-06-01.xml` for a captured real example.
- **The apparent "10-20% of points missing" was a `curveType=A03` artifact, not a real gap.**
  Initial analysis treated ENTSO-E's habit of omitting same-price `<Point>` elements as genuine
  publication gaps. It isn't - the value is still in force, just not repeated in the XML. The
  parser now forward-fills it (see "Parsing ENTSO-E's XML" above); the expected-vs-actual count
  check exists for the cases that are still genuine (a whole day's `<TimeSeries>` absent).
- **ENTSO-E's own response chunking doesn't necessarily match the requested window exactly**
  (observed for Portugal, whose data appeared to be chunked on a different day-boundary
  convention than its own WET/WEST civil time). `EntsoEClient.fetch_day_ahead_prices` always
  trims the parsed results to exactly `[period_start, period_end)`, so this is handled regardless
  of how the source chunks its response.
- EIC codes used: `10YES-REE------0` (ES), `10YPT-REN------W` (PT), `10YBE----------2` (BE).

## Out of scope (deliberately)

These were considered and left out to keep the solution proportional to the assignment, not
because they weren't thought about:

- **Production scheduling** (cron/APScheduler/Celery+Redis, distributed locking). The use-case
  is already decoupled from its trigger, so adding one later is a small, separate change.
- **A fetch-history/audit table.** Would need a new table, model, and repository method for a
  take-home task; results are logged instead.
- **Volumes or any market data beyond day-ahead prices** - explicitly out of scope per the
  business case's clarifying answers.
- **Pagination on `GET /api/v1/prices`.** At most a few thousand rows for this dataset; not worth the
  complexity yet.
- **Auth on our own API.** Only the ENTSO-E API key (never committed, loaded from `.env` as a
  `SecretStr`) needs protecting here.
- **TimescaleDB / partitioning.** A plain indexed Postgres table is the right size for this
  volume; partitioning would be solving a problem this dataset doesn't have.
