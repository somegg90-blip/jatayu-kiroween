# Contributing

## Setup

```bash
cd jatayu && python -m venv .venv && .venv/Scripts/activate && pip install -r requirements.txt
cd ../apps/web && npm install
```

## Before you push

```bash
python jatayu/scripts/check.py lint     # ruff
python jatayu/scripts/check.py test     # pytest, including property-based tests
cd apps/web && npm run lint && npm run build
```

The Kiro hooks in `.kiro/hooks` run the same checks on save and after each spec task.

## Conventions

- One resurrection task per commit, message prefix `[T-XXX]`, so each task can be reverted with its rollback command.
- Anything that reaches git, the GitHub API, a file path or a container goes through `jatayu/src/validation.py`.
- Never report health the sandbox did not measure. Use `measured: false` instead.
- Keep `.kiro/` tracked. Steering files there are read by the backend.
- Add a spec under `.kiro/specs/<name>/` for non-trivial changes.

## Adding a steering document

Put a Markdown file in `.kiro/steering/` and map the GitHub language to it in `jatayu/src/inquest/steering.py`.
