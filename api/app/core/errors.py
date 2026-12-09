"""Errors that cross module boundaries. Each maps to a clear HTTP response in `app.main`."""


class ConfigError(Exception):
    """Misconfiguration the operator must fix (surfaced as a readable message, never a trace)."""


class DocumentRejected(Exception):
    """A user-correctable problem with an upload. `status_code` maps to the HTTP response."""

    def __init__(self, reason: str, status_code: int = 422) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


class PreconditionFailed(Exception):
    """The request is valid but the system is not ready for it (e.g. no resume yet)."""

    def __init__(self, reason: str, status_code: int = 409) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code
