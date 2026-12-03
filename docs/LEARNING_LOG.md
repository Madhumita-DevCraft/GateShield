# GateShield Learning Log

## Day 1 — Project Setup and Repository Understanding (2026-12-03)

### What I Learned
- **Open-Source Licensing:** A public GitHub repository without a `LICENSE` file does **not** grant permission to copy or redistribute its code (all rights remain reserved by the author). Always check `LICENSE` before reusing code.
- **Python `src/` Layout & `pyproject.toml`:** Placing source code under `src/gateshield/` and installing it in editable mode (`pip install -e ".[dev]"`) ensures Pytest tests the real package rather than relying on `sys.path` accidents.
- **Virtual Environments (`.venv`):** Isolates project dependencies from the global Python installation so different projects don't conflict.
- **Git Branching Discipline:** Never commit directly to `main`. Create a feature branch (`feature/project-foundation`), validate changes with `ruff` and `pytest`, and merge only after checks pass.

### New Concepts
- Virtual environments (`venv`)
- Editable package installs (`pip install -e`)
- `pyproject.toml` (PEP 621)
- Linting (`ruff`) vs Testing (`pytest`)
- Software licensing and attribution

### Commands Learned
- `git clone --depth 1 <url>` — shallow clone a repo to inspect it quickly
- `git init -b main` — initialize a Git repository with `main` as the default branch
- `git checkout -b feature/project-foundation` — create and switch to a feature branch
- `python -m venv .venv` — create an isolated Python virtual environment
- `pip install -e ".[dev]"` — install the package in editable mode with dev dependencies
- `ruff check .` — lint Python code for style and common bugs
- `pytest` — run the automated test suite

### Files Created
- `.gitignore`
- `pyproject.toml`
- `src/gateshield/__init__.py`
- `tests/__init__.py`
- `tests/test_smoke.py`
- `README.md`
- `DECISIONS.md`
- `docs/LEARNING_LOG.md`
- `docs/DAILY_PROGRESS.md`

### What I Can Now Explain Independently
- Why `.venv` and `.env` must be in `.gitignore`.
- Why checking a repository's `LICENSE` file is mandatory before reusing code.
- How `pyproject.toml` configures Ruff and Pytest alongside package dependencies.
