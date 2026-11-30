> **Implementation status:** this is a design document. It describes the target design and may be ahead of the code. The authoritative list of what is implemented and what is not is the 'Implementation status' section of ../README.md.

# JATAYU Defibrillator Sandbox System Design

> Version: 1.0.0  
> Status: IMMUTABLE — Qwen and OpenCode implement from this document only.  
> Date: 2026-11-18  
> Depends on: ARCHITECTURE.md v1.0.0, EVIDENCE_GRAPH.md v1.0.0  

---

## 1. Sandbox Architecture

### 1.1 Container Approach

**Decision:** Local Docker containers (not Docker-in-Docker, not cloud VM).  
**Rationale:** Docker-in-Docker adds privilege escalation risks and complexity. Cloud VMs take minutes to provision. Local Docker spins up in under 2 seconds, is sufficient for hackathon demo scale, and runs on the same host as the FastAPI backend.

Each resurrection job gets one isolated container. The container is destroyed after the job completes, successful or not. No container reuse between repos.

### 1.2 Filesystem Model

**Read-only base + writable overlay using Docker volumes:**

```
/host
├── /var/lib/jatayu/sandboxes/{job_id}/
│   ├── base/          # read-only: cloned repo mounted as ro volume
│   ├── overlay/       # read-write: where patches are applied
│   ├── artifacts/     # read-write: build outputs, test reports, screenshots
│   └── logs/          # read-write: stdout, stderr, timing data
```

**Mount configuration:**

```yaml
# docker-compose.sandbox.yml fragment
services:
  defibrillator:
    image: jatayu-defibrillator-base:latest
    read_only: true
    volumes:
      - /var/lib/jatayu/sandboxes/{job_id}/base:/repo:ro
      - /var/lib/jatayu/sandboxes/{job_id}/overlay:/workspace:rw
      - /var/lib/jatayu/sandboxes/{job_id}/artifacts:/artifacts:rw
      - /var/lib/jatayu/sandboxes/{job_id}/logs:/logs:rw
    tmpfs:
      - /tmp:noexec,nosuid,size=500m
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    cap_add:
      - CHOWN
      - SETGID
      - SETUID
```

**Base image strategy:**

| Language | Base Image | Preinstalled |
|----------|-----------|--------------|
| Python | `python:3.11-slim` | pip, setuptools, wheel, pytest, black |
| Node.js | `node:20-slim` | npm, yarn, jest, eslint |
| Rust | `rust:1.75-slim` | cargo, rustc |
| Go | `golang:1.21-alpine` | go, gotestsum |
| Ruby | `ruby:3.2-slim` | bundler, rake, minitest |
| Generic | `ubuntu:22.04` | git, curl, build-essential |

The correct base image is selected by inspecting the repo files in this priority order:
1. `requirements.txt` or `pyproject.toml` -> Python
2. `package.json` -> Node.js
3. `Cargo.toml` -> Rust
4. `go.mod` -> Go
5. `Gemfile` -> Ruby
6. Default -> Generic

### 1.3 Network Policy

**Default: deny all egress.** Only explicitly allowed destinations are reachable.

```python
# backend/app/services/sandbox_network.py
ALLOWED_EGRESS = {
    "pypi": {"host": "pypi.org", "ports": [443]},
    "npm": {"host": "registry.npmjs.org", "ports": [443]},
    "crates": {"host": "crates.io", "ports": [443]},
    "github_raw": {"host": "raw.githubusercontent.com", "ports": [443]},
    "github_api": {"host": "api.github.com", "ports": [443]},
    "git": {"host": "github.com", "ports": [443]},
    "dns": {"host": "8.8.8.8", "ports": [53]},
}
```

Enforcement method: Docker network with internal DNS proxy. The sandbox container joins a dedicated bridge network `jatayu-sandbox-net` that has an iptables ruleset dropping all outbound except to the hosts above. DNS resolution is provided by an internal dnsmasq container.

```bash
# network setup script
iptables -A OUTPUT -d 127.0.0.0/8 -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -d pypi.org -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -d registry.npmjs.org -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -d crates.io -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -d raw.githubusercontent.com -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -d api.github.com -j ACCEPT
iptables -A OUTPUT -p tcp --dport 443 -d github.com -j ACCEPT
iptables -A OUTPUT -p udp --dport 53 -d 8.8.8.8 -j ACCEPT
iptables -A OUTPUT -j DROP
```

### 1.4 Resource Limits

| Resource | Limit | Rationale |
|----------|-------|-----------|
| CPU | 2 cores | Prevents cryptomining; enough for most builds |
| Memory | 2 GB | Prevents OOM on host; sufficient for pip/npm install |
| Disk (overlay) | 1 GB | Prevents log bombing and artifact overflow |
| Disk (tmpfs) | 500 MB | Ephemeral /tmp only |
| Network bandwidth | 10 Mbps | Prevents DDoS amplification |
| Max build time | 10 minutes | Hard timeout to prevent hung jobs |
| Max test time | 5 minutes | Hard timeout per test suite |
| Max total job time | 30 minutes | Absolute ceiling including setup |

**Docker resource flags:**

```bash
docker run \
  --cpus="2" \
  --memory="2g" \
  --memory-swap="2g" \
  --pids-limit=1000 \
  --network jatayu-sandbox-net \
  --read-only \
  jatayu-defibrillator-base:latest
```

---

## 2. Task Execution Model

### 2.1 Task Parser

```python
# backend/app/services/task_parser.py
from pydantic import BaseModel, Field
from typing import List, Literal

class ParsedTask(BaseModel):
    task_id: str
    step_number: int = Field(..., ge=1)
    action: str  # shell command or structured instruction
    action_type: Literal["shell", "file_edit", "dependency_bump", "config_update"]
    files_to_touch: List[str] = Field(default_factory=list)
    depends_on: List[str] = Field(default_factory=list)
    can_parallelize: bool = False
    rollback_command: str = ""  # shell command to undo this task
    timeout_seconds: int = Field(default=300, ge=10, le=1800)

class TaskDAG(BaseModel):
    tasks: List[ParsedTask]
    root_tasks: List[str]  # task_ids with no dependencies
    parallel_groups: List[List[str]]  # groups that can run concurrently

class TaskParser:
    @staticmethod
    def from_resurrection_spec(spec: ResurrectionSpec) -> TaskDAG:
        """
        Converts a ResurrectionSpec into a topologically sorted task DAG.
        Step 1: Parse each task into a ParsedTask.
        Step 2: Build dependency graph from depends_on.
        Step 3: Detect cycles (raise ValueError if found).
        Step 4: Group tasks into parallel layers using Kahn's algorithm.
        """
        ...

    @staticmethod
    def detect_cycles(tasks: List[ParsedTask]) -> None:
        """Raises ValueError with cycle path if a dependency cycle exists."""
        ...
```

### 2.2 Task Ordering and Parallelism

**Sequential by default.** A task runs only after all tasks in its `depends_on` list have succeeded.

**Parallelism rules:**
- Tasks with `can_parallelize=True` and no shared `files_to_touch` may run concurrently.
- Tasks that touch the same file are always sequential, even if `can_parallelize=True`.
- Maximum concurrency per job: 4 tasks.

**Execution layers (example):**

```
Layer 0: [task-001]  # bump dependency versions
Layer 1: [task-002, task-003]  # fix imports (parallel, different files)
Layer 2: [task-004]  # update config
Layer 3: [task-005]  # run build
Layer 4: [task-006]  # run tests
```

### 2.3 Task Executor

```python
# backend/app/services/task_executor.py
from typing import AsyncGenerator

class TaskResult(BaseModel):
    task_id: str
    status: Literal["success", "failure", "timeout", "skipped"]
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    artifacts_produced: List[str] = Field(default_factory=list)
    files_modified: List[str] = Field(default_factory=list)

class TaskExecutor:
    def __init__(
        self,
        job_id: str,
        container_id: str,
        sandbox_path: str,
    ):
        self.job_id = job_id
        self.container_id = container_id
        self.sandbox_path = sandbox_path

    async def execute_task(
        self, task: ParsedTask
    ) -> TaskResult:
        """
        Executes a single task inside the sandbox container.
        Enforces timeout, captures stdout/stderr, tracks file modifications.
        """
        ...

    async def execute_layer(
        self, layer: List[ParsedTask]
    ) -> List[TaskResult]:
        """
        Executes a layer of tasks. Parallel tasks run concurrently
        up to max_concurrency=4. Sequential tasks run one at a time.
        """
        ...

    async def run_full_dag(
        self, dag: TaskDAG
    ) -> AsyncGenerator[TaskResult, None]:
        """
        Yields TaskResult after each task completes.
        Stops on first failure unless continue_on_failure=True.
        """
        ...
```

### 2.4 Rollback Model

**Two-level rollback:**

1. **Task-level rollback:** Each task defines a `rollback_command`. If a task fails, its rollback command is executed immediately to undo its changes.

2. **Job-level rollback:** Before any task runs, a snapshot of `/workspace` is created as a tarball at `/var/lib/jatayu/sandboxes/{job_id}/workspace-snapshot.tar.gz`. If any task fails and task-level rollback also fails, the entire workspace is restored from the snapshot.

```python
# backend/app/services/rollback.py
class RollbackManager:
    SNAPSHOT_NAME = "workspace-snapshot.tar.gz"

    @staticmethod
    def create_snapshot(job_id: str, workspace_path: str) -> str:
        snapshot_path = f"/var/lib/jatayu/sandboxes/{job_id}/{RollbackManager.SNAPSHOT_NAME}"
        # tar czf snapshot_path -C workspace_path .
        return snapshot_path

    @staticmethod
    def restore_snapshot(job_id: str, workspace_path: str) -> None:
        snapshot_path = f"/var/lib/jatayu/sandboxes/{job_id}/{RollbackManager.SNAPSHOT_NAME}"
        # rm -rf workspace_path/* && tar xzf snapshot_path -C workspace_path

    @staticmethod
    async def rollback_task(
        container_id: str, task: ParsedTask
    ) -> bool:
        """
        Executes rollback_command in the container.
        Returns True if rollback succeeded, False otherwise.
        """
        ...
```

### 2.5 Progress Reporting

The sandbox reports progress via a Unix domain socket mounted from the host:

```
/host
└── /var/lib/jatayu/sandboxes/{job_id}/
    └── progress.sock   # Unix domain socket for progress events
```

**Progress event schema:**

```json
{
  "event_type": "task_started | task_completed | task_failed | rollback_started | rollback_completed | build_started | build_completed | test_started | test_completed",
  "task_id": "task-001",
  "timestamp": "2026-11-18T14:33:00Z",
  "progress_percent": 35,
  "message": "Task task-001 completed successfully",
  "metadata": {
    "exit_code": 0,
    "duration_ms": 4500
  }
}
```

**Reporting mechanism:**
- The FastAPI backend creates a `ProgressReporter` that listens on `progress.sock`.
- Inside the container, a small Python agent (`/repo/.jatayu/agent.py`) writes JSON lines to the socket.
- The backend forwards events to the frontend via the existing polling endpoint `/repos/{owner}/{repo}/status`.

---

## 3. Safety Specification

### 3.1 Scope Enforcement

**Rule:** A task may only modify files listed in its `files_to_touch` field. Any write outside this set is blocked.

**Enforcement mechanism:** A filesystem wrapper script (`/workspace/.jatayu/fs-guard.py`) intercepts all file operations inside the container using LD_PRELOAD on `open`, `fopen`, `creat`, and `rename` syscalls. If a write targets a path not in `files_to_touch`, the syscall returns `EACCES` and the operation is logged.

**Allowed paths (always writable regardless of files_to_touch):**
- `/workspace`
- `/tmp`
- `/artifacts`
- `/logs`

**Blocked paths (never writable):**
- `/etc`
- `/usr/bin`
- `/bin`
- `/sbin`
- `/repo` (read-only mount)
- Any path containing `..`

```python
# backend/app/services/scope_enforcer.py
class ScopeEnforcer:
    ALWAYS_WRITABLE = {"/workspace", "/tmp", "/artifacts", "/logs"}
    NEVER_WRITABLE = {"/etc", "/usr/bin", "/bin", "/sbin", "/repo"}

    @staticmethod
    def is_write_allowed(path: str, allowed_files: List[str]) -> bool:
        real_path = os.path.realpath(path)
        for blocked in ScopeEnforcer.NEVER_WRITABLE:
            if real_path.startswith(blocked):
                return False
        for allowed in ScopeEnforcer.ALWAYS_WRITABLE:
            if real_path.startswith(allowed):
                return True
        for allowed_file in allowed_files:
            if real_path.endswith(allowed_file) or real_path.startswith(f"/workspace/{allowed_file}"):
                return True
        return False
```

### 3.2 Secret Detection

**Pre-patch scan:** Before any task writes to the filesystem, `git-secrets` and `detect-secrets` scan the modified files. If any secret pattern is detected, the task is aborted and a `SECRET_DETECTED` error is returned.

**Patterns detected:**
- AWS access key IDs (`AKIA...`)
- GitHub personal access tokens (`ghp_...`, `gho_...`)
- Generic high-entropy strings matching secret regexes
- Private keys (`BEGIN RSA PRIVATE KEY`, `BEGIN OPENSSH PRIVATE KEY`)
- `.env` files with `PASSWORD`, `SECRET`, `TOKEN`, `KEY` variables

```python
# backend/app/services/secret_scanner.py
class SecretScanner:
    PATTERNS = {
        "aws_access_key": r"AKIA[0-9A-Z]{16}",
        "github_token": r"gh[pousr]_[A-Za-z0-9_]{36,}",
        "private_key": r"BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY",
        "env_secret": r"(?i)(password|secret|token|api_key)\s*=\s*['\"][^'\"]+['\"]",
    }

    @staticmethod
    def scan_file(path: str) -> List[dict]:
        """
        Returns a list of findings. Each finding contains:
        line_number, pattern_name, matched_text (truncated).
        """
        ...

    @staticmethod
    def scan_string(text: str, filename: str = "<string>") -> List[dict]:
        ...
```

**On detection:**
1. Task is immediately aborted with status `SECRET_DETECTED`.
2. The offending line is redacted in logs (`********`).
3. A `SecurityAlert` is emitted to the progress socket.
4. The job continues only if `ignore_secrets=true` is set (default: false).

### 3.3 Network Restrictions

**Enforcement layers:**
1. **Docker network:** `jatayu-sandbox-net` with iptables DROP by default (see 1.3).
2. **Container-level:** `--read-only` root filesystem prevents modification of network config.
3. **Application-level:** The sandbox agent validates all URLs in task commands against `ALLOWED_EGRESS` before execution. If a command contains a non-allowed URL, the task is rejected before it runs.

### 3.4 Resource Exhaustion Prevention

| Mechanism | Implementation |
|-----------|---------------|
| CPU throttling | `--cpus=2` hard limit |
| Memory OOM protection | `--memory=2g --memory-swap=2g`, OOM kill hits container not host |
| Disk exhaustion | Overlay volume capped at 1 GB via XFS project quotas |
| Fork bomb protection | `--pids-limit=1000` |
| Network exhaustion | tc (traffic control) rate limit at 10 Mbps on sandbox bridge |
| Infinite loop detection | Task timeout kills container after max duration |

**XFS quota setup:**

```bash
xfs_quota -x -c "project -s jatayu_${job_id}" /var/lib/jatayu
xfs_quota -x -c "limit -p bhard=1g jatayu_${job_id}" /var/lib/jatayu
```

---

## 4. Health Check System

### 4.1 Build Command Auto-Detection

```python
# backend/app/services/build_detector.py
from typing import List, Optional
from enum import StrEnum

class BuildTool(StrEnum):
    PIP = "pip"
    POETRY = "poetry"
    NPM = "npm"
    YARN = "yarn"
    CARGO = "cargo"
    GO = "go"
    BUNDLE = "bundle"
    MAKE = "make"
    CMAKE = "cmake"
    UNKNOWN = "unknown"

class BuildDetector:
    DETECTION_RULES = {
        BuildTool.PIP: ["requirements.txt", "setup.py", "setup.cfg"],
        BuildTool.POETRY: ["pyproject.toml"],
        BuildTool.NPM: ["package.json"],
        BuildTool.YARN: ["yarn.lock"],
        BuildTool.CARGO: ["Cargo.toml"],
        BuildTool.GO: ["go.mod"],
        BuildTool.BUNDLE: ["Gemfile"],
        BuildTool.MAKE: ["Makefile", "makefile"],
        BuildTool.CMAKE: ["CMakeLists.txt"],
    }

    BUILD_COMMANDS = {
        BuildTool.PIP: ["pip install -r requirements.txt", "python -m compileall ."],
        BuildTool.POETRY: ["poetry install", "poetry build"],
        BuildTool.NPM: ["npm install", "npm run build"],
        BuildTool.YARN: ["yarn install", "yarn build"],
        BuildTool.CARGO: ["cargo build", "cargo check"],
        BuildTool.GO: ["go build ./...", "go vet ./..."],
        BuildTool.BUNDLE: ["bundle install"],
        BuildTool.MAKE: ["make"],
        BuildTool.CMAKE: ["cmake .", "make"],
        BuildTool.UNKNOWN: [],
    }

    @staticmethod
    def detect(repo_path: str) -> List[BuildTool]:
        """
        Scans repo root for detection rule files.
        Returns ordered list of detected build tools (most specific first).
        """
        ...

    @staticmethod
    def get_build_commands(tools: List[BuildTool]) -> List[str]:
        """Returns the ordered list of shell commands to run for detected tools."""
        ...
```

**Detection priority:** If both `requirements.txt` and `pyproject.toml` exist, prefer `POETRY` if `pyproject.toml` contains `[tool.poetry]`, else prefer `PIP`. If both `package.json` and `yarn.lock` exist, prefer `YARN`.

### 4.2 Test Result Parsing

```python
# backend/app/services/test_parser.py
from typing import Literal

class TestSummary(BaseModel):
    framework: Literal["pytest", "jest", "mocha", "cargo", "go", "minitest", "unknown"]
    total: int
    passed: int
    failed: int
    skipped: int
    duration_seconds: float
    raw_output: str
    success: bool

class TestParser:
    PARSERS = {
        "pytest": "_parse_pytest",
        "jest": "_parse_jest",
        "mocha": "_parse_mocha",
        "cargo": "_parse_cargo",
        "go": "_parse_go",
        "minitest": "_parse_minitest",
    }

    @staticmethod
    def parse(framework: str, output: str) -> TestSummary:
        """Dispatches to the correct parser based on framework name."""
        ...

    @staticmethod
    def _parse_pytest(output: str) -> TestSummary:
        """
        Matches patterns like:
        "===== 42 passed, 3 failed, 1 skipped in 12.34s ====="
        """
        ...

    @staticmethod
    def _parse_jest(output: str) -> TestSummary:
        """
        Matches patterns like:
        "Tests: 10 failed, 20 passed, 30 total"
        """
        ...

    @staticmethod
    def _parse_cargo(output: str) -> TestSummary:
        """
        Matches "test result: ok. 15 passed; 2 failed; 0 ignored"
        """
        ...

    @staticmethod
    def auto_detect_framework(repo_path: str) -> str:
        """
        Detects test framework from repo files:
        - pytest: pytest.ini, setup.cfg with [tool:pytest], or pyproject.toml with [tool.pytest]
        - jest: package.json with jest dependency
        - mocha: package.json with mocha dependency
        - cargo: Cargo.toml present
        - go: go.mod present
        - minitest: Gemfile with minitest
        """
        ...
```

### 4.3 Proof-of-Life Report Generation

```python
# backend/app/services/proof_of_life.py
from typing import Optional
from datetime import datetime

class ProofOfLifeReport(BaseModel):
    repo_id: str
    job_id: str
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    before: "HealthSnapshot"
    after: "HealthSnapshot"
    tasks_executed: int
    tasks_failed: int
    rollback_count: int
    verdict: Literal["RESURRECTED", "PARTIALLY_RESURRECTED", "FAILED"]
    build_improved: bool
    tests_improved: bool
    new_errors: List[str] = Field(default_factory=list)
    fixed_errors: List[str] = Field(default_factory=list)
    artifact_urls: List[str] = Field(default_factory=list)

class HealthSnapshot(BaseModel):
    build_status: bool
    build_command: str
    build_exit_code: int
    build_stdout: str
    build_stderr: str
    test_status: bool
    test_framework: str
    test_summary: Optional[TestSummary]
    dependency_vulnerabilities: int
    lint_errors: int

class ProofOfLifeGenerator:
    def __init__(self, job_id: str, repo_id: str):
        self.job_id = job_id
        self.repo_id = repo_id

    async def capture_before(self) -> HealthSnapshot:
        """
        Runs build and tests on the unmodified repo snapshot.
        Captures the 'before' health state.
        """
        ...

    async def capture_after(self) -> HealthSnapshot:
        """
        Runs build and tests on the patched workspace.
        Captures the 'after' health state.
        """
        ...

    async def generate_report(
        self, before: HealthSnapshot, after: HealthSnapshot, task_results: List[TaskResult]
    ) -> ProofOfLifeReport:
        """
        Compares before and after snapshots.
        Computes verdict based on improvement rules:
        - RESURRECTED: build_status went False->True AND test_status went False->True
        - PARTIALLY_RESURRECTED: build_status went False->True OR test_status improved
        - FAILED: no improvement or regression
        """
        ...
```

**Verdict rules:**

| Before Build | Before Tests | After Build | After Tests | Verdict |
|-------------|-------------|-------------|-------------|---------|
| Fail | Fail | Pass | Pass | RESURRECTED |
| Fail | Fail | Pass | Fail | PARTIALLY_RESURRECTED |
| Fail | Fail | Fail | Improved | PARTIALLY_RESURRECTED |
| Fail | Fail | Fail | Fail | FAILED |
| Pass | Fail | Pass | Pass | RESURRECTED |
| Pass | Pass | Pass | Pass | RESURRECTED (already healthy) |
| Any | Any | Pass | Pass, but new errors | PARTIALLY_RESURRECTED |

**Report artifacts produced:**
- `/artifacts/build-before.log`
- `/artifacts/build-after.log`
- `/artifacts/test-before.log`
- `/artifacts/test-after.log`
- `/artifacts/proof-of-life.json` (the full report)
- `/artifacts/diff.patch` (git diff of all changes)

---

## 5. Failure Modes

### 5.1 Failure Mode Reference

| ID | Failure Mode | Trigger | Handling | User Message |
|----|-------------|---------|----------|--------------|
| F-01 | Container startup timeout | Docker daemon overloaded | Retry once after 10s; if still failing, mark job FAILED | "Sandbox failed to start. Infrastructure overloaded." |
| F-02 | OOM kill during build | Memory limit exceeded | Capture dmesg from container; reduce parallelism to 1; retry task once | "Build ran out of memory. Retrying with reduced resources." |
| F-03 | Task timeout | Command exceeded timeout_seconds | Kill process tree; mark task TIMEOUT; attempt rollback | "Task timed out after {timeout}s. Rolling back changes." |
| F-04 | Secret detected in patch | SecretScanner match | Abort task immediately; redact logs; emit SecurityAlert | "Potential secret detected in generated patch. Task aborted." |
| F-05 | Network egress denied | Command tried to reach non-allowed host | Block connection; task fails with NETWORK_VIOLATION | "Task attempted unauthorized network access. Blocked." |
| F-06 | Rollback failure | rollback_command exits non-zero | Restore full workspace from snapshot; mark task FAILED | "Task failed and rollback unsuccessful. Restored from snapshot." |
| F-07 | Dependency resolution failure | pip/npm/cargo cannot resolve versions | Capture full resolver output; mark task FAILED; suggest version pinning | "Dependency resolver failed. Check version constraints." |
| F-08 | Test framework not detected | No known test config found | Skip test phase; report build-only proof-of-life; set verdict to PARTIALLY_RESURRECTED if build passes | "No test framework detected. Build-only validation used." |
| F-09 | Filesystem scope violation | Task wrote outside files_to_touch | Block write with EACCES; mark task FAILED; do not rollback (no changes made) | "Task attempted to modify unauthorized files. Blocked." |
| F-10 | Snapshot corruption | workspace-snapshot.tar.gz is unreadable | Mark job FAILED; clean up sandbox; log error | "Sandbox snapshot corrupted. Job cannot proceed safely." |

### 5.2 Failure Recovery Flow

```
[Task Start]
    |
    v
[Execute Command] --> [Timeout?] --> Kill, mark TIMEOUT, rollback
    |                        |
    | No                     v
    v                   [Rollback OK?]
[Exit 0?] --> [Yes] --> [Mark SUCCESS] --> [Next Task]
    | No
    v
[Secret?] --> [Yes] --> [Abort, redact, alert]
    | No
    v
[Network Violation?] --> [Yes] --> [Mark NETWORK_VIOLATION]
    | No
    v
[Scope Violation?] --> [Yes] --> [Mark SCOPE_VIOLATION]
    | No
    v
[Mark FAILURE] --> [Run rollback_command]
    |
    v
[Rollback OK?] --> [Yes] --> [Log failure, continue or stop]
    | No
    v
[Restore from snapshot] --> [Log snapshot restore]
```

---

## 6. Docker Image Specification

### 6.1 Dockerfile

```dockerfile
# backend/sandbox/Dockerfile.base
FROM ubuntu:22.04

# Install base dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 python3-pip python3.11-venv \
    nodejs npm \
    git curl ca-certificates \
    build-essential \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install Python test tools
RUN pip3 install --no-cache-dir pytest black detect-secrets git-secrets

# Install Node test tools
RUN npm install -g jest eslint

# Install sandbox agent
COPY sandbox/agent.py /jatayu/agent.py
COPY sandbox/fs-guard.so /jatayu/fs-guard.so
RUN chmod +x /jatayu/agent.py

# Create workspace directories
RUN mkdir -p /workspace /artifacts /logs /repo
WORKDIR /workspace

# Non-root user for execution
RUN useradd -m -u 1000 jatayu
USER jatayu

ENV PYTHONDONTWRITEBYTECODE=1
ENV NODE_ENV=production
ENV CI=true

ENTRYPOINT ["python3", "/jatayu/agent.py"]
```

### 6.2 Sandbox Agent (agent.py)

```python
#!/usr/bin/env python3
# backend/sandbox/agent.py
import json
import sys
import os
import socket
import subprocess
import time
from pathlib import Path

PROGRESS_SOCK = "/logs/progress.sock"
WORKSPACE = "/workspace"
REPO = "/repo"

class SandboxAgent:
    def __init__(self):
        self.sock = None

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(PROGRESS_SOCK)

    def emit(self, event_type: str, task_id: str, progress_percent: int, message: str, metadata: dict = None):
        if self.sock:
            payload = json.dumps({
                "event_type": event_type,
                "task_id": task_id,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "progress_percent": progress_percent,
                "message": message,
                "metadata": metadata or {}
            })
            self.sock.sendall((payload + "\n").encode())

    def run_command(self, cmd: str, timeout: int) -> tuple[int, str, str]:
        proc = subprocess.Popen(
            cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=WORKSPACE, text=True
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            return proc.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            return -1, stdout, stderr

    def execute_task(self, task: dict) -> dict:
        self.emit("task_started", task["task_id"], task.get("progress_percent", 0), f"Starting task {task['task_id']}")
        exit_code, stdout, stderr = self.run_command(task["action"], task.get("timeout_seconds", 300))
        status = "success" if exit_code == 0 else "failure"
        self.emit("task_completed" if status == "success" else "task_failed",
                  task["task_id"], task.get("progress_percent", 0),
                  f"Task {task['task_id']} {status}",
                  {"exit_code": exit_code, "stdout_lines": len(stdout.splitlines())})
        return {
            "task_id": task["task_id"],
            "status": status,
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr,
        }

    def run(self):
        self.connect()
        tasks = json.loads(os.environ.get("JATAYU_TASKS", "[]"))
        results = []
        for task in tasks:
            result = self.execute_task(task)
            results.append(result)
            if result["status"] == "failure" and not task.get("continue_on_failure"):
                break
        with open("/artifacts/results.json", "w") as f:
            json.dump(results, f)
        self.sock.close()

if __name__ == "__main__":
    agent = SandboxAgent()
    agent.run()
```

---

## 7. Implementation Checklist for Qwen

1. SandboxManager class in app/services/sandbox.py: create, start, stop, destroy containers.
2. TaskParser in app/services/task_parser.py: parse specs into DAGs, detect cycles, compute parallel groups.
3. TaskExecutor in app/services/task_executor.py: execute tasks with timeout, capture output, track progress.
4. RollbackManager in app/services/rollback.py: snapshot and restore workspace, task-level rollback.
5. BuildDetector in app/services/build_detector.py: auto-detect build tools and commands.
6. TestParser in app/services/test_parser.py: parse pytest, jest, cargo, go, minitest output.
7. ProofOfLifeGenerator in app/services/proof_of_life.py: before/after snapshots and report generation.
8. ScopeEnforcer in app/services/scope_enforcer.py: filesystem write restriction.
9. SecretScanner in app/services/secret_scanner.py: pre-patch secret detection.
10. SandboxNetwork in app/services/sandbox_network.py: iptables rules and allowed egress validation.
11. Dockerfile.base in backend/sandbox/Dockerfile.base with all language runtimes.
12. sandbox/agent.py: Unix socket progress reporter and task executor.
13. Router endpoints in app/routers/defibrillator.py for job start, status, and proof-of-life retrieval.
