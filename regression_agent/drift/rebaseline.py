from __future__ import annotations

from regression_agent.drift.classifier import DriftFinding, RebaselineProposal
from regression_agent.evidence.fingerprints import stable_fingerprint


def create_rebaseline_proposal(finding: DriftFinding, source_trigger: str = "drift") -> RebaselineProposal:
    compatibility = "breaking" if finding.severity in {"high", "critical"} else "additive"
    data = {
        "source_trigger": source_trigger,
        "previous_baseline": finding.expected,
        "proposed_baseline": finding.observed,
        "compatibility": compatibility,
        "affected_services": finding.affected_services,
        "affected_journeys": finding.affected_journeys,
        "affected_tests": {"update": finding.affected_tests, "add": [], "deprecate": []},
        "required_approvers": [f"{service}-owner" for service in finding.affected_services] or ["service-owner"],
        "gate_recommendation": {
            "before_approval": "manual_review" if compatibility != "breaking" else "fail",
            "after_approval": "pass_if_new_tests_pass",
        },
    }
    data["id"] = stable_fingerprint(data, prefix="rebaseline")
    return RebaselineProposal(**data)
