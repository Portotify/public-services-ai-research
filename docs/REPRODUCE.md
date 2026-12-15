# Installation, reproduction and verification

English | [Türkçe](REPRODUCE.tr.md)

Tested with Python 3.12.10 on Windows 11. Python 3.11 or newer is needed. Clone with Git as usual; `.gitattributes` keeps every byte, so the hashes stay valid.

| Step | Command | Needs |
|---|---|---|
| 1. Are the files complete and unchanged? | `python code/check_files.py` | Python |
| 2. Are the numbers right? | `python code/verify_results.py` | Python |
| 3. Is the signed evidence valid? | `python demonstration/verify_evidence.py` | `requirements.txt` |
| 4. Do the two simple methods give the same rankings? | `python code/rerun.py baselines` | `requirements.txt` |
| 5. Does the model give the same rankings? | `python code/rerun.py model` | `requirements-model.txt`, about 2.5 GB download, GPU recommended |
| 6. Draw the figures and the report again | `python code/make_figures.py`, `python code/make_report.py` | `requirements.txt`, Google Chrome |

```
python -m venv .venv
.venv/Scripts/activate            # Linux, macOS: source .venv/bin/activate
pip install -r requirements.txt
```

**Step 2** recalculates every number from the raw rankings, compares it with the number stored by the original run, and selects the thresholds again from the calibration results by the published rule. It prints four known rounding differences; see [CORRECTIONS.md](../CORRECTIONS.md).

**Step 5** downloads the model from Hugging Face (`BILGEM-AI/Bilge-embedding-1B`, fixed revision). The licence of the model applies to you; you may have to accept it there. The script checks the SHA-256 of the files before it runs the code that comes with the model. If you already have the model, pass `--model-dir`.

Before publication, steps 1 to 6 were run on the computer of the original runs (NVIDIA GeForce RTX 5070, torch 2.11.0+cu128). On all 550 calibration and final cases, the rankings and scores of the three methods were identical to the record. On other hardware small differences in the scores are normal; the default tolerance is 0.02.

**Step 6** gives the same figures byte for byte on the same computer. A new PDF has the same content but another hash, because it stores its creation time; step 1 then reports the two reports as changed.

`code/as_run/` is the code of the original runs. It is here to be read: it expects the original folder layout and refuses to run with the published copies of the freeze records, because their hashes changed (see [PROVENANCE.md](../PROVENANCE.md)).
