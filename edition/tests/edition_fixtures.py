"""A small book for the edition's tests: a layout, sections, sources and a release."""

from __future__ import annotations

import json
from pathlib import Path

RELEASE = {"name": "machine-draft-1", "kind": "draft", "at": "2026-12-15T15:23:43.782Z"}

# page -> (printed number, the lines' texts); None: the release has no text for it
PAGES: dict[int, tuple[str | None, list[str | None]]] = {
    10: ("6", ["Իսկ զկնի պատարագին՝", "շարական դձ․ Զկնի՝ սաղ֊", "մոս ԻԸ․ կցորդ"]),
    11: ("7", ["Մեսե․ Աստուածածնի", "Կիր․ ԲԿ․ Չորրորդ։"]),
    12: (None, [None, None]),  # a table the release leaves out, as p.641
}
SECTIONS = [
    ("p10/aaaaaaaaaaaaaaaa", "I", "front", "p10.001", "p10.002", 2),
    ("p10/bbbbbbbbbbbbbbbb", "I", "", "p10.003", "p11.002", 3),
    ("p12/cccccccccccccccc", "back_matter", "table", "p12.001", "p12.002", 2),
]


def line_id(page: int, i: int) -> str:
    return f"p{page}.{i:03d}"


HEADS = {10: ["p10.001"]}  # section_heads: a heading line
RETIRED = {10: {"p10.004": {"superseded_by": []}},  # deleted outright
           11: {"p11.003": {"superseded_by": ["p11.001", "p11.002"]}}}  # split


def boundary(page: int, i: int, x: float = 10.0) -> list[list[float]]:
    y = 100 * i
    return [[x, y], [500.0, y], [500.0, y + 40.5], [x, y + 40.5]]


def write_layout(root: Path) -> Path:
    d = root / "verified_lines"
    d.mkdir()
    for page, (printed, texts) in PAGES.items():
        lines = []
        for i, _ in enumerate(texts, 1):
            y = 100 * i
            lines.append({
                "id": line_id(page, i), "order": i, "region": f"p{page}/{i:016x}",
                "key": f"line_{i:03d}",
                "boundary": [[10.0, y], [500.0, y], [500.0, y + 40.5], [10.0, y + 40.5]],
                "baseline": [[10.0, y + 30], [500.0, y + 30]], "baseline_source": "synthetic",
                "bbox": [10.0, y, 500.0, y + 40.5], "source": "hyocr-paddle",
                "derived_from": [f"line_{i:03d}"], "initial": None,
            })
        rec = {
            "page": page, "baseline": {}, "verified_at": "2026-11-18T00:00:00+00:00",
            "render": {"width": 600, "height": 900},
            "page_number": {"value": printed, "box": [0, 0, 1, 1]} if printed else None,
            "section_titles": [], "section_heads": HEADS.get(page, []), "lines": lines,
            "retired": RETIRED.get(page, {}),
        }
        (d / f"page_{page}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return d


# one section for pages 10-11, so the hyphen of p10.002 stands inside a unit
ONE_SECTION = [
    ("p10/aaaaaaaaaaaaaaaa", "I", "front", "p10.001", "p11.002", 5),
    ("p12/cccccccccccccccc", "back_matter", "table", "p12.001", "p12.002", 2),
]


def write_sections(root: Path, sections: list[tuple] = SECTIONS) -> Path:
    p = root / "sections.csv"
    rows = ["section,volume,key,opened_by,first_page,last_page,first_line,last_line,lines"]
    for sid, vol, key, first, last, n in sections:
        rows.append(f"{sid},{vol},{key},named,0,0,{first},{last},{n}")
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return p


def write_sources(root: Path) -> Path:
    p = root / "sources.json"
    p.write_text(json.dumps({
        "format": "grabar-edition sources", "version": 1,
        "sources": [{"source_id": "J1915", "default": True, "title": "A test printing",
                     "layout": "review-2026", "license": "CC BY-NC 4.0",
                     "license_url": "https://creativecommons.org/licenses/by-nc/4.0/",
                     "credit": "us"}],
    }, ensure_ascii=False), encoding="utf-8")
    return p


def _texts() -> dict[str, str]:
    return {line_id(p, i): t for p, (_, ts) in PAGES.items() for i, t in enumerate(ts, 1)
            if t is not None}


def write_export(root: Path, release: dict = RELEASE, status: str = "machine",
                 moved: dict[str, str] | None = None) -> Path:
    """``moved``: line id -> the region the release reads it from (a bad-crop fix)."""
    moved = moved or {}
    d = root / "export"
    d.mkdir()
    texts = _texts()
    for page, (printed, ts) in PAGES.items():
        header = {"format": "grabar-ocr corrections", "version": 1, "layout": "review-2026",
                  "page": page, "page_number": printed, "release": release,
                  "geometry": f"data/regions/page_{page}.json"}
        rows = [header]
        for i, t in enumerate(ts, 1):
            lid = line_id(page, i)
            if lid in texts:
                rows.append({"region": moved.get(lid, f"p{page}/{i:016x}"), "line_id": lid,
                             "prefill": {"engine": "consensus", "text": t},
                             "final": {"text": t, "status": status}})
        # a retired region: not a line of the release
        rows.append({"region": f"p{page}/{99:016x}", "line_id": line_id(page, 99),
                     "successor": f"p{page}/{1:016x}"})
        (d / f"page_{page}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (d / "certainty.json").write_text(json.dumps(
        {"release": release, "book": {"lines": len(texts)}}), encoding="utf-8")
    return d


def write_draft_book(root: Path, release: dict = RELEASE) -> tuple[Path, Path]:
    texts = _texts()
    book = root / "book.md"
    out = ["# a draft", "", f"Release `{release['name']}`, exported {release['at'][:10]}.", ""]
    for page, _ in PAGES.items():
        out += [f"## page {page}", ""]
        out += [f"{lid}\t{t}" for lid, t in texts.items() if lid.startswith(f"p{page}.")]
    book.write_text("\n".join(out) + "\n", encoding="utf-8")
    cert = root / "certainty.json"
    cert.write_text(json.dumps({"release": release, "book": {"lines": len(texts)}}),
                    encoding="utf-8")
    return book, cert


def write_regions(root: Path, regions: dict[str, list[list[float]]]) -> Path:
    """A region store holding ``regions`` (region id -> boundary)."""
    d = root / "regions"
    d.mkdir()
    by_page: dict[int, dict] = {}
    for rid, b in regions.items():
        by_page.setdefault(int(rid.split("/")[0][1:]), {})[rid] = b
    for page, regs in by_page.items():
        (d / f"page_{page}.json").write_text(json.dumps(
            {"page": page, "render": {"width": 600, "height": 900}, "regions": regs}),
            encoding="utf-8")
    return d


def write_joins(root: Path, rulings: list[dict] = ()) -> Path:
    p = root / "joins.jsonl"
    rows = [{"format": "grabar-edition joins", "version": 1}, *rulings]
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return p
