"""Data models and the validation gate.

This module defines the canonical shape of a record and the rules that
decide whether a scraped item is trustworthy enough to persist. Nothing
should reach storage without passing through `validate_records`.

Design notes
------------
* We separate the *raw* dict the parser produces from the *validated*
  `Record`. The parser is allowed to be sloppy; the validator is strict.
  This boundary is where data integrity is enforced.
* Bad records are not silently dropped. They are returned in a separate
  "quarantine" list with a reason, so a reviewer can audit *why* data was
  rejected rather than wondering where it went.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, ValidationError, field_validator


class Record(BaseModel):
    """A single validated publication record.

    The schema is deliberately strict: a missing title, an unparseable
    date, or a malformed URL is a validation failure, not a warning.
    """

    title: str = Field(min_length=1, max_length=500)
    published: date
    doc_type: str = Field(min_length=1, max_length=100)
    url: HttpUrl

    @field_validator("title", "doc_type", mode="before")
    @classmethod
    def _strip_whitespace(cls, v: Any) -> Any:
        # Normalise whitespace so " Report " and "Report" don't count as
        # two different values during dedup. Integrity = consistency.
        if isinstance(v, str):
            return " ".join(v.split())
        return v

    @field_validator("published", mode="before")
    @classmethod
    def _parse_date(cls, v: Any) -> Any:
        # Accept ISO strings as well as date objects. Anything else fails
        # loudly via the normal pydantic error path.
        if isinstance(v, str):
            return datetime.strptime(v.strip(), "%Y-%m-%d").date()
        return v

    @property
    def record_id(self) -> str:
        """Stable, content-derived identity used for deduplication and
        idempotent upserts.

        Keyed on URL because the URL is the natural primary key for a
        publication. If two scraped items share a URL they are the same
        record, even if a title was edited upstream.
        """
        return hashlib.sha256(str(self.url).encode("utf-8")).hexdigest()[:16]


class QuarantinedRecord(BaseModel):
    """A record that failed validation, kept for auditability."""

    raw: dict[str, Any]
    reason: str


def validate_records(
    raw_items: list[dict[str, Any]],
) -> tuple[list[Record], list[QuarantinedRecord]]:
    """Validate and deduplicate raw items.

    Returns
    -------
    (clean, quarantined)
        ``clean`` is deduplicated and schema-valid.
        ``quarantined`` holds everything rejected, each with a reason.

    The function never raises on bad data — it routes it. This is what
    lets the pipeline keep running through a partially corrupt batch
    instead of crashing on the first bad row.
    """
    clean: list[Record] = []
    quarantined: list[QuarantinedRecord] = []
    seen_ids: set[str] = set()

    for raw in raw_items:
        try:
            record = Record(**raw)
        except ValidationError as exc:
            # Compact the error into a single human-readable reason.
            reasons = "; ".join(
                f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
                for e in exc.errors()
            )
            quarantined.append(QuarantinedRecord(raw=raw, reason=reasons))
            continue
        except TypeError as exc:
            # raw wasn't even a mapping of the expected fields.
            quarantined.append(QuarantinedRecord(raw=raw, reason=str(exc)))
            continue

        if record.record_id in seen_ids:
            quarantined.append(
                QuarantinedRecord(
                    raw=raw,
                    reason=f"duplicate of record_id {record.record_id}",
                )
            )
            continue

        seen_ids.add(record.record_id)
        clean.append(record)

    return clean, quarantined
