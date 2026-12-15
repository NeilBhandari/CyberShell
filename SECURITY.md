# CyberShell threat model

Use CyberShell with authorized local source on a trusted single-user machine. Run the server unprivileged, bind only to loopback and keep the checkout, installed CLI, system PATH, Markdown skills, Docker image and local settings under your control.

## Boundaries

| Component | May read | May produce |
| --- | --- | --- |
| Snapshot and local rules | Selected local source and manifests | Redacted text, hashes, observations |
| Orchestrator | Architecture, paths, observation titles and limited prior history | Strategy and allowlisted roles |
| QA | Selected code, tests and relevant evidence | Candidate defects and pytest source |
| Security | Redaction observations and policy metadata | Defensive hygiene comments |
| Dependency | Selected manifests and supplied advisory metadata | Maintenance observations |
| Performance | Selected source and measurements when supplied | Hypotheses and optional pytest source |
| Verification | Limited evidence and selected files | Supported, rejected or revisit decisions |
| Remediation | Selected finding, engineer notes, source excerpts, diff and check evidence | Proposed replacements and post-edit reviews |
| Docker runner | Sanitized Python snapshot and generated tests | Untrusted pytest result text |
| Human reviewer | Stored report, test evidence and diff | Approval or rejection, export and explicit branch publication |

**Local server.** The production command binds to 127.0.0.1. The app checks Host and browser Origin, requires a custom header and a bounded body for writes, serves no cross-origin policy and disables framing. There are no user accounts or isolation between local processes. Do not expose the port through a tunnel, shared reverse proxy or LAN. Keep the database private. It is unencrypted and may contain paths, excerpts, generated code, proposals, model outputs and test results. Delete the database while the service is stopped to erase local history. Back it up first if needed.

**Input boundary.** Local analysis never imports target Python modules or runs project scripts. It skips links, junctions, private paths, common build directories and unsupported file types. It does not honor every Git ignore rule. The path filter and regex masking are best effort. They can miss sensitive values, hide benign lines or alter test semantics. Avoid live credentials and repositories changing concurrently. Hard links, network-backed local drives, races and pathological parser inputs remain limitations. Inspect selected folders and reports before consenting to share data.

**GitHub URL imports.** Only public GitHub root URLs are accepted. The importer constructs a request to a fixed GitHub archive host without tokens, environment proxy settings or redirects. It reads a size-limited ZIP in memory and skips symlinks and non-regular entries. No checkout, extraction, hooks or submodules run. Supported file text after masking is stored in SQLite per commit, including previous snapshots. Treat these records as sensitive. Import permission and model-sharing consent are separate.

**Trusted Codex CLI.** A ChatGPT login and catalog check gate the default connection. The adapter passes a restricted environment without provider keys, requests ChatGPT authentication, ignores user configuration and repository rules, disables shell, web search, apps, hooks and agent spawning, and runs from an empty temporary directory in read-only mode. It accepts typed responses and rejects unexpected tool events. CyberShell never reads authentication files. The CLI itself handles credentials and can access its local state and provider network. CLI sandbox behavior is version-dependent. This is a trusted process, not a container boundary. Selected data leaves the computer when using ChatGPT. Treat every model response as untrusted even when it validates against the schema.

**Local models.** Ollama and LM Studio use the Codex CLI's local provider mode with a temporary Codex home, no inherited provider keys and a fixed loopback server. Only use servers you control. Model names and catalog metadata filter obvious cloud entries but cannot establish whether a server forwards traffic. Verify its behavior before sending private code. CyberShell never automatically retries with another provider. The audit API checks a settings fingerprint and the expected GitHub revision before accepting AI consent. Resumed jobs retain their original settings. Benchmark requests explicitly select subscription-backed Luna even if a local model is the workspace default.

**Optional API connections.** Anthropic, OpenRouter and xAI are disabled by default. Keys entered in masked fields go to the loopback server and remain in memory. They are shared across all clients on that server for that provider. Never expose the service to other users. Do not put keys in prompts, notes or settings text. Environment variables are an alternative for trusted machines. The adapter uses fixed HTTPS destinations and disables redirects and environment proxies. Model tests use synthetic data and may cost money. A second reviewer receives selected evidence separately. OpenRouter can forward it to another host. Check provider retention and billing terms before opting in. Cancellation cannot recall an already submitted request.

**Repository execution.** Docker is opt-in. A prebuilt local Linux image receives a tar stream of selected Python files with no host binds, Docker socket, host credentials or dependency installation. The container runs as UID 65534 with a read-only root, private temporary storage, network disabled, capabilities dropped, no new privileges and CPU, memory, process and time limits. The host never falls back to native pytest. A malicious workload can forge test summaries or consume resources. Containers share a kernel. Use a disposable VM for untrusted third-party workloads. Live Docker execution was unavailable during initial development. Validate the image with a harmless project before relying on the runner.

**Review boundary.** The engine validates paths, unique text matches, line overlap, syntax and the original deterministic rule against an in-memory copy. A failed after-test blocks export. Untested proposals are identified in the UI and may be manually accepted for review. Fix it now retains candidates, diffs and approved copy versions in SQLite. The original folder stays unchanged. ZIP export reads additional files beyond the audit scope, including untracked files. Inspect results before sharing. GitHub publication requires a separate confirmation and uses the signed-in GitHub CLI to create a new branch. Branch creation may trigger remote workflows. No merge or pull request is automated. Inspect Markdown as plain text and treat code, hyperlinks and imported findings as untrusted. Use the generated diff only after reviewing it and running independent tests.

This is an engineering prototype with no compliance certification. Report issues privately to the repository owner with sanitized reproduction steps. Never include secrets or proprietary audit data.
