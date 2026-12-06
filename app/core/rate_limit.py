"""In-memory thread-safe sliding-window rate limiter for login brute-force protection."""
from collections import deque
import threading
import time

from app.core.exceptions import AppError


class LoginRateLimiter:
    def __init__(self, max_failures: int = 10, window_seconds: int = 300):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = {}

    def _prune(self, dq: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._attempts.get(key)
            if dq is None:
                return
            self._prune(dq, now)
            if len(dq) >= self.max_failures:
                raise AppError(
                    429,
                    "TOO_MANY_REQUESTS",
                    "Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau ít phút",
                )

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._attempts.setdefault(key, deque())
            self._prune(dq, now)
            dq.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)


login_rate_limiter = LoginRateLimiter(max_failures=10, window_seconds=300)
