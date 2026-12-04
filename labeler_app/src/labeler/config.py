"""Settings, from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

LEASE = timedelta(days=7)  # a claim's lease, renewed by any save (Phase 12, "Claims")


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth: str = "firebase"            # "firebase", or "dev" (local only)
    firebase_project: str = "grabar-ocr"
    images_dir: Path | None = None    # local page images; cloud serving is decided at deploy
    lease: timedelta = LEASE

    @classmethod
    def from_env(cls) -> "Settings":
        images = os.environ.get("LABELER_IMAGES_DIR")
        return cls(database_url=os.environ["LABELER_DATABASE_URL"],
                   auth=os.environ.get("LABELER_AUTH", "firebase"),
                   firebase_project=os.environ.get("LABELER_FIREBASE_PROJECT", "grabar-ocr"),
                   images_dir=Path(images) if images else None)
