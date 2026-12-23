"""Phase 9 review UI: fix the paddle-filled baseline, then verify the result.

Run from the repo root (needs the repo venv for shapely):

    uv run python -m dev.line_review.app        # http://127.0.0.1:8092

Every edit is saved as an op (``materialize.py``); the server re-materializes on each
save and the page shows the result. See docs/phase_9_line_segmentation_review.md.

``/transcribe`` is the Phase 10 workflow: type the text of verified lines
(docs/phase_10_ocr_test_set.md); ``?set=practice`` types the practice answer keys
(docs/phase_12_hosted_labeler.md, "Practice pages"). ``/pick`` picks one of two
readings of a line. Both store transcriptions by region (docs/backlog/region_keyed_data.md):
a line is served by its id, with the region the layout gives it, and a save names that
region, so a line reshaped since it was shown is refused instead of saved onto its new
shape.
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

from . import crops, duplicates, layout, lines, overlap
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
    region: str  # the line's region when it was shown (GET /api/lines/{id})


class RecheckRequest(BaseModel):
    text: str
    region: str


log = logging.getLogger(__name__)

CONTRIBUTOR = "maintainer"  # set by --contributor; stored as ``by`` on each transcription
SETS = (tr.TESTSET, "ceiling", tr.PRACTICE)  # line sets the transcription page can serve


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


def _verified_pages(under_review: bool = False) -> list[dict]:
    """Verified-lines records for pages whose review is currently ``verified``;
    ``under_review``: also those back under review, whose last verified file is still the
    layout (a pick on one isn't missing)."""
    out = []
    for page, status in storage.page_statuses().items():
        path = storage.verified_path(page)
        if not path.exists() or (status != "verified" and not under_review):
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


def _region(line_id: str, shown: str) -> str:
    """The region to save ``line_id``'s transcription under: ``shown``, the region the page
    was served, if the layout still gives the line that region; else 409 (reload)."""
    now = layout.region_of(line_id)
    if now != shown:
        raise HTTPException(status_code=409, detail=(
            f"{line_id} changed shape since it was shown: reload the page" if now
            else f"{line_id} is no longer a line of layout {layout.LAYOUT_ID}"))
    return shown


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
    practice = task == tr.PRACTICE
    sample = tr.practice_sample() if practice else tr.load_sample(task)
    testset = task == tr.TESTSET
    # Every page with a verified file: a pick on a page back under review isn't missing.
    pool = tr.candidates(_verified_pages(under_review=True)) if testset else []
    available = tr.candidates(_verified_pages()) if testset else []  # what top-up draws from
    recheck = set(tr.recheck_ids(sample)) if testset else set()
    picks, cache = [], {}  # cache: each transcription page file is read once
    # Serve in rank order, not pick order: picks are appended stratum by stratum, so pick
    # order would serve every body line before the first display or drop-cap line. The
    # practice keys are whole pages, served in reading order.
    ordered = sample["picks"] if practice else sorted(
        sample["picks"], key=lambda p: tr.rank(sample["seed"], p["id"]))
    for p in ordered:
        rec = tr.effective_line(p["id"], task, cache)
        picks.append({**p, "status": rec["status"] if rec else "pending",
                      "recheck": p["id"] in recheck,
                      "rechecked": bool(rec and "recheck" in rec)})
    # A pick reshaped on re-verification is served by id, on its new shape: once typed
    # again there it is no longer missing (its first text stays on the old region).
    pending = {p["id"] for p in picks if p["status"] == "pending"}
    missing = [i for i in tr.missing_picks(sample, pool) if i in pending] if testset else []
    if typed_pages:
        keep = {p["page"] for p in picks if p["status"] != "pending"}
        picks = [p for p in picks if p["page"] in keep]
    if only is not None:
        picks = [p for p in picks if p["id"] in only]
    population = sample.get("population", {})
    strata = {name: {"quota": q, "picked": sum(p["stratum"] == name for p in picks),
                     "done": sum(p["stratum"] == name and p["status"] != "pending" for p in picks),
                     "pool": sum(c["stratum"] == name for c in available) if testset else population.get(name, 0)}
              for name, q in sample["quotas"].items()}
    return {"set": task, "picks": picks, "strata": strata,
            "missing": missing,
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
    try:
        return _transcribe_state(_set(set), typed_pages=pages == "typed", only=only)
    except ValueError as e:  # a practice page missing from the layout
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/api/transcribe/sample")
def top_up_sample() -> dict:
    """Top up the Phase 10 test set (the ceiling sample is made by dev/ocr_eval/ceiling.py)."""
    pool = tr.candidates(_verified_pages())
    with tr.locked():
        try:
            sample = tr.top_up(tr.load_sample(), pool)
        except ValueError as e:  # a stratum the quotas don't name (another book's volumes)
            raise HTTPException(status_code=409, detail=str(e))
        tr.save_sample(sample)
    return _transcribe_state(tr.TESTSET)


@app.get("/api/lines/{line_id}")
def get_line(line_id: str, set: str = tr.TESTSET) -> dict:  # noqa: A002
    line, _ = _line(line_id)
    return {"id": line_id, "region": layout.region_of(line_id), "page": lines.page_of(line_id),
            "bbox": line["bbox"], "initial": line.get("initial"),
            "transcription": tr.effective_line(line_id, _set(set))}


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
    _line(line_id)
    task = _set(set)
    if task == tr.PRACTICE and layout.page_of(line_id) not in tr.PRACTICE_PAGES:
        raise HTTPException(status_code=400, detail=(
            f"{line_id} is not on a practice page {tr.PRACTICE_PAGES}"))
    try:
        return tr.save_line(_region(line_id, req.region), text=req.text, status=req.status,
                            task=task, by=CONTRIBUTOR)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/transcribe/lines/{line_id}/recheck")
def put_recheck(line_id: str, req: RecheckRequest) -> dict:
    _line(line_id)
    try:
        return tr.save_recheck(_region(line_id, req.region), text=req.text, by=CONTRIBUTOR)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --- the pick task: a line image and two readings; the person picks one or types it ---
# tr.pick_list_path(task) (lines.jsonl, in the private repo) lists {region, page,
# reading_1, reading_2} in the order to serve (the readings already shuffled; which model
# wrote which is kept apart).
# Answers go to the task's own page files under the region, never to the ceiling sample;
# a region the layout no longer has (the line was reshaped) is shown but can't be answered.
# A pick task is any task with a pick list (tr.pick_tasks()).


class PickRequest(BaseModel):
    choice: str  # "1", "2" or "typed"
    text: str = ""


def _pick_task(task: str) -> str:
    known = tr.pick_tasks()  # checked against the listing, so no path is built from ``task``
    if task not in known:
        raise HTTPException(status_code=400,
                            detail=f"unknown pick task {task!r}; expected one of {known}")
    return task


def _pick_lines(task: str) -> list[dict]:
    path = tr.pick_list_path(task)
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
        rec = tr.load_line(l["region"], task, cache)
        out.append({"region": l["region"], "id": layout.id_of(l["region"], cache=cache.setdefault("layout", {})),
                    "reading_1": l["reading_1"], "reading_2": l["reading_2"],
                    "choice": rec.get("choice") if rec else None, "text": rec["text"] if rec else None})
    return {"task": task, "lines": out}


@app.put("/api/pick/p{page}/{geom}")
def put_pick(page: int, geom: str, req: PickRequest, task: str = "gpt-check") -> dict:
    task = _pick_task(task)
    region = f"p{page}/{geom}"
    entry = next((l for l in _pick_lines(task) if l["region"] == region), None)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{region} is not in {task}")
    if req.choice in ("1", "2"):
        text = entry[f"reading_{req.choice}"]
    elif req.choice == "typed" and req.text.strip():
        text = req.text.strip()
    else:
        raise HTTPException(status_code=400, detail="choice must be 1, 2, or typed with text")
    try:
        return tr.save_line(region, text=text, status="done", task=task, by=CONTRIBUTOR,
                            fields={"choice": req.choice})
    except ValueError as e:  # the line was reshaped since the list was made
        raise HTTPException(status_code=409, detail=str(e))


def _region_line(page: int, geom: str) -> dict:
    """A region of the store as a line (``boundary``, ``bbox``), retired or not; 404 if
    the store has none by that id."""
    boundary = layout.regions(page).get(f"p{page}/{geom}")
    if boundary is None:
        raise HTTPException(status_code=404, detail=f"No region p{page}/{geom}")
    xs, ys = [x for x, _ in boundary], [y for _, y in boundary]
    return {"boundary": boundary, "bbox": [min(xs), min(ys), max(xs), max(ys)]}


@app.get("/api/regions/p{page}/{geom}/crop.png")
def get_region_crop(page: int, geom: str) -> Response:
    """The crop of exactly the region (its readings were made on this shape)."""
    line = _region_line(page, geom)
    return _png(crops.line_crop(Image.open(storage.render_path(page)).convert("L"), line))


@app.get("/api/regions/p{page}/{geom}/context.png")
def get_region_context(page: int, geom: str) -> Response:
    line = _region_line(page, geom)
    return _png(crops.context_crop(Image.open(storage.render_path(page)), line, lines.page_lines(page)))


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
