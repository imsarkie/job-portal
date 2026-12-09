class DocumentRejected(Exception):
    """A user-correctable problem with an upload. `status_code` maps to the HTTP response."""

    def __init__(self, reason: str, status_code: int = 422) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code
