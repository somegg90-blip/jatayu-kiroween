# Implementation Plan

- [ ] 1. Task kinds
  - Add optional `Task.kind` and set it in `SpecWriter`; keep description matching for old specs
  - _Requirements: 1.1, 1.2, 1.3_

- [ ] 2. Snapshots in the workdir
  - `prepare_workdir` initializes git in the copy and commits the baseline
  - _Requirements: 2.1, 2.4_

- [ ] 3. Health comparison
  - `compare_health(before, after)` returning better, same or worse
  - _Requirements: 2.1, 2.2_

- [ ] 3.1 Property test: final health never worse than baseline
  - _Requirements: 2.1_

- [ ] 4. Action table
  - `regenerate_lockfile`, `upgrade_test_runner`, `bump_node_engine`, `audit_fix` (never `--force`)
  - Order devDependencies, runtime, framework
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

- [ ] 5. Attempt loop in `run_tasks`
  - Snapshot, run, measure, compare; keep with a `[T-XXX]` commit or reset
  - Enforce `files_affected` by diffing the snapshot
  - _Requirements: 2.1, 2.2, 2.3, 2.4_

- [ ] 6. Publisher
  - Fork, branch `resurrection/{spec_id}`, draft PR with the Proof of Life table; patch file without a token
  - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [ ] 7. Find the demo repository
  - Start Docker; run `python jatayu/scripts/try_resurrection.py meta/prop-types apidoc/apidoc depcheck/depcheck redux-offline/redux-offline Level/levelup`
  - Record the first RED -> GREEN result and its counts in `docs/DEVPOST_DRAFT.md`
  - _Requirements: 4.1, 4.2_
