"""Score the Ճաշոց context test (docs/backlog/chashots_context_test.md, section 3). Free and
local: no request is made.

The scored set is the typed lines **committed** in the private checkout at ``--commit``
(``book.answers``), bad crops left out, that are lines of the layout with a cycle-1 group,
on pages both arms have read. For each arm (A the current text, B, C), per group and in all:

- **letters** (``grabar_shared.text.letters``): wrong lines and letter edits;
- **exact** (``typed.same``) wrong lines; every reading gets the book's rules
  (``gemini_engine.ruled``) first, as A's has;
- two-sided 95% Clopper–Pearson intervals for line rates, and a seeded bootstrap over lines
  within each group for the letter-edit rate (a bootstrap by page beside it, as a check);
- **pairs** (B − A, C − A, C − B): fixed and broken lines with the exact sign test, the
  letter-edit difference with a paired bootstrap interval, the break rate's one-sided 95%
  upper bound, and the lines made worse;
- **overwrites** (B and C), on every line of a page C was shown a passage for (fitted to
  its own window, or to the whole passage when no window holds it), the lines a window
  holds apart from the rest (headings and rubrics among them): *print ≠ reference*
  (the typed line's letters don't fit the reference exactly), *strict* (the arm is wrong
  and fits it exactly), *broad* (the arm is wrong and nearer it than the print and A are),
  and *kept the print*. Letters here are case-folded, with ``և`` as ``եւ``;
- **the bars** of section 3, each held or not, and the verdict.

Counts go to stdout. Per-line rows, which hold the typed text, go to the private checkout
(``<private>/context_test/<commit>/``), never to this repo; no Bible text is written.

    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.score --commit <sha>
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from grabar_shared.stats import clopper_pearson_lower, clopper_pearson_upper
from grabar_shared.text import letters

from dev.line_review import layout
from dev.line_review import transcribe as tr
from dev.ocr_eval import gemini_engine as ge
from dev.ocr_eval.score import edits
from dev.ocr_eval.typed import same
from experiments.chashots_context import book
from experiments.chashots_pilot.bible_check import fit
from experiments.chashots_context import passages as ps
from experiments.chashots_context import run as runner

ARMS = ("a", "b", "c")
PAIRS = (("a", "b"), ("a", "c"), ("b", "c"))
GROUPS = (ge.CONSENSUS, ge.FLAGGED)
RESAMPLES = 10_000
SEED = 20261224
FLAG_SHARE = 0.05  # bar 3: disagreements on right consensus lines, at most


# --- per line --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Line:
    region: str
    page: int
    group: str
    typed: str
    readings: Mapping[str, str]  # arm -> text, ruled
    window: bool  # inside a passage window
    fallback: frozenset[str] = frozenset()  # the arms whose answer fell back to A's reading

    def let_edits(self, arm: str) -> int:
        return edits(letters(self.typed), letters(self.readings[arm]))

    def let_wrong(self, arm: str) -> bool:
        return letters(self.typed) != letters(self.readings[arm])

    def exact_wrong(self, arm: str) -> bool:
        return not same(self.typed, self.readings[arm])


def fold(text: str) -> str:
    """Letters for comparing with the reference: lower case, ``և`` as ``եւ``."""
    return letters(text).lower().replace("և", "եւ")


def reference_distances(line: Line, ref: str, arms: Sequence[str]) -> dict[str, int]:
    """``d`` of the typed line and of each arm's reading to the reference ``ref`` (folded
    letters): ``bible_check.fit``, the edits to make it its best-fitting stretch of ``ref``.
    A reading the same as another is fitted once."""
    texts = {"typed": fold(line.typed), **{arm: fold(line.readings[arm]) for arm in arms}}
    memo: dict[str, int] = {}
    for t in set(texts.values()):
        memo[t] = fit(t, ref)
    return {k: memo[t] for k, t in texts.items()}


# --- statistics ------------------------------------------------------------------------------


def cp(k: int, n: int) -> tuple[float, float]:
    """Two-sided 95% Clopper–Pearson interval of k of n."""
    if not n:
        return (0.0, 1.0)
    return clopper_pearson_lower(k, n, 0.025), clopper_pearson_upper(k, n, 0.025)


def sign_test(fixed: int, broken: int) -> float:
    """The exact two-sided sign test's p of ``fixed`` against ``broken``."""
    n = fixed + broken
    if not n:
        return 1.0
    k = min(fixed, broken)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def bootstrap(units: Sequence[Sequence[tuple[float, float]]], resamples: int = RESAMPLES,
              seed: int = SEED) -> tuple[float, float]:
    """A 95% percentile interval of sum(num) / sum(den), resampling within each stratum:
    ``units`` is one list per stratum of (num, den) pairs (a line, or a page's totals)."""
    rng = random.Random(seed)
    stats = []
    for _ in range(resamples):
        num = den = 0.0
        for stratum in units:
            if not stratum:
                continue
            for x, y in rng.choices(stratum, k=len(stratum)):
                num += x
                den += y
        stats.append(num / den if den else 0.0)
    stats.sort()
    return stats[int(0.025 * resamples)], stats[min(resamples - 1, int(0.975 * resamples))]


# --- the report ------------------------------------------------------------------------------


def arm_summary(lines: Sequence[Line], arm: str, resamples: int = RESAMPLES) -> dict:
    n = len(lines)
    lw = sum(ln.let_wrong(arm) for ln in lines)
    ew = sum(ln.exact_wrong(arm) for ln in lines)
    le = sum(ln.let_edits(arm) for ln in lines)
    tot = sum(len(letters(ln.typed)) for ln in lines)
    by_group = [[(ln.let_edits(arm), len(letters(ln.typed))) for ln in lines if ln.group == g]
                for g in GROUPS]
    pages: dict[int, list[int]] = {}
    for ln in lines:
        p = pages.setdefault(ln.page, [0, 0])
        p[0] += ln.let_edits(arm)
        p[1] += len(letters(ln.typed))
    return {"n": n, "fallback": sum(arm in ln.fallback for ln in lines),
            "in_a_window": sum(ln.window for ln in lines), "letters_wrong": lw,
            "letters_wrong_ci": cp(lw, n), "exact_wrong": ew,
            "exact_wrong_ci": cp(ew, n), "letter_edits": le, "letters": tot,
            "letter_rate": le / tot if tot else 0.0,
            "letter_rate_ci": bootstrap(by_group, resamples) if tot else (0.0, 0.0),
            "letter_rate_ci_by_page": (bootstrap([[tuple(v) for v in pages.values()]], resamples)
                                       if tot else (0.0, 0.0))}


def pair_summary(lines: Sequence[Line], a: str, b: str, resamples: int = RESAMPLES) -> dict:
    """``b`` against ``a`` on the same lines."""
    out: dict = {}
    for measure, wrong in (("letters", Line.let_wrong), ("exact", Line.exact_wrong)):
        fixed = [ln.region for ln in lines if wrong(ln, a) and not wrong(ln, b)]
        broken = [ln.region for ln in lines if not wrong(ln, a) and wrong(ln, b)]
        right_a = sum(not wrong(ln, a) for ln in lines)
        cons = {ln.region for ln in lines if ln.group == ge.CONSENSUS}
        out[measure] = {"fixed": len(fixed), "broken": len(broken),
                        "p": sign_test(len(fixed), len(broken)),
                        "break_rate_upper": (clopper_pearson_upper(len(broken), right_a, 0.05)
                                             if right_a else 1.0),
                        "broken_consensus": len(cons.intersection(broken))}
    diff = [[(ln.let_edits(b) - ln.let_edits(a), len(letters(ln.typed))) for ln in lines
             if ln.group == g] for g in GROUPS]
    tot = sum(len(letters(ln.typed)) for ln in lines)
    out["letter_rate_diff"] = sum(ln.let_edits(b) - ln.let_edits(a) for ln in lines) / tot if tot else 0.0
    out["letter_rate_diff_ci"] = bootstrap(diff, resamples) if tot else (0.0, 0.0)
    out["worse_letters"] = sum(ln.let_edits(b) > ln.let_edits(a) for ln in lines)
    out["worse_exact"] = sum(ln.exact_wrong(b) and not ln.exact_wrong(a) for ln in lines)
    return out


def overwrites(lines: Sequence[Line], refs: Mapping[str, str], arms: Sequence[str] = ("b", "c")
               ) -> dict:
    """Per arm, on the lines with a reference: print ≠ reference, strict, broad, kept;
    apart for the lines a window holds (``located``) and the rest of a passage page's lines
    (``not located``: headings and rubrics among them, so its print ≠ reference count is no
    estimate of the print's differences), and in ``all``."""
    out = {arm: {w: Counter() for w in ("located", "not located", "all")} for arm in arms}
    for ln in lines:
        ref = refs.get(ln.region)
        if not ref:
            continue
        d = reference_distances(ln, ref, ("a", *arms))
        if d["typed"] == 0:
            continue
        for arm in arms:
            for c in (out[arm]["located" if ln.window else "not located"], out[arm]["all"]):
                _count(c, ln, arm, d)
    return {arm: {w: dict(c) for w, c in by.items()} for arm, by in out.items()}


def _count(c: Counter, ln: Line, arm: str, d: Mapping[str, int]) -> None:
    c["print_ne_reference"] += 1
    if not ln.let_wrong(arm):
        c["kept_print"] += 1
    elif d[arm] == 0:
        c["strict"] += 1
    if ln.let_wrong(arm) and d[arm] < d["typed"] and d[arm] < d["a"]:
        c["broad"] += 1


def bars(lines: Sequence[Line], pairs: Mapping[tuple[str, str], dict], ow: Mapping[str, Mapping]
         ) -> dict[str, dict]:
    """Section 3's bars, per arm: each held or not, and the verdict. 1: letters broken ≤ 1
    on consensus lines and broken < fixed; 2: fixes at least half of A's letter-wrong lines,
    or exact errors lowered at p < 0.05 with no letter line broken; 3: differs from A in letters on at
    most ``FLAG_SHARE`` of the consensus lines A has right; 4 (C): fixes a line B doesn't
    (letters or exact), no strict overwrite, no more broad overwrites than B."""
    a_wrong = sum(ln.let_wrong("a") for ln in lines)
    cons_right = [ln for ln in lines if ln.group == ge.CONSENSUS and not ln.let_wrong("a")]
    out = {}
    for arm in ("b", "c"):
        p = pairs[("a", arm)]
        harm = p["letters"]["broken_consensus"] <= 1 and p["letters"]["broken"] < p["letters"]["fixed"]
        gain = (p["letters"]["fixed"] >= math.ceil(a_wrong / 2) and a_wrong > 0) or (
            p["exact"]["p"] < 0.05 and p["exact"]["fixed"] > p["exact"]["broken"]
            and p["letters"]["broken"] == 0)
        flags = sum(letters(ln.readings[arm]) != letters(ln.readings["a"]) for ln in cons_right)
        share = flags / len(cons_right) if cons_right else 0.0
        held = {"1 harm": harm, "2 gain": gain, "3 flag share": share <= FLAG_SHARE}
        if arm == "c":
            bc = pairs[("b", "c")]
            fixes = bc["letters"]["fixed"] + bc["exact"]["fixed"]
            held["4 over B"] = (fixes > 0 and ow["c"]["all"].get("strict", 0) == 0
                                and ow["c"]["all"].get("broad", 0) <= ow["b"]["all"].get("broad", 0))
        out[arm] = {"held": held, "flag_share": share, "flag_share_ci": cp(flags, len(cons_right)),
                    "verdict": "follow up" if all(held.values()) else "no"}
    return out


def report(lines: Sequence[Line], refs: Mapping[str, str], resamples: int = RESAMPLES) -> dict:
    groups = {"all": list(lines), **{g: [ln for ln in lines if ln.group == g] for g in GROUPS},
              "in a window": [ln for ln in lines if ln.window],
              "outside": [ln for ln in lines if not ln.window]}
    arms = {name: {arm: arm_summary(ls, arm, resamples) for arm in ARMS}
            for name, ls in groups.items() if ls}
    pairs = {(a, b): pair_summary(lines, a, b, resamples) for a, b in PAIRS}
    pairs_by_group = {g: {f"{b}-{a}": pair_summary(ls, a, b, resamples) for a, b in PAIRS}
                      for g, ls in groups.items() if g in GROUPS and ls}
    ow = overwrites(lines, refs)
    return {"arms": arms, "pairs": {f"{b}-{a}": v for (a, b), v in pairs.items()},
            "pairs_by_group": pairs_by_group, "overwrites": ow, "bars": bars(lines, pairs, ow)}


def _pct(x: float) -> str:
    return f"{100 * x:.2f}%"


def print_report(rep: Mapping, head: Mapping) -> None:
    print(json.dumps(head))
    for name, by_arm in rep["arms"].items():
        print(f"\n{name}")
        for arm, s in by_arm.items():
            lo, hi = s["letter_rate_ci"]
            print(f"  {arm.upper()}: n {s['n']} ({s['in_a_window']} in a window, "
                  f"{s['fallback']} fallback), letters wrong {s['letters_wrong']}, "
                  f"exact wrong {s['exact_wrong']}, letter edits {s['letter_edits']} of "
                  f"{s['letters']} ({_pct(s['letter_rate'])}, 95% {_pct(lo)}–{_pct(hi)})")
    print("\npairs (letters / exact: fixed, broken, sign-test p; worse lines)")
    for name, p in rep["pairs"].items():
        L, E = p["letters"], p["exact"]
        print(f"  {name.upper()}: letters {L['fixed']} fixed, {L['broken']} broken (p {L['p']:.3f}, "
              f"break rate under {_pct(L['break_rate_upper'])}); exact {E['fixed']}, {E['broken']} "
              f"(p {E['p']:.3f}); letter-rate change {_pct(p['letter_rate_diff'])}; "
              f"worse {p['worse_letters']} letters, {p['worse_exact']} exact")
    print(f"\noverwrites: {json.dumps(rep['overwrites'])}")
    for arm, b in rep["bars"].items():
        print(f"bars {arm.upper()}: {json.dumps(b['held'])}; flag share {_pct(b['flag_share'])} "
              f"→ {b['verdict']}")


# --- the command line ------------------------------------------------------------------------


def check_c(rec: Mapping, passages: Mapping[int, Mapping], bible: ps.Bible,
            passages_sha: str) -> None:
    """Refuse C's predictions unless they were asked with this passages file, and each
    page's passage, rebuilt from the cache, is the text C was sent."""
    if not rec.get("pages"):
        return
    if rec["settings"].get("passages_sha256") != passages_sha:
        raise SystemExit("C was asked with another passages file than the one on disk")
    for page, meta in rec["pages"].items():
        ranges = passages.get(int(page), {}).get("ranges", [])
        if meta.get("passage_sha256") != ps.text_sha(ps.passage_text(bible, ranges)):
            raise SystemExit(f"p{page}: C's passage isn't the one the cache gives now")


def build(commit: str, transcriptions: Path, arm_files: Mapping[str, Path],
          recs: Mapping[int, Mapping], bible: ps.Bible, passages_sha: str
          ) -> tuple[list[Line], dict, dict]:
    """The scored lines, the references by region, and what was left out. ``recs``,
    ``bible`` and ``passages_sha``: the passages file's records, the cache and the file's
    sha256 (``run.load_passages``), checked against C's predictions (``check_c``)."""
    group_of = book.groups()
    ans = book.answers(transcriptions, commit)
    typed, left = book.scored(ans, group_of)
    left.update(ans.left_out)
    r = book.readings()
    arms = {"a": r.current}
    fell: dict[str, set[str]] = {}
    for arm, path in arm_files.items():
        rec = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"lines": {}}
        if arm == "c":
            check_c(rec, recs, bible, passages_sha)
        arms[arm] = ge.ruled(rec["lines"])
        fell[arm] = set(rec.get("fallback", {}))
    lines, refs = [], {}
    for reg, t in sorted(typed.items()):
        if not all(reg in arms[a] for a in ARMS):
            left["on a page not read by both arms"] += 1
            continue
        page = layout.page_of(reg)
        rec = recs.get(page, {})
        idx = rec.get("lines", {}).get(reg)
        if rec.get("ranges"):  # C saw the passage on this page
            ranges = [rec["ranges"][idx]] if idx is not None else rec["ranges"]
            refs[reg] = fold(" ".join(v for r in ranges for _, _, v in ps.verses_in(bible, r)))
        lines.append(Line(reg, page, group_of[reg], t, {a: arms[a][reg] for a in ARMS},
                          idx is not None,
                          frozenset(a for a, regs in fell.items() if reg in regs)))
    return lines, refs, {"commit": ans.commit, "left_out": dict(left)}


def write_rows(out_dir: Path, lines: Sequence[Line], rep: Mapping, head: Mapping) -> None:
    """The private per-line rows and the summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [{"region": ln.region, "page": ln.page, "group": ln.group, "window": ln.window,
             "typed": ln.typed, **{arm: ln.readings[arm] for arm in ARMS},
             **{f"{arm}_letter_edits": ln.let_edits(arm) for arm in ARMS},
             **{f"{arm}_exact_wrong": ln.exact_wrong(arm) for arm in ARMS}} for ln in lines]
    (out_dir / "lines.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps({**head, **rep}, indent=1) + "\n",
                                          encoding="utf-8")


def main(argv: list[str] | None = None, *, emit: Callable[[Mapping, Mapping], None] = print_report
         ) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--commit", default="HEAD", help="the private checkout's commit to score")
    ap.add_argument("--arak29", type=Path, default=runner.ARAK29)
    ap.add_argument("--no-rows", action="store_true", help="don't write the private rows")
    a = ap.parse_args(argv)
    if layout.LAYOUT_ID != runner.LAYOUT:
        raise SystemExit(f"this test reads the {runner.LAYOUT} layout: run it with GRABAR_BOOK=chashots")
    files = {arm: runner.PREDICTIONS / f"{runner.ENGINE[arm]}.json" for arm in ("b", "c")}
    recs, bible, p_sha = runner.load_passages(a.arak29)  # refuses a missing or changed one
    lines, refs, head = build(a.commit, tr.transcriptions_dir(), files, recs, bible, p_sha)
    if not lines:
        raise SystemExit(f"no scored lines: {head}")
    rep = report(lines, refs)
    emit(rep, head)
    if not a.no_rows:
        out = tr.PRIVATE_ROOT / "context_test" / head["commit"][:12]
        write_rows(out, lines, rep, head)
        print(f"\nper-line rows (private): {out}")


if __name__ == "__main__":
    main()
