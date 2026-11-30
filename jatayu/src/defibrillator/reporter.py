"""Proof-of-life report generation."""

from __future__ import annotations

from src.types import ExecutedTask, HealthSnapshot, ProofOfLife


class ProofReporter:
    """Assembles a verifiable proof-of-life record."""

    def build(
        self,
        repo_id: str,
        before: HealthSnapshot,
        after: HealthSnapshot,
        deltas: dict[str, str],
        tasks: list[ExecutedTask],
        remaining_risks: list[str],
        pr_link: str | None = None,
    ) -> ProofOfLife:
        """Create a ProofOfLife model from verification results.

        Args:
            repo_id: Repository identifier.
            before: Baseline health snapshot.
            after: Post-resurrection health snapshot.
            deltas: Human-readable metric deltas.
            tasks: Tasks executed during verification.
            remaining_risks: Risks left after resurrection.
            pr_link: Optional verified pull request URL.

        Returns:
            Complete ProofOfLife record.
        """
        status = getattr(after.build_status, "value", after.build_status)
        verified = bool(after.measured)
        passing = verified and status == "pass" and after.failed_tests == 0 and after.total_tests > 0
        before_status = getattr(before.build_status, "value", before.build_status)
        already_passing = (
            bool(before.measured)
            and before_status == "pass"
            and before.failed_tests == 0
            and before.total_tests > 0
        )
        if not verified or status == "unknown":
            summary = "No resurrection has been executed, so health is not measured."
            verdict = "NOT VERIFIED"
        elif passing and already_passing:
            # Nothing was restored: the build was green before any change. Saying "restored"
            # here would read as a red-to-green result that never happened.
            summary = (
                f"The build and {before.total_tests} tests already passed in the sandbox before any "
                "change. This measures health; it is not a resurrection."
            )
            verdict = "ALREADY PASSING"
        elif passing:
            summary = "The resurrection restored a pulse: the build passes and the test suite is green."
            verdict = "PULSE RESTORED"
        else:
            summary = "The resurrection did not fully restore a pulse; manual intervention is required."
            verdict = "PULSE NOT RESTORED"
        return ProofOfLife(
            id=f"pol-{repo_id}",
            repo_id=repo_id,
            executive_summary=summary,
            before=before,
            after=after,
            delta_summary=deltas,
            tasks_executed=tasks,
            resurrection_verdict=verdict,
            remaining_risks=remaining_risks,
            pr_link=pr_link,
        )
