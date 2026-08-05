# Backend Take-Home: ENTSO-E Day-Ahead Market Data Service

## Context

Take-home business case for a Backend Software Engineer role. Goal: build a backend
service/script that fetches, processes, and stores day-ahead electricity market prices
from the ENTSO-E Transparency Platform API.

## Requirements

### Scope
- **Data type:** Day-ahead prices only (volumes / other market data explicitly out of
  scope for now).
- **Countries:** Spain, Portugal, Belgium.
- **Time period:** The entire previous calendar month.

### API
- Source: ENTSO-E Transparency Platform API (RESTful, likely XML responses).
- API Key: `ENTSO-E API key`
- **Documentation** and **Postman specs** links were provided in the original business
  case PDF as hyperlinks — their target URLs weren't captured in the extracted text,
  so pull them from the original PDF/email before starting.
- Should handle potentially large datasets (explicitly called out as an assessment
  criterion) — plan for pagination/chunking if the ENTSO-E API requires it.

### Data model & output format
- No prescribed schema — define it myself based on the structure of the ENTSO-E data.
- Be ready to explain and justify modeling decisions during the interview.

### Timestamps
- Store timestamps in **each market's local timezone**, timezone-aware (not
  normalized to UTC).

### Stack
- Python, FastAPI, Pydantic, Alembic.

## What's Being Assessed

- **API integration:** RESTful API interaction, auth, params, XML/JSON parsing.
- **Data handling:** time-series processing, date-range management, Pydantic modeling.
- **Problem solving & research:** interpreting API specs, resolving ambiguities.
- **Robustness & error handling:** resilience, data integrity, failure handling.
- **Architectural design:** maintainability, testability, extensibility — potentially
  Hexagonal Architecture.
- **Database design:** schema design and efficient storage for time-series data.

## Clarifications From Company (Q&A)

| # | Question | Answer |
|---|----------|--------|
| 1 | Day-ahead prices only, or also volumes/other market data? | Day-ahead prices is fine; volumes/other data not required for now. |
| 2 | Specific expected output format / data model? | No specific format — define it myself, explain decisions during interview. |
| 3 | Timestamps normalized to UTC, or local market timezone? | Each market's local timezone, timezone-aware. |

## Notes / Open Considerations
- Consider Hexagonal Architecture (ports & adapters) given it's explicitly called out
  as a plus.
- Time-series storage: think about schema choice (e.g. wide vs. narrow tables,
  indexing strategy for range queries by country + date).
- Error handling: API rate limits, malformed/missing XML, partial-month gaps,
  DST transitions when storing local-TZ timestamps.
