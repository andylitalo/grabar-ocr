"""Search the Ժամագիրք's rough OCR for what a commemoration's class selects (README.md).

Reads the book's layout and the two Calfa engines' readings (``run_survey.sh``), for the
book ``GRABAR_BOOK`` names, with the repo ``.venv``:

    GRABAR_BOOK=zhamagirk GRABAR_BOOK_ROOT=runs/zhamagirk_survey/root PYTHONPATH=. \\
        <main checkout>/.venv/bin/python experiments/zhamagirk_class_survey/survey.py hits

- ``hits``: every line where either engine's text has a class stem or an element word,
  written to ``hits.tsv`` beside this file. A stem matches with the engines' look-alike
  letters (``CONFUSE``) and, for stems of ``FUZZY_MIN`` letters or more, at one edit.
- ``sheets``: the page strips around chosen hits (the line, one before, three after),
  cut from the 300-DPI render, for reading the rubric from the print.
- ``recall``: how many of the stems in the Phase 4 Ժամագիրք transcriptions the search
  finds on the same pages.
- ``sample``: a seeded random draw of the class hits filed as body text, to read from
  their strips: the rubrics the rubric filter missed.

Stdlib, Pillow, and this repo's layout and prediction readers.
"""

from __future__ import annotations

import argparse
import random
import re
import statistics
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from dev.line_review import layout, storage
from dev.lineseg_survey import common as seg
from dev.ocr_eval import common

HERE = Path(__file__).resolve().parent
HITS = HERE / "hits.tsv"
ENGINES = {"T": "tess-calfa-n", "P": "paddle-calfa-tiny"}

# Class stems (the brief) and the extra words, read only in rubrics and headings (the
# maintainer, 2026-12-24).
CLASSES: dict[str, tuple[str, ...]] = {
    "martyr": ("վկայ", "մարտիրոս", "նահատակ"),
    "patriarch": ("հայրապետ",),
    "bishop": ("եպիսկոպոս",),
    "vardapet": ("վարդապետ",),
    "translator": ("թարգման",),
    "hermit": ("ճգնաւոր", "միայնակեաց", "անապատական"),
    "virgin": ("կոյս", "կուսան"),
    "prophet": ("մարգարէ",),
    "apostle": ("առաքել",),
    "forefather": ("նահապետ", "նախահար"),
    "angel": ("հրեշտակ",),
    "righteous": ("արդար",),
    "departed": ("ննջեցել", "հանգստ"),
}
EXTRA: dict[str, tuple[str, ...]] = {
    "saints": ("սրբոց",),
    "common": ("հասարակ",),
    "women": ("կանանց",),
    "king": ("թագաւոր",),
    "council": ("ժողով",),
    "illuminator": ("լուսաւորչ",),
    "unmercenary": ("անարծաթ",),
    "hripsimian": ("հռիփսիմ",),
}
ELEMENTS: dict[str, tuple[str, ...]] = {
    "proclamation": ("քարոզ",),
    "prayer": ("աղօթք",),
    "litany": ("մաղթանք",),
    "mesedi": ("մեսեդի",),
    "trisagion": ("սուրբ աստուած",),
    "blessing": ("օրհնութիւն",),
    "lord_of_heaven": ("տէր յերկնից",),
    "dismissal": ("արձակ", "պահպան"),
}
GROUPS = {"class": CLASSES, "extra": EXTRA, "element": ELEMENTS}

# The engines' look-alike letters (the Ճաշոց pilot's list; this book is set in Bolorgir, the
# Տօնացոյց's type): a letter of a stem matches any of its set.
CONFUSE = ("զղ", "գդ", "բք", "ատս")
FUZZY_MIN = 8  # letters: a stem this long also matches at one edit (insert, drop, swap);
# shorter ones at one edit match ordinary words (մարգարէ ~ մարդասէր)
# Lines. A rubric is small type: DENSE times the page's median letters per pixel of width,
# or DENSE_SMALL times it in a box shorter than SMALL_H of the page's median line (the
# small labels, «Մարտիրոսաց։»). On the probe's 7 pages every small-type line is above
# 1.24 and every body line below 1.24. A heading is a line of one or two words less than
# HEADING_W of the page's median line width, or all capitals.
DENSE = 1.24
DENSE_SMALL = 1.15
SMALL_H = 0.9
HEADING_WORDS = 2
HEADING_W = 0.5
ABBR = "\u055f"  # the abbreviation mark (պատիւ)

_SIMILAR = {c: set(s) for s in CONFUSE for c in s}


def _same(a: str, b: str) -> bool:
    return a == b or b in _SIMILAR.get(a, ())


def normalize(text: str) -> tuple[str, list[int]]:
    """``text`` as the search reads it, and each kept character's index in ``text``:
    lowercase NFC, the apostrophes and the epenthetic ը dropped (no stem has one), and a
    word broken at the line's end by a hyphen joined to the next line by the caller."""
    text = unicodedata.normalize("NFC", text)
    out, where = [], []
    for i, c in enumerate(text.lower()):
        if c in "ը՚'’" + ABBR:
            continue
        out.append(c)
        where.append(i)
    return "".join(out), where


def _pattern(stem: str) -> re.Pattern:
    return re.compile(
        "".join(
            f"[{''.join(sorted(_SIMILAR[c]))}]" if c in _SIMILAR else re.escape(c) for c in stem
        )
    )


def _within_one(stem: str, window: str) -> tuple[int, int] | None:
    """The span of ``window`` that is ``stem`` at one edit or less (Sellers' approximate
    substring match, look-alike letters free), the cheapest and then the first."""
    m = len(stem)
    prev, pstart = list(range(m + 1)), [0] * (m + 1)
    best = None
    for j in range(1, len(window) + 1):
        cur, cstart = [0], [j]
        for k in range(1, m + 1):
            sub = prev[k - 1] + (0 if _same(stem[k - 1], window[j - 1]) else 1)
            ins, dele = prev[k] + 1, cur[k - 1] + 1
            v = min(sub, ins, dele)
            cur.append(v)
            cstart.append(pstart[k - 1] if v == sub else pstart[k] if v == ins else cstart[k - 1])
        if cur[m] <= 1 and (best is None or cur[m] < best[0]):
            best = (cur[m], cstart[m], j)
        prev, pstart = cur, cstart
    return (best[1], best[2]) if best else None


def find(stem: str, text: str) -> list[tuple[int, int, str]]:
    """``(start, end, how)`` of each match of ``stem`` in the normalized ``text``:
    ``exact`` with look-alike letters, else ``fuzzy`` (one edit, long stems only). A
    match at one edit keeps one half of the stem whole, so only the places where a half
    matches exactly are tried."""
    m = len(stem)
    exact = [
        (x.start(), x.start() + m, "exact")
        for x in re.finditer(f"(?=({_pattern(stem).pattern}))", text)
    ]
    if m < FUZZY_MIN:
        return exact
    half = m // 2
    tries = set()
    for x in re.finditer(f"(?={_pattern(stem[:half]).pattern})", text):
        tries.add(max(0, x.start() - 1))
    for x in re.finditer(f"(?={_pattern(stem[half:]).pattern})", text):
        tries.add(max(0, x.start() - half - 1))
    spans = list(exact)
    fuzzy = []
    for a in sorted(tries):
        span = _within_one(stem, text[a : a + m + 2])
        if span is None:
            continue
        s, e = a + span[0], a + span[1]
        if not any(p < e and s < q for p, q, _ in spans):
            spans.append((s, e, "fuzzy"))
            fuzzy.append((s, e, "fuzzy"))
    return exact + fuzzy


@dataclass
class Line:
    id: str
    region: str
    bbox: list[float]
    kind: str  # rubric, heading or text


def classify(lines: list[dict], texts: dict[str, str]) -> list[Line]:
    """Each line of a page with its kind, from its box and its reading (``texts``:
    region -> the longer engine reading)."""
    if not lines:
        return []

    def letters(t: str) -> int:
        return sum(ch.isalpha() for ch in t)

    hs = [ln["bbox"][3] - ln["bbox"][1] for ln in lines]
    ws = [max(1.0, ln["bbox"][2] - ln["bbox"][0]) for ln in lines]
    ds = [letters(texts.get(ln["region"], "")) / w for ln, w in zip(lines, ws)]
    med_h = statistics.median(hs)
    med_w = statistics.median(ws)
    med_d = statistics.median([d for d in ds if d > 0] or [1.0])
    out = []
    for ln, h, w, d in zip(lines, hs, ws, ds):
        t = texts.get(ln["region"], "")
        alpha = [c for c in t if c.isalpha()]
        if d >= DENSE * med_d or (d >= DENSE_SMALL * med_d and h < SMALL_H * med_h):
            kind = "rubric"
        elif (0 < len(t.split()) <= HEADING_WORDS and w < HEADING_W * med_w) or (
            len(alpha) >= 3 and all(c.isupper() for c in alpha)
        ):
            kind = "heading"
        else:
            kind = "text"
        out.append(Line(ln["id"], ln["region"], ln["bbox"], kind))
    return out


def page_hits(page: int, readings: dict[str, dict[str, str]]) -> list[dict]:
    """The page's hits: one per line and term, the engines that found it and how."""
    rec = layout.page_record(page)
    lines = rec["lines"] if rec else []
    if not lines:
        return []
    longer = {
        ln["region"]: max((readings[e].get(ln["region"], "") for e in ENGINES), key=len)
        for ln in lines
    }
    info = classify(lines, longer)
    printed = (rec.get("page_number") or {}).get("value") or ""
    found: dict[tuple[int, str, str], dict] = {}
    for e in ENGINES:
        # the page as one stream, a hyphen at a line's end joining the word to the next line
        stream, owner = [], []
        for i, ln in enumerate(lines):
            raw = readings[e].get(ln["region"], "")
            norm, _ = normalize(raw)
            norm = norm.strip()
            joined = bool(re.search(r"[-֊]$", norm))
            norm = re.sub(r"[-֊]$", "", norm)
            stream.append(norm + ("" if joined else " "))
            owner.extend([i] * len(stream[-1]))
        text = "".join(stream)
        matches = [
            (s, end, how, group, term, stem)
            for group, terms in GROUPS.items()
            for term, stems in terms.items()
            for stem in stems
            for s, end, how in find(stem, text)
        ]
        exact = [(s, end, term) for s, end, how, _, term, _ in matches if how == "exact"]
        for s, end, how, group, term, stem in matches:
            # a stem inside a longer word's stem is that word (արդար in մարգարէ, with the
            # look-alike letters)
            if any(a <= s and end <= b and b - a > end - s and t != term for a, b, t in exact):
                continue
            key = (owner[s], group, term)
            hit = found.setdefault(key, {"how": how, "engines": set(), "stem": stem})
            hit["engines"].add(e)
            if how == "exact":
                hit["how"] = "exact"
    rows = []
    for (i, group, term), hit in sorted(found.items()):
        ln = info[i]
        if group != "class" and ln.kind == "text":
            continue  # extra words and element words count only in rubrics and headings
        rows.append(
            {
                "line": ln.id.removeprefix("p"),
                "printed": printed,
                "kind": ln.kind,
                "group": group,
                "term": term,
                "stem": hit["stem"],
                "match": hit["how"],
                "engines": "".join(e for e in ENGINES if e in hit["engines"]),
                "tess": readings["T"].get(ln.region, ""),
                "paddle": readings["P"].get(ln.region, ""),
            }
        )
    # an abbreviated word in a rubric or heading: the stems may hide under its mark
    for ln in info:
        if ln.kind == "text":
            continue
        for e in ENGINES:
            if ABBR in readings[e].get(ln.region, ""):
                rows.append(
                    {
                        "line": ln.id.removeprefix("p"),
                        "printed": printed,
                        "kind": ln.kind,
                        "group": "abbr",
                        "term": "abbreviation",
                        "stem": ABBR,
                        "match": "abbr",
                        "engines": e,
                        "tess": readings["T"].get(ln.region, ""),
                        "paddle": readings["P"].get(ln.region, ""),
                    }
                )
                break
    return rows


COLUMNS = ("line", "printed", "kind", "group", "term", "stem", "match", "engines", "tess", "paddle")


def load_readings() -> dict[str, dict[str, str]]:
    common.use_set("book")
    out = {}
    for k, engine in ENGINES.items():
        rec = common.load_predictions(engine)
        if not rec:
            sys.exit(f"no {engine} readings in {common.PREDICTIONS_DIR}: run run_survey.sh first")
        out[k] = rec["lines"]
    return out


def cmd_hits(args: argparse.Namespace) -> None:
    readings = load_readings()
    pages = storage.list_pages()
    rows = [r for p in pages for r in page_hits(p, readings)]
    head = (
        "# Ժամագիրք class survey hits (experiments/zhamagirk_class_survey/survey.py hits): "
        f"{len(pages)} pages, unreviewed layout; line = scan page.line\n"
    )
    clean = [{k: str(r[k]).replace("\t", " ") for k in COLUMNS} for r in rows]
    HITS.write_text(
        head
        + "\t".join(COLUMNS)
        + "\n"
        + "".join("\t".join(r[k] for k in COLUMNS) + "\n" for r in clean),
        encoding="utf-8",
    )
    by = Counter((r["group"], r["kind"]) for r in rows)
    print(f"{len(rows)} hits on {len(pages)} pages -> {HITS.name}")
    for (g, k), n in sorted(by.items()):
        print(f"  {g:8} {k:8} {n}")


def read_hits() -> list[dict]:
    rows = [x for x in HITS.read_text(encoding="utf-8").splitlines() if not x.startswith("#")]
    cols = rows[0].split("\t")
    return [dict(zip(cols, x.split("\t"))) for x in rows[1:]]


def strip(line_id: str, before: int = 1, after: int = 3):
    """The hit's column on the page from ``before`` lines above it to ``after`` below,
    cut from the render."""
    from PIL import Image

    page = int(line_id.split(".")[0])
    lines = layout.page_record(page)["lines"]
    me = next(ln for ln in lines if ln["id"].removeprefix("p") == line_id)
    x1, _, x2, _ = me["bbox"]
    col = [ln for ln in lines if ln["bbox"][0] < x2 and x1 < ln["bbox"][2]]
    i = col.index(me)
    near = col[max(0, i - before) : i + after + 1]
    cx1 = min(ln["bbox"][0] for ln in col) - 15
    cx2 = max(ln["bbox"][2] for ln in col) + 15
    y1 = min(ln["bbox"][1] for ln in near) - 8
    y2 = max(ln["bbox"][3] for ln in near) + 8
    img = Image.open(seg.render_path(page)).convert("L")
    return img.crop(
        (int(max(0, cx1)), int(max(0, y1)), int(min(img.width, cx2)), int(min(img.height, y2)))
    )


def cmd_sheets(args: argparse.Namespace) -> None:
    from PIL import Image, ImageDraw, ImageFont

    ids = [x.split()[0] for x in Path(args.ids).read_text().splitlines() if x.strip()]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    for n in range(0, len(ids), args.per):
        parts = []
        for lid in ids[n : n + args.per]:
            im = strip(lid, args.before, args.after)
            im = im.resize((args.width, max(1, int(im.height * args.width / im.width))))
            cap = Image.new("L", (args.width, 36), 255)
            ImageDraw.Draw(cap).text((6, 2), lid, fill=0, font=font)
            parts += [cap, im]
        sheet = Image.new("L", (args.width, sum(p.height for p in parts)), 255)
        y = 0
        for p in parts:
            sheet.paste(p, (0, y))
            y += p.height
        path = out / f"sheet_{n // args.per + 1:03d}.png"
        sheet.save(path)
        print(path)


def _transcribed(page_dir: Path) -> str:
    return " ".join(
        p.read_text(encoding="utf-8").strip() for p in sorted(page_dir.glob("line_*.txt"))
    )


def _stream(texts: list[str]) -> str:
    parts = []
    for t in texts:
        norm = normalize(t)[0].strip()
        joined = bool(re.search(r"[-֊]$", norm))
        parts.append(re.sub(r"[-֊]$", "", norm) + ("" if joined else " "))
    return "".join(parts)


def cmd_recall(args: argparse.Namespace) -> None:
    from grabar_shared.stats import clopper_pearson_lower

    readings = load_readings()
    stems = [s for terms in (CLASSES, ELEMENTS) for ss in terms.values() for s in ss]
    tot = Counter()
    for page in args.pages:
        d = Path(args.transcriptions) / f"page_{page:04d}"
        if not d.is_dir():
            print(f"p{page}: no transcription in {d}")
            continue
        truth = _stream([p.read_text(encoding="utf-8") for p in sorted(d.glob("line_*.txt"))])
        lines = layout.page_record(page)["lines"]
        got = {e: _stream([readings[e].get(ln["region"], "") for ln in lines]) for e in ENGINES}
        for stem in stems:
            n = len([1 for _, _, h in find(stem, truth) if h == "exact"])
            if not n:
                continue
            ex = {e: len([1 for _, _, h in find(stem, got[e]) if h == "exact"]) for e in ENGINES}
            fz = {e: len(find(stem, got[e])) for e in ENGINES}
            tot["n"] += n
            tot["exact_union"] += min(n, max(ex.values()))
            tot["any_union"] += min(n, max(fz.values()))
            for e in ENGINES:
                tot[f"exact_{e}"] += min(n, ex[e])
            if max(fz.values()) < n:
                print(f"p{page}: {stem} {n} in the transcription, found {max(fz.values())}")
    n = tot["n"]
    print(f"{n} stem occurrences in the transcriptions of pp.{', '.join(map(str, args.pages))}")
    for k in ("exact_T", "exact_P", "exact_union", "any_union"):
        lo = clopper_pearson_lower(tot[k], n, 0.05) if n else 0.0
        print(f"  {k:12} {tot[k]}/{n} = {tot[k] / n if n else 0:.3f} (95% lower {lo:.3f})")


def cmd_sample(args: argparse.Namespace) -> None:
    rows = [r for r in read_hits() if r["group"] == "class" and r["kind"] == "text"]
    lines = sorted({r["line"] for r in rows})
    pick = sorted(random.Random(args.seed).sample(lines, min(args.n, len(lines))))
    Path(args.out).write_text("".join(f"{x}\n" for x in pick))
    print(f"{len(pick)} of {len(lines)} body-text class lines -> {args.out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hits")
    s = sub.add_parser("sheets")
    s.add_argument("ids", help="a file of line ids (scan page.line), one a line")
    s.add_argument("out", help="a directory for the sheets")
    s.add_argument("--per", type=int, default=6, help="strips a sheet")
    s.add_argument("--width", type=int, default=1100)
    s.add_argument("--before", type=int, default=1)
    s.add_argument("--after", type=int, default=3)
    r = sub.add_parser("recall")
    r.add_argument(
        "transcriptions",
        help="the Phase 4 dataset (data/phase4_dataset of the main checkout, gitignored)",
    )
    r.add_argument("--pages", type=int, nargs="+", default=[200, 251, 300, 335, 451])
    m = sub.add_parser("sample")
    m.add_argument("out")
    m.add_argument("--n", type=int, default=60)
    m.add_argument("--seed", type=int, default=20261224)
    args = ap.parse_args()
    {"hits": cmd_hits, "sheets": cmd_sheets, "recall": cmd_recall, "sample": cmd_sample}[args.cmd](
        args
    )


if __name__ == "__main__":
    main()
