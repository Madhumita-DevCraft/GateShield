"""Isolation Forest anomaly detector for windowed gateway traffic."""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import ceil, log2
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from gateshield.ml.features import (
    FEATURE_NAMES,
    TrafficWindowFeatures,
    features_to_matrix,
)

_EULER_GAMMA = 0.5772156649

_REASON_LABELS: dict[str, str] = {
    "request_count": "elevated_request_count",
    "error_rate": "high_error_rate",
    "rate_limited_ratio": "high_rate_limited_ratio",
    "avg_latency_ms": "elevated_avg_latency",
    "p95_latency_ms": "latency_spike",
    "unique_paths": "high_path_fanout",
}


def _c_factor(n: int) -> float:
    """Average path length of unsuccessful search in a Binary Search Tree."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2.0 * (float(np.log(n - 1)) + _EULER_GAMMA) - (2.0 * (n - 1) / n)


@dataclass(slots=True)
class _IsolationNode:
    size: int
    split_feature: int | None = None
    split_value: float | None = None
    left: "_IsolationNode | None" = None
    right: "_IsolationNode | None" = None


def _build_tree(
    data: np.ndarray,
    height: int,
    max_height: int,
    rng: np.random.Generator,
) -> _IsolationNode:
    n_samples, n_features = data.shape
    if height >= max_height or n_samples <= 1:
        return _IsolationNode(size=n_samples)

    # Pick a feature with non-zero range to avoid degenerate splits
    candidate_features = [
        col for col in range(n_features) if float(np.ptp(data[:, col])) > 1e-12
    ]
    if not candidate_features:
        return _IsolationNode(size=n_samples)

    feat = int(rng.choice(candidate_features))
    col_min = float(np.min(data[:, feat]))
    col_max = float(np.max(data[:, feat]))
    split_val = float(rng.uniform(col_min, col_max))

    left_mask = data[:, feat] < split_val
    return _IsolationNode(
        size=n_samples,
        split_feature=feat,
        split_value=split_val,
        left=_build_tree(data[left_mask], height + 1, max_height, rng),
        right=_build_tree(data[~left_mask], height + 1, max_height, rng),
    )


def _path_length(point: np.ndarray, node: _IsolationNode, depth: int = 0) -> float:
    if node.split_feature is None or node.split_value is None:
        return float(depth) + _c_factor(node.size)
    if float(point[node.split_feature]) < node.split_value:
        if node.left is None:
            return float(depth) + _c_factor(node.size)
        return _path_length(point, node.left, depth + 1)
    if node.right is None:
        return float(depth) + _c_factor(node.size)
    return _path_length(point, node.right, depth + 1)


@dataclass(frozen=True, slots=True)
class AnomalyDetectionResult:
    """Anomaly scoring result for a single traffic window."""

    window_start: str
    client_id: str
    is_anomaly: bool
    anomaly_score: float
    request_count: int
    error_rate: float
    rate_limited_ratio: float
    avg_latency_ms: float
    p95_latency_ms: float
    unique_paths: int
    reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TrafficAnomalyDetector:
    """Trains and runs an Isolation Forest model on windowed traffic features."""

    def __init__(
        self,
        *,
        contamination: float = 0.05,
        n_estimators: int = 100,
        random_state: int = 42,
    ) -> None:
        if not 0.0 < contamination < 0.5:
            raise ValueError("contamination must be between 0.0 and 0.5.")
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state
        self._trees: list[_IsolationNode] = []
        self._sample_size: int = 256
        self._threshold: float = 0.0
        self._is_trained = False
        self._trained_at: str | None = None
        self._feature_means: np.ndarray | None = None
        self._feature_stds: np.ndarray | None = None

    @property
    def is_trained(self) -> bool:
        return self._is_trained

    def _standardize(self, matrix: np.ndarray) -> np.ndarray:
        if self._feature_means is None or self._feature_stds is None:
            raise RuntimeError("Detector statistics are not initialized.")
        safe_stds = np.where(self._feature_stds < 1e-9, 1.0, self._feature_stds)
        return (matrix - self._feature_means) / safe_stds

    def _raw_scores(self, scaled: np.ndarray) -> np.ndarray:
        """Compute decision scores (negative = more anomalous, positive = normal)."""
        c_n = _c_factor(self._sample_size)
        scores = np.empty(scaled.shape[0], dtype=float)
        for i, row in enumerate(scaled):
            avg_depth = sum(_path_length(row, tree) for tree in self._trees) / len(self._trees)
            # Standard Isolation Forest anomaly score in (0, 1]; > 0.5 indicates anomaly.
            # Convert to signed decision score (0.5 - s) so < 0 means anomalous.
            if c_n <= 0.0:
                s_val = 0.5
            else:
                s_val = 2.0 ** (-avg_depth / c_n)
            scores[i] = 0.5 - s_val
        return scores

    def fit(self, windows: list[TrafficWindowFeatures]) -> dict[str, Any]:
        """Train feature standardization + Isolation Forest on baseline traffic windows."""
        if len(windows) < 5:
            raise ValueError("At least 5 traffic windows are required to train the detector.")

        matrix = features_to_matrix(windows)
        self._feature_means = np.mean(matrix, axis=0)
        self._feature_stds = np.std(matrix, axis=0)
        scaled = self._standardize(matrix)

        n_samples = scaled.shape[0]
        self._sample_size = min(256, n_samples)
        max_height = max(1, ceil(log2(max(2, self._sample_size))))
        rng = np.random.default_rng(self.random_state)

        self._trees = []
        for _ in range(self.n_estimators):
            if n_samples > self._sample_size:
                indices = rng.choice(n_samples, size=self._sample_size, replace=False)
                subset = scaled[indices]
            else:
                subset = scaled
            self._trees.append(_build_tree(subset, 0, max_height, rng))

        train_scores = self._raw_scores(scaled)
        self._threshold = float(np.quantile(train_scores, self.contamination))
        self._is_trained = True
        self._trained_at = datetime.now(UTC).isoformat()

        return {
            "sample_count": len(windows),
            "feature_names": list(FEATURE_NAMES),
            "contamination": self.contamination,
            "trained_at": self._trained_at,
        }

    def detect(self, windows: list[TrafficWindowFeatures]) -> list[AnomalyDetectionResult]:
        """Score traffic windows and flag anomalous traffic patterns."""
        if not self._is_trained:
            raise RuntimeError("TrafficAnomalyDetector must be trained before calling detect().")
        if not windows:
            return []

        matrix = features_to_matrix(windows)
        scaled = self._standardize(matrix)
        scores = self._raw_scores(scaled)

        results: list[AnomalyDetectionResult] = []
        for idx, window in enumerate(windows):
            score = float(scores[idx])
            # Flag either when Isolation Forest isolates the point in the anomaly tail
            # or when any standardized feature exceeds 3.5 sigma beyond training baseline.
            max_z = float(np.max(np.abs(scaled[idx])))
            is_anomaly = score < self._threshold or max_z > 3.5
            reasons = self._explain_window(matrix[idx]) if is_anomaly else []
            results.append(
                AnomalyDetectionResult(
                    window_start=window.window_start.isoformat(),
                    client_id=window.client_id,
                    is_anomaly=is_anomaly,
                    anomaly_score=round(score, 4),
                    request_count=window.request_count,
                    error_rate=window.error_rate,
                    rate_limited_ratio=window.rate_limited_ratio,
                    avg_latency_ms=window.avg_latency_ms,
                    p95_latency_ms=window.p95_latency_ms,
                    unique_paths=window.unique_paths,
                    reasons=reasons,
                )
            )
        return results

    def _explain_window(self, vector: np.ndarray) -> list[str]:
        if self._feature_means is None or self._feature_stds is None:
            return []
        reasons: list[str] = []
        for idx, name in enumerate(FEATURE_NAMES):
            mean = float(self._feature_means[idx])
            std = float(self._feature_stds[idx])
            val = float(vector[idx])
            threshold = mean + max(2.0 * std, 1e-6)
            if val > threshold and val > mean * 1.5:
                reasons.append(_REASON_LABELS[name])
        return reasons

    def save(self, path: Path) -> None:
        """Persist trained detector artifacts to disk with joblib."""
        if not self._is_trained:
            raise RuntimeError("Cannot save an untrained TrafficAnomalyDetector.")
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, path)

    @classmethod
    def load(cls, path: Path) -> "TrafficAnomalyDetector":
        """Load a persisted TrafficAnomalyDetector from disk."""
        loaded = joblib.load(path)
        if not isinstance(loaded, cls):
            msg = f"Expected TrafficAnomalyDetector artifact, got {type(loaded).__name__}"
            raise TypeError(msg)
        return loaded
