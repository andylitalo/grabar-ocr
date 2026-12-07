"""The practice answer keys: check them against the OCR, and record Claude's verification
(docs/phase_12_hosted_labeler.md, "Practice pages" and "Contributors").

The maintainer types every line of the practice pages blank in ``/transcribe?set=practice``
(task ``practice``; ``transcribe.practice_sample``). Then:

    uv run python -m dev.line_review.practice check [PAGE ...] [--bundle DIR] [--out DIR]
    uv run python -m dev.line_review.practice verdict LINE VERDICT --key SHA [--note TEXT]
    uv run python -m dev.line_review.practice validate [PAGE ...]

- ``check`` writes a review sheet per page (``review_<N>.md``, with each line's crop and
  the page around it): the key, the three correctors' and the two engines' readings from
  the cycle1 seed bundle (``runs/labeler_seed/cycle1``, read only), whether each agrees
  with the key after the fold (``grabar_shared.text.fold``), the key's text-rule flags,
  the capital check on a drop-cap line, and the line's verdict so far. The sheet holds
  answers, so it goes to a new scratch directory outside this repo unless ``--out``
  names one.
- A Claude Code session works through the sheet, compares every key line with its crop,
  and records each verdict with ``verdict``: it appends to
  ``<private>/transcriptions/practice/verify_<N>.jsonl`` (format:
  ``grabar_shared.practice``), under the task's lock. ``--key`` is the key version the
  sheet showed (a prefix of its sha256, at least 8 hex digits): a key retyped since is
  refused, so a verdict always names the text that was compared.
- ``validate`` checks each page's verify file and says whether the key is ready to load:
  every line of the page typed (status ``done``) and marked ``agree`` at its current
  version (``grabar_shared.practice.unverified``, which the labeler's ``load-practice``
  uses too). Exit 0 when every page is ready, 1 when one isn't, 2 on a format error.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from grabar_shared import capitals as caps
from grabar_shared import practice as pv
from grabar_shared import text as tx
from PIL import Image

from . import crops, jsonfmt, layout, storage
from . import transcribe as tr

BUNDLE_DIR = tr.REPO_ROOT / "runs" / "labeler_seed" / "cycle1"
BUNDLE_FORMAT = ("labeler-seed", 3)  # labeler_app/src/labeler/bundle.py
CORRECTORS = ("argon", "opus", "gpt")
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
SHORT = 12  # hex digits of a key version shown on the sheet and passed to ``verdict``
MIN_SHORT = 8


class PracticeError(ValueError):
    """A key, bundle or verify file that can't be used as asked."""


# --- the key, the bundle and the verify file -----------------------------------------


def page_lines(page: int) -> list[dict]:
    """The page's lines in the layout, in reading order, each with its ``stratum``."""
    rec = layout.page_record(page)
    if rec is None:
        raise PracticeError(f"page {page} is not in layout {layout.LAYOUT_ID}")
    strata = {c["region"]: c["stratum"] for c in tr.candidates([rec])}
    return [{**ln, "stratum": strata.get(ln["region"])} for ln in rec["lines"]]


def key_texts(page: int, lines: list[dict] | None = None) -> tuple[dict[str, str], list[str]]:
    """``(key, untyped)``: region -> the key's text for each line of the page typed with
    status ``done``, and the ids of the lines that aren't (no record, or illegible or bad
    crop: a practice key needs the whole page)."""
    records = tr.load_page(page, tr.PRACTICE)
    key, untyped = {}, []
    for ln in lines if lines is not None else page_lines(page):
        rec = records.get(ln["region"])
        if rec is not None and rec["status"] == "done":
            key[ln["region"]] = rec["text"]
        else:
            untyped.append(ln["id"])
    return key, untyped


def read_bundle(page: int, bundle_dir: Path) -> dict[str, dict]:
    """The seed bundle's lines of the page, by region (read only)."""
    path = bundle_dir / f"page_{page}.jsonl"
    if not path.exists():
        raise PracticeError(f"no seed bundle page {path}: pass --bundle DIR")
    header, *lines = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if (header.get("format"), header.get("version")) != BUNDLE_FORMAT:
        raise PracticeError(f"{path}: not a {BUNDLE_FORMAT[0]} v{BUNDLE_FORMAT[1]} bundle")
    return {ln["region"]: ln for ln in lines}


def verify_path(page: int) -> Path:
    return tr.transcriptions_dir() / tr.PRACTICE / f"verify_{page}.jsonl"


def read_verify(page: int) -> tuple[list[dict], list[str]]:
    """``(records, errors)`` of the page's verify file; no file is no records, no errors."""
    path = verify_path(page)
    if not path.exists():
        return [], []
    return pv.parse(path.read_text(encoding="utf-8"), page)


# --- one line's checks ----------------------------------------------------------------


def key_flags(key: str) -> list[str]:
    """What the text rules flag in a key line (``grabar_shared.text``): characters
    outside the allowlist, pativ (the labeler sends its lines to the maintainer), and a
    standalone ի the ``՚ի`` rule would change. The fold's own changes (``.`` to ``․``, a
    line-end ``-`` to ``֊``) are expected and not flagged: the sheet shows the stored
    text instead."""
    folded = tx.fold(key)
    flags = [f"unlisted {tx.describe(c)} at {i}" for i, c in tx.unlisted(folded)]
    if tx.needs_review(folded):
        flags.append("pativ ՟: the labeler sends this line to the maintainer's review")
    if tx.apostrophe_i(folded) != folded:
        flags.append("a standalone ի: the ՚ի rule puts ՚ before it")
    return flags


def capital_check(key: str, bundle_line: dict | None, initial: str | None) -> dict | None:
    """A drop-cap line's capital: the key's letter beside every reader's (the bundle's
    capital check: ``typed``, the layout review's letter, and ``draft``, or the engines),
    and whether they all agree. None for a line with no capital."""
    letters = dict((bundle_line or {}).get("capital", {}).get("letters", {}))
    if not letters and not initial:
        return None
    if initial and caps.TYPED not in letters:
        letters[caps.TYPED] = initial
    key_letter = caps.letter(key)
    return {"key": key_letter, "letters": letters,
            "agree": key_letter is not None and all(v == key_letter for v in letters.values())}


def line_check(key: str, bundle_line: dict | None, initial: str | None = None) -> dict:
    """Everything the sheet says about one key line."""
    readings = (bundle_line or {}).get("readings", {})
    folded = tx.fold(key)
    agree = {r: tx.fold(readings[r]) == folded for r in (*CORRECTORS, *ENGINES) if r in readings}
    correctors = [tx.fold(readings[r]) for r in CORRECTORS if r in readings]
    cap = capital_check(key, bundle_line, initial)
    flags = key_flags(key)
    return {
        "version": pv.key_version(key),
        "stored": tx.normalize(key),
        "readings": {r: readings.get(r) for r in (*CORRECTORS, *ENGINES)},
        "agree": agree,
        "correctors_agree": len(correctors) == len(CORRECTORS) and len(set(correctors)) == 1,
        "key_is_consensus": all(agree.get(r) for r in CORRECTORS),
        "group": (bundle_line or {}).get("group"),
        "flags": flags,
        "capital": cap,
        "attention": bundle_line is None or not all(agree.get(r) for r in CORRECTORS)
        or bool(flags) or (cap is not None and not cap["agree"]),
    }


# --- the review sheet -----------------------------------------------------------------


INSTRUCTIONS = """\
You are verifying a practice answer key: the maintainer typed every line of this page
blank, and the key becomes both the page's final text and the answer contributors are
scored against. Check **every** line against its crop, not only the ones marked for
attention: the OCR readings are there to point at likely slips, and they can be wrong
where the key is right.

- Literal, as printed: keep pativ abbreviations with ՟, punctuation as printed. The fold
  makes look-alikes the same (`.` and `․`, `:` and `։`, `-` and `֊` at a line end), so
  they never make a key wrong. A standalone ի is stored as `՚ի` (the ՚ի rule).
- Open `context/<id>.png` (the page around the line) when the crop alone doesn't settle
  a letter.
- Record each verdict with the command under the line (it names the key version you
  saw): `agree`; `key-wrong --note "<the reading the print shows>; <why>"`; or
  `unsure --note "<what is unclear>"`. A retyped key line needs a new verdict: rerun
  `check` for a fresh sheet.
"""


def _code(s: str | None) -> str:
    if s is None:
        return "*(none)*"
    if s == "":
        return "*(empty)*"
    return "`" + s.replace("`", "ˋ").replace("|", "\\|") + "`"


def _verdict_cell(rec: dict | None, version: str | None) -> str:
    if rec is None:
        return "none yet"
    state = "current" if rec["key_sha256"] == version else "stale: made on another key text"
    note = f": {rec['note']}" if rec["note"] else ""
    return f"**{rec['verdict']}** ({state}, {rec['at']}){note}"


def sheet(page: int, bundle_dir: Path, out: Path) -> Path:
    """Write the page's review sheet and its crops under ``out``; return the sheet's path."""
    lines = page_lines(page)
    key, untyped = key_texts(page, lines)
    bundle = read_bundle(page, bundle_dir)
    records, errors = read_verify(page)
    latest = pv.current(records)
    image = Image.open(storage.render_path(page))
    gray = image.convert("L")
    (out / "crops").mkdir(parents=True, exist_ok=True)
    (out / "context").mkdir(parents=True, exist_ok=True)

    body, attention, consensus = [], [], 0
    for ln in lines:
        lid, region = ln["id"], ln["region"]
        crops.line_crop(gray, ln).save(out / "crops" / f"{lid}.png")
        crops.context_crop(image, ln, lines).save(out / "context" / f"{lid}.png")
        text = key.get(region)
        head = f"### {lid} · {ln['stratum']}"
        if text is None:
            body += [head + " · NOT TYPED", "", f"![{lid}](crops/{lid}.png)", "",
                     "The key has no `done` text for this line: type it in "
                     "`/transcribe?set=practice`, then rerun `check`.", ""]
            continue
        c = line_check(text, bundle.get(region), ln.get("initial"))
        if c["attention"]:
            attention.append(lid)
        consensus += c["key_is_consensus"]
        short = c["version"][:SHORT]
        body += [head + (" · attention" if c["attention"] else ""), "",
                 f"![{lid}](crops/{lid}.png)  ", f"[the page around it](context/{lid}.png) · "
                 f"region `{region}` · key version `{short}`", "",
                 "| reader | reading | = key after the fold |", "|---|---|---|",
                 f"| **key** | {_code(text)} | |"]
        if c["stored"] != text:
            body.append(f"| key as stored | {_code(c['stored'])} | |")
        for r, reading in c["readings"].items():
            same = "" if reading is None else ("yes" if c["agree"][r] else "**no**")
            body.append(f"| {r} | {_code(reading)} | {same} |")
        body += ["",
                 f"- correctors agree with each other: {'yes' if c['correctors_agree'] else 'no'};"
                 f" the key is their reading: {'yes' if c['key_is_consensus'] else '**no**'};"
                 f" seed group: {c['group'] or 'not in the bundle'}",
                 f"- key flags: {'; '.join(c['flags']) if c['flags'] else 'none'}"]
        if c["capital"]:
            cap = c["capital"]
            readers = ", ".join(f"{k} {v or '(none)'}" for k, v in cap["letters"].items())
            body.append(f"- capital: key {cap['key'] or '(none)'}; {readers}: "
                        + ("agree" if cap["agree"] else "**differ**"))
        body += [f"- verdict: {_verdict_cell(latest.get(region), c['version'])}",
                 f"- record: `uv run python -m dev.line_review.practice verdict {lid} "
                 f"agree --key {short}`", ""]

    if errors:  # a file with format errors says nothing about which lines are verified
        verified = f"unknown: **the verify file has format errors** ({verify_path(page)}): " \
            + "; ".join(errors)
    else:
        left = pv.unverified([ln["region"] for ln in lines], key, records)
        verified = f"{len(lines) - len(left)} of {len(lines)} lines"
    head = [f"# Practice key, page {page}: review sheet", "",
            f"Made {_now()} from the key in `{tr.transcriptions_dir() / tr.PRACTICE}` and the "
            f"seed bundle `{bundle_dir}`.", "", INSTRUCTIONS,
            "## Summary", "",
            f"- lines: {len(lines)}; typed: {len(key)}; not typed: {len(untyped)}"
            + (f" ({', '.join(untyped)})" if untyped else ""),
            f"- the key is the three correctors' reading after the fold on {consensus} "
            f"of {len(key)} typed lines",
            f"- marked for attention ({len(attention)}): {', '.join(attention) or 'none'}",
            f"- verified (typed, and agree at the current key): {verified}"]
    path = out / f"review_{page}.md"
    path.write_text("\n".join(head + ["", "## Lines", ""] + body), encoding="utf-8")
    return path


# --- verdicts -------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_verdict(line: str, verdict: str, key_short: str, note: str = "") -> dict:
    """Append one verdict to its page's verify file (made with its header if absent),
    under the practice task's lock. ``line``: a line id or region of the layout;
    ``key_short``: the key version the verdict was made on (a sha256 prefix). Refuses a
    line not typed, a key retyped since, and a verify file with format errors."""
    if len(key_short) < MIN_SHORT:
        raise PracticeError(f"--key needs at least {MIN_SHORT} hex digits of the key version")
    region = layout.region_of(line)
    if region is None or layout.id_of(region) is None:
        raise PracticeError(f"{line} is not a line of layout {layout.LAYOUT_ID}")
    page = layout.page_of(region)
    with tr.locked(tr.PRACTICE):
        key = tr.load_page(page, tr.PRACTICE).get(region)
        if key is None or key["status"] != "done":
            raise PracticeError(f"{line} has no typed key (status "
                                f"{key['status'] if key else 'none'})")
        version = pv.key_version(key["text"])
        if not version.startswith(key_short.lower()):
            raise PracticeError(f"{line}: the key is version {version[:SHORT]}, not {key_short}: "
                                "retyped since the sheet was made, or a wrong --key; "
                                "rerun check and compare again")
        rec = {"region": region, "key_sha256": version, "verdict": verdict,
               "note": note.strip(), "at": _now()}
        if errs := pv.record_errors(rec, page):
            raise PracticeError(f"{line}: {'; '.join(errs)}")
        path = verify_path(page)
        if path.exists():
            text = path.read_text(encoding="utf-8")
            _, errors = pv.parse(text, page)
            if errors:
                raise PracticeError(f"{path} has format errors, fix them first: {'; '.join(errors)}")
        else:
            text = jsonfmt.jsonl([pv.header(page)])
        if not text.endswith("\n"):
            text += "\n"
        storage.write_atomic(path, text + jsonfmt.jsonl([rec]))
    return rec


def readiness(page: int) -> dict:
    """Whether the page's key can be loaded: ``errors`` (the verify file's format errors;
    with any, nothing else is checked) and ``unverified`` (line id -> why it isn't
    ready: ``not typed``, ``no verdict``, ``stale``, ``key-wrong`` or ``unsure``;
    ``grabar_shared.practice.unverified``)."""
    lines = page_lines(page)
    key, _ = key_texts(page, lines)
    records, errors = read_verify(page)
    if errors:
        return {"page": page, "lines": len(lines), "errors": errors, "unverified": {}}
    ids = {ln["region"]: ln["id"] for ln in lines}
    left = pv.unverified(list(ids), key, records)
    return {"page": page, "lines": len(lines), "errors": [],
            "unverified": {ids[r]: why for r, why in left.items()}}


# --- command line ---------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m dev.line_review.practice",
                                 description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="write the review sheet of each page")
    c.add_argument("pages", type=int, nargs="*", default=list(tr.PRACTICE_PAGES))
    c.add_argument("--bundle", type=Path, default=BUNDLE_DIR,
                   help="the seed bundle with the readings (default: %(default)s)")
    c.add_argument("--out", type=Path, default=None,
                   help="where to write the sheets (default: a new scratch directory)")
    v = sub.add_parser("verdict", help="record one line's verdict")
    v.add_argument("line", help="line id (p497.003) or region")
    v.add_argument("verdict", choices=pv.VERDICTS)
    v.add_argument("--key", required=True, help="the key version the sheet showed")
    v.add_argument("--note", default="", help="required for key-wrong and unsure")
    val = sub.add_parser("validate", help="check the verify files; is each key ready?")
    val.add_argument("pages", type=int, nargs="*", default=list(tr.PRACTICE_PAGES))
    args = ap.parse_args(argv)

    try:
        if args.cmd == "check":
            if args.out is not None and args.out.resolve().is_relative_to(tr.REPO_ROOT):
                raise PracticeError(f"--out {args.out} is inside this repo: the sheet holds "
                                    "answers, so write it outside (or omit --out)")
            out = args.out or Path(tempfile.mkdtemp(prefix="practice-check-"))
            for page in args.pages:
                print(sheet(page, args.bundle, out))
            return 0
        if args.cmd == "verdict":
            rec = record_verdict(args.line, args.verdict, args.key, args.note)
            print(f"{args.line}: {rec['verdict']} -> {verify_path(layout.page_of(rec['region']))}")
            return 0
        status = 0
        for page in args.pages:
            r = readiness(page)
            if r["errors"]:
                status = 2
                print(f"p{page}: format errors in {verify_path(page)}:")
                print("\n".join(f"  {e}" for e in r["errors"]))
                continue
            left = r["unverified"]
            untyped = sum(why == "not typed" for why in left.values())
            if untyped == r["lines"]:
                status = max(status, 1)
                print(f"p{page}: not ready: none of its {r['lines']} lines typed")
            elif left:
                status = max(status, 1)
                print(f"p{page}: not ready: {untyped} of {r['lines']} lines not typed, "
                      f"{len(left) - untyped} typed lines not verified")
                for lid, why in left.items():
                    print(f"  {lid}: {why}")
            else:
                print(f"p{page}: ready: all {r['lines']} lines typed and marked agree")
        return status
    except (PracticeError, FileNotFoundError) as e:  # FileNotFoundError: no private checkout
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
