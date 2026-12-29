"""DemoMed API client: authentication, retries, pagination and response normalisation."""

import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

import httpx

from .parsing import parse_number
from .scoring import AlertLists

log = logging.getLogger(__name__)

BASE_URL = "https://assessment.ksensetech.com/api"
PAGE_SIZE = 20  # The API's maximum. Fewer requests means fewer rate limits.
MAX_ATTEMPTS = 8
MAX_WAIT_SECONDS = 60.0
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


class ApiError(Exception):
    """The API could not give a usable answer."""


class IncompleteDataError(ApiError):
    """The records collected do not match the total the API reported."""


@dataclass(frozen=True)
class Page:
    records: list[dict]
    total: int


def parse_page(body: object) -> Page:
    """Normalise the two response shapes the API uses. Raises ValueError for anything else.

    Documented:   {"data": [...], "pagination": {"total": 47, ...}}
    Undocumented: {"patients": [...], "total_records": 47, ...}
    """
    if not isinstance(body, dict):
        raise ValueError("response is not a JSON object")
    if "data" in body:
        records = body["data"]
        pagination = body.get("pagination")
        total = pagination.get("total") if isinstance(pagination, dict) else None
    else:
        records = body.get("patients")
        total = body.get("total_records")
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise ValueError("response has no list of patient records")
    if not isinstance(total, int) or isinstance(total, bool):
        raise ValueError("response has no total count")
    return Page(records, total)


class DemoMedClient:
    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = httpx.Client(
            base_url=BASE_URL, headers={"x-api-key": api_key}, timeout=30, transport=transport
        )
        self._sleep = sleep

    def __enter__(self) -> "DemoMedClient":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def fetch_all_patients(self) -> list[dict]:
        """Return every patient once, or raise. A partial result is never returned."""
        patients: dict[str, dict] = {}
        received = 0
        number = 1
        while True:
            page = self._fetch_page(number)
            received += len(page.records)
            for record in page.records:
                patient_id = record.get("patient_id")
                if not isinstance(patient_id, str) or not patient_id.strip():
                    log.warning("page %d has a record without a patient_id", number)
                    continue
                patients[patient_id] = record
            if not page.records or received >= page.total:
                break
            number += 1
        if len(patients) != page.total:
            raise IncompleteDataError(
                f"API reported {page.total} patients but {len(patients)} were collected"
            )
        return list(patients.values())

    def submit(self, alerts: AlertLists) -> dict:
        """Submit once. Attempts are limited, so only a 429 (never processed) is retried."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = self._http.post("/submit-assessment", json=asdict(alerts))
            if response.status_code != 429 or attempt == MAX_ATTEMPTS:
                break
            self._wait(attempt, "HTTP 429", response)
        if not response.is_success:
            raise ApiError(f"submission failed: HTTP {response.status_code} {response.text[:300]}")
        return response.json()

    def _fetch_page(self, number: int) -> Page:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = None
            try:
                response = self._http.get("/patients", params={"page": number, "limit": PAGE_SIZE})
                if response.is_success:
                    return parse_page(response.json())
                problem = f"HTTP {response.status_code}"
                if response.status_code not in RETRYABLE_STATUSES:
                    raise ApiError(f"page {number}: {problem} {response.text[:300]}")
            except (httpx.TransportError, ValueError) as error:
                # ValueError covers a 200 whose body is not JSON or not a known shape.
                problem = f"{type(error).__name__}: {error}"
            if attempt < MAX_ATTEMPTS:
                self._wait(attempt, f"page {number}: {problem}", response)
        raise ApiError(f"page {number}: gave up after {MAX_ATTEMPTS} attempts ({problem})")

    def _wait(self, attempt: int, problem: str, response: httpx.Response | None) -> None:
        delay = _requested_wait(response)
        if delay is None:
            delay = 0.5 * 2 ** (attempt - 1)
        delay = min(delay, MAX_WAIT_SECONDS)
        log.info("%s; retrying in %.1fs", problem, delay)
        self._sleep(delay)


def _requested_wait(response: httpx.Response | None) -> float | None:
    """How long the server asked us to wait. This API puts it in the body, not the header."""
    if response is None or response.status_code != 429:
        return None
    seconds = parse_number(response.headers.get("retry-after"))
    if seconds is not None:
        return seconds
    try:
        body = response.json()
    except ValueError:
        return None
    return parse_number(body.get("retry_after")) if isinstance(body, dict) else None
