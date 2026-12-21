"""Gemini's Batch API for the corrector's first ask of each page (``correct.py --batch``).

A batch job is billed at half the standard price and answers within a day (usually
minutes). Each page's first request goes in a job, built exactly as ``correct.call_gemini``
would send it; whatever follows (the retry of a misaligned answer, the re-ask windows)
goes the standard way, since it depends on that answer.

Requests go inline, in jobs of at most ``MAX_JOB_BYTES`` of images each (the API takes
up to 20 MB inline). The jobs' names are kept in ``jobs.json`` in the run's directory as
soon as they are made, so a run stopped while it waits (Ctrl-C) is picked up by
``--batch-resume RUN_DIR`` instead of paying for the pages again. Answers come back in
the order asked; a page whose answer is missing or failed is asked the standard way.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

MAX_JOB_BYTES = 15_000_000  # images per job: under the API's 20 MB inline limit
POLL_S = 30
DONE = {"JOB_STATE_SUCCEEDED", "JOB_STATE_FAILED", "JOB_STATE_CANCELLED",
        "JOB_STATE_EXPIRED", "JOB_STATE_PARTIALLY_SUCCEEDED"}

# page -> (contents, config): one page's request, as correct.gemini_request builds it
Request = tuple[int, list, object]


def chunks(requests: list[Request], size: Callable[[Request], int],
           limit: int = MAX_JOB_BYTES) -> list[list[Request]]:
    """The requests in order, cut into jobs of at most ``limit`` bytes (``size``); a
    request larger than the limit goes in a job of its own."""
    out: list[list[Request]] = []
    total = 0
    for r in requests:
        n = size(r)
        if out and total + n <= limit:
            out[-1].append(r)
            total += n
        else:
            out.append([r])
            total = n
    return out


def request_bytes(r: Request) -> int:
    """The image bytes a request carries (its text is small beside them)."""
    _, contents, _ = r
    return sum(len(p.inline_data.data) for p in contents
               if getattr(p, "inline_data", None) is not None)


def submit(client, model: str, requests: list[Request], run_dir: Path, label: str) -> list[dict]:
    """Make the jobs and record them in ``run_dir/jobs.json`` (``[{name, pages}]``), each
    as soon as it is made: a job made is billed whether or not this run waits for it."""
    from google.genai import types

    run_dir.mkdir(parents=True, exist_ok=True)
    jobs: list[dict] = []
    for n, chunk in enumerate(chunks(requests, request_bytes), 1):
        job = client.batches.create(
            model=model,
            src=[types.InlinedRequest(contents=contents, config=config,
                                      metadata={"page": str(page)})
                 for page, contents, config in chunk],
            config=types.CreateBatchJobConfig(display_name=f"{label}-{n}"))
        jobs.append({"name": job.name, "pages": [page for page, _, _ in chunk]})
        (run_dir / "jobs.json").write_text(json.dumps(jobs, indent=1) + "\n")
        print(f"  batch job {n}: {len(chunk)} pages ({job.name})", flush=True)
    return jobs


def wait(client, jobs: list[dict], poll_s: float = POLL_S, sleep=time.sleep) -> dict[str, object]:
    """Poll until every job is done; ``{name: job}``."""
    done: dict[str, object] = {}
    start = time.time()
    while len(done) < len(jobs):
        for j in jobs:
            if j["name"] not in done:
                job = client.batches.get(name=j["name"])
                if job.state.name in DONE:
                    done[j["name"]] = job
                    print(f"  {j['name']}: {job.state.name} "
                          f"({(time.time() - start) / 60:.0f} min)", flush=True)
        if len(done) < len(jobs):
            sleep(poll_s)
    return done


def answers(jobs: list[dict], done: dict[str, object], usage: Callable[[object], tuple[str, dict]]
            ) -> tuple[dict[int, tuple[str, dict]], dict[int, str], list[dict]]:
    """From the finished jobs: ``{page: (text, usage)}``, ``{page: why it has no answer}``
    and the usage of the answers that were billed but refused. ``usage(response) -> (text,
    usage)`` is the standard call's reading of a response, so a batch answer is checked the
    same way: when it raises (``correct.Declined``: another model answered), the page has no
    answer and is asked the standard way. Every usage is marked ``batch``."""
    got: dict[int, tuple[str, dict]] = {}
    missing: dict[int, str] = {}
    billed: list[dict] = []
    for j in jobs:
        job = done[j["name"]]
        responses = (job.dest.inlined_responses or []) if job.dest else []
        for i, page in enumerate(j["pages"]):
            r = responses[i] if i < len(responses) else None
            if r is None:
                missing[page] = job.state.name
            elif r.error is not None or r.response is None:
                missing[page] = f"error: {r.error}"
            else:
                try:
                    text, u = usage(r.response)
                except Exception as e:  # noqa: BLE001 - Declined, or an unreadable answer
                    missing[page] = f"{type(e).__name__}: {e}"
                    if getattr(e, "usage", None):
                        billed.append({**e.usage, "batch": True})
                    continue
                got[page] = (text, {**u, "batch": True})
    return got, missing, billed


def load_jobs(run_dir: Path) -> list[dict]:
    path = run_dir / "jobs.json"
    if not path.exists():
        raise SystemExit(f"no batch jobs recorded in {run_dir}")
    return json.loads(path.read_text())
