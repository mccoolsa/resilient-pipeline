"""End-to-end tests: the full pipeline against the live mock server.

These are the tests that prove the layers cooperate correctly — clean
data lands, dirty data is partly stored and partly quarantined, an
unrecoverable fetch never writes, and a second run is idempotent.
"""

from pipeline import Fetcher, FetchConfig, Store, run_pipeline


def test_e2e_good_run_stores_all(base_url):
    with Store() as store:
        result = run_pipeline(f"{base_url}/good", Fetcher(), store)
        assert result.ok
        assert result.fetched
        assert result.parsed_count == 2
        assert result.stored == {"inserted": 2, "updated": 0}
        assert not result.quarantined
        assert store.count() == 2


def test_e2e_dirty_run_partially_stores_and_quarantines(base_url):
    with Store() as store:
        result = run_pipeline(f"{base_url}/dirty", Fetcher(), store)
        assert result.ok
        # 5 rows parsed: 1 good, 1 missing date, 1 bad date, 1 bad url,
        # 1 duplicate of the good one -> only 1 clean record stored.
        assert result.parsed_count == 5
        assert store.count() == 1
        assert len(result.quarantined) == 4
        reasons = " ".join(q.reason for q in result.quarantined)
        assert "published" in reasons   # missing/bad date
        assert "url" in reasons          # bad url
        assert "duplicate" in reasons    # the repeated URL


def test_e2e_fetch_failure_writes_nothing(base_url):
    with Store() as store:
        fetcher = Fetcher(config=FetchConfig(max_retries=0), sleep=lambda _: None)
        result = run_pipeline(f"{base_url}/notfound", fetcher, store)
        assert not result.ok
        assert result.error is not None
        assert not result.fetched
        # Integrity guarantee: a failed fetch never touches the store.
        assert store.count() == 0


def test_e2e_rerun_is_idempotent(base_url):
    with Store() as store:
        run_pipeline(f"{base_url}/good", Fetcher(), store)
        second = run_pipeline(f"{base_url}/good", Fetcher(), store)
        assert second.stored == {"inserted": 0, "updated": 2}
        assert store.count() == 2  # no duplicates created on re-run


def test_e2e_recovers_from_flaky_endpoint(base_url):
    with Store() as store:
        fetcher = Fetcher(
            config=FetchConfig(max_retries=3, backoff_base=0.01),
            sleep=lambda _: None,
        )
        result = run_pipeline(f"{base_url}/flaky", fetcher, store)
        assert result.ok
        assert store.count() == 2
