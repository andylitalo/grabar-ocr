"""Verify every pilot page's `paddle-filled` lines unchanged: the layout, with no review.

Run from the pilot root (``setup_root.py``), with the repo ``.venv`` (OpenCV for the
materializer's unclip):

    cd runs/chashots_pilot/root
    PYTHONPATH=. <main checkout>/.venv/bin/python <this file>

Each page goes unreviewed -> fixed -> verified with no ops, as a reviewer pressing the two
buttons would. That mints line ids and writes ``data/verified_lines/`` and
``data/regions/`` in the pilot root: the layout every later step reads (review option (b),
before any flagging).
"""

from __future__ import annotations

from dev.line_review import storage


def main() -> None:
    storage.write_manifest(storage.current_baseline_hashes())
    for page in storage.list_pages():
        if storage.load_review(page)["status"] == "verified":
            continue
        storage.set_status(page, "fixed")
        storage.set_status(page, "verified")
        n = len(storage.verified_path(page).read_text(encoding="utf-8").split('"id"')) - 1
        print(f"page {page}: verified, {n} lines")


if __name__ == "__main__":
    main()
