"""The labeler tests' fixture data and helpers."""

from __future__ import annotations

import hashlib

# page -> its lines' prefills (None: no reading). Line n of page p is p<p>.00<n>.
PAGES = {520: ["Սկիզբն աւետա-", "Ս. Ղուկ. Բ. 8.", None], 521: ["Ա", "Բ"], 522: ["Գ"]}
PEOPLE = ("alice", "bob", "carol")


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
