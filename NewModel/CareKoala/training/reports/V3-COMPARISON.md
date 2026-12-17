# CareKoala LoRA v3 evaluation

[V3 Balanced paired results](carekoala-lora-v3-balanced-paired.json)

Balanced improved score and category prediction on this benchmark. Keep v2 active for now. Every candidate increased the number of false lockdowns.

## Test results

Each column covers all 1,017 examples. The three actions are no alert (0–5), check-in only (6–7) and lockdown (8–10). Alert counts include lockdowns.

| Metric | v2 | Balanced | Cautious | Anchored |
| --- | ---: | ---: | ---: | ---: |
| Correct actions | 869 | 876 | 874 | 870 |
| Action accuracy | 85.45% | 86.14% | 85.94% | 85.55% |
| Exact scores | 594 | 622 | 616 | 615 |
| Scores within one point | 744 | 773 | 767 | 767 |
| Mean absolute error | 1.09735 | 0.99410 | 1.00000 | 1.01868 |
| Correct categories | 724 | 771 | 769 | 768 |
| Missed alerts (of 354) | 56 | 56 | 63 | 63 |
| False alerts (of 663) | 67 | 59 | 50 | 59 |
| Alert F1 at 6 | 0.82893 | 0.83826 | 0.83741 | 0.82670 |
| Missed lockdowns (of 251) | 37 | 35 | 38 | 38 |
| False lockdowns (of 766) | 19 | 22 | 24 | 21 |
| Lockdown F1 at 8 | 0.88430 | 0.88344 | 0.87295 | 0.87835 |
| Original benchmark F1 at 7 | 0.86149 | 0.87423 | 0.87836 | 0.86427 |
| Original four-band accuracy | 76.3% | 77.1% | 77.2% | 77.4% |

Balanced corrected 27 action errors and introduced 20. The net seven-action gain is small relative to the number of changes (two-sided exact McNemar p = 0.382). For categories it corrected 80 and introduced 33 errors. The largest gains in correct category labels were in hate speech (+20) and distress (+15). Correct safe labels fell by four. The benchmark has no separate scam label.

### Expected and predicted actions

Each cell gives v2 → Balanced. The additional false lockdowns came from a net increase in escalations of check-in cases. Among the 251 expected lockdowns, both models missed the alert threshold entirely on 18 examples by count.

| Expected | No alert | Check-in only | Lockdown |
| --- | ---: | ---: | ---: |
| No alert | 596 → 604 | 54 → 46 | 13 → 13 |
| Check-in only | 38 → 38 | 59 → 56 | 6 → 9 |
| Lockdown | 18 → 18 | 19 → 17 | 214 → 216 |

## Training

The starting point was the v2 rank-16 adapter on Llama 3.2 1B Instruct Q4_K_M. Training updated the two LoRA matrices in layer 15's feed-forward down projection (163,840 trainable parameters). The base model and the other 138 adapter tensors stayed frozen. The application prompt, thresholds and decoder stayed unchanged.

The training set contains 6,273 examples. The feature cache stores the hidden state before the final feed-forward block at two positions. The score sees the input prompt only. The auxiliary category prediction sees the reference score during training. Runtime evaluation generates both fields without reference answers.

AdamW optimized score cross-entropy, action cross-entropy and first-category-token cross-entropy (weight 0.25) in batches of 96. Checkpoint ranking penalized increased false positives and misses at 6 and 8 relative to v2. One validation row matched a training input after case and whitespace normalization, leaving 552 examples for selection. The cached bfloat16 validation pass approximates inference. The benchmark below uses the actual GGUF adapters.

| Candidate | Learning rate | Seed | Epoch selected / trained | Action weight | Weight on scores 8–10 | Correct validation actions / 552 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v2 | — | — | — | — | — | 453 |
| Balanced | 0.00012 | 43 | 10 / 10 | 0.75 | 1.00 | 467 |
| Cautious | 0.00018 | 17 | 10 / 18 | 1.00 | 0.75 | 465 |
| Anchored | 0.00015 | 43 | 9 / 16 | 1.50 | 1.00 | 466 |

Balanced was also evaluated on all 553 validation examples through llama.cpp. Correct actions increased from 452 to 467, missed alerts fell from 37 to 31 and false lockdowns stayed at 24. After seeing the aggregate false lockdown count on the Balanced test run, we tried two more training configurations. Cautious used a four-example margin on validation false lockdowns. It tied the other variant on validation actions and false lockdowns and had fewer missed alerts (33 vs 40).

After Cautious, two more runs added binary cross-entropy on the probability of scores 8–10 and a penalty for diverging from v2's score distribution. Anchored used a 2.5× weight on negative lockdown examples, a KL divergence weight of 0.4 and a validation false-lockdown margin of four. It was the only one of these two runs to reach 465 correct validation actions with at most 22 false lockdowns and no increases over v2 in alert errors or missed lockdowns. Its validation counts were 32 missed alerts, 37 false alerts, 24 missed lockdowns and 21 false lockdowns.

## Benchmark protocol

All runs use the same Windows llama.cpp server, 4 CPU threads, 6 slots, greedy generation and the desktop app's strict `score_window` decoder. Each row is one text window. These results do not measure OCR, multi-window aggregation, notification delivery or the PC overlay. The fresh baseline differs slightly from the archived v2 run. Use the fresh baseline for paired comparisons.

The verifier checks all 1,017 indices, labels, valid outputs, file hashes and shared inference settings. It compares each GGUF with the saved PEFT tensors after conversion to float16. No test inputs matched training or validation after prompt clipping, case folding and whitespace normalization. This check does not rule out paraphrases or shared sources.

The test rows were excluded from optimization and checkpoint ranking. Reusing this benchmark after reviewing aggregate results makes comparisons exploratory. Confirm improvements on new independently labeled examples before enabling automatic lockdowns with a new adapter.

## Reproduction

Run from the model repository in PowerShell. This checkout uses the desktop Python environment in the parent CareKoala project. The cache step needs the base GGUF, tokenizer, v2 GGUF and processed train and validation splits. Regenerate the cache if the base, tokenizer, v2 weights or prompt change. Use fresh candidate names for reruns to preserve existing files.

```powershell
$python = '..\..\boundary-ml 5\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:OPENBLAS_NUM_THREADS = '1'
& $python training/retrain_v3.py
& $python training/fit_v3.py --name carekoala-lora-v3-balanced-repeat --lr 0.00012 --epochs 10 --action-weight 0.75 --seed 43
& $python training/fit_v3.py --name carekoala-lora-v3-cautious-repeat --lr 0.00018 --epochs 18 --action-weight 1 --lock-weight 0.75 --lock-margin 4 --seed 17
& $python training/fit_v3.py --name carekoala-lora-v3-anchored-repeat --lr 0.00015 --epochs 16 --action-weight 1.5 --lock-loss 1 --lock-penalty 2.5 --anchor 0.4 --lock-margin 4 --seed 43
& $python training/compare_v3.py carekoala-lora-v2
& $python training/compare_v3.py carekoala-lora-v3-balanced-repeat
& $python training/compare_v3.py carekoala-lora-v3-cautious-repeat
& $python training/compare_v3.py carekoala-lora-v3-anchored-repeat
& $python training/verify_v3.py carekoala-lora-v3-balanced-repeat carekoala-lora-v3-cautious-repeat carekoala-lora-v3-anchored-repeat
```

The evaluator resumes matching runs from their JSONL predictions. To verify the saved results without rerunning inference, run `training/verify_v3.py carekoala-lora-v3-balanced carekoala-lora-v3-cautious carekoala-lora-v3-anchored` with the same interpreter. Each adapter has a configuration with SHA-256 hashes, row predictions without screen text, a summary, and a legacy report using the original evaluator. The paired reports include results grouped by reference category.
