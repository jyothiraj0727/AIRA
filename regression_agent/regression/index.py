from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

from regression_agent.source_analyzers.base import infer_service_from_path


def camel(value: str) -> str:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    value = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", value)
    cleaned = re.sub(r"[^A-Za-z0-9]+", " ", value.replace("_", "-")).strip()
    return "".join(part[:1].upper() + part[1:] for part in cleaned.split())


def event_stem(event_name: str) -> str:
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", event_name) if part]
    if parts and parts[-1].lower() in {"events", "event", "topics", "topic"}:
        parts = parts[:-1]
    return camel("-".join(parts))


def lambda_test_name(service_name: str) -> str:
    base = re.sub(r"(-lambda-function|-lambda|-function)$", "", service_name)
    return f"{camel(base)}LambdaHandlerRegressionTest"


def service_test_name(service_name: str, service_type: str | None = None) -> str:
    if service_type == "aws_lambda" or service_name.endswith("-lambda-function"):
        return lambda_test_name(service_name)
    return f"{camel(service_name)}RegressionTest"


def aws_resource_tests(resource_name: str, event_type: str | None = None) -> list[tuple[str, str]]:
    base = camel(resource_name.split(":", 1)[-1] if resource_name.startswith("eventbridge-detail-type:") else resource_name.split(":", 1)[0])
    lower = resource_name.lower()
    if event_type == "sqs" or "queue" in lower or "sqs" in lower:
        return [(f"{base}ContractTest", "sqs")]
    if event_type == "eventbridge" or "eventbus" in lower or "eventbridge" in lower:
        return [(f"{base}EventBridgeContractTest", "eventbridge")]
    if event_type == "s3" or "bucket" in lower or "s3" in lower:
        return [(f"{base}S3WriteTest", "s3")]
    return [(f"{base}ResourceRegressionTest", "external")]


def journey_test_name(journey_name: str) -> str:
    base = re.sub(r"[-_:]?journey$", "", journey_name, flags=re.IGNORECASE)
    return f"{camel(base)}JourneyTest"


def _extract_routes_from_graph(graph: dict[str, Any]) -> dict[str, list[str]]:
    """Extract routes from api_endpoint nodes grouped by service.

    api_endpoint nodes have names like "order-service:POST /api/orders".
    Returns a dict of service_name -> list of route strings (e.g. "POST /api/orders").
    """
    service_routes: dict[str, list[str]] = {}
    for node in graph.get("nodes", []):
        if node.get("type") != "api_endpoint":
            continue
        name = node.get("name", "")
        if ":" not in name:
            continue
        service, route = name.split(":", 1)
        service_routes.setdefault(service, []).append(route.strip())
    return service_routes


def build_regression_index(graph: dict[str, Any], event_catalog: dict[str, Any] | None = None, journey_catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    index = {"services": {}, "events": {}, "aws_resources": {}, "journeys": {}, "tests": {}}

    # Pre-extract routes from api_endpoint nodes
    graph_routes = _extract_routes_from_graph(graph)

    for node in graph.get("nodes", []):
        name = node.get("name")
        if not name:
            continue
        if node.get("type") == "service":
            service_type = (node.get("metadata") or {}).get("service_type")
            test_id = service_test_name(name, service_type)
            routes = graph_routes.get(name, [])
            route_coverage: dict[str, list[str]] = {route: [] for route in routes}
            index["services"][name] = {"tests": [test_id], "routes": routes, "route_coverage": route_coverage}
            index["tests"][test_id] = {
                "runner": "external" if service_type == "aws_lambda" or name.endswith("-lambda-function") else "maven",
                "tier": "standard",
                "test_type": "lambda" if service_type == "aws_lambda" or name.endswith("-lambda-function") else "spring_integration",
            }
        elif node.get("type") == "aws_resource":
            event_type = (node.get("metadata") or {}).get("event_type")
            tests = aws_resource_tests(name, event_type)
            index["aws_resources"][name] = {"tests": [test_id for test_id, _ in tests]}
            for test_id, test_type in tests:
                index["tests"][test_id] = {"runner": "external", "tier": "standard", "test_type": test_type}

    for event_name, event in (event_catalog or {}).get("events", {}).items():
        stem = event_stem(event_name)
        tests = []
        if event.get("producers"):
            tests.append(f"{stem}ProducerContractTest")
        for consumer in event.get("consumers", []):
            tests.append(f"{camel(consumer.replace('-service', ''))}{stem}ConsumerContractTest")
        for journey in event.get("journeys", []):
            tests.append(f"{camel(journey)}JourneyTest")
        index["events"][event_name] = {
            "producers": event.get("producers", []),
            "consumers": event.get("consumers", []),
            "tests": sorted(set(tests)),
            "journeys": event.get("journeys", []),
        }
        for test_id in tests:
            test_type = "journey" if test_id.endswith("JourneyTest") else ("kafka_producer_contract" if "Producer" in test_id else "kafka_consumer_contract")
            index["tests"][test_id] = {"runner": "maven", "tier": "standard", "test_type": test_type}

    for journey_name, journey in (journey_catalog or {}).get("journeys", {}).items():
        tests = [journey_test_name(journey_name)]
        index["journeys"][journey_name] = {"tests": tests, "services": journey.get("services", []), "events": journey.get("events", [])}
        for test_id in tests:
            index["tests"][test_id] = {"runner": "external", "tier": "standard", "test_type": "journey"}
    return index


def candidate_tests_for_impacts(direct: dict[str, list[str]], downstream: dict[str, list[str]], journeys: list[str], index: dict[str, Any], risk: str) -> list[dict[str, str]]:
    candidates: dict[str, dict[str, str]] = {}

    def add(test_id: str, reason: str, tier: str = "standard") -> None:
        if test_id:
            candidates[test_id] = {"test_id": test_id, "reason": reason, "tier": tier}

    for service in direct.get("services", []):
        for test_id in index.get("services", {}).get(service, {}).get("tests", []):
            add(test_id, f"direct service impact: {service}", "fast" if risk in {"low", "medium"} else "standard")

    for event in direct.get("events", []):
        event_entry = index.get("events", {}).get(event, {})
        for test_id in event_entry.get("tests", []):
            add(test_id, f"event impact: {event}", "standard" if risk != "critical" else "release")

    for service in downstream.get("services", []):
        for test_id in index.get("services", {}).get(service, {}).get("tests", []):
            add(test_id, f"downstream service impact: {service}", "standard")

    for resource in direct.get("aws_resources", []) + downstream.get("resources", []):
        for test_id in index.get("aws_resources", {}).get(resource, {}).get("tests", []):
            add(test_id, f"AWS resource impact: {resource}", "standard")
        if resource and not index.get("aws_resources", {}).get(resource):
            base = camel(resource)
            if "file-writer" in resource or "lambda" in resource:
                add(f"{base}LambdaHandlerTest", f"lambda impact: {resource}", "standard")
            if "bucket" in resource:
                add(f"{base}S3WriteTest", f"S3 bucket impact: {resource}", "standard")

    for journey in journeys:
        for test_id in index.get("journeys", {}).get(journey, {}).get("tests", [f"{camel(journey)}JourneyTest"]):
            add(test_id, f"journey impact: {journey}", "standard" if risk != "critical" else "release")

    return list(candidates.values())


def _java_test_command(repo_path: Path, test_file: Path, test_id: str) -> str | None:
    module_root = next(
        (
            parent
            for parent in test_file.parents
            if parent == repo_path or (parent / "pom.xml").exists() or (parent / "build.gradle").exists() or (parent / "build.gradle.kts").exists()
        ),
        repo_path,
    )
    try:
        relative_module = module_root.relative_to(repo_path)
    except ValueError:
        relative_module = Path(".")
    module = "." if str(relative_module) == "." else shlex.quote(str(relative_module))
    if (module_root / "mvnw").exists():
        prefix = "./mvnw" if module == "." else f"cd {module} && ./mvnw"
        return f"{prefix} test -Dtest={shlex.quote(test_id)}"
    if (module_root / "pom.xml").exists():
        pom = shlex.quote(str((module_root / "pom.xml").relative_to(repo_path)))
        return f"mvn -f {pom} test -Dtest={shlex.quote(test_id)}"
    if (module_root / "gradlew").exists():
        prefix = "./gradlew" if module == "." else f"cd {module} && ./gradlew"
        return f"{prefix} test --tests {shlex.quote(test_id)}"
    if (module_root / "build.gradle").exists() or (module_root / "build.gradle.kts").exists():
        return f"gradle -p {module} test --tests {shlex.quote(test_id)}"
    return None


def _extract_route_paths_from_source(content: str) -> list[str]:
    """Extract route path fragments from test source code.

    Looks for quoted strings that look like URL paths (start with /).
    Returns a list of path strings found in the content.
    """
    # Match strings like "/orders", "/api/orders", "/api/orders/cancel"
    matches = re.findall(r'["\'](/[a-zA-Z0-9/_-]+)["\']', content)
    return matches


def _test_covers_route(route: str, test_route_paths: list[str]) -> bool:
    """Check if a test covers a given route by matching path fragments.

    route is like "POST /api/orders" — we extract the path portion and check
    if any of the test's route paths match or are a substring match.
    """
    # Extract the path from the route (e.g. "POST /api/orders" -> "/api/orders")
    parts = route.split(" ", 1)
    route_path = parts[1] if len(parts) == 2 else parts[0]

    for test_path in test_route_paths:
        # Exact match
        if test_path == route_path:
            return True
        # The test path is a suffix of the route path or vice versa
        if route_path.endswith(test_path) or test_path.endswith(route_path):
            return True
    return False


def _discover_java_test_entries(repo: str | Path) -> dict[str, list[dict[str, Any]]]:
    repo_path = Path(repo)
    discovered: dict[str, list[dict[str, Any]]] = {}
    for path in repo_path.rglob("src/test/java/**/*.java"):
        if any(part in {"target", "build", ".git"} for part in path.parts):
            continue
        service = infer_service_from_path(path, repo_path)
        test_id = path.stem
        if test_id.endswith(("Test", "Tests")):
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                content = ""
            route_paths = _extract_route_paths_from_source(content)
            discovered.setdefault(service, []).append(
                {
                    "test_id": test_id,
                    "command": _java_test_command(repo_path, path, test_id),
                    "route_paths": route_paths,
                }
            )
    return {service: sorted(entries, key=lambda item: str(item["test_id"])) for service, entries in discovered.items()}


def discover_java_tests(repo: str | Path) -> dict[str, list[str]]:
    discovered = _discover_java_test_entries(repo)
    return {service: sorted({str(entry["test_id"]) for entry in entries}) for service, entries in discovered.items()}


def augment_index_with_discovered_tests(index: dict[str, Any], repo: str | Path) -> dict[str, Any]:
    discovered = _discover_java_test_entries(repo)
    for service, entries in discovered.items():
        if service not in index.get("services", {}):
            continue
        tests = [str(entry["test_id"]) for entry in entries]
        index["services"][service]["tests"] = tests

        # Build route_coverage: map each route to tests that reference it
        routes = index["services"][service].get("routes", [])
        route_coverage: dict[str, list[str]] = index["services"][service].get("route_coverage", {route: [] for route in routes})

        for entry in entries:
            test_id = str(entry["test_id"])
            test_route_paths = entry.get("route_paths", [])
            for route in routes:
                if _test_covers_route(route, test_route_paths):
                    if test_id not in route_coverage.get(route, []):
                        route_coverage.setdefault(route, []).append(test_id)

        index["services"][service]["route_coverage"] = route_coverage

        for entry in entries:
            test_id = str(entry["test_id"])
            index.setdefault("tests", {})[test_id] = {
                "runner": "maven",
                "tier": "standard",
                "test_type": "spring_integration",
                "discovered": True,
                "command": entry.get("command"),
            }
    return index
