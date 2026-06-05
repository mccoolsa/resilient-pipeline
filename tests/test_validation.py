"""Tests for the validation gate (no network needed)."""

from pipeline.models import Record, validate_records


def test_valid_record_passes():
    raw = {
        "title": "  Spaced  Title ",
        "published": "2026-01-15",
        "doc_type": "Report",
        "url": "https://example.org/a",
    }
    clean, quarantined = validate_records([raw])
    assert len(clean) == 1
    assert not quarantined
    # whitespace normalised
    assert clean[0].title == "Spaced Title"


def test_missing_field_is_quarantined_with_reason():
    raw = {"title": "No Date", "doc_type": "Report", "url": "https://example.org/a"}
    clean, quarantined = validate_records([raw])
    assert not clean
    assert len(quarantined) == 1
    assert "published" in quarantined[0].reason


def test_bad_date_is_quarantined():
    raw = {
        "title": "Bad Date",
        "published": "15th March",
        "doc_type": "Report",
        "url": "https://example.org/a",
    }
    clean, quarantined = validate_records([raw])
    assert not clean
    assert len(quarantined) == 1


def test_bad_url_is_quarantined():
    raw = {
        "title": "Bad URL",
        "published": "2026-01-15",
        "doc_type": "Report",
        "url": "not-a-url",
    }
    clean, quarantined = validate_records([raw])
    assert not clean
    assert "url" in quarantined[0].reason


def test_duplicate_by_url_is_quarantined():
    raw = {
        "title": "A",
        "published": "2026-01-15",
        "doc_type": "Report",
        "url": "https://example.org/same",
    }
    dup = {**raw, "title": "A (edited title)"}
    clean, quarantined = validate_records([raw, dup])
    assert len(clean) == 1
    assert len(quarantined) == 1
    assert "duplicate" in quarantined[0].reason


def test_record_id_is_stable_and_url_keyed():
    a = Record(title="X", published="2026-01-01", doc_type="R", url="https://e.org/x")
    b = Record(title="Y", published="2026-02-02", doc_type="R", url="https://e.org/x")
    # Same URL => same identity, regardless of other fields.
    assert a.record_id == b.record_id


def test_partial_batch_keeps_good_drops_bad():
    raws = [
        {"title": "Good", "published": "2026-01-01", "doc_type": "R", "url": "https://e.org/1"},
        {"title": "Bad", "published": "nope", "doc_type": "R", "url": "https://e.org/2"},
    ]
    clean, quarantined = validate_records(raws)
    assert len(clean) == 1
    assert len(quarantined) == 1
