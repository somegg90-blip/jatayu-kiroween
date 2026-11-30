---
inclusion: always
---

# Project Structure

```
.kiro/                     Kiro configuration (keep tracked; read by the backend)
  steering/                product, tech, structure (always); backend, frontend, specs (fileMatch);
                           nodejs-migration, python2to3 (auto; also loaded by the Crew at runtime)
  specs/<feature>/         requirements.md, design.md, tasks.md
  hooks/*.json             Kiro IDE hooks; hooks/pipeline.py re-exports the runtime pipeline hooks
  crew/                    Crew manifest and a sample trace
  mcp/config.json          MCP server config (copy to .kiro/settings/mcp.json to enable)
jatayu/                    FastAPI backend
  src/api/                 routes.py, security.py (API key, rate limit, job slots), exceptions.py
  src/validation.py        the only place repository references and repo_ids are parsed
  src/ingestion/           git.py (clone, history, commit_times), github.py, ci.py
  src/timeline/            builder.py (DAG, phases), scorer.py (scores, time of death), changepoint.py
  src/inquest/             agents.py (prompts), engine.py (debate, rebuttal, verdict), llm_client.py, steering.py
  src/specs/writer.py      resurrection spec generation and Markdown rendering
  src/hooks/pipeline.py    six runtime pipeline hooks
  src/defibrillator/       sandbox.py, health.py (build detection, measurement), executor.py, reporter.py
  src/evidence/graph.py    evidence graph
  src/mcp_server.py        stdio MCP server (OSV, failed CI runs)
  scripts/                 check.py, kiro_check.py, guard_shell.py, try_resurrection.py, export_crew_trace.py
  tests/                   pytest; tests/test_properties holds the Hypothesis tests
  docs/                    resurrection spec template and two filled examples
apps/web/                  React + TypeScript + Tailwind Death Certificate UI
  src/components/          one component per file; index.ts re-exports them
  src/api/client.ts        the only module that talks to the backend
  src/types.ts             mirrors jatayu/src/types.py (camelCase)
docs/DEVPOST_DRAFT.md      submission draft
```

## Where things go

- A new API route: `jatayu/src/api/routes.py`, with a `response_model` and a test in `tests/test_api/test_routes.py`.
- A new model or field: `jatayu/src/types.py` (snake_case with a camelCase alias) and the mirror in `apps/web/src/types.ts`. New fields on stored models must be optional so old certificates still load.
- Anything that parses a repository reference or `repo_id`: use `src/validation.py`. Do not write another parser.
- A new steering document for a target stack: `.kiro/steering/`, then map the GitHub language to it in `jatayu/src/inquest/steering.py`.
- A new feature: a spec folder in `.kiro/specs/` first.
