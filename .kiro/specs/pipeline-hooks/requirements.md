# Requirements Document

## Introduction

JATAYU's pipeline has six handoffs: ingestion to timeline, timeline to scoring, scoring to the Crew, verdict to spec, spec to sandbox, and sandbox to report. Each handoff needs the same things: a typed payload, a gate that can stop bad input, retries for transient failures, and a result that says whether to continue. This spec defines those six runtime hooks.

These are JATAYU's own pipeline events, implemented in Python. They are separate from the Kiro IDE hooks in `.kiro/hooks/*.json`, which automate the development workflow.

> Status: implemented in `jatayu/src/hooks/pipeline.py` and wired into `jatayu/src/api/routes.py`.

## Glossary

- **Hook**: an async function that receives one payload and returns a `HookResult`.
- **Gate**: a hook whose job is to block bad input. Gates return `BLOCKED` and are never retried.
- **HookStatus**: `OK` (continue), `DEGRADED` (continue, with warnings), `BLOCKED` (stop; input rejected), `FAILED` (stop; error or retries exhausted).

## Requirements

### Requirement 1

**User Story:** As a pipeline author, I want one dispatcher for every stage, so that retries, timeouts and failure reporting behave the same everywhere.

#### Acceptance Criteria

1. THE SYSTEM SHALL map each pipeline event to exactly one hook in a registry.
2. WHEN a hook raises a retryable error or times out THEN THE SYSTEM SHALL retry it up to 2 times with exponential backoff starting at 1 second.
3. WHEN a hook raises a non-retryable error or an unexpected exception THEN THE SYSTEM SHALL return `FAILED` without retrying.
4. THE SYSTEM SHALL never raise from the dispatcher, so the caller always receives a `HookResult`.
5. THE SYSTEM SHALL bound each hook call with a timeout of 300 seconds by default.

### Requirement 2

**User Story:** As a forensic analyst, I want the timeline built and scored from ingested data, so that the Crew works from deduplicated, ordered, scored events.

#### Acceptance Criteria

1. WHEN ingestion completes THEN THE SYSTEM SHALL deduplicate events by source reference, sort them by time and build the timeline DAG.
2. WHEN an ingestion source failed THEN THE SYSTEM SHALL continue with status `DEGRADED` and one warning per failed source.
3. WHEN no usable events remain THEN THE SYSTEM SHALL return `FAILED`.
4. WHEN the timeline is built THEN THE SYSTEM SHALL score events and detect health changepoints.
5. WHEN changepoint detection raises THEN THE SYSTEM SHALL continue with status `DEGRADED` and scored events.

### Requirement 3

**User Story:** As a judge, I want the Crew to refuse to debate thin evidence, so that verdicts are never built on a handful of events.

#### Acceptance Criteria

1. WHEN the Crew is about to run and the timeline has fewer than the configured minimum events (default 10, `JATAYU_INQUEST_MIN_EVENTS`) THEN THE SYSTEM SHALL return `BLOCKED`.
2. WHEN the gate passes THEN THE SYSTEM SHALL return the event IDs the Crew may cite.

### Requirement 4

**User Story:** As a maintainer, I want the verdict turned into a validated resurrection spec, so that the sandbox only ever receives a well-formed plan.

#### Acceptance Criteria

1. WHEN the inquest completes THEN THE SYSTEM SHALL generate a resurrection spec from the verdict.
2. WHEN a claim has no evidence, or cites evidence the Crew was not given, THEN THE SYSTEM SHALL continue with status `DEGRADED` and a warning naming the claim.
3. WHEN the generated spec has duplicate task IDs, unknown or self dependencies, missing rollback commands or a dependency cycle THEN THE SYSTEM SHALL return `FAILED`.

### Requirement 5

**User Story:** As an operator, I want the sandbox to refuse unsafe or impossible plans, so that it never starts work that cannot finish or that touches files outside the repository.

#### Acceptance Criteria

1. WHEN a resurrection is about to run and the spec is invalid THEN THE SYSTEM SHALL return `BLOCKED` with the full list of problems.
2. WHEN a dependency cycle exists THEN THE SYSTEM SHALL report it as a path, for example `T-002 -> T-005 -> T-002`.
3. WHEN a task's `files_affected` contains an absolute path or `..` THEN THE SYSTEM SHALL treat the spec as invalid.
4. WHEN the gate passes THEN THE SYSTEM SHALL return the execution order as levels of tasks that can run in parallel.

### Requirement 6

**User Story:** As a reader, I want reports written after every sandbox run, so that the outcome is recorded even when the resurrection failed.

#### Acceptance Criteria

1. WHEN a sandbox run completes THEN THE SYSTEM SHALL compute the outcome `resurrected`, `partially_resurrected` or `deceased` from measured results only.
2. THE SYSTEM SHALL write `death_certificate.md` when a certificate is available and `proof_of_life.md` unless the outcome is `deceased`.
3. WHEN one report fails to write THEN THE SYSTEM SHALL still write the other and return `DEGRADED`.
4. WHEN the run id would place a report outside the artifacts directory THEN THE SYSTEM SHALL refuse to write it.
