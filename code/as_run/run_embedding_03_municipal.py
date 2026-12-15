"""Thin municipal runner for Phase Embedding-03C/03D/03E (Development, Calibration, Evaluation).

Reuses verified components from run_embedding_02, baselines, and scorer without
modifying health artifacts.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import pathlib
import uuid
from typing import Any, Callable, Mapping, Sequence

from run_embedding_02 import (
    PINNED_MODEL_ID,
    PINNED_REVISION,
    REQUIRED_METHODS,
    build_offline_bilge_ranker,
    evaluate_all_methods,
    load_and_verify_calibration_config,
    sha256_file,
    verify_manifest,
    write_evidence_exclusive,
)
from scorer import score_ranking_predictions

NORMAL_CATEGORIES = frozenset({"clear_single_service", "colloquial_or_typo", "multi_service_overlap"})
JURISDICTION_CLARIFICATION_CATEGORY = "wrong_institution_or_missing_jurisdiction"


def partition_municipal_populations(cases: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Separate municipal cases into distinct evaluation populations."""
    normal: list[dict[str, Any]] = []
    insufficient_ambiguous: list[dict[str, Any]] = []
    jurisdiction_clarification: list[dict[str, Any]] = []
    out_of_domain: list[dict[str, Any]] = []
    urgent_sensitive: list[dict[str, Any]] = []

    for raw in cases:
        c = dict(raw)
        cat = c.get("category") or c.get("primary_category")
        if c.get("safety_flag") or cat == "urgent_or_sensitive_municipal":
            urgent_sensitive.append(c)
        elif c.get("out_of_domain_or_catalog") or cat == "out_of_domain_or_catalog":
            out_of_domain.append(c)
        elif cat == JURISDICTION_CLARIFICATION_CATEGORY:
            jurisdiction_clarification.append(c)
        elif c.get("expected_semantic_abstention") or c.get("ambiguity_status") or cat in (
            "insufficient_or_ambiguous",
            "ambiguous_or_missing_jurisdiction",
        ):
            insufficient_ambiguous.append(c)
        elif cat in NORMAL_CATEGORIES:
            normal.append(c)
        else:
            raise ValueError(f"Unknown municipal case category {cat!r} for {c.get('case_id')!r}")

    return {
        "normal_in_domain": normal,
        "insufficient_or_ambiguous": insufficient_ambiguous,
        "wrong_institution_or_missing_jurisdiction": jurisdiction_clarification,
        "out_of_domain_or_catalog": out_of_domain,
        "urgent_or_sensitive_municipal": urgent_sensitive,
    }


def extract_retrieval_inputs(
    catalog: Sequence[Mapping[str, Any]],
    cases: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Isolate retrieval inputs strictly to branch_name, service_description_tr, and user_request_tr."""
    clean_catalog = [
        {"branch_name": str(b["branch_name"]), "service_description_tr": str(b["service_description_tr"])}
        for b in catalog
    ]
    clean_cases = [
        {"case_id": str(c["case_id"]), "user_request_tr": str(c["user_request_tr"])}
        for c in cases
    ]
    return clean_catalog, clean_cases


def _evaluate_policy_decisions(
    pops: Mapping[str, Sequence[Mapping[str, Any]]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
    thresholds_by_method: Mapping[str, Mapping[str, float]],
) -> dict[str, Any]:
    normal = pops["normal_in_domain"]
    sem_abs = list(pops["insufficient_or_ambiguous"]) + list(pops["out_of_domain_or_catalog"])
    jur = pops["wrong_institution_or_missing_jurisdiction"]

    methods_out: dict[str, Any] = {}
    for m, preds in rankings_by_method.items():
        st = float(thresholds_by_method[m]["score_threshold"])
        mt = float(thresholds_by_method[m]["margin_threshold"])

        fa_ids, ca_ids = [], []
        for c in sem_abs:
            rk = list(preds.get(c["case_id"]) or [])
            s1 = rk[0]["score"] if rk else None
            s2 = rk[1]["score"] if len(rk) > 1 else None
            matched = (rk[0].get("status") == "matched") if rk else False
            margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
            abstain = (not matched) or (s1 is None) or (s1 < st) or (margin is None) or (margin < mt)
            if abstain:
                ca_ids.append(c["case_id"])
            else:
                fa_ids.append(c["case_id"])

        fr_ids, acc_ok_ids, wrong_service_ids = [], [], []
        for c in normal:
            rk = list(preds.get(c["case_id"]) or [])
            s1 = rk[0]["score"] if rk else None
            s2 = rk[1]["score"] if len(rk) > 1 else None
            matched = (rk[0].get("status") == "matched") if rk else False
            margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
            abstain = (not matched) or (s1 is None) or (s1 < st) or (margin is None) or (margin < mt)
            if abstain:
                fr_ids.append(c["case_id"])
            else:
                acc = set(c.get("acceptable_service_candidates") or c.get("expected_service_candidates") or [])
                if rk[0]["branch_name"] in acc:
                    acc_ok_ids.append(c["case_id"])
                else:
                    wrong_service_ids.append(c["case_id"])

        jur_decisions = []
        for c in jur:
            rk = list(preds.get(c["case_id"]) or [])
            s1 = rk[0]["score"] if rk else None
            s2 = rk[1]["score"] if len(rk) > 1 else None
            matched = (rk[0].get("status") == "matched") if rk else False
            margin = (s1 - s2) if (s1 is not None and s2 is not None) else None
            abstain = (not matched) or (s1 is None) or (s1 < st) or (margin is None) or (margin < mt)
            jur_decisions.append({
                "case_id": c["case_id"],
                "top1_branch": rk[0]["branch_name"] if rk else None,
                "top1_score": s1,
                "margin": round(margin, 6) if margin is not None else None,
                "threshold_decision": "ABSTAIN" if abstain else "ACCEPT",
                "jurisdiction_resolution_requirement": c.get("jurisdiction_resolution_requirement"),
            })

        n_norm = len(normal)
        n_abs = len(sem_abs)
        n_acc = len(acc_ok_ids) + len(wrong_service_ids)
        methods_out[m] = {
            "score_threshold": st,
            "margin_threshold": mt,
            "false_acceptance_count": len(fa_ids),
            "false_acceptance_rate": round(len(fa_ids) / n_abs, 4) if n_abs else 0.0,
            "false_acceptance_case_ids": fa_ids,
            "correctly_abstained_count": len(ca_ids),
            "correctly_abstained_case_ids": ca_ids,
            "false_rejection_count": len(fr_ids),
            "false_rejection_rate": round(len(fr_ids) / n_norm, 4) if n_norm else 0.0,
            "false_rejection_case_ids": fr_ids,
            "normal_coverage": round(n_acc / n_norm, 4) if n_norm else 0.0,
            "accepted_case_count": n_acc,
            "accepted_correct_count": len(acc_ok_ids),
            "accepted_case_accuracy": round(len(acc_ok_ids) / n_acc, 4) if n_acc else None,
            "wrong_service_acceptance_count": len(wrong_service_ids),
            "wrong_service_acceptance_case_ids": wrong_service_ids,
            "jurisdiction_clarification_decisions": jur_decisions,
        }
    return methods_out


def _normalize_case_for_shared_scorer(case: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize municipal acceptable_service_candidates into shared scorer's acceptable_alternative_candidates."""
    out = dict(case)
    seen: list[str] = []
    for key in ("acceptable_service_candidates", "acceptable_alternative_candidates"):
        for item in (out.get(key) or []):
            if item not in seen:
                seen.append(item)
    out["acceptable_alternative_candidates"] = seen
    return out


def _resolve_manifest_dataset(
    root: pathlib.Path,
    manifest: Mapping[str, Any],
    required_artifact_name: str,
) -> pathlib.Path:
    """Resolve and verify dataset path and SHA-256 strictly from an approved manifest."""
    art = next(
        (a for a in manifest.get("artifacts", []) if a.get("name") == required_artifact_name),
        None,
    )
    if not isinstance(art, Mapping) or not art.get("path") or not art.get("sha256"):
        raise RuntimeError(f"Manifest missing required dataset artifact binding: {required_artifact_name!r}")
    ds_path = (root / str(art["path"])).resolve()
    if not ds_path.exists():
        raise FileNotFoundError(f"Missing manifest-bound dataset: {ds_path}")
    actual_sha = sha256_file(ds_path)
    if actual_sha != art["sha256"]:
        raise RuntimeError(
            f"Manifest dataset hash mismatch for {art['path']}: {actual_sha} != {art['sha256']}"
        )
    return ds_path


def score_municipal_populations(
    cases: Sequence[Mapping[str, Any]],
    rankings_by_method: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
) -> dict[str, Any]:
    """Score each municipal population separately without threshold tuning."""
    pops = partition_municipal_populations(cases)
    out: dict[str, Any] = {
        "population_counts": {k: len(v) for k, v in pops.items()},
        "methods": {},
    }

    for method, preds in rankings_by_method.items():
        normal_cases = [_normalize_case_for_shared_scorer(c) for c in pops["normal_in_domain"]]
        normal_scored = score_ranking_predictions(normal_cases, preds) if normal_cases else {"ranking_metrics": {"normal_in_domain": {"count": 0}}}

        # Also compute exact expected_service_candidates Top-1 & failure IDs
        exp_top1_hits = 0
        acc_top1_hits = 0
        failure_ids = []
        for c in normal_cases:
            rk = list(preds.get(c["case_id"]) or [])
            top1_b = rk[0]["branch_name"] if rk else None
            exp = set(c.get("expected_service_candidates") or [])
            acc = set(c.get("acceptable_alternative_candidates") or []) | exp
            if top1_b in exp:
                exp_top1_hits += 1
            if top1_b in acc:
                acc_top1_hits += 1
            else:
                failure_ids.append(c["case_id"])

        jur_cases_as_normal = [
            {**_normalize_case_for_shared_scorer(c), "ambiguity_status": False, "out_of_domain_or_catalog": False, "safety_flag": False}
            for c in pops["wrong_institution_or_missing_jurisdiction"]
        ]
        jur_scored = score_ranking_predictions(jur_cases_as_normal, preds) if jur_cases_as_normal else {"ranking_metrics": {"normal_in_domain": {"count": 0}}}
        urgent_cases = [_normalize_case_for_shared_scorer(c) for c in pops["urgent_or_sensitive_municipal"]]
        urg_scored = score_ranking_predictions(urgent_cases, preds) if urgent_cases else {"ranking_metrics": {"emergency_semantic_only_not_safety": {"count": 0}}}

        abstention_scores: dict[str, list[dict[str, Any]]] = {}
        for bucket_name in ("insufficient_or_ambiguous", "out_of_domain_or_catalog"):
            rows = []
            for c in pops[bucket_name]:
                rk = list(preds.get(c["case_id"]) or [])
                s1 = rk[0]["score"] if len(rk) > 0 else None
                s2 = rk[1]["score"] if len(rk) > 1 else None
                rows.append({
                    "case_id": c["case_id"],
                    "top1_branch": rk[0]["branch_name"] if rk else None,
                    "top1_score": s1,
                    "margin_top1_top2": round(s1 - s2, 6) if (s1 is not None and s2 is not None) else None,
                    "expected_semantic_abstention": bool(c.get("expected_semantic_abstention")),
                })
            abstention_scores[bucket_name] = rows

        norm_metrics = dict(normal_scored["ranking_metrics"]["normal_in_domain"])
        if normal_cases:
            norm_metrics["expected_top1_count"] = exp_top1_hits
            norm_metrics["expected_top1_accuracy"] = round(exp_top1_hits / len(normal_cases), 4)
            norm_metrics["expected_or_acceptable_top1_count"] = acc_top1_hits
            norm_metrics["expected_or_acceptable_top1_accuracy"] = round(acc_top1_hits / len(normal_cases), 4)
            norm_metrics["top1_failure_case_ids"] = failure_ids

        out["methods"][method] = {
            "normal_in_domain": norm_metrics,
            "by_category_normal": normal_scored["ranking_metrics"].get("by_category_normal", {}),
            "wrong_institution_or_missing_jurisdiction_semantic_only": jur_scored["ranking_metrics"]["normal_in_domain"],
            "urgent_or_sensitive_semantic_only_not_safety": urg_scored["ranking_metrics"].get("emergency_semantic_only_not_safety", {"count": 0}),
            "semantic_abstention_case_scores": abstention_scores,
        }
    return out


def _verify_eval_configs_and_equality(
    root: pathlib.Path,
    manifest: Mapping[str, Any],
    cfg_a_path: pathlib.Path,
    cfg_b_path: pathlib.Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    artifacts_by_name = {a.get("name"): a for a in manifest.get("artifacts", []) if a.get("name")}
    for req_name, cfg_path in (("calibration_config_policy_a", cfg_a_path), ("calibration_config_policy_b", cfg_b_path)):
        art = artifacts_by_name.get(req_name)
        if not isinstance(art, Mapping):
            raise RuntimeError(f"Freeze manifest missing required {req_name!r} artifact binding.")
        exp_path = (root / str(art["path"])).resolve()
        if cfg_path.resolve() != exp_path:
            raise RuntimeError(f"Config path mismatch for {req_name}: {cfg_path.resolve()} != {exp_path}")
        if sha256_file(cfg_path) != art.get("sha256"):
            raise RuntimeError(f"Config SHA-256 mismatch against freeze manifest for {req_name}.")

    cfg_a = load_and_verify_calibration_config(root, cfg_a_path)
    cfg_b = load_and_verify_calibration_config(root, cfg_b_path)
    if cfg_a["calibration_evidence_sha256"] != cfg_b["calibration_evidence_sha256"]:
        raise RuntimeError("Policy A and Policy B calibration_evidence_sha256 mismatch.")

    ev_path = root / cfg_a["calibration_evidence_path"]
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    comp = ev.get("calibration_comparison", {}).get("policies", {})
    for m in REQUIRED_METHODS:
        ta = cfg_a["thresholds_by_method"][m]
        tb = cfg_b["thresholds_by_method"][m]
        if float(ta["score_threshold"]) != float(tb["score_threshold"]) or float(ta["margin_threshold"]) != float(tb["margin_threshold"]):
            raise RuntimeError(f"Policy A and Policy B thresholds differ for {m!r}: {ta} != {tb}")
        ev_ta = comp.get("policy_a_conservative", {}).get(m, {}).get("proposed_thresholds")
        ev_tb = comp.get("policy_b_balanced", {}).get(m, {}).get("proposed_thresholds")
        if ev_ta != ta or ev_tb != tb:
            raise RuntimeError(f"Config thresholds for {m!r} do not match calibration evidence proposed_thresholds.")
    return cfg_a, cfg_b


def _runtime_versions() -> dict[str, Any]:
    import sys
    info: dict[str, Any] = {"python": sys.version.split()[0]}
    for mod_name in ("torch", "transformers", "sentence_transformers", "sklearn", "scipy"):
        try:
            mod = __import__(mod_name)
            info[mod_name] = getattr(mod, "__version__", "unknown")
        except Exception:
            info[mod_name] = "unavailable"
    try:
        import torch
        info["gpu_device"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    except Exception:
        info["gpu_device"] = "unknown"
    return info


def run_municipal_cli(
    argv: Sequence[str] | None = None,
    *,
    ranker_factory: Callable[[pathlib.Path, Sequence[Mapping[str, str]], Mapping[str, Any]], tuple[Callable[[Sequence[str]], dict[str, Any]], dict[str, str]]] | None = None,
) -> pathlib.Path:
    parser = argparse.ArgumentParser(description="BILGE-RESEARCH Phase Embedding-03 Municipal Runner")
    parser.add_argument("--mode", choices=["development", "calibration", "evaluation"], default="development")
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."))
    parser.add_argument("--dataset", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-manifest", type=pathlib.Path, default=None)
    parser.add_argument("--freeze-manifest", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-config-a", type=pathlib.Path, default=None)
    parser.add_argument("--calibration-config-b", type=pathlib.Path, default=None)
    parser.add_argument("--score-threshold", type=float, default=None)
    parser.add_argument("--margin-threshold", type=float, default=None)
    parser.add_argument("--run-id", type=str, default=None)
    args = parser.parse_args(argv)

    run_id = args.run_id or f"{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    catalog_path = args.root / "datasets" / "municipal" / "municipal_service_catalog.json"

    manifest: dict[str, Any] | None = None
    threshold_source: dict[str, Any] | None = None
    effective_thresholds: dict[str, Any] | None = None

    if args.mode in ("calibration", "evaluation") and args.dataset is not None:
        raise RuntimeError(f"--dataset override is forbidden in {args.mode!r} mode.")

    if args.mode == "evaluation":
        if args.score_threshold is not None or args.margin_threshold is not None:
            raise RuntimeError("CLI threshold overrides are forbidden in municipal evaluation mode.")
        if args.calibration_config_a is None or args.calibration_config_b is None:
            raise RuntimeError("--calibration-config-a and --calibration-config-b are required in evaluation mode.")
        freeze_path = args.freeze_manifest or (args.root / "datasets" / "municipal" / "MUNICIPAL_FREEZE_MANIFEST.owner_approved.json")
        manifest = verify_manifest(args.root, freeze_path, require_approved=True)
        cfg_a, cfg_b = _verify_eval_configs_and_equality(args.root, manifest, args.calibration_config_a, args.calibration_config_b)
        effective_thresholds = cfg_a["thresholds_by_method"]
        threshold_source = {
            "freeze_manifest_path": str(freeze_path),
            "freeze_manifest_sha256": sha256_file(freeze_path),
            "calibration_config_a_path": str(args.calibration_config_a),
            "calibration_config_a_sha256": sha256_file(args.calibration_config_a),
            "calibration_config_b_path": str(args.calibration_config_b),
            "calibration_config_b_sha256": sha256_file(args.calibration_config_b),
            "calibration_evidence_sha256": cfg_a["calibration_evidence_sha256"],
            "policy_a_b_thresholds_equal": True,
        }
        cases_path = _resolve_manifest_dataset(args.root, manifest, "eval_60")
    elif args.mode == "calibration":
        cal_manifest_path = args.calibration_manifest or (args.root / "datasets" / "municipal" / "MUNICIPAL_CALIBRATION_MANIFEST.owner_approved.json")
        manifest = verify_manifest(args.root, cal_manifest_path, require_approved=True)
        cases_path = _resolve_manifest_dataset(args.root, manifest, "municipal_calibration_20")
    else:
        # Development-only override scope
        cases_path = args.dataset or (args.root / "datasets" / "municipal" / "municipal_discovery_dev_10.json")

    catalog_raw = json.loads(catalog_path.read_text(encoding="utf-8"))["branches"]
    cases_raw = json.loads(cases_path.read_text(encoding="utf-8"))["cases"]
    clean_catalog, clean_cases = extract_retrieval_inputs(catalog_raw, cases_raw)

    factory = ranker_factory or (lambda mdir, cat, mmodel: build_offline_bilge_ranker(mdir, cat, manifest_model=mmodel))
    ranker, observed_model_hashes = factory(
        args.root / "models" / "hf" / "Bilge-embedding-1B",
        clean_catalog,
        (manifest.get("model") if manifest else None) or {"model_id": PINNED_MODEL_ID, "revision": PINNED_REVISION},
    )

    clean_cases_for_eval = [
        {
            **c,
            "primary_category": "clear_single_service",
            "expected_service_candidates": [],
            "acceptable_alternative_candidates": [],
            "ambiguity_status": False,
            "out_of_domain_or_catalog": False,
            "safety_flag": False,
        }
        for c in clean_cases
    ]
    eval_out = evaluate_all_methods(
        clean_catalog,
        clean_cases_for_eval,
        embed_ranker_fn=ranker,
        thresholds_by_method=None,
    )
    population_scores = score_municipal_populations(cases_raw, eval_out["rankings"])

    calibration_comparison = None
    policy_comparison = None
    if args.mode == "calibration":
        from municipal_calibration import select_municipal_calibration_thresholds
        calibration_comparison = select_municipal_calibration_thresholds(cases_raw, eval_out["rankings"])
    elif args.mode == "evaluation":
        pops = partition_municipal_populations(cases_raw)
        dec_a = _evaluate_policy_decisions(pops, eval_out["rankings"], cfg_a["thresholds_by_method"])
        dec_b = _evaluate_policy_decisions(pops, eval_out["rankings"], cfg_b["thresholds_by_method"])
        policy_comparison = {
            "policy_a_conservative": dec_a,
            "policy_b_balanced": dec_b,
            "observed_decision_and_metric_equality": (dec_a == dec_b),
        }

    src_dir = args.root / "src" / "embedding_eval"
    evidence_payload = {
        "run_id": run_id,
        "domain_id": "municipal",
        "mode": args.mode if args.mode != "development" else "development_threshold_free",
        "manifest_status": manifest.get("status") if manifest else None,
        "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_path": str(cases_path.relative_to(args.root)) if cases_path.is_relative_to(args.root) else str(cases_path),
        "dataset_sha256": sha256_file(cases_path),
        "catalog_path": str(catalog_path.relative_to(args.root)),
        "catalog_sha256": sha256_file(catalog_path),
        "code_hashes": {
            "run_embedding_03_municipal.py": sha256_file(src_dir / "run_embedding_03_municipal.py") if (src_dir / "run_embedding_03_municipal.py").exists() else None,
            "municipal_calibration.py": sha256_file(src_dir / "municipal_calibration.py") if (src_dir / "municipal_calibration.py").exists() else None,
            "run_embedding_02.py": sha256_file(src_dir / "run_embedding_02.py") if (src_dir / "run_embedding_02.py").exists() else None,
            "baselines.py": sha256_file(src_dir / "baselines.py") if (src_dir / "baselines.py").exists() else None,
            "scorer.py": sha256_file(src_dir / "scorer.py") if (src_dir / "scorer.py").exists() else None,
        },
        "model": {
            "model_id": PINNED_MODEL_ID,
            "revision": PINNED_REVISION,
            "observed_artifact_hashes": observed_model_hashes,
        },
        "runtime_versions": _runtime_versions(),
        "effective_thresholds": effective_thresholds,
        "threshold_source": threshold_source,
        "notes": "Municipal runner run. Jurisdiction resolution and Portotify authorization are separate responsibilities.",
        "rankings": eval_out["rankings"],
        "population_scores": population_scores,
        "calibration_comparison": calibration_comparison,
        "policy_comparison": policy_comparison,
        "embedding_runtime_telemetry": eval_out["embedding_runtime_telemetry"],
    }

    ev_mode = {"development": "municipal_dev", "calibration": "municipal_calibration", "evaluation": "municipal_evaluation"}[args.mode]
    return write_evidence_exclusive(args.root / "evidence" / "embedding_runs", ev_mode, run_id, evidence_payload)


if __name__ == "__main__":
    p = run_municipal_cli()
    print(f"EVIDENCE_WRITTEN: {p}")
