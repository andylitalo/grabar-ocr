"""Settings, from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

# The labeling screen's static files, served by the app for local runs (Firebase
# Hosting serves them in the cloud): labeler_app/web in a checkout.
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
LEASE = timedelta(days=7)  # a claim's lease, renewed by any save (Phase 12, "Claims")


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth: str = "firebase"  # "firebase", or "dev" (local only)
    firebase_project: str = "grabar-ocr"
    images_dir: Path | None = None  # local page images; cloud serving is decided at deploy
    lease: timedelta = LEASE
    web_dir: Path | None = WEB_DIR if WEB_DIR.is_dir() else None

    @classmethod
    def from_env(cls) -> "Settings":
        images = os.environ.get("LABELER_IMAGES_DIR")
        web = os.environ.get("LABELER_WEB_DIR")
        return cls(
            database_url=os.environ["LABELER_DATABASE_URL"],
            auth=os.environ.get("LABELER_AUTH", "firebase"),
            firebase_project=os.environ.get("LABELER_FIREBASE_PROJECT", "grabar-ocr"),
            images_dir=Path(images) if images else None,
            **({"web_dir": Path(web)} if web else {}),
        )
