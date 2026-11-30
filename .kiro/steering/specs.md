---
inclusion: fileMatch
fileMatchPattern: ".kiro/specs/**"
---

# Writing Specs in This Repository

There are two kinds of spec here. Do not mix them up.

1. **Development specs** in `.kiro/specs/<feature>/`: how JATAYU itself is built. Kiro's requirements, design and tasks format.
2. **Resurrection specs**: what JATAYU generates for a dead repository. Written by `jatayu/src/specs/writer.py` to `data/artifacts/<repo_id>/resurrection.md`, following #[[file:jatayu/docs/RESURRECTION_SPEC_TEMPLATE.md]]

## Development spec format

`requirements.md`
- `# Requirements Document`, then `## Introduction` and an optional `## Glossary`.
- A status line: `implemented`, `in progress` or `planned`. A spec written after the code says so.
- `### Requirement N` sections, each with `**User Story:** As a ..., I want ..., so that ...` and `#### Acceptance Criteria`.
- Numbered EARS criteria starting with WHEN, IF, WHILE, WHERE or THE, and using SHALL. Criterion 2 of Requirement 3 is ID `3.2`.
- Every criterion is testable. Put real numbers in, measured where possible.

`design.md`
- Overview, Architecture (a mermaid diagram), Components and Interfaces (real file and function names), Data Models, Error Handling, Testing Strategy.
- Record each non-obvious decision and why. If real data changed the design, show the data.

`tasks.md`
- `# Implementation Plan`, then `- [ ] N. Title` with sub-bullets and `_Requirements: 1.2, 3.1_`.
- Tick a task only when its tests pass. Leave honest open tasks unticked.

## Checks

- `python jatayu/scripts/kiro_check.py specs` verifies every spec folder has the three files and every `_Requirements:_` ID exists. The `validate-kiro-on-save` hook runs it when a spec is saved.
- The `run-backend-tests-after-task` hook runs the backend tests after each task completes.

## Resurrection spec rules

- One task per commit, message prefix `[T-XXX]`, so the task's `rollback_command` can revert it.
- Every task lists `files_affected`; the sandbox gate rejects absolute paths and `..`.
- No dependency cycles; the `pre_defibrillator` hook rejects them and prints the cycle path.
- Follow the matching stack steering: `nodejs-migration` or `python2to3`.
