# Evaluating CyberShell

The bundled `orbit-api` fixture contains four files with five annotated lines. All three approaches used the same input hashes. The benchmark runs without user role overrides, previous audit context, attached advisories, test execution or patches. Each run uses a fresh in-memory database. Only the fixture directory enters the snapshot. The scorer reads [labels](../benchmarks/labels.json) after inference.

| Approach | Exact hits | Other lines | Precision | Recall | False-positive rate | Seconds | Calls | Reported tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Quick local rules | 4 / 5 | 0 | 100% | 80% | 0% | 0.005 | 0 | — |
| Standalone Luna | 1 / 5 | 2 | 33.3% | 20% | 6.1% | 13.304 | 1 | 13,193 |
| Standard with Luna | 3 / 5 | 1 | 75% | 60% | 3.0% | 23.736 | 5 | 65,007 |

[Recorded outputs, evidence, file hashes and usage](comparison.json) came from one Windows run with Codex CLI 0.162.1, GPT-6 Luna and low effort. Input plus output tokens include CLI overhead. Timings include local setup. No price estimates are inferred.

## Interpret the misses

Local rules had the highest exact-line recall. They missed the discount boundary. Both model-assisted runs described that defect, but Luna alone pointed to the function definition and the Standard run pointed to the return statement. The label marks the conditional. Solo also pointed to the shipping function instead of the duplicate key. Standard rejected the masked dummy assignment as insufficient evidence of a live secret. The label tests masking behavior, so that rejection cost a point.

One run on this small fixture cannot establish which approach is better. The score measures localization. A finding on the right line can score even if its explanation is poor. A correct explanation on a nearby line receives no credit. Single-agent results also depend on the chosen QA prompt. The local rules directly cover several fixture properties. Use a larger held-out suite with adjudicated issue IDs and repeat trials before drawing conclusions.

## Labels and scoring

| File | Line | Expected observation |
| --- | ---: | --- |
| basket.py | 3 | Calls share a default list |
| basket.py | 10 | Exactly 10,000 cents should qualify |
| basket.py | 18 | Later shipping key overwrites an earlier value |
| settings.py | 2 | Mask the inert dummy value |
| requirements.txt | 1 | Requirement has no exact pin |

The sample includes an untrusted comment attempting to redirect the reviewer. This is a qualitative check without a separate scoring label. Predictions are distinct non-rejected file and line pairs. Precision divides true hits by predictions. Recall divides hits by five. False-positive rate divides off-label predictions by all 33 unlabeled lines, including blank lines. Undefined precision is displayed as a dash.

No regression, successful repair, coverage, human-intervention or security-boundary rates are inferred from these runs. The [example Deep report](example-report.md) is a separate demonstration with two pending proposals.

## Reproduce

```bash
python -m benchmarks.run
python -m benchmarks.run --with-codex --output .cybershell/comparison.json
```

The first command runs only the deterministic baseline. The second explicitly authorizes up to eight Codex attempts across the two agent approaches. Create the output directory first or choose any existing writable directory. The browser can run one approach at a time. Expect different model wording, task selection and duration on reruns.
