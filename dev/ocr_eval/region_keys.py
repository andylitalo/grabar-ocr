"""One-time move of the OCR data from line ids to regions
(docs/backlog/region_keyed_data.md, "Migration", steps 1, 3 and 4).

    uv run python -m dev.ocr_eval.region_keys inventory   # step 1: every reading, before
    uv run python -m dev.ocr_eval.region_keys convert     # step 3: rename only, offline
    uv run python -m dev.ocr_eval.region_keys check       # step 4: score + readings

The layout is ``review-2026`` (``data/verified_lines/``, ``dev/line_review/layout.py``);
run ``dev.line_review.rewrite_verified`` first so every line carries its ``region``.

What ``convert`` writes (every value unchanged; only keys move, and the files are written
one record per line, AGENTS.md "Data storage"):

- **predictions** (every ``data/ocr_predictions/**/*.json``, whatever engine or corrector):
  ``lines`` keyed by region. ``stale`` keeps its old keys (a stale reading has no shape:
  it is history) and every field of every entry, and ``stale_settings`` stays as it is.
- **transcriptions** (``data/transcriptions/<task>/page_<N>.json``): keyed by each
  record's own ``geometry`` (the shape it was typed on), which the key now holds; the
  line id becomes ``typed_as``. Stale records (``stale/``) get ``region`` and
  ``typed_as`` the same way and stay a list.
- **sample picks**: ``{"region": …, "id": …, …}``.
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
import sys
from pathlib import Path

from dev.line_review import layout

from . import common

PREDICTIONS_ROOT = common.REPO_ROOT / "data" / "ocr_predictions"
TRANSCRIPTIONS_ROOT = common.REPO_ROOT / "data" / "transcriptions"
INVENTORY = common.REPO_ROOT / "runs" / "region_keys" / "inventory.jsonl"
REFERENCE = common.REPO_ROOT / "reports" / "phase11_ceiling.md"


class Refused(RuntimeError):
    """The conversion would lose or mix up data; nothing was written."""


# --- format ----------------------------------------------------------------------


def _one(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def dumps(obj: dict | list, expand: tuple[str, ...] = ()) -> str:
    """JSON with one record per line: a list as one item per line; a dict as one field per
    line, and the fields named in ``expand`` (a dict or list) as one entry per line."""
    if isinstance(obj, list):
        return "[\n" + ",\n".join(f" {_one(x)}" for x in obj) + "\n]\n" if obj else "[]\n"
    if not obj:
        return "{}\n"
    parts = []
    for k, v in obj.items():
        if k in expand and isinstance(v, dict) and v:
            body = ",\n".join(f"  {_one(kk)}: {_one(vv)}" for kk, vv in v.items())
            parts.append(f"{_one(k)}: {{\n{body}\n }}")
        elif k in expand and isinstance(v, list) and v:
            body = ",\n".join(f"  {_one(x)}" for x in v)
            parts.append(f"{_one(k)}: [\n{body}\n ]")
        else:
            parts.append(f"{_one(k)}: {_one(v)}")
    return "{\n " + ",\n ".join(parts) + "\n}\n"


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
        if any(_is_region(k) for k in rec.get("lines", {})):
            raise Refused(f"{rel} is already region-keyed: take the inventory before converting")
        rows += [{"file": rel, "section": "lines", "key": k, "i": 0, "entry": t}
                 for k, t in rec.get("lines", {}).items()]
        rows += [{"file": rel, "section": "stale", "key": k, "i": i, "entry": e}
                 for k, es in rec.get("stale", {}).items() for i, e in enumerate(es)]
    out.parent.mkdir(parents=True, exist_ok=True)
    _write(out, "".join(_one(r) + "\n" for r in rows))
    return len(rows)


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


def convert_predictions(rec: dict, regions: dict[str, str], where: str) -> dict:
    lines: dict[str, str] = {}
    for k, t in rec.get("lines", {}).items():
        _put(lines, _region_of(k, regions, where), t, k, where)
    return {k: (dict(sorted(lines.items())) if k == "lines" else v) for k, v in rec.items()}


def convert_transcriptions(records: dict, where: str) -> dict:
    out: dict[str, dict] = {}
    for key, r in records.items():
        if _is_region(key):
            _put(out, key, r, key, where)
            continue
        if not r.get("geometry"):
            raise Refused(f"{where}: {key} has no geometry, so no region")
        new = {f: v for f, v in r.items() if f != "geometry"} | {"typed_as": key}
        _put(out, f"p{layout_page(key)}/{r['geometry']}", new, key, where)
    return dict(sorted(out.items()))


def convert_stale_transcriptions(entries: list[dict], where: str) -> list[dict]:
    out = []
    for e in entries:
        if "region" in e:
            out.append(e)
            continue
        geo = e.get("record", {}).get("geometry")
        if not geo:
            raise Refused(f"{where}: stale {e.get('id')} has no geometry, so no region")
        rest = {f: v for f, v in e.items() if f not in ("id", "record")}
        rec = {f: v for f, v in e["record"].items() if f != "geometry"}
        out.append({"region": f"p{layout_page(e['id'])}/{geo}", "typed_as": e["id"],
                    **rest, "record": rec})
    return out


def convert_sample(smp: dict, regions: dict[str, str], where: str) -> dict:
    picks = [p if "region" in p else {"region": _region_of(p["id"], regions, where), **p}
             for p in smp.get("picks", [])]
    return {**smp, "picks": picks}


def convert_confidence(rows: list[dict], lines: dict[str, str], regions: dict[str, str],
                       where: str) -> tuple[list[dict], int]:
    """(header + converted records, number dropped). ``lines``: the predictions file's
    ``lines`` before conversion (keyed by line id)."""
    if not rows:
        return rows, 0
    out, dropped = [rows[0]], 0
    for r in rows[1:]:
        if "region" in r:
            out.append(r)
            continue
        k = r["key"]
        if k not in lines or common.reading(lines[k]) != common.reading(r["text"]):
            dropped += 1
            continue
        out.append({("region" if f == "key" else f): (_region_of(k, regions, where) if f == "key" else v)
                    for f, v in r.items()})
    return out, dropped


def layout_page(key: str) -> int:
    """``p457.023`` or a baseline key ``p520~line_013`` -> its page."""
    return int(key[1:].split("~")[0].split(".")[0])


def convert(pred_root: Path = PREDICTIONS_ROOT, tr_root: Path = TRANSCRIPTIONS_ROOT,
            layout_dir: Path = layout.LAYOUT_DIR) -> dict[str, int]:
    """Convert everything in memory, then write it all; nothing is written on a refusal."""
    regions = layout.regions_by_id(layout_dir)
    if len(set(regions.values())) != len(regions):
        raise Refused(f"layout {layout.LAYOUT_ID} has two lines with one region")
    writes: dict[Path, str] = {}
    stats = {"predictions files": 0, "transcriptions": 0, "stale transcriptions": 0,
             "picks": 0, "confidence kept": 0, "confidence dropped": 0}
    for path in prediction_files(pred_root):  # no runner may write one while it is renamed
        common.hold(path)
    originals = {p: _read(p) for p in prediction_files(pred_root)}
    for path, rec in originals.items():
        new = convert_predictions(rec, regions, str(path.relative_to(pred_root)))
        writes[path] = dumps(new, expand=("lines", "stale", "stale_settings"))
        stats["predictions files"] += 1
    for path in confidence_files(pred_root):
        rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]
        preds = originals.get(path.parent.parent / f"{path.stem}.json", {})
        out, dropped = convert_confidence(rows, preds.get("lines", {}), regions,
                                          str(path.relative_to(pred_root)))
        writes[path] = "".join(_one(r) + "\n" for r in out)
        stats["confidence kept"] += len(out) - 1 if out else 0
        stats["confidence dropped"] += dropped
    for task in _tasks(tr_root):
        for path in sorted(task.glob("page_*.json")):
            new = convert_transcriptions(_read(path), str(path.relative_to(tr_root)))
            writes[path] = dumps(new)
            stats["transcriptions"] += len(new)
        for path in sorted((task / "stale").glob("page_*.json")):
            new = convert_stale_transcriptions(_read(path), str(path.relative_to(tr_root)))
            writes[path] = dumps(new)
            stats["stale transcriptions"] += len(new)
        if (task / "sample.json").exists():
            new = convert_sample(_read(task / "sample.json"), regions, f"{task.name}/sample.json")
            writes[task / "sample.json"] = dumps(new, expand=("picks",))
            stats["picks"] += len(new["picks"])
    for path, text in writes.items():
        if path.read_text(encoding="utf-8") != text:
            _write(path, text)
    return stats


# --- step 4: check ---------------------------------------------------------------


def by_id(lines: dict[str, str], ids: list[tuple[str, str]]) -> dict[str, str]:
    """A region-keyed ``lines`` read through the layout: {line id: text}."""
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
    out, _ = ceiling.report(preds, smp, reference_text)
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
        if row["section"] == "lines":
            got = rec.get("lines", {}).get(regions.get(row["key"], ""))
            if got != row["entry"]:
                problems.append(f"{f}: {row['key']} was {row['entry']!r}, now {got!r}")
        else:
            entries = rec.get("stale", {}).get(row["key"], [])
            got = entries[row["i"]] if row["i"] < len(entries) else None
            if got != row["entry"]:
                problems.append(f"{f}: stale {row['key']}[{row['i']}] was {row['entry']}, now {got}")
    for f, rec in files.items():
        for section in ("lines", "stale"):
            now = sum(len(v) if section == "stale" else 1 for v in rec.get(section, {}).values())
            if now != seen.get((f, section), 0):
                problems.append(f"{f}: {seen.get((f, section), 0)} {section} readings before, {now} now")
    for path in prediction_files(pred_root):
        if str(path.relative_to(pred_root)) not in files:
            problems.append(f"{path.relative_to(pred_root)}: not in the inventory (new file?)")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["inventory", "convert", "check"])
    a = ap.parse_args(argv)
    try:
        if a.step == "inventory":
            n = inventory()
            print(f"{n} readings in {len(prediction_files())} predictions files -> "
                  f"{INVENTORY.relative_to(common.REPO_ROOT)}")
        elif a.step == "convert":
            for k, v in convert().items():
                print(f"{k}: {v}")
        else:
            score, readings = check_score(), check_readings()
            print(f"score through the layout: {'matches ' + str(REFERENCE.relative_to(common.REPO_ROOT)) if not score else 'DIFFERS'}")
            print("\n".join(score[:40]))
            print(f"readings: {'all present, same text' if not readings else f'{len(readings)} problems'}")
            print("\n".join(readings[:40]))
            return 1 if score or readings else 0
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
