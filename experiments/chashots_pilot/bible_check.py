"""Score the pilot's readings against the Bible, as a stand-in for typed answers.

Most of the Ճաշոց is Scripture. Each line is found in the 1895 Constantinople Bible
(arak29.org, cached by church/docs/versification-tools/scrape_arak29.py), and every stream's
reading is compared with the passage it matched. The comparison is on LETTERS and word
breaks only, so punctuation, case and the `՚ի` apostrophe are not scored.

A difference is not always an OCR error: this 1967 Jerusalem lectionary and the 1895 Bible
are different printings and differ in spelling and wording here and there. When every
stream agrees on a reading and the Bible has another, the difference is most likely the
edition's. Such lines are listed apart (``edition?``) to check by eye, and the rates are
given both with and without them.

Run from a checkout after the engines and the correctors, on the pilot's root (or another):

    GRABAR_BOOK=chashots GRABAR_BOOK_ROOT=runs/chashots_pilot/root PYTHONPATH=. \
        <main checkout>/.venv/bin/python experiments/chashots_pilot/bible_check.py \
        --arak29 ../docs/versification-tools

Writes ``runs/bible_check/lines.jsonl`` (every line: its match and each stream's distance)
under the book's root, and prints the table.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from dev.ocr_eval import common
from dev.ocr_eval.score import normalize

ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
TRIO = ("corr-gemini-4-jv4", "corr-opus-5.5-jv4-all", "corr-gpt-6.2-jv4")
FILE = re.compile(r"^t(?P<book>.+)_(?P<ch>\d+)\.htm$")
LETTER = re.compile(r"[Ա-Ֆա-և]+")
MATCH_SHARE = 0.25  # a line is Scripture if its best stream is within this share of edits
MIN_LETTERS = 12  # shorter lines (a word or two) can match anywhere


def letters(text: str) -> str:
    """Lower-case Armenian words, one space apart: ``և`` as ``եւ``, the marks written inside
    a word (``ո՛վ``, ``՚ի``: U+055A-U+055F) removed, everything else a word break."""
    text = re.sub("[\u055a-\u055f]", "", text.replace("և", "եւ"))
    return " ".join(w.lower() for w in LETTER.findall(text))


def load_bible(arak29: Path) -> tuple[list[str], list[tuple[str, int, int]]]:
    """Every verse's words in book order: (words, where each word is: book, chapter, verse)."""
    sys.path.insert(0, str(arak29))
    import parse_arak29  # noqa: E402  (church/docs/versification-tools, not in this repo)

    words: list[str] = []
    where: list[tuple[str, int, int]] = []
    for f in sorted((arak29 / "arak29_raw").glob("t*.htm")):
        m = FILE.match(f.name)
        if not m:
            continue
        for row in parse_arak29.parse_chapter(f.read_text(encoding="utf-8", errors="replace")):
            for w in letters(row["hy_text"]).split():
                words.append(w)
                where.append((m["book"], row["hy_chapter"], row["hy_verse"]))
    return words, where


def fit(line: str, text: str) -> int:
    """Edits to make ``line`` a substring of ``text`` (free start and end in ``text``)."""
    prev = [0] * (len(text) + 1)
    for i, a in enumerate(line, 1):
        cur = [i] + [0] * len(text)
        for j, b in enumerate(text, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b))
        prev = cur
    return min(prev)


def locate(readings: list[str], index: dict, words: list[str]) -> int | None:
    """The word position where the line starts in the Bible, by votes of word pairs from
    every reading (the first and last words may be broken across lines, so they don't vote)."""
    votes: Counter = Counter()
    for r in readings:
        ws = r.split()
        inner = ws[1:-1] if len(ws) > 3 else ws
        start = 1 if len(ws) > 3 else 0
        for k in range(len(inner) - 1):
            for pos in index.get((inner[k], inner[k + 1]), ()):
                votes[pos - (start + k)] += 1
    if not votes:
        return None
    pos, n = votes.most_common(1)[0]
    return pos if n >= 2 else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--arak29", type=Path, required=True)
    ap.add_argument("--trio", default=",".join(TRIO), help="the correctors (comma-separated)")
    args = ap.parse_args()
    trio = tuple(t for t in args.trio.split(",") if t)
    words, where = load_bible(args.arak29)
    index: dict = defaultdict(list)
    for i in range(len(words) - 1):
        index[(words[i], words[i + 1])].append(i)

    common.use_set(common.BOOK)
    cache: dict = {}
    streams = ENGINES + trio
    preds = {s: common.by_id(common.load_predictions(s).get("lines", {}), cache) for s in streams}
    ids = sorted(set.intersection(*(set(p) for p in preds.values())),
                 key=lambda i: (int(i[1:].split(".")[0]), i))

    rows = []
    for i in ids:
        norm = {s: letters(preds[s][i]) for s in streams}
        if max(len(v.replace(" ", "")) for v in norm.values()) < MIN_LETTERS:
            continue
        pos = locate(list(norm.values()), index, words)
        if pos is None:
            continue
        n = max(len(v.split()) for v in norm.values())
        lo, hi = max(0, pos - 2), min(len(words), pos + n + 2)
        window = " ".join(words[lo:hi])
        dist = {s: fit(v, window) for s, v in norm.items()}
        best = min(dist.values())
        size = max(len(v) for v in norm.values())
        if best > MATCH_SHARE * size:
            continue
        readings = {normalize(preds[s][i]) for s in trio}
        rows.append({"id": i, "where": where[pos], "dist": dist, "letters": size,
                     "consensus": bool(trio) and len(readings) == 1,
                     "same_letters": len(set(norm.values())) == 1,
                     "readings": {s: preds[s][i] for s in streams}, "bible": window})

    out = common.REPO_ROOT / "runs" / "bible_check" / "lines.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                   encoding="utf-8")

    edition = [r for r in rows if r["same_letters"] and min(r["dist"].values()) > 0]
    print(f"{len(ids)} lines; {len(rows)} matched to Scripture "
          f"({len(rows) / len(ids):.0%}); {len(edition)} where every stream agrees and the Bible "
          "differs (edition?)\n")
    print(f"{'stream':26} {'lines off':>10} {'(not edition?)':>15} {'letter edits':>13}")
    for s in streams:
        off = sum(r["dist"][s] > 0 for r in rows)
        off2 = sum(r["dist"][s] > 0 for r in rows if r not in edition)
        ed = sum(r["dist"][s] for r in rows if r not in edition)
        tot = sum(r["letters"] for r in rows if r not in edition)
        print(f"{s:26} {off / len(rows):>10.1%} {off2 / len(rows):>15.1%} {ed / tot:>13.2%}")
    cons = [r for r in rows if r["consensus"]]
    c_off = [r for r in cons if r["dist"][trio[0]] > 0 and r not in edition]
    if cons:
        print(f"\ntrio consensus: {len(cons)} of {len(rows)} matched lines ({len(cons) / len(rows):.0%}); "
              f"{len(c_off)} of them off the Bible, not counting edition? ({len(c_off) / len(cons):.1%})")
    print(f"\nlines: {out}")


if __name__ == "__main__":
    main()
