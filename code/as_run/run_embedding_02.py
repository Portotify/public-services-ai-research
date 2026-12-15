"""Canonical runner for Phase Embedding-02 (Calibration & Evaluation modes).

Design guarantees:
- Strict separation between calibration and evaluation authorization.
- Verifies freeze/calibration manifest SHA-256 hashes (fail-closed) before model load.
- Verifies pinned model revision, weight, custom code, config, and tokenizer SHA-256 before load.
- Evaluation mode rejects CLI threshold overrides and requires an OWNER_APPROVED,
  hash-bound calibration configuration + matching calibration evidence SHA-256.
- Evaluates Lexical, TF-IDF, and Bilge-embedding-1B on the exact same catalog and cases.
- Never passes expected outcomes as retrieval input.
- Uses torch.cuda.synchronize() around single-query and batch GPU timing.
- Writes each run to a non-colliding run_id file with exclusive creation (never overwrites).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import pathlib
import time
import uuid
from typing import Any, Callable, Mapping, Sequence

from baselines import TfidfBaseline, lexical_rank
from calibration import select_calibration_thresholds
from scorer import score_ranking_predictions

PINNED_MODEL_ID = "BILGEM-AI/Bilge-embedding-1B"
PINNED_REVISION = "fe3d333f21dca7dc28d62bffc9d9a8660f2efd16"
PINNED_MODEL_FILE_SHA256: dict[str, str] = {
    "model.safetensors": "897be5643445420ac10cf152b6c812a54519e738225b186cfc45bba8881df27f",
    "modeling_llama_bidirect.py": "483ac5fc0d47cb4dc453757f52f9d90fb945d217547b2b1b1f52b9d94a141220",
    "config.json": "69b86a7dfbe49d439f60830aedb278ad79ea72b6ac55cbc2e946150b01d60e72",
    "tokenizer.json": "14c464852f93d493f7a0814a28c62f3fecedfcc987ee2e6a3714266fb72cff88",
    "tokenizer_config.json": "0a89d3694375e95e7b00821f66da927df3f91db35403fcad95942b02b4fd2eba",
    "modules.json": "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
}
REQUIRED_METHODS = ("lexical", "tfidf", "bilge_embedding_1b")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(root: pathlib.Path, manifest_path: pathlib.Path, *, require_approved: bool = True) -> dict[str, Any]:
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if require_approved and manifest.get("status") != "OWNER_APPROVED":
        raise RuntimeError(f"Manifest status must be OWNER_APPROVED, got {manifest.get('status')!r}.")
    for art in manifest.get("artifacts", []):
        p = root / art["path"]
        if not p.exists():
            raise FileNotFoundError(f"Missing frozen artifact: {p}")
        actual = sha256_file(p)
        if actual != art["sha256"]:
            raise RuntimeError(f"Manifest hash mismatch for {art['path']}: {actual} != {art['sha256']}")
    return manifest


def verify_model_artifacts(
    model_dir: pathlib.Path,
    *,
    expected_revision: str = PINNED_REVISION,
    manifest_model: Mapping[str, Any] | None = None,
    expected_file_hashes: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Fail-closed verification of pinned revision and local weight/code/config/tokenizer SHA-256."""
    if manifest_model is not None:
        if manifest_model.get("model_id") != PINNED_MODEL_ID or manifest_model.get("revision") != expected_revision:
            raise RuntimeError("Manifest model_id or revision does not match pinned model.")

    expected = dict(expected_file_hashes or PINNED_MODEL_FILE_SHA256)
    if manifest_model is not None:
        if manifest_model.get("model_safetensors_sha256") and manifest_model["model_safetensors_sha256"] != expected["model.safetensors"]:
            raise RuntimeError("Manifest model_safetensors_sha256 mismatch against pinned expectation.")
        if manifest_model.get("custom_code_sha256") and manifest_model["custom_code_sha256"] != expected["modeling_llama_bidirect.py"]:
            raise RuntimeError("Manifest custom_code_sha256 mismatch against pinned expectation.")

    observed: dict[str, str] = {}
    for fname, exp_sha in expected.items():
        p = model_dir / fname
        if not p.exists():
            raise FileNotFoundError(f"Missing model artifact: {p}")
        actual = sha256_file(p)
        if actual != exp_sha:
            raise RuntimeError(f"Model artifact hash mismatch for {fname}: {actual} != {exp_sha}")
        observed[fname] = actual
    return observed


def load_and_verify_calibration_config(root: pathlib.Path, cal_cfg_path: pathlib.Path) -> dict[str, Any]:
    """Load OWNER_APPROVED calibration config and verify bound calibration evidence SHA-256."""
    if not cal_cfg_path.exists():
        raise FileNotFoundError(f"Missing calibration configuration: {cal_cfg_path}")
    cfg = json.loads(cal_cfg_path.read_text(encoding="utf-8"))
    if cfg.get("status") != "OWNER_APPROVED":
        raise RuntimeError(f"Calibration configuration must be OWNER_APPROVED, got {cfg.get('status')!r}.")

    ev_rel = cfg.get("calibration_evidence_path")
    ev_sha = cfg.get("calibration_evidence_sha256")
    if not isinstance(ev_rel, str) or not ev_rel or not isinstance(ev_sha, str) or not ev_sha:
        raise RuntimeError("Calibration configuration missing calibration_evidence_path or calibration_evidence_sha256.")
    ev_path = root / ev_rel
    if not ev_path.exists():
        raise FileNotFoundError(f"Missing calibration evidence file: {ev_path}")
    actual_ev_sha = sha256_file(ev_path)
    if actual_ev_sha != ev_sha:
        raise RuntimeError(f"Calibration evidence hash mismatch: {actual_ev_sha} != {ev_sha}")

    thresholds = cfg.get("thresholds_by_method")
    if not isinstance(thresholds, Mapping):
        raise RuntimeError("Calibration configuration missing thresholds_by_method.")
    for m in REQUIRED_METHODS:
        entry = thresholds.get(m)
        if not isinstance(entry, Mapping):
            raise RuntimeError(f"Calibration configuration missing thresholds for method {m!r}.")
        for k in ("score_threshold", "margin_threshold"):
            v = entry.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
                raise RuntimeError(f"Invalid threshold {m}.{k}: {v!r}")
    return cfg


def evaluate_all_methods(
    catalog: Sequence[Mapping[str, str]],
    cases: Sequence[Mapping[str, Any]],
    *,
    embed_ranker_fn: Callable[[Sequence[str]], dict[str, Any]],
    thresholds_by_method: Mapping[str, Mapping[str, float]] | None = None,
) -> dict[str, Any]:
    """Run Lexical, TF-IDF, and Embedding rankers using ONLY user_request_tr as input."""
    queries = [c["user_request_tr"] for c in cases]
    case_ids = [c["case_id"] for c in cases]

    lex_preds = {cid: lexical_rank(q, catalog) for cid, q in zip(case_ids, queries)}
    tfidf = TfidfBaseline(catalog)
    tfidf_preds = {cid: tfidf.rank(q) for cid, q in zip(case_ids, queries)}

    embed_out = embed_ranker_fn(queries)
    embed_preds = {cid: embed_out["rankings"][i] for i, cid in enumerate(case_ids)}

    rankings = {
        "lexical": lex_preds,
        "tfidf": tfidf_preds,
        "bilge_embedding_1b": embed_preds,
    }
    scores = {}
    for m in REQUIRED_METHODS:
        t = (thresholds_by_method or {}).get(m, {})
        scores[m] = score_ranking_predictions(
            cases,
            rankings[m],
            abstention_score_threshold=t.get("score_threshold"),
            abstention_margin_threshold=t.get("margin_threshold"),
        )

    return {
        "rankings": rankings,
        "scores": scores,
        "embedding_runtime_telemetry": embed_out.get("telemetry", {}),
    }


def build_offline_bilge_ranker(
    model_dir: pathlib.Path,
    catalog: Sequence[Mapping[str, str]],
    *,
    manifest_model: Mapping[str, Any] | None = None,
) -> tuple[Callable[[Sequence[str]], dict[str, Any]], dict[str, str]]:
    import torch
    from sentence_transformers import SentenceTransformer

    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_TOKEN"] = ""

    observed_hashes = verify_model_artifacts(model_dir, manifest_model=manifest_model)

    t_load = time.perf_counter()
    model = SentenceTransformer(
        str(model_dir),
        device="cuda",
        trust_remote_code=True,
        model_kwargs={"dtype": torch.bfloat16, "local_files_only": True},
    )
    torch.cuda.synchronize()
    load_s = round(time.perf_counter() - t_load, 4)

    doc_texts = [f"{b['branch_name']}: {b['service_description_tr']}" for b in catalog]
    doc_emb = model.encode_document(doc_texts)
    torch.cuda.synchronize()

    def _rank(queries: Sequence[str]) -> dict[str, Any]:
        torch.cuda.synchronize()
        t_single = time.perf_counter()
        _ = model.encode_query([queries[0]])
        torch.cuda.synchronize()
        single_ms = round((time.perf_counter() - t_single) * 1000.0, 3)

        torch.cuda.synchronize()
        t_batch = time.perf_counter()
        q_emb = model.encode_query(list(queries))
        torch.cuda.synchronize()
        batch_ms = round((time.perf_counter() - t_batch) * 1000.0, 3)

        sims = model.similarity(q_emb, doc_emb).cpu().tolist()
        rankings = []
        for row in sims:
            items = [
                {"branch_name": catalog[j]["branch_name"], "score": round(float(row[j]), 6), "status": "matched"}
                for j in range(len(catalog))
            ]
            items.sort(key=lambda x: (-x["score"], x["branch_name"]))
            rankings.append(items)

        return {
            "rankings": rankings,
            "telemetry": {
                "model_load_s": load_s,
                "single_query_ms_synced": single_ms,
                "batch_queries_ms_synced": batch_ms,
                "timing_methodology": "perf_counter_with_torch_cuda_synchronize",
                "vram_allocated_mb": round(torch.cuda.memory_allocated(0) / (1024 * 1024), 1),
                "vram_reserved_mb": round(torch.cuda.memory_reserved(0) / (1024 * 1024), 1),
            },
        }

    return _rank, observed_hashes


def write_evidence_exclusive(out_dir: pathlib.Path, mode: str, run_id: str, payload: Mapping[str, Any]) -> pathlib.Path:
    """Write run evidence exclusively; never silently overwrite an existing run file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"health_discovery_{mode}_{run_id}.json"
    with out_path.open("x", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return out_path


def run_cli(
    argv: Sequence[str] | None = None,
    *,
    ranker_factory: Callable[[pathlib.Path, Sequence[Mapping[str, str]], Mapping[str, Any]], tuple[Callable[[Sequence[str]], dict[str, Any]], dict[str, str]]] | None = None,
) -> pathlib.Path:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["calibration", "evaluation"], required=True)
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."))
    parser.add_argument("--calibration-manifest", type=pathlib.Path, default=None)
    parser.add_argument("--freeze-manifest", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-config", type=pathlib.Path, default=None)
    parser.add_argument("--score-threshold", type=float, default=None)
    parser.add_argument("--margin-threshold", type=float, default=None)
    parser.add_argument("--run-id", type=str, default=None)
    args = parser.parse_args(argv)

    run_id = args.run_id or f"{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"

    if args.mode == "evaluation":
        if args.score_threshold is not None or args.margin_threshold is not None:
            raise RuntimeError("CLI threshold overrides are forbidden in evaluation mode.")
        if args.calibration_config is None:
            raise RuntimeError("--calibration-config is required in evaluation mode.")
        freeze_path = args.freeze_manifest or (args.root / "datasets" / "EMBEDDING_02_FREEZE_MANIFEST.draft.json")
        manifest = verify_manifest(args.root, freeze_path, require_approved=True)
        frozen_cal_cfg = next(
            (art for art in manifest.get("artifacts", []) if art.get("name") == "calibration_config"),
            None,
        )
        if not isinstance(frozen_cal_cfg, Mapping):
            raise RuntimeError("Freeze manifest missing required 'calibration_config' artifact binding.")
        expected_cal_cfg_path = (args.root / str(frozen_cal_cfg["path"])).resolve()
        if args.calibration_config.resolve() != expected_cal_cfg_path:
            raise RuntimeError(
                f"--calibration-config path mismatch against freeze manifest: "
                f"{args.calibration_config.resolve()} != {expected_cal_cfg_path}"
            )
        actual_cal_cfg_sha = sha256_file(args.calibration_config)
        if actual_cal_cfg_sha != frozen_cal_cfg.get("sha256"):
            raise RuntimeError(
                f"Calibration configuration hash mismatch against freeze manifest: "
                f"{actual_cal_cfg_sha} != {frozen_cal_cfg.get('sha256')}"
            )
        cal_cfg = load_and_verify_calibration_config(args.root, args.calibration_config)
        thresholds_by_method = cal_cfg["thresholds_by_method"]
        threshold_source = {
            "calibration_config_path": str(args.calibration_config),
            "calibration_config_sha256": sha256_file(args.calibration_config),
            "calibration_evidence_path": cal_cfg["calibration_evidence_path"],
            "calibration_evidence_sha256": cal_cfg["calibration_evidence_sha256"],
        }
        cases_path = args.root / "datasets" / "health_discovery_eval_60.draft.json"
    else:
        cal_manifest_path = args.calibration_manifest or (args.root / "datasets" / "EMBEDDING_02_CALIBRATION_MANIFEST.draft.json")
        manifest = verify_manifest(args.root, cal_manifest_path, require_approved=True)
        thresholds_by_method = None
        threshold_source = {"mode": "calibration_grid_selection_no_eval_leakage"}
        cases_path = args.root / "datasets" / "health_discovery_calibration_20.draft.json"

    catalog_path = args.root / "datasets" / "health_service_catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))["branches"]
    cases = json.loads(cases_path.read_text(encoding="utf-8"))["cases"]

    factory = ranker_factory or (lambda mdir, cat, mmodel: build_offline_bilge_ranker(mdir, cat, manifest_model=mmodel))
    ranker, observed_model_hashes = factory(args.root / "models" / "hf" / "Bilge-embedding-1B", catalog, manifest.get("model", {}))

    eval_out = evaluate_all_methods(
        catalog, cases,
        embed_ranker_fn=ranker,
        thresholds_by_method=thresholds_by_method,
    )

    calibration_proposal = None
    if args.mode == "calibration":
        calibration_proposal = select_calibration_thresholds(cases, eval_out["rankings"])

    src_dir = args.root / "src" / "embedding_eval"
    evidence_payload = {
        "run_id": run_id,
        "mode": args.mode,
        "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "manifest_status": manifest.get("status"),
        "dataset_path": str(cases_path.relative_to(args.root)),
        "dataset_sha256": sha256_file(cases_path),
        "catalog_path": str(catalog_path.relative_to(args.root)),
        "catalog_sha256": sha256_file(catalog_path),
        "code_hashes": {
            "run_embedding_02.py": sha256_file(src_dir / "run_embedding_02.py"),
            "baselines.py": sha256_file(src_dir / "baselines.py"),
            "scorer.py": sha256_file(src_dir / "scorer.py"),
            "calibration.py": sha256_file(src_dir / "calibration.py"),
        },
        "model": {
            "model_id": PINNED_MODEL_ID,
            "revision": PINNED_REVISION,
            "observed_artifact_hashes": observed_model_hashes,
        },
        "runtime_versions": manifest.get("runtime_versions", {}),
        "effective_thresholds": thresholds_by_method,
        "threshold_source": threshold_source,
        "calibration_proposal": calibration_proposal,
        **eval_out,
    }
    return write_evidence_exclusive(args.root / "evidence" / "embedding_runs", args.mode, run_id, evidence_payload)


def main() -> None:
    run_cli()


if __name__ == "__main__":
    main()
