# Requirements Document

## Introduction

JATAYU clones arbitrary public repositories and runs their install and test commands. An integration and security audit of the backend found command-injection exposure in clone handling, path traversal through `repo_id`, an unconstrained sandbox, unauthenticated mutating endpoints, tracebacks returned to clients, and health numbers the system had never measured. This spec defines the hardening that closed those findings.

> Status: implemented. This spec was written from the audit findings and then used to drive the fixes, so every task is checked. Open follow-ups are in Requirement 8.

## Glossary

- **Repository reference**: user input naming a repository, either `owner/name` or a GitHub URL.
- **repo_id**: the identifier in API paths such as `/repos/{repo_id}/autopsy`. Used in file paths and database keys.
- **Sandbox**: a short-lived Docker container that runs a repository's install and test commands.
- **Measured snapshot**: a `HealthSnapshot` produced by actually running commands in the sandbox.

## Requirements

### Requirement 1

**User Story:** As an operator, I want every repository reference validated before it reaches git, the GitHub API or the filesystem, so that a crafted value cannot run commands or read local data.

#### Acceptance Criteria

1. WHEN a request names a repository THEN THE SYSTEM SHALL accept only `owner/name` or an `http(s)://github.com/owner/name` URL whose owner and name use letters, digits, `.`, `_` and `-`.
2. WHEN a reference contains credentials, a port, a query string, a fragment, `..`, whitespace, a leading `-`, a leading `/`, `.` or `~`, or a backslash THEN THE SYSTEM SHALL reject it with HTTP 400.
3. WHEN a reference uses a host other than `github.com` THEN THE SYSTEM SHALL reject it with HTTP 400 and the message "Only GitHub repositories are supported."
4. THE SYSTEM SHALL clone only the URL `https://github.com/{owner}/{name}.git` built by the server, never the raw user input.
5. THE SYSTEM SHALL pass `--` before the URL to `git clone` and refuse any URL or branch that begins with `-`.

### Requirement 2

**User Story:** As an operator, I want identifiers used in file paths and database keys to be safe, so that one request cannot write outside its directory or overwrite another repository's case.

#### Acceptance Criteria

1. WHEN a path parameter `repo_id` does not match `^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$` THEN THE SYSTEM SHALL reject the request.
2. WHEN a `repo_id` contains `..` THEN THE SYSTEM SHALL treat it as invalid.
3. WHEN a `repo_id` is already bound to one repository and a request binds it to a different one THEN THE SYSTEM SHALL return HTTP 409.
4. WHEN the system writes a report THEN THE SYSTEM SHALL resolve the target path and refuse it unless it lies inside the configured artifacts directory.

### Requirement 3

**User Story:** As an operator, I want the sandbox locked down, so that untrusted repository code cannot escape the container or exhaust the host.

#### Acceptance Criteria

1. THE SYSTEM SHALL run every container with `--cap-drop ALL`, `--security-opt no-new-privileges`, `--read-only`, a non-root user, and memory, CPU and pid limits.
2. THE SYSTEM SHALL run test commands with `--network none`.
3. WHEN dependencies are installed THEN THE SYSTEM SHALL disable package scripts (`--ignore-scripts` for npm).
4. WHEN a sandbox command exceeds its timeout THEN THE SYSTEM SHALL kill the named container, not only the local docker CLI process.
5. THE SYSTEM SHALL never mount the Docker socket and never run a container with `--privileged`.
6. WHEN Docker is missing, stopped, or cannot start the container THEN THE SYSTEM SHALL stop the run with a sandbox-unavailable error and SHALL NOT record a failing build.
7. THE SYSTEM SHALL never bind-mount a host path into a container; the repository copy SHALL live in a Docker named volume that every container of one job shares, so that files from the install step are present for the test step.
8. WHEN a resurrection job ends, for any reason, THEN THE SYSTEM SHALL remove the job's volumes.

### Requirement 4

**User Story:** As an operator, I want mutating endpoints guarded, so that the service cannot be used anonymously to clone repositories and run containers.

#### Acceptance Criteria

1. WHEN `JATAYU_API_KEY` is set THEN THE SYSTEM SHALL require a matching `X-API-Key` header on every POST route, compared in constant time.
2. WHEN no API key is configured and the environment is not development THEN THE SYSTEM SHALL refuse POST requests with HTTP 503.
3. THE SYSTEM SHALL limit mutating requests per client address per minute and return HTTP 429 when the limit is exceeded.
4. WHEN the configured number of jobs is already running THEN THE SYSTEM SHALL reject new jobs with HTTP 429.
5. THE SYSTEM SHALL expire finished jobs after the configured TTL.

### Requirement 5

**User Story:** As an operator, I want clients never to see internals, so that errors do not leak paths, tracebacks or untrusted container output.

#### Acceptance Criteria

1. WHEN a job fails THEN THE SYSTEM SHALL store a short client-safe message and write the traceback only to the server log.
2. THE SYSTEM SHALL NOT include raw sandbox stdout or stderr in any API response.
3. THE SYSTEM SHALL NOT include temporary directory paths in clone error messages returned to clients.
4. THE SYSTEM SHALL return only `{"status": "ok"}` from the health endpoint.

### Requirement 6

**User Story:** As a judge reading a Death Certificate, I want every health number to be measured or clearly marked as not measured, so that the report never claims a result nobody observed.

#### Acceptance Criteria

1. WHEN no sandbox run has happened THEN THE SYSTEM SHALL mark the snapshot `measured: false`, the build status `unknown`, and the verdict `NOT VERIFIED`.
2. WHEN a resurrection task has no automated action THEN THE SYSTEM SHALL report it `skipped` with the reason.
3. THE SYSTEM SHALL report a task `success` only when its command exited 0.
4. THE SYSTEM SHALL report `PULSE RESTORED` only when the after-snapshot was measured, the build passed, at least one test ran, and no test failed.
5. WHEN the measured baseline already passed with at least one test and no failures THEN THE SYSTEM SHALL report `ALREADY PASSING` instead of `PULSE RESTORED`.

### Requirement 7

**User Story:** As a forensic analyst, I want pipeline data to be real, so that conclusions rest on what the repository actually contains.

#### Acceptance Criteria

1. THE SYSTEM SHALL read GitHub workflow runs from the `workflow_runs` key of the response and paginate issue, pull request and run lists.
2. THE SYSTEM SHALL check the repository size reported by GitHub before cloning and reject repositories over the configured limit with HTTP 413.
3. THE SYSTEM SHALL bound every clone with a timeout.
4. WHEN no LLM provider key is configured THEN THE SYSTEM SHALL label the verdict as produced by the offline template client.

### Requirement 8

**User Story:** As a maintainer, I want the remaining gaps recorded, so that nobody mistakes the current state for production-ready.

#### Acceptance Criteria

1. THE SYSTEM SHALL persist `repo_id` bindings and rate-limit counters in shared storage instead of process memory.
2. THE SYSTEM SHALL pin sandbox images by digest.
