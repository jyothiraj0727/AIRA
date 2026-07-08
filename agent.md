# AIRA Agent Guide

This repository contains the AIRA regression intelligence agent. The active implementation lives in `regression-agent/` and is driven by the original build spec in `ai_build_spec_regression_agent.md`.

## Mission

The agent turns source-code impact plus live runtime evidence into selected regression tests, generated safety checks, gate results, and human-readable journey reports.

It is currently focused on:

- Spring Boot service discovery
- Kafka producer and consumer contract discovery
- AWS Lambda, SQS, SNS, EventBridge, S3, and CloudWatch evidence
- New Relic runtime evidence from live NerdGraph queries
- PR, release, drift, on-demand, and local-diff regression workflows

## Repository Layout

- `ai_build_spec_regression_agent.md`: original build spec and product intent.
- `regression-agent/`: Python package and CLI implementation.
- `regression-agent/.env`: local runtime configuration. Do not commit or print secret values.
- `regression-agent/.regression-agent-state/`: agent-owned evidence, generated tests, reports, checkpoints, and indexes.
- `regression-agent/.github/`: Copilot command-agent guidance.

## Non-Negotiable Rules

- Do not write regression state, reports, generated tests, Maven targets, or checkpoints into target source repositories.
- Generated regression outputs belong under `regression-agent/.regression-agent-state/<repo-name-hash>/` unless `REGRESSION_AGENT_STATE_ROOT` is explicitly set.
- Source repositories are inputs. Treat them as read-only unless the user explicitly asks for source changes.
- New Relic and CloudWatch harvesting must use live telemetry configuration. Do not fake harvest results.
- Never print API keys, account secrets, AWS credentials, session tokens, or full `.env` contents.
- Maven regression tests must run in copied temporary workspaces when the agent injects generated tests or test-only configuration.
- Generated tests should use real DTOs/contracts from the target repo where possible, not placeholder-only assertions.

## Environment

Run commands from `regression-agent/` unless the command explicitly points at a target repo.

The CLI auto-loads `.env` from the agent folder. Required New Relic variables:

```bash
NEW_RELIC_API_KEY=...
NEW_RELIC_ACCOUNT_ID=...
```

Optional New Relic variables:

```bash
NEW_RELIC_REGION=US
NEW_RELIC_LOOKBACK_MINUTES=30
NEW_RELIC_TIMEOUT_SECONDS=30
NEW_RELIC_NRQL=...
NEW_RELIC_TRANSACTION_NRQL=...
NEW_RELIC_INCLUDE_TRANSACTIONS=true
```

CloudWatch requires:

```bash
AWS_REGION=...
# or AWS_DEFAULT_REGION=...
CLOUDWATCH_LOG_GROUPS=/aws/app/order-service,/aws/app/payment-service
```

Optional CloudWatch variables:

```bash
CLOUDWATCH_LOG_QUERY=...
CLOUDWATCH_LOOKBACK_MINUTES=30
CLOUDWATCH_QUERY_TIMEOUT_SECONDS=60
CLOUDWATCH_QUERY_POLL_SECONDS=2
```

## Install And Refresh

Use the editable package install from the agent folder:

```bash
cd /Users/solomondagnachew/Downloads/AIRA/regression-agent
python -m pip install -e .
```

If the shell command `regression-agent` does not pick up recent source edits, reinstall editable mode or use the venv Python directly.

## Common Commands

Show command surface:

```bash
regression-agent --help
```

Bootstrap source and runtime evidence for a repo:

```bash
regression-agent bootstrap \
  --repo /path/to/source-repo \
  --env prod \
  --since "14 days ago" \
  --runtime-source newrelic
```

Harvest live runtime deltas:

```bash
regression-agent harvest-delta \
  --source newrelic \
  --env prod \
  --repo /path/to/source-repo
```

Use `--source all` only when both New Relic and CloudWatch are configured.

PR-style flow:

```bash
regression-agent analyze-diff \
  --repo /path/to/source-repo \
  --base origin/main \
  --head HEAD \
  --out .regression-intel/reports/pr/impact-result.json

regression-agent blast-radius \
  --repo /path/to/source-repo \
  --impact-file .regression-intel/reports/pr/impact-result.json \
  --out .regression-intel/reports/pr/blast-radius.json

regression-agent select-tests \
  --repo /path/to/source-repo \
  --blast-radius .regression-intel/reports/pr/blast-radius.json \
  --out .regression-intel/reports/pr/selected-tests.json

regression-agent run-selected \
  --repo /path/to/source-repo \
  --selected-tests .regression-intel/reports/pr/selected-tests.json \
  --out .regression-intel/reports/pr/regression-results.json

regression-agent evaluate-gate \
  --repo /path/to/source-repo \
  --trigger pr \
  --env prod \
  --results .regression-intel/reports/pr/regression-results.json \
  --blast-radius .regression-intel/reports/pr/blast-radius.json \
  --selected-tests .regression-intel/reports/pr/selected-tests.json \
  --out .regression-intel/reports/pr/gate-result.json
```

Legacy-looking `.regression-intel/...` paths are remapped into the agent state folder. They should not create files in the source repo.

## Spring Boot Kafka Repo Example

For the local Spring sample repo:

```bash
SPRING_REPO=/Users/solomondagnachew/Downloads/springboot-kafka-microservices
AIRA=/Users/solomondagnachew/Downloads/AIRA/regression-agent

cd "$AIRA"
regression-agent harvest-delta --source newrelic --env prod --repo "$SPRING_REPO"
regression-agent run-selected \
  --selected-tests "$AIRA/.regression-agent-state/springboot-kafka-microservices-38769a6c/reports/pr-spring/selected-tests.json" \
  --repo "$SPRING_REPO" \
  --out .regression-intel/reports/pr-spring/regression-results.json
regression-agent evaluate-gate \
  --trigger pr \
  --repo "$SPRING_REPO" \
  --env prod \
  --results .regression-intel/reports/pr-spring/regression-results.json \
  --blast-radius .regression-intel/reports/pr-spring/blast-radius.json \
  --selected-tests .regression-intel/reports/pr-spring/selected-tests.json \
  --out .regression-intel/reports/pr-spring/gate-result.json
```

Expected output locations:

- Regression report: `regression-agent/.regression-agent-state/<repo-hash>/reports/.../regression-report.md`
- Human-readable journeys: `regression-agent/.regression-agent-state/<repo-hash>/reports/.../human-readable-test-cases-and-journeys.md`
- Generated Java tests: `regression-agent/.regression-agent-state/<repo-hash>/tests/generated/`
- Runtime observations: `regression-agent/.regression-agent-state/<repo-hash>/evidence-index/runtime/runtime-observations.jsonl`
- Checkpoints: `regression-agent/.regression-agent-state/<repo-hash>/checkpoints/`

## Generated Tests

When a selected Maven test is missing from the source repo, the agent may generate a Java test under agent state. During execution it:

1. Copies the target repo to a temporary workspace.
2. Injects the generated test into the temp copy.
3. Adds test-only Spring properties/dependencies in the temp copy when needed.
4. Runs Maven in the temp module.
5. Deletes the temp workspace.
6. Records `source_repo_written: false` in the result metadata.

For the Spring Boot Kafka repo, generated tests should build real `OrderEvent`, `OrderDTO`, and `OrderItemDTO` payloads, verify producer/consumer contracts, and exercise safe controller/service journeys with local recording test doubles where external systems would otherwise be required.

## Verification Checklist

After meaningful changes, run:

```bash
cd /Users/solomondagnachew/Downloads/AIRA/regression-agent
/private/tmp/regression-agent-venv/bin/python -m pytest
```

Then run the target regression flow and confirm:

- `summary.failed` is `0`.
- `summary.generated_proposal` is `0` unless generation is intentionally only proposed.
- Gate status is `pass`.
- Generated tests live under `.regression-agent-state/`.
- The target source repo has no new `.regression-intel`, generated Java tests, `target/`, report, or JUnit files.

Useful source-repo cleanliness check:

```bash
find /path/to/source-repo -maxdepth 5 -type f \
  \( -path '*src/test/java/generated/*' \
  -o -name '*ContractTest.java' \
  -o -name '*JourneyTest.java' \
  -o -name 'regression-results.json' \
  -o -name 'junit.xml' \
  -o -name 'regression-report.md' \) -print
```

## Troubleshooting

If New Relic harvesting says credentials are missing:

- Confirm commands run from `regression-agent/`, or that the installed CLI is loading the agent `.env`.
- Confirm `NEW_RELIC_API_KEY` and `NEW_RELIC_ACCOUNT_ID` are present in `regression-agent/.env`.
- Reinstall/refresh the editable CLI if source changes are not reflected.

If `harvest-delta --source all` fails on CloudWatch:

- Use `--source newrelic` until AWS variables and log groups are configured.
- Configure `AWS_REGION` or `AWS_DEFAULT_REGION` plus `CLOUDWATCH_LOG_GROUPS`.

If generated Maven tests fail unexpectedly:

- Inspect the generated test under `.regression-agent-state/<repo-hash>/tests/generated/<TestId>/`.
- Inspect the corresponding test result stdout/stderr in `regression-results.json`.
- Keep fixes in the agent generator unless the user explicitly asks to edit the source repo.

## Copilot Command Agent

Copilot guidance files live in `regression-agent/.github/`:

- `.github/copilot-instructions.md`
- `.github/prompts/regression-agent-commands.prompt.md`
- `.github/chatmodes/regression-agent-command-agent.chatmode.md`

Use that guidance for command execution flows. Use this root `agent.md` as the repo-level operating contract.
