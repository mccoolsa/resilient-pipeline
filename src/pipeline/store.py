"""Idempotent storage for validated records.

Uses SQLite so the demo has zero external infrastructure but still shows
real upsert semantics. The key property: running the pipeline twice over
the same source produces the same database state. Re-running is safe.

Idempotency is achieved with ``INSERT ... ON CONFLICT(record_id) DO
UPDATE``. The ``record_id`` (content-derived, see models.py) is the
primary key, so the same publication can never be stored twice.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import Record


class Store:
    def __init__(self, db_path: str | Path = ":memory:"):
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS publications (
                record_id   TEXT PRIMARY KEY,
                title       TEXT NOT NULL,
                published   TEXT NOT NULL,
                doc_type    TEXT NOT NULL,
                url         TEXT NOT NULL UNIQUE,
                updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.commit()

    def upsert_many(self, records: list[Record]) -> dict[str, int]:
        """Insert or update records. Returns counts of inserted vs updated.

        Distinguishing inserts from updates lets the pipeline report
        *change* over time — which is the whole point of re-running a
        tracker rather than just re-downloading everything.
        """
        inserted = 0
        updated = 0
        for r in records:
            existing = self._conn.execute(
                "SELECT 1 FROM publications WHERE record_id = ?", (r.record_id,)
            ).fetchone()

            self._conn.execute(
                """
                INSERT INTO publications
                    (record_id, title, published, doc_type, url, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(record_id) DO UPDATE SET
                    title=excluded.title,
                    published=excluded.published,
                    doc_type=excluded.doc_type,
                    url=excluded.url,
                    updated_at=datetime('now')
                """,
                (
                    r.record_id,
                    r.title,
                    r.published.isoformat(),
                    r.doc_type,
                    str(r.url),
                ),
            )
            if existing:
                updated += 1
            else:
                inserted += 1

        self._conn.commit()
        return {"inserted": inserted, "updated": updated}

    def count(self) -> int:
        return self._conn.execute(
            "SELECT COUNT(*) FROM publications"
        ).fetchone()[0]

    def all_records(self) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM publications ORDER BY published DESC"
        ).fetchall()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
