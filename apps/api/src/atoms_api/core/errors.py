class AtomsError(Exception):
    def __init__(self, message: str, *, code: str = "atoms_error", status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class NotFoundError(AtomsError):
    def __init__(self, message: str):
        super().__init__(message, code="not_found", status_code=404)


class VersionConflictError(AtomsError):
    def __init__(self, expected: int, actual: int):
        super().__init__(
            f"Project version conflict: expected {expected}, current version is {actual}",
            code="version_conflict",
            status_code=409,
        )


class PatchConflictError(AtomsError):
    def __init__(self, message: str):
        super().__init__(message, code="patch_conflict", status_code=409)


class UnauthorizedError(AtomsError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__(message, code="unauthorized", status_code=401)


class ForbiddenError(AtomsError):
    def __init__(self, message: str = "Access denied"):
        super().__init__(message, code="forbidden", status_code=403)


class QuotaExceededError(AtomsError):
    def __init__(self, limit: int):
        super().__init__(
            f"Monthly token quota of {limit} tokens has been reached",
            code="token_quota_exceeded",
            status_code=429,
        )


class RunnerUnavailableError(AtomsError):
    def __init__(self, message: str = "The isolated runner is unavailable"):
        super().__init__(message, code="runner_unavailable", status_code=503)


class RunnerRejectedError(AtomsError):
    def __init__(self, message: str):
        super().__init__(message, code="runner_rejected", status_code=422)


class UpstreamTimeoutError(AtomsError):
    def __init__(self, message: str = "The model provider stopped responding"):
        super().__init__(message, code="upstream_timeout", status_code=504)


def client_safe_message(error: BaseException) -> str:
    """Domain errors carry curated text; anything else must not leak internals."""
    if isinstance(error, AtomsError):
        return error.message
    return "The agent run failed unexpectedly; the server logs hold the details"


def error_code(error: BaseException, *, fallback: str) -> str:
    return error.code if isinstance(error, AtomsError) else fallback
