"""Reading Jolpica (the Ergast successor): over HTTP, or from an offline snapshot on disk.

Both fetchers answer the same question, `get(path, offset)` → the raw JSON of one page, so the
sync service never knows where the data came from. The HTTP fetcher keeps to Jolpica's limits:
4 requests a second and roughly 500 an hour.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from email.utils import parsedate_to_datetime
from pathlib import Path

from django.conf import settings

log = logging.getLogger(__name__)

BASE_URL = "https://api.jolpi.ca/ergast/f1"
PAGE_SIZE = 100  # the API's maximum
USER_AGENT = "F1Yapping/0.1 (satirical F1 news site; sync worker)"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class JolpicaError(Exception):
    """The API could not be read (after retries), or a snapshot file is missing."""


class BudgetExceeded(JolpicaError):
    """One sync run must stay well inside the hourly limit."""


def snapshot_dir(season: int) -> Path:
    return Path(settings.BASE_DIR) / "fixtures" / "jolpica" / str(season)


def snapshot_name(path: str, offset: int) -> str:
    """`2026/7/driverStandings` + offset 0 → `7__driverStandings.json` (season is the folder)."""
    parts = path.strip("/").split("/")[1:] or ["season"]
    name = "__".join(parts)
    return f"{name}.json" if offset == 0 else f"{name}__offset-{offset}.json"


class HttpFetcher:
    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        min_interval: float = 0.3,
        timeout: float = 20,
        retries: int = 4,
        backoff: float = 1.0,
        max_requests: int = 200,
        record_to: Path | None = None,
        opener: Callable = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.base_url = base_url.rstrip("/")
        self.min_interval = min_interval
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.max_requests = max_requests
        self.record_to = record_to
        self._open, self._sleep, self._clock = opener, sleep, clock
        self._last = -1e9
        self.requests = 0

    source = "api"

    def get(self, path: str, offset: int = 0) -> dict:
        query = urllib.parse.urlencode({"limit": PAGE_SIZE, "offset": offset})
        url = f"{self.base_url}/{path.strip('/')}.json?{query}"
        data = self._request(url)
        if self.record_to is not None:
            self.record_to.mkdir(parents=True, exist_ok=True)
            target = self.record_to / snapshot_name(path, offset)
            target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data

    def _request(self, url: str) -> dict:
        for attempt in range(self.retries + 1):
            if self.requests >= self.max_requests:
                raise BudgetExceeded(f"stopped after {self.requests} requests to stay under the hourly limit")
            wait = self.min_interval - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
            self._last = self._clock()
            self.requests += 1
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            try:
                with self._open(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code not in RETRY_STATUSES or attempt == self.retries:
                    raise JolpicaError(f"{url}: HTTP {exc.code}") from exc
                delay = _retry_after(exc) or self.backoff * 2**attempt
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt == self.retries:
                    raise JolpicaError(f"{url}: {exc}") from exc
                delay = self.backoff * 2**attempt
            log.warning("Jolpica %s failed (attempt %s), retrying in %.1fs", url, attempt + 1, delay)
            self._sleep(delay)
        raise JolpicaError(url)  # pragma: no cover  (the loop always returns or raises)


def _retry_after(exc: urllib.error.HTTPError) -> float | None:
    value = exc.headers.get("Retry-After") if exc.headers else None
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError):
            return None


class SnapshotFetcher:
    """Reads what `dump_f1_snapshot` saved: the demo works with no internet."""

    source = "snapshot"

    def __init__(self, season: int, directory: Path | None = None):
        self.directory = directory or snapshot_dir(season)
        self.requests = 0
        if not self.directory.is_dir():
            raise JolpicaError(f"no snapshot at {self.directory}; run: manage.py dump_f1_snapshot {season}")

    def get(self, path: str, offset: int = 0) -> dict:
        file = self.directory / snapshot_name(path, offset)
        if not file.exists():
            raise JolpicaError(f"snapshot file missing: {file.name}")
        return json.loads(file.read_text(encoding="utf-8"))


def pages(fetcher, path: str) -> Iterator[dict]:
    """Every page of a list endpoint (`MRData.total` says when to stop)."""
    offset = 0
    while True:
        data = fetcher.get(path, offset)["MRData"]
        yield data
        offset += int(data["limit"])
        if offset >= int(data["total"]):
            return


def races(fetcher, path: str, list_key: str) -> list[dict]:
    """All races of a paginated result endpoint, pages merged.

    Pages count result rows, not races, so one race is often split across two pages.
    """
    merged: dict[int, dict] = {}
    for page in pages(fetcher, path):
        for race in page["RaceTable"]["Races"]:
            round_ = int(race["round"])
            if round_ in merged:
                merged[round_][list_key].extend(race.get(list_key, []))
            else:
                merged[round_] = {**race, list_key: list(race.get(list_key, []))}
    return [merged[r] for r in sorted(merged)]


def standings(fetcher, path: str, list_key: str) -> tuple[int | None, list[dict]]:
    """(round, rows) of a standings endpoint; (None, []) before the first race of a season."""
    rows: list[dict] = []
    round_ = None
    for page in pages(fetcher, path):
        for table in page["StandingsTable"]["StandingsLists"]:
            round_ = int(table["round"])
            rows.extend(table[list_key])
    return round_, rows
