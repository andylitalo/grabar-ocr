"""Arm C's reference: the passage each page prints, from a Grabar Bible on disk
(docs/backlog/chashots_context_test.md, section 2, "C: B plus the printed passage").

The source is arak29's 1895 Constantinople text, cached by
``church/docs/versification-tools/scrape_arak29.py`` (decision 1, maintainer 2026-12-24):
``<arak29>/arak29_raw/t<Book>_<n>.htm``, parsed by the ``parse_arak29.py`` beside it, as
``experiments/chashots_pilot/bible_check.py`` reads it. Nothing is fetched. The text stays
in its cache: the passages file names verse ranges only, and the prompt is built from the
cache when a request is made.

**From the printed citation.** A reading's heading names its book, then ``ԳԼ. <chapter>.
<verse>։`` (the chapter as a letter-numeral). The citations are read from the **machine
text** (the corrector's reading, ``gemini_engine.ruled``), never from typed answers:

1. ``citations``: each ``ԳԼ.`` citation, and its book from the words before it
   (``resolve_book``: up to ``CONTEXT_LINES`` lines back; the Gospels' ``որ ըստ …``, the
   Catholic letters' apostle, the ordinal of the Kingdoms, Corinthians, …);
2. a page continues the last citation before it. Each segment's lines are located among
   the verses from its cited verse to the book's end, by word pairs (``locate``), and kept
   when their best fit is within ``bible_check.MATCH_SHARE`` of their letters;
3. a segment with no citation resolved (none yet, or an unknown book) is located in the
   whole Bible instead, and its ranges are marked ``found: text``;
4. the verses located are grouped into runs (a gap over ``GAP_VERSES`` starts a new one,
   as when the book prints excerpts), each padded by ``PAD_VERSES`` either side.

    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run passages
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from experiments.chashots_pilot.bible_check import MATCH_SHARE, MIN_LETTERS, fit, letters

FORMAT, VERSION = "grabar-ocr chashots context passages", 1
CONTEXT_LINES = 3  # lines before a citation's that may hold its heading
GAP_VERSES = 3  # verses between two located lines that still make one run
PAD_VERSES = 1  # verses added either side of a run
FILE = re.compile(r"^t(?P<book>.+)_(?P<ch>\d+)\.htm$")

# --- the citation ----------------------------------------------------------------------

# letter-numerals, from armenian-lectionary dev/volume_one_readings.py (``_ARM_DIGITS``,
# ``arm_to_int``; Apache-2.0), as docs/backlog/bible_verse_lookup.md's decision 7 suggests
_ARM_DIGITS = {
    "Ա": 1, "Բ": 2, "Գ": 3, "Դ": 4, "Ե": 5, "Զ": 6, "Է": 7, "Ը": 8, "Թ": 9,
    "Ժ": 10, "Ի": 20, "Լ": 30, "Խ": 40, "Ծ": 50, "Կ": 60, "Հ": 70, "Ձ": 80, "Ղ": 90,
    "Ճ": 100, "Մ": 200, "Յ": 300, "Ն": 400, "Շ": 500, "Ո": 600, "Չ": 700, "Պ": 800,
    "Ջ": 900, "Ռ": 1000,
}


def arm_to_int(s: str) -> int | None:
    """An additive Armenian numeral as an int; None if a glyph isn't a numeral."""
    total = 0
    for ch in s.upper():
        v = _ARM_DIGITS.get(ch)
        if v is None:
            return None
        total += v
    return total or None


CITATION = re.compile(
    r"Գ[Լլ](?:ՈՒԽ|ուխ)?\s*[.․]?\s*(?P<ch>[Ա-Ֆ]{1,4})\s*[.․]\s*(?:համար\s*)?(?P<v>\d{1,3})")

# Book names as this book's headings print them (lower case, without the prefixes յ and
# ՚ի), each the start of a word, to arak29's codes. ``{n}``: the ordinal in the heading
# (առաջին … չորրորդ), 1 if none. The Kingdoms follow the Septuagint, as arak29 does.
GOSPELS = (("մատթէոս", "Mt"), ("մարկոս", "Mk"), ("ղուկաս", "Lk"), ("յովհաննու", "Jn"))
CATHOLIC = (("յակովբ", "Jas"), ("յակոբ", "Jas"), ("պետր", "{n}Pet"), ("պետրօս", "{n}Pet"),
            ("յովհաննու", "{n}Jn"), ("յուդայ", "Jude"))
BOOKS = (
    ("գործոց", "Acts"), ("հռովմայեց", "Rom"), ("հռոմայեց", "Rom"), ("կորնթաց", "{n}Cor"),
    ("գաղատաց", "Gal"), ("եփեսաց", "Eph"), ("փիլիպպեց", "Phil"), ("փիլիպեց", "Phil"),
    ("կողոսաց", "Col"), ("թեսաղոնիկեց", "{n}Thess"), ("տիմոթէոս", "{n}Tim"),
    ("տիմոթեոս", "{n}Tim"), ("տիտոս", "Tit"), ("փիլիմոն", "Philem"), ("եբրայեց", "Heb"),
    ("ծննդոց", "Gen"), ("ելից", "Ex"), ("ղեւտաց", "Lev"), ("ղևտաց", "Lev"), ("թուոց", "Num"),
    ("օրինաց", "Deut"), ("յեսու", "Josh"), ("դատաւորաց", "Judg"), ("հռութ", "Ruth"),
    ("թագաւորութեանց", "{n}Kings"), ("մնացորդաց", "{n}Chron"), ("նէեմ", "Neh"),
    ("եսթեր", "Esther"), ("յուդիթ", "Judith"), ("տոբիթ", "Tob"), ("տովբիթ", "Tob"),
    ("մակաբայեց", "{n}Mac"), ("յովբայ", "Job"), ("յոբայ", "Job"), ("առակ", "Prov"),
    ("ժողովող", "Eccles"), ("երգոց", "Song"), ("երգոյ", "Song"), ("իմաստութ", "Wis"),
    ("սիրաք", "Sir"), ("եսայ", "Is"), ("երեմ", "Jer"), ("ողբ", "Lam"), ("բարուք", "Bar"),
    ("եզեկիէլ", "Ezek"), ("եզեկիել", "Ezek"), ("դանիէլ", "Dan"), ("դանիել", "Dan"),
    ("ովսէ", "Hos"), ("ովսեայ", "Hos"), ("ովսիայ", "Hos"), ("յովել", "Joel"),
    ("յովէլ", "Joel"), ("ամովս", "Amos"), ("աբդիու", "Obad"), ("յովնան", "Jon"),
    ("միքիա", "Mic"), ("նաւում", "Nahum"), ("ամբակում", "Hab"), ("սոփոնիա", "Zeph"),
    ("անգէ", "Hag"), ("անգեայ", "Hag"), ("զաքարիա", "Zech"), ("մաղաքիա", "Mal"),
)
ORDINALS = {"առաջին": 1, "երկրորդ": 2, "երրորդ": 3, "չորրորդ": 4}
HEADING_WORDS = 14  # the words before a citation that may name its book


def _hits(span: str, table: Sequence[tuple[str, str]]) -> list[tuple[int, str]]:
    """``(position, code)`` of each name of ``table`` that starts a word of ``span``
    (lower case), after an optional ``յ``."""
    out = []
    for stem, code in table:
        for m in re.finditer(rf"(?<!\w)(?:յ)?{stem}", span):
            out.append((m.start(), code))
    return sorted(out)


def resolve_book(context: str) -> str | None:
    """The arak29 code of the book a heading names, from the text before its citation;
    None if it names none this table knows."""
    words = context.replace("՚", " ").replace("'", " ").split()[-HEADING_WORDS:]
    span = " ".join(words).lower()
    if "աւետարան" in span:
        hits = _hits(span, GOSPELS)
    elif "կաթողիկ" in span or "կաթուղիկ" in span:
        hits = _hits(span, CATHOLIC)
    else:
        hits = _hits(span, BOOKS)
        if any(c == "Prov" for _, c in hits):  # «յԱռակաց։ Իմաստութեան» is Proverbs
            hits = [(p, c) for p, c in hits if c != "Wis"]
    if not hits:
        return None
    pos, code = hits[-1]
    if "{n}" in code:
        n = 1
        for m in re.finditer(r"(?<!\w)(?:յ)?(" + "|".join(ORDINALS) + r")", span):
            n = ORDINALS[m.group(1)]
        code = code.replace("{n}", str(n))
    return code


@dataclass(frozen=True)
class Citation:
    page: int
    index: int  # the line's place on its page, from 0
    line: str  # its line id
    book: str | None
    ch: int
    v: int


def citations(pages: Mapping[int, Sequence[dict]]) -> list[Citation]:
    """Every citation in ``pages`` (``{page: [{"id", "current"}, …]}`` in reading order),
    in book order, with its book (None when the heading names none known)."""
    out = []
    for page in sorted(pages):
        texts = [ln["current"] or "" for ln in pages[page]]
        for i, t in enumerate(texts):
            m = CITATION.search(t)
            ch = arm_to_int(m.group("ch")) if m else None
            if not m or ch is None:
                continue
            context = " ".join(texts[max(0, i - CONTEXT_LINES):i] + [t[:m.start()]])
            out.append(Citation(page, i, pages[page][i]["id"], resolve_book(context), ch,
                                int(m.group("v"))))
    return out


# --- the Bible ---------------------------------------------------------------------------


@dataclass
class Bible:
    """``{code: [(chapter, verse, text), …]}`` in order, and the chapter files read."""
    books: dict[str, list[tuple[int, int, str]]]
    files: dict[tuple[str, int], Path] = field(default_factory=dict)
    _streams: dict[str, Stream] = field(default_factory=dict, repr=False)

    def stream(self, code: str) -> Stream:
        """One book's ``Stream``, built once."""
        if code not in self._streams:
            self._streams[code] = stream(self, [code])
        return self._streams[code]


def load(arak29: Path) -> Bible:
    """The cache under ``arak29/arak29_raw``, parsed by ``arak29/parse_arak29.py``."""
    if str(arak29) not in sys.path:
        sys.path.insert(0, str(arak29))
    import parse_arak29  # noqa: E402  (church/docs/versification-tools, not in this repo)

    books: dict[str, dict[tuple[int, int], str]] = defaultdict(dict)
    files: dict[tuple[str, int], Path] = {}
    for f in sorted((arak29 / "arak29_raw").glob("t*.htm")):
        m = FILE.match(f.name)
        if not m:
            continue
        files[(m["book"], int(m["ch"]))] = f
        for row in parse_arak29.parse_chapter(f.read_text(encoding="utf-8", errors="replace")):
            books[m["book"]].setdefault((row["hy_chapter"], row["hy_verse"]), row["hy_text"])
    if not books:
        raise SystemExit(f"no arak29 chapters under {arak29 / 'arak29_raw'}")
    return Bible({b: [(c, v, t) for (c, v), t in sorted(vs.items())] for b, vs in books.items()},
                 files)


@dataclass
class Stream:
    """A run of verses, its words (``letters``) and where each word is."""
    verses: list[tuple[str, int, int]]  # (code, chapter, verse)
    words: list[str]
    verse_of: list[int]  # index into ``verses`` of each word
    index: dict[tuple[str, str], list[int]]


def stream(bible: Bible, codes: Sequence[str]) -> Stream:
    verses, words, verse_of = [], [], []
    for code in codes:
        for c, v, t in bible.books.get(code, ()):
            verses.append((code, c, v))
            for w in letters(t).split():
                words.append(w)
                verse_of.append(len(verses) - 1)
    index: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i in range(len(words) - 1):
        index[(words[i], words[i + 1])].append(i)
    return Stream(verses, words, verse_of, index)


def locate(readings: Sequence[str], s: Stream, lo: int = 0) -> int | None:
    """Where the line starts among ``s``'s words at or after word ``lo``: the votes of the
    readings' word pairs, as ``bible_check.locate`` counts them (the first and last words
    may be broken across lines, so they don't vote); None under 2 votes."""
    votes: Counter = Counter()
    for r in readings:
        ws = r.split()
        inner = ws[1:-1] if len(ws) > 3 else ws
        start = 1 if len(ws) > 3 else 0
        for k in range(len(inner) - 1):
            for pos in s.index.get((inner[k], inner[k + 1]), ()):
                if pos - (start + k) >= lo:
                    votes[pos - (start + k)] += 1
    if not votes:
        return None
    pos, n = votes.most_common(1)[0]
    return pos if n >= 2 else None


def place(readings: Sequence[str], s: Stream, lo: int = 0) -> tuple[int, int] | None:
    """The first and last verse (indexes into ``s.verses``) of a line found in ``s``, when
    its best reading fits within ``MATCH_SHARE`` of its letters; None otherwise."""
    norm = [letters(r) for r in readings if r]
    if not norm or max(len(r.replace(" ", "")) for r in norm) < MIN_LETTERS:
        return None
    pos = locate(norm, s, lo)
    if pos is None:
        return None
    n = max(len(r.split()) for r in norm)
    a, b = max(0, pos - 2), min(len(s.words), pos + n + 2)
    window = " ".join(s.words[a:b])
    if min(fit(r, window) for r in norm) > MATCH_SHARE * max(len(r) for r in norm):
        return None
    return s.verse_of[pos], s.verse_of[min(len(s.words) - 1, pos + n - 1)]


def _pad(run: tuple[int, int], s: Stream) -> tuple[int, int]:
    a, b = run
    code = s.verses[a][0]
    for _ in range(PAD_VERSES):
        if a > 0 and s.verses[a - 1][0] == code:
            a -= 1
        if b + 1 < len(s.verses) and s.verses[b + 1][0] == code:
            b += 1
    return a, b


def group(found: Sequence[tuple[int, int]], s: Stream) -> list[tuple[int, int]]:
    """Verse runs (first, last index into ``s.verses``) covering ``found``: split where the
    gap passes ``GAP_VERSES`` or the book changes, each padded by ``PAD_VERSES`` in its book."""
    marks = sorted({i for a, b in found for i in range(a, b + 1)})
    out: list[list[int]] = []
    for i in marks:
        if out and i - out[-1][1] <= GAP_VERSES + 1 and s.verses[i][0] == s.verses[out[-1][1]][0]:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [_pad((a, b), s) for a, b in out]


def page_windows(page: int, lines: Sequence[dict], before: Citation | None,
                 cites: Sequence[Citation], bible: Bible, whole: Stream) -> dict:
    """One page's record: its ranges, and the range each located line is in.

    ``lines``: the page's ``{"region", "id", "current", "tess", "paddle"}`` in reading
    order; ``before``: the last citation before the page; ``cites``: the page's own."""
    starts = {c.index: c for c in cites if c.page == page}
    segments: list[tuple[Citation | None, list[int]]] = [(before, [])]
    for i in range(len(lines)):
        if i in starts:
            segments.append((starts[i], []))
        segments[-1][1].append(i)
    ranges: list[dict] = []
    in_range: dict[str, int] = {}
    for cite, idx in segments:
        if not idx:
            continue
        resolved = cite is not None and cite.book in bible.books
        s, lo = whole, 0
        if resolved:
            s = bible.stream(cite.book)
            first = next((n for n, (_, c, v) in enumerate(s.verses) if (c, v) >= (cite.ch, cite.v)),
                         None)
            lo = len(s.words) if first is None else bisect_left(s.verse_of, first)
            if lo >= len(s.words):  # the cited verse isn't in the source: by the text instead
                s, lo, resolved = whole, 0, False
        found: dict[int, tuple[int, int]] = {}
        for i in idx:
            ln = lines[i]
            got = place([ln.get("current") or "", ln.get("tess") or "", ln.get("paddle") or ""],
                        s, lo)
            if got:
                found[i] = got
        for a, b in group(list(found.values()), s):
            ranges.append({
                "book": s.verses[a][0], "from": list(s.verses[a][1:]), "to": list(s.verses[b][1:]),
                "found": "citation" if resolved else "text",
                "citation": ({"line": cite.line, "book": cite.book, "ch": cite.ch, "v": cite.v}
                             if cite else None)})
            for i, (fa, fb) in found.items():
                if a <= fa and fb <= b:
                    in_range[lines[i]["region"]] = len(ranges) - 1
    return {"page": page, "ranges": ranges, "lines": in_range}


def verses_in(bible: Bible, rng: Mapping) -> list[tuple[int, int, str]]:
    """The verses of one range, in order."""
    lo, hi = tuple(rng["from"]), tuple(rng["to"])
    return [(c, v, t) for c, v, t in bible.books.get(rng["book"], ()) if lo <= (c, v) <= hi]


def passage_text(bible: Bible, ranges: Sequence[Mapping]) -> str:
    """The page's reference block for arm C's prompt: each range headed by its book code
    and verses, one verse a line."""
    parts = []
    for rng in ranges:
        head = f"[{rng['book']} {rng['from'][0]}:{rng['from'][1]}–{rng['to'][0]}:{rng['to'][1]}]"
        parts.append("\n".join([head] + [f"{c}:{v} {t}" for c, v, t in verses_in(bible, rng)]))
    return "\n\n".join(parts)


def chapter_hashes(bible: Bible, records: Sequence[Mapping]) -> dict[str, str]:
    """sha256 (16 hex) of each chapter file a range reads, by file name."""
    out = {}
    for rec in records:
        for rng in rec["ranges"]:
            for ch in range(rng["from"][0], rng["to"][0] + 1):
                f = bible.files.get((rng["book"], ch))
                if f:
                    out[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()[:16]
    return dict(sorted(out.items()))


def check(bible: Bible, header: Mapping, records: Sequence[Mapping]) -> None:
    """Refuse a passages file whose chapters' files changed in the cache since it was
    written (``chapter_hashes``): its windows and C's passages would no longer be the same."""
    now = chapter_hashes(bible, records)
    if header.get("chapters") != now:
        changed = sorted(k for k in set(now) | set(header.get("chapters") or {})
                         if now.get(k) != (header.get("chapters") or {}).get(k))
        raise SystemExit(f"the arak29 cache changed since the passages file was written "
                         f"({', '.join(changed[:5])}{'…' if len(changed) > 5 else ''})")


def text_sha(text: str) -> str:
    """sha256 of a page's passage text, as C was sent it."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dumps(header: Mapping, records: Sequence[Mapping]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *records])


def read(path: Path) -> tuple[dict, dict[int, dict]]:
    """The passages file's header and its records by page."""
    header, *records = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if header.get("format") != FORMAT or header.get("version") != VERSION:
        raise SystemExit(f"{path}: not a {FORMAT} v{VERSION}")
    return header, {r["page"]: r for r in records}
