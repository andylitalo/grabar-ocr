"""Who is asking: a Firebase ID token in the ``Authorization`` header (Firebase Hosting
strips cookies other than ``__session``; Phase 12, "Cloud"), or, locally, a dev stub.

The token is verified with google-auth's ``verify_firebase_token`` (audience: the
Firebase project), as in the infrastructure smoke test. The ``*.run.app`` URL is
reachable without Hosting, so every route but health checks the token itself.
"""

from __future__ import annotations

import os
from typing import Protocol

from fastapi import Request

from .errors import LabelerError


class Unauthenticated(LabelerError):
    status = 401


class Authenticator(Protocol):
    def uid(self, request: Request) -> str:
        """The caller's Firebase user id; ``Unauthenticated`` if there is none."""


class FirebaseAuth:
    def __init__(self, project: str) -> None:
        import google.auth.transport.requests

        self.project = project
        self._transport = google.auth.transport.requests.Request()

    def uid(self, request: Request) -> str:
        from google.oauth2 import id_token

        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise Unauthenticated("sign in")
        try:
            claims = id_token.verify_firebase_token(token, self._transport, audience=self.project)
        except ValueError:
            raise Unauthenticated("sign in again") from None
        if not claims or not claims.get("sub"):
            raise Unauthenticated("sign in again")
        return claims["sub"]


class DevAuth:
    """Local only: the user id is the ``X-Dev-User`` header. Refuses to exist on Cloud
    Run (``K_SERVICE`` is set there)."""

    def __init__(self) -> None:
        if os.environ.get("K_SERVICE"):
            raise RuntimeError("LABELER_AUTH=dev is for local runs; refusing on Cloud Run")

    def uid(self, request: Request) -> str:
        uid = request.headers.get("x-dev-user")
        if not uid:
            raise Unauthenticated("no X-Dev-User header")
        return uid


def authenticator(mode: str, project: str) -> Authenticator:
    if mode == "firebase":
        return FirebaseAuth(project)
    if mode == "dev":
        return DevAuth()
    raise ValueError(f"unknown auth mode {mode!r}; expected 'firebase' or 'dev'")
