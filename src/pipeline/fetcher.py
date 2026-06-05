"""HTTP fetcher with retries, exponential backoff, and timeouts.

This layer is intentionally ignorant of what the data *means*. Its only
job is to turn a URL into response text reliably, or to fail in a clean,
typed way that the caller can handle.

Why this matters for integrity: a transient 500 or a timeout must not be
mistaken for "no data". We retry transient failures, but we never retry
client errors (4xx) — retrying a 404 is pointless and retrying a 403 may
look like abuse. Knowing the difference is part of scraping responsibly.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)

# Status codes worth retrying: server-side / transient.
RETRYABLE_STATUS = {500, 502, 503, 504}


class FetchError(Exception):
    """Raised when a URL cannot be fetched after exhausting retries."""


@dataclass(frozen=True)
class FetchConfig:
    timeout: float = 5.0          # seconds per attempt
    max_retries: int = 3          # attempts after the first = retries
    backoff_base: float = 0.5     # seconds; doubles each retry
    backoff_cap: float = 8.0      # never wait longer than this
    user_agent: str = "resilient-pipeline/1.0 (+demo)"


class Fetcher:
    """Fetches URLs with bounded, exponential-backoff retries.

    ``sleep`` is injectable so tests can run instantly without real waits —
    a small but important detail for a *fast* test suite.
    """

    def __init__(self, config: FetchConfig | None = None, sleep=time.sleep):
        self.config = config or FetchConfig()
        self._sleep = sleep
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": self.config.user_agent})

    def _backoff_delay(self, attempt: int) -> float:
        # attempt is 0-indexed: 0.5, 1.0, 2.0, ... capped.
        delay = self.config.backoff_base * (2 ** attempt)
        return min(delay, self.config.backoff_cap)

    def fetch(self, url: str) -> str:
        """Return response text, or raise FetchError after exhausting retries."""
        last_error: str = "unknown error"

        for attempt in range(self.config.max_retries + 1):
            try:
                resp = self._session.get(url, timeout=self.config.timeout)
            except requests.Timeout:
                last_error = f"timeout after {self.config.timeout}s"
                logger.warning("Attempt %d for %s: %s", attempt + 1, url, last_error)
            except requests.RequestException as exc:
                last_error = f"request error: {exc}"
                logger.warning("Attempt %d for %s: %s", attempt + 1, url, last_error)
            else:
                if resp.status_code == 200:
                    return resp.text
                if resp.status_code in RETRYABLE_STATUS:
                    last_error = f"retryable status {resp.status_code}"
                    logger.warning(
                        "Attempt %d for %s: %s", attempt + 1, url, last_error
                    )
                else:
                    # Client error or other non-retryable: fail immediately.
                    raise FetchError(
                        f"non-retryable status {resp.status_code} for {url}"
                    )

            # If we get here, the attempt failed in a retryable way.
            if attempt < self.config.max_retries:
                self._sleep(self._backoff_delay(attempt))

        raise FetchError(
            f"failed to fetch {url} after {self.config.max_retries + 1} "
            f"attempts: {last_error}"
        )
