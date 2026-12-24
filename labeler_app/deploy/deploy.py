"""Deploy the labeler, and reach its cloud database from the Mac (docs/phase_12_hosted_labeler.md,
"Deploy"). Run from the main checkout, in the root env::

    uv run --extra dev python -m labeler_app.deploy.deploy check     # logins and resources
    uv run --extra dev python -m labeler_app.deploy.deploy app       # Cloud Run, from origin/main
    uv run --extra dev python -m labeler_app.deploy.deploy hosting   # the screen, and the /api rewrite
    uv run --extra dev python -m labeler_app.deploy.deploy all       # app, hosting, then the smoke checks
    uv run --extra dev python -m labeler_app.deploy.deploy smoke     # the smoke checks alone
    uv run --extra dev python -m labeler_app.deploy.deploy images BUNDLE IMAGES_DIR
    uv run --extra dev python -m labeler_app.deploy.deploy db -- init-db   # any labeler.cli command

``app`` and ``hosting`` take ``--dry-run`` (print the commands, change nothing). ``app``
needs ``LABELER_CONTACT_EMAIL`` in the deploying shell (the maintainer's address, which the
contributor agreement and privacy note show; never committed or printed) and stops before
anything else without it.

Every command first checks the CLI sign-ins it needs: ``gcloud`` and ``firebase`` logins
last about a day (the Workspace's session length; Phase 12, "Infrastructure smoke test"),
and fail non-interactively after that. An expired one stops the command before it changes
anything, with the login to run (exit 2). Every gcloud command names the project: the
Mac's default gcloud project is another one.

``db`` starts the Cloud SQL Auth Proxy with the maintainer's own gcloud login
(``--gcloud-auth``: Application Default Credentials impersonate the OCR outputs account,
which has no Cloud SQL role), reads the database password from Secret Manager into
``PGPASSWORD``, and runs ``python -m labeler.cli`` against it. It refuses ``dev-db``,
``--dev-seed`` and ``LABELER_AUTH=dev``: dev data in the cloud database would stop the
service from starting (``labeler.app.refuse_dev_data``).

The one-time setup (service accounts, the instance, the secret, the bucket, alerts) is in
the doc's "Deploy" section; this script only reads those resources.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

PROJECT = "grabar-ocr"
REGION = "us-central1"
SERVICE = "labeler"
INSTANCE = "labeler-db"
CONNECTION = f"{PROJECT}:{REGION}:{INSTANCE}"
DB_NAME = DB_USER = "labeler"
SECRET = "labeler-db-password"
BUCKET = "grabar-ocr-labeler-images"
IMAGE_CACHE = "private, max-age=3600"  # each page image's Cache-Control in the bucket
RUN_SA = f"labeler-run@{PROJECT}.iam.gserviceaccount.com"
BUILD_SA = f"labeler-build@{PROJECT}.iam.gserviceaccount.com"
HOST = "ocr.andylitalo.com"
PROXY_PORT = 5434

HERE = Path(__file__).resolve().parent
LABELER_APP = HERE.parent
REPO = LABELER_APP.parent
# What the container is built from (labeler_app/deploy/Dockerfile): the labeler, the
# shared package and the workspace's lock, the audit plans the accuracy panel reads
# (maintainer, 2026-12-08), the contributor agreement and privacy note shown at sign-in
# (labeler.agreement; maintainer, 2026-12-15), and the book registry
# (grabar_shared.catalogue; docs/backlog/book_catalogue.md); nothing else of the repo.
CONTEXT_PATHS = (
    "pyproject.toml",
    "uv.lock",
    "grabar_shared",
    "labeler_app/pyproject.toml",
    "labeler_app/src",
    "data/audit",
    "docs/labeler",
    "books/books.toml",  # the book registry (grabar_shared.catalogue), read from /books
)
# The maintainer's address in the agreement and privacy note: passed from the deploying
# shell to the service, never committed or printed (labeler.agreement).
CONTACT_VAR = "LABELER_CONTACT_EMAIL"
# The same rule as labeler.agreement.ADDRESS (its twin; keep them the same), so an address
# the deploy passes is one the service accepts at start.
ADDRESS = re.compile(r"^[^@\s<>\"'&]+@[^@\s<>\"'&]+\.[^@\s<>\"'&]+$")

# What Firebase Hosting serves, and its config.
HOSTING_PATHS = ("labeler_app/web", "labeler_app/firebase.json", "labeler_app/.firebaserc")

GCLOUD_LOGIN = "gcloud auth login"
FIREBASE_LOGIN = "firebase login --reauth"


class DeployError(RuntimeError):
    """A refusal or a failed step (exit 1)."""


class LoginExpired(DeployError):
    """A CLI sign-in that ran out (exit 2)."""


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str


Runner = Callable[..., Result]


def run(
    cmd: Sequence[str], *, cwd: Path | None = None, env: dict | None = None, capture: bool = True
) -> Result:
    """Run ``cmd`` with stdin closed, so a CLI that wants to prompt (an expired login, an
    API to enable) fails instead of waiting."""
    p = subprocess.run(
        list(cmd),
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=capture,
    )
    return Result(p.returncode, p.stdout or "", p.stderr or "")


def gcloud(*args: str) -> list[str]:
    return ["gcloud", *args, f"--project={PROJECT}"]


# --- sign-ins ----------------------------------------------------------------------


def check_gcloud(runner: Runner = run) -> str:
    """The gcloud account, if its login is live; ``LoginExpired`` otherwise."""
    r = runner(["gcloud", "auth", "print-access-token", "--quiet"])
    if r.returncode != 0:
        raise LoginExpired(
            f"the gcloud login has expired or is missing: run `{GCLOUD_LOGIN}`, then run "
            f"this again ({_last_line(r.stderr)})"
        )
    return runner(["gcloud", "config", "get-value", "account"]).stdout.strip()


def check_firebase(runner: Runner = run) -> None:
    r = runner(["firebase", "projects:list", "--json", "--non-interactive"])
    if r.returncode != 0:
        raise LoginExpired(
            f"the firebase login has expired or is missing: run `{FIREBASE_LOGIN}`, then "
            f"run this again ({_last_line(r.stderr or r.stdout)})"
        )


def _last_line(text: str) -> str:
    lines = [s.strip() for s in text.strip().splitlines() if s.strip()]
    return lines[-1] if lines else "no message"


# --- the commit to deploy --------------------------------------------------------------


def releasable_commit(repo: Path = REPO, runner: Runner = run) -> str:
    """The commit to deploy: HEAD of the main checkout, clean, and equal to origin/main
    (only merged code is deployed)."""

    def git(*args: str) -> str:
        r = runner(["git", "-C", str(repo), *args])
        if r.returncode != 0:
            raise DeployError(f"git {' '.join(args)}: {_last_line(r.stderr)}")
        return r.stdout.strip()

    if Path(git("rev-parse", "--absolute-git-dir")) != Path(
        git("rev-parse", "--path-format=absolute", "--git-common-dir")
    ):
        raise DeployError("deploy from the main checkout, not a linked worktree")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise DeployError("the checkout has uncommitted changes: commit or stash them first")
    git("fetch", "--quiet", "origin", "main")
    head, main = git("rev-parse", "HEAD"), git("rev-parse", "origin/main")
    if head != main:
        raise DeployError(f"HEAD ({head[:12]}) isn't origin/main ({main[:12]}): deploy merged code")
    return head


def archive(sha: str, paths: Sequence[str], dest: Path, repo: Path = REPO) -> Path:
    """``paths`` as committed at ``sha``, extracted into ``dest``: what is deployed is the
    commit, never the working tree."""
    p = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", sha, *paths],
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    if p.returncode != 0:
        raise DeployError(f"git archive {sha[:12]}: {p.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as tar:
        tar.extractall(dest, filter="data")
    return dest


def stage_context(sha: str, dest: Path, repo: Path = REPO) -> Path:
    """The build folder: ``CONTEXT_PATHS`` as committed at ``sha``, plus the Dockerfile
    (also as committed)."""
    archive(sha, [*CONTEXT_PATHS, "labeler_app/deploy/Dockerfile"], dest, repo)
    shutil.move(dest / "labeler_app/deploy/Dockerfile", dest / "Dockerfile")
    (dest / "labeler_app/deploy").rmdir()
    return dest


def stage_hosting(sha: str, dest: Path, repo: Path = REPO) -> Path:
    """Hosting's folder: ``web/``, ``firebase.json`` and ``.firebaserc`` as committed at
    ``sha``; ``firebase deploy`` runs in the returned folder."""
    archive(sha, HOSTING_PATHS, dest, repo)
    return dest / "labeler_app"


# --- Cloud Run ---------------------------------------------------------------------------


def contact_email(environ: Mapping[str, str] | None = None) -> str:
    """``LABELER_CONTACT_EMAIL`` from the deploying shell: the service refuses to start
    without it, so the deploy stops first. Never printed."""
    environ = os.environ if environ is None else environ
    value = environ.get(CONTACT_VAR, "").strip()
    if not value:
        raise DeployError(
            f"{CONTACT_VAR} isn't set: export the maintainer's contact address in this shell "
            "(the agreement and privacy note show it to contributors; it is never committed)"
        )
    if not ADDRESS.match(value):
        raise DeployError(f"{CONTACT_VAR} isn't an email address")
    return value


def env_vars(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The service's plain settings. The database password isn't here: it is the secret
    ``SECRET``, mounted as ``PGPASSWORD``, which libpq reads when the URL has none. The
    contact address comes from the deploying shell (``contact_email``); the file holding
    these is written to a temporary folder and never printed."""
    return {
        "LABELER_AUTH": "firebase",
        "LABELER_FIREBASE_PROJECT": PROJECT,
        "LABELER_DATABASE_URL": f"postgresql://{DB_USER}@/{DB_NAME}?host=/cloudsql/{CONNECTION}",
        "LABELER_IMAGES_BUCKET": BUCKET,  # the page images, read by the service (images.py)
        CONTACT_VAR: contact_email(environ),
    }


def run_deploy_cmd(context: Path, env_file: Path, sha: str) -> list[str]:
    """``gcloud run deploy`` with the settings recorded in Phase 12, "Cloud" and "Deploy"."""
    return gcloud(
        "run",
        "deploy",
        SERVICE,
        f"--region={REGION}",
        f"--source={context}",
        f"--build-service-account=projects/{PROJECT}/serviceAccounts/{BUILD_SA}",
        f"--service-account={RUN_SA}",
        "--no-invoker-iam-check",  # public without an IAM grant (the org rule stays)
        "--cpu=1",
        "--memory=512Mi",
        "--min-instances=0",
        "--max-instances=2",
        "--cpu-boost",
        f"--add-cloudsql-instances={CONNECTION}",
        f"--env-vars-file={env_file}",
        f"--set-secrets=PGPASSWORD={SECRET}:latest",
        f"--labels=commit={sha}",
        "--quiet",
    )


def deploy_app(*, dry_run: bool = False, runner: Runner = run) -> str:
    env = env_vars()  # first: a missing contact address stops the deploy before anything
    check_gcloud(runner)
    sha = releasable_commit(runner=runner)
    with tempfile.TemporaryDirectory(prefix="labeler-build-") as tmp:
        context = stage_context(sha, Path(tmp) / "context")
        env_file = Path(tmp) / "env.yaml"
        # JSON is YAML: one quoted value per key
        env_file.write_text(json.dumps(env, indent=1) + "\n", encoding="utf-8")
        cmd = run_deploy_cmd(context, env_file, sha)
        print("$ " + " ".join(cmd))
        if dry_run:
            print(f"(dry run: the build folder for {sha[:12]} was {context}, not uploaded)")
            return sha
        if runner(cmd, capture=False).returncode != 0:
            raise DeployError("gcloud run deploy failed (see above); the old revision still serves")
    print(f"deployed {SERVICE} at {sha[:12]}")
    return sha


# --- Firebase Hosting ------------------------------------------------------------------


def hosting_cmd(sha: str) -> list[str]:
    return [
        "firebase",
        "deploy",
        "--only",
        "hosting",
        "--project",
        PROJECT,
        "--non-interactive",
        "--message",
        f"commit {sha}",
    ]


def deploy_hosting(*, dry_run: bool = False, runner: Runner = run) -> None:
    check_gcloud(runner)
    check_firebase(runner)
    sha = releasable_commit(runner=runner)
    # The /api rewrite needs the service; without it the Hosting deploy fails half-way.
    r = runner(
        gcloud(
            "run",
            "services",
            "describe",
            SERVICE,
            f"--region={REGION}",
            "--format=value(status.url)",
        )
    )
    if r.returncode != 0:
        raise DeployError(f"no Cloud Run service {SERVICE!r} yet: run `app` first")
    cmd = hosting_cmd(sha)
    with tempfile.TemporaryDirectory(prefix="labeler-hosting-") as tmp:
        folder = stage_hosting(sha, Path(tmp))
        print(f"$ (in {folder}) " + " ".join(cmd))
        if dry_run:
            print("(dry run: nothing deployed)")
            return
        if runner(cmd, cwd=folder, capture=False).returncode != 0:
            raise DeployError("firebase deploy failed (see above)")


# --- smoke checks ----------------------------------------------------------------------


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


def fetch(url: str, headers: dict[str, str] | None = None) -> Response:
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return Response(r.status, {k.lower(): v for k, v in r.headers.items()}, r.read())
    except urllib.error.HTTPError as e:
        return Response(e.code, {k.lower(): v for k, v in e.headers.items()}, e.read())


def smoke(base: str, run_url: str | None, get: Callable[..., Response] = fetch) -> list[str]:
    """What the deploy must show from outside; the failures, empty if none."""
    bad: list[str] = []
    h = get(f"{base}/api/health")
    if h.status != 200 or _json(h.body).get("ok") is not True:
        bad.append(f"{base}/api/health: {h.status} {h.body[:200]!r}")
    if h.headers.get("cache-control") != "no-store":
        bad.append(f"{base}/api/health: Cache-Control {h.headers.get('cache-control')!r}")
    for root in [base] + ([run_url] if run_url else []):
        for route in ("/api/me", "/api/admin/stats", "/api/agreement"):
            for headers in ({}, {"Authorization": "Bearer not-a-token"}):
                r = get(f"{root}{route}", headers)
                if r.status != 401:
                    bad.append(
                        f"{root}{route} {'with a bad token' if headers else 'unsigned'}: "
                        f"{r.status}, expected 401"
                    )
    pages = []
    for path in ("/", "/admin.html"):  # the labeling screen, the admin page
        page = get(f"{base}{path}")
        if page.status != 200 or "content-security-policy" not in page.headers:
            csp = "present" if "content-security-policy" in page.headers else "missing"
            bad.append(f"{base}{path}: {page.status}, CSP {csp}")
        if page.status == 200:
            pages.append((f"{base}{path}", page.body))
    bad += _check_modules(base, pages, get)
    init = get(f"{base}/__/firebase/init.json")
    cfg = _json(init.body)
    # the site linked to the labeler-web app: without one, init.json lacks the app's keys
    if (
        init.status != 200
        or cfg.get("projectId") != PROJECT
        or not all(cfg.get(k) for k in ("apiKey", "authDomain"))
    ):
        bad.append(f"{base}/__/firebase/init.json: {init.status} {init.body[:200]!r}")
    return bad


# A page's module scripts, and a module's static imports by path (``import … from
# "./x.js"``, ``import "./x.js"``, ``export … from "./x.js"``), each at a line's start.
_SCRIPT = re.compile(r"""<script\b[^>]*\bsrc=["']([^"']+)["']""", re.IGNORECASE)
_IMPORT = re.compile(
    r"""^[ \t]*(?:import\b[^;'"()]*?|export\b[^;'"()=]*?\bfrom\s*)["'](\.{0,2}/[^"']+)["']""",
    re.MULTILINE,
)
JS_TYPES = ("text/javascript", "application/javascript")


def _check_modules(
    base: str, pages: list[tuple[str, bytes]], get: Callable[..., Response]
) -> list[str]:
    """Every JavaScript module the pages load from the site, found from their
    ``<script src>`` and then each module's imports: a 200, a JavaScript content type and
    ``X-Content-Type-Options: nosniff``. Modules on other hosts (the Firebase SDK) are
    left out. The failures, and one if a page names no module at all."""
    bad: list[str] = []
    todo: list[str] = []
    for url, body in pages:
        html = body.decode(errors="replace")
        found = [urllib.parse.urljoin(url, m) for m in _SCRIPT.findall(html)]
        if not found:
            bad.append(f"{url}: no <script src> found")
        todo += found
    seen: set[str] = set()
    while todo:
        url = todo.pop(0)
        if url in seen or not url.startswith(f"{base}/"):
            continue
        seen.add(url)
        r = get(url)
        kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
        if r.status != 200 or kind not in JS_TYPES:
            bad.append(f"{url}: {r.status}, content type {kind or 'missing'!r}")
        if r.headers.get("x-content-type-options", "").lower() != "nosniff":
            nosniff = r.headers.get("x-content-type-options")
            bad.append(f"{url}: X-Content-Type-Options {nosniff!r}")
        if r.status == 200:
            text = r.body.decode(errors="replace")
            todo += [urllib.parse.urljoin(url, m) for m in _IMPORT.findall(text)]
    return bad


def _json(body: bytes) -> dict:
    try:
        value = json.loads(body)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def run_smoke(runner: Runner = run, get: Callable[..., Response] = fetch) -> None:
    check_gcloud(runner)
    r = runner(
        gcloud(
            "run",
            "services",
            "describe",
            SERVICE,
            f"--region={REGION}",
            "--format=value(status.url)",
        )
    )
    run_url = r.stdout.strip()
    if r.returncode != 0 or not run_url:
        raise DeployError(f"no URL for the Cloud Run service {SERVICE!r}: {_last_line(r.stderr)}")
    bad = smoke(f"https://{HOST}", run_url, get)
    if bad:
        raise DeployError("smoke checks failed:\n  " + "\n  ".join(bad))
    print(f"smoke checks passed (https://{HOST}, {run_url})")


# --- check -------------------------------------------------------------------------------

RESOURCES = {
    "service account labeler-run": ("iam", "service-accounts", "describe", RUN_SA),
    "service account labeler-build": ("iam", "service-accounts", "describe", BUILD_SA),
    f"Cloud SQL {INSTANCE}": ("sql", "instances", "describe", INSTANCE),
    f"secret {SECRET}": ("secrets", "describe", SECRET),
    f"bucket {BUCKET}": ("storage", "buckets", "describe", f"gs://{BUCKET}"),
    f"Cloud Run {SERVICE}": ("run", "services", "describe", SERVICE, f"--region={REGION}"),
}


def check(runner: Runner = run) -> list[str]:
    """The logins, then each resource the deploy reads (read-only). Returns what's missing."""
    account = check_gcloud(runner)
    check_firebase(runner)
    print(f"gcloud: {account}; firebase: signed in")
    missing = []
    for name, args in RESOURCES.items():
        ok = runner(gcloud(*args, "--format=value(name)")).returncode == 0
        print(f"  {'ok ' if ok else 'MISSING'} {name}")
        if not ok:
            missing.append(name)
    return missing


# --- page images -------------------------------------------------------------------------


def bundle_images(bundle: Path) -> list[str]:
    """The page images a seed bundle names (``page.image``: ``page_<N>/render.png``). Read
    with ``json``, so this script stays stdlib only: the header's first line, as
    ``labeler.bundle`` writes it."""
    files = sorted(bundle.glob("page_*.jsonl"))
    if not files:
        raise DeployError(f"no page_*.jsonl in {bundle}")
    names = set()
    for f in files:
        with f.open(encoding="utf-8") as fh:
            header = json.loads(fh.readline())
        if header.get("format") != "labeler-seed" or "image" not in header:
            raise DeployError(f"{f}: not a labeler-seed page")
        names.add(header["image"])
    return sorted(names)


def md5_b64(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return base64.b64encode(h.digest()).decode()


def compare_objects(local: dict[str, str], remote: dict[str, str]) -> tuple[list[str], list[str]]:
    """(missing, differing) object names, comparing base64 md5s."""
    missing = sorted(n for n in local if n not in remote)
    differing = sorted(n for n in local if n in remote and remote[n] != local[n])
    return missing, differing


def remote_md5s(runner: Runner = run) -> dict[str, str]:
    r = runner(gcloud("storage", "objects", "list", f"gs://{BUCKET}/**", "--format=json"))
    if r.returncode != 0 and "matched no objects" in r.stderr:
        return {}  # an empty bucket
    if r.returncode != 0:
        raise DeployError(f"listing gs://{BUCKET}: {_last_line(r.stderr)}")
    return {o["name"]: o.get("md5_hash") for o in json.loads(r.stdout or "[]")}


def upload_images(bundle: Path, images_dir: Path, runner: Runner = run) -> None:
    """Upload the bundle's page images, create-only, then check every object's md5
    against its local file. A page image is frozen with the layout (the line polygons are
    in its pixels), so an object that differs is an error, never overwritten."""
    check_gcloud(runner)
    names = bundle_images(bundle)
    absent = [n for n in names if not (images_dir / n).is_file()]
    if absent:
        raise DeployError(f"{len(absent)} page images not in {images_dir}: {absent[:3]} …")
    local = {n: md5_b64(images_dir / n) for n in names}
    missing, differing = compare_objects(local, remote_md5s(runner))
    if differing:
        raise DeployError(f"objects differ from the local renders: {differing[:5]} …")
    if missing:
        with tempfile.TemporaryDirectory(prefix="labeler-images-") as tmp:
            for n in missing:  # the layout of the bucket: the object name is page.image
                (Path(tmp) / n).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(images_dir / n, Path(tmp) / n)
            tops = sorted({str(Path(tmp) / n.split("/")[0]) for n in missing})
            if runner(upload_cmd(tops), capture=False).returncode != 0:
                raise DeployError("gcloud storage cp failed (see above)")
    uploaded = len(missing)
    missing, differing = compare_objects(local, remote_md5s(runner))
    if missing or differing:
        raise DeployError(f"after the upload: missing {missing[:5]}, differing {differing[:5]}")
    print(f"{len(names)} page images in gs://{BUCKET} match their renders ({uploaded} uploaded)")


def upload_cmd(tops: list[str]) -> list[str]:
    """Create-only, with the cache header the signed URLs rely on: a URL is stable for
    half an hour (``labeler.images.WINDOW``), and the browser may keep the image that
    long and more."""
    return gcloud(
        "storage",
        "cp",
        "--recursive",
        "--no-clobber",
        f"--cache-control={IMAGE_CACHE}",
        *tops,
        f"gs://{BUCKET}/",
    )


# --- the cloud database from the Mac -----------------------------------------------------


def refuse_dev(args: Sequence[str], environ: dict[str, str] | None = None) -> None:
    environ = os.environ if environ is None else environ
    if not args:
        raise DeployError("name a labeler.cli command: db -- init-db")
    if args[0] == "dev-db":
        raise DeployError("dev-db starts a local Postgres; the cloud database isn't one")
    if "--dev-seed" in args:
        raise DeployError("--dev-seed is for local databases only")
    if environ.get("LABELER_AUTH") == "dev":
        raise DeployError("LABELER_AUTH=dev is set: unset it to work on the cloud database")


def proxy_cmd(port: int = PROXY_PORT) -> list[str]:
    return [
        "cloud-sql-proxy",
        "--gcloud-auth",
        "--address",
        "127.0.0.1",
        "--port",
        str(port),
        CONNECTION,
    ]


def cli_env(
    password: str, port: int = PROXY_PORT, environ: dict[str, str] | None = None
) -> dict[str, str]:
    env = dict(os.environ if environ is None else environ)
    env.pop("LABELER_AUTH", None)
    env["LABELER_DATABASE_URL"] = f"postgresql://{DB_USER}@127.0.0.1:{port}/{DB_NAME}"
    env["PGPASSWORD"] = password
    return env


def port_free(port: int) -> bool:
    """Whether 127.0.0.1:``port`` can be bound: the proxy would fail on a taken one, or
    the CLI would talk to whatever holds it (a local Postgres, another proxy)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _wait_for_port(port: int, proc: subprocess.Popen, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise DeployError(f"cloud-sql-proxy exited ({proc.returncode}); see its output above")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(0.3)
    raise DeployError(f"cloud-sql-proxy didn't open port {port} in {seconds:.0f} s")


def db(args: Sequence[str], runner: Runner = run) -> int:
    refuse_dev(args)
    check_gcloud(runner)
    if shutil.which("cloud-sql-proxy") is None:
        raise DeployError("no cloud-sql-proxy on PATH: `brew install cloud-sql-proxy`")
    if not port_free(PROXY_PORT):
        raise DeployError(
            f"127.0.0.1:{PROXY_PORT} is taken (another proxy or Postgres?): free it first"
        )
    pw = runner(gcloud("secrets", "versions", "access", "latest", f"--secret={SECRET}"))
    if pw.returncode != 0:
        raise DeployError(f"reading the secret {SECRET}: {_last_line(pw.stderr)}")
    proxy = subprocess.Popen(proxy_cmd(), stdin=subprocess.DEVNULL)
    try:
        _wait_for_port(PROXY_PORT, proxy)
        return subprocess.run(
            [sys.executable, "-m", "labeler.cli", *args],
            env=cli_env(pw.stdout),
            stdin=sys.stdin,
        ).returncode
    finally:
        proxy.terminate()
        try:
            proxy.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proxy.kill()


# --- the command line ----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m labeler_app.deploy.deploy", description=__doc__.split("\n\n")[0]
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="the logins, and every resource the deploy reads")
    for name in ("app", "hosting", "all"):
        p = sub.add_parser(name)
        p.add_argument("--dry-run", action="store_true", help="print the commands only")
    sub.add_parser("smoke", help="the checks from outside, through Hosting and run.app")
    im = sub.add_parser("images", help="upload a seed bundle's page images, create-only")
    im.add_argument("bundle", type=Path)
    im.add_argument("images_dir", type=Path)
    d = sub.add_parser("db", help="run a labeler.cli command on the cloud database")
    d.add_argument("args", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            return 1 if check() else 0
        if a.cmd in ("app", "all"):
            deploy_app(dry_run=a.dry_run)
        if a.cmd in ("hosting", "all"):
            deploy_hosting(dry_run=a.dry_run)
        if (a.cmd == "all" and not a.dry_run) or a.cmd == "smoke":
            run_smoke()
        if a.cmd == "images":
            upload_images(a.bundle, a.images_dir)
        if a.cmd == "db":
            args = a.args[1:] if a.args[:1] == ["--"] else a.args
            return db(args)
    except LoginExpired as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except DeployError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
