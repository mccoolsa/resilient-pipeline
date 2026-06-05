"""Runnable demo: starts the mock server and runs the pipeline against it.

    python demo.py

Shows a clean run and a dirty run, printing what was stored and what was
quarantined (with reasons). No external network required.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from mockserver.server import make_server  # noqa: E402
from pipeline import Fetcher, Store, run_pipeline  # noqa: E402


def main() -> None:
    server = make_server()
    host, port = server.server_address
    base = f"http://{host}:{port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    try:
        with Store() as store:
            print(f"== Clean run ({base}/good) ==")
            r1 = run_pipeline(f"{base}/good", Fetcher(), store)
            print(f"  parsed={r1.parsed_count} stored={r1.stored} "
                  f"quarantined={len(r1.quarantined)}")

            print(f"\n== Dirty run ({base}/dirty) ==")
            r2 = run_pipeline(f"{base}/dirty", Fetcher(), store)
            print(f"  parsed={r2.parsed_count} stored={r2.stored} "
                  f"quarantined={len(r2.quarantined)}")
            for q in r2.quarantined:
                title = q.raw.get("title", "<no title>")
                print(f"    - quarantined {title!r}: {q.reason}")

            print(f"\nFinal record count in store: {store.count()}")
            print("\nStored records:")
            for row in store.all_records():
                print(f"  [{row['published']}] {row['title']} ({row['doc_type']})")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
