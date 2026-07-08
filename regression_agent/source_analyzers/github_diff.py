from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from regression_agent.source_analyzers.base import infer_runtime_owner_from_path, infer_service_from_path, normalize_service_name


def classify_file(path: str) -> str:
    lower = path.lower()
    name = Path(path).name.lower()
    if ".github/workflows/" in lower:
        return "github_workflow"
    if "src/test/" in lower or name.startswith("test_") or name.endswith("test.java"):
        return "test_file"
    if name in {"application.properties", "application.yml", "application.yaml"} or "/resources/" in lower:
        return "application_config"
    if "controller" in name:
        return "spring_boot_controller"
    if "service" in name and name.endswith(".java"):
        return "spring_boot_service"
    if any(token in name for token in ["dto", "payload", "request", "response", "mapper", "event"]):
        return "dto_or_payload_model"
    if "kafka" in lower or "producer" in name:
        return "kafka_producer"
    if "consumer" in name:
        return "kafka_consumer"
    if lower.endswith((".tf", ".tfvars")) or "cdk" in lower or "/lib/" in lower:
        return "terraform_or_iac"
    if "lambda" in lower or "handler" in name or (("/src/" in lower or lower.startswith("src/")) and name in {"index.js", "index.ts", "handler.py"}):
        return "lambda_handler"
    if "src/main/java" in lower and name.endswith(".java"):
        return "spring_boot_service"
    return "unknown"


def _run_git(repo: str | Path, args: list[str]) -> str:
    result = subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True, check=True)
    return result.stdout


def _changed_files(repo: str | Path, base: str, head: str) -> list[str]:
    try:
        output = _run_git(repo, ["diff", "--name-only", base, head])
    except Exception:
        try:
            output = _run_git(repo, ["status", "--short"])
            return [line[3:].strip() for line in output.splitlines() if line.strip()]
        except Exception:
            return []
    return [line.strip() for line in output.splitlines() if line.strip()]


def _entity_for_file(path: str, classification: str) -> dict[str, Any]:
    service = infer_runtime_owner_from_path(path) if classification == "lambda_handler" else infer_service_from_path(path)
    service = service or infer_service_from_path(path)
    entity: dict[str, Any] = {"file_path": path, "classification": classification, "service": service}
    if classification in {"kafka_producer", "kafka_consumer", "dto_or_payload_model"}:
        mapper = re.search(r"([A-Za-z]+(?:Decision|Result|Order|Checkout|Payment|Product)?)", Path(path).stem)
        if mapper and "fraud" in path.lower():
            entity["event"] = "fraud-result-events"
        elif "order" in path.lower():
            entity["event"] = "order_topics"
    if classification == "lambda_handler":
        entity["lambda_function"] = service
    return entity


def _extract_new_routes_from_diff(repo: str | Path, file_path: str, base: str, head: str) -> list[str]:
    """Parse diff content for new route annotations in added lines.

    Looks for @PostMapping, @GetMapping, @PutMapping, @DeleteMapping, @PatchMapping,
    @RequestMapping annotations in lines starting with '+'.
    Returns routes like "POST /api/orders/cancel".
    """
    try:
        diff_output = _run_git(repo, ["diff", base, head, "--", file_path])
    except Exception:
        return []

    new_routes: list[str] = []
    # Pattern to match Spring mapping annotations with path values
    mapping_pattern = re.compile(
        r'@(Get|Post|Put|Delete|Patch|Request)Mapping\s*\(\s*(?:value\s*=\s*|path\s*=\s*)?["\']([^"\']+)["\']'
    )
    # Also match the simpler form: @PostMapping("/path")
    simple_mapping_pattern = re.compile(
        r'@(Get|Post|Put|Delete|Patch|Request)Mapping\s*\(\s*["\']([^"\']+)["\']'
    )

    # Track class-level @RequestMapping for prefix
    class_prefix = ""
    class_prefix_pattern = re.compile(
        r'@RequestMapping\s*\(\s*(?:value\s*=\s*|path\s*=\s*)?["\']([^"\']+)["\']'
    )

    method_map = {
        "Get": "GET",
        "Post": "POST",
        "Put": "PUT",
        "Delete": "DELETE",
        "Patch": "PATCH",
    }

    for line in diff_output.splitlines():
        if not line.startswith("+"):
            continue
        # Strip the leading '+' for pattern matching
        content = line[1:]

        # Check for class-level RequestMapping (prefix)
        prefix_match = class_prefix_pattern.search(content)
        if prefix_match and "Mapping" in content and content.strip().startswith("@RequestMapping"):
            class_prefix = prefix_match.group(1).rstrip("/")
            continue

        # Check for method-level mappings
        for pattern in [mapping_pattern, simple_mapping_pattern]:
            match = pattern.search(content)
            if match:
                method_type = match.group(1)
                path = match.group(2)
                if method_type == "Request":
                    # RequestMapping at method level — try to infer method from annotation
                    # Default to GET if no method specified
                    http_method = "GET"
                    if "method" in content:
                        for m in method_map.values():
                            if m in content.upper():
                                http_method = m
                                break
                else:
                    http_method = method_map.get(method_type, "GET")

                full_path = class_prefix + ("" if path.startswith("/") else "/") + path
                route = f"{http_method} {full_path}"
                if route not in new_routes:
                    new_routes.append(route)
                break  # Only match once per line

    return new_routes


class GitDiffAnalyzer:
    def analyze(self, repo: str | Path, base: str, head: str) -> dict[str, Any]:
        files = _changed_files(repo, base, head)
        impacts = []
        direct_services: set[str] = set()
        direct_events: set[str] = set()
        direct_resources: set[str] = set()
        new_routes: dict[str, list[str]] = {}  # service -> list of new routes

        for file_path in files:
            classification = classify_file(file_path)
            entity = _entity_for_file(file_path, classification)
            impacts.append(entity)
            if entity.get("service") and classification != "test_file":
                direct_services.add(normalize_service_name(entity["service"]))
            if entity.get("event"):
                direct_events.add(entity["event"])
            if entity.get("lambda_function"):
                direct_resources.add(entity["lambda_function"])

            # Extract new routes from controller diffs
            if classification == "spring_boot_controller":
                service = normalize_service_name(entity.get("service", "unknown-service"))
                routes = _extract_new_routes_from_diff(repo, file_path, base, head)
                if routes:
                    entity["new_routes"] = routes
                    new_routes.setdefault(service, []).extend(routes)

        return {
            "trigger": "local_diff",
            "base": base,
            "head": head,
            "changed_files": files,
            "file_impacts": impacts,
            "directly_impacted": {
                "services": sorted(direct_services),
                "events": sorted(direct_events),
                "aws_resources": sorted(direct_resources),
                "external_boundaries": [],
            },
            "new_routes": new_routes,
        }

    def write(self, repo: str | Path, base: str, head: str, out: str | Path) -> dict[str, Any]:
        result = self.analyze(repo, base, head)
        Path(out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return result
