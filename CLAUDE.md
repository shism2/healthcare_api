# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Take-home assessment for the simulated DemoMed Healthcare API: fetch all patients, score risk, and
produce three alert lists. The brief is at https://assessment.ksensetech.com/ (sign-in required).

## Commands

```sh
uv sync
uv run pytest                                                             # no network or key needed
uv run pytest tests/test_client.py::test_bad_api_key_fails_immediately    # single test
uv run pytest -k temperature_bands                                        # by name
uv run ruff check . && uv run ruff format --check .                       # both run in CI
uv run --env-file .env demomed-risk                                       # live dry run
```

**Never run `demomed-risk --submit` unless the user explicitly asks for that submission.** The API
allows only 3 attempts in total and they cannot be recovered.

The CLI does not load `.env` itself, so `--env-file .env` is required to supply `DEMOMED_API_KEY`.

## Architecture

`cli` → `client.fetch_all_patients()` → `scoring.assess_patient()` per record →
`scoring.build_alert_lists()` → optionally `client.submit()`.

- **`None` means invalid.** `parsing.py` returns `None` for any missing or malformed value. Scoring maps
  `None` to 0 points and lists the field in `Assessment.invalid_fields`, which drives the data quality
  list. Validity rules belong in `parsing.py`, not in the scoring functions.
- **All the data or an exception.** `fetch_all_patients()` raises `IncompleteDataError` when the distinct
  patient count differs from the API's reported total. Do not turn this into a partial result.
- **`parse_page()` is the only place that knows response shapes.** It raises `ValueError` for unknown
  ones, which the fetch loop treats as transient and retries.
- **Reads and submissions retry differently.** Page fetches retry 429, 5xx, network errors and malformed
  bodies. `submit()` retries only 429, because after a 5xx an attempt may already have been used.

Client tests use `FakeApi` in `tests/test_client.py`: it replays scripted responses through
`httpx.MockTransport` and records sleeps instead of waiting.

## API behaviour not in the brief

- Some pages come back as `{patients, total_records, current_page, per_page, count}` instead of
  `{data, pagination, metadata}`.
- A 429 gives its wait time as `retry_after` in the JSON body, with no `Retry-After` header.
- There are 47 patients, not about 50. `DEMO011` does not exist.

## README

The assessment requires the "How I verified this" and "AI usage" sections. They describe checks that
were really performed, so update them only with things that actually happened.
