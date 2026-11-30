# Design Document: Security Hardening

## Overview

Validation moves to one module that every entry point uses. Request guards are FastAPI dependencies on POST routes. The sandbox builds a fixed `docker run` argument vector with no shell. Health reporting gains an explicit "not measured" state so that missing data is never displayed as a result.

## Architecture

```mermaid
flowchart LR
    Client -->|X-API-Key, rate limit| Guards[api/security.py]
    Guards --> Routes[api/routes.py]
    Routes -->|parse_github_repo| Validation[validation.py]
    Routes -->|clone_url only| Git[ingestion/git.py clone_repo]
    Routes --> GitHub[ingestion/github.py]
    Routes --> Defib[defibrillator]
    Defib -->|fixed argv, no shell| Sandbox[sandbox.py DockerSandbox]
    Sandbox -->|cap-drop ALL, read-only, non-root, limits| Docker[(docker)]
    MCP[mcp_server.py] -->|parse_github_repo| Validation
```

## Components and Interfaces

| Component | File | Interface |
| --- | --- | --- |
| Repository validation | `jatayu/src/validation.py` | `parse_github_repo(value) -> (owner, name)`, `clone_url(owner, name)`, `is_valid_repo_id(value)`, `REPO_ID_PATTERN` |
| Request guards | `jatayu/src/api/security.py` | `require_api_key`, `rate_limit`, `acquire_job_slot(limit)`, `release_job_slot()` |
| Clone | `jatayu/src/ingestion/git.py` | `clone_repo(url, dest, shallow, branch, timeout)` (git CLI only, `--` before the URL, `GIT_TERMINAL_PROMPT=0`) |
| Sandbox | `jatayu/src/defibrillator/sandbox.py` | `DockerSandbox.build_argv(...)`, `DockerSandbox.run(command, image, timeout, workdir, network)`; raises `SandboxError` or `SandboxUnavailableError` |
| Measurement | `jatayu/src/defibrillator/health.py` | `detect_build_system(path)`, `HealthChecker.measure_plan(plan, workdir, age)`, `unmeasured_snapshot()` |
| Task execution | `jatayu/src/defibrillator/executor.py` | `run_tasks(tasks, plan, sandbox, workdir, image)` |
| Error types | `jatayu/src/api/exceptions.py` | `InvalidRepoError` 400, `NonGitHubRepoError` 400, `RepoTooLargeError` 413, `TooManyJobsError` 429, `UpstreamUnavailableError` 502, `IngestionFailedError` 502 |

## Data Models

- `HealthSnapshot.measured: bool` (default `True`). `unmeasured_snapshot()` returns `measured=False`, `build_status=unknown`.
- `BuildStatus` gains `UNKNOWN`.
- `ExecutedTask.detail: str` records why a task was skipped or failed.
- `ResurrectionResult` and `SandboxRunSummary` replace a free-form dict and contain no raw output.

## Error Handling

| Condition | Response |
| --- | --- |
| Invalid or non-GitHub reference | 400 with a fixed message |
| Unknown or private repository | 404 |
| `repo_id` bound to another repository | 409 |
| Repository over size limit | 413 |
| GitHub rate limit, local rate limit, job cap | 429 |
| GitHub unreachable, history unreadable | 502 |
| Docker missing or stopped | Resurrection job fails with "The sandbox could not run (is Docker available?)". No snapshot is recorded. |
| Sandbox command timeout | Container killed. The job fails with the timeout. |

## Decisions

- **git CLI, not GitPython, for cloning.** GitPython cannot bound a clone with a timeout, and the CLI accepts `--` to end option parsing.
- **Install online, test offline.** Installs need the registry, so they keep a network with scripts disabled. Tests never get a network.
- **Infrastructure failure is not a result.** A stopped Docker daemon makes `docker run` exit 1. Without `SandboxUnavailableError` that was recorded as a failing build, which would have shown a fake red baseline.
- **Fail closed.** Outside development, a missing API key blocks writes instead of opening them.

## Testing Strategy

- Property-based tests (`jatayu/tests/test_properties/test_invariants.py`): the parser never returns unsafe parts for arbitrary text; accepted `repo_id` values never contain separators or `..`; every generated `docker run` argv drops capabilities and never mounts the socket or uses `--privileged`.
- Unit tests: sandbox reports a missing CLI (`test_sandbox_reports_missing_docker`); a stopped daemon raises instead of producing a snapshot (`test_stopped_docker_daemon_is_not_a_failing_build`); a failing command inside the container is a result, not an error.
- API tests: non-GitHub URLs return 400; failed jobs do not expose tracebacks (`test_failed_job_hides_internals`); resurrection results contain no `logs`.

## Known Gaps

- Rate limits and `repo_id` bindings are per process and reset on restart (Requirement 8.1).
- Images are pinned by tag (Requirement 8.2).
- Python installs run untrusted `setup.py` code inside the container with network access.
