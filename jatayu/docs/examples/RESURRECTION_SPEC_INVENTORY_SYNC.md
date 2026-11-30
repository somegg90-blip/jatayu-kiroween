# Resurrection Spec: inventory-sync (Python 2, failing CI)

> Illustrative example. File names and versions are placeholders.

## 1. Metadata

| Field | Value |
|---|---|
| spec_id | RS-2026-002 |
| repository | acme/inventory-sync |
| base_branch | master |
| base_commit | 9f8e7d6 |
| working_branch | resurrection/RS-2026-002 |
| generated_by | JATAYU Inquest |
| generated_at | 2026-11-18 |
| inquest_verdict | Project stalled on the Python 2 to 3 migration, and CI broke when its hosted runner image was retired. |
| inquest_confidence | 68 |
| overall_risk | High |
| estimated_effort | 6-10 engineer-days |

## 2. Requirements

- **R1.** Run on Python 3.12 or newer, with no Python 2 code paths or `__future__`/`six` shims remaining.
- **R2.** Replace deprecated or unmaintained libraries with maintained equivalents.
- **R3.** Replace the dead CI configuration with a working pipeline.
- **R4.** Preserve behavior of the sync output (file formats, database writes), verified by tests.
- **R5.** Handle bytes versus text explicitly at all I/O boundaries.

Out of scope: new features, schema redesign, async rewrite.

## 3. Current State

- **Runtime:** Python 2.7 (end of life since January 2020).
- **Libraries:** `urllib2`, `MySQLdb` (MySQL-python), `simplejson`, `nose`, `mock`, `PIL`, `Fabric 1.x`, `optparse`.
- **Packaging:** `setup.py` with `distutils` imports, and an unpinned `requirements.txt`.
- **Tests:** `nosetests` runs a partial suite, and many tests are skipped or failing.
- **CI:** `.travis.yml` targets Python 2.7 and no longer runs.
- **Hazards:** implicit str/bytes mixing, integer division with `/`, `dict.iteritems()`, `print` statements, relative implicit imports.

## 4. Target State

- Python 3.12+ (declared in `pyproject.toml` as `requires-python = ">=3.12"`).
- `urllib.request` or `requests` for HTTP, `PyMySQL` or `mysqlclient` for MySQL, stdlib `json`, `pytest`, `unittest.mock`, `Pillow`, `argparse`.
- `pyproject.toml` packaging, pinned lockfile (`pip-tools` or `uv`).
- GitHub Actions CI running tests on 3.12 and 3.13.

## 5. Migration Strategy

- **Approach:** in-place, module by module. The code must be Python 3 only at the end. Automated tooling does the mechanical rewrite, and humans review every diff.
- **Safety net:** capture golden outputs (sample sync run, serialized output files) on Python 2 first (T-002). These are the reference for R4.
- **Commit convention:** one commit per task, prefix `[T-XXX]`.
- **Parallelization:** library replacements in group D touch separate modules and can run concurrently after the syntax migration.

## 6. Tasks

```yaml
- id: T-001
  description: Pin and record the current environment. Generate a freeze of installed packages, and document the Python 2.7 test command and results (including skipped and failing tests).
  files_affected:
    - docs/resurrection/baseline.md
    - requirements.lock.txt
  risk: Low
  rollback_command: "git log --grep='^\\[T-001\\]' --format=%H | xargs git revert --no-edit"
  dependencies: []
  parallel_group: A

- id: T-002
  description: Create golden fixtures. Run a representative sync against recorded or mocked inputs on Python 2 and store outputs under tests/golden/.
  files_affected:
    - tests/golden/
    - tests/fixtures/
  risk: Medium
  rollback_command: "git log --grep='^\\[T-002\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-001]
  parallel_group: B

- id: T-003
  description: Replace the dead CI. Remove .travis.yml and add a GitHub Actions workflow that runs the current test suite and lint on every push (Python 2.7 is not available on current runners, so run it in a container, or skip it and rely on the T-002 fixtures).
  files_affected:
    - .travis.yml
    - .github/workflows/ci.yml
  risk: Low
  rollback_command: "git log --grep='^\\[T-003\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-001]
  parallel_group: B

- id: T-004
  description: Mechanical syntax migration. Run `2to3` or `futurize --stage1`/`pyupgrade --py312-plus` over the package, then review the diff by hand. Fix print statements, `iteritems`, `xrange`, `unicode`, exception syntax, implicit relative imports and integer division.
  files_affected:
    - inventory_sync/
    - scripts/
    - tests/
  risk: High
  rollback_command: "git log --grep='^\\[T-004\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-002, T-003]
  parallel_group: C

- id: T-005
  description: Fix bytes versus text at every I/O boundary (files, sockets, subprocess, HTTP bodies, database drivers). Open files with explicit mode and `encoding='utf-8'`, and decode at input, encode at output.
  files_affected:
    - inventory_sync/io/
    - inventory_sync/export.py
    - inventory_sync/net.py
  risk: High
  rollback_command: "git log --grep='^\\[T-005\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-004]
  parallel_group: D

- id: T-006
  description: Replace `urllib2` and `simplejson` with `requests` (or `urllib.request`) and stdlib `json`.
  files_affected:
    - inventory_sync/net.py
    - inventory_sync/api_client.py
    - requirements.txt
  risk: Medium
  rollback_command: "git log --grep='^\\[T-006\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-004]
  parallel_group: D

- id: T-007
  description: Replace `MySQLdb` with `PyMySQL` or `mysqlclient`. Verify cursor, charset and transaction behavior against a test database.
  files_affected:
    - inventory_sync/db.py
    - requirements.txt
  risk: High
  rollback_command: "git log --grep='^\\[T-007\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-004]
  parallel_group: D

- id: T-008
  description: Replace `PIL` with `Pillow`, `mock` with `unittest.mock`, `optparse` with `argparse`, and `Fabric 1.x` deploy scripts with Fabric 3 or a plain shell/CI deploy step.
  files_affected:
    - inventory_sync/images.py
    - inventory_sync/cli.py
    - fabfile.py
    - tests/
    - requirements.txt
  risk: Medium
  rollback_command: "git log --grep='^\\[T-008\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-004]
  parallel_group: D

- id: T-009
  description: Migrate the test runner from nose to pytest, fix remaining failures, and un-skip tests that were skipped only because of Python 2 issues. Add a golden-output comparison test using tests/golden/.
  files_affected:
    - tests/
    - setup.cfg
    - pyproject.toml
  risk: Medium
  rollback_command: "git log --grep='^\\[T-009\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-005, T-006, T-007, T-008]
  parallel_group: E

- id: T-010
  description: Replace setup.py and `distutils` with pyproject.toml. Declare `requires-python`, dependencies and entry points, and generate a pinned lockfile.
  files_affected:
    - setup.py
    - pyproject.toml
    - requirements.txt
    - MANIFEST.in
  risk: Medium
  rollback_command: "git log --grep='^\\[T-010\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-009]
  parallel_group: F

- id: T-011
  description: Update CI to Python 3.12 and 3.13 matrix with lint (`ruff`), type check if configured, tests and `pip-audit`. Remove Python 2 steps.
  files_affected:
    - .github/workflows/ci.yml
  risk: Low
  rollback_command: "git log --grep='^\\[T-011\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-009]
  parallel_group: F

- id: T-012
  description: Update README, CHANGELOG, Dockerfile and deploy docs for Python 3. Remove `six` and `__future__` imports left behind.
  files_affected:
    - README.md
    - CHANGELOG.md
    - Dockerfile
    - inventory_sync/
  risk: Low
  rollback_command: "git log --grep='^\\[T-012\\]' --format=%H | xargs git revert --no-edit"
  dependencies: [T-010, T-011]
  parallel_group: G
```

## 7. Rollback Plan

- **Per task:** run the task's `rollback_command`, in reverse dependency order.
- **Full rollback (pre-merge):** `git checkout master && git branch -D resurrection/RS-2026-002`
- **Full rollback (post-merge):** `git revert -m 1 <merge_sha>`
- **Triggers:** golden-output comparison differs after T-005 or T-007 and the difference is not explained by an intended fix, or any data written to the production database differs from the Python 2 output on a shadow run.
- **External state:** run the first Python 3 deploy against a staging or shadow database. Take a database backup before the first production run.

## 8. Acceptance Criteria

- [ ] **AC1 (R1):** `python --version` in CI is 3.12 or newer, and `grep -rE "from __future__|import six|iteritems|xrange|unicode\(" inventory_sync tests` returns nothing.
- [ ] **AC2 (R2):** `pip list` shows none of `MySQL-python`, `simplejson`, `nose`, `mock`, `PIL`, and `pip-audit` reports no known vulnerabilities in production dependencies.
- [ ] **AC3 (R3):** The GitHub Actions workflow is green on `resurrection/RS-2026-002`, and `.travis.yml` is removed.
- [ ] **AC4 (R4):** The golden-output test from T-009 passes against the T-002 fixtures.
- [ ] **AC5 (R5):** `python -bb -m pytest` passes (the `-bb` flag turns bytes/str comparison warnings into errors).
- [ ] A shadow run against staging matches Python 2 output.
