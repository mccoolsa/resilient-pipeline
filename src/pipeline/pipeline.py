"""Pipeline orchestrator: fetch -> parse -> validate -> store.

This is the only module that knows about all four layers. It produces a
structured ``PipelineResult`` so a caller (or a test) can assert on
exactly what happened: how many records were stored, how many were
quarantined and why, and whether the run completed.

A partial failure (some bad rows) is a *successful* run with quarantined
records — not a crash. Only an unrecoverable fetch failure aborts.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .fetcher import Fetcher, FetchError
from .models import QuarantinedRecord, validate_records
from .parser import parse_listing
from .store import Store

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    fetched: bool = False
    parsed_count: int = 0
    stored: dict[str, int] = field(default_factory=lambda: {"inserted": 0, "updated": 0})
    quarantined: list[QuarantinedRecord] = field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def run_pipeline(url: str, fetcher: Fetcher, store: Store) -> PipelineResult:
    result = PipelineResult()

    try:
        html = fetcher.fetch(url)
    except FetchError as exc:
        # Unrecoverable: we never got data. Report and stop — do NOT
        # write anything, so a fetch failure can never corrupt the store.
        result.error = str(exc)
        logger.error("Pipeline aborted: %s", exc)
        return result

    result.fetched = True

    raw_items = parse_listing(html)
    result.parsed_count = len(raw_items)

    clean, quarantined = validate_records(raw_items)
    result.quarantined = quarantined

    if quarantined:
        logger.info(
            "%d of %d records quarantined", len(quarantined), len(raw_items)
        )

    result.stored = store.upsert_many(clean)
    return result
