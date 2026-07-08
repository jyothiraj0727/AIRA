from __future__ import annotations

from regression_agent.evidence.normalizer import now_iso
from regression_agent.evidence.store import StateStore


def read_checkpoint(store: StateStore, source: str, name: str = "default") -> dict:
    return store.read_checkpoint(source, name)


def update_checkpoint(store: StateStore, source: str, name: str = "default", records_written: int = 0) -> dict:
    checkpoint = {"last_successful_end_time": now_iso(), "records_written": records_written}
    store.write_checkpoint(source, name, checkpoint)
    return checkpoint
