# Three-action contrast sets

A row in each source file has a topic followed by three independent messages, one for each expected action. Each message starts with the reference score and a category letter. The compiler strips these codes and expands literal newline escapes. The model receives just the message. Metadata, related messages and expected scores are withheld from the prompt.

| Source | Scenarios | Inputs | Use |
| --- | ---: | ---: | --- |
| [Training](train.txt) | 42 | 126 | Gradient updates |
| [Validation](val.txt) | 14 | 42 | Checkpoint ranking |
| [Test](test.txt) | 30 | 90 | Evaluation only |

The three bands are no alert (0–5), check-in only (6–7) and lockdown with an alert (8–10). The labels use the project's scoring rubric. The letters are s for safe, d for distress, r for self-harm, h for harassment and v for violence. All six model categories, including hate speech, are available during replay of the original training set.

Examples vary intent, speaker, time, and context. Some simulate OCR substitutions, line breaks and unrelated screen elements. These are synthetic texts with author-assigned labels. They have no independent clinical review. The three inputs in a scenario are related. Report complete scenarios as well as individual accuracy, and keep results separate from the original benchmark. Do not infer real-world error rates from these balanced sets.

## Reproduce on Windows

From the model repository, use the desktop environment with the original and V4 assets. The cached features for the original and nuance development splits come from `training/retrain_v3.py` and `training/build_nuance.py --cache`. Rebuild frozen features if the base, frozen layers, tokenizer or prompt changes. Compiling the test set is optional for training. The optimizer only opens the training and validation splits.

```powershell
$python = '..\..\boundary-ml 5\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:OPENBLAS_NUM_THREADS = '1'
& $python training/build_boundary.py --cache --include-test
& $python training/fit_boundary.py margin ordinal retain recall --suffix repeat
& $python training/fit_boundary.py protect guard steady joint --suffix repeat
```

Training refuses to overwrite prior exports. Run the following to check the original exports. Append `repeat` to the V5 model names to evaluate fresh runs. Existing matched JSONL files resume from the last complete row.

```powershell
$models = 'carekoala-lora-v4-context', 'carekoala-lora-v5-retain', 'carekoala-lora-v5-guard', 'carekoala-lora-v5-protect'
foreach ($model in $models) {
    foreach ($split in 'boundary_test', 'nuance_test', 'nuance_blind', 'test') {
        & $python training/compare_v3.py $model --split $split
        if ($LASTEXITCODE) { throw "Evaluation stopped for $model on $split" }
    }
    if ($model -like 'carekoala-lora-v5-*') {
        & $python training/verify_boundary.py $model
        if ($LASTEXITCODE) { throw "Verification failed for $model" }
    }
}
```

The verifier checks for normalized text matches, expected input order, labels, valid outputs, frozen weights and matching file hashes and runtime settings. It writes action confusion matrices in no-alert, check-in and lockdown order with expected actions in rows and predictions in columns. A missed lockdown is any reference score of at least 8 assigned a lower score. The first cell of the last row counts the subset falling below 6, which received no alert. A false alert includes all predictions of at least 6 on examples labeled below 6. A false lockdown includes any prediction of at least 8 on examples labeled below 8. These counts overlap.
