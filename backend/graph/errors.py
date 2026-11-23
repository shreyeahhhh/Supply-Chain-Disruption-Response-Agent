"""Exceptions the instrumentation maps to routes (plan §7.2)."""

from __future__ import annotations


class InputValidationError(ValueError):
    """The uploaded signal is invalid (Signal Intake). Routed to controlled_error."""

    def __init__(self, message: str, *, code: str = "INVALID_INPUT", field: str | None = None):
        self.code = code
        self.field = field
        super().__init__(message)


class BlockingDataError(RuntimeError):
    """Supplier Context found a blocking data flag. Routed to controlled_error (status failed)."""

    def __init__(self, message: str, flags: list[dict]):
        self.code = "BLOCKING_DATA_FLAG"
        self.flags = flags
        super().__init__(message)


class GuardViolation(RuntimeError):
    """A workflow safeguard was violated (e.g. reporting without approval). Routed to controlled_error."""

    def __init__(self, message: str, *, code: str = "GUARD_VIOLATION"):
        self.code = code
        super().__init__(message)


class RequestRejected(ValueError):
    """A start or resume request cannot be applied (the run is unchanged; a paused run stays paused).

    ``status`` follows the HTTP semantics the API (T10) will map to: 404 unknown run, 409 wrong
    state or disallowed action, 422 invalid body, 403 actor not permitted.
    """

    def __init__(self, message: str, *, status: int):
        self.status = status
        super().__init__(message)
