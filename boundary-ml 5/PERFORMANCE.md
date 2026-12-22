# CareKoala on lower-memory PCs

## What changed

A saved monitoring session can resume with the tray and no dashboard renderer. Opening CareKoala from the tray or launching it again creates the dashboard with current status. Once opened, closing the dashboard still hides it to preserve unsaved review text. A saved lockdown takes priority.

Real mode compares every pixel of each capture, the display geometry, order and trigger list before compressing screenshots. It encodes PNGs only when OCR is needed. A changed frame pays for both operations. The existing retry path for incomplete OCR and unavailable decisions remains in place. There is no sampling grid or change threshold that would deliberately ignore small edits.

The optional [Lite launcher](README.md#windows-lite-preview) uses a separate CPU worker. It checks the bundled ONNX model hashes and runs on the same local frame protocol. OCR exits before V5 Protect starts. The model, action thresholds and guardian flow are unchanged. This preview is for source builds. Shipping it in the installer requires updating the runtime staging, component notices, release inventories and offline package checks.

## Local measurements

One Windows development PC, 16 logical processors and about 23 GiB of RAM. These figures are development measurements. Repeat them on a 4–8 GiB PC under normal workload before setting minimum requirements. OS file cache, active applications and power settings affect the results.

| Measurement | Standard | Alternative |
| --- | ---: | ---: |
| Summed Electron working sets, synthetic tray test | 367 MiB with dashboard | 270 MiB before opening it |
| Fresh 1080p image comparison, median of 20 timed samples | 44.12 ms PNG then hash | 6.05 ms bitmap then hash |
| One synthetic 1080p image, cold worker | EasyOCR 17.21 s, 1,703 MiB | RapidOCR 3.12 s, 348 MiB |
| Four synthetic 1080p images in one process | EasyOCR 38.79 s, 1,960 MiB | RapidOCR 4.23 s, 513 MiB |
| Eight rendered dialogue screens in one process | EasyOCR 95.91 s, 1,999 MiB | RapidOCR 21.10 s, 514 MiB |

The dashboard measurement sums Electron process working sets, which can count shared pages more than once. It excludes Python. The comparison benchmark creates a fresh native image for every iteration to avoid reusing a cached PNG. Its timings exclude capture and downstream OCR. OCR figures sample each worker process tree's resident memory every 40 ms and include interpreter startup. The V5 worker on one EasyOCR output took 3.60 s and peaked at 1,430 MiB. The OCR and model peaks occur at different times.

### Recognition checks

Four images repeat the same 35 English words in Arial at 34, 20, 14 and 14 pixels on light and dark backgrounds. Counting matching words with multiplicity, EasyOCR recovered 124/140, Windows OCR 134/140 and RapidOCR 140/140. Windows OCR took 0.77 s and 103 MiB, including PowerShell. Microsoft [requires package identity](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr) for supported desktop use. The current NSIS distribution lacks that identity.

A separate check renders 96 nuance and 32 indirect irony/dialogue examples as 16 independent rows per screen, alternating light and dark backgrounds. Each row is reconstructed by position, then compared to its clean version. For changed inputs, the same V5 worker scores both versions. Identical normalized inputs are counted as unchanged. These are synthetic single-row checks, not whole conversations or actual captures.

| Reader | Exact text | Same word sequence, case folded | Action changed | Correct to incorrect | Incorrect to correct |
| --- | ---: | ---: | ---: | ---: | ---: |
| EasyOCR | 4/128 | 17/128 | 10 | 7 | 3 |
| RapidOCR | 119/128 | 128/128 | 0 | 0 | 0 |

EasyOCR introduced two missed and two false lockdowns on these rows. Matching the clean model's action does not establish that the action was correct. Emoji, punctuation, small type, complex columns, mixed languages, scaled displays and cropped replies require independent validation. The optional reader disables rotation classification for upright screen text.

## Model comparison

A local experiment froze [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) and trained a 192-unit hidden layer and a three-action classifier. Training used 6,273 original examples, 152 nuance examples and 126 boundary examples. The two smaller sets were repeated five times. Validation selected epoch 19 of 30. One duplicate of training text was removed from validation. No normalized exact training text appeared in the evaluation sets. The head and encoder weights total about 87 MiB on disk. Median warm single-item latency was 13.93 ms with two threads. This excludes import, model loading and OCR. The experiment produces neither the full risk score nor a category.

V5 counts come from [existing model evaluations](../NewModel/CareKoala/training/reports/V6-COMPARISON.md), checked against local split hashes and labels. The MiniLM counts are from a new run. Counts of alerts and lockdowns overlap. The original 1,017 examples have been used for repeated regression testing.

| Measure | V5 Protect | MiniLM head |
| --- | ---: | ---: |
| Correct actions / 1,017 | 882 | 847 |
| Missed lockdowns / 251 | 34 | 44 |
| Lockdown cases receiving no alert | 16 | 36 |
| False lockdowns / 766 | 25 | 28 |
| Missed alerts / 354 | 55 | 105 |
| False alerts / 663 | 53 | 48 |
| Nuance / 96 | 91 | 69 |
| Explicit sarcasm / 12 | 12 | 8 |
| Irony and dialogue / 32 | 26 | 24 |
| Indirect irony / 16 | 13 | 11 |
| Three-action boundary cases / 90 | 82 | 63 |
| Transfer scenarios / 36 | 31 | 27 |

Keep V5 Protect. Using the current MiniLM head to discard supposedly safe text could suppress urgent alerts. A smaller model must also preserve the category, evidence, score and threshold contracts.

## Next experiments

1. Compare [Ettin 68M](https://huggingface.co/jhu-clsp/ettin-encoder-68m) with a fully fine-tuned MiniLM. Learn the two ordered thresholds and category jointly. Compare against a compact decoder such as [LFM2.5-350M](https://huggingface.co/LiquidAI/LFM2.5-350M) trained for the existing structured output. Train separate weights for each architecture. Measure both full precision and CPU INT8 after conversion. General benchmarks do not establish sarcasm accuracy here.
2. Split by source, person and scenario before training. Include paired reversals involving sarcasm, quoted threats, fictional dialogue, help-seeking, past events, negation and current intent. Keep speaker cues and adjacent replies together. Augment only training data with local OCR transcription errors. Use a fresh, independently reviewed holdout. The [iSarcasm study](https://aclanthology.org/2020.acl-main.118/) distinguishes author intent from how a reader interprets a remark.
3. Require no increase in missed alerts, missed lockdowns, unalerted lockdowns or false lockdowns versus V5. Check paired changes and uncertainty on the existing splits and the fresh holdout. Run candidate predictions offline without controlling notifications or the overlay.
4. Before a UI rewrite, compare an on-demand WebView2 dashboard with a native Windows tray host. Test idle memory, wake latency, startup, screen capture, display scaling, keyboard navigation, pairing recovery and offline packaging. A browser host still consumes memory when open. Prioritize OCR and inference if worker peaks dominate.

## Reproduction

Run from `boundary-ml 5` with Python 3.12, the existing V5 model files, llama.cpp, offline EasyOCR weights, the Lite environment and the local processed training data. The benchmark scripts use Pillow and psutil in the development environment. Set `CAREKOALA_OCR_MODELS` to the directory containing the EasyOCR `model` subfolder. The comparison with Windows OCR needs an English language pack. Models and local datasets are excluded from Git.

```powershell
.\electron-app\node_modules\.bin\electron.cmd .\electron-app\test\tray-smoke.cjs
.\.venv\Scripts\python.exe -B scripts\benchmark_workers.py
.\.venv\Scripts\python.exe -B scripts\benchmark_workers.py --ocr-comparison
.\.venv\Scripts\python.exe -B scripts\benchmark_ocr_context.py ..\NewModel\CareKoala\data\processed --engine rapidocr
.\.venv\Scripts\python.exe -B scripts\benchmark_ocr_context.py ..\NewModel\CareKoala\data\processed --engine easyocr
.\.venv\Scripts\python.exe -B scripts\benchmark_lite.py ..\.local-review\ck-lite\minilm ..\NewModel\CareKoala\data\processed ..\.local-review\ck-lite\experiment
```

For the last command, the MiniLM folder needs config.json, tokenizer.json, tokenizer_config.json and model.safetensors from the pinned revision above. Only the experimental action head and aggregate metrics are written to the output directory.
