# Devpost draft

Facts in this draft match the repository. Fill in the items under "Before you paste" yourself. Do not claim anything the README's Implementation status table marks as missing.

## Before you paste

- Repository URL (public) and the demo video URL.
- Use a screenshot of the `kriskowal/q` Death Certificate from the live UI: its Proof of Life was measured through the API and shows **ALREADY PASSING** with 243/243 tests. The `bower/bower` numbers come from `jatayu/scripts/try_resurrection.py`, which runs the same sandbox, measurement and task code as the API. No red-to-green result has been recorded, so do not claim one.

## Measured sandbox results (Docker, node:20-slim, recorded for this draft)

| Repository | Baseline | Task | After | Verdict |
| --- | --- | --- | --- | --- |
| `kriskowal/q` | install exit 0; `npm test` exit 0; 243/243 tests passed | `npm audit fix` exited 1 ("Some issues need review") | 243/243 passed | **ALREADY PASSING**, not a resurrection |
| `bower/bower` | install exit 0; `npm test` exit 1, the test harness crashed before reporting any test | `npm audit fix` exited 1 | still failing, 0 tests counted | **STILL FAILING** |

Notes for honest wording:
- The 243 count is the Promises/A+ compliance suite. q's `npm test` also runs jasmine-node specs and a lint step; they passed (the whole command exited 0) but printed no count, so they are not in the 243.
- bower's failure is a re-thrown child-process error inside its test harness. The root cause was not diagnosed.
- Both runs show the Defibrillator measuring honestly. Neither shows a revival.
- Founder, LinkedIn and website details if you enter Best Startup Project.

## Inspiration

Software dies twice. Development stops, then the reason it stopped scatters across commits, closed issues and CI logs. The next maintainer inherits the repo with no autopsy report. We wanted a tool that reads those records, says what happened, shows its evidence, and says what it could and could not verify.

## What it does

JATAYU takes a GitHub repository and runs four stages. Autopsy builds a scored timeline from git history, issues, pull requests and CI runs, and detects shifts in repository health. Inquest has four agents (Forensic, Architect, Product, Skeptic) analyze the highest-scoring events. The Skeptic must disagree, and the Forensic agent answers it. Every claim cites timeline events. Resurrection writes a spec with ordered tasks, risk and rollback commands. The Defibrillator installs and tests a throwaway copy in Docker, runs the tasks it can automate, and reports before and after. Anything it did not measure is labelled "not measured".

## How we built it

Python, FastAPI, SQLAlchemy and Pydantic on the backend. React, TypeScript and Tailwind on the frontend. Kiro shaped the project: steering documents for Node.js and Python migrations are loaded by the Crew at runtime; six pipeline hooks gate each stage (for example, the Crew will not run on fewer than 10 events, and the sandbox will not run a spec with a dependency cycle); IDE hooks lint and test on save; a Hypothesis suite checks invariants such as acyclic task graphs and safe repository parsing; an MCP server exposes OSV vulnerability lookups and failed CI runs; and specs describe the security hardening work. See KIRO_USAGE.md for file-by-file evidence.

## Challenges we ran into

An audit of our own code found problems we would have shipped: GitHub CI runs were silently dropped because of a response-shape mistake, the sandbox ran commands in an empty container so no repository was ever tested, and the Proof of Life showed numbers nobody had measured. On Windows, Docker refused to mount the work directory from inside the API process, and the first workaround quietly lost each step's files, so tests would have run without their installed dependencies and shown a fake failure. The repository now lives in a Docker volume shared by every step of a job. We fixed each one and made the report say "not measured" when nothing ran. The UI also lost all its panel styling to a stray space in a CSS selector.

## Accomplishments that we're proud of

Honest output. The certificate separates what was measured from what was inferred, and a verdict from the offline template client says so. The sandbox drops all capabilities, runs read-only as a non-root user, and gives tests no network. Claims link to real GitHub URLs.

JATAYU's Defibrillator is honest: when it cannot verify a fix, it reports the failure with specific remaining risks instead of declaring victory. We tested it on `bower/bower`, a project too architecturally degraded for dependency fixes alone. The engine correctly refused to declare a resurrection: the baseline build failed, `npm audit fix` exited 1, and the Proof of Life reads `PULSE NOT RESTORED` with each skipped and failed task named. On `kriskowal/q` it measured 243 passing tests before and after and reported `ALREADY PASSING` — a health measurement, not a fake red-to-green. A fully dynamic task generator is the next milestone, documented as a post-hackathon roadmap spec rather than claimed as a shipped feature.

In the video, say this explicitly: the limitation is integrity, not incapacity.

## What we learned

A forensic tool is only as useful as its refusal to guess. Gating each stage on evidence (minimum events, valid task graph) caught more bad runs than any prompt wording did. Having an agent audit our code was more valuable than having it write new features.

## What's next for JATAYU

More automated resurrection tasks (runtime bumps, Python 2 to 3 codemods) and opening a real pull request with the proof attached. Persistent job and rate-limit storage. Then monitoring: score a team's repositories on the same health series and warn before activity flatlines. Free for public repositories, paid for private repositories and org-wide monitoring.

## Built with

Python, FastAPI, SQLAlchemy, Pydantic, React, TypeScript, Tailwind CSS, Vite, TanStack Query, Docker, SQLite, GitHub REST API, OSV, Hypothesis, Kiro.
