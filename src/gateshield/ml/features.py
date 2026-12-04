"""Feature engineering for time-windowed gateway traffic anomaly detection."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np

FEATURE_NAMES: tuple[str, ...] = (
    "request_count",
    "error_rate",
    "rate_limited_ratio",
    "avg_latency_ms",
    "p95_latency_ms",
    "unique_paths",
)


@dataclass(frozen=True, slots=True)
class TrafficWindowFeatures:
    """Aggregated traffic features for one client in one time bucket."""

    window_start: datetime
    client_id: str
    request_count: int
    error_rate: float
    rate_limited_ratio: float
    avg_latency_ms: float
    p95_latency_ms: float
    unique_paths: int

    def to_vector(self) -> list[float]:
        """Return ordered numeric feature vector matching FEATURE_NAMES."""
        return [
            float(self.request_count),
            float(self.error_rate),
            float(self.rate_limited_ratio),
            float(self.avg_latency_ms),
            float(self.p95_latency_ms),
            float(self.unique_paths),
        ]


def _get_field(record: Any, name: str, default: Any = None) -> Any:
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def _floor_timestamp(ts: datetime, window_seconds: int) -> datetime:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    epoch = int(ts.timestamp())
    bucket_epoch = (epoch // window_seconds) * window_seconds
    return datetime.fromtimestamp(bucket_epoch, tz=UTC)


def extract_window_features(
    records: Iterable[Any],
    *,
    window_seconds: int = 60,
) -> list[TrafficWindowFeatures]:
    """Aggregate raw audit log records into fixed-size time-window feature vectors."""
    if window_seconds <= 0:
        raise ValueError("window_seconds must be positive.")

    buckets: dict[tuple[datetime, str], list[Any]] = defaultdict(list)
    for rec in records:
        created_at = _get_field(rec, "created_at")
        if created_at is None:
            continue
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at)
        bucket_ts = _floor_timestamp(created_at, window_seconds)
        client_id = str(_get_field(rec, "client_id") or "anonymous")
        buckets[(bucket_ts, client_id)].append(rec)

    features: list[TrafficWindowFeatures] = []
    for (bucket_ts, client_id), items in sorted(buckets.items(), key=lambda kv: kv[0]):
        total = len(items)
        errors = 0
        rate_limited = 0
        latencies: list[float] = []
        paths: set[str] = set()

        for item in items:
            status_code = int(_get_field(item, "status_code", 200))
            decision = str(_get_field(item, "rate_limit_decision", "allowed"))
            latency = float(_get_field(item, "latency_ms", 0.0))
            path = str(_get_field(item, "path", "/"))

            if status_code >= 400:
                errors += 1
            if status_code == 429 or decision in ("denied", "degraded_deny"):
                rate_limited += 1
            latencies.append(max(0.0, latency))
            paths.add(path)

        lat_array = np.asarray(latencies, dtype=float)
        avg_lat = float(np.mean(lat_array))
        p95_lat = float(np.percentile(lat_array, 95))

        features.append(
            TrafficWindowFeatures(
                window_start=bucket_ts,
                client_id=client_id,
                request_count=total,
                error_rate=round(errors / total, 4),
                rate_limited_ratio=round(rate_limited / total, 4),
                avg_latency_ms=round(avg_lat, 3),
                p95_latency_ms=round(p95_lat, 3),
                unique_paths=len(paths),
            )
        )
    return features


def features_to_matrix(windows: list[TrafficWindowFeatures]) -> np.ndarray:
    """Convert a list of TrafficWindowFeatures into a 2D NumPy float matrix."""
    if not windows:
        return np.empty((0, len(FEATURE_NAMES)), dtype=float)
    return np.asarray([w.to_vector() for w in windows], dtype=float)
