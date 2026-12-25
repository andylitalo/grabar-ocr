"""The labeler's API: sign-in, claims, packages, saves (docs/phase_12_hosted_labeler.md,
"Claims" and "The labeling screen")."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from labeler_fixtures import CONTACT, as_, region, texts

from labeler import auth
from labeler import app as app_mod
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
    me = client.get("/api/me", headers=as_("alice")).json()
    assert me == {
        "first_name": "Alice",
        "role": "contributor",
        "book": "tonatsoyts",  # the one book loaded: no picker
        "books": [{"id": "tonatsoyts", "title": "Տօնացոյց"}],
        "trust": "trained",
        "practice": None,
        "verification": None,  # not provisional (labeler.practice.verification)
        "paused_practice": [],  # no practice page kept on another book (BA-11)
        "claim": None,
        "notice": None,
        "agreement": me["agreement"],
    }
    assert me["agreement"]["agreed"] is True  # the fixture's people accepted it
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
    client = TestClient(
        create_app(Settings(database_url="unused", contact_email=CONTACT), pool=pool)
    )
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


def test_package_shows_the_readings_and_never_the_kind(client: TestClient) -> None:
    pkg = claim(client, "alice", 520).json()
    assert pkg["page"] == {
        "book": "tonatsoyts",
        "page": 520,
        "page_number": "516",
        "width": 100,
        "height": 100,
        "section_titles": ["Title 520"],
    }
    lines = pkg["lines"]
    assert [ln["line_id"] for ln in lines] == ["p520.001", "p520.002", "p520.003"]
    # no stored readings here: the prefill is the one option; a line with none is typed
    assert [texts(ln) for ln in lines] == [["Սկիզբն աւետա֊"], ["Ս․ Ղուկ․ Բ․ 8․"], []]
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
        {"book": "tonatsoyts", "page": 521, "page_number": "517",
         "section_titles": ["Title 521"], "state": "claimed"}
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


# --- review fixes: commit timing, validation, leases, pass B ---------------------------------


def test_the_transaction_commits_before_the_response_starts(pool, seeded, monkeypatch) -> None:
    """A 200 means the save is in the database: the request's transaction commits before
    the response starts (Depends(scope="function"))."""
    import contextlib

    events: list[str] = []
    real = pool.connection

    @contextlib.contextmanager
    def connection(*a, **k):
        with real(*a, **k) as c:
            yield c
        events.append("committed")

    monkeypatch.setattr(pool, "connection", connection)
    monkeypatch.delenv("K_SERVICE", raising=False)
    app = create_app(Settings(database_url="unused", auth="dev"), pool=pool)

    async def outer(scope, receive, send):
        async def send2(m):
            if m["type"] == "http.response.start":
                events.append("response")
            await send(m)

        await app(scope, receive, send2)

    c = TestClient(outer)
    r = c.post("/api/claims", json={"page": 521}, headers=as_("alice"))
    assert r.status_code == 200
    assert events == ["committed", "response"]
    events.clear()
    r = save(c, "alice", r.json()["claim"]["id"], region(521, 1), "Ա")
    assert r.status_code == 200 and events == ["committed", "response"]


def test_save_request_is_validated(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    url = f"/api/claims/{cid}/lines/{region(521, 1)}"
    key = str(uuid.uuid4())
    for body in (
        {"client_id": key, "status": "done"},  # neither text nor a key
        {"client_id": key, "text": "Ա", "key": "x"},  # both
        {"client_id": key, "text": "Ա", "status": "fine"},
        {"client_id": key, "text": "Ա", "status": "done", "seconds": -1},
    ):
        assert client.put(url, json=body, headers=as_("alice")).status_code == 422
    r = client.put(
        url,
        content=f'{{"client_id": "{key}", "text": "Ա", "status": "done", ' '"seconds": NaN}',
        headers={**as_("alice"), "content-type": "application/json"},
    )
    assert r.status_code == 422
    r = save(client, "alice", cid, region(521, 1), "  ")
    assert r.status_code == 422 and "empty" in r.json()["detail"]
    assert save(client, "alice", cid, region(521, 1), "", status="illegible").status_code == 200


@pytest.mark.parametrize(
    "model,field,cap,rest",
    [
        (app_mod.SaveRequest, "text", app_mod.LINE_MAX, {"client_id": "x"}),
        (app_mod.PickRequest, "text", app_mod.LINE_MAX, {"client_id": "x"}),
        (app_mod.ReportRequest, "text", app_mod.LINE_MAX, {"region": "r"}),
        (app_mod.TrustRequest, "note", app_mod.NOTE_MAX, {"trust": "paused"}),
    ],
)
def test_free_text_is_capped(model, field, cap, rest) -> None:
    """A line's text (a save, a practice save, a decision, a report) and a trust note have
    a length cap: at it is accepted, over it refused."""
    assert getattr(model(**rest, **{field: "Ա" * cap}), field) == "Ա" * cap
    with pytest.raises(ValueError, match=f"at most {cap} characters"):
        model(**rest, **{field: "Ա" * (cap + 1)})


def test_a_line_over_the_cap_is_a_422_that_says_so(client: TestClient) -> None:
    cid = claim(client, "alice", 521).json()["claim"]["id"]
    reg = region(521, 1)
    assert save(client, "alice", cid, reg, "Ա" * app_mod.LINE_MAX).status_code == 200
    r = save(client, "alice", cid, reg, "Ա" * (app_mod.LINE_MAX + 1))
    assert r.status_code == 422
    assert r.json()["detail"] == f"text: String should have at most {app_mod.LINE_MAX} characters"
    body = {"region": region(521, 2), "text": "Ա" * (app_mod.LINE_MAX + 1)}
    r = client.post(f"/api/claims/{cid}/reports", json=body, headers=as_("alice"))
    assert r.status_code == 422 and "at most" in r.json()["detail"]


def test_a_client_id_is_only_the_senders(client: TestClient) -> None:
    a = claim(client, "alice", 521).json()["claim"]["id"]
    key = str(uuid.uuid4())
    assert save(client, "alice", a, region(521, 1), client_id=key).status_code == 200
    assert save(client, "bob", a, region(521, 1), client_id=key).status_code == 409


def test_a_done_page_is_frozen_once_pass_b_claims_it(client: TestClient, pool) -> None:
    cid = claim(client, "alice", 522).json()["claim"]["id"]
    assert save(client, "alice", cid, region(522, 1), "Ա").json()["claim_state"] == "done"
    assert save(client, "alice", cid, region(522, 1), "Բ").status_code == 200
    with pool.connection() as c:
        bob = c.execute("SELECT id FROM contributor WHERE uid = 'bob'").fetchone()["id"]
        c.execute(
            "INSERT INTO claim (book, page, pass, contributor, lease_until) "
            "VALUES ('tonatsoyts', 522, 'B', %s, now() + interval '1 day')",
            (bob,),
        )
    r = save(client, "alice", cid, region(522, 1), "Գ")
    assert r.status_code == 409 and "pass B" in r.json()["detail"]


def _lease_left(pool, cid: int) -> timedelta:
    with pool.connection() as c:
        return c.execute(
            "SELECT lease_until - now() AS d FROM claim WHERE id = %s", (cid,)
        ).fetchone()["d"]


def _shorten(pool, cid: int) -> None:
    with pool.connection() as c:
        c.execute("UPDATE claim SET lease_until = now() + interval '1 hour' WHERE id = %s", (cid,))


def test_opening_or_reclaiming_a_page_renews_the_lease(client: TestClient, pool) -> None:
    cid = claim(client, "alice", 520).json()["claim"]["id"]
    _shorten(pool, cid)
    client.get(f"/api/claims/{cid}", headers=as_("alice"))
    assert _lease_left(pool, cid) > timedelta(days=6)
    _shorten(pool, cid)
    assert claim(client, "alice").json()["claim"]["id"] == cid
    assert _lease_left(pool, cid) > timedelta(days=6)


def test_retired_lines_leave_the_package(client: TestClient, pool) -> None:
    from labeler import claims as cl

    cid = claim(client, "alice", 521).json()["claim"]["id"]
    save(client, "alice", cid, region(521, 1), "Ա")
    with pool.connection() as c:
        cl.retire_region(c, region(521, 2))
    pkg = client.get(f"/api/claims/{cid}", headers=as_("alice")).json()
    assert [ln["region"] for ln in pkg["lines"]] == [region(521, 1)]
    # only live lines count: the one live line is saved, so the next save finishes the page
    assert save(client, "alice", cid, region(521, 1), "Բ").json()["claim_state"] == "done"


def test_resume_drops_retired_lines(client: TestClient, pool) -> None:
    from labeler import claims as cl

    cid = claim(client, "alice", 521).json()["claim"]["id"]
    client.post(f"/api/claims/{cid}/release", headers=as_("alice"))
    with pool.connection() as c:
        cl.retire_region(c, region(521, 2))
    again = claim(client, "alice", 521).json()
    assert again["claim"]["id"] == cid
    assert [ln["region"] for ln in again["lines"]] == [region(521, 1)]
    assert save(client, "alice", cid, region(521, 1), "Ա").json()["claim_state"] == "done"


def test_google_certs_are_cached_until_max_age() -> None:
    calls: list[str] = []
    now = [0.0]

    class Resp:
        def __init__(self, status: int, cc: str) -> None:
            self.status, self.headers, self.data = status, {"cache-control": cc}, b"{}"

    answers = {
        "https://certs": (200, "public, max-age=100"),
        "https://nocache": (200, "no-store"),
        "https://error": (500, "max-age=100"),
    }

    def inner(url, method="GET", **kw):
        calls.append(method)
        return Resp(*answers[url])

    t = auth.CachingRequest(inner, clock=lambda: now[0])
    t("https://certs")
    t("https://certs")
    assert calls == ["GET"]
    now[0] = 101
    t("https://certs")
    assert calls == ["GET", "GET"]
    t("https://certs", method="POST")
    assert calls == ["GET", "GET", "POST"]
    calls.clear()
    for url in ("https://nocache", "https://nocache", "https://error", "https://error"):
        t(url)
    assert calls == ["GET"] * 4  # no max-age, or not a 200: never cached


def test_the_test_database_must_be_a_throwaway(pg_url: str, monkeypatch) -> None:
    import os

    from conftest import _refuse_unless_throwaway

    if not os.environ.get("LABELER_TEST_DATABASE_URL"):  # pgserver's database is "postgres"
        with pytest.raises(pytest.fail.Exception, match="_test"):
            _refuse_unless_throwaway(pg_url)
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    with pytest.raises(pytest.fail.Exception, match="LABELER_DATABASE_URL"):
        _refuse_unless_throwaway(pg_url)
