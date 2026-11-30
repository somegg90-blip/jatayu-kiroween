# Resurrection Spec: legacy-orders-api (Express 3, Node 14)

> Illustrative example. File names and versions are placeholders.

## 1. Metadata

| Field | Value |
|---|---|
| spec_id | RS-2026-001 |
| repository | acme/legacy-orders-api |
| base_branch | main |
| base_commit | a1b2c3d |
| working_branch | resurrection/RS-2026-001 |
| generated_by | JATAYU Inquest |
| generated_at | 2026-11-18 |
| inquest_verdict | Maintenance stopped after dependency drift made the test suite unrunnable. |
| inquest_confidence | 72 |
| overall_risk | Medium |
| estimated_effort | 4-6 engineer-days |

## 2. Requirements

- **R1.** Run on a supported Node.js LTS (Node 24; confirm against the Node release schedule when executing).
- **R2.** Run on Express 4, then Express 5, with no remaining Express 3 APIs.
- **R3.** Update the 20 outdated dependencies, and remove any that are unused or unmaintained.
- **R4.** Restore a passing test suite with at least the pre-existing coverage.
- **R5.** Public HTTP API behavior (routes, status codes, response shapes) stays unchanged.

Out of scope: new features, database schema changes, switching frameworks.

## 3. Current State

- **Runtime:** Node 14 (end of life since April 2023), declared in `package.json` `engines` and `.nvmrc`.
- **Framework:** Express 3.x. It uses `app.configure()`, `express.bodyParser()`, `express.cookieParser()`, `express.session()`, `app.router` and `res.send(status, body)`.
- **Dependencies:** 20 packages are multiple major versions behind, including `mocha`, `supertest`, `request`, `async` and `moment`. Some have known advisories.
- **Tests:** `npm test` fails at startup because of incompatible dev dependencies. Unknown coverage.
- **CI:** The pipeline pins Node 14 and fails at install.
- **Evidence:** Last green CI is the last event before a long gap in commits, followed by unanswered "does not install" issues.

## 4. Target State

- Node 24 LTS in `.nvmrc`, `engines` and CI.
- Express 5.x with split middleware packages (`body-parser` is built in via `express.json()`, plus `cookie-parser`, `express-session`, `morgan`).
- All 20 dependencies updated or replaced. `npm audit --omit=dev` reports no high or critical findings.
- Passing tests, green CI, unchanged public API.

## 5. Migration Strategy

- **Approach:** in-place, in small steps. Get tests running on the old stack first, then upgrade the runtime, then Express 3 to 4, then Express 4 to 5. This keeps each failure attributable to one change.
- **Safety net:** add supertest characterization tests for every route before touching Express (T-003).
- **Commit convention:** one commit per task, prefix `[T-XXX]`.
- **Parallelization:** dependency bumps in group B and CI work in group C are independent once T-003 is done.

## 6. Tasks

```yaml
- id: T-001
  description: Snapshot baseline. Record `npm ls`, `npm outdated --json`, `npm audit --json` and the current failing test output into docs/resurrection/baseline/.
  files_affected:
    - docs/resurrection/baseline/
  risk: Low
  rollback_command: "git log --grep='^\\[T-001\\]' --format=%H | xargs git revert --no-edit"
  dependencies: []
  parallel_group: A

- id: T-002
  description: Make the existing test toolchain run. Upgrade mocha, supertest and their peers only, on the current Node version, and replace `request` in tests with supertest.
  files_affected:
    - package.json
    - package-lock.json
    - test/
  risk: Medium
  rollback_command: "git log --grep='^\\[T-002\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-001]
  parallel_group: B

- id: T-003
  description: Add characterization tests that assert status code and response shape for every route in routes/. Run them against the unmodified Express 3 code.
  files_affected:
    - test/characterization/
  risk: Low
  rollback_command: "git log --grep='^\\[T-003\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-002]
  parallel_group: B

- id: T-004
  description: Upgrade Node. Set Node 24 in .nvmrc and package.json engines, then fix runtime breakage (removed APIs such as `new Buffer()`, native module rebuilds).
  files_affected:
    - .nvmrc
    - package.json
    - package-lock.json
    - lib/
  risk: Medium
  rollback_command: "git log --grep='^\\[T-004\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-003]
  parallel_group: C

- id: T-005
  description: Bump low-risk dependencies (no framework coupling) to current majors. Replace `request` with native `fetch`, and replace `moment` with `date-fns` or `Temporal`-based helpers where used.
  files_affected:
    - package.json
    - package-lock.json
    - lib/
    - services/
  risk: Medium
  rollback_command: "git log --grep='^\\[T-005\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-004]
  parallel_group: D

- id: T-006
  description: Migrate Express 3 to 4. Remove `app.configure()` and `app.router`. Replace bundled middleware with `body-parser`, `cookie-parser`, `express-session`, `morgan`, `method-override`, `serve-static` and `errorhandler`. Replace `res.send(status, body)` with `res.status(status).send(body)`.
  files_affected:
    - app.js
    - server.js
    - middleware/
    - routes/
    - package.json
  risk: High
  rollback_command: "git log --grep='^\\[T-006\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-004]
  parallel_group: D

- id: T-007
  description: Migrate Express 4 to 5. Fix removed or changed APIs (`req.param()`, `res.redirect('back')`, path-to-regexp v8 route syntax, async handler error propagation). Switch `body-parser` usage to `express.json()` and `express.urlencoded()`.
  files_affected:
    - app.js
    - routes/
    - middleware/
    - package.json
  risk: High
  rollback_command: "git log --grep='^\\[T-007\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-006]
  parallel_group: E

- id: T-008
  description: Update the remaining outdated dependencies and run `npm audit fix` for production dependencies. Remove unused packages found with `npx depcheck`.
  files_affected:
    - package.json
    - package-lock.json
  risk: Medium
  rollback_command: "git log --grep='^\\[T-008\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-005, T-007]
  parallel_group: F

- id: T-009
  description: Rewrite CI to use Node 24 (matrix with the previous LTS), run `npm ci`, lint, test and `npm audit --omit=dev`.
  files_affected:
    - .github/workflows/ci.yml
  risk: Low
  rollback_command: "git log --grep='^\\[T-009\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-003]
  parallel_group: D

- id: T-010
  description: Update README, CHANGELOG and the Dockerfile base image (`node:24-alpine` or equivalent) with the new requirements.
  files_affected:
    - README.md
    - CHANGELOG.md
    - Dockerfile
  risk: Low
  rollback_command: "git log --grep='^\\[T-010\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-008, T-009]
  parallel_group: G
```

## 7. Rollback Plan

- **Per task:** run the task's `rollback_command`, in reverse dependency order (T-007 before T-006, and so on).
- **Full rollback (pre-merge):** `git checkout main && git branch -D resurrection/RS-2026-001`
- **Full rollback (post-merge):** `git revert -m 1 <merge_sha>`
- **Triggers:** characterization tests (T-003) fail after T-006 or T-007 and cannot be fixed in one working day, or production error rate rises after deploy.
- **External state:** none. Redeploy the previous container image if deployed.

## 8. Acceptance Criteria

- [ ] **AC1 (R1):** `node -v` in CI prints v24.x, and `.nvmrc` and `engines` agree.
- [ ] **AC2 (R2):** `npm ls express` shows 5.x only, and `grep -rE "app\.configure|app\.router|express\.bodyParser" . --include=*.js --exclude-dir=node_modules` returns nothing.
- [ ] **AC3 (R3):** `npm outdated` lists no packages more than one major behind, and `npm audit --omit=dev --audit-level=high` exits 0.
- [ ] **AC4 (R4):** `npm test` exits 0, and the characterization tests from T-003 pass unchanged.
- [ ] **AC5 (R5):** No characterization test was edited after T-003, apart from documented intentional fixes.
- [ ] CI is green on `resurrection/RS-2026-001`.
