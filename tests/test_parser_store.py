"""Tests for the parser and the store."""

from pipeline.parser import parse_listing
from pipeline.models import Record
from pipeline.store import Store
from mockserver.server import GOOD_LISTING, DRIFT_LISTING, DIRTY_LISTING


def test_parse_good_listing():
    items = parse_listing(GOOD_LISTING)
    assert len(items) == 2
    assert items[0]["title"] == "Quarterly Bulletin Q1"
    assert items[0]["url"] == "https://example.org/pub/qb-q1"


def test_parse_dirty_listing_still_emits_all_rows():
    # Parser is permissive: it emits a dict per row, even broken ones.
    items = parse_listing(DIRTY_LISTING)
    assert len(items) == 5
    # The missing-date row simply lacks the key.
    assert "published" not in items[1]


def test_parse_schema_drift_returns_empty():
    # Selectors don't match the new layout -> no rows (logged as a warning).
    items = parse_listing(DRIFT_LISTING)
    assert items == []


def test_parse_garbage_does_not_crash():
    assert parse_listing("<html><not<valid") == []
    assert parse_listing("") == []


def _rec(url, title="T"):
    return Record(title=title, published="2026-01-01", doc_type="R", url=url)


def test_store_inserts_then_updates_idempotently():
    with Store() as store:
        first = store.upsert_many([_rec("https://e.org/1"), _rec("https://e.org/2")])
        assert first == {"inserted": 2, "updated": 0}
        assert store.count() == 2

        # Re-run with the same URLs (edited title) -> updates, no new rows.
        second = store.upsert_many([_rec("https://e.org/1", title="Edited")])
        assert second == {"inserted": 0, "updated": 1}
        assert store.count() == 2  # idempotent: still 2


def test_store_update_changes_content():
    with Store() as store:
        store.upsert_many([_rec("https://e.org/1", title="Original")])
        store.upsert_many([_rec("https://e.org/1", title="Updated")])
        rows = store.all_records()
        assert len(rows) == 1
        assert rows[0]["title"] == "Updated"
