# AIRA Regression Agent — Architecture & Flow

## Overview

The regression agent is a CLI tool that answers one question: **"Given a code change, what could break and is there a test for it?"**

It combines static source analysis (what the code declares) with runtime observability (what actually happens in production) to select, run, and gate regression tests.

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        REGRESSION AGENT CLI                          │
│                                                                     │
│  regression-agent diff-test --repo /path/to/service                 │
│  regression-agent drift-check --repo /path/to/service               │
│  regression-agent bootstrap --repo /path/to/service                 │
└────────────────────────────┬────────────────────────────────────────┘
                             │
          ┌──────────────────┼──────────────────┐
          ▼                  ▼                  ▼
┌─────────────────┐  ┌──────────────┐  ┌───────────────┐
│ SOURCE ANALYZERS│  │  HARVESTERS  │  │  GIT DIFF     │
│                 │  │              │  │  ANALYZER     │
│ • Java/Spring   │  │ • CloudWatch │  │               │
│ • Kafka         │  │ • New Relic  │  │ Detects which │
│ • AWS/Lambda    │  │              │  │ files changed │
│                 │  │ Pulls runtime│  │ and classifies│
│ Reads source    │  │ observations │  │ their impact  │
│ code to find    │  │ from prod    │  │               │
│ services/routes │  │ logs         │  │               │
└────────┬────────┘  └──────┬───────┘  └───────┬───────┘
         │                  │                   │
         ▼                  ▼                   │
┌─────────────────────────────────────┐         │
│         DEPENDENCY GRAPH            │         │
│                                     │         │
│  Services ←→ Kafka Topics ←→ SQS   │         │
│      │            │           │     │         │
│  Routes      Producers    Consumers │         │
│      │       Consumers    Lambdas   │         │
│  Journeys                  S3       │         │
│                                     │         │
│  Built from source + runtime        │         │
└────────────────┬────────────────────┘         │
                 │                              │
                 ▼                              ▼
┌─────────────────────────────────────────────────────────┐
│                    BLAST RADIUS                          │
│                                                         │
│  Input: changed files                                   │
│  Output: impacted services, events, journeys, risk      │
│                                                         │
│  • Directly impacted (what you touched)                 │
│  • Downstream (3 levels via graph traversal)            │
│  • Upstream (1 level)                                   │
│  • Impacted journeys                                    │
│  • Risk: low / medium / high / critical                 │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                   TEST SELECTOR                          │
│                                                         │
│  Maps impacted entities → existing tests                │
│                                                         │
│  • Service impact → ServiceTest                         │
│  • Downstream impact → ConsumerContractTest             │
│  • Journey impact → JourneyTest                         │
│  • Route coverage check → flags uncovered routes        │
│  • File coverage check → flags new files without tests  │
│                                                         │
│  Every selected test has a REASON                       │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                   TEST RUNNER                            │
│                                                         │
│  Executes selected tests in isolated temp workspaces    │
│                                                         │
│  • Maven:  mvn -f module/pom.xml test -Dtest=TestId     │
│  • Gradle: ./gradlew test --tests TestId                │
│  • npm:    npm test -- --testNamePattern TestId         │
│  • Dry-run: reports what would run without executing    │
│                                                         │
│  Source repo is NEVER modified                          │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                   DRIFT DETECTOR                         │
│                                                         │
│  Compares runtime observations against baseline         │
│                                                         │
│  • Structural drift: new topics/services appeared       │
│  • Error-pattern drift: unexpected errors in logs       │
│    (skips expected business errors like validation)      │
│  • Includes trace_id for debugging                      │
│                                                         │
│  Only flags UNEXPECTED errors (crashes, timeouts,       │
│  infrastructure failures) — not business validations    │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                      GATE                                │
│                                                         │
│  Decision: PASS / FAIL / MANUAL_REVIEW_REQUIRED         │
│                                                         │
│  FAIL if:                                               │
│    • Required test failed                               │
│    • Blocking drift detected (>5 occurrences)           │
│                                                         │
│  MANUAL_REVIEW if:                                      │
│    • High-risk missing test coverage                    │
│    • Drift requires review (unexpected error pattern)   │
│    • Low confidence impact                              │
│                                                         │
│  PASS if:                                               │
│    • All tests passed or dry-run only                   │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│              CONSOLIDATED REPORT                         │
│              (regression-report.md)                      │
│                                                         │
│  One file with everything:                              │
│    • Changed files                                      │
│    • Blast radius (services, events, journeys, risk)    │
│    • Selected tests table (test, reason, result)        │
│    • Uncovered routes                                   │
│    • Drift findings (with trace_id)                     │
│    • Gate decision (blocking failures, reasons)         │
│    • Required action                                    │
└─────────────────────────────────────────────────────────┘
```

---

## Two Main Flows

### Flow 1: Code Change (PR / Local Diff)

**Trigger:** Developer commits code, runs `regression-agent diff-test --repo .`

```
1. Git Diff         → Which files changed?
2. Classify         → Controller? Producer? DTO? New file?
3. Extract Routes   → Any new endpoints added?
4. Blast Radius     → What services/events/journeys are impacted?
5. Select Tests     → Which existing tests cover the impacted area?
6. Check Coverage   → Any routes or files without tests?
7. Run Tests        → Execute via Maven/Gradle in temp workspace
8. Drift Check      → Any unexpected errors in prod logs for this service?
9. Gate Decision    → PASS / FAIL / MANUAL_REVIEW
10. Report          → Single markdown file with full picture
```

**Exit codes:** 0 = pass, 1 = fail, 2 = manual review required

### Flow 2: Drift Detection (Scheduled / On-Demand)

**Trigger:** Cron job every 15 min, or `regression-agent drift-check --repo .`

```
1. Harvest Delta    → Pull new logs from CloudWatch/New Relic since last checkpoint
2. Normalize        → Parse structured JSON → RuntimeObservation records
3. Deduplicate      → Skip already-stored observations (by fingerprint ID)
4. Compare Baseline → Expected error patterns vs. observed
5. Flag Drift       → New unexpected errors? Missing test coverage?
6. Gate Decision    → PASS / MANUAL_REVIEW / FAIL
7. Report           → Drift findings with trace_id for debugging
```

---

## Key Data Files

```
.regression-agent-state/<repo-hash>/
│
├── evidence-index/runtime/runtime-observations.jsonl  ← All harvested log records
├── graph/dependency-graph.json                        ← Service topology
├── indexes/regression-index.json                      ← Tests mapped to services/routes
├── baselines/accepted/runtime-baseline.json           ← Known-good state
├── checkpoints/cloudwatch/checkpoint.json             ← Last harvest timestamp
├── drift/open/*.json                                  ← Active drift findings
│
├── regression-report.md                               ← THE SINGLE OUTPUT FILE
├── regression-report.json                             ← Machine-readable version
└── gate-result.json                                   ← Pass/fail for CI integration
```

---

## Module Map

```
regression_agent/
├── cli.py                    ← Entry point (13 commands)
├── source_analyzers/         ← Reads source code
│   ├── java_spring.py        ← @RestController, @RequestMapping, FeignClient
│   ├── kafka.py              ← @KafkaListener, KafkaTemplate, topics
│   ├── aws.py                ← SQS, SNS, EventBridge, S3
│   ├── lambda_analyzer.py    ← Lambda handlers
│   └── github_diff.py        ← Git diff classification + new route extraction
├── harvesters/               ← Pulls runtime data
│   ├── newrelic.py           ← NerdGraph NRQL queries
│   ├── cloudwatch.py         ← Logs Insights queries
│   ├── delta.py              ← Incremental harvest with dedup
│   └── checkpoints.py        ← Time-based checkpointing
├── evidence/                 ← Data layer
│   ├── models.py             ← RuntimeObservation, SourceObservation
│   ├── normalizer.py         ← Log parsing → structured records
│   ├── fingerprints.py       ← Deterministic hashing for IDs
│   ├── redaction.py          ← PII masking
│   └── store.py              ← File-based state management
├── catalog/                  ← Entity aggregation
│   ├── service_catalog.py    ← Services from source + runtime
│   ├── event_catalog.py      ← Kafka topics, SQS queues, S3 buckets
│   ├── dependency_catalog.py ← Service-to-service edges
│   └── journey_catalog.py    ← Multi-step flows
├── graph/                    ← Dependency graph
│   ├── builder.py            ← Builds unified graph from catalogs
│   ├── blast_radius.py       ← Graph traversal + risk scoring
│   └── models.py             ← GraphNode, DependencyEdge, BlastRadiusResult
├── regression/               ← Test selection & execution
│   ├── index.py              ← Route-level test mapping
│   ├── selector.py           ← Selects tests with reasons + coverage gaps
│   ├── runner.py             ← Maven/Gradle/npm execution in temp workspaces
│   ├── gate.py               ← Pass/fail/review decision
│   └── generator.py          ← Structural test stubs (Java)
├── drift/                    ← Drift detection
│   ├── detector.py           ← Baseline comparison + error-pattern drift
│   ├── classifier.py         ← DriftFinding model + severity classification
│   └── rebaseline.py         ← Rebaseline proposals
└── reports/                  ← Output formatting
    ├── markdown.py           ← Human-readable markdown report
    ├── json_report.py        ← Machine-readable JSON
    ├── junit.py              ← JUnit XML for CI
    ├── human_readable.py     ← Detailed journey/test explanation
    └── github.py             ← GitHub PR comment (stub)
```

---

## One-Command Usage

```bash
# First time: bootstrap the dependency graph from source + logs
regression-agent bootstrap --repo /path/to/service --runtime-source cloudwatch

# Every code change: full regression check
regression-agent diff-test --repo /path/to/service

# Output: .regression-agent-state/<hash>/regression-report.md
# Exit: 0=pass, 1=fail, 2=review needed
```
