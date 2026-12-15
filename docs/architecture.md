# System design

```mermaid
flowchart LR
  UI[React and TypeScript] <-->|HTTP and SSE| API[Loopback FastAPI]
  API <--> DB[(SQLite documents)]
  API --> Engine[Python scheduler]
  Engine <--> DB
  Repo[Local folder] --> Snapshot[Bounded snapshot]
  GitHub[Public GitHub archive] --> Snapshot
  Snapshot -->|Filtered GitHub snapshot| DB
  CLI --> Model[ChatGPT or local model server]
  Snapshot --> Engine
  Reports[Trivy JSON] --> API
  Engine -->|Selected redacted data| CLI[Trusted Codex CLI]
  CLI -->|Structured JSON| Engine
  Engine -->|Python files over stdin| Box[Docker pytest]
  Box -->|Untrusted results| Engine
  Engine --> Review[Review and export]
```

## An audit

```mermaid
flowchart TD
  A[Snapshot and hashes] --> B[Local rules and cache]
  B -->|Standard or Deep| C[Orchestrator]
  C --> D[Selected specialists in parallel]
  D --> V[Independent review]
  V -->|One follow-up per role| F[Additional evidence]
  F --> T[Optional baseline tests]
  V --> T
  B -->|Quick| T
  T -->|Deep and verified QA matches| P[Proposed replacements]
  P --> Q[Parse and recheck copies]
  Q --> R[Optional isolated regressions]
  R -->|Failed| X[Reject]
  R -->|Pass or visibly untested| H[Human decision]
  H -->|Approve| E[Export diff and PR text]
  T --> S[Report]
  X --> S
  H --> S
```

The scheduler in `cybershell/engine.py` owns control flow. Only specialist choice comes from the plan. It intersects role names with enabled profiles, detected inputs, audit mode and remaining budget. A bounded thread pool executes the independent roles. Results are merged in plan order. A model cannot create jobs, choose shell commands, extend its budget or call another agent directly. Solo bypasses local analysis and runs the QA role once.

## Data and recovery

The store serializes each audit checkpoint in one SQLite transaction. The settings, registry of projects, audit history and analysis cache use separate document kinds. A future PostgreSQL implementation can replace the methods on `Store`. Multi-worker deployments would additionally require database leases and concurrency control.

Each model invocation has an ephemeral thread. Engineering context survives through structured node outputs, the audit plan, file hashes and decision history in SQLite. A previous completed audit supplies limited strategy and patch-decision history. Incremental analysis compares current hashes with a pinned baseline, omits unchanged files and does not diagnose deleted files. The overview counts non-rejected findings in the latest completed non-benchmark audit for each repository. An incremental run counts only its own scope. Findings retains all history.

At startup a queued or running audit becomes paused. Resume rebuilds the snapshot, checks hashes and replays completed node outputs without spending another invocation on them. An interrupted invocation may already have consumed usage. The app reserves an attempt before dispatch. Failed tasks need remaining allowance or a user-approved extension. A full 24-attempt budget and fixed benchmark budgets cannot be extended. Cancellation stops subsequent work and signals active subprocesses. Local filesystem calls and CLI preflight checks may finish first.

## Context and adapters

- `snapshot.py` filters and redacts source before analysis. It caps input at 1,000 eligible files, about 8 MB total, 200 KB per file and 20,000 directory entries. Bounded summaries omit many files. A specialist sees up to 15 snippets, 6,000 characters each and 18,000 characters total, plus role-specific metadata. Local rules retain up to 50 observations per file and 200 per run. Only the first 24 findings enter independent review.
- `github.py` validates a public owner and repository name, reads a bounded archive and feeds regular files through the same filtering and masking pipeline as local imports. Reimporting selects the latest commit. Source links from past audits resolve their stored revision.
- `catalog.py` requests paginated Codex model metadata over temporary stdio sessions. The live catalog gates model selection and effort at dispatch. Missing IDs for ChatGPT and API providers can be tested with a fixed prompt. Successful manual combinations are kept in SQLite by provider, ID and effort. Live entries override them. It never starts an agent turn. `cloud.py` handles provider-specific catalogs and sends supported effort parameters.
- `vault.py` stores provider credentials only on explicit request, using current-user DPAPI on Windows or an allowlisted desktop credential backend. API responses contain storage status only.
- `runtime.py` contains the Codex adapter and Markdown registry. An adapter implements `invoke(role, context, settings, stop)` and returns a schema-validated result and reported usage. The default uses Codex. Optional cloud connections in `cloud.py` share the same output schemas and enforce fixed provider destinations. Tests inject controlled adapters. User guidance cannot change the scheduler's execution permissions.
- `tools.py` normalizes supplied Trivy results into reported findings, matching relative targets. It runs pytest only in a locally built Docker image, passes no project mount, and translates container status and reported test counts. Missing dependencies or a failed image are visible. A test double exercises the command contract in CI.
- `local_changes.py` prepares the cumulative diff for an approved local copy and checks it against the audit's on-disk byte hashes. A separate confirmation saves a SQLite backup and recovery marker before replacing files. Successful writes detach the working copy. Rollback checks the current bytes before restoring the preceding version and reopening affected findings.
- `fixes.py` stages one anchored edit in an isolated SQLite copy and compares local findings before and after the edit. The original agent and optional second reviewer receive the same evidence in separate calls. New observations carry the parent audit and issue ID. Approval checks the source hashes again and atomically advances the project copy and both run records.
- `delivery.py` packages filtered ZIPs and cumulative diffs. Confirmed GitHub publication verifies each original blob and requests a new branch only. No target Git commands or hooks execute.
- `api.py` exposes the single-user service. The browser reads state snapshots and subscribes to the active run over server-sent events. It posts typed requests to start, cancel, resume or review work. Reports are generated from the persisted run. The UI never stores a provider key.

Review the [trust boundaries and role matrix](../SECURITY.md) before using proprietary source.
