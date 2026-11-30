# .kiro

How JATAYU uses Kiro steering, specs and hooks. Every file below exists and is checked by `python jatayu/scripts/kiro_check.py all`, which also runs as part of the backend test suite (`jatayu/tests/test_core/test_kiro_config.py`).

## Steering (`steering/`)

| File | Inclusion | Purpose |
| --- | --- | --- |
| `product.md` | always | What JATAYU is, the honesty rule, and the shared vocabulary (Autopsy, Inquest, Defibrillator, time of death, phase) |
| `tech.md` | always | Stack, the exact commands to lint, test, build and validate, and the definition of done |
| `structure.md` | always | Where each module lives and where new code goes |
| `backend-security.md` | fileMatch `jatayu/src/**/*.py` | Rules for untrusted input, subprocesses, the sandbox, responses and LLM prompts |
| `frontend.md` | fileMatch `apps/web/src/**` | Data access, honest UI states, component rules, accessibility and contrast |
| `specs.md` | fileMatch `.kiro/specs/**` | How to write requirements, design and tasks here, and how resurrection specs differ |
| `nodejs.md` | auto (`nodejs-migration`) | Resurrecting dead Node.js projects: Express 3→4→5, audit order, test runner migration, CI |
| `python2to3.md` | auto (`python2to3`) | Python 2→3: incompatibilities, tool choice, safe order, C extensions, tox |

The two migration documents are used twice:

1. **In Kiro**, they load automatically when a request is about resurrecting a Node.js or Python 2 project. They use `auto` inclusion rather than `fileMatch` so they do not load every time someone edits JATAYU's own Python or `package.json`.
2. **At runtime**, the Crew reads them. `jatayu/src/inquest/steering.py` maps the repository's GitHub language (JavaScript or TypeScript → `nodejs.md`, Python → `python2to3.md`), strips the front matter, and passes the text to the agents as `steering_guidance`. The certificate records `Steering applied: <file>`.

Steering files reference other files with `#[[file:...]]`: `backend-security.md` pulls in the security design, and `specs.md` pulls in the resurrection spec template.

## Specs (`specs/`)

| Spec | Status | What it covers |
| --- | --- | --- |
| `security-hardening/` | Implemented (2 open tasks) | Input validation, safe ids, sandbox lockdown, request guards, response hygiene, honest measurement. 8 requirements, 34 acceptance criteria |
| `pipeline-hooks/` | Implemented (1 open task) | The six runtime stage hooks, their gates, retries and statuses. 6 requirements |
| `time-of-death-and-phases/` | Implemented (1 open task) | Validated time of death and the healthy, declining and deceased timeline. 5 requirements, with the real `bower/bower` measurements that changed the design |
| `automated-resurrection-tasks/` | Planned | More automated fixes with rollback on regression, and an optional pull request. 4 requirements |

Each spec has `requirements.md` (EARS acceptance criteria), `design.md` (mermaid diagram, real file and function names, decisions, error handling, tests) and `tasks.md` (checklist with `_Requirements: N.M_` links). The first three were written from audit findings or bug reports and then used to drive the work; they say so in their status lines.

Generated **resurrection** specs are different: JATAYU writes them for dead repositories to `data/artifacts/<repo_id>/resurrection.md`, following `jatayu/docs/RESURRECTION_SPEC_TEMPLATE.md`.

## Hooks (`hooks/`)

IDE hooks run in Kiro:

| Hook | Trigger | Action |
| --- | --- | --- |
| `lint-backend-on-save` | PostFileSave `jatayu/(src\|tests)/*.py` | `python jatayu/scripts/check.py lint` (ruff) |
| `typecheck-web-on-save` | PostFileSave `apps/web/src/*.ts(x)` | `tsc --noEmit` |
| `validate-kiro-on-save` | PostFileSave `.kiro/(specs\|steering\|hooks)/` | `python jatayu/scripts/kiro_check.py all` |
| `run-backend-tests-after-task` | PostTaskExec | `python jatayu/scripts/check.py test` (95 tests, including Hypothesis) |
| `guard-destructive-shell` | PreToolUse on shell tools | `jatayu/scripts/guard_shell.py` asks the user before force pushes, hard resets, recursive deletes, `npm audit fix --force`, or docker flags that weaken the sandbox |
| `sync-types-reminder` | PostFileSave `jatayu/src/types.py` | Agent prompt: mirror the change in `apps/web/src/types.ts`, keep new fields optional |
| `honesty-check-on-stop` | Stop | Agent prompt: check the summary against the honesty rule before reporting done |

`hooks/pipeline.py` is not an IDE hook. It re-exports JATAYU's six **runtime** pipeline hooks from `jatayu/src/hooks/pipeline.py` (post-ingestion, post-timeline, pre-inquest, post-inquest, pre-defibrillator, post-defibrillator). See `specs/pipeline-hooks/`.

The command hooks call scripts by path from the repository root and need `python` on `PATH` (the backend virtualenv activated).

## Other

- `crew/crew-app.json` and `crew/sample-trace.json`: the four-agent Crew manifest and a recorded run (from the offline template client; it says so).
- `mcp/config.json`: the JATAYU MCP server. Copy it to `.kiro/settings/mcp.json` to enable it.
