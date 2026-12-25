"""The contributor agreement at sign-in (labeler.agreement; Phase 12, "Accounts and
licence"; maintainer, 2026-12-15): the gate on every work route, the record of each
acceptance, a new version asking again, admins never locked out of the admin page, and
the contact address from LABELER_CONTACT_EMAIL only."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from labeler import agreement
from labeler.app import create_app
from labeler.config import TEXTS, Settings
from labeler_fixtures import CONTACT, as_

REPO = Path(__file__).resolve().parents[2]
CURRENT, _ = agreement.version((TEXTS / agreement.AGREEMENT).read_text(encoding="utf-8"))
# Routes a contributor reaches before accepting: who they are, the agreement itself, and
# what needs no sign-in. The admin routes are checked on their own (admins only).
OPEN = {"/api/health", "/api/text-rules", "/api/me", "/api/agreement"}
ADDRESS_LIKE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def add(pool, uid: str, role: str = "contributor", trust: str = "trained") -> int:
    with pool.connection() as c:
        return c.execute(
            "INSERT INTO contributor (uid, first_name, last_name, role, trust) "
            "VALUES (%s, %s, 'Lee', %s, %s) RETURNING id",
            (uid, uid.title(), role, trust),
        ).fetchone()["id"]


def accept(client: TestClient, uid: str, version: int = CURRENT, credit: bool = False):
    return client.post(
        "/api/agreement", json={"version": version, "credit": credit}, headers=as_(uid)
    )


def work_routes(app) -> list[tuple[str, str]]:
    """Every /api/ route but the open ones and the admin ones, as (method, path) with its
    path parameters filled in."""
    out = []
    for r in app.routes:
        path = getattr(r, "path", "")
        if not path.startswith("/api/") or path in OPEN or path.startswith("/api/admin/"):
            continue
        filled = re.sub(r"\{(\w+)\}", lambda m: "1" if m.group(1).endswith("id") else "x", path)
        for method in r.methods - {"HEAD", "OPTIONS"}:
            out.append((method, filled))
    return sorted(out)


# --- the gate --------------------------------------------------------------------------------


def test_a_new_contributor_is_refused_on_every_work_route_until_they_accept(
    client: TestClient, pool
) -> None:
    add(pool, "dora")
    routes = work_routes(client.app)
    assert ("POST", "/api/claims") in routes and ("PUT", "/api/claims/1/lines/x/x") in routes
    assert ("POST", "/api/practice") in routes and ("GET", "/api/progress") in routes
    for method, path in routes:
        r = client.request(method, path, json={}, headers=as_("dora"))
        assert r.status_code == 403, (method, path, r.status_code, r.text)
        assert r.json()["code"] == "agreement-required", (method, path)
    # who they are and the agreement still answer
    me = client.get("/api/me", headers=as_("dora")).json()
    assert me["agreement"] == {
        "version": CURRENT,
        "date": me["agreement"]["date"],
        "accepted": None,
        "agreed_at": None,
        "agreed": False,
        "credit": False,
    }
    shown = client.get("/api/agreement", headers=as_("dora")).json()
    assert shown["agreed"] is False and shown["credit_name"] == "Dora Lee"
    assert "<h2>Contributor agreement: Grabar OCR labeler</h2>" in shown["agreement_html"]
    assert "<h2>Privacy note: Grabar OCR labeler</h2>" in shown["privacy_html"]
    # then they accept, and the work routes open
    assert accept(client, "dora").status_code == 200
    assert client.get("/api/progress", headers=as_("dora")).status_code == 200
    r = client.post("/api/claims", json={}, headers=as_("dora"))
    assert r.status_code == 200 and r.json()["claim"]["page"] == 520


def test_the_agreement_needs_a_sign_in(client: TestClient) -> None:
    assert client.get("/api/agreement").status_code == 401
    assert client.post("/api/agreement", json={"version": 1, "credit": False}).status_code == 401
    assert client.get("/api/agreement", headers=as_("mallory")).status_code == 403


def test_a_contributor_in_practice_accepts_before_practising(client: TestClient, pool) -> None:
    add(pool, "dora", trust="practice")
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.status_code == 403 and r.json()["code"] == "agreement-required"
    accept(client, "dora")
    r = client.post("/api/practice", headers=as_("dora"))
    assert r.json().get("code") != "agreement-required"  # on to practice.start


# --- the record ------------------------------------------------------------------------------


def test_acceptance_records_the_version_and_time_and_logs_id_and_first_name(
    client: TestClient, pool, caplog
) -> None:
    dora = add(pool, "dora")
    before = datetime.now(timezone.utc)
    with caplog.at_level(logging.WARNING, logger="labeler"):
        r = accept(client, "dora", credit=True)
    after = datetime.now(timezone.utc)
    assert r.status_code == 200
    body = r.json()
    assert body["agreed"] is True and body["accepted"] == CURRENT and body["credit"] is True
    with pool.connection() as c:
        rows = c.execute(
            "SELECT contributor, version, agreed_at FROM agreement_acceptance "
            "WHERE contributor = %s",
            (dora,),
        ).fetchall()
        credit = c.execute("SELECT credit FROM contributor WHERE id = %s", (dora,)).fetchone()
    assert [(x["contributor"], x["version"]) for x in rows] == [(dora, CURRENT)]
    assert before <= rows[0]["agreed_at"] <= after
    assert body["agreed_at"] == rows[0]["agreed_at"].isoformat()
    assert credit["credit"] is True
    lines = [json.loads(m) for m in caplog.messages if '"agreement"' in m]
    assert lines == [{"agreement": CURRENT, "contributor": dora, "first_name": "Dora"}]
    # accepting again keeps the first time, changes only the credit choice, logs nothing
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="labeler"):
        again = accept(client, "dora", credit=False).json()
    assert again["agreed_at"] == body["agreed_at"] and again["credit"] is False
    assert not [m for m in caplog.messages if '"agreement"' in m]
    with pool.connection() as c:
        n = c.execute(
            "SELECT count(*) AS n FROM agreement_acceptance WHERE contributor = %s", (dora,)
        ).fetchone()["n"]
    assert n == 1


def test_the_credit_choice_starts_from_the_one_on_record(client: TestClient, pool) -> None:
    add(pool, "dora")
    with pool.connection() as c:
        c.execute("UPDATE contributor SET credit = true WHERE uid = 'dora'")
    assert client.get("/api/me", headers=as_("dora")).json()["agreement"]["credit"] is True


# --- a new version ---------------------------------------------------------------------------


def bumped(tmp_path: Path) -> Path:
    """The committed texts with the agreement one version on."""
    folder = tmp_path / "texts"
    folder.mkdir()
    text = (TEXTS / agreement.AGREEMENT).read_text(encoding="utf-8")
    new = agreement.VERSION_LINE.sub(f"**Version {CURRENT + 1} · 2027-01-01**", text)
    (folder / agreement.AGREEMENT).write_text(new, encoding="utf-8")
    (folder / agreement.PRIVACY).write_text(
        (TEXTS / agreement.PRIVACY).read_text(encoding="utf-8"), encoding="utf-8"
    )
    return folder


def test_a_new_version_asks_everyone_again_and_keeps_the_old_acceptance(
    client: TestClient, pool, seeded: Path, tmp_path: Path
) -> None:
    add(pool, "dora")
    first = accept(client, "dora").json()
    assert client.get("/api/progress", headers=as_("dora")).status_code == 200
    settings = Settings(
        database_url="unused",
        auth="dev",
        images_dir=seeded,
        rate_limits=False,
        texts=bumped(tmp_path),
    )
    v2 = TestClient(create_app(settings, pool=pool))
    for who in ("dora", "alice"):  # alice: the fixture's people, past the current version
        r = v2.get("/api/progress", headers=as_(who))
        assert r.status_code == 403 and r.json()["code"] == "agreement-required"
        assert "changed" in r.json()["detail"]
    me = v2.get("/api/me", headers=as_("dora")).json()["agreement"]
    assert me["version"] == CURRENT + 1 and me["accepted"] == CURRENT and not me["agreed"]
    # the version the screen showed must be the current one
    r = accept(v2, "dora", version=CURRENT)
    assert r.status_code == 409 and f"version {CURRENT + 1}" in r.json()["detail"]
    assert accept(v2, "dora", version=CURRENT + 1).status_code == 200
    assert v2.get("/api/progress", headers=as_("dora")).status_code == 200
    with pool.connection() as c:
        rows = c.execute(
            "SELECT version, agreed_at FROM agreement_acceptance a JOIN contributor p "
            "ON p.id = a.contributor WHERE p.uid = 'dora' ORDER BY version"
        ).fetchall()
    assert [r["version"] for r in rows] == [CURRENT, CURRENT + 1]
    assert rows[0]["agreed_at"].isoformat() == first["agreed_at"]  # kept


# --- admins ----------------------------------------------------------------------------------


def test_an_admin_reaches_the_admin_page_before_accepting(client: TestClient, pool) -> None:
    add(pool, "andy", role="admin")
    dora = add(pool, "dora")
    for path in ("/api/admin/stats?alpha=0.05", "/api/admin/typos", "/api/admin/queue"):
        assert client.get(path, headers=as_("andy")).status_code == 200, path
    # the labeling screen's routes still ask them
    r = client.get("/api/progress", headers=as_("andy"))
    assert r.status_code == 403 and r.json()["code"] == "agreement-required"
    # the admin page shows who accepted what, and the credit choice
    accept(client, "dora", credit=True)
    people = {
        p["id"]: p
        for p in client.get("/api/admin/stats?alpha=0.05", headers=as_("andy")).json()[
            "contributors"
        ]
    }
    assert people[dora]["agreement"]["version"] == CURRENT and people[dora]["credit"] is True
    andy = next(p for p in people.values() if p["first_name"] == "Andy")
    assert andy["agreement"] is None
    # admins only, as before
    assert client.get("/api/admin/stats?alpha=0.05", headers=as_("dora")).status_code == 403


# --- the contact address ---------------------------------------------------------------------


def test_the_contact_address_comes_from_the_environment(pool, monkeypatch) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", "unused")
    monkeypatch.setenv("LABELER_CONTACT_EMAIL", CONTACT)
    monkeypatch.delenv("LABELER_AUTH", raising=False)
    monkeypatch.delenv("LABELER_TEXTS", raising=False)
    settings = Settings.from_env()
    assert settings.contact_email == CONTACT and settings.auth == "firebase"
    texts = agreement.load(settings.texts_dir(), settings.contact_email)
    link = f'<a href="mailto:{CONTACT}">{CONTACT}</a>'
    assert link in texts.agreement and link in texts.privacy
    assert "{contact_email}" not in texts.agreement + texts.privacy


def test_a_deploy_without_the_address_refuses_to_start(pool) -> None:
    with pytest.raises(RuntimeError, match="LABELER_CONTACT_EMAIL isn't set"):
        create_app(Settings(database_url="unused"), pool=pool)
    with pytest.raises(RuntimeError, match="isn't an email address"):
        create_app(Settings(database_url="unused", contact_email="<b>x</b>"), pool=pool)


def test_a_local_run_without_the_address_says_so(client: TestClient) -> None:
    shown = client.get("/api/agreement", headers=as_("alice")).json()
    for html in (shown["agreement_html"], shown["privacy_html"]):
        assert "{contact_email}" not in html
        assert "LABELER_CONTACT_EMAIL isn't set on this local run" in html


def test_the_committed_texts_hold_the_placeholder_and_no_address() -> None:
    for name in (agreement.AGREEMENT, agreement.PRIVACY):
        text = (TEXTS / name).read_text(encoding="utf-8")
        assert "{contact_email}" in text, name
        assert not ADDRESS_LIKE.search(text), name


def test_the_address_in_this_shell_is_in_no_committed_file() -> None:
    """Where LABELER_CONTACT_EMAIL is set (the maintainer's shell), no tracked file holds
    it."""
    address = os.environ.get("LABELER_CONTACT_EMAIL")
    if not address:
        pytest.skip("LABELER_CONTACT_EMAIL isn't set here")
    found = subprocess.run(
        ["git", "-C", str(REPO), "grep", "-l", "-F", address],
        capture_output=True,
        text=True,
    )
    assert found.returncode == 1 and not found.stdout, "the contact address is committed"


# --- the texts -------------------------------------------------------------------------------


def test_the_version_is_the_agreements_own_line() -> None:
    assert agreement.version("x\n\n**Version 3 · 2027-02-03**\n\ny") == (3, "2027-02-03")
    with pytest.raises(ValueError, match="found 0"):
        agreement.version("no version here")
    with pytest.raises(ValueError, match="found 2"):
        agreement.version("**Version 1 · 2026-01-01**\n**Version 2 · 2026-02-01**\n")
    # the privacy note keeps the same form, though only the agreement's version gates
    privacy = (TEXTS / agreement.PRIVACY).read_text(encoding="utf-8")
    assert agreement.version(privacy)[0] >= 1


def test_render_escapes_and_keeps_the_forms_the_texts_use() -> None:
    md = (
        "<!-- a note\n  on two lines -->\n"
        "# Title\n\n"
        "A <script>x</script> & `code`, **bold**: https://example.org/a/b. See the\n"
        "[privacy note](privacy_note.md) and [repo](docs/x.md).\n\n"
        "- one\n  continued\n- two, to:\n  1. first;\n  2. second,\n     wrapped\n\n"
        "| who | sees |\n|---|---|\n| you | **yours** |\n"
    )
    html = agreement.render(md)
    assert "a note" not in html and "<script>" not in html and "&lt;script&gt;" in html
    assert "<h2>Title</h2>" in html and "<code>code</code>" in html
    assert "<strong>bold</strong>" in html
    assert '<a href="https://example.org/a/b" target="_blank" rel="noopener noreferrer">' in html
    assert "</a>. See the" in html  # the full stop stays out of the link
    assert '<a href="#privacy-text">privacy note</a>' in html
    assert " and repo." in html  # a repo path is no link on the screen
    assert (
        "<ul><li>one continued</li><li>two, to:<ol><li>first;</li>"
        "<li>second, wrapped</li></ol></li></ul>"
    ) in html
    assert "<table><thead><tr><th>who</th><th>sees</th></tr></thead>" in html
    assert "<td><strong>yours</strong></td>" in html


def test_bold_stays_out_of_urls_and_code_and_a_numbered_line_is_a_paragraph() -> None:
    html = agreement.render(
        "See https://example.org/a**b**c and `x**y**z`, **bold** [**l**](https://e.org/).\n\n"
        "1915. A year, not a list.\n"
    )
    assert '<a href="https://example.org/a**b**c"' in html
    assert "<code>x**y**z</code>" in html and "<strong>bold</strong>" in html
    assert (
        '<a href="https://e.org/" target="_blank" rel="noopener noreferrer"><strong>l</strong></a>'
        in html
    )
    assert "<p>1915. A year, not a list.</p>" in html and "<ol>" not in html


def test_the_deploy_checks_the_address_as_the_app_does() -> None:
    from labeler_app.deploy import deploy as dp

    assert dp.ADDRESS.pattern == agreement.ADDRESS.pattern  # twins: keep them the same


def test_a_text_without_the_placeholder_is_refused(tmp_path: Path) -> None:
    folder = bumped(tmp_path)
    (folder / agreement.PRIVACY).write_text("**Version 1 · 2026-11-19**\n\nNo contact.\n")
    with pytest.raises(ValueError, match="no {contact_email}"):
        agreement.load(folder, CONTACT)


# --- the screen ------------------------------------------------------------------------------


def test_the_screen_opens_the_agreement_before_anything_and_keeps_refused_saves() -> None:
    web = REPO / "labeler_app" / "web"
    js = (web / "app.js").read_text(encoding="utf-8")
    html = (web / "index.html").read_text(encoding="utf-8")
    assert '<section id="agreement" hidden>' in html
    assert 'for (const s of ["signin", "agreement", "home", "books", "label", "done"])' in js
    home = js.split("\nfunction home(me) {")[1].split("\n}\n")[0]
    # the agreement before the dashboard, for everyone (admins too)
    assert home.index("if (!me.agreement.agreed) return agreementScreen();") < home.index(
        'show("home");'
    )
    # a save refused for the agreement stays queued (not among the rejected saves)
    flush = js.split("\nasync function flush() {")[1].split("\n}\n")[0]
    assert flush.index("if (needsAgreement(r)) return;") < flush.index("await settle(item")
    # "I agree" sends the version shown and the credit choice, then the queued saves
    submit = js.split("\nasync function agreementSubmit(e) {")[1].split("\n}\n")[0]
    assert 'body: { version: AGREEMENT.version, credit: $("agreement-credit").checked }' in submit
    assert submit.index("flush();") < submit.index("await goHome();")


def test_the_refusal_says_only_this_line_is_unsaved_and_what_to_do() -> None:
    """A tab opened before the agreement's deploy shows the reason as is, after "Not
    saved: ", on the line it refused (maintainer, 2026-12-15): it says the lines already
    saved are kept, and to reload, accept and save the line again."""
    for accepted, what in ((None, "is new"), (1, "has changed")):
        with pytest.raises(agreement.AgreementRequired) as e:
            agreement.require({"agreement_version": accepted}, 2)
        reason = str(e.value)
        assert f"agreement {what}" in reason
        assert "Only this line is unsaved; lines already saved are kept" in reason
        assert "Reload the page" in reason and "save this line again" in reason
