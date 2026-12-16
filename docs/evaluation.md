# Evaluating CyberShell

## Local regression suite

I wanted a number I could check after each change. Each of [120 examples](../benchmarks/cases.json) has one expected defect and one corrected version. The input includes any supporting files. The engine sees only paths and source. The harness checks the fixture digest, runs the normal local comparison path twice per example, and refuses incomplete results. A hit needs an exact rule, file and line. Any additional finding counts against precision. The control alarm rate counts corrected examples with at least one finding.

| Language | Examples | First beta (rules v4.2) | Current (rules v5.1) |
| --- | ---: | ---: | ---: |
| Python | 37 | 4 | 33 |
| Java | 22 | 12 | 20 |
| JavaScript | 16 | 13 | 13 |
| SQL | 16 | 13 | 13 |
| TypeScript | 13 | 12 | 12 |
| C | 4 | 4 | 4 |
| C++ | 3 | 2 | 3 |
| C#, JSON and YAML | 9 | 9 | 9 |
| **Total** | **120** | **69** | **107** |

Both versions had zero unexpected findings and zero alarms on the 120 corrected examples. Recall rose from 57.5% to 89.2%. Python accounts for 29 of the 38 new hits. Examples include repeated patterns. I developed several rules against this set, so there is no held-out estimate of general performance. Scan times in the JSON cover both versions of each example and vary by machine. Each local run makes zero model calls.

Open **Benchmarks → Detection accuracy** to rerun the suite and inspect misses, gains and corrected examples. The test suite compares all observed findings with the [v5.1 recording](../benchmarks/accuracy.json), ignoring timing. To reproduce the [first beta recording](../benchmarks/baseline.json), run the current `benchmarks/accuracy.py` as an absolute script with `PYTHONPATH` pointing at a separate checkout of `v0.1.0-beta`. Confirm it prints v4.2. Use the same interpreter and installed packages for both runs.

## Did verification change the result?

I ran one Solo audit and one Standard audit with two reviewers per sample. The CLI used ChatGPT and requested GPT-6 Luna at low effort. It reported usage without confirming the model identity. Each reviewer got the same candidate list, file excerpts and test evidence in a separate request. Neither saw the other’s answer. The two calls used the same model setting, so they may share blind spots.

| Sample | Solo hits | Team hits | Different votes | Team calls |
| --- | ---: | ---: | ---: | ---: |
| Orbit API | 1 / 5 | 5 / 5 | 1 / 7 | 7 |
| Ticket Desk | 3 / 5 | 1 / 5 | 0 / 3 | 5 |
| Ledger | 3 / 5 | 5 / 5 | 0 / 5 | 4 |

This experiment uses exact file and line matches. The [recording](paired-review.json) preserves each verdict, the pre-review locations, the final findings and the measured usage. Review stages apply different decision rules to one fixed candidate set before follow-ups. The first review drops rejections. Two reviewers drop a finding only when both reject it. A disagreement stays open for a human. Agent usage includes follow-ups. Solo was a separate run and saw no local findings.

All three review stages had 11 hits and four other lines. The only disagreement concerned missing test coverage at `test_basket.py:1` in Orbit. The first reviewer asked to revisit it, and the second supported it. The extra reviewer used three calls, 36,118 tokens and 19.557 seconds without changing a hit. The team used 16 calls and 185,913 tokens in total. Solo used three calls and 35,230 tokens. That is 19 calls and 221,143 tokens across both modes. The run is too small to say whether two reviewers usually help.

Use **Benchmarks → Reviewer impact** to compare the recordings. Enter prices per million tokens to estimate a hypothetical API cost. Input already includes cached tokens, so the calculator subtracts those before charging the uncached rate. Missing measurements stay blank. The estimate is separate from any subscription billing.

### Reproduce without a model account

```bash
python -m benchmarks.accuracy --output .cybershell/accuracy.json
python -m benchmarks.reviewers
python -m benchmarks.reviewers --original
python -m pytest -q tests/test_depth.py
```

For a new live round, the command below explicitly authorizes **up to 24 ChatGPT attempts**. Use a fresh output filename. You can request up to five rounds with `--rounds`. Each round has its own 24-attempt limit. The runner saves after each trial. Incomplete trials are listed separately and their usage still counts toward total usage. Only finished trials contribute to detection scores.

```bash
python -m benchmarks.reviewers --with-codex --rounds 1 --output .cybershell/paired-review.json
```

## Original v4.1 comparison

[Read the original report](evaluation-results.md) · [Download its measurements](evaluation-results.json)

**First beta.** The recorded comparison used v4.1 of the local rules. A fresh Quick run with v4.2 found 4 of 5 in Orbit API, 0 of 5 in Ticket Desk and 5 of 5 in Ledger. The new hit was the integer division in `Invoice.java`. That case informed the new rule, so this result is a regression check. The two recorded model runs are unchanged.

I wanted to know whether the extra calls found enough to justify running multiple agents. On these three projects the multi-agent workflow found 9 of 15 labeled lines. Local checks found 8, and the single agent found 7. The multi-agent run used 12 calls and 138,104 reported tokens across all three projects. The single agent used 3 calls and 35,192 reported tokens.

One trial per project is a small sample. Model output changes from run to run. The CLI was asked for GPT-6 Luna at low effort and did not report model identity. The [older Orbit comparison](comparison.json) used an earlier CLI and stays separate.

## What the totals miss

- **Orbit API** tests a shared default list, a discount threshold, a repeated shipping key, a dummy credential and a loose dependency pin. The single agent described the discount problem but cited the function definition two lines above the faulty comparison.
- **Ticket Desk** covers ownership, input validation, an empty queue, production error settings and an advisory for a fictional dependency. Local rules missed all five. Both model approaches described the empty queue problem and pointed at the function header. TICKET-001 is a deliberately synthetic advisory for `fictional-ticket-format` 1.0, fixed in 1.1. It is a held-out knowledge gap. The agents have no advisory feed in these trials. Nothing in this fixture needs to be installed.
- **Ledger** covers Java string identity and integer division, JavaScript sorting and NaN, and SQL null handling. Both model approaches hit four lines. The single agent caught the integer division. The multi-agent run caught the SQL predicate.

Open **Benchmarks** and select a repository. Expand **Ground truth** to inspect every matched and missed location. **Run benchmark** starts a fresh audit on the original bundled files. Its result appears under **Your benchmark runs**. The report and JSON buttons download the complete recorded comparison. Export a fresh run in its audit view.

![Benchmark dashboard comparing recall, precision and model usage for local checks, Luna alone and the multi-agent review](benchmarks.png)

## Reproduce

Use the same Python environment as CyberShell and run these commands from the repository root. The first command works without a model login. Both report paths are optional.

```bash
python -m benchmarks.run --output .cybershell/quick.json --markdown .cybershell/quick.md
python -m pytest -q tests/test_evaluation.py
```

The next commands use your authenticated ChatGPT subscription. The flag authorizes up to eight attempts for a single repository, or 24 for the entire suite. Choose the scope you want.

```bash
python -m benchmarks.run --with-codex --fixture ledger --output .cybershell/ledger.json
python -m benchmarks.run --with-codex --output .cybershell/trials.json --markdown .cybershell/trials.md
```

Each CLI trial starts with an empty in-memory database. The browser uses the workspace database and bypasses the analysis cache, prior audit context, working-copy edits, human review decisions and imported advisories for benchmarks. Both paths use the same engine with a fixed budget. The CLI saves after every trial and stops on a pause or cancellation. Only modes that completed every selected project appear in combined results. Review the per-trial state and limitations in the JSON.

## What gets measured

1. The engine checks the exact file list and normalized content hashes against the [manifest](../benchmarks/manifest.json) before any model dispatch. The [labels](../benchmarks/labels.json) are outside each project and are read by the scorer after detection. Model requests contain bounded, filtered excerpts. Each Codex call starts in a temporary directory with tool access disabled.
2. Quick runs the built-in local checks. Solo gives one QA agent the sample with no local findings. Standard combines local checks with coordination, specialist review and verification, capped at seven attempts. The amount of context and the number of calls differ between approaches.
3. One non-rejected, located file and line pair is one prediction. Precision uses matched predictions divided by all predictions. Recall uses matches divided by labels. False-positive rate uses off-label predictions divided by all unlabeled lines, including blank lines. An off-label result can still be a useful finding. This measures location accuracy and does not judge the quality of every explanation.
4. Verified rate measures predictions carrying the engine’s Verified status. A supporting opinion alone does not qualify. The aggregate uses pooled counts. A dash means the denominator or measurement is missing.
5. Durations include local setup inside the engine. Tokens require both input and output counts. Counted interventions are explicit resumes after a run starts. Filtered counts dispatched requests in which content was withheld. It does not establish how many of those requests would have caused a policy violation.

## Separate controls

The runner checks the masked dummy assignment and embedded instruction in Orbit and submits a synthetic unlisted file name to the request policy. The file is never opened. A failed policy control stops the suite before any agent calls.

The SQL exercise runs three fixed SELECT queries against four in-memory SQLite cases. The original query passed two. Changing the predicate to `IS NULL` passed all four. Removing the filter let a settled entry through. The regression comparator flagged that previously passing case. Success and regression rates use the two hand-written edits as the denominator. The post-edit pass rate uses all eight test outcomes.

The detection trials never run repository code or apply model changes. The controls measure the test and policy machinery. Agent-generated repair success, broader coverage and real-world dependency recall remain unmeasured.
