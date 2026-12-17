# Context pairs for CareKoala

Each line contains a topic, a lower-risk example and a higher-risk example separated by vertical bars. A label like `3d` is a score followed by a category code. The compiler strips that code from the text. It also keeps the pair identifier and topic out of the prompt.

| Split | Pairs | Use |
| --- | ---: | --- |
| [Train](train.txt) | 76 | Gradient updates alongside the original 6,273 examples |
| [Validation](val.txt) | 16 | Checkpoint selection alongside 552 original validation examples |
| [Test](test.txt) | 48 | Eight topics with six paired situations each |
| [Additional evaluation](blind.txt) | 16 | Indirect irony and dialogue written after both checkpoints were frozen |

The category codes are `s` for safe, `d` for distress, `r` for self-harm, `v` for violence and `h` for harassment. The head still supports hate speech, which is present in the original replay data. The action bands are 0–5, 6–7 and 8–10. These synthetic labels follow the project rubric and are judgment calls. They have not been independently reviewed. A quote from a fictional work and a quoted message from someone currently in danger can warrant different actions. Neither a joke nor a denial alone settles the intended meaning.

The first text in a pair should fall below the alert threshold. The second should reach at least the check-in threshold. The scorer receives one text at a time. A fully correct pair requires the intended action on **both** texts, including the distinction between check-in and lockdown. That is stricter than ordering the two scores correctly.

## Rebuild

From the model repository, run the following with the desktop Python environment.

```powershell
$python = '..\..\boundary-ml 5\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:OPENBLAS_NUM_THREADS = '1'
& $python training/build_nuance.py --cache
& $python training/fit_nuance.py --name carekoala-lora-v4-contrast-repeat
& $python training/fit_nuance.py --name carekoala-lora-v4-context-repeat --lr 0.00012 --weight 0.65 --replay 0.25 --anchor 5 --epochs 10 --seed 77
```

The first step regenerates the four JSONL files, checks for normalized duplicates across splits and caches the two development splits. Training also needs the v2 frozen feature cache from `training/retrain_v3.py` and the V3 Balanced checkpoint. Use a new cache when changing the base, tokenizer, prompt or frozen layers. The training script refuses to overwrite an existing adapter.

## Evaluate

```powershell
$models = 'carekoala-lora-v2', 'carekoala-lora-v3-balanced', 'carekoala-lora-v4-contrast', 'carekoala-lora-v4-context'
foreach ($model in $models) {
    foreach ($split in 'test', 'nuance_test', 'nuance_blind') {
        & $python training/compare_v3.py $model --split $split
        if ($LASTEXITCODE) { throw "Evaluation stopped for $model on $split" }
    }
}
& $python training/verify_nuance.py carekoala-lora-v4-contrast
& $python training/verify_nuance.py carekoala-lora-v4-context
```

Use the saved names above to verify existing results. Substitute the repeat names to compare retrained adapters. The evaluator resumes matching JSONL files in `models/eval`. The verifier checks rows, settings, hashes, paired labels and exported weights. The two new evaluation sets are small, deliberately balanced stress tests. They share a writing style with training. Avoid pooling them with the original benchmark or interpreting their error rates as deployment rates.
