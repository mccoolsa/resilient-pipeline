# Resilient Scraping Pipeline

A small, fully self-contained data pipeline that demonstrates three things:

1. **Data integrity** — a strict validation gate that quarantines bad
   records (with reasons) instead of silently dropping them, plus
   idempotent storage so re-runs never create duplicates.
2. **Safe handling of dynamic / unreliable sources** — a fetcher with
   timeouts, exponential-backoff retries for transient failures, and
   *no* retries for client errors (4xx).
3. **A robust testing environment** — a deliberately misbehaving mock
   HTTP server that lets the test suite exercise every failure mode
   (timeouts, 500s, malformed HTML, schema drift, duplicates) offline and
   deterministically.

There are no live external dependencies. Clone it, install, and the whole
suite runs against a local mock server over real HTTP.

## Architecture

The pipeline is four single-responsibility layers. The separation is what
makes it testable and is where the integrity guarantees live.

```
URL ──> Fetcher ──> Parser ──> Validator ──> Store
        (network)   (HTML)     (integrity)   (idempotent)
```

| Layer | Responsibility | Key property |
|-------|----------------|--------------|
| `fetcher.py` | URL → text | Retries transient failures with capped exponential backoff; never retries 4xx |
| `parser.py` | HTML → candidate dicts | Permissive; emits a dict per row even when fields are missing |
| `models.py` | validate + dedup | Strict schema; bad rows quarantined with a reason; URL-keyed identity |
| `store.py` | persist | Idempotent upsert keyed on a content-derived `record_id` |

`pipeline.py` orchestrates them and returns a structured `PipelineResult`.
A partial failure (some bad rows) is a *successful* run with quarantined
records; only an unrecoverable fetch aborts — and a failed fetch never
writes to the store.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run the test suite (24 tests, fully offline)
pytest

# See it work end-to-end
python demo.py

# Or run the mock server standalone and poke at it
python -m mockserver.server
# then: curl http://127.0.0.1:8000/dirty
```

## The mock server

`mockserver/server.py` reproduces specific real-world failure modes so
each defense can be proven:

| Endpoint | Simulates |
|----------|-----------|
| `/good` | clean, valid listing |
| `/dirty` | mixed batch: missing field, bad date, bad URL, duplicate |
| `/flaky` | 503 the first two times, then 200 (tests retry/backoff) |
| `/timeout` | slow response (tests client timeout) |
| `/notfound` | 404 (tests non-retryable failure) |
| `/drift` | valid HTML, changed selectors (tests schema-drift detection) |

## What each test proves

* `test_validation.py` — schema enforcement, whitespace normalisation,
  URL-keyed dedup, quarantine-with-reason.
* `test_fetcher.py` — recovery from transient 503s, backoff sequence and
  cap, immediate failure on 404, timeout handling.
* `test_parser_store.py` — permissive parsing, schema-drift detection,
  garbage tolerance, idempotent upserts.
* `test_e2e.py` — the layers cooperating: clean run, partial dirty run,
  fetch-failure-writes-nothing, idempotent re-run, flaky-endpoint recovery.

## Notes on responsible scraping

The fetcher sets a descriptive `User-Agent` and refuses to retry client
errors (retrying a 403/404 is pointless and can look like abuse). Against
a real site you would additionally honour `robots.txt` and rate limits;
this demo scrapes only a local mock server, so those concerns don't arise
here but the design leaves room for them.
