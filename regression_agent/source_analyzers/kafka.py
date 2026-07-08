from __future__ import annotations

import re
from pathlib import Path

from regression_agent.evidence.models import SourceObservation
from regression_agent.source_analyzers.base import SourceAnalyzer, infer_service_from_path, iter_source_files, make_source_observation, read_text


KAFKA_LISTENER_RE = re.compile(r"@KafkaListener\((?P<args>[^)]*)\)", re.MULTILINE)
STRING_RE = re.compile(r"[\"']([^\"']+)[\"']")
PLACEHOLDER_RE = re.compile(r"\$\{([^}:]+)(?::([^}]+))?}")


def _parse_properties(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped and ":" not in stripped:
            continue
        sep = "=" if "=" in stripped else ":"
        key, value = stripped.split(sep, 1)
        values[key.strip()] = value.strip()
    return values


def _parse_yaml_topics(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    stack: list[tuple[int, str]] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        indent = len(line) - len(line.lstrip(" "))
        key, value = line.strip().split(":", 1)
        while stack and indent <= stack[-1][0]:
            stack.pop()
        path = ".".join([item[1] for item in stack] + [key.strip()])
        if value.strip():
            values[path] = value.strip().strip("\"'")
        else:
            stack.append((indent, key.strip()))
    return values


def _config_for_service(repo: str | Path) -> dict[str, dict[str, str]]:
    repo_path = Path(repo)
    configs: dict[str, dict[str, str]] = {}
    for path in iter_source_files(repo, (".properties", ".yml", ".yaml")):
        service = infer_service_from_path(path, repo_path)
        text = read_text(path)
        parsed = _parse_yaml_topics(text) if path.suffix in {".yml", ".yaml"} else _parse_properties(text)
        configs.setdefault(service, {}).update(parsed)
        configs.setdefault("__global__", {}).update(parsed)
    return configs


def resolve_placeholder(value: str, config: dict[str, str]) -> str:
    match = PLACEHOLDER_RE.search(value)
    if not match:
        return value.strip("\"'")
    key, default = match.group(1), match.group(2)
    resolved = config.get(key)
    if not resolved:
        env_key = key.upper().replace(".", "_").replace("-", "_")
        resolved = config.get(env_key) or default or key
    if isinstance(resolved, str) and PLACEHOLDER_RE.search(resolved):
        resolved = resolve_placeholder(resolved, config)
    return resolved.strip("\"'")


def configured_topics(config: dict[str, str]) -> list[str]:
    topics = []
    for key, value in config.items():
        if "topic" not in key.lower():
            continue
        resolved = resolve_placeholder(value, config)
        if resolved and not resolved.startswith("org.") and "serializer" not in resolved.lower():
            topics.append(resolved)
    return sorted(set(topics))


class KafkaAnalyzer(SourceAnalyzer):
    def analyze(self, repo: str | Path) -> list[SourceObservation]:
        observations: list[SourceObservation] = []
        configs = _config_for_service(repo)

        for path in iter_source_files(repo, (".properties", ".yml", ".yaml")):
            if path.name.startswith("docker-compose"):
                continue
            service = infer_service_from_path(path, repo)
            for topic in configured_topics(configs.get(service, {})):
                observations.append(
                    make_source_observation(
                        repo=repo,
                        file_path=path,
                        stack="kafka",
                        entity_type="kafka_topic",
                        entity_name=topic,
                        operation="config",
                        declared_event=topic,
                        confidence=0.7,
                    )
                )

        for path in iter_source_files(repo, (".java",)):
            text = read_text(path)
            service = infer_service_from_path(path, repo)
            config = {**configs.get("__global__", {}), **configs.get(service, {})}

            for match in KAFKA_LISTENER_RE.finditer(text):
                raw_topic = next((item for item in STRING_RE.findall(match.group("args")) if "group" not in item.lower()), "")
                topic = resolve_placeholder(raw_topic, config) if raw_topic else "unknown-topic"
                observations.append(
                    make_source_observation(
                        repo=repo,
                        file_path=path,
                        stack="kafka",
                        entity_type="kafka_topic",
                        entity_name=topic,
                        operation="consume",
                        declared_event=topic,
                        line_start=text[: match.start()].count("\n") + 1,
                        confidence=0.88,
                    )
                )

            if "KafkaTemplate" in text:
                topics = configured_topics(config) or ["unknown-topic"]
                for topic in topics:
                    observations.append(
                        make_source_observation(
                            repo=repo,
                            file_path=path,
                            stack="kafka",
                            entity_type="kafka_topic",
                            entity_name=topic,
                            operation="publish",
                            declared_event=topic,
                            confidence=0.75,
                        )
                    )
        return observations
