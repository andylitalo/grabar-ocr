"""Phase 9 review UI: fix the paddle-filled baseline, then verify the result.

Run from the repo root (needs the repo venv for shapely):

    uv run python -m dev.line_review.app        # http://127.0.0.1:8092

Every edit is saved as an op (``materialize.py``); the server re-materializes on each
save and the page shows the result. See docs/phase_9_line_segmentation_review.md.

``/transcribe`` is the Phase 10 workflow: type the text of verified lines
(docs/phase_10_ocr_test_set.md).
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

from . import crops, duplicates, lines, overlap
from . import materialize as mz
from . import storage
from . import transcribe as tr

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Phase 9 line review")


@app.middleware("http")
async def no_stale_ui(request, call_next):
    """Make the browser recheck the UI files, so a plain reload picks up changes."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


class OpsRequest(BaseModel):
    ops: list[dict]
    section_titles: list[dict] = []
    revision: int | None = None  # the review revision these ops were built on


class StatusRequest(BaseModel):
    status: str
    revision: int | None = None


class SectionHeadsRequest(BaseModel):
    section_heads: list[str]  # line ids
    revision: int | None = None


class TranscriptionRequest(BaseModel):
    text: str
    status: str = "done"


class RecheckRequest(BaseModel):
    text: str


log = logging.getLogger(__name__)

CONTRIBUTOR = "maintainer"  # set by --contributor; stored as ``by`` on each transcription
SETS = (tr.TESTSET, "ceiling")  # line sets the transcription page can serve


def _foreign_ink(page: int, review: dict, lines: list[dict], order: dict[str, int]) -> list[dict]:
    """Lines whose crop shows another line's letters (overlap.py): a warning to look at.
    ``line``/``other`` are reading-order numbers to show; ``line_key``/``other_key`` name
    the lines, which an edit can renumber. A warning never stops the page loading or a
    save returning: if it fails, the page shows no flags and the error is logged."""
    if not lines:
        return []
    try:
        flags = overlap.page_flags(page, review, lines)
    except Exception:
        log.exception("p%d: foreign-ink flags not computed", page)
        return []
    return [{**f, "line": order[f["line"]], "other": order[f["other"]],
             "line_key": f["line"], "other_key": f["other"]} for f in flags]


def _payload(page: int, review: dict) -> dict:
    seg = storage.load_baseline(page)
    error, page_number = None, None
    try:
        page_el = storage.materialized_page(page, review["ops"],
                                            review.get("section_titles", []))
        page_number = page_el["page_number"]
        lines = page_el["lines"]
    except mz.OpError as e:  # only if the baseline changed under saved ops
        lines, error = [], str(e)
    baseline = {l["id"]: l for l in seg["lines"]}
    deleted = {op["line"] for op in review["ops"] if op.get("op") == "delete"}
    ids = review.get("ids", {})
    order = {l["key"]: n for n, l in enumerate(lines, start=1)}
    return {
        "page": page,
        "width": seg["width"],
        "height": seg["height"],
        "status": review["status"],
        "revision": review.get("revision", 0),
        "ops": review["ops"],
        "section_titles": review.get("section_titles", []),
        "section_heads": review.get("section_heads", []),
        "vol_one": page in storage.VOL_I_PAGES,
        "page_number": page_number,
        "expected_page_number": storage.expected_page_number(page),
        "lines": [
            {"key": l["key"], "order": n, "id": ids.get(l["key"]), "boundary": l["boundary"],
             "bbox": l["bbox"], "source": l["source"], "initial": l.get("initial"),
             "edited": l["key"] not in baseline or l["boundary"] != baseline[l["key"]]["boundary"]}
            for n, l in enumerate(lines, start=1)
        ],
        # copies an op kept alive (dedupe leaves a pair alone once an op names it)
        "duplicates": [[order[k], order[d]] for k, d in duplicates.outline_pairs(lines)],
        "ghosts": [{"key": k, "boundary": baseline[k]["boundary"], "bbox": baseline[k]["bbox"]}
                   for k in sorted(deleted) if k in baseline],
        "baseline_changed": storage.baseline_changed(review),
        "blank_marker": storage.blank_marker(page),
        "error": error,
        "foreign_ink": _foreign_ink(page, review, lines, order),
        "used_add_keys": sorted(storage.used_add_keys(review)),
    }


def _page_or_404(page: int) -> None:
    if not storage.baseline_path(page).exists():
        raise HTTPException(status_code=404, detail=f"No baseline for page {page}")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/pages")
def get_pages() -> dict:
    # flagged: lines whose crop shows another line's letters, for the pages computed so
    # far (overlap.warm fills the rest in the background).
    return {"statuses": {str(p): s for p, s in storage.page_statuses().items()},
            "flagged": {str(p): n for p, n in overlap.flagged_counts().items()}}


@app.get("/api/pages/{page}/image.png")
def get_image(page: int) -> FileResponse:
    path = storage.render_path(page)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No render for page {page}")
    return FileResponse(path, media_type="image/png")


@app.get("/api/pages/{page}")
def get_page(page: int) -> dict:
    _page_or_404(page)
    return _payload(page, storage.load_review(page))


@app.put("/api/pages/{page}/ops")
def put_ops(page: int, req: OpsRequest) -> dict:
    _page_or_404(page)
    try:
        review, _ = storage.save_ops(page, req.ops, req.section_titles, req.revision)
    except mz.OpError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except storage.StateError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return _payload(page, review)


@app.post("/api/pages/{page}/status")
def post_status(page: int, req: StatusRequest) -> dict:
    _page_or_404(page)
    try:
        review = storage.set_status(page, req.status, req.revision)
    except (storage.StateError, mz.OpError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    return _payload(page, review)


@app.put("/api/pages/{page}/section_heads")
def put_section_heads(page: int, req: SectionHeadsRequest) -> dict:
    """Vol I season headings: a page annotation, saved on verified pages (not an op)."""
    _page_or_404(page)
    try:
        review = storage.set_section_heads(page, req.section_heads, req.revision)
    except mz.OpError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except storage.StateError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return _payload(page, review)


# --- Phase 10: transcription ------------------------------------------------------


_verified_cache: dict = {}  # path -> ((mtime_ns, size), record): re-read only on change


def _verified_pages() -> list[dict]:
    """Verified-lines records for pages whose review is currently ``verified``."""
    out = []
    for page, status in storage.page_statuses().items():
        path = storage.verified_path(page)
        if status != "verified" or not path.exists():
            continue
        st = path.stat()
        stamp = (st.st_mtime_ns, st.st_size)
        hit = _verified_cache.get(path)
        if hit is None or hit[0] != stamp:
            hit = (stamp, json.loads(path.read_text(encoding="utf-8")))
            _verified_cache[path] = hit
        out.append(hit[1])
    return out


def _line(key: str) -> tuple[dict, list[dict]]:
    """(the line, its page's lines), verified id or baseline key; 404 if absent."""
    try:
        return lines.find(key)
    except (KeyError, FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail=f"No line {key}")


def _set(name: str) -> str:
    if name not in SETS:
        raise HTTPException(status_code=400, detail=f"unknown set {name!r}; expected one of {SETS}")
    return name


def _png(img: Image.Image) -> Response:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png")


def _transcribe_state(task: str, typed_pages: bool = False, only: set[str] | None = None) -> dict:
    """``typed_pages``: serve only picks on pages where some pick is already typed.
    ``only``: serve only these pick ids."""
    sample = tr.load_sample(task)
    testset = task == tr.TESTSET
    pool = tr.candidates(_verified_pages()) if testset else []
    recheck = set(tr.recheck_ids(sample)) if testset else set()
    picks, cache = [], {}  # cache: each transcription page file is read once
    # Serve in rank order, not pick order: picks are appended stratum by stratum, so pick
    # order would serve every body line before the first display or drop-cap line.
    for p in sorted(sample["picks"], key=lambda p: tr.rank(sample["seed"], p["id"])):
        rec = tr.effective_line(p["id"], task, cache)
        picks.append({**p, "status": rec["status"] if rec else "pending",
                      "recheck": p["id"] in recheck,
                      "rechecked": bool(rec and "recheck" in rec)})
    if typed_pages:
        keep = {p["page"] for p in picks if p["status"] != "pending"}
        picks = [p for p in picks if p["page"] in keep]
    if only is not None:
        picks = [p for p in picks if p["id"] in only]
    population = sample.get("population", {})
    strata = {name: {"quota": q, "picked": sum(p["stratum"] == name for p in picks),
                     "done": sum(p["stratum"] == name and p["status"] != "pending" for p in picks),
                     "pool": sum(c["stratum"] == name for c in pool) if testset else population.get(name, 0)}
              for name, q in sample["quotas"].items()}
    return {"set": task, "picks": picks, "strata": strata,
            "missing": tr.missing_picks(sample, pool) if testset else [],
            "per_page": sample.get("per_page"), "contributor": CONTRIBUTOR}


@app.get("/transcribe")
def transcribe_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "transcribe.html")


@app.get("/api/transcribe/state")
def transcribe_state(set: str = tr.TESTSET, pages: str | None = None,  # noqa: A002 (query parameter name)
                     ids: str | None = None) -> dict:
    if pages not in (None, "typed"):
        raise HTTPException(status_code=400, detail=f"unknown pages filter {pages!r}; expected 'typed'")
    only = {i for i in ids.split(",") if i} if ids else None  # `set` is the parameter here
    return _transcribe_state(_set(set), typed_pages=pages == "typed", only=only)


@app.post("/api/transcribe/sample")
def top_up_sample() -> dict:
    """Top up the Phase 10 test set (the ceiling sample is made by dev/ocr_eval/ceiling.py)."""
    tr.save_sample(tr.top_up(tr.load_sample(), tr.candidates(_verified_pages())))
    return _transcribe_state(tr.TESTSET)


@app.get("/api/lines/{line_id}")
def get_line(line_id: str, set: str = tr.TESTSET) -> dict:  # noqa: A002
    line, _ = _line(line_id)
    return {"id": line_id, "page": lines.page_of(line_id), "bbox": line["bbox"],
            "initial": line.get("initial"), "transcription": tr.effective_line(line_id, _set(set))}


@app.get("/api/lines/{line_id}/crop.png")
def get_line_crop(line_id: str) -> Response:
    line, _ = _line(line_id)
    page = Image.open(storage.render_path(lines.page_of(line_id))).convert("L")
    return _png(crops.line_crop(page, line))


@app.get("/api/lines/{line_id}/context.png")
def get_line_context(line_id: str) -> Response:
    line, page_lines = _line(line_id)
    page = Image.open(storage.render_path(lines.page_of(line_id)))
    return _png(crops.context_crop(page, line, page_lines))


@app.put("/api/transcribe/lines/{line_id}")
def put_transcription(line_id: str, req: TranscriptionRequest, set: str = tr.TESTSET) -> dict:  # noqa: A002
    line, _ = _line(line_id)
    try:
        return tr.save_line(line_id, text=req.text, status=req.status, task=_set(set), by=CONTRIBUTOR,
                            geometry=tr.geometry(line))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/transcribe/lines/{line_id}/recheck")
def put_recheck(line_id: str, req: RecheckRequest) -> dict:
    try:
        return tr.save_recheck(line_id, text=req.text, by=CONTRIBUTOR)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --- the pick task: a line image and two readings; the person picks one or types it ---
# tr.TRANSCRIPTIONS_DIR/<task>/lines.jsonl (in the private repo) lists {key, page, reading_1, reading_2} in the
# order to serve (the readings already shuffled; which model wrote which is kept apart).
# Answers go to the task's own page files, never to the ceiling sample.
PICK_TASKS = ("gpt-check",)


class PickRequest(BaseModel):
    choice: str  # "1", "2" or "typed"
    text: str = ""


def _pick_task(task: str) -> str:
    if task not in PICK_TASKS:
        raise HTTPException(status_code=400, detail=f"unknown pick task {task!r}; expected one of {PICK_TASKS}")
    return task


def _pick_lines(task: str) -> list[dict]:
    path = tr.transcriptions_dir() / task / "lines.jsonl"
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


@app.get("/pick")
def pick_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "pick.html")


@app.get("/api/pick/state")
def pick_state(task: str = "gpt-check") -> dict:
    task = _pick_task(task)
    cache: dict = {}
    out = []
    for l in _pick_lines(task):
        rec = tr.load_line(l["key"], task, cache)
        out.append({"key": l["key"], "reading_1": l["reading_1"], "reading_2": l["reading_2"],
                    "choice": rec.get("choice") if rec else None, "text": rec["text"] if rec else None})
    return {"task": task, "lines": out}


@app.put("/api/pick/{key}")
def put_pick(key: str, req: PickRequest, task: str = "gpt-check") -> dict:
    task = _pick_task(task)
    entry = next((l for l in _pick_lines(task) if l["key"] == key), None)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{key} is not in {task}")
    if req.choice in ("1", "2"):
        text = entry[f"reading_{req.choice}"]
    elif req.choice == "typed" and req.text.strip():
        text = req.text.strip()
    else:
        raise HTTPException(status_code=400, detail="choice must be 1, 2, or typed with text")
    line, _ = _line(key)
    tr.save_line(key, text=text, status="done", task=task, by=CONTRIBUTOR, geometry=tr.geometry(line))
    records = tr.load_page(tr.page_of(key), task)  # add the choice to the stored record
    records[key]["choice"] = req.choice
    tr._write_page(tr.page_of(key), task, records)
    return records[key]


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def main() -> None:
    global CONTRIBUTOR
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8092)
    ap.add_argument("--contributor", default="maintainer",
                    help="name stored as `by` on each transcription")
    args = ap.parse_args()
    CONTRIBUTOR = args.contributor
    threading.Thread(target=overlap.warm, daemon=True, name="overlap-warm").start()
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
