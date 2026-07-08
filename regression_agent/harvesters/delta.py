from __future__ import annotations

from regression_agent.evidence.fingerprints import stable_fingerprint
from regression_agent.evidence.redaction import Redactor
from regression_agent.evidence.store import StateStore
from regression_agent.harvesters.checkpoints import read_checkpoint, update_checkpoint
from regression_agent.harvesters.cloudwatch import CloudWatchHarvester
from regression_agent.harvesters.newrelic import NewRelicHarvester


def _sources(source: str) -> list[str]:
    return ["newrelic", "cloudwatch"] if source == "all" else [source]


def _harvesters() -> dict[str, NewRelicHarvester | CloudWatchHarvester]:
    return {
        "newrelic": NewRelicHarvester(),
        "cloudwatch": CloudWatchHarvester(),
    }


def validate_harvest_configuration(source: str) -> None:
    harvesters = _harvesters()
    for source_name in _sources(source):
        harvester = harvesters[source_name]
        validate = getattr(harvester, "validate_configuration", None)
        if validate:
            validate()


def collect_runtime_records(store: StateStore, source: str, environment: str) -> list[dict]:
    validate_harvest_configuration(source)
    store.ensure()
    harvesters = _harvesters()
    redactor = Redactor()
    records: list[dict] = []

    for source_name in _sources(source):
        harvester = harvesters[source_name]
        checkpoint = read_checkpoint(store, source_name)
        observations = harvester.harvest(environment=environment, checkpoint=checkpoint)
        for observation in observations:
            data = observation.model_dump(exclude_none=True)
            redacted = redactor.redact(data)
            data = redacted.value
            data["redaction_status"] = redacted.status
            data["id"] = stable_fingerprint(data, prefix="obs")
            records.append(data)
    return records


def persist_runtime_records(store: StateStore, records: list[dict], *, source: str = "all", dedupe_existing: bool = True) -> list[dict]:
    store.ensure()
    existing_ids = {record.get("id") for record in store.read_jsonl("evidence-index/runtime/runtime-observations.jsonl")} if dedupe_existing else set()
    written: list[dict] = []
    for record in records:
        if record.get("id") in existing_ids:
            continue
        existing_ids.add(record.get("id"))
        written.append(record)
    if written:
        store.append_jsonl("evidence-index/runtime/runtime-observations.jsonl", written)
    for source_name in _sources(source):
        update_checkpoint(store, str(source_name), records_written=sum(1 for record in written if record.get("source_backend") == source_name))
    return written


def harvest_delta(store: StateStore, source: str, environment: str) -> list[dict]:
    return persist_runtime_records(store, collect_runtime_records(store, source, environment), source=source)
