"""Tests for Day 13 feature engineering and Isolation Forest anomaly detection."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gateshield.ml.anomaly_detector import TrafficAnomalyDetector
from gateshield.ml.features import (
    FEATURE_NAMES,
    TrafficWindowFeatures,
    extract_window_features,
    features_to_matrix,
)


def _make_baseline_windows(count: int = 20) -> list[TrafficWindowFeatures]:
    base = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    windows: list[TrafficWindowFeatures] = []
    for i in range(count):
        windows.append(
            TrafficWindowFeatures(
                window_start=base + timedelta(minutes=i),
                client_id="cli-normal",
                request_count=20 + (i % 4),
                error_rate=0.02,
                rate_limited_ratio=0.0,
                avg_latency_ms=14.0 + (i % 3),
                p95_latency_ms=25.0 + (i % 4),
                unique_paths=3,
            )
        )
    return windows


def test_extract_window_features_aggregates_by_bucket_and_client() -> None:
    t0 = datetime(2026, 12, 5, 12, 0, 5, tzinfo=UTC)
    records = [
        {
            "created_at": t0,
            "client_id": "c1",
            "status_code": 200,
            "rate_limit_decision": "allowed",
            "latency_ms": 10.0,
            "path": "/proxy/a",
        },
        {
            "created_at": t0 + timedelta(seconds=20),
            "client_id": "c1",
            "status_code": 429,
            "rate_limit_decision": "denied",
            "latency_ms": 20.0,
            "path": "/proxy/b",
        },
        {
            "created_at": t0 + timedelta(seconds=30),
            "client_id": "c2",
            "status_code": 500,
            "rate_limit_decision": "allowed",
            "latency_ms": 100.0,
            "path": "/proxy/a",
        },
    ]
    windows = extract_window_features(records, window_seconds=60)
    assert len(windows) == 2

    c1_win = next(w for w in windows if w.client_id == "c1")
    assert c1_win.request_count == 2
    assert c1_win.error_rate == 0.5
    assert c1_win.rate_limited_ratio == 0.5
    assert c1_win.avg_latency_ms == 15.0
    assert c1_win.unique_paths == 2

    empty_mat = features_to_matrix([])
    assert empty_mat.shape == (0, len(FEATURE_NAMES))


def test_isolation_forest_trains_detects_anomalies_and_roundtrips(tmp_path: Path) -> None:
    detector = TrafficAnomalyDetector(contamination=0.05, random_state=42)

    with pytest.raises(RuntimeError):
        detector.detect(_make_baseline_windows(2))

    with pytest.raises(ValueError):
        detector.fit(_make_baseline_windows(3))

    baseline = _make_baseline_windows(25)
    summary = detector.fit(baseline)
    assert summary["sample_count"] == 25
    assert detector.is_trained is True

    normal_window = TrafficWindowFeatures(
        window_start=datetime(2026, 12, 5, 11, 0, tzinfo=UTC),
        client_id="cli-normal",
        request_count=21,
        error_rate=0.02,
        rate_limited_ratio=0.0,
        avg_latency_ms=15.0,
        p95_latency_ms=26.0,
        unique_paths=3,
    )
    attack_window = TrafficWindowFeatures(
        window_start=datetime(2026, 12, 5, 11, 1, tzinfo=UTC),
        client_id="cli-burst",
        request_count=350,
        error_rate=0.85,
        rate_limited_ratio=0.75,
        avg_latency_ms=420.0,
        p95_latency_ms=980.0,
        unique_paths=45,
    )

    results = detector.detect([normal_window, attack_window])
    assert len(results) == 2
    assert results[0].is_anomaly is False
    assert results[1].is_anomaly is True
    assert results[1].anomaly_score < results[0].anomaly_score
    assert "elevated_request_count" in results[1].reasons
    assert "high_error_rate" in results[1].reasons

    model_path = tmp_path / "models" / "isolation_forest.joblib"
    detector.save(model_path)
    reloaded = TrafficAnomalyDetector.load(model_path)
    reloaded_results = reloaded.detect([normal_window, attack_window])
    assert [r.is_anomaly for r in reloaded_results] == [False, True]
