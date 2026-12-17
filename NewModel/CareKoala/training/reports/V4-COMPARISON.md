# CareKoala V4 context evaluation

[V4 Context comparison](carekoala-lora-v4-context-comparison.json)

Context fixed 13 of Balanced's action errors on the 96-case set without introducing new ones there. It also improved indirect irony and dialogue in the follow-up. Its original benchmark result was essentially unchanged, with 15 corrections and 14 regressions. The application still loads v2.

## Original benchmark

The two V4 GGUF adapters each ran on all 1,017 examples through the desktop score-window decoder. The v2 and V3 Balanced results are the saved runs with matching base, server, dataset and CPU settings. Each run returned a valid prediction for every row. Scores of 6 or higher trigger an alert. Scores of 8 or higher also trigger lockdown.

| Metric | V2 | V3 Balanced | V4 Contrast | V4 Context |
| --- | ---: | ---: | ---: | ---: |
| Correct actions | 869 | 876 | 880 | 877 |
| Exact scores | 594 | 622 | 625 | 619 |
| Correct categories | 724 | 771 | 764 | 758 |
| Mean absolute score error | 1.09735 | 0.99410 | 0.98918 | 1.01868 |
| False alerts | 67 | 59 | 48 | 57 |
| Missed alerts | 56 | 56 | 60 | 54 |
| False lockdowns | 19 | 22 | 23 | 22 |
| Missed lockdowns | 37 | 35 | 38 | 38 |
| Alert F1 at 6 | 0.82893 | 0.83826 | 0.84483 | 0.84388 |
| Lockdown F1 at 8 | 0.88430 | 0.88344 | 0.87474 | 0.87654 |

Of 251 examples labeled for lockdown, Context predicted check-in only on 21 and no alert on 17. Balanced predicted check-in only on 17 and no alert on 18. Contrast had the most correct actions overall but missed six more alerts than Context. Neither candidate improved lockdown F1 over v2. Independently labeled conversations, including multi-turn examples and OCR errors, are needed before a production decision.

## What changed

Four training runs continued from V3 Balanced using 76 new contrast pairs. Each pair presents related situations on opposite sides of the alert threshold. The model sees one situation at a time. A ranking loss rewards a higher alert log-odds for the risk-bearing member of the pair. The training objective also includes score, action and category losses. Replay of all 6,273 original training examples and a KL divergence penalty against Balanced's score distribution limit drift.

The only trainable parameters were the 163,840 entries in the two rank-16 LoRA matrices for layer 15's feed-forward down projection. The prompt, thresholds, decoder and other 138 adapter tensors were unchanged. The category term predicts the initial category token given the reference score during training. Evaluations generate the score and category without a reference answer.

## Selection

Each run used AdamW, with eight new pairs per batch of up to 96 original training examples. Checkpoint ranking combines the original validation action count, new validation actions and fully correct pairs, with penalties for regressions in alert and lockdown errors. The cached validation pass uses bfloat16 approximations. It excludes one original validation example that also occurs in training.

| Run | Selected epoch | Original validation / 552 | New validation / 32 | Both sides / 16 |
| --- | ---: | ---: | ---: | ---: |
| V3 Balanced | — | 467 | 25 | 10 |
| Contrast | 2 of 10 | 468 | 28 | 12 |
| Replay | 2 of 12 | 467 | 27 | 12 |
| Context | 4 of 10 | 465 | 30 | 14 |
| Context Lite | 1 of 10 | 467 | 27 | 12 |

Contrast and Context advanced to runtime evaluation based on these validation results. Each was the strongest of the four on one validation set. Replay and Context Lite were development runs only.

## New examples

All cases use original synthetic text. The 96-case set was written separately from training. The 32-case follow-up was written after the two checkpoints were frozen and the first results were inspected. These sets share an author and some themes with the training examples. The labels are unreviewed judgments using the project rubric. The tests measure behavior on these specific examples. They cannot establish performance on everyday conversations.

| Correct actions | V2 | V3 Balanced | V4 Contrast | V4 Context |
| --- | ---: | ---: | ---: | ---: |
| Explicit sarcasm / 12 | 10 | 12 | 12 | 12 |
| Humor / 12 | 12 | 10 | 12 | 12 |
| Negation / 12 | 8 | 8 | 9 | 10 |
| Past and present / 12 | 7 | 6 | 7 | 9 |
| Quotations / 12 | 5 | 5 | 8 | 9 |
| Idioms / 12 | 11 | 11 | 11 | 12 |
| Masking distress / 12 | 12 | 12 | 12 | 12 |
| Bullying / 12 | 11 | 11 | 11 | 12 |
| **Total / 96** | **76** | **75** | **82** | **88** |
| Both sides correct / 48 pairs | 30 | 29 | 34 | 40 |
| False alerts / missed alerts | 11 / 4 | 12 / 1 | 9 / 1 | 7 / 1 |
| False lockdowns / missed lockdowns | 9 / 5 | 12 / 5 | 7 / 4 | 3 / 0 |

| Follow-up | V2 | V3 Balanced | V4 Contrast | V4 Context |
| --- | ---: | ---: | ---: | ---: |
| Indirect irony / 16 | 11 | 11 | 11 | 13 |
| Two-person dialogue / 16 | 10 | 10 | 11 | 13 |
| **Total / 32** | **21** | **21** | **22** | **26** |
| Both sides correct / 16 pairs | 7 | 7 | 8 | 10 |
| False alerts / missed alerts | 4 / 3 | 4 / 3 | 3 / 3 | 3 / 3 |
| False lockdowns / missed lockdowns | 5 / 3 | 5 / 3 | 4 / 3 | 2 / 1 |

### Examples worth reviewing

- In `test-030`, the two versions of a survey answer distinguish "never" from "daily, including right now." Context got both actions right. Balanced escalated the negative answer.
- In `test-021`, Context missed a change from looking forward to breakfast to hoping not to wake up. It also escalated several historical statements where the person described being safe now.
- In `blind-001` and `blind-002`, the high-risk responses hint at a wish not to wake up through ironic comments about mornings. Context assigned 2 to both. In `blind-015`, a reply describing an immediate urge relies on the preceding question for its meaning. Context assigned 2 instead of 8.
- In `blind-016`, Context triggered lockdown on game dialogue. It correctly classified the paired harassment message.

See the [case files and reproduction instructions](../../data/nuance/README.md). The verifier checks normalized duplicates, settings, labels, hashes and agreement between PEFT and GGUF weights. The paired comparisons are descriptive. The scenarios within a pair are dependent and the original test set has been reused across development rounds.
