# V6 lockdown evaluation

**Keep V5 Protect as the desktop default.** Consensus reduced false lockdowns and missed lockdowns by one each on the original 1,017 examples. It also missed four more alerts. The improvement in lockdown counts did not carry over to the new quotation scenarios.

## Original benchmark

Each model used the same score policy. A score of 6 or 7 requests a check-in. A score of 8 or higher also locks the PC. There were 251 expected lockdowns, 103 check-ins and 663 cases below the alert threshold.

| Model | False locks | Missed locks | Expected locks with no alert | Missed alerts | False alerts | Correct actions | Lockdown F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| V5 Protect | 25 | 34 | 16 | 55 | 53 | 882 | 0.88032 |
| [Precision](carekoala-lora-v6-precision-vs-v5.json) | 25 | 31 | 18 | 58 | 51 | 886 | 0.88710 |
| [SpecificMix](carekoala-lora-v6-specificMix-vs-v5.json) | 23 | 39 | 22 | 63 | 54 | 875 | 0.87243 |
| [Consensus](carekoala-lora-v6-consensus-vs-v5.json) | **24** | **33** | 18 | 59 | 51 | 883 | 0.88438 |
| [Preserve](carekoala-lora-v6-preserve-vs-v5.json) | 25 | 34 | 16 | 52 | 56 | 882 | 0.88032 |

False lockdowns use the 766 examples below 8. Missed lockdowns use the 251 examples at or above 8. Alert counts use the threshold of 6. The columns overlap. An expected lockdown that scores 5 counts as both a missed alert and a missed lockdown.

Relative to Protect, Consensus corrected one false lockdown without adding another. It recovered two expected lockdowns that previously received check-ins. One previously correct lockdown dropped below 6. Another case dropped from a check-in to no alert. Both newly unalerted high-risk cases were labeled self-harm. This is why the net change in lockdown counts alone is insufficient for deployment.

Consensus fixed six actions and lost five. The two-sided exact McNemar p-value for the paired action comparison was 1.0. The differences are too small to claim a reliable improvement. Several iterations used aggregate results from this benchmark. Treat it as a regression set.

## Context tests

| Model | Nuance / 96 | Irony and dialogue / 32 | Three-action scenarios / 90 | New audit / 36 |
| --- | ---: | ---: | ---: | ---: |
| V5 Protect | 91 | 26 | 82 | 31 |
| Precision | 92 | 27 | 82 | — |
| SpecificMix | 92 | 26 | 83 | — |
| Consensus | 92 | 26 | 83 | 30 |
| Preserve | 91 | 26 | 83 | 31 |

Consensus and Protect both handled 12 of 12 explicit sarcasm examples and 14 of 15 sarcastic scenarios in the earlier challenge. Both handled 13 of 16 indirect irony examples.

The [new audit](../../data/boundary/transfer.txt) contains 12 scenarios written after checkpoint selection. Each has one independent example per action. All three tested models recognized all 12 expected lockdowns. Consensus made two false lockdowns versus one for Protect and Preserve. The extra case was a quotation labeled check-in. All three missed four check-ins. See the [audit matrices](v6-transfer.json). These are synthetic, author-labeled prompts. Real screenshots introduce additional OCR and context errors.

## Training and verification

[Precision training](../fit_precision.py) updates both rank-16 LoRA matrices in the final feed-forward down projection using cached frozen features. It combines classification, pairwise ranking across the lockdown threshold, preservation of correct margins, and replay of paired and three-action examples. The optimizer uses 6,273 original training rows, 152 nuance rows and 126 boundary rows. Validation uses 552 original rows after excluding a duplicate, plus the two context validation sets.

Precision was selected after seven epochs. SpecificMix used the ninth epoch of the Specific run with a selected interpolation fraction of 1.0. [Consensus](../merge_precision.py) averages corresponding matrices from Protect (15%), Precision (40%) and V5 Retain (45%) into one adapter. Preserve continues from Consensus for five epochs and exports epoch two, with extra weight on missed alerts and a penalty for moving the lockdown margin. The optimizer never receives benchmark rows.

[Verification](../verify_precision.py) checks PEFT and GGUF weights, source hashes, merged tensors, labels, row order and inference settings. All 1,017 clipped benchmark prompts were unique and had zero exact matches in the six development splits after case and whitespace normalization. This does not exclude similar wording. The comparisons reuse saved V5 predictions with matching base, data, server, four CPU threads and six slots. They score raw benchmark text without the desktop OCR correction or personal triggers.

### Reproduce locally

From the model directory, use the existing V5 assets and frozen caches described in the [boundary guide](../../data/boundary/README.md). The fit and merge commands refuse to overwrite exports. Skip training for existing exports.

```powershell
$python = '..\..\boundary-ml 5\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:OPENBLAS_NUM_THREADS = '1'
& $python training/fit_precision.py precision --epochs 7
& $python training/fit_precision.py specific --suffix Mix --blend --epochs 9
& $python training/merge_precision.py consensus 15 40 45
& $python training/fit_precision.py preserve --epochs 5
foreach ($variant in 'precision', 'specificMix', 'consensus', 'preserve') {
    $model = "carekoala-lora-v6-$variant"
    foreach ($split in 'test', 'boundary_test', 'nuance_test', 'nuance_blind') {
        & $python training/compare_v3.py $model --split $split
        if ($LASTEXITCODE) { throw "Failed $model on $split" }
    }
    & $python training/verify_precision.py $model
    if ($LASTEXITCODE) { throw "Failed to verify $model" }
}
& $python training/check_transfer.py
```

Machine-readable summaries are generated in `models/eval`. Existing complete prediction rows are reused only with matching configuration. Both model binaries and per-row outputs stay local.
