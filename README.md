# CyberShell

[Download v0.2.2-beta](https://github.com/NeilBhandari/CyberShell/releases/download/v0.2.2-beta/CyberShell-Release.zip) · [Run locally](#run-locally) · [User guide](docs/guide.md) · [Architecture](docs/architecture.md)

I built CyberShell to catch bugs before I push. It checks a local folder or GitHub repo, shows me the exact lines behind each finding, and lets me review an AI-generated fix before it touches my files.

![CyberShell dashboard showing a local check and a multi-agent review of the same sample repo](docs/overview.png)

## Run locally

Extract the [release ZIP](https://github.com/NeilBhandari/CyberShell/releases/download/v0.2.2-beta/CyberShell-Release.zip). You’ll need Python 3.12–3.14 and internet access for the first setup. Building from a clone also requires Node.js 22.12+ and npm.

- **Windows** — Double-click `Start CyberShell.cmd`.
- **macOS or Linux** — Run `python3 start.py --open` from the extracted folder.

Start with `orbit-api`, one of three bundled repos. **Quick** runs locally without a model or Docker. Open chat and type `show F1` to inspect the first finding.

## Follow a review

I selected GPT-6 Luna for this **Standard** audit. You can see QA and Security working in parallel below. Click a task to inspect its source excerpts, timing and token usage. **Replay** walks through the saved run without making another model call.

![Workflow replay showing two agents running in parallel and the four files sent to QA](docs/workflow.png)

QA caught a bug in the sample cart. An order of exactly $100 should get 10% off. The check in `basket.py` used `cents > 10000` and charged full price.

**Trace impact** shows which files import the code you’re changing. Here, `test_basket.py` imports `basket.py`. Click the line number to jump to the import.

![Dependency graph showing basket.py, its importer and three active findings](docs/graph.png)

**Fix it now** proposes an edit in an isolated copy. CyberShell rechecks the change, links new issues to the original finding and shows you the diff. You can export an approved patch or publish it to a new GitHub branch.

![The discount finding with the evidence, suggested fix and independent review](docs/finding.png)

## Under the hood

- **Python, FastAPI, SQLite, React and TypeScript.** Server-sent events stream task updates to the browser.
- **Local checks** cover Python, Java, JavaScript, TypeScript, SQL and [other languages](docs/checks.md). Optional Docker runners add compiler checks and tests.
- **[Model settings](docs/guide.md#connect-a-model)** let you switch between ChatGPT, Ollama, LM Studio, Claude, OpenRouter and Grok, or add a second reviewer.

On my [regression suite](docs/evaluation.md), local checks caught **107 of 120** seeded bugs across 10 languages and flagged **0 of 120** corrected examples. I used some of these cases to develop the checks.

[Install or upgrade](docs/install.md) · [Security and privacy](SECURITY.md) · [Release notes](https://github.com/NeilBhandari/CyberShell/releases/tag/v0.2.2-beta) · [MIT license](LICENSE)
