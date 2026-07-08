from __future__ import annotations

from pathlib import Path
from typing import Any


def render_markdown(report: dict[str, Any]) -> str:
    gate = report.get("gate", {})
    status = str(gate.get("status", "unknown")).upper()
    lines = [
        "## Regression Result",
        "",
        f"Status: {status}",
        "",
        "### Changed files",
        "",
    ]
    changed = report.get("changed_files", [])
    lines.extend([f"- `{path}`" for path in changed] or ["- None recorded"])
    lines.extend(
        [
            "",
            "### Blast radius",
            "",
            f"- Services: {', '.join(report.get('impacted_services', [])) or 'none'}",
            f"- Events: {', '.join(report.get('impacted_events', [])) or 'none'}",
            f"- Resources: {', '.join(report.get('impacted_resources', report.get('impacted_aws_resources', []))) or 'none'}",
            f"- Journeys: {', '.join(report.get('impacted_journeys', [])) or 'none'}",
            f"- Risk: {report.get('blast_radius', {}).get('risk', 'unknown')}",
            "",
            "### Selected tests",
            "",
            "| Test | Reason | Result |",
            "|---|---|---|",
        ]
    )
    results_by_id = {test.get("test_id"): test.get("status", "selected") for test in report.get("selected_tests", [])}
    if report.get("selected_tests"):
        for test in report["selected_tests"]:
            lines.append(f"| `{test.get('test_id')}` | {test.get('reason', '')} | {results_by_id.get(test.get('test_id'), 'selected')} |")
    else:
        lines.append("| None | No tests selected | n/a |")
    # Render uncovered route warnings as a developer-friendly table
    warnings = gate.get("warnings", [])
    uncovered_routes: list[tuple[str, str, str]] = []
    other_warnings: list[str] = []
    for warning in warnings:
        if "No test covers" in warning:
            # Parse: "⚠ No test covers ROUTE (SERVICE). Add a test..."
            try:
                # Extract route and service from format: "⚠ No test covers POST /path (service-name). ..."
                inner = warning.lstrip("⚠").strip()
                # inner: "No test covers POST /path (service-name). Add a test..."
                after_covers = inner.split("No test covers ", 1)[1]
                route_and_rest = after_covers.split("(", 1)
                route = route_and_rest[0].strip()
                service = route_and_rest[1].split(")", 1)[0].strip()
                uncovered_routes.append((route, service, "Add a Spring MockMvc test exercising this endpoint"))
            except (IndexError, ValueError):
                other_warnings.append(warning)
        else:
            other_warnings.append(warning)

    if uncovered_routes:
        lines.extend(
            [
                "",
                "### ⚠️ Uncovered Routes",
                "",
                "| Route | Service | Suggestion |",
                "|-------|---------|-----------|",
            ]
        )
        for route, service, suggestion in uncovered_routes:
            lines.append(f"| {route} | {service} | {suggestion} |")
        lines.append("")

    if other_warnings:
        lines.extend(["", "### Warnings", ""])
        for warning in other_warnings:
            lines.append(f"- {warning}")
        lines.append("")

    # Render drift findings with full details
    drift_findings = report.get("drift_findings", [])
    if drift_findings:
        lines.extend(["", "### 🔍 Drift Findings (Structural Changes Detected)", ""])
        for finding in drift_findings:
            finding_type = finding.get("type", "unknown")
            severity = finding.get("severity", "unknown").upper()
            observed = finding.get("observed", {})
            services = ", ".join(finding.get("affected_services", []))
            action = finding.get("action", {})
            blocks = "🚫 BLOCKS GATE" if action.get("block_gate") else "⚠️ Requires review"

            lines.append(f"**{severity}: {finding_type}**")
            lines.append(f"- Services: {services}")
            lines.append(f"- Expected: {finding.get('expected', {})}")
            lines.append(f"- Observed: {observed}")
            lines.append(f"- Status: {blocks}")
            lines.append("")

    lines.extend(
        [
            "",
            "### Gate decision",
            "",
        ]
    )

    # List blocking failures explicitly
    blocking = gate.get("blocking_failures", [])
    if blocking:
        lines.append("**❌ Blocking failures:**")
        lines.append("")
        for test_id in blocking:
            # Find the reason this test was selected
            reason = ""
            for test in report.get("selected_tests", []):
                if test.get("test_id") == test_id:
                    reason = test.get("reason", "")
                    break
            lines.append(f"- `{test_id}` — {reason}")
        lines.append("")

    # Explain what's missing
    reasons = gate.get("reasons", [])
    if "high-risk missing test" in reasons:
        lines.append("**⚠️ High-risk change with missing test coverage:**")
        lines.append("")
        lines.append("Your change affects a high-risk area but no runnable test exists to verify it.")
        lines.append("Add tests covering the new logic before merging.")
        lines.append("")

    if reasons:
        lines.append("**Reasons:** " + ", ".join(reasons))
    else:
        lines.append("No blocking gate reasons.")

    lines.extend(
        [
            "",
            "### Required action",
            "",
            "Manual review required." if gate.get("status") == "manual_review_required" else ("Fix blocking failures listed above." if gate.get("status") == "fail" else "No required action."),
            "",
        ]
    )
    return "\n".join(lines)


def write_markdown_report(report: dict[str, Any], out: str | Path = "regression-report.md") -> Path:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(report), encoding="utf-8")
    return path
