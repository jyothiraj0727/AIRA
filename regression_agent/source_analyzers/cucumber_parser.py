"""Cucumber .feature file parser for building the regression index.

Walks a Spring Boot monorepo, finds .feature files organized per service,
extracts Scenario names, HTTP routes (from step text), and Kafka topics
to produce a test manifest compatible with the regression index.

Usage:
    from regression_agent.source_analyzers.cucumber_parser import parse_cucumber_features
    manifest = parse_cucumber_features("/path/to/repo")
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


# Patterns to extract routes from Gherkin steps
ROUTE_PATTERNS = [
    # When I POST "/api/orders"
    re.compile(r'(?:GET|POST|PUT|DELETE|PATCH)\s+"(/[^"]+)"', re.IGNORECASE),
    # When I send a POST request to "/api/orders"
    re.compile(r'(?:GET|POST|PUT|DELETE|PATCH)\s+request\s+to\s+"(/[^"]+)"', re.IGNORECASE),
    # When I call endpoint "/api/orders" with method "POST"
    re.compile(r'endpoint\s+"(/[^"]+)"', re.IGNORECASE),
    # Given the URL "/api/orders"
    re.compile(r'(?:URL|url|path)\s+"(/api[^"]+)"', re.IGNORECASE),
]

# Patterns to extract HTTP method from step text
METHOD_PATTERN = re.compile(r'\b(GET|POST|PUT|DELETE|PATCH)\b')

# Patterns to extract Kafka topics from step text
KAFKA_PATTERNS = [
    # published to "order-events"
    re.compile(r'(?:published?|produce[sd]?|send|sent)\s+(?:to|on)\s+"([^"]+)"', re.IGNORECASE),
    # consumed from "order-events"
    re.compile(r'(?:consume[sd]?|receive[sd]?|listen)\s+(?:from|on)\s+"([^"]+)"', re.IGNORECASE),
    # topic "order-events"
    re.compile(r'topic\s+"([^"]+)"', re.IGNORECASE),
]


def _infer_service_name(feature_path: Path, repo_root: Path) -> str | None:
    """Infer the service name from the directory structure.

    Expects patterns like:
      order-service/src/test/resources/features/create_order.feature
      order-service/features/create_order.feature
      tests/order-service/create_order.feature
    """
    relative = feature_path.relative_to(repo_root)
    parts = relative.parts

    # First directory component that ends with -service
    for part in parts:
        if part.endswith("-service"):
            return part

    # First directory component that's not src/test/resources/features
    skip = {"src", "test", "tests", "resources", "features", "integration", "acceptance", "e2e"}
    for part in parts[:-1]:  # Exclude the filename
        if part.lower() not in skip:
            return part

    return None


def _extract_routes_from_steps(steps: list[str]) -> list[str]:
    """Extract HTTP routes (METHOD /path) from Gherkin step text."""
    routes = []
    for step in steps:
        method = None
        path = None

        # Try to find a method
        method_match = METHOD_PATTERN.search(step)
        if method_match:
            method = method_match.group(1).upper()

        # Try to find a path
        for pattern in ROUTE_PATTERNS:
            match = pattern.search(step)
            if match:
                path = match.group(1) if match.lastindex else match.group(0)
                break

        if path:
            if method:
                routes.append(f"{method} {path}")
            else:
                routes.append(path)

    return list(set(routes))


def _extract_events_from_steps(steps: list[str]) -> list[str]:
    """Extract Kafka topic names from Gherkin step text."""
    events = []
    for step in steps:
        for pattern in KAFKA_PATTERNS:
            match = pattern.search(step)
            if match:
                events.append(match.group(1))
    return list(set(events))


def _parse_feature_file(feature_path: Path) -> list[dict[str, Any]]:
    """Parse a single .feature file into scenario entries."""
    content = feature_path.read_text(encoding="utf-8")
    scenarios = []

    current_feature = ""
    current_scenario = None
    current_steps: list[str] = []

    for line in content.split("\n"):
        stripped = line.strip()

        if stripped.startswith("Feature:"):
            current_feature = stripped[len("Feature:"):].strip()

        elif stripped.startswith(("Scenario:", "Scenario Outline:")):
            # Save previous scenario
            if current_scenario:
                scenarios.append({
                    "feature": current_feature,
                    "scenario": current_scenario,
                    "steps": current_steps,
                })
            tag = "Scenario Outline:" if stripped.startswith("Scenario Outline:") else "Scenario:"
            current_scenario = stripped[len(tag):].strip()
            current_steps = []

        elif stripped.startswith(("Given", "When", "Then", "And", "But")):
            current_steps.append(stripped)

    # Save last scenario
    if current_scenario:
        scenarios.append({
            "feature": current_feature,
            "scenario": current_scenario,
            "steps": current_steps,
        })

    return scenarios


def parse_cucumber_features(repo_path: str | Path) -> dict[str, Any]:
    """Parse all Cucumber .feature files in a repo and produce a test manifest.

    Args:
        repo_path: Path to the root of the monorepo

    Returns:
        A test manifest dict compatible with the regression index:
        {
            "tests": [
                {
                    "test_id": "create_order.feature::Create order with valid payload",
                    "command": "mvn test -Dcucumber.filter.name=\"...\" -pl order-service",
                    "services": ["order-service"],
                    "routes": ["POST /api/orders"],
                    "events": ["order-events"],
                    "test_type": "cucumber_scenario",
                    "feature_file": "order-service/src/test/.../create_order.feature"
                }
            ]
        }
    """
    repo_root = Path(repo_path)
    feature_files = list(repo_root.rglob("*.feature"))

    tests = []

    for feature_path in sorted(feature_files):
        service = _infer_service_name(feature_path, repo_root)
        if not service:
            continue

        scenarios = _parse_feature_file(feature_path)

        for scenario in scenarios:
            routes = _extract_routes_from_steps(scenario["steps"])
            events = _extract_events_from_steps(scenario["steps"])

            test_id = f"{feature_path.stem}.feature::{scenario['scenario']}"
            relative_path = str(feature_path.relative_to(repo_root)).replace("\\", "/")

            # Build maven command for Cucumber execution
            command = (
                f'mvn test -Dcucumber.filter.name="{scenario["scenario"]}" '
                f"-pl {service}"
            )

            tests.append({
                "test_id": test_id,
                "command": command,
                "services": [service],
                "routes": routes,
                "events": events,
                "test_type": "cucumber_scenario",
                "feature_file": relative_path,
                "feature_name": scenario["feature"],
                "scenario_name": scenario["scenario"],
            })

    return {"tests": tests}


def build_index_from_cucumber(repo_path: str | Path) -> dict[str, Any]:
    """Build a regression-index.json compatible structure from Cucumber features.

    Groups tests by service and maps routes/events for gap detection.
    """
    manifest = parse_cucumber_features(repo_path)

    services: dict[str, dict[str, Any]] = {}
    events: dict[str, dict[str, Any]] = {}
    tests_section: dict[str, dict[str, Any]] = {}

    for test in manifest["tests"]:
        test_id = test["test_id"]
        service = test["services"][0] if test["services"] else "unknown"

        # Build services section
        if service not in services:
            services[service] = {"tests": [], "routes": [], "route_coverage": {}}

        services[service]["tests"].append(test_id)

        for route in test["routes"]:
            if route not in services[service]["routes"]:
                services[service]["routes"].append(route)
            services[service]["route_coverage"].setdefault(route, []).append(test_id)

        # Build events section
        for event in test["events"]:
            if event not in events:
                events[event] = {"tests": [], "consumers": [], "producers": []}
            events[event]["tests"].append(test_id)

        # Build tests section
        tests_section[test_id] = {
            "command": test["command"],
            "runner": "maven",
            "test_type": "cucumber_scenario",
            "tier": "standard",
            "service": service,
            "feature_file": test.get("feature_file", ""),
        }

    return {
        "services": services,
        "events": events,
        "aws_resources": {},
        "journeys": {},
        "tests": tests_section,
    }
