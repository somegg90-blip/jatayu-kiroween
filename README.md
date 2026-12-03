# JATAYU

> Read the black box of a dead repository. Issue a verdict with evidence. Measure whether it can be revived.

JATAYU is a forensic engine for abandoned GitHub repositories. It reconstructs a repo's decline from git history, issues, pull requests and CI runs. A Crew of four agents debates the cause of death and cites timeline events for every claim. JATAYU then writes a resurrection spec and tries to verify a revival inside a locked-down Docker sandbox. The result is a Death Certificate and a Proof of Life that states plainly what was measured and what was not.

Built for Kiroween 2026, Resurrection category. Kiro usage is documented in [KIRO_USAGE.md](KIRO_USAGE.md).

## Pipeline

| Stage | What happens | Code |
| --- | --- | --- |
| 1. Autopsy | Clone (size and time limited), ingest git signals, GitHub issues, PRs and CI runs, build a scored timeline, tag events `healthy`/`declining`/`deceased`, derive time of death from the highest-scored event followed by a sustained activity drop, detect health changepoints | `jatayu/src/ingestion`, `jatayu/src/timeline` |
| 2. Inquest | Forensic, Architect, Product and Skeptic agents analyze the top-scoring events. The Forensic agent then answers the Skeptic. The verdict carries confidence and dissent | `jatayu/src/inquest` |
| 3. Resurrection plan | A Markdown spec with ordered tasks, risk, rollback commands and acceptance criteria | `jatayu/src/specs` |
| 4. Defibrillator | Install and test a throwaway copy in Docker, run automatable tasks, re-measure, report | `jatayu/src/defibrillator` |

Six runtime hooks gate and connect the stages ([`jatayu/src/hooks/pipeline.py`](jatayu/src/hooks/pipeline.py)). For example, the Crew refuses to run on a timeline with fewer than 10 events, and the sandbox refuses a spec with a dependency cycle.

## Implementation status

| Area | Status |
| --- | --- |
| Git, GitHub and CI ingestion, timeline scoring, changepoints | Implemented and unit tested |
| Crew (4 agents plus rebuttal), evidence-cited claims, dissent | Implemented. Needs an LLM key for real analysis. With no key, an offline template client answers and the verdict says so |
| Resurrection spec generation and validation | Implemented. Tasks come from a fixed template |
| Sandbox baseline measurement (Node.js with a test script, Python) | **Verified against real repositories in Docker.** `kriskowal/q` measured 243 passing tests in `node:20-slim` before and after; the Death Certificate page shows the result. The work directory is streamed into the container as a tar archive, so no host path is bind-mounted |
| Time of death and phased timeline | Time of death is derived from evidence (event ID, confidence, measured activity drop), not the last commit date. Timeline groups into healthy/declining/deceased phases with filters and "Jump to Decline" |
| Automated resurrection tasks | One: `npm audit fix` (no `--force`). Every other task is reported `skipped` with its reason |
| Pull request creation | **Not implemented.** `prLink` is always empty |
| Death Certificate web UI | Implemented |
| MCP server (OSV vulnerabilities, failed CI runs) | Implemented. Verified over stdio against the live OSV API |
| Property-based tests | Implemented (`jatayu/tests/test_properties`) |
| Auth and rate limiting | API key on POST routes and an in-memory rate limit. Not suitable for multi-instance deployment |

A Proof of Life is explicit about what was measured: `PULSE RESTORED` only when a sandbox run changed a failing build into a passing one with a non-empty passing test suite, `ALREADY PASSING` when the build was green before any change (a health measurement, not a resurrection), `PULSE NOT RESTORED` when it still fails, and `NOT VERIFIED` when nothing was executed. JATAYU never reports a red-to-green result it did not measure.

## Why JATAYU stands out

Assessed across the five dimensions used to evaluate the submission — without relying on any single impressive feature, because a weakness in any one dimension limits the whole.

### Potential impact

Software abandonment is a real operational problem: dependencies rot, maintainers leave, and the reason a project died is usually lost. JATAYU turns that lost knowledge into a durable, evidence-backed Death Certificate instead of speculation. It is useful to maintainers, teams inheriting orphaned dependencies, and digital-preservation work. The pipeline has been exercised on real repositories (`kriskowal/q`, `bower/bower`, `request/request`) rather than fixtures alone.

### Technological implementation

The Inquest is a four-agent Crew — Forensic, Architect, Product and Skeptic — with structured JSON outputs, a rule that every claim must cite timeline event IDs, a required dissent from the Skeptic, and a Forensic rebuttal. The project uses the full set of Kiro surfaces: specs, steering documents, hooks, a Crew manifest with a recorded trace, and MCP configuration, all summarised in [KIRO_USAGE.md](KIRO_USAGE.md) and backed by real files under [`.kiro/`](.kiro/). Engineering depth includes property-based tests with Hypothesis, 101 backend tests, a real LLM provider layer with a deterministic offline fallback, and a hardened Docker sandbox that streams its workdir into the container so the Docker socket and host paths are never shared.

### Design

This is a complete full-stack product, not a proof of concept: a FastAPI backend, a React/TypeScript/Tailwind frontend, asynchronous jobs with live progress, error boundaries, and a responsive forensic-themed UI. The Death Certificate page is the centrepiece — verdict, pulse trace, vitals, phased timeline, claims, evidence ledger, inquest log and Proof of Life. Time of death is derived from evidence and reported with the event ID, confidence and measured activity drop. The UI groups the timeline into healthy, declining and deceased phases with filters and a "Jump to Decline" action. Failures are designed into the product: missing data becomes a labelled placeholder, and an unverified resurrection is reported as such.

### Innovation / idea

The framing is the innovation: a forensic autopsy for software. A black box, a cause of death, an evidence ledger, an inquest, a defibrillator and a proof of life. Two constraints make it more than a metaphor: no claim survives without a cited timeline event, and no resurrection is called successful without a measured passing build. The Skeptic is structurally forbidden from agreeing with the leading hypothesis, which is how the system avoids fooling itself.

### Presentation

The product demonstrates itself in three steps: paste a repository URL, read the Death Certificate, click to verify a resurrection and read the Proof of Life. The visually distinctive certificate page tells the story on its own — the inquest log needs a brief shot rather than a long narration. The pitch and a shot-by-shot demo structure are drafted in [docs/DEVPOST_DRAFT.md](docs/DEVPOST_DRAFT.md). The honest closing is part of the presentation: when the Defibrillator cannot verify a fix, JATAYU says so with specific remaining risks instead of claiming a victory it did not measure.

## Quick start

Requirements: Python 3.11+, Node.js 18+, git. Docker is needed only for the Defibrillator.

```bash
# Backend (http://localhost:8000, docs at /docs)
cd jatayu
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn src.main:app --port 8000

# Frontend (http://localhost:5173)
cd apps/web
npm install
npm run dev
```

Set `LLM_PROVIDER` and the matching API key (see `jatayu/.env.example`) for real Crew analysis. Set `JATAYU_GITHUB_TOKEN` to avoid GitHub's anonymous rate limit.

Outside development, set `JATAYU_API_KEY`. POST routes then require an `X-API-Key` header.

## Live deployment (Railway)

[`railway.json`](railway.json) and the root [`Dockerfile`](Dockerfile) deploy the FastAPI backend from the repository root. The app binds to port **8080**, which matches Railway's default public-domain target port.

1. In Railway, create a project → **Deploy from GitHub repo** → select `jatayu-kiroween`.
2. Railway detects `railway.json` and builds with the root `Dockerfile`.
3. Add a **volume** mounted at `/data`. The app stores SQLite at `/data/jatayu.db` and generated reports under `/data/artifacts`. Without the volume, data is lost on every restart.
4. Set these variables on the service:

| Variable | Value |
| --- | --- |
| `JATAYU_API_KEY` | Any strong shared string |
| `JATAYU_GITHUB_TOKEN` | GitHub PAT with public-repo read access |
| `JATAYU_CORS_ORIGINS` | `["https://jatayu-kiroween.vercel.app","http://localhost:5173"]` |
| `LLM_PROVIDER` | `fireworks` |
| `FIREWORKS_API_KEY` | A Fireworks AI key |
| `LLM_MODEL` | `accounts/fireworks/models/llama-v3p1-8b-instruct` |
| `JATAYU_SANDBOX_ENABLED` | `false` (Railway containers have no Docker daemon) |
| `JATAYU_HOST_SANDBOX_ENABLED` | `true` to run validation commands directly on the host instead of in Docker |

With the process fallback enabled, the Defibrillator executes the same install/test commands in a throwaway directory on the Railway host. It produces real before/after measurements, but there is **no container isolation** — enable it only for trusted repositories. The Proof of Life states this explicitly.

5. Copy the generated Railway domain into the Vercel project's `VITE_API_BASE_URL`, e.g. `https://<your-service>.up.railway.app/api/v1`, and redeploy the frontend. `VITE_API_KEY` in Vercel must equal `JATAYU_API_KEY` in Railway.

The Defibrillator cannot execute inside Railway (no Docker daemon); the API returns an honest `NOT VERIFIED` proof of life. Run real sandbox verification locally with `jatayu/scripts/try_resurrection.py`.

## Live deployment (Render - alternative)

[`render.yaml`](render.yaml) is a Blueprint that deploys both services from this repository:

- `jatayu-api` → `https://jatayu-api.onrender.com` (FastAPI, port 10000)
- `jatayu-web` → `https://jatayu-web.onrender.com` (static build of `apps/web`)

In Render, choose **New → Blueprint**, connect the repository, and fill the four `sync: false` secrets:

| Variable | Where | Value |
| --- | --- | --- |
| `JATAYU_API_KEY` | `jatayu-api` | Any strong shared string |
| `VITE_API_KEY` | `jatayu-web` | **The same string** as above |
| `JATAYU_GITHUB_TOKEN` | `jatayu-api` | A GitHub PAT with public-repo read access |
| `FIREWORKS_API_KEY` | `jatayu-api` | A Fireworks AI key |

The frontend bundle contains `VITE_API_KEY` by design (anything named `VITE_*` is public). That is acceptable for a demo; a production deployment should proxy mutating requests server-side instead.

`JATAYU_SANDBOX_ENABLED=false` on Render because Render containers have no Docker daemon. The API still serves certificates, phased timelines, claims and evidence; Defibrillator runs must be executed on a host with Docker (see `jatayu/scripts/try_resurrection.py`). Free web services sleep after inactivity, so the first request after a pause takes a few seconds.

## Tests

```bash
cd jatayu && python -m pytest          # 101 tests, including property-based tests
cd apps/web && npm run build           # typecheck and production build
cd apps/web && npm run lint
```

## Repository layout

```
.kiro/            Kiro steering, hooks, specs, Crew manifest and MCP config
jatayu/           FastAPI backend (see jatayu/README.md)
apps/web/         React + TypeScript Death Certificate UI
docs/             Devpost draft
```

## Security notes

Repository references are validated and cloned only from `github.com`. Sandbox containers drop all capabilities, run read-only as a non-root user with memory, CPU and pid limits, and test commands run with no network. The Docker socket is never mounted, so the provided `docker-compose.yml` runs the API with the sandbox disabled. Run sandbox jobs on a host with Docker. Details are in [`.kiro/specs/security-hardening`](.kiro/specs/security-hardening).

## License

[MIT](LICENSE)
