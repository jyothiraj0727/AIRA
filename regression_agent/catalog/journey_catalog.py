from __future__ import annotations

from typing import Any


def build_journey_catalog(services: dict[str, dict], events: dict[str, dict]) -> dict[str, Any]:
    journeys: dict[str, dict[str, Any]] = {}

    def ensure(name: str) -> dict[str, Any]:
        return journeys.setdefault(name, {"name": name, "services": [], "events": [], "routes": [], "tests": []})

    for service_name, service in services.items():
        for route in service.get("routes", []):
            if "checkout" in route.lower() or "order" in route.lower():
                journey = ensure("checkout-happy-path")
                journey["services"].append(service_name)
                journey["routes"].append(route)
            else:
                journey = ensure(f"{service_name}-basic")
                journey["services"].append(service_name)
                journey["routes"].append(route)

    for event_name, event in events.items():
        target = "checkout-fraud-rejected" if "fraud" in event_name else ("checkout-happy-path" if "checkout" in event_name or "order" in event_name else f"{event_name}-journey")
        journey = ensure(target)
        journey["events"].append(event_name)
        journey["services"].extend(event.get("producers", []))
        journey["services"].extend(event.get("consumers", []))

    for name, journey in journeys.items():
        if not journey["tests"]:
            journey["tests"].append("".join(part.title() for part in name.split("-")) + "JourneyTest")
        for key in ["services", "events", "routes", "tests"]:
            journey[key] = sorted(set(journey[key]))
    return {"journeys": journeys}
