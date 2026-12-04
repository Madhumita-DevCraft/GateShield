"""Tests validating Day 12 Docker, Prometheus, and Grafana observability artifacts."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_docker_files_and_compose_services_exist() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim" in dockerfile
    assert "USER gateshield" in dockerfile
    assert "EXPOSE 8000" in dockerfile

    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert ".venv" in dockerignore
    assert ".env" in dockerignore

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for service in ("postgres:", "redis:", "mock-upstream:", "gateway:", "prometheus:", "grafana:"):
        assert service in compose
    assert "alembic upgrade head" in compose


def test_prometheus_and_grafana_provisioning_configs() -> None:
    prom_cfg = (ROOT / "observability" / "prometheus" / "prometheus.yml").read_text(
        encoding="utf-8"
    )
    assert "gateshield-gateway" in prom_cfg
    assert "metrics_path: /metrics" in prom_cfg
    assert "gateway:8000" in prom_cfg

    ds_cfg = (
        ROOT
        / "observability"
        / "grafana"
        / "provisioning"
        / "datasources"
        / "prometheus.yml"
    ).read_text(encoding="utf-8")
    assert "http://prometheus:9090" in ds_cfg
    assert "isDefault: true" in ds_cfg

    dash_prov = (
        ROOT
        / "observability"
        / "grafana"
        / "provisioning"
        / "dashboards"
        / "dashboards.yml"
    ).read_text(encoding="utf-8")
    assert "/var/lib/grafana/dashboards" in dash_prov

    dashboard_path = (
        ROOT / "observability" / "grafana" / "dashboards" / "gateshield-overview.json"
    )
    dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))
    assert dashboard["uid"] == "gateshield-overview"
    exprs = " ".join(
        target["expr"]
        for panel in dashboard["panels"]
        for target in panel.get("targets", [])
    )
    for metric in (
        "gateshield_requests_total",
        "gateshield_request_duration_seconds_bucket",
        "gateshield_rate_limit_decisions_total",
        "gateshield_circuit_breaker_state",
        "gateshield_upstreams_healthy",
        "gateshield_upstream_errors_total",
    ):
        assert metric in exprs
