# Resurrection Spec: {{project_name}}

## 1. Metadata

| Field | Value |
|---|---|
| spec_id | {{spec_id}} |
| repository | {{owner/repo}} |
| base_branch | {{branch}} |
| base_commit | {{sha}} |
| working_branch | resurrection/{{spec_id}} |
| generated_by | JATAYU Inquest |
| generated_at | {{ISO-8601 date}} |
| inquest_verdict | {{one-sentence consensus root cause}} |
| inquest_confidence | {{0-100}} |
| overall_risk | {{Low / Medium / High}} |
| estimated_effort | {{e.g. 3-5 engineer-days}} |

## 2. Requirements

Numbered, testable statements. Each requirement maps to at least one task and one acceptance criterion.

- **R1.** {{requirement}}
- **R2.** {{requirement}}
- **R3.** {{requirement}}

Out of scope: {{list explicitly}}

## 3. Current State

- **Runtime / language:** {{versions}}
- **Key dependencies:** {{name@version, status}}
- **Build / test / CI status:** {{pass/fail, command, last green date}}
- **Known defects and hazards:** {{list, each with an evidence reference such as an event ID}}
- **Evidence:** {{timeline event IDs backing the statements above}}

## 4. Target State

- **Runtime / language:** {{versions}}
- **Key dependencies:** {{name@version}}
- **Build / test / CI status:** {{expected}}
- **Behavior changes visible to users:** {{none, or list}}

## 5. Migration Strategy

- **Approach:** {{in-place / strangler / branch-by-abstraction}}
- **Sequencing rationale:** {{why the tasks are ordered this way}}
- **Commit convention:** one commit per task, message prefix `[T-XXX]`.
- **Safety net:** characterization tests are written or repaired before any code migration.
- **Parallelization:** tasks with the same `parallel_group` and no mutual dependencies may run concurrently.

## 6. Tasks

Task fields: `id`, `description`, `files_affected`, `risk`, `rollback_command`, `dependencies`, plus `parallel_group` (tasks sharing a group can run concurrently once their dependencies are met).

Standard rollback pattern for a task, since every task commits with the `[T-XXX]` prefix:
`git log --grep='^\[T-XXX\]' --format=%H | xargs git revert --no-edit`

```yaml
- id: T-001
  description: {{what to do}}
  files_affected:
    - {{path}}
  risk: Low            # Low | Medium | High
  rollback_command: "git log --grep='^\\[T-001\\]' --format=%H | xargs git revert --no-edit"
  dependencies: []
  parallel_group: A
```

## 7. Rollback Plan

- **Per task:** run that task's `rollback_command`. Roll back in reverse dependency order.
- **Full rollback:** `git checkout {{base_branch}} && git branch -D resurrection/{{spec_id}}` (only before merge). After merge, revert the merge commit: `git revert -m 1 {{merge_sha}}`.
- **Rollback triggers:** {{e.g. any acceptance criterion fails twice, production error rate above X}}
- **Data / external state to restore:** {{none, or list}}

## 8. Acceptance Criteria

Each criterion is a command or check with a pass condition.

- [ ] **AC1 (R1):** `{{command}}` exits 0 / outputs {{value}}
- [ ] **AC2 (R2):** {{check}}
- [ ] **AC3 (R3):** {{check}}
- [ ] No task left in a partially applied state.
- [ ] CI is green on `resurrection/{{spec_id}}`.
