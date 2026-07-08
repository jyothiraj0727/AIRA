from __future__ import annotations

from pathlib import Path
from typing import Any

from regression_agent.evidence.fingerprints import stable_fingerprint
from regression_agent.evidence.store import StateStore
from regression_agent.regression.index import camel, candidate_tests_for_impacts
from regression_agent.regression.manifests import SelectedTest, SelectedTests


def _test_type(test_id: str, reason: str) -> str:
    if "Journey" in test_id:
        return "journey"
    if "Producer" in test_id:
        return "kafka_producer_contract"
    if "Consumer" in test_id:
        return "kafka_consumer_contract"
    if "S3" in test_id:
        return "s3"
    if "Lambda" in test_id:
        return "lambda"
    if "Queue" in test_id or "Sqs" in test_id:
        return "sqs"
    if "boundary" in reason.lower():
        return "external_boundary"
    return "spring_integration"


def _runner(test_id: str, index: dict[str, Any], repo_path: Path | None = None) -> str:
    configured = index.get("tests", {}).get(test_id, {}).get("runner")
    if configured == "external":
        if repo_path and (repo_path / "package.json").exists():
            return "npm"
        if repo_path and ((repo_path / "pom.xml").exists() or list(repo_path.glob("*/pom.xml"))):
            return "maven"
        if repo_path and ((repo_path / "build.gradle").exists() or (repo_path / "build.gradle.kts").exists()):
            return "gradle"
        return "dry_run"
    return configured or ("maven" if test_id.endswith("Test") else "dry_run")


def _command(runner: str, test_id: str) -> str | None:
    if runner == "maven":
        return f"./mvnw test -Dtest={test_id}"
    if runner == "gradle":
        return f"./gradlew test --tests {test_id}"
    if runner == "npm":
        return f"npm test -- --testNamePattern {test_id}"
    return None


def _has_test_file(repo_path: Path | None, test_id: str) -> bool:
    if not repo_path:
        return True
    for suffix in [".java", ".kt", ".groovy", ".py", ".ts", ".js"]:
        if list(repo_path.rglob(f"{test_id}{suffix}")):
            return True
    return False


def select_tests(blast_radius: dict[str, Any], store: StateStore | None = None) -> SelectedTests:
    store = store or StateStore()
    repo_path = store.root.parent if store.root.name == ".regression-intel" else None
    index = store.read_json("indexes/regression-index.json", default={}) or {}
    candidates = list(blast_radius.get("selected_test_candidates", []))
    if not candidates:
        candidates = candidate_tests_for_impacts(
            blast_radius.get("directly_impacted", {}),
            blast_radius.get("downstream_impacted", {}),
            blast_radius.get("impacted_journeys", []),
            index,
            blast_radius.get("risk", "medium"),
        )

    tests: list[SelectedTest] = []
    seen: set[str] = set()
    for candidate in candidates:
        test_id = candidate.get("test_id")
        if not test_id or test_id in seen:
            continue
        seen.add(test_id)
        reason = candidate.get("reason") or "selected by impacted entity"
        test_metadata = index.get("tests", {}).get(test_id, {})
        runner = _runner(test_id, index, repo_path)
        command = test_metadata.get("command")
        if command is None and _has_test_file(repo_path, test_id):
            command = _command(runner, test_id)
        tests.append(
            SelectedTest(
                test_id=test_id,
                test_type=test_metadata.get("test_type", _test_type(test_id, reason)),
                tier=candidate.get("tier") or test_metadata.get("tier", "standard"),
                runner=runner,
                command=command,
                reason=reason,
                required=True,
            )
        )

    # Check route coverage for impacted services
    new_routes = blast_radius.get("new_routes", {})
    directly_impacted = blast_radius.get("directly_impacted", {})
    impacted_services = directly_impacted.get("services", [])

    for service in impacted_services:
        service_entry = index.get("services", {}).get(service, {})
        route_coverage = service_entry.get("route_coverage", {})

        # Check routes from the index that have no test coverage
        for route, covering_tests in route_coverage.items():
            if not covering_tests:
                missing_test_id = f"MissingRouteTest_{service}_{route.replace(' ', '_').replace('/', '_')}"
                if missing_test_id not in seen:
                    seen.add(missing_test_id)
                    tests.append(
                        SelectedTest(
                            test_id=missing_test_id,
                            test_type="spring_integration",
                            tier="standard",
                            runner="generated_proposal",
                            command=None,
                            reason=f"⚠ No test covers {route} ({service}). Add a test that exercises this endpoint.",
                            required=True,
                        )
                    )

        # Check new routes from the diff that aren't yet in the index
        service_new_routes = new_routes.get(service, [])
        for route in service_new_routes:
            covering_tests = route_coverage.get(route, [])
            if not covering_tests:
                missing_test_id = f"MissingRouteTest_{service}_{route.replace(' ', '_').replace('/', '_')}"
                if missing_test_id not in seen:
                    seen.add(missing_test_id)
                    tests.append(
                        SelectedTest(
                            test_id=missing_test_id,
                            test_type="spring_integration",
                            tier="standard",
                            runner="generated_proposal",
                            command=None,
                            reason=f"⚠ No test covers {route} ({service}). Add a test that exercises this endpoint.",
                            required=True,
                        )
                    )

    if blast_radius.get("risk") in {"high", "critical"} and not tests:
        impacted = blast_radius.get("directly_impacted", {}).get("services") or blast_radius.get("directly_impacted", {}).get("events") or ["unknown"]
        test_id = f"Generated{camel(str(impacted[0]))}RegressionManifest"
        tests.append(
            SelectedTest(
                test_id=test_id,
                test_type="external_boundary",
                tier="standard",
                runner="dry_run",
                reason="high-risk impact has no accepted runnable test",
                required=True,
            )
        )

    # Check file-level coverage: do changed source files have corresponding tests?
    file_impacts = blast_radius.get("file_impacts", [])
    if not file_impacts:
        # Try to get from the impact result via changed_files
        changed_files = blast_radius.get("changed_files", [])
        from regression_agent.source_analyzers.github_diff import classify_file
        file_impacts = [{"file_path": f, "classification": classify_file(f)} for f in changed_files]

    for impact in file_impacts:
        file_path = impact.get("file_path", "")
        classification = impact.get("classification", "unknown")
        # Skip test files, configs, workflows
        if classification in {"test_file", "application_config", "github_workflow", "unknown"}:
            continue
        # Check if there's a matching test file
        source_name = Path(file_path).stem  # e.g. "TaxCalculator"
        expected_test = f"{source_name}Test"
        # Is this test in the index or in the selected tests?
        has_test = expected_test in (index.get("tests", {})) or expected_test in seen
        # Also check if any selected test references this file
        if not has_test and repo_path:
            has_test = bool(list(repo_path.rglob(f"**/{expected_test}.java"))) or bool(list(repo_path.rglob(f"**/test_{source_name.lower()}*.py")))
        if not has_test:
            gap_id = f"MissingFileTest_{source_name}"
            if gap_id not in seen:
                seen.add(gap_id)
                tests.append(
                    SelectedTest(
                        test_id=gap_id,
                        test_type="spring_integration",
                        tier="standard",
                        runner="generated_proposal",
                        command=None,
                        reason=f"⚠ `{Path(file_path).name}` has no corresponding test (`{expected_test}`). Add a unit test for the new/changed logic.",
                        required=False,
                    )
                )

    run_id = stable_fingerprint({"trigger": blast_radius.get("trigger"), "tests": [test.test_id for test in tests]}, prefix="run")
    return SelectedTests(run_id=run_id, trigger=blast_radius.get("trigger", "pr"), tests=tests)


def write_selected_tests(selected: SelectedTests, out: str | Path) -> None:
    Path(out).write_text(selected.model_dump_json(exclude_none=True) + "\n", encoding="utf-8")
