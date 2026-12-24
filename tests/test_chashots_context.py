"""Tests for the Ճաշոց context test (experiments/chashots_context/; plan
docs/backlog/chashots_context_test.md). No request is made: every client here is a fake,
and the Bible and the lines are made-up words, never a source's text or a typed answer."""

from __future__ import annotations

import ast
from collections import Counter
import json
import random
import subprocess
from argparse import Namespace
from pathlib import Path

import pytest

from dev.ocr_eval import correct
from experiments.chashots_context import book, guard, run, score
from experiments.chashots_context import passages as ps
from experiments.chashots_context.guard import CapReached, Guard, Ledger

HERE = Path(run.__file__).parent
USAGE = {"in": 20_000, "out": 5_000, "served_by": "claude-opus-5-5"}


def _words(n: int, seed: int) -> list[str]:
    """Made-up Armenian-letter words, distinct enough for word pairs to place a line."""
    rng = random.Random(seed)
    abc = "աբգդեզէըթժիլխծկհձղճմյնշոչպջռսվտրցւփքօֆ"
    return ["".join(rng.choice(abc) for _ in range(rng.randint(4, 8))) for _ in range(n)]


# --- the guard -----------------------------------------------------------------------------


def test_cost_is_opus_at_four_and_twenty_dollars_a_million():
    assert guard.cost(1_000_000, 0) == 4.0 and guard.cost(0, 1_000_000) == 20.0
    assert guard.CAP == 11.0 and guard.MAX_TOKENS == 16_000
    assert guard.cost(30_000, guard.MAX_TOKENS) == pytest.approx(0.44)  # the plan's worst request


def test_the_guard_refuses_a_request_that_would_pass_the_cap_and_writes_nothing(tmp_path):
    g = Guard(Ledger(tmp_path / "ledger.jsonl"), cap=1.0)
    res = g.reserve(20_000, 16_000, page=1)  # $0.40
    g.settle(res, {"in": 20_000, "out": 5_000})  # $0.18
    g.reserve(20_000, 16_000, page=2)  # open: $0.40 counted in full
    assert g.ledger.spend() == pytest.approx(0.58)
    before = (tmp_path / "ledger.jsonl").read_text()
    with pytest.raises(CapReached):
        g.reserve(20_000, 16_000, page=3)  # 0.58 + 0.40 is under 1.0 ...
        g.reserve(20_000, 16_000, page=4)  # ... but not twice
    assert (tmp_path / "ledger.jsonl").read_text().count("\n") == before.count("\n") + 1


def test_a_restart_reads_the_spend_from_the_ledger(tmp_path):
    path = tmp_path / "ledger.jsonl"
    g = Guard(Ledger(path), cap=0.5)
    g.settle(g.reserve(20_000, 16_000), {"in": 20_000, "out": 5_000})
    again = Guard(Ledger(path), cap=0.5)  # a new process, the same ledger
    assert again.ledger.spend() == pytest.approx(0.18)
    with pytest.raises(CapReached):
        again.reserve(20_000, 16_000)
    t = again.ledger.totals()
    assert t["requests"] == 1 and t["open_requests"] == 0


class FakeClient:
    """Answers from a list; an Exception in it is raised instead (no usage)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.sent = []

    def count(self, system, user, images):
        return 20_000

    def send(self, system, user, images, max_tokens):
        self.sent.append(user)
        a = self.answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        return a, dict(USAGE)


def test_an_error_with_no_answer_stays_counted_in_full_and_is_sent_again(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    client = FakeClient([TimeoutError("slow"), "1\tx"])
    text, _ = run.guarded(client, g, "s", "u", [], {"page": 1}, sleep=lambda s: None)
    assert text == "1\tx" and len(client.sent) == 2
    t = g.ledger.totals()
    assert t["requests"] == 2 and t["open_requests"] == 1
    assert t["spend"] == pytest.approx(guard.cost(20_000, 16_000) + guard.cost(20_000, 5_000))


def test_a_refusal_is_settled_with_its_usage_and_not_sent_again(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    client = FakeClient([correct.Declined("refused", {"in": 20_000, "out": 10,
                                                    "served_by": run.MODEL})])
    with pytest.raises(correct.Declined):
        run.guarded(client, g, "s", "u", [], {}, sleep=lambda s: None)
    assert len(client.sent) == 1 and g.ledger.totals()["open_requests"] == 0


def test_nothing_is_sent_past_the_cap(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"), cap=0.1)
    client = FakeClient(["1\tx"])
    with pytest.raises(CapReached):
        run.guarded(client, g, "s", "u", [], {}, sleep=lambda s: None)
    assert client.sent == [] and not (tmp_path / "l.jsonl").exists()


# --- requests and answers ------------------------------------------------------------------


LINES = [{"key": f"p1/{i:016x}", "id": f"p1.{i:03d}", "current": c, "tess": t, "paddle": p}
         for i, (c, t, p) in enumerate([
             ("Եւ առաւօտու օրհնութիւն", "Եւ առաւօտու օրհնութիւն", "Եւ առաւօտու օրհնութիւն"),
             ("Տէր թագաւորեաց", "Տէր թագաւորեաց", "Տէր թագաւորեաց"),
             ("Բշ. Ճաշու սաղ.", "Բչ. Ճաչու սաղ.", "Բշ. Ճաշու սաղ."),
         ], 1)]
PREDS = {correct.ENGINES[0]: {ln["key"]: ln["tess"] for ln in LINES},
         correct.ENGINES[1]: {ln["key"]: ln["paddle"] for ln in LINES}}
CURRENT = {ln["key"]: ln["current"] for ln in LINES}


def test_the_engines_show_only_where_they_differ_from_the_current_reading():
    system, user = run.request("b", LINES, "")
    assert user.splitlines() == ["1\tԵւ առաւօտու օրհնութիւն", "2\tՏէր թագաւորեաց",
                                 "3\tԲշ. Ճաշու սաղ. ‖ A: Բչ. Ճաչու սաղ. ‖ B: Բշ. Ճաշու սաղ."]
    assert system == run.SYSTEM and "REFERENCE" not in user


def test_c_adds_the_passage_and_its_rules_and_is_b_without_one():
    system, user = run.request("c", LINES, "[Lk 1:1–1:2]\n1:1 աբգ")
    assert system == run.SYSTEM + run.REFERENCE_RULES and user.endswith("REFERENCE\n[Lk 1:1–1:2]\n1:1 աբգ")
    assert run.request("c", LINES, "") == run.request("b", LINES, "")


def test_the_prompt_asks_for_the_print_as_printed():
    for rule in ("pativ `՟`", "Never expand an abbreviation", "No spelling fixes",
                 "keep the current reading"):
        assert rule in run.SYSTEM
    assert "Never change what the image shows" in run.REFERENCE_RULES


def _answer(texts):
    return "\n".join(f"{n}\t{t}" for n, t in enumerate(texts, 1))


def test_an_aligned_answer_is_taken():
    fixed = [CURRENT[k] for k in CURRENT]
    fixed[1] = "Տէր թագաւորեա՛ց"
    out, reasons = run.correct_lines(lambda lines, what: _answer(fixed), LINES, PREDS, CURRENT)
    assert reasons == {} and list(out.values()) == fixed


def test_a_misaligned_page_is_asked_again_and_a_line_still_missing_keeps_the_current_text():
    asked = []
    texts = list(CURRENT.values())

    def ask(lines, what):
        asked.append((what, len(lines)))
        if what == "reask":
            return "nothing useful"
        return _answer([texts[0], texts[2]])  # a row dropped

    out, reasons = run.correct_lines(ask, LINES, PREDS, CURRENT)
    assert [w for w, _ in asked] == ["page", "retry", "reask"]
    assert reasons and all(out[k] == CURRENT[k] for k in reasons)


def test_a_reading_near_the_current_one_is_not_rejected_for_being_far_from_the_engines():
    lines = [dict(ln) for ln in LINES]
    lines[0]["current"] = "Եւ առաւօտու օրհնութիւն եւ փառք յաւիտեան"  # the corrector's, longer
    current = {ln["key"]: ln["current"] for ln in lines}
    answer = _answer([lines[0]["current"], CURRENT[LINES[1]["key"]], CURRENT[LINES[2]["key"]]])
    _, reasons = correct.parse_reasons(answer, list(current), PREDS, keep_answer=True)
    assert reasons  # too far for the engines' guard alone
    out, reasons = run.correct_lines(lambda ls, w: answer, lines, PREDS, current)
    assert reasons == {} and out[lines[0]["key"]] == lines[0]["current"]


def test_the_offline_estimate_counts_text_and_images():
    from PIL import Image
    import io

    buf = io.BytesIO()
    Image.new("L", (1500, 75), 255).save(buf, format="PNG")
    n = run.estimate_tokens("x" * 300, "ա" * 1000, [(1, buf.getvalue())])
    assert n == 100 + 1000 + 150 + 10


# --- the run -------------------------------------------------------------------------------


class FakeSource:
    def __init__(self):
        self.preds = PREDS

    def lines(self, page):
        return [dict(ln) for ln in LINES]

    def images(self, page, lines):
        return []

    def passage(self, page):
        return "[Lk 1:1–1:2]\n1:1 աբգ"


def _files(tmp_path):
    paths = {a: tmp_path / f"{run.ENGINE[a]}.json" for a in run.ARMS}
    return paths, {a: run.load_file(paths[a], {"arm": a}) for a in run.ARMS}


def test_the_run_asks_both_arms_a_page_and_stops_at_the_cap_with_pairs_whole(tmp_path):
    paths, files = _files(tmp_path)
    answer = _answer(list(CURRENT.values()))
    client = FakeClient([answer] * 10)
    # each request reserves $0.40 and settles at $0.18: after three, 0.54 + 0.40 won't fit
    g = Guard(Ledger(tmp_path / "ledger.jsonl"), cap=0.80)
    work = run.todo([1, 2], run.ARMS, files)
    assert work == [(1, "b"), (1, "c"), (2, "b"), (2, "c")]
    summary = run.run(work, FakeSource(), client, g, files, paths, tmp_path / "raw")
    assert summary["done"] == [[1, "b"], [1, "c"], [2, "b"]] and summary["stopped"] == [2, "c"]
    assert g.ledger.spend() <= g.cap
    saved = {a: json.loads(paths[a].read_text()) for a in run.ARMS}
    assert set(saved["b"]["pages"]) == {"1", "2"} and set(saved["c"]["pages"]) == {"1"}
    assert run.todo([1, 2], run.ARMS, saved) == [(2, "c")]  # a page done isn't asked again
    assert "REFERENCE" in client.sent[1] and "REFERENCE" not in client.sent[0]
    assert len(list((tmp_path / "raw").rglob("*.json"))) == 3  # every raw answer kept


def test_a_file_made_with_other_settings_is_refused(tmp_path):
    path = tmp_path / "f.json"
    run.save_file(path, run.load_file(path, {"arm": "b", "max_tokens": 1}))
    with pytest.raises(SystemExit, match="move it aside"):
        run.load_file(path, {"arm": "b", "max_tokens": 2})


def test_a_dry_run_has_no_client():
    assert run.make_client(Namespace(execute=False, count_tokens=False)) is None


def test_the_runner_refuses_another_book(monkeypatch):
    monkeypatch.setattr(run, "AnthropicClient", lambda: pytest.fail("a client was made"))
    with pytest.raises(SystemExit, match="GRABAR_BOOK=chashots"):
        run.main(["correct", "--execute"])


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            out |= {f"{node.module}.{a.name}" for a in node.names} | {node.module or ""}
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_the_runner_reads_no_typed_answer():
    for name in ("run.py", "passages.py", "guard.py"):
        imported = _imports(HERE / name)
        assert not any("transcribe" in m or m.startswith("experiments.chashots_context.score")
                       for m in imported), name
        assert "answers(" not in (HERE / name).read_text(encoding="utf-8"), name


# --- the passage ---------------------------------------------------------------------------


def test_letter_numerals():
    assert ps.arm_to_int("ԺԲ") == 12 and ps.arm_to_int("ՃԽԷ") == 147 and ps.arm_to_int("Ա1") is None


@pytest.mark.parametrize("heading, code", [
    ("Սրբոյ Աւետարանիս Յիսուսի Քրիստոսի՝ որ ըստ Ղուկասու։", "Lk"),
    ("Սրբոյ Աւետարանիս Յիսուսի Քրիստոսի՝ որ ըստ Յովհաննու։", "Jn"),
    ("Ընթերցուածս ՚ի Գործոց առաքելոց։", "Acts"),
    ("Պօղոսի առաքելոյն ՚ի Կորնթացւոց երկրորդ թղթոյն է ընթերցուածս։", "2Cor"),
    ("Պետրոսի առաքելոյն ՚ի Կաթողիկեայց առաջին թղթոյն է ընթերցուածս։", "1Pet"),
    ("Յովհաննու առաքելոյն ՚ի Կաթողիկեայց երրորդ թղթոյն է ընթերցուածս։", "3Jn"),
    ("Յակովբու առաքելոյն ՚ի Կաթողիկեայց թղթոյն է ընթերցուածս։", "Jas"),
    ("Ընթերցուածս յերրորդ Թագաւորութեանց։", "3Kings"),
    ("Ընթերցուածս յերկրորդ Օրինաց։", "Deut"),
    ("Ընթերցուածս յԱռակաց։ Իմաստութեան։", "Prov"),
    ("Ընթերցուածս յԵրեմիայ մարգարէ է։ Ողբոց.", "Lam"),
    ("Ընթերցուածս յԵսայեայ մարգարէէ։", "Is"),
    ("Քարոզ՝ Խնդրեսցուք. աղօթք՝ Քում ամենազօր։", None),
])
def test_the_heading_names_its_book(heading, code):
    assert ps.resolve_book(heading) == code


def _bible():
    words = _words(400, 1)
    verses = [(1, v, " ".join(words[(v - 1) * 10: v * 10])) for v in range(1, 41)]
    return ps.Bible({"Lk": verses, "Gen": [(1, 1, " ".join(_words(10, 2)))]}), words


def _page(lines_words, start=0, heading=None):
    texts = ([heading] if heading else []) + [" ".join(ws) for ws in lines_words]
    return [{"region": f"p1/{i + start:016x}", "id": f"p1.{i + start + 1:03d}", "current": t,
             "tess": t, "paddle": t} for i, t in enumerate(texts)]


def test_a_cited_reading_is_found_from_its_verse_and_a_page_continues_it():
    bible, words = _bible()
    whole = ps.stream(bible, list(bible.books))
    head = "Սրբոյ Աւետարանիս Յիսուսի Քրիստոսի՝ որ ըստ Ղուկասու։ ԳԼ. Ա. 11։"
    first = _page([words[100 + 5 * i: 105 + 5 * i] for i in range(8)], heading=head)  # 1:11-1:14
    second = _page([words[140 + 5 * i: 145 + 5 * i] for i in range(6)])  # 1:15-1:17
    cites = ps.citations({1: first, 2: second})
    assert [(c.book, c.ch, c.v) for c in cites] == [("Lk", 1, 11)]
    rec = ps.page_windows(1, first, None, cites, bible, whole)
    assert [(r["book"], r["from"], r["to"], r["found"]) for r in rec["ranges"]] == [
        ("Lk", [1, 10], [1, 15], "citation")]
    assert len(rec["lines"]) == 8  # the heading is no Scripture
    rec2 = ps.page_windows(2, second, cites[0], [], bible, whole)
    assert [(r["from"], r["to"]) for r in rec2["ranges"]] == [([1, 14], [1, 18])]


def test_an_excerpted_reading_makes_two_ranges_and_no_citation_is_found_by_the_text():
    bible, words = _bible()
    whole = ps.stream(bible, list(bible.books))
    jumped = _page([words[0:5], words[5:10], words[300:305], words[305:310]])  # 1:1, 1:31
    rec = ps.page_windows(1, jumped, None, [], bible, whole)
    assert [(r["from"], r["to"], r["found"]) for r in rec["ranges"]] == [
        ([1, 1], [1, 2], "text"), ([1, 30], [1, 32], "text")]


def test_the_passage_block_numbers_each_verse():
    bible, _ = _bible()
    text = ps.passage_text(bible, [{"book": "Lk", "from": [1, 2], "to": [1, 3]}])
    lines = text.splitlines()
    assert lines[0] == "[Lk 1:2–1:3]" and lines[1].startswith("1:2 ") and len(lines) == 3


# --- the answers ---------------------------------------------------------------------------


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def test_answers_are_read_as_committed_never_the_working_copy(tmp_path):
    tr_dir = tmp_path / "books" / "x" / "transcriptions"
    (tr_dir / "ceiling").mkdir(parents=True)
    (tr_dir / "practice").mkdir()
    rec = {"status": "done", "text": "ա", "at": "", "by": "m", "prefill": None, "typed_as": ""}
    (tr_dir / "ceiling" / "page_1.json").write_text(json.dumps({
        "p1/a": rec, "p1/b": {**rec, "status": "bad-crop", "text": ""}, "p1/c": rec}))
    (tr_dir / "practice" / "page_1.json").write_text(json.dumps({
        "p1/a": {**rec, "text": "բ"}, "p1/c": {**rec, "status": "bad-crop"}}))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
    (tr_dir / "practice" / "page_1.json").write_text(json.dumps({"p1/d": rec}))  # not committed
    ans = book.answers(tr_dir)
    assert ans.text == {"p1/a": "բ"}  # the key's text; bad crops in any task left out
    assert ans.left_out["bad crop or illegible"] == 2
    assert ans.left_out["the pilot's line and the key differ (the key's taken)"] == 1


# --- scoring -------------------------------------------------------------------------------


def test_the_sign_test_and_intervals():
    assert score.sign_test(6, 0) == pytest.approx(0.03125)
    assert score.sign_test(5, 0) == pytest.approx(0.0625)
    assert score.sign_test(0, 0) == 1.0
    lo, hi = score.cp(10, 200)
    assert lo == pytest.approx(0.0242, abs=1e-3) and hi == pytest.approx(0.0900, abs=1e-3)


def _line(typed, a, b, c, group="consensus", page=1, region=None):
    return score.Line(region or f"p{page}/{abs(hash((typed, a, b, c))):016x}", page, group, typed,
                      {"a": a, "b": b, "c": c}, True)


def test_pairs_count_fixed_broken_and_worse_lines():
    lines = [_line("աբգդ", "աբգզ", "աբգդ", "աբգդ"),  # B and C fix A
             _line("եզէը", "եզէը", "եզէթ", "եզէը"),  # B breaks it
             _line("թժիլ.", "թժիլ", "թժիլ.", "թժիլ")]  # exact only: B fixes the full stop
    rep = score.report(lines, {}, resamples=200)
    ba = rep["pairs"]["b-a"]
    assert (ba["letters"]["fixed"], ba["letters"]["broken"]) == (1, 1)
    assert (ba["exact"]["fixed"], ba["exact"]["broken"]) == (2, 1)
    assert ba["worse_letters"] == 1 and ba["letters"]["broken_consensus"] == 1
    assert rep["arms"]["all"]["a"]["letters_wrong"] == 1 and rep["arms"]["all"]["a"]["exact_wrong"] == 2


def test_overwrites_count_the_lines_where_an_arm_writes_the_reference_over_the_print():
    ref = score.fold("աբգ դեզ էըթ ժիլ խծկ")
    lines = [
        _line("աբգ դեզ էըդ", "աբգ դեզ էըդ", "աբգ դեզ էըդ", "աբգ դեզ էըթ", region="p1/1"),  # C copies
        _line("ժիլ խծկ", "ժիլ խծկ", "ժիլ խծկ", "ժիլ խծկ", region="p1/2"),  # print = reference
        _line("դեզ էըթ ժիղ", "դեզ էըթ ժիղ", "դեզ էըթ ժիղ", "դեզ էըթ ժիղ", region="p1/3"),  # kept
    ]
    ow = score.overwrites(lines, {ln.region: ref for ln in lines})
    assert ow["c"]["all"] == {"print_ne_reference": 2, "strict": 1, "broad": 1, "kept_print": 1}
    assert ow["b"]["all"] == {"print_ne_reference": 2, "kept_print": 2}
    assert ow["c"]["located"] == ow["c"]["all"] and ow["c"]["not located"] == {}


def test_lines_no_window_holds_are_counted_apart():
    ref = score.fold("աբգ դեզ էըթ")
    rubric = score.Line("p1/9", 1, "consensus", "ժիլ խծկ", dict.fromkeys("abc", "ժիլ խծկ"), False)
    ow = score.overwrites([rubric], {"p1/9": ref})
    assert ow["c"]["not located"] == {"print_ne_reference": 1, "kept_print": 1}
    assert ow["c"]["located"] == {}


def test_the_bars_need_no_harm_a_gain_few_flags_and_for_c_no_overwrite():
    good = [_line("աբգդ", "աբգզ", "աբգդ", "աբգդ")] + [
        _line(w, w, w, w, region=f"p1/{i}") for i, w in enumerate(_words(30, 3))]
    rep = score.report(good, {}, resamples=200)
    assert rep["bars"]["b"]["verdict"] == "follow up"
    assert rep["bars"]["c"]["held"]["4 over B"] is False  # C fixes nothing B doesn't
    broken = good + [_line("եզէը", "եզէը", "եզէթ", "եզէը"), _line("ըթժի", "ըթժի", "ըթժլ", "ըթժի")]
    assert score.report(broken, {}, resamples=200)["bars"]["b"]["held"]["1 harm"] is False


# --- after review: what a send can cost ----------------------------------------------------


class _Status(Exception):
    def __init__(self, status_code):
        super().__init__(f"status {status_code}")
        self.status_code = status_code


def test_a_request_rejected_before_answering_is_settled_at_nothing_and_raised(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    client = FakeClient([_Status(400), "1\tx"])
    with pytest.raises(_Status):
        run.guarded(client, g, "s", "u", [], {}, sleep=lambda s: None)
    t = g.ledger.totals()
    assert len(client.sent) == 1 and t["spend"] == 0 and t["open_requests"] == 0


def test_a_rate_limit_is_settled_at_nothing_and_sent_again(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    client = FakeClient([_Status(429), "1\tx"])
    run.guarded(client, g, "s", "u", [], {}, sleep=lambda s: None)
    t = g.ledger.totals()
    assert len(client.sent) == 2 and t["open_requests"] == 0
    assert t["spend"] == pytest.approx(guard.cost(20_000, 5_000))


def test_a_server_error_stays_open_in_full(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    client = FakeClient([_Status(529), "1\tx"])
    run.guarded(client, g, "s", "u", [], {}, sleep=lambda s: None)
    assert g.ledger.totals()["open_requests"] == 1


def test_a_refusal_answered_by_another_model_stays_open_in_full(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    usage = {"in": 20_000, "out": 10, "served_by": "claude-opus-5"}
    with pytest.raises(correct.Declined):
        run.guarded(FakeClient([correct.Declined("x", usage)]), g, "s", "u", [], {})
    assert g.ledger.totals()["open"] == pytest.approx(guard.cost(20_000, guard.MAX_TOKENS))


def test_an_open_reservation_is_settled_by_hand_once(tmp_path):
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    res = g.reserve(20_000, 16_000)
    g.settle_by_hand(res.id, 0.12, "console")
    assert g.ledger.spend() == pytest.approx(0.12) and g.ledger.open_reservations() == []
    with pytest.raises(ValueError):
        g.settle_by_hand(res.id, 0.12, "again")


def test_the_real_client_asks_for_no_fallback_and_no_sdk_retries(monkeypatch):
    import anthropic

    made, calls = [], []

    class Msg:
        model, stop_reason, stop_details = "claude-opus-5-5", "end_turn", None
        usage = type("U", (), {"input_tokens": 1, "output_tokens": 1})()
        content = [type("T", (), {"type": "text", "text": "1\tԱ"})()]

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return Msg()

    class Client:
        def __init__(self, **kw):
            made.append(kw)
            self.beta = type("B", (), {"messages": type("M", (), {
                "stream": staticmethod(lambda **kw: calls.append(kw) or Stream())})()})()

    monkeypatch.setattr(anthropic, "Anthropic", Client)
    monkeypatch.setattr(correct, "_load_env", lambda: None)
    client = run.AnthropicClient()
    assert client.send("s", "u", [], guard.MAX_TOKENS)[0] == "1\tԱ"
    assert made[-1]["max_retries"] == 0
    assert "extra_body" not in calls[0] and "betas" not in calls[0]
    assert calls[0]["max_tokens"] == guard.MAX_TOKENS


def test_a_refused_second_ask_keeps_the_pages_paid_answer(tmp_path):
    paths, files = _files(tmp_path)
    texts = list(CURRENT.values())
    client = FakeClient([_answer([texts[0], texts[2]]),  # misaligned: a second ask
                         correct.Declined("refused", {"in": 1, "out": 1,
                                                       "served_by": run.MODEL}),
                         "nothing"])  # the re-ask
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    summary = run.run([(1, "b")], FakeSource(), client, g, files, paths, tmp_path / "raw")
    assert summary["done"] == [[1, "b"]] and summary["failed"] == []


def test_the_scorer_gives_a_reference_to_every_line_of_a_page_with_a_passage(monkeypatch, tmp_path):
    regs = ["p1/a", "p1/b", "p2/c"]
    monkeypatch.setattr(score.book, "groups", lambda: dict.fromkeys(regs, "consensus"))
    monkeypatch.setattr(score.book, "answers",
                        lambda tr, c: book.Answers("abc", dict.fromkeys(regs, "ա"), Counter()))
    monkeypatch.setattr(score.book, "scored", lambda ans, g: (dict(ans.text), Counter()))
    monkeypatch.setattr(score.book, "readings", lambda: book.Readings(
        dict.fromkeys(regs, "ա"), {}, {}, {}))
    monkeypatch.setattr(score.layout, "page_of", lambda reg: int(reg[1]))
    recs = {1: {"ranges": [{"book": "Lk", "from": [1, 1], "to": [1, 1]}],
                "lines": {"p1/a": 0}}}
    monkeypatch.setattr(score.ps, "read", lambda path: ({}, recs))
    monkeypatch.setattr(score.ps, "verses_in", lambda bible, r: [(1, 1, "Աբգ")])
    for arm in ("b", "c"):
        (tmp_path / f"{arm}.json").write_text(json.dumps(
            {"lines": dict.fromkeys(regs[:2], "ա") | {"p2/c": "ա"}, "fallback": {"p1/b": "x"}}))
    (tmp_path / "passages.jsonl").write_text("")
    lines, refs, head = score.build("HEAD", tmp_path, {a: tmp_path / f"{a}.json" for a in "bc"},
                                    tmp_path / "passages.jsonl", object())
    assert set(refs) == {"p1/a", "p1/b"}  # p1/b: no window holds it, so the whole passage
    assert [ln.window for ln in lines] == [True, False, False]
    assert [sorted(ln.fallback) for ln in lines] == [[], ["b", "c"], []]


def test_a_page_the_api_rejects_is_skipped_and_the_run_goes_on(tmp_path):
    paths, files = _files(tmp_path)
    answer = _answer(list(CURRENT.values()))
    client = FakeClient([_Status(413), answer])
    g = Guard(Ledger(tmp_path / "l.jsonl"))
    summary = run.run([(1, "b"), (2, "b")], FakeSource(), client, g, files, paths, tmp_path / "raw")
    assert summary["failed"] == [[1, "b"]] and summary["done"] == [[2, "b"]]


def test_the_cap_at_a_second_ask_saves_the_page_and_stops(tmp_path):
    paths, files = _files(tmp_path)
    texts = list(CURRENT.values())
    client = FakeClient([_answer([texts[0], texts[2]])] * 5)  # always misaligned
    g = Guard(Ledger(tmp_path / "l.jsonl"), cap=0.60)  # the page and its second ask; no re-ask
    summary = run.run([(1, "b"), (2, "b")], FakeSource(), client, g, files, paths, tmp_path / "raw")
    assert summary["done"] == [[1, "b"]] and summary["stopped"] == [1, "b"]
    saved = json.loads(paths["b"].read_text())
    assert saved["pages"]["1"]["capped"] is True and saved["fallback"]
    assert len(client.sent) == 2
