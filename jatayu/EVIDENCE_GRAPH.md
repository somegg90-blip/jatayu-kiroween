> **Implementation status:** this is a design document. It describes the target design and may be ahead of the code. The authoritative list of what is implemented and what is not is the 'Implementation status' section of ../README.md.

# JATAYU Evidence Graph System Design

> Version: 1.0.0  
> Status: IMMUTABLE — Qwen and OpenCode implement from this document only.  
> Date: 2026-11-18  
> Depends on: ARCHITECTURE.md v1.0.0  

---

## 1. Data Model

### 1.1 SQLAlchemy ORM Models

```python
# backend/app/models/orm.py
from datetime import datetime
from typing import List
from sqlalchemy import (
    Column, String, Text, Float, DateTime, ForeignKey,
    UniqueConstraint, CheckConstraint, Index, Integer
)
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.dialects.sqlite import JSON

Base = declarative_base()

class ClaimORM(Base):
    __tablename__ = "claims"

    id = Column(String(64), primary_key=True)
    repo_id = Column(String(255), nullable=False, index=True)
    agent_type = Column(String(20), nullable=False)
    statement = Column(Text, nullable=False)
    confidence = Column(Float, nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    metadata_json = Column(JSON, default=dict, name="metadata")

    evidence_links: List["ClaimEvidenceLinkORM"] = relationship(
        "ClaimEvidenceLinkORM",
        back_populates="claim",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_claim_confidence_range"
        ),
        CheckConstraint(
            "agent_type IN ('forensic', 'skeptic', 'architect', 'product')",
            name="ck_claim_agent_type"
        ),
        CheckConstraint(
            "status IN ('pending', 'corroborated', 'challenged', 'refuted')",
            name="ck_claim_status"
        ),
        Index("ix_claims_repo_status", "repo_id", "status"),
    )


class EvidenceORM(Base):
    __tablename__ = "evidence"

    id = Column(String(64), primary_key=True)
    repo_id = Column(String(255), nullable=False, index=True)
    raw_text = Column(Text, nullable=False)
    source_path = Column(String(1000), nullable=False)
    source_type = Column(String(30), nullable=False)
    line_start = Column(Integer, nullable=True)
    line_end = Column(Integer, nullable=True)
    confidence = Column(Float, nullable=False)
    extracted_at = Column(DateTime, default=datetime.utcnow)
    url = Column(String(2000), nullable=True)
    excerpt = Column(Text, nullable=False)
    metadata_json = Column(JSON, default=dict, name="metadata")

    claim_links: List["ClaimEvidenceLinkORM"] = relationship(
        "ClaimEvidenceLinkORM",
        back_populates="evidence",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_evidence_confidence_range"
        ),
        CheckConstraint(
            "source_type IN ('commit', 'issue', 'pr', 'ci_run', 'spec_file', "
            "'chat_message', 'readme', 'dependency_lock', 'stack_trace', "
            "'file', 'release_note', 'workflow_file')",
            name="ck_evidence_source_type"
        ),
        CheckConstraint(
            "line_end IS NULL OR line_start IS NULL OR line_end >= line_start",
            name="ck_evidence_line_range"
        ),
        Index("ix_evidence_repo_type", "repo_id", "source_type"),
    )


class ClaimEvidenceLinkORM(Base):
    __tablename__ = "claim_evidence_links"

    id = Column(String(64), primary_key=True)
    claim_id = Column(
        String(64), ForeignKey("claims.id", ondelete="CASCADE"), nullable=False
    )
    evidence_id = Column(
        String(64), ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False
    )
    relevance_score = Column(Float, nullable=False)
    link_type = Column(String(20), nullable=False, default="supports")
    created_at = Column(DateTime, default=datetime.utcnow)
    metadata_json = Column(JSON, default=dict, name="metadata")

    claim = relationship("ClaimORM", back_populates="evidence_links")
    evidence = relationship("EvidenceORM", back_populates="claim_links")

    __table_args__ = (
        UniqueConstraint("claim_id", "evidence_id", name="uq_claim_evidence"),
        CheckConstraint(
            "relevance_score >= 0.0 AND relevance_score <= 1.0",
            name="ck_link_relevance_range"
        ),
        CheckConstraint(
            "link_type IN ('supports', 'contradicts', 'neutral', 'derived_from')",
            name="ck_link_type"
        ),
        Index("ix_links_evidence", "evidence_id"),
    )
```

### 1.2 Pydantic Domain Models

```python
# backend/app/models/evidence_graph.py
from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator

class ClaimEvidenceLink(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    claim_id: str = Field(..., min_length=8, max_length=64)
    evidence_id: str = Field(..., min_length=8, max_length=64)
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    link_type: str = Field(
        ..., pattern=r"^(supports|contradicts|neutral|derived_from)$"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)

class Evidence(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    raw_text: str = Field(..., min_length=1, max_length=10000)
    source_path: str = Field(..., min_length=1)
    source_type: str = Field(
        ...,
        pattern=r"^(commit|issue|pr|ci_run|spec_file|chat_message|readme|"
                r"dependency_lock|stack_trace|file|release_note|workflow_file)$"
    )
    line_start: Optional[int] = Field(default=None, ge=1)
    line_end: Optional[int] = Field(default=None, ge=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    extracted_at: datetime = Field(default_factory=datetime.utcnow)
    url: Optional[str] = Field(default=None, max_length=2000)
    excerpt: str = Field(..., min_length=1, max_length=2000)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("line_end")
    @classmethod
    def line_end_gte_start(cls, v: Optional[int], info) -> Optional[int]:
        start = info.data.get("line_start")
        if v is not None and start is not None and v < start:
            raise ValueError("line_end must be >= line_start")
        return v

    @field_validator("url")
    @classmethod
    def url_must_be_http(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not v.startswith(("http://", "https://")):
            raise ValueError("url must be an HTTP(S) URL")
        return v

class Claim(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    agent_type: str = Field(
        ..., pattern=r"^(forensic|skeptic|architect|product)$"
    )
    statement: str = Field(..., min_length=1, max_length=2000)
    confidence: float = Field(..., ge=0.0, le=1.0)
    status: str = Field(
        default="pending",
        pattern=r"^(pending|corroborated|challenged|refuted)$"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    evidence_links: List[ClaimEvidenceLink] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def evidence_count(self) -> int:
        return len(self.evidence_links)

    @property
    def avg_relevance(self) -> float:
        if not self.evidence_links:
            return 0.0
        return sum(
            link.relevance_score for link in self.evidence_links
        ) / len(self.evidence_links)

class EvidenceGraph(BaseModel):
    repo_id: str = Field(..., min_length=1)
    claims: List[Claim] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)
    links: List[ClaimEvidenceLink] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def orphan_claims(self) -> List[Claim]:
        return [c for c in self.claims if c.evidence_count == 0]

    @property
    def coverage_score(self) -> float:
        if not self.claims:
            return 0.0
        linked = sum(1 for c in self.claims if c.evidence_count > 0)
        return linked / len(self.claims)
```

### 1.3 Validation Rules

| Rule | Level | Enforcement |
|------|-------|-------------|
| Every claim MUST have >= 1 evidence link | Hard | ClaimValidator raises ValueError before persistence if evidence_count == 0 |
| Every evidence link MUST have relevance_score >= 0.5 | Hard | Database constraint + Pydantic validator reject scores below 0.5 |
| excerpt MUST be <= 2000 characters | Hard | Pydantic max_length=2000 |
| url MUST be HTTP(S) and <= 2000 chars | Hard | Pydantic regex validator |
| source_path MUST be resolvable to a real file or GitHub URL | Soft | Service-layer check logs warning if path not found |
| confidence MUST be in [0.0, 1.0] for all entities | Hard | Database CHECK constraint + Pydantic ge/le |
| A claim with status="corroborated" MUST have >= 2 supporting links | Hard | ClaimValidator enforces before status transition |
| A claim with status="refuted" MUST have >= 1 contradicting link | Hard | ClaimValidator enforces before status transition |

```python
# backend/app/services/claim_validator.py
class ClaimValidator:
    @staticmethod
    def validate_new_claim(claim: Claim) -> None:
        if claim.evidence_count == 0:
            raise ValueError(
                f"Claim {claim.id} has no evidence links. "
                "Every claim must have at least one evidence link."
            )
        if claim.evidence_count > 0 and claim.avg_relevance < 0.5:
            raise ValueError(
                f"Claim {claim.id} average relevance {claim.avg_relevance:.2f} "
                f"is below minimum 0.5."
            )

    @staticmethod
    def validate_status_transition(claim: Claim, new_status: str) -> None:
        if new_status == "corroborated":
            supporting = sum(
                1 for link in claim.evidence_links
                if link.link_type == "supports"
            )
            if supporting < 2:
                raise ValueError(
                    f"Claim {claim.id} cannot be corroborated with only "
                    f"{supporting} supporting link(s). Minimum is 2."
                )
        if new_status == "refuted":
            contradicting = sum(
                1 for link in claim.evidence_links
                if link.link_type == "contradicts"
            )
            if contradicting < 1:
                raise ValueError(
                    f"Claim {claim.id} cannot be refuted without at least "
                    f"one contradicting evidence link."
                )
```

---

## 2. Evidence Source Types

### 2.1 Source Type Enum and Definitions

| Source Type | Description | URL Pattern | Excerpt Extraction Rule |
|-------------|-------------|-------------|------------------------|
| commit | Git commit in the repo | https://github.com/{owner}/{repo}/commit/{sha} | First 300 chars of commit message + changed files list |
| issue | GitHub issue | https://github.com/{owner}/{repo}/issues/{number} | Issue title + first 500 chars of body |
| pr | GitHub pull request | https://github.com/{owner}/{repo}/pull/{number} | PR title + first 500 chars of body |
| ci_run | GitHub Actions or CI log | https://github.com/{owner}/{repo}/actions/runs/{run_id} | Last 100 lines of failed job log |
| spec_file | Kiro spec or steering doc | file://.kiro/specs/{spec_name}.md or relative path | First 1000 chars of the spec |
| chat_message | Message from agent debate | Internal only, no external URL | Full message text (max 2000 chars) |
| readme | Repository README | https://github.com/{owner}/{repo}#readme or README.md | First 1000 chars |
| dependency_lock | package-lock.json, requirements.txt, etc. | Relative file path | Relevant line + 3 lines of context |
| stack_trace | Error stack trace from CI or logs | Internal reference ID | Full stack trace (max 2000 chars) |
| file | Generic source code file | Relative file path or GitHub permalink | Relevant lines + 5 lines of context |
| release_note | GitHub release notes | https://github.com/{owner}/{repo}/releases/tag/{tag} | Release body first 1000 chars |
| workflow_file | GitHub Actions workflow YAML | .github/workflows/{name}.yml | Relevant job/step lines |

### 2.2 URL Builder

```python
# backend/app/services/url_builder.py
class EvidenceURLBuilder:
    GITHUB_BASE = "https://github.com"

    @staticmethod
    def commit_url(owner: str, repo: str, sha: str) -> str:
        return f"{EvidenceURLBuilder.GITHUB_BASE}/{owner}/{repo}/commit/{sha}"

    @staticmethod
    def issue_url(owner: str, repo: str, number: int) -> str:
        return f"{EvidenceURLBuilder.GITHUB_BASE}/{owner}/{repo}/issues/{number}"

    @staticmethod
    def pr_url(owner: str, repo: str, number: int) -> str:
        return f"{EvidenceURLBuilder.GITHUB_BASE}/{owner}/{repo}/pull/{number}"

    @staticmethod
    def ci_run_url(owner: str, repo: str, run_id: int) -> str:
        return (
            f"{EvidenceURLBuilder.GITHUB_BASE}/{owner}/{repo}"
            f"/actions/runs/{run_id}"
        )

    @staticmethod
    def file_permalink(
        owner: str,
        repo: str,
        sha: str,
        path: str,
        line_start: int | None = None,
        line_end: int | None = None,
    ) -> str:
        url = (
            f"{EvidenceURLBuilder.GITHUB_BASE}/{owner}/{repo}"
            f"/blob/{sha}/{path}"
        )
        if line_start is not None:
            if line_end is not None and line_end > line_start:
                url += f"#L{line_start}-L{line_end}"
            else:
                url += f"#L{line_start}"
        return url
```

### 2.3 Excerpt Extractor

```python
# backend/app/services/excerpt_extractor.py
class ExcerptExtractor:
    MAX_EXCERPT_LENGTH = 2000

    @staticmethod
    def from_text(
        text: str,
        focus_line: int | None = None,
        context_lines: int = 3,
    ) -> str:
        lines = text.splitlines()
        if (
            focus_line is None
            or focus_line < 1
            or focus_line > len(lines)
        ):
            excerpt = "\n".join(lines[:50])
        else:
            start = max(0, focus_line - 1 - context_lines)
            end = min(len(lines), focus_line + context_lines)
            excerpt = "\n".join(lines[start:end])
        if len(excerpt) > ExcerptExtractor.MAX_EXCERPT_LENGTH:
            excerpt = (
                excerpt[: ExcerptExtractor.MAX_EXCERPT_LENGTH - 3] + "..."
            )
        return excerpt

    @staticmethod
    def from_commit_message(message: str, files_changed: list[str]) -> str:
        header = message[:300]
        files = ", ".join(files_changed[:10])
        excerpt = f"Commit: {header}\nFiles: {files}"
        return excerpt[: ExcerptExtractor.MAX_EXCERPT_LENGTH]

    @staticmethod
    def from_issue_body(title: str, body: str) -> str:
        excerpt = f"Issue: {title}\n{body[:500]}"
        return excerpt[: ExcerptExtractor.MAX_EXCERPT_LENGTH]
```

---

## 3. UI Specification for OpenCode

### 3.1 TypeScript Interfaces

```typescript
// frontend/src/types/evidence.ts

export type SourceType =
  | "commit"
  | "issue"
  | "pr"
  | "ci_run"
  | "spec_file"
  | "chat_message"
  | "readme"
  | "dependency_lock"
  | "stack_trace"
  | "file"
  | "release_note"
  | "workflow_file";

export type LinkType = "supports" | "contradicts" | "neutral" | "derived_from";

export interface ClaimEvidenceLink {
  id: string;
  claim_id: string;
  evidence_id: string;
  relevance_score: number;
  link_type: LinkType;
  created_at: string;
}

export interface Evidence {
  id: string;
  repo_id: string;
  raw_text: string;
  source_path: string;
  source_type: SourceType;
  line_start?: number;
  line_end?: number;
  confidence: number;
  extracted_at: string;
  url?: string;
  excerpt: string;
  metadata: Record<string, unknown>;
}

export interface Claim {
  id: string;
  repo_id: string;
  agent_type: "forensic" | "skeptic" | "architect" | "product";
  statement: string;
  confidence: number;
  status: "pending" | "corroborated" | "challenged" | "refuted";
  created_at: string;
  evidence_links: ClaimEvidenceLink[];
  metadata: Record<string, unknown>;
}

export interface EvidenceWithClaims extends Evidence {
  claim_links: ClaimEvidenceLink[];
}

export interface ClaimWithEvidence extends Claim {
  evidence: Evidence[];
  evidence_links: ClaimEvidenceLink[];
}
```

### 3.2 EvidenceTag Component

**Props:**

```typescript
interface EvidenceTagProps {
  evidence: Evidence;
  relevance_score: number;
  link_type: LinkType;
  size?: "sm" | "md" | "lg";
  onClick?: (evidence: Evidence) => void;
}
```

**Size specifications:**

| Size | Height | Padding | Font Size | Border Radius |
|------|--------|---------|-----------|---------------|
| sm | 20px | 2px 8px | 11px | 4px |
| md | 24px | 4px 10px | 12px | 6px |
| lg | 28px | 6px 12px | 13px | 6px |

**Color mapping by source_type:**

| Source Type | Background | Text | Border |
|-------------|-----------|------|--------|
| commit | #e3f2fd | #1565c0 | #90caf9 |
| issue | #fce4ec | #c62828 | #f48fb1 |
| pr | #f3e5f5 | #6a1b9a | #ce93d8 |
| ci_run | #fff3e0 | #ef6c00 | #ffcc80 |
| spec_file | #e8f5e9 | #2e7d32 | #a5d6a7 |
| chat_message | #f5f5f5 | #424242 | #bdbdbd |
| readme | #e0f7fa | #00838f | #80deea |
| dependency_lock | #fff8e1 | #f9a825 | #ffe082 |
| stack_trace | #ffebee | #b71c1c | #ef9a9a |
| file | #eceff1 | #37474f | #b0bec5 |
| release_note | #f3e5f5 | #4a148c | #ce93d8 |
| workflow_file | #e8eaf6 | #283593 | #9fa8da |

**Link type indicator:**
- supports: small up-arrow icon before text, color inherits from source_type
- contradicts: small down-arrow icon before text, border becomes dashed
- neutral: no icon, border is dotted
- derived_from: small chain icon before text

**Hover behavior:**
- Delay: 300ms
- Trigger: mouseenter on tag
- Display: floating card (see 3.3)

**Click behavior:**
- If evidence.url exists and starts with http: open in new tab
- If evidence.url is undefined or internal: open EvidenceDetailModal

### 3.3 Hover Card

**Dimensions:** max-width 400px, padding 16px, border-radius 8px, box-shadow 0 4px 12px rgba(0,0,0,0.15).

**Content layout (top to bottom):**

```
[source_type badge]  relevance: 87%
source_path (truncated to 50 chars)
excerpt (max 8 lines, then "...")
extracted_at: 2023-04-12 14:33
confidence: 91% | lines: 12-24
```

**Fields displayed:**
1. Header row: source_type badge (colored pill) + relevance score as percentage
2. Source path: monospace font, truncated with ellipsis at 50 characters, full text on native tooltip
3. Excerpt: pre block with white-space: pre-wrap, max 8 lines, scrollbar if exceeded
4. Footer: extracted_at in local time + confidence as percentage + line range if available

### 3.4 EvidenceDetailModal

**Trigger:** Click on EvidenceTag when no external URL exists.
**Width:** 600px max, centered.
**Content:**
- Full raw_text in scrollable pre block
- All linked claims listed as mini ClaimCards
- Metadata JSON rendered as key-value pairs
- Copy ID button for evidence.id

### 3.5 ClaimCard Component

**Props:**

```typescript
interface ClaimCardProps {
  claim: ClaimWithEvidence;
  expanded?: boolean;
  onToggle?: (claimId: string) => void;
}
```

**Layout (collapsed):**

```
[agent badge]  statement (truncated to 2 lines)      [v]
confidence: 91% | status: corroborated | evidence: 3
```

**Layout (expanded):**

```
[agent badge]  full statement                        [^]
confidence: 91% | status: corroborated | evidence: 3
Evidence:
[commit ^ 91%] [issue ^ 85%] [file ^ 79%]
Metadata:
key: value
```

**Agent badge colors:**
- forensic: #1565c0 on #e3f2fd
- architect: #2e7d32 on #e8f5e9
- product: #ef6c00 on #fff3e0
- skeptic: #c62828 on #fce4ec

**Status indicator:**
- pending: gray dot
- corroborated: green checkmark
- challenged: yellow warning triangle
- refuted: red X

### 3.6 EvidenceGraphView Component

**Purpose:** Visualizes all claims and evidence for a repo in a force-directed graph.
**Props:**

```typescript
interface EvidenceGraphViewProps {
  repoId: string;
  claims: ClaimWithEvidence[];
  evidence: Evidence[];
}
```

**Node rendering:**
- Claims: circles, color by agent_type, radius = 8 + (confidence * 8)
- Evidence: squares, color by source_type, size = 6 + (relevance_score * 6)
- Links: lines, opacity = relevance_score, dashed if link_type is contradicts

**Interactivity:**
- Click claim node: expand ClaimCard in sidebar
- Click evidence node: open EvidenceDetailModal
- Hover any node: show native tooltip with id + first 60 chars of statement/excerpt

---

## 4. Backend API Specification

### 4.1 Endpoint Definitions

```python
# backend/app/routers/evidence_graph.py
from fastapi import APIRouter, status, Query, HTTPException
from typing import List

router = APIRouter(prefix="/evidence-graph", tags=["evidence-graph"])

# 1. Create a claim with evidence links
@router.post(
    "/claims",
    response_model=ClaimResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def create_claim(payload: ClaimCreateRequest) -> ClaimResponse:
    """
    Creates a claim and its evidence links atomically.
    Rejects claims with zero evidence links or avg relevance < 0.5.
    """
    ...

# 2. Create evidence
@router.post(
    "/evidence",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def create_evidence(payload: EvidenceCreateRequest) -> EvidenceResponse:
    ...

# 3. Link existing claim to existing evidence
@router.post(
    "/links",
    response_model=ClaimEvidenceLinkResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
async def create_link(
    payload: LinkCreateRequest
) -> ClaimEvidenceLinkResponse:
    """
    Creates a link between an existing claim and existing evidence.
    Returns 409 if the link already exists.
    """
    ...

# 4. Get all claims for a repo
@router.get(
    "/repos/{owner}/{repo}/claims",
    response_model=List[ClaimResponse],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_claims_for_repo(
    owner: str,
    repo: str,
    agent_type: str | None = Query(
        None, pattern=r"^(forensic|skeptic|architect|product)$"
    ),
    status: str | None = Query(
        None,
        pattern=r"^(pending|corroborated|challenged|refuted)$"
    ),
    include_evidence: bool = Query(True),
) -> List[ClaimResponse]:
    ...

# 5. Get all evidence for a repo
@router.get(
    "/repos/{owner}/{repo}/evidence",
    response_model=List[EvidenceResponse],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_evidence_for_repo(
    owner: str,
    repo: str,
    source_type: str | None = Query(
        None,
        pattern=r"^(commit|issue|pr|ci_run|spec_file|chat_message|readme|"
                r"dependency_lock|stack_trace|file|release_note|workflow_file)$"
    ),
    include_claims: bool = Query(False),
) -> List[EvidenceResponse]:
    ...

# 6. Get all evidence for a specific claim
@router.get(
    "/claims/{claim_id}/evidence",
    response_model=List[EvidenceResponse],
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_evidence_for_claim(
    claim_id: str
) -> List[EvidenceResponse]:
    ...

# 7. Get a single claim by ID
@router.get(
    "/claims/{claim_id}",
    response_model=ClaimResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_claim(claim_id: str) -> ClaimResponse:
    ...

# 8. Get a single evidence by ID
@router.get(
    "/evidence/{evidence_id}",
    response_model=EvidenceResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_evidence(evidence_id: str) -> EvidenceResponse:
    ...

# 9. Update claim status
@router.patch(
    "/claims/{claim_id}/status",
    response_model=ClaimResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def update_claim_status(
    claim_id: str,
    payload: ClaimStatusUpdateRequest,
) -> ClaimResponse:
    """
    Validates status transition rules before updating.
    corroborated requires >= 2 supporting links.
    refuted requires >= 1 contradicting link.
    """
    ...

# 10. Validate all claims have evidence for a repo
@router.get(
    "/repos/{owner}/{repo}/validate",
    response_model=ValidationReportResponse,
    status_code=status.HTTP_200_OK,
)
async def validate_repo_evidence_graph(
    owner: str, repo: str
) -> ValidationReportResponse:
    """
    Returns a validation report showing coverage_score,
    orphan_claims, low_relevance_links, and is_valid.
    """
    ...

# 11. Get full evidence graph for a repo
@router.get(
    "/repos/{owner}/{repo}/graph",
    response_model=EvidenceGraphResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse}},
)
async def get_evidence_graph(
    owner: str, repo: str
) -> EvidenceGraphResponse:
    """
    Returns the complete evidence graph: all claims, all evidence,
    and all links.
    """
    ...

# 12. Delete a link
@router.delete(
    "/links/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}},
)
async def delete_link(link_id: str) -> None:
    """
    Deleting a link may orphan a claim. If so, the claim status
    is automatically reset to pending and a warning is logged.
    """
    ...

# 13. Bulk create claims + evidence + links
@router.post(
    "/batch",
    response_model=BatchCreateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        207: {"model": BatchCreateResponse},
        400: {"model": ErrorResponse},
    },
)
async def batch_create(
    payload: BatchCreateRequest
) -> BatchCreateResponse:
    """
    Atomic batch insert of claims, evidence, and links.
    If any item fails validation, the entire batch is rejected.
    """
    ...
```

### 4.2 Request/Response Schemas

```python
# backend/app/models/requests.py
from pydantic import BaseModel, Field, field_validator
from typing import List, Dict, Any, Optional

class EvidenceLinkInput(BaseModel):
    evidence_id: str = Field(..., min_length=8, max_length=64)
    relevance_score: float = Field(..., ge=0.5, le=1.0)
    link_type: str = Field(
        default="supports",
        pattern=r"^(supports|contradicts|neutral|derived_from)$"
    )

class ClaimCreateRequest(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    agent_type: str = Field(
        ..., pattern=r"^(forensic|skeptic|architect|product)$"
    )
    statement: str = Field(..., min_length=1, max_length=2000)
    confidence: float = Field(..., ge=0.0, le=1.0)
    status: str = Field(
        default="pending",
        pattern=r"^(pending|corroborated|challenged|refuted)$"
    )
    evidence_links: List[EvidenceLinkInput] = Field(..., min_length=1)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_links")
    @classmethod
    def at_least_one_link(
        cls, v: List[EvidenceLinkInput]
    ) -> List[EvidenceLinkInput]:
        if len(v) == 0:
            raise ValueError("A claim must have at least one evidence link")
        return v

class EvidenceCreateRequest(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    repo_id: str = Field(..., min_length=1)
    raw_text: str = Field(..., min_length=1, max_length=10000)
    source_path: str = Field(..., min_length=1)
    source_type: str = Field(
        ...,
        pattern=r"^(commit|issue|pr|ci_run|spec_file|chat_message|readme|"
                r"dependency_lock|stack_trace|file|release_note|workflow_file)$"
    )
    line_start: Optional[int] = Field(default=None, ge=1)
    line_end: Optional[int] = Field(default=None, ge=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    url: Optional[str] = Field(default=None, max_length=2000)
    excerpt: str = Field(..., min_length=1, max_length=2000)
    metadata: Dict[str, Any] = Field(default_factory=dict)

class LinkCreateRequest(BaseModel):
    id: str = Field(..., min_length=8, max_length=64)
    claim_id: str = Field(..., min_length=8, max_length=64)
    evidence_id: str = Field(..., min_length=8, max_length=64)
    relevance_score: float = Field(..., ge=0.5, le=1.0)
    link_type: str = Field(
        default="supports",
        pattern=r"^(supports|contradicts|neutral|derived_from)$"
    )

class ClaimStatusUpdateRequest(BaseModel):
    status: str = Field(
        ..., pattern=r"^(pending|corroborated|challenged|refuted)$"
    )

class BatchItemClaim(BaseModel):
    claim: ClaimCreateRequest
    evidence: List[EvidenceCreateRequest] = Field(default_factory=list)

class BatchCreateRequest(BaseModel):
    items: List[BatchItemClaim] = Field(..., min_length=1)

class ClaimResponse(BaseModel):
    id: str
    repo_id: str
    agent_type: str
    statement: str
    confidence: float
    status: str
    created_at: str
    evidence_count: int
    avg_relevance: float
    evidence_links: List[ClaimEvidenceLink]
    metadata: Dict[str, Any]

class EvidenceResponse(BaseModel):
    id: str
    repo_id: str
    raw_text: str
    source_path: str
    source_type: str
    line_start: Optional[int]
    line_end: Optional[int]
    confidence: float
    extracted_at: str
    url: Optional[str]
    excerpt: str
    linked_claim_ids: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any]

class ClaimEvidenceLinkResponse(BaseModel):
    id: str
    claim_id: str
    evidence_id: str
    relevance_score: float
    link_type: str
    created_at: str

class ValidationReportResponse(BaseModel):
    repo_id: str
    is_valid: bool
    total_claims: int
    claims_with_evidence: int
    coverage_score: float
    orphan_claim_ids: List[str]
    low_relevance_link_ids: List[str]
    errors: List[str]

class EvidenceGraphResponse(BaseModel):
    repo_id: str
    claims: List[ClaimResponse]
    evidence: List[EvidenceResponse]
    links: List[ClaimEvidenceLinkResponse]
    coverage_score: float
    generated_at: str

class BatchCreateResponse(BaseModel):
    created_claims: int
    created_evidence: int
    created_links: int
    errors: List[str]
    success: bool

class ErrorResponse(BaseModel):
    detail: str
    code: Optional[str] = None
```

### 4.3 Error Cases and Status Codes

| Endpoint | Error Condition | Status | Code | Message |
|----------|----------------|--------|------|---------|
| POST /claims | Zero evidence links | 400 | CLAIM_NO_EVIDENCE | Claim must have at least one evidence link |
| POST /claims | Avg relevance < 0.5 | 400 | CLAIM_LOW_RELEVANCE | Claim average relevance below minimum 0.5 |
| POST /claims | Duplicate claim ID | 409 | CLAIM_EXISTS | Claim with this ID already exists |
| POST /links | Claim not found | 404 | CLAIM_NOT_FOUND | Claim not found |
| POST /links | Evidence not found | 404 | EVIDENCE_NOT_FOUND | Evidence not found |
| POST /links | Link already exists | 409 | LINK_EXISTS | Link between this claim and evidence already exists |
| PATCH /claims/{id}/status | corroborated with < 2 supporting | 422 | STATUS_INVALID | Corroborated requires >= 2 supporting links |
| PATCH /claims/{id}/status | refuted with < 1 contradicting | 422 | STATUS_INVALID | Refuted requires >= 1 contradicting link |
| GET /claims/{id} | Claim not found | 404 | CLAIM_NOT_FOUND | Claim not found |
| GET /evidence/{id} | Evidence not found | 404 | EVIDENCE_NOT_FOUND | Evidence not found |
| POST /batch | Any item fails validation | 400 | BATCH_VALIDATION_FAILED | Batch rejected due to validation errors |

---

## 5. PBT Invariants

Property-based tests (using hypothesis) must guarantee the following invariants for every evidence graph state:

### 5.1 Invariant List

| ID | Invariant | Severity | Test Strategy |
|----|-----------|----------|---------------|
| PBT-01 | For every claim in the graph, evidence_count >= 1 | Critical | Generate random graphs, assert no orphan claims |
| PBT-02 | For every claim, avg_relevance >= 0.5 | Critical | Generate random claims + links, assert avg >= 0.5 |
| PBT-03 | For every evidence link, relevance_score in [0.5, 1.0] | Critical | Property test on ClaimEvidenceLink constructor |
| PBT-04 | For every claim with status="corroborated", supporting links >= 2 | Critical | Status transition fuzzing |
| PBT-05 | For every claim with status="refuted", contradicting links >= 1 | Critical | Status transition fuzzing |
| PBT-06 | coverage_score equals claims_with_evidence / total_claims | High | Compute coverage on random graphs, compare to manual calc |
| PBT-07 | All evidence.url values are valid HTTP(S) URLs or None | High | URL regex property test |
| PBT-08 | line_end >= line_start for all evidence with both set | High | Line range property test |
| PBT-09 | Deleting a link that orphans a claim auto-resets status to pending | High | State transition fuzzing |
| PBT-10 | Batch create is atomic: all created or none created | Critical | Inject invalid item mid-batch, assert rollback |
| PBT-11 | Evidence graph is acyclic when treated as claim-evidence bipartite | Medium | DFS cycle detection on random graphs |
| PBT-12 | Every evidence item has excerpt that is a substring of raw_text | Medium | Substring property test |

### 5.2 Example Hypothesis Test

```python
# backend/tests/test_evidence_graph_pbt.py
from hypothesis import given, strategies as st, settings
import pytest
from app.models.evidence_graph import Claim, ClaimEvidenceLink
from app.services.claim_validator import ClaimValidator

class TestEvidenceGraphInvariants:
    @given(
        st.builds(
            Claim,
            id=st.text(min_size=8, max_size=64),
            repo_id=st.just("owner/repo"),
            agent_type=st.sampled_from(
                ["forensic", "skeptic", "architect", "product"]
            ),
            statement=st.text(min_size=1, max_size=2000),
            confidence=st.floats(min_value=0.0, max_value=1.0),
            status=st.just("pending"),
        )
    )
    @settings(max_examples=200)
    def test_no_orphan_claims_after_validation(self, claim):
        if claim.evidence_count == 0:
            with pytest.raises(ValueError, match="no evidence links"):
                ClaimValidator.validate_new_claim(claim)

    @given(
        st.builds(
            ClaimEvidenceLink,
            id=st.text(min_size=8, max_size=64),
            claim_id=st.text(min_size=8, max_size=64),
            evidence_id=st.text(min_size=8, max_size=64),
            relevance_score=st.floats(min_value=0.0, max_value=1.0),
        )
    )
    def test_relevance_score_in_valid_range(self, link):
        if link.relevance_score < 0.5 or link.relevance_score > 1.0:
            assert False, "Invalid relevance score was allowed"
```

---

## 6. Implementation Checklist for Qwen

1. Models: Implement SQLAlchemy ORM models in app/models/orm.py with all constraints and indexes.
2. Validators: Implement ClaimValidator in app/services/claim_validator.py.
3. URL Builder: Implement EvidenceURLBuilder in app/services/url_builder.py.
4. Excerpt Extractor: Implement ExcerptExtractor in app/services/excerpt_extractor.py.
5. Router: Implement all 13 endpoints in app/routers/evidence_graph.py.
6. Pydantic Models: Implement request/response models in app/models/requests.py and app/models/evidence_graph.py.
7. Tests: Implement PBT tests in tests/test_evidence_graph_pbt.py using hypothesis.
8. Database Migration: Create Alembic migration for claims, evidence, and claim_evidence_links tables.

## 7. Implementation Checklist for OpenCode

1. Types: Implement all TypeScript interfaces in src/types/evidence.ts.
2. EvidenceTag: Implement EvidenceTag.tsx with all size variants, color mapping, and link type icons.
3. HoverCard: Implement EvidenceHoverCard.tsx with 300ms delay and specified content layout.
4. EvidenceDetailModal: Implement EvidenceDetailModal.tsx with raw_text display and linked claims.
5. ClaimCard: Implement ClaimCard.tsx with collapsed/expanded states and agent/status indicators.
6. EvidenceGraphView: Implement EvidenceGraphView.tsx using D3 or visx for force-directed layout.
7. API Client: Add evidence graph endpoints to src/api/client.ts.
8. Hooks: Implement useEvidenceGraph(repoId) hook for fetching and caching graph data.
