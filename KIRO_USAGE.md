# How JATAYU uses Kiro

Every claim below points at a file you can open. Where something is not done, it says so.

## Judges: Start Here

1. Open [`.kiro/`](.kiro/) — this is Kiro's footprint in JATAYU
2. Run `python jatayu/scripts/kiro_check.py all` to validate specs, steering, and hooks
3. The 4-agent Crew debate output is in [`.kiro/crew/sample-trace.json`](.kiro/crew/sample-trace.json)
4. The Defibrillator's honest measurement is documented in the table below — we do not fake resurrections

## Summary

| Kiro feature | Evidence in this repo | Status |
| --- | --- | --- |
| Steering | 8 files in [`.kiro/steering/`](.kiro/steering): `product`, `tech`, `structure` (always); `backend-security`, `frontend`, `specs` (fileMatch); `nodejs`, `python2to3` (auto). The two migration docs are also loaded at runtime by [`jatayu/src/inquest/steering.py`](jatayu/src/inquest/steering.py) | Used in the IDE and by the Crew. The certificate records `Steering applied: <file>` |
| Specs | 4 specs in [`.kiro/specs/`](.kiro/specs): `security-hardening`, `pipeline-hooks`, `time-of-death-and-phases` (implemented), `automated-resurrection-tasks` (**post-hackathon roadmap — not implemented**) | The implemented specs were written from audit findings or bug reports, then used to drive the work, and say so. The roadmap spec documents future work only; no task in it is claimed as shipped |
| Agent hooks (IDE) | 7 hooks in [`.kiro/hooks/`](.kiro/hooks): lint, typecheck and `.kiro` validation on save; tests after each spec task; a PreToolUse guard for destructive shell commands; two agent-prompt hooks | Active in the Kiro IDE. The `honesty-check-on-stop` hook has fired and caught errors in an agent summary (see below) |
| Pipeline hooks (runtime) | [`jatayu/src/hooks/pipeline.py`](jatayu/src/hooks/pipeline.py), shim at [`.kiro/hooks/pipeline.py`](.kiro/hooks/pipeline.py) | JATAYU's own events, not Kiro triggers. Six gated stages with retry and timeout |
| Crew | [`.kiro/crew/crew-app.json`](.kiro/crew/crew-app.json), [`sample-trace.json`](.kiro/crew/sample-trace.json), code in [`jatayu/src/inquest`](jatayu/src/inquest) | JATAYU's own engine, described by the manifest. Runs against a real LLM when `LLM_PROVIDER` and a key are set. The committed sample trace is from the offline template client and says so |
| MCP | [`.kiro/mcp/config.json`](.kiro/mcp/config.json), server in [`jatayu/src/mcp_server.py`](jatayu/src/mcp_server.py) | Working stdio server with two tools |
| Property-based testing | [`jatayu/tests/test_properties/test_invariants.py`](jatayu/tests/test_properties/test_invariants.py) | Hypothesis tests for six invariants |
| Powers | None | **Not used.** JATAYU's value comes from Crew, specs, hooks, steering, and MCP — the core Kiro surfaces. We chose depth over breadth. |

Checks that keep this honest: `python jatayu/scripts/kiro_check.py all` validates specs, steering and hooks, and runs inside the backend test suite (101 tests).

## Steering

The full index with inclusion modes is in [`.kiro/README.md`](.kiro/README.md).

- **Always on:** `product.md` holds the honesty rule and the shared vocabulary. `tech.md` lists the exact commands and the definition of done. `structure.md` says where code goes.
- **On matching files:** `backend-security.md` loads for `jatayu/src/**/*.py`, `frontend.md` for `apps/web/src/**`, and `specs.md` for `.kiro/specs/**`. Each pulls in a related file with `#[[file:...]]`.
- **Auto:** `nodejs.md` (`nodejs-migration`) and `python2to3.md` load when a request is about resurrecting that kind of project. They used to be `fileMatch` on `**/*.py` and `**/package.json`, which loaded the Python 2 rules on every edit to JATAYU's own Python 3 code.
- **Runtime:** the backend reads the same two migration files. JavaScript or TypeScript repositories get `nodejs.md` in the Crew's context; Python repositories get `python2to3.md`.

Steering is kept current with what we learn. Two rules were added after real runs:

- `product.md`: a repository that already passed in the sandbox is `ALREADY PASSING`, never `PULSE RESTORED`. Added after `kriskowal/q` measured green before any change.
- `backend-security.md`: never bind-mount a host path into the sandbox. Added after Docker on Windows refused the mount from inside the API process.

Limit: `python2to3.md` is applied to every Python repository at runtime, including ones already on Python 3. The document tells the agent to detect the version first.

## Specs

Four development specs, each with requirements (EARS criteria), design (mermaid diagram, real file and function names) and tasks (`_Requirements: N.M_` links, ticked only when tests pass):

| Spec | Requirements | Criteria | Open tasks |
| --- | --- | --- | --- |
| `security-hardening` | 8 | 37 | shared storage for rate limits; image digests |
| `pipeline-hooks` | 6 | 23 | direct unit tests per hook |
| `time-of-death-and-phases` | 5 | 24 | browser check of the phase UI |
| `automated-resurrection-tasks` | 4 | 15 | all — **post-hackathon roadmap, not implemented** |

Real data changed two of these designs:

- **Time of death.** The old code reported the last commit. For `bower/bower` that was 2024-10-13. The first version of the new rule (activity drop of 70%) picked 2013-08-07, the end of a sprint (747 → 220 commits in 90 days). Adding a low-activity floor gives 2016-06-12, when commits fell from 99 to 5. The design document shows all three.
- **Sandbox workspace.** Host bind mounts failed with "Access is denied" inside the API process. A stdin-to-tmpfs workaround then lost `node_modules` between the install and test containers, which would have shown a fake failing baseline. The fix is a Docker named volume shared by every container of one job (task 5.3 in `security-hardening`).

Resurrection specs (generated by JATAYU for dead repositories) are a separate thing:

- Template and two filled examples: [`jatayu/docs`](jatayu/docs).
- `SpecWriter` ([`jatayu/src/specs/writer.py`](jatayu/src/specs/writer.py)) emits the eight-section format. Tasks carry `id`, `description`, `files_affected`, `risk`, `rollback_command`, `dependencies` and `parallel_group`.
- The `pre_defibrillator` hook rejects a spec with duplicate IDs, unknown dependencies, out-of-scope paths or a cycle.
- Limit: task content is a fixed four-task template. Only the dependency-patching task (`npm audit fix`, never `--force`) has an automated action.

## Hooks

Two different things share the name.

### IDE hooks (`.kiro/hooks/*.json`)

| Hook | Trigger | What it does |
| --- | --- | --- |
| `lint-backend-on-save` | PostFileSave, backend Python | ruff via [`jatayu/scripts/check.py`](jatayu/scripts/check.py) |
| `typecheck-web-on-save` | PostFileSave, frontend TypeScript | `tsc --noEmit` |
| `validate-kiro-on-save` | PostFileSave, `.kiro/specs`, `steering`, `hooks` | [`jatayu/scripts/kiro_check.py`](jatayu/scripts/kiro_check.py) |
| `run-backend-tests-after-task` | PostTaskExec | the backend test suite |
| `guard-destructive-shell` | PreToolUse, shell tools | [`jatayu/scripts/guard_shell.py`](jatayu/scripts/guard_shell.py) asks before force pushes, hard resets, recursive deletes, `npm audit fix --force`, `--privileged`, `docker.sock`, `--network host` or `--cap-add` |
| `sync-types-reminder` | PostFileSave, `jatayu/src/types.py` | agent prompt to mirror the change in `apps/web/src/types.ts` |
| `honesty-check-on-stop` | Stop | agent prompt to check the summary against the honesty rule |

The guard and the validator are tested in [`jatayu/tests/test_core/test_kiro_config.py`](jatayu/tests/test_core/test_kiro_config.py). The command hooks call `python`, so the backend virtualenv must be on `PATH`.

The `honesty-check-on-stop` hook earned its place. After the sandbox fix, the agent's summary said the "Access is denied" error "can't happen" and gave predicted API outcomes as if they were results. The hook made the agent re-check: the mount fix had only been run outside the API process, and the UI changes had not been seen in a browser. The corrected summary said so.

### Runtime hooks (`jatayu/src/hooks/pipeline.py`)

| Event | Hook | Action |
| --- | --- | --- |
| `ingestion.completed` | `post_ingestion` | Deduplicate and order events, build the timeline DAG |
| `timeline.built` | `post_timeline` | Score events, detect health changepoints |
| `inquest.requested` | `pre_inquest` | Block unless the timeline has at least 10 events |
| `inquest.completed` | `post_inquest` | Flag claims without evidence, generate and validate the spec |
| `defibrillator.requested` | `pre_defibrillator` | Block on an invalid or cyclic task graph |
| `defibrillator.completed` | `post_defibrillator` | Write the Death Certificate and proof-of-life reports |

Statuses are `OK`, `DEGRADED`, `BLOCKED` and `FAILED`. Retries and timeouts apply to retryable errors.

## Crew

Four agents with distinct incentives: Forensic (technical), Architect (structure), Product (market) and Skeptic (must disagree). The Forensic agent proposes a leading hypothesis. The others analyze the same events with that hypothesis visible. The Skeptic attacks it. The Forensic agent then answers the Skeptic in a rebuttal round. The verdict's confidence is the mean of the Architect, Product and rebuttal confidences, minus 0.25 times the Skeptic's confidence. That weight is a heuristic, not calibrated.

Limits: one pass plus one rebuttal, not an open-ended negotiation. Prompts treat repository text as untrusted data. When an agent returns unusable JSON, the engine falls back to the template output for that agent and logs it.

## Defibrillator: measured results

Recorded in Docker (`node:20-slim`) with [`jatayu/scripts/try_resurrection.py`](jatayu/scripts/try_resurrection.py), which uses the same sandbox, measurement and task code as the API:

| Repository | Before | Task | After | Verdict |
| --- | --- | --- | --- | --- |
| `kriskowal/q` | install ok; 243/243 tests passed | `npm audit fix` exited 1 | 243/243 | `ALREADY PASSING` |
| `bower/bower` | install ok; test harness crashed, 0 tests counted | `npm audit fix` exited 1 | 0 tests counted | `STILL FAILING` |

Neither is a revival. The 243 is q's Promises/A+ suite only: its jasmine-node specs and lint step passed but printed no count. bower's crash was not diagnosed. These runs show the Defibrillator measuring honestly; a red-to-green result would need the `automated-resurrection-tasks` roadmap spec, which is **not implemented** and is not claimed as a delivered feature.

## MCP

[`jatayu/src/mcp_server.py`](jatayu/src/mcp_server.py) speaks newline-delimited JSON-RPC over stdio with `initialize`, `tools/list` and `tools/call`:

- `query_osv(package, ecosystem, version)` returns known vulnerabilities from OSV.
- `list_failed_runs(repo, limit)` returns recent failed GitHub Actions runs.

Tested over stdio: `tools/list` returned both tools, and `query_osv` for `express@3.0.0` on npm returned live results from the OSV API. Bad input returns `isError: true` instead of crashing. The backend pipeline does not call this server; it is for use from Kiro.

To enable it, copy `.kiro/mcp/config.json` to `.kiro/settings/mcp.json` (that folder is gitignored, so local tokens stay local) or add the server through the MCP panel. The command path is Windows-specific (`.venv/Scripts/python.exe`).

## Property-based testing

`tests/test_properties/test_invariants.py` uses Hypothesis to check that:

- every generated acyclic task graph validates and sorts, with each dependency in an earlier level;
- adding a back edge is always reported as a cycle;
- pulse samples stay within 0 to 1, within the bin count, and in date order;
- the repository parser either rejects input or returns parts with no separators, `..`, leading `-` or whitespace;
- accepted `repo_id` values never contain separators or `..`;
- the sandbox command line is never privileged, never mounts the Docker socket or any host path, always drops capabilities, and always runs repository commands as uid 1000.

## What Kiro did in this project

Kiro (the IDE agent) wrote the steering documents, the specs and the hooks, ran audits of the backend and frontend, and implemented the fixes. Real bugs it found along the way:

- GitHub CI runs were silently dropped because of a response-shape mistake.
- The UI's panel styles were missing from the build because of a stray space in a CSS selector.
- The time of death was the last commit date, not when the project died.
- A stopped Docker daemon was recorded as a failing build.
- The sandbox lost installed dependencies between steps, and its error messages leaked host paths to the browser.
- A repository that was already green was labelled "PULSE RESTORED".

## How to verify these claims

```bash
python jatayu/scripts/kiro_check.py all      # specs, steering and hooks are valid
cd jatayu && python -m pytest                # 101 tests, including Hypothesis and .kiro checks
cd apps/web && npm run build && npm run lint
cd jatayu && python scripts/try_resurrection.py kriskowal/q   # needs Docker running
```
