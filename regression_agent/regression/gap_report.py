"""Journey & route coverage gap report.

Reads runtime observations from the state store, extracts distinct
services/routes/journeys actually observed in prod, compares against
the regression index and journey catalog, and reports what's missing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from regression_agent.evidence.store import StateStore


def build_gap_report(store: StateStore) -> dict[str, Any]:
    """Build a coverage gap report from runtime observations vs regression index."""
    index = store.read_json("indexes/regression-index.json", default={}) or {}
    runtime = store.read_jsonl("evidence-index/runtime/runtime-observations.jsonl")

    # Extract distinct services and routes from runtime observations
    observed_services: dict[str, set[str]] = {}  # service -> set of routes
    for record in runtime:
        service = record.get("service_name", "unknown-service")
        if service == "unknown-service":
            continue
        route = record.get("route") or record.get("operation_name") or ""
        if service not in observed_services:
            observed_services[service] = set()
        if route:
            observed_services[service].add(route)

    # Also include services/routes from the regression index itself
    # (these are known services even if the harvester didn't tag them properly)
    index_services = index.get("services", {})
    for service, entry in index_services.items():
        if service not in observed_services:
            observed_services[service] = set()
        for route in entry.get("routes", []):
            observed_services[service].add(route)

    # Load journey catalog
    journeys_dir = store.path("catalog/journeys")
    journey_catalog: dict[str, dict] = {}
    if journeys_dir.exists():
        for jf in journeys_dir.glob("*.json"):
            data = json.loads(jf.read_text(encoding="utf-8"))
            journey_catalog[data.get("name", jf.stem)] = data

    # Compare against index
    covered_services: list[dict] = []
    uncovered_services: list[dict] = []
    uncovered_routes: list[dict] = []

    for service, routes in sorted(observed_services.items()):
        service_entry = index_services.get(service, {})
        service_tests = service_entry.get("tests", [])
        route_coverage = service_entry.get("route_coverage", {})

        if service_tests:
            covered_services.append({
                "service": service,
                "tests": service_tests,
                "routes_observed": sorted(routes),
            })
        else:
            uncovered_services.append({
                "service": service,
                "routes_observed": sorted(routes),
                "suggestion": f"Add a regression test covering {service}",
            })

        # Check individual routes
        for route in sorted(routes):
            covering = route_coverage.get(route, [])
            if not covering:
                uncovered_routes.append({
                    "service": service,
                    "route": route,
                    "suggestion": f"No test covers {route} on {service}",
                })

    # Journey gaps
    covered_journeys: list[dict] = []
    uncovered_journeys: list[dict] = []

    index_journeys = index.get("journeys", {})
    for name, jdata in journey_catalog.items():
        tests = jdata.get("tests", []) or index_journeys.get(name, {}).get("tests", [])
        entry = {
            "journey": name,
            "services": jdata.get("services", []),
            "routes": jdata.get("routes", []),
        }
        if tests:
            entry["tests"] = tests
            covered_journeys.append(entry)
        else:
            entry["suggestion"] = (
                f"Journey '{name}' is observed in prod but has no regression test. "
                f"Add a test that exercises: {' → '.join(jdata.get('routes', []))}"
            )
            uncovered_journeys.append(entry)

    report = {
        "summary": {
            "services_observed": len(observed_services),
            "services_covered": len(covered_services),
            "services_uncovered": len(uncovered_services),
            "routes_uncovered": len(uncovered_routes),
            "journeys_total": len(journey_catalog),
            "journeys_covered": len(covered_journeys),
            "journeys_uncovered": len(uncovered_journeys),
        },
        "covered_journeys": covered_journeys,
        "uncovered_journeys": uncovered_journeys,
        "covered_services": covered_services,
        "uncovered_services": uncovered_services,
        "uncovered_routes": uncovered_routes,
    }
    return report


def render_gap_report_markdown(report: dict[str, Any]) -> str:
    """Render the gap report as markdown."""
    summary = report["summary"]
    lines = [
        "## Coverage Gap Report",
        "",
        "### Summary",
        "",
        f"- Services observed in prod: {summary['services_observed']}",
        f"- Services with test coverage: {summary['services_covered']}",
        f"- Services WITHOUT test coverage: {summary['services_uncovered']}",
        f"- Routes without test coverage: {summary['routes_uncovered']}",
        f"- Journeys in catalog: {summary['journeys_total']}",
        f"- Journeys covered: {summary['journeys_covered']}",
        f"- **Journeys UNCOVERED: {summary['journeys_uncovered']}**",
        "",
    ]

    # Uncovered journeys
    if report["uncovered_journeys"]:
        lines.extend(["### ❌ Uncovered Journeys (Missing Test Cases)", ""])
        for j in report["uncovered_journeys"]:
            lines.append(f"**{j['journey']}**")
            lines.append(f"- Services: {', '.join(j.get('services', []))}")
            lines.append(f"- Routes: {' → '.join(j.get('routes', []))}")
            lines.append(f"- ⚠️ {j['suggestion']}")
            lines.append("")

    # Covered journeys
    if report["covered_journeys"]:
        lines.extend(["### ✅ Covered Journeys", ""])
        for j in report["covered_journeys"]:
            lines.append(f"**{j['journey']}** — covered by: {', '.join(j.get('tests', []))}")
            lines.append("")

    # Uncovered routes
    if report["uncovered_routes"]:
        lines.extend(["### ⚠️ Uncovered Routes", ""])
        lines.append("| Service | Route | Suggestion |")
        lines.append("|---------|-------|-----------|")
        for r in report["uncovered_routes"]:
            lines.append(f"| {r['service']} | {r['route']} | {r['suggestion']} |")
        lines.append("")

    return "\n".join(lines)


def write_gap_report(store: StateStore) -> Path:
    """Build and write the gap report (JSON + markdown)."""
    report = build_gap_report(store)
    store.write_json("gap-report.json", report)
    md = render_gap_report_markdown(report)
    md_path = store.path("gap-report.md")
    md_path.write_text(md, encoding="utf-8")
    return md_path
