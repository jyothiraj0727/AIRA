from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from regression_agent.evidence.fingerprints import stable_fingerprint


def build_report(
    *,
    trigger: str,
    repository: str,
    environment: str,
    blast_radius: dict[str, Any] | None = None,
    selected_tests: dict[str, Any] | None = None,
    results: dict[str, Any] | None = None,
    gate: dict[str, Any] | None = None,
    drift_findings: list[dict[str, Any]] | None = None,
    rebaseline: dict[str, Any] | None = None,
    behavior_change: dict[str, Any] | None = None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    blast_radius = blast_radius or {}
    selected_tests = selected_tests or {"tests": []}
    results = results or {"tests": []}
    results_by_id = {test.get("test_id"): test for test in results.get("tests", [])}
    selected_with_status = []
    for test in selected_tests.get("tests", []):
        result = results_by_id.get(test.get("test_id"), {})
        merged = {**test, "status": result.get("status", "selected")}
        for key in ["command", "generated", "generated_test_file", "generated_relative_test_file", "temp_module", "source_repo_written"]:
            if key in result:
                merged[key] = result[key]
        selected_with_status.append(merged)
    failed_tests = [test for test in results.get("tests", []) if test.get("status") == "failed"]
    impacted_resources = sorted(
        set(blast_radius.get("directly_impacted", {}).get("aws_resources", []))
        | set(blast_radius.get("downstream_impacted", {}).get("resources", []))
    )
    report = {
        "run_id": results.get("run_id") or selected_tests.get("run_id") or stable_fingerprint({"trigger": trigger}, prefix="run"),
        "trigger": trigger,
        "repository": repository,
        "branch": "",
        "commit_sha": "",
        "environment": environment,
        "changed_files": blast_radius.get("changed_files", []),
        "impacted_services": blast_radius.get("directly_impacted", {}).get("services", []),
        "impacted_events": blast_radius.get("directly_impacted", {}).get("events", []),
        "impacted_aws_resources": impacted_resources,
        "impacted_resources": impacted_resources,
        "impacted_external_boundaries": blast_radius.get("directly_impacted", {}).get("external_boundaries", []),
        "impacted_journeys": blast_radius.get("impacted_journeys", []),
        "blast_radius": blast_radius,
        "selected_tests": selected_with_status,
        "failed_tests": failed_tests,
        "drift_findings": drift_findings or [],
        "behavior_change": behavior_change or {},
        "rebaseline": rebaseline or {},
        "gate": gate or {},
        "evidence": evidence or {"new_relic_refs": [], "cloudwatch_refs": [], "source_refs": []},
    }
    return report


def write_json_report(report: dict[str, Any], out: str | Path = "regression-report.json") -> Path:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return path
