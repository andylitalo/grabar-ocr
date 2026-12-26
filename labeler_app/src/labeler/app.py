"""The labeler's API (docs/phase_12_hosted_labeler.md; routes approved 2026-12-03).

Run locally (a database from ``LABELER_DATABASE_URL``, dev sign-in)::

    LABELER_AUTH=dev LABELER_DATABASE_URL=postgresql://… \\
        uv run uvicorn labeler.app:create_app --factory --port 8093

Every route but ``/api/health`` and ``/api/text-rules`` checks who is asking, and every
work route also that they accepted the current contributor agreement (``agreement``: 403
with ``code`` ``agreement-required``); ``/api/me``, ``/api/agreement`` and the admin
routes don't ask for it, but for the admin's report, which records work. Every
``/api/`` response carries ``Cache-Control: no-store`` and ``X-Content-Type-Options:
nosniff``. Saves and claims are rate-limited per contributor (``limits``: 429).
"""

# No `from __future__ import annotations`: FastAPI must see the Annotated dependencies
# defined inside create_app.
import threading
import time
from typing import Annotated, Callable, Iterator, TypeVar

import psycopg
from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from grabar_shared import catalogue
from grabar_shared import text as tx
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field

from . import accuracy, adjudicate, admin as admin_stats, agreement, bookshelf, claims, db, known
from . import practice
from . import export as ex
from . import snapshot, typo_review
from . import typos as ty
from .auth import Authenticator, authenticator
from .config import Settings
from .errors import Forbidden, Invalid, LabelerError, NotFound
from .images import BucketImages
from .limits import CLAIMS, SAVES, Limiter


T = TypeVar("T")

# Caps on the free text a client sends (422 over them): ``plants.lev`` and difflib are
# quadratic in its length, so an unbounded line could stall a request. A line: 4× the
# longest seed line (82 characters, among every prefill and engine reading of the 14,127
# lines in ``runs/labeler_seed/cycle1``), rounded up. A note is free prose for the
# maintainer.
LINE_MAX = 400
NOTE_MAX = 2000
Line = Annotated[str, Field(max_length=LINE_MAX)]


class ClaimRequest(BaseModel):
    page: int | None = None
    book: str | None = None  # the page's book; default: my chosen book (``claims.book_named``)


class BookRequest(BaseModel):
    book: str


class TypoMark(BaseModel):
    """A typo in the print, marked on the line (``labeler.typos``): words ``word``..
    (from 0) are ``printed`` (as the box has them), where ``intended`` was meant."""

    word: int = Field(ge=0)
    printed: Line
    intended: Line


class SaveRequest(BaseModel):
    client_id: str
    text: Line | None = None  # typed in the box; or
    key: str | None = None  # an option picked
    status: str = "done"
    seconds: float | None = Field(None, ge=0, allow_inf_nan=False)
    typos: list[TypoMark] = Field(default_factory=list, max_length=ty.MAX_MARKS)


class PickRequest(BaseModel):
    client_id: str
    text: Line | None = None
    key: str | None = None
    seconds: float | None = Field(None, ge=0, allow_inf_nan=False)


class ReportRequest(BaseModel):
    region: str
    text: Line


class AdminReportRequest(BaseModel):
    text: Line  # the line's corrected text


class TypoVerdictRequest(BaseModel):
    """The maintainer's verdict on a typo (``typo_review.judge``): words ``word``..
    (``printed``) of line ``line_id``, whose final text the queue showed as ``text``."""

    model_config = ConfigDict(populate_by_name=True)

    line_id: str
    text: Line
    word: int = Field(ge=0)
    printed: Line
    intended: Line
    verdict: str
    typo_class: str | None = Field(None, alias="class")
    note: Annotated[str, Field(max_length=NOTE_MAX)] | None = None


class TrustRequest(BaseModel):
    trust: str
    note: Annotated[str, Field(max_length=NOTE_MAX)] | None = None


class RoleRequest(BaseModel):
    role: str
    note: Annotated[str, Field(max_length=NOTE_MAX)]


class AgreementRequest(BaseModel):
    version: int  # the version the screen showed
    credit: bool  # named in the release notes' credits


def create_app(
    settings: Settings | None = None,
    pool: ConnectionPool | None = None,
    auth: Authenticator | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    auth = auth or authenticator(settings.auth, settings.firebase_project)
    pool = pool or db.pool(settings.database_url)
    if settings.auth != "dev":
        refuse_dev_data(pool)
    # the agreement and privacy note, rendered once; without the contact address only a
    # dev run starts
    texts = agreement.load(
        settings.texts_dir(), settings.contact_email, dev=settings.auth == "dev"
    )
    app = FastAPI(title="grabar-ocr labeler")
    app.state.pool = pool
    limiter = Limiter()
    bucket = BucketImages(settings.images_bucket) if settings.images_bucket else None

    @app.exception_handler(LabelerError)
    def _error(request: Request, e: LabelerError) -> JSONResponse:
        body = {"detail": str(e)}
        if code := getattr(e, "code", None):  # what the screen acts on (agreement)
            body["code"] = code
        return JSONResponse(body, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    def _invalid(request: Request, e: RequestValidationError) -> JSONResponse:
        # A message per field, without echoing the input (a NaN can't be written as JSON).
        msgs = [f"{'.'.join(map(str, err['loc'][1:]))}: {err['msg']}" for err in e.errors()]
        return JSONResponse({"detail": "; ".join(msgs)}, status_code=422)

    @app.middleware("http")
    async def _no_store(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def conn() -> Iterator[psycopg.Connection]:
        """One transaction per request: committed when the route returns, rolled back
        if it raises."""
        with pool.connection() as c:
            yield c

    # scope="function": the transaction commits before the response starts, so a 200
    # means the save is in the database (with the default scope it commits after).
    Conn = Annotated[psycopg.Connection, Depends(conn, scope="function")]

    def signed_in(request: Request, c: Conn) -> dict:
        """The contributor asking, with ``agreement_version``: the latest version of the
        agreement they accepted, or None; and their trust on the book they work on
        (``practice.on_book``), so every route reads the chosen book's trust."""
        uid = auth.uid(request)
        row = c.execute(
            "SELECT contributor.*, (SELECT max(version) FROM agreement_acceptance a "
            "WHERE a.contributor = contributor.id) AS agreement_version "
            "FROM contributor WHERE uid = %s",
            (uid,),
        ).fetchone()
        if row is None or row["disabled"]:
            raise Forbidden("this account has no access")
        return practice.on_book(c, row)

    # Signed in, agreement or not: /api/me, the agreement's routes and the admin routes
    # (an admin is never locked out of the admin page).
    SignedIn = Annotated[dict, Depends(signed_in)]

    def me(who: SignedIn) -> dict:
        """Signed in and past the current agreement: every work route."""
        agreement.require(who, texts.version)
        return who

    Me = Annotated[dict, Depends(me)]

    def worker(who: Me) -> dict:
        """Real work is for admins and contributors trained, or provisional, on the book
        they work on (``practice.gate``)."""
        practice.gate(who)
        return who

    Worker = Annotated[dict, Depends(worker)]

    @app.get("/api/health")
    def health(c: Conn) -> dict:
        c.execute("SELECT 1")
        return {"ok": True}

    @app.get("/api/text-rules")
    def text_rules() -> dict:
        """What the browser applies as the labeler types; the server's fold stays
        authoritative (maintainer, 2026-12-03)."""
        return {"char_map": tx.CHAR_MAP, "allowed": "".join(sorted(tx.ALLOWED))}

    def books(c: psycopg.Connection, who: dict) -> dict:
        """The book I work on (``claims.chosen_book``) and the books I may choose, each
        ``{id, title}``: home shows the book picker only when there are two or more."""
        return {
            "book": claims.chosen_book(c, who),
            "books": [{"id": b, "title": ex.title_of(b), **ex.parts_of(b)}
                      for b in claims.served_books(c, admin=claims.is_admin(who))],
        }

    def kept_book(book: str) -> dict:
        """A kept practice page's book as home names it: its title, and its parts for the
        printed number; a book the registry no longer names (BA-11) by its id."""
        if book not in catalogue.books():
            return {"title": book}
        return {"title": ex.title_of(book), **ex.parts_of(book)}

    @app.get("/api/me")
    def get_me(c: Conn, who: SignedIn) -> dict:
        claim, notice = claims.current(c, who)
        # provisional on the book: that a check is under way there, never its counts
        # (maintainer, 2026-12-23); the admin report has them
        check = practice.verification(c, who["id"], who["trust_book"])
        return {
            "first_name": who["first_name"],
            "role": who["role"],
            **books(c, who),
            "trust": who["trust"],
            "practice": practice.status(c, who, who["trust_book"]),
            "verification": {"book": check["book"]} if check else None,
            # my practice pages kept on other books (BA-11): home's line for each
            "paused_practice": [
                {**p, **kept_book(p["book"])}
                for p in practice.paused_elsewhere(c, who, who["trust_book"])
            ],
            "claim": claims.summary(claim) if claim else None,
            "notice": notice,
            "agreement": agreement.status(c, who, texts),
        }

    @app.get("/api/agreement")
    def get_agreement(c: Conn, who: SignedIn) -> dict:
        """The contributor agreement and privacy note as HTML, the contact address
        filled in, with where I stand (``agreement.status``) and my name as the credits
        list would show it."""
        return {
            **agreement.status(c, who, texts),
            "credit_name": " ".join(x for x in (who["first_name"], who["last_name"]) if x),
            "agreement_html": texts.agreement,
            "privacy_html": texts.privacy,
        }

    @app.post("/api/agreement")
    def post_agreement(req: AgreementRequest, c: Conn, who: SignedIn) -> dict:
        """I accept the version shown, with my credit choice (``agreement.accept``); again
        later, it only changes the credit choice. 409 if the text changed since."""
        return agreement.accept(c, who, texts, req.version, req.credit)

    @app.post("/api/me/book")
    def post_book(req: BookRequest, c: Conn, who: Me) -> dict:
        """Choose the book I work on (``claims.choose``): refused while I hold a page of
        another."""
        claims.choose(c, who, req.book)
        return books(c, who)

    @app.get("/api/books")
    def get_books(c: Conn, who: Me) -> dict:
        """The book catalogue (``bookshelf.shelf``): the books I may see, with the
        registry's fields, how far each is done and my trust on it; for admins, every book
        in the registry with its status, and the books it doesn't name."""
        return bookshelf.shelf(c, who)

    @app.get("/api/progress")
    def get_progress(c: Conn, who: Me) -> dict:
        """The home page's dashboard: my counts, my page in progress, the book's, and for
        deciders the changes waiting (claims.progress, adjudicate.waiting)."""
        return {**claims.progress(c, who), "decide": adjudicate.waiting(c, who)}

    @app.get("/api/pages")
    def pages(c: Conn, who: Me, q: str = "", book: str | None = None) -> list[dict]:
        """``book``'s pages (default: my chosen book) by PDF page, printed number or
        section title (``claims.search_pages``)."""
        return claims.search_pages(c, who, claims.book_named(c, who, book), q)

    @app.post("/api/claims")
    def post_claim(req: ClaimRequest, c: Conn, who: Me) -> dict:
        """Claim a page (``claims.claim``) of the book named, else my chosen one: that
        book's trust gates it (``practice.gate``). The page I hold is mine to go on with
        whether or not its book is still served to me (``claims.held_claim``)."""
        held = claims.held_claim(c, who, req.page, req.book)
        practice.gate(practice.on_book(
            c, who, held["book"] if held else claims.book_named(c, who, req.book)
        ))
        if settings.rate_limits:
            limiter.take("claim", who["id"], CLAIMS)
        new = claims.claim(c, who, req.page, settings.lease, book=req.book)
        return claims.package(c, who, new["id"], settings.lease)

    @app.get("/api/claims/current")
    def current_claim(c: Conn, who: Me) -> dict:
        claim, notice = claims.current(c, who)
        return {"claim": claims.summary(claim) if claim else None, "notice": notice}

    @app.get("/api/claims/{claim_id}")
    def get_claim(claim_id: int, c: Conn, who: Me) -> dict:
        return claims.package(c, who, claim_id, settings.lease)

    @app.put("/api/claims/{claim_id}/lines/{page_key}/{geom}")
    def put_line(
        claim_id: int, page_key: str, geom: str, req: SaveRequest, c: Conn, who: Me
    ) -> dict:
        """Save a line (``claims.save``), gated by my trust on the claim's book."""
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return claims.save(
            c,
            who,
            claim_id,
            f"{page_key}/{geom}",
            client_id=req.client_id,
            text=req.text,
            key=req.key,
            status=req.status,
            seconds=req.seconds,
            lease=settings.lease,
            typos=[m.model_dump() for m in req.typos],
        )

    @app.post("/api/claims/{claim_id}/reports")
    def post_report(claim_id: int, req: ReportRequest, c: Conn, who: Me) -> dict:
        """A report (``adjudicate.report``), gated by my trust on the claim's book."""
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return adjudicate.report(c, who, claim_id, req.region, req.text)

    @app.get("/api/pick/next")
    def pick_next(c: Conn, who: Worker, queue: str = "adjudication") -> dict:
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return {"item": adjudicate.next_item(c, who, queue)}

    @app.get("/api/pick/checks")
    def pick_checks(c: Conn, who: Me) -> list[dict]:
        """My answered known-answer items, newest first, as the reveal shows a plant
        (``known.checks``): home's Results for the checks line."""
        return known.checks(c, who)

    @app.get("/api/pick/{token}/image")
    def pick_image(token: str, c: Conn, who: Me) -> Response:
        region = adjudicate.held(c, who, token)["region"]
        r = c.execute("SELECT book, page FROM region WHERE region = %s", (region,)).fetchone()
        return _image(c, r["book"], r["page"])

    @app.post("/api/pick/{token}")
    def post_pick(token: str, req: PickRequest, c: Conn, who: Me) -> dict:
        """A decision or a known-answer item's answer (``adjudicate.decide``), gated by my
        trust on the item's book."""
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return adjudicate.decide(
            c,
            who,
            token,
            client_id=req.client_id,
            key=req.key,
            text=req.text,
            seconds=req.seconds,
        )

    @app.get("/api/claims/{claim_id}/reveal")
    def get_reveal(claim_id: int, c: Conn, who: Me) -> dict:
        return claims.reveal(c, who, claim_id)

    def admin(who: dict) -> None:
        """The admin routes take ``SignedIn``, not ``Me``: an admin reaches the admin page
        before accepting the agreement (the labeling screen still asks them)."""
        if who["role"] != "admin":
            raise Forbidden("admins only")

    # The admin routes read one book: the one named (``?book=``), else the admin's chosen
    # book (``claims.book_named``).

    @app.get("/api/admin/queue")
    def admin_queue(c: Conn, who: SignedIn, book: str | None = None) -> list[dict]:
        admin(who)
        return claims.admin_queue(c, claims.book_named(c, who, book))

    @app.get("/api/admin/catch-rate")
    def catch_rate(c: Conn, who: SignedIn, alpha: float, book: str | None = None) -> dict:
        admin(who)
        return adjudicate.catch_rate(c, alpha, book=claims.book_named(c, who, book))

    @app.get("/api/admin/stats")
    def stats(
        c: Conn, who: SignedIn, alpha: float | None = None, book: str | None = None
    ) -> dict:
        """The admin page (``web/admin.html``), of one book: the catch rate at ``alpha``
        (default: the book's audit plan's α per look), each contributor's numbers, its
        alerts and its scored plants (labeler.admin). Never a gold answer."""
        admin(who)
        return admin_stats.stats(c, claims.book_named(c, who, book), alpha)

    def reusing(ttl: float, compute: Callable[[], T]) -> Callable[[], T]:
        """``compute``, reused for ``ttl`` seconds on this instance (it reads every line
        and save). One computation at a time: while another request computes it, a request
        gets the value before (waiting only when there is none yet), so requests don't
        pile up on the pool."""
        cache: dict = {}
        lock = threading.Lock()

        def get() -> T:
            hit = cache.get("v")
            if hit is not None and time.monotonic() - hit[0] < ttl:
                return hit[1]
            if not lock.acquire(blocking=hit is None):
                return hit[1]
            try:
                hit = cache.get("v")  # computed while this one waited
                if hit is not None and time.monotonic() - hit[0] < ttl:
                    return hit[1]
                value = compute()
                cache["v"] = (time.monotonic(), value)
                return value
            finally:
                lock.release()

        return get

    def per_book(ttl: float, compute: Callable[[str], T]) -> Callable[[str], T]:
        """``reusing`` for each book on its own."""
        each: dict[str, Callable[[], T]] = {}
        lock = threading.Lock()

        def get(book: str) -> T:
            with lock:
                if book not in each:
                    each[book] = reusing(ttl, lambda: compute(book))
            return each[book]()

        return get

    def compute_accuracy(book: str) -> dict:
        with pool.connection() as snap:  # its own snapshot, read only
            return accuracy.admin_view(snap, settings.plans_dir(), book)

    accuracy_view = per_book(settings.accuracy_ttl, compute_accuracy)  # ``accuracy.admin_view``

    @app.get("/api/admin/accuracy")
    def get_accuracy(c: Conn, who: SignedIn, book: str | None = None) -> dict:
        """The accuracy panel on the admin page's Overview (``labeler.accuracy``;
        maintainer, 2026-12-08): the book's estimate as the export computes it, the kinds
        of line, and the team's lines to each release bar; aggregates only. The book
        named, else my chosen one."""
        admin(who)
        return accuracy_view(claims.book_named(c, who, book))

    @app.get("/api/accuracy")
    def get_team_accuracy(c: Conn, who: Worker) -> dict:
        """The contributors' accuracy panel on home (``accuracy.team_view``; DC1, DC8 as
        changed), of my chosen book: aggregates only. Its estimate, catch rate and lines
        to each bar are held per look in ``config`` (``accuracy.held``, per book), the
        same on every instance."""
        book = claims.chosen_book(c, who)
        view = accuracy_view(book)
        return accuracy.team_view(view, accuracy.held(c, view, book))

    code = snapshot.code()  # once: the code this instance runs

    def take_snapshot(book: str) -> snapshot.Snapshot:
        with pool.connection() as c:  # its own transaction, read only
            return snapshot.take(c, code, book)

    snapshot_now = per_book(settings.snapshot_ttl, take_snapshot)  # ``snapshot.take``

    @app.get("/api/admin/snapshot")
    def admin_snapshot(
        request: Request,
        fmt: Annotated[str, Query(alias="format")] = "txt",
        book: str | None = None,
    ) -> Response:
        """The working snapshot, for admins only (``labeler.snapshot``; maintainer,
        2026-12-15): every line's final text as the export has it, and in ``jsonl`` its
        status, as a download. Read only: no release, no lock. Contributors get none for
        now: their file would point to the plants and give away the checks' answers
        (Phase 12, "Download a snapshot")."""
        # a connection only for the check: a snapshot can take seconds, and the request
        # mustn't hold one of the pool's meanwhile; signed in, agreement or not, as every
        # admin route
        with pool.connection() as c:
            who = signed_in(request, c)
            admin(who)
            book = claims.book_named(c, who, book)
        if fmt not in snapshot.FORMATS:
            raise Invalid(f"format: one of {', '.join(snapshot.FORMATS)}")
        s = snapshot_now(book)
        return Response(
            snapshot.render(s, fmt),
            media_type=snapshot.MEDIA[fmt],
            headers={"Content-Disposition": f'attachment; filename="{snapshot.filename(s, fmt)}"'},
        )

    @app.get("/api/admin/typos")
    def get_typos(c: Conn, who: SignedIn, book: str | None = None) -> list[dict]:
        """Admins: a book's typo queue (``typo_review.queue``): each place of a final text
        marked as a typo or judged, unjudged first. Never a gold answer."""
        admin(who)
        return typo_review.queue(c, claims.book_named(c, who, book))

    @app.get("/api/admin/typos/lines/{line_id}")
    def get_typo_line(line_id: str, c: Conn, who: SignedIn) -> dict:
        """Admins: a live line for a verdict on a place nobody marked, or for Correct a
        line (``typo_review.line``): its final text, its geometry and its places. An
        unprefixed id names a line of my chosen book (``claims.line_as_typed``)."""
        admin(who)
        return typo_review.line(c, claims.line_as_typed(c, who, line_id))

    @app.post("/api/admin/lines/{line_id}/reports")
    def post_admin_report(line_id: str, req: AdminReportRequest, c: Conn, who: Me) -> dict:
        """Admins: report a correction of a line, reviewed or not, with no claim
        (``adjudicate.admin_report``): it goes to adjudication, where the admin may decide
        it themselves. Past the agreement, as every route that records work."""
        admin(who)
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return adjudicate.admin_report(c, who, claims.line_as_typed(c, who, line_id), req.text)

    @app.post("/api/admin/lines/{line_id}/not-text")
    def post_not_text(line_id: str, c: Conn, who: Me) -> dict:
        """Admins: the line holds no text (an ornament, a second box over a line), so it
        leaves the layout (``claims.not_text``). Past the agreement."""
        admin(who)
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return claims.not_text(c, who, claims.line_as_typed(c, who, line_id))

    @app.get("/api/admin/pages/{page}/image")
    def get_admin_image(
        page: int, c: Conn, who: SignedIn, book: str | None = None
    ) -> Response:
        """Admins: a page's image, as ``/api/claims/{id}/image`` sends it, for the line
        images on the admin page: page ``page`` of ``book`` (default: my chosen book)."""
        admin(who)
        return _image(c, claims.book_named(c, who, book), page)

    @app.post("/api/admin/typos")
    def post_typo(req: TypoVerdictRequest, c: Conn, who: SignedIn) -> dict:
        """Admins: a verdict on a typo (``typo_review.judge``): typo (with its class),
        not-typo, or misread (corrects the line by a decision)."""
        admin(who)
        return typo_review.judge(
            c,
            who,
            line_id=req.line_id,
            text=req.text,
            word=req.word,
            printed=req.printed,
            intended=req.intended,
            verdict=req.verdict,
            typo_class=req.typo_class,
            note=req.note,
        )

    @app.post("/api/admin/contributors/{contributor}/trust")
    def post_trust(
        contributor: int, req: TrustRequest, c: Conn, who: SignedIn, book: str | None = None
    ) -> dict:
        """Admins: set a contributor's trust on ``book`` (default: my chosen book;
        ``practice.set_trust``): practice, trained or paused, with an optional note;
        recorded in ``trust_change``."""
        admin(who)
        if req.trust not in practice.SETTABLE:
            raise Invalid(f"trust is set to one of {practice.SETTABLE}")
        row = practice.set_trust(
            c, contributor, req.trust, "admin", book=claims.book_named(c, who, book),
            admin=who["id"], note=req.note,
        )
        return {
            "contributor": row["id"],
            "book": row["book"],
            "trust": row["trust"],
            "trust_at": row["trust_at"].isoformat(),
        }

    @app.post("/api/admin/contributors/{contributor}/role")
    def post_role(contributor: int, req: RoleRequest, c: Conn, who: SignedIn) -> dict:
        """Admins: make a contributor a trusted labeler or set them back
        (``admin.set_role``: ``trusted`` or ``contributor``, with a required note;
        recorded in ``role_change``). 409 on an admin's row."""
        admin(who)
        return admin_stats.set_role(c, contributor, req.role, admin=who["id"], note=req.note)

    @app.get("/api/admin/contributors/{contributor}/practice")
    def get_practice_report(
        contributor: int, c: Conn, who: SignedIn, book: str | None = None
    ) -> dict:
        """Admins: a contributor's trust on ``book`` (default: my chosen book), its changes
        and every practice attempt there, each line's first save against the key and its
        plant (``practice.report``), with the book's title, and their role with its
        changes (``admin.role_report``)."""
        admin(who)
        book = claims.book_named(c, who, book)
        return {
            **practice.report(c, contributor, book),
            "book_title": ex.title_of(book),
            **admin_stats.role_report(c, contributor),
        }

    @app.post("/api/practice")
    def post_practice(c: Conn, who: Me) -> dict:
        """Start my next practice page, or reopen the one I have open: its package."""
        if settings.rate_limits:
            limiter.take("claim", who["id"], CLAIMS)
        a = practice.start(c, who)
        return practice.package(c, who, a["id"])

    @app.get("/api/practice/{attempt_id}")
    def get_practice(attempt_id: int, c: Conn, who: Me) -> dict:
        return practice.package(c, who, attempt_id)

    @app.put("/api/practice/{attempt_id}/lines/{page_key}/{geom}")
    def put_practice_line(
        attempt_id: int, page_key: str, geom: str, req: SaveRequest, c: Conn, who: Me
    ) -> dict:
        if req.typos:
            raise Invalid("typo marks aren't taken on practice pages")
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return practice.save(
            c,
            who,
            attempt_id,
            f"{page_key}/{geom}",
            client_id=req.client_id,
            text=req.text,
            key=req.key,
            status=req.status,
            seconds=req.seconds,
        )

    @app.post("/api/practice/{attempt_id}/lines/{page_key}/{geom}/dispute")
    def post_practice_dispute(attempt_id: int, page_key: str, geom: str, c: Conn, who: Me) -> dict:
        """The key looks wrong: flag a line whose first save differs from it, for the
        maintainer to rule on (``practice.dispute``). Answers with the line's feedback."""
        if settings.rate_limits:
            limiter.take("save", who["id"], SAVES)
        return practice.dispute(c, who, attempt_id, f"{page_key}/{geom}")

    @app.get("/api/practice/{attempt_id}/result")
    def get_practice_result(attempt_id: int, c: Conn, who: Me) -> dict:
        return practice.result(c, who, attempt_id)

    @app.get("/api/practice/{attempt_id}/image")
    def get_practice_image(attempt_id: int, c: Conn, who: Me) -> Response:
        return _image(c, *practice.image_page(c, who, attempt_id))

    @app.post("/api/claims/{claim_id}/release")
    def post_release(claim_id: int, c: Conn, who: Me) -> dict:
        return claims.release(c, who, claim_id)

    @app.get("/api/claims/{claim_id}/image")
    def get_image(claim_id: int, c: Conn, who: Me) -> Response:
        """The page image. In the cloud, ``{url, expires}``: a signed URL for its object
        in ``LABELER_IMAGES_BUCKET`` (``images``), which the browser loads itself; JSON,
        not a redirect, so the request carrying the ID token never follows on to GCS.
        Locally, the file from ``LABELER_IMAGES_DIR``."""
        own = claims.own(c, who, claim_id)
        return _image(c, own["book"], own["page"])

    def _image(c: psycopg.Connection, book: str, page: int) -> Response:
        row = c.execute(
            "SELECT image FROM page WHERE book = %s AND page = %s", (book, page)
        ).fetchone()
        if row is None:
            raise NotFound(f"no page {page}")
        image = row["image"]
        if bucket is not None:
            url, expires = bucket.url(image)
            return JSONResponse({"url": url, "expires": expires.isoformat()})
        if settings.images_dir is None:
            raise NotFound("no page images configured (LABELER_IMAGES_BUCKET or _DIR)")
        path = (settings.images_dir / image).resolve()
        if not path.is_relative_to(settings.images_dir.resolve()) or not path.is_file():
            raise NotFound(f"no image for page {page}")
        return FileResponse(path)

    screen = settings.screen_dir()
    if screen is not None:  # local runs; Firebase Hosting serves these in the cloud
        app.mount("/", StaticFiles(directory=screen, html=True), name="web")

    return app


def refuse_dev_data(pool: ConnectionPool) -> None:
    """A database loaded with dev groups or a dev audit seed (``config``: ``groups_from``,
    ``seed``, or a book's own, ``chashots:seed``) runs only with dev sign-in, so it can't
    be mistaken for a frozen one."""
    try:
        with pool.connection() as c:
            dev = c.execute(
                "SELECT key FROM config WHERE (key IN ('groups_from', 'seed') "
                "OR key LIKE '%:groups_from' OR key LIKE '%:seed') AND value = '\"dev\"'"
            ).fetchall()
    except psycopg.errors.UndefinedTable:
        raise RuntimeError(
            "the database has no labeler schema (or a slice-1 one): run "
            "`python -m labeler.cli init-db` on a new database"
        ) from None
    if dev:
        keys = ", ".join(r["key"] for r in dev)
        raise RuntimeError(
            f"this database was loaded for development ({keys}): "
            "it runs only with LABELER_AUTH=dev"
        )
