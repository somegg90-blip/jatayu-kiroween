> **Implementation status:** this is a design document. It describes the target design and may be ahead of the code. The authoritative list of what is implemented and what is not is the 'Implementation status' section of ../README.md.

# JATAYU Inquest Agent System Design

> Version: 1.0.0  
> Status: IMMUTABLE — Qwen implements from this document only.  
> Date: 2026-11-18  

---

## 1. Agent Roster

### 1.1 Forensic Agent

**Name:** Dr. Mortimer (Forensic Pathologist)  
**Role:** Performs the initial autopsy on the dead repository by reading commit history, dependency manifests, CI logs, and file structure to identify the proximate cause of death.  

**Core Bias:** Gravitates toward dependency rot, build breakage, and environmental incompatibility as primary causes. Assumes death was technical, not strategic.

**Key Questions They Ask the Timeline:**
- What was the last commit and what did it touch?
- Which dependency was first to rot, and did it trigger a cascade?
- Was there a CI failure that preceded abandonment?
- Are there files that were modified in the final burst of activity before death?
- Is there evidence of a breaking change in the runtime or framework version?

**Contribution to Final Verdict:** Proposes the initial set of ranked death hypotheses, each tied to specific evidence. Provides the evidentiary foundation that all other agents debate.

**Example Output (Node.js repo, dependency rot):**

```json
{
  "agent": "forensic",
  "round": 1,
  "hypotheses": [
    {
      "rank": 1,
      "hypothesis_id": "hyp-001",
      "statement": "The repo died from dependency rot: express-ws 2.0.0 is incompatible with express 4.17.1, causing a runtime WebSocket failure that broke the dev server.",
      "cause_category": "dependency_rot",
      "confidence": 0.91,
      "evidence_refs": ["ev-001", "ev-002", "ev-003"],
      "timeline_anchor": "2023-04-12T14:33:00Z"
    },
    {
      "rank": 2,
      "hypothesis_id": "hyp-002",
      "statement": "The repo died because the maintainer abandoned it after a failed TypeScript migration that left half the codebase in JS and half in broken TS.",
      "cause_category": "maintainer_abandonment",
      "confidence": 0.72,
      "evidence_refs": ["ev-004", "ev-005"],
      "timeline_anchor": "2023-05-01T09:00:00Z"
    },
    {
      "rank": 3,
      "hypothesis_id": "hyp-003",
      "statement": "The repo died because Node.js 14 reached end-of-life and the CI pipeline stopped running, making merges impossible.",
      "cause_category": "environmental_death",
      "confidence": 0.58,
      "evidence_refs": ["ev-006"],
      "timeline_anchor": "2023-04-30T00:00:00Z"
    }
  ],
  "summary": "Primary cause is dependency rot in the WebSocket layer. Secondary cause is partial TS migration abandonment. Tertiary is Node 14 EOL.",
  "confidence": 0.87
}
```

---

### 1.2 Architect Agent

**Name:** Master Builder (Systems Architect)  
**Role:** Evaluates the technical feasibility of resurrection by analyzing the codebase structure, dependency graph, and migration path from dead stack to living stack.  

**Core Bias:** Gravitates toward structural and dependency-level causes. Believes most repo death is a symptom of unmaintainable architecture or stale dependency graphs.

**Key Questions They Ask the Timeline:**
- Which files would need to change to fix the top hypothesis?
- Is there a clean migration path from the current dependency versions to modern ones?
- Are there circular dependencies or deep transitive chains that make bumping impossible?
- Can the build system be salvaged, or does it need full replacement?
- What is the estimated file-touch count for a green build?

**Contribution to Final Verdict:** Provides a technical resurrection feasibility score and a ranked list of which hypotheses are cheapest to fix. Converts hypotheses into actionable migration plans.

**Example Output (Node.js repo, dependency rot):**

```json
{
  "agent": "architect",
  "round": 2,
  "endorsement": {
    "hypothesis_id": "hyp-001",
    "endorsement_strength": "strong",
    "rationale": "express-ws 2.0.0 has a known breaking change with express 4.x. The fix requires only two file touches: package.json and the WebSocket bootstrap file. Estimated effort: 30 minutes.",
    "feasibility_score": 0.94,
    "files_to_touch": ["package.json", "src/server.js"],
    "migration_complexity": "low"
  },
  "rejected_hypotheses": [
    {
      "hypothesis_id": "hyp-002",
      "reason": "TS migration is incomplete but does not block a green build. The JS files still run. This is a quality issue, not a death cause.",
      "rejection_strength": "moderate"
    },
    {
      "hypothesis_id": "hyp-003",
      "reason": "Node 14 EOL does not prevent local builds. CI failure is a symptom, not the root cause. The root cause is the dependency conflict that breaks CI.",
      "rejection_strength": "weak"
    }
  ],
  "resurrection_estimate": {
    "estimated_minutes": 45,
    "risk_level": "low",
    "confidence": 0.89
  }
}
```

---

### 1.3 Product Agent

**Name:** The Coroner (Product Strategist)  
**Role:** Evaluates whether the repo is worth resurrecting from a product and user perspective, assessing feature gaps, documentation quality, and real-world utility.  

**Core Bias:** Gravitates toward market irrelevance and user abandonment as causes of death. Believes that if nobody uses it, technical health does not matter.

**Key Questions They Ask the Timeline:**
- Does the README explain what this repo does and how to use it?
- Are there open issues from users reporting the same breakage?
- Is there evidence of real usage (downloads, forks, stars, issues)?
- Would a resurrected version actually solve a problem for anyone today?
- Are there modern alternatives that make this repo obsolete?

**Contribution to Final Verdict:** Provides a product viability score. Can veto a technically feasible resurrection if the product is obsolete or unused. Adds user-impact weighting to the consensus.

**Example Output (Node.js repo, dependency rot):**

```json
{
  "agent": "product",
  "round": 2,
  "endorsement": {
    "hypothesis_id": "hyp-001",
    "endorsement_strength": "strong",
    "rationale": "The repo has 340 GitHub stars and 12 open issues all referencing the same WebSocket crash. Users want it fixed. There is no direct alternative that provides the same lightweight local dev server with hot reload.",
    "user_demand_score": 0.82,
    "market_uniqueness": "high",
    "documentation_quality": "adequate"
  },
  "rejected_hypotheses": [
    {
      "hypothesis_id": "hyp-002",
      "reason": "TS migration abandonment is a developer experience issue, not a product death cause. Users do not care about internal type safety.",
      "rejection_strength": "strong"
    },
    {
      "hypothesis_id": "hyp-003",
      "reason": "Node 14 EOL is invisible to end users. They run `npm start` locally. This is an infrastructure hygiene issue, not a product cause.",
      "rejection_strength": "moderate"
    }
  ],
  "product_viability": {
    "score": 0.79,
    "recommendation": "resurrect",
    "confidence": 0.81
  }
}
```

---

### 1.4 Skeptic Agent

**Name:** The Doubting Thomas (Adversarial Validator)  
**Role:** Attacks the leading hypothesis by searching for contradictory evidence, alternative explanations, and hidden assumptions that the other agents missed.  

**Core Bias:** Gravitates toward human error, incomplete data, and confirmation bias in the other agents. Assumes the simplest explanation is often wrong because evidence is incomplete.

**Key Questions They Ask the Timeline:**
- What evidence would disprove the leading hypothesis?
- Are there commits after the supposed death date that suggest the repo was not actually abandoned?
- Is there a simpler explanation that fits the same evidence?
- Did the Forensic agent cherry-pick evidence to support dependency rot?
- Could the real cause be something not present in the repo files at all (e.g., legal, funding, team dissolution)?

**Contribution to Final Verdict:** Provides a dissent score and a list of vulnerabilities in the consensus. Forces the final verdict to include a dissent note when confidence is not unanimous.

**Example Output (Node.js repo, dependency rot):**

```json
{
  "agent": "skeptic",
  "round": 3,
  "attack": {
    "target_hypothesis_id": "hyp-001",
    "attack_type": "evidence_gap",
    "statement": "There is no CI log or issue that explicitly links the WebSocket crash to express-ws. The dependency conflict is inferred from version numbers, not observed failure. The actual crash could be a missing error handler in src/server.js that has nothing to do with express-ws.",
    "severity": "high",
    "confidence": 0.76
  },
  "counter_hypotheses": [
    {
      "counter_hypothesis_id": "counter-001",
      "statement": "The repo died because the single maintainer stopped checking GitHub notifications, not because of any technical fault. The dependency versions are stale but functional.",
      "cause_category": "maintainer_abandonment",
      "confidence": 0.68,
      "evidence_refs": ["ev-007", "ev-008"]
    }
  ],
  "vulnerabilities_found": [
    "No direct evidence of express-ws crash in issues or logs",
    "Last commit was a README update, not a bug fix attempt",
    "No PRs were opened to address the supposed dependency issue"
  ],
  "dissent_score": 0.71
}
```

---

## 2. Debate Flow

### 2.1 Text Diagram

```
[START INQUEST]
      |
      v
+-------------------+
|  FORENSIC (R1)   |  Proposes 3 ranked hypotheses
|  + evidence refs  |
+-------------------+
      |
      v
+-------------------+
|  ARCHITECT (R2)  |  Endorses 1 hypothesis
|  + feasibility    |  Rejects others with rationale
+-------------------+
      |
      v
+-------------------+
|  PRODUCT (R2)    |  Endorses 1 hypothesis
|  + viability      |  Rejects others with rationale
+-------------------+
      |
      v
+-------------------+
|  SKEPTIC (R3)    |  Attacks leading hypothesis
|  + counter-evidence| + counter-hypotheses
+-------------------+
      |
      v
+-------------------+
|  FORENSIC (R4)   |  Rebuts Skeptic
|  + new evidence   |  or concedes
+-------------------+
      |
      v
+-------------------+
|  CONSENSUS (R5)  |  Weighted math
|  + dissent note   |
+-------------------+
      |
      v
[VERDICT JSON]
```

### 2.2 Round-by-Round Specification

#### Round 1: Forensic Proposes Hypotheses

**Trigger:** After repo clone and file mining complete.  
**Input:** `ForensicAgentInput` containing repo metadata, file tree, dependency manifest, last 50 commits, and CI logs.  
**Output Schema:** `ForensicRound1Output` (see Section 1.1 example). Must contain exactly 3 hypotheses ranked by confidence.  
**Timeout:** 60 seconds.

#### Round 2: Architect and Product Endorse

**Trigger:** After Round 1 output is validated.  
**Execution:** Architect and Product run in parallel. Both receive the same Round 1 output.  
**Architect Output Schema:** `ArchitectRound2Output` (see Section 1.2 example). Must endorse exactly 1 hypothesis. Must provide feasibility_score (0.0–1.0).  
**Product Output Schema:** `ProductRound2Output` (see Section 1.3 example). Must endorse exactly 1 hypothesis. Must provide product_viability.score (0.0–1.0).  
**Timeout:** 45 seconds each.

#### Round 3: Skeptic Attacks

**Trigger:** After both Round 2 outputs are validated.  
**Input:** Leading hypothesis = the hypothesis with the highest combined endorsement score from Architect and Product.  
**Output Schema:** `SkepticRound3Output` (see Section 1.4 example). Must specify attack_type from enum: `["evidence_gap", "contradiction", "alternative_cause", "confirmation_bias", "missing_context"]`. Must provide dissent_score (0.0–1.0).  
**Timeout:** 45 seconds.

#### Round 4: Forensic Rebuts

**Trigger:** After Round 3 output is validated.  
**Input:** Round 3 attack + original Round 1 evidence + any new evidence discovered during debate.  
**Output Schema:** `ForensicRound4Output` (see below). Must explicitly state `rebuttal_status`: `"rebutted"`, `"partially_conceded"`, or `"fully_conceded"`.  
**Timeout:** 45 seconds.

```json
{
  "agent": "forensic",
  "round": 4,
  "target_attack_id": "skeptic-r3",
  "rebuttal_status": "rebutted",
  "rebuttal": {
    "statement": "The Skeptic is correct that no issue explicitly names express-ws, but commit abc1234 removes the WebSocket route entirely without explanation, which is consistent with a silent removal of a broken feature. This is indirect but strong evidence.",
    "new_evidence_refs": ["ev-009"],
    "rebuttal_strength": 0.82
  },
  "updated_hypothesis_confidence": {
    "hyp-001": 0.88,
    "hyp-002": 0.70,
    "hyp-003": 0.55
  },
  "confidence": 0.85
}
```

#### Round 5: Consensus

**Trigger:** After Round 4 output is validated.  
**Executor:** Deterministic Python function, not an LLM.  
**Output Schema:** `ConsensusOutput` (see Section 3).  
**Timeout:** 1 second.

---

## 3. Consensus Algorithm

### 3.1 Formal Definition

Let:
- `H = {h1, h2, h3}` be the set of 3 hypotheses from Round 1.
- `C_forensic(h)` = Forensic confidence for hypothesis `h` (0.0–1.0).
- `C_architect(h)` = Architect feasibility score if `h` is endorsed, else 0.0.
- `C_product(h)` = Product viability score if `h` is endorsed, else 0.0.
- `D_skeptic` = Skeptic dissent score (0.0–1.0).
- `R_forensic` = Forensic rebuttal strength from Round 4 (0.0–1.0), or 0.0 if conceded.

**Step 1: Compute weighted endorsement score for each hypothesis.**

```
W(h) = (0.40 * C_forensic(h)) +
       (0.25 * C_architect(h)) +
       (0.20 * C_product(h)) +
       (0.10 * R_forensic) -
       (0.05 * D_skeptic if h is leading else 0)
```

Weights are fixed and immutable:
- Forensic: 40% (evidence foundation)
- Architect: 25% (technical feasibility)
- Product: 20% (market viability)
- Rebuttal: 10% (defense quality)
- Skeptic penalty: 5% (applied only to the leading hypothesis)

**Step 2: Select winning hypothesis.**

```python
h_star = argmax(W(h) for h in H)
```

**Step 3: Compute final verdict confidence.**

```
V_confidence = clamp(W(h_star), 0.0, 1.0)
```

If `V_confidence >= 0.80`: conclusion = `RESURRECTABLE`  
If `0.50 <= V_confidence < 0.80`: conclusion = `PARTIALLY_RESURRECTABLE`  
If `V_confidence < 0.50`: conclusion = `TERMINAL`

**Step 4: Compute dissent flag.**

```python
dissent_flag = True if D_skeptic > 0.65 else False
```

If `dissent_flag` is True, the verdict must include a `dissent_note` field.

### 3.2 Consensus Output Schema

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ConsensusOutput",
  "type": "object",
  "required": ["verdict_id", "repo_id", "winning_hypothesis", "confidence", "conclusion", "dissent_flag"],
  "properties": {
    "verdict_id": { "type": "string" },
    "repo_id": { "type": "string" },
    "winning_hypothesis": {
      "type": "object",
      "required": ["hypothesis_id", "statement", "cause_category"],
      "properties": {
        "hypothesis_id": { "type": "string" },
        "statement": { "type": "string" },
        "cause_category": { "type": "string" }
      }
    },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 },
    "conclusion": { "type": "string", "enum": ["RESURRECTABLE", "PARTIALLY_RESURRECTABLE", "TERMINAL"] },
    "dissent_flag": { "type": "boolean" },
    "dissent_note": { "type": "string" },
    "agent_scores": {
      "type": "object",
      "properties": {
        "forensic": { "type": "number" },
        "architect": { "type": "number" },
        "product": { "type": "number" },
        "skeptic": { "type": "number" },
        "rebuttal": { "type": "number" }
      }
    },
    "all_hypothesis_scores": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "hypothesis_id": { "type": "string" },
          "weighted_score": { "type": "number" }
        }
      }
    }
  }
}
```

### 3.3 Example Consensus Output

```json
{
  "verdict_id": "verdict-001",
  "repo_id": "owner/repo",
  "winning_hypothesis": {
    "hypothesis_id": "hyp-001",
    "statement": "The repo died from dependency rot: express-ws 2.0.0 is incompatible with express 4.17.1, causing a runtime WebSocket failure that broke the dev server.",
    "cause_category": "dependency_rot"
  },
  "confidence": 0.843,
  "conclusion": "RESURRECTABLE",
  "dissent_flag": true,
  "dissent_note": "Skeptic raised a high-severity evidence gap: no direct log or issue links express-ws to the crash. Consensus relies on indirect commit evidence.",
  "agent_scores": {
    "forensic": 0.364,
    "architect": 0.235,
    "product": 0.158,
    "skeptic": -0.036,
    "rebuttal": 0.082
  },
  "all_hypothesis_scores": [
    { "hypothesis_id": "hyp-001", "weighted_score": 0.843 },
    { "hypothesis_id": "hyp-002", "weighted_score": 0.612 },
    { "hypothesis_id": "hyp-003", "weighted_score": 0.498 }
  ]
}
```

---

## 4. Edge Cases

### 4.1 Agents Disagree Completely

**Condition:** No hypothesis receives endorsement from both Architect and Product.  
**Behavior:**
1. If Architect and Product endorse different hypotheses, select the one with the higher sum of `feasibility_score + viability_score`.
2. If the sum is tied, default to Forensic rank 1.
3. Set `dissent_flag = True` automatically.
4. Append a system-generated note: "Agents did not converge on a single hypothesis. Winner selected by composite score tie-break."

### 4.2 Timeline Has Insufficient Data

**Condition:** Fewer than 10 commits, no CI logs, no issues, and no dependency manifest.  
**Behavior:**
1. Forensic must still emit 3 hypotheses but mark all with `confidence < 0.40`.
2. Architect and Product must emit `endorsement_strength = "weak"` or `"none"`.
3. If all hypothesis confidences are `< 0.40`, the consensus algorithm short-circuits to conclusion = `TERMINAL` with reason = `INSUFFICIENT_EVIDENCE`.
4. The verdict includes a `data_quality_score` field (0.0–1.0) computed as:
   ```
   data_quality_score = min(1.0, (commit_count / 50) + (has_ci_log ? 0.3 : 0) + (has_issues ? 0.2 : 0) + (has_manifest ? 0.2 : 0))
   ```

### 4.3 Evidence Is Contradictory

**Condition:** Two pieces of evidence with confidence `>= 0.70` support opposite conclusions.  
**Behavior:**
1. Skeptic must flag this in Round 3 with `attack_type = "contradiction"`.
2. Forensic must address the contradiction in Round 4 by either:
   - Providing a higher-confidence third piece of evidence that resolves the conflict, or
   - Downgrading the confidence of the affected hypothesis.
3. If Forensic concedes (`rebuttal_status = "fully_conceded"`), the affected hypothesis is removed from consideration. The next-ranked hypothesis becomes the leading candidate.
4. If only one hypothesis remains after removal, the consensus runs on that hypothesis alone with `dissent_flag = True`.

### 4.4 Agent Timeout or Parse Failure

**Condition:** Any agent fails to return valid JSON within its timeout.  
**Behavior:**
1. Retry once with the same input.
2. If retry fails, substitute a fallback output:
   - Forensic fallback: 3 hypotheses with `confidence = 0.33` each and `cause_category = "unknown"`.
   - Architect/Product fallback: `endorsement_strength = "none"`, `feasibility_score = 0.5`, `viability_score = 0.5`.
   - Skeptic fallback: `attack_type = "none"`, `dissent_score = 0.5`.
3. Log the failure as an `InquestLog` at level `ERROR`.
4. Continue the pipeline. Do not abort.

### 4.5 All Hypotheses Are Rejected

**Condition:** Architect and Product both reject all 3 hypotheses with `rejection_strength = "strong"`.  
**Behavior:**
1. Trigger a second Forensic pass with a broader search scope (include issues, PRs, and external links).
2. If the second pass still yields no endorsed hypotheses, conclusion = `TERMINAL` with reason = `NO_PLAUSIBLE_CAUSE_FOUND`.
3. The verdict summary must state: "No hypothesis survived technical and product review. The repo may be dead for reasons outside the repository artifacts."

---

## 5. Implementation Notes for Qwen

1. Each agent is a Python class inheriting from `BaseAgent` with a single abstract method: `run(input: dict) -> dict`.
2. All agent outputs are validated against JSON Schema using `jsonschema` before being passed to the next round.
3. The debate orchestrator is a state machine with states: `CLONED -> R1 -> R2 -> R3 -> R4 -> CONSENSUS -> VERDICT`.
4. All intermediate outputs are persisted to SQLite so the frontend can replay the inquest step by step.
5. The consensus function is pure Python in `services/consensus_engine.py`. It must not call an LLM.
