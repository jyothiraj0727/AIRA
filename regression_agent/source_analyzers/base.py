from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Iterable

from regression_agent.evidence.fingerprints import stable_fingerprint
from regression_agent.evidence.models import SourceObservation


SKIP_DIRS = {".git", ".regression-intel", "target", "build", "node_modules", ".idea", ".gradle", ".mvn", "__pycache__"}


def iter_source_files(repo: str | Path, suffixes: tuple[str, ...]) -> Iterable[Path]:
    repo_path = Path(repo)
    for path in repo_path.rglob("*"):
        if not path.is_file() or path.suffix not in suffixes:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(repo_path).parts):
            continue
        relative_parts = path.relative_to(repo_path).parts
        if len(relative_parts) >= 3 and relative_parts[-3:-1] == ("src", "test"):
            continue
        if "src" in relative_parts:
            src_index = relative_parts.index("src")
            if src_index + 1 < len(relative_parts) and relative_parts[src_index + 1] == "test":
                continue
        if path.name in {"package-lock.json", "yarn.lock"}:
            continue
        yield path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def get_git_sha(repo: str | Path) -> str | None:
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, text=True, capture_output=True, check=True)
        return result.stdout.strip()
    except Exception:
        return None


def get_git_branch(repo: str | Path) -> str | None:
    try:
        result = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, text=True, capture_output=True, check=True)
        return result.stdout.strip()
    except Exception:
        return None


def normalize_service_name(value: str) -> str:
    value = value.strip().replace("_", "-")
    value = re.sub(r"(?<!^)(?=[A-Z])", "-", value).lower()
    value = re.sub(r"[^a-z0-9-]+", "-", value).strip("-")
    if value.endswith("-service") or value.endswith("-lambda") or value.endswith("-function"):
        return value
    if value.endswith("service"):
        return value[:-7].strip("-") + "-service"
    return value


def infer_service_from_path(path: str | Path, repo: str | Path | None = None) -> str:
    path = Path(path)
    parts = list(path.parts)
    if repo is not None:
        try:
            parts = list(path.relative_to(repo).parts)
        except ValueError:
            pass

    for part in parts:
        if part.endswith("-service") or part.endswith("-microservice"):
            return normalize_service_name(part.replace("-microservice", "-service"))

    if "lambda" in parts:
        index = parts.index("lambda")
        if index + 1 < len(parts):
            return normalize_service_name(parts[index + 1])

    if "src" in parts:
        index = parts.index("src")
        if "lambda" in parts[index + 1 :]:
            lambda_index = parts.index("lambda", index + 1)
            if lambda_index + 1 < len(parts):
                return normalize_service_name(parts[lambda_index + 1])
        for candidate in parts[index + 1 :]:
            if candidate in {"main", "java", "js", "ts", "python", "com", "company", "net", "org", "javaguides"}:
                continue
            if candidate.endswith((".java", ".js", ".ts", ".py")):
                break
            if candidate and candidate[0].islower():
                normalized = normalize_service_name(candidate)
                if path.suffix == ".java" and not normalized.endswith("-service"):
                    return f"{normalized}-service"
                return normalized

    stem = path.stem
    if stem and stem != "index":
        return normalize_service_name(stem)
    if len(parts) >= 2:
        return normalize_service_name(parts[-2])
    return "unknown-service"


def infer_runtime_owner_from_path(path: str | Path, repo: str | Path | None = None) -> str | None:
    path = Path(path)
    parts = list(path.parts)
    if repo is not None:
        try:
            parts = list(path.relative_to(repo).parts)
        except ValueError:
            pass

    if "src" not in parts:
        return None
    src_index = parts.index("src")
    if "lambda" in parts[src_index + 1 :]:
        lambda_index = parts.index("lambda", src_index + 1)
        if lambda_index + 1 < len(parts):
            return normalize_service_name(parts[lambda_index + 1])

    if src_index + 1 < len(parts):
        candidate = parts[src_index + 1]
        if candidate not in {"main", "test"}:
            owner = normalize_service_name(candidate)
            if not owner.endswith(("-service", "-lambda-function")):
                return f"{owner}-lambda-function"
            return owner
    return None


def make_source_observation(
    *,
    repo: str | Path,
    file_path: Path,
    stack: str,
    entity_type: str,
    entity_name: str,
    operation: str | None = None,
    line_start: int | None = None,
    line_end: int | None = None,
    declared_dependency: str | None = None,
    declared_event: str | None = None,
    declared_route: str | None = None,
    declared_resource: str | None = None,
    payload_type: str | None = None,
    confidence: float = 0.75,
) -> SourceObservation:
    repo_path = Path(repo)
    relative = str(file_path.relative_to(repo_path)) if file_path.is_absolute() and repo_path in file_path.parents else str(file_path)
    data = {
        "repository": repo_path.name,
        "branch": get_git_branch(repo),
        "commit_sha": get_git_sha(repo),
        "file_path": relative,
        "line_start": line_start,
        "line_end": line_end,
        "stack": stack,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "operation": operation,
        "declared_dependency": declared_dependency,
        "declared_event": declared_event,
        "declared_route": declared_route,
        "declared_resource": declared_resource,
        "payload_type": payload_type,
        "confidence": confidence,
    }
    data["id"] = stable_fingerprint(data, prefix="src")
    return SourceObservation(**data)


class SourceAnalyzer:
    def analyze(self, repo: str | Path) -> list[SourceObservation]:
        raise NotImplementedError
