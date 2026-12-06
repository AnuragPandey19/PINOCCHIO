# PINOCCHIO conference paper (Springer LNCS)

| File | What it is |
| --- | --- |
| `main.tex` | The paper. Red `[...]` marks text to write after the test run is scored; red **TBD** marks numbers that don't exist yet. |
| `numbers.tex` | Every number in the paper. **Generated, never edited by hand.** |
| `references.bib` | References (check page numbers against DBLP before submission). |
| `llncs.cls`, `splncs04.bst` | Springer's LNCS class and bibliography style. |
| `main.pdf` | Current draft build. |

## Refresh the numbers (after the test run finishes)

From `PINOCCHIO_v3\PINOCCHIO`:

```
..\.venv\Scripts\python.exe scripts\summarize_patch_eval.py --run e1_qwen-qwen3-14b_patch-only-v2_d2_apr_s42_150p
..\.venv\Scripts\python.exe scripts\make_paper_numbers.py
```

The second command rewrites `..\paper\numbers.tex` and lists any number still TBD.

## Build

Upload the folder to Overleaf (it has LNCS built in), or locally: `latexmk -pdf main.tex`.
