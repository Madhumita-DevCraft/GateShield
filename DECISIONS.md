# Architectural Decisions Log (DECISIONS.md)

This document records key architectural and engineering decisions for GateShield, including alternatives considered and trade-offs.

---

## ADR-001: Independent Implementation Over Code Reuse from Reference Repositories

- **Date:** 2026-12-03 (Day 1)
- **Status:** Accepted
- **Context:** Two GitHub repositories (`rahul-0153/Rate-Limiter` and `PYatiM/APIGATE`) were provided as learning references for API gateway and rate-limiting patterns.
- **Findings:** Upon inspecting both repositories, neither contains a `LICENSE` file or explicit open-source redistribution notice.
- **Decision:** Use both repositories strictly to study high-level architecture and patterns. Implement every GateShield module independently from scratch in a separate repository.
- **Trade-offs:** Writing from scratch takes more effort than adapting existing code, but ensures 100% legal compliance, clean modular structure (`src/gateshield`), and deep understanding of every line of code.

---

## ADR-002: `src/` Package Layout and `pyproject.toml`

- **Date:** 2026-12-03 (Day 1)
- **Status:** Accepted
- **Context:** Python projects can place code at the root (`app/`) or inside `src/<package>/`.
- **Decision:** Use `src/gateshield/` with `pyproject.toml` (PEP 621).
- **Alternatives Considered:** Flat `app/` directory with `requirements.txt`.
- **Trade-offs:** `src/` layout prevents accidental imports from the current working directory during testing and ensures tests run against the installed package. `pyproject.toml` centralizes package metadata, dependencies, Ruff, and Pytest configuration in one file.
