"""LLM post-correction of the two Calfa engines' output, page by page (Phase 11).

Each page's lines go to the model in reading order. Where `tess-calfa-n` and
`paddle-calfa-tiny` agree, the line is shown once; where they disagree, both readings are
shown (`A: … ‖ B: …`). The model returns every line corrected, under Phase 5's v2 rules
(fix only look-alike letters inside words; never punctuation, spacing, digits,
letter-numerals, abbreviations or case; when unsure, leave it). Output is a predictions
file in the ceiling set, `data/ocr_predictions/ceiling/corr-<model>.json`, scored by
`ceiling.py score` like any engine.

Only pages holding typed ceiling lines are corrected (the rest can't be scored); pass
``--all`` for every sampled page. A page is sent again only if some of its lines have no
correction yet (e.g. lines the layout review reshaped) or fell back misaligned, and then
only those lines are written: existing corrections are never replaced, so earlier scores
don't move. Lines are the layout's (``layout.lines``), keyed by region like every
predictions file: a reshaped line is a new region with no correction, so its page is sent
again. ``--redo``
corrects every page afresh; the corrections it drops, or replaces with a different
reading, are kept in the file's ``stale`` section (``common.set_aside``), never deleted.
Ctrl-C stops sending pages; the ones in flight are still saved (they're billed).

The book-wide run corrects the ``book`` set (``common.use_set``; predictions under
``runs/bookwide/``, published by ``bookwide.py``): every page of the book (as ``ceiling
export`` crops it), or with ``--pages`` the pages named. ``--pages`` works only with
``--set book``, so a forgotten ``--set`` can't write the book into the ceiling file:

    uv run python -m dev.ocr_eval.correct --set book --model gemini-4 --prompt v4 --drop-caps
    uv run python -m dev.ocr_eval.correct --set book --pages 520,522 --model gemini-4 --prompt v4 --drop-caps

    uv run python -m dev.ocr_eval.correct --model opus-5.5
    uv run python -m dev.ocr_eval.correct --model gemini-3.1-pro
    uv run python -m dev.ocr_eval.correct --model gemini-3.1-pro --prompt v3   # A/B: + common errors
    uv run python -m dev.ocr_eval.correct --model gemini-3.1-pro --prompt v4   # + line images

v4 is v3 plus the image of each line where the engines disagree, so the model can look at
the disputed letters (Ձ vs Չ) where the meaning doesn't settle them. v5 shows the same
lines with their neighbours above and below in the image (the line outlined), for a word
broken across lines and for comparing letter shapes; the text of every line is in the
prompt in all versions.

    uv run python -m dev.ocr_eval.correct --model gemini-3.1-pro --prompt v5   # + neighbours

Two image arms for the corrector comparison (Phase 11, "Planned: corrector comparison"),
sized for Opus, where a line image costs ~75 tokens:

    uv run python -m dev.ocr_eval.correct --model opus-5.5 --prompt v4-all      # every line imaged
    uv run python -m dev.ocr_eval.correct --model opus-5.5 --prompt image-only  # no OCR readings

``v4-all`` is v4 with the image of every line, not only the disagreements, and leave to fix
what an image clearly shows on an agreed line too. ``image-only`` sends no engine readings:
the line images, numbered in reading order with each line's place on the page, and the
book's printing conventions; the model transcribes. Its errors then don't come from the
engines, which is what makes it an independent vote. The drift guard still compares its
answer with the engines' readings to catch a shifted row, but a line that still falls back
gets **no reading** (``no_reading`` in the predictions file: its reason and the rejected
answer), never the OCR's.

``--drop-caps`` sends a drop-cap line's ``scaled`` crop as its line image, the crop the
engines read it from with the same flag (``common.drop_cap_crops``; ``v5``'s context images
are unchanged), and records the list and the cut in the settings
(``common.drop_caps_settings``). It refuses engine readings made without the same
``drop_caps`` settings, and a file of corrections made with other settings unless given
``--redo``. Without the flag, it refuses engine readings made with it (``drop_caps_refusal``).

**Raw answers.** Every answer is kept as it came, one file per request, under
``runs/correct/<engine>/<run start>/`` (git-ignored), so a changed parser or drift check can
be replayed over a paid run instead of paying for it again. A run's settings record the
request parameters that shape an answer (``CALL_SETTINGS``). An Anthropic answer from a
server-side fallback model is rejected (the page fails; a resumed run asks again), so an
arm's answers are all its own model's. A Gemini answer from another model than the one
asked for is rejected the same way (``gemini_answer``: from 2026-12-21 at the latest,
requests for ``gemini-4-argon`` are answered by ``gemini-4-carbon``).

**Gemini's cost.** Gemini 4 bills a line image by its resolution setting, not its size:
about 1,120 tokens at its default (high), 560 at medium, 280 at low. ``--image-res``
sets it, and a run with it set is its own engine (``corr-<model>-<prompt>-<res>res``).
``--batch`` sends each page's first request in Gemini batch jobs, at half the price
(``gemini_batch``); the retry of a misaligned answer and the re-asks, which depend on it,
go the standard way. The jobs are recorded in the run's directory as they are made, so a
run stopped while it waits resumes with ``--batch-resume RUN_DIR`` instead of paying again:

    uv run python -m dev.ocr_eval.correct --set book --model gemini-4-carbon --prompt v4 --image-res low --batch

**Fallback lines.** An answer is matched to the page's lines by number when its rows are
numbered exactly 1..N, else by edit distance (``align_rows``: a dropped row and the rest
renumbered). A line falls back to the OCR reading when the answer is *misaligned* there (it
misses the line, echoes both readings, holds a nearby line's text, or is one of a pattern of
rows that each read more like another line: two rows swapped, or a run shifted by one;
``patterns``) or is *too far* from both readings to trust (``parse_reasons``). Only misalignment is worth
asking about again: the page is asked once more, keeping the better attempt, and lines
still misaligned are then re-asked on their own, each with ``REASK_CONTEXT`` neighbours
either side (``reask``; ``--no-reask`` turns this off). A too-far line is in practice a
heading opening with a drop capital, which both engines misread because the capital makes
the crop tall (``experiments/drop_caps/``); it isn't asked again but flagged for review. The
predictions file records every line that holds the OCR in place of an answer, and why, in
``fallback`` (``{region: {"reason", "asked"}}``; for ``image-only``, in ``no_reading``), and
the next run asks again for the misaligned ones, up to ``MAX_ASKED`` times in all, before
leaving them to a person (``merge_page``). Which lines fell back is also logged in
``reports/phase11_correction_usage.json`` (git-ignored, so local only), the too-far ones
under ``needs_review``.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import functools
import io
import itertools
import json
import os
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import books
from dev.line_review import crops, layout, storage
from dev.line_review import transcribe as tr

from . import common
from .ceiling import ENGINES, EXCLUDED_PAGES, SET, reference
from .score import edits, normalize

# name -> (provider, API model id)
MODELS = {
    "opus-5.5": ("anthropic", "claude-opus-5-5"),
    "gemini-3.1-pro": ("gemini", "gemini-3.1-pro-preview"),
    "gemini-3.8-flash": ("gemini", "gemini-3.8-flash"),
    "gemini-4": ("gemini", "gemini-4-argon"),  # name kept: corr-gemini-4-v4 is argon's run
    "gemini-4-carbon": ("gemini", "gemini-4-carbon"),
    "gemini-4-hydrogen": ("gemini", "gemini-4-hydrogen"),
    "gemini-4-neon": ("gemini", "gemini-4-neon"),
    "gpt-6.1": ("openai", "gpt-6.1-sol"),
    "gpt-6.2": ("openai", "gpt-6.2-sol"),
}
MAX_TOKENS = 32_000
GEMINI_THINKING_BUDGET = 512  # Phase 5b: same answers as dynamic thinking, ~10x faster
HTTP_TIMEOUT_S = 300
# The request parameters that shape an answer, per provider: the calls below read them from
# here, and a run records its provider's in its settings, so runs compared across models
# say how each was asked.
CALL_SETTINGS = {
    # fallbacks: a refused request is re-run server-side on another model; such an answer
    # is rejected (``Declined``), so every saved answer is the named model's own.
    "anthropic": {"max_tokens": MAX_TOKENS, "effort": "medium", "fallbacks": "default"},
    "gemini": {"max_output_tokens": MAX_TOKENS, "thinking_budget": GEMINI_THINKING_BUDGET},
    "openai": {"max_completion_tokens": MAX_TOKENS, "reasoning_effort": "low"},
}

SYSTEM = (
    "You correct OCR of Classical Armenian (Grabar) printed in Bolorgir script, from a 1915 "
    "Jerusalem edition of the Tonatsuyts (a liturgical calendar and lectionary). You are given "
    "the lines of one page, numbered in reading order. Two independent OCR engines read each "
    "line. Where they agree, the line is shown once. Where they disagree, both readings are "
    "shown as `A: <reading> ‖ B: <reading>`; at least one of them is wrong there, almost always "
    "by a look-alike letter (e.g. Չ↔Ձ↔Զ, չ↔շ, զ↔ղ, է↔ե, գ↔դ, տ↔ա, ի↔ե, ծ↔յ, ո↔օ, or a digit or "
    "bracket read for ձ). Use the meaning of the Grabar across the lines to decide.\n\n"
    "STRICT RULES:\n"
    "- For a line with two readings, output the correct one. Combine them only where each is "
    "right in a different place.\n"
    "- For a line shown once, change it ONLY to fix a letter INSIDE a multi-letter word that is "
    "clearly a misread of a look-alike letter. Otherwise return it unchanged.\n"
    "- Do NOT paraphrase, translate, modernize spelling, reorder, or add or remove content.\n"
    "- Do NOT touch punctuation or spacing (period, comma, `։`, `՟`, `·`, `՞`, `՛`, `՚`, `՝`, "
    "hyphen, space) unless the two readings differ there.\n"
    "- Do NOT change digits, letter-numerals, or short abbreviations such as `ժ.`, `վ.`, `ԺԱ.`, "
    "`դկ.`, and never change any letter's case, unless the two readings differ there.\n"
    "- When unsure, LEAVE IT UNCHANGED (for two readings: prefer the one that is real Grabar).\n"
    "- Return EXACTLY the same line numbers in the same order, formatted as "
    "`<number>\\t<corrected text>`, one per line, and nothing else."
)


# v3 = v2 + the errors this book's OCR makes most (from the engines' disagreements over the
# whole book; every example word also occurs outside the test samples). A/B against v2:
# does naming them help, and does it make the model alter correct lines?
COMMON_ERRORS = (
    "\n\nCOMMON ERRORS IN THIS BOOK. These may be fixed even where both readings agree, but only "
    "when the result is a correct Grabar word or the book's standard abbreviation. The goal is "
    "correct Grabar vocabulary and grammar exactly as printed, never modern spelling.\n"
    "1. Tone codes: a letter-numeral followed by Ձ (for ձայն): ԱՁ. ԲՁ. ԳՁ. ԴՁ., lowercase "
    "աձ. բձ. գձ. դձ.; the plagal tones use Կ: ԱԿ. ԲԿ. ԳԿ. ԴԿ., lowercase ակ. բկ. գկ. դկ. The OCR "
    "misreads this Ձ/ձ as Չ, Զ, 3 or ): ԱՉ. → ԱՁ., ԲԶ. → ԲՁ., գ3. → գձ., բ). → բձ.; also "
    "Չայն → Ձայն.\n"
    "2. Weekday codes: a letter-numeral followed by շ (from շաբթի): Բշ. Գշ. Դշ. Եշ.; also Կիր. "
    "Ուր. Շբ. The OCR misreads this շ as չ: Բչ. → Բշ., Գչ. → Գշ., Դչ. → Դշ.\n"
    "3. շ and չ are confused inside words: Ճաչու → Ճաշու, զաբաթ → շաբաթ, գիչերին → գիշերին.\n"
    "4. Other frequent misreads: Տէս → Տես (\"see\", in cross-references), Քարող → Քարոզ, "
    "տեղաոյս → տեղւոյս.\n"
    "5. The text has no Latin letters: a Latin letter is always a misread Armenian one "
    "(Փեsրուար → Փետրուար).\n"
    "6. The preposition ի standing alone is printed with an apostrophe before it: ՚ի. One OCR "
    "reading often drops it (ի → ՚ի) or writes it as ' (keep the apostrophe as given).\n"
    "Չ and Զ are correct in many words (Չորրորդ, Զկնի, Զատիկ): change them only in the codes "
    "above or where the result is clearly the correct Grabar word."
)
# v4 = v3 + the image of every line with two readings.
LINE_IMAGES = (
    "\n\nLINE IMAGES. After the lines, the scanned image of each line with two readings follows, "
    "labeled `Line <number>`. Look at the disputed letters in the image to choose between the "
    "readings: the image settles look-alike letters (Ձ/Չ/Զ, շ/չ, է/ե, գ/դ) that the meaning "
    "cannot. Transcribe what is printed; do not correct the printed text itself. The images "
    "are only evidence: still return EVERY line of the page, from 1 to the last, including the "
    "lines without an image, in the format above."
)
# v5 = v4 with each image showing the line between its neighbours.
CONTEXT_IMAGES = (
    "\n\nLINE IMAGES. After the lines, a scan of each line with two readings follows, labeled "
    "`Line <number>`. The line is outlined in orange; the lines above and below it are shown "
    "for context (a word broken across lines, and the same letters printed nearby). Look at "
    "the disputed letters in the outlined line to choose between the readings: the image "
    "settles look-alike letters (Ձ/Չ/Զ, շ/չ, է/ե, գ/դ) that the meaning cannot. Transcribe "
    "what is printed; do not correct the printed text itself. The images are only evidence: "
    "still return EVERY line of the page, from 1 to the last, including the lines without an "
    "image, in the format above."
)
# v4-all = v3 + the image of every line. The strict rules forbid touching punctuation, case
# or abbreviations where the readings agree; here the image is evidence enough to override
# that, but only where it clearly shows something else (the shared agreed-line errors are
# tone codes, case and punctuation, which v4's rules leave in place).
ALL_LINE_IMAGES = (
    "\n\nLINE IMAGES. After the lines, the scanned image of EVERY line follows, labeled "
    "`Line <number>`. For a line with two readings, look at the disputed letters in the image "
    "to choose between them: the image settles look-alike letters (Ձ/Չ/Զ, շ/չ, է/ե, գ/դ) that "
    "the meaning cannot. For a line shown once, check it against its image: where the image "
    "CLEARLY shows a different letter, letter-numeral, abbreviation, case or punctuation mark "
    "than the reading, write what is printed, even though the rules above would otherwise "
    "leave it. Where the image is unclear, leave the reading as it is. Transcribe what is "
    "printed; do not correct the printed text itself. Still return EVERY line of the page, "
    "from 1 to the last, in the format above."
)
# image-only: no engine readings at all, so the transcription is an independent vote. The
# conventions are facts about the print (the same as v3's common errors, minus the OCR).
IMAGE_ONLY = (
    "You transcribe Classical Armenian (Grabar) printed in Bolorgir script, from a 1915 "
    "Jerusalem edition of the Tonatsuyts (a liturgical calendar and lectionary). You are given "
    "one page as the scanned image of each line, labeled `Line <number>` in reading order. "
    "Before the images, the lines are listed by number with where each one sits on the page "
    "(its left and right edges as a share of the page's text width), so short, indented or "
    "centred lines such as headings can be told apart. Use the meaning of the Grabar across "
    "the lines to read letters the print leaves unclear.\n\n"
    "STRICT RULES:\n"
    "- Transcribe EXACTLY what is printed: every letter, its case, and every punctuation mark "
    "(period, comma, `։`, `՟`, `·`, `՞`, `՛`, `՚`, `՝`, hyphen) and space as printed. A word "
    "broken at the line's end keeps its hyphen.\n"
    "- Do NOT expand abbreviations or letter-numerals (`ժ.`, `վ.`, `ԺԱ.`, `դկ.`), modernize "
    "spelling, translate, correct the printed text, or add or remove content.\n"
    "- Write Armenian letters only: the text has no Latin letters, and digits only where "
    "digits are printed.\n"
    "- Return EXACTLY the same line numbers in the same order, formatted as "
    "`<number>\\t<text>`, one per line, and nothing else.\n\n"
    "CONVENTIONS OF THIS BOOK:\n"
    "1. Tone codes: a letter-numeral followed by Ձ (for ձայն): ԱՁ. ԲՁ. ԳՁ. ԴՁ., lowercase "
    "աձ. բձ. գձ. դձ.; the plagal tones use Կ: ԱԿ. ԲԿ. ԳԿ. ԴԿ., lowercase ակ. բկ. գկ. դկ.\n"
    "2. Weekday codes: a letter-numeral followed by շ (from շաբթի): Բշ. Գշ. Դշ. Եշ.; also Կիր. "
    "Ուր. Շբ.\n"
    "3. The preposition ի standing alone is printed with an apostrophe before it: ՚ի.\n"
    "4. Look-alike letters to read with care: Ձ/Չ/Զ, շ/չ, զ/ղ, է/ե, գ/դ, տ/ա, ի/ե, ծ/յ, ո/օ."
)
PROMPTS = {"v2": SYSTEM, "v3": SYSTEM + COMMON_ERRORS, "v4": SYSTEM + COMMON_ERRORS + LINE_IMAGES,
           "v5": SYSTEM + COMMON_ERRORS + CONTEXT_IMAGES,
           "v4-all": SYSTEM + COMMON_ERRORS + ALL_LINE_IMAGES, "image-only": IMAGE_ONLY}
# prompt version -> (image kind, image every line rather than only the disagreements)
WITH_IMAGES = {"v4": ("line", False), "v5": ("context", False), "v4-all": ("line", True),
               "image-only": ("line", True)}
NO_READINGS = {"image-only"}  # versions shown no engine readings: a fallback is no reading


def _add_book_prompts() -> None:
    """Add the chosen book's own prompts (``books/<id>.py``, ``corrector_prompts``): the
    Ճաշոց's ``jv3``-``jv5`` exist only while it is the chosen book."""
    base = {"SYSTEM": SYSTEM, "LINE_IMAGES": LINE_IMAGES, "ALL_LINE_IMAGES": ALL_LINE_IMAGES}
    for version, (text, images) in books.rules().corrector_prompts(base).items():
        if version in PROMPTS:
            raise ValueError(f"books/{books.current().id}.py: prompt {version!r} is a shared one")
        PROMPTS[version] = text
        if images is not None:
            WITH_IMAGES[version] = images


_add_book_prompts()

CONTEXT_MARGIN = 1.3  # line heights above and below: one neighbour each side

Images = list[tuple[int, bytes]]  # (line number, PNG) for the lines with two readings


def _load_env() -> None:
    env = common.CODE_ROOT / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))


# --- providers ---------------------------------------------------------------------


class Declined(RuntimeError):
    """The model refused, or another model answered in its place: asking again won't
    change that, so ``with_retries`` doesn't (the page fails; a resumed run asks again).
    ``usage``: the declined call's tokens, which are billed all the same."""

    def __init__(self, message: str, usage: dict | None = None) -> None:
        super().__init__(message)
        self.usage = usage


def is_timeout(e: BaseException) -> bool:
    """A call that timed out (any provider's timeout type, or one it wraps): it may have
    been billed, but no usage came back."""
    while e is not None:
        if isinstance(e, TimeoutError) or "timeout" in type(e).__name__.lower():
            return True
        e = e.__cause__ or e.__context__
    return False


class Meter:
    """Every call of a run, counted as it returns, whatever becomes of its page: a page
    that fails after a billed call (a refusal, a fallback model's answer, a later error)
    still counts. A call that timed out returns no usage: it is counted in
    ``unmetered_calls``. Thread-safe (the workers share one)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.tokens = {"in": 0, "out": 0, "thoughts": 0}  # thoughts: Gemini's, within out
        self.batch = {"in": 0, "out": 0}  # the share of ``tokens`` billed at batch price
        self.calls = 0
        self.unmetered_calls = 0
        self.served_by: set[str] = set()

    def add(self, usage: dict) -> None:
        with self._lock:
            self.calls += 1
            self.tokens["in"] += usage["in"]
            self.tokens["out"] += usage["out"]
            self.tokens["thoughts"] += usage.get("thoughts", 0)
            if usage.get("batch"):
                self.batch["in"] += usage["in"]
                self.batch["out"] += usage["out"]
            if usage.get("served_by"):
                self.served_by.add(usage["served_by"])

    def call(self, fn):
        """``fn() -> (text, usage)``, metered."""
        try:
            text, usage = fn()
        except Declined as e:
            if e.usage:
                self.add(e.usage)
            raise
        except Exception as e:
            if is_timeout(e):
                with self._lock:
                    self.unmetered_calls += 1
            raise
        self.add(usage)
        return text, usage


def anthropic_content(user: str, images: Images = ()) -> list[dict]:
    """A request's user content: the text, then each image after its ``Line <n>`` label."""
    content: list[dict] = [{"type": "text", "text": user}]
    for n, png in images:
        content += [{"type": "text", "text": f"Line {n}"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.b64encode(png).decode()}}]
    return content


_DEFAULT = object()


def call_anthropic(model: str, user: str, system: str = SYSTEM, images: Images = (), *,
                   max_tokens: int | None = None, fallbacks: object = _DEFAULT,
                   max_retries: int | None = None) -> tuple[str, dict]:
    """One request. ``max_tokens``: the answer's cap (default ``CALL_SETTINGS``').
    ``fallbacks``: the server-side refusal fallback (default ``CALL_SETTINGS``'; None sends
    none). ``max_retries``: the SDK's own retries (default the SDK's)."""
    import anthropic

    content = anthropic_content(user, images)
    cfg = CALL_SETTINGS["anthropic"]
    fallbacks = cfg["fallbacks"] if fallbacks is _DEFAULT else fallbacks
    client = anthropic.Anthropic(timeout=HTTP_TIMEOUT_S,
                                 **({} if max_retries is None else {"max_retries": max_retries}))
    beta = {"betas": ["server-side-fallback-2026-07-01"], "extra_body": {"fallbacks": fallbacks}}
    # Opus 5.5: thinking is always on (effort controls depth; default medium). Streaming
    # because a page plus thinking can run long. Server-side refusal fallback on by default.
    with client.beta.messages.stream(
        model=model, max_tokens=max_tokens or cfg["max_tokens"], system=system,
        output_config={"effort": cfg["effort"]},
        # `fallbacks` via extra_body: the repo's SDK (0.107) predates the typed parameter.
        **(beta if fallbacks is not None else {}),
        messages=[{"role": "user", "content": content}],
    ) as stream:
        msg = stream.get_final_message()
    usage = {"in": msg.usage.input_tokens, "out": msg.usage.output_tokens, "served_by": msg.model}
    if msg.stop_reason == "refusal":
        raise Declined(f"refused: {msg.stop_details}", usage)
    if not msg.model.startswith(model):  # a fallback model answered: not this model's vote
        raise Declined(f"answered by {msg.model}, not {model} (server-side fallback)", usage)
    text = "".join(b.text for b in msg.content if b.type == "text")
    return text, usage


IMAGE_RES = {"low": "MEDIA_RESOLUTION_LOW", "medium": "MEDIA_RESOLUTION_MEDIUM",
             "high": "MEDIA_RESOLUTION_HIGH"}  # Gemini; unset = the model's default (high)


def gemini_request(user: str, system: str = SYSTEM, images: Images = (),
                   image_res: str | None = None) -> tuple[list, object]:
    """``(contents, config)`` of one Gemini request, the same for a standard call and a
    batch job. ``image_res``: each line image's resolution (``IMAGE_RES``). Gemini 4 bills
    an image by this setting, not by its size: about 1,120 tokens at high (the default),
    560 at medium, 280 at low, for a 1,000×100 px line crop as for a larger one."""
    from google.genai import types

    contents: list = [user]
    for n, png in images:
        part = types.Part.from_bytes(data=png, mime_type="image/png")
        if image_res:
            part.media_resolution = types.PartMediaResolution(level=IMAGE_RES[image_res])
        contents += [f"Line {n}", part]
    config = types.GenerateContentConfig(
        system_instruction=system, max_output_tokens=CALL_SETTINGS["gemini"]["max_output_tokens"],
        thinking_config=types.ThinkingConfig(
            thinking_budget=CALL_SETTINGS["gemini"]["thinking_budget"]))
    return contents, config


def gemini_answer(resp, model: str) -> tuple[str, dict]:
    """``(text, usage)`` of a Gemini response. Raises ``Declined`` when another model
    answered: a request for ``gemini-4-argon`` was served by ``gemini-4-carbon`` from
    2026-12-21 at the latest, and such an answer isn't this model's vote."""
    um = resp.usage_metadata
    # Thought tokens are billed as output but counted apart from the answer's: ``out`` holds
    # both, so a run's cost isn't undercounted; ``thoughts`` says how many were thinking.
    thoughts = um.thoughts_token_count or 0
    usage = {"in": um.prompt_token_count or 0, "out": (um.candidates_token_count or 0) + thoughts,
             "thoughts": thoughts, "served_by": resp.model_version}
    if resp.model_version and not resp.model_version.startswith(model):
        raise Declined(f"answered by {resp.model_version}, not {model}", usage)
    return resp.text or "", usage


def call_gemini(model: str, user: str, system: str = SYSTEM, images: Images = (),
                image_res: str | None = None) -> tuple[str, dict]:
    from google import genai
    from google.genai import types

    contents, config = gemini_request(user, system, images, image_res)
    client = genai.Client(http_options=types.HttpOptions(timeout=HTTP_TIMEOUT_S * 1000))
    return gemini_answer(client.models.generate_content(model=model, contents=contents,
                                                        config=config), model)


def call_openai(model: str, user: str, system: str = SYSTEM, images: Images = ()) -> tuple[str, dict]:
    from openai import OpenAI

    content: list[dict] = [{"type": "text", "text": user}]
    for n, png in images:
        content += [{"type": "text", "text": f"Line {n}"},
                    {"type": "image_url", "image_url": {
                        "url": "data:image/png;base64," + base64.b64encode(png).decode()}}]

    client = OpenAI(timeout=HTTP_TIMEOUT_S, max_retries=0)
    resp = client.chat.completions.create(
        model=model, max_completion_tokens=CALL_SETTINGS["openai"]["max_completion_tokens"],
        reasoning_effort=CALL_SETTINGS["openai"]["reasoning_effort"],
        messages=[{"role": "system", "content": system}, {"role": "user", "content": content}])
    return resp.choices[0].message.content or "", {
        "in": resp.usage.prompt_tokens, "out": resp.usage.completion_tokens, "served_by": resp.model}


CALL = {"anthropic": call_anthropic, "gemini": call_gemini, "openai": call_openai}


def with_retries(fn, attempts: int = 3):
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - provider error types differ
            if attempt == attempts - 1 or isinstance(e, Declined):
                raise
            print(f"  retry after {type(e).__name__}: {str(e)[:120]}", flush=True)
            time.sleep(10 * (attempt + 1))


# --- pages -------------------------------------------------------------------------


def disagrees(k: str, preds: dict[str, dict[str, str]]) -> bool:
    return normalize(preds[ENGINES[0]].get(k, "")) != normalize(preds[ENGINES[1]].get(k, ""))


def page_prompt(keys: list[str], preds: dict[str, dict[str, str]]) -> str:
    rows = []
    for n, k in enumerate(keys, 1):
        a, b = preds[ENGINES[0]].get(k, ""), preds[ENGINES[1]].get(k, "")
        rows.append(f"{n}\tA: {a} ‖ B: {b}" if disagrees(k, preds) else f"{n}\t{a}")
    return "\n".join(rows)


def layout_prompt(page_lines: list[dict]) -> str:
    """The page's lines by number with no text, for ``image-only``: each line's left and
    right edges as a share of the width the page's lines span (headings are short and
    centred, verses indented). The page is the lines asked for (a re-ask window is
    measured on itself, which is near enough: its lines share the column)."""
    x0 = min(line["bbox"][0] for line in page_lines)
    x1 = max(line["bbox"][2] for line in page_lines)
    width = max(x1 - x0, 1.0)
    return "\n".join(f"{n}\t[{round(100 * (line['bbox'][0] - x0) / width)}–"
                     f"{round(100 * (line['bbox'][2] - x0) / width)}%]"
                     for n, line in enumerate(page_lines, 1))


def page_images(page: int, page_lines: list[dict], preds: dict[str, dict[str, str]],
                kind: str = "line", every: bool = False, scaled: dict | None = None) -> Images:
    """For every line with two readings (``every``: every line): its crop as the engines
    read it (``line``), or the line outlined between its neighbours (``context``).
    ``scaled``: ``{region: path}`` of drop-cap lines' ``scaled`` crops
    (``common.drop_cap_crops``), sent for those lines as their ``line`` image (a line's
    ``key`` is its region, ``layout_lines``)."""
    from PIL import Image

    render = Image.open(storage.render_path(page)).convert("L")
    scaled = scaled or {}
    out = []
    for n, line in enumerate(page_lines, 1):
        if every or disagrees(line["key"], preds):
            buf = io.BytesIO()
            img = (Image.open(scaled[line["key"]]) if kind == "line" and line["key"] in scaled
                   else crops.line_crop(render, line) if kind == "line"
                   else crops.context_crop(render, line, page_lines, margin=CONTEXT_MARGIN))
            img.save(buf, format="PNG")
            out.append((n, buf.getvalue()))
    return out


LINE = re.compile(r"^\s*(\d+)\t(.*)$")
# A correction changes a few letters. A line further than this from both OCR readings is
# another line's text (the model skipped or merged a row and the numbering shifted).
MAX_CHANGE = 0.3  # share of the line's characters


def drifted(text: str, k: str, preds: dict[str, dict[str, str]]) -> bool:
    readings = [preds[e].get(k, "") for e in ENGINES]
    nearest = min(edits(normalize(r), normalize(text)) for r in readings)
    return nearest > max(4, MAX_CHANGE * max(len(normalize(r)) for r in readings))


# Why a line fell back. The first three mean the answer is misaligned with the page's lines,
# which asking again can fix; ``too_far`` is an answer for this line that is too far from
# both OCR readings to trust (in practice a heading opening with a drop capital, which both
# engines misread and Gemini rewrites: pp.483, 508, 510, 520, 2026-11-25; the capital's
# height in the crop is the cause, see experiments/drop_caps/). Asking again doesn't fix
# that; a person reviews it.
MISALIGNED = ("missing", "echoed", "shifted", "swapped")
SHIFT_REACH = 3  # rows a shifted answer may be off by: its text is a line this near's
GAP = 0.5  # ``align_rows``: the cost of a line with no row, or a row with no line


def _numbered_rows(text: str) -> list[tuple[int, str]]:
    """The answer's ``<number>\t<text>`` rows, in the order given."""
    rows = []
    for row in text.splitlines():
        m = LINE.match(row)
        if m:
            row_text = m.group(2).strip()
            if "‖" not in row_text:  # one reading chosen but its label kept: `B: …`
                row_text = re.sub(r"^[AB]:\s*", "", row_text)
            rows.append((int(m.group(1)), row_text))
    return rows


def distance(text: str, k: str, preds: dict[str, dict[str, str]]) -> float:
    """How far ``text`` is from line ``k``'s nearer OCR reading, as a share of the longer
    reading's length (``drifted``'s measure, unthresholded)."""
    readings = [normalize(preds[e].get(k, "")) for e in ENGINES]
    nearest = min(edits(r, normalize(text)) for r in readings)
    return nearest / max(1, max(len(r) for r in readings))


def align_rows(rows: list[str], keys: list[str], preds: dict[str, dict[str, str]]) -> dict[int, str]:
    """Rows matched to lines in order by least total ``distance`` (a line left without a
    row, or a row without a line, costs ``GAP``): ``{line number: row text}``. For an answer
    whose numbering can't be trusted (a row dropped and the rest renumbered, a number
    repeated).

    A match costs at most ``2 * GAP``, the cost of leaving both the row and the line
    unmatched, and a tie goes to the match: a row rewritten far from its line's readings
    (a drop-cap heading) stays on its line, where ``parse_reasons`` judges it ``too_far``,
    instead of being dropped and its line reported ``missing`` (asked again)."""
    m, n = len(rows), len(keys)
    cost = [[min(distance(r, k, preds), 2 * GAP) for k in keys] for r in rows]
    d = [[0.0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        for j in range(n + 1):
            if i or j:
                d[i][j] = min(d[i - 1][j - 1] + cost[i - 1][j - 1] if i and j else float("inf"),
                              d[i - 1][j] + GAP if i else float("inf"),
                              d[i][j - 1] + GAP if j else float("inf"))
    got, i, j = {}, m, n
    while i and j:
        if d[i][j] == d[i - 1][j - 1] + cost[i - 1][j - 1]:
            got[j] = rows[i - 1]
            i, j = i - 1, j - 1
        elif d[i][j] == d[i - 1][j] + GAP:
            i -= 1
        else:
            j -= 1
    return got


def _answer_rows(text: str, keys: list[str], preds: dict[str, dict[str, str]]) -> dict[int, str]:
    """``{line number: row text}``: by the answer's numbers if they are exactly 1..N in
    order, else aligned by edit distance (``align_rows``)."""
    rows = _numbered_rows(text)
    if [n for n, _ in rows] == list(range(1, len(keys) + 1)):
        return dict(rows)
    return align_rows([t for _, t in rows], keys, preds)


def patterns(got: dict[int, str], keys: list[str], preds: dict[str, dict[str, str]],
             accepted: set[str]) -> dict[str, str]:
    """Accepted lines whose rows form a misalignment pattern, ``{key: reason}``. One row that
    reads a little more like a neighbour is a correction (a tone code ``ԲՁ.`` fixed to the
    next line's ``ԳՁ.``) and passes; these don't:

    - ``swapped``: two rows within ``SHIFT_REACH`` each strictly closer to the other's line
      than to its own;
    - ``shifted``: a run of two or more consecutive rows each strictly closer to the next
      line than to its own (a row dropped and the rest renumbered), or each to the previous
      one (a row repeated)."""
    idx = {k: n for n, k in enumerate(keys, 1) if k in accepted and got.get(n)}

    def closer(n: int, other: int) -> bool:
        if not 1 <= other <= len(keys):
            return False
        t = got[n]
        return distance(t, keys[other - 1], preds) < distance(t, keys[n - 1], preds)

    out: dict[str, str] = {}
    nums = sorted(idx.values())
    for a, n in enumerate(nums):
        for m in nums[a + 1:]:
            if m - n > SHIFT_REACH:
                break
            if closer(n, m) and closer(m, n):
                out[keys[n - 1]] = out[keys[m - 1]] = "swapped"
    for step in (1, -1):
        run: list[int] = []
        for n in nums + [None]:
            if n is not None and closer(n, n + step) and (not run or run[-1] == n - 1):
                run.append(n)
                continue
            if len(run) >= 2:
                for r in run:
                    out.setdefault(keys[r - 1], "shifted")
            run = [n] if n is not None and closer(n, n + step) else []
    return out


def parse_reasons(text: str, keys: list[str], preds: dict[str, dict[str, str]], *,
                  keep_answer: bool = False) -> tuple[dict[str, str], dict[str, str]]:
    """Corrected text per key, and why each line that fell back did (``MISALIGNED`` or
    ``too_far``), in page order. A fallback keeps the OCR (the agreed reading, else Paddle's),
    or with ``keep_answer`` the answer's own text for the line ("" if missing), for a caller
    that keeps fallbacks apart (``split_no_reading``).

    - ``missing``: no answer for the line;
    - ``echoed``: the answer still carries the two readings (`A: … ‖ B: …`);
    - ``shifted``: the answer is too far from this line's readings but close to a line's
      within ``SHIFT_REACH`` rows (a row was dropped or merged and the rest renumbered), or
      one of a run of rows shifted by one (``patterns``);
    - ``swapped``: one of two rows that each read like the other's line (``patterns``);
    - ``too_far``: too far from this line's readings and from its neighbours'.

    Rows are matched to lines by ``_answer_rows``."""
    got = _answer_rows(text, keys, preds)
    out, reasons = {}, {}
    for n, k in enumerate(keys, 1):
        t = got.get(n, "")
        if not t:
            reason = "missing"
        elif "‖" in t or re.match(r"^[AB]:", t):
            reason = "echoed"
        elif not drifted(t, k, preds):
            out[k] = t
            continue
        else:
            near = keys[max(0, n - 1 - SHIFT_REACH): n - 1] + keys[n: n + SHIFT_REACH]
            reason = "shifted" if any(not drifted(t, j, preds) for j in near) else "too_far"
        out[k] = t if keep_answer else preds[ENGINES[1]].get(k, "")
        reasons[k] = reason
    accepted = {k for k in keys if k not in reasons}
    for k, reason in patterns(got, keys, preds, accepted).items():
        out[k] = out[k] if keep_answer else preds[ENGINES[1]].get(k, "")
        reasons[k] = reason
    return out, {k: reasons[k] for k in keys if k in reasons}


def parse(text: str, keys: list[str], preds: dict[str, dict[str, str]]) -> tuple[dict[str, str], int]:
    """``parse_reasons`` with the number of fallbacks instead of their reasons."""
    out, reasons = parse_reasons(text, keys, preds)
    return out, len(reasons)


def misaligned(reasons: dict[str, str]) -> list[str]:
    return [k for k, r in reasons.items() if r in MISALIGNED]


def correct_page(call, keys: list[str], preds: dict[str, dict[str, str]], *, tries: int = 2,
                 label: str = "", keep_answer: bool = False) -> tuple[dict[str, str], dict[str, str], dict]:
    """Ask ``call`` (one model request: ``() -> (text, usage)``) for a page's corrections,
    again while the answer is misaligned (``MISALIGNED`` lines), up to ``tries`` times; a
    ``too_far`` line alone isn't a reason to ask again, since it comes back the same (and
    asking again risks worse: p508, 2026-11-23, 1 fallback and then 54 when the retry
    dropped a row). Keeps the attempt with the fewest fallbacks, then the fewest
    misaligned ones, the earlier on a tie: every fallback keeps the OCR, whatever its
    reason, so an attempt that is aligned but rewrites many lines too far isn't better.
    Returns (lines, {key: reason} of the lines that fell back, usage), the usage summed
    over every attempt (all are billed)."""
    attempts, total = [], {"in": 0, "out": 0}
    for n in range(1, tries + 1):
        text, u = call()
        total["in"] += u["in"]
        total["out"] += u["out"]
        corrected, reasons = parse_reasons(text, keys, preds, keep_answer=keep_answer)
        attempts.append((len(reasons), len(misaligned(reasons)), n, corrected, reasons))
        if reasons:
            print(f"  {label}: {len(reasons)} fallback lines (try {n}): "
                  f"{dict(Counter(reasons.values()))}", flush=True)
        if not misaligned(reasons):
            break
    *_, corrected, reasons = min(attempts, key=lambda a: a[:3])
    return corrected, reasons, {**u, **total}


REASK_CONTEXT = 3  # lines either side of a fallback line in its re-ask


def reask_windows(keys: list[str], bad: list[str], context: int = REASK_CONTEXT) -> list[tuple[int, int]]:
    """[start, end) index ranges around the fallback lines, ``context`` lines either side,
    clipped to the page; ranges that overlap or touch are merged into one request."""
    out: list[list[int]] = []
    for i in sorted(keys.index(k) for k in bad):
        lo, hi = max(0, i - context), min(len(keys), i + context + 1)
        if out and lo <= out[-1][1]:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return [(lo, hi) for lo, hi in out]


def reask(ask, keys: list[str], preds: dict[str, dict[str, str]], corrected: dict[str, str],
          bad: list[str], *, context: int = REASK_CONTEXT, label: str = "",
          keep_answer: bool = False) -> tuple[dict[str, str], dict[str, str], dict]:
    """Ask again for just these lines (the misaligned ones), each with ``context``
    neighbours either side so the meaning across lines is still there: ``ask(window keys)
    -> (text, usage)`` is one request for those lines, formatted like a page. Only an asked
    line's answer is taken (its neighbours keep the page's), and only if it passes the same
    checks; a line that falls back again keeps the OCR (with ``keep_answer``, the re-ask's
    own text, as ``parse_reasons``). One request per window, no retry.
    Returns (lines, {key: reason} of the lines that still fell back, usage summed over the
    requests)."""
    corrected, still, total = dict(corrected), {}, {"in": 0, "out": 0}
    windows = reask_windows(keys, bad, context)
    for lo, hi in windows:
        window = keys[lo:hi]
        text, u = ask(window)
        total["in"] += u["in"]
        total["out"] += u["out"]
        got, reasons_w = parse_reasons(text, window, preds, keep_answer=keep_answer)
        for k in (k for k in window if k in bad):
            corrected[k] = got[k]  # a fallback's is the OCR, as the page's was
            if k in reasons_w:
                still[k] = reasons_w[k]
    if bad:
        print(f"  {label}: re-asked {len(bad)} misaligned lines in {len(windows)} requests; "
              f"{len(still)} still fall back", flush=True)
    return corrected, still, total


MAX_ASKED = 2  # times a line that keeps falling back misaligned is asked, then it is reviewed


def retried(k: str, no_reading: dict[str, dict], fallback: dict[str, dict]) -> bool:
    """A line that fell back misaligned (``fallback``, or ``no_reading`` for a version shown no
    readings) is asked again on the next run, up to ``MAX_ASKED`` times in all (its entry's
    ``asked``, 1 if absent): each time its whole page is sent. A ``too_far`` one isn't asked
    again (it comes back the same), nor one asked ``MAX_ASKED`` times: a person reviews
    them (``needs_review``)."""
    entry = fallback.get(k) or no_reading.get(k) or {}
    return entry.get("reason") in MISALIGNED and entry.get("asked", 1) < MAX_ASKED


def needs_review(entry: dict) -> bool:
    """A fallback a person must settle: too far, or misaligned every time it was asked."""
    return entry["reason"] == "too_far" or entry.get("asked", 1) >= MAX_ASKED


def missing_lines(keys: list[str], out: dict[str, str], no_reading: dict[str, dict] | None = None,
                  fallback: dict[str, dict] | None = None) -> list[str]:
    """The page's lines to ask for: those with no correction yet, and those that fell back
    misaligned and may be asked again (``retried``). A line recorded as ``no_reading`` or
    ``fallback`` otherwise was asked and isn't asked again."""
    nr, fb = no_reading or {}, fallback or {}
    return [k for k in keys if (k not in out and k not in nr) or retried(k, nr, fb)]


def split_no_reading(corrected: dict[str, str],
                     reasons: dict[str, str]) -> tuple[dict[str, str], dict[str, dict]]:
    """For a version shown no engine readings (asked with ``keep_answer``): the lines that
    fell back get no reading rather than the OCR's, which would make the vote depend on the
    engines again. Returns (lines, ``no_reading``: ``{key: {"reason", "text"}}``, the
    rejected answer kept so a changed drift check can re-judge it without a new run)."""
    return ({k: v for k, v in corrected.items() if k not in reasons},
            {k: {"reason": r, "text": corrected.get(k, "")} for k, r in reasons.items()})


def new_no_reading(no_reading: dict[str, dict], seen: dict[str, dict],
                   out: dict[str, str]) -> dict[str, dict]:
    """The lines of a page's ``no_reading`` not yet in the file, as a reading or as no
    reading (existing entries are never replaced, as with ``new_lines``)."""
    return {k: v for k, v in no_reading.items() if k not in out and k not in seen}


def merge_page(corrected: dict[str, str], page_no_reading: dict[str, dict], reasons: dict[str, str],
               out: dict[str, str], no_reading: dict[str, dict], fallback: dict[str, dict],
               keep_answer: bool) -> None:
    """Fold one page's result into the file's ``out``, ``no_reading`` and ``fallback``
    (in place). ``reasons``: the page's lines that fell back.

    A line asked again because it fell back misaligned (``retried``) takes the new answer if
    it passes, which replaces the OCR (``set_aside`` keeps the old text in ``stale``); if it
    falls back again, its entry takes the new reason and counts one more ``asked``. Any
    other line already in the file keeps its entry (``new_lines``, ``new_no_reading``): the
    scores were measured on it. A new line that fell back holds the OCR and is recorded in
    ``fallback`` as ``{"reason", "asked": 1}`` (with ``keep_answer`` it is ``no_reading``
    instead, with the same ``asked``)."""
    again = {k for k in corrected.keys() | page_no_reading.keys() if retried(k, no_reading, fallback)}
    for k in again:
        if k not in reasons:
            out[k] = corrected[k]
            fallback.pop(k, None)
            no_reading.pop(k, None)
            continue
        asked = (fallback.get(k) or no_reading.get(k)).get("asked", 1) + 1
        if keep_answer:
            no_reading[k] = {**page_no_reading[k], "asked": asked}
        else:
            fallback[k] = {"reason": reasons[k], "asked": asked}
    added = new_no_reading({k: v for k, v in page_no_reading.items() if k not in again}, no_reading, out)
    new = new_lines({k: v for k, v in corrected.items() if k not in again}, out, no_reading)
    out.update(new)
    no_reading.update(added)
    if not keep_answer:
        fallback.update({k: {"reason": reasons[k], "asked": 1} for k in new if k in reasons})


def new_lines(corrected: dict[str, str], out: dict[str, str],
              no_reading: dict[str, dict] | None = None) -> dict[str, str]:
    """Of a page's corrections, the lines not corrected before: an existing correction is
    never replaced (it is what the scores were measured on), nor an existing no reading (a
    line is in ``lines`` or ``no_reading``, never both)."""
    return {k: v for k, v in corrected.items() if k not in out and k not in (no_reading or {})}


def layout_lines(page: int) -> list[dict]:
    """The page's lines in the layout, in reading order, each with ``key`` = its region (the
    key its readings are stored under); empty if the page isn't in the layout."""
    rec = layout.page_record(page)
    return [{**line, "key": line["region"]} for line in rec["lines"]] if rec else []


def save_reply(run_dir, seq, page: int, keys: list[str], text: str, usage: dict,
               ids: list[str] | None = None, extra: dict | None = None) -> None:
    """Keep a model's raw answer (``runs/``, git-ignored), so a changed parser or drift
    check can be replayed over a run without paying for it again. ``keys``: the asked
    lines' regions, in the answer's row order; ``ids``: their line ids in the layout. (Raw
    answers saved before the region migration hold line ids in ``keys`` and no ``ids``.)
    ``extra``: more fields for the record, e.g. what the request was."""
    run_dir.mkdir(parents=True, exist_ok=True)
    rec = {"page": page, "keys": keys, **({"layout": layout.LAYOUT_ID, "ids": ids} if ids else {}),
           "usage": usage, "text": text,
           "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **(extra or {})}
    (run_dir / f"p{page}-{next(seq):05d}.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _accepted_before(text: str, keys: list[str], preds: dict[str, dict[str, str]]) -> dict[str, str]:
    """The lines the guard before ``patterns`` and ``align_rows`` (until 2026-12-03) took from
    an answer: rows by number (the last of a repeated number), kept unless missing, echoed or
    ``drifted``."""
    got = dict(_numbered_rows(text))
    return {k: t for n, k in enumerate(keys, 1)
            if (t := got.get(n, "")) and "‖" not in t and not re.match(r"^[AB]:", t)
            and not drifted(t, k, preds)}


def replay(runs_dir) -> tuple[list[dict], dict]:
    """Replay today's guard (``parse_reasons``) over every saved raw answer under ``runs_dir``
    (``runs/correct/<engine>/<run>/*.json``) whose engine has a predictions file in the
    ceiling set. Returns the lines it would reject, ``[{engine, id, region, reason, kept,
    readings, reply}]``, one per (engine, line), and counts, among them the lines of every
    answer each guard rejects (``old guard rejects``, ``new guard rejects``) and those only
    the old one rejects (``rejected by the old guard only``: ``align_rows`` can place a row
    the numbering misplaced). Only lines the file holds as this
    answer's text, as the earlier guard accepted it, are listed: a line that fell back then
    holds the OCR and was never accepted. Answers saved before the migration name lines by
    id; they are read through the layout, and an answer naming a line the layout no longer
    has is counted and skipped. No model is called."""
    from pathlib import Path

    common.use_set(SET)
    preds = {e: common.load_predictions(e)["lines"] for e in ENGINES}
    cache: dict = {}
    rejected: dict[tuple[str, str], dict] = {}
    counts = Counter()
    for engine_dir in sorted(p for p in Path(runs_dir).iterdir() if p.is_dir()):
        file = common.load_predictions(engine_dir.name)
        if not file:
            counts["engines without a predictions file"] += 1
            continue
        lines = file["lines"]
        for f in sorted(engine_dir.glob("*/*.json")):
            rec = json.loads(f.read_text(encoding="utf-8"))
            regions = [layout.region_of(k, cache=cache) for k in rec["keys"]]
            if None in regions:
                counts["answers naming a line no longer in the layout"] += 1
                continue
            counts["answers"] += 1
            before = _accepted_before(rec["text"], regions, preds)
            _, reasons = parse_reasons(rec["text"], regions, preds, keep_answer=True)
            old_rejects = set(regions) - set(before)
            counts["old guard rejects"] += len(old_rejects)
            counts["new guard rejects"] += len(reasons)
            counts["rejected by the old guard only"] += len(old_rejects - set(reasons))
            for r, t in before.items():
                if lines.get(r) != t:
                    continue  # this answer's text isn't what the file kept for the line
                counts["accepted lines replayed"] += 1
                if r in reasons and (engine_dir.name, r) not in rejected:
                    rejected[(engine_dir.name, r)] = {
                        "engine": engine_dir.name, "id": layout.id_of(r, cache=cache), "region": r,
                        "reason": reasons[r], "kept": t,
                        "readings": [preds[e].get(r, "") for e in ENGINES],
                        "reply": f.relative_to(runs_dir).as_posix()}
    return sorted(rejected.values(), key=lambda x: (x["engine"], x["region"])), dict(counts)


def drop_caps_refusal(drop_caps: dict | None, inputs: dict[str, dict], *, kept: bool,
                      uniform: bool) -> str | None:
    """Why a run can't go ahead, or None. ``drop_caps``: the run's ``drop_caps`` settings,
    None without ``--drop-caps``. Each input predictions file (``inputs``: engine -> file)
    must have read the drop-cap lines the same way (``settings["drop_caps"]`` equal to the
    run's, both absent included), or its readings and the line images sent beside them
    would come from different crops. And a ``--drop-caps`` run can't mix corrections made
    from the plain crop with its own: unless every kept correction was made with this run's
    settings (``uniform``), it needs ``--redo``. The file doesn't say which settings made
    each line, so a listed line can't be picked out and re-asked alone; ``--redo`` sets the
    old corrections aside (``stale``), never deletes them."""
    off = [e for e, f in inputs.items() if f.get("settings", {}).get("drop_caps") != drop_caps]
    if off and drop_caps is None:
        return (f"{', '.join(off)} read the drop-cap lines from their scaled crop "
                "(settings.drop_caps): correct with --drop-caps, or rerun the engines without it")
    if off:
        return (f"--drop-caps: {', '.join(off)} didn't read the drop-cap lines from this scaled "
                "crop (settings.drop_caps): run the engines with --drop-caps first")
    if drop_caps is not None and kept and not uniform:
        return ("--drop-caps: the file holds corrections made with other settings (some from "
                "the plain crop of drop-cap lines); pass --redo to correct every line afresh")
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", choices=list(MODELS))
    ap.add_argument("--replay", nargs="?", const=str(common.REPO_ROOT / "runs" / "correct"),
                    metavar="RUNS_DIR",
                    help="call no model: replay the drift guard over the raw answers saved under "
                         "RUNS_DIR (default runs/correct) and list each accepted line it would "
                         "now reject")
    ap.add_argument("--all", action="store_true", help="every sampled page, not only pages with typed lines")
    ap.add_argument("--set", default=SET, choices=(SET, common.BOOK),
                    help=f"line set: {SET} (default) or {common.BOOK} (the book-wide run; every "
                         "page unless --pages)")
    ap.add_argument("--pages", help=f"with --set {common.BOOK}: 'all' (the default) or "
                                    "comma-separated pages")
    ap.add_argument("--prompt", choices=list(PROMPTS), default="v2",
                    help="v2: Phase 5 rules; v3: + this book's common errors with examples; "
                         "v4: v3 + images of the lines where the engines disagree; "
                         "v5: v4 with each image showing the neighbouring lines; "
                         "v4-all: v3 + images of every line; "
                         "image-only: line images and layout, no engine readings")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--no-reask", action="store_true",
                    help="don't re-ask misaligned lines one at a time after the page's retry "
                         "(the page retry itself still runs only for misaligned answers)")
    ap.add_argument("--image-res", choices=list(IMAGE_RES),
                    help="Gemini only: the line images' resolution (default: the model's, high); "
                         "a run with it set is its own engine, corr-<model>-<prompt>-<res>res")
    ap.add_argument("--batch", action="store_true",
                    help="Gemini only: send each page's first request in batch jobs (half "
                         "price, answers within a day); retries and re-asks go the standard way")
    ap.add_argument("--batch-resume", metavar="RUN_DIR",
                    help="wait for the batch jobs a stopped --batch run made (RUN_DIR/jobs.json) "
                         "instead of making new ones")
    common.add_drop_caps_arg(ap)
    a = ap.parse_args()
    if a.replay:
        rejected, counts = replay(a.replay)
        for x in rejected:
            print(f"{x['engine']}  {x['id'] or x['region']}  {x['reason']}\n"
                  f"    kept:     {x['kept']}\n    readings: {' ‖ '.join(x['readings'])}\n"
                  f"    answer:   {x['reply']}")
        print(f"{len(rejected)} accepted lines would be rejected; {counts}")
        return
    if not a.model:
        ap.error("--model is required (or --replay)")
    _load_env()
    provider, model = MODELS[a.model]
    if provider != "gemini" and (a.image_res or a.batch or a.batch_resume):
        ap.error("--image-res, --batch and --batch-resume are for Gemini models only")
    call = functools.partial(call_gemini, image_res=a.image_res) if provider == "gemini" else CALL[provider]
    context = 0 if a.no_reask else REASK_CONTEXT
    common.use_set(a.set)
    preds = {e: common.load_predictions(e)["lines"] for e in ENGINES}
    pages = select_pages(a.set, a.pages, a.all)

    system = PROMPTS[a.prompt]
    engine = (f"corr-{a.model}" + ("" if a.prompt == "v2" else f"-{a.prompt}")
              + (f"-{a.image_res}res" if a.image_res else ""))
    try:
        common.hold(common.PREDICTIONS_DIR / f"{engine}.json")  # one writer per file
    except common.Busy as e:
        raise SystemExit(str(e))
    settings = {"model": model, "provider": provider, "prompt_version": a.prompt,
                "prompt": system, "inputs": list(ENGINES), "reask_context": context,
                "call": CALL_SETTINGS[provider]}
    if a.image_res:  # only when set, so earlier runs' settings still match theirs
        settings["image_res"] = a.image_res
    scaled: dict = {}
    if a.drop_caps:
        settings["drop_caps"] = common.drop_caps_settings()
    old = common.load_predictions(engine)
    out = dict(old.get("lines", {})) if not a.redo else {}
    no_reading = dict(old.get("no_reading", {})) if not a.redo else {}
    fallback = dict(old.get("fallback", {})) if not a.redo else {}
    # Corrections kept from earlier runs were made with these settings only if the old file
    # says all its lines were and its settings are these; otherwise claim nothing.
    uniform = not out or (bool(old.get("uniform_settings")) and old.get("settings") == settings)
    refuse = drop_caps_refusal(settings.get("drop_caps"),
                               {e: common.load_predictions(e) for e in ENGINES},
                               kept=bool(out or no_reading or fallback), uniform=uniform)
    if refuse:
        raise SystemExit(refuse)
    if a.drop_caps:
        if WITH_IMAGES.get(a.prompt, ("",))[0] == "line":
            scaled = common.drop_cap_crops({line["region"] for p in pages for line in layout_lines(p)})
    missing = {p: missing_lines([line["key"] for line in layout_lines(p)], out, no_reading, fallback)
               for p in pages}
    todo = [p for p in pages if missing[p]]
    print(f"{engine}: {len(todo)} pages to correct, {sum(len(missing[p]) for p in todo)} lines "
          f"({len(pages) - len(todo)} pages done)")
    keep_answer = a.prompt in NO_READINGS
    run_dir = (Path(a.batch_resume) if a.batch_resume else
               common.REPO_ROOT / "runs" / "correct" / engine
               / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    seq = itertools.count(1)  # next() on a count is atomic: the workers share it
    # page -> fallbacks: {key: reason} of the lines that fell back after the page's attempts
    # ("before") and after the re-ask ("after"; the same when nothing was re-asked). A page
    # handled twice (Ctrl-C) counts once. Tokens are counted per call (``meter``), so a
    # page that fails still counts what it was billed.
    per_page: dict[int, dict] = {}
    meter = Meter()
    failed: list[int] = []

    def request(page: int, page_lines: list[dict]) -> tuple[str, Images]:
        """The prompt and images of one request for these lines (a page, or a re-ask
        window), formatted as a page."""
        images = (page_images(page, page_lines, preds, *WITH_IMAGES[a.prompt], scaled=scaled)
                  if a.prompt in WITH_IMAGES else [])
        prompt = (layout_prompt(page_lines) if a.prompt in NO_READINGS
                  else page_prompt([line["key"] for line in page_lines], preds))
        return prompt, images

    # page -> (text, usage) of its first request, answered in a batch job (already metered)
    first: dict[int, tuple[str, dict]] = {}
    if (a.batch or a.batch_resume) and todo:
        first = batch_first_asks(model, todo, lambda p: request(p, layout_lines(p)), system,
                                 a.image_res, run_dir, bool(a.batch_resume), engine, meter)

    def ask(page: int, page_lines: list[dict], whole: bool = False):
        """One request for these lines; ``whole``: the page's first, answered by its batch
        job when there is one."""
        if whole and page in first:
            text, u = first.pop(page)
        else:
            prompt, images = request(page, page_lines)
            text, u = with_retries(lambda: meter.call(lambda: call(model, prompt, system, images)))
        save_reply(run_dir, seq, page, [line["key"] for line in page_lines], text, u,
                   ids=[line["id"] for line in page_lines])
        return text, u

    def do_page(page: int):
        lines_ = layout_lines(page)
        by_key = {line["key"]: line for line in lines_}
        keys = list(by_key)
        whole = iter([True])  # the page's first ask only; a retry goes the standard way
        corrected, page_reasons, _ = correct_page(lambda: ask(page, lines_, next(whole, False)), keys, preds,
                                                  label=f"p{page}", keep_answer=keep_answer)
        reasons = page_reasons
        bad = misaligned(page_reasons)
        if bad and context:
            corrected, still, _ = reask(lambda window: ask(page, [by_key[k] for k in window]),
                                         keys, preds, corrected, bad, context=context,
                                         label=f"p{page}", keep_answer=keep_answer)
            reasons = {k: r for k, r in page_reasons.items() if r not in MISALIGNED} | still
        page_no_reading = {}
        if keep_answer:
            corrected, page_no_reading = split_no_reading(corrected, reasons)
        return page, corrected, page_no_reading, {"before": page_reasons, "after": reasons}

    start = time.time()
    finished = 0

    def handle(page_asked: int, fut) -> None:
        nonlocal finished
        finished += 1
        try:
            page, corrected, page_no_reading, fallbacks = fut.result()
        except Exception as e:  # noqa: BLE001
            print(f"  p{page_asked} failed: {type(e).__name__}: {str(e)[:160]}", flush=True)
            failed.append(page_asked)
            return
        merge_page(corrected, page_no_reading, fallbacks["after"], out, no_reading, fallback,
                   keep_answer)
        # Only the lines this run asked for are written (new ones, and retried fallbacks): a
        # line the file already settled that falls back in the resent page isn't recorded,
        # so it isn't logged either.
        asked = set(missing[page])
        before = {k: r for k, r in fallbacks["before"].items() if k in asked}
        after = {k: r for k, r in fallbacks["after"].items() if k in asked}
        review = sorted(k for k in after if needs_review(fallback.get(k) or no_reading[k]))
        per_page[page] = {"before": before, "after": after, "review": review}
        print(f"  p{page}: {len(asked)} lines asked, {len(after)} fallback"
              + (f" ({len(before)} before the re-ask)" if before != after else "")
              + (f", needs review: {', '.join(layout.id_of(k) or k for k in review)}" if review else "")
              + f" ({finished}/{len(todo)}, {(time.time() - start) / finished:.0f} s/page)", flush=True)
        common._write(engine, settings, out, uniform=uniform, no_reading=no_reading,
                      fallback=fallback)

    interrupted = True
    try:
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            # Ctrl-C: pages not sent yet are cancelled; the ones in flight are still saved
            interrupted = common.drain(pool, do_page, todo, handle)
    finally:  # every page is saved as it arrives; log what was billed even on a 2nd Ctrl-C
        _log_usage(engine, per_page, interrupted, meter, failed, set_name=a.set)
    if interrupted:
        raise SystemExit(130)


def batch_first_asks(model: str, pages: list[int], build, system: str, image_res: str | None,
                     run_dir, resume: bool, label: str, meter: Meter) -> dict[int, tuple[str, dict]]:
    """Each page's first request answered in Gemini batch jobs (``gemini_batch``):
    ``{page: (text, usage)}``, every answer metered as it is collected, billed refusals
    included. ``build(page) -> (prompt, images)``. ``resume``: wait for the jobs recorded in
    ``run_dir`` (a run stopped while waiting) instead of making new ones; pages they don't
    hold are asked the standard way, like pages whose answer failed or was refused."""
    from google import genai

    from . import gemini_batch

    client = genai.Client()
    if resume:
        jobs = gemini_batch.load_jobs(run_dir)
    else:
        requests = []
        for p in pages:
            prompt, images = build(p)
            requests.append((p, *gemini_request(prompt, system, images, image_res)))
        jobs = gemini_batch.submit(client, model, requests, run_dir, label)
    done = gemini_batch.wait(client, jobs)
    got, missing, billed = gemini_batch.answers(jobs, done, lambda r: gemini_answer(r, model))
    for u in [u for _, u in got.values()] + billed:
        meter.add(u)
    if missing:
        print(f"  {len(missing)} pages without a batch answer, asked the standard way: "
              + "; ".join(f"p{p}: {why[:80]}" for p, why in sorted(missing.items())[:5]), flush=True)
    return got


def book_pages() -> list[int]:
    """Every page of the layout with lines, but the Paschal table (``ceiling.export``'s)."""
    return [p for p in layout.pages() if p not in EXCLUDED_PAGES and layout_lines(p)]


def select_pages(set_name: str, pages: str | None, every_sampled: bool) -> list[int]:
    """The pages to correct. The ``book`` set: ``pages`` (``all``, the default, or
    ``520,522``; ``every_sampled`` is refused). The ceiling set: its sample's pages with
    typed lines (all its pages with ``every_sampled``); ``pages`` is refused there."""
    if pages is not None and set_name != common.BOOK:
        raise SystemExit(f"--pages is for --set {common.BOOK} only")
    if every_sampled and set_name == common.BOOK:
        raise SystemExit(f"--all is for the ceiling sample; --set {common.BOOK} corrects every "
                         "page of the book unless --pages names some")
    if set_name == common.BOOK:
        pages = pages or "all"
        book = book_pages()
        if pages == "all":
            return book
        want = {int(x) for x in pages.split(",")}
        if want - set(book):
            raise SystemExit(f"not pages of the book: {sorted(want - set(book))}")
        return sorted(want)
    sample = tr.load_sample(SET)
    return sorted({p["page"] for p in sample["picks"]
                   if every_sampled or reference(p["id"]) is not None})


def _log_usage(engine: str, per_page: dict[int, dict], interrupted: bool, meter: Meter,
               failed: list[int] = (), set_name: str = SET) -> None:
    """Append the run's entry to ``reports/phase11_correction_usage.json``: tokens of every
    call (``meter``: failed pages' too; ``out`` includes Gemini's ``thoughts``: an entry
    with a ``thoughts`` field counts them, an older one left them out), ``pages`` saved
    (``consensus.run_cost`` divides by them), ``pages_failed``, the lines this run asked for
    that fell back (``needs_review``: those left to a person, ``needs_review()``), and the
    line ``set`` (an entry without one is the ceiling set's; ``consensus`` counts only those)."""
    # Which lines fell back is logged by key: a fallback is saved as the OCR reading, and the
    # predictions file can't tell it from a correction that kept that reading.
    final = {k: r for f in per_page.values() for k, r in f["after"].items()}
    usage = {**meter.tokens,
             "calls": meter.calls,
             "unmetered_calls": meter.unmetered_calls,
             "fallback_lines": len(final),
             "fallback_lines_before_reask": sum(len(f["before"]) for f in per_page.values()),
             "fallback_keys": dict(sorted(final.items())),   # key -> reason
             "needs_review": sorted(k for f in per_page.values() for k in f.get("review", [])),
             "pages": len(per_page),
             "pages_failed": len(set(failed) - set(per_page)),
             "served_by": sorted(meter.served_by)}
    if any(meter.batch.values()):  # billed at the batch price: ``in``/``out`` include them
        usage["batch_in"], usage["batch_out"] = meter.batch["in"], meter.batch["out"]
    log = common.REPO_ROOT / "reports" / "phase11_correction_usage.json"
    log.parent.mkdir(exist_ok=True)  # a book's own root may have no reports/ yet
    entry = {"engine": engine, "set": set_name,
             "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **usage}
    # Runs of different arms finish independently: wait for any other run's read-append-write,
    # so neither entry is lost (the predictions files' lock fails fast instead of waiting).
    fd = os.open(log.with_name(f".{log.name}.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        runs = json.loads(log.read_text()) if log.exists() else []
        log.write_text(json.dumps(runs + [entry], indent=1) + "\n")
    finally:
        os.close(fd)  # releases the lock
    print(f"{'interrupted' if interrupted else 'done'}: {usage}")


if __name__ == "__main__":
    main()
