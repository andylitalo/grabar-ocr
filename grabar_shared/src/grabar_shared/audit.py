"""The audit draw (Phase 11, "The model behind the bound"; Phase 12, "Progressive
review"): each line's own random number *u* per stream of draws, from a seed kept in
``grabar-ocr-private``. The book-wide run (``dev/ocr_eval/bookwide.py``) and the labeler's
seeding (``labeler.cli load``) draw with this one function. Stdlib only."""

from __future__ import annotations

import hashlib

# The streams in use: a consensus line is an audit line of a round when its u is below
# the round's share; a package line shows an empty box when its u is below BLANK_RATE.
CONSENSUS_AUDIT = "consensus-audit"
BLANK = "blank"


def audit_u(seed: str, stream: str, region: str) -> float:
    """A line's audit number *u* in [0, 1) for one ``stream`` of draws: the first 13 hex
    digits (52 bits) of sha256(``seed:stream:region``). Each line gets its own number,
    whatever the other lines are (Poisson sampling), and ``stream`` keeps the draws
    independent. The values are pinned by tests: they must never change."""
    digest = hashlib.sha256(f"{seed}:{stream}:{region}".encode()).hexdigest()
    return int(digest[:13], 16) / 16 ** 13
