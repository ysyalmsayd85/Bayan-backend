from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class CircuitBreaker:
    name: str
    failure_threshold: int = 5
    recovery_seconds: float = 300.0
    _failures: int = 0
    _opened_at: float | None = None

    def allow(self) -> bool:
        if self._opened_at is None:
            return True
        # half-open probe after recovery window
        return (time.monotonic() - self._opened_at) >= self.recovery_seconds

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._opened_at = time.monotonic()

    @property
    def is_open(self) -> bool:
        return self._opened_at is not None and (time.monotonic() - self._opened_at) < self.recovery_seconds

    def snapshot(self) -> dict[str, object]:
        return {
            "name": self.name,
            "failures": self._failures,
            "open": self.is_open,
            "opened_at": self._opened_at,
        }
