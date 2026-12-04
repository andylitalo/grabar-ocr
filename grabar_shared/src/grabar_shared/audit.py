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
# Which raw engine reading a pass-A line shows when both differ from the correctors'
# (the labeler, Phase 12 "The labeling screen"; maintainer, 2026-12-04): the first when
# its u is below 0.5.
ENGINE = "engine"


def audit_u(seed: str, stream: str, region: str) -> float:
    """A line's audit number *u* in [0, 1) for one ``stream`` of draws: the first 13 hex
    digits (52 bits) of sha256(``seed:stream:region``). Each line gets its own number,
    whatever the other lines are (Poisson sampling), and ``stream`` keeps the draws
    independent. The values are pinned by tests: they must never change."""
    digest = hashlib.sha256(f"{seed}:{stream}:{region}".encode()).hexdigest()
    return int(digest[:13], 16) / 16 ** 13


# The audit seed's file (``bookwide seed`` writes it in grabar-ocr-private; the
# labeler's ``load`` reads it): ``{"format": SEED_FORMAT, "layout", "seed", …}``.
SEED_FORMAT = "grabar-ocr audit seed"


def seed_sha256(seed: str) -> str:
    """The public commitment to a seed: sha256 of its hex string."""
    return hashlib.sha256(seed.encode("ascii")).hexdigest()


def check_seed(rec: dict, layout: str) -> str:
    """The seed of a seed file's record, or ValueError if it isn't a seed of ``layout``."""
    if rec.get("format") != SEED_FORMAT or rec.get("layout") != layout:
        raise ValueError(f"not an audit seed of layout {layout}")
    return rec["seed"]
