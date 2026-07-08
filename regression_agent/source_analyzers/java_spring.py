from __future__ import annotations

import re
from pathlib import Path

from regression_agent.evidence.models import SourceObservation
from regression_agent.source_analyzers.base import SourceAnalyzer, infer_service_from_path, iter_source_files, make_source_observation, read_text


MAPPING_RE = re.compile(r"@(RequestMapping|GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)(?:\((?P<args>[^)]*)\))?")
FEIGN_RE = re.compile(r"@FeignClient\((?P<args>[^)]*)\)")
VALUE_RE = re.compile(r"(?:value|path)?\s*=?\s*\{?\s*[\"'](?P<value>[^\"']+)[\"']")


def _mapping_method(annotation: str) -> str:
    mapping = {
        "GetMapping": "GET",
        "PostMapping": "POST",
        "PutMapping": "PUT",
        "DeleteMapping": "DELETE",
        "PatchMapping": "PATCH",
        "RequestMapping": "HTTP",
    }
    return mapping.get(annotation, "HTTP")


def _mapping_path(args: str | None) -> str:
    if not args:
        return ""
    match = VALUE_RE.search(args)
    return match.group("value") if match else ""


def _join_route(base: str, child: str) -> str:
    combined = "/".join(part.strip("/") for part in [base, child] if part is not None)
    return "/" + combined.strip("/") if combined.strip("/") else "/"


def _feign_name(args: str) -> str | None:
    match = re.search(r"(?:name|value)\s*=\s*[\"']([^\"']+)[\"']", args) or re.search(r"[\"']([^\"']+)[\"']", args)
    return match.group(1) if match else None


class JavaSpringAnalyzer(SourceAnalyzer):
    def analyze(self, repo: str | Path) -> list[SourceObservation]:
        observations: list[SourceObservation] = []
        emitted_services: set[str] = set()
        java_files = list(iter_source_files(repo, (".java",)))
        local_services = {
            infer_service_from_path(path, repo)
            for path in java_files
            if "@SpringBootApplication" in read_text(path)
        }

        def emit_service(service: str, path: Path, stack: str = "spring_boot", confidence: float = 0.8) -> None:
            if service in emitted_services:
                return
            emitted_services.add(service)
            observations.append(
                make_source_observation(
                    repo=repo,
                    file_path=path,
                    stack=stack,
                    entity_type="service",
                    entity_name=service,
                    confidence=confidence,
                )
            )

        for path in java_files:
            text = read_text(path)
            service = infer_service_from_path(path, repo)
            if "@SpringBootApplication" in text or "@RestController" in text:
                emit_service(service, path)

            lines = text.splitlines()
            if "@RestController" in text:
                rest_line = next((idx + 1 for idx, line in enumerate(lines) if "@RestController" in line), None)
                base_route = ""
                for idx, line in enumerate(lines):
                    if rest_line and idx + 1 > rest_line + 5:
                        break
                    if "@RequestMapping" in line:
                        match = MAPPING_RE.search(line)
                        base_route = _mapping_path(match.group("args") if match else "")
                for idx, line in enumerate(lines):
                    match = MAPPING_RE.search(line)
                    if not match:
                        continue
                    method = _mapping_method(match.group(1))
                    if method == "HTTP" and idx + 1 <= (rest_line or 0) + 3:
                        continue
                    route = _join_route(base_route, _mapping_path(match.group("args")))
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack="spring_boot",
                            entity_type="api_endpoint",
                            entity_name=f"{service}:{method} {route}",
                            operation=method,
                            line_start=idx + 1,
                            declared_route=f"{method} {route}",
                            confidence=0.9,
                        )
                    )

            for match in FEIGN_RE.finditer(text):
                emit_service(service, path)
                dependency = _feign_name(match.group("args"))
                if not dependency:
                    continue
                normalized_dependency = dependency.lower().replace("_", "-")
                target_is_local = normalized_dependency in local_services
                observations.append(
                    make_source_observation(
                        repo=repo,
                        file_path=path,
                        stack="spring_boot",
                        entity_type="service" if target_is_local else "external_system_boundary",
                        entity_name=normalized_dependency,
                        operation="calls",
                        declared_dependency=normalized_dependency,
                        line_start=text[: match.start()].count("\n") + 1,
                        confidence=0.82,
                    )
                )

            if "RestTemplate" in text or "WebClient" in text:
                emit_service(service, path)
                observations.append(
                    make_source_observation(
                        repo=repo,
                        file_path=path,
                        stack="spring_boot",
                        entity_type="config",
                        entity_name=f"{service}:http-client",
                        operation="calls",
                        declared_dependency="external-http-boundary",
                        confidence=0.55,
                    )
                )
        return observations
