# Lovely Cocktail Party · startup experiment

Local study against [preview de4f4d8](https://github.com/fire17/lovely-cocktail-party/tree/de4f4d8c371546feceaa0737791e9d118d3c0491). The published build is unchanged. The study isolates the desktop transport and the arrangement of ONNX inputs at installation. All voice decisions still run through the same compiled Love core and the same weights.

| Startup path | Median idle worker RSS | Launch to gallery | Begin to prepared | Launch to prepared |
| --- | ---: | ---: | ---: | ---: |
| Paired original for cold start | 57.50 MiB | 102 ms | 550 ms | 649 ms |
| Delay runtime imports | 16.98 MiB | 30 ms | 670 ms | 699 ms |
| Paired original for three prepared graphs | 57.78 MiB | 98 ms | 547 ms | 645 ms |
| Prepare three graphs | 17.09 MiB | 31 ms | 490 ms | 520 ms |
| Paired original for ReDimNet | 57.66 MiB | 99 ms | 554 ms | 654 ms |
| Prepare ReDimNet only | 17.50 MiB | 31 ms | 479 ms | 509 ms |

The worker reads only the saved display names and sample counts before the first request. Start loads the full gallery and models before any audio is accepted. Preparation serializes the inference runtime's existing graph optimizations locally, using the same CPU provider and version. No change to speaker thresholds, audio or the live Love model.

The table uses six independent starts per variant, including empty and temporary two-profile galleries. Four of those starts proceeded through model preparation. Order alternated. The test compared the complete ready payload and two queued list replies, and checked worker exit. The numbers exclude the native window, device authorization and time to first confident identification.

## Active recognition

| Unpaced 40 s ICSI Bns001 | Regular p95 | Overlap clip p95 | CPU mean / peak | Peak summed RSS |
| --- | ---: | ---: | ---: | ---: |
| Published preview | 161.28 ms | 166.40 ms | 239.0 / 277.9% | 447.25 MiB |
| Three prepared graphs | 162.58 ms | 168.81 ms | 239.7 / 287.2% | 469.73 MiB |
| ReDimNet prepared | 161.31 ms | 169.10 ms | 240.2 / 282.4% | 463.73 MiB |

Each replay processed 640,000 samples. All 160 displayed name sets and counts were identical across runs. Both names were correct for only 8 of 22 actual two-speaker windows. No processing step exceeded 250 ms in these unpaced trials. Earlier paced tests did have late responses. These trials don't establish reliable live microphone performance. No physical microphone was opened. This candidate saves memory before the first session only. It has not demonstrated lower active memory or improved recognition. The increase in peak RSS is why it remains separate.

An independent shared-allocator experiment increased a short trial's aggregate peak from 434 to 654 MiB. It was rejected. [Raw startup samples and aggregate measurements](results.json) contain no profile names or audio.

## Reproduce startup headlessly

Use an installed, unmodified preview with Python 3.12 on Apple silicon. Run `zsh run.zsh "/path/to/Lovely Cocktail Party" red` from this folder. Substitute `prepared` or `cold` for the alternative trials. The script stages public models in a new temporary directory, applies the patch only there and reports its output path. The startup comparison uses a temporary synthetic database. The original files, recordings and gallery stay untouched. Rebuild the temporary optimized graphs locally on every runtime or platform change.

For the optional meeting comparison, run the installed preview's `resource_check.py` separately from the preview and from the temporary candidate with the same ICSI-Bns001 directory, cached public gallery, separate JSON output paths and `--clips fixed overlap`. Use the supplied supervisor one run at a time. The labels are from the meeting corpus, never from the user's recordings.
