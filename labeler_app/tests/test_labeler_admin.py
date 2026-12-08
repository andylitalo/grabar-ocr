"""The admin page's route (``GET /api/admin/stats``, labeler.admin; maintainer,
2026-12-07): per contributor their work, plants and gold agreement, every alert, every
scored plant as the reveal shows it, and the catch rate; admins only, and never a gold
answer."""

from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from grabar_shared.stats import clopper_pearson_lower
from labeler_fixtures import as_, region

from labeler import admin, claims

AGREED = "Չորս տէր։"
GOLD = "Ֆֆֆ"  # an answer no reading, plant or save holds


def _set(pool, sql: str, *args) -> None:
    with pool.connection() as c:
        c.execute(sql, args)


def _claim(client, who: str, page: int) -> dict:
    r = client.post("/api/claims", json={"page": page}, headers=as_(who))
    assert r.status_code == 200, r.text
    return r.json()


def _put(client, cid: int, reg: str, who: str, **body) -> dict:
    body = {"client_id": str(uuid.uuid4()), "seconds": 5, **body}
    r = client.put(f"/api/claims/{cid}/lines/{reg}", headers=as_(who), json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def worked(client, pool):
    """Every line reads AGREED and carries a plant (one option each). Alice does p521
    (one plant caught, one missed: no alert yet) then p522 (missed: the plant-miss
    alert); her p521.1 is gold, answered AGREED, which she types. Bob does p520, whose
    first line is gold with the answer GOLD: he types AGREED there (caught, and a gold
    disagreement), marks the second illegible (not checked), and picks the third as shown
    (missed). Carol is the admin."""
    _set(pool, "UPDATE region SET prefill = %s", AGREED)
    _set(pool, "UPDATE config SET value = '1.0' WHERE key = 'plant_rate_single'")
    _set(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    _set(pool, "INSERT INTO gold (region, answer) VALUES (%s, %s), (%s, %s)",
         region(521, 1), AGREED, region(520, 1), GOLD)
    pkg = _claim(client, "alice", 521)
    first, second = pkg["lines"]
    _put(client, pkg["claim"]["id"], first["region"], "alice", text=AGREED)
    _put(client, pkg["claim"]["id"], second["region"], "alice", key=second["options"][0]["key"])
    pkg = _claim(client, "alice", 522)
    (only,) = pkg["lines"]
    _put(client, pkg["claim"]["id"], only["region"], "alice", key=only["options"][0]["key"])
    pkg = _claim(client, "bob", 520)
    cid = pkg["claim"]["id"]
    r1, r2, r3 = pkg["lines"]
    _put(client, cid, r1["region"], "bob", text=AGREED)
    _put(client, cid, r2["region"], "bob", text=AGREED, status="illegible")
    _put(client, cid, r3["region"], "bob", key=r3["options"][0]["key"])


def _stats(client, query: str = "?alpha=0.05") -> dict:
    r = client.get(f"/api/admin/stats{query}", headers=as_("carol"))
    assert r.status_code == 200, r.text
    return r.json()


def test_only_admins_see_the_stats(client, pool) -> None:
    assert client.get("/api/admin/stats?alpha=0.05").status_code == 401
    _set(pool, "UPDATE contributor SET role = 'trusted' WHERE uid = 'bob'")
    for who in ("alice", "bob"):  # a contributor, a trusted labeler
        assert client.get("/api/admin/stats?alpha=0.05", headers=as_(who)).status_code == 403


def test_each_contributors_work_plants_and_gold(client, pool, worked) -> None:
    people = {p["first_name"]: p for p in _stats(client)["contributors"]}
    alice, bob, carol = people["Alice"], people["Bob"], people["Carol"]
    assert (alice["pages_done"], alice["lines"], alice["seconds"]) == (2, 3, 15)
    assert alice["plants"] == {
        "scored": 3, "caught": 1, "missed": 2, "not_checked": 0, "c": pytest.approx(1 / 3)
    }
    assert alice["recent"] == {"window": 20, "plants": 3, "misses": 2, "alert_at": 2}
    assert alice["gold"] == {"lines": 1, "agree": 1}
    assert alice["alerts"] == 1
    assert bob["plants"] == {"scored": 3, "caught": 1, "missed": 1, "not_checked": 1, "c": 0.5}
    assert bob["recent"]["plants"] == 2 and bob["recent"]["misses"] == 1
    assert bob["gold"] == {"lines": 1, "agree": 0}
    assert carol["pages_done"] == 0 and carol["plants"]["c"] is None
    assert carol["gold"] == {"lines": 0, "agree": 0}


def test_every_alert_newest_first(client, pool, worked) -> None:
    alerts = _stats(client)["alerts"]
    assert [(a["kind"], a["first_name"], a["page"]) for a in alerts] == [
        ("gold disagreement", "Bob", 520),
        ("plant misses", "Alice", 522),
    ]
    assert alerts[0]["line_id"] == "p520.001" and alerts[0]["page_number"] == "516"
    assert alerts[1]["detail"]["misses"] == 2 and alerts[1]["line_id"] is None


def test_every_scored_plant_newest_first_as_the_reveal_shows_it(client, pool, worked) -> None:
    plants = _stats(client)["plants"]
    assert [(p["first_name"], p["line_id"], p["found"]) for p in plants] == [
        ("Bob", "p520.001", True),
        ("Bob", "p520.002", None),
        ("Bob", "p520.003", False),
        ("Alice", "p522.001", False),
        ("Alice", "p521.001", True),
        ("Alice", "p521.002", False),
    ]
    bob_claim = plants[0]["claim"]
    reveal = client.get(f"/api/claims/{bob_claim}/reveal", headers=as_("bob")).json()
    for shown, revealed in zip(plants[:3], reveal["plants"]):
        # the reveal adds where the line is (claims.reveal); the plant itself is the same
        revealed = {k: v for k, v in revealed.items() if k not in ("place", "bbox", "boundary")}
        assert {k: shown[k] for k in revealed} == revealed
    p = plants[2]
    assert p["original"] == AGREED and p["shown"] != AGREED
    assert p["shown"][p["pos"] :].startswith(p["planted"])
    assert (p["status"], p["stratum"], p["source"], p["pass"]) == ("done", "single", "rate", "A")
    assert plants[1]["status"] == "illegible"


def test_the_catch_rate_pooled_and_the_bounds_limit(client, pool, worked) -> None:
    cr = _stats(client)["catch_rate"]
    assert (cr["strata"]["single"]["plants"], cr["strata"]["single"]["caught"]) == (5, 2)
    assert cr["pooled"]["plants"] == 5 and cr["pooled"]["c"] == 0.4
    assert cr["pooled"]["c_lower"] == pytest.approx(clopper_pearson_lower(2, 5, 0.05))
    assert cr["c_lower_min"] is None  # the multi stratum has no plants yet
    _set(pool, "UPDATE plant SET stratum = 'multi' WHERE region = %s", region(521, 1))
    cr = _stats(client)["catch_rate"]
    single = clopper_pearson_lower(1, 4, 0.05)
    assert cr["c_lower_min"] == pytest.approx(min(single, clopper_pearson_lower(1, 1, 0.05)))


def test_alpha_defaults_to_the_plans_alpha_per_look(client, pool) -> None:
    _set(pool, "UPDATE contributor SET role = 'admin' WHERE uid = 'carol'")
    r = client.get("/api/admin/stats", headers=as_("carol"))
    assert r.status_code == 422 and "alpha" in r.json()["detail"]
    plan = {"groups": {"consensus": {"alpha": 0.025, "rounds": [0.1, 1.0]}},
            "catch_rate": {"alpha": 0.01, "looks": 11, "strata": ["single", "multi"]}}
    _set(pool, "INSERT INTO config (key, value) VALUES ('audit_plan', %s)", json.dumps(plan))
    got = _stats(client, "")
    assert got["alpha"] == pytest.approx(0.01 / 11) and got["alpha_from"] == "plan"
    assert _stats(client, "?alpha=0.05")["alpha_from"] == "query"
    assert client.get("/api/admin/stats?alpha=2", headers=as_("carol")).status_code == 422


def test_no_gold_answer_in_any_admin_response(client, pool, worked) -> None:
    for path in ("/api/admin/stats?alpha=0.05", "/api/admin/stats?alpha=0.5",
                 "/api/admin/queue", "/api/admin/catch-rate?alpha=0.05"):
        r = client.get(path, headers=as_("carol"))
        assert r.status_code == 200, (path, r.text)
        assert GOLD not in r.text and GOLD not in json.dumps(r.json(), ensure_ascii=False)


def test_the_admin_page_runs_under_the_csp() -> None:
    """Firebase Hosting's CSP allows scripts and styles from the site only: the page
    loads its module and stylesheet as files, with no inline script, style or handler."""
    web = Path(__file__).resolve().parents[1] / "web"
    html = (web / "admin.html").read_text()
    assert '<script type="module" src="admin.js"></script>' in html
    assert '<link rel="stylesheet" href="admin.css">' in html
    assert html.count("<script") == 1 and "<style" not in html
    assert " style=" not in html and " onclick=" not in html
    js = (web / "admin.js").read_text()
    assert 'from "./auth.js"' in js and "innerHTML" not in js and ".style." not in js


def test_the_batched_numbers_match_the_per_person_ones(client, pool, worked) -> None:
    """``admin.contributors`` reads everyone at once: its alert windows match
    ``claims.recent_plants`` (ties on the time included, and more than the window), and
    its pages and lines match the home page's own counts."""
    rng = random.Random(3)
    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with pool.connection() as c:
        ids = {r["uid"]: r["id"] for r in c.execute("SELECT id, uid FROM contributor")}
        for i in range(30):
            who = ids["alice"] if i % 3 else ids["carol"]
            page, n = (520, 3) if i % 2 else (521, 2)
            cid = c.execute(
                "INSERT INTO claim (page, pass, contributor, state, lease_until) "
                "VALUES (%s, 'A', %s, 'done', now()) RETURNING id",
                (page, who),
            ).fetchone()["id"]
            for k in range(1, n + 1):
                c.execute(
                    "INSERT INTO plant (claim, region, source, stratum, type, at, original, "
                    "planted, caught, scored_at) VALUES (%s, %s, 'rate', 'single', "
                    "'confusable', '{}', 'ա', 'բ', %s, %s)",
                    (cid, region(page, k), rng.choice([True, False, None]),
                     t0 + timedelta(minutes=rng.randrange(4))),  # ties on purpose
                )
        windows = admin.recent_windows(c)
        people = {p["id"]: p for p in admin.contributors(c, [])}
        assert max(len(w) for w in windows.values()) == claims.MISS_WINDOW
        for uid, cid in ids.items():
            assert windows.get(cid, []) == claims.recent_plants(c, cid), uid
            mine = claims.progress(c, {"id": cid})["mine"]
            assert people[cid]["pages_done"] == mine["pages_done"]
            assert people[cid]["lines"] == mine["lines_saved"]
