"""The Ճաշոց context test's runner: arms B and C over whole pages, under the cost guard
(docs/backlog/chashots_context_test.md; decisions accepted 2026-12-24).

- **B:** Claude Opus 5.5 with every line's crop (drop-capital lines' ``scaled`` crops, as
  the book-wide run), each line's current reading (the prefill) and the engines' readings
  where they differ from it, asked to return each line exactly as printed.
- **C:** B plus the passage the page prints (``passages.py``), from the arak29 cache. On a
  page with no passage, C's request is B's.

One request a page, one page at a time, both arms for a page before the next, so a stop
leaves at most one page with one arm only (asked first the next run). Answers are aligned as ``correct.py`` aligns them (``parse_reasons``,
a second ask of a misaligned page, a re-ask of the lines still misaligned), with the drift
guard widened to the current reading (``judge``). A line that falls back keeps the current
reading and is recorded in ``fallback``. Raw answers are kept (``correct.save_reply``), and
``replay`` rebuilds an arm's predictions from them without sending anything.

Once a page's first answer is in, nothing later loses it: when a second ask or a re-ask is
refused, rejected, fails after its retries or would pass the cap, the page keeps that
answer, its remaining asks are skipped, and the page is marked ``incomplete`` with why.

**Nothing is sent without ``--execute``.** Without it, ``correct`` is a dry run: it builds
every request, estimates its tokens offline (``estimate_tokens``, no network) and prints the
central and worst-case cost against what the guard's cap leaves. ``--count-tokens`` counts
them with Anthropic's token-counting endpoint instead (not billed). With ``--execute``, the
run refuses to start when ``GRABAR_BOOK_ROOT`` is set or the book's root isn't the
registry's, or when the worst case of its first asks exceeds what the cap leaves; and every
request, retries and re-asks included, goes through ``guard.Guard``.

    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run passages
    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct --smoke
    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct --smoke --execute
    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct --execute
    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run ledger --open
    GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run replay

The ledger is kept at ``LEDGER``, one path apart from every checkout and data root, so no
moved root, scratch copy or ``git clean`` starts a fresh cap. The other outputs go under the
book's data root (``runs/context_test/``, gitignored there): the passages file, one
predictions file per arm (``predictions/ctx-opus-5.5-<arm>.json``) and the raw answers
(``raw/``). A page already in an arm's file is not asked again; to run an arm afresh, move
its file aside. The runner reads no typed answer.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import io
import itertools
import json
import math
import subprocess
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import books
from books import chashots as chashots_rules
from grabar_shared.text import apostrophe_i

from dev.line_review import layout
from dev.ocr_eval import common, correct
from dev.ocr_eval import gemini_engine as ge
from dev.ocr_eval.score import edits, normalize
from dev.ocr_eval.typed import same
from experiments.chashots_context import book
from experiments.chashots_context import passages as ps
from experiments.chashots_context.guard import CAP, MAX_TOKENS, CapReached, Guard, Ledger, cost

MODEL = "claude-opus-5-5"
ARMS = ("b", "c")
ENGINE = {"b": "ctx-opus-5.5-b", "c": "ctx-opus-5.5-c"}
OUT_CENTRAL = {"b": 5_100, "c": 5_600}  # output tokens a page, central (the plan, section 4)
TRIES = 2  # asks of a page while its answer is misaligned (``correct_page``'s)
ATTEMPTS = 3  # sends of one request on an error with no answer (``with_retries``')
ARAK29 = books.CODE_ROOT.parent / "docs" / "versification-tools"  # church/docs (decision 1)
PASSAGES = book.OUT / "passages.jsonl"
# Apart from every checkout and data root (maintainer, 2026-12-24).
LEDGER = Path.home() / ".config" / "grabar-ocr" / "context_test" / "ledger.jsonl"
PREDICTIONS = book.OUT / "predictions"
RAW = book.OUT / "raw"

BOOK = "chashots"
LAYOUT = "chashots-2026"  # the book this test reads (run with GRABAR_BOOK=chashots)
SYSTEM = (
    "You correct the machine reading of Classical Armenian (Grabar) "
    + chashots_rules.DESCRIPTION + ". "
    "You are given the lines of one page, numbered in reading order. Each line shows its "
    "current reading, from the best corrector so far. Where an OCR engine read the line "
    "differently, both engines' readings follow it: `<current> ‖ A: <engine 1> ‖ B: <engine 2>`. "
    "The current reading is usually right. Where a reading is wrong, it is almost always by a "
    "look-alike letter (e.g. Չ↔Ձ↔Զ, չ↔շ, զ↔ղ, է↔ե, գ↔դ, տ↔ա, ի↔ե, ծ↔յ, ո↔օ). After the lines, "
    "the scanned image of EVERY line follows, labeled `Line <number>`: the image settles "
    "look-alike letters, and the meaning of the Grabar across the lines helps read it.\n\n"
    "TASK: return every line exactly as it is printed in its image.\n"
    "- Where the image clearly shows a different letter, letter-numeral, case or mark than the "
    "current reading, write what is printed, even where all the readings agree.\n"
    "- Keep pativ `՟`, the accents `՛ ՜ ՞`, the apostrophe `՚`, the abbreviation mark (two "
    "raised strokes, written `՛՛`) and every punctuation mark as printed.\n"
    "- Never expand an abbreviation or a letter-numeral, and keep citations exactly as printed.\n"
    "- No spelling fixes: never change a word to a standard, dictionary or modern form, even "
    "where it looks misspelled. Do not paraphrase, translate, reorder, or add or remove content.\n"
    "- A word broken at the line's end keeps its hyphen as printed.\n"
    "- The text has no Latin letters: a Latin letter is always a misread Armenian one.\n"
    "- The preposition ի standing alone is printed with an apostrophe before it: ՚ի.\n"
    "- When you are unsure, keep the current reading.\n"
    "- Return EXACTLY the same line numbers in the same order, formatted as "
    "`<number>\\t<text>`, one per line, and nothing else: no reading labels, no `‖`."
)
REFERENCE_RULES = (
    "\n\nREFERENCE TEXT. After the lines, under `REFERENCE`, you are given the Bible passage "
    "this page appears to print, from another printing (the 1895 Constantinople Bible), with "
    "chapter and verse numbers. It is NOT this book: its spelling, wording and verse division "
    "differ in places; it writes ի without ՚ and `:` for `։`, and its verses don't always "
    "start with a capital. Use it only to read a letter the image leaves unclear. Never change "
    "what the image shows to match it: where the image and the reference differ, write the "
    "image's."
)


# --- requests ------------------------------------------------------------------------------


def line_row(n: int, ln: Mapping) -> str:
    """One numbered line of the prompt: the current reading, and the engines' where either
    differs from it (``typed.same`` with the ``՚ի`` rule, as the groups compare)."""
    cur = ln.get("current") or ""
    eng = [ln.get("tess") or "", ln.get("paddle") or ""]
    if all(same(apostrophe_i(e), apostrophe_i(cur)) for e in eng):
        return f"{n}\t{cur}"
    return f"{n}\t{cur} ‖ A: {eng[0]} ‖ B: {eng[1]}"


def request(arm: str, lines: Sequence[Mapping], passage: str) -> tuple[str, str]:
    """``(system, user text)`` of one request for ``lines`` (a page, or a re-ask window).
    For C with no passage, B's request."""
    text = "\n".join(line_row(n, ln) for n, ln in enumerate(lines, 1))
    if arm == "c" and passage:
        return SYSTEM + REFERENCE_RULES, text + "\n\nREFERENCE\n" + passage
    return SYSTEM, text


def image_tokens(png: bytes) -> int:
    """An image's tokens as Anthropic bills them, about width × height / 750 after a
    resize to at most 1568 px on the long edge."""
    from PIL import Image

    w, h = Image.open(io.BytesIO(png)).size
    scale = min(1.0, 1568 / max(w, h))
    return math.ceil(w * scale * h * scale / 750)


def estimate_tokens(system: str, user: str, images: correct.Images) -> int:
    """A request's input tokens, estimated offline and on the high side: English at 3
    characters a token, Armenian at 1 (Phase 11 measured about 0.9), each image by
    ``image_tokens``, and 10 tokens a label."""
    return (math.ceil(len(system) / 3) + len(user)
            + sum(image_tokens(png) + 10 for _, png in images))


class Client(Protocol):
    def count(self, system: str, user: str, images: correct.Images) -> int: ...

    def send(self, system: str, user: str, images: correct.Images,
             max_tokens: int) -> tuple[str, dict]: ...


class AnthropicClient:
    """The real client: token counts from the free counting endpoint, answers from
    ``correct.call_anthropic`` (effort, the server-side fallback, ``Declined``)."""

    def __init__(self, model: str = MODEL) -> None:
        import anthropic

        correct._load_env()
        self.model = model
        self._client = anthropic.Anthropic(timeout=correct.HTTP_TIMEOUT_S)

    def count(self, system: str, user: str, images: correct.Images) -> int:
        return self._client.messages.count_tokens(
            model=self.model, system=system,
            messages=[{"role": "user", "content": correct.anthropic_content(user, images)}],
        ).input_tokens

    def send(self, system: str, user: str, images: correct.Images,
             max_tokens: int) -> tuple[str, dict]:
        # No server-side fallback (a fallback's answer is no vote here, and its usage would
        # leave the refused attempt out) and no SDK retries (each send is reserved first).
        return correct.call_anthropic(self.model, user, system, images, max_tokens=max_tokens,
                                      fallbacks=None, max_retries=0)


def _rejected(e: BaseException) -> bool:
    """The API answered with a 4xx: the request was refused before any answer."""
    status = getattr(e, "status_code", None)
    return isinstance(status, int) and 400 <= status < 500


def guarded(client: Client, guard: Guard, system: str, user: str, images: correct.Images,
            meta: Mapping, sleep: Callable[[float], None] = time.sleep) -> tuple[str, dict]:
    """Send one request through the guard: counted, reserved, sent, settled.

    - A refusal (``Declined``) by this model is settled with its usage and not sent again.
      One with usage from another model (no fallback is asked for) stays open, in full.
    - The API's rejection before answering (a 4xx status) is billed nothing: it is settled
      at 0. A 429 is sent again; any other 4xx is raised.
    - Any other error from the API or the network (a timeout, a dropped connection, a 5xx)
      may have been billed: its reservation stays open, counted in full, and it is sent
      again. An error from this code is raised at once, its reservation left open.

    At most ``ATTEMPTS`` sends, each its own reservation. ``CapReached`` is never retried."""
    n_in = client.count(system, user, images)
    for attempt in range(ATTEMPTS):
        res = guard.reserve(n_in, MAX_TOKENS, **meta, attempt=attempt + 1)
        try:
            text, usage = client.send(system, user, images, MAX_TOKENS)
        except correct.Declined as e:
            if e.usage and str(e.usage.get("served_by") or "").startswith(MODEL):
                guard.settle(res, e.usage, outcome="declined")
            raise
        except Exception as e:  # noqa: BLE001 - provider error types differ
            if not _provider_error(e):
                raise  # a bug here: its reservation stays open, and nothing is sent again
            if _rejected(e):
                status = e.status_code  # type: ignore[attr-defined]
                guard.settle(res, {"in": 0, "out": 0}, outcome=f"rejected {status}")
                if status != 429:
                    raise
            if attempt == ATTEMPTS - 1:
                raise
            print(f"  retry after {type(e).__name__}: {str(e)[:120]}", flush=True)
            sleep(10 * (attempt + 1))
            continue
        guard.settle(res, usage)
        return text, usage
    raise AssertionError("unreachable")


# --- answers -------------------------------------------------------------------------------


def _far(text: str, reading: str) -> int:
    return edits(normalize(reading), normalize(text))


def near_current(text: str, i: int, keys: Sequence[str], current: Mapping[str, str]) -> bool:
    """``text`` is a fair reading of line ``i``: within ``correct.drifted``'s bound of its
    current reading, and no nearer any neighbour's within ``correct.SHIFT_REACH``."""
    own = current.get(keys[i]) or ""
    d = _far(text, own)
    if d > max(4, correct.MAX_CHANGE * len(normalize(own))):
        return False
    near = keys[max(0, i - correct.SHIFT_REACH):i] + keys[i + 1:i + 1 + correct.SHIFT_REACH]
    return all(d <= _far(text, current.get(k) or "") for k in near)


def judge(text: str, keys: Sequence[str], preds: Mapping, current: Mapping[str, str]
          ) -> tuple[dict[str, str], dict[str, str]]:
    """``correct.parse_reasons`` (keeping the answer's own text), with the drift guard
    widened to the current reading: a line judged too far, shifted or swapped from the
    engines' readings is taken when ``near_current``. Returns (lines, reasons)."""
    out, reasons = correct.parse_reasons(text, list(keys), preds, keep_answer=True)
    for i, k in enumerate(keys):
        t = out.get(k, "")
        if reasons.get(k) in ("too_far", "shifted", "swapped") and t and "‖" not in t \
                and near_current(t, i, keys, current):
            del reasons[k]
    return out, reasons


Ask = Callable[[Sequence[Mapping], str], str]  # (lines, "page" | "retry" | "reask") -> answer


def correct_lines(ask: Ask, lines: Sequence[Mapping], preds: Mapping,
                  current: Mapping[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """A page's lines from ``ask``: asked again while misaligned, up to ``TRIES`` times
    (the attempt with the fewest fallbacks kept, as ``correct.correct_page``), then the lines
    still misaligned re-asked with ``correct.REASK_CONTEXT`` neighbours. A line that still
    falls back keeps its current reading. Returns (lines, {region: reason} of those)."""
    keys = [ln["key"] for ln in lines]
    attempts = []
    for n in range(TRIES):
        got, reasons = judge(ask(lines, "page" if n == 0 else "retry"), keys, preds, current)
        bad = correct.misaligned(reasons)
        attempts.append((len(reasons), len(bad), n, got, reasons))
        if not bad:
            break
    *_, got, reasons = min(attempts, key=lambda a: a[:3])
    out, reasons = dict(got), dict(reasons)
    bad = correct.misaligned(reasons)
    by_key = {ln["key"]: ln for ln in lines}
    for lo, hi in correct.reask_windows(keys, bad, correct.REASK_CONTEXT) if bad else ():
        window = keys[lo:hi]
        w_out, w_reasons = judge(ask([by_key[k] for k in window], "reask"), window, preds, current)
        for k in (k for k in window if k in bad):
            if k in w_reasons:
                reasons[k] = w_reasons[k]
            else:
                out[k] = w_out[k]
                reasons.pop(k, None)
    for k in reasons:
        out[k] = current.get(k) or ""
    return {k: out.get(k, current.get(k) or "") for k in keys}, reasons


# --- the source and the predictions files --------------------------------------------------


class Source(Protocol):
    """What a run reads about a page: its lines (``book.page_lines``), the engines' readings
    as ``correct.py``'s ``preds``, the line images, and C's passage ("" for none)."""
    preds: Mapping

    def lines(self, page: int) -> list[dict]: ...

    def images(self, page: int, lines: Sequence[Mapping]) -> correct.Images: ...

    def passage(self, page: int) -> str: ...


class BookSource:
    """The chosen book's: the layout, the book-wide run's readings, the line crops (the
    ``scaled`` crops of drop-capital lines) and the passages file with the arak29 cache."""

    def __init__(self, readings: book.Readings, passages: dict[int, dict] | None,
                 bible: ps.Bible | None) -> None:
        self.r = readings
        self.preds = readings.engines()
        self._passages = passages or {}
        self._bible = bible

    def lines(self, page: int) -> list[dict]:
        return book.page_lines(page, self.r)

    def images(self, page: int, lines: Sequence[Mapping]) -> correct.Images:
        scaled = common.drop_cap_crops({ln["key"] for ln in lines})
        return correct.page_images(page, list(lines), self.preds, "line", True, scaled=scaled)

    def passage(self, page: int) -> str:
        rec = self._passages.get(page)
        if rec is None or self._bible is None:
            raise SystemExit(f"p{page} has no record in the passages file: run `passages` first")
        return ps.passage_text(self._bible, rec["ranges"])


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def commit() -> str:
    """The code's commit, recorded on each page asked ("unknown" outside git)."""
    try:
        return subprocess.run(["git", "-C", str(books.CODE_ROOT), "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


SAMPLE_LINES = (  # made-up lines: a request built from them pins the user text's form
    {"current": "աբգ", "tess": "աբգ", "paddle": "աբգ"},
    {"current": "դեզ", "tess": "դէզ", "paddle": "դեզ"},
)


def request_sha(arm: str) -> str:
    """sha256 of a sample request, system and user text: any change to how a request is
    built changes it."""
    system, user = request(arm, SAMPLE_LINES, "[Xx 1:1–1:1]\n1:1 աբգ")
    return hashlib.sha256(f"{system}\n\x00\n{user}".encode("utf-8")).hexdigest()


def settings(arm: str, readings: book.Readings, passages_sha: str | None,
             drop_caps: dict | None) -> dict:
    """What shapes an arm's answers; a file's pages were all asked with these."""
    return {"model": MODEL, "arm": arm, "prompt": request(arm, [], "x")[0],
            "request_sha256": request_sha(arm),
            "max_tokens": MAX_TOKENS, "effort": correct.CALL_SETTINGS["anthropic"]["effort"],
            "tries": TRIES, "reask_context": correct.REASK_CONTEXT, "corrector": ge.CORRECTOR,
            "rules": list(ge.RULES), "layout": layout.LAYOUT_ID,
            "inputs": {n: _sha(p) for n, p in sorted(readings.files.items())},
            "drop_caps": drop_caps, **({"passages_sha256": passages_sha} if arm == "c" else {})}


def load_file(path: Path, want: dict) -> dict:
    """An arm's predictions file, or a new one; SystemExit if it was made with other
    settings (move it aside to run the arm afresh)."""
    if not path.exists():
        return {"engine": path.stem, "settings": want, "pages": {}, "lines": {}, "fallback": {}}
    rec = json.loads(path.read_text(encoding="utf-8"))
    if rec["settings"] != want:
        changed = sorted(k for k in want.keys() | rec["settings"].keys()
                         if want.get(k) != rec["settings"].get(k))
        raise SystemExit(f"{path} was made with other settings ({', '.join(changed)}): "
                         "move it aside to run this arm afresh")
    return rec


def save_file(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


# --- the run -------------------------------------------------------------------------------


def todo(pages: Sequence[int], arms: Sequence[str], files: Mapping[str, dict]) -> list[tuple[int, str]]:
    """``(page, arm)`` still to ask, page by page, both arms for a page together."""
    return [(p, a) for p in pages for a in arms if str(p) not in files[a]["pages"]]


def plan(work: Sequence[tuple[int, str]], src: Source,
         count: Callable[[str, str, correct.Images], int]) -> list[dict]:
    """Each first ask's input tokens and its central and worst-case cost."""
    rows = []
    for page, arm in work:
        lines = src.lines(page)
        system, user = request(arm, lines, src.passage(page) if arm == "c" else "")
        n = count(system, user, src.images(page, lines))
        rows.append({"page": page, "arm": arm, "lines": len(lines), "in": n,
                     "central": cost(n, OUT_CENTRAL[arm]), "worst": cost(n, MAX_TOKENS)})
    return rows


def _provider_error(e: BaseException) -> bool:
    """An error from the API, the network or the guard, not from this code."""
    if isinstance(e, (correct.Declined, CapReached, TimeoutError, ConnectionError)):
        return True
    if isinstance(getattr(e, "status_code", None), int):  # the API answered with an error
        return True
    return type(e).__module__.split(".")[0] in ("anthropic", "httpx", "httpcore")


def settings_sha(want: Mapping) -> str:
    return hashlib.sha256(json.dumps(want, sort_keys=True).encode("utf-8")).hexdigest()


def _page_record(lines: Sequence, reasons: Mapping, code: str, arm: str, passage: str,
                 incomplete: Sequence[str], **more) -> dict:
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "lines": len(lines), "fallback": len(reasons), "commit": code,
            **({"passage_sha256": ps.text_sha(passage)} if arm == "c" else {}),
            **({"incomplete": list(incomplete)} if incomplete else {}), **more}


def run(work: Sequence[tuple[int, str]], src: Source, client: Client, guard: Guard,
        files: dict[str, dict], paths: Mapping[str, Path], raw_dir: Path,
        sleep: Callable[[float], None] = time.sleep) -> dict:
    """Ask each ``(page, arm)`` in order, saving each arm's file after each page.

    - The first ask of a page: ``CapReached`` stops the run, the page unsaved; a refusal
      (``Declined``) or a 4xx skips the page, asked again next run; any other error is raised.
    - A later ask (the second ask, a re-ask): any error from the API, the network or the
      guard keeps the page's first answer, skips its remaining asks and marks the page
      ``incomplete``. ``CapReached`` there saves the page, then stops the run."""
    seq = itertools.count(1)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    code = commit()
    done, failed = [], []
    for page, arm in work:
        lines = src.lines(page)
        current = {ln["key"]: ln.get("current") or "" for ln in lines}
        passage = src.passage(page) if arm == "c" else ""
        extra = {"arm": arm, "commit": code,
                 "settings_sha256": settings_sha(files[arm]["settings"])}
        stop: list[str] = []  # why the page's later asks were skipped
        capped: list[bool] = []

        def ask(subset: Sequence[Mapping], what: str) -> str:
            if stop:
                return ""
            system, user = request(arm, subset, passage)
            images = src.images(page, subset)
            try:
                text, usage = guarded(client, guard, system, user, images,
                                      {"arm": arm, "page": page, "what": what}, sleep)
            except Exception as e:  # noqa: BLE001 - provider error types differ
                if what == "page" or not _provider_error(e):
                    raise
                stop.append(f"{what}: {type(e).__name__}: {str(e)[:200]}")
                capped.extend([True] if isinstance(e, CapReached) else [])
                print(f"  p{page} {arm.upper()} {what}: {e}; the first answer is kept", flush=True)
                return ""  # its lines stay misaligned: the page's paid answer is kept
            correct.save_reply(raw_dir / ENGINE[arm] / stamp, seq, page,
                               [ln["key"] for ln in subset], text, usage,
                               ids=[ln["id"] for ln in subset], extra={**extra, "what": what})
            return text

        try:
            out, reasons = correct_lines(ask, lines, src.preds, current)
        except CapReached as e:
            print(f"stopped before p{page} {arm.upper()}: {e}", flush=True)
            return {"done": done, "failed": failed, "stopped": [page, arm]}
        except Exception as e:  # noqa: BLE001 - provider error types differ
            if not (isinstance(e, correct.Declined) or _rejected(e)):
                raise
            print(f"  p{page} {arm.upper()} failed: {e}", flush=True)
            failed.append([page, arm])
            continue
        rec = files[arm]
        rec["lines"].update(out)
        rec["fallback"].update(reasons)
        rec["pages"][str(page)] = _page_record(lines, reasons, code, arm, passage, stop)
        save_file(paths[arm], rec)
        done.append([page, arm])
        print(f"  p{page} {arm.upper()}: {len(lines)} lines, {len(reasons)} fallback; "
              f"spent ${guard.ledger.spend():.2f} of ${guard.cap:.2f}", flush=True)
        if capped:
            print(f"stopped after p{page} {arm.upper()}: {stop[-1]}", flush=True)
            return {"done": done, "failed": failed, "stopped": [page, arm]}
    return {"done": done, "failed": failed, "stopped": None}


def replay(arm: str, src: Source, want: dict, raw_dir: Path, live: Mapping | None = None
           ) -> tuple[dict, Counter]:
    """An arm's predictions rebuilt from its raw answers under ``raw_dir``, sending nothing:
    each page's answers from its latest run, fed to ``correct_lines`` in the order they were
    asked (an ask with no saved answer gets none, as it did live). Answers saved under
    other settings than ``want`` are skipped and counted. ``live``: the arm's predictions
    file, whose pages' ``incomplete`` marks are carried over (a failed ask left no answer
    to replay)."""
    sha = settings_sha(want)
    counts: Counter = Counter()
    by_page: dict[int, list[tuple[str, str, dict]]] = {}
    for f in sorted((raw_dir / ENGINE[arm]).glob("*/p*-*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        if rec.get("settings_sha256") != sha:
            counts["answers made with other settings"] += 1
            continue
        by_page.setdefault(rec["page"], []).append((f.parent.name, f.name, rec))
    out = {"engine": ENGINE[arm], "settings": want, "pages": {}, "lines": {}, "fallback": {}}
    for page, found in sorted(by_page.items()):
        last = max(st for st, _, _ in found)
        queue = [r for st, _, r in sorted(found) if st == last]
        lines = src.lines(page)
        current = {ln["key"]: ln.get("current") or "" for ln in lines}

        def ask(subset: Sequence[Mapping], what: str, queue: list = queue) -> str:
            keys = [ln["key"] for ln in subset]
            if queue and queue[0]["keys"] == keys and queue[0].get("what") == what:
                return queue.pop(0)["text"]
            return ""

        got, reasons = correct_lines(ask, lines, src.preds, current)
        counts["answers left unused"] += len(queue)
        out["lines"].update(got)
        out["fallback"].update(reasons)
        marks = ((live or {}).get("pages", {}).get(str(page)) or {}).get("incomplete", ())
        out["pages"][str(page)] = _page_record(
            lines, reasons, found[-1][2].get("commit", "unknown"), arm,
            src.passage(page) if arm == "c" else "", marks, replayed=last)
        counts["pages"] += 1
    return out, counts


# --- the command line ------------------------------------------------------------------------


def _pages(a: argparse.Namespace) -> list[int]:
    if a.smoke:
        return [book.SMOKE_PAGE]
    return [int(p) for p in a.pages.split(",")] if a.pages else list(book.PAGES)


def _check_book() -> None:
    if layout.LAYOUT_ID != LAYOUT:
        raise SystemExit(f"this test reads the {LAYOUT} layout: run it with GRABAR_BOOK=chashots")


def check_root(env: Mapping[str, str] = os.environ) -> None:
    """A paid run reads and writes the book's registered root only: never one moved by
    ``GRABAR_BOOK_ROOT`` (a scratch copy would carry other predictions files)."""
    if env.get("GRABAR_BOOK_ROOT"):
        raise SystemExit("GRABAR_BOOK_ROOT is set: a paid run uses the registered root only")
    if books.root() != books.registry()[BOOK].root:
        raise SystemExit(f"the book's root {books.root()} isn't the registry's")


def cmd_passages(a: argparse.Namespace) -> None:
    _check_book()
    pages = sorted(set(_pages(a)) | ({book.SMOKE_PAGE} if not a.pages and not a.smoke else set()))
    c_file = PREDICTIONS / f"{ENGINE['c']}.json"
    if c_file.exists() and json.loads(c_file.read_text(encoding="utf-8"))["pages"]:
        raise SystemExit(f"{c_file} has pages asked with the passages file: it is pinned")
    r = book.readings()
    by_page = {p: book.page_lines(p, r) for p in layout.pages()}
    cites = ps.citations(by_page)
    bible = ps.load(a.arak29)
    whole = ps.stream(bible, list(bible.books))
    records = []
    for p in pages:
        before = [c for c in cites if c.page < p]
        records.append(ps.page_windows(p, by_page.get(p, []), before[-1] if before else None,
                                       [c for c in cites if c.page == p], bible, whole))
    header = {"format": ps.FORMAT, "version": ps.VERSION, "layout": layout.LAYOUT_ID,
              "corrector": ge.CORRECTOR, "source": "arak29 1895 Constantinople",
              "citations": {"found": len(cites), "resolved": sum(c.book in bible.books for c in cites)},
              "chapters": ps.chapter_hashes(bible, records)}
    PASSAGES.parent.mkdir(parents=True, exist_ok=True)
    PASSAGES.write_text(ps.dumps(header, records), encoding="utf-8")
    for rec in records:
        print(f"p{rec['page']}: {len(rec['lines'])} of {len(by_page.get(rec['page'], []))} lines "
              f"in {len(rec['ranges'])} ranges "
              f"({', '.join(sorted({x['found'] for x in rec['ranges']})) or 'none'})")
    print(f"{PASSAGES}: {header['citations']}")


def load_passages(arak29: Path) -> tuple[dict[int, dict], ps.Bible, str]:
    """The passages file's records, the cache (checked against the file's chapter hashes)
    and the file's sha256."""
    if not PASSAGES.exists():
        raise SystemExit(f"no passages file at {PASSAGES}: run `passages` first")
    header, records = ps.read(PASSAGES)
    bible = ps.load(arak29)
    ps.check(bible, header, list(records.values()))
    return records, bible, _sha(PASSAGES)


def prepare(a: argparse.Namespace) -> tuple[list[str], BookSource, dict, dict]:
    """The arms asked, the source, and each arm's settings and predictions path."""
    arms = [x for x in a.arms.split(",") if x]
    if not set(arms) <= set(ARMS):
        raise SystemExit(f"--arms: {', '.join(ARMS)}")
    common.use_set(common.BOOK)
    ge.read(ge.PATH)  # refuses another layout's groups
    readings = book.readings()
    passages, bible, p_sha = load_passages(a.arak29) if "c" in arms else (None, None, None)
    drop_caps = common.drop_caps_settings() if common.DROP_CAPS.exists() else None
    want = {arm: settings(arm, readings, p_sha, drop_caps) for arm in arms}
    paths = {arm: PREDICTIONS / f"{ENGINE[arm]}.json" for arm in arms}
    return arms, BookSource(readings, passages, bible), want, paths


def cmd_correct(a: argparse.Namespace) -> None:
    _check_book()
    if a.execute:  # one run at a time, held before the files and the spend are read
        check_root()
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        common.hold(LEDGER)
    arms, src, want, paths = prepare(a)
    files = {arm: load_file(paths[arm], want[arm]) for arm in arms}
    work = todo(_pages(a), arms, files)
    client = make_client(a)
    start(work, src, client, Guard(Ledger(LEDGER), CAP), files, paths, execute=a.execute)


def start(work: Sequence[tuple[int, str]], src: Source, client: Client | None, guard: Guard,
          files: dict[str, dict], paths: Mapping[str, Path], *, execute: bool) -> dict | None:
    """Print the first asks' cost; refuse when their worst case exceeds what the cap
    leaves; then, with ``execute``, run them."""
    rows = plan(work, src, client.count if client else estimate_tokens)
    for row in rows:
        print(f"  p{row['page']} {row['arm'].upper()}: {row['lines']} lines, {row['in']:,} tokens in, "
              f"${row['central']:.2f} central, ${row['worst']:.2f} at most")
    central, worst = sum(r["central"] for r in rows), sum(r["worst"] for r in rows)
    how = "counted" if client else "estimated offline"
    print(f"{len(rows)} first asks ({how}): ${central:.2f} central, ${worst:.2f} at most "
          f"(retries and re-asks extra); spent ${guard.ledger.spend():.2f}, ${guard.left():.2f} "
          f"left under the ${guard.cap:.2f} cap")
    if worst > guard.left():
        raise SystemExit("the first asks' worst case exceeds what the cap leaves: not started")
    if not execute:
        print("dry run: nothing sent (add --execute to send)")
        return None
    if client is None:
        raise AssertionError("an executed run needs a client")
    summary = run(work, src, client, guard, files, paths, RAW)
    print(json.dumps({**summary, **guard.ledger.totals()}))
    return summary


def make_client(a: argparse.Namespace) -> Client | None:
    """The real client only with ``--execute`` or ``--count-tokens``: a dry run has none,
    so it can make no request at all."""
    return AnthropicClient() if (a.execute or a.count_tokens) else None


def check_replay(rebuilt: Mapping, live: Mapping | None) -> None:
    """Refuse a replay that rebuilt no page, or misses a page the live file holds: written
    out, it would quietly drop paid answers."""
    if not rebuilt["pages"]:
        raise SystemExit(f"{rebuilt['engine']}: no page rebuilt from the raw answers: not written")
    missing = sorted(set((live or {}).get("pages", {})) - set(rebuilt["pages"]), key=int)
    if missing:
        raise SystemExit(f"{rebuilt['engine']}: {len(missing)} page(s) of the live file not "
                         f"rebuilt (p{', p'.join(missing)}): not written")


def cmd_replay(a: argparse.Namespace) -> None:
    _check_book()
    arms, src, want, paths = prepare(a)
    for arm in arms:
        live = json.loads(paths[arm].read_text(encoding="utf-8")) if paths[arm].exists() else None
        rec, counts = replay(arm, src, want[arm], RAW, live)
        check_replay(rec, live)
        out = PREDICTIONS / f"{ENGINE[arm]}.replayed.json"
        save_file(out, rec)
        print(f"{arm.upper()}: {dict(counts)} -> {out} (move it into place to use it)")


def cmd_ledger(a: argparse.Namespace) -> None:
    ledger = Ledger(LEDGER)
    if a.settle:
        if a.usd is None or not a.note:
            raise SystemExit("--settle needs --usd (the Console's figure) and --note")
        common.hold(LEDGER)
        try:
            Guard(ledger).settle_by_hand(a.settle, a.usd, a.note,
                                         below_reservation=a.below_reservation)
        except ValueError as e:
            raise SystemExit(str(e)) from e
    if a.open:
        for e in ledger.open_reservations():
            print(json.dumps(e, ensure_ascii=False))
    print(json.dumps({**ledger.totals(), "cap": CAP, "ledger": str(LEDGER)}))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("passages", "correct", "replay"):
        p = sub.add_parser(name)
        p.add_argument("--arak29", type=Path, default=ARAK29,
                       help="the folder holding arak29_raw/ and parse_arak29.py")
        if name != "replay":
            p.add_argument("--pages", help="comma-separated PDF pages (default the pilot's ten)")
            p.add_argument("--smoke", action="store_true", help=f"the smoke page, p.{book.SMOKE_PAGE}")
        if name != "passages":
            p.add_argument("--arms", default=",".join(ARMS))
    c = sub.choices["correct"]
    c.add_argument("--execute", action="store_true", help="send the requests (paid)")
    c.add_argument("--count-tokens", action="store_true",
                   help="dry run: count tokens with Anthropic's free endpoint, not offline")
    led = sub.add_parser("ledger", help="the spend so far; list or settle open reservations")
    led.add_argument("--open", action="store_true", help="list the open reservations")
    led.add_argument("--settle", metavar="ID", help="settle an open reservation by hand")
    led.add_argument("--usd", type=float, help="its cost, from the Anthropic Console")
    led.add_argument("--note", help="why, e.g. the Console's request id")
    led.add_argument("--below-reservation", action="store_true",
                     help="allow settling below the reservation's own amount")
    a = ap.parse_args(argv)
    {"passages": cmd_passages, "correct": cmd_correct, "replay": cmd_replay,
     "ledger": cmd_ledger}[a.cmd](a)


if __name__ == "__main__":
    main()
