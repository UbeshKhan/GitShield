# Contributing to GitShield

Thanks for helping improve GitShield. A few ground rules.

## Before you start

- Read [`ARCHITECTURE.md`](ARCHITECTURE.md) so you understand the pipeline
  and where pieces fit.
- Work in a clean branch off `main`: `git checkout -b feat/<short-name>`.
- **Do not** create new git remotes or branches in the shared repo; branch
  locally.

## Development loop

```bash
# from the repo root, with the venv activated
uvicorn app.main:app --reload --app-dir backend   # terminal 1
pytest backend/tests -v                            # terminal 2
```

Always run the test suite before committing. The tests are hermetic (no
network, no API keys).

## Code conventions

- **Type-hint everything.** Use `from __future__ import annotations` at the
  top of modules.
- **Read-only guarantee.** The pipeline must never write to GitHub, execute
  repository code, or modify the analyzed files. If you add a feature,
  re-check that invariant.
- **No secrets in logs or responses.** Register any new credential value
  with `utils.logging.register_secret` and never put it in a Pydantic schema.
- **Deterministic fallback.** Any new agent must fall back to a deterministic
  scanner when the LLM provider is unavailable, so a run always produces a
  useful result.
- **Validate external input.** Anything that reaches a URL, a file path, or
  a model must be validated.

## Linting

```bash
ruff check backend
ruff format --check backend
```

## Testing a new analyzer rule

1. Add the rule to `app/analyzers/<scanner>.py`.
2. Add a unit test in `backend/tests/test_analysis.py` that feeds a tiny
   in-memory source file and asserts the finding (severity, path, line,
   detection source `scanner`).
3. Keep rules conservative: high-signal, low false-positive.

## Licensing

GitShield is Apache-2.0. Code adapted from the reference project keeps its
Apache-2.0 provenance; see the attribution table in
[`ARCHITECTURE.md`](ARCHITECTURE.md#attribution).

## When you're done

Open a pull request describing:
- what changed and why,
- which pipeline stage it affects,
- the tests you added/updated,
- any new configuration variable (update `.env.example` and `docs/SETUP.md`).
