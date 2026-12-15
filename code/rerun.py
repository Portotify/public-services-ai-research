"""Runs the three methods again on the published requests and compares the rankings with the recorded ones.

  python code/rerun.py baselines                         TF-IDF and word overlap; needs scikit-learn, seconds on any computer
  python code/rerun.py model                             downloads the pinned model revision (about 2.5 GB; its own licence applies)
  python code/rerun.py model --model-dir <folder>        uses a copy you already have; its files must have the recorded SHA-256

The recorded files are never changed. The model needs a GPU with about 3 GB of free memory, or `--device cpu` (slow).
"""
import argparse
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code" / "as_run"))
DOMAINS = ("health", "municipal", "legal", "education", "social_security", "combined")


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def studies():
    for d in DOMAINS:
        catalog = load(f"data/{d}/catalog.json")["branches"]
        for split in ("calibration", "final"):
            yield f"{d} {split}", catalog, load(f"data/{d}/{split}.json")["cases"], load(f"results/raw/{d}_{split}.json")


def compare(title, new, recorded, tolerance):
    """new / recorded: {case id: ranking}. Returns (cases, cases with another first service, cases with another full order, largest score difference)."""
    first = order = 0
    largest = 0.0
    for i, ranking in new.items():
        old = recorded[i]
        first += ranking[0]["branch_name"] != old[0]["branch_name"]
        order += [r["branch_name"] for r in ranking] != [r["branch_name"] for r in old]
        was = {r["branch_name"]: r["score"] for r in old}
        largest = max([largest, *(abs(r["score"] - was[r["branch_name"]]) for r in ranking)])
    print(f"{title:38} cases {len(new):3} | another first service {first} | another full order {order} | largest score difference {largest:.6f}", flush=True)
    return first == 0 and largest <= tolerance


def baselines(_):
    from baselines import TfidfBaseline, lexical_rank
    ok = True
    for name, catalog, cases, raw in studies():
        tfidf = TfidfBaseline(catalog)
        ok &= compare(name + ", TF-IDF", {c["case_id"]: tfidf.rank(c["user_request_tr"]) for c in cases}, raw["rankings"]["tfidf"], 1e-6)
        ok &= compare(name + ", word overlap", {c["case_id"]: lexical_rank(c["user_request_tr"], catalog) for c in cases}, raw["rankings"]["lexical"], 0)
    return ok


def model(args):
    recorded = load("results/raw/combined_final.json")["model"]
    folder = args.model_dir
    if folder is None:
        from huggingface_hub import snapshot_download
        folder = pathlib.Path(snapshot_download(recorded["model_id"], revision=recorded["revision"]))
    for name, expected in recorded["observed_artifact_hashes"].items():  # before any code of the model runs
        h = hashlib.sha256()
        with open(folder / name, "rb") as f:
            while chunk := f.read(8 << 20):
                h.update(chunk)
        if h.hexdigest() != expected:
            raise SystemExit(f"{name} is not the recorded file")
    import torch
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(str(folder), device=args.device or ("cuda" if torch.cuda.is_available() else "cpu"), trust_remote_code=True, model_kwargs={"dtype": torch.bfloat16, "local_files_only": True})
    ok = True
    for name, catalog, cases, raw in studies():
        documents = m.encode_document([f"{b['branch_name']}: {b['service_description_tr']}" for b in catalog])
        scores = m.similarity(m.encode_query([c["user_request_tr"] for c in cases]), documents).cpu().tolist()
        new = {c["case_id"]: sorted(({"branch_name": b["branch_name"], "score": round(float(s), 6)} for b, s in zip(catalog, row)), key=lambda r: (-r["score"], r["branch_name"])) for c, row in zip(cases, scores)}
        ok &= compare(name, new, raw["rankings"]["bilge_embedding_1b"], args.tolerance)
    return ok


p = argparse.ArgumentParser()
p.add_argument("method", choices=["baselines", "model"])
p.add_argument("--model-dir", type=pathlib.Path)
p.add_argument("--device")
p.add_argument("--tolerance", type=float, default=0.02, help="allowed score difference for the model; another GPU or library version rounds differently")
a = p.parse_args()
good = {"baselines": baselines, "model": model}[a.method](a)
print("OK: same first service for every request, scores within tolerance." if good else "DIFFERENT: see the lines above.")
sys.exit(not good)
