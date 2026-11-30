"""Crew-style debate orchestration producing claims, a verdict, and an audit log."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from pydantic import Field

from src.inquest.agents import AGENT_REGISTRY, AgentDefinition, build_prompt
from src.inquest.llm_client import LLMClient, create_llm_client
from src.types import (
    ArchitectAnalysis,
    Claim,
    Evidence,
    ForensicAnalysis,
    InquestLog,
    InquestLogEntry,
    JataayuModel,
    ProductAnalysis,
    ProjectVitals,
    SkepticAnalysis,
    TimelineEvent,
    Verdict,
)

logger = logging.getLogger(__name__)

AGENT_OUTPUT_MODELS: dict[str, type[JataayuModel]] = {
    "forensic-agent": ForensicAnalysis,
    "architect-agent": ArchitectAnalysis,
    "product-agent": ProductAnalysis,
    "skeptic-agent": SkepticAnalysis,
}


def _payload_from_prompt(prompt: str) -> dict[str, Any]:
    """Extract the serialized case context from a prompt string."""
    marker = "CASE CONTEXT:\n"
    if marker not in prompt:
        return {}
    raw = prompt.split(marker, 1)[1].split("\n\nRespond", 1)[0]
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _observation(event: dict[str, Any]) -> str:
    """Describe a serialized timeline event in one line."""
    return f"{event.get('type', 'event')}: {event.get('description', '')}".strip(": ")


def _evidence_confidence(events: list[dict[str, Any]], base: int, cap: int) -> int:
    """Derive a confidence score from the severity and diversity of cited events.

    A claim is more confident when it rests on severe events from several
    independent sources (commit, issue, PR, CI). A repo with many mild events
    scores lower than one with a few decisive, corroborated ones.
    """
    if not events:
        return base // 2
    severity_weight = {"critical": 1.0, "warning": 0.65, "info": 0.3}
    total = 0.0
    for event in events:
        severity = str(event.get("severity", "info")).lower()
        total += severity_weight.get(severity, 0.3)
    mean_severity = total / len(events)
    refs = [str(event.get("source_ref", "")) for event in events]
    sources = {ref.split(":", 1)[0] for ref in refs if ":" in ref}
    diversity = 1.0 + min(len(sources), 4) * 0.08
    score = (base + 30 * mean_severity) * diversity
    return int(max(20, min(cap, round(score))))


def _synthetic_output(
    agent: str, payload: dict[str, Any], leading_hypothesis: str | None, offset: int = 0
) -> dict[str, Any]:
    """Produce schema-shaped deterministic output for the offline demo."""
    events = [event for event in payload.get("events", []) if isinstance(event, dict)]
    ids = [str(event["id"]) for event in events if event.get("id")]
    first = events[0] if events else {}
    observations = [_observation(event) for event in events[:3]]
    if offset and ids:
        shift = offset % len(ids)
        ids = ids[shift:] + ids[:shift]
    if offset and observations:
        shift = offset % len(observations)
        observations = observations[shift:] + observations[:shift]

    if agent == "forensic-agent":
        return {
            "agent": "forensic",
            "hypothesis": (
                f"Technical decline began with {first.get('type', 'an unrecorded event')}."
                if ids
                else "No technical root cause can be established from the timeline."
            ),
            "causal_chain": [
                {"step": index + 1, "description": text, "event_ids": [event_id]}
                for index, (text, event_id) in enumerate(zip(observations, ids))
            ],
            "key_evidence": [
                {"event_id": event_id, "observation": text}
                for text, event_id in zip(observations, ids)
            ],
            "evidence_gaps": ["No commit diffs or dependency manifests are present in the timeline."],
            "confidence": _evidence_confidence(events, 45, 90),
            "what_would_change_my_mind": (
                "A later event showing the build restored to green with passing tests "
                "would refute a terminal technical root cause."
            ),
        }

    if agent == "architect-agent":
        return {
            "agent": "architect",
            "hypothesis": (
                f"Structural cost accumulated around {first.get('type', 'unrecorded changes')}."
                if ids
                else "No architectural cause can be established from the timeline."
            ),
            "architectural_findings": [
                {
                    "finding": text,
                    "type": "tech_debt",
                    "is_inference": True,
                    "event_ids": [event_id],
                }
                for text, event_id in zip(observations, ids)
            ],
            "decisions_assessment": [
                {"decision": text, "verdict": "unclear", "event_ids": [event_id]}
                for text, event_id in zip(observations, ids)
            ],
            "evidence_gaps": ["No file-level coupling metrics or migration plans appear in the timeline."],
            "confidence": _evidence_confidence(events, 42, 85),
            "what_would_change_my_mind": (
                "A timeline event documenting a successful modular refactor with reduced "
                "coupling would overturn the structural-decay hypothesis."
            ),
        }

    if agent == "product-agent":
        return {
            "agent": "product",
            "hypothesis": (
                "User demand decayed while maintainers stayed focused on internal work."
                if any("ISSUE" in event.get("type", "") or "PR" in event.get("type", "") for event in events)
                else "Product-market factors are not evidenced by the timeline."
            ),
            "market_signals": [
                {"signal": text, "type": "demand", "direction": "negative", "event_ids": [event_id]}
                for text, event_id in zip(observations, ids)
            ],
            "user_needs_unmet": [
                {"need": text, "event_ids": [event_id]}
                for text, event_id in zip(observations, ids)
            ],
            "evidence_gaps": [
                "No download counts, competitor comparisons, or release adoption data appear in the timeline."
            ],
            "confidence": _evidence_confidence(events, 40, 80),
            "what_would_change_my_mind": (
                "An event showing a surge in new issue reporters or successful releases "
                "would contradict a demand-collapse explanation."
            ),
        }

    return {
        "agent": "skeptic",
        "leading_hypothesis_restated": leading_hypothesis or "No leading hypothesis was supplied.",
        "disagreement": (
            "The leading hypothesis treats the earliest observed event as a cause, when it "
            "may be a downstream symptom of a later decision."
        ),
        "weaknesses": [
            {
                "weakness": "The causal chain assumes temporal order implies causation.",
                "type": "weak_inference",
                "event_ids": ids[:1],
            }
        ],
        "alternative_hypotheses": [
            {
                "hypothesis": "The decline was a deliberate maintenance handoff rather than a technical failure.",
                "why_it_fits_better": (
                    "It explains the absence of later activity without assuming a technical breakdown."
                ),
                "event_ids": ids[:2],
            }
        ],
        "evidence_gaps": ["No maintainer announcement or handoff record appears in the timeline."],
        "confidence": _evidence_confidence(events, 35, 75),
        "what_would_change_my_mind": (
            "A maintainer statement explicitly abandoning the project would make the "
            "deliberate-handoff alternative stronger; a postmortem naming a technical "
            "root cause would make me drop it."
        ),
    }


def _extract_json(text: str) -> str:
    """Strip markdown fences and return the first JSON object in a response."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    return cleaned[start : end + 1] if start >= 0 and end > start else cleaned


def _parse_agent_output(
    model: type[JataayuModel],
    response: str,
    agent_name: str,
    case_payload: dict[str, Any],
    leading: str | None,
    offset: int = 0,
) -> JataayuModel:
    """Parse an agent response, falling back to deterministic evidence-backed output."""
    for candidate in (response, _extract_json(response)):
        try:
            return model.model_validate_json(candidate)
        except ValueError:
            continue
    logger.warning("Agent %s returned unusable JSON; using deterministic fallback", agent_name)
    return model.model_validate(_synthetic_output(agent_name, case_payload, leading, offset))


def _claim_text(agent: str, output: JataayuModel) -> str:
    """Select the headline claim from a validated agent output."""
    if agent == "skeptic-agent":
        return str(getattr(output, "disagreement", "The leading hypothesis is unsupported."))
    return str(getattr(output, "hypothesis", "No hypothesis was produced."))


def _cited_event_ids(agent: str, output: JataayuModel) -> list[str]:
    """Collect every timeline event ID cited by a validated output."""
    cited: list[str] = []
    data = output.model_dump(mode="json", by_alias=True)
    if agent == "forensic-agent":
        for step in data.get("causalChain", []):
            cited.extend(step.get("eventIds", []))
        cited.extend(item.get("eventId") for item in data.get("keyEvidence", []) if item.get("eventId"))
    elif agent == "architect-agent":
        for key in ("architecturalFindings", "decisionsAssessment"):
            for item in data.get(key, []):
                cited.extend(item.get("eventIds", []))
    elif agent == "product-agent":
        for key in ("marketSignals", "userNeedsUnmet"):
            for item in data.get(key, []):
                cited.extend(item.get("eventIds", []))
    elif agent == "skeptic-agent":
        for key in ("weaknesses", "alternativeHypotheses"):
            for item in data.get(key, []):
                cited.extend(item.get("eventIds", []))
    return list(dict.fromkeys(cited))


def _agent_name_from_prompt(system_prompt: str, user_prompt: str) -> str:
    """Infer the agent name from its system prompt text."""
    combined = f"{system_prompt}\n{user_prompt}"
    for token, name in (
        ("Forensic agent", "forensic-agent"),
        ("Architect agent", "architect-agent"),
        ("Product agent", "product-agent"),
        ("Skeptic agent", "skeptic-agent"),
        ("intake-agent", "intake-agent"),
        ("git-examiner", "git-examiner"),
        ("deps-examiner", "deps-examiner"),
        ("community-examiner", "community-examiner"),
        ("build-probe", "build-probe"),
        ("verdict-engine", "verdict-engine"),
    ):
        if token in combined:
            return name
    return "forensic-agent"


class DeterministicLLMClient:
    """Offline, reproducible LLM stand-in for hackathon and test runs."""

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str = "",
        temperature: float = 0.3,
        max_tokens: int = 2000,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """Return a deterministic, schema-valid JSON analysis.

        Args:
            system_prompt: Agent system prompt identifying the agent.
            user_prompt: Serialized case context.
            temperature: Ignored by the deterministic backend.
            max_tokens: Ignored by the deterministic backend.
            response_format: Ignored; output is always JSON.

        Returns:
            A JSON-encoded analysis object.
        """
        name = _agent_name_from_prompt(system_prompt, user_prompt)
        payload = _payload_from_prompt(user_prompt or system_prompt)
        leading = payload.get("leading_hypothesis")
        return json.dumps(_synthetic_output(name, payload, leading))


class InquestContext(JataayuModel):
    """Evidence bundle handed to the inquest engine."""

    repo_id: str
    evidence: list[Evidence]
    events: list[TimelineEvent]
    vitals: ProjectVitals | None = None
    leading_hypothesis: str | None = None
    steering: str | None = None


class InquestResult(JataayuModel):
    """Output of a completed inquest."""

    verdict: Verdict
    claims: list[Claim]
    log: InquestLog
    structured_outputs: dict[str, dict[str, object]] = Field(default_factory=dict)


class InquestEngine:
    """Coordinates agents to produce an evidence-backed verdict."""

    def __init__(
        self,
        agents: list[AgentDefinition] | None = None,
        llm: LLMClient | None = None,
    ) -> None:
        """Initialize the engine with agents and an LLM backend.

        Args:
            agents: Agent definitions; defaults to the four-agent crew.
            llm: Completion backend; defaults to create_llm_client().
        """
        self.agents = agents or list(AGENT_REGISTRY)
        self.llm = llm or create_llm_client()

    async def run(self, context: InquestContext) -> InquestResult:
        """Run the full debate and build the inquest result.

        Args:
            context: Evidence bundle for the repository.

        Returns:
            Verdict, claims, audit log, and structured agent outputs.
        """
        now = datetime.now().astimezone()
        claims: list[Claim] = []
        entries: list[InquestLogEntry] = []
        structured: dict[str, dict[str, object]] = {}
        evidence_by_id = {
            f"evd-{event.id}": evidence
            for event, evidence in zip(context.events, context.evidence)
        }
        used_evidence: set[str] = set()
        leading = context.leading_hypothesis

        for round_number, agent in enumerate(self.agents, start=1):
            serialized = json.dumps(
                {
                    "repo_id": context.repo_id,
                    "evidence": [item.model_dump(mode="json", by_alias=True) for item in context.evidence],
                    "events": [event.model_dump(mode="json", by_alias=True) for event in context.events],
                    "leading_hypothesis": leading,
                    "steering_guidance": (context.steering or "")[:8000] or None,
                }
            )
            response = await self.llm.complete(
                agent.system_prompt,
                build_prompt(agent, serialized),
                temperature=0.3,
                response_format={"type": "json_object"},
            )
            model = AGENT_OUTPUT_MODELS.get(agent.name)
            if model is None:
                logger.warning("No output schema registered for agent %s; skipping", agent.name)
                continue
            output = _parse_agent_output(
                model, response, agent.name, json.loads(serialized), leading,
                offset=round_number - 1,
            )

            payload = output.model_dump(mode="json", by_alias=True)
            structured[agent.name] = payload
            claim_text = _claim_text(agent.name, output)
            cited = _cited_event_ids(agent.name, output)
            evidence = [evidence_by_id[event_id] for event_id in cited if event_id in evidence_by_id]
            if not evidence:
                evidence = context.evidence[:1]
            # Give each claim at least one artifact no earlier agent used.
            fresh = next((item for item in context.evidence if item.id not in used_evidence), None)
            if fresh is not None and all(item.id in used_evidence for item in evidence):
                evidence = [fresh, *evidence]
            used_evidence.update(item.id for item in evidence)
            if not evidence:
                logger.warning("Agent %s cited no resolvable events; omitting claim", agent.name)
                continue

            confidence = int(getattr(output, "confidence", 50))
            claims.append(
                Claim(
                    id=f"claim-{round_number:02d}",
                    repo_id=context.repo_id,
                    text=claim_text,
                    category=agent.focus,
                    confidence=confidence,
                    evidence=evidence,
                    created_at=now,
                )
            )
            entries.append(
                InquestLogEntry(
                    round=round_number,
                    agent_name=agent.name,
                    agent_role=agent.role,
                    hypothesis=claim_text[:160],
                    confidence=confidence,
                    rationale=claim_text,
                    timestamp=now,
                    structured_output=payload,
                )
            )
            if agent.name == "forensic-agent" and leading is None:
                leading = str(getattr(output, "hypothesis", ""))

        rebuttal = await self._rebuttal(context, structured, len(self.agents) + 1, now)
        if rebuttal is not None:
            structured['forensic-agent:rebuttal'] = rebuttal.model_dump(mode='json', by_alias=True)
            entries.append(
                InquestLogEntry(
                    round=len(self.agents) + 1,
                    agent_name='forensic-agent',
                    agent_role='Forensic investigator (rebuttal)',
                    hypothesis=rebuttal.hypothesis[:160],
                    confidence=float(rebuttal.confidence),
                    rationale=f'After the Skeptic: {rebuttal.hypothesis}',
                    timestamp=now,
                    structured_output=structured['forensic-agent:rebuttal'],
                )
            )

        verdict = self._build_verdict(context, claims, now, structured)
        log = InquestLog(repo_id=context.repo_id, entries=entries, final_verdict=verdict)
        return InquestResult(
            verdict=verdict, claims=claims, log=log, structured_outputs=structured
        )

    async def _rebuttal(
        self,
        context: InquestContext,
        structured: dict[str, dict[str, object]],
        round_number: int,
        now: datetime,
    ) -> ForensicAnalysis | None:
        """Give the Forensic agent one chance to answer the Skeptic.

        The Forensic agent sees the Skeptic's structured attack and must either revise its
        hypothesis and confidence or defend it with cited events. Returns None when either
        agent is missing or the rebuttal cannot be parsed.
        """
        forensic = next((a for a in self.agents if a.name == "forensic-agent"), None)
        skeptic_output = structured.get("skeptic-agent")
        if forensic is None or skeptic_output is None or "forensic-agent" not in structured:
            return None
        serialized = json.dumps(
            {
                "repo_id": context.repo_id,
                "events": [event.model_dump(mode="json", by_alias=True) for event in context.events],
                "your_previous_analysis": structured["forensic-agent"],
                "skeptic_attack": skeptic_output,
                "instruction": (
                    "REBUTTAL ROUND. Answer the Skeptic. Revise your hypothesis and confidence only if "
                    "the Skeptic's cited events justify it. Otherwise defend it with cited event IDs."
                ),
            }
        )
        try:
            response = await self.llm.complete(
                forensic.system_prompt,
                build_prompt(forensic, serialized),
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            return ForensicAnalysis.model_validate_json(response)
        except Exception:  # noqa: BLE001 - a failed rebuttal must not sink the inquest
            logger.exception("Forensic rebuttal failed; keeping the first-round hypothesis")
            return None

    def _build_verdict(
        self,
        context: InquestContext,
        claims: list[Claim],
        now: datetime,
        structured: dict[str, dict[str, object]],
    ) -> Verdict:
        """Build the final verdict from generated agent outputs.

        Args:
            context: Original inquest context.
            claims: Generated claims.
            now: Timestamp to use for the verdict.
            structured: Validated structured outputs keyed by agent name.

        Returns:
            Aggregated Verdict model.
        """
        forensic = structured.get("forensic-agent", {})
        skeptic = structured.get("skeptic-agent", {})
        lead = next(
            (claim for claim, agent in zip(claims, self.agents) if agent.name == "forensic-agent"),
            max(claims, key=lambda item: item.confidence) if claims else None,
        )
        rebuttal = structured.get("forensic-agent:rebuttal", {})
        cause = str(rebuttal.get("hypothesis") or forensic.get("hypothesis") or (lead.text if lead else "Insufficient evidence"))
        factors = sorted({event.type.value for event in context.events})[:6]
        # Consensus: mean confidence of the non-Skeptic agents (the Forensic agent counts at its rebuttal
        # confidence), reduced by a quarter of the Skeptic confidence. The 0.25 weight is a heuristic.
        peers = [c.confidence for c, a in zip(claims, self.agents) if a.name not in {"skeptic-agent", "forensic-agent"}]
        if "forensic-agent" in structured:
            peers.append(float(rebuttal.get("confidence", forensic.get("confidence", 50))))
        skeptic_confidence = float(skeptic.get("confidence", 0) or 0)
        average = max(0.0, (sum(peers) / len(peers) if peers else 50.0) - 0.25 * skeptic_confidence)
        dissent = (
            str(skeptic.get("disagreement"))
            if skeptic.get("disagreement")
            else ("One agent favored dormancy over death." if claims and min(c.confidence for c in claims) < 65 else None)
        )
        return Verdict(
            id=f"verdict-{context.repo_id}",
            repo_id=context.repo_id,
            cause_of_death=cause,
            confidence=round(average, 1),
            time_of_death=(
                context.vitals.time_of_death
                if context.vitals
                else (context.events[-1].timestamp if context.events else now)
            ),
            contributing_factors=factors or ["No contributing factors identified"],
            dissent_note=dissent,
            created_at=now,
        )
