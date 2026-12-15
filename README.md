# CyberShell

**Local QA orchestration with reviewable evidence.** Point CyberShell at a source folder, run a local check or a Codex-assisted audit, and follow the work from initial inventory to a Markdown report. The original folder stays untouched.

![CyberShell overview with two completed sample audits, the Luna runtime and a severity chart](docs/overview.png)

[Example Deep audit](docs/example-report.md) · [Architecture and permissions](docs/architecture.md) · [Benchmark results](docs/evaluation.md) · [Security model](SECURITY.md)

## Why use it?

A local rule can establish that Python overwrites a duplicate dictionary key. It cannot tell you which shipping price the business intended. In the [sample audit](docs/example-report.md), Luna proposed keeping the first rate and acknowledged that uncertainty. CyberShell preserves the evidence, records the proposal separately and leaves the decision to a developer.

The workflow uses a custom Python scheduler, SQLite checkpoints, a bounded context selector and typed Codex responses. A planner chooses which specialists to call. Verification can reject a claim, request a follow-up or support it. Only a deterministic observation receives the **Verified** label. A proposed edit must match a unique piece of source and clear its original check before it reaches review.

## Run locally

Use Python 3.12–3.14 and Node.js 22.12+ or 24. The development environment used Python 3.14, Node 24 and Codex CLI 0.162.1 on Windows. Quick audits work without a Codex login or Docker. The server checks the installed CLI's status and model catalog for the settings screen.

**Windows PowerShell** from the repository root

```powershell
.\start.ps1
```

The script creates a virtual environment, installs dependencies, builds the web app and starts the server. To run without a PowerShell script, use the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m cybershell
```

**Linux or WSL2**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm --prefix web ci
npm --prefix web run build
python -m cybershell
```

Open [127.0.0.1:8717](http://127.0.0.1:8717). For subsequent starts, use only the last command in the same environment. Keep one server process per database. Press Ctrl+C to stop it.

### Five-minute demo

1. On first start CyberShell actually runs **Quick** on the included `orbit-api` sample. Select the row under Recent audits. Inspect the duplicate key under Findings and export the report.
2. To use AI, install the official [Codex CLI](https://developers.openai.com/codex/cli/), run `codex login` using ChatGPT and check `codex login status`. Use the same OS environment as the server. Open **Settings → Refresh models**.
3. Open **Agents → QA**. Add a focus such as “Compare discount thresholds to their docstrings.” Save it. Each role can inherit the default model or select another model in the account catalog.
4. Choose **New audit → Standard**, review the source-sharing checkbox, then start. Inspect the task dependencies, generated tests, verification decisions and measured usage. Use **Deep** to request eligible QA patches. Approval unlocks export. No changes are applied.
5. Open **Benchmarks** for the recorded comparison or run one approach again. Import a local project under **Repositories** when ready. Review [the data boundary](SECURITY.md) first.

### Browse a repository

Select **Repositories → View code** to explore the included `orbit-api` sample or an imported folder. Filter the file list, copy the displayed source or select **Refresh** to read changes from disk. Open a finding and choose **View code at line** to see its location. If the file changed after the audit, the viewer warns you and skips the old highlight.

**Repositories → Import repository** offers two sources. Browsing and importing make no model calls.

- **Local folder** accepts an absolute path, including a quoted Windows path. The app keeps a reference to the folder and reads the current files. Use this option for private repositories you have already checked out.
- **GitHub URL** accepts public links such as `https://github.com/octocat/Spoon-Knife` with an optional `.git` suffix. Paste a repository root URL without a token, branch or query string. CyberShell downloads the default branch archive, records its commit and stores a filtered, masked snapshot in the local database. Reimport the URL to update it. Past audit links retain their original commit. Attached reports need to be imported again after an update.

The GitHub importer accepts archives up to 16 MiB compressed and 80 MiB expanded, with at most 20,000 entries. The source limits described in [architecture](docs/architecture.md) also apply. Large projects can be checked out locally and imported by subfolder.

![Read-only source browser showing the sample basket.py file](docs/source.png)

## Connect a model

![Settings with the three supported Codex connections](docs/connections.png)

Go to **Settings → Model connection**. Choose a provider, select **Refresh models**, pick an available model and click **Test model**. The test uses a small synthetic prompt with no repository data and checks for a structured response. **Save changes** sets the connection for future audits. The Test button does not save settings. Discovery only confirms that a model is listed.

| Provider | Setup |
| --- | --- |
| ChatGPT | Sign in with `codex login`. The default is GPT-6 Luna with low effort. Testing uses one Codex invocation. |
| [Ollama](https://docs.ollama.com/integrations/codex) | Install a local model and start Ollama on port 11434. Use a model with a large enough context window and structured response support. |
| [LM Studio](https://lmstudio.ai/docs/developer/openai-compat) | Load a compatible model and start the local developer server on port 1234. |

All three use the installed [Codex CLI](https://developers.openai.com/codex/cli/reference/). Local connections use its `--oss --local-provider` mode. CyberShell does not install model weights, accept arbitrary endpoints or collect API keys. The selected provider applies to all roles. **Agents** can override individual models within that provider. Changing providers clears model and effort overrides while retaining role instructions. Resuming an audit uses its original provider. **Solo and Standard benchmarks always use ChatGPT Luna** with separate authorization.

## Modes and budgets

| Mode | Work | Default allowance |
| --- | --- | --- |
| Quick | Inventory, local Python and JSON checks, requirements and redaction observations, attached Trivy records | No model calls |
| Standard | Quick plus planning, selected specialists, test generation and evidence review | Up to 7 attempts |
| Deep | Standard plus broader performance eligibility and QA patch proposals, with optional regression runs | Up to 7 attempts |
| Solo benchmark | One independent Luna review without local findings | 1 attempt |

The default is **GPT-6 Luna** (`gpt-6-luna`) at **low** reasoning effort. Choose a different listed model in Settings. Changes apply to future audits. An unsupported model or effort pauses a run. No automatic model escalation, paid API integration or API-key fallback is included. The ChatGPT connection uses your ChatGPT account allowance. A user-selected model or higher effort may use more of it.

The initial limits are two parallel specialists, 120 seconds per agent or test execution and zero retries. A retry uses another attempt. The cap counts dispatches including failed preflights. Usage is measured when Codex supplies it. CyberShell cannot enforce a hard token ceiling. Benchmarks use fixed settings. Interrupted runs resume with the original configuration and completed task results. Changed source requires a new audit.

### Optional integrations

- **Docker and pytest** — Build the local runner with `docker build -t cybershell-py:1 runner`. Recheck Settings, then enable isolated pytest when creating a Python audit. The runner receives sanitized Python files and generated tests. It has no project dependencies beyond the image. The container path needs validation on your Docker installation. See [isolation details](SECURITY.md).
- **Trivy** — Under Repositories, select an existing JSON report under 1.9 MB with relative target paths matching imported files. The adapter retains matching advisory metadata for future audits. A new successful import replaces the previous report. Confirm version applicability yourself.
- **Skills** — Add reviewed Markdown under `skills/<role>/` or change a role's additional instructions in the UI. The registry reads skills in filename order. A new executable role also needs a schema and scheduler policy. See [architecture](docs/architecture.md).

### Development

From an activated virtual environment, after building the web app

```bash
python -m pytest -q
python -m ruff check cybershell tests benchmarks
python -m benchmarks.run
cd web
npx playwright install chromium
npm test
```

The browser suite starts its own temporary server on port 8718. Set `CHROME_CHANNEL=chrome` to use an installed Chrome. Use `npm run dev` in `web` for hot reload with the backend running on port 8717. GitHub Actions runs the offline application tests and browser checks without ChatGPT credentials.

## Scope

This is a single-user local engineering tool. Python has the strongest checks. Other supported source types receive inventory and selected contextual review. Security work is limited to defensive hygiene, masked observations and existing scanner evidence. There is no active target scanning, exploit generation, automated deployment or automatic PR creation. The release uses in-memory patch snapshots and exportable unified diffs. Git worktrees, coverage collection, full dependency resolution, stronger workload isolation and larger controlled evaluations remain future work.

The SQLite database under `.cybershell/` is private local state. It contains sensitive audit material. Set `CYBERSHELL_DB` to override its path. Git ignores the database, generated build, virtual environment and local dependencies. The included results and screenshot use only the bundled sample.
