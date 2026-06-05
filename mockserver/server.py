"""A deliberately misbehaving HTTP server for testing the pipeline.

Each endpoint reproduces a specific real-world failure mode so the test
suite can prove the pipeline handles it. Run standalone with:

    python -m mockserver.server

Endpoints
---------
/good            Clean, valid listing.
/dirty           Mixed batch: valid rows + missing fields + bad date +
                 bad URL + a duplicate. Exercises the quarantine path.
/flaky           Fails with 503 the first N times, then 200. Exercises
                 retry + backoff. State is per-process.
/timeout         Sleeps longer than a sane client timeout. Exercises the
                 timeout path. (Used mainly via the in-process harness.)
/notfound        Returns 404. Exercises non-retryable failure.
/drift           Valid HTML but with selectors that don't match — schema
                 drift. Exercises the "parsed but empty" signal.
"""

from __future__ import annotations

import time
from http.server import BaseHTTPRequestHandler, HTTPServer

GOOD_LISTING = """
<html><body>
<table id="publications">
  <tr class="pub">
    <td class="title">Quarterly Bulletin Q1</td>
    <td class="date">2026-01-15</td>
    <td class="type">Bulletin</td>
    <td class="link"><a href="https://example.org/pub/qb-q1">link</a></td>
  </tr>
  <tr class="pub">
    <td class="title">Financial Stability Review</td>
    <td class="date">2026-02-20</td>
    <td class="type">Review</td>
    <td class="link"><a href="https://example.org/pub/fsr">link</a></td>
  </tr>
</table>
</body></html>
"""

# Valid rows, a row missing its date, a row with a malformed date, a row
# with a non-URL href, and a duplicate of the first row's URL.
DIRTY_LISTING = """
<html><body>
<table id="publications">
  <tr class="pub">
    <td class="title">Good Report</td>
    <td class="date">2026-03-01</td>
    <td class="type">Report</td>
    <td class="link"><a href="https://example.org/pub/good">link</a></td>
  </tr>
  <tr class="pub">
    <td class="title">Missing Date Report</td>
    <td class="type">Report</td>
    <td class="link"><a href="https://example.org/pub/nodate">link</a></td>
  </tr>
  <tr class="pub">
    <td class="title">Bad Date Report</td>
    <td class="date">15th March 2026</td>
    <td class="type">Report</td>
    <td class="link"><a href="https://example.org/pub/baddate">link</a></td>
  </tr>
  <tr class="pub">
    <td class="title">Bad URL Report</td>
    <td class="date">2026-03-05</td>
    <td class="type">Report</td>
    <td class="link"><a href="not-a-real-url">link</a></td>
  </tr>
  <tr class="pub">
    <td class="title">Good Report Duplicate</td>
    <td class="date">2026-03-01</td>
    <td class="type">Report</td>
    <td class="link"><a href="https://example.org/pub/good">link</a></td>
  </tr>
</table>
</body></html>
"""

# Renders fine but uses a different class, so our selectors match nothing.
DRIFT_LISTING = """
<html><body>
<table id="publications">
  <tr class="publication-row">
    <td class="headline">New Layout Report</td>
    <td class="published-on">2026-04-01</td>
  </tr>
</table>
</body></html>
"""


class FlakyState:
    """Per-process counter so /flaky fails a fixed number of times."""

    fail_times = 2
    _hits = 0

    @classmethod
    def should_fail(cls) -> bool:
        cls._hits += 1
        return cls._hits <= cls.fail_times

    @classmethod
    def reset(cls) -> None:
        cls._hits = 0


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: str = "") -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if body:
            self.wfile.write(body.encode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        path = self.path.rstrip("/") or "/"

        if path == "/good":
            self._send(200, GOOD_LISTING)
        elif path == "/dirty":
            self._send(200, DIRTY_LISTING)
        elif path == "/drift":
            self._send(200, DRIFT_LISTING)
        elif path == "/flaky":
            if FlakyState.should_fail():
                self._send(503)
            else:
                self._send(200, GOOD_LISTING)
        elif path == "/timeout":
            time.sleep(10)
            self._send(200, GOOD_LISTING)
        elif path == "/notfound":
            self._send(404)
        else:
            self._send(404)

    def log_message(self, *args) -> None:  # silence noisy stderr in tests
        pass


def make_server(host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    """Create (but do not start) a server. port=0 picks a free port."""
    return HTTPServer((host, port), Handler)


if __name__ == "__main__":
    server = make_server(port=8000)
    print(f"Mock server on http://127.0.0.1:{server.server_port}")
    print("Try: /good /dirty /flaky /timeout /notfound /drift")
    server.serve_forever()
