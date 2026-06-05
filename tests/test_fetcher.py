"""Tests for the fetcher's resilience behaviour.

Uses the real mock server for status-code behaviour, and a fake sleep so
backoff is asserted without actually waiting.
"""

import pytest

from pipeline.fetcher import Fetcher, FetchConfig, FetchError


def test_fetch_good(base_url):
    fetcher = Fetcher()
    html = fetcher.fetch(f"{base_url}/good")
    assert "Quarterly Bulletin" in html


def test_flaky_endpoint_recovers_after_retries(base_url):
    # /flaky returns 503 twice then 200; with 3 retries we should succeed.
    delays = []
    fetcher = Fetcher(
        config=FetchConfig(max_retries=3, backoff_base=0.5),
        sleep=delays.append,  # record delays instead of sleeping
    )
    html = fetcher.fetch(f"{base_url}/flaky")
    assert "Quarterly Bulletin" in html
    # Two failures => two backoff sleeps, exponential: 0.5 then 1.0
    assert delays == [0.5, 1.0]


def test_flaky_exhausts_retries_and_raises(base_url):
    fetcher = Fetcher(
        config=FetchConfig(max_retries=1, backoff_base=0.1),
        sleep=lambda _: None,
    )
    # Only 2 attempts but /flaky fails the first 2 times -> should raise.
    with pytest.raises(FetchError) as exc:
        fetcher.fetch(f"{base_url}/flaky")
    assert "retryable status 503" in str(exc.value)


def test_notfound_is_not_retried(base_url):
    call_count = {"n": 0}

    def counting_sleep(_):
        call_count["n"] += 1

    fetcher = Fetcher(config=FetchConfig(max_retries=3), sleep=counting_sleep)
    with pytest.raises(FetchError) as exc:
        fetcher.fetch(f"{base_url}/notfound")
    assert "non-retryable status 404" in str(exc.value)
    # 4xx must fail immediately: no backoff sleeps at all.
    assert call_count["n"] == 0


def test_timeout_is_retried_then_raises(base_url):
    # Short timeout against the slow /timeout endpoint.
    fetcher = Fetcher(
        config=FetchConfig(timeout=0.3, max_retries=1, backoff_base=0.01),
        sleep=lambda _: None,
    )
    with pytest.raises(FetchError) as exc:
        fetcher.fetch(f"{base_url}/timeout")
    assert "timeout" in str(exc.value)


def test_backoff_is_capped():
    fetcher = Fetcher(config=FetchConfig(backoff_base=1.0, backoff_cap=3.0))
    # attempts: 1, 2, 4(->capped 3), 8(->capped 3)
    assert fetcher._backoff_delay(0) == 1.0
    assert fetcher._backoff_delay(1) == 2.0
    assert fetcher._backoff_delay(2) == 3.0
    assert fetcher._backoff_delay(3) == 3.0
