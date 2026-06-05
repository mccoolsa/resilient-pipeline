"""Parse raw HTML into candidate record dicts.

The parser is the *permissive* layer. Real-world HTML is messy: missing
fields, broken tags, extra rows, schema drift between page versions. The
parser's job is to extract what it can without crashing, and to hand
candidate dicts to the validator — which is where strictness lives.

Contract: the parser returns ``list[dict]``. It does NOT decide whether a
record is valid. A row missing its date still gets emitted (with the key
absent); the validator will quarantine it with a clear reason. This keeps
the "is this data good?" decision in exactly one place.
"""

from __future__ import annotations

import logging
from typing import Any

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def parse_listing(html: str) -> list[dict[str, Any]]:
    """Extract candidate records from a publications listing page.

    Expected structure (the "contract" with the source):

        <table id="publications">
          <tr class="pub">
            <td class="title">...</td>
            <td class="date">YYYY-MM-DD</td>
            <td class="type">...</td>
            <td class="link"><a href="...">...</a></td>
          </tr>
        </table>

    We use ``lxml`` for its tolerance of broken markup. Any row that
    doesn't fit the contract still produces a dict (with missing keys
    omitted), so the validator can report precisely what was wrong.
    """
    soup = BeautifulSoup(html, "lxml")
    rows = soup.select("tr.pub")

    if not rows:
        # Schema drift: the page rendered but our selectors matched nothing.
        # That's a signal worth logging loudly rather than returning [] silently.
        logger.warning("parse_listing: no rows matched 'tr.pub' — possible schema drift")

    records: list[dict[str, Any]] = []
    for row in rows:
        record: dict[str, Any] = {}

        if (cell := row.select_one(".title")) is not None:
            record["title"] = cell.get_text(strip=True)
        if (cell := row.select_one(".date")) is not None:
            record["published"] = cell.get_text(strip=True)
        if (cell := row.select_one(".type")) is not None:
            record["doc_type"] = cell.get_text(strip=True)
        if (link := row.select_one(".link a")) is not None:
            href = link.get("href")
            if href:
                record["url"] = href.strip()

        records.append(record)

    return records
