# Design Document: Pipeline Hooks

## Overview

`jatayu/src/hooks/pipeline.py` defines six async hooks, a registry (`HOOKS`) keyed by `HookEvent`, and a dispatcher (`emit` → `run_hook`). The API's `_build_case` and `_execute_resurrection_job` call `emit()` at each stage and stop when `result.proceed` is false.

A shim at `.kiro/hooks/pipeline.py` re-exports the module so it is visible next to the IDE hooks.

## Architecture

```mermaid
sequenceDiagram
    participant R as routes._build_case
    participant E as emit()
    participant H as hooks
    R->>E: INGESTION_COMPLETED(events, sources_failed)
    E->>H: post_ingestion
    H-->>R: OK / DEGRADED (events, graph_nodes)
    R->>E: TIMELINE_BUILT(events)
    E->>H: post_timeline
    H-->>R: OK / DEGRADED (scored events, changepoints)
    R->>E: INQUEST_REQUESTED(events, min_events)
    E->>H: pre_inquest (gate)
    H-->>R: OK / BLOCKED -> 422
    Note over R: Crew runs
    R->>E: INQUEST_COMPLETED(verdict, claims, evidence)
    E->>H: post_inquest
    H-->>R: OK / DEGRADED (spec) / FAILED
    participant J as routes._execute_resurrection_job
    J->>E: DEFIBRILLATOR_REQUESTED(spec, repo_path)
    E->>H: pre_defibrillator (gate)
    H-->>J: OK (execution_order) / BLOCKED -> job failed
    Note over J: sandbox runs
    J->>E: DEFIBRILLATOR_COMPLETED(proof, certificate)
    E->>H: post_defibrillator
    H-->>J: OK / DEGRADED (artifacts)
```

## Components and Interfaces

| Event | Hook | Payload | Output |
| --- | --- | --- | --- |
| `ingestion.completed` | `post_ingestion` | `IngestionPayload(run_id, events, sources_failed)` | `events`, `event_count`, `duplicates`, `graph_nodes` |
| `timeline.built` | `post_timeline` | `TimelinePayload(run_id, events)` | `events`, `health_score`, `changepoint_dates` |
| `inquest.requested` | `pre_inquest` | `InquestPayload(run_id, events, min_events=10)` | `event_count`, `allowed_event_ids` |
| `inquest.completed` | `post_inquest` | `VerdictPayload(run_id, verdict, claims, evidence, config)` | `spec`, `task_count`, `high_risk_tasks` |
| `defibrillator.requested` | `pre_defibrillator` | `DefibRequest(run_id, spec, repo_path, validator)` | `task_count`, `execution_order` or `problems` |
| `defibrillator.completed` | `post_defibrillator` | `DefibResult(run_id, proof, artifacts_dir, certificate)` | `outcome`, `artifacts` |

Shared helpers: `find_cycle(graph)` (DFS, returns the cycle path), `validate_tasks(tasks)`, `validate_spec(spec, repo_path)`, `topological_levels(tasks)`, `resurrection_outcome(proof)`.

## Retry and Timeout

`run_hook(name, handler, payload, retries=2, timeout_s=300.0, base_delay_s=1.0)`. Retries apply to `asyncio.TimeoutError` and `HookError(retryable=True)`, with delays of 1 s and then 2 s. Anything else becomes `FAILED` immediately and is logged with its traceback.

## Error Handling

| Hook | Condition | Status |
| --- | --- | --- |
| `post_ingestion` | no usable events | FAILED (route returns 422) |
| `post_ingestion` | a source failed | DEGRADED |
| `post_timeline` | changepoint detection raised | DEGRADED |
| `pre_inquest` | fewer than `min_events` | BLOCKED (route returns 422) |
| `post_inquest` | invalid task graph | FAILED (no spec is stored) |
| `pre_defibrillator` | any spec problem | BLOCKED (job fails with the problem list) |
| `post_defibrillator` | one report failed | DEGRADED |
| `post_defibrillator` | report path escapes artifacts directory | FAILED |

## Testing Strategy

- Property tests in `jatayu/tests/test_properties/test_invariants.py`: every generated acyclic task graph validates and every dependency lands in an earlier level; adding a back edge is always reported as a cycle.
- API tests exercise the gates through the routes: `test_spec_validation_failure_fails_job` covers `pre_defibrillator` blocking; the minimum-event gate is relaxed in the `mock_pipeline` fixture because its stub repository has one event.
