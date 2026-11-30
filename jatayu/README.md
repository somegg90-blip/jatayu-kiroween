# JATAYU backend

FastAPI service behind the JATAYU Death Certificate UI. See the [project README](../README.md) for the overview and the **Implementation status** table.

## Run

```bash
cd jatayu
python -m venv .venv
.venv/Scripts/activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn src.main:app --port 8000
```

Open http://localhost:8000/docs for the OpenAPI UI. The SQLite file `jatayu.db` and its tables are created on startup.

Requirements: Python 3.11+, `git` on PATH. Docker on PATH is needed only for resurrection runs.

## API

Prefix `/api/v1`. JSON uses camelCase. POST routes need an `X-API-Key` header when `JATAYU_API_KEY` is set, and always outside development.

| Method | Path | Description | Success |
| --- | --- | --- | --- |
| `GET` | `/health` | Liveness | `200` |
| `POST` | `/repos/{repo_id}/autopsy` | Queue an analysis. Body: `{"repo": "owner/name"}`. Returns `{jobId, status}` | `202` |
| `GET` | `/repos/{repo_id}/status` | Latest job for the repository | `200` / `404` |
| `GET` | `/jobs/{job_id}` | One job | `200` / `404` |
| `POST` | `/inquest` | Run an analysis synchronously and return the certificate | `201` |
| `GET` | `/repos/{repo_id}/certificate` | Latest certificate for a repository | `200` / `404` |
| `GET` | `/certificates/{case_id}` | Certificate by case id (`cert-<repo_id>`) | `200` / `404` |
| `GET` | `/certificates/{case_id}/inquest-log` | Agent audit log | `200` / `404` |
| `GET` | `/certificates/{case_id}/timeline` | Scored timeline events | `200` / `404` |
| `GET` | `/evidence/{case_id}` | Evidence graph (co-cited evidence is linked) | `200` / `404` |
| `POST` | `/repos/{repo_id}/resurrect` | Queue a sandbox run of the latest spec | `202` / `404` |
| `GET` | `/repos/{repo_id}/resurrect` | Latest sandbox summary and proof of life | `200` / `404` |

Errors: `400` invalid or non-GitHub repository, `401` bad API key, `404` private or missing repository, `409` `repo_id` bound to another repository, `413` repository over the size limit, `422` no commit history or too little evidence for an inquest, `429` GitHub rate limit, local rate limit or too many running jobs, `502` GitHub unreachable.

Example:

```bash
curl -X POST localhost:8000/api/v1/repos/request-request/autopsy \
  -H "Content-Type: application/json" -d '{"repo":"request/request"}'
curl localhost:8000/api/v1/repos/request-request/status
curl localhost:8000/api/v1/repos/request-request/certificate
```

## Configuration

Environment variables use the `JATAYU_` prefix. A `.env` file is read. See [`.env.example`](.env.example).

| Variable | Default | Purpose |
| --- | --- | --- |
| `JATAYU_ENVIRONMENT` | `development` | Anything else requires `JATAYU_API_KEY` |
| `JATAYU_API_KEY` | none | Required `X-API-Key` for POST routes |
| `JATAYU_DATABASE_URL` | `sqlite+aiosqlite:///./jatayu.db` | Database |
| `JATAYU_GITHUB_TOKEN` | none | Raises the GitHub rate limit |
| `JATAYU_ARTIFACTS_PATH` | `./data/artifacts` | Generated specs and reports |
| `JATAYU_INQUEST_MIN_EVENTS` | `10` | Minimum timeline events before the Crew runs |
| `JATAYU_MAX_REPO_SIZE_KB` | `500000` | Largest repository to clone |
| `JATAYU_CLONE_TIMEOUT_SECONDS` | `300` | Clone timeout |
| `JATAYU_MAX_CONCURRENT_JOBS` | `2` | Concurrent analyses and sandbox runs |
| `JATAYU_RATE_LIMIT_PER_MINUTE` | `60` | Per client, mutating routes |
| `JATAYU_SANDBOX_ENABLED` | `true` | Set `false` where Docker is unavailable |
| `JATAYU_SANDBOX_IMAGE_NODE` / `_PYTHON` | `node:20-slim` / `python:3.11-slim` | Sandbox images |
| `JATAYU_SANDBOX_MEMORY`, `_CPUS`, `_PIDS_LIMIT` | `1g`, `1.0`, `256` | Container limits |
| `JATAYU_SANDBOX_INSTALL_NETWORK` | `true` | Network for installs only. Tests never get a network |
| `LLM_PROVIDER` | auto | `openai`, `anthropic`, `openrouter`, `fireworks`, `local` or `deterministic`. Unset picks the first provider that has a key, else the offline client |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `FIREWORKS_API_KEY` | none | Provider keys |

## Layout

```
src/
  main.py            app factory, CORS, DB init
  config.py          settings
  validation.py      repository and id validation
  api/               routes, errors, request guards
  ingestion/         git, GitHub, CI log parsing
  timeline/          DAG, scoring, changepoints
  inquest/           agents, engine (debate and rebuttal), LLM clients, steering loader
  specs/             resurrection spec writer
  defibrillator/     sandbox, build detection and measurement, task executor, reporter
  hooks/             six runtime pipeline hooks
  evidence/          evidence graph
  mcp_server.py      stdio MCP server (OSV, failed CI runs)
scripts/             check.py (lint/test), export_crew_trace.py
tests/               95 tests, including tests/test_properties (Hypothesis)
```

Design documents ([ARCHITECTURE.md](ARCHITECTURE.md), [DEFIBRILLATOR.md](DEFIBRILLATOR.md), [EVIDENCE_GRAPH.md](EVIDENCE_GRAPH.md), [INQUEST_AGENTS.md](INQUEST_AGENTS.md)) describe the target design and can be ahead of the code.

## Test and lint

```bash
python -m pytest        # 95 tests
python -m ruff check src tests
```

## Docker

```bash
JATAYU_API_KEY=change-me docker compose up --build
```

The compose service runs the API as a non-root user with a read-only filesystem and the sandbox disabled, because mounting the Docker socket would defeat the isolation. Run resurrection jobs from a host that has Docker.

## Troubleshooting

- **`401 Missing or invalid API key`**: set `JATAYU_API_KEY` and send it as `X-API-Key`, or run with `JATAYU_ENVIRONMENT=development` and no key.
- **`422 Insufficient evidence`**: the timeline has fewer than `JATAYU_INQUEST_MIN_EVENTS` events. The repository is too small or too young to analyze.
- **`429 GitHub API rate limit`**: set `JATAYU_GITHUB_TOKEN`.
- **Verdict mentions "Offline demo mode"**: no LLM key was found. Set `LLM_PROVIDER` and a key.
- **Resurrection fails with "sandbox could not run"**: Docker is missing or not running, or `JATAYU_SANDBOX_ENABLED=false`.
- **Reset local data**: stop the server and delete `jatayu.db` and `data/`.
