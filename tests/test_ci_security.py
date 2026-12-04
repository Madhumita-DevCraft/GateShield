"""Tests for Day 18 CI/CD pipeline configuration and Bandit security checks."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_github_actions_ci_workflow_exists_and_runs_all_gates() -> None:
    ci_path = ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists()
    content = ci_path.read_text(encoding="utf-8")
    for required in (
        "ruff check .",
        "bandit -r src",
        "pytest",
        "docker compose config --quiet",
    ):
        assert required in content
