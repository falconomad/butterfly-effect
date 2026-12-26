"""Read-only client for the Butterfly Effect API. Context for research, never for orders."""

from .client import VERSION, Client
from .context import CompanyContext, ContextReader, Status
from .errors import (
    ApiError,
    AuthenticationError,
    BadAnswer,
    CircuitOpen,
    DataChanged,
    DeadlineExceeded,
    InvalidRequest,
    NetworkError,
    NotAssessed,
    NotFound,
    PartUnavailable,
    PermissionDenied,
    RateLimited,
    ServerError,
    StaleData,
)

__version__ = VERSION
__all__ = [
    "ApiError", "AuthenticationError", "BadAnswer", "CircuitOpen", "Client", "CompanyContext",
    "ContextReader", "DataChanged", "DeadlineExceeded", "InvalidRequest", "NetworkError",
    "NotAssessed", "NotFound", "PartUnavailable", "PermissionDenied", "RateLimited", "ServerError",
    "StaleData", "Status",
]
