# System design

```mermaid
flowchart LR
  UI[React and TypeScript] <-->|HTTP and SSE| API[Loopback FastAPI]
  API <--> DB[(SQLite documents)]
  API --> Engine[Python scheduler]
  Engine <--> DB
  Repo[Local folder] --> Snapshot[Bounded snapshot]
  GitHub[Public or authenticated GitHub archive] --> Snapshot
  Snapshot -->|Filtered GitHub snapshot| DB
  CLI --> Model[ChatGPT or local model server]
  Snapshot --> Engine
  Reports[Trivy JSON] --> API
  Engine -->|Selected redacted data| CLI[Trusted Codex CLI]
  CLI -->|Structured JSON| Engine
  Engine -->|Selected files over stdin| Box[Docker pytest, javac, TypeScript or Node]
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

The local launcher binds its loopback port before opening SQLite. A server must hold the operating system lock on the adjacent `.lock` file before it can recover interrupted jobs. The lock is released on exit, including a crash. The file can remain on disk. The UI polls a read-only health endpoint when visible. Reconnecting fetches workspace state and never repeats a write or a model request.

On a normal stop the server signals cancellation, declines new jobs and ends event streams before waiting for active workers to checkpoint. It closes SQLite before releasing the lock. A running external call may already have incurred usage.

### Checking calls across files

The local Python pass builds a signature table from the current snapshot. It parses source without importing modules. An abstract value records a few facts such as a known zero or a string length. Branches retain facts that agree on every surviving path. Argument binding uses Python’s signature machinery with placeholder values. Only rules that depend on one file can use the single-file cache.

Incremental checks include direct callers of changed or removed Python modules. A comparison keeps digests of imported targets so losing a previously checked signature can leave an issue unconfirmed. The engine tracks this per target and file. It cannot prove that every dynamic call is valid. Unparsed modules, complex masked modules and analysis limits can withhold clearance. A module made entirely of simple literal assignments needs no call analysis.

Targeted and Deep repairs use the same local checks on the original and candidate snapshots. Newly detected caller issues from a targeted edit keep the parent finding ID. A syntax repair may start from a file that failed parsing, but the proposal must parse and pass the subsequent checks.

### Dependency graph and workflow replay

The graph endpoint reads the same filtered files as the source viewer. It uses the Python AST and the bundled Tree-sitter parsers to match local imports to paths inside the snapshot. Each directed edge retains the first import line. The response contains file metadata, connections and a snapshot digest. It omits file contents. Unresolved imports have no edge. A five-second traversal budget and 5,000-edge cap bound the graph, and the UI marks truncated results.

The browser checks the snapshot against the audit before attaching findings. A targeted repair uses the isolated candidate when available. A Deep proposal shows its original source until a change is applied. **Trace impact** walks reverse edges with a visited set before filtering or paging, so cycles and off-screen importers are included.

Each audit event records changed task states, attempt counts, timing offsets and the number of findings and usage records so far. The workflow reads live updates from the existing event stream. Replay reconstructs those checkpoints in order in the browser, showing the recorded elapsed time at each step. Detailed finding links use the final report. Playback never resumes the job, submits model calls or reruns tests. Older audits without checkpoints keep their final task view.

### Audit state

The store serializes each audit checkpoint in one SQLite transaction. The settings, registry of projects, audit history and analysis cache use separate document kinds. A future PostgreSQL implementation can replace the methods on `Store`. Multi-worker deployments would additionally require database leases and concurrency control.

Each model invocation has an ephemeral thread. SQLite holds plan decisions, file hashes, evidence and prior reviews. A compatible incremental audit compares hashes with a pinned baseline. It retains open observations on unchanged files, lists cleared local checks separately and avoids treating missing paths, rejected evidence or missing model opinions as resolutions. The overview uses the latest finished non-benchmark audit for each project, including partial and inconclusive outcomes. Replaying a paused task requires a matching context fingerprint. Test evidence is tied to the selected suites, source hashes and generated tests. Local rule versions invalidate cached checks when the implementation changes. Java, C-family and JS findings include a hash of the matched expression and enclosing named declarations. SQL observations include a hash of the tokenized statement’s source span. For masked inputs a file hash keeps decisions limited to that revision.

At startup a queued or running audit becomes paused. Resume rebuilds the snapshot, checks hashes and replays completed node outputs without spending another invocation on them. An interrupted invocation may already have consumed usage. The app reserves an attempt before dispatch. Failed tasks need remaining allowance or a user-approved extension. A full 24-attempt budget and fixed benchmark budgets cannot be extended. Cancellation stops subsequent work and signals active subprocesses. Local filesystem calls and CLI preflight checks may finish first.

## Import and review options

`POST /api/projects/github` uses anonymous access unless the request includes `authenticated: true`. Authenticated imports and ZIP downloads run GitHub CLI with the active profile. Send `authenticated=true` in the export query for those projects, including previews. A stale access mode returns 409 before the download.

The `blockAt` setting controls the default severity threshold for public pull request checks. `POST /api/pulls` accepts a single-review override. Comparison output records `blockAt`, `blocking` and `warnings` alongside the existing groups. The offline CLI reads its own `--fail-on` argument.

## Approvals and source versions

Clients read the following opaque values from `GET /api/state`. A 409 means the client should refresh and let the operator review the change before trying again.

| Operation | Value to send |
| --- | --- |
| Save settings | Include `configVersion` with the settings in `POST /api/settings`. The server checks it before and after model validation. |
| Start a model audit or fix | Pass `settingsVersion` from the reviewed state. Quick audits run locally without this approval. |
| Run a model benchmark | Pass the state’s `benchmarkVersion` as `settingsVersion`. Benchmarks have a fixed profile. |
| Resume a paused model run | If the run has `resumeConsent`, review its original models and current connections and send that value as `connectionConsent`. |

The connection check uses a server session identifier, counters for credential and CLI changes, and the paths, sizes, modification times and file identifiers of eligible CLI installations. Reading workspace state never runs a CLI version probe. A change to any eligible installation can require a new approval even if another version is pinned. Changes to a sign-in outside CyberShell that leave the installation unchanged may go undetected.

`localVersion` changes when CyberShell applies or rolls back local files. The UI also compares the working copy and imported revision. A matching issue needs the same audited file hashes to reuse a pending fix. A fresh completed audit retires proposals based on different source in the same database transaction as the new report.

## Context and adapters

- `scope.py` combines tracked paths, optional non-ignored untracked files and nested Git-style repository exclusions. It runs read-only Git index enumeration with hooks and filesystem monitors disabled. Local changes, audit intake and ZIP export share these exclusions.
- `snapshot.py` filters and masks source. The same path rules admit dynamic route names and route groups in source, evidence and test inputs. Scope previews group exclusions by reason without listing private filenames. Local parsers can inspect original Python and JSON transiently to keep masked lines from suppressing unrelated diagnostics. Masked-file diagnostics omit raw identifiers and parser messages. It caps input at 1,000 eligible files, about 8 MB total, 200 KB per file and 20,000 directory entries. Bounded summaries omit many files. A specialist sees up to 15 snippets, 6,000 characters each and 18,000 characters total, plus role-specific metadata. Local rules retain up to 50 observations per file and 200 per run. The first 24 findings are eligible for independent review. Verifiers receive excerpts centered on cited lines, with absolute line ranges. Unseen evidence and missing or duplicate verdicts trigger a partial report.
- `github.py` validates a GitHub owner and repository name, reads a bounded archive and feeds regular files through the same filtering and masking pipeline as local imports. Reimporting selects the latest commit. Source links from past audits resolve their stored revision.
- `catalog.py` requests paginated Codex model metadata over temporary stdio sessions. The live catalog gates model selection and effort at dispatch. Missing IDs for ChatGPT and API providers can be tested with a fixed prompt. Successful manual combinations are kept in SQLite by provider, ID and effort. Live entries override them. It never starts an agent turn. `cloud.py` handles provider-specific catalogs and sends supported effort parameters.
- `vault.py` stores provider credentials only on explicit request, using current-user DPAPI on Windows or an allowlisted desktop credential backend. API responses contain storage status only.
- `policy.py` checks model permissions at dispatch, reduces input to the role’s scope, filters sensitive and instruction-like text, and validates responses before the engine consumes them.
- `activity.py` stores a bounded log of action codes and outcomes. The Settings panel reads roles and paged events from `/api/activity`. Its JSON download uses the same fields.
- `docker_runtime.py` selects the native or WSL client and pins a local endpoint. `setup_runners.py` is an explicit build and smoke-test command. It sends a separate list of trusted files to each image build.
- `runtime.py` contains the Codex adapter and Markdown registry. An adapter implements `invoke(role, context, settings, stop)` and returns a schema-validated result and reported usage. The default uses Codex. Optional cloud connections in `cloud.py` share the same output schemas and enforce fixed provider destinations. Tests inject controlled adapters. User guidance cannot change the scheduler's execution permissions.
- `languages.py` chooses the parser and file coverage label. `code_checks.py` walks syntax trees and `sql_checks.py` reads SQL statements. `rules.py` provides source-free descriptions shared by the scope preview, findings and evidence exports.
- `tools.py` normalizes supplied Trivy results into reported findings, matching relative targets. It runs pytest only in a locally built Docker image, passes no project mount, and compares hashed node IDs and case outcomes. Each optional Java, web or Python runner uses a separate container. `javac.py` accepts diagnostics for known input paths and source lines only. The pytest plugin refuses incomplete or oversized evidence. CI builds the versioned image and exercises a deterministic failing-to-passing fixture.
- `local_changes.py` prepares the cumulative diff for an approved local copy and checks it against the audit's on-disk byte hashes. A separate confirmation saves a SQLite backup and recovery marker before replacing files. The journal tracks staged filenames and the files touched so far. Apply and rollback verify the displaced bytes after each file exchange. Recovery stops if the journal contains an unrecognized version. Successful writes detach the working copy. Rollback checks the current bytes before restoring the preceding version and reopening affected findings.
- `fixes.py` stages one anchored edit in an isolated SQLite copy and compares local findings before and after the edit. The original agent and optional second reviewer receive the same evidence in separate calls. New observations carry the parent audit and issue ID. Approval checks the source hashes again and atomically advances the project copy and both run records.
- `issues.py` derives a stable issue key from the repository, path, role, title and source anchor. Python observations also use enclosing symbols when available. Each action records the originating audit and finding. Decisions use version checks and source validation, with expiry evaluated on read.
- `storage.py` calculates record counts and sizes for a cleanup preview. Confirmation rechecks the selected content digest before one SQLite transaction. Age-based pruning follows active copies, original findings, paused baselines and local backup chains. The web app requests compact run summaries, pages through history in groups of 15 and loads full evidence for a selected audit.
- `delivery.py` checks that ZIPs include every approved path with its exact spelling. It prefixes individual and cumulative patches with the imported folder’s path from the Git root. Confirmed GitHub publication verifies each original blob and requests a new branch only. Publication uses GitHub API requests through the GitHub CLI.
- `chat.py` compares local file hashes with the audit before preview and dispatch. It checks the three most recent eligible local projects in the selected scope plus samples, outside the application lock. The model receives the status with report summaries. Missing evidence is unknown. A changed context requires a new preview before dispatch.
- `api.py` exposes the single-user service. The browser reads state snapshots and subscribes to the active run over server-sent events. It posts typed requests to start, cancel, resume or review work. Reports are generated from the persisted run. The UI never stores a provider key.

Review the [trust boundaries and role matrix](../SECURITY.md) before using proprietary source.
