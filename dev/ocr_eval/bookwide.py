"""The book-wide OCR run: publish each stream per page, compute the routing signals, freeze.

Plan: docs/phase_11_ocr_comparison.md, "Where this stands" (the run), "Routing rules beyond
consensus" and "Planned: certainty score and the consensus audit"; the outputs' store and
this driver: docs/backlog/region_keyed_data.md, "Book-wide outputs: GCS and a manifest"
and "The book-wide run's driver". Phase 12 (``docs/phase_12_hosted_labeler.md``,
"Progressive review", "Seed and export") reads what this publishes.

    uv run python -m dev.ocr_eval.bookwide estimate              # the trio's cost, before any call
    uv run python -m dev.ocr_eval.bookwide publish tess-calfa-n paddle-calfa-tiny
    uv run python -m dev.ocr_eval.bookwide publish conf-tess-calfa-n conf-paddle-calfa-tiny
    uv run python -m dev.ocr_eval.bookwide publish corr-gemini-4-v4 corr-gemini-4-v4+rules …
    uv run python -m dev.ocr_eval.bookwide seed                  # the audit seed, private, once
    uv run python -m dev.ocr_eval.bookwide signals               # groups and signals per line
    uv run python -m dev.ocr_eval.bookwide check                 # what freeze requires
    uv run python -m dev.ocr_eval.bookwide freeze                # pins them before any review
    uv run python -m dev.ocr_eval.bookwide status

**Streams** (the manifest's ``engine``), all in layout ``review-2026``, one page file per page
of the book (every page of the layout with lines but the Paschal table):

- ``tess-calfa-n``, ``paddle-calfa-tiny``: the engines' readings;
- ``conf-tess-calfa-n``, ``conf-paddle-calfa-tiny``: their confidence records
  (``confidence.py``), the record's fields beside ``text`` as row extras;
- the trio, ``corr-gemini-4-v4`` (argon), ``corr-opus-5.5-v4-all``, ``corr-gpt-6.2-v4``, and
  each with ``+rules`` (the ``՚ի`` rule). Their header holds ``regions_sha256`` (the page's
  regions in reading order), ``fallback`` (lines holding the OCR in place of an answer,
  ``{region: {reason, asked}}``, with a row of that OCR) and ``no_reading`` (lines with no
  row); a ``+rules`` page also names its ``source``, the base page it was made from, and
  is published only if its lines are ``apply_rules`` of that page's;
- ``signals-trio``: one row per line, its draft text and what routes it (``signals``).

**Local predictions** come from ``runs/bookwide/predictions/`` (the ``book`` set, scratch,
gitignored), or ``--from`` another folder of predictions files (a dry run publishes the
committed ceiling files). A page is published only when every line of it has a reading
or a ``no_reading`` entry and none has a ``failures`` entry: run the engine again first.
Publishing is idempotent, so every step can be re-run after a stop: a page whose readings
are unchanged adds nothing, and a changed one supersedes its current record.

**Groups** (Phase 11, "Groups"): a line is ``consensus`` when the trio's ``+rules`` readings
agree (``consensus.agreed``), no member fell back or gave no reading on it (maintainer,
B5, 2026-12-03: a fallback line goes to the human pass) and no adopted routing rule fires;
every other line is ``flagged``. The routing rules read the whole book (day rows run across
pages, near-duplicates are counted book-wide), so ``signals`` always computes every page
and takes no ``--pages``. It publishes page by page, so each header carries the run's
``inputs_sha256`` (``inputs_sha256``), and a run stopped part-way fails ``check`` until
``signals`` runs again. ``freeze`` pins the signals the
groups came from (the manifest as of that moment) in ``data/ocr_outputs/freezes/``, before
anyone reviews, and only when ``check`` finds nothing: every page's signals made from
today's settings (not ``--partial``) and from the current page of both engines and the
three ``+rules`` members, all in one run (one ``inputs_sha256``), every ``+rules`` page made from its member's current page, every
stream read with today's drop-cap list and cut, both confidence streams published, and no
upload queued. A later re-read supersedes readings but not the frozen groups (Phase 11,
rule 2).

**Audit numbers** (maintainer, 2026-12-03/04): *u* is drawn by the labeler's seed, not
here, with ``audit_u``. ``bookwide seed`` makes the seed (``secrets.token_hex(32)``) before
``signals`` runs, in ``grabar-ocr-private/audit/review-2026/cycle1/seed.json``; the draw
(``draw.jsonl``) goes beside it. Only ``seed_sha256``, sha256 of the seed's hex string,
goes public, in the freeze file; the seed itself is never printed or logged, and a seed
path inside this repo is refused. ``signals`` refuses to run without the seed (but for a
``--partial`` dry run) and writes its ``seed_sha256`` into every page's header, so a new
seed means new signals; ``check`` and ``freeze`` require every page's to be the current
seed's. The freeze file also lists each page's signals file (path and sha256). One audit
cycle so far (``CYCLE``): a second one adds a ``--cycle`` flag.

Publishing to ``gs://`` runs from the main checkout only (``outputs.in_worktree``);
``OCR_OUTPUTS_BUCKET=file:///…``, ``OCR_OUTPUTS_DIR`` and ``OCR_OUTPUTS_CACHE`` make a dry
run anywhere. No engine or API calls here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from dev.line_review import layout as layouts
from dev.line_review import transcribe as tr

from . import common, outputs
from .consensus import PRICE, agreed
from .correct import GEMINI_THINKING_BUDGET, MODELS, book_pages
from .routing import route_day_rows, route_hymn_tones, route_near_duplicates
from .rules import apply_rules
from .score import edits, normalize
from .typed import same

LAYOUT = layouts.LAYOUT_ID
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
PADDLE = "paddle-calfa-tiny"
# The trio, decided 2026-12-02, by ``correct.py --model``; the first member's reading is
# the draft where no two agree (maintainer, 2026-12-03: argon, the best on the 208 typed lines).
TRIO_MODELS = {"corr-gemini-4-v4": "gemini-4", "corr-opus-5.5-v4-all": "opus-5.5",
               "corr-gpt-6.2-v4": "gpt-6.2"}
TRIO = tuple(TRIO_MODELS)
RULES = "+rules"
RULED = tuple(m + RULES for m in TRIO)
CONF = "conf-"
CONFIDENCE = tuple(CONF + e for e in ENGINES)
SIGNALS = "signals-trio"
STREAMS = (*ENGINES, *CONFIDENCE, *TRIO, *RULED)
ROUTING = ("hymn tone codes", "day rows", "near-duplicates")

PREDICTIONS_DIR = common.BOOK_PREDICTIONS_DIR
FREEZE_FORMAT = "grabar-ocr bookwide freeze"
FREEZE_VERSION = 1
SEED_FORMAT = "grabar-ocr audit seed"
CYCLE = "cycle1"


def regions_sha256(regions: Sequence[str]) -> str:
    """The page's region list a correction was made with: sha256 of its regions in
    reading order, one per line, first 16 hex characters."""
    return hashlib.sha256("\n".join(regions).encode("utf-8")).hexdigest()[:16]


def audit_u(seed: str, stream: str, region: str) -> float:
    """A line's audit number *u* in [0, 1) for one ``stream`` of draws (``consensus-audit``,
    ``blank``, …): the first 13 hex digits (52 bits) of sha256(``seed:stream:region``).
    Each line gets its own number, whatever the other lines are (Poisson sampling, Phase 11,
    "The model behind the bound"), and ``stream`` keeps the draws independent.

    The labeler's seed draws with it, from the seed in ``grabar-ocr-private``. It moves to
    the stdlib-only ``grabar_shared`` package (``grabar_shared.audit.audit_u``, same
    signature) once that exists; ``tests/test_ocr_eval_bookwide.py`` pins its values."""
    digest = hashlib.sha256(f"{seed}:{stream}:{region}".encode()).hexdigest()
    return int(digest[:13], 16) / 16 ** 13


# ---------------------------------------------------------------------------- the audit seed


def seed_path() -> Path:
    """``<private>/audit/<layout>/<cycle>/seed.json`` (``CYCLE``), refusing when the private checkout
    isn't there (as ``tr.transcriptions_dir``): a seed must never land in this repo."""
    if not tr.PRIVATE_ROOT.is_dir():
        raise FileNotFoundError(
            f"no private checkout at {tr.PRIVATE_ROOT}: clone grabar-ocr-private beside this "
            "repo, or set GRABAR_OCR_PRIVATE to a checkout of it")
    return tr.PRIVATE_ROOT / "audit" / LAYOUT / CYCLE / "seed.json"


def resolve_seed(path: Path | None = None) -> Path:
    """The seed file: ``path``, or ``seed_path()``. A path inside this repo is refused:
    the repo is public."""
    path = Path(path) if path is not None else seed_path()
    if path.resolve().is_relative_to(common.REPO_ROOT.resolve()):
        raise SystemExit(f"{path} is inside this public repo: the seed lives in grabar-ocr-private")
    return path


def seed_sha256(seed: str) -> str:
    """The public commitment to a seed: sha256 of its hex string."""
    return hashlib.sha256(seed.encode("ascii")).hexdigest()


def make_seed(path: Path | None = None) -> dict:
    """Write a new seed (``secrets.token_hex(32)``) to ``path`` (``resolve_seed``; mode
    0600), once: refused if one is there. Returns its record without the seed
    (``seed_sha256`` and ``made_at``)."""
    path = resolve_seed(path)
    if path.exists():
        raise SystemExit(f"{path} exists: the seed of {CYCLE} is made")
    seed = secrets.token_hex(32)
    rec = {"format": SEED_FORMAT, "version": 1, "layout": LAYOUT, "cycle": CYCLE, "seed": seed,
           "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
           "formula": "dev/ocr_eval/bookwide.audit_u (grabar_shared.audit.audit_u)"}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(rec, indent=1) + "\n")
    return {k: v for k, v in rec.items() if k != "seed"} | {"seed_sha256": seed_sha256(seed)}


def load_seed(path: Path | None = None) -> dict:
    """The seed file's record (``resolve_seed``); ``SystemExit`` if there is none."""
    path = resolve_seed(path)
    if not path.exists():
        raise SystemExit(f"no seed at {path}: run `bookwide seed` before `signals`")
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec.get("format") != SEED_FORMAT or rec.get("layout") != LAYOUT:
        raise SystemExit(f"{path} is not a seed of layout {LAYOUT}")
    return rec


def _regions(page: int) -> list[str]:
    return [r for _, r in layouts.lines(page)]


# ---------------------------------------------------------------------------- publish


def _page_split(lines: Mapping, page_regions: Sequence[str]) -> dict:
    return {r: lines[r] for r in page_regions if r in lines}


def predictions_pages(stream: str, rec: dict, pages: Iterable[int]) -> tuple[dict, list[str], int]:
    """``({page: (lines, header)}, problems, unread)`` of a predictions file: the pages it
    covers whole, the problems that hold back pages it covers in part, and the number of
    pages it has no line of."""
    lines, no_reading = rec.get("lines", {}), rec.get("no_reading", {})
    fallback, failures = rec.get("fallback", {}), rec.get("failures", {})
    out, problems, unread = {}, [], 0
    for page in pages:
        regions = _regions(page)
        bad = [r for r in regions if r in failures]
        missing = [r for r in regions if r not in lines and r not in no_reading]
        if bad:
            problems.append(f"{stream} p{page}: {len(bad)} lines failed; run it again")
        elif len(missing) == len(regions):
            unread += 1
        elif missing:
            problems.append(f"{stream} p{page}: {len(missing)} of {len(regions)} lines "
                            "have no reading")
        else:
            header = {}
            if stream.startswith("corr-"):
                header = {"regions_sha256": regions_sha256(regions),
                          "fallback": _page_split(fallback, regions),
                          "no_reading": _page_split(no_reading, regions)}
            out[page] = (_page_split(lines, regions), header)
    return out, problems, unread


def confidence_pages(rows: Mapping[str, dict],
                     pages: Iterable[int]) -> tuple[dict, list[str], int]:
    """``({page: (lines, extras)}, problems, unread)`` of confidence records
    (``{region: record}``), as ``predictions_pages``."""
    out, problems, unread = {}, [], 0
    for page in pages:
        regions = _regions(page)
        have = [r for r in regions if r in rows]
        if not have:
            unread += 1
        elif len(have) < len(regions):
            problems.append(f"confidence p{page}: {len(regions) - len(have)} of "
                            f"{len(regions)} lines have no record")
        else:
            out[page] = ({r: rows[r]["text"] for r in regions},
                         {r: {k: v for k, v in rows[r].items() if k not in outputs.ROW_KEYS}
                          for r in regions})
    return out, problems, unread


def load_confidence(path: Path) -> tuple[dict, dict[str, dict]]:
    """Header and ``{region: record}`` of a confidence file (``confidence.write``)."""
    rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]
    return rows[0], {r["region"]: r for r in rows[1:]}


def rules_problem(out: outputs.Outputs, stream: str, page: int, lines: Mapping[str, str],
                  header: Mapping) -> str | None:
    """Why a ``+rules`` page can't be published as made from its member's current page:
    there is none in the manifest (unpublished, or its upload still queued), or the
    ``+rules`` lines aren't ``apply_rules`` of its lines with the same fallbacks (``rules``
    read an older or other file)."""
    base = stream.removesuffix(RULES)
    rec = out.current(LAYOUT, base, page)
    if rec is None:
        return (f"{stream} p{page}: {base} has no page in the manifest (publish it first, "
                "or `outputs push` its queued upload)")
    head, base_lines = out.read(rec)
    want = {r: apply_rules(t) for r, t in base_lines.items()}
    if dict(lines) != want or any(header.get(k) != head.get(k) for k in ("fallback", "no_reading")):
        return (f"{stream} p{page}: not the rule applied to {base}'s current page; "
                f"run `rules --set book {base}` again")
    return None


def publish(out: outputs.Outputs, stream: str, source: Path,
            pages: Sequence[int]) -> tuple[Counter, list[str]]:
    """Publish ``stream``'s pages from the predictions folder ``source``. Returns counts
    (``published``, ``unchanged``, ``queued``, and ``unread``: pages the file has no line
    of) and the problems that hold back the others."""
    if stream not in STREAMS:
        raise ValueError(f"{stream}: not a stream of the run ({', '.join(STREAMS)})")
    counts: Counter = Counter()
    if stream.startswith(CONF):
        path = source / "confidence" / f"{stream.removeprefix(CONF)}.jsonl"
        if not path.exists():
            return counts, [f"{stream}: no confidence file {path}"]
        header, records = load_confidence(path)
        settings = header["settings"]
        split, problems, unread = confidence_pages(records, pages)
        split = {p: (lines, {}, ex) for p, (lines, ex) in split.items()}
    else:
        path = source / f"{stream}.json"
        if not path.exists():
            return counts, [f"{stream}: no predictions file {path}"]
        rec = json.loads(path.read_text(encoding="utf-8"))
        settings = rec["settings"]
        split, problems, unread = predictions_pages(stream, rec, pages)
        split = {p: (lines, header, None) for p, (lines, header) in split.items()}
    if unread:
        counts["unread"] = unread
    for page, (lines, header, extras) in sorted(split.items()):
        if stream.endswith(RULES):
            if (why := rules_problem(out, stream, page, lines, header)):
                problems.append(why)
                continue
            header = {**header, "source": out.current(LAYOUT, stream.removesuffix(RULES), page).path}
        before = out.current(LAYOUT, stream, page)
        rec = out.publish(layout=LAYOUT, engine=stream, settings=settings, page=page,
                          lines=lines, header=header, extras=extras)
        counts["queued" if rec is None else "unchanged" if rec == before else "published"] += 1
    return counts, problems


# ---------------------------------------------------------------------------- signals


def _drop_cap_regions() -> set[str]:
    """The regions of the drop-cap list (``common.DROP_CAPS``, every rule's)."""
    rows = common.DROP_CAPS.read_text(encoding="utf-8").splitlines()[1:]
    return {json.loads(r)["region"] for r in rows if r.strip()}


def drop_caps_problems(out: outputs.Outputs, pages: Sequence[int]) -> list[str]:
    """Pages of the engines, their confidence records and the trio not read with today's
    drop-cap list and cut (``common.drop_caps_settings``): read before the list changed (a
    re-run of the sweep changes its ``list_sha256``), or without ``--drop-caps``."""
    want = common.drop_caps_settings()
    table = out.settings_table()
    problems = []
    for stream in (*ENGINES, *CONFIDENCE, *TRIO):
        stale = [p for p in pages if (rec := out.current(LAYOUT, stream, p)) is not None
                 and table.get(rec.settings, {}).get("drop_caps") != want]
        if stale:
            problems.append(f"{stream}: {len(stale)} pages read with other drop-cap settings "
                            f"(e.g. p{stale[0]}); read them again with --drop-caps")
    return problems


def provenance_problems(out: outputs.Outputs, pages: Sequence[int]) -> list[str]:
    """``+rules`` pages whose ``source`` is no longer their member's current page."""
    problems = []
    for stream in RULED:
        for page in pages:
            rec = out.current(LAYOUT, stream, page)
            if rec is None:
                continue
            base = out.current(LAYOUT, stream.removesuffix(RULES), page)
            made_from = out.read(rec)[0].get("source")
            if base is None or made_from != base.path:
                problems.append(f"{stream} p{page}: made from {made_from}, "
                                f"not the current {base.path if base else None}; run `rules` "
                                "and publish it again")
    return problems


def line_signals(order: Sequence[tuple[str, str]], engines: Mapping[str, Mapping[str, str]],
                 members: Mapping[str, Mapping[str, str]],
                 fell_back: Mapping[str, Mapping[str, str]],
                 drop_caps: set[str] = frozenset()) -> dict[str, dict]:
    """Each line's signals, by region. ``order``: ``(line id, region)`` of every line of the
    book, in reading order; ``engines`` and ``members`` (the trio's ``+rules`` readings,
    in ``TRIO`` order): ``{region: text}``; ``fell_back``: per member, ``{region: why}``
    for its fallback, no-reading and missing lines.

    A row: ``text`` (the draft: the shared reading where all three agree, else one two of
    them give, else the first member's, else Paddle's with the rule), ``draft_from``,
    ``voters`` (the members whose reading is the draft), ``agree`` (all three readings the
    same), ``engines_agree``, ``distances`` (character edits between members' readings,
    ``"a b": n``), ``fallback`` (``{member: why}``), ``routes`` (``{rule: reason}``),
    ``drop_cap`` and ``group``."""
    ids = {r: i for i, r in order}
    names = list(members)
    paddle_r = {r: apply_rules(t) for r, t in engines.get(PADDLE, {}).items()}
    # The routing rules read the text the first pass would publish (as consensus.main): the
    # first member's where it has one, Paddle + the rule elsewhere; hymn tones read Paddle.
    text = {ids[r]: t for r, t in {**paddle_r, **members[names[0]]}.items() if r in ids}
    by_id = [i for i, _ in order]
    routed = {"hymn tone codes": route_hymn_tones(
                  {ids[r]: t for r, t in engines.get(PADDLE, {}).items() if r in ids}),
              "day rows": route_day_rows(text, by_id),
              "near-duplicates": route_near_duplicates(text)}
    out = {}
    for lid, r in order:
        readings = {m: members[m][r] for m in names if r in members[m]}
        shared = agreed(r, [members[m] for m in names])
        draft, src = shared, names[0] if shared is not None else None
        if draft is None:
            for m, t in readings.items():
                if sum(same(t, u) for u in readings.values()) >= 2:
                    draft, src = t, m
                    break
        if draft is None and readings:
            src = names[0] if names[0] in readings else next(iter(readings))
            draft = readings[src]
        if draft is None and r in paddle_r:
            draft, src = paddle_r[r], PADDLE + RULES
        fallback = {m: fell_back[m][r] for m in names if r in fell_back.get(m, {})}
        routes = {rule: hits[lid] for rule, hits in routed.items() if lid in hits}
        e = [engines[x].get(r) for x in ENGINES]
        out[r] = {
            "text": draft, "draft_from": src,
            "voters": [m for m, t in readings.items() if draft is not None and same(t, draft)],
            "agree": shared is not None,
            "engines_agree": None if None in e else normalize(e[0]) == normalize(e[1]),
            "distances": {f"{a} {b}": edits(normalize(readings[a]), normalize(readings[b]))
                          for i, a in enumerate(names) for b in names[i + 1:]
                          if a in readings and b in readings},
            "fallback": fallback, "routes": routes, "drop_cap": r in drop_caps,
            "group": "consensus" if shared is not None and not fallback and not routes
            else "flagged"}
    return out


def current_sources(out: outputs.Outputs, pages: Sequence[int]) -> dict[int, dict[str, str]]:
    """``{page: {stream: path}}``: the current page of both engines and the three ``+rules``
    members, on every page that has one: what ``signals`` reads."""
    return {page: {s: rec.path for s in (*ENGINES, *RULED)
                   if (rec := out.current(LAYOUT, s, page)) is not None} for page in pages}


def inputs_sha256(sources: Mapping[int, Mapping[str, str]], commitment: str | None) -> str:
    """One hash of everything a ``signals`` run read, book-wide: the sorted (stream, page,
    path) of its sources and the seed's ``seed_sha256``. Every page of one complete run
    carries the same value, so pages left from an interrupted run, or from a run on other
    inputs, show up as different ones."""
    rows = sorted((stream, page, path) for page, srcs in sources.items()
                  for stream, path in srcs.items())
    return hashlib.sha256(json.dumps([rows, commitment]).encode("utf-8")).hexdigest()


def signals_settings(partial: bool = False) -> dict:
    """The signals' settings; ``partial`` (a dry run's) gives other settings, so its pages
    can't be frozen."""
    return {"members": list(RULED), "engines": list(ENGINES),
            "routing": list(ROUTING), "consensus": "typed.same; no member fell back (B5)",
            "draft": f"shared, else two of three, else {RULED[0]}",
            "drop_caps": common.drop_caps_settings(), "partial": partial}


def signals(out: outputs.Outputs, partial: bool = False, seed: Path | None = None) -> dict:
    """Compute every line's signals over the whole book, from the current published streams,
    and publish them per page as ``signals-trio``: every page, since the routing rules read
    the whole book (a page whose signals didn't change adds nothing). Every page needs both
    engines; a member's page missing stops it, and so does a page read with other drop-cap
    settings than today's (``drop_caps_problems``), unless ``partial`` (a dry run on the files
    one has: a member's missing page counts its lines as the member's ``missing``, and the
    signals are marked ``partial`` in their settings). A ``+rules`` page not made from its
    member's current page always stops it, and so does a missing audit seed (``seed``: its
    path, default ``seed_path()``), which must be made first, unless ``partial``. Each page's
    header holds the seed's ``seed_sha256`` (null for a partial run without one) and the
    run's ``inputs_sha256``. Pages are published one by one, so a run stopped part-way
    leaves pages of two runs; ``check`` finds them by their ``inputs_sha256``. Returns a
    summary."""
    try:
        commitment = seed_sha256(load_seed(seed)["seed"])
    except SystemExit:
        if not partial:
            raise
        commitment = None
    pages = book_pages()
    problems = provenance_problems(out, pages)
    if not partial:
        problems += drop_caps_problems(out, pages)
    if problems:
        raise SystemExit("\n".join(problems))
    order = [(i, r) for p in pages for i, r in layouts.lines(p)]
    engines: dict[str, dict] = {e: {} for e in ENGINES}
    members: dict[str, dict] = {m: {} for m in RULED}
    fell_back: dict[str, dict] = {m: {} for m in members}
    sources: dict[int, dict] = {}
    missing = []
    for page in pages:
        sources[page] = {}
        regions = _regions(page)
        for stream in (*ENGINES, *members):
            rec = out.current(LAYOUT, stream, page)
            if rec is None:
                missing.append(f"{stream} p{page}")
                if stream in members:
                    fell_back[stream].update({r: "missing" for r in regions})
                continue
            sources[page][stream] = rec.path
            head, lines = out.read(rec)
            target = engines[stream] if stream in engines else members[stream]
            target.update({r: t for r, t in lines.items() if t is not None})
            if stream in members:
                for r in regions:
                    if r in head.get("fallback", {}):
                        fell_back[stream][r] = f"fallback: {head['fallback'][r]['reason']}"
                    elif r in head.get("no_reading", {}):
                        fell_back[stream][r] = f"no reading: {head['no_reading'][r]['reason']}"
                    elif r not in lines:
                        fell_back[stream][r] = "missing"
    no_engine = [m for m in missing if not m.startswith("corr-")]
    if no_engine or (missing and not partial):
        raise SystemExit(f"{len(missing)} pages not published yet, e.g. {', '.join(missing[:5])}"
                         + ("" if no_engine else " (--partial: count their lines as missing)"))
    rows = line_signals(order, engines, members, fell_back, _drop_cap_regions())
    settings = signals_settings(partial)
    inputs = inputs_sha256(sources, commitment)
    counts: Counter = Counter()
    for page in pages:
        regions = _regions(page)
        before = out.current(LAYOUT, SIGNALS, page)
        rec = out.publish(
            layout=LAYOUT, engine=SIGNALS, settings=settings, page=page,
            lines={r: rows[r]["text"] for r in regions},
            header={"sources": sources[page], "seed_sha256": commitment,
                    "inputs_sha256": inputs},
            extras={r: {k: v for k, v in rows[r].items() if k != "text"} for r in regions})
        counts["queued" if rec is None else "unchanged" if rec == before else "published"] += 1
    full = {r for p in pages if len(sources[p]) == len(ENGINES) + len(RULED) for r in _regions(p)}
    return {"pages": counts, **summarize(rows, full)}


def summarize(rows: Mapping[str, dict], full: set[str]) -> dict:
    """Counts over every line, and over ``full`` (the lines of pages every member has)."""
    n = len(rows)
    groups = Counter(row["group"] for row in rows.values())
    on = [rows[r] for r in full if r in rows]
    by_rule = Counter(rule for row in rows.values() for rule in row["routes"])
    return {"lines": n, "groups": dict(groups),
            "routed": dict(by_rule),
            "fallback_lines": sum(bool(row["fallback"]) for row in on),
            "full_pages_lines": len(on),
            "agree_on_full": sum(row["agree"] for row in on),
            "consensus_on_full": sum(row["group"] == "consensus" for row in on)}


# ---------------------------------------------------------------------------- check, freeze


def freeze_path(out: outputs.Outputs) -> Path:
    """``freezes/<layout>-<cycle>.json`` beside the manifest. One cycle so far (``CYCLE``);
    a second audit cycle adds a ``--cycle`` flag through ``seed``, ``signals``, ``check`` and
    ``freeze`` together."""
    return out.manifest_path.parent / "freezes" / f"{LAYOUT}-{CYCLE}.json"


def seed_problems(out: outputs.Outputs, pages: Sequence[int],
                  seed: Path | None = None) -> tuple[str | None, list[str]]:
    """``(commitment, problems)``: the current seed's ``seed_sha256`` (None without a seed,
    which is a problem), and the pages whose signals were made with another seed or none."""
    try:
        commitment = seed_sha256(load_seed(seed)["seed"])
    except SystemExit as e:
        return None, [str(e)]
    problems = [f"p{page}: signals made with another audit seed (or none); run `signals` again"
                for page in pages if (rec := out.current(LAYOUT, SIGNALS, page)) is not None
                and out.read(rec)[0].get("seed_sha256") != commitment]
    return commitment, problems


def inputs_problems(out: outputs.Outputs, pages: Sequence[int],
                    commitment: str | None) -> list[str]:
    """Pages whose signals don't carry the ``inputs_sha256`` of the current streams over the
    whole book (``current_sources``) and ``commitment``: made from inputs superseded since,
    or left by a run that was stopped before it published every page."""
    want = inputs_sha256(current_sources(out, book_pages()), commitment)
    stale = [page for page in pages if (rec := out.current(LAYOUT, SIGNALS, page)) is not None
             and out.read(rec)[0].get("inputs_sha256") != want]
    if not stale:
        return []
    return [f"{len(stale)} pages' signals weren't made in one run from today's inputs "
            f"(e.g. p{stale[0]}): a run stopped part-way, or inputs changed since; "
            "run `signals` again"]


def confidence_problems(out: outputs.Outputs, pages: Sequence[int]) -> list[str]:
    """Pages without confidence records, or whose records don't read as their engine's
    current page does."""
    problems = []
    for page in pages:
        for stream in CONFIDENCE:
            conf = out.current(LAYOUT, stream, page)
            engine = out.current(LAYOUT, stream.removeprefix(CONF), page)
            if conf is None:
                problems.append(f"p{page}: no {stream}")
            elif engine is not None:
                read, texts = out.read(conf)[1], out.read(engine)[1]
                differ = [r for r in texts if r not in read or common.reading(read[r] or "")
                          != common.reading(texts[r] or "")]
                if differ:
                    problems.append(f"p{page}: {stream} reads {len(differ)} lines otherwise than "
                                    f"{engine.engine}'s current page; read it again")
    return problems


def check(out: outputs.Outputs, pages: Sequence[int] | None = None,
          seed: Path | None = None) -> list[str]:
    """What stops a freeze, over the whole book; with ``pages``, over those (a smoke run's,
    whose signals are ``--partial``: their settings may be partial, nothing else changes):

    - no audit seed (``seed``: its path, default ``seed_path()``), or a page whose signals
      were made with another seed (``seed_problems``);
    - a page without signals, or with signals made with other settings than today's (a
      changed drop-cap list, or ``--partial``);
    - signals that didn't read both engines and the three ``+rules`` members, or read a
      page of theirs that has been superseded since;
    - signals not made in one complete run from today's inputs (``inputs_problems``);
    - a ``+rules`` page not made from its member's current page (``provenance_problems``);
    - a stream read with other drop-cap settings (``drop_caps_problems``);
    - a page without confidence records, or whose records don't read as the engine's
      current page does (``confidence_problems``);
    - uploads still queued."""
    smoke = pages is not None
    pages = book_pages() if pages is None else list(pages)
    commitment, problems = seed_problems(out, pages, seed)
    want = out.settings_table()
    settings = [signals_settings()] + ([signals_settings(partial=True)] if smoke else [])
    needed = (*ENGINES, *RULED)
    for page in pages:
        rec = out.current(LAYOUT, SIGNALS, page)
        if rec is None:
            problems.append(f"p{page}: no signals")
            continue
        if want.get(rec.settings) not in settings:
            problems.append(f"p{page}: signals made with other settings (--partial, or the "
                            "drop-cap list changed since); run `signals` again")
        sources = out.read(rec)[0]["sources"]
        lacking = [s for s in needed if s not in sources]
        if lacking:
            problems.append(f"p{page}: signals made without {', '.join(lacking)}")
        for stream, path in sources.items():
            cur = out.current(LAYOUT, stream, page)
            if cur is None or cur.path != path:
                problems.append(f"p{page}: signals read {path}, but {stream}'s current page is "
                                f"{cur.path if cur else None}; run `signals` again")
    problems += inputs_problems(out, pages, commitment)
    problems += confidence_problems(out, pages)
    problems += provenance_problems(out, pages)
    problems += drop_caps_problems(out, pages)
    if out.pending():
        problems.append(f"{len(out.pending())} pages queued for upload: run `outputs push`")
    return problems


def freeze(out: outputs.Outputs, seed: Path | None = None) -> dict:
    """Pin the groups of the whole book: the manifest as of now (its records and the sha256
    of those lines), each page's signals file (path and sha256), the signals' settings, each
    group's size, and ``seed_sha256``, the commitment to the audit seed (``seed``: its
    path, default ``seed_path()``). Written once; refused if the cycle is frozen, while
    ``check`` finds anything (among it, signals made with another seed, or without one)."""
    path = freeze_path(out)
    if path.exists():
        raise SystemExit(f"{path} exists: the groups of {CYCLE} are frozen")
    pages = book_pages()
    problems = check(out, seed=seed)
    if problems:
        raise SystemExit(f"can't freeze ({len(problems)} problems):\n  " + "\n  ".join(problems[:20]))
    seed_rec = load_seed(seed)
    text = out.manifest_path.read_text(encoding="utf-8")
    groups: Counter = Counter()
    sids = set()
    files = {}
    for page in pages:
        rec = out.current(LAYOUT, SIGNALS, page)
        sids.add(rec.settings)
        files[str(page)] = {"path": rec.path, "sha256": rec.sha256}
        groups.update(row["group"] for row in out.read_rows(rec)[1].values())
    commit, dirty = outputs.git_commit()
    rec = {"format": FREEZE_FORMAT, "version": FREEZE_VERSION, "layout": LAYOUT,
           "cycle": CYCLE, "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
           "commit": commit, "dirty": dirty, "bucket": out.bucket.url,
           "manifest": {"records": len(text.splitlines()) - 1,
                        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()},
           "signals": {"engine": SIGNALS, "settings": sorted(sids), "pages": len(pages),
                       "files": files},
           "lines": sum(groups.values()), "groups": dict(sorted(groups.items())),
           "seed_sha256": seed_sha256(seed_rec["seed"])}
    outputs._write_atomic(path, (json.dumps(rec, ensure_ascii=False, indent=1) + "\n").encode())
    return rec


def check_freeze(out: outputs.Outputs) -> list[str]:
    """Whether the manifest still begins with the lines the freeze pinned (it is
    append-only, so anything else means it was rewritten), and still lists each pinned
    signals file with its sha256."""
    rec = json.loads(freeze_path(out).read_text(encoding="utf-8"))
    lines = out.manifest_path.read_text(encoding="utf-8").splitlines(keepends=True)
    head = "".join(lines[:rec["manifest"]["records"] + 1])
    problems = []
    if hashlib.sha256(head.encode("utf-8")).hexdigest() != rec["manifest"]["sha256"]:
        problems.append(f"the manifest's first {rec['manifest']['records']} records are not "
                        f"the ones {CYCLE} froze")
    listed = {(r.path, r.sha256) for r in out.records() if r.engine == SIGNALS}
    lost = [p for p, f in rec["signals"]["files"].items() if (f["path"], f["sha256"]) not in listed]
    if lost:
        problems.append(f"{len(lost)} frozen signals files are not in the manifest (e.g. p{lost[0]})")
    return problems


# ---------------------------------------------------------------------------- estimate

# Tokens of each member's run on the 103 corrected ceiling pages (8,556 lines), from
# docs/phase_11_ocr_comparison.md, "Book-wide cost of the trio" (argon: its fill of whole
# pages). Those runs logged argon's ``out`` without its thought tokens (before
# correct.call_gemini counted them), so they're added below at the thinking budget per call.
MEASURED_LINES = 8_556
MEASURED_TOKENS = {"corr-gemini-4-v4": (3.69e6, 0.20e6),
                   "corr-opus-5.5-v4-all": (1.26e6, 0.38e6),
                   "corr-gpt-6.2-v4": (0.57e6, 0.16e6)}


def estimate(lines: int, pages: int, margin: float = 0.15) -> list[dict]:
    """The trio's expected cost over ``lines`` lines on ``pages`` pages, per member: its
    measured tokens per line × ``lines`` at ``consensus.PRICE``, plus Gemini's thought
    tokens (the budget on every call, one call a page), all × (1 + ``margin``) for page
    retries and re-asks, which the measured runs don't include. The margin is a working
    figure, not a decided one."""
    rows = []
    for m in TRIO:
        provider = MODELS[TRIO_MODELS[m]][0]
        t_in, t_out = (t * lines / MEASURED_LINES for t in MEASURED_TOKENS[m])
        thoughts = GEMINI_THINKING_BUDGET * pages if provider == "gemini" else 0
        p_in, p_out = PRICE[m]
        base = (t_in * p_in + (t_out + thoughts) * p_out) / 1e6
        rows.append({"member": m, "provider": provider, "in": t_in, "out": t_out,
                     "thoughts": thoughts, "price": (p_in, p_out), "cost": base,
                     "with_margin": base * (1 + margin)})
    return rows


# ---------------------------------------------------------------------------- CLI


def _pages(arg: str | None) -> list[int] | None:
    """The pages named (``520,522``), or None for the whole book."""
    if not arg:
        return None
    book = book_pages()
    want = {int(x) for x in arg.split(",")}
    unknown = sorted(want - set(book))
    if unknown:
        raise SystemExit(f"not pages of the book: {unknown}")
    return [p for p in book if p in want]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("estimate", help="the trio's cost over the book (or --pages), per provider")
    e.add_argument("--margin", type=float, default=0.15,
                   help="for page retries and re-asks (default 0.15, a working figure)")
    p = sub.add_parser("publish", help="publish streams from local predictions files")
    p.add_argument("streams", nargs="+", choices=STREAMS, metavar="STREAM")
    p.add_argument("--from", dest="source", type=Path, default=PREDICTIONS_DIR,
                   help=f"folder of predictions files (default {PREDICTIONS_DIR})")
    s = sub.add_parser("signals", help="every line's signals and group, from the published "
                                       "streams (always the whole book)")
    s.add_argument("--partial", action="store_true",
                   help="dry run: a member's missing page counts its lines as missing, pages "
                        "read with other drop-cap settings are accepted, and the signals "
                        "can't be frozen")
    c = sub.add_parser("check", help="what stops a freeze (the book, or --pages for a smoke run)")
    sd = sub.add_parser("seed", help="make the audit seed in grabar-ocr-private (before signals)")
    f = sub.add_parser("freeze", help="pin the groups of the whole book before any review")
    st = sub.add_parser("status", help="pages published per stream")
    for x in (s, c, sd, f):
        x.add_argument("--seed", type=Path,
                       help=f"the seed file (default <private>/audit/{LAYOUT}/{CYCLE}/seed.json)")
    for x in (e, p, c, st):
        x.add_argument("--pages", help="comma-separated pages (default: the whole book)")
    a = ap.parse_args(argv)
    named = _pages(getattr(a, "pages", None))
    pages = named if named is not None else book_pages()

    if a.cmd == "estimate":
        n = sum(len(layouts.lines(pg)) for pg in pages)
        rows = estimate(n, len(pages), a.margin)
        print(f"{len(pages)} pages, {n:,} lines; prices per MTok from consensus.PRICE; "
              f"margin {a.margin:.0%}")
        for r in rows:
            print(f"  {r['provider']:<9} {r['member']:<22} in {r['in'] / 1e6:5.2f}M  "
                  f"out {r['out'] / 1e6:4.2f}M + thoughts {r['thoughts'] / 1e6:4.2f}M  "
                  f"at ${r['price'][0]} / ${r['price'][1]}:  ${r['cost']:6.2f}  "
                  f"with margin ${r['with_margin']:6.2f}")
        print(f"  {'trio':<32}{'':>52}${sum(r['cost'] for r in rows):6.2f}  "
              f"with margin ${sum(r['with_margin'] for r in rows):6.2f}")
        return

    if a.cmd == "seed":
        rec = make_seed(a.seed)
        print(f"seed of {CYCLE} made at {rec['made_at']}; seed_sha256 {rec['seed_sha256']}")
        return

    out = outputs.Outputs.from_env()
    if a.cmd == "publish":
        bad = False
        for stream in a.streams:
            counts, problems = publish(out, stream, a.source, pages)
            for line in problems:
                print(f"  {line}")
            print(f"{stream}: {dict(counts)}; {len(problems)} pages held back")
            bad = bad or bool(problems)
        sys.exit(1 if bad else 0)
    elif a.cmd == "signals":
        summary = signals(out, partial=a.partial, seed=a.seed)
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    elif a.cmd == "check":
        problems = check(out, named, seed=a.seed)
        for line in problems:
            print(line)
        print(f"{len(pages)} pages, {len(problems)} problems")
        sys.exit(1 if problems else 0)
    elif a.cmd == "freeze":
        rec = freeze(out, seed=a.seed)
        print(f"froze {rec['lines']:,} lines: {rec['groups']} -> {freeze_path(out)}")
    elif a.cmd == "status":
        for stream in (*STREAMS, SIGNALS):
            have = sum(out.current(LAYOUT, stream, pg) is not None for pg in pages)
            print(f"{stream:<28} {have}/{len(pages)} pages")
        if out.pending():
            print(f"{len(out.pending())} pages queued for upload: run `outputs push`")
        if freeze_path(out).exists():
            problems = check_freeze(out)
            print(f"{CYCLE} frozen" + (": " + "; ".join(problems) if problems else ", manifest intact"))


if __name__ == "__main__":
    main()
