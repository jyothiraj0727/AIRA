from __future__ import annotations

from typing import Any

from regression_agent.compat import BaseModel, Field
from regression_agent.evidence.fingerprints import stable_fingerprint


class DriftAction(BaseModel):
    refresh_state: bool = False
    create_rebaseline_proposal: bool = False
    manual_review_required: bool = False
    block_gate: bool = False


class DriftFinding(BaseModel):
    id: str
    type: str
    severity: str
    confidence: float
    expected: dict[str, Any] = Field(default_factory=dict)
    observed: dict[str, Any] = Field(default_factory=dict)
    affected_services: list[str] = Field(default_factory=list)
    affected_journeys: list[str] = Field(default_factory=list)
    affected_tests: list[str] = Field(default_factory=list)
    action: DriftAction = Field(default_factory=DriftAction)


class RebaselineProposal(BaseModel):
    id: str
    source_trigger: str
    previous_baseline: dict[str, Any] = Field(default_factory=dict)
    proposed_baseline: dict[str, Any] = Field(default_factory=dict)
    compatibility: str = "unknown"
    affected_services: list[str] = Field(default_factory=list)
    affected_journeys: list[str] = Field(default_factory=list)
    affected_tests: dict[str, list[str]] = Field(default_factory=dict)
    required_approvers: list[str] = Field(default_factory=list)
    gate_recommendation: dict[str, str] = Field(default_factory=dict)


def classify_payload_shape_drift(expected: dict[str, Any], observed: dict[str, Any], context: dict[str, Any] | None = None) -> DriftFinding | None:
    context = context or {}
    expected_fields = set(expected.get("fields", expected.keys()))
    observed_fields = set(observed.get("fields", observed.keys()))
    if expected_fields == observed_fields:
        return None

    missing = sorted(expected_fields - observed_fields)
    added = sorted(observed_fields - expected_fields)
    finding_data = {
        "type": context.get("type", "kafka_payload_shape_drift"),
        "severity": "high" if missing else "warning",
        "confidence": 0.88 if missing and added else 0.75,
        "expected": {"fields": sorted(expected_fields), "missing_in_observed": missing},
        "observed": {"fields": sorted(observed_fields), "added_in_observed": added},
        "affected_services": context.get("affected_services", []),
        "affected_journeys": context.get("affected_journeys", []),
        "affected_tests": context.get("affected_tests", []),
        "action": DriftAction(
            refresh_state=True,
            create_rebaseline_proposal=bool(missing or added),
            manual_review_required=True,
            block_gate=context.get("sensitive", False),
        ),
    }
    finding_data["id"] = stable_fingerprint(finding_data, prefix="drift")
    return DriftFinding(**finding_data)


def classify_drift(expected: dict[str, Any], observed: dict[str, Any], drift_type: str = "kafka_payload_shape_drift", context: dict[str, Any] | None = None) -> DriftFinding | None:
    context = {**(context or {}), "type": drift_type}
    if drift_type.endswith("payload_shape_drift"):
        return classify_payload_shape_drift(expected, observed, context)
    if expected != observed:
        finding_data = {
            "type": drift_type,
            "severity": "warning",
            "confidence": 0.7,
            "expected": expected,
            "observed": observed,
            "affected_services": context.get("affected_services", []),
            "affected_journeys": context.get("affected_journeys", []),
            "affected_tests": context.get("affected_tests", []),
            "action": DriftAction(refresh_state=True, create_rebaseline_proposal=True, manual_review_required=True),
        }
        finding_data["id"] = stable_fingerprint(finding_data, prefix="drift")
        return DriftFinding(**finding_data)
    return None
