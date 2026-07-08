from __future__ import annotations

from regression_agent.drift.classifier import DriftFinding, classify_drift
from regression_agent.drift.rebaseline import create_rebaseline_proposal
from regression_agent.evidence.store import StateStore


def detect_drift(store: StateStore) -> tuple[list[DriftFinding], list[dict]]:
    accepted = store.read_json("baselines/accepted/runtime-baseline.json", default={}) or {}
    runtime = store.read_jsonl("evidence-index/runtime/runtime-observations.jsonl")
    findings: list[DriftFinding] = []

    # --- Structural drift: Kafka topics ---
    expected_topics = set(accepted.get("kafka_topics", []))
    observed_topics = {record.get("kafka_topic") for record in runtime if record.get("kafka_topic")}
    if expected_topics and observed_topics - expected_topics:
        finding = classify_drift(
            {"fields": sorted(expected_topics)},
            {"fields": sorted(observed_topics)},
            "kafka_topic_drift",
            {"affected_services": sorted({record.get("service_name") for record in runtime if record.get("kafka_topic") in observed_topics - expected_topics})},
        )
        if finding:
            findings.append(finding)

    proposals = [
        create_rebaseline_proposal(finding).model_dump(exclude_none=True)
        for finding in findings
        if finding.action.create_rebaseline_proposal
    ]
    for finding in findings:
        store.write_json(f"drift/open/{finding.id}.json", finding.model_dump(exclude_none=True))
    for proposal in proposals:
        store.write_json(f"baselines/proposed/{proposal['id']}.json", proposal)
    return findings, proposals
