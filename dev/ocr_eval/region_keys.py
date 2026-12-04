"""One-time move of the OCR data from line ids to regions
(docs/backlog/region_keyed_data.md, "Migration", steps 1 to 4).

    uv run python -m dev.ocr_eval.region_keys inventory   # step 1: every reading, before
    uv run python -m dev.ocr_eval.region_keys regions     # step 2b: the region store
    uv run python -m dev.ocr_eval.region_keys convert     # step 3: rename only, offline
    uv run python -m dev.ocr_eval.region_keys check       # step 4: score, readings, regions

The layout is ``review-2026`` (``data/verified_lines/``, ``dev/line_review/layout.py``);
run ``dev.line_review.rewrite_verified`` first so every line carries its ``region``.

``regions`` fills the region store (``data/regions/``, ``layout.add_regions``): every
line of the layout, and the shape every transcription was typed on. A transcription
stores only ``geometry``, the hash of its shape rounded to whole pixels
(``transcribe.geometry``), so its exact boundary is found among the shapes the page has
had (the layout, the paddle-filled baseline and every committed version of its verified
file) as the one whose rounded hash is that ``geometry``. It refuses, writing nothing, if
a transcription's shape is found nowhere or twice.

What ``convert`` writes (every value unchanged; only keys move, and the files are written
one record per line, AGENTS.md "Data storage"):

- **predictions** (every ``data/ocr_predictions/**/*.json``, whatever engine or corrector):
  ``lines`` and ``no_reading`` keyed by region. ``stale`` keeps its old keys (a stale
  reading has no shape: it is history) and every field of every entry, and
  ``stale_settings`` stays as it is.
- **transcriptions** (``tr.TRANSCRIPTIONS_DIR/<task>/page_<N>.json``, in the private repo): keyed by the region
  of the shape each was typed on (its ``geometry``, looked up in the region store), which
  the key now holds, so ``geometry`` is dropped; the line id becomes ``typed_as``. Stale
  records (``stale/``) get ``region`` and ``typed_as`` the same way and stay a list.
- **sample picks** and **selected** (picks a rule chose, ``ceiling.random_picks``):
  ``{"region": …, "id": …, …}``. ``dropped`` keeps its ids: those lines were removed.
- **pick lists** (``tr.TRANSCRIPTIONS_DIR/<task>/lines.jsonl``, the ``/pick`` page): ``key``
  -> ``region``, the line's region in the layout.
- **confidence records** (``<set>/confidence/*.jsonl``): ``key`` -> ``region``, only for
  records whose text matches the predictions file (``confidence.mismatches``); the rest
  are dropped (deterministic, local engines: re-read them for free).

``convert`` refuses to write anything if a key maps to no region, or two keys map to one
region with different values. A file already converted is left as it is, so a second run
changes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from dev.line_review import jsonfmt, layout
from dev.line_review import transcribe as tr

from . import common

PREDICTIONS_ROOT = common.REPO_ROOT / "data" / "ocr_predictions"
TRANSCRIPTIONS_ROOT = tr.TRANSCRIPTIONS_DIR
INVENTORY = common.REPO_ROOT / "runs" / "region_keys" / "inventory.jsonl"
REFERENCE = common.REPO_ROOT / "reports" / "phase11_ceiling.md"


class Refused(RuntimeError):
    """The conversion would lose or mix up data; nothing was written."""


# --- format ----------------------------------------------------------------------


_one = jsonfmt.one
dumps = jsonfmt.dumps


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _is_region(key: str) -> bool:
    return "/" in key


# --- files -----------------------------------------------------------------------


def prediction_files(root: Path = PREDICTIONS_ROOT) -> list[Path]:
    """Every predictions file, in every set (the confidence ``*.jsonl`` aren't ``*.json``)."""
    return sorted(p for p in root.rglob("*.json") if not p.name.startswith("."))


def confidence_files(root: Path = PREDICTIONS_ROOT) -> list[Path]:
    return sorted(root.rglob("confidence/*.jsonl"))


def _tasks(root: Path) -> list[Path]:
    return sorted(d for d in root.iterdir() if d.is_dir())


# --- step 1: inventory -----------------------------------------------------------


def inventory(pred_root: Path = PREDICTIONS_ROOT, out: Path = INVENTORY) -> int:
    """Every reading of every predictions file, from ``lines`` and ``stale``, one per row:
    ``{file, section, key, i, entry}`` (``entry``: the text, or the whole stale entry)."""
    rows = []
    for path in prediction_files(pred_root):
        rec, rel = _read(path), str(path.relative_to(pred_root))
        if any(_is_region(k) for section in LIVE for k in rec.get(section, {})):
            raise Refused(f"{rel} is already region-keyed: take the inventory before converting")
        rows += [{"file": rel, "section": section, "key": k, "i": 0, "entry": t}
                 for section in LIVE for k, t in rec.get(section, {}).items()]
        rows += [{"file": rel, "section": "stale", "key": k, "i": i, "entry": e}
                 for k, es in rec.get("stale", {}).items() for i, e in enumerate(es)]
    out.parent.mkdir(parents=True, exist_ok=True)
    _write(out, "".join(_one(r) + "\n" for r in rows))
    return len(rows)


# --- step 2b: the region store ----------------------------------------------------


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=common.REPO_ROOT, capture_output=True, text=True,
                          check=True).stdout


def page_shapes(page: int) -> list[list]:
    """Every boundary the page's lines have had: the paddle-filled baseline's and every
    committed version of its verified file on this branch's history (``--full-history``:
    no merge hides a side branch's versions)."""
    from dev.line_review import materialize as mz
    from dev.line_review import storage

    shapes = [l["boundary"] for l in mz.baseline_lines(storage.load_baseline(page))]
    rel = f"data/verified_lines/page_{page}.json"
    for sha in _git("log", "--full-history", "--format=%H", "HEAD", "--", rel).split():
        try:
            shapes += [l["boundary"] for l in json.loads(_git("show", f"{sha}:{rel}"))["lines"]]
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError):
            continue  # the file deleted in that commit, or an older format
    return shapes


def _typed_shapes(tr_root: Path) -> dict[int, set[str]]:
    """page -> the ``geometry`` of every id-keyed transcription, live and stale."""
    want: dict[int, set[str]] = {}
    for task in _tasks(tr_root):
        for path in sorted(task.glob("page_*.json")):
            for key, r in _read(path).items():
                if not _is_region(key) and r.get("geometry"):
                    want.setdefault(layout_page(key), set()).add(r["geometry"])
        for path in sorted((task / "stale").glob("page_*.json")):
            for e in _read(path):
                if "region" not in e and e.get("record", {}).get("geometry"):
                    want.setdefault(layout_page(e["id"]), set()).add(e["record"]["geometry"])
    return want


def build_regions(tr_root: Path = TRANSCRIPTIONS_ROOT, layout_dir: Path = layout.LAYOUT_DIR,
                  regions_dir: Path | None = None,
                  shapes: Callable[[int], list[list]] = page_shapes) -> dict[str, int]:
    """Store every line of the layout, and the shape every transcription was typed on.
    Everything is found first; nothing is written on a refusal."""
    records = {p: layout.page_record(p, layout_dir) for p in layout.pages(layout_dir)}
    adds: dict[int, list[list]] = {p: [l["boundary"] for l in rec["lines"]] for p, rec in records.items()}
    problems, found = [], 0
    for page, geos in sorted(_typed_shapes(tr_root).items()):
        if page not in records:
            problems.append(f"page {page}: transcribed, but not in layout {layout.LAYOUT_ID}")
            continue
        known: dict[str, dict[str, list]] = {}
        for b in [*adds[page], *layout.regions(page, regions_dir).values(), *shapes(page)]:
            known.setdefault(tr.geometry({"boundary": b}), {}).setdefault(layout.geometry(b), b)
        for g in sorted(geos):
            match = known.get(g, {})
            if len(match) != 1:
                problems.append(f"page {page}: typed on {g}, "
                                + ("a shape found nowhere" if not match else f"{len(match)} shapes round to it"))
                continue
            b = next(iter(match.values()))
            if all(layout.geometry(b) != layout.geometry(a) for a in adds[page]):
                adds[page].append(b)
                found += 1
    if problems:
        raise Refused("; ".join(problems))
    added = sum(layout.add_regions(p, records[p]["render"], bs, regions_dir) for p, bs in adds.items())
    return {"pages": len(adds), "regions added": added, "typed-on shapes found outside the layout": found}


# --- step 3: convert -------------------------------------------------------------


def _region_of(key: str, regions: dict[str, str], where: str) -> str:
    if _is_region(key):
        return key
    if key not in regions:
        raise Refused(f"{where}: {key} is no line of layout {layout.LAYOUT_ID}")
    return regions[key]


def _put(out: dict, region: str, value, key: str, where: str) -> None:
    if region in out and out[region] != value:
        raise Refused(f"{where}: {key} and another key both map to {region} with different values")
    out[region] = value


# Sections keyed by line, renamed to regions (``stale`` keeps its old keys: it is history).
LIVE = ("lines", "no_reading")


def convert_predictions(rec: dict, regions: dict[str, str], where: str) -> dict:
    out = {}
    for section in LIVE:
        out[section] = {}
        for k, v in rec.get(section, {}).items():
            _put(out[section], _region_of(k, regions, where), v, k, f"{where} {section}")
    return {k: (dict(sorted(out[k].items())) if k in LIVE else v) for k, v in rec.items()}


def typed_on(page: int, regions_dir: Path | None = None) -> dict[str, str | None]:
    """A transcription's ``geometry`` -> the stored region with that rounded shape, on one
    page (None if two stored regions round to it: which was typed on can't be told)."""
    out: dict[str, str | None] = {}
    for r, b in layout.regions(page, regions_dir).items():
        g = tr.geometry({"boundary": b})
        out[g] = None if g in out else r
    return out


def _typed_region(key: str, geo: str | None, index: Callable[[int], dict], where: str,
                  what: str = "") -> str:
    """The region a transcription of ``key`` with ``geometry`` ``geo`` was typed on."""
    if not geo:
        raise Refused(f"{where}: {what}{key} has no geometry, so no region")
    found = index(layout_page(key)).get(geo, "")
    if not found:
        raise Refused(f"{where}: {what}{key}'s shape ({geo}) is "
                      + ("two stored regions" if found is None else "not in the region store: run `regions`"))
    return found


def convert_transcriptions(records: dict, index: Callable[[int], dict], where: str) -> dict:
    out: dict[str, dict] = {}
    for key, r in records.items():
        if _is_region(key):
            _put(out, key, r, key, where)
            continue
        new = {f: v for f, v in r.items() if f != "geometry"} | {"typed_as": key}
        _put(out, _typed_region(key, r.get("geometry"), index, where), new, key, where)
    return dict(sorted(out.items()))


def convert_stale_transcriptions(entries: list[dict], index: Callable[[int], dict],
                                 where: str) -> list[dict]:
    out = []
    for e in entries:
        if "region" in e:
            out.append(e)
            continue
        region = _typed_region(e["id"], e.get("record", {}).get("geometry"), index, where, "stale ")
        rest = {f: v for f, v in e.items() if f not in ("id", "record")}
        rec = {f: v for f, v in e["record"].items() if f != "geometry"}
        out.append({"region": region, "typed_as": e["id"], **rest, "record": rec})
    return out


# Sample sections that list live lines (``dropped`` lists removed ones: it keeps its ids).
SAMPLE_LINES = ("picks", "selected")


def convert_sample(smp: dict, regions: dict[str, str], where: str) -> dict:
    return {k: ([p if "region" in p else {"region": _region_of(p["id"], regions, f"{where} {k}"), **p}
                 for p in v] if k in SAMPLE_LINES else v)
            for k, v in smp.items()}


def _key_to_region(row: dict, region: str) -> dict:
    """``row`` with ``key`` replaced by ``region``, in the same place."""
    return {("region" if f == "key" else f): (region if f == "key" else v) for f, v in row.items()}


def convert_pick_list(rows: list[dict], regions: dict[str, str], where: str) -> list[dict]:
    """A pick task's lines (``{key, page, reading_1, reading_2, …}``): ``key`` -> ``region``."""
    out, seen = [], set()
    for r in rows:
        new = r if "region" in r else _key_to_region(r, _region_of(r["key"], regions, where))
        if new["region"] in seen:
            raise Refused(f"{where}: two lines map to {new['region']}")
        seen.add(new["region"])
        out.append(new)
    return out


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]


def convert_confidence(rows: list[dict], lines: dict[str, str], regions: dict[str, str],
                       where: str) -> tuple[list[dict], int]:
    """(header + converted records, number dropped). ``lines``: the predictions file's
    ``lines`` after conversion (keyed by region), so a record is matched the same way
    whether or not its predictions file was converted first."""
    if not rows:
        return rows, 0
    out, dropped = [rows[0]], 0
    for r in rows[1:]:
        if "region" in r:
            out.append(r)
            continue
        region = regions.get(r["key"])  # None: no line of the layout, an old crop's
        if region not in lines or common.reading(lines[region]) != common.reading(r["text"]):
            dropped += 1
            continue
        out.append({("region" if f == "key" else f): (region if f == "key" else v)
                    for f, v in r.items()})
    return out, dropped


def layout_page(key: str) -> int:
    """``p457.023`` or a baseline key ``p520~line_013`` -> its page."""
    return int(key[1:].split("~")[0].split(".")[0])


def convert(pred_root: Path = PREDICTIONS_ROOT, tr_root: Path = TRANSCRIPTIONS_ROOT,
            layout_dir: Path = layout.LAYOUT_DIR, regions_dir: Path | None = None) -> dict[str, int]:
    """Convert everything in memory, then write it all; nothing is written on a refusal."""
    regions = layout.regions_by_id(layout_dir)
    indexes: dict[int, dict] = {}

    def index(page: int) -> dict:
        if page not in indexes:
            indexes[page] = typed_on(page, regions_dir)
        return indexes[page]

    if len(set(regions.values())) != len(regions):
        raise Refused(f"layout {layout.LAYOUT_ID} has two lines with one region")
    writes: dict[Path, str] = {}
    stats = {"predictions files": 0, "transcriptions": 0, "stale transcriptions": 0,
             "picks": 0, "selected": 0, "pick-list lines": 0, "confidence kept": 0, "confidence dropped": 0}
    for path in prediction_files(pred_root):  # no runner may write one while it is renamed
        common.hold(path)
    converted: dict[Path, dict] = {}
    for path in prediction_files(pred_root):
        new = convert_predictions(_read(path), regions, str(path.relative_to(pred_root)))
        converted[path] = new
        writes[path] = dumps(new, expand=jsonfmt.PREDICTIONS)
        stats["predictions files"] += 1
    for path in confidence_files(pred_root):
        rows = _read_jsonl(path)
        preds = converted.get(path.parent.parent / f"{path.stem}.json", {})
        out, dropped = convert_confidence(rows, preds.get("lines", {}), regions,
                                          str(path.relative_to(pred_root)))
        writes[path] = jsonfmt.jsonl(out)
        stats["confidence kept"] += len(out) - 1 if out else 0
        stats["confidence dropped"] += dropped
    for task in _tasks(tr_root):
        for path in sorted(task.glob("page_*.json")):
            new = convert_transcriptions(_read(path), index, str(path.relative_to(tr_root)))
            writes[path] = dumps(new)
            stats["transcriptions"] += len(new)
        for path in sorted((task / "stale").glob("page_*.json")):
            new = convert_stale_transcriptions(_read(path), index, str(path.relative_to(tr_root)))
            writes[path] = dumps(new)
            stats["stale transcriptions"] += len(new)
        if (task / "sample.json").exists():
            new = convert_sample(_read(task / "sample.json"), regions, f"{task.name}/sample.json")
            writes[task / "sample.json"] = dumps(new, expand=jsonfmt.SAMPLE)
            stats["picks"] += len(new["picks"])
            stats["selected"] += len(new.get("selected", []))
        if (task / tr.PICK_LIST).exists():
            new = convert_pick_list(_read_jsonl(task / tr.PICK_LIST), regions,
                                    f"{task.name}/{tr.PICK_LIST}")
            writes[task / tr.PICK_LIST] = jsonfmt.jsonl(new)
            stats["pick-list lines"] += len(new)
    for path, text in writes.items():
        if path.read_text(encoding="utf-8") != text:
            _write(path, text)
    return stats


# --- step 4: check ---------------------------------------------------------------


def by_id(lines: dict, ids: list[tuple[str, str]]) -> dict:
    """A region-keyed section (``lines``, ``no_reading``) read through the layout:
    {line id: value}."""
    return {i: lines[r] for i, r in ids if r in lines}


def check_score(pred_root: Path = PREDICTIONS_ROOT, tr_root: Path = TRANSCRIPTIONS_ROOT,
                layout_dir: Path = layout.LAYOUT_DIR, reference: Path = REFERENCE) -> list[str]:
    """Score the converted ceiling data through the layout with today's scorer
    (``ceiling.report``); the differences from the reference report (all but its
    ``Generated`` line), empty if none."""
    from . import ceiling

    ids = [(i, r) for p in layout.pages(layout_dir) for i, r in layout.lines(p, layout_dir)]
    set_dir = pred_root / ceiling.SET
    files = {p.stem: _read(p) for p in sorted(set_dir.glob("*.json"))}
    preds = {e: by_id(files[e]["lines"], ids) for e in ceiling.ENGINES}
    preds |= {name: by_id(rec["lines"], ids) for name, rec in files.items() if name not in preds}
    no_reading = {name: by_id(rec.get("no_reading", {}), ids) for name, rec in files.items()}

    def records(task: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for path in sorted((tr_root / task).glob("page_*.json")):
            out |= _read(path)
        return out

    own, testset = records(ceiling.SET), records("testset")
    region = dict(ids)

    def reference_text(line_id: str) -> str | None:  # tr.effective_line, by region
        r = region.get(line_id)
        rec = own.get(r) or testset.get(r)
        return rec["text"] if rec and rec["status"] == "done" else None

    smp = _read(tr_root / ceiling.SET / "sample.json")
    out, _ = ceiling.report(preds, smp, reference_text, no_reading)
    want = reference.read_text(encoding="utf-8").splitlines()
    got = out
    diffs = [f"line {n + 1}:\n  reference: {a}\n  now:       {b}"
             for n, (a, b) in enumerate(zip(want, got))
             if a != b and not a.startswith("Generated ")]
    if len(want) != len(got):
        diffs.append(f"{len(want)} lines in the reference, {len(got)} now")
    return diffs


def check_readings(pred_root: Path = PREDICTIONS_ROOT, inv: Path = INVENTORY,
                   layout_dir: Path = layout.LAYOUT_DIR) -> list[str]:
    """Every reading of the inventory, still present after the conversion, live or in
    ``stale``, with the same text (stale entries: every field), and no reading added."""
    regions = layout.regions_by_id(layout_dir)
    files: dict[str, dict] = {}
    problems, seen = [], {}
    for line in inv.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        f = row["file"]
        if f not in files:
            path = pred_root / f
            if not path.exists():
                problems.append(f"{f}: file gone")
                files[f] = {}
                continue
            files[f] = _read(path)
        rec = files[f]
        seen[f, row["section"]] = seen.get((f, row["section"]), 0) + 1
        if row["section"] in LIVE:
            got = rec.get(row["section"], {}).get(regions.get(row["key"], ""))
            if got != row["entry"]:
                where = "" if row["section"] == "lines" else f"{row['section']} "
                problems.append(f"{f}: {where}{row['key']} was {row['entry']!r}, now {got!r}")
        else:
            entries = rec.get("stale", {}).get(row["key"], [])
            got = entries[row["i"]] if row["i"] < len(entries) else None
            if got != row["entry"]:
                problems.append(f"{f}: stale {row['key']}[{row['i']}] was {row['entry']}, now {got}")
    for f, rec in files.items():
        for section in (*LIVE, "stale"):
            now = sum(len(v) if section == "stale" else 1 for v in rec.get(section, {}).values())
            if now != seen.get((f, section), 0):
                problems.append(f"{f}: {seen.get((f, section), 0)} {section} readings before, {now} now")
    for path in prediction_files(pred_root):
        if str(path.relative_to(pred_root)) not in files:
            problems.append(f"{path.relative_to(pred_root)}: not in the inventory (new file?)")
    return problems


def referenced_regions(pred_root: Path = PREDICTIONS_ROOT, tr_root: Path = TRANSCRIPTIONS_ROOT,
                       layout_dir: Path = layout.LAYOUT_DIR) -> dict[str, str]:
    """Every region the layout or the converted data names -> where it was found."""
    refs: dict[str, str] = {}
    for p in layout.pages(layout_dir):
        refs |= {r: f"layout page {p}" for _, r in layout.lines(p, layout_dir)}
    for path in prediction_files(pred_root):
        rec, rel = _read(path), str(path.relative_to(pred_root))
        refs |= {k: rel for section in LIVE for k in rec.get(section, {}) if _is_region(k)}
    for path in confidence_files(pred_root):
        rows = _read_jsonl(path)
        refs |= {r["region"]: str(path.relative_to(pred_root)) for r in rows[1:] if "region" in r}
    for task in _tasks(tr_root):
        for path in sorted(task.glob("page_*.json")):
            refs |= {k: str(path.relative_to(tr_root)) for k in _read(path) if _is_region(k)}
        for path in sorted((task / "stale").glob("page_*.json")):
            refs |= {e["region"]: str(path.relative_to(tr_root)) for e in _read(path) if "region" in e}
        if (task / "sample.json").exists():
            smp = _read(task / "sample.json")
            refs |= {p["region"]: f"{task.name}/sample.json {k}"
                     for k in SAMPLE_LINES for p in smp.get(k, []) if "region" in p}
        if (task / tr.PICK_LIST).exists():
            refs |= {r["region"]: f"{task.name}/{tr.PICK_LIST}"
                     for r in _read_jsonl(task / tr.PICK_LIST) if "region" in r}
    return refs


def check_regions(pred_root: Path = PREDICTIONS_ROOT, tr_root: Path = TRANSCRIPTIONS_ROOT,
                  layout_dir: Path = layout.LAYOUT_DIR, regions_dir: Path | None = None) -> list[str]:
    """Every region named anywhere is in the region store, under its own boundary's id."""
    problems, stores = [], {}
    for r, where in sorted(referenced_regions(pred_root, tr_root, layout_dir).items()):
        page = int(r[1:].split("/")[0])
        if page not in stores:
            stores[page] = layout.regions(page, regions_dir)
        b = stores[page].get(r)
        if b is None:
            problems.append(f"{where}: {r} is not in the region store")
        elif layout.region_id(page, b) != r:
            problems.append(f"{r}: the stored boundary hashes to {layout.region_id(page, b)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["inventory", "regions", "convert", "check"])
    a = ap.parse_args(argv)
    if a.step != "inventory":
        tr.transcriptions_dir()  # refuse early when the private checkout is missing
    try:
        if a.step == "inventory":
            n = inventory()
            print(f"{n} readings in {len(prediction_files())} predictions files -> "
                  f"{INVENTORY.relative_to(common.REPO_ROOT)}")
        elif a.step == "regions":
            for k, v in build_regions().items():
                print(f"{k}: {v}")
        elif a.step == "convert":
            for k, v in convert().items():
                print(f"{k}: {v}")
        else:
            score, readings, stored = check_score(), check_readings(), check_regions()
            print(f"score through the layout: {'matches ' + str(REFERENCE.relative_to(common.REPO_ROOT)) if not score else 'DIFFERS'}")
            print("\n".join(score[:40]))
            print(f"readings: {'all present, same text' if not readings else f'{len(readings)} problems'}")
            print("\n".join(readings[:40]))
            print(f"regions: {'every one in the store' if not stored else f'{len(stored)} problems'}")
            print("\n".join(stored[:40]))
            return 1 if score or readings or stored else 0
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
