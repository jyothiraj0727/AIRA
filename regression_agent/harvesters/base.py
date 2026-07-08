from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from regression_agent.evidence.models import RuntimeObservation


class Harvester(ABC):
    source_name: str

    @abstractmethod
    def harvest(self, *, environment: str, checkpoint: dict[str, Any] | None = None) -> list[RuntimeObservation]:
        raise NotImplementedError
