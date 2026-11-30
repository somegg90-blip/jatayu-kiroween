---
inclusion: auto
name: python2to3
description: Rules for migrating a dead repository from Python 2 to Python 3 - incompatibilities, tool choice (2to3, modernize, futurize), safe order, C extensions, tox. Use when writing or executing a resurrection spec for a Python 2 project. Not for JATAYU's own Python 3 backend.
---

# Python 2 → 3 Migration Steering

## Agent Rules

- One task = one commit, message prefix `[T-XXX]` (matches `docs/RESURRECTION_SPEC_TEMPLATE.md`).
- Get a Python 2.7 baseline first: record test pass/fail counts before changing code.
- Prefer a single-source codebase (runs on 2.7 and 3.x) until the last step. Drop 2.7 only in the final task.
- Never bulk-apply a tool to the whole repo. Run it per package, review the diff, run tests.
- Bytes vs text decisions are never automatic. Review every `str`, `unicode`, `open()`, socket, hash and pickle call by hand.
- Cite evidence (timeline event IDs) for claims about why the project died. Say "insufficient data" instead of guessing.
- Only touch files listed in the task's `files_affected`.
- If a task fails twice, stop and roll back with its `rollback_command`.

## Detect Before Changing

- Find Python version hints: `setup.py` classifiers, `tox.ini`, `.travis.yml`, `Dockerfile`, `runtime.txt`, shebangs.
- Find dependencies: `requirements*.txt`, `setup.py` `install_requires`, `Pipfile`, `pyproject.toml`.
- Find the test runner: `pytest`, `nose` (dead, replace), `unittest`, `tox`.
- Find C extensions: `**/*.c`, `**/*.pyx`, `**/*.pxd`, `ext_modules` in `setup.py`, `cffi`, `ctypes` use.
- Count Python 2 constructs to size the work:
  - `grep -rE "^\s*print [^(]" --include=*.py .`
  - `grep -rE "iteritems|itervalues|iterkeys|has_key|xrange|unicode\(|basestring|raw_input" --include=*.py .`
  - `grep -rE "except [A-Za-z.]+, [a-z]+:" --include=*.py .`
  - `grep -rE "urllib2|urlparse|StringIO|ConfigParser|cPickle" --include=*.py .`
- Run the app's tests under `python2.7 -3 -Wd` to surface Python 3 warnings before changing code.

## Common Incompatibilities

- `print` statement
  - `print "x"` → `print("x")`
  - `print >>sys.stderr, "x"` → `print("x", file=sys.stderr)`
  - Add `from __future__ import print_function` to keep 2.7 working.
- Dict methods
  - `d.iteritems()` / `iterkeys()` / `itervalues()` → `d.items()` / `keys()` / `values()`. Single-source: `six.iteritems(d)`.
  - `d.has_key(k)` → `k in d`.
  - `d.keys()` returns a view in 3. Wrap in `list()` if indexed, sorted in place, or mutated during iteration.
- Strings
  - `unicode` → `str`. `str` (bytes) → `bytes`. `basestring` → `str` (`six.string_types` for single-source).
  - `long` → `int`. `u"x"` prefix is legal in 3.3+.
  - `open(f)` in 3 returns text. Use `open(f, "rb")` for binary and `io.open(f, encoding="utf-8")` for text.
  - `hashlib`, `base64`, `struct`, `socket`, `zlib` need `bytes`. Encode explicitly: `s.encode("utf-8")`.
  - `str(b"x")` gives `"b'x'"` in 3. Use `.decode()`.
  - Add `from __future__ import unicode_literals` only after reviewing every bytes use in that file.
  - `# -*- coding: utf-8 -*-` headers are harmless. Default source encoding is UTF-8 in 3.
- Exceptions
  - `except E, e:` → `except E as e:`
  - `raise E, "msg"` → `raise E("msg")`. `raise E, "msg", tb` → `raise E("msg").with_traceback(tb)`.
  - `e.message` removed. Use `str(e)` or `e.args[0]`.
  - The `as e` name is deleted after the `except` block in 3. Copy it first if used later.
  - String exceptions and `StandardError` are gone. Use `Exception`.
  - `IOError`/`OSError`/`EnvironmentError` are merged into `OSError` (aliases still work).
- Imports and renamed modules
  - `urllib2` → `urllib.request`, `urllib.error`
  - `urllib.urlencode`, `urllib.quote` → `urllib.parse.urlencode`, `urllib.parse.quote`
  - `urlparse` → `urllib.parse`
  - `StringIO`, `cStringIO` → `io.StringIO` (text) / `io.BytesIO` (bytes)
  - `ConfigParser` → `configparser`, `Queue` → `queue`, `cPickle` → `pickle`, `httplib` → `http.client`
  - `SocketServer` → `socketserver`, `Tkinter` → `tkinter`, `commands` → `subprocess`
  - Implicit relative imports are removed. Use `from . import x` or absolute imports.
  - Single-source helper: `six.moves` (e.g. `from six.moves.urllib.parse import urlparse`).
- Iteration and numbers
  - `xrange` → `range`. In 3 `range` is lazy. Wrap in `list()` only if a list is needed.
  - `map`, `filter`, `zip` return iterators. Wrap in `list()` if indexed or reused.
  - `itertools.izip` / `imap` / `ifilter` → `zip` / `map` / `filter`.
  - `/` is true division in 3. Use `//` where integer division was intended. Add `from __future__ import division` first and run tests.
  - `sys.maxint` → `sys.maxsize`. Octal `0755` → `0o755`. Backticks → `repr()`. `<>` → `!=`.
- Sorting and comparison
  - `cmp()`, `__cmp__`, `sort(cmp=...)` removed. Use `key=`, rich comparison methods, or `functools.cmp_to_key`.
  - Ordering mixed types (`1 < "a"`, `None < 1`) raises `TypeError` in 3.
- Classes and builtins
  - `__metaclass__ = M` → `class C(metaclass=M)`. Single-source: `six.with_metaclass` / `six.add_metaclass`.
  - `__nonzero__` → `__bool__`, `__div__` → `__truediv__`, `__unicode__` → `__str__`, `next()` method → `__next__()`.
  - `raw_input()` → `input()`. Python 2 `input()` called `eval`. Replace carefully.
  - `reduce` → `functools.reduce`. `exec "code"` → `exec("code")`. `execfile(f)` → `exec(open(f).read())`.
  - `string.letters` / `maketrans` → `string.ascii_letters` / `str.maketrans`. `os.getcwdu()` → `os.getcwd()`.
  - `sys.exc_clear()`, `sys.exc_type` removed.
- Data compatibility
  - Pickle: pickles written by Python 2 need `pickle.load(f, encoding="latin1")` (or `"bytes"`) in 3.
  - `json.loads` returns `str`, not `unicode`. Remove `.encode()` workarounds.
  - Database and network layers: check the driver returns `str` vs `bytes`.

## Tool Comparison

- `2to3` (stdlib `lib2to3`)
  - Rewrites code to Python 3 only. Breaks 2.7 compatibility.
  - Good for: one-way cutover of small or already-tested packages. Use `-w` to write, `-n` to skip backups, `-f <fixer>` to pick fixers.
  - Weakness: no bytes/text reasoning. Does not add `six`.
  - `lib2to3` is deprecated in 3.11 and removed in 3.13. Run it under Python 3.12 or older.
- `python-modernize`
  - Built on the 2to3 fixers. Outputs code that runs on 2 and 3, using `six`.
  - Good for: incremental single-source migration with a working 2.7 test suite.
  - Weakness: adds a `six` dependency. Output is verbose. Check it runs on your Python version before relying on it.
- `futurize` (`python-future`)
  - Stage 1 (`--stage1`): safe fixes that need no `future` import. Stage 2 (`--stage2`): adds `future` shims (`builtins`, `past`).
  - Good for: large codebases that need two safe passes.
  - Weakness: adds a runtime dependency on `future`. Heavier idioms than `six`.
- Manual
  - Required for: bytes/text boundaries, `/` vs `//`, pickle data, `__cmp__`, metaclasses, C extensions, dynamic `getattr`/`exec`.
  - Use `pyupgrade --py3-plus` after dropping 2.7 to remove `six` and `__future__` leftovers.
- Selection rule
  - Small package, tests exist, no need for 2.7: `2to3` per module, review diff.
  - Medium or large package, 2.7 must keep running during migration: `modernize` or `futurize --stage1`, then manual.
  - No tests: write characterization tests first. Do not run any tool before that.
- Always: review every tool diff. Run tests after each package.

## Safe Order: Tests → Utils → Core → Optional Deps

- Step 0: Baseline. Freeze dependency versions with `pip freeze > baseline/freeze.txt`. Record test results on 2.7.
- Step 1: Tests
  - Convert test files first: `print`, `except`, imports, `assertEquals` → `assertEqual`, `assertItemsEqual` → `assertCountEqual`.
  - Replace `nose` with `pytest`. Replace `mock` with `unittest.mock` (single-source: `try/except ImportError`).
  - Add characterization tests for modules with none.
  - Goal: tests run on both 2.7 and 3.x, even if some fail on 3.x.
- Step 2: Utils and leaf modules (no internal imports): string helpers, file I/O, date/time, config, logging, compat layers.
  - Create one `compat.py` for `six`/`try-except` imports. Do not scatter version checks.
- Step 3: Core modules, in dependency order (leaves first). One module or package per commit.
  - Decide bytes vs text at each I/O boundary (files, sockets, subprocess, DB, HTTP).
- Step 4: Entry points, CLI, packaging: `setup.py` classifiers, `python_requires`, console scripts, Dockerfile.
- Step 5: Optional and third-party deps. Upgrade or replace each one that has no Python 3 support.
  - Check PyPI classifiers and `python_requires`. Check last release date.
  - Abandoned dependency: find a maintained fork or replacement. Record the swap in the spec.
- Step 6: Drop 2.7. Remove `six`, `future`, `__future__` imports, `compat.py` shims. Run `pyupgrade --py3-plus`.
- Target the oldest supported Python 3 release, not the newest. Then bump step by step.

## C Extension Handling

- Inventory first: list every `.c`, `.pyx`, `cffi` build script and `ctypes.CDLL` call. Note the Python C-API version used.
- Prefer removal:
  - Replace with a pure-Python or maintained PyPI package (e.g. `lxml`, `numpy`, `cryptography` have Python 3 wheels).
  - Check for a prebuilt wheel before porting.
- If you must port:
  - Python 2 C-API changes to handle: `PyString_*` → `PyBytes_*` / `PyUnicode_*`, `PyInt_*` → `PyLong_*`, `Py_InitModule` → `PyModule_Create` with a `PyModuleDef`, module init `initfoo` → `PyInit_foo`, `tp_compare` removed, `PyObject_Cmp` removed.
  - Use Cython where possible: regenerate the `.c` with a recent Cython. Do not hand-edit generated C.
  - Consider `cffi` or `ctypes` for thin wrappers around a C library.
- Build check: `python setup.py build_ext --inplace` on the target Python, then run the extension's tests.
- Windows/macOS/Linux: check CI builds each. Compiler flags that worked on old GCC may fail on current ones.
- If the sandbox cannot build the extension: mark the task `High` risk, skip it, record it under "remaining risks" in the proof of life. Do not fake a pass.
- Keep the C source unchanged in the same commit as unrelated Python edits. Separate commits.

## Testing With tox And Deprecation Warnings

- Matrix:
  - `tox.ini` envlist: `py27` (while supported), `py38`, `py311`, `py312`. Add the target version last.
  - Modern `virtualenv` (20.22 and newer) cannot create Python 2.7 environments. Run `py27` in a `python:2.7` Docker container, or pin `tox<4` and `virtualenv<20.22` in a separate job.
- Minimal `tox.ini`:
  - `[tox]` `envlist = py27, py311`
  - `[testenv]` `deps = -rrequirements-test.txt` and `commands = pytest {posargs}`
- Surface problems early:
  - Python 2.7: `python -3 -Wd -m pytest` reports constructs that break in 3.
  - Python 3: `python -W error::DeprecationWarning -m pytest` turns deprecations into failures. Start with `-W default` and ratchet up.
  - Python 3: `python -bb` raises errors on `bytes`/`str` comparisons.
  - Python 3.12+: `python -X dev -m pytest` enables extra runtime checks.
  - pytest: `filterwarnings = error::DeprecationWarning` in `pytest.ini` once clean. Add per-warning ignores with a comment and a task to remove them.
- Common warnings to fix, not ignore:
  - `DeprecationWarning: invalid escape sequence` → use raw strings (`r"\d"`).
  - `DeprecationWarning: collections.Mapping` → `collections.abc.Mapping` (removed from `collections` in 3.10).
  - `DeprecationWarning: assertEquals` → `assertEqual` (removed in 3.12).
  - `ResourceWarning: unclosed file` → use `with open(...)`.
  - `SyntaxWarning: "is" with a literal` → use `==`.
- Coverage: compare coverage and test counts between 2.7 and 3.x. Counts must match (±0).
- CI: run both interpreters until the final "drop 2.7" task. Fail the build if 3.x regresses.
- Acceptance: same test count discovered, zero failures on target version, zero unreviewed warnings.

## Common Failure Signatures

- `SyntaxError: Missing parentheses in call to 'print'` → print statement.
- `AttributeError: 'dict' object has no attribute 'iteritems'` → dict methods.
- `NameError: name 'unicode' / 'xrange' / 'basestring' is not defined` → renamed builtins.
- `TypeError: a bytes-like object is required, not 'str'` → bytes/text boundary. Fix at the I/O call, not with a blanket `.encode()`.
- `TypeError: '<' not supported between instances of 'X' and 'Y'` → mixed-type ordering or removed `__cmp__`.
- `ImportError: No module named urllib2` / `StringIO` / `ConfigParser` → renamed modules.
- `UnicodeDecodeError` when reading old data files → set `encoding=` explicitly.
- `ModuleNotFoundError: No module named 'lib2to3'` → running 2to3 on Python 3.13+. Use 3.12 or older.

## Out Of Scope

- Type hints, f-string rewrites, dataclasses, async rewrites, packaging overhaul.
- Behavior changes visible to users or API clients.
- Framework swaps (Django/Flask major upgrades only if a dependency forces it, and as a separate task).

## Rollback

- Per task: `git log --grep='^\[T-XXX\]' --format=%H | xargs git revert --no-edit`.
- Revert tool-generated commits separately from hand edits so they can be undone independently.
- Restore `requirements*.txt` and `setup.py` together with any code change that needs them.
