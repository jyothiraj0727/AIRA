from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from regression_agent.compat import BaseModel, Field


class GateResult(BaseModel):
    status: str
    reasons: list[str] = Field(default_factory=list)
    blocking_failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def evaluate_gate(results: dict[str, Any], trigger: str = "pr", blast_radius: dict[str, Any] | None = None, drift_findings: list[dict[str, Any]] | None = None, behavior_change: dict[str, Any] | None = None) -> GateResult:
    reasons: list[str] = []
    blocking: list[str] = []
    warnings: list[str] = []
    tests = results.get("tests", [])
    blast_radius = blast_radius or {}
    drift_findings = drift_findings or []

    for test in tests:
        if test.get("required", True) and test.get("status") == "failed":
            blocking.append(test.get("test_id", "unknown"))
            reasons.append("required_test_failed")
        if test.get("required", True) and test.get("status") in {"not_runnable", "generated_proposal"}:
            if blast_radius.get("risk") in {"high", "critical"}:
                reasons.append("high-risk missing test")
            else:
                test_id = test.get("test_id", "unknown")
                if test_id.startswith("MissingRouteTest_"):
                    # Extract route from the reason field instead of test_id
                    reason = test.get("reason", "")
                    warnings.append(f"⚠ {reason}")
                else:
                    warnings.append(f"non-critical missing test: {test_id}")

    if blast_radius.get("gate_action") == "required_broader_suite":
        blocking.append("high_risk_blast_radius_incomplete")
        reasons.append("high-risk blast radius incomplete")
    if blast_radius.get("confidence", 1.0) < 0.5 and blast_radius.get("risk") in {"high", "critical"}:
        reasons.append("low confidence impact for critical change")
    for finding in drift_findings:
        if finding.get("action", {}).get("block_gate"):
            blocking.append(finding.get("id", "drift"))
            reasons.append("sensitive or blocking drift detected")
        elif finding.get("action", {}).get("manual_review_required"):
            reasons.append(f"drift requires review: {finding.get('id', 'drift')}")
            warnings.append(f"⚠ Structural drift detected: {finding.get('id', 'drift')}")
        elif finding.get("severity") in {"high", "critical"}:
            warnings.append(f"high drift requires review: {finding.get('id')}")
    if behavior_change and behavior_change.get("requested_rebaseline"):
        reasons.append("behavior change declared; rebaseline approval still required")

    if blocking:
        status = "fail"
    elif any("high-risk" in reason or "low confidence" in reason or "behavior change" in reason or "drift requires review" in reason for reason in reasons):
        status = "manual_review_required"
    elif warnings:
        status = "warning"
    else:
        status = "pass"
        reasons.append("all selected required checks passed or were dry-run only")
    return GateResult(status=status, reasons=sorted(set(reasons)), blocking_failures=blocking, warnings=warnings)


def write_gate(result: GateResult, out: str | Path = "gate-result.json") -> None:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.model_dump(exclude_none=True), indent=2, sort_keys=True) + "\n", encoding="utf-8")
