"""Runtime diagnostics helpers."""

from collections import deque
from time import perf_counter


class FpsMeter:
    def __init__(self, window_size: int = 30) -> None:
        if window_size < 2:
            raise ValueError("window_size must be at least 2")
        self._times: deque[float] = deque(maxlen=window_size)

    def tick(self) -> float:
        now = perf_counter()
        self._times.append(now)
        if len(self._times) < 2:
            return 0.0
        elapsed = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / elapsed if elapsed > 0 else 0.0
