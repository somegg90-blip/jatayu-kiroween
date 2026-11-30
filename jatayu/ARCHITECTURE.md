> **Implementation status:** this is a design document. It describes the target design and may be ahead of the code. The authoritative list of what is implemented and what is not is the 'Implementation status' section of ../README.md.

# JATAYU Architecture Document

> Version: 1.0.0  
> Status: IMMUTABLE — Qwen and OpenCode implement from this document only.  
> Date: 2026-11-18  
> Stack: FastAPI (Python 3.11+) + React 18 (TypeScript) + SQLite + Docker  

---

## 1. Directory Tree

```
jatayu/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── dependencies.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── domain.py          # Pydantic v2 domain models
│   │   │   ├── enums.py           # StrEnum definitions
│   │      └── agent_schemas.py   # Agent output JSON schemas
│   │   ├── routers/
│   │   │   ├── __init__.py
│   │   │   ├── repos.py
│   │   │   ├── specs.py
│   │   │   ├── proof.py
│   │   │   ├── logs.py
│   │   │   └── health.py
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── clone_service.py
│   │   │   ├── analysis_service.py
│   │   │   ├── resurrection_service.py
│   │   │   ├── proof_service.py
│   │   │   └─ hook_runner.py
│   │   ├── agents/
│   │   │   ├── __init__.py
│   │   │   ├── forensic_agent.py
│   │   │   ├── skeptic_agent.py
│   │   │   ├── architect_agent.py
│   │   │   └── product_agent.py
│   │   ├── crew/
│   │   │   ├── __init__.py
│   │   │   ├── crew_runner.py
│   │   │   └── task_definitions.py
│   │   ├── infrastructure/
│   │   │   ├── __init__.py
│   │   │   ├── github_client.py
│   │   │   ├── llm_client.py
│   │   │   ├── sandbox.py
│   │   │   └── file_miner.py
│   │   └── utils/
│   │       ├── __init__.py
│   │       ├── validators.py
│   │       └── id_generator.py
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── test_api.py
│   │   ├── test_services.py
│   │   └── conftest.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── alembic.ini
├── frontend/
│   ├── public/
│   │   └── index.html
│   ├── src/
│   │   ├── index.tsx
│   │   ├── App.tsx
│   │   ├── api/
│   │   │   ├── client.ts
│   │   │   ├── repos.ts
│   │   │   ├── specs.ts
│   │   │   └── logs.ts
│   │   ├── components/
│   │   │   ├── RepoInput.tsx
│   │   │   ├── Timeline.tsx
│   │   │   ├── EvidenceGraph.tsx
│   │   │   ├── ClaimCard.tsx
│   │   │   ├── VerdictPanel.tsx
│   │   │   ├── ResurrectionSpec.tsx
│   │   │   ├── TaskList.tsx
│   │   │   ├── ProofOfLife.tsx
│   │   │   ├── InquestLog.tsx
│   │   │   └── DeathCertificate.tsx
│   │   ├── hooks/
│   │   │   ├── useRepo.ts
│   │   │   ├── usePolling.ts
│   │   │   └── useLogs.ts
│   │   ├── types/
│   │   │   └── index.ts
│   │   └── styles/
│   │       └── global.css
│   ├── package.json
│   ├── tsconfig.json
│   └── Dockerfile
├── .kiro/
│   ├── specs/
│   ├── steering/
│   ├── hooks/
│   └── crew/
├── docker-compose.yml
├── Makefile
└── ARCHITECTURE.md
```

---

## 2. Pydantic Models

```python
# backend/app/models/enums.py
from enum import StrEnum

class EventType(StrEnum):
    LAST_COMMIT = "last_commit"
    DEPENDENCY_DEPRECATED = "dependency_deprecated"
    BUILD_FAILURE = "build_failure"
    TEST_FAILURE = "test_failure"
    SECURITY_ISSUE = "security_issue"
    DOCUMENTATION_GAP = "documentation_gap"
    MAINTAINER_ABANDONMENT = "maintainer_abandonment"
    BREAKING_CHANGE = "breaking_change"

class ClaimStatus(StrEnum):
    PENDING = "pending"
    CORROBORATED = "corroborated"
    CHALLENGED = "challenged"
    REFUTED = "refuted"

class EvidenceType(StrEnum):
    COMMIT = "commit"
    FILE = "file"
    CI_LOG = "ci_log"
    ISSUE = "issue"
    README = "readme"
    DEPENDENCY_LOCK = "dependency_lock"
    STACK_TRACE = "stack_trace"

class VerdictConclusion(StrEnum):
    RESURRECTABLE = "resurrectable"
    PARTIALLY_RESURRECTABLE = "partially_resurrectable"
    TERMINAL = "terminal"

class TaskStatus(StrEnum):
    BACKLOG = "backlog"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"

class AgentType(StrEnum):
    FORENSIC = "forensic"
    SKEPTIC = "skeptic"
    ARCHITECT = "architect"
    PRODUCT = "product"

class LogLevel(StrEnum):
    DEBUG = "debug"
    INFO = "info"
    WARN = "warn"
    ERROR = "error"
```

```python
# backend/app/models/domain.py
from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator

class TimelineEvent(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    timestamp: datetime
    event_type: EventType
    description: str = Field(..., min_length=1, max_length=2000)
    source_ref: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def id_must_be_sluglike(cls, v: str) -> str:
        if not all(c.isalnum() or c in "-_" for c in v):
            raise ValueError("id must be alphanumeric with hyphens/underscores only")
        return v

class Evidence(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    claim_ids: List[str] = Field(default_factory=list)
    raw_text: str = Field(..., min_length=1, max_length=10000)
    source_path: str = Field(..., min_length=1)
    line_start: Optional[int] = Field(default=None, ge=1)
    line_end: Optional[int] = Field(default=None, ge=1)
    evidence_type: EvidenceType
    confidence: float = Field(..., ge=0.0, le=1.0)
    extracted_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("line_end")
    @classmethod
    def line_end_gte_start(cls, v: Optional[int], info) -> Optional[int]:
        start = info.data.get("line_start")
        if v is not None and start is not None and v < start:
            raise ValueError("line_end must be >= line_start")
        return v

class Claim(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    agent_type: AgentType
    statement: str = Field(..., min_length=1, max_length=2000)
    evidence_refs: List[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    status: ClaimStatus = ClaimStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)

class Verdict(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    conclusion: VerdictConclusion
    confidence: float = Field(..., ge=0.0, le=1.0)
    claim_ids: List[str] = Field(default_factory=list)
    summary: str = Field(..., min_length=1, max_length=5000)
    resurrection_possible: bool
    recommended_action: str = Field(..., min_length=1)
    issued_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)

class Task(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    spec_id: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1, max_length=2000)
    status: TaskStatus = TaskStatus.BACKLOG
    assigned_agent: AgentType
    dependencies: List[str] = Field(default_factory=list)
    proof_required: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

class ResurrectionSpec(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1, max_length=500)
    description: str = Field(..., min_length=1, max_length=5000)
    status: TaskStatus = TaskStatus.BACKLOG
    tasks: List[Task] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)

class ProofOfLife(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    build_status: bool = False
    test_status: bool = False
    screenshot_url: Optional[str] = None
    logs: str = Field(default="", max_length=50000)
    verified_at: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

class InquestLog(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent: Optional[AgentType] = None
    level: LogLevel = LogLevel.INFO
    message: str = Field(..., min_length=1, max_length=5000)
    metadata: Dict[str, Any] = Field(default_factory=dict)
```

---

## 3. FastAPI Endpoints

```python
# backend/app/routers/repos.py  (and others)
from fastapi import APIRouter, status
from typing import List

router = APIRouter(prefix="/repos", tags=["repos"])

# 1. Start inquest
@router.post(
    "/{owner}/{repo}/inquest",
    response_model=InquestStartedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def start_inquest(owner: str, repo: str) -> InquestStartedResponse:
    ...

# 2. Get inquest status
@router.get(
    "/{owner}/{repo}/status",
    response_model=InquestStatusResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_inquest_status(owner: str, repo: str) -> InquestStatusResponse:
    ...

# 3. Get timeline
@router.get(
    "/{owner}/{repo}/timeline",
    response_model=List[TimelineEvent],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_timeline(owner: str, repo: str) -> List[TimelineEvent]:
    ...

# 4. Get claims
@router.get(
    "/{owner}/{repo}/claims",
    response_model=List[Claim],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_claims(
    owner: str,
    repo: str,
    agent_type: AgentType | None = None,
    status: ClaimStatus | None = None,
) -> List[Claim]:
    ...

# 5. Get evidence
@router.get(
    "/{owner}/{repo}/evidence",
    response_model=List[Evidence],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_evidence(
    owner: str,
    repo: str,
    evidence_type: EvidenceType | None = None,
) -> List[Evidence]:
    ...

# 6. Get verdict
@router.get(
    "/{owner}/{repo}/verdict",
    response_model=Verdict,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_verdict(owner: str, repo: str) -> Verdict:
    ...

# 7. Trigger resurrection
@router.post(
    "/{owner}/{repo}/resurrect",
    response_model=ResurrectionStartedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def start_resurrection(owner: str, repo: str) -> ResurrectionStartedResponse:
    ...

# 8. Get resurrection spec
@router.get(
    "/{owner}/{repo}/spec",
    response_model=ResurrectionSpec,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_resurrection_spec(owner: str, repo: str) -> ResurrectionSpec:
    ...

# backend/app/routers/proof.py
router = APIRouter(prefix="/specs", tags=["proof"])

# 9. Submit proof for a task
@router.post(
    "/{spec_id}/tasks/{task_id}/proof",
    response_model=ProofOfLife,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def submit_task_proof(
    spec_id: str,
    task_id: str,
    payload: ProofSubmitRequest,
) -> ProofOfLife:
    ...

# 10. Get proof of life
@router.get(
    "/{owner}/{repo}/proof-of-life",
    response_model=ProofOfLife,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_proof_of_life(owner: str, repo: str) -> ProofOfLife:
    ...

# backend/app/routers/logs.py
router = APIRouter(prefix="/repos", tags=["logs"])

# 11. Get inquest logs
@router.get(
    "/{owner}/{repo}/logs",
    response_model=List[InquestLog],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_logs(
    owner: str,
    repo: str,
    level: LogLevel | None = None,
    limit: int = 100,
) -> List[InquestLog]:
    ...

# backend/app/routers/health.py
router = APIRouter(tags=["health"])

# 12. Health check
@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
)
async def health_check() -> HealthResponse:
    ...

# 13. GitHub webhook
@router.post(
    "/webhooks/github",
    response_model=WebhookAckResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
async def github_webhook(payload: GithubWebhookPayload, signature: str) -> WebhookAckResponse:
    ...
```

### Supporting request/response models

```python
class InquestStartedResponse(BaseModel):
    inquest_id: str
    repo_id: str
    status: str = "accepted"
    message: str = "Inquest started"

class InquestStatusResponse(BaseModel):
    repo_id: str
    phase: str  # "cloning" | "analyzing" | "deliberating" | "verdict" | "resurrecting" | "complete"
    progress_percent: int = Field(..., ge=0, le=100)
    current_agent: AgentType | None = None
    started_at: datetime
    completed_at: datetime | None = None

class ResurrectionStartedResponse(BaseModel):
    resurrection_id: str
    repo_id: str
    status: str = "accepted"
    message: str = "Resurrection pipeline started"

class ProofSubmitRequest(BaseModel):
    build_status: bool
    test_status: bool
    logs: str = ""
    screenshot_url: str | None = None

class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "1.0.0"
    database: str = "connected"

class ErrorResponse(BaseModel):
    detail: str
    code: str | None = None

class GithubWebhookPayload(BaseModel):
    event_type: str
    payload: dict

class WebhookAckResponse(BaseModel):
    received: bool = True
```

---

## 4. Agent JSON Schemas

### 4.1 ForensicAgentOutput

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ForensicAgentOutput",
  "type": "object",
  "required": ["findings", "timeline_events", "confidence"],
  "properties": {
    "findings": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["category", "description", "severity"],
        "properties": {
          "category": { "type": "string", "enum": ["dependency", "build", "test", "security", "maintenance", "documentation"] },
          "description": { "type": "string", "maxLength": 2000 },
          "severity": { "type": "string", "enum": ["critical", "high", "medium", "low"] },
          "source_refs": { "type": "array", "items": { "type": "string" } }
        }
      }
    },
    "timeline_events": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["timestamp", "event_type", "description", "source_ref"],
        "properties": {
          "timestamp": { "type": "string", "format": "date-time" },
          "event_type": { "type": "string", "enum": ["last_commit", "dependency_deprecated", "build_failure", "test_failure", "security_issue", "documentation_gap", "maintainer_abandonment", "breaking_change"] },
          "description": { "type": "string", "maxLength": 2000 },
          "source_ref": { "type": "string" },
          "confidence": { "type": "number", "minimum": 0, "maximum": 1 }
        }
      }
    },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 }
  }
}
```

Example:

```json
{
  "findings": [
    {
      "category": "dependency",
      "description": "requirements.txt pins numpy==1.19.2 which is deprecated and incompatible with Python 3.11",
      "severity": "critical",
      "source_refs": ["requirements.txt#L12"]
    }
  ],
  "timeline_events": [
    {
      "timestamp": "2023-08-14T09:23:00Z",
      "event_type": "last_commit",
      "description": "Final commit before abandonment",
      "source_ref": "git:abc1234",
      "confidence": 0.95
    }
  ],
  "confidence": 0.91
}
```

### 4.2 SkepticAgentOutput

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "SkepticAgentOutput",
  "type": "object",
  "required": ["challenges", "counter_evidence", "confidence"],
  "properties": {
    "challenges": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["target_claim_category", "challenge_statement"],
        "properties": {
          "target_claim_category": { "type": "string" },
          "challenge_statement": { "type": "string", "maxLength": 2000 },
          "severity": { "type": "string", "enum": ["fatal", "major", "minor"] }
        }
      }
    },
    "counter_evidence": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["raw_text", "source_path", "evidence_type"],
        "properties": {
          "raw_text": { "type": "string", "maxLength": 10000 },
          "source_path": { "type": "string" },
          "line_start": { "type": "integer", "minimum": 1 },
          "line_end": { "type": "integer", "minimum": 1 },
          "evidence_type": { "type": "string", "enum": ["commit", "file", "ci_log", "issue", "readme", "dependency_lock", "stack_trace"] },
          "confidence": { "type": "number", "minimum": 0, "maximum": 1 }
        }
      }
    },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 }
  }
}
```

Example:

```json
{
  "challenges": [
    {
      "target_claim_category": "dependency",
      "challenge_statement": "Alternative lockfile shows compatibility layer exists",
      "severity": "minor"
    }
  ],
  "counter_evidence": [
    {
      "raw_text": "python_requires = >=3.9",
      "source_path": "setup.cfg",
      "line_start": 14,
      "line_end": 14,
      "evidence_type": "file",
      "confidence": 0.88
    }
  ],
  "confidence": 0.76
}
```

### 4.3 ArchitectAgentOutput

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ArchitectAgentOutput",
  "type": "object",
  "required": ["migration_plan", "dependencies", "breaking_changes"],
  "properties": {
    "migration_plan": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["step_number", "action", "rationale"],
        "properties": {
          "step_number": { "type": "integer", "minimum": 1 },
          "action": { "type": "string", "maxLength": 2000 },
          "rationale": { "type": "string", "maxLength": 2000 },
          "files_to_touch": { "type": "array", "items": { "type": "string" } }
        }
      }
    },
    "dependencies": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["name", "current_version", "recommended_version"],
        "properties": {
          "name": { "type": "string" },
          "current_version": { "type": "string" },
          "recommended_version": { "type": "string" },
          "reason": { "type": "string" }
        }
      }
    },
    "breaking_changes": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["description", "mitigation"],
        "properties": {
          "description": { "type": "string", "maxLength": 2000 },
          "mitigation": { "type": "string", "maxLength": 2000 },
          "severity": { "type": "string", "enum": ["critical", "high", "medium", "low"] }
        }
      }
    },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 }
  }
}
```

Example:

```json
{
  "migration_plan": [
    {
      "step_number": 1,
      "action": "Bump numpy to >=1.24.0 in requirements.txt",
      "rationale": "Python 3.11 compatibility requires numpy 1.23+",
      "files_to_touch": ["requirements.txt"]
    }
  ],
  "dependencies": [
    {
      "name": "numpy",
      "current_version": "1.19.2",
      "recommended_version": "1.24.3",
      "reason": "Python 3.11 support"
    }
  ],
  "breaking_changes": [
    {
      "description": "np.int deprecation warnings become errors",
      "mitigation": "Replace all np.int with built-in int",
      "severity": "medium"
    }
  ],
  "confidence": 0.84
}
```

### 4.4 ProductAgentOutput

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ProductAgentOutput",
  "type": "object",
  "required": ["feature_gaps", "user_journey", "priority"],
  "properties": {
    "feature_gaps": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["feature", "impact"],
        "properties": {
          "feature": { "type": "string" },
          "impact": { "type": "string", "enum": ["blocking", "high", "medium", "low"] },
          "recommendation": { "type": "string", "maxLength": 2000 }
        }
      }
    },
    "user_journey": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["step", "description"],
        "properties": {
          "step": { "type": "integer", "minimum": 1 },
          "description": { "type": "string", "maxLength": 2000 },
          "friction": { "type": "string", "maxLength": 2000 }
        }
      }
    },
    "priority": {
      "type": "string",
      "enum": ["resurrect_first", "redesign_first", "abandon"]
    },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 }
  }
}
```

Example:

```json
{
  "feature_gaps": [
    {
      "feature": "Docker support",
      "impact": "high",
      "recommendation": "Add Dockerfile and docker-compose.yml"
    }
  ],
  "user_journey": [
    {
      "step": 1,
      "description": "User clones repo",
      "friction": "No install instructions"
    }
  ],
  "priority": "resurrect_first",
  "confidence": 0.79
}
```

---

## 5. Kiro Spec Template

```markdown
# Spec: {SPEC_NAME}

## Metadata
- repo_id: `{OWNER}/{REPO}`
- spec_id: `{SPEC_ID}`
- created_at: `YYYY-MM-DDTHH:MM:SSZ`
- author: `{AGENT_TYPE}`
- version: `1.0.0`
- status: `draft | approved | rejected`

## Context
1-3 sentences describing why this spec exists and what problem it solves.

## Goals
- Goal 1
- Goal 2
- Goal 3

## Non-Goals
- Out-of-scope item 1
- Out-of-scope item 2

## Current State
Description of the dead repo's current condition.

## Target State
Description of the desired resurrected state.

## Tasks
| ID | Description | Agent | Dependencies | Proof Required |
|---|---|---|---|---|
| task-001 | ... | architect | - | yes |

## Risks
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Risk 1 | high | high | Mitigation 1 |

## Success Criteria
- Criterion 1
- Criterion 2

## Evidence Links
- evidence-001: `path/to/file#L12-L24`
- claim-001: Forensic finding
```

---

## 6. Steering Doc Template

```markdown
# Steering: {MIGRATION_NAME}

## Context
What is being migrated and why.

## From Stack
- Language:
- Framework:
- Key Dependencies:
- Build Tool:

## To Stack
- Language:
- Framework:
- Key Dependencies:
- Build Tool:

## Migration Steps
1. Step one
2. Step two
3. Step three

## Breaking Changes
- Change 1: impact + mitigation
- Change 2: impact + mitigation

## Validation Checklist
- [ ] Build passes
- [ ] Tests pass
- [ ] Smoke test succeeds
- [ ] README updated

## Rollback Plan
Steps to revert if resurrection fails.

## References
- Link 1
- Link 2
```

---

## 7. Hook Definitions

| Hook | Trigger Condition | Input Schema | Output Schema | Error Handling |
|---|---|---|---|---|
| `pre_clone` | Before `git clone` starts | `{"repo_url": string, "target_dir": string}` | `{"proceed": bool, "target_dir": string}` | Abort inquest; log ERROR; return 500 |
| `post_clone` | After clone completes, before analysis | `{"repo_path": string, "commit_count": int}` | `{"proceed": bool, "repo_path": string}` | Abort inquest; log ERROR; return 500 |
| `pre_analyze` | Before agent crew starts | `{"repo_path": string, "repo_id": string}` | `{"proceed": bool, "repo_id": string}` | Skip to verdict with `TERMINAL`; log WARN |
| `post_analyze` | After all agents complete | `{"repo_id": string, "claims": List[Claim], "evidence": List[Evidence]}` | `{"proceed": bool, "repo_id": string}` | Skip to verdict; log WARN |
| `pre_resurrect` | Before any file mutations | `{"repo_id": string, "spec_id": string}` | `{"proceed": bool, "backup_path": string}` | Abort resurrection; log ERROR; return 409 |
| `post_resurrect` | After patches applied, before proof-of-life | `{"repo_id": string, "spec_id": string, "backup_path": string}` | `{"proceed": bool, "repo_id": string}` | Attempt rollback; log ERROR; return 500 |

All hooks must complete within 30 seconds. Hook scripts live in `.kiro/hooks/` and are executed in lexical order. Non-zero exit code or invalid JSON output is treated as failure.

---

## 8. /.kiro Directory Structure

```
.kiro/
├── specs/
│   ├── repo-owner--repo-name--spec.md
│   └── template.md
├── steering/
│   ├── python-upgrade.md
│   ├── node-migration.md
│   ├── dependency-pinning.md
│   └── template.md
├── hooks/
│   ├── 00_pre_clone.sh
│   ├── 01_post_clone.py
│   ├── 02_pre_analyze.sh
│   ├── 03_post_analyze.py
│   ├── 04_pre_resurrect.sh
│   └── 05_post_resurrect.py
└── crew/
    ├── forensic_prompt.txt
    ├── skeptic_prompt.txt
    ├── architect_prompt.txt
    └── product_prompt.txt
```

Naming convention for spec files: replace `/` with `--` in repo names. All `.sh` hooks must emit valid JSON to stdout. All `.py` hooks must print valid JSON to stdout and exit 0 on success.

---

## 9. Tradeoffs

### 9.1 SQLite vs PostgreSQL
**Decision:** SQLite.  
**Rationale:** Single-file, zero-config database fits the hackathon constraint of 10 days and no ops overhead. JATAYU is read-heavy during analysis and write-heavy only during inquest; WAL mode handles concurrency. If repo volume exceeds 1,000 inquests, migrate to PostgreSQL.

### 9.2 Docker vs VM
**Decision:** Docker.  
**Rationale:** Defibrillator sandbox requires reproducible environments. Docker containers spin up in under 2 seconds versus VM minutes. The resurrection pipeline needs isolated dependency installation per repo; Docker layers cache common base images. VMs are overkill for a 10-day build.

### 9.3 FastAPI vs Flask
**Decision:** FastAPI.  
**Rationale:** Native async/await support is required for concurrent agent calls and non-blocking I/O to GitHub and LLM APIs. Automatic OpenAPI generation gives OpenCode exact TypeScript types via `openapi-typescript`. Flask would require manual async wiring and extra boilerplate.

---

## 10. Five Riskiest Assumptions

Validate these in the first 3 days. If any fails, pivot immediately.

1. **LLM context window is sufficient.** Assumes repo file trees and key files fit within Qwen's context limit for agent prompts. Validate by testing on 5 real dead repos of varying sizes.
2. **Docker sandbox can resurrect arbitrary Python/Node repos.** Assumes a single base image can build most dead repos after dependency bumps. Validate by running 3 real repos through the defibrillator.
3. **GitHub API rate limits do not block inquest flow.** Assumes unauthenticated or lightly authenticated access is enough for public repo metadata. Validate by measuring API calls per inquest.
4. **Evidence graph improves verdict accuracy.** Assumes linking claims to source files produces better resurrection specs than flat summaries. Validate by comparing verdict quality with and without evidence linking on the same repo.
5. **Frontend polling is acceptable for real-time updates.** Assumes 2-second polling on `/status` and `/logs` is sufficient UX. Validate by testing on a 3-minute inquest; if lag is perceptible, upgrade to Server-Sent Events.

---

## 11. Module Dependency Graph

```
main.py
├── config.py
├── database.py
├── dependencies.py
├── routers/
│   ├── repos.py
│   ├── specs.py
│   ├── proof.py
│   ├── logs.py
│   └── health.py
├── services/
│   ├── clone_service.py
│   ├── analysis_service.py
│   ├── resurrection_service.py
│   ├── proof_service.py
│   └── hook_runner.py
├── agents/
│   ├── forensic_agent.py
│   ├── skeptic_agent.py
│   ├── architect_agent.py
│   └── product_agent.py
├── crew/
│   ├── crew_runner.py
│   └── task_definitions.py
├── infrastructure/
│   ├── github_client.py
│   ├── llm_client.py
│   ├── sandbox.py
│   └── file_miner.py
├── models/
│   ├── domain.py
│   ├─ enums.py
│   └── agent_schemas.py
└── utils/
    ├── validators.py
    └── id_generator.py

Dependency direction (lower depends on upper):
- routers -> services, models, dependencies
- services -> agents, crew, infrastructure, models, database, utils
- agents -> infrastructure, models, utils
- crew -> agents, models
- infrastructure -> config, utils
- database -> config, models
- dependencies -> database, config
```

---

## Appendix A: TypeScript Interfaces (Frontend)

```typescript
// frontend/src/types/index.ts

export type EventType =
  | "last_commit"
  | "dependency_deprecated"
  | "build_failure"
  | "test_failure"
  | "security_issue"
  | "documentation_gap"
  | "maintainer_abandonment"
  | "breaking_change";

export type ClaimStatus = "pending" | "corroborated" | "challenged" | "refuted";

export type EvidenceType =
  | "commit"
  | "file"
  | "ci_log"
  | "issue"
  | "readme"
  | "dependency_lock"
  | "stack_trace";

export type VerdictConclusion =
  | "resurrectable"
  | "partially_resurrectable"
  | "terminal";

export type TaskStatus = "backlog" | "in_progress" | "blocked" | "completed" | "failed";

export type AgentType = "forensic" | "skeptic" | "architect" | "product";

export type LogLevel = "debug" | "info" | "warn" | "error";

export interface TimelineEvent {
  id: string;
  repo_id: string;
  timestamp: string;
  event_type: EventType;
  description: string;
  source_ref: string;
  confidence: number;
  metadata: Record<string, unknown>;
}

export interface Evidence {
  id: string;
  repo_id: string;
  claim_ids: string[];
  raw_text: string;
  source_path: string;
  line_start?: number;
  line_end?: number;
  evidence_type: EvidenceType;
  confidence: number;
  extracted_at: string;
  metadata: Record<string, unknown>;
}

export interface Claim {
  id: string;
  repo_id: string;
  agent_type: AgentType;
  statement: string;
  evidence_refs: string[];
  confidence: number;
  status: ClaimStatus;
  created_at: string;
  metadata: Record<string, unknown>;
}

export interface Verdict {
  id: string;
  repo_id: string;
  conclusion: VerdictConclusion;
  confidence: number;
  claim_ids: string[];
  summary: string;
  resurrection_possible: boolean;
  recommended_action: string;
  issued_at: string;
  metadata: Record<string, unknown>;
}

export interface Task {
  id: string;
  spec_id: string;
  description: string;
  status: TaskStatus;
  assigned_agent: AgentType;
  dependencies: string[];
  proof_required: boolean;
  created_at: string;
  completed_at?: string;
  metadata: Record<string, unknown>;
}

export interface ResurrectionSpec {
  id: string;
  repo_id: string;
  title: string;
  description: string;
  status: TaskStatus;
  tasks: Task[];
  created_at: string;
  updated_at: string;
  metadata: Record<string, unknown>;
}

export interface ProofOfLife {
  id: string;
  repo_id: string;
  build_status: boolean;
  test_status: boolean;
  screenshot_url?: string;
  logs: string;
  verified_at?: string;
  metadata: Record<string, unknown>;
}

export interface InquestLog {
  id: string;
  repo_id: string;
  timestamp: string;
  agent?: AgentType;
  level: LogLevel;
  message: string;
  metadata: Record<string, unknown>;
}

export interface InquestStatusResponse {
  repo_id: string;
  phase: string;
  progress_percent: number;
  current_agent: AgentType | null;
  started_at: string;
  completed_at?: string;
}
```

---

> End of Architecture Document. Qwen and OpenCode must not deviate from the schemas, types, or directory structure above without an explicit document revision.
