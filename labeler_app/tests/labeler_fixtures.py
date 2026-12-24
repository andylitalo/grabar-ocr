"""The labeler tests' fixture data and helpers."""

from __future__ import annotations

import hashlib

# page -> its lines' prefills (None: no reading). Line n of page p is p<p>.00<n>.
PAGES = {520: ["Սկիզբն աւետա-", "Ս. Ղուկ. Բ. 8.", None], 521: ["Ա", "Բ"], 522: ["Գ"]}
PEOPLE = ("alice", "bob", "carol")
# A made-up contact address for apps that run without dev sign-in (labeler.agreement)
CONTACT = "maintainer@example.invalid"


def region(page: int, n: int) -> str:
    return f"p{page}/{hashlib.sha256(f'{page}.{n}'.encode()).hexdigest()[:16]}"


def as_(uid: str) -> dict:
    return {"X-Dev-User": uid}


def texts(line: dict) -> list[str]:
    """The texts a package line shows, in the order shown."""
    return [o["text"] for o in line["options"]]


def open_pages(client, uid: str) -> list[int]:
    """The pages of ``uid``'s finished claims they can still correct (``GET /api/progress``,
    ``finished``), latest first."""
    finished = client.get("/api/progress", headers=as_(uid)).json()["finished"]
    return [e["page"] for e in finished if e["editable"]]


def agree(conn, uid: str) -> None:
    """``uid`` accepts the current contributor agreement (``labeler.agreement``), as the
    tests of real work need: the work routes refuse anyone who hasn't."""
    from labeler.agreement import AGREEMENT, version
    from labeler.config import TEXTS

    n, _ = version((TEXTS / AGREEMENT).read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO agreement_acceptance (contributor, version) "
        "SELECT id, %s FROM contributor WHERE uid = %s ON CONFLICT DO NOTHING",
        (n, uid),
    )


def registry_with(tmp_path, monkeypatch, book: str, status: str | None = None, extra: str = ""):
    """The book registry with ``book``'s status set to ``status`` (unchanged if None) and
    ``extra`` entries after it, chosen for the test through ``GRABAR_BOOKS_REGISTRY``."""
    from grabar_shared import catalogue

    text = catalogue.CHECKOUT_REGISTRY.read_text(encoding="utf-8")
    if status is not None:
        head, _, rest = text.partition(f"[{book}]\n")
        assert rest, book
        was = f'status = "{catalogue.load(catalogue.CHECKOUT_REGISTRY)[book].status}"'
        text = head + f"[{book}]\n" + rest.replace(was, f'status = "{status}"', 1)
    path = tmp_path / "books.toml"
    path.write_text(text + extra, encoding="utf-8")
    monkeypatch.setenv(catalogue.ENV, str(path))
    if status is not None:
        assert catalogue.book(book).status == status
    return path
