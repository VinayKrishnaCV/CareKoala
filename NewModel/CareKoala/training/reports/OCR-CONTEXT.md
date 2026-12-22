# V5 Protect and OCR spelling corrections

This working-tree experiment changes text preprocessing only. The adapter, prompt and action thresholds are unchanged. It is separate from the v0.4.4 installer.

The test replaces lowercase `l` with capital `I` after the first character of lowercase English words. The correction restores a limited set of words, including surrounding context such as “should” and “people”. It leaves the text in the review editor untouched.

## Results on 90 separate examples

The check uses 30 examples from each action in the original 1,017-row benchmark. It excludes the 90 rows used to develop the correction. The remaining eligible examples contain ASCII text that fits in one model window and changes under the simulated error. A seeded sample includes rows even when the correction leaves them unchanged.

| Input | Correct actions | Missed alerts | False alerts | Missed lockdowns | False lockdowns |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original text | 74 | 13 | 0 | 2 | 2 |
| Simulated OCR error | 68 | 16 | 2 | 4 | 3 |
| After correction | 70 | 14 | 2 | 3 | 3 |

The correction fixed five decisions and introduced three errors. The net gain of two cases is small. These rows come from a previously evaluated model benchmark and the distortion is synthetic. This check cannot establish accuracy on new screenshots. Alert errors at threshold 6 can overlap with lockdown errors at threshold 8.

## Reproduce

From the repository root with the PC environment and V5 Protect installed, run the following command in PowerShell.

```powershell
& '.\boundary-ml 5\.venv\Scripts\python.exe' -B '.\NewModel\CareKoala\training\check_ocr_context.py'
```

The [script](../check_ocr_context.py) runs one local model worker. It writes aggregate counts, row indices and scores to standard output. It does not capture the display, contact a guardian or activate the overlay.
