# CyberShell audit · orbit-api

Deep · Completed · 31.307s · 5 Codex attempts

Runtime · chatgpt

## Scope

4 files in scope · 0 skipped · Python · Manifest

Architecture: a small Python basket module with settings and requirements, plus one test file; audit executable basket logic and its tests, then review the manifest for dependency maintenance.

## Findings

### Medium · Mutable default argument (Verified)

basket.py:3 · Local checks · QA

Evidence — add_item uses a mutable literal as a parameter default.

Impact — Calls share a default object and may retain previous data.

Recommendation — Accept None and create a fresh object inside the function.

Explanation — Python creates the default once, so later calls reuse it.

Independent review — In basket.py line 3, add_item defaults items to a mutable list, which is shared across calls that omit the argument. A None default with a fresh list per call is an appropriate fix.

### High · Duplicate dictionary key (Verified)

basket.py:18 · Local checks · QA

Evidence — A literal key occurs twice in one dictionary.

Impact — The later entry overwrites the earlier value.

Recommendation — Keep one entry for each intended key.

Explanation — A dictionary keeps only the last value assigned to each key.

Independent review — In basket.py lines 15–16, the returned dictionary literal repeats the "standard" key; the later 800 value overwrites 500. Keep one intended rate or use distinct keys.

### Low · Unpinned requirement (Verified)

requirements.txt:1 · Local checks · Dependency

Evidence — This requirement lacks an exact version.

Impact — Installations may differ without a separate lock.

Recommendation — Use a reviewed lock file for deployments.

Explanation — The installer can choose a different version each time.

Independent review — requirements.txt line 1 specifies pytest with a lower bound (>=8), not an exact version. A reviewed lock file is suitable for reproducible deployments.

### Medium · Sensitive-looking assignment redacted (Needs review)

settings.py:2 · Local checks · Security

Evidence — The redaction filter masked this line.

Impact — A value matched a protection rule. Its validity is unknown.

Recommendation — Check the original locally. Keep live credentials outside source control.

Explanation — CyberShell hid a possible secret. It may be a placeholder.

Independent review — settings.py line 2 is redacted in the supplied evidence, so the underlying assignment and whether it contains a sensitive value cannot be independently verified.

### Medium · Discount threshold excludes exactly 10,000 cents (Supported)

basket.py:8 · Codex · QA

Evidence — The docstring says the discount applies “at or above 10000 cents,” but the condition is `if cents > 10000:`.

Impact — A purchase of exactly 10,000 cents is charged at full price despite meeting the documented discount threshold.

Recommendation — Use `>= 10000` and add a boundary test for `discount(10000)`.

Explanation — The rule includes the exact cutoff, but the code skips it.

Independent review — basket.py line 9 checks cents > 10000 despite the docstring at line 8 saying the discount applies at or above that threshold. Exactly 10000 therefore receives no discount; use >= and cover the boundary.

### Medium · Shipping rate is overwritten (Supported)

basket.py:15 · Codex · QA

Evidence — The returned dictionary contains `"standard": 500` followed by `"standard": 800`.

Impact — The 500-cent rate is discarded, so callers always receive 800 for standard shipping.

Recommendation — Use distinct keys for the intended shipping options or retain the correct single standard rate.

Explanation — Both entries use the same name, so the second replaces the first.

Independent review — basket.py lines 15–16 show duplicate "standard" keys with values 500 and 800; Python retains the later value. Use distinct option keys or the intended single rate.

### Low · Tests omit item accumulation and shipping behavior (Supported)

test_basket.py:1 · Codex · QA

Evidence — The test module imports and tests only `discount` and `total`; it has no assertions for `add_item` or `shipping`.

Impact — The shared mutable default and overwritten shipping rate are not covered by tests, allowing these regressions to pass.

Recommendation — Add deterministic tests asserting independent default `add_item` calls and the intended shipping options and rates.

Explanation — These tests can pass even if the untested functions break.

Independent review — test_basket.py lines 1–8 import and assert behavior only for discount and total; there are no tests for add_item or shipping. The coverage gap is accurate, though the suggested tests should encode the intended shipping options and rates.

## Test evidence

No isolated tests executed.

## Proposed changes

Pending · basket.py

A fresh list per call prevents omitted-argument calls from sharing accumulated items, while preserving caller-supplied lists.

Diff withheld pending approval or rejected.

Pending · basket.py

The repeated key silently overwrites the 500-cent value; retaining one entry removes the ambiguity. The intended rate is unclear, so this keeps the first declared value.

Diff withheld pending approval or rejected.

## Workflow

- Inventory · Completed

- Local checks · Completed

- Orchestrator · Completed gpt-6-luna

- QA · Completed gpt-6-luna

- Dependency · Completed gpt-6-luna

- Verification · Completed gpt-6-luna

- Remediation · Completed gpt-6-luna

- Report · Completed

## Usage reported by Codex

| Agent | Model | Input | Output | Cached |
| --- | --- | ---: | ---: | ---: |
| Orchestrator | gpt-6-luna | 12560 | 53 | 0 |
| Dependency | gpt-6-luna | 12649 | 83 | 0 |
| QA | gpt-6-luna | 13010 | 422 | 0 |
| Verification | gpt-6-luna | 13531 | 399 | 0 |
| Remediation | gpt-6-luna | 12894 | 179 | 0 |

Verified means a deterministic check matched. Imported advisories, model opinions and test output need human review. No changes were applied.
