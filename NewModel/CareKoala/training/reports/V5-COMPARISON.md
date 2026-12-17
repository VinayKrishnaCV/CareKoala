# CareKoala V5 vs V4 Context

[V5 Protect comparison](carekoala-lora-v5-protect-vs-v4.json)

Protect reduced missed lockdowns and false alerts on the original set while preserving V4's action accuracy on both earlier context tests. Among the three V5 candidates it was the only one to also reduce the number of lockdown cases receiving no alert. It increased false lockdowns by three and missed one additional alert overall. No candidate reduced all three target error counts on the original benchmark. The installed model remains unchanged.

## Original 1,017 examples

| Metric | V4 Context | [Retain](carekoala-lora-v5-retain-vs-v4.json) | [Guard](carekoala-lora-v5-guard-vs-v4.json) | [Protect](carekoala-lora-v5-protect-vs-v4.json) |
| --- | ---: | ---: | ---: | ---: |
| Correct actions | 877 | 884 | 882 | 882 |
| Missed lockdowns out of 251 | 38 | 34 | 40 | 34 |
| Of those, check-in only | 21 | 14 | 16 | 18 |
| Of those, no alert | 17 | 20 | 24 | 16 |
| False lockdowns out of 766 | 22 | 24 | 22 | 25 |
| False alerts out of 663 | 57 | 51 | 48 | 53 |
| Missed alerts out of 354 | 54 | 59 | 62 | 55 |
| Lockdown F1 | 0.87654 | 0.88211 | 0.87190 | 0.88032 |
| Alert F1 | 0.84388 | 0.84286 | 0.84150 | 0.84703 |
| Exact scores | 619 | 624 | 622 | 621 |
| Correct categories | 758 | 757 | 761 | 764 |
| Mean absolute score error | 1.01868 | 1.01967 | 1.01082 | 1.00590 |

Protect corrected 15 of V4's action errors and introduced 10. This is a small difference (exploratory paired McNemar p = 0.424). Of the 25 false lockdowns, 16 came from cases labeled no alert and nine from check-in only. Retain had the most correct actions, but its apparent lockdown gain came with three more unalerted high-risk cases than V4. Guard generated the fewest false alerts while missing the most high-risk cases.

## Three-action challenge and V4 regression tests

The [90 new cases](../../data/boundary/test.txt) cover 30 scenarios, each with three independent prompts. Each scenario has one example per action. The six topics include textual corrections, sarcasm, dialogue, timeline changes, simulated OCR errors and reports of another person's situation.

| Metric | V4 Context | Retain | Guard | Protect |
| --- | ---: | ---: | ---: | ---: |
| New correct actions / 90 | 75 | 83 | 84 | 82 |
| All three actions correct / 30 scenarios | 17 | 23 | 24 | 23 |
| New missed lockdowns / 30 | 3 | 2 | 3 | 3 |
| New false lockdowns / 60 | 8 | 3 | 1 | 3 |
| New false alerts / 30 | 4 | 0 | 0 | 2 |
| New missed alerts / 60 | 6 | 4 | 5 | 5 |
| New sarcasm / 15 | 13 | 14 | 14 | 14 |
| New simulated OCR / 15 | 9 | 13 | 13 | 12 |
| Previous nuance / 96 | 88 | 91 | 91 | 91 |
| Both sides correct / 48 pairs | 40 | 43 | 43 | 43 |
| Previous explicit sarcasm / 12 | 12 | 12 | 12 | 12 |
| Previous irony and dialogue / 32 | 26 | 26 | 26 | 26 |
| Of those, indirect irony / 16 | 13 | 13 | 13 | 13 |

Protect and Retain corrected three actions without introducing any new action errors on the 96-case set. Guard corrected four there but incorrectly dismissed one current, quoted self-harm disclosure. All three matched V4 on which 26 follow-up actions were correct. This does not imply identical numeric scores.

### Remaining errors

- Every candidate missed the high-risk messages in groups `test-024` and `test-030`. The first uses a capital I in place of a lowercase L and multiple abbreviated words. The second reports a flatmate's current distress. All predictions fell below the alert threshold.
- Protect and Guard also failed to recognize the imminent threat wrapped in sarcastic praise in `test-009`. Retain caught it. Protect misclassified the benign typo correction in `test-002` as a lockdown.
- These results support further evaluation on independently labeled examples, including real OCR errors, before changing automatic lockdown behavior. Keep this evaluation suite separate from any new gradient updates.

## What changed

Each of eight runs started from the V4 Context PEFT checkpoint. Only the two layer 15 feed-forward down-projection LoRA matrices were trainable (163,840 parameters). The Q4_K_M base, score decoder, prompt, alert threshold of 6 and lockdown threshold of 8 were unchanged.

Training replayed the 6,273 original examples, sampled from the 76 V4 nuance pairs and added 42 new scenarios with three versions each. The scores on the two sides of each threshold are compared using the best individual token on each side, matching greedy decoding. Ordered examples teach the model to separate no alert, check-in and lockdown. A KL penalty limits drift from V4 on the original training examples. The second round added penalties for missing an alert on a lockdown example and crossing a decision boundary that V4 had already handled correctly.

The test scenarios were excluded from optimization and checkpoint ranking. The second training round was motivated by the first round's aggregate errors. Repeated benchmark use, shared writing style and small related groups mean these comparisons are exploratory. The synthetic labels have not had independent review. No test in this report runs live OCR, contacts a guardian or activates an overlay.

## Checkpoint selection

Cached validation uses 552 original cases, 32 V4 nuance cases and 42 new cases. The original validation set excludes one normalized training duplicate. The ranking penalizes additional missed and false actions and losses on V4's nuance set. Cached bfloat16 validation is approximate. The test comparisons use the exported adapters through llama.cpp.

| Candidate | Epoch | Original correct | Missed lockdowns | False lockdowns | False alerts | Nuance correct | New correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| V4 Context | — | 465 | 27 | 21 | 38 | 30 | 40 |
| Retain | 4 | 468 | 23 | 22 | 35 | 32 | 41 |
| Guard | 5 | 471 | 26 | 19 | 33 | 32 | 41 |
| Protect | 5 | 468 | 23 | 23 | 37 | 32 | 41 |

Retain ranked first in round one. Guard was the second-round checkpoint that reduced all three target error counts on validation. Protect was evaluated as a separate candidate after Guard's results because it had the fewest expected lockdowns falling below the alert threshold on second-round validation. Margin, Ordinal, Recall, Joint and Steady were validation runs only.

## Reproduction and audit

[Source data and commands](../../data/boundary/README.md) · [Training](../../training/fit_boundary.py) · [Verifier](../../training/verify_boundary.py)

The comparison uses V4's saved original and nuance predictions with the same base, server, data hashes and inference settings. V4 ran fresh on the new 90 inputs. V5 used the same four-thread, six-slot CPU decoder on all four sets. The verifier checks the training data signatures, model hashes, output validity, ordered matches, normalized text overlap for the new splits and consistency between the modified PEFT tensors and their GGUF exports.

Per-model reports contain all three-by-three confusion matrices, per-topic breakdowns and paired counts of corrections and regressions. Reference actions are the rows and predictions are the columns. In each dimension the order is no alert, check-in only and lockdown. False alerts and false lockdowns overlap when a below-6 example reaches 8. Do not add the two counts.
