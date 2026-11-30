---
inclusion: always
---

# Product: JATAYU

JATAYU is a forensic engine for abandoned GitHub repositories. It reconstructs why a repository died, issues an evidence-backed verdict, writes a resurrection spec, and measures whether the repository can be revived in a sandbox. Built for Kiroween 2026, Resurrection category.

## The honesty rule

This rule overrides convenience, demo appeal and deadline pressure.

- Never report a result that was not measured. Use `measured: false`, `BuildStatus.UNKNOWN` and the verdict `NOT VERIFIED` instead.
- A task is `success` only if its command exited 0. A task with no automated action is `skipped`, with the reason.
- `PULSE RESTORED` requires a measured, passing build with at least one test run and zero failures, and a baseline that was not already passing. If the measured baseline was already green, the verdict is `ALREADY PASSING`: nothing was restored, so never present it as red-to-green.
- Report test counts only for the runners the parser understands. If a test step passed but printed no count (for example jasmine-node in `kriskowal/q`), say so instead of implying the count covers every suite.
- An infrastructure failure (Docker missing or stopped) is not a failing build. Raise `SandboxUnavailableError`.
- Every claim cites timeline event IDs. Say "insufficient data" instead of guessing.
- When the offline template LLM client produced a verdict, the certificate says so.
- When an algorithm had to fall back to a weaker method, the certificate says which one.

## Terms

Use these names consistently in code, UI and docs.

| Term | Meaning |
| --- | --- |
| Autopsy | Stage 1: clone, ingest, build and score the timeline |
| Inquest | Stage 2: the four-agent Crew debate (Forensic, Architect, Product, Skeptic, then a Forensic rebuttal) |
| Resurrection spec | Stage 3: the generated plan, following `jatayu/docs/RESURRECTION_SPEC_TEMPLATE.md` |
| Defibrillator | Stage 4: measure, run automatable tasks, re-measure, in Docker |
| Death Certificate | The report: verdict, vitals, timeline, claims, evidence, Proof of Life |
| Proof of Life | Measured before and after health |
| Time of death | The highest-scored event followed by a sustained collapse in commit activity. Not the last commit |
| Phase | `healthy`, `declining` or `deceased`, relative to the time of death |
| Pipeline hooks | JATAYU's six runtime stage hooks in `jatayu/src/hooks/pipeline.py`. Not Kiro IDE hooks |

## Users

- A developer who inherited a dead repository and needs to know why it died and whether it can run again.
- Hackathon judges, who will check that every number on the certificate is real.
