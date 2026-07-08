from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from regression_agent.evidence.normalizer import normalize_records
from regression_agent.harvesters.base import Harvester
from regression_agent.harvesters.time_window import checkpoint_window, iso_z


class NewRelicHarvester(Harvester):
    source_name = "newrelic"

    def validate_configuration(self) -> None:
        if not os.environ.get("NEW_RELIC_API_KEY") or not os.environ.get("NEW_RELIC_ACCOUNT_ID"):
            raise RuntimeError("New Relic harvesting requires NEW_RELIC_API_KEY and NEW_RELIC_ACCOUNT_ID")
        try:
            int(os.environ["NEW_RELIC_ACCOUNT_ID"])
        except ValueError as exc:
            raise RuntimeError("NEW_RELIC_ACCOUNT_ID must be an integer") from exc

    def _endpoint(self) -> str:
        region = os.environ.get("NEW_RELIC_REGION", "US").upper()
        return "https://api.eu.newrelic.com/graphql" if region == "EU" else "https://api.newrelic.com/graphql"

    def _nrql_queries(self, checkpoint: dict[str, Any] | None) -> dict[str, str]:
        lookback = int(os.environ.get("NEW_RELIC_LOOKBACK_MINUTES", "30"))
        start, end = checkpoint_window(checkpoint, lookback)
        configured_log_query = os.environ.get("NEW_RELIC_NRQL")
        configured_transaction_query = os.environ.get("NEW_RELIC_TRANSACTION_NRQL")
        include_transactions = os.environ.get("NEW_RELIC_INCLUDE_TRANSACTIONS", "true").lower() not in {"0", "false", "no"}

        queries = {
            "logs": configured_log_query
            or (
                "SELECT * FROM Log "
                f"SINCE '{iso_z(start)}' UNTIL '{iso_z(end)}' "
                "LIMIT MAX"
            )
        }
        if include_transactions:
            queries["transactions"] = configured_transaction_query or (
                "SELECT * FROM Transaction "
                f"SINCE '{iso_z(start)}' UNTIL '{iso_z(end)}' "
                "LIMIT MAX"
            )
        return queries

    def _request(self, api_key: str, account: int, queries: dict[str, str]) -> dict[str, Any]:
        fields = " ".join(
            f"{alias}: nrql(query: {json.dumps(nrql)}) {{ results }}"
            for alias, nrql in queries.items()
        )
        query = (
            "query($accountId: Int!) { "
            "actor { account(id: $accountId) { "
            f"{fields} "
            "} } }"
        )
        payload = json.dumps({"query": query, "variables": {"accountId": account}}).encode("utf-8")
        request = Request(
            self._endpoint(),
            data=payload,
            headers={"API-Key": api_key, "Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=int(os.environ.get("NEW_RELIC_TIMEOUT_SECONDS", "30"))) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"New Relic NerdGraph request failed: HTTP {exc.code} {body}") from exc
        except URLError as exc:
            raise RuntimeError(f"New Relic NerdGraph request failed: {exc.reason}") from exc

    def harvest(self, *, environment: str, checkpoint: dict[str, Any] | None = None):
        self.validate_configuration()
        api_key = os.environ["NEW_RELIC_API_KEY"]
        account = int(os.environ["NEW_RELIC_ACCOUNT_ID"])
        queries = self._nrql_queries(checkpoint)
        data = self._request(api_key, account, queries)

        if data.get("errors"):
            raise RuntimeError(f"New Relic NerdGraph returned errors: {data['errors']}")
        account_payload = (
            data.get("data", {})
            .get("actor", {})
            .get("account", {})
        )
        if not isinstance(account_payload, dict):
            raise RuntimeError("New Relic NerdGraph response did not contain an account payload")

        results: list[dict[str, Any]] = []
        if "nrql" in account_payload:
            legacy_results = account_payload.get("nrql", {}).get("results", [])
            if not isinstance(legacy_results, list):
                raise RuntimeError("New Relic NerdGraph response did not contain a results list")
            results.extend(record for record in legacy_results if isinstance(record, dict))
        else:
            for alias in queries:
                query_result = account_payload.get(alias, {})
                query_records = query_result.get("results", []) if isinstance(query_result, dict) else []
                if not isinstance(query_records, list):
                    raise RuntimeError(f"New Relic NerdGraph response for {alias} did not contain a results list")
                for record in query_records:
                    if isinstance(record, dict):
                        enriched = dict(record)
                        if alias == "transactions":
                            enriched.setdefault("eventType", "Transaction")
                        elif alias == "logs":
                            enriched.setdefault("eventType", "Log")
                        enriched.setdefault("newrelic.query_alias", alias)
                        results.append(enriched)
        return normalize_records(results, source_backend="newrelic", environment=environment)
