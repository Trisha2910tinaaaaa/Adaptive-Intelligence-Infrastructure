class ValidationError(Exception):
    """User-facing validation problem. Rendered as JSON {error, field} by API error handlers."""

    def __init__(self, message: str, field: str | None = None, status: int = 400):
        super().__init__(message)
        self.message = message
        self.field = field
        self.status = status
