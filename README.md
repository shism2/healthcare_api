# healthcare_api

Patient risk scoring for the DemoMed Healthcare API, a simulated service used for a coding
assessment. It fetches every patient, scores blood pressure, temperature and age, and produces three
alert lists: high risk, fever, and data quality issues. All patient data is fictional.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
cp .env.example .env    # then put your API key in .env
```

`.env` is git-ignored. The key is only ever read from the `DEMOMED_API_KEY` environment variable.

## Usage

```sh
uv run --env-file .env demomed-risk            # dry run: prints scores and lists
uv run --env-file .env demomed-risk --submit   # also submits (uses 1 of 3 attempts)
uv run pytest                                  # tests; no network or API key needed
uv run ruff check .
```

## Structure

| File | Responsibility |
|---|---|
| `src/demomed_risk/parsing.py` | Turns untrusted values into numbers, or `None` if invalid |
| `src/demomed_risk/scoring.py` | Scoring rules and alert lists; pure functions, no I/O |
| `src/demomed_risk/client.py` | Authentication, retries, pagination, response shapes |
| `src/demomed_risk/cli.py` | Command line entry point |

## Design decisions

- **All the data or an error.** If the number of distinct patients does not match the total the API
  reports, the run fails. A silently missing patient is worse than a visible failure.
- **Two response shapes.** Besides the documented `{data, pagination}`, the API sometimes returns
  `{patients, total_records, ...}`. Both are normalised in one place. Any other body is treated as a
  transient failure and retried.
- **Retries.** 429, 5xx and network errors are retried up to 8 attempts per page. For a 429 the client
  waits as long as the server asks, which this API states in the JSON body (`retry_after`) and not in
  a header. Otherwise it backs off exponentially. Other 4xx errors, such as a bad key, fail at once.
- **Submitting is explicit and not blindly retried.** Attempts are limited, and after a 5xx or timeout
  it is unclear whether one was used. Only a 429 is retried.
- **Bad data does not hide risk.** An invalid field scores 0 and is flagged, but the patient's other
  fields still count, so one patient can appear in several lists.

Where the brief is silent:

| Case | Choice |
|---|---|
| Temperature between 99.5 and 99.6 | Normal, because the fever list starts at 99.6 |
| Temperature between 100.9 and 101.0 | Low fever, because high fever starts at 101.0 |
| Numeric strings such as `"101.0"` | Accepted |
| Negative, NaN, infinite or boolean values | Invalid |

## How I verified this

**Automated tests** cover each scoring boundary, readings whose two values fall in different stages,
every invalid example in the brief, absent fields, and the client against a mocked API: both response
shapes, pagination, 429 and 5xx retries, malformed bodies, giving up, and incomplete data.

**Checks beyond the test suite**

- *Explored the live API first.* Three full passes, at page sizes 20 and 5, returned the same 47
  patients with identical records. The brief says about 50; the IDs run from `DEMO001` to `DEMO048`
  with no `DEMO011`, and 47 matches the total the API reports.
- *Recalculated the results separately.* A throwaway script with a different approach (lookup by
  bisection, no shared code) ran on the saved raw responses. Its three lists were identical to this
  program's live output: 20 high risk, 9 fever, 8 data quality.
- *Checked that the tests can fail.* 13 deliberate mistakes in the scoring rules, such as `>=` changed
  to `>` at each threshold, were each caught by at least one test.
- *Submitted once.* The assessment API scored the lists 100/100 on the first attempt.

**Edge cases tried on purpose:** `150/`, `/90`, `120/80/60`, `NaN`, infinity, `True` as an age (Python
counts it as 1), a duplicate record hiding a missing one, a record with no ID, and a 200 response
containing HTML.

**With more time** I would test physiologically implausible values (a temperature of 9.86 is currently
accepted as a number), records that change between pages while fetching, and a scheduled contract check
against the live API to catch new response shapes.

## AI usage

**Tool:** Claude Code (Claude Opus). It explored the API, wrote the code, tests and this README, and ran
the checks described above.

**What it got wrong:** its first exploratory script retried rate-limited requests after a fixed 4
seconds and looked for the wait time only in the response headers. The request counts gave it away: 16
of 34 requests came back as 429. The error body showed why, since the API had been asking for a wait of
up to 26 seconds in a `retry_after` JSON field. The client now honours that field, and
`test_rate_limit_waits_as_long_as_asked` covers it.
