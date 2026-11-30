# Requirements Document

## Introduction

The Defibrillator can measure a repository honestly, but it can fix very little. Its only automated action is `npm audit fix` (without `--force`), which rarely changes whether tests pass. A build broken by dependency rot usually needs a lockfile regenerated, a test runner upgraded, or a Node engine bumped. Every other resurrection task is reported `skipped`.

This spec adds a small set of automated, reversible actions and an optional pull request, so that a real red-to-green result is possible for the common Node.js cases. The ordering and rules come from `.kiro/steering/nodejs.md`.

> Status: planned. No task in this spec is implemented yet. `jatayu/scripts/try_resurrection.py` is the acceptance harness: it runs a repository through the real sandbox and prints RED -> GREEN, ALREADY GREEN or STILL FAILING.

## Glossary

- **Action**: a fixed list of sandbox commands attached to one resurrection task.
- **Attempt**: one action run followed by a re-measurement. An attempt is kept only if it does not make health worse.
- **Health regression**: fewer passing tests, more failing tests, or a build that passed before and fails after.

## Requirements

### Requirement 1

**User Story:** As a maintainer of a dead Node.js project, I want JATAYU to try the standard dependency fixes for me, so that I see whether the project can run again without manual work.

#### Acceptance Criteria

1. WHEN a task is "Regenerate the lockfile" THEN THE SYSTEM SHALL delete `package-lock.json` and `node_modules` and run `npm install --ignore-scripts`, so that in-range dependencies resolve to their newest versions.
2. WHEN a task is "Upgrade the test runner" THEN THE SYSTEM SHALL upgrade only the detected runner (mocha, jest, tape, ava) to its latest major version in `devDependencies`.
3. WHEN a task is "Bump the Node engine" THEN THE SYSTEM SHALL set `engines.node` to the sandbox's Node major version and nothing else.
4. THE SYSTEM SHALL never run `npm audit fix --force`.
5. THE SYSTEM SHALL run actions in the order devDependencies, then runtime dependencies, then framework, as `.kiro/steering/nodejs.md` requires.

### Requirement 2

**User Story:** As a judge, I want every automated change to be safe to keep, so that a resurrection never trades one problem for a worse one.

#### Acceptance Criteria

1. WHEN an attempt causes a health regression THEN THE SYSTEM SHALL roll that attempt back and mark the task `failed` with the before and after counts.
2. WHEN an attempt does not change health THEN THE SYSTEM SHALL keep it only if it reduces the vulnerability count, and otherwise roll it back and mark the task `skipped`.
3. THE SYSTEM SHALL modify only files listed in the task's `files_affected`.
4. THE SYSTEM SHALL record each attempt as one commit with the prefix `[T-XXX]`, so that it can be reverted with the task's rollback command.

### Requirement 3

**User Story:** As a maintainer, I want the result delivered as a pull request, so that I can review and merge it instead of copying files.

#### Acceptance Criteria

1. WHERE a GitHub token with write access to a fork is configured THE SYSTEM SHALL push the kept commits to a branch `resurrection/{spec_id}` on that fork and open a draft pull request.
2. THE SYSTEM SHALL include the Proof of Life before and after table in the pull request body.
3. WHEN no token is configured THEN THE SYSTEM SHALL produce a patch file in the artifacts directory and leave `prLink` empty.
4. THE SYSTEM SHALL never push to the original repository.

### Requirement 4

**User Story:** As the demo presenter, I want one verified red-to-green repository, so that the demo shows a real result.

#### Acceptance Criteria

1. WHEN the acceptance harness runs a candidate repository THEN THE SYSTEM SHALL report RED -> GREEN only if the baseline build failed, the final build passed, at least one test ran and none failed.
2. THE SYSTEM SHALL record the chosen demo repository and its measured before and after counts in `docs/DEVPOST_DRAFT.md`.
