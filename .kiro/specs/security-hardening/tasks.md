# Implementation Plan

- [x] 1. Central repository validation
  - Create `jatayu/src/validation.py` with `parse_github_repo`, `clone_url`, `is_valid_repo_id` and `REPO_ID_PATTERN`
  - Route every entry point (API routes, resurrection job, MCP server) through it
  - _Requirements: 1.1, 1.2, 1.3, 1.4_

- [x] 1.1 Property-test the parser
  - Hypothesis: for arbitrary text the parser either raises or returns parts with no separators, `..`, leading `-` or whitespace
  - _Requirements: 1.2_

- [x] 2. Harden cloning
  - Clone with the git CLI only, `--` before the URL, refuse option-like values, `GIT_TERMINAL_PROMPT=0`, timeout
  - Read the GitHub-reported size first and reject oversized repositories
  - _Requirements: 1.4, 1.5, 7.2, 7.3_

- [x] 3. Safe identifiers
  - Constrain `repo_id` path parameters with `REPO_ID_PATTERN`
  - Bind each `repo_id` to one repository and return 409 on conflict
  - Resolve artifact paths and refuse anything outside the artifacts directory
  - _Requirements: 2.1, 2.2, 2.3, 2.4_

- [x] 4. Request guards
  - `require_api_key` with constant-time comparison, failing closed outside development
  - Per-client rate limit, concurrent job cap, job TTL
  - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

- [x] 5. Lock down the sandbox
  - Fixed argv: `--cap-drop ALL`, `no-new-privileges`, `--read-only`, tmpfs, non-root user, memory/CPU/pid limits
  - Named containers killed on timeout; tests run with `--network none`; installs use `--ignore-scripts`
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

- [x] 5.1 Property-test the docker command line
  - No generated argv contains `--privileged` or `docker.sock`, and all drop capabilities
  - _Requirements: 3.1, 3.5_

- [x] 5.2 Treat a stopped Docker daemon as unavailable, not as a failing build
  - `SandboxUnavailableError` for a missing CLI, exit code 125, or daemon connection messages
  - `measure_plan` and `run_tasks` re-raise it; the resurrection job fails with a clear message
  - Regression test `test_stopped_docker_daemon_is_not_a_failing_build`
  - _Requirements: 3.6_

- [x] 5.3 Replace host bind mounts with a per-job Docker named volume
  - Found live: bind-mounting the temp workdir failed with "Access is denied" inside the API process; a stdin-tar-into-tmpfs workaround then lost `node_modules` between containers (verified: a file written in one run was gone in the next)
  - `_volume_for()` creates and stages the volume once (root, no capabilities, fixed tar/chmod); every repository command mounts it as uid 1000; `cleanup()` runs in the job's `finally`
  - Tests: `test_workdir_is_staged_once_into_a_volume_and_reused`, `test_failed_staging_is_unavailable_not_a_build_result`; property test forbids `-v` and `type=bind`
  - Verified on real Docker: `kriskowal/q` installs, then its tests run in a separate container and pass
  - _Requirements: 3.7, 3.8, 3.6_

- [x] 6. Honest measurement
  - `HealthSnapshot.measured`, `BuildStatus.UNKNOWN`, `unmeasured_snapshot()`
  - Measured baseline in the sandbox before any task; re-measure after tasks
  - Executor marks tasks without an automated action `skipped` with a reason
  - `PULSE RESTORED` only for a measured, passing, non-empty test run
  - `ALREADY PASSING` when the measured baseline was already green, so a green-to-green run is never shown as restored
  - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

- [x] 7. Response hygiene
  - Client-safe job errors; tracebacks only in the server log
  - `ResurrectionResult` and `SandboxRunSummary` response models without raw output
  - `/health` returns only the status
  - _Requirements: 5.1, 5.2, 5.3, 5.4_

- [x] 8. Real pipeline data
  - Read `workflow_runs` and paginate GitHub lists
  - Label verdicts from the offline template client
  - _Requirements: 7.1, 7.4_

- [ ] 9. Shared state for guards
  - Move `repo_id` bindings and rate-limit counters to the database or Redis so they survive restarts and work across instances
  - _Requirements: 8.1_

- [ ] 10. Pin sandbox images by digest
  - Replace `node:20-slim` and `python:3.11-slim` defaults with `@sha256:` references and document how to update them
  - _Requirements: 8.2_
