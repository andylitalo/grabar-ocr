"""The practice answer keys: check them against the OCR, and record Claude's verification
(docs/phase_12_hosted_labeler.md, "Practice pages" and "Contributors").

The maintainer types every line of the practice pages blank in ``/transcribe?set=practice``
(task ``practice``; ``transcribe.practice_sample``). Then:

    uv run python -m dev.line_review.practice check [PAGE ...] [--bundle DIR] [--out DIR]
        [--hires [--pdfs DIR]]
    uv run python -m dev.line_review.practice verdict LINE VERDICT --key SHA [--note TEXT]
    uv run python -m dev.line_review.practice validate [PAGE ...]
    uv run python -m dev.line_review.practice worn LINE --word W --letter L --looks X [--note TEXT]
    uv run python -m dev.line_review.practice worn LINE --word W --letter L --drop

Each command takes ``--task grown`` for the grown checks' answers instead (Phase 12, "R1
design", Part 3; maintainer, 2026-12-23): ``labeler.cli grow-checks --transcriptions``
writes ``<private>/transcriptions/grown/page_<N>.json`` with the lines that qualify, and
their verdicts and poorly printed letters go beside them, in the same formats. The sheet
(``grown_<N>.md``) and ``validate`` then cover only those lines, not the whole page, and
the pages default to every page with a ``grown/`` file. ``labeler.cli load-grown`` loads
them once every line is marked ``agree``.

- ``check`` writes a review sheet per page (``review_<N>.md``, with each line's crop and
  the page around it): the key, the correctors' and the raw engines' readings from the
  cycle1 seed bundle (``runs/labeler_seed/cycle1`` under the book's data root, read only,
  through the labeler's own reader, ``labeler.bundle.read_page``: the Տօնացոյց's v3 has
  the trio and the two Calfa engines, another book's v4 names its own in its header),
  whether each agrees with the key after the fold (``grabar_shared.text.fold``), the
  key's text-rule flags, the capital check on a drop-cap line, and the line's verdict so
  far. The sheet holds answers, so it goes to a new scratch directory outside this repo
  unless ``--out`` names one, outside the book's data root too. With ``--hires`` it also
  cuts each line from the page PDF (``data/pages/<N>.pdf`` under the book's data root, or
  ``--pdfs DIR``) rendered at the scan's own resolution, at least twice the render's
  (``hires_page``), with the same polygon scaled: the 300-DPI render blurs the faded
  letters that tell ղ from զ or գ from դ.
- A Claude Code session works through the sheet, compares every key line with its crop,
  and records each verdict with ``verdict``: it appends to
  ``<private>/transcriptions/practice/verify_<N>.jsonl`` (format:
  ``grabar_shared.practice``), under the task's lock. ``--key`` is the key version the
  sheet showed (a prefix of its sha256, at least 8 hex digits): a key retyped since is
  refused, so a verdict always names the text that was compared.
- ``validate`` checks each page's verify file and says whether the key is ready to load:
  every line of the page typed (status ``done``) and marked ``agree`` at its current
  version (``grabar_shared.practice.unverified``, which the labeler's ``load-practice``
  uses too), and every poorly printed letter recorded still fits the key
  (``worn_problems``). Exit 0 when every page is ready, 1 when one isn't, 2 on a format
  error.
- ``worn`` records a poorly printed letter (maintainer, 2026-12-08; Phase 12, "Text
  rules"): the key keeps the letter the context makes clear, and the print there looks
  like ``--looks``. The place is word ``W``, letter ``L`` of the key line as the labeler
  shows it (``text.normalize``; words and letters counted from 1, as the practice
  feedback counts words, or from the end when negative: ``-1`` is the last; a word's
  letters are its Armenian letters, so ``՚`` and punctuation don't count). It writes ``<private>/transcriptions/practice/worn_<N>.jsonl``
  (format: ``grabar_shared.practice``) under the task's lock, pinned to the key's current
  version; ``--drop`` removes the record at that place. The practice feedback explains
  the convention where a contributor typed the look-alike there.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import books
import fitz  # PyMuPDF, as data_prep.pdf_slicer
from grabar_shared import capitals as caps
from grabar_shared import ids
from grabar_shared import practice as pv
from grabar_shared import text as tx
from PIL import Image

from data_prep.pdf_slicer import pdf_to_images

from . import crops, jsonfmt, layout, storage
from . import transcribe as tr

BUNDLE_DIR = tr.REPO_ROOT / "runs" / "labeler_seed" / "cycle1"  # the chosen book's
PDF_DIR = tr.REPO_ROOT / "data" / "pages"  # <N>.pdf, one page each (gitignored)
# A v3 bundle's readers (the Տօնացոյց's: the trio, then the raw Calfa engines); a v4
# header names its own (``engines``, ``raw``: labeler_app/src/labeler/bundle.py)
CORRECTORS = ("argon", "opus", "gpt")
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
GROWN = "grown"  # the grown checks' task (labeler.grown; Phase 12, "R1 design", Part 3)
TASKS = (tr.PRACTICE, GROWN)
SHORT = 12  # hex digits of a key version shown on the sheet and passed to ``verdict``
MIN_SHORT = 8
HIRES_MIN = 2  # the hires crop's resolution is at least this many times the render's


class PracticeError(ValueError):
    """A key, bundle or verify file that can't be used as asked."""


# --- the key, the bundle and the verify file -----------------------------------------


def page_lines(page: int, task: str = tr.PRACTICE) -> list[dict]:
    """The page's lines in the layout, in reading order, each with its ``stratum``: every
    line for a practice key, which needs the whole page; for ``grown``, only the lines
    with a record in the task's page file (``labeler.cli grow-checks`` writes the lines
    that qualify, not the page)."""
    rec = layout.page_record(page)
    if rec is None:
        raise PracticeError(f"page {page} is not in layout {layout.LAYOUT_ID}")
    strata = {c["region"]: c["stratum"] for c in tr.candidates([rec])}
    lines = rec["lines"]
    if task == GROWN:
        records = tr.load_page(page, task)
        lines = [ln for ln in lines if ln["region"] in records]
    return [{**ln, "stratum": strata.get(ln["region"])} for ln in lines]


def key_texts(page: int, lines: list[dict] | None = None,
              task: str = tr.PRACTICE) -> tuple[dict[str, str], list[str]]:
    """``(key, untyped)``: region -> the key's text for each line of the page typed with
    status ``done``, and the ids of the lines that aren't (no record, or illegible or bad
    crop: a practice key needs the whole page). ``task``: ``practice`` or ``grown``."""
    records = tr.load_page(page, task)
    key, untyped = {}, []
    for ln in lines if lines is not None else page_lines(page, task):
        rec = records.get(ln["region"])
        if rec is not None and rec["status"] == "done":
            key[ln["region"]] = rec["text"]
        else:
            untyped.append(ln["id"])
    return key, untyped


@dataclass(frozen=True)
class Bundle:
    """A seed bundle page: its lines by region, and the readers their ``readings`` are
    keyed by, the correctors and then the raw engines."""

    lines: dict[str, dict]
    correctors: tuple[str, ...] = CORRECTORS
    engines: tuple[str, ...] = ENGINES


def read_bundle(page: int, bundle_dir: Path) -> Bundle:
    """The seed bundle's page (read only), by the labeler's own reader
    (``labeler.bundle.read_page``: v3 or v4, its header checked). A v3 bundle is the
    Տօնացոյց's, read by ``CORRECTORS`` and ``ENGINES``; a v4 header names its book and its
    readers; its lines are keyed by their regions as the book's layout writes them.
    Refuses a bundle of another book than the chosen one (``GRABAR_BOOK``)."""
    from labeler import bundle as seed  # the labeler's (the dev extra), as audit_plan does

    path = bundle_dir / f"page_{page}.jsonl"
    if not path.exists():
        raise PracticeError(f"no seed bundle page {path}: pass --bundle DIR")
    try:
        header, lines = seed.read_page(path)
    except seed.SeedError as e:
        raise PracticeError(str(e)) from e
    chosen, of_bundle = books.current().id, seed.book(header)
    if of_bundle != chosen:
        raise PracticeError(f"{path}: the {of_bundle} bundle, not the {chosen} one: "
                            "pass the chosen book's --bundle, or set GRABAR_BOOK")
    # by the region as the layout writes it: another book's bundle prefixes its ids
    # (``ch:p101/…``), its layout doesn't (``grabar_shared.ids.own``); a region of another
    # book is refused, as ``labeler.cli.load_page`` refuses it
    lines_by_region = {}
    for ln in lines:
        try:
            book, region = ids.own(ln.get("region"))
        except ValueError as e:
            raise PracticeError(f"{path}: {e}") from None
        if book != of_bundle:
            raise PracticeError(f"{path}: {ln['region']} is a region of {book}, "
                                f"not of the bundle's book, {of_bundle}")
        lines_by_region[region] = ln
    if header["version"] == 3:
        return Bundle(lines_by_region)
    return Bundle(lines_by_region, tuple(header["engines"]), tuple(header["raw"]))


def verify_path(page: int, task: str = tr.PRACTICE) -> Path:
    return tr.transcriptions_dir() / task / f"verify_{page}.jsonl"


def worn_path(page: int, task: str = tr.PRACTICE) -> Path:
    return tr.transcriptions_dir() / task / f"worn_{page}.jsonl"


def task_pages(task: str) -> list[int]:
    """The pages a command takes by default: the practice pages, or the pages with a
    grown checks' file."""
    if task == tr.PRACTICE:
        return list(tr.PRACTICE_PAGES)
    folder = tr.transcriptions_dir() / task
    if not folder.is_dir():
        raise PracticeError(f"no {task}/ folder in {folder.parent}: write it first with "
                            "`python -m labeler.cli grow-checks --transcriptions …`")
    return sorted(int(f.stem.removeprefix("page_")) for f in folder.glob("page_*.json"))


def read_worn(page: int, task: str = tr.PRACTICE) -> tuple[list[dict], list[str]]:
    """``(records, errors)`` of the page's worn file; no file is no records, no errors."""
    path = worn_path(page, task)
    if not path.exists():
        return [], []
    return pv.parse_worn(path.read_text(encoding="utf-8"), page)


def read_verify(page: int, task: str = tr.PRACTICE) -> tuple[list[dict], list[str]]:
    """``(records, errors)`` of the page's verify file; no file is no records, no errors."""
    path = verify_path(page, task)
    if not path.exists():
        return [], []
    return pv.parse(path.read_text(encoding="utf-8"), page)


# --- hires crops ----------------------------------------------------------------------


@dataclass
class HiresPage:
    """A page PDF rendered finer than the render the layout's polygons are drawn on."""

    image: Image.Image  # grayscale
    dpi: int
    render_dpi: float
    scale: float  # hires pixels per render pixel
    pdf: Path


def pdf_dpis(pdf: Path, render_width: int) -> tuple[float, float]:
    """``(render dpi, scan dpi)`` of a one-page PDF: the render's, from its width in pixels
    over the page's width, and the scan's, the widest image's pixels over the width it is
    drawn at (0 with no image)."""
    with fitz.open(str(pdf)) as doc:
        page = doc[0]
        inches = page.rect.width / 72
        drawn = [(rect.width, img[2]) for img in page.get_images(full=True)
                 for rect in page.get_image_rects(img[0]) if rect.width > 0]
    if not drawn:
        return render_width / inches, 0.0
    width, px = max(drawn)  # the widest image as drawn: the scan
    return render_width / inches, px / (width / 72)


def hires_page(page: int, pdf_dir: Path, render_size: tuple[int, int]) -> HiresPage:
    """Page ``page``'s PDF rendered at the scan's own resolution (finer adds no detail),
    and at least ``HIRES_MIN`` times the render's, by ``data_prep.pdf_slicer``. The PDF
    page must have the render's shape, to within rounding: the polygons are scaled by one
    factor, the DPI's over the render's."""
    pdf = pdf_dir / f"{page}.pdf"
    if not pdf.exists():
        raise PracticeError(f"no page PDF {pdf}: pass --pdfs DIR")
    render_dpi, scan_dpi = pdf_dpis(pdf, render_size[0])
    dpi = round(max(HIRES_MIN * render_dpi, scan_dpi))
    with tempfile.TemporaryDirectory(prefix="practice-hires-") as tmp:
        rendered = pdf_to_images(pdf, Path(tmp), dpi=dpi)
        image = Image.open(rendered[0])
        image.load()
    scale = dpi / render_dpi
    if any(abs(got - round(n * scale)) > math.ceil(scale)
           for got, n in zip(image.size, render_size)):
        raise PracticeError(f"{pdf} is not the render's shape (render {render_size}, PDF at "
                            f"{dpi} DPI {image.size}): its polygons can't be scaled onto it")
    return HiresPage(image.convert("L"), dpi, render_dpi, scale, pdf)


def scaled(line: dict, s: float) -> dict:
    """``line`` with its bbox and polygon in a render ``s`` times finer."""
    return {**line, "bbox": [v * s for v in line["bbox"]],
            "boundary": [[x * s, y * s] for x, y in line["boundary"]]}


def hires_crop(hires: HiresPage, line: dict) -> Image.Image:
    """``crops.line_crop`` of ``line`` from the hires page: the same polygon and pad,
    scaled."""
    return crops.line_crop(hires.image, scaled(line, hires.scale),
                           pad=round(crops.PAD * hires.scale))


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


def line_check(key: str, bundle_line: dict | None, initial: str | None = None,
               correctors: tuple[str, ...] = CORRECTORS,
               engines: tuple[str, ...] = ENGINES) -> dict:
    """Everything the sheet says about one key line, against its bundle's readers
    (``Bundle.correctors`` and ``Bundle.engines``)."""
    readings = (bundle_line or {}).get("readings", {})
    folded = tx.fold(key)
    agree = {r: tx.fold(readings[r]) == folded for r in (*correctors, *engines) if r in readings}
    read = [tx.fold(readings[r]) for r in correctors if r in readings]
    cap = capital_check(key, bundle_line, initial)
    flags = key_flags(key)
    return {
        "version": pv.key_version(key),
        "stored": tx.normalize(key),
        "readings": {r: readings.get(r) for r in (*correctors, *engines)},
        "agree": agree,
        "correctors_agree": len(read) == len(correctors) and len(set(read)) == 1,
        "key_is_consensus": all(agree.get(r) for r in correctors),
        "group": (bundle_line or {}).get("group"),
        "flags": flags,
        "capital": cap,
        "attention": bundle_line is None or not all(agree.get(r) for r in correctors)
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
- A poorly printed letter (faded, poorly inked, or blurred by the scan, so that on its
  own it looks like another letter) is keyed as the letter the context makes clear: mark
  the line `agree` and tell the maintainer, who records it with `practice worn`. Type a
  letter as printed only when the print clearly has a misprint: for ճոնաւորութիւն, type the
  ո, even though ճգնաւորութիւն is obviously meant. Mark `key-wrong` if the key corrected
  one.
- Open `context/<id>.png` (the page around the line) when the crop alone doesn't settle
  a letter.
- Record each verdict with the command under the line (it names the key version you
  saw): `agree`; `key-wrong --note "<the reading the print shows>; <why>"`; or
  `unsure --note "<what is unclear>"`. A retyped key line needs a new verdict: rerun
  `check` for a fresh sheet.
"""


GROWN_INSTRUCTIONS = """\
You are verifying the answers of grown checks: on these lines an admin's save matched
none of the OCR readings shown, so every reading below is wrong somewhere, and the save
is the answer trusted labelers will be scored against. Check each line against its crop,
letter by letter: the answer must be the printed line. The rules are a practice key's:
"""


def _code(s: str | None) -> str:
    if s is None:
        return "*(none)*"
    if s == "":
        return "*(empty)*"
    return "`" + s.replace("`", "ˋ").replace("|", "\\|") + "`"


def _whose(correctors: tuple[str, ...]) -> str:
    """The sheet's name for the correctors' reading: ``the three correctors'`` for the
    Տօնացոյց's trio, ``the corrector's (carbon)`` for one."""
    if len(correctors) == 1:
        return f"the corrector's ({correctors[0]})"
    return f"the {({2: 'two', 3: 'three'}).get(len(correctors), len(correctors))} correctors'"


def _command() -> str:
    """How the sheet writes this tool's command: with ``GRABAR_BOOK`` for a book other than
    the Տօնացոյց (``books.command_env``), so a verdict pasted from the sheet goes to that
    book's files."""
    return f"{books.command_env()}uv run python -m dev.line_review.practice"


def _verdict_cell(rec: dict | None, version: str | None) -> str:
    if rec is None:
        return "none yet"
    state = "current" if rec["key_sha256"] == version else "stale: made on another key text"
    note = f": {rec['note']}" if rec["note"] else ""
    return f"**{rec['verdict']}** ({state}, {rec['at']}){note}"


def sheet(page: int, bundle_dir: Path, out: Path, pdf_dir: Path | None = None,
          task: str = tr.PRACTICE) -> Path:
    """Write the page's review sheet and its crops under ``out``; return the sheet's path.
    With ``pdf_dir``, each line also gets its hires crop (``hires_crop``) from the page's
    PDF there, in ``hires/``. ``task`` ``grown``: the grown checks' lines of the page
    (``page_lines``), their sheet ``grown_<N>.md``."""
    lines = page_lines(page, task)
    key, untyped = key_texts(page, lines, task)
    bundle = read_bundle(page, bundle_dir)
    records, errors = read_verify(page, task)
    latest = pv.current(records)
    worn, worn_errors = read_worn(page, task)
    image = Image.open(storage.render_path(page))
    gray = image.convert("L")
    hires = hires_page(page, pdf_dir, image.size) if pdf_dir is not None else None
    (out / "crops").mkdir(parents=True, exist_ok=True)
    (out / "context").mkdir(parents=True, exist_ok=True)
    if hires is not None:
        (out / "hires").mkdir(exist_ok=True)

    body, attention, consensus = [], [], 0
    flag = "" if task == tr.PRACTICE else f" --task {task}"
    for ln in lines:
        lid, region = ln["id"], ln["region"]
        crops.line_crop(gray, ln).save(out / "crops" / f"{lid}.png")
        crops.context_crop(image, ln, lines).save(out / "context" / f"{lid}.png")
        hi = []
        if hires is not None:
            hires_crop(hires, ln).save(out / "hires" / f"{lid}.png")
            hi = [f"![{lid} at {hires.dpi} DPI](hires/{lid}.png)  "]
        text = key.get(region)
        head = f"### {lid} · {ln['stratum']}"
        if text is None:
            body += [head + " · NOT TYPED", "", f"![{lid}](crops/{lid}.png)" + ("  " if hi else ""),
                     *hi, "",
                     "The key has no `done` text for this line: type it in "
                     "`/transcribe?set=practice`, then rerun `check`.", ""]
            continue
        c = line_check(text, bundle.lines.get(region), ln.get("initial"), bundle.correctors,
                       bundle.engines)
        if c["attention"]:
            attention.append(lid)
        consensus += c["key_is_consensus"]
        short = c["version"][:SHORT]
        body += [head + (" · attention" if c["attention"] else ""), "",
                 f"![{lid}](crops/{lid}.png)  ", *hi, f"[the page around it](context/{lid}.png) · "
                 f"region `{region}` · key version `{short}`", "",
                 "| reader | reading | = key after the fold |", "|---|---|---|",
                 f"| **key** | {_code(text)} | |"]
        if c["stored"] != text:
            body.append(f"| key as stored | {_code(c['stored'])} | |")
        for r, reading in c["readings"].items():
            same = "" if reading is None else ("yes" if c["agree"][r] else "**no**")
            body.append(f"| {r} | {_code(reading)} | {same} |")
        is_key = "yes" if c["key_is_consensus"] else "**no**"
        group = f"seed group: {c['group'] or 'not in the bundle'}"
        body += ["",
                 f"- correctors agree with each other: {'yes' if c['correctors_agree'] else 'no'};"
                 f" the key is their reading: {is_key}; {group}"
                 if len(bundle.correctors) > 1 else
                 f"- the key is {_whose(bundle.correctors)} reading: {is_key}; {group}",
                 f"- key flags: {'; '.join(c['flags']) if c['flags'] else 'none'}"]
        if c["capital"]:
            cap = c["capital"]
            readers = ", ".join(f"{k} {v or '(none)'}" for k, v in cap["letters"].items())
            body.append(f"- capital: key {cap['key'] or '(none)'}; {readers}: "
                        + ("agree" if cap["agree"] else "**differ**"))
        for w in (w for w in worn if w["region"] == region):
            state = "; ".join(why for _, why in pv.worn_problems(key, [w])) or "current"
            body.append(f"- poorly printed: {_code(c['stored'][w['at']:w['at'] + 1])} at "
                        f"{w['at']} looks like {_code(w['looks_like'])} ({state})")
        body += [f"- verdict: {_verdict_cell(latest.get(region), c['version'])}",
                 f"- record: `{_command()} verdict {lid} "
                 f"agree --key {short}{flag}`", ""]

    if errors:  # a file with format errors says nothing about which lines are verified
        verified = "unknown: **the verify file has format errors** " \
            f"({verify_path(page, task)}): " \
            + "; ".join(errors)
    else:
        left = pv.unverified([ln["region"] for ln in lines], key, records)
        verified = f"{len(lines) - len(left)} of {len(lines)} lines"
    what = "Practice key" if task == tr.PRACTICE else "Grown checks"
    intro = INSTRUCTIONS if task == tr.PRACTICE else GROWN_INSTRUCTIONS + "\n" + INSTRUCTIONS
    # the sheet names another book than the Տօնացոյց, as its commands do
    title = f" of the {books.current().title}" if books.command_env() else ""
    head = [f"# {what}{title}, page {page}: review sheet", "",
            f"Made {_now()} from the key in `{tr.transcriptions_dir() / task}` and the "
            f"seed bundle `{bundle_dir}`.", "", intro,
            "## Summary", "",
            f"- lines: {len(lines)}; typed: {len(key)}; not typed: {len(untyped)}"
            + (f" ({', '.join(untyped)})" if untyped else ""),
            f"- the key is {_whose(bundle.correctors)} reading after the fold on {consensus} "
            f"of {len(key)} typed lines",
            f"- marked for attention ({len(attention)}): {', '.join(attention) or 'none'}",
            f"- verified (typed, and agree at the current key): {verified}",
            "- poorly printed letters recorded: "
            + (f"unknown: **the worn file has format errors** ({worn_path(page, task)}): "
               + "; ".join(worn_errors) if worn_errors else str(len(worn)))]
    if hires is not None:
        head.append(f"- hires crops: each line's second image (`hires/<id>.png`), cut from "
                    f"`{hires.pdf}` rendered at {hires.dpi} DPI ({hires.scale:.2f}× the "
                    f"{hires.render_dpi:.0f}-DPI render): read faded letters there")
    path = out / (f"review_{page}.md" if task == tr.PRACTICE else f"{task}_{page}.md")
    path.write_text("\n".join(head + ["", "## Lines", ""] + body), encoding="utf-8")
    return path


# --- verdicts -------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_verdict(line: str, verdict: str, key_short: str, note: str = "",
                   task: str = tr.PRACTICE) -> dict:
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
    with tr.locked(task):
        key = tr.load_page(page, task).get(region)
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
        path = verify_path(page, task)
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


def readiness(page: int, task: str = tr.PRACTICE) -> dict:
    """Whether the page's key can be loaded: ``errors`` (the verify and worn files'
    format errors, each named by its file; with any, nothing else is checked),
    ``unverified`` (line id -> why it isn't ready: ``not typed``, ``no verdict``,
    ``stale``, ``key-wrong`` or ``unsure``; ``grabar_shared.practice.unverified``),
    ``n_worn`` (how many poorly printed letters are recorded) and ``misfit`` (``[(line id, why)]``,
    the records that don't fit the key: ``grabar_shared.practice.worn_problems``)."""
    lines = page_lines(page, task)
    key, _ = key_texts(page, lines, task)
    records, errors = read_verify(page, task)
    worn, worn_errors = read_worn(page, task)
    errors = [f"{verify_path(page, task).name}: {e}" for e in errors] \
        + [f"{worn_path(page, task).name}: {e}" for e in worn_errors]
    if errors:
        return {"page": page, "lines": len(lines), "errors": errors, "unverified": {},
                "n_worn": 0, "misfit": []}
    ids = {ln["region"]: ln["id"] for ln in lines}
    if task == GROWN:  # a letter on a line a rerun dropped, as its verdicts, is passed over
        worn = [w for w in worn if w["region"] in ids]
    left = pv.unverified(list(ids), key, records)
    return {"page": page, "lines": len(lines), "errors": [],
            "unverified": {ids[r]: why for r, why in left.items()}, "n_worn": len(worn),
            "misfit": [(ids.get(r, r), why) for r, why in pv.worn_problems(key, worn)]}


def _place(shown: str, word: int, letter: int) -> tuple[int, int, int]:
    """``(at, start, end)``: the offset of letter ``letter`` of word ``word`` in ``shown``,
    and the word's span. Words are runs of non-space; a word's letters are its Armenian
    letters (``text.LETTERS``: not ``՚``, ``«`` or ``։``). Both count from 1, or from the
    end when negative (-1: the last)."""
    words = list(re.finditer(r"\S+", shown))
    if word == 0 or abs(word) > len(words):
        raise PracticeError(f"no word {word}: the key line has {len(words)} words")
    m = words[word - 1 if word > 0 else word]
    letters = [m.start() + i for i, c in enumerate(m.group()) if c in tx.LETTERS]
    if letter == 0 or abs(letter) > len(letters):
        raise PracticeError(f"no letter {letter} in word {word} ({m.group()}): "
                            f"it has {len(letters)}")
    return letters[letter - 1 if letter > 0 else letter], m.start(), m.end()


def record_worn(line: str, word: int, letter: int, looks: str | None = None, note: str = "",
                drop: bool = False, task: str = tr.PRACTICE) -> tuple[dict, str]:
    """Record a poorly printed letter, or with ``drop`` remove the record at that place:
    word ``word``, letter ``letter`` (from 1, or from the end when negative) of the key
    line as shown, which the print
    makes look like ``looks``. Rewrites the page's worn file (made with its header if
    absent), sorted, under the practice task's lock. Refuses a line not typed, a place
    that isn't a letter, ``looks`` the key's own letter, and a worn file with format
    errors. Returns the record (the removed one with ``drop``) and the word with the
    letter bracketed. ``drop`` on a line with no key (a grown line a rerun of
    ``grow-checks`` dropped) removes every record on the line, whose places no key can
    name any more, and returns the first, marked ``(no key)``."""
    region = layout.region_of(line)
    if region is None or layout.id_of(region) is None:
        raise PracticeError(f"{line} is not a line of layout {layout.LAYOUT_ID}")
    page = layout.page_of(region)
    with tr.locked(task):
        key = tr.load_page(page, task).get(region)
        if key is None or key["status"] != "done":
            if drop:
                return _drop_keyless(line, region, page, task)
            raise PracticeError(f"{line} has no typed key (status "
                                f"{key['status'] if key else 'none'})")
        shown = tx.normalize(key["text"])
        at, start, end = _place(shown, word, letter)
        marked = f"{shown[start:at]}[{shown[at]}]{shown[at + 1:end]}"
        path = worn_path(page, task)
        records, errors = read_worn(page, task)
        if errors:
            raise PracticeError(f"{path} has format errors, fix them first: {'; '.join(errors)}")
        old = next((r for r in records if (r["region"], r["at"]) == (region, at)), None)
        records = [r for r in records if r is not old]
        if drop:
            if old is None:
                raise PracticeError(f"{line}: no poorly printed letter recorded at {marked}")
            rec = old
        else:
            rec = {"region": region, "key_sha256": pv.key_version(key["text"]), "at": at,
                   "intended": shown[at], "looks_like": looks or "", "note": note.strip(),
                   "at_time": _now()}
            if errs := pv.worn_record_errors(rec, page):
                raise PracticeError(f"{line}: {marked}: {'; '.join(errs)}")
            records.append(rec)
        records.sort(key=lambda r: (r["region"], r["at"]))
        storage.write_atomic(path, jsonfmt.jsonl([pv.worn_header(page), *records]))
    return rec, marked


def _drop_keyless(line: str, region: str, page: int, task: str) -> tuple[dict, str]:
    """``record_worn``'s ``drop`` on a line with no key, under the task's lock."""
    path = worn_path(page, task)
    records, errors = read_worn(page, task)
    if errors:
        raise PracticeError(f"{path} has format errors, fix them first: {'; '.join(errors)}")
    gone = [r for r in records if r["region"] == region]
    if not gone:
        raise PracticeError(f"{line}: no key, and no poorly printed letter recorded on it")
    kept = [r for r in records if r["region"] != region]
    storage.write_atomic(path, jsonfmt.jsonl([pv.worn_header(page), *kept]))
    return gone[0], f"(no key: {len(gone)} removed)"


# --- command line ---------------------------------------------------------------------


def _letters(n: int) -> str:
    return f"{n} poorly printed letter{'' if n == 1 else 's'}"


def _inside(out: Path) -> str | None:
    """What ``--out`` is inside that a sheet must not be written to: this repo, or the
    chosen book's data root (the Ճաշոց's is its own repo); None for neither."""
    out = out.resolve()
    if out.is_relative_to(books.CODE_ROOT):
        return "this repo"
    if out.is_relative_to(tr.REPO_ROOT):
        return f"the book's data root {tr.REPO_ROOT}"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m dev.line_review.practice",
                                 description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="write the review sheet of each page")
    c.add_argument("pages", type=int, nargs="*",
                   help="default: the practice pages, or every page with a grown file")
    c.add_argument("--bundle", type=Path, default=BUNDLE_DIR,
                   help="the seed bundle with the readings (default: %(default)s)")
    c.add_argument("--out", type=Path, default=None,
                   help="where to write the sheets (default: a new scratch directory)")
    c.add_argument("--hires", action="store_true",
                   help="also cut each line from the page PDF at the scan's resolution")
    c.add_argument("--pdfs", type=Path, default=None,
                   help=f"the page PDFs, <N>.pdf, for --hires (default: {PDF_DIR})")
    v = sub.add_parser("verdict", help="record one line's verdict")
    v.add_argument("line", help="line id (p530.003) or region")
    v.add_argument("verdict", choices=pv.VERDICTS)
    v.add_argument("--key", required=True, help="the key version the sheet showed")
    v.add_argument("--note", default="", help="required for key-wrong and unsure")
    val = sub.add_parser("validate", help="check the verify files; is each key ready?")
    val.add_argument("pages", type=int, nargs="*",
                     help="default: the practice pages, or every page with a grown file")
    w = sub.add_parser("worn", help="record a poorly printed letter the key keeps as intended")
    w.add_argument("line", help="line id (p530.003) or region")
    w.add_argument("--word", type=int, required=True, help="the word, from 1 (-1: the last)")
    w.add_argument("--letter", type=int, required=True,
                   help="the letter in the word, from 1 (-1: the last)")
    w.add_argument("--looks", help="the letter the print looks like")
    w.add_argument("--note", default="")
    w.add_argument("--drop", action="store_true", help="remove the record at that place")
    for p_ in (c, v, val, w):
        p_.add_argument("--task", choices=TASKS, default=tr.PRACTICE,
                        help="practice keys, or the grown checks' answers (default: %(default)s)")
    args = ap.parse_args(argv)
    if args.cmd == "check" and args.pdfs is not None and not args.hires:
        ap.error("--pdfs is for --hires: add --hires, or drop --pdfs")
    if args.cmd == "worn" and (args.looks is None) != args.drop:
        ap.error("worn needs --looks to record, or --drop to remove (not both)")

    try:
        if args.cmd == "check":
            where = _inside(args.out) if args.out is not None else None
            if where:
                raise PracticeError(f"--out {args.out} is inside {where}: the sheet holds "
                                    "answers, so write it outside (or omit --out)")
            out = args.out or Path(tempfile.mkdtemp(prefix="practice-check-"))
            default = task_pages(args.task)  # refuses a missing grown/ folder
            for page in args.pages or default:
                print(sheet(page, args.bundle, out,
                            (args.pdfs or PDF_DIR) if args.hires else None, args.task))
            return 0
        if args.cmd == "verdict":
            rec = record_verdict(args.line, args.verdict, args.key, args.note, args.task)
            path = verify_path(layout.page_of(rec["region"]), args.task)
            print(f"{args.line}: {rec['verdict']} -> {path}")
            return 0
        if args.cmd == "worn":
            rec, marked = record_worn(args.line, args.word, args.letter, args.looks, args.note,
                                      args.drop, args.task)
            what = "removed" if args.drop else f"{rec['intended']} looks like {rec['looks_like']}"
            print(f"{args.line}: word {args.word} {marked}: {what} "
                  f"-> {worn_path(layout.page_of(rec['region']), args.task)}")
            return 0
        status = 0
        default = task_pages(args.task)  # refuses a missing grown/ folder
        for page in args.pages or default:
            r = readiness(page, args.task)
            if r["errors"]:
                status = 2
                print(f"p{page}: format errors in {verify_path(page, args.task).parent}:")
                print("\n".join(f"  {e}" for e in r["errors"]))
                continue
            left = r["unverified"]
            untyped = sum(why == "not typed" for why in left.values())
            if r["misfit"]:
                status = max(status, 1)
                n = len(r["misfit"])
                print(f"p{page}: not ready: {_letters(n)} "
                      f"{'doesn' if n == 1 else 'don'}'t fit the key")
                for lid, why in r["misfit"]:
                    print(f"  {lid}: {why}")
            if untyped == r["lines"]:
                status = max(status, 1)
                print(f"p{page}: not ready: none of its {r['lines']} lines typed")
            elif left:
                status = max(status, 1)
                print(f"p{page}: not ready: {untyped} of {r['lines']} lines not typed, "
                      f"{len(left) - untyped} typed lines not verified")
                for lid, why in left.items():
                    print(f"  {lid}: {why}")
            elif not r["misfit"]:
                print(f"p{page}: ready: all {r['lines']} lines typed and marked agree; "
                      f"{_letters(r['n_worn'])} recorded")
        return status
    except (PracticeError, FileNotFoundError) as e:  # FileNotFoundError: no private checkout
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
