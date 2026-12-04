"""Gemini 4 argon on the typed drop capitals: a reader, and a confirmer of the engines (2026-12-03).

Phase 11, "Drop-cap work before the book-wide run", step 3. See GEMINI.md next to this file.

    uv run python experiments/drop_caps/gemini_capitals.py crops      # the capital crops; needs the renders
    uv run python experiments/drop_caps/gemini_capitals.py estimate   # what ``read`` would cost, no calls
    uv run python experiments/drop_caps/gemini_capitals.py read       # paid: one call per capital
    uv run python experiments/drop_caps/gemini_capitals.py score      # the tables in GEMINI.md

The typed capitals are the lines of ``drop_cap_lines.jsonl`` with an ``initial`` (the letter
typed in review, ``data/verified_lines/``). Each one's crop is the line's crop
(``crops.line_crop``) cut to the list's ``cap_box``, PAD px around it; ``crops`` writes them
to ``runs/gemini_capitals/`` (git-ignored). ``read`` sends each crop alone to argon, with
``dev/ocr_eval/correct.py``'s model id and Gemini settings, and appends its answer to
``gemini_capitals.jsonl`` here (committed: the answers are paid and not deterministic).
A capital already answered is never sent again. ``score`` compares the answers with the
typed letters and with the engines' first letters (Tesseract on ``orig``, Paddle on
``scaled``: ``run.py``'s readings in ``runs/drop_caps/``, which exist for its 371 lines).
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
HERE = Path(__file__).resolve().parent
from dev.ocr_eval.common import DROP_CAPS as LIST  # noqa: E402  (the drop-cap list)
ANSWERS = HERE / "gemini_capitals.jsonl"
CROPS = REPO / "runs" / "gemini_capitals"
ENGINE_RUNS = REPO / "runs" / "drop_caps"
PAD = 6  # px of the line crop kept around the capital's box
MODEL = "gemini-4"  # correct.py's name for argon (served as `gemini-4-argon`)
WORKERS = 8

PROMPT = (
    "The image is cut from a line of a printed Classical Armenian (Grabar) liturgical book, "
    "set in Bolorgir type. It shows one large initial capital letter that opens the line, "
    "often decorated; the edge of the image may also hold part of a neighbouring letter or "
    "numeral. Which Armenian capital letter (Ա to Ֆ) is the large initial? Answer with that "
    "one letter and nothing else. If you cannot tell, answer ?"
)
CAPITALS = {chr(c) for c in range(0x531, 0x557)}  # Ա … Ֆ


def typed_lines() -> list[dict]:
    """The list's lines with a typed capital, in list order."""
    rows = [json.loads(s) for s in LIST.read_text(encoding="utf-8").splitlines()[1:]]
    return [r for r in rows if r["initial"]]


def letter(answer: str) -> str | None:
    """The capital in a model's answer, or None where it isn't one Armenian capital."""
    s = unicodedata.normalize("NFC", answer).strip().strip("`*\"'.։ ")
    return s if s in CAPITALS else None


def first_letter(reading: str) -> str | None:
    """An engine's capital: the first letter of its reading, as ``run.py score`` counts it."""
    from dev.ocr_eval.score import normalize

    s = normalize(reading, spaces=False)[:1]
    return s or None


# --- crops (repo venv) -------------------------------------------------------------


def cmd_crops() -> None:
    from PIL import Image

    from dev.line_review import crops, storage

    CROPS.mkdir(parents=True, exist_ok=True)
    by_page: dict[int, list[dict]] = {}
    for r in typed_lines():
        by_page.setdefault(int(r["id"][1:4]), []).append(r)
    for page, rows in sorted(by_page.items()):
        lines = {ln["id"]: ln for ln in json.loads(
            (REPO / f"data/verified_lines/page_{page}.json").read_text(encoding="utf-8"))["lines"]}
        render = Image.open(storage.render_path(page)).convert("L")
        for r in rows:
            img = crops.line_crop(render, lines[r["id"]])
            x1, y1, x2, y2 = r["cap_box"]
            img.crop((max(0, x1 - PAD), max(0, y1 - PAD), min(img.width, x2 + PAD),
                      min(img.height, y2 + PAD))).save(CROPS / f"{r['id']}.png")
    print(f"{sum(map(len, by_page.values()))} capital crops in {CROPS.relative_to(REPO)}")


# --- read (paid) -------------------------------------------------------------------


def answered() -> dict[str, dict]:
    if not ANSWERS.exists():
        return {}
    return {r["id"]: r for r in map(json.loads, ANSWERS.read_text(encoding="utf-8").splitlines()[1:])}


def cmd_estimate() -> None:
    """An upper bound: every image at Gemini's high media resolution (1,120 tokens), the
    prompt at 200 tokens, and every call using its whole thinking budget."""
    from dev.ocr_eval import consensus, correct

    todo = [r for r in typed_lines() if r["id"] not in answered()]
    p_in, p_out = consensus.PRICE["corr-gemini-4-v4"]
    t_in, t_out = 1_120 + 200, correct.GEMINI_THINKING_BUDGET + 10
    cost = len(todo) * (t_in * p_in + t_out * p_out) / 1e6
    print(f"{len(todo)} capitals to read; at most {t_in} tokens in and {t_out} out each, "
          f"${p_in}/${p_out} per MTok: at most ${cost:.2f}")


def cmd_read() -> None:
    from google.genai import types

    from dev.ocr_eval import correct

    correct._load_env()
    provider, model = correct.MODELS[MODEL]
    assert provider == "gemini"
    cfg = correct.CALL_SETTINGS["gemini"]
    done = answered()
    todo = [r for r in typed_lines() if r["id"] not in done]
    if not ANSWERS.exists():
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                                capture_output=True, text=True, check=True).stdout.strip()
        ANSWERS.write_text(json.dumps({
            "about": "Gemini 4 argon's reading of each typed drop capital, from its crop alone "
                     "(experiments/drop_caps/gemini_capitals.py read; GEMINI.md). letter is the "
                     "answer if it is one Armenian capital, else null.",
            "model": model, "settings": cfg, "pad": PAD, "prompt": PROMPT, "code_commit": commit,
        }, ensure_ascii=False) + "\n", encoding="utf-8")

    from google import genai
    client = genai.Client(http_options=types.HttpOptions(timeout=correct.HTTP_TIMEOUT_S * 1000))
    meter = correct.Meter()
    lock = threading.Lock()

    def one(r: dict) -> None:
        png = (CROPS / f"{r['id']}.png").read_bytes()

        # Not correct.call_gemini: no corrector system prompt, no "Line n" label, and the
        # thought tokens are counted in "out" (they're billed as output).
        def call():
            resp = client.models.generate_content(
                model=model, contents=[PROMPT, types.Part.from_bytes(data=png, mime_type="image/png")],
                config=types.GenerateContentConfig(
                    max_output_tokens=cfg["max_output_tokens"],
                    thinking_config=types.ThinkingConfig(thinking_budget=cfg["thinking_budget"])))
            um = resp.usage_metadata
            return resp.text or "", {"in": um.prompt_token_count or 0,
                                     "out": (um.candidates_token_count or 0) + (um.thoughts_token_count or 0),
                                     "served_by": resp.model_version}

        text, usage = correct.with_retries(lambda: meter.call(call))
        rec = {"id": r["id"], "letter": letter(text), "answer": text.strip(),
               "served_by": usage["served_by"], "tokens": [usage["in"], usage["out"]],
               "date": datetime.date.today().isoformat()}
        # one record per line, appended as each answer comes in (it's billed)
        with lock, ANSWERS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))
    print(f"{len(todo)} read; {meter.calls} calls, tokens {meter.tokens}, served by {meter.served_by}")


# --- score (repo venv) -------------------------------------------------------------


def cmd_score() -> None:
    from grabar_shared.stats import clopper_pearson_upper

    typed = {r["id"]: r for r in typed_lines()}
    answers = answered()
    g = {k: a["letter"] for k, a in answers.items() if k in typed}
    missing = sorted(set(typed) - set(g))
    if missing:
        sys.exit(f"{len(missing)} typed capitals not read yet: {missing[:5]} …")
    t = json.loads((ENGINE_RUNS / "tess-calfa-n.json").read_text(encoding="utf-8"))["orig"]
    p = json.loads((ENGINE_RUNS / "paddle-calfa-tiny.json").read_text(encoding="utf-8"))["scaled"]
    gold = {k: r["initial"] for k, r in typed.items()}
    both = [k for k in typed if k in t and k in p]  # run.py's lines: the engines read them
    pct = lambda a, b: f"{a}/{b} ({100 * a / b:.1f}%)" if b else "0/0"

    print(f"typed capitals: {len(typed)}; with both engines' readings (run.py's lines): {len(both)}")
    print("\nreader = the typed capital")
    print(f"  argon, all {len(typed)}: {pct(sum(g[k] == gold[k] for k in typed), len(typed))}, "
          f"no letter on {sum(g[k] is None for k in typed)}")
    T = {k: first_letter(t[k]) for k in both}
    P = {k: first_letter(p[k]) for k in both}
    for name, R in (("argon", g), ("Tesseract orig", T), ("Paddle scaled", P)):
        print(f"  {name:15s} on the {len(both)}: {pct(sum(R[k] == gold[k] for k in both), len(both))}")
    for kind in sorted({r["kind"] for r in typed.values()}):
        ks = [k for k in typed if typed[k]["kind"] == kind]
        print(f"  argon, {kind}: {pct(sum(g[k] == gold[k] for k in ks), len(ks))}")
    new = [k for k in typed if k not in both]
    print(f"  argon on the {len(new)} the sweep added: {pct(sum(g[k] == gold[k] for k in new), len(new))}"
          f" {[(k, g[k], gold[k]) for k in new if g[k] != gold[k]]}")

    agree = [k for k in both if T[k] == P[k]]
    split = [k for k in both if T[k] != P[k]]
    print(f"\nas a confirmer: engines agree on {len(agree)}, differ on {len(split)}")
    a_right = [k for k in agree if T[k] == gold[k]]
    a_wrong = [k for k in agree if T[k] != gold[k]]
    print(f"  agreed and right {len(a_right)}: argon agrees on "
          f"{pct(sum(g[k] == T[k] for k in a_right), len(a_right))}; "
          f"dissents on {[(k, g[k], gold[k]) for k in a_right if g[k] != T[k]]}")
    print(f"  agreed and wrong {len(a_wrong)}: "
          f"{[(k, typed[k]['kind'], T[k], gold[k], g[k]) for k in a_wrong]} (line, kind, engines, typed, argon)")
    print(f"  differ, argon right: {pct(sum(g[k] == gold[k] for k in split), len(split))}; "
          f"argon = Tesseract {sum(g[k] == T[k] for k in split)}, = Paddle {sum(g[k] == P[k] for k in split)}, "
          f"neither {sum(g[k] not in (T[k], P[k]) for k in split)}")

    print(f"\npolicies on the {len(both)} (accepted without a person; wrong among them; to a person)")

    def policy(name: str, accept: dict[str, str]) -> None:
        wrong = sum(accept[k] != gold[k] for k in accept)
        upper = clopper_pearson_upper(wrong, len(accept), 0.05) if accept else 1.0
        print(f"  {name:34s} accepted {len(accept):3d}, wrong {wrong} "
              f"(95% upper {100 * upper:.1f}%), "
              f"to a person {len(both) - len(accept)}")

    policy("none: the engines agree", {k: T[k] for k in agree})
    policy("flagged only: argon breaks the tie", {**{k: T[k] for k in agree},
                                                  **{k: g[k] for k in split if g[k] in (T[k], P[k])}})
    policy("every: all three agree", {k: T[k] for k in agree if g[k] == T[k]})
    policy("every + tie-break", {**{k: T[k] for k in agree if g[k] == T[k]},
                                 **{k: g[k] for k in split if g[k] in (T[k], P[k])}})
    policy("argon alone", {k: g[k] for k in both if g[k] is not None})
    print("\nargon wrong:", [(k, typed[k]["kind"], gold[k], g[k], answers[k]["answer"])
                             for k in typed if g[k] != gold[k]])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["crops", "estimate", "read", "score"])
    {"crops": cmd_crops, "estimate": cmd_estimate, "read": cmd_read,
     "score": cmd_score}[ap.parse_args().step]()


if __name__ == "__main__":
    main()
