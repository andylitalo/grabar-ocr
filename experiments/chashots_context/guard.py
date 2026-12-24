"""The cost guard of the Ճաշոց context test (docs/backlog/chashots_context_test.md, section 4).

Every request the test sends goes through ``Guard``:

- **before** it, a *reservation* is written to the ledger: the request's counted input
  tokens at the input price plus ``max_tokens`` at the output price, its worst case. If the
  spend so far plus the reservation would pass ``CAP``, nothing is written or sent:
  ``CapReached``;
- **after** it, the reservation is *settled* with the reply's usage. A refused request is
  settled with its usage too, and a request the API rejected before answering (a 4xx error)
  at nothing. A call that raised with no usage (a timeout, a dropped connection, a server
  error) stays open, so it counts at its worst case. ``settle_by_hand`` settles it from the
  Console's figures, below its reservation only when asked to explicitly.

The ledger is one append-only JSONL file kept across runs and stages, at a fixed path apart
from any checkout or data root (``run.LEDGER``), so a restart can't reset the spend: ``spend`` is every settled cost plus every open reservation. A run killed
mid-call leaves its reservation open and counted in full. Stdlib only, and no network.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

CAP = 11.00  # dollars: the guard stops before this; the budget is $12 (maintainer, 2026-12-24)
PRICES = {"in": 4.00, "out": 20.00}  # Opus 5.5, dollars per million tokens, standard calls
MAX_TOKENS = 16_000  # per request: the pilot's largest answer was 7.1k, thinking included


def cost(tokens_in: int, tokens_out: int) -> float:
    """Dollars for a request's tokens at ``PRICES`` (thinking is billed as output)."""
    return (tokens_in * PRICES["in"] + tokens_out * PRICES["out"]) / 1_000_000


class CapReached(RuntimeError):
    """The next request's worst case would pass the cap: it isn't sent."""


@dataclass(frozen=True)
class Reservation:
    id: str
    usd: float


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Ledger:
    """The append-only file of reservations and settlements."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(s) for s in self.path.read_text(encoding="utf-8").splitlines() if s]

    def append(self, entry: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def totals(self) -> dict:
        """``spend`` (settled + open), ``settled``, ``open`` (dollars), and counts."""
        reserved: dict[str, float] = {}
        settled: dict[str, float] = {}
        for e in self.entries():
            if e["kind"] == "reserve":
                reserved[e["id"]] = e["usd"]
            elif e["kind"] == "settle":
                settled[e["id"]] = e["usd"]
        open_ = {i: u for i, u in reserved.items() if i not in settled}
        return {"spend": sum(settled.values()) + sum(open_.values()),
                "settled": sum(settled.values()), "open": sum(open_.values()),
                "requests": len(reserved), "open_requests": len(open_)}

    def spend(self) -> float:
        return self.totals()["spend"]

    def open_reservations(self) -> list[dict]:
        settled = {e["id"] for e in self.entries() if e["kind"] == "settle"}
        return [e for e in self.entries() if e["kind"] == "reserve" and e["id"] not in settled]


class Guard:
    """Reserve before a request, settle after; refuse a request that would pass ``cap``."""

    def __init__(self, ledger: Ledger, cap: float = CAP) -> None:
        self.ledger = ledger
        self.cap = cap

    def left(self) -> float:
        return self.cap - self.ledger.spend()

    def reserve(self, tokens_in: int, max_tokens: int, **meta) -> Reservation:
        usd = cost(tokens_in, max_tokens)
        spend = self.ledger.spend()
        if spend + usd > self.cap:
            raise CapReached(f"spent ${spend:.2f} of ${self.cap:.2f}; the next request could "
                             f"cost ${usd:.2f}, so it isn't sent")
        res = Reservation(uuid.uuid4().hex, usd)
        self.ledger.append({"kind": "reserve", "id": res.id, "at": _now(), "in": tokens_in,
                            "max_out": max_tokens, "usd": round(usd, 6), **meta})
        return res

    def settle(self, res: Reservation, usage: dict, outcome: str = "ok") -> float:
        """Record the request's billed usage (``{"in", "out", "served_by"?}``); its cost."""
        usd = cost(usage["in"], usage["out"])
        self.ledger.append({"kind": "settle", "id": res.id, "at": _now(), "in": usage["in"],
                            "out": usage["out"], "usd": round(usd, 6),
                            "served_by": usage.get("served_by"), "outcome": outcome})
        return usd

    def settle_by_hand(self, res_id: str, usd: float, note: str, *,
                       below_reservation: bool = False) -> None:
        """Settle an open reservation at ``usd``, as the Console bills it; ``note`` says why.
        Below the reservation's own amount only with ``below_reservation``: by default an
        open request stays counted at its worst case."""
        res = {e["id"]: e for e in self.ledger.open_reservations()}.get(res_id)
        if res is None:
            raise ValueError(f"{res_id} is not an open reservation")
        if usd < 0:
            raise ValueError("a cost is never negative")
        if usd < res["usd"] and not below_reservation:
            raise ValueError(f"${usd:.4f} is below the reservation's ${res['usd']:.4f}: "
                             "pass below_reservation to settle it lower")
        self.ledger.append({"kind": "settle", "id": res_id, "at": _now(), "usd": round(usd, 6),
                            "outcome": f"by hand: {note}"})
