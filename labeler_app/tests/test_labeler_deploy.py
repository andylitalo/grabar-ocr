"""The deploy (``labeler_app/deploy/``, Phase 12 "Deploy"): the commands it would run, its
refusals, the sign-in checks, the build folder and the Hosting config. Nothing here
reaches the cloud: every CLI call goes through a fake runner."""

from __future__ import annotations

import json
import re
import socket
import subprocess
from pathlib import Path

import pytest

from labeler_app.deploy import deploy as dp

LABELER_APP = Path(__file__).resolve().parents[1]
REPO = LABELER_APP.parent


class FakeRunner:
    """Answers CLI calls by their first words; records every call."""

    def __init__(self, answers: dict[tuple[str, ...], dp.Result] | None = None) -> None:
        self.answers = answers or {}
        self.calls: list[list[str]] = []
        self.kwargs: list[dict] = []

    def __call__(self, cmd, **kwargs) -> dp.Result:
        self.calls.append(list(cmd))
        self.kwargs.append(kwargs)
        for prefix, result in self.answers.items():
            if tuple(cmd[: len(prefix)]) == prefix:
                return result
        return dp.Result(0, "", "")


OK = dp.Result(0, "", "")
CONTACT = "maintainer@example.invalid"  # made up: LABELER_CONTACT_EMAIL
EXPIRED = dp.Result(
    1,
    "",
    "ERROR: (gcloud.auth.print-access-token) Reauthentication failed. cannot prompt "
    "during non-interactive execution.",
)


# --- sign-ins ----------------------------------------------------------------------------


def test_an_expired_gcloud_login_stops_with_the_login_to_run() -> None:
    runner = FakeRunner({("gcloud", "auth", "print-access-token"): EXPIRED})
    with pytest.raises(dp.LoginExpired, match="gcloud auth login"):
        dp.check_gcloud(runner)


def test_an_expired_firebase_login_stops_with_the_login_to_run() -> None:
    runner = FakeRunner({("firebase", "projects:list"): dp.Result(1, "", "Authentication Error")})
    with pytest.raises(dp.LoginExpired, match="firebase login --reauth"):
        dp.check_firebase(runner)


def test_an_expired_login_exits_2_before_anything_changes(monkeypatch, capsys) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        code = 1 if cmd[:3] == ["gcloud", "auth", "print-access-token"] else 0
        return subprocess.CompletedProcess(cmd, code, "", EXPIRED.stderr)

    monkeypatch.setattr(dp.subprocess, "run", fake_run)
    monkeypatch.delenv("LABELER_AUTH", raising=False)
    monkeypatch.setenv("LABELER_CONTACT_EMAIL", CONTACT)  # app's own check passes
    for argv in (
        ["app"],
        ["hosting"],
        ["check"],
        ["all"],
        ["images", "b", "d"],
        ["db", "--", "init-db"],
    ):
        assert dp.main(argv) == 2, argv
        assert "gcloud auth login" in capsys.readouterr().err
    # the login check is all that ran
    assert calls and all(c[:3] == ["gcloud", "auth", "print-access-token"] for c in calls)


# --- the commit and the build folder -------------------------------------------------------


def _git_runner(
    *, git_dir: str, common: str, status: str = "", head: str = "a" * 40, main: str = "a" * 40
) -> FakeRunner:
    def answer(cmd, **kwargs) -> dp.Result:
        args = cmd[3:]
        if args[:2] == ["rev-parse", "--absolute-git-dir"]:
            return dp.Result(0, git_dir + "\n", "")
        if args[:1] == ["rev-parse"] and "--git-common-dir" in args:
            return dp.Result(0, common + "\n", "")
        if args[:1] == ["status"]:
            return dp.Result(0, status, "")
        if args == ["rev-parse", "HEAD"]:
            return dp.Result(0, head + "\n", "")
        if args == ["rev-parse", "origin/main"]:
            return dp.Result(0, main + "\n", "")
        return OK

    return answer


def test_only_merged_code_from_the_main_checkout_is_deployed() -> None:
    main = dict(git_dir="/r/.git", common="/r/.git")
    assert dp.releasable_commit(runner=_git_runner(**main)) == "a" * 40
    with pytest.raises(dp.DeployError, match="linked worktree"):
        dp.releasable_commit(runner=_git_runner(git_dir="/r/.git/worktrees/x", common="/r/.git"))
    with pytest.raises(dp.DeployError, match="uncommitted"):
        dp.releasable_commit(runner=_git_runner(**main, status=" M labeler_app/web/app.js\n"))
    with pytest.raises(dp.DeployError, match="isn't origin/main"):
        dp.releasable_commit(runner=_git_runner(**main, head="b" * 40))


def test_the_build_folder_holds_the_labeler_and_nothing_else(tmp_path: Path) -> None:
    head = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    ctx = dp.stage_context(head, tmp_path / "ctx", repo=REPO)
    top = sorted(p.name for p in ctx.iterdir())
    assert top == ["Dockerfile", "books", "data", "docs", "grabar_shared", "labeler_app",
                   "pyproject.toml", "uv.lock"]
    # the registry alone: no book's rules (the container runs no pipeline)
    assert [p.name for p in (ctx / "books").iterdir()] == ["books.toml"]
    assert sorted(p.name for p in (ctx / "labeler_app").iterdir()) == ["pyproject.toml", "src"]
    assert [p.name for p in (ctx / "data").iterdir()] == ["audit"]  # the plans, nothing else
    assert (ctx / "data/audit/review-2026-cycle1.json").is_file()
    assert [p.name for p in (ctx / "docs").iterdir()] == ["labeler"]  # the two texts only
    assert sorted(p.name for p in (ctx / "docs/labeler").iterdir()) == [
        "contributor_agreement.md",
        "privacy_note.md",
    ]
    assert (ctx / "labeler_app/src/labeler/schema.sql").is_file()
    committed = subprocess.run(
        ["git", "-C", str(REPO), "show", f"{head}:labeler_app/deploy/Dockerfile"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert (ctx / "Dockerfile").read_text() == committed  # the commit's, not the tree's


def test_hosting_is_deployed_from_the_commit_not_the_tree(tmp_path: Path) -> None:
    head = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    folder = dp.stage_hosting(head, tmp_path)
    assert folder == tmp_path / "labeler_app"
    assert sorted(p.name for p in folder.iterdir()) == [".firebaserc", "firebase.json", "web"]
    assert (folder / "web/index.html").is_file() and (folder / "web/auth.js").is_file()
    assert (folder / "web/fonts/OFL.txt").is_file()  # subfolders ship too


def test_the_container_installs_only_the_labeler() -> None:
    docker = (LABELER_APP / "deploy/Dockerfile").read_text()
    assert "uv sync --frozen --package grabar-labeler --no-dev --no-editable" in docker
    assert "FROM python:3.12-slim" in docker
    assert "labeler.app:create_app --factory" in docker
    # the accuracy panel's audit plans, where Settings finds them
    assert "COPY --from=build /src/data/audit /plans" in docker
    assert "LABELER_AUDIT_PLANS=/plans" in docker
    # the agreement and privacy note, where Settings finds them
    assert "COPY --from=build /src/docs/labeler /texts" in docker
    assert "LABELER_TEXTS=/texts" in docker
    # the book registry, where grabar_shared.catalogue finds it
    assert "COPY --from=build /src/books/books.toml /books/books.toml" in docker
    assert "GRABAR_BOOKS_REGISTRY=/books/books.toml" in docker


# --- Cloud Run -----------------------------------------------------------------------------


def test_the_deploy_command_carries_the_recorded_settings(tmp_path: Path) -> None:
    cmd = dp.run_deploy_cmd(tmp_path / "ctx", tmp_path / "env.yaml", "c" * 40)
    assert cmd[:4] == ["gcloud", "run", "deploy", "labeler"]
    for flag in (
        "--project=grabar-ocr",
        "--region=us-central1",
        "--no-invoker-iam-check",
        "--cpu=1",
        "--memory=512Mi",
        "--min-instances=0",
        "--max-instances=2",
        "--service-account=labeler-run@grabar-ocr.iam.gserviceaccount.com",
        "--build-service-account=projects/grabar-ocr/serviceAccounts/"
        "labeler-build@grabar-ocr.iam.gserviceaccount.com",
        "--add-cloudsql-instances=grabar-ocr:us-central1:labeler-db",
        "--set-secrets=PGPASSWORD=labeler-db-password:latest",
        f"--labels=commit={'c' * 40}",
    ):
        assert flag in cmd, flag


def test_the_service_settings_name_no_password() -> None:
    env = dp.env_vars({"LABELER_CONTACT_EMAIL": CONTACT})
    assert env["LABELER_AUTH"] == "firebase"
    assert env["LABELER_DATABASE_URL"] == (
        "postgresql://labeler@/labeler?host=/cloudsql/grabar-ocr:us-central1:labeler-db"
    )
    assert "PGPASSWORD" not in env and ":" not in env["LABELER_DATABASE_URL"].split("@")[0][13:]
    assert "LABELER_WEB_DIR" not in env  # Hosting serves the screen; run.app serves none
    assert env["LABELER_IMAGES_BUCKET"] == dp.BUCKET and "LABELER_IMAGES_DIR" not in env
    assert env["LABELER_CONTACT_EMAIL"] == CONTACT  # from the deploying shell


@pytest.mark.parametrize("value", [None, "", "  ", "not an address", "a@b", "a@b@c", "<a@b.c>"])
def test_the_deploy_stops_without_a_contact_address(value, monkeypatch, capsys) -> None:
    environ = {} if value is None else {"LABELER_CONTACT_EMAIL": value}
    with pytest.raises(dp.DeployError, match="LABELER_CONTACT_EMAIL isn't"):
        dp.env_vars(environ)
    # before any gcloud call, dry run or not
    if value is None:
        monkeypatch.delenv("LABELER_CONTACT_EMAIL", raising=False)
    else:
        monkeypatch.setenv("LABELER_CONTACT_EMAIL", value)
    runner = FakeRunner()
    with pytest.raises(dp.DeployError):
        dp.deploy_app(dry_run=True, runner=runner)
    assert runner.calls == []


def test_a_dry_run_builds_the_folder_and_deploys_nothing(monkeypatch, capsys) -> None:
    monkeypatch.setenv("LABELER_CONTACT_EMAIL", CONTACT)
    runner = FakeRunner()
    monkeypatch.setattr(dp, "releasable_commit", lambda runner: "d" * 40)
    monkeypatch.setattr(dp, "stage_context", lambda sha, dest: dest)
    dp.deploy_app(dry_run=True, runner=runner)
    assert not [c for c in runner.calls if c[:3] == ["gcloud", "run", "deploy"]]
    out = capsys.readouterr()
    assert "gcloud run deploy labeler" in out.out
    assert CONTACT not in out.out + out.err  # the address is never printed


def test_hosting_runs_firebase_in_the_staged_folder(monkeypatch, tmp_path) -> None:
    runner = FakeRunner({("gcloud", "run", "services", "describe"): dp.Result(0, "https://r", "")})
    monkeypatch.setattr(dp, "releasable_commit", lambda runner: "e" * 40)
    staged = tmp_path / "labeler_app"
    monkeypatch.setattr(dp, "stage_hosting", lambda sha, dest: staged)
    dp.deploy_hosting(runner=runner)
    (i,) = [i for i, c in enumerate(runner.calls) if c[:2] == ["firebase", "deploy"]]
    assert runner.kwargs[i]["cwd"] == staged


def test_hosting_waits_for_the_service(monkeypatch) -> None:
    runner = FakeRunner({("gcloud", "run", "services", "describe"): dp.Result(1, "", "not found")})
    monkeypatch.setattr(dp, "releasable_commit", lambda runner: "e" * 40)
    with pytest.raises(dp.DeployError, match="run `app` first"):
        dp.deploy_hosting(runner=runner)
    assert not [c for c in runner.calls if c[:2] == ["firebase", "deploy"]]


# --- smoke checks --------------------------------------------------------------------------


def _js(body: bytes, **headers: str) -> dp.Response:
    h = {"content-type": "text/javascript; charset=utf-8", "x-content-type-options": "nosniff"}
    return dp.Response(200, {**h, **headers}, body)


def _site(**over):
    good = {
        "/api/health": dp.Response(200, {"cache-control": "no-store"}, b'{"ok":true}'),
        "/api/me": dp.Response(401, {}, b'{"detail":"sign in"}'),
        "/api/admin/stats": dp.Response(401, {}, b'{"detail":"sign in"}'),
        "/api/agreement": dp.Response(401, {}, b'{"detail":"sign in"}'),
        "/": dp.Response(
            200,
            {"content-security-policy": "default-src 'self'"},
            b'<!DOCTYPE html><script type="module" src="app.js"></script>',
        ),
        "/admin.html": dp.Response(
            200,
            {"content-security-policy": "default-src 'self'"},
            b'<!DOCTYPE html><script type="module" src="admin.js"></script>',
        ),
        "/app.js": _js(b'import { setup } from "./auth.js";\nimport { marked } from "./marks.js";'),
        "/admin.js": _js(b'import { setup } from "./auth.js";'),
        "/auth.js": _js(b"const fa = await import(`${SDK}/firebase-auth.js`);"),
        "/marks.js": _js(b"export function marked() {}"),
        "/__/firebase/init.json": dp.Response(
            200,
            {},
            b'{"projectId":"grabar-ocr","apiKey":"k","authDomain":"grabar-ocr.firebaseapp.com"}',
        ),
    }
    good.update(over)

    def get(url, headers=None):
        path = "/" + url.split("/", 3)[3] if url.count("/") >= 3 else "/"
        get.urls.append(url)
        return good.get(path, dp.Response(404, {}, b"not found"))

    get.urls = []
    return get


def test_smoke_passes_on_a_good_deploy() -> None:
    assert dp.smoke("https://h", "https://r.run.app", _site()) == []


def test_smoke_catches_an_open_route_a_missing_header_and_a_bad_config() -> None:
    bad = dp.smoke(
        "https://h",
        None,
        _site(
            **{
                "/api/me": dp.Response(200, {}, b"{}"),
                "/api/health": dp.Response(200, {}, b'{"ok":true}'),
                "/__/firebase/init.json": dp.Response(404, {}, b"<html>not found</html>"),
            }
        ),
    )
    assert any("/api/me unsigned: 200" in b for b in bad)
    assert any("Cache-Control" in b for b in bad)
    assert any("init.json" in b for b in bad)


def test_smoke_checks_the_admin_page_and_its_route() -> None:
    bad = dp.smoke(
        "https://h",
        None,
        _site(
            **{
                "/api/admin/stats": dp.Response(200, {}, b"{}"),
                "/admin.html": dp.Response(404, {}, b"not found"),
            }
        ),
    )
    assert any("/api/admin/stats unsigned: 200" in b for b in bad)
    assert any("/admin.html: 404, CSP missing" in b for b in bad)


def test_smoke_fetches_every_module_the_pages_load() -> None:
    """The modules come from the pages' <script src> and each module's imports; the
    Firebase SDK, on another host, isn't fetched."""
    get = _site()
    assert dp.smoke("https://h", None, get) == []
    js = [u for u in get.urls if u.endswith(".js")]
    assert js == ["https://h/app.js", "https://h/admin.js", "https://h/auth.js", "https://h/marks.js"]


def test_smoke_catches_a_module_missing_mistyped_or_sniffable() -> None:
    bad = dp.smoke(
        "https://h",
        None,
        _site(
            **{
                "/marks.js": dp.Response(404, {"x-content-type-options": "nosniff"}, b""),
                "/auth.js": _js(b"", **{"content-type": "text/html"}),
                "/admin.js": _js(b"", **{"x-content-type-options": ""}),
            }
        ),
    )
    assert bad == [
        "https://h/admin.js: X-Content-Type-Options ''",
        "https://h/auth.js: 200, content type 'text/html'",
        "https://h/marks.js: 404, content type 'missing'",
    ]


def test_smoke_fails_a_page_that_names_no_module() -> None:
    page = dp.Response(200, {"content-security-policy": "x"}, b"<!DOCTYPE html>")
    bad = dp.smoke("https://h", None, _site(**{"/admin.html": page}))
    assert bad == ["https://h/admin.html: no <script src> found"]


def test_smoke_needs_the_web_apps_keys_in_init_json() -> None:
    """A site not linked to the labeler-web app serves init.json without them."""
    unlinked = dp.Response(200, {}, b'{"projectId":"grabar-ocr"}')
    bad = dp.smoke("https://h", None, _site(**{"/__/firebase/init.json": unlinked}))
    assert any("init.json" in b for b in bad)


def test_run_smoke_checks_the_login_then_needs_the_service_url() -> None:
    expired = FakeRunner({("gcloud", "auth", "print-access-token"): EXPIRED})
    with pytest.raises(dp.LoginExpired):
        dp.run_smoke(expired, _site())
    assert len(expired.calls) == 1
    missing = FakeRunner({("gcloud", "run", "services", "describe"): dp.Result(1, "", "NOT_FOUND")})
    with pytest.raises(dp.DeployError, match="no URL"):
        dp.run_smoke(missing, _site())
    good = FakeRunner({("gcloud", "run", "services", "describe"): dp.Result(0, "https://r\n", "")})
    dp.run_smoke(good, _site())
    broken = _site(**{"/api/me": dp.Response(200, {}, b"{}")})
    with pytest.raises(dp.DeployError, match="smoke checks failed"):
        dp.run_smoke(good, broken)


# --- the cloud database from the Mac --------------------------------------------------------


@pytest.mark.parametrize(
    "args,env,match",
    [
        ([], {}, "name a labeler.cli command"),
        (["dev-db", "runs/x"], {}, "local Postgres"),
        (["load", "b", "--dev-seed"], {}, "local databases only"),
        (["init-db"], {"LABELER_AUTH": "dev"}, "unset it"),
    ],
)
def test_db_refuses_dev_data(args, env, match) -> None:
    with pytest.raises(dp.DeployError, match=match):
        dp.refuse_dev(args, env)


def test_db_runs_the_cli_through_the_proxy_with_the_secret() -> None:
    dp.refuse_dev(["load", "bundle", "--seed", "seed.json"], {})
    env = dp.cli_env("s3cret", environ={"LABELER_AUTH": "firebase", "HOME": "/h"})
    assert env["LABELER_DATABASE_URL"] == "postgresql://labeler@127.0.0.1:5434/labeler"
    assert env["PGPASSWORD"] == "s3cret" and "LABELER_AUTH" not in env and env["HOME"] == "/h"
    cmd = dp.proxy_cmd()
    assert cmd[0] == "cloud-sql-proxy" and "--gcloud-auth" in cmd
    assert cmd[-1] == "grabar-ocr:us-central1:labeler-db"


def test_a_taken_proxy_port_is_refused(monkeypatch) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert not dp.port_free(s.getsockname()[1])
    monkeypatch.setattr(dp, "port_free", lambda port: False)
    monkeypatch.setattr(dp.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.delenv("LABELER_AUTH", raising=False)
    runner = FakeRunner()
    with pytest.raises(dp.DeployError, match="5434 is taken"):
        dp.db(["init-db"], runner)
    assert not [c for c in runner.calls if c[:2] == ["gcloud", "secrets"]]


# --- page images ---------------------------------------------------------------------------


def test_the_images_are_the_ones_the_bundle_names(tmp_path: Path) -> None:
    for page in (520, 497):
        header = {"format": "labeler-seed", "version": 3, "image": f"page_{page}/render.png"}
        (tmp_path / f"page_{page}.jsonl").write_text(json.dumps(header) + "\n{}\n")
    assert dp.bundle_images(tmp_path) == ["page_497/render.png", "page_520/render.png"]


def test_an_object_that_differs_is_reported_never_replaced() -> None:
    local = {"a/render.png": "x", "b/render.png": "y", "c/render.png": "z"}
    remote = {"a/render.png": "x", "b/render.png": "other"}
    assert dp.compare_objects(local, remote) == (["c/render.png"], ["b/render.png"])


def test_uploads_are_create_only_with_the_cache_header() -> None:
    cmd = dp.upload_cmd(["/tmp/x/page_520"])
    assert "--no-clobber" in cmd and "--cache-control=private, max-age=3600" in cmd
    assert cmd[-2:] == ["gs://grabar-ocr-labeler-images/", "--project=grabar-ocr"]


def test_md5_is_base64_as_gcs_reports_it(tmp_path: Path) -> None:
    f = tmp_path / "f"
    f.write_bytes(b"hello")
    assert dp.md5_b64(f) == "XUFAKrxLKna5cZ2REBfFkg=="


# --- Firebase Hosting ------------------------------------------------------------------------


def test_hosting_serves_the_screen_and_rewrites_the_api() -> None:
    cfg = json.loads((LABELER_APP / "firebase.json").read_text())["hosting"]
    assert cfg["site"] == "grabar-ocr"
    assert (LABELER_APP / cfg["public"] / "index.html").is_file()
    assert cfg["rewrites"] == [
        {"source": "/api/**", "run": {"serviceId": "labeler", "region": "us-central1"}}
    ]
    rule, fonts = cfg["headers"]
    # our files only: never Firebase's pages under /__/ (the password-reset page's scripts)
    served = re.compile(rule["regex"])
    web = LABELER_APP / cfg["public"]
    ours = ["/" + p.relative_to(web).as_posix() for p in web.rglob("*") if p.is_file()]
    assert "/index.html" in ours
    for path in ["/", *ours]:
        assert served.match(path) or path.startswith("/fonts/"), path
    # the bundled font: its file name carries its version, so it is cached for good
    assert fonts["source"] == "/fonts/**"
    assert {h["key"]: h["value"] for h in fonts["headers"]}["Cache-Control"] == (
        "public, max-age=31536000, immutable"
    )
    assert any(p.startswith("/fonts/") and p.endswith(".woff2") for p in ours)
    for path in ("/__/auth/action", "/__/auth/handler", "/__/firebase/init.json", "/api/me"):
        assert not served.match(path), path
    headers = {h["key"]: h["value"] for h in rule["headers"]}
    csp = headers["Content-Security-Policy"]
    sdk = (LABELER_APP / "web/auth.js").read_text().split('const SDK = "')[1].split('"')[0]
    assert sdk.startswith("https://www.gstatic.com/firebasejs/")
    assert "https://www.gstatic.com/firebasejs/" in csp
    assert "https://identitytoolkit.googleapis.com" in csp
    assert "https://securetoken.googleapis.com" in csp
    assert "frame-ancestors 'none'" in csp
    assert "font-src 'self';" in csp
    # signed page-image URLs load as images from the bucket's path, nothing wider
    img = next(d for d in csp.split("; ") if d.startswith("img-src"))
    assert img == "img-src 'self' blob: https://storage.googleapis.com/grabar-ocr-labeler-images/"
    connect = next(d for d in csp.split("; ") if d.startswith("connect-src"))
    assert "storage.googleapis.com" not in connect
    assert json.loads((LABELER_APP / ".firebaserc").read_text())["projects"]["default"] == (
        "grabar-ocr"
    )


def test_the_screen_fits_a_phone_without_inline_styles() -> None:
    """Without a viewport tag iOS Safari lays the page out 980 px wide; with it the page
    takes the phone's width, and the rows that would overflow it wrap. Styles live in
    app.css only: the CSP's style-src 'self' blocks style attributes and <style>
    elements (it allows ``.style.`` from a script, but the screen keeps none)."""
    web = LABELER_APP / "web"
    html = (web / "index.html").read_text()
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    assert "style=" not in html and "<style" not in html
    for js in ("app.js", "auth.js", "marks.js", "lines.js", "admin.js", "chrome.js", "accuracy.js"):
        src = (web / js).read_text()
        for inline in ("style=", ".style.", '"style"', "cssText"):
            assert inline not in src, (js, inline)
    rules = {
        sel.strip(): body
        for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", (web / "app.css").read_text())
    }
    assert "flex-wrap: wrap" in rules["header"]
    assert "flex-wrap: wrap" in rules[".bar, .buttons"]
    assert "min-width: 0" in rules["#text"]


def test_the_screen_commits_no_firebase_config() -> None:
    for f in (LABELER_APP / "web").rglob("*"):
        if f.is_file():
            assert b"AIza" not in f.read_bytes(), f  # the web config comes from init.json


def test_a_local_run_has_no_firebase_config(client) -> None:
    """Locally the screen finds no /__/firebase/init.json and offers the dev sign-in."""
    assert client.get("/__/firebase/init.json").status_code == 404
    r = client.get("/auth.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
