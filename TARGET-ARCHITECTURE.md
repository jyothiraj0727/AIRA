# AIRA Regression Agent — Target Architecture

## System Flow

```
┌──────────────────────────────────────────────────────────────┐
│  GRAPH BUILD  (triggered when a change touches topology)      │
│  • Ingests source + Helm + config across all repos           │
│  • Canonicalizes node identity across repos                  │
│  • Merges into ONE estate-wide dependency graph              │
└───────────────────────────┬──────────────────────────────────┘
                            │ commit
                            ▼
┌──────────────────────────────────────────────────────────────┐
│  GRAPH REPO (git)                                            │
│  • dependency-graph.json   (estate topology)                 │
│  • regression-index.json   (entities → existing tests)       │
│  • git history = versioning + snapshot diffing               │
└───────────────────────────┬──────────────────────────────────┘
                            │ clone / pull
        ┌───────────────────┴───────────────────┐
        ▼                                       ▼
┌─────────────────────┐               ┌─────────────────────┐
│  LOOP 1: CODE CHANGE│               │  LOOP 2: PROD GAP   │
│  (per PR / IDE)     │               │  (scheduled)        │
│  CODE ONLY — NO LOGS│               │  LOG DRIVEN         │
│                     │               │                     │
│ 1 Change set (git)  │               │ 1 Harvest delta logs│
│ 2 Classify diff     │               │ 2 Normalize         │
│ 3 Blast radius      │               │ 3 Compare baseline  │
│ 4 Select tests      │               │ 4 Classify error    │
│ 5 Coverage check    │               │   (spectrum + LLM)  │
│ 6 Run / dry-run     │               │ 5 Flag gap          │
│ 7 Gate              │               │   + trace_id        │
│ 8 Report            │               │ 6 Raise Jira        │
└─────────┬───────────┘               └─────────┬───────────┘
          ▼                                     ▼
   PASS / FAIL / REVIEW                  Jira ticket / report
   (blocks or advises PR)                (advisory only)
```

## Graph
- Built across all repos from source + Helm + config (no logs)
- Published to a git repo; IDE and CI clone that one repo, not 250
- Updated only when a change is topology-affecting; else existing graph is used
- Developer's local diff layered on top of published graph
- Git history doubles as architecture snapshots for drift diffing

## Loop 1 — Code Change (per PR / pre-PR)
- Trigger: git change set
- Code only — production logs never touched (change hasn't run in prod)
- Classify diff: topology-affecting vs internal
- Blast radius over estate graph → select tests → coverage gaps → run → gate
- Output: single report + exit code; blocks PR (CI) or advises (IDE)

## Loop 2 — Production Gap (scheduled / on-demand)
- Trigger: schedule, not a checkin
- Harvest prod logs → normalize → compare against baseline
- Classify new errors on a spectrum (deterministic pre-filter; LLM for ambiguous)
- LLM classifies + explains only; never generates or blocks
- Flag real coverage gaps with trace_id → Jira / report (advisory)

## Error Classification
- 5xx / unhandled → flag
- 4xx / known business → ignore
- Ambiguous (e.g. order_not_found) → LLM judges using flow/trace context
- Every finding carries a reason + trace_id

## Open Questions for Client
- Repo structure: 250 repos, mono-repos, or mix?
- Existing catalog (Backstage / CMDB) to publish graph into?
- Loop 1: block PRs or only notify?
- Who owns the business-vs-defect error allowlist?
