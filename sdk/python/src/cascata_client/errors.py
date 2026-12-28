"""What can go wrong, one type per case. No error ever holds the key."""

from __future__ import annotations

from collections.abc import Iterable

from .models import Freshness


class ApiError(Exception):
    """The base of all errors of this package.

    `status` is None if there was no answer. `retry_after` is in seconds.
    """

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None,
                 request_id: str | None = None, retry_after: float | None = None,
                 details: Iterable[str] = (), freshness: Freshness | None = None) -> None:
        super().__init__(message)
        self.message, self.status, self.code = message, status, code
        self.request_id, self.retry_after = request_id, retry_after
        self.details, self.freshness = list(details), freshness

    def __str__(self) -> str:
        about = [f"{k} {v}" for k, v in (("status", self.status), ("code", self.code),
                                         ("request", self.request_id)) if v is not None]
        return f"{self.message} ({', '.join(about)})" if about else self.message


class InvalidRequest(ApiError):
    """A value in the request is not valid. Asking again does not help."""


class AuthenticationError(ApiError):
    """401: the key is missing, wrong, revoked or expired."""


class PermissionDenied(ApiError):
    """403: the key is good but may not read this."""


class NotFound(ApiError):
    """404: there is no such event, company, sector or evidence."""


class NotAssessed(NotFound):
    """404 `not_assessed`: the event is known but has no figures. This is not a zero effect."""


class RateLimited(ApiError):
    """429: too many requests. See `retry_after`."""


class DataChanged(ApiError):
    """409: the data changed between two pages. Start again from the first page."""


class ServerError(ApiError):
    """The server failed, or its answer cannot be used."""


class StaleData(ServerError):
    """503 `stale_data`: the data is too old and `require_fresh` was set. See `freshness`."""


class PartUnavailable(ServerError):
    """503 `part_unavailable`: a part of the data is missing or damaged."""


class BadAnswer(ServerError):
    """The answer is damaged, too large, a redirect, or does not have the agreed shape."""


class NetworkError(ApiError):
    """No complete answer: no connection, a broken one, or no time left."""


class DeadlineExceeded(NetworkError):
    """The time for the whole call is over."""


class CircuitOpen(NetworkError):
    """Too many calls failed in a row, so this one was not sent. See `retry_after`."""
