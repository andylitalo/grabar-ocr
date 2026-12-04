"""The labeler's API: sign-in, claims, packages, saves (docs/phase_12_hosted_labeler.md,
"Claims" and "The labeling screen")."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from labeler_fixtures import as_, region

from labeler import auth
from labeler.app import create_app
from labeler.config import Settings


def save(
    client: TestClient,
    uid: str,
    claim: int,
    reg: str,
    text: str = "Ա",
    status: str = "done",
    client_id: str | None = None,
):
    return client.put(
        f"/api/claims/{claim}/lines/{reg}",
        json={
            "client_id": client_id or str(uuid.uuid4()),
            "text": text,
            "status": status,
            "seconds": 2.5,
        },
        headers=as_(uid),
    )


def claim(client: TestClient, uid: str, page: int | None = None):
    return client.post("/api/claims", json={} if page is None else {"page": page}, headers=as_(uid))


# --- sign-in -------------------------------------------------------------------------


def test_health_and_text_rules_need_no_sign_in(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"ok": True}
    rules = client.get("/api/text-rules").json()
    assert rules["char_map"]["."] == "․"
    assert "-" not in rules["allowed"] and "Ա" in rules["allowed"]


def test_sign_in(client: TestClient, pool) -> None:
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=as_("mallory")).status_code == 403
    assert client.get("/api/me", headers=as_("alice")).json() == {
        "first_name": "Alice",
        "role": "contributor",
        "claim": None,
        "notice": None,
    }
    with pool.connection() as c:
        c.execute("UPDATE contributor SET disabled = true WHERE uid = 'alice'")
    assert client.get("/api/me", headers=as_("alice")).status_code == 403


def test_every_api_response_is_no_store(client: TestClient) -> None:
    for r in (
        client.get("/api/health"),
        client.get("/api/me"),
        client.get("/api/claims/1", headers=as_("alice")),
    ):
        assert r.headers["cache-control"] == "no-store"


def test_dev_sign_in_refuses_on_cloud_run(monkeypatch) -> None:
    monkeypatch.setenv("K_SERVICE", "labeler")
    with pytest.raises(RuntimeError):
        auth.authenticator("dev", "grabar-ocr")


def test_firebase_token_is_verified_for_the_project(pool, monkeypatch) -> None:
    seen = {}

    def verify(token, request, audience):
        seen.update(token=token, audience=audience)
        if token != "good":
            raise ValueError("bad token")
        return {"sub": "alice"}

    monkeypatch.setattr("google.oauth2.id_token.verify_firebase_token", verify)
    with pool.connection() as c:
        c.execute("INSERT INTO contributor (uid, first_name) VALUES ('alice', 'Alice')")
    client = TestClient(create_app(Settings(database_url="unused"), pool=pool))
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer bad"}).status_code == 401
    r = client.get("/api/me", headers={"Authorization": "Bearer good"})
    assert r.status_code == 200 and r.json()["first_name"] == "Alice"
    assert seen == {"token": "good", "audience": "grabar-ocr"}


# --- claims and packages ---------------------------------------------------------------


def test_claim_serves_the_next_free_page(client: TestClient) -> None:
    a = claim(client, "alice").json()
    b = claim(client, "bob").json()
    assert (a["claim"]["page"], b["claim"]["page"]) == (520, 521)
    assert claim(client, "alice").json()["claim"]["id"] == a["claim"]["id"]  # one at a time
    assert claim(client, "alice", 522).status_code == 409
    assert claim(client, "carol", 520).status_code == 409  # taken
    assert claim(client, "carol", 999).status_code == 404


def test_package_shows_prefill_and_never_the_kind(client: TestClient) -> None:
    pkg = claim(client, "alice", 520).json()
    assert pkg["page"] == {
        "page": 520,
        "page_number": "516",
        "width": 100,
        "height": 100,
        "section_titles": ["Title 520"],
    }
    lines = pkg["lines"]
    assert [ln["line_id"] for ln in lines] == ["p520.001", "p520.002", "p520.003"]
    assert [ln["prefill"] for ln in lines] == ["Սկիզբն աւետա֊", "Ս․ Ղուկ․ Բ․ 8․", None]
    assert all(ln["in_package"] and ln["saved"] is None for ln in lines)
    assert "kind" not in str(pkg)
    assert client.get(f"/api/claims/{pkg['claim']['id']}", headers=as_("bob")).status_code == 403


def test_search_pages(client: TestClient) -> None:
    claim(client, "alice", 521)
    assert [p["page"] for p in client.get("/api/pages", headers=as_("bob")).json()] == [
        520,
        521,
        522,
    ]
    assert client.get("/api/pages?q=517", headers=as_("bob")).json() == [
        {"page": 521, "page_number": "517", "section_titles": ["Title 521"], "state": "claimed"}
    ]
    assert [p["page"] for p in client.get("/api/pages?q=title 522", headers=as_("bob")).json()] == [
        522
    ]


def test_image_is_served_to_the_claimant_only(client: TestClient) -> None:
    cid = claim(client, "alice", 520).json()["claim"]["id"]
    r = client.get(f"/api/claims/{cid}/image", headers=as_("alice"))
    assert r.status_code == 200 and r.content == b"\x89PNG fake"
    assert client.get(f"/api/claims/{cid}/image", headers=as_("bob")).status_code == 403


# --- saves ---------------------------------------------------------------------------


def test_save_folds_keeps_raw_and_finishes_the_page(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    r = save(client, "alice", cid, region(521, 1), "Ա.")
    assert r.status_code == 200
    rec = r.json()
    assert (rec["text"], rec["raw_text"], rec["status"], rec["claim_state"]) == (
        "Ա․",
        "Ա.",
        "done",
        "active",
    )
    rec = save(client, "alice", cid, region(521, 2), "", status="illegible").json()
    assert rec["claim_state"] == "done"
    pkg = client.get(f"/api/claims/{cid}", headers=as_("alice")).json()
    assert [ln["saved"]["text"] for ln in pkg["lines"]] == ["Ա․", ""]
    # a done page can still be corrected by its claimant, and isn't served again
    assert save(client, "alice", cid, region(521, 1), "Բ").status_code == 200
    assert (
        client.get(f"/api/claims/{cid}", headers=as_("alice")).json()["lines"][0]["saved"]["text"]
        == "Բ"
    )
    assert claim(client, "bob", 521).status_code == 409


def test_save_refuses_unlisted_characters_unless_marked(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    r = save(client, "alice", cid, region(521, 1), "SoԵց")
    assert r.status_code == 422 and "U+0053 LATIN CAPITAL LETTER S" in r.json()["detail"]
    r = save(client, "alice", cid, region(521, 1), "SoԵց", status="invalid")
    assert r.status_code == 200 and r.json()["text"] == "SoԵց"
    assert save(client, "alice", cid, region(521, 1), "Ա", status="typo").status_code == 422


def test_pativ_goes_to_review(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    assert save(client, "alice", cid, region(521, 1), "Ա՟").json()["needs_review"] is True


def test_a_retried_save_is_stored_once(client: TestClient, pool) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    key = str(uuid.uuid4())
    first = save(client, "alice", cid, region(521, 1), "Ա", client_id=key).json()
    again = save(client, "alice", cid, region(521, 1), "Ա", client_id=key).json()
    assert first == again
    with pool.connection() as c:
        assert c.execute("SELECT count(*) AS n FROM submission").fetchone()["n"] == 1
    assert save(client, "alice", cid, region(521, 2), "Ա", client_id=key).status_code == 409
    assert save(client, "alice", cid, region(521, 1), client_id="nope").status_code == 422


def test_save_checks_claim_and_package(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    assert save(client, "bob", cid, region(521, 1)).status_code == 403
    assert save(client, "alice", cid, region(520, 1)).status_code == 404  # another page
    assert save(client, "alice", cid, "p521/0000000000000000").status_code == 404
    assert save(client, "alice", 9999, region(521, 1)).status_code == 404


# --- Can't Finish, leases, resume --------------------------------------------------------


def test_release_requeues_the_page_for_someone_else(client: TestClient) -> None:
    cid = claim(client, "alice", 522).json()["claim"]["id"]
    save(client, "alice", cid, region(522, 1), "Ա")  # its one line: page 522 is done
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    save(client, "alice", cid, region(521, 1), "Ա")
    assert (
        client.post(f"/api/claims/{cid}/release", headers=as_("alice")).json()["state"]
        == "released"
    )
    assert save(client, "alice", cid, region(521, 2)).status_code == 409
    assert client.post(f"/api/claims/{cid}/release", headers=as_("alice")).status_code == 409
    # front of the queue for others, ahead of 520; not served again to alice
    assert claim(client, "alice").json()["claim"]["page"] == 520
    b = claim(client, "bob").json()
    assert b["claim"]["page"] == 521
    assert all(ln["saved"] is None for ln in b["lines"])  # fresh from the prefill


def test_returning_to_my_released_page_resumes_it(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    save(client, "alice", cid, region(521, 1), "Ա")
    client.post(f"/api/claims/{cid}/release", headers=as_("alice"))
    again = claim(client, "alice", 521).json()
    assert again["claim"]["id"] == cid
    assert again["lines"][0]["saved"]["text"] == "Ա"


def test_a_lapsed_lease(client: TestClient, pool) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    save(client, "alice", cid, region(521, 1), "Ա")
    with pool.connection() as c:
        c.execute(
            "UPDATE claim SET lease_until = now() - interval '1 second' WHERE id = %s", (cid,)
        )
    assert save(client, "alice", cid, region(521, 2)).status_code == 409
    # nobody else claimed it: alice resumes with her lines
    again = claim(client, "alice", 521).json()
    assert again["claim"]["id"] == cid and again["lines"][0]["saved"]["text"] == "Ա"
    assert again["claim"]["state"] == "active"
    # it lapses again and bob takes it over: he starts fresh, alice is told
    with pool.connection() as c:
        c.execute(
            "UPDATE claim SET lease_until = now() - interval '1 second' WHERE id = %s", (cid,)
        )
    b = claim(client, "bob", 521).json()
    assert b["claim"]["id"] != cid and all(ln["saved"] is None for ln in b["lines"])
    me = client.get("/api/me", headers=as_("alice")).json()
    assert me["claim"] is None and "page 521" in me["notice"]


def test_a_save_renews_the_lease(client: TestClient, pool) -> None:
    cid = claim(client, "alice", 520).json()["claim"]["id"]
    with pool.connection() as c:
        c.execute("UPDATE claim SET lease_until = now() + interval '1 hour' WHERE id = %s", (cid,))
    save(client, "alice", cid, region(520, 1), "Ա")
    with pool.connection() as c:
        left = c.execute(
            "SELECT lease_until - now() AS d FROM claim WHERE id = %s", (cid,)
        ).fetchone()["d"]
    assert left > timedelta(days=6)
