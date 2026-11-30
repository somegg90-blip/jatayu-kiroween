# Implementation Plan

- [x] 1. Data models
  - Add `TimelinePhase`, `TimeOfDeath`, `TimelinePhaseSummary`, `ActivityChangepoint` to `jatayu/src/types.py`
  - Add optional `TimelineEvent.phase` and the time-of-death and `timelinePhases` fields to `DeathCertificate`
  - _Requirements: 3.1, 3.4, 4.5_

- [x] 2. Commit activity input
  - Add `commit_times()` to `jatayu/src/ingestion/git.py`
  - Add `activity_around()` with binary search and half-open windows
  - _Requirements: 1.2_

- [x] 3. Time-of-death algorithm
  - Implement `score_all()` and `get_time_of_death()` in `jatayu/src/timeline/scorer.py`
  - Candidate filter and ordering, sharp-drop ratio, unobserved-window skip
  - _Requirements: 1.1, 1.2, 1.4, 1.5_

- [x] 3.1 Absolute low-activity floor
  - Measured on `bower/bower`: ratio alone picks the 2013 sprint end; add `MAX_COMMITS_PER_WEEK_AFTER_DEATH = 2.0`
  - Test `test_end_of_a_sprint_is_not_death` covers both settings
  - _Requirements: 1.3_

- [x] 4. Fallback chain
  - `detect_activity_changepoints()` in `jatayu/src/timeline/changepoint.py`
  - Changepoint, top critical event, then last commit with note and logged warning
  - _Requirements: 2.1, 2.2, 2.3_

- [x] 5. Phase classification
  - `classify_phase()`, `tag_phases()`, `build_dag(events, time_of_death=None)`, `summarize_phases()`
  - _Requirements: 4.1, 4.2_

- [x] 6. Pipeline and API
  - Compute the time of death in `_build_case`; use it for vitals and verdict; keep the last commit separately
  - Add fallback notes to contributing factors; tag the chosen event's phase
  - Add `GET /repos/{repo_id}/timeline/phases` with 404 for old certificates
  - _Requirements: 2.4, 3.1, 3.2, 4.3, 4.4_

- [x] 7. Frontend
  - `TimeOfDeath` component and `describeTimeOfDeath()`; use it in `VerdictHeader`
  - Replace the negative "Dormant window" with "Afterlife" in `ProjectVitals`
  - _Requirements: 3.3, 3.4_

- [x] 7.1 Phase-grouped timeline
  - Phase sections, collapse rules, pinned time-of-death event, "Jump to Decline", three filters, flat fallback
  - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.6_

- [x] 7.2 Phase shading in Health History
  - _Requirements: 5.5_

- [x] 8. Tests
  - 13 unit tests in `jatayu/tests/test_timeline/test_time_of_death.py`
  - 2 API tests for the new fields and the phases endpoint
  - _Requirements: 1.1, 1.3, 1.4, 2.1, 2.2, 2.3, 4.1, 4.2, 4.3, 4.4_

- [x] 9. Verify on real data
  - Run `_build_case` on a local `bower/bower` clone; confirm 2016-06-12, 99 → 5 commits, phases 141 / 12 / 53 events (500-commit window)
  - _Requirements: 1.5, 3.2_

- [ ] 10. Check the phase UI in a browser on a narrow screen
  - Not yet done: verify collapse buttons, the pinned event and "Jump to Decline" on mobile widths
  - _Requirements: 5.2, 5.3, 5.4_
