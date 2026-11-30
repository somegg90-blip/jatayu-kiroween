---
inclusion: always
---

# Tech Stack and Commands

## Stack

- Backend: Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2 (async) on SQLite, httpx, git CLI, Docker CLI. Tests: pytest, pytest-asyncio, Hypothesis. Lint: ruff (rules E, F, I; line length 100).
- Frontend: React 18, TypeScript (strict, `noImplicitOverride`), Vite 5, Tailwind 3, TanStack Query 5, axios. Lint: ESLint with `--max-warnings 0`.
- LLM: OpenAI-compatible or Anthropic clients, chosen by `LLM_PROVIDER` or the first key found. With no key, `DeterministicLLMClient` answers and verdicts say so.

## Commands

Run from the repository root.

| Task | Command |
| --- | --- |
| Backend lint | `python jatayu/scripts/check.py lint` |
| Backend tests | `python jatayu/scripts/check.py test` |
| Validate `.kiro` | `python jatayu/scripts/kiro_check.py all` |
| Run the API | `cd jatayu && python -m uvicorn src.main:app --port 8000` |
| Frontend dev server | `cd apps/web && npm run dev` (long-running: ask the user to start it) |
| Frontend typecheck and build | `cd apps/web && npm run build` |
| Frontend lint | `cd apps/web && npm run lint` |
| Try a resurrection | `cd jatayu && python scripts/try_resurrection.py owner/name` (needs Docker running) |
| Regenerate the Crew trace | `cd jatayu && python scripts/export_crew_trace.py` |

The backend virtualenv is `jatayu/.venv`. On Windows use `jatayu\.venv\Scripts\python.exe`.

## Conventions

- Every public function has a docstring and type hints. Prefer `from __future__ import annotations`.
- Async routes must not block: wrap git, filesystem walks and subprocesses in `asyncio.to_thread`.
- Pydantic models inherit `JataayuModel` (camelCase aliases, `populate_by_name`). Serialize with `by_alias=True`.
- New certificate fields are optional, so certificates stored before the change still load.
- Errors that reach clients are short and fixed. Tracebacks go to the server log only.
- Do not add a dependency without saying why; prefer the standard library.
- Before calling work done: backend tests and lint pass, frontend build and lint pass, `kiro_check.py all` passes.
