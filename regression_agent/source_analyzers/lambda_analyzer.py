from __future__ import annotations

import re
from pathlib import Path

from regression_agent.evidence.models import SourceObservation
from regression_agent.source_analyzers.base import SourceAnalyzer, infer_service_from_path, iter_source_files, make_source_observation, normalize_service_name, read_text


NODE_FUNCTION_RE = re.compile(r"new\s+NodejsFunction\s*\([^,]+,\s*[\"']([^\"']+)[\"']", re.MULTILINE)
ENTRY_RE = re.compile(r"entry\s*:\s*join\([^,]+,\s*[`\"']([^`\"']+)[`\"']\)")


class LambdaAnalyzer(SourceAnalyzer):
    def analyze(self, repo: str | Path) -> list[SourceObservation]:
        observations: list[SourceObservation] = []
        emitted: set[str] = set()

        def canonical_lambda_name(name: str) -> str:
            normalized = normalize_service_name(name)
            if normalized.endswith("-lambda-function"):
                return normalized
            return f"{normalized}-lambda-function"

        def emit_lambda(path: Path, name: str, operation: str, resource: str, confidence: float) -> None:
            canonical = canonical_lambda_name(name)
            key = f"{canonical}:{operation}:{resource}"
            if key in emitted:
                return
            emitted.add(key)
            observations.append(
                make_source_observation(
                    repo=repo,
                    file_path=path,
                    stack="aws_lambda",
                    entity_type="lambda_function",
                    entity_name=canonical,
                    operation=operation,
                    declared_resource=resource,
                    confidence=confidence,
                )
            )

        for path in iter_source_files(repo, (".js", ".ts", ".mjs", ".cjs", ".py")):
            text = read_text(path)
            if "exports.handler" in text or "module.exports.handler" in text or "def handler(" in text or "lambda_handler" in text:
                name = infer_service_from_path(path, repo)
                emit_lambda(path, name, "handles", name, 0.8)

        for path in iter_source_files(repo, (".ts", ".js")):
            text = read_text(path)
            for match in NODE_FUNCTION_RE.finditer(text):
                function_name = match.group(1)
                emit_lambda(path, function_name, "declares", canonical_lambda_name(function_name), 0.86)

            for match in ENTRY_RE.finditer(text):
                entry = match.group(1)
                name = normalize_service_name(Path(entry).parent.name or Path(entry).stem)
                emit_lambda(path, name, "entry", entry, 0.74)
        return observations
