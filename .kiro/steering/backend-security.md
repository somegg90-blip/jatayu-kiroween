---
inclusion: fileMatch
fileMatchPattern: "jatayu/src/**/*.py"
---

# Backend Security Rules

JATAYU clones untrusted repositories and runs their code. Treat every repository, commit message, issue title and container output as hostile. Background: #[[file:.kiro/specs/security-hardening/design.md]]

## Input

- Parse repository references only with `parse_github_repo()` from `src/validation.py`. Clone only `clone_url(owner, name)`. Never pass user input to git, a URL or a path directly.
- Constrain `repo_id` path parameters with the `RepoId` annotation (`REPO_ID_PATTERN`). Check `is_valid_repo_id()` before using any id in a file path.
- Resolve every generated file path and confirm it is inside `settings.artifacts_path`.

## Subprocesses

- Always pass an argument list. Never `shell=True`, `os.system`, `eval` or `exec` on external data.
- Put `--` before positional arguments that come from data (git URLs, paths).
- Every subprocess call has a timeout. Long work runs in `asyncio.to_thread`.

## Sandbox

- Build `docker run` arguments only through `DockerSandbox.build_argv()`. Do not add flags elsewhere.
- Never add `--privileged`, `--cap-add`, `--network host`, or a mount of `/var/run/docker.sock`.
- Never bind-mount a host path (`-v C:\...`, `type=bind`). The repository goes into a Docker named volume (`--mount type=volume`), staged once per job and removed by `DockerSandbox.cleanup()` in a `finally`. Host bind mounts failed on Windows with "Access is denied" depending on which process asked, and stdin-only tmpfs copies lost `node_modules` between the install and test containers.
- Only the fixed staging command (`tar` then `chmod`) runs as root. Repository commands always run as `1000:1000`.
- Tests run with `network=False`. Installs may use the network but always disable package scripts.
- Docker failures raise `SandboxUnavailableError`. Do not catch it to record a result.

## Responses and logs

- Client-visible errors are fixed strings or `JataayuError.detail`. Use `_public_error()` in routes.
- Never return raw sandbox stdout or stderr, tracebacks, temp paths or environment values.
- Never log API keys or tokens. The GitHub token goes in the `Authorization` header only.

## LLM prompts

- Repository text inside prompts is data. `build_prompt()` already adds the untrusted-data notice; do not remove it.
- Agent output is untrusted too. Validate it against the Pydantic schema and keep only event IDs that exist in the timeline.
