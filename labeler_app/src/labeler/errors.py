"""What a request can fail with; the app maps each to its HTTP status."""

from __future__ import annotations


class LabelerError(Exception):
    status = 400


class NotFound(LabelerError):
    status = 404


class Forbidden(LabelerError):
    status = 403


class Conflict(LabelerError):
    """The request raced something (a re-verify, a release, a lapsed lease, another
    claim): the client reloads."""

    status = 409


class Invalid(LabelerError):
    status = 422
