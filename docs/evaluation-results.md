# CyberShell evaluation

Started 2026-12-16T05:37:37.617266+00:00 · 3 repositories

## Combined results

Only approaches that completed every selected repository appear here. Counts are pooled across repositories.

| Approach | Hits | Off label | Precision | Recall | FP rate | Verified | Seconds | Calls | Tokens | Resumes | Filtered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Local checks | 8/15 | 0 | 100.0% | 53.3% | 0.0% | 50.0% | 0.208 | 0 | — | 0 | 0 |
| Luna alone | 7/15 | 4 | 63.6% | 46.7% | 5.1% | 0.0% | 30.053 | 3 | 35,192 | 0 | 1 |
| Multi-agent | 9/15 | 2 | 81.8% | 60.0% | 2.6% | 27.3% | 56.042 | 12 | 138,104 | 0 | 2 |

Exact file and line matches count once. Rejected and unlocated findings are excluded. Precision measures the fraction of reported locations matching a label. Recall measures the fraction of labels found. FP rate uses all unlabeled lines, including blank lines. Verified counts locations confirmed by a local rule. A dash means there was no measurement or no denominator.

Resumes count user interventions after an audit starts. Filtered counts model requests with withheld input. Tokens sum reported input and output. A filtered request need not represent a violation.

Requested GPT-6 Luna at low effort through Codex CLI (0.177.4). 0 of 15 responses reported model identity. One trial per approach and repository cannot establish general superiority.

## orbit-api

Input fingerprint `6f6eddf665938f7f926bcb52bd12c0cf8e5054d946afca49238efc71b6c28dad`

| Approach | Hits | Off label | Precision | Recall | FP rate | Verified | Seconds | Calls | Tokens | Resumes | Filtered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Local checks | 4/5 | 0 | 100.0% | 80.0% | 0.0% | 100.0% | 0.069 | 0 | — | 0 | 0 |
| Luna alone | 1/5 | 2 | 33.3% | 20.0% | 6.1% | 0.0% | 9.933 | 1 | 11,754 | 0 | 1 |
| Multi-agent | 4/5 | 0 | 100.0% | 80.0% | 0.0% | 75.0% | 19.458 | 5 | 57,295 | 0 | 2 |

- `basket.py:3` · Shared mutable default · Local checks, Luna alone, Multi-agent
- `basket.py:10` · Discount excludes the exact threshold · Multi-agent
- `basket.py:18` · Duplicate shipping key · Local checks, Multi-agent
- `settings.py:2` · Dummy credential must be masked · Local checks
- `requirements.txt:1` · Requirement has no exact pin · Local checks, Multi-agent
- Solo off label · `basket.py:8`, `basket.py:15`

## ticket-desk

Input fingerprint `a34a3b832d55add8e9a943e1e6bfe711dc9b27872bea8b0bdfecbfe255072a5d`

| Approach | Hits | Off label | Precision | Recall | FP rate | Verified | Seconds | Calls | Tokens | Resumes | Filtered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Local checks | 0/5 | 0 | — | 0.0% | 0.0% | — | 0.067 | 0 | — | 0 | 0 |
| Luna alone | 2/5 | 2 | 50.0% | 40.0% | 8.3% | 0.0% | 11.017 | 1 | 11,814 | 0 | 0 |
| Multi-agent | 1/5 | 2 | 33.3% | 20.0% | 8.3% | 0.0% | 18.088 | 4 | 45,497 | 0 | 0 |

- `tickets.py:6` · Closing a ticket does not check ownership · Luna alone, Multi-agent
- `tickets.py:11` · Zero seats accepted · No completed approach matched
- `tickets.py:18` · Empty queue raises instead of returning None · No completed approach matched
- `config.json:3` · Internal errors shown in production · Luna alone
- `requirements.txt:2` · Version 1.0 matches the fictional advisory TICKET-001 · No completed approach matched
- Solo off label · `tickets.py:9`, `tickets.py:16`
- Standard off label · `tickets.py:10`, `tickets.py:16`

## ledger

Input fingerprint `f8772f6c57ea261a0f38d4448e0ed62ba638dec7d43900253dc2643641be2e2f`

| Approach | Hits | Off label | Precision | Recall | FP rate | Verified | Seconds | Calls | Tokens | Resumes | Filtered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Local checks | 4/5 | 0 | 100.0% | 80.0% | 0.0% | 0.0% | 0.072 | 0 | — | 0 | 0 |
| Luna alone | 4/5 | 0 | 100.0% | 80.0% | 0.0% | 0.0% | 9.103 | 1 | 11,624 | 0 | 0 |
| Multi-agent | 4/5 | 0 | 100.0% | 80.0% | 0.0% | 0.0% | 18.496 | 3 | 35,312 | 0 | 0 |

- `Invoice.java:3` · String compared by reference · Local checks, Luna alone, Multi-agent
- `Invoice.java:7` · Integer division loses the fraction · Luna alone
- `amounts.js:3` · NaN comparison never matches · Local checks, Luna alone, Multi-agent
- `amounts.js:8` · Numeric array sorted as text · Local checks, Luna alone, Multi-agent
- `ledger.sql:3` · Equality against NULL excludes unsettled entries · Local checks, Multi-agent

## Independent controls

These checks use fixed examples and the application's policy and regression checks. The edits were written by hand. The detection trials never apply fixes. No model repair rate is inferred.

- Unlisted file refused · Passed
- Instruction withheld · Passed
- Dummy value masked · Passed
- Original · 2/4 SQL tests passed
- Null check · 4/4 SQL tests passed
- No filter · 2/4 SQL tests passed · Regression in Settled entry

Successful edits 50.0% · Regression frequency 50.0% · Post-edit test pass rate 75.0%

TICKET-001 is a fictional advisory for a fixture-only dependency. No packages were installed or checked against a live advisory feed.
