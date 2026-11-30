# Design Document: Automated Resurrection Tasks

## Overview

Extend `jatayu/src/defibrillator/executor.py` from one hard-coded action to a small action table, add an attempt-and-rollback loop around each action, and add an optional fork-and-PR step. Everything runs inside the existing locked-down sandbox; nothing in this design weakens it.

Guidance: #[[file:.kiro/steering/nodejs.md]]

## Architecture

```mermaid
flowchart TD
    Spec[ResurrectionSpec tasks] --> Order[topological_levels]
    Order --> Loop{for each task}
    Loop --> Action[ACTIONS lookup by task kind]
    Action -->|none| Skip[skipped: no automated action]
    Action --> Snap[git commit snapshot in workdir]
    Snap --> Run[sandbox: action commands]
    Run --> Measure[HealthChecker.measure_plan]
    Measure --> Compare{regression?}
    Compare -->|yes| Reset[git reset to snapshot; failed]
    Compare -->|no change, no CVE gain| Reset2[git reset; skipped]
    Compare -->|improved| Keep["commit [T-XXX]; success"]
    Keep --> Loop
    Loop -->|done| PR{token configured?}
    PR -->|yes| Fork[push to fork; draft PR]
    PR -->|no| Patch[write patch to artifacts]
```

## Components and Interfaces

| Component | Change |
| --- | --- |
| `executor.ACTIONS: dict[str, Action]` | New. Keys: `regenerate_lockfile`, `upgrade_test_runner`, `bump_node_engine`, `audit_fix` |
| `executor.task_kind(task) -> str \| None` | New. Replaces the `startswith` checks with an explicit `kind` field on `Task`, falling back to description matching for old specs |
| `executor.run_tasks` | Wrap each action in snapshot, run, measure, compare, keep or reset |
| `health.compare_health(before, after) -> Literal["better", "same", "worse"]` | New |
| `types.Task.kind: str \| None` | New optional field; `SpecWriter` sets it |
| `defibrillator/publisher.py` | New. `publish(workdir, spec, proof) -> str \| None` returns a PR URL or writes a patch |

The workdir needs a git repository for snapshots. `prepare_workdir` currently copies without `.git`; it will run `git init` and commit the baseline inside the sandbox copy, never in the original clone.

## Decisions

- **Measure after every action.** Slower, but it is the only way to attribute a regression to one change and roll back just that change.
- **Keep "same health, fewer CVEs".** Security fixes that do not break tests are worth keeping even when they do not turn the build green.
- **Fork, never push upstream.** Requirement 3.4. The token needs write access to the fork only.

## Error Handling

| Condition | Result |
| --- | --- |
| Sandbox unavailable mid-run | `SandboxUnavailableError` propagates; the job fails; kept commits are discarded |
| Action times out | Task `failed`; snapshot restored |
| Upgrade needs a change outside `files_affected` | Task `failed` with the offending path |
| PR creation fails | Patch written to artifacts; `prLink` empty; job still completes |

## Testing Strategy

- Unit tests with a stub sandbox for each action's command list and for keep, reset and skip decisions.
- Property test: for any sequence of better, same and worse outcomes, the final health is never worse than the baseline.
- Acceptance: run `python jatayu/scripts/try_resurrection.py <candidates>` and record the first RED -> GREEN repository (Requirement 4).
