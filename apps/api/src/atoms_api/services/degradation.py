import logging
import time
from datetime import UTC, datetime

logger = logging.getLogger("atoms.degradation")


class DegradationLatch:
    """Tracks a primary dependency outage so falling back stays visible and temporary.

    The previous behaviour set a boolean on first failure and never cleared it: a single
    MinIO or Redis blip pinned every later write to the in-process fallback, silently and
    permanently. This latch logs both directions and re-probes the primary after a
    cooldown so recovery is automatic.
    """

    def __init__(self, dependency: str, *, retry_after_seconds: float = 30.0) -> None:
        self._dependency = dependency
        self._retry_after_seconds = retry_after_seconds
        self._since: datetime | None = None
        self._last_error: str | None = None
        self._retry_at = 0.0
        self.failures = 0
        self.recoveries = 0

    @property
    def degraded(self) -> bool:
        return self._since is not None

    def should_try_primary(self) -> bool:
        return not self.degraded or time.monotonic() >= self._retry_at

    def record_failure(self, error: BaseException) -> None:
        self._retry_at = time.monotonic() + self._retry_after_seconds
        self._last_error = f"{type(error).__name__}: {error}"
        self.failures += 1
        if self._since is None:
            self._since = datetime.now(UTC)
            logger.warning(
                "%s unavailable, serving from fallback (retrying in %.0fs): %s",
                self._dependency,
                self._retry_after_seconds,
                self._last_error,
            )

    def record_success(self) -> None:
        if self._since is None:
            return
        logger.info(
            "%s recovered after %s", self._dependency, datetime.now(UTC) - self._since
        )
        self._since = None
        self._last_error = None
        self.recoveries += 1

    def status(self) -> dict[str, object]:
        return {
            "dependency": self._dependency,
            "degraded": self.degraded,
            "degraded_since": self._since.isoformat() if self._since else None,
            "last_error": self._last_error,
            "failures": self.failures,
            "recoveries": self.recoveries,
        }
