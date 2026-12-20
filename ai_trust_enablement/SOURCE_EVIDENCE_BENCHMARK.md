# Source evidence screening — external FEVER Symmetric audit

20 December 2026. Candidate answer-level engine 1.1 and experimental shadow scorers. This is not an LLM fine-tune, a new proof of semantic entailment, a deployment, or an independently executed validation.

## Concrete trust-boundary defect and repair

The pinned answer-level implementation at commit `454f3b19725b61f17d1ad8489a6491939f5f673f` (blob `19a33e183a69f1a474fdb33fd708e2a2ddde54da`) concatenated the prompt with the evidence before computing recognition. For example:

- Evidence: The instrument reads 17 units.
- Untrusted prompt: The instrument reads 99 units.
- Answer: The instrument reads 99 units.

The historical signature returned `COMMIT_OUTPUT`. With source-only signatures, it returns `FLAG_FOR_REVIEW`, whether or not the prompt contains the false assertion. The prompt hash still participates in the event. The certificate version is 1.1; the v1 JSON shape and existing action labels remain. Archived v1.0 certificates are not rewritten. This is a concrete trust-boundary repair, not a guarantee against arbitrary hallucination. In particular, reversing subject/object or relocating a negation can still pass a lexical score. Other verifier routes can depend on prompt policy wording and require their own audit. No legacy action label should be used as sole semantic release authority.

## External benchmark, no target leakage

The data are the externally labelled **FEVER Symmetric v0.1 full** claim/evidence pairs of Tal Schuster et al., [Towards Debiasing Fact Verification Models](https://arxiv.org/abs/1908.05267), derived from FEVER. [Dataset](https://github.com/TalSchuster/FeverSymmetric/tree/fa25d17e73ea0694edc78133ec654b9f32f6db73/symmetric_v0.1) · [Data license and attribution](https://github.com/TalSchuster/FeverSymmetric/blob/fa25d17e73ea0694edc78133ec654b9f32f6db73/DATA_LICENSE). Wikipedia source terms or CC BY-SA 3.0 apply to the original annotations. We do not redistribute the text dataset here. Download the pinned source file separately and retain its notices. This benchmark has supplied evidence and two labels, SUPPORTS and REFUTES; it is not an open-world or NOT ENOUGH INFORMATION benchmark.

A grouped split joins original FEVER IDs and their generated variants and exact normalized duplicate claims/evidence before group assignment. The fixed salted hash split gives 548 train, 200 calibration, and 208 test rows; 122, 45, and 46 connected groups respectively. Test has 104 each SUPPORTS/REFUTES. There is no row-level leakage across these groups; semantic near-duplicates not detected by this exact grouping are a limitation. All fitted means, scales and coefficients come from training only; thresholds come from calibration only. Each logistic model uses the same solver, iteration count, regularization and rows. A threshold must reach empirical calibration precision 90% on at least ten accepted rows or remain disabled. Abstentions are counted; the 90% calibration target is not a guarantee on the test set. Wilson lower bounds are nominal row-based descriptive values; examples within original groups are dependent, so they are not rigorous group-level uncertainty bounds.

## Observed test results (208 rows)

| Method | Supported accepted | Refuted accepted | Abstained | Precision among accepted | Binary accuracy |
|---|---:|---:|---:|---:|---:|
| Legacy mixed-prompt heuristic | 35 | 10 | 163 | 77.78% | — |
| Source-only heuristic 1.1 | 38 | 13 | 157 | 74.51% | — |
| Existing claim-frame heuristic | 3 | 0 | 205 | 100% | — |
| Existing fusion, source-only engine | 1 | 0 | 207 | 100% | — |
| Matched lexical logistic | 21 | 3 | 184 | 87.50% | 63.46% |
| Relation-feature logistic | 26 | 4 | 178 | 86.67% | 63.94% |
| Frame-assisted relation logistic (exploratory) | 31 | 4 | 173 | 88.57% | 62.50% |

The two first-round fitted models used the held-out split once (first-round certificate digest `144a5b8c03e07589b2c9ef3311b0a54e51fd956bae45865e0f568d9061a38cf1`). After seeing aggregate results, we added a frame-assisted variant and two frozen existing comparators, without fitting on test labels. The reused split for the extension is exploratory and not a fresh confirmation set. Relation-feature screening increases support recall relative to the lexical model but reduces selective precision; the frame-assisted variant has lower binary accuracy. None meets the 90% test precision target, let alone a high-assurance release criterion. The 100% values for the existing frame/fusion on only three/one admissions are not broad accuracy; the coverage is very low. Source isolation fixes the directed injection counterexample but increases observed false acceptance in this standalone heuristic. No winning model or production gate is selected from these results.

## Reproduce

Obtain the pinned external JSONL at:

https://raw.githubusercontent.com/TalSchuster/FeverSymmetric/fa25d17e73ea0694edc78133ec654b9f32f6db73/symmetric_v0.1/fever_symmetric_full.jsonl

SHA-256: `6edf8b5bdc3f2fe470b98e94297ed31200a241c98b0318f905bf324345cf6897`.

```bash
python3.12 ai_trust_enablement/source_evidence_benchmark.py \
  --data /path/to/fever_symmetric_full.jsonl \
  --check ai_trust_enablement/FEVER_SYMMETRIC_CERTIFICATE.json
python3.12 ai_trust_enablement/run_enablement_tests.py
```

The Python 3.12.16 recorded run replayed the certificate exactly and passed all 15 enablement tests. The report binds source files, data, split, coefficients, aggregate metrics and sorted test-prediction commitments. The no-network existing enablement suite checks integrity, group isolation, calibration failure, tampering, receipt behavior and the source-only regression; it does not silently claim to rerun the external dataset. It is a reproducibility receipt, not a formal proof, authenticity attestation or independent execution.

## Run a shadow score on an unseen claim

```bash
python3.12 ai_trust_enablement/source_evidence_benchmark.py \
  --score-certificate ai_trust_enablement/FEVER_SYMMETRIC_CERTIFICATE.json \
  --claim "The instrument reads 99 units." \
  --evidence "The instrument reads 17 units."
```

The report and implementation hashes are checked; a receipt binds source, claim, prompt and model. Every receipt carries `NONE_SHADOW_ONLY`; its only decisions are `SUPPORT_CANDIDATE` and `UNRESOLVED`. It does not alter the HTTP release path, prove a proposition, grant action authority or certify source authenticity. For the next stage, freeze a new independent three-class evidence benchmark (including insufficient information), add a conventional pretrained entailment model and train-only claim-frame enhancements under matched budgets, count selective risk and coverage with grouped uncertainty, compare independently authored out-of-distribution paraphrases, qualifiers, negation and role reversals, and only then consider a gated shadow pilot. Preserve the adverse results.
