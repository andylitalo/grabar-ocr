"""Routing rules beyond consensus (Phase 11, "Routing rules beyond consensus").

Each rule sends a line to the first pass even when the readings agree. The rules are pure
functions over ``{line key: text}`` plus the book's reading order (a list of keys, page
by page, from ``dev/line_review``), and return ``{line key: reason}`` for the lines they
route. They only route: none of them changes any text.

- **risk patterns** (fixed in advance 2026-10-11, "v6 risk patterns"): the tone-code and
  weekday-code regexes, on the agreed text.
- **day rows** that break the calendar cycle (Second Volume, ``29. Շբ. ԴԿ. …``).
- **near-duplicate lines**: one edit away from a line (12+ characters) printed 3+ times.
- **rare word forms**: (a) a form seen once; (b) a form seen once that is one edit from a
  form seen 5+ times. (b) is the expected rule.

``uv run python -m dev.ocr_eval.routing`` measures them on the typed ceiling lines
(coverage and residual against the v4+rules baseline) and writes
``reports/phase11_routing.md``. No engine or API calls.
"""

from __future__ import annotations

import difflib
import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from .score import normalize

# --- risk patterns (verbatim from "v6 risk patterns, fixed in advance") -------------------

TONE_CODE = re.compile(r"(^|[\s.,։])[ԱԲԳԴաբգդ][ՁԿՉԶձկչզյ3)]\.(?=\s|$)")
WEEKDAY_CODE = re.compile(r"(^|[\s.,։])[ԲԳԴԵբգդե][շչ]\.(?=\s|$)")


def route_risk_patterns(texts: Mapping[str, str]) -> dict[str, str]:
    """Lines whose text matches the tone-code or weekday-code pattern (the primary arm)."""
    out = {}
    for key, text in texts.items():
        hits = [name for name, pat in (("tone code", TONE_CODE), ("weekday code", WEEKDAY_CODE))
                if pat.search(text)]
        if hits:
            out[key] = " + ".join(hits)
    return out


# --- day rows -------------------------------------------------------------------------------

WEEKDAYS = ("Կիր", "Բշ", "Գշ", "Դշ", "Եշ", "Ուր", "Շբ")  # Sunday .. Saturday
TONES = ("ԱՁ", "ԱԿ", "ԲՁ", "ԲԿ", "ԳՁ", "ԳԿ", "ԴՁ", "ԴԿ")  # one step a civil day
BAREKENDAN_TONE = "ԴԿ"
MAX_GAP = 7
SECOND_VOLUME = range(557, 642)  # pp.557-641 (corpus/DEFECT_MAP.md)

_WD = "|".join(WEEKDAYS)
_TN = "|".join(TONES)
# A day row: the day, the weekday and the day's tone, each closed by a period.
STRICT_DAY_ROW = re.compile(rf"^\s*(\d{{1,2}})\.\s*({_WD})\.\s*({_TN})\.")
# Starts like one: a day number, then two short abbreviations (a period may be missing
# after the first). Hymn tones later in the line (Հարց ակ.) are never at the start.
LOOSE_DAY_ROW = re.compile(r"^\s*(\d{1,2})\s*[.,։]\s*(\S{1,4}?)\s*[.,։]?\s+(\S{1,3}?)[.,։]")
# Great Barekendan, where the cycle is re-anchored (always ԴԿ).
GREAT_BAREKENDAN = re.compile(r"[Բբ]ուն\s+[Բբ]արեկենդան")


@dataclass(frozen=True)
class DayRow:
    key: str
    day: int
    weekday: int  # index into WEEKDAYS
    tone: int  # index into TONES
    barekendan: bool


@dataclass(frozen=True)
class DayPair:
    """Two consecutive day rows ``gap`` days apart (1 <= gap <= 7)."""

    before: DayRow
    after: DayRow
    gap: int
    weekday_ok: bool
    tone_ok: bool

    @property
    def breaks(self) -> bool:
        return not (self.weekday_ok and self.tone_ok)


def parse_day_row(text: str) -> DayRow | str | None:
    """A DayRow (key left empty), ``"unparseable"`` for a line that starts like a day row
    but whose weekday or tone doesn't parse, or None for any other line."""
    m = STRICT_DAY_ROW.match(text)
    if m:
        return DayRow("", int(m.group(1)), WEEKDAYS.index(m.group(2)),
                      TONES.index(m.group(3)), bool(GREAT_BAREKENDAN.search(text)))
    return "unparseable" if LOOSE_DAY_ROW.match(text) else None


def day_rows(texts: Mapping[str, str], order: Sequence[str],
             pages: Iterable[int] = SECOND_VOLUME) -> tuple[list[DayRow], list[str]]:
    """(parsed day rows, keys of unparseable day-row lines), in reading order, on ``pages``."""
    pages = set(pages)
    rows, bad = [], []
    for key in order:
        if key not in texts or _page(key) not in pages:
            continue
        parsed = parse_day_row(texts[key])
        if isinstance(parsed, DayRow):
            rows.append(DayRow(key, parsed.day, parsed.weekday, parsed.tone, parsed.barekendan))
        elif parsed == "unparseable":
            bad.append(key)
    return rows, bad


def day_pairs(rows: Sequence[DayRow]) -> list[DayPair]:
    """Consecutive rows with the day rising by 1-7. A pair ending at Great Barekendan is
    not checked: the cycle is re-anchored there."""
    out = []
    for a, b in zip(rows, rows[1:]):
        gap = b.day - a.day
        if not 1 <= gap <= MAX_GAP or b.barekendan:
            continue
        out.append(DayPair(a, b, gap, (b.weekday - a.weekday) % 7 == gap % 7,
                           (b.tone - a.tone) % 8 == gap % 8))
    return out


def consistent(a: DayRow, b: DayRow) -> bool:
    """Do two rows fit one cycle (any gap, day numbers rising)?"""
    gap = b.day - a.day
    return gap > 0 and (b.weekday - a.weekday) % 7 == gap % 7 and (b.tone - a.tone) % 8 == gap % 8


def rows_off_alone(rows: Sequence[DayRow]) -> list[tuple[DayRow, str, str]]:
    """Rows that break with both neighbours (each 1-7 days away) while the neighbours fit
    one cycle across them: (row, the weekday and the tone the neighbours expect). Pairs
    ending at Great Barekendan are left out, as in ``day_pairs``."""
    out = []
    for a, r, c in zip(rows, rows[1:], rows[2:]):
        if not (1 <= r.day - a.day <= MAX_GAP and 1 <= c.day - r.day <= MAX_GAP):
            continue
        if r.barekendan or c.barekendan or consistent(a, r) or consistent(r, c):
            continue
        if consistent(a, c):
            g = r.day - a.day
            out.append((r, WEEKDAYS[(a.weekday + g) % 7], TONES[(a.tone + g) % 8]))
    return out


def classify_breaks(pairs: Sequence[DayPair]) -> dict[DayPair, str]:
    """For the report: why each breaking pair breaks.

    - ``out of cycle``: one row of the pair breaks with both neighbours, and the
      neighbours fit one cycle across it, so that row alone is off (a misread there);
    - ``weekday``: the weekday breaks too (often a jump to another month or table, which
      day numbers 1-7 apart can't tell from the next row);
    - ``tone``: the rest.
    """
    by_after = {p.after.key: p for p in pairs}
    by_before = {p.before.key: p for p in pairs}
    out = {}
    for p in pairs:
        if not p.breaks:
            continue
        nxt, prv = by_before.get(p.after.key), by_after.get(p.before.key)
        if (nxt and nxt.breaks and consistent(p.before, nxt.after)) or \
                (prv and prv.breaks and consistent(prv.before, p.after)):
            out[p] = "out of cycle"
        else:
            out[p] = "weekday" if not p.weekday_ok else "tone"
    return out


def route_day_rows(texts: Mapping[str, str], order: Sequence[str],
                   pages: Iterable[int] = SECOND_VOLUME) -> dict[str, str]:
    """A row that breaks the cycle with both neighbours is routed; when a row breaks with
    one neighbour only, both rows of that pair are. A Great Barekendan row that doesn't
    read ԴԿ, and a line that starts like a day row but doesn't parse, are routed too."""
    rows, bad = day_rows(texts, order, pages)
    out = {k: "day row doesn't parse" for k in bad}
    pairs = day_pairs(rows)
    broken: dict[str, int] = Counter()
    for p in pairs:
        if p.breaks:
            broken[p.before.key] += 1
            broken[p.after.key] += 1
    for p in pairs:
        if not p.breaks:
            continue
        a, b = p.before.key, p.after.key
        culprits = [k for k in (a, b) if broken[k] == 2] or [a, b]
        for k in culprits:
            out[k] = "breaks the cycle with both neighbours" if broken[k] == 2 else \
                "breaks the cycle with one neighbour"
    for r in rows:
        if r.barekendan and TONES[r.tone] != BAREKENDAN_TONE:
            out[r.key] = "Great Barekendan doesn't read ԴԿ"
    return out


# --- near-duplicate lines ---------------------------------------------------------------------

def within_one_edit(a: str, b: str) -> bool:
    """Levenshtein distance <= 1."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] if len(a) == len(b) else a[i:] == b[i + 1:]


def _one_edit_index(forms: Iterable[str]) -> dict[str, set[str]]:
    """Every form and each of its one-deletion variants -> the forms. Two strings one edit
    apart share an entry (symmetric delete); candidates are then checked exactly."""
    idx: dict[str, set[str]] = defaultdict(set)
    for f in forms:
        idx[f].add(f)
        for i in range(len(f)):
            idx[f[:i] + f[i + 1:]].add(f)
    return idx


def _one_edit_neighbours(s: str, idx: Mapping[str, set[str]]) -> set[str]:
    cands = set(idx.get(s, ()))
    for i in range(len(s)):
        cands |= idx.get(s[:i] + s[i + 1:], set())
    return {c for c in cands if c != s and within_one_edit(s, c)}


def route_near_duplicates(texts: Mapping[str, str], min_len: int = 12,
                          min_count: int = 3) -> dict[str, str]:
    """Lines one edit away from a line of ``min_len``+ characters that the book prints
    ``min_count``+ times (compared after the scorer's normalization). A line printed
    ``min_count``+ times itself is a common line, not a near-duplicate, and isn't routed
    (two recurring variants, e.g. ``Եւ``/``եւ`` at a line start)."""
    norm = {k: normalize(t) for k, t in texts.items()}
    counts = Counter(norm.values())
    common = [t for t, c in counts.items() if c >= min_count and len(t) >= min_len]
    idx = _one_edit_index(common)
    out = {}
    for k, t in norm.items():
        if counts[t] >= min_count:
            continue
        near = _one_edit_neighbours(t, idx)
        if near:
            out[k] = f"one edit from «{min(near)}» (×{counts[min(near)]})"
    return out


# --- rare word forms -------------------------------------------------------------------------

_EDGE = ".,:;՝՛՜՞«»()[]{}*'՚\"!?·/<>|"
_HYPHENS = "-֊"


def _is_fragment_end(token: str) -> bool:
    return token.endswith(tuple(_HYPHENS))


def word_forms(text: str, continued: bool = False) -> list[str]:
    """The line's word forms: lowercased, edge punctuation stripped. Skipped: letter-
    numerals and codes (a token of 1-3 letters closed by a period, an all-capital token of
    up to 4 letters, anything with a digit), and line-break fragments (a last token ending
    in a hyphen; the first token when ``continued``, i.e. the line before ended in one)."""
    tokens = normalize(text).split()
    out = []
    for i, tok in enumerate(tokens):
        if (i == 0 and continued) or _is_fragment_end(tok) or any(c.isdigit() for c in tok):
            continue
        core = tok.strip(_EDGE + _HYPHENS)
        if not core:
            continue
        if len(core) <= 3 and tok.rstrip(_EDGE.replace(".", "")).endswith("."):
            continue
        if len(core) <= 4 and core.isupper():
            continue
        out.append(core.lower())
    return out


def line_forms(texts: Mapping[str, str], order: Sequence[str]) -> dict[str, list[str]]:
    """Word forms per line, with fragments skipped by reading order."""
    out = {}
    prev = ""
    for key in order:
        if key not in texts:
            prev = ""
            continue
        toks = normalize(texts[key]).split()
        out[key] = word_forms(texts[key], continued=bool(prev) and _is_fragment_end(prev))
        prev = toks[-1] if toks else ""
    return out


def rare_forms(counts: Mapping[str, int], rule: str, common_min: int = 5) -> set[str]:
    """(a): forms seen once. (b): forms seen once and one edit from a form seen
    ``common_min``+ times."""
    once = {f for f, c in counts.items() if c == 1}
    if rule == "a":
        return once
    if rule != "b":
        raise ValueError(rule)
    idx = _one_edit_index(f for f, c in counts.items() if c >= common_min)
    return {f for f in once if _one_edit_neighbours(f, idx)}


def route_rare_forms(texts: Mapping[str, str], order: Sequence[str],
                     rule: str = "b") -> dict[str, str]:
    """Lines with a rare form, counted over ``texts`` itself."""
    forms = line_forms(texts, order)
    rare = rare_forms(Counter(f for fs in forms.values() for f in fs), rule)
    return {k: "rare: " + ", ".join(f for f in fs if f in rare)
            for k, fs in forms.items() if any(f in rare for f in fs)}


def word_errors(reference: str, hypothesis: str) -> list[tuple[str, bool]]:
    """(form, wrong?) for each form of ``hypothesis``, aligned to the reference's forms:
    a form is right when it falls in a matching block."""
    ref, hyp = word_forms(reference), word_forms(hypothesis)
    right = set()
    for blk in difflib.SequenceMatcher(a=ref, b=hyp, autojunk=False).get_matching_blocks():
        right.update(range(blk.b, blk.b + blk.size))
    return [(f, i not in right) for i, f in enumerate(hyp)]


# --- statistics ------------------------------------------------------------------------------

def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """One-sided upper limit of a binomial proportion (k of n), by bisection."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0

    def cdf(p: float) -> float:
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))

    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > alpha else (lo, mid)
    return hi


def _page(key: str) -> int:
    return int(key[1:].split("~" if "~" in key else ".")[0])


# --- measurement on the ceiling lines -----------------------------------------------------------

SET = "ceiling"
BASELINE = "corr-gemini-3.1-pro-v4"  # "unchanged" is judged on its raw output
SCORED = "corr-gemini-3.1-pro-v4+rules"  # the text a line is right or wrong in
PADDLE, TESS = "paddle-calfa-tiny", "tess-calfa-n"


def reading_order() -> list[str]:
    from dev.line_review import lines, storage

    return [ln["key"] for p in storage.list_pages()
            for ln in sorted(lines.page_lines(p), key=lambda ln: ln["order"])]


def _load(name: str) -> dict[str, str]:
    from . import common

    common.use_set(SET)
    return json.loads((common.PREDICTIONS_DIR / f"{name}.json").read_text(encoding="utf-8"))["lines"]


def main() -> None:  # pragma: no cover - a report over the committed data
    from dev.line_review import transcribe as tr

    from . import common
    from .ceiling import reference
    from .score import edits

    order = reading_order()
    paddle, tess = _load(PADDLE), _load(TESS)
    paddle_r, v4, v4r = _load(PADDLE + "+rules"), _load(BASELINE), _load(SCORED)
    # Stand-in for the consensus text (no trio yet): 3.1 Pro v4+rules on the 103 pages it
    # corrected, Paddle+rules elsewhere.
    standin = {**paddle_r, **v4r}

    smp = tr.load_sample(SET)
    pop = smp["population"]
    total = pop["agree"] + pop["disagree"]
    typed = {}
    for p in smp["picks"]:
        ref = reference(p["id"])
        if ref is not None and all(p["id"] in d for d in (paddle, tess, v4, v4r)):
            typed[p["id"]] = (p["stratum"], ref)
    per_stratum = Counter(s for s, _ in typed.values())
    weight = {k: pop[s] / total / per_stratum[s] for k, (s, _) in typed.items()}

    def same(a: str, b: str) -> bool:
        return normalize(a) == normalize(b)

    def wrong(k: str) -> bool:
        return edits(normalize(typed[k][1], spaces=False), normalize(v4r[k], spaces=False)) > 0

    def skipped_by_baseline(k: str) -> bool:
        return same(paddle[k], tess[k]) and same(v4[k], paddle[k])

    base_book = [k for k in v4 if skipped_by_baseline(k)]

    rules = {
        "risk patterns (tone + weekday)": route_risk_patterns(paddle),
        "day rows": route_day_rows(standin, order),
        "near-duplicates": route_near_duplicates(standin),
        "rare forms (a) once": route_rare_forms(standin, order, "a"),
        "rare forms (b) once, 1 edit from 5+": route_rare_forms(standin, order, "b"),
    }
    new3 = ("day rows", "near-duplicates", "rare forms (b) once, 1 edit from 5+")
    rules["day rows + near-dups + rare (b)"] = {k: "" for r in new3 for k in rules[r]}
    rules["… + risk patterns"] = {**rules["day rows + near-dups + rare (b)"],
                                  **rules["risk patterns (tone + weekday)"]}

    out = ["# Phase 11: routing rules beyond consensus", "",
           f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
           "`uv run python -m dev.ocr_eval.routing`. Plan and findings: "
           "`docs/phase_11_ocr_comparison.md`, \"Routing rules beyond consensus\".", "",
           "**Text the rules read.** There is no consensus-trio text yet. The stand-in is "
           f"3.1 Pro v4 + the `՚ի` rule (`{SCORED}`) on the 103 pages it corrected "
           f"({len(v4r):,} lines) and Paddle + the rule elsewhere ({len(standin):,} lines in "
           "all). Book counts (lines printed 3+ times, word-form counts) are taken over it. "
           "The risk patterns read Paddle's text, as fixed in advance.", ""]

    # 1. Day rows, reproducing the probe on Paddle alone, then on the stand-in.
    out += ["## Day rows", ""]
    for name, texts in (("Paddle", paddle), ("stand-in", standin)):
        rows, bad = day_rows(texts, order)
        loose = sum(1 for k in order if k in texts and _page(k) in SECOND_VOLUME
                    and LOOSE_DAY_ROW.match(texts[k]))
        pairs = day_pairs(rows)
        brk = [p for p in pairs if p.breaks]
        routed = route_day_rows(texts, order)
        out.append(f"- **{name}**: {len(rows):,} strict day rows, {loose:,} loose; "
                   f"{len(bad)} start like a day row but don't parse; {len(pairs):,} pairs "
                   f"1–7 days apart, **{len(brk)} break** ({sum(not p.weekday_ok for p in brk)} "
                   f"weekday, {sum(not p.tone_ok for p in brk)} tone); "
                   f"{len(routed):,} lines routed.")
    rows, bad = day_rows(paddle, order)
    pairs = day_pairs(rows)
    kinds = classify_breaks(pairs)
    out += ["", "Breaking pairs on Paddle's reading, by kind (`classify_breaks`): " +
            ", ".join(f"{k} {c}" for k, c in Counter(kinds.values()).most_common()) + ".", ""]
    lone = rows_off_alone(rows)
    subs = Counter()
    for r, wd, tn in lone:
        if wd != WEEKDAYS[r.weekday]:
            subs[f"weekday {wd} → {WEEKDAYS[r.weekday]}"] += 1
        if tn != TONES[r.tone]:
            subs[f"tone {tn} → {TONES[r.tone]}"] += 1
    out += [f"**Rows off alone** (both neighbours fit one cycle across them): {len(lone)}, on "
            f"pp. {', '.join(str(p) for p in sorted({_page(r.key) for r, _, _ in lone}))}. "
            "Expected (from the neighbours) → printed: " +
            ", ".join(f"{s} ×{c}" for s, c in subs.most_common()) + ".", "",
            "Tesseract's reading and the stand-in's are shown beside Paddle's.", "",
            "| page | Paddle | Tesseract | stand-in | expected |", "|---|---|---|---|---|"]
    out += [f"| {_page(r.key)} | `{paddle[r.key][:30]}` | `{tess[r.key][:14]}` | "
            f"`{standin[r.key][:14]}` | {wd}. {tn}. |" for r, wd, tn in lone]
    lone_s = rows_off_alone(day_rows(standin, order)[0])
    out += ["", f"On the stand-in: {len(lone_s)} rows off alone, "
            f"{sum(k in v4r for k in (r.key for r, _, _ in lone_s))} of them on pages 3.1 Pro "
            "v4 corrected: " + ", ".join(f"`{standin[r.key][:14]}` (expected {wd}. {tn}.)"
                                         for r, wd, tn in lone_s if r.key in v4r) + "."]
    out += ["", "All breaking pairs (tone expected from the row before → printed):", "",
            "| page | before | after | gap | weekday | tone | kind |",
            "|---|---|---|--:|---|---|---|"]
    for p in (p for p in pairs if p.breaks):
        exp = TONES[(p.before.tone + p.gap) % 8]
        out.append(f"| {_page(p.after.key)} | `{paddle[p.before.key][:28]}` | "
                   f"`{paddle[p.after.key][:28]}` | {p.gap} | {'ok' if p.weekday_ok else 'breaks'} | "
                   f"{'ok' if p.tone_ok else f'{exp} → {TONES[p.after.tone]}'} | {kinds[p]} |")
    unparsed = Counter(LOOSE_DAY_ROW.match(paddle[k]).group(2) + " " +
                       LOOSE_DAY_ROW.match(paddle[k]).group(3) for k in bad)
    out += ["", "Unparseable day-row starts on Paddle (weekday + tone token, top 15): " +
            ", ".join(f"`{t}` ×{c}" for t, c in unparsed.most_common(15)) + ".", ""]

    # 2. Near-duplicates: the probe on Paddle.
    nd = route_near_duplicates(paddle)
    agree_nd = [k for k in nd if same(paddle[k], tess[k])]
    out += ["## Near-duplicate lines", "",
            f"Paddle alone: **{len(nd)} lines** ({100 * len(nd) / len(paddle):.1f}%), "
            f"{len(agree_nd)} where both engines agree. Stand-in: "
            f"{len(rules['near-duplicates'])}.", ""]

    # 3. Rare forms: the pre-registered check on the ceiling lines.
    out += ["## Rare word forms: the check fixed in advance", "",
            "Words of the typed lines' text, aligned to the typed reference; a word is wrong "
            "when it falls outside the matching blocks. Counted per word, unweighted.", "",
            "| text of the typed lines | counts over | rule | wrong words rare | right words rare | ratio |",
            "|---|---|---|--:|--:|--:|"]
    for label, texts in (("v4+rules (stand-in)", standin), ("Paddle", paddle),
                         ("Tesseract", tess)):
        forms = line_forms(texts, order)
        counts = Counter(f for fs in forms.values() for f in fs)
        for rule in ("a", "b"):
            rare = rare_forms(counts, rule)
            wr = rr = nw = nr = 0
            for k, (_, ref) in typed.items():
                for f, bad_word in word_errors(ref, texts[k]):
                    if bad_word:
                        nw += 1
                        wr += f in rare
                    else:
                        nr += 1
                        rr += f in rare
            a, b = wr / nw if nw else float("nan"), rr / nr if nr else float("nan")
            out.append(f"| {label} | the same text, book-wide | ({rule}) | {wr}/{nw} = "
                       f"{100 * a:.1f}% | {rr}/{nr} = {100 * b:.1f}% | {a / b if b else float('inf'):.1f}× |")

    # 4. Coverage and residual against the baseline, on the typed ceiling lines.
    def measure(routed: Mapping[str, str]) -> tuple[str, ...]:
        skip = [k for k in typed if skipped_by_baseline(k) and k not in routed]
        cov = sum(weight[k] for k in skip)
        bad_skip = [k for k in skip if wrong(k)]
        res = sum(weight[k] for k in bad_skip)
        book_routed = sum(1 for k in base_book if k in routed)
        caught = [k for k in typed if skipped_by_baseline(k) and wrong(k) and k in routed]
        return (f"{100 * cov:.1f}%", f"{len(skip)}", f"{len(bad_skip)}",
                f"{100 * res:.2f}%", f"{100 * clopper_pearson_upper(len(bad_skip), len(skip)):.1f}%",
                f"{100 * book_routed / len(base_book):.1f}%",
                ", ".join(f"`{k}`" for k in caught) or "–")

    out += ["", "## Coverage and residual against the baseline", "",
            f"Typed ceiling lines: {len(typed)} ({per_stratum['agree']} agree, "
            f"{per_stratum['disagree']} disagree stratum), weighted back to the book by the "
            "sample's strata (the strata recount, Phase 9 step 4, is pending). The baseline "
            "skips a line when the engines agree and 3.1 Pro v4 left it unchanged; a rule "
            "takes the lines it routes out of the skipped set. **Coverage** = the book's share "
            "of lines skipped; **residual** = the book's share of lines skipped *and* wrong "
            "(v4+rules against the typed text); the upper bound is one-sided 95% "
            "Clopper–Pearson on the error rate among the skipped typed lines. *Routes* = the "
            f"share of the {len(base_book):,} baseline-skipped lines on the 103 corrected "
            "pages the rule routes.", "",
            "| rule | coverage | skipped typed | wrong among them | residual | 95% upper (rate in skipped) | routes | baseline misses caught |",
            "|---|--:|--:|--:|--:|--:|--:|---|"]
    out.append("| baseline | " + " | ".join(measure({})) + " |")
    for name, routed in rules.items():
        out.append(f"| {name} | " + " | ".join(measure(routed)) + " |")
    misses = [k for k in typed if skipped_by_baseline(k) and wrong(k)]
    out += ["", "Baseline misses (skipped and wrong) and what each rule says about them:", ""]
    for k in misses:
        hits = [f"{n}: {r[k]}" for n, r in rules.items() if k in r and r[k] and "+" not in n[:3]]
        out.append(f"- `{k}`: typed `{typed[k][1]}`, v4+rules `{v4r[k]}`"
                   + (f" — {'; '.join(hits)}" if hits else " — no rule fires"))

    path = common.REPO_ROOT / "reports" / "phase11_routing.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    print(f"\nreport: {path.relative_to(common.REPO_ROOT)}")


if __name__ == "__main__":  # pragma: no cover
    main()
