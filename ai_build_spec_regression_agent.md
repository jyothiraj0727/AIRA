# AI Build Specification  
## Observability-Driven Regression Intelligence Platform  
### Focused First Delivery: Spring Boot, Kafka/MSK, AWS Lambda, EventBridge, SNS, SQS, S3, New Relic, CloudWatch, GitHub

---

## 0. Purpose of This Document

This is an **AI-coding-agent implementation specification**.

It is intentionally more concrete than the architecture/developer spec.

The AI coding agent must use this document to build a working first delivery implementation.

The first delivery must implement the original requirement only:

```text
Inputs:
- Production logs in New Relic
- Production logs in CloudWatch
- GitHub repositories containing:
  - Spring Boot services
  - Kafka / AWS MSK producers and consumers
  - AWS Lambda services
  - AWS EventBridge
  - AWS SNS
  - AWS SQS
  - AWS S3

Processing:
- Test cases
- Journeys
- Service catalog
- Event catalog
- Dependency maps
- Blast radius
- Drift detection
- Rebaseline proposals

Outputs:
1. PR regression
2. Release regression
3. Drift handling
4. On-demand / CI-CD regression
5. Developer pre-PR git-diff regression
```

---

## 1. Critical Scope Rule

The first delivery must **not** implement deep adapters for:

```text
- Salesforce
- SAP
- MuleSoft
- commercetools
- Adobe Experience Manager
- Adobe Analytics
- Camunda
- Splunk
```

These may appear only as **external boundary names** if detected in Spring Boot/AWS code or logs.

Example allowed first-delivery representation:

```yaml
external_boundary:
  name: salesforce-order-api
  type: external_system_boundary
  detected_from:
    - code
    - logs
  first_delivery_handling: boundary_only
```

The AI agent must not build Salesforce metadata parsing, SAP IDoc parsing, Mule XML parsing, AEM parsing, Camunda BPMN parsing, or commercetools parsing in the first delivery.

---

## 2. Implementation Goal

Build a working CLI and GitHub Actions compatible tool named:

```text
regression-agent
```

The tool must:

```text
1. Bootstrap an initial evidence/index state from repository + New Relic/CloudWatch logs.
2. Run scheduled delta harvest without full log scans.
3. Analyze source code and config.
4. Build service catalog.
5. Build event catalog.
6. Build dependency graph.
7. Build journey graph.
8. Calculate blast radius.
9. Select impacted regression tests.
10. Generate missing safe test manifests.
11. Run selected tests where available.
12. Evaluate PR/release/on-demand/local gates.
13. Detect drift.
14. Create rebaseline proposals.
15. Produce Markdown, JSON, and JUnit XML reports.
```

---

## 3. Technology Requirements

### 3.1 Required implementation language

Use:

```text
Python 3.11+
```

for the first delivery CLI and analysis engine.

Reason:

```text
- Fast to build
- Easy JSON/YAML processing
- Easy Git diff parsing
- Works well in GitHub Actions
- Can orchestrate Java/Maven/Gradle tests
- Can query New Relic and CloudWatch APIs
```

### 3.2 Java test execution support

The tool must support executing Java tests from repositories using:

```text
- Maven
- Gradle
```

The tool must not assume all repositories use the same build system.

Detection:

```text
if pom.xml exists:
  use Maven

if build.gradle or build.gradle.kts exists:
  use Gradle
```

---

## 4. Repository Layout to Build

The AI coding agent must create this project structure.

```text
regression-agent/
  pyproject.toml
  README.md

  regression_agent/
    __init__.py
    cli.py

    config/
      __init__.py
      loader.py
      models.py

    logging/
      __init__.py
      setup.py

    evidence/
      __init__.py
      models.py
      fingerprints.py
      redaction.py
      normalizer.py
      store.py

    harvesters/
      __init__.py
      base.py
      newrelic.py
      cloudwatch.py
      delta.py
      checkpoints.py

    source_analyzers/
      __init__.py
      base.py
      java_spring.py
      kafka.py
      aws.py
      lambda_analyzer.py
      github_diff.py

    catalog/
      __init__.py
      service_catalog.py
      event_catalog.py
      dependency_catalog.py
      journey_catalog.py

    graph/
      __init__.py
      models.py
      builder.py
      blast_radius.py

    regression/
      __init__.py
      index.py
      selector.py
      manifests.py
      generator.py
      runner.py
      gate.py

    drift/
      __init__.py
      detector.py
      classifier.py
      rebaseline.py

    reports/
      __init__.py
      markdown.py
      json_report.py
      junit.py
      github.py

    workflows/
      regression-pr.yml
      regression-release.yml
      regression-drift.yml
      regression-ondemand.yml

  tests/
    unit/
      test_fingerprints.py
      test_redaction.py
      test_normalizer.py
      test_blast_radius.py
      test_selector.py
      test_drift_classifier.py

    fixtures/
      logs/
        newrelic_checkout_structured.json
        newrelic_checkout_semistructured.json
        cloudwatch_lambda_sqs_s3.txt
      repos/
        springboot-kafka-sample/
        lambda-sqs-s3-sample/
      expected/
        service_catalog.json
        event_catalog.json
        dependency_graph.json
        blast_radius_pr.json
        selected_tests.json

  examples/
    config/
      platform.yml
      gate-policy.yml
      delta-scan-policy.yml
      rebaseline-policy.yml
      redaction-rules.yml

    sample-state/
      .regression-intel/

  scripts/
    install-dev.sh
    run-local-example.sh
```

---

## 5. CLI Commands to Implement

Implement the executable command:

```bash
regression-agent
```

The CLI must support the following commands.

---

### 5.1 bootstrap

```bash
regression-agent bootstrap \
  --repo . \
  --env prod \
  --since "14 days ago"
```

Must:

```text
1. Analyze source.
2. Harvest New Relic logs for configured services.
3. Harvest CloudWatch logs for configured log groups.
4. Normalize runtime evidence.
5. Build service catalog.
6. Build event catalog.
7. Build dependency graph.
8. Build journey graph.
9. Build regression index.
10. Create initial accepted baselines.
11. Write state to .regression-intel/.
```

Output files:

```text
.regression-intel/catalog/services/*.json
.regression-intel/catalog/events/*.json
.regression-intel/catalog/dependencies/*.json
.regression-intel/catalog/journeys/*.json
.regression-intel/graph/dependency-graph.json
.regression-intel/graph/journey-graph.json
.regression-intel/graph/blast-radius-graph.json
.regression-intel/indexes/regression-index.json
.regression-intel/indexes/test-selection-index.json
.regression-intel/baselines/accepted/*.json
```

---

### 5.2 harvest-delta

```bash
regression-agent harvest-delta \
  --source all \
  --env prod
```

Must:

```text
1. Read checkpoints.
2. Query only new logs since checkpoint minus overlap window.
3. Normalize logs.
4. Redact sensitive values.
5. Deduplicate evidence using fingerprints.
6. Update runtime evidence index.
7. Update observed dependencies/events/journeys.
8. Detect drift candidates.
9. Update checkpoint only after successful write.
```

Output files:

```text
.regression-intel/checkpoints/newrelic/*.json
.regression-intel/checkpoints/cloudwatch/*.json
.regression-intel/evidence-index/runtime/*.jsonl
.regression-intel/drift/open/*.json
```

---

### 5.3 analyze-diff

```bash
regression-agent analyze-diff \
  --base origin/main \
  --head HEAD \
  --out impact-result.json
```

Must:

```text
1. Run git diff between base and head.
2. Identify changed files.
3. Classify changed files.
4. Map changed files to canonical entities.
5. Output impact-result.json.
```

Must classify at least:

```text
- spring_boot_controller
- spring_boot_service
- kafka_producer
- kafka_consumer
- dto_or_payload_model
- application_config
- lambda_handler
- terraform_or_iac
- github_workflow
- test_file
- unknown
```

---

### 5.4 blast-radius

```bash
regression-agent blast-radius \
  --impact-file impact-result.json \
  --out blast-radius.json
```

Must:

```text
1. Load impact-result.json.
2. Load dependency graph.
3. Load journey graph.
4. Load event catalog.
5. Load service catalog.
6. Expand direct impact.
7. Expand downstream impact.
8. Expand upstream impact.
9. Expand journey impact.
10. Map impacted items to regression tests.
11. Calculate risk.
12. Output blast-radius.json.
```

---

### 5.5 refresh-evidence

```bash
regression-agent refresh-evidence \
  --mode targeted \
  --trigger pr \
  --blast-radius blast-radius.json
```

Must:

```text
1. Read blast-radius.json.
2. Determine impacted service/log scopes.
3. Query only impacted New Relic/CloudWatch scopes.
4. Normalize and merge evidence.
5. Update runtime index.
6. Optionally expand blast radius if new runtime dependency is found.
```

Must not perform a full log scan.

---

### 5.6 select-tests

```bash
regression-agent select-tests \
  --blast-radius blast-radius.json \
  --out selected-tests.json
```

Must:

```text
1. Load blast radius.
2. Load regression index.
3. Load test manifests.
4. Select tests by direct, downstream, upstream, journey, drift, and risk impact.
5. Explain why every test was selected.
6. Output selected-tests.json.
```

---

### 5.7 run-selected

```bash
regression-agent run-selected \
  --selected-tests selected-tests.json
```

Must:

```text
1. Read selected-tests.json.
2. Group tests by runner.
3. Run available tests.
4. Mark unavailable/generated-only tests as proposed or not-runnable.
5. Produce regression-results.json.
6. Produce junit.xml.
```

For first delivery, support:

```text
- Maven test execution
- Gradle test execution
- dry-run mode
```

Required option:

```bash
regression-agent run-selected \
  --selected-tests selected-tests.json \
  --dry-run
```

---

### 5.8 evaluate-gate

```bash
regression-agent evaluate-gate \
  --trigger pr \
  --results regression-results.json
```

Must:

```text
1. Load gate policy.
2. Evaluate pass/fail/warning/manual_review_required.
3. Consider failed tests.
4. Consider missing tests.
5. Consider blast radius confidence.
6. Consider drift findings.
7. Consider behavior change intent.
8. Produce gate-result.json.
```

---

### 5.9 publish-github-result

```bash
regression-agent publish-github-result \
  --report regression-report.json
```

Must:

```text
1. Create PR-friendly Markdown output.
2. If GitHub token and PR context exist, post/update PR comment.
3. If not, write report only.
```

The first delivery may implement GitHub posting as optional.

---

### 5.10 release-test

```bash
regression-agent release-test \
  --from-release v1.7.0 \
  --to-release v1.8.0 \
  --env test
```

Must:

```text
1. Calculate git diff between release refs.
2. Analyze impact.
3. Calculate release blast radius.
4. Select release-tier tests.
5. Run selected tests.
6. Evaluate release gate.
7. Produce release report.
```

---

### 5.11 drift-check

```bash
regression-agent drift-check \
  --mode delta \
  --env prod
```

Must:

```text
1. Run or read delta evidence.
2. Compare runtime evidence against accepted state.
3. Classify drift.
4. Calculate drift blast radius.
5. Create drift finding.
6. Create rebaseline proposal if behavior changed.
```

---

### 5.12 run

```bash
regression-agent run \
  --service checkout-service \
  --env test \
  --tier standard \
  --include-downstream true
```

Must:

```text
1. Treat service/journey/event as on-demand target.
2. Calculate blast radius.
3. Select tests.
4. Run tests.
5. Produce on-demand report.
```

---

### 5.13 diff-test

```bash
regression-agent diff-test \
  --base origin/main \
  --head HEAD \
  --env dev \
  --tier fast
```

Must:

```text
1. Analyze local git diff.
2. Use existing indexes.
3. Do not query New Relic or CloudWatch by default.
4. Calculate blast radius.
5. Select tests.
6. Run selected tests.
7. Print result.
8. Write regression-result.json.
```

Exit codes:

```text
0 = pass
1 = blocking regression failure
2 = manual review required
3 = platform error
```

---

## 6. Configuration Files to Implement

Create examples in:

```text
examples/config/
```

---

### 6.1 platform.yml

```yaml
platform:
  state_path: ".regression-intel"

  github:
    repository: "${GITHUB_REPOSITORY}"
    token_env: "GITHUB_TOKEN"

  runtime_sources:
    newrelic:
      enabled: true
      account_id_env: "NEW_RELIC_ACCOUNT_ID"
      api_key_env: "NEW_RELIC_API_KEY"
      region_env: "NEW_RELIC_REGION"

    cloudwatch:
      enabled: true
      region_env: "AWS_REGION"
      log_groups_env: "CLOUDWATCH_LOG_GROUPS"

  source:
    enabled_analyzers:
      - spring_boot
      - kafka
      - aws
      - lambda

  first_delivery_scope:
    allowed_stacks:
      - spring_boot
      - kafka
      - aws_lambda
      - eventbridge
      - sns
      - sqs
      - s3
    boundary_only_external_systems: true
```

---

### 6.2 delta-scan-policy.yml

```yaml
delta_scan_policy:
  default_mode: delta_only

  bootstrap:
    full_scan_allowed: true
    max_lookback_days: 30

  scheduled_delta:
    full_scan_allowed: false
    overlap_window_seconds: 300

  pr:
    use_existing_index: true
    targeted_refresh: true
    full_scan_allowed: false
    max_telemetry_lookback_hours: 24

  local_diff:
    use_existing_index: true
    query_newrelic: false
    query_cloudwatch: false
    full_scan_allowed: false

  release:
    use_existing_index: true
    targeted_refresh: true
    full_scan_allowed: false
    max_telemetry_lookback_days: 7
```

---

### 6.3 gate-policy.yml

```yaml
gate_policy:
  pr:
    fail_on:
      - required_test_failed
      - critical_journey_failed
      - contract_breaking_change
      - sensitive_data_detected
      - high_risk_blast_radius_incomplete

    warn_on:
      - low_confidence_journey
      - optional_observability_missing
      - generated_test_not_accepted

  release:
    fail_on:
      - critical_journey_failed
      - required_release_test_failed
      - unresolved_high_drift
      - unapproved_breaking_rebaseline

  drift:
    high_risk_requires_rebaseline: true
```

---

### 6.4 rebaseline-policy.yml

```yaml
rebaseline_policy:
  auto_accept_allowed: false

  require_approval_for:
    - event_payload_change
    - api_response_change
    - topic_change
    - queue_change
    - s3_output_change
    - lambda_trigger_change
    - retry_dlq_change
    - journey_sequence_change

  dual_baseline:
    enabled: true
    default_max_days: 30
```

---

### 6.5 redaction-rules.yml

```yaml
redaction:
  forbidden_patterns:
    - name: email
      regex: "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}"
    - name: phone
      regex: "\\+?[0-9][0-9\\s\\-()]{7,}"
    - name: credit_card_like
      regex: "\\b(?:\\d[ -]*?){13,16}\\b"
    - name: bearer_token
      regex: "Bearer\\s+[A-Za-z0-9._\\-]+"

  replacement: "[REDACTED]"
```

---

## 7. State Directory to Create

The AI agent must ensure the tool creates this state structure if missing.

```text
.regression-intel/
  config/
  checkpoints/
    newrelic/
    cloudwatch/

  evidence-index/
    runtime/
    source/
    normalized/

  catalog/
    services/
    events/
    dependencies/
    journeys/

  graph/
    dependency-graph.json
    journey-graph.json
    blast-radius-graph.json

  indexes/
    regression-index.json
    test-selection-index.json
    source-entity-index.json
    runtime-entity-index.json

  tests/
    generated/
    manifests/

  baselines/
    accepted/
    proposed/
    deprecated/
    rejected/

  change-intent/

  drift/
    open/
    resolved/

  reports/
    pr/
    release/
    drift/
    ondemand/
    local/
```

---

## 8. JSON Schemas to Implement

Implement Pydantic models for these schemas.

Location:

```text
regression_agent/evidence/models.py
regression_agent/graph/models.py
regression_agent/regression/manifests.py
regression_agent/drift/classifier.py
```

---

### 8.1 RuntimeObservation

```json
{
  "id": "string",
  "source_backend": "new_relic|cloudwatch",
  "timestamp": "string",
  "environment": "string",
  "service_name": "string",
  "service_type": "spring_boot|lambda|unknown",
  "repository": "string|null",
  "git_sha": "string|null",
  "operation_type": "http_api|kafka_publish|kafka_consume|sqs_send|sqs_receive|sns_publish|eventbridge_publish|eventbridge_consume|s3_write|s3_read|lambda_invoke|external_call|error_path|retry_path|dlq_path",
  "operation_name": "string|null",
  "route": "string|null",
  "http_method": "string|null",
  "http_status": "integer|null",
  "kafka_topic": "string|null",
  "sqs_queue": "string|null",
  "sns_topic": "string|null",
  "eventbridge_bus": "string|null",
  "eventbridge_detail_type": "string|null",
  "s3_bucket": "string|null",
  "s3_key_pattern": "string|null",
  "lambda_function": "string|null",
  "external_system": "string|null",
  "trace_id": "string|null",
  "span_id": "string|null",
  "correlation_id": "string|null",
  "request_id": "string|null",
  "message_id": "string|null",
  "payload_shape_hash": "string|null",
  "error_type": "string|null",
  "error_message": "string|null",
  "duration_ms": "number|null",
  "retry_count": "integer|null",
  "dlq_detected": "boolean",
  "raw_log_reference": "string|null",
  "confidence": "number",
  "redaction_status": "redacted|not_required|unknown"
}
```

---

### 8.2 SourceObservation

```json
{
  "id": "string",
  "repository": "string",
  "branch": "string|null",
  "commit_sha": "string|null",
  "file_path": "string",
  "line_start": "integer|null",
  "line_end": "integer|null",
  "stack": "spring_boot|kafka|aws_lambda|aws|unknown",
  "entity_type": "service|api_endpoint|kafka_topic|sqs_queue|sns_topic|eventbridge_bus|lambda_function|s3_bucket|external_system_boundary|config",
  "entity_name": "string",
  "operation": "string|null",
  "declared_dependency": "string|null",
  "declared_event": "string|null",
  "declared_route": "string|null",
  "declared_resource": "string|null",
  "payload_type": "string|null",
  "confidence": "number"
}
```

---

### 8.3 DependencyEdge

```json
{
  "from_entity": "string",
  "to_entity": "string",
  "edge_type": "calls|produces|consumes|publishes|subscribes|triggers|reads_from|writes_to|invokes|depends_on|tested_by|part_of_journey",
  "protocol": "http|kafka|sqs|sns|eventbridge|s3|lambda|external|unknown",
  "evidence_refs": ["string"],
  "confidence": "number",
  "criticality": "low|medium|high|critical"
}
```

---

### 8.4 BlastRadiusResult

```json
{
  "trigger": "pr|release|drift|ondemand|local_diff",
  "changed_files": ["string"],
  "directly_impacted": {
    "services": ["string"],
    "events": ["string"],
    "aws_resources": ["string"],
    "external_boundaries": ["string"]
  },
  "downstream_impacted": {
    "services": ["string"],
    "resources": ["string"]
  },
  "upstream_impacted": {
    "services": ["string"]
  },
  "impacted_journeys": ["string"],
  "selected_test_candidates": [
    {
      "test_id": "string",
      "reason": "string",
      "tier": "fast|standard|deep|release"
    }
  ],
  "risk": "low|medium|high|critical",
  "confidence": "number",
  "gate_action": "run_required_tests|manual_review|required_broader_suite"
}
```

---

### 8.5 SelectedTests

```json
{
  "run_id": "string",
  "trigger": "pr|release|drift|ondemand|local_diff",
  "tests": [
    {
      "test_id": "string",
      "test_type": "api|spring_integration|kafka_producer_contract|kafka_consumer_contract|sqs|sns|eventbridge|s3|lambda|journey|dlq_retry|external_boundary",
      "tier": "fast|standard|deep|release",
      "runner": "maven|gradle|dry_run|external",
      "command": "string|null",
      "reason": "string",
      "required": true
    }
  ]
}
```

---

### 8.6 DriftFinding

```json
{
  "id": "string",
  "type": "service_drift|api_route_drift|kafka_topic_drift|kafka_payload_shape_drift|sqs_queue_drift|sns_topic_drift|eventbridge_event_drift|s3_path_or_bucket_drift|lambda_behavior_drift|dependency_drift|journey_sequence_drift|retry_dlq_drift|observability_drift|sensitive_data_drift",
  "severity": "info|warning|high|critical",
  "confidence": "number",
  "expected": {},
  "observed": {},
  "affected_services": ["string"],
  "affected_journeys": ["string"],
  "affected_tests": ["string"],
  "action": {
    "refresh_state": false,
    "create_rebaseline_proposal": false,
    "manual_review_required": false,
    "block_gate": false
  }
}
```

---

### 8.7 RebaselineProposal

```json
{
  "id": "string",
  "source_trigger": "pr|release|drift|ondemand",
  "previous_baseline": {},
  "proposed_baseline": {},
  "compatibility": "backward_compatible|breaking|additive|removal|rename|unknown",
  "affected_services": ["string"],
  "affected_journeys": ["string"],
  "affected_tests": {
    "update": ["string"],
    "add": ["string"],
    "deprecate": ["string"]
  },
  "required_approvers": ["string"],
  "gate_recommendation": {
    "before_approval": "fail|manual_review",
    "after_approval": "pass_if_new_tests_pass"
  }
}
```

---

## 9. Runtime Harvesters

### 9.1 New Relic Harvester

File:

```text
regression_agent/harvesters/newrelic.py
```

Required behavior:

```text
- Read NEW_RELIC_API_KEY
- Read NEW_RELIC_ACCOUNT_ID
- Read NEW_RELIC_REGION
- Build NRQL query from service/time scope
- Support checkpoint start time
- Support overlap window
- Return normalized raw records
- Do not crash if fields are missing
- Mark missing-field evidence as lower confidence
```

For local tests, provide a mock mode:

```bash
regression-agent harvest-delta --source newrelic --mock
```

Mock mode reads:

```text
tests/fixtures/logs/newrelic_checkout_structured.json
tests/fixtures/logs/newrelic_checkout_semistructured.json
```

---

### 9.2 CloudWatch Harvester

File:

```text
regression_agent/harvesters/cloudwatch.py
```

Required behavior:

```text
- Read AWS_REGION
- Read CLOUDWATCH_LOG_GROUPS
- Support checkpoint start time
- Support overlap window
- Query log groups
- Support mock mode
- Normalize Lambda START/END/REPORT lines
- Normalize application log lines
```

For local tests:

```bash
regression-agent harvest-delta --source cloudwatch --mock
```

Mock mode reads:

```text
tests/fixtures/logs/cloudwatch_lambda_sqs_s3.txt
```

---

## 10. Evidence Normalizer

File:

```text
regression_agent/evidence/normalizer.py
```

Must support:

```text
1. JSON log parsing
2. key=value parsing
3. regex parsing
4. Spring Boot log parsing
5. Lambda START/END/REPORT parsing
6. Kafka topic extraction
7. AWS resource extraction
8. external boundary extraction
```

Minimum fields to infer:

```text
- service_name
- operation_type
- route
- kafka_topic
- sqs_queue
- sns_topic
- eventbridge_bus
- s3_bucket
- lambda_function
- external_system
- trace_id
- correlation_id
- request_id
- error_type
- retry_count
- dlq_detected
```

---

## 11. Source Analyzers

### 11.1 Spring Boot Analyzer

File:

```text
regression_agent/source_analyzers/java_spring.py
```

Minimum implementation:

Use lightweight parsing with regex and file scanning.

Must detect:

```text
- @RestController
- @RequestMapping
- @GetMapping
- @PostMapping
- @PutMapping
- @DeleteMapping
- RestTemplate
- WebClient
- FeignClient
```

Output SourceObservation records.

---

### 11.2 Kafka Analyzer

File:

```text
regression_agent/source_analyzers/kafka.py
```

Must detect:

```text
- @KafkaListener
- KafkaTemplate
- topic strings in application.yml
- topic strings in application.properties
```

Must output producers and consumers.

---

### 11.3 AWS Analyzer

File:

```text
regression_agent/source_analyzers/aws.py
```

Must detect from source and IaC/config:

```text
- SQS queue names
- SNS topic names
- EventBridge bus/rule/detail-type names
- S3 bucket/prefix usage
- AWS SDK client references
```

---

### 11.4 Lambda Analyzer

File:

```text
regression_agent/source_analyzers/lambda_analyzer.py
```

Must detect:

```text
- handler files
- function names from config
- triggers where declared
- DLQ config where declared
```

---

### 11.5 Git Diff Analyzer

File:

```text
regression_agent/source_analyzers/github_diff.py
```

Must implement:

```text
git diff --name-only BASE HEAD
git diff BASE HEAD -- FILE
```

Must classify changed files and output impact-result.json.

---

## 12. Graph Builder

File:

```text
regression_agent/graph/builder.py
```

Must build:

```text
- dependency-graph.json
- journey-graph.json
- blast-radius-graph.json
```

Use canonical nodes and edges.

Minimum first-delivery graph edges:

```text
service exposes api_endpoint
service produces kafka_topic
service consumes kafka_topic
service sends sqs_queue
lambda consumes sqs_queue
service publishes sns_topic
lambda subscribes sns_topic
service publishes eventbridge_bus
lambda triggered_by eventbridge_rule
service writes_to s3_bucket
lambda writes_to s3_bucket
service calls external_system_boundary
```

---

## 13. Blast Radius Engine

File:

```text
regression_agent/graph/blast_radius.py
```

Must implement this algorithm:

```text
Input: impact-result.json

1. Load graph.
2. Add directly changed nodes.
3. Add downstream nodes to depth N.
4. Add upstream nodes to depth N.
5. Add journeys containing impacted nodes.
6. Add tests linked to impacted nodes/journeys.
7. Score risk.
8. Output blast-radius.json.
```

Configurable depth:

```yaml
blast_radius:
  downstream_depth: 3
  upstream_depth: 1
```

Risk score:

```text
low:
  docs/test-only/config-low-risk

medium:
  service implementation or non-critical route

high:
  Kafka/SQS/SNS/EventBridge/S3/Lambda/external boundary change

critical:
  critical journey + contract/payload change + downstream consumers
```

---

## 14. Regression Index and Selector

### 14.1 Regression Index

File:

```text
regression_agent/regression/index.py
```

Must create:

```json
{
  "services": {},
  "events": {},
  "aws_resources": {},
  "journeys": {},
  "tests": {}
}
```

Example:

```json
{
  "events": {
    "fraud-result-events": {
      "producers": ["fraud-service"],
      "consumers": ["fulfilment-service"],
      "tests": [
        "FraudResultProducerContractTest",
        "FulfilmentFraudResultConsumerContractTest"
      ],
      "journeys": [
        "checkout-fraud-rejected"
      ]
    }
  }
}
```

---

### 14.2 Selector

File:

```text
regression_agent/regression/selector.py
```

Must select tests by:

```text
- direct service impact
- event impact
- downstream consumer impact
- AWS resource impact
- journey impact
- drift impact
- high-risk fallback
```

If no test exists for high-risk impact:

```text
- create missing test candidate
- mark gate manual_review_required or fail depending policy
```

---

## 15. Test Runner

File:

```text
regression_agent/regression/runner.py
```

Must support:

```text
- dry-run
- Maven
- Gradle
```

Maven command:

```bash
./mvnw test -Dtest=TestClassName
```

Fallback:

```bash
mvn test -Dtest=TestClassName
```

Gradle command:

```bash
./gradlew test --tests TestClassName
```

Fallback:

```bash
gradle test --tests TestClassName
```

If no test file exists:

```text
status: not_runnable
reason: generated_or_missing
```

---

## 16. Gate Controller

File:

```text
regression_agent/regression/gate.py
```

Must produce:

```json
{
  "status": "pass|fail|warning|manual_review_required",
  "reasons": [],
  "blocking_failures": [],
  "warnings": []
}
```

Rules:

```text
Fail:
- required test failed
- critical journey failed
- high-risk blast radius incomplete
- breaking change without rebaseline
- sensitive data detected

Manual review:
- high-risk missing test
- low confidence impact for critical change
- behavior change declared but rebaseline not approved

Warning:
- non-critical missing test
- optional observability field missing
- low-confidence journey
```

---

## 17. Drift Detector

Files:

```text
regression_agent/drift/detector.py
regression_agent/drift/classifier.py
regression_agent/drift/rebaseline.py
```

Must compare:

```text
runtime evidence
vs
accepted catalog/baseline/source graph
```

Drift types:

```text
- service_drift
- api_route_drift
- kafka_topic_drift
- kafka_payload_shape_drift
- sqs_queue_drift
- sns_topic_drift
- eventbridge_event_drift
- s3_path_or_bucket_drift
- lambda_behavior_drift
- dependency_drift
- journey_sequence_drift
- retry_dlq_drift
- observability_drift
- sensitive_data_drift
```

If high-risk behavior changed:

```text
create rebaseline proposal
```

---

## 18. Behavior Change Intent

The tool must read files from:

```text
.regression-intel/change-intent/*.yml
```

Example:

```yaml
behavior_change_intent:
  id: CHANGE-20260611-FRAUD-EVENT
  service: fraud-service
  change_type: event_payload_change
  affected_event: fraud-result-events
  compatibility: breaking
  change:
    old_field: fraudStatus
    new_field: decisionStatus
  reason: align fraud model with new domain terminology
  affected_consumers:
    - fulfilment-service
  rollout:
    mode: dual_write
    valid_until: 2026-07-31
  requested_rebaseline: true
  required_approvers:
    - fraud-service-owner
    - fulfilment-service-owner
```

The tool must not treat this as approval.

It only changes gate recommendation from pure failure to controlled rebaseline/manual review.

---

## 19. Reports

### 19.1 JSON Report

File:

```text
regression_agent/reports/json_report.py
```

Must write:

```text
regression-report.json
```

Schema:

```json
{
  "run_id": "string",
  "trigger": "pr|release|drift|ondemand|local_diff",
  "repository": "string",
  "branch": "string",
  "commit_sha": "string",
  "environment": "string",
  "changed_files": [],
  "impacted_services": [],
  "impacted_events": [],
  "impacted_aws_resources": [],
  "impacted_external_boundaries": [],
  "impacted_journeys": [],
  "blast_radius": {},
  "selected_tests": [],
  "failed_tests": [],
  "drift_findings": [],
  "behavior_change": {},
  "rebaseline": {},
  "gate": {},
  "evidence": {
    "new_relic_refs": [],
    "cloudwatch_refs": [],
    "source_refs": []
  }
}
```

---

### 19.2 Markdown Report

File:

```text
regression_agent/reports/markdown.py
```

Must produce:

```text
regression-report.md
```

PR report must include:

```markdown
## Regression Result

Status: PASS | FAIL | WARNING | MANUAL REVIEW

### Changed files

### Blast radius

### Selected tests

| Test | Reason | Result |
|---|---|---|

### Gate decision

### Required action
```

---

### 19.3 JUnit Report

File:

```text
regression_agent/reports/junit.py
```

Must produce valid JUnit XML for GitHub Actions.

If dry-run only:

```text
write skipped test cases
```

---

## 20. GitHub Workflows to Generate

Write workflow files to:

```text
regression_agent/workflows/
```

---

### 20.1 regression-pr.yml

```yaml
name: PR Impacted Regression

on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]

jobs:
  pr-regression:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install regression agent
        run: |
          pip install -e .

      - name: Analyze diff
        run: |
          regression-agent analyze-diff \
            --base origin/main \
            --head HEAD \
            --out impact-result.json

      - name: Calculate blast radius
        run: |
          regression-agent blast-radius \
            --impact-file impact-result.json \
            --out blast-radius.json

      - name: Optional targeted evidence refresh
        run: |
          regression-agent refresh-evidence \
            --mode targeted \
            --trigger pr \
            --blast-radius blast-radius.json

      - name: Select tests
        run: |
          regression-agent select-tests \
            --blast-radius blast-radius.json \
            --out selected-tests.json

      - name: Run selected tests
        run: |
          regression-agent run-selected \
            --selected-tests selected-tests.json

      - name: Evaluate gate
        run: |
          regression-agent evaluate-gate \
            --trigger pr \
            --results regression-results.json

      - name: Publish report
        run: |
          regression-agent publish-github-result \
            --report regression-report.json
```

---

### 20.2 regression-drift.yml

```yaml
name: Regression Evidence Delta Scan

on:
  schedule:
    - cron: "*/15 * * * *"
  workflow_dispatch:

jobs:
  harvest-delta:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install regression agent
        run: |
          pip install -e .

      - name: Harvest delta
        run: |
          regression-agent harvest-delta \
            --source all \
            --env prod

      - name: Drift check
        run: |
          regression-agent drift-check \
            --mode delta \
            --env prod
```

---

### 20.3 regression-release.yml

```yaml
name: Release Regression

on:
  release:
    types: [created, published]
  push:
    tags:
      - "v*"

jobs:
  release-regression:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install regression agent
        run: |
          pip install -e .

      - name: Run release regression
        run: |
          regression-agent release-test \
            --from-release "${{ github.event.before }}" \
            --to-release "${{ github.sha }}" \
            --env test
```

---

### 20.4 regression-ondemand.yml

```yaml
name: On-Demand Regression

on:
  workflow_dispatch:
    inputs:
      service:
        required: false
      journey:
        required: false
      environment:
        required: true
      test_tier:
        required: true
      include_downstream:
        required: false
      include_upstream:
        required: false
      refresh_evidence:
        required: false

jobs:
  ondemand-regression:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install regression agent
        run: |
          pip install -e .

      - name: Run regression
        run: |
          regression-agent run \
            --service "${{ github.event.inputs.service }}" \
            --env "${{ github.event.inputs.environment }}" \
            --tier "${{ github.event.inputs.test_tier }}"
```

---

## 21. Test Fixtures to Create

### 21.1 New Relic structured log fixture

File:

```text
tests/fixtures/logs/newrelic_checkout_structured.json
```

Content:

```json
[
  {
    "timestamp": "2026-06-11T10:12:33Z",
    "service.name": "checkout-service",
    "deployment.environment": "prod",
    "trace.id": "trace-001",
    "correlation.id": "corr-001",
    "route": "/checkout",
    "http.method": "POST",
    "http.statusCode": 201,
    "topic": "checkout-events",
    "message": "checkout-created event published"
  }
]
```

---

### 21.2 New Relic semi-structured fixture

File:

```text
tests/fixtures/logs/newrelic_checkout_semistructured.json
```

Content:

```json
[
  {
    "timestamp": "2026-06-11T10:12:35Z",
    "message": "INFO checkout-service correlationId=corr-001 route=/checkout topic=checkout-events status=201"
  }
]
```

---

### 21.3 CloudWatch Lambda fixture

File:

```text
tests/fixtures/logs/cloudwatch_lambda_sqs_s3.txt
```

Content:

```text
START RequestId: lambda-001 Version: $LATEST
Processing correlationId=corr-001 queue=fulfilment-queue bucket=fulfilment-bucket key=outbound/order-123.json
END RequestId: lambda-001
REPORT RequestId: lambda-001 Duration: 123 ms
```

---

## 22. Unit Tests to Implement

The AI coding agent must implement unit tests for:

```text
tests/unit/test_fingerprints.py
tests/unit/test_redaction.py
tests/unit/test_normalizer.py
tests/unit/test_blast_radius.py
tests/unit/test_selector.py
tests/unit/test_drift_classifier.py
```

---

### 22.1 test_normalizer.py

Must verify:

```text
- structured New Relic log becomes RuntimeObservation
- semi-structured New Relic log extracts service/correlation/route/topic/status
- CloudWatch Lambda log extracts request ID, queue, bucket, key
```

---

### 22.2 test_blast_radius.py

Must verify:

```text
Given changed FraudDecisionMapper.java
→ directly impacted fraud-service
→ impacted event fraud-result-events
→ downstream fulfilment-service
→ journey checkout-fraud-rejected
→ selected tests include producer, consumer, journey tests
```

---

### 22.3 test_selector.py

Must verify:

```text
Given blast radius with event payload change
→ selects producer contract test
→ selects consumer contract test
→ selects journey test
→ explains reason for every test
```

---

### 22.4 test_drift_classifier.py

Must verify:

```text
Given expected event field fraudStatus
and observed event field decisionStatus
→ classify as kafka_payload_shape_drift
→ severity high
→ create_rebaseline_proposal true
```

---

## 23. Minimum Acceptance Scenarios

The AI coding agent must implement these as runnable tests or scripted examples.

---

### Scenario 1: Spring Boot route change

Input:

```text
Changed file:
src/main/java/com/company/checkout/CheckoutController.java
```

Expected:

```text
- impacted service: checkout-service
- impacted route: POST /checkout
- selected test: CheckoutControllerRegressionTest
- selected journey: checkout-happy-path
```

---

### Scenario 2: Kafka event mapper change

Input:

```text
Changed file:
src/main/java/com/company/fraud/FraudDecisionMapper.java
```

Expected:

```text
- impacted service: fraud-service
- impacted event: fraud-result-events
- downstream service: fulfilment-service
- impacted journey: checkout-fraud-rejected
- selected tests:
  - FraudResultProducerContractTest
  - FulfilmentFraudResultConsumerContractTest
  - CheckoutFraudRejectedJourneyTest
```

---

### Scenario 3: Lambda S3 writer change

Input:

```text
Changed file:
src/lambda/fulfilment-file-writer/index.js
```

Expected:

```text
- impacted lambda: fulfilment-file-writer
- impacted queue: fulfilment-queue
- impacted bucket: fulfilment-bucket
- selected tests:
  - FulfilmentLambdaHandlerTest
  - FulfilmentS3WriteTest
```

---

### Scenario 4: Drift event field rename

Input runtime observation:

```text
Expected field:
fraudStatus

Observed field:
decisionStatus
```

Expected:

```text
- drift type: kafka_payload_shape_drift
- severity: high
- action: create_rebaseline_proposal
```

---

### Scenario 5: Local diff no telemetry

Command:

```bash
regression-agent diff-test \
  --base origin/main \
  --head HEAD \
  --env dev \
  --tier fast
```

Expected:

```text
- does not call New Relic
- does not call CloudWatch
- uses existing indexes
- selects impacted tests
- writes regression-result.json
```

---

## 24. Build Order for AI Coding Agent

The AI coding agent must implement in this order.

### Step 1: Project skeleton

Create:

```text
pyproject.toml
regression_agent/cli.py
README.md
```

CLI must support all commands, even if some initially return `not_implemented`.

---

### Step 2: Models

Implement Pydantic models:

```text
RuntimeObservation
SourceObservation
DependencyEdge
BlastRadiusResult
SelectedTests
DriftFinding
RebaselineProposal
GateResult
```

---

### Step 3: State store

Implement:

```text
state directory creation
JSON read/write
JSONL append
checkpoint read/write
```

---

### Step 4: Normalizer

Implement structured, semi-structured, and Lambda log normalization.

---

### Step 5: Source analyzers

Implement lightweight source analyzers for:

```text
Spring Boot
Kafka
AWS
Lambda
Git diff
```

---

### Step 6: Catalog and graph builder

Build:

```text
service catalog
event catalog
dependency graph
journey graph
regression index
```

---

### Step 7: Blast radius

Implement graph traversal and risk classification.

---

### Step 8: Selector

Implement test selection from blast radius.

---

### Step 9: Runner

Implement:

```text
dry-run
Maven
Gradle
JUnit XML output
```

---

### Step 10: Drift and rebaseline

Implement drift comparison and rebaseline proposal creation.

---

### Step 11: Reports

Implement Markdown, JSON, JUnit reports.

---

### Step 12: GitHub workflows

Generate workflow YAML files.

---

### Step 13: End-to-end fixture tests

Implement acceptance scenarios using fixtures.

---

## 25. Validation Commands

The AI coding agent must ensure these commands work.

```bash
python -m pip install -e .
pytest
regression-agent --help
regression-agent bootstrap --repo tests/fixtures/repos/springboot-kafka-sample --env prod --since "14 days ago" --mock
regression-agent analyze-diff --base origin/main --head HEAD --out impact-result.json
regression-agent blast-radius --impact-file impact-result.json --out blast-radius.json
regression-agent select-tests --blast-radius blast-radius.json --out selected-tests.json
regression-agent run-selected --selected-tests selected-tests.json --dry-run
regression-agent drift-check --mode delta --env prod --mock
```

---

## 26. Non-Negotiable Implementation Rules

The AI coding agent must obey:

```text
1. Do not implement future stack adapters in first delivery.
2. Do not hardcode secrets.
3. Do not perform full New Relic/CloudWatch scan during PR/local commands.
4. Do not replay raw production payloads.
5. Do not treat behavior change intent as approval.
6. Do not allow high-risk unknown blast radius to pass silently.
7. Every selected test must have a reason.
8. Every drift finding must have expected, observed, severity, confidence, and action.
9. Every generated report must include evidence references.
10. The system must work in mock mode without real New Relic or AWS credentials.
```

---

## 27. Definition of Done for AI Build

The AI implementation is done when:

```text
1. CLI installs and runs.
2. Mock bootstrap creates .regression-intel state.
3. New Relic mock logs normalize correctly.
4. CloudWatch mock logs normalize correctly.
5. Spring Boot source analyzer detects controllers/routes.
6. Kafka analyzer detects producers/consumers/topics.
7. AWS analyzer detects SQS/SNS/EventBridge/S3/Lambda references where present.
8. Service catalog is generated.
9. Event catalog is generated.
10. Dependency graph is generated.
11. Journey graph is generated.
12. Blast radius calculation works for sample PR changes.
13. Regression selector chooses tests with reasons.
14. Dry-run test runner works.
15. Gate evaluation works.
16. Drift classifier works.
17. Rebaseline proposal is generated for behavior changes.
18. Markdown/JSON/JUnit reports are produced.
19. GitHub workflow YAML files are generated.
20. All unit tests pass.
21. The implementation does not include out-of-scope future stack adapters.
```

---

## 28. Final Instruction to AI Coding Agent

Build the first delivery fully before attempting future stacks.

The core must be adapter-ready, but only these adapters are implemented now:

```text
- New Relic runtime adapter
- CloudWatch runtime adapter
- Spring Boot source analyzer
- Kafka/MSK source analyzer
- AWS/Lambda source analyzer
```

Future stacks must remain documented extension points only.

The implementation must prove the five original workflows:

```text
1. PR regression
2. Release regression
3. Drift detection and rebaseline proposal
4. On-demand / CI-CD regression
5. Developer pre-PR git-diff regression
```

The platform must be evidence-driven, delta-scan optimized, blast-radius based, and safe for real behavior change through rebaseline governance.
