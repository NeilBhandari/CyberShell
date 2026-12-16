# CyberShell

[Download v0.2.1-beta for Windows, macOS or Linux](https://github.com/NeilBhandari/CyberShell/releases/download/v0.2.1-beta/CyberShell-Release.zip) · [Setup](#run-locally) · [Release notes](https://github.com/NeilBhandari/CyberShell/releases/tag/v0.2.1-beta) · [MIT license](LICENSE)

I built CyberShell because I wanted to catch the stuff I broke before I pushed to GitHub. And if I asked an AI to fix something, I wanted to see the exact change and what it did to the rest of the repo.

Open a folder or paste a GitHub URL. **Quick** checks the code locally. If you connect a model, you can ask about a finding, have it propose a fix, and review the diff and follow-up checks before anything touches your files.

**Just want to try it?** [Start with the sample](#run-locally), open the chat bubble and type `show F1`. I included three small repos and a Quick audit that runs on first launch so you can click around without an API key or Docker.

![CyberShell in dark mode with GPT-6 Luna, two completed sample audits and seven findings grouped by severity](docs/overview.png)

[Example Deep audit](docs/example-report.md) · [Architecture and permissions](docs/architecture.md) · [Benchmark results](docs/evaluation.md) · [Security model](SECURITY.md)

## Why I still review the diff

The [sample shopping cart](docs/example-report.md) has two prices for standard shipping. One is 500, the other is 800. Python quietly uses the second one. Luna suggested keeping 500.

The duplicate is easy to spot. Which price did the store actually want to charge? I’d want to know that before I hit approve.

![CyberShell chat explains why the second standard shipping price on line 18 of basket.py replaces the first](docs/chat.png)

I use Luna for AI reviews. You can change that in **Settings** or add a second reviewer. I [measured what that extra call got me](#was-a-second-reviewer-worth-it) on the samples.

## What changed in v0.2.1?

One of the new regression tests moves a broken `price()` call into a loop. The code still throws a `TypeError`, but the previous beta said it was fixed. Another call to the same function passed, and CyberShell lost track of the broken one.

- That case now comes back **Inconclusive** in a PR comparison. **Fix it now** also holds back the patch if it can’t verify the affected calls.
- Quick compiles Python in memory without running it. That catches things like an `await` inside a regular function, including in a proposed fix.
- I fixed the file filter that skipped `[id].tsx`, `(store)/page.tsx`, `labels.json` and `comparison.json`. **Review scope** now breaks down why files were filtered.
- If you edit a local file in your editor, chat can flag the old results and open a fresh **Quick** audit for that repo.

Upgrading? [Keep your history](docs/install.md#upgrade) and reimport older GitHub snapshots before running the new checks.

## What can I check?

I’d start with **Quick**. It works offline after setup. Say you’re changing a Java API, a JavaScript client and a SQL migration in the same repo. Open **Review scope** and pick SQL to see what gets checked in the migration. The audit still covers all three. You can see the results under **File coverage**.

| Files | What runs locally |
| --- | --- |
| Python | Syntax, control flow, known values, calls across files, duplicate dictionary keys, mutable defaults and requirement pins |
| Java | Syntax, string comparisons, null checks, decimal precision, empty conditionals and integer math |
| JavaScript, JSX, TypeScript, TSX | Syntax, duplicate keys, comparisons, async callbacks, numeric sorting and more |
| SQL | Syntax, NULL handling and potentially unrestricted updates or deletes |
| C, C++, C# | Syntax, empty conditionals and integer math |
| JSON and YAML | Syntax and duplicate keys in supported mappings |
| HTML, Vue, Svelte and Astro | Markup plus supported inline JS, TS, CSS and SCSS blocks |
| Go, Rust, Swift, Kotlin, Ruby, PHP, PowerShell and [more](docs/checks.md) | Syntax checks using bundled grammars |
| Markdown and other indexed files without a parser | Masking and optional AI review of selected excerpts |

A SQL migration might be *supposed* to update every row. That’s why it shows up as **Needs review** with a large-fix warning. CyberShell never runs the SQL against your database.

If you want a compiler to check your code too, **New audit** has options for Java and for JavaScript and TypeScript. You can also run pytest or Node tests. [See the Docker setup and SQL dialects](docs/checks.md).

## How well does it work?

I put together **120 small bugs across 10 languages** and a corrected version of each one. The first beta caught 69. Both v0.2.0 and v0.2.1 caught **107** and flagged none of the 120 corrected examples. Most of the gain came from Python. The checker can now notice when you change a function in one file and leave a broken call in another.

I used some of these examples to write the checks, so I treat this as a regression test. The loop bug above slipped past all 120 examples. It now has its own [tests for comparisons, repeat audits and proposed fixes](tests/test_beta_021.py).

![Detection accuracy in light mode showing 107 of 120 defects caught and no alerts on the corrected examples](docs/accuracy.png)

Open **Benchmarks → Detection accuracy** to rerun all 240 scans offline. Expand any of the 13 misses to see the code side by side.

### Was a second reviewer worth it?

I tried it on the three sample repos. This is a separate test with 15 labeled lines. A hit means the exact file and line matched.

| Approach | Lines found | Other lines flagged | Model calls |
| --- | ---: | ---: | ---: |
| Local checks | 9 of 15 | 0 | 0 |
| Luna alone | 7 of 15 | 4 | 3 |
| Team with two reviewers | 11 of 15 | 4 | 16 |

The team found more overall, but Solo beat it 3 to 1 on Ticket Desk. The reviewers disagreed once, on a test in Orbit. The second opinion used 36,118 tokens and recovered zero additional labeled lines. I’d leave it optional.

That’s one round. I requested GPT-6 Luna on low effort through ChatGPT. The CLI reported token counts and didn’t return a model ID. **Benchmarks → Reviewer impact** shows each stage and lets you plug in your own prices. The original v4.1 comparison is still under **Model comparison**.

[How I measured it](docs/evaluation.md) · [All 120 pairs](benchmarks/cases.json) · [Recorded votes and usage](docs/paired-review.json)

## Run locally

You need **Python 3.12, 3.13 or 3.14** and an internet connection for the first install. Quick audits work without a model account or Docker.

| What you downloaded | What else you need |
| --- | --- |
| Prepared `CyberShell-Release.zip` | The interface is already built. |
| Git clone or GitHub’s **Download ZIP** | Node.js 24 with npm (22.12+ also works) to build the interface. |

Extract the whole folder somewhere writable. On **Windows**, double-click **Start CyberShell.cmd** inside it. From a terminal, run one command in the project folder.

```powershell
python start.py --open
```

On **macOS, Linux or WSL**, use `python3 start.py --open`. Some Linux distributions package Python’s `venv` module separately. Prefer a native Linux path for a WSL installation. Use separate virtual environments for Windows and Linux.

The first launch sets up `.venv` and builds the web app if needed. Repeat launches reuse them. Leave the terminal open and visit [127.0.0.1:8717](http://127.0.0.1:8717). Press **Ctrl+C** to stop the server. Omit `--open` to skip opening a tab.

- To verify an install, run `python start.py --setup-only`, then `python start.py --check`. The check verifies the local environment and web build and runs three Quick audits in temporary storage. It doesn’t use your audit database or call a model.
- To use Docker inside Ubuntu from Windows, run `./start.ps1 -DockerWsl Ubuntu -Open`. [Check Docker in WSL](docs/checks.md#docker-in-wsl).
- For startup errors, upgrades and release builds, see [installation and recovery](docs/install.md).

### Five-minute demo

1. Open **Help & guide**. Browse the included `orbit-api` source, then reopen the guide and inspect a finding from the first **Quick** audit. Look at the evidence, impact, recommendation and explanation. Download the Markdown report. You can stop here without using a model.
2. To use AI, install the official [Codex CLI](https://developers.openai.com/codex/cli/), run `codex login` using ChatGPT and check `codex login status`. Use the same OS environment as the server. Open **Settings → Refresh models**.
3. Open **Agents → QA**. Add a focus such as “Compare discount thresholds to their docstrings.” Save it. Each role can inherit the default model or select another model in the account catalog.
4. Choose **New audit → Standard**, review the source-sharing checkbox, then start. Inspect the task dependencies, generated tests, verification decisions and measured usage. Use **Deep** to request eligible QA patches. Approval unlocks export. No changes are applied.
5. Open **Benchmarks** for the recorded comparison or run one approach again. Import a local project under **Repositories** when ready. Review [the data boundary](SECURITY.md) first.

### Follow an audit

Open **Overview** to jump to a running audit, pick up a paused one or review a pending patch. In **Workflow**, click a task to see what it depended on, which model ran it, which lines it saw and what it found. Select **Follow live** to jump back to the running task.

On a new audit, **Replay** walks through the saved events one at a time. You can pause, drag the slider or skip to the end. It works offline and doesn’t use any more model calls. Older audits still show the task list and event log.

The timer counts active time across retries and pauses while the live feed reconnects. A paused audit shows any extra calls it needs before you resume it. CyberShell keeps calls available for verification when it calculates that number.

In **Usage**, filter audits by repository and start date. The call count includes retries. Token totals only include responses with both input and output counts. The page shows how many calls reported both, so you can tell when the totals are incomplete.

### Ask CyberShell

Open the chat bubble in the bottom right of any page. Try **What should I fix first?** or write your own question. A suggestion fills the message box. Press Enter to send, or Shift+Enter for a new line. You can minimize chat while it works, then open any cited finding from the answer.

**Latest findings** uses the same active findings as the sidebar. These are saved results. Chat rechecks local files when you open it, return to the window, open **Preview** or send a model question. It checks up to three recent local imports at once, plus the samples. Pick an individual audit to check that repo directly. If the files changed or couldn’t be checked, use **Set up Quick audit** to review the repo and start a new run. GitHub imports stay pinned to the commit you imported.

Choose **No audit data** for general questions. Use **Preview** to see the attachment before sending. Counts include all active findings. To keep requests small, chat includes up to 24 finding summaries in severity order and the 12 newest report summaries. These can include repository names, relative paths, line numbers and recommendations. CyberShell leaves out source files, evidence, patch contents and review notes.

Select **Browse findings** to search every active item in the selected scope, including those outside the model's summary limit. Try `show F1`, `open F2`, `fix F1` or `show high severity findings`. These shortcuts work locally. Expand a card to see the original evidence, impact, recommendation and explanation. **Open in Findings** links to that exact audit and finding even when several reports share the same title.

**Fix it now** uses the usual repair dialog. You can edit the engineer notes, review the models and confirm larger changes before starting. A single-target repair request can fill the notes with your question. Dependency versions still require explicit input. Repairs include self-review and you approve each patch separately. **New audit** opens the normal setup screen so you can choose what to check.

Questions sent to the model use the saved primary connection once, outside the audit budget and Usage totals. ChatGPT allowance or API charges may apply. Stopping a reply can't undo a request the provider already received. Suggested actions never submit an audit, start a repair or approve a change on their own.

Messages stay in memory in this tab. Follow-ups include up to four previous exchanges. Changing the context or saved connection, refreshing the page, or choosing **New chat** clears the conversation. Activity records the provider and outcome. Your provider may retain messages, so leave out secrets.

### Browse a repository

Select **Repositories → View code** to explore the included `orbit-api` sample or an imported folder. Filter the file list, copy the displayed source or select **Refresh** to read changes from disk. Open a finding and choose **View code at line** to see its location. If the file changed after the audit, the viewer warns you and skips the old highlight.

Try **Repositories → Graph** on `orbit-api`. Pick `basket.py` and click **Trace impact**. You'll see that `test_basket.py` imports it. Click the line number to see where, or open a finding from the same panel. You can also start from a patch before approving it.

The arrows point from a file to what it imports. The graph follows local Python imports, relative JavaScript and TypeScript imports and explicit Java imports. Dynamic paths, aliases and unsupported file types can leave gaps. I use it to decide what to check after a change. A file with no arrows can still have callers.

**Repositories → Import repository** offers two sources. Browsing and importing make no model calls.

- **Local folder** accepts an absolute path, including a quoted Windows path. The app keeps a reference to the folder and reads the current files. Use this option for private repositories you have already checked out.
- **GitHub URL** accepts links such as `https://github.com/octocat/Spoon-Knife` with an optional `.git` suffix. Paste a repository root URL without a token, branch or query string. CyberShell downloads the default branch archive, records its commit and stores a filtered, masked snapshot in the local database. Reimport the URL to update it. Past audit links retain their original commit. Attached reports need to be imported again after an update.
- **Private repositories** use your existing [GitHub CLI](https://cli.github.com/) login. Run `gh auth login` for github.com, check the active account with `gh auth status`, then select **Use GitHub CLI for private repositories** before confirming the import. Leave it unchecked for anonymous public access. Keep tokens out of the URL. ZIP export uses the same access mode to fetch the pinned commit. You can browse and run Quick against the saved snapshot offline. Check your permission to share code before using models.

### Choose what leaves the repository

Git checkouts require Git on PATH. CyberShell reads tracked paths from the index and reviews their current working files, including edits. To include untracked files, select **Include untracked Git files** during import. Reimport the same folder to change that choice. Plain folders have no Git index.

All three sources honor repository `.gitignore` and `.cybershellignore` patterns, including nested rules. Either file can exclude a path even when tracked. The built-in limits, hidden file rules and secret filters still apply. For example, put `private/` or `**/experiments/*.py` in `.cybershellignore`. Review **eligible files** in New audit before sharing. That list bounds the paths available to the models. Reviewers receive selected excerpts as the plan unfolds. Open **File coverage** afterward to see which files were checked. Expand a task under **Workflow** to see which lines an agent received.

**Export → Preview ZIP contents** lists the exact paths in a filtered export. The ZIP can include assets outside the audit’s supported source types. A download after preview checks the content fingerprint again. GitHub preview and download each fetch the pinned archive. Older GitHub imports require a one-time reimport to apply the new rules. Save any pending patch before restoring the original and reimporting.

The GitHub importer accepts archives up to 16 MiB compressed and 80 MiB expanded, with at most 20,000 entries. The source limits described in [architecture](docs/architecture.md) also apply. Large projects can be checked out locally and imported by subfolder.

![Read-only source browser with basket.py open in the orbit-api sample repository](docs/source.png)

## Fix a finding

![Expanded finding for a shared default list in basket.py with the explanation, Fix it now button and a link to line 3](docs/finding.png)

1. Open **Findings**, expand a current result and choose **Fix it now** below the explanation. Small fixes have a local check. High-impact, uncertain and dependency changes carry a large-fix warning. Acknowledge the warning and give the agent any constraints. Dependency changes require a reviewed version. Edit masked files locally.
2. The agent proposes one change in the cited file. CyberShell stages it in an isolated copy, reruns local checks and asks the same model to review the diff in a fresh call. The optional secondary reviewer adds one call. You can enable Docker to compare compiler checks and tests before and after. If the audit ran tests, the fix repeats that suite. Newly generated tests are included only if you approved them for that audit. Every previous failure must pass and passing tests must remain green. A renamed, missing or newly skipped case prevents approval. The UI shows when no tests ran.
3. Look under **Findings → Full history** for regressions linked to the original audit and finding. Model suspicions need human verification. CyberShell withholds failed candidates. Retry from the original finding to include the last rejected attempt’s feedback.
4. Review the before and after code in **Patches**. **Apply to working copy** makes the change visible in the repository browser, subsequent audits and exports. Run a new audit before fixing another finding. A separate Deep audit proposal still only unlocks its individual patch on approval.

If you see **Open existing fix**, there’s already a paused fix or a proposal waiting for review for this issue. Open it to pick up where you left off. Approving a change or finishing a new audit on different source retires outdated proposals.

In **Patches**, switch between the original and edited snippets or open **Unified diff** to see nearby lines. Check the baseline and regression results before approving. After approval you can download the patch and a pull request description with the file, finding, audit and test outcomes.

## Apply fixes to a local folder

1. Save open files in your editor. After approving a **Fix it now** change, select **Apply to original repository** on the fix or in **Repositories**.
2. Verify the destination folder and the full diff of all approved edits. Cancel to keep the changes inside CyberShell. Confirm **Apply to original repository** to write them.
3. CyberShell compares the audited files against their original byte hashes, saves a backup in the local SQLite database, then replaces the affected files. Check the working tree and run your own tests. CyberShell leaves Git staging, commits and pushes to you.
4. Select **Roll back** on the success screen or **Roll back last apply** in Repositories. The backup survives restarts. Rollback stops if an affected file changed after the write. If you have already approved another working copy, export or apply that copy first. To discard a pending copy after saving it, use **Export → Restore original source**.

If you save a file while CyberShell is replacing it, CyberShell checks the version it actually displaced. If there’s a conflict, it tries to restore your save. After an interruption, open **Repositories → Recover local files**. If it names an extra file, move it somewhere safe and compare it with your copy before retrying. Each file is replaced separately. Use **Save patch** if your filesystem can’t safely exchange files.

After you apply, roll back or restore a copy, check the banner in **Findings**. It tells you when the last audit covered an older copy. **Review Quick audit** opens the setup so you can run a fresh local check. Changes made outside CyberShell still need a fresh audit.

Audits from versions without byte hashes require a fresh audit and fix for direct writes. You can still save the existing patch. Samples and GitHub imports have no local apply action.

## Export and publish

Use **Repositories → Export** to download a source ZIP. Exports omit Git history, most hidden files, common build trees, links, likely secrets and unsupported binaries. Filtering can omit required files or miss sensitive content. Review the ZIP before sharing. Limits are 16 MiB per file and 80 MiB total. GitHub ZIP export fetches the pinned archive again. If CyberShell can’t read a folder, or an approved edit would be omitted or renamed, export stops.

For approved edits, **Save patch** downloads a cumulative diff. Run the commands from **Copy Git commands** at the root of a matching clean checkout. If you imported a subfolder, both individual and cumulative patches include the path from the Git root. Check the staged diff and run project tests before committing. For local imports this preserves the original history and files that ZIP export skips.

For a GitHub import with write access, install [GitHub CLI](https://cli.github.com/), run `gh auth login` and restart CyberShell. Inspect the changes and type the displayed owner/repository to publish. CyberShell verifies original file contents, creates a [tree](https://docs.github.com/en/rest/git/trees) and [commit](https://docs.github.com/en/rest/git/commits) based on the imported commit and requests a [new branch](https://docs.github.com/en/rest/git/refs) named `cybershell/<copy-id>`. Publishing may trigger repository workflows. Open the returned comparison to review or create a pull request yourself. There is no automatic merge, force push or deployment.

Save your edits before choosing **Restore original source** in Export. This detaches the copy, clears imported advisories and allows GitHub reimport. Historical reviews remain in the local database.

## Connect a model

![Model connection settings in light mode with six providers and GPT-6 Luna selected at low reasoning effort](docs/connections.png)

Go to **Settings → Model connection**. Choose a provider, pick an available model and reasoning effort, then click **Test model**. The test uses a small synthetic prompt with no repository data and checks for a structured response. **Save changes** sets the connection for future audits. The Test button does not save settings. Discovery only confirms that a model is listed.

| Provider | Setup |
| --- | --- |
| ChatGPT | Sign in with `codex login`. The default is GPT-6 Luna with low effort. Testing uses one Codex invocation. |
| [Ollama](https://docs.ollama.com/integrations/codex) | Install a local model and start Ollama on port 11434. Use a model with a large enough context window and structured response support. |
| [LM Studio](https://lmstudio.ai/docs/developer/openai-compat) | Load a compatible model and start the local developer server on port 1234. |
| [Claude](https://platform.claude.com/docs/en/api/messages/create) | Use an Anthropic API key or `ANTHROPIC_API_KEY`. |
| [OpenRouter](https://openrouter.ai/docs/api/reference/overview) | Use an OpenRouter key or `OPENROUTER_API_KEY`. Check the policies of the selected model host. |
| [Grok](https://docs.grok.com/developers/model-capabilities/legacy/chat-completions.md) | Use an xAI key or `XAI_API_KEY`. Choose a chat-compatible model. |

ChatGPT, Ollama and LM Studio use the installed [Codex CLI](https://developers.openai.com/codex/cli/reference/). Local connections use its `--oss --local-provider` mode. The other three services use their own APIs and may charge separately, including for **Test model**. Model discovery alone does not validate billing access or JSON compatibility.

### Save an API key

1. In **Settings**, select Claude, OpenRouter or Grok. Paste the key in the masked field. **Use key** keeps it in the current server session.
2. To reuse it after restart, check **Remember on this device** and click **Save securely**. The new credential applies immediately to both roles. Use **Save changes** separately to persist your selected models.
3. Use **Replace saved key** to rotate a stored credential, or **Forget saved key** to remove the local copy. Revoking the key itself requires the provider’s dashboard. When a temporary key overrides a saved key, restarting restores the saved one.

Storage uses [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) under your current account, macOS Keychain or Linux Secret Service via [keyring](https://keyring.readthedocs.io/en/latest/). If the system store is unavailable, unlock it or use a session key. No plaintext storage fallback is provided. An environment key can be used when there is no saved or temporary key. **Disconnect** disables that provider for the current session.

### Discover models and reasoning effort

**Usage → Available models** shows the model IDs and supported effort levels for the configured connections. Opening Usage, Agents or Settings refreshes discovery. Use **Refresh models** after changing accounts or installing a model. Larger lists include search.

For a ChatGPT login, CyberShell requests the signed-in [Codex model list](https://developers.openai.com/codex/app-server/) and falls back to the CLI catalog if that interface is unavailable. The menu follows the returned models and levels, including new ones. An unavailable saved selection stays flagged until you choose a replacement. GPT-6 Luna at low effort remains the initial default.

### Choose a CLI version

Open **Settings → CLI versions**. **Automatic** compares the version numbers reported by installed executables each time CyberShell resolves a connection. It checks common user and system locations, registered Windows Codex packages, macOS application bundles and the normal PATH command. The desktop app can supply another candidate. You can launch CyberShell independently. It never downloads or updates a CLI.

- Expand a source to check paths. Select a version to pin that exact installation for both reviewers. The choice saves immediately and survives a restart. If the file moves or its version changes, select a replacement or return to **Automatic**.
- Choose **Rescan** after installing an update. This refreshes version checks and the open model lists. Different Codex builds may list different models for the same login. The saved model stays selected. Test unlisted IDs again when changing CLI versions.
- For an unusual installation, set `CYBERSHELL_CODEX_CLI` or `CYBERSHELL_CLAUDE_CLI` to an absolute executable path before launching. This locks that selector until you remove the variable and restart. On Windows point to a native `.exe`. Use only trusted locations.
- ChatGPT, Ollama and LM Studio share the selected Codex CLI. Ollama and LM Studio still use their running local servers. OpenRouter, Grok and direct Claude API connections have no local CLI dependency.

**Claude** defaults to the direct API. Choose **Claude connection → Claude Code CLI** to run the selected [Claude Code executable](https://code.claude.com/docs/en/cli-reference) with your Anthropic API key instead. Check the executable path before use. Both routes list models through the Anthropic API. The CLI route requires a version supporting [structured output](https://code.claude.com/docs/en/headless) and bare mode. It uses API billing and never asks for Claude subscription credentials.

### Test an unlisted model

**Enter model ID** lets you test an unlisted ChatGPT or API model. Enter the provider’s exact ID, choose the effort and select **Test & select**. One small structured request uses the selected connection with no repository content. Normal provider charges may apply. On success, the picker remembers the tested combination and stages the selection. Click **Save changes** or **Save agent** to make it active. A failed test leaves the current selection unchanged. Local model servers still require a listed, loaded model.

Manually tested IDs are marked **Tested ID**. An earlier test records a successful response and cannot guarantee continued access. Replacing a provider key in CyberShell clears its manual entries. If the provider lists the ID later, its current advertised effort levels take precedence.

The primary connection, each agent and the secondary reviewer can use separate effort settings. Claude uses its [effort capabilities](https://platform.claude.com/docs/en/api/models/list). [OpenRouter effort levels](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens) are gateway options and model behavior varies. When a provider reports no adjustable levels, the picker shows **Provider default**. Test the selected combination before authorizing an audit.

The primary provider applies to all regular roles. **Agents** can override individual models within that provider. Changing providers clears model and effort overrides while retaining role instructions. Resuming an audit uses its original provider. **Solo and Standard benchmarks always use ChatGPT Luna** with separate authorization.

Enable **Settings → Secondary reviewer** for a second opinion. Choose any supported provider and model, including the same provider twice. Each provider uses one account per server. Save changes. Standard and Deep send up to 24 findings and selected source to each reviewer separately. Allow at least three attempts and more for specialists. Missing or conflicting opinions require manual review. Fixes use two calls plus one for the optional reviewer. Quick checks and benchmarks bypass this option.

## Modes and budgets

| Mode | Work | Default allowance |
| --- | --- | --- |
| Quick | File inventory, language checks, masking, attached Trivy records and any selected Docker checks | No model calls |
| Standard | Quick plus planning, selected specialists, test generation and evidence review | Up to 7 attempts |
| Deep | Standard plus broader performance eligibility and QA patch proposals, with optional regression runs | Up to 7 attempts |
| Solo benchmark | One independent Luna review without local findings | 1 attempt |

Check the models and reasoning effort before you start. Role overrides and a second reviewer can send parts of the audit to different models. If you change a key or CLI selection, update a detected CLI or restart the server, a pending approval may expire. Paused runs keep their original model settings and ask you to review the connection again when needed.

If you’re editing **Settings** in two tabs, the first save wins. The other tab keeps your draft visible. Copy any edits you want to keep before selecting **Reload saved settings**.

The default is **GPT-6 Luna** (`gpt-6-luna`) at **low** reasoning effort. Choose a different listed model in Settings. Changes apply to future audits. An unsupported model or effort pauses a run. CyberShell never switches to a paid provider automatically. The Usage view and Markdown report distinguish the requested model from the model reported by the service. An unexpected ID stops the run. OpenRouter can return the [canonical slug listed for the selected model](https://openrouter.ai/docs/guides/overview/models). CyberShell records both IDs in that case. If the adapter receives no ID, the result is labeled unverified. The ChatGPT connection uses your ChatGPT account allowance. A user-selected model or higher effort may use more of it.

The initial limits are two parallel specialists, 120 seconds per agent or test task, a 90-second ceiling per Docker runner and zero retries. A retry uses another attempt. The cap counts dispatches including failed preflights. Usage is measured when the provider supplies it. CyberShell cannot enforce a hard token ceiling. Benchmarks use fixed settings. Interrupted runs resume with the original configuration and completed task results. Changed source requires a new audit.

### Read the result

- **Completed** means the selected checks finished. Look at Tests to see whether pytest ran and which cases passed.
- **Partial** lists gaps such as skipped agents, stale evidence, truncated observations and missing verification decisions.
- **Inconclusive** means requested test evidence is missing or cannot be compared. Both incomplete states withhold patch approval. Run a fresh full audit after addressing the reason.
- **Analyze only changed files** compares a compatible baseline and carries unresolved findings forward for unchanged paths. Changing audit mode or model profiles triggers a full review. The report separates new, repeated, carried, cleared, out-of-scope and unconfirmed findings. A carried finding links back to its original audit. Recheck it with a full audit before requesting a fix.

### Review and retain findings

**Findings** opens the same active results counted in the sidebar. It uses each repository’s latest finished audit. Open **Full history** to see earlier observations, rejected results, benchmark trials and fix reviews. One issue can appear in several audits.

Expand an issue to review it. **Review finding** records decisions locally. Assign an owner, acknowledge the finding, dismiss it, accept the risk for a limited time or reopen it. Assignment is a local label and sends no messages. Dismissal and risk acceptance require a reason and expiry. They hide the issue from open counts until it expires or is reopened. The **Review status** filter still shows those issues. Deferred findings cannot be fixed or approved until reopened.

An issue has a repository-specific identity in addition to each audit’s finding ID. An unchanged declaration can move down the file without losing its history. Changed code, ambiguous duplicates, renamed paths, and masked or unparseable content can require a new review. Human decisions stay separate from model prompts. Open a prior audit for its evidence and the current decision history. Reports show the current decision at export time.

**Settings → Local storage → Manage storage** shows local database usage. Preview changes before typing the confirmation text. Cleanup only runs on request.

- Clear the shared analysis cache to recompute local observations on future full audits.
- Prune audit history by age. The latest audit, interrupted work, pending proposals, active copies, rollback chains, linked source audits and decision records are retained. Pruned evidence is no longer available through previous audit links.
- Remove an imported repository to discard its local records, snapshots, history, working copies and backups. This also clears the shared analysis cache. Save approved changes first. Losing a backup permanently removes the ability to roll back that write through CyberShell. Original files, GitHub repositories and stored provider keys stay untouched. SQLite may reuse freed pages without immediately shrinking the database file.

### Compare a pull request

Open **Repositories → Review a PR** and paste a public GitHub PR URL. I usually start with **New** to see what changed, then look at **Persistent** for anything that was already there. **Resolved** lists findings that disappeared on files we could recheck. Missing files go under **Unconfirmed** when they had findings.

This is a read-only Quick review of the common ancestor and the proposed commit. It never runs PR code. By default, new High or Critical findings block the check. Choose a different minimum severity under **Settings → Pull request checks** or override it for a single PR. A pass can include lower-severity warnings. Missing coverage can make the result inconclusive. To share it, open **Preview public comment**, read the summary, type the destination and click **Post public comment**. Posting needs GitHub CLI access. CyberShell checks the revisions again and leaves the merge to you.

### Save a test or share the results

- Open **Tests → Keep regression test** on an audit with generated pytest code. Read the whole file and record an example input and expected result. Approve it separately from the patch. Select the saved test when you enable pytest on a later audit. Manage it under **Repositories → Saved tests**.
- **Evidence ZIP** saves a Markdown summary and JSON with the file hashes, tools, test IDs, outcomes and decisions. It leaves out source, patches, test logs and written notes. The file names and model IDs can still be sensitive, so check before you share.
- [Run the same comparison in CI](docs/checks.md#ci) to get a ZIP without opening the app.

### Optional integrations

- **Docker runners** — With your Python environment active, run `python -m cybershell.setup_runners` to build all three images and check each one with a small example. [Setup instructions](docs/checks.md#optional-runners) also cover building a single image. Open **Settings → Docker runners** to check what’s ready.
- **Generated tests** — With pytest enabled, CyberShell runs your project tests and any saved tests you select. Running brand-new tests from the model takes a separate check in **New audit**. Leave it off and you can still read the code in the report.
- **Activity log** — Open **Settings → Security and activity** to see what each agent can read and propose. The log shows model calls, Docker checks, approvals, exports and writes. You can download it as JSON without including source or prompts.
- **Trivy** — Under Repositories, select an existing JSON report under 1.9 MB with relative target paths matching imported files. The adapter binds matching advisories to the target file hash and GitHub revision. Reimport the report after changes. Automated dependency edits require a uniquely located Python requirement and an exact reviewed version. Other formats and ambiguous locations require manual review. A new successful import replaces the previous report. Confirm version applicability yourself.
- **Skills** — Add reviewed Markdown under `skills/<role>/` or change a role's additional instructions in the UI. The registry reads skills in filename order. A new executable role also needs a schema and scheduler policy. See [architecture](docs/architecture.md).

### Development

Run `python start.py --setup-only` in a source checkout. Activate `.venv` and run the following checks. If using the prepared ZIP, run `npm --prefix web ci` first to install browser test dependencies.

```bash
python -m pytest -q
python -m ruff check cybershell tests runner benchmarks start.py release.py
python -m benchmarks.run
python -m benchmarks.accuracy
python -m benchmarks.reviewers
cd web
npx playwright install chromium
npm test
```

The browser suite starts its own temporary server on port 8718. Set `CHROME_CHANNEL=chrome` to use an installed Chrome. Use `npm run dev` in `web` for hot reload with the backend running on port 8717. GitHub Actions runs the offline application tests and browser checks without ChatGPT credentials.

## License

CyberShell uses the [MIT license](LICENSE). The prepared interface includes [third-party libraries and fonts](THIRD_PARTY_NOTICES.md).

## Scope

This is a single-user local engineering tool. The depth of a check depends on the language, available tools and files in scope. Security work is limited to defensive hygiene, masked observations and existing scanner evidence. There is no active target scanning, exploit generation, automated deployment or automatic PR creation. The release uses versioned working copies in local SQLite and exportable unified diffs. Git worktrees, coverage collection, full dependency resolution, stronger workload isolation and larger controlled evaluations remain future work.

The SQLite database under `.cybershell/` is private local state. It contains sensitive audit material. Set `CYBERSHELL_DB` to override its path. Git ignores the database, generated build, virtual environment and local dependencies. The included results and screenshots use the bundled projects and examples.
