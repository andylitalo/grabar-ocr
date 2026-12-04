"""Engine confidence: what each engine was sure of, character by character.

The predictions files (``common``) hold only text. This module keeps, beside them, what the
engines know about each reading: a probability for every character and the runner-up
character at that position (how close ``ձ`` came to ``կ``). They are recorded for later
use only: no rule routes or flags lines on them (decided 2026-12-01; Phase 11, "Routing
rules beyond consensus", "Engine confidence").

    data/ocr_predictions/<set>/confidence/<engine>.jsonl

One file per engine, in its own folder so the ``*.json`` readers (score, ceiling)
never see it. The first line is a header (engine, settings, format, date); then one compact
JSON record per line crop, keyed and sorted by its ``region`` (the crop's, ``common.crop_region``;
docs/backlog/region_keyed_data.md), like the predictions file's ``lines``. Every record
carries the ``text`` it was read as, so a reader can check it still matches the predictions
file before trusting it.

- **Paddle** (CTC): ``chars`` = ``[char, p, alt, alt_p]`` per emitted character, where
  ``p`` is the probability PaddleX averages into ``rec_score`` (the first frame of the
  character's run) and ``alt`` the next most likely class at that frame (``null`` for the
  CTC blank). ``gaps`` has one entry per gap between characters (and both ends):
  ``[char, p]``, the strongest class in that gap's blank frames other than the blank and
  the characters on either side of the gap, or ``null`` if the gap has no blank frames or
  nothing reached ``GAP_FLOOR``. The neighbours are left out because a blank frame next to
  a character mostly carries that character's own run starting or fading (95% of gaps on
  the ceiling sample before they were excluded); what is left is a candidate for a letter
  the engine nearly read and dropped, not a proven one.
- **Tesseract** (hOCR, ``hocr_char_boxes`` + ``lstm_choice_mode=2``): ``words`` =
  ``[word, conf]`` and ``chars`` = ``[char, conf, choice_conf, alt, alt_conf]``,
  confidences 0–100 as Tesseract gives them (to two places). ``conf`` is the character's
  ``x_conf``; ``choice_conf`` and ``alt_conf`` are on the LSTM choices' own scale (a
  different one: the same ``մ`` is 99.0 as ``x_conf``, 91.2 as a choice), so compare
  ``alt_conf`` with ``choice_conf``. ``alt`` is the best choice other than the character
  (``null`` if there is none); most are 0.

Stdlib only at import time (the engine venvs import it); numpy is imported where used.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

from dev.line_review import jsonfmt, layout
from dev.line_review import transcribe as tr

from . import common

FORMAT = 1
DIGITS = 4  # probabilities are rounded to this many places
GAP_FLOOR = 0.001  # a gap's strongest letter below this is written null


def path(engine: str) -> Path:
    return common.PREDICTIONS_DIR / "confidence" / f"{engine}.jsonl"


def load(engine: str) -> tuple[dict, dict[str, dict]]:
    """``(header, {region: record})`` of an engine's confidence file (empty if none)."""
    p = path(engine)
    if not p.exists():
        return {}, {}
    rows = [json.loads(s) for s in p.read_text(encoding="utf-8").splitlines() if s.strip()]
    if not rows:
        return {}, {}
    return rows[0], {r["region"]: r for r in rows[1:]}


def write(engine: str, settings: dict, records: dict[str, dict]) -> None:
    """Save ``records`` atomically under a header naming ``settings``."""
    p = path(engine)
    p.parent.mkdir(parents=True, exist_ok=True)
    header = {"engine": engine, "format": FORMAT, "settings": settings,
              "generated_at": datetime.now(UTC).isoformat(timespec="seconds")}
    rows = [header] + [records[k] for k in sorted(records)]
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text(jsonfmt.jsonl(rows), encoding="utf-8")
    os.replace(tmp, p)


def _r(x: float) -> float:
    return round(float(x), DIGITS)


def _r2(x: float | None) -> float | None:
    """Tesseract's 0–100 confidences, to two places."""
    return None if x is None else round(x, 2)


# --- Paddle: CTC ---------------------------------------------------------------------


def ctc_record(probs, charset: list[str], blank: int = 0) -> dict:
    """Decode one line's CTC output ``probs`` (frames × classes, softmaxed) the way PaddleX's
    ``CTCLabelDecode`` does (argmax, collapse repeats, drop blanks), keeping each
    character's probability, runner-up and the gaps between characters."""
    import numpy as np

    probs = np.asarray(probs)
    best = probs.argmax(axis=-1)
    order = np.argsort(-probs, axis=-1)
    chars, gaps, ps = [], [], []
    frames: list[int] = []  # the current gap's blank frames
    prev = None  # the class of the character before the current gap

    def close(nxt: int | None) -> list | None:
        """The current gap's strongest class, leaving out the blank and both neighbours."""
        if not frames:
            return None
        masked = probs[frames].max(axis=0)
        masked[[c for c in (blank, prev, nxt) if c is not None]] = -1
        j = int(masked.argmax())
        return None if masked[j] < GAP_FLOOR else [charset[j], _r(masked[j])]

    for t, k in enumerate(best):
        k = int(k)
        if k == blank:
            frames.append(t)
            continue
        if t and best[t - 1] == k:
            continue  # the same character's run
        gaps.append(close(k))
        frames, prev = [], k
        alt = int(order[t][1])
        ps.append(float(probs[t, k]))
        chars.append([charset[k], _r(probs[t, k]),
                      None if alt == blank else charset[alt], _r(probs[t, alt])])
    gaps.append(close(None))
    return {"text": "".join(c[0] for c in chars),
            "score": _r(np.mean(ps)) if ps else 0.0,  # PaddleX's rec_score
            "chars": chars,
            "gaps": gaps}


# --- Tesseract: hOCR -----------------------------------------------------------------


def _title(attrs: dict, field: str) -> float | None:
    for part in (attrs.get("title") or "").split(";"):
        bits = part.split()
        if bits and bits[0] == field:
            return float(bits[1])
    return None


class _Hocr(HTMLParser):
    """Words, characters and LSTM choices out of Tesseract's hOCR (one line)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.words: list[list] = []  # [text, conf, [[char, conf, choices], ...]]
        self.stack: list[str] = []  # role of each open span
        self.text = ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag != "span":
            self.stack.append("")
            return
        a = dict(attrs)
        cls, ident = a.get("class", ""), a.get("id", "")
        role = ""
        if cls == "ocrx_word":
            role = "word"
            self.words.append(["", _title(a, "x_wconf"), []])
        elif cls == "ocrx_cinfo" and ident.startswith("lstm_choices"):
            role = "choices"
        elif cls == "ocrx_cinfo" and ident.startswith("choice"):
            role = "choice"
            self.conf = _title(a, "x_confs")
        elif cls == "ocrx_cinfo" and _title(a, "x_conf") is not None:
            role = "char"
            self.conf = _title(a, "x_conf")
        self.stack.append(role)
        self.text = ""

    def handle_data(self, data: str) -> None:
        self.text += data

    def handle_endtag(self, tag: str) -> None:
        role = self.stack.pop() if self.stack else ""
        if role == "char" and self.words:
            self.words[-1][2].append([self.text, self.conf, []])
            self.words[-1][0] += self.text
        elif role == "choice" and self.words and self.words[-1][2]:
            self.words[-1][2][-1][2].append((self.text, self.conf))
        self.text = ""


def hocr_record(hocr: str) -> dict:
    """One line's reading out of Tesseract's hOCR (made with ``hocr_char_boxes=1`` and
    ``lstm_choice_mode=2``): words joined by single spaces, word and character confidences,
    and each character's best other LSTM choice."""
    p = _Hocr()
    p.feed(hocr)
    words = [w for w in p.words if w[0]]
    chars = []
    for _, _, cs in words:
        for c, conf, choices in cs:
            own = max((x for t, x in choices if t == c), default=None)
            others = [(t, x) for t, x in choices if t != c]
            alt = max(others, key=lambda o: o[1]) if others else (None, None)
            chars.append([c, _r2(conf), _r2(own), alt[0], _r2(alt[1])])
    return {"text": " ".join(w[0] for w in words),
            "words": [[w[0], w[1]] for w in words],
            "chars": chars}


# --- running -------------------------------------------------------------------------


def sample_keys(set_name: str) -> list[str]:
    """The picks of a set's sample (``tr.TRANSCRIPTIONS_DIR / <set> / sample.json``)."""
    f = tr.transcriptions_dir() / set_name / "sample.json"
    return [p["id"] for p in json.loads(f.read_text(encoding="utf-8"))["picks"]]


def run(engine: str, settings: dict, read, *, keys: list[str] | None = None,
        redo: bool = False, drop_caps: bool = False) -> None:
    """Call ``read(png_path) -> record`` (a dict with ``text``) on every crop, or the crops
    of ``keys`` (regions or line ids of the layout), and save the confidence file, each
    record under its crop's region. Lines already recorded with the same
    settings and format are kept; ``redo`` reads again every line in scope (only ``keys``
    when given; records outside them stay). A keyed run with new settings is refused if it
    would drop records outside ``keys``. Never touches the predictions file; at the end,
    lists the records whose text differs from it (``common.reading``) or that it no longer
    has, which should be none: the engines are deterministic.

    ``drop_caps``: read the drop-cap list's lines from their ``scaled`` crop, as the runner
    given ``--drop-caps`` does, so each record describes the reading in the predictions file;
    the settings record the list (``common.drop_caps_settings``) under ``drop_caps``."""
    if drop_caps:
        settings = {**settings, "drop_caps": common.drop_caps_settings()}
    try:
        with common.lock(path(engine)):
            _run(engine, settings, read, keys, redo, drop_caps)
    except common.Busy as e:
        sys.exit(str(e))


def _run(engine: str, settings: dict, read, keys: list[str] | None, redo: bool,
         drop_caps: bool = False) -> None:
    header, old = load(engine)
    if keys is not None:  # by region, as the records are; a key the layout lacks has no crop
        cache: dict = {}
        regions = {k: layout.region_of(k, cache=cache) for k in keys}
        unknown = sorted(k for k, r in regions.items() if r is None)
        if unknown:
            print(f"  {len(unknown)} keys are not lines of the layout, e.g. {unknown[:3]}")
        keys = sorted({r for r in regions.values() if r is not None})
    same = header.get("settings") == settings and header.get("format") == FORMAT
    if old and not same:
        outside = sorted(set(old) - set(keys)) if keys is not None else []
        if outside:
            sys.exit(f"{engine}: settings or format changed, and {len(outside)} records "
                     f"outside this run's keys would be lost (e.g. {outside[:3]}); "
                     "run the whole set instead")
        print(f"{engine}: settings or format changed; reading again", flush=True)
    records = dict(old) if same else {}
    if redo:
        records = {k: r for k, r in records.items() if keys is not None and k not in keys}
    crops = {common.crop_region(p): p for p in common.crop_paths(keys)}
    if drop_caps:
        scaled = common.drop_cap_crops(crops)
        crops.update(scaled)
        print(f"{engine} confidence: {len(scaled)} drop-cap lines read from their scaled crop")
    todo = [(r, p) for r, p in crops.items() if r not in records]
    if keys is not None:
        missing = sorted(set(keys) - set(crops))
        if missing:
            print(f"  no crop for {len(missing)} keys, e.g. {missing[:3]}")
    print(f"{engine} confidence: {len(todo)} to read, {len(records)} kept", flush=True)
    dirty = records != old  # something dropped; nothing read yet
    start = time.time()
    try:
        for i, (region, png) in enumerate(todo, 1):
            try:
                records[region] = {"region": region, **read(png)}
                dirty = True
            except Exception as e:  # noqa: BLE001 -- one bad line shouldn't lose the run
                print(f"  {region}: {type(e).__name__}: {e}", flush=True)
            if i % 50 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)} ({(time.time() - start) / i:.2f} s/line)", flush=True)
                if dirty:
                    write(engine, settings, records)
                    dirty = False
    finally:
        if dirty:
            write(engine, settings, records)
    report_mismatches(engine, records)


def mismatches(engine: str, records: dict[str, dict]) -> list[tuple[str, str | None, str]]:
    """``(region, predictions text, confidence text)`` for every record that doesn't match
    the predictions file: the two readings differ, or the predictions file has no line under
    that region (``None``; e.g. ``set_aside`` moved it to stale). Only the rest are safe to
    trust or convert."""
    lines = common.load_predictions(engine).get("lines", {})
    return [(k, lines.get(k), r["text"]) for k, r in sorted(records.items())
            if k not in lines or common.reading(lines[k]) != common.reading(r["text"])]


def report_mismatches(engine: str, records: dict[str, dict]) -> None:
    bad = mismatches(engine, records)
    gone = sum(a is None for _, a, _ in bad)
    print(f"{engine}: {len(records) - len(bad)} of {len(records)} records match the "
          f"predictions file"
          + (f"; {len(bad) - gone} differ" if len(bad) > gone else "")
          + (f"; {gone} have no line there" if gone else "") + (":" if bad else ""))
    for k, a, b in bad[:20]:
        print(f"  {k}\n    predictions: {'(none)' if a is None else a}\n    confidence:  {b}")
