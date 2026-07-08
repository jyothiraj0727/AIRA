from __future__ import annotations

import argparse
import os
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from regression_agent.drift.detector import detect_drift
from regression_agent.evidence.models import RuntimeObservation
from regression_agent.evidence.store import StateStore, state_for_repo
from regression_agent.graph.blast_radius import calculate_blast_radius
from regression_agent.graph.builder import build_graph, write_graph_state
from regression_agent.harvesters.delta import collect_runtime_records, harvest_delta, persist_runtime_records, validate_harvest_configuration
from regression_agent.logging.setup import configure_logging
from regression_agent.regression.gate import evaluate_gate, write_gate
from regression_agent.regression.index import augment_index_with_discovered_tests, build_regression_index
from regression_agent.regression.runner import run_selected
from regression_agent.regression.selector import select_tests
from regression_agent.reports.github import publish_github_result
from regression_agent.reports.human_readable import write_human_readable_report
from regression_agent.reports.json_report import build_report, write_json_report
from regression_agent.reports.markdown import write_markdown_report
from regression_agent.source_analyzers.aws import AWSAnalyzer
from regression_agent.source_analyzers.github_diff import GitDiffAnalyzer
from regression_agent.source_analyzers.java_spring import JavaSpringAnalyzer
from regression_agent.source_analyzers.kafka import KafkaAnalyzer
from regression_agent.source_analyzers.lambda_analyzer import LambdaAnalyzer



def _load_dotenv() -> None:
    candidates = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[1] / ".env",
    ]
    for path in candidates:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            raw = line.strip()
            if not raw or raw.startswith("#") or "=" not in raw:
                continue
            key, value = raw.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    # Add MAVEN_HOME/bin to PATH if configured
    maven_home = os.environ.get("MAVEN_HOME")
    if maven_home:
        maven_bin = str(Path(maven_home) / "bin")
        if maven_bin not in os.environ.get("PATH", ""):
            os.environ["PATH"] = maven_bin + os.pathsep + os.environ.get("PATH", "")


def _read_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: Any) -> None:
    if hasattr(data, "model_dump"):
        data = data.model_dump(exclude_none=True)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")


def _state(repo: str | Path = ".") -> StateStore:
    return state_for_repo(repo)


def _agent_output_path(repo: str | Path, path: str | Path) -> Path:
    requested = Path(path)
    if requested.is_absolute():
        return requested
    parts = requested.parts
    if parts and parts[0] == ".regression-intel":
        requested = Path(*parts[1:]) if len(parts) > 1 else Path(".")
    return _state(repo).path(requested)


def _agent_input_path(repo: str | Path, path: str | Path) -> Path:
    requested = Path(path)
    if requested.is_absolute():
        return requested
    if requested.parts and requested.parts[0] == ".regression-intel":
        return _agent_output_path(repo, requested)
    candidate = _agent_output_path(repo, requested)
    if candidate.exists():
        return candidate
    return requested if requested.exists() else candidate


def _analyze_source(repo: str | Path) -> list:
    observations = []
    analyzers = [JavaSpringAnalyzer(), KafkaAnalyzer(), AWSAnalyzer(), LambdaAnalyzer()]
    for analyzer in analyzers:
        observations.extend(analyzer.analyze(repo))
    return observations





def _copy_example_configs(store: StateStore) -> None:
    examples = Path(__file__).resolve().parents[1] / "examples" / "config"
    if not examples.exists():
        return
    for path in examples.glob("*.yml"):
        target = store.root / "config" / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(path, target)


def cmd_bootstrap(args: argparse.Namespace) -> int:
    validate_harvest_configuration(args.runtime_source)
    store = _state(args.repo)
    runtime_records = collect_runtime_records(store, args.runtime_source, args.env)
    store.reset_bootstrap_outputs()
    _copy_example_configs(store)
    source_observations = _analyze_source(args.repo)
    store.write_jsonl("evidence-index/source/source-observations.jsonl", source_observations)
    persist_runtime_records(store, runtime_records, source=args.runtime_source, dedupe_existing=False)

    runtime_observations = [RuntimeObservation(**record) for record in runtime_records]
    graph_data = build_graph(source_observations, runtime_observations)
    write_graph_state(store, graph_data)
    index = build_regression_index(
        graph_data["dependency_graph"],
        graph_data["event_catalog"],
        graph_data["journey_catalog"],
    )
    index = augment_index_with_discovered_tests(index, args.repo)
    store.write_json("indexes/regression-index.json", index)
    store.write_json("indexes/test-selection-index.json", index.get("tests", {}))
    store.write_json("indexes/source-entity-index.json", [item.model_dump(exclude_none=True) for item in source_observations])
    store.write_json("indexes/runtime-entity-index.json", runtime_records)
    baseline = {
        "services": sorted(graph_data["service_catalog"]["services"]),
        "kafka_topics": sorted(name for name, event in graph_data["event_catalog"]["events"].items() if event["type"] == "kafka"),
        "events": sorted(graph_data["event_catalog"]["events"]),
        "created_from": "bootstrap",
        "environment": args.env,
        "since": args.since,
    }
    store.write_json("baselines/accepted/source-baseline.json", baseline)
    store.write_json("baselines/accepted/runtime-baseline.json", baseline)
    print(json.dumps({"state": str(store.root), "source_observations": len(source_observations), "runtime_observations": len(runtime_observations)}, indent=2))
    return 0


def cmd_harvest_delta(args: argparse.Namespace) -> int:
    store = _state(args.repo)
    records = harvest_delta(store, args.source, args.env)
    findings, proposals = detect_drift(store)
    print(json.dumps({"records_written": len(records), "drift_findings": len(findings), "rebaseline_proposals": len(proposals)}, indent=2))
    return 0


def cmd_analyze_diff(args: argparse.Namespace) -> int:
    out = _agent_output_path(args.repo, args.out)
    result = GitDiffAnalyzer().write(args.repo, args.base, args.head, out)
    print(json.dumps({"changed_files": len(result["changed_files"]), "out": str(out)}, indent=2))
    return 0


def cmd_blast_radius(args: argparse.Namespace) -> int:
    impact = _read_json(_agent_input_path(args.repo, args.impact_file), default={})
    result = calculate_blast_radius(impact, _state(args.repo))
    out = _agent_output_path(args.repo, args.out)
    _write_json(out, result)
    print(json.dumps({"risk": result.risk, "selected_candidates": len(result.selected_test_candidates), "out": str(out)}, indent=2))
    return 0


def cmd_refresh_evidence(args: argparse.Namespace) -> int:
    blast = _read_json(_agent_input_path(args.repo, args.blast_radius), default={}) or {}
    scopes = blast.get("directly_impacted", {})
    store = _state(args.repo)
    records = harvest_delta(store, args.source, args.env)
    payload = {
        "mode": args.mode,
        "trigger": args.trigger,
        "source": args.source,
        "environment": args.env,
        "records_written": len(records),
        "full_scan_allowed": False,
        "targeted_scopes": scopes,
        "expanded": bool(records),
    }
    _write_json(_agent_output_path(args.repo, "targeted-evidence-refresh.json"), payload)
    print(json.dumps(payload, indent=2))
    return 0


def cmd_select_tests(args: argparse.Namespace) -> int:
    blast = _read_json(_agent_input_path(args.repo, args.blast_radius), default={}) or {}
    selected = select_tests(blast, _state(args.repo))
    out = _agent_output_path(args.repo, args.out)
    _write_json(out, selected)
    print(json.dumps({"tests": len(selected.tests), "out": str(out)}, indent=2))
    return 0


def cmd_run_selected(args: argparse.Namespace) -> int:
    selected = _read_json(_agent_input_path(args.repo, args.selected_tests), default={"tests": []})
    results = run_selected(selected, repo=args.repo, dry_run=args.dry_run, out=_agent_output_path(args.repo, args.out), generated_root=_state(args.repo).path("tests/generated"))
    print(json.dumps(results["summary"], indent=2))
    return 1 if results["summary"]["failed"] else 0


def cmd_evaluate_gate(args: argparse.Namespace) -> int:
    results = _read_json(_agent_input_path(args.repo, args.results), default={"tests": []})
    blast = _read_json(_agent_input_path(args.repo, args.blast_radius), default={}) or {}
    gate = evaluate_gate(results, trigger=args.trigger, blast_radius=blast)
    gate_out = _agent_output_path(args.repo, args.out)
    write_gate(gate, gate_out)
    report = build_report(
        trigger=args.trigger,
        repository=Path(args.repo).name,
        environment=args.env,
        blast_radius=blast,
        selected_tests=_read_json(_agent_input_path(args.repo, args.selected_tests), default={"tests": []}) or {"tests": []},
        results=results,
        gate=gate.model_dump(exclude_none=True),
    )
    write_json_report(report, gate_out.with_name("regression-report.json"))
    write_markdown_report(report, gate_out.with_name("regression-report.md"))
    write_human_readable_report(report, gate_out.with_name("human-readable-test-cases-and-journeys.md"), _state(args.repo).path("catalog/journeys"))
    print(json.dumps(gate.model_dump(exclude_none=True), indent=2))
    return 1 if gate.status == "fail" else (2 if gate.status == "manual_review_required" else 0)


def cmd_publish_github_result(args: argparse.Namespace) -> int:
    report = _read_json(_agent_input_path(args.repo, args.report), default={}) or {}
    result = publish_github_result(report, _agent_output_path(args.repo, args.out))
    print(json.dumps(result, indent=2))
    return 0


def cmd_release_test(args: argparse.Namespace) -> int:
    impact_file = _agent_output_path(args.repo, "release-impact-result.json")
    blast_file = _agent_output_path(args.repo, "release-blast-radius.json")
    selected_file = _agent_output_path(args.repo, "release-selected-tests.json")
    results_file = _agent_output_path(args.repo, "release-regression-results.json")
    GitDiffAnalyzer().write(args.repo, args.from_release, args.to_release, impact_file)
    blast = calculate_blast_radius(_read_json(impact_file, default={}), _state(args.repo))
    blast.trigger = "release"
    _write_json(blast_file, blast)
    selected = select_tests(blast.model_dump(exclude_none=True), _state(args.repo))
    selected.trigger = "release"
    _write_json(selected_file, selected)
    results = run_selected(selected.model_dump(exclude_none=True), repo=args.repo, dry_run=args.dry_run, out=results_file, generated_root=_state(args.repo).path("tests/generated"))
    gate = evaluate_gate(results, trigger="release", blast_radius=blast.model_dump(exclude_none=True))
    write_gate(gate, _agent_output_path(args.repo, "gate-result.json"))
    report = build_report(
        trigger="release",
        repository=Path(args.repo).name,
        environment=args.env,
        blast_radius=blast.model_dump(exclude_none=True),
        selected_tests=selected.model_dump(exclude_none=True),
        results=results,
        gate=gate.model_dump(exclude_none=True),
    )
    write_json_report(report, _agent_output_path(args.repo, "release-regression-report.json"))
    write_markdown_report(report, _agent_output_path(args.repo, "release-regression-report.md"))
    write_human_readable_report(report, _agent_output_path(args.repo, "release-human-readable-test-cases-and-journeys.md"), _state(args.repo).path("catalog/journeys"))
    print(json.dumps({"gate": gate.status, "report": "release-regression-report.json"}, indent=2))
    return 1 if gate.status == "fail" else (2 if gate.status == "manual_review_required" else 0)


def cmd_drift_check(args: argparse.Namespace) -> int:
    store = _state(args.repo)
    store.ensure()
    records = harvest_delta(store, args.source, args.env)
    findings, proposals = detect_drift(store)
    finding_dicts = [finding.model_dump(exclude_none=True) for finding in findings]
    gate = evaluate_gate({"tests": []}, trigger="drift", drift_findings=finding_dicts)
    report = build_report(
        trigger="drift",
        repository=Path(args.repo).name,
        environment=args.env,
        drift_findings=finding_dicts,
        rebaseline={"proposals": proposals},
        gate=gate.model_dump(exclude_none=True),
        evidence={"new_relic_refs": [], "cloudwatch_refs": [], "source_refs": []},
    )
    write_json_report(report, _agent_output_path(args.repo, "drift-regression-report.json"))
    write_markdown_report(report, _agent_output_path(args.repo, "drift-regression-report.md"))
    print(json.dumps({"records_written": len(records), "drift_findings": len(findings), "rebaseline_proposals": len(proposals), "gate": gate.status}, indent=2))
    return 2 if gate.status == "manual_review_required" else 0


def cmd_gap_report(args: argparse.Namespace) -> int:
    from regression_agent.regression.gap_report import build_gap_report, render_gap_report_markdown, write_gap_report
    store = _state(args.repo)
    md_path = write_gap_report(store)
    report = build_gap_report(store)
    print(render_gap_report_markdown(report))
    print(f"\nReport written to: {md_path}")
    return 1 if report["summary"]["journeys_uncovered"] > 0 else 0


def cmd_run(args: argparse.Namespace) -> int:
    direct = {"services": [], "events": [], "aws_resources": [], "external_boundaries": []}
    if args.service:
        direct["services"].append(args.service)
    if args.event:
        direct["events"].append(args.event)
    if args.journey:
        direct["services"].append(args.journey)
    impact = {"trigger": "ondemand", "changed_files": [], "directly_impacted": direct, "file_impacts": []}
    blast = calculate_blast_radius(impact, _state(args.repo))
    blast.trigger = "ondemand"
    selected = select_tests(blast.model_dump(exclude_none=True), _state(args.repo))
    results = run_selected(selected.model_dump(exclude_none=True), repo=args.repo, dry_run=args.dry_run, out=_agent_output_path(args.repo, "ondemand-regression-results.json"), generated_root=_state(args.repo).path("tests/generated"))
    gate = evaluate_gate(results, trigger="ondemand", blast_radius=blast.model_dump(exclude_none=True))
    report = build_report(
        trigger="ondemand",
        repository=Path(args.repo).name,
        environment=args.env,
        blast_radius=blast.model_dump(exclude_none=True),
        selected_tests=selected.model_dump(exclude_none=True),
        results=results,
        gate=gate.model_dump(exclude_none=True),
    )
    write_json_report(report, _agent_output_path(args.repo, "ondemand-regression-report.json"))
    write_markdown_report(report, _agent_output_path(args.repo, "ondemand-regression-report.md"))
    write_human_readable_report(report, _agent_output_path(args.repo, "ondemand-human-readable-test-cases-and-journeys.md"), _state(args.repo).path("catalog/journeys"))
    print(json.dumps({"gate": gate.status, "tests": len(selected.tests)}, indent=2))
    return 1 if gate.status == "fail" else (2 if gate.status == "manual_review_required" else 0)


def cmd_diff_test(args: argparse.Namespace) -> int:
    store = _state(args.repo)
    impact = GitDiffAnalyzer().analyze(args.repo, args.base, args.head)
    impact["trigger"] = "local_diff"
    blast = calculate_blast_radius(impact, store)
    blast.trigger = "local_diff"
    selected = select_tests(blast.model_dump(exclude_none=True), store)
    results = run_selected(selected.model_dump(exclude_none=True), repo=args.repo, dry_run=args.dry_run, out=_agent_output_path(args.repo, args.out), generated_root=store.path("tests/generated"))

    # Also check for drift findings (from existing state)
    drift_findings_data, _ = detect_drift(store)
    drift_finding_dicts = [f.model_dump(exclude_none=True) for f in drift_findings_data]

    gate = evaluate_gate(results, trigger="local_diff", blast_radius=blast.model_dump(exclude_none=True), drift_findings=drift_finding_dicts)
    report = build_report(
        trigger="local_diff",
        repository=Path(args.repo).name,
        environment=args.env,
        blast_radius=blast.model_dump(exclude_none=True),
        selected_tests=selected.model_dump(exclude_none=True),
        results=results,
        gate=gate.model_dump(exclude_none=True),
        drift_findings=drift_finding_dicts,
    )
    # Single consolidated report file
    report_path = _agent_output_path(args.repo, "regression-report.md")
    write_json_report(report, _agent_output_path(args.repo, "regression-report.json"))
    write_markdown_report(report, report_path)
    write_human_readable_report(report, _agent_output_path(args.repo, "regression-report-details.md"), store.path("catalog/journeys"))
    write_gate(gate, _agent_output_path(args.repo, "gate-result.json"))
    print(json.dumps({"gate": gate.status, "report": str(report_path)}, indent=2))
    return 1 if gate.status == "fail" else (2 if gate.status == "manual_review_required" else 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="regression-agent")
    parser.add_argument("--verbose", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)

    bootstrap = subparsers.add_parser("bootstrap")
    bootstrap.add_argument("--repo", default=".")
    bootstrap.add_argument("--env", default="prod")
    bootstrap.add_argument("--since", default="14 days ago")
    bootstrap.add_argument("--runtime-source", default="all", choices=["all", "newrelic", "cloudwatch"])
    bootstrap.set_defaults(func=cmd_bootstrap)

    harvest = subparsers.add_parser("harvest-delta")
    harvest.add_argument("--source", default="all", choices=["all", "newrelic", "cloudwatch"])
    harvest.add_argument("--env", default="prod")
    harvest.add_argument("--repo", default=".")
    harvest.set_defaults(func=cmd_harvest_delta)

    analyze = subparsers.add_parser("analyze-diff")
    analyze.add_argument("--base", required=True)
    analyze.add_argument("--head", required=True)
    analyze.add_argument("--out", default="impact-result.json")
    analyze.add_argument("--repo", default=".")
    analyze.set_defaults(func=cmd_analyze_diff)

    blast = subparsers.add_parser("blast-radius")
    blast.add_argument("--impact-file", required=True)
    blast.add_argument("--out", default="blast-radius.json")
    blast.add_argument("--repo", default=".")
    blast.set_defaults(func=cmd_blast_radius)

    refresh = subparsers.add_parser("refresh-evidence")
    refresh.add_argument("--mode", default="targeted")
    refresh.add_argument("--trigger", default="pr")
    refresh.add_argument("--blast-radius", required=True)
    refresh.add_argument("--source", default="all", choices=["all", "newrelic", "cloudwatch"])
    refresh.add_argument("--env", default="prod")
    refresh.add_argument("--repo", default=".")
    refresh.set_defaults(func=cmd_refresh_evidence)

    select = subparsers.add_parser("select-tests")
    select.add_argument("--blast-radius", required=True)
    select.add_argument("--out", default="selected-tests.json")
    select.add_argument("--repo", default=".")
    select.set_defaults(func=cmd_select_tests)

    run_selected_parser = subparsers.add_parser("run-selected")
    run_selected_parser.add_argument("--selected-tests", required=True)
    run_selected_parser.add_argument("--repo", default=".")
    run_selected_parser.add_argument("--out", default="regression-results.json")
    run_selected_parser.add_argument("--dry-run", action="store_true")
    run_selected_parser.set_defaults(func=cmd_run_selected)

    gate = subparsers.add_parser("evaluate-gate")
    gate.add_argument("--trigger", default="pr")
    gate.add_argument("--results", default="regression-results.json")
    gate.add_argument("--blast-radius", default="blast-radius.json")
    gate.add_argument("--selected-tests", default="selected-tests.json")
    gate.add_argument("--out", default="gate-result.json")
    gate.add_argument("--repo", default=".")
    gate.add_argument("--env", default="test")
    gate.set_defaults(func=cmd_evaluate_gate)

    publish = subparsers.add_parser("publish-github-result")
    publish.add_argument("--report", default="regression-report.json")
    publish.add_argument("--out", default="regression-report.md")
    publish.add_argument("--repo", default=".")
    publish.set_defaults(func=cmd_publish_github_result)

    release = subparsers.add_parser("release-test")
    release.add_argument("--from-release", required=True)
    release.add_argument("--to-release", required=True)
    release.add_argument("--env", default="test")
    release.add_argument("--repo", default=".")
    release.add_argument("--dry-run", action="store_true")
    release.set_defaults(func=cmd_release_test)

    drift = subparsers.add_parser("drift-check")
    drift.add_argument("--mode", default="delta")
    drift.add_argument("--env", default="prod")
    drift.add_argument("--repo", default=".")
    drift.add_argument("--source", default="all", choices=["all", "newrelic", "cloudwatch"])
    drift.set_defaults(func=cmd_drift_check)

    gap = subparsers.add_parser("gap-report")
    gap.add_argument("--repo", default=".")
    gap.set_defaults(func=cmd_gap_report)

    run = subparsers.add_parser("run")
    run.add_argument("--service")
    run.add_argument("--journey")
    run.add_argument("--event")
    run.add_argument("--env", default="test")
    run.add_argument("--tier", default="standard")
    run.add_argument("--include-downstream", default="true")
    run.add_argument("--repo", default=".")
    run.add_argument("--dry-run", action="store_true")
    run.set_defaults(func=cmd_run)

    diff = subparsers.add_parser("diff-test")
    diff.add_argument("--base", default="HEAD~1")
    diff.add_argument("--head", default="HEAD")
    diff.add_argument("--env", default="dev")
    diff.add_argument("--tier", default="fast")
    diff.add_argument("--repo", default=".")
    diff.add_argument("--out", default="regression-result.json")
    diff.add_argument("--dry-run", action="store_true")
    diff.set_defaults(func=cmd_diff_test)

    return parser


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    try:
        return args.func(args)
    except Exception as exc:
        print(json.dumps({"error": str(exc), "command": args.command}, indent=2), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
