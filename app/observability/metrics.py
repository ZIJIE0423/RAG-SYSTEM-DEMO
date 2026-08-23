from collections import Counter
from dataclasses import dataclass, field
from threading import Lock


@dataclass
class RequestMetrics:
    total_requests: int = 0
    status_counts: Counter[str] = field(default_factory=Counter)
    total_duration_ms: float = 0.0

    def __post_init__(self) -> None:
        self._lock = Lock()

    def record(self, *, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self.total_requests += 1
            self.status_counts[str(status_code)] += 1
            self.total_duration_ms += duration_ms

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "request_count": self.total_requests,
                "status_counts": dict(self.status_counts),
                "average_duration_ms": round(
                    self.total_duration_ms / self.total_requests, 3
                ) if self.total_requests else 0.0,
            }


request_metrics = RequestMetrics()
