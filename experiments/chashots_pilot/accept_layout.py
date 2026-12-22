"""Verify every page's `paddle-filled` lines unchanged: the layout, with no review.

Run from a checkout, for the book ``GRABAR_BOOK`` names, with the repo ``.venv`` (OpenCV for
the materializer's unclip):

    GRABAR_BOOK=chashots PYTHONPATH=. <main checkout>/.venv/bin/python <this file>

Each page goes unreviewed -> fixed -> verified with no ops, as a reviewer pressing the two
buttons would. That mints line ids and writes ``data/verified_lines/`` and
``data/regions/`` under the book's root: the layout every later step reads (review option (b),
before any flagging).
"""

from __future__ import annotations

from dev.line_review import storage


def pin_baseline() -> None:
    """Pin each new page's baseline (``baseline_sha256.json``). A page already pinned keeps
    its pin: one whose baseline has since changed is refused, not re-pinned, since its
    layout was verified against the pinned bytes."""
    pinned, current = storage.baseline_manifest(), storage.current_baseline_hashes()
    changed = sorted(p for p, h in pinned.items() if current.get(p) != h)
    if changed:
        raise SystemExit(f"baseline changed since it was pinned on pages {changed[:10]}: "
                         "restore it, don't re-pin")
    if set(current) - set(pinned):
        storage.write_manifest({**pinned, **current})


def main() -> None:
    pin_baseline()
    for page in storage.list_pages():
        if storage.load_review(page)["status"] == "verified":
            continue
        storage.set_status(page, "fixed")
        storage.set_status(page, "verified")
        n = len(storage.verified_path(page).read_text(encoding="utf-8").split('"id"')) - 1
        print(f"page {page}: verified, {n} lines")


if __name__ == "__main__":
    main()
