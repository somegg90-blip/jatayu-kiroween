# Implementation Plan

- [x] 1. Hook types and dispatcher
  - `HookEvent`, `HookStatus`, `HookError(retryable)`, `HookResult.proceed`
  - `run_hook` with timeout and exponential backoff; `emit` looks up `HOOKS`
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

- [x] 2. post_ingestion
  - Deduplicate by `source_ref`, sort, `build_dag`; DEGRADED per failed source; FAILED when empty
  - _Requirements: 2.1, 2.2, 2.3_

- [x] 3. post_timeline
  - `score_events`, `health_series`, `detect_changepoints`; DEGRADED if detection raises
  - _Requirements: 2.4, 2.5_

- [x] 4. pre_inquest gate
  - BLOCKED below `min_events`; returns allowed event IDs
  - Make the minimum configurable with `JATAYU_INQUEST_MIN_EVENTS`
  - _Requirements: 3.1, 3.2_

- [x] 5. post_inquest
  - Generate the spec with `SpecWriter`; warn on uncited claims; FAILED on an invalid task graph
  - _Requirements: 4.1, 4.2, 4.3_

- [x] 6. pre_defibrillator gate
  - `validate_spec` (structure, cycles as paths, out-of-scope paths, acceptance criteria, working directory)
  - `topological_levels` for the execution order
  - _Requirements: 5.1, 5.2, 5.3, 5.4_

- [x] 6.1 Property-test the task graph helpers
  - Acyclic graphs validate and sort; back edges are always cycles
  - _Requirements: 5.2, 5.4_

- [x] 7. post_defibrillator
  - Outcome from measured results only; write reports independently; refuse paths outside the artifacts directory
  - _Requirements: 6.1, 6.2, 6.3, 6.4_

- [x] 8. Wire into the API
  - `_build_case` calls hooks 1-4; `_execute_resurrection_job` calls hooks 5-6
  - _Requirements: 1.1, 3.1, 5.1_

- [ ] 9. Direct unit tests for each hook
  - The hooks are covered through API and property tests only; add one test per hook for its DEGRADED and BLOCKED paths
  - _Requirements: 2.2, 2.5, 3.1, 4.2, 6.3_
